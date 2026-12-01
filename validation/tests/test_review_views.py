"""The periodic review pages: who reads them, who sees each action, the forms and the signing
pages, the exception lists, frozen evidence after the conclusion and the reminders page."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from catalog.tests.factories import PIN
from core.models import AuditEvent
from validation import reviews, services
from validation.models import AccessDecision, PeriodicReview, ReviewFinding
from validation.tests.test_periodic_reviews import Tomorrow, conclude, event, finding, open_review

pytestmark = pytest.mark.django_db(transaction=True)

TODAY = timezone.localdate


@pytest.fixture(autouse=True)
def tomorrow(monkeypatch):
    monkeypatch.setattr(services, "timezone", Tomorrow)


def login(client, user):
    client.force_login(user)
    return client


def page(client, name, *args, status=200, data=None):
    url = reverse(name, args=args)
    response = client.post(url, data) if data is not None else client.get(url)
    assert response.status_code == status, (name, response.status_code)
    return response.content.decode() if status == 200 else response


@pytest.mark.parametrize("role", ["author", "auditor", "admin"])
def test_quality_auditors_and_administrators_read_periodic_reviews(client, people, role):
    review = open_review(people["auditor"])
    login(client, people[role])
    listed = page(client, "validation:review_list")
    assert review.label in listed and "Audit trail" in listed
    assert "Periodic reviews" in page(client, "validation:use_list")  # the section's tab
    detail = page(client, "validation:review_detail", review.pk)
    assert "Exceptions" in detail and "Events drawn at random" in detail
    assert ("New periodic review" in listed) is (role != "admin")


@pytest.mark.parametrize("role", ["analyst", "reviewer"])
def test_other_roles_do_not_read_periodic_reviews(client, people, role):
    review = open_review(people["auditor"])
    login(client, people[role])
    page(client, "validation:review_list", status=403)
    page(client, "validation:review_detail", review.pk, status=403)
    page(client, "validation:review_events", review.pk, "corrections", status=403)
    assert "Periodic reviews" not in page(client, "validation:use_list")


def test_an_administrator_sees_no_action_on_a_review(client, people):
    review = open_review(people["auditor"])
    finding(review, people["auditor"])
    login(client, people["admin"])
    detail = page(client, "validation:review_detail", review.pk)
    for words in ("Record finding", ">Conclude<", "Cancel review", ">Close<", ">Withdraw<"):
        assert words not in detail
    page(client, "validation:review_new", status=403)
    page(client, "validation:review_conclude", review.pk, status=403)
    item = ReviewFinding.objects.get()
    for name, args, data in (
        ("validation:review_finding_new", [review.pk], {"expected_revision": "2"}),
        ("validation:review_cancel", [review.pk], {"expected_revision": "2", "reason": "x"}),
        ("validation:finding_withdraw", [item.pk], {"expected_revision": "1", "reason": "x"}),
        ("validation:finding_close", [item.pk], {"expected_revision": "1", "closure": "x"}),
        (
            "validation:review_decide",
            [review.pk, people["analyst"].pk],
            {"expected_revision": "2", "decision": "confirmed"},
        ),
    ):
        assert client.post(reverse(name, args=args), data).status_code == 403, name
    item.refresh_from_db()
    assert item.state == "open" and ReviewFinding.objects.count() == 1


def test_a_review_is_opened_from_the_form(client, people):
    login(client, people["auditor"])
    form = page(client, "validation:review_new")
    assert "Events drawn at random" in form and "Procedure" in form
    response = page(
        client,
        "validation:review_new",
        status=302,
        data={
            "kind": "audit_trail",
            "period_start": (TODAY() - timedelta(days=7)).isoformat(),
            "period_end": TODAY().isoformat(),
            "procedure_ref": "SOP-SYN-QA-021 rev 3",
            "sample_size": "3",
        },
    )
    review = PeriodicReview.objects.get()
    assert response["Location"] == reverse("validation:review_detail", args=[review.pk])
    assert review.reviewer == people["auditor"] and review.sample_size == 3
    # A period that has not ended is refused inline, with what was entered kept.
    refused = page(
        client,
        "validation:review_new",
        status=422,
        data={
            "kind": "system",
            "period_start": TODAY().isoformat(),
            "period_end": (TODAY() + timedelta(days=1)).isoformat(),
            "procedure_ref": "SOP-SYN-IT-010",
        },
    )
    assert "before today" in refused.content.decode()
    assert PeriodicReview.objects.count() == 1


def test_an_involved_reviewer_is_told_why_on_the_form(client, people):
    event(people["author"], "observation.corrected")
    login(client, people["author"])
    response = page(
        client,
        "validation:review_new",
        status=422,
        data={
            "kind": "audit_trail",
            "period_start": (TODAY() - timedelta(days=7)).isoformat(),
            "period_end": TODAY().isoformat(),
            "procedure_ref": "SOP-SYN-QA-021 rev 3",
            "sample_size": "3",
        },
    )
    assert "took no part" in response.content.decode()


def test_the_access_review_page_lists_accounts_and_takes_decisions(client, people):
    review = open_review(people["author"], kind="access")
    login(client, people["author"])
    detail = page(client, "validation:review_detail", review.pk)
    assert "Decisions needed" in detail and "analyst-a" in detail
    decide_url = reverse("validation:review_decide", args=[review.pk, people["analyst"].pk])
    assert decide_url in detail
    # The reviewer's own account is not theirs to decide.
    own = reverse("validation:review_decide", args=[review.pk, people["author"].pk])
    assert own not in detail
    assert client.get(own).status_code == 302
    form = page(client, "validation:review_decide", review.pk, people["analyst"].pk)
    assert "Last sign-in" in form and "analyst" in form
    missing = page(
        client,
        "validation:review_decide",
        review.pk,
        people["analyst"].pk,
        status=422,
        data={"expected_revision": "1", "decision": "change", "note": "", "action": ""},
    )
    assert "Say what needs to change." in missing.content.decode()
    page(
        client,
        "validation:review_decide",
        review.pk,
        people["analyst"].pk,
        status=302,
        data={
            "expected_revision": "1",
            "decision": "change",
            "note": "Leaves the laboratory on Friday.",
            "action": "Administrator deactivates the account.",
            "quality_reference": "CC-SYN-3",
        },
    )
    made = AccessDecision.objects.get()
    assert made.decision == "change" and made.finding.quality_reference == "CC-SYN-3"
    assert "Leaves the laboratory on Friday." in page(client, "validation:review_detail", review.pk)


def test_findings_are_recorded_withdrawn_and_closed_from_the_review(client, people):
    review = open_review(people["auditor"])
    login(client, people["auditor"])
    page(
        client,
        "validation:review_finding_new",
        review.pk,
        status=302,
        data={
            "expected_revision": "1",
            "description": "One correction without a supported reason.",
            "action": "Supervisor checks the raw data.",
            "quality_reference": "",
        },
    )
    item = ReviewFinding.objects.get()
    detail = page(client, "validation:review_detail", review.pk)
    assert reverse("validation:finding_withdraw", args=[item.pk]) in detail
    assert reverse("validation:finding_close", args=[item.pk]) in detail
    page(
        client,
        "validation:finding_close",
        item.pk,
        status=302,
        data={
            "expected_revision": "1",
            "closure": "Raw data checked; the correction stands.",
            "reason": "Action done",
            "signature_username": people["auditor"].username,
            "pin": PIN,
        },
    )
    item.refresh_from_db()
    assert item.state == "closed"
    # The reviewer of record is the only one who records findings.
    login(client, people["author"])
    assert client.get(reverse("validation:review_finding_new", args=[review.pk])).status_code == 302


def test_the_conclusion_page_signs_and_the_page_then_shows_the_frozen_evidence(client, people):
    event(people["analyst"], "observation.corrected", reason="Typing error")
    review = open_review(people["auditor"], sample_size=2)
    login(client, people["author"])
    denied = client.get(reverse("validation:review_conclude", args=[review.pk]))
    assert denied.status_code == 403 and "Only the reviewer" in denied.content.decode()
    login(client, people["auditor"])
    form = page(client, "validation:review_conclude", review.pk)
    assert "Changes or re-validation needed" not in form  # a system review only
    token = reviews.token(reviews.gather(review))
    assert token in form
    data = {
        "expected_revision": str(review.revision),
        "outcome": "no_findings",
        "summary": "Both lists looked at; nothing calls for action.",
        "next_due": (TODAY() + timedelta(days=90)).isoformat(),
        "token": token,
        "reason": "Review performed",
        "signature_username": people["auditor"].username,
        "pin": PIN,
    }
    page(client, "validation:review_conclude", review.pk, status=302, data=data)
    review.refresh_from_db()
    assert review.state == "concluded"
    # An event recorded later in the period's days does not change what the review shows.
    event(people["analyst"], "observation.corrected", reason="Later correction")
    detail = page(client, "validation:review_detail", review.pk)
    assert review.evidence_sha256 in detail and "Concluded" in detail
    events = page(client, "validation:review_events", review.pk, "corrections")
    assert "Typing error" in events and "Later correction" not in events
    assert "as the conclusion froze them" in events


def test_a_page_left_open_while_the_evidence_changed_is_refused(client, people):
    review = open_review(people["auditor"])
    login(client, people["auditor"])
    token = reviews.token(reviews.gather(review))
    event(people["analyst"], "observation.corrected")
    response = page(
        client,
        "validation:review_conclude",
        review.pk,
        status=422,
        data={
            "expected_revision": str(review.revision),
            "outcome": "no_findings",
            "summary": "Nothing found.",
            "next_due": (TODAY() + timedelta(days=90)).isoformat(),
            "token": token,
            "reason": "Review performed",
            "signature_username": people["auditor"].username,
            "pin": PIN,
        },
    )
    assert "The evidence changed since this page was opened" in response.content.decode()
    review.refresh_from_db()
    assert review.state == "open"


def test_the_exception_list_page_lists_one_category(client, people):
    corrected = event(people["analyst"], "observation.corrected", reason="Wrong replicate")
    event(people["analyst"], "test.returned", reason="Integration not per method")
    review = open_review(people["auditor"])
    login(client, people["author"])
    listed = page(client, "validation:review_events", review.pk, "corrections")
    assert "Wrong replicate" in listed and "Integration not per method" not in listed
    assert f"object_id={corrected.object_id}" in listed
    page(client, "validation:review_events", review.pk, "nonsense", status=404)
    access = open_review(people["author"], kind="system")
    page(client, "validation:review_events", access.pk, "corrections", status=404)
    concluded = conclude(access, people["author"])
    page(client, "validation:review_events", concluded.pk, "corrections", status=404)


def test_a_review_is_cancelled_from_its_page(client, people):
    review = open_review(people["auditor"])
    login(client, people["auditor"])
    assert reverse("validation:review_cancel", args=[review.pk]) in page(
        client, "validation:review_detail", review.pk
    )
    page(
        client,
        "validation:review_cancel",
        review.pk,
        status=302,
        data={"expected_revision": "1", "reason": "Opened for the wrong period"},
    )
    review.refresh_from_db()
    assert review.state == "cancelled"
    assert AuditEvent.objects.filter(action="periodic_review.cancelled").exists()
    detail = page(client, "validation:review_detail", review.pk)
    assert "Cancelled" in detail and "Exceptions" not in detail


def test_the_reminders_page_shows_periodic_reviews_to_their_readers(client, people):
    review = open_review(people["auditor"])
    conclude(review, people["auditor"], next_due=TODAY() + timedelta(days=3))
    login(client, people["author"])
    shown = page(client, "planning:reminders")
    assert "Audit trail review" in shown and "Periodic reviews" in shown
    login(client, people["analyst"])
    hidden = page(client, "planning:reminders")
    assert "Audit trail review" not in hidden and "Periodic reviews" not in hidden
    # Asking for the kind by address does not show it either.
    response = client.get(reverse("planning:reminders") + "?kind=periodic_review")
    assert "Audit trail review" not in response.content.decode()
