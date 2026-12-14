"""Auditor tab access, findings filters, and the active intended-use release."""

from datetime import timedelta

import pytest
from django.contrib.auth.models import Group
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from catalog.tests.factories import PIN
from validation import services
from validation.models import ReviewFinding, UseAcceptance

from .test_periodic_reviews import open_review
from .test_use_acceptance import accept, record

AUDITOR = reverse("quality:auditor_dashboard")
ADMIN = reverse("quality:admin_dashboard")
FINDINGS = reverse("validation:finding_list")
HOME = reverse("quality:dashboard")

pytestmark = pytest.mark.django_db(transaction=True)


def section(response, key):
    assert response.status_code == 200
    return next(shown.body for shown in response.context["sections"] if shown.section.key == key)


@pytest.mark.parametrize("role", ["analyst", "reviewer", "author", "admin", None])
def test_only_auditors_can_open_the_tab(client, people, django_user_model, role):
    user = people[role] if role else django_user_model.objects.create_superuser(username="site")
    client.force_login(user)
    assert client.get(AUDITOR).status_code == 403
    assert client.get(HOME + "?tab=auditor").url != AUDITOR
    response = client.get(HOME, follow=True)
    assert f"{HOME}?tab=auditor".encode() not in response.content
    if role not in ("admin", "author"):
        assert client.get(FINDINGS).status_code == 403


def test_auditor_and_admin_tabs_are_both_available(client, people):
    user = people["auditor"]
    user.groups.add(Group.objects.get(name="admin"))
    client.force_login(user)
    assert client.get(HOME).url == AUDITOR
    for url in (AUDITOR, ADMIN):
        response = client.get(url)
        assert response.status_code == 200
        assert [tab["label"] for tab in response.context["tabs"]] == ["Auditor", "Admin", "QC flow"]
    assert client.get(HOME + "?tab=admin").url == ADMIN
    assert client.get(HOME).url == ADMIN
    assert client.get(AUDITOR).status_code == 200
    assert client.get(FINDINGS).status_code == 200
    assert client.post(AUDITOR).status_code == 405
    assert client.post(FINDINGS).status_code == 405


@pytest.fixture
def review(people):
    return open_review(
        people["auditor"], kind="system", period_end=timezone.localdate() - timedelta(days=1)
    )


def finding(review, number, due):
    return ReviewFinding(
        review=review,
        number=number,
        due_on=due,
        description=f"Synthetic finding {number}",
        action="Review the synthetic record.",
        recorded_by=review.reviewer,
    )


def test_finding_counts_and_oldest_use_the_list_filters(client, people, review):
    today = timezone.localdate()
    yesterday = today - timedelta(days=1)
    closed, withdrawn, due_today, overdue, undated = ReviewFinding.objects.bulk_create(
        [
            finding(review, 1, yesterday),
            finding(review, 2, yesterday),
            finding(review, 3, today),
            finding(review, 4, yesterday),
            finding(review, 5, None),
        ]
    )
    services.close_finding(
        actor=review.reviewer,
        pin=PIN,
        finding=closed,
        expected_revision=closed.revision,
        reason="Synthetic corrective action complete",
        closure="Reviewed the synthetic record.",
    )
    services.withdraw_finding(
        actor=review.reviewer,
        finding=withdrawn,
        expected_revision=withdrawn.revision,
        reason="Synthetic finding recorded in error",
    )
    client.force_login(people["auditor"])
    opened, late = section(client.get(AUDITOR), "findings").queues
    assert opened.oldest == due_today.recorded_at
    for queue, expected in ((opened, [due_today, overdue, undated]), (late, [overdue])):
        response = client.get(queue.url)
        page = response.context["page_obj"]
        assert queue.count == page.paginator.count == len(expected)
        assert list(page) == expected
        assert_finding_links(response, expected, review)
    assert list(client.get(FINDINGS + "?status=closed").context["page_obj"]) == [closed]
    assert list(client.get(FINDINGS + "?status=withdrawn").context["page_obj"]) == [withdrawn]


def assert_finding_links(response, findings, review):
    target = reverse("validation:review_detail", args=[review.pk]) + "#findings-heading"
    for row, item in zip(response.context["rows"], findings, strict=True):
        assert (row[0]["text"], row[0]["href"]) == (item.label, target)


def test_dashboard_query_count_is_fixed_as_findings_grow(client, people, review):
    client.force_login(people["auditor"])
    client.get(AUDITOR)  # Warm the shared What's new preference.
    today = timezone.localdate()
    with CaptureQueriesContext(connection) as empty:
        assert section(client.get(AUDITOR), "findings").queues[0].count == 0
    ReviewFinding.objects.bulk_create(
        [finding(review, n, today - timedelta(days=1)) for n in range(1, 79)]
    )
    with CaptureQueriesContext(connection) as full:
        opened, late = section(client.get(AUDITOR), "findings").queues
        assert opened.count == late.count == 78
    assert len(empty) == len(full)
    for queue in (opened, late):
        page = client.get(queue.url + "&per_page=25&page=4").context["page_obj"]
        assert len(page) == 3 and page.paginator.count == queue.count


def test_only_the_current_acceptance_is_compared(client, people, configured, monkeypatch):
    monkeypatch.delenv("SOURCE_REVISION", raising=False)
    monkeypatch.delenv("RENDER_GIT_COMMIT", raising=False)
    client.force_login(people["auditor"])

    def intended_use():
        return section(client.get(AUDITOR), "intended-use")

    def assert_release(acceptance, expected):
        (item,) = intended_use().items
        assert item.label == acceptance.label
        assert item.url == reverse("validation:use_detail", args=[acceptance.pk])
        assert item.status == expected

    assert intended_use().note == "No accepted intended use."
    draft = record(people)
    withdrawn = services.withdraw_use(
        actor=people["author"], acceptance=draft, expected_revision=1, reason="Wrong reference"
    )
    assert withdrawn.state == UseAcceptance.State.WITHDRAWN
    assert intended_use().note == "No accepted intended use."
    unstated = accept(record(people), people["approver"])
    monkeypatch.setenv("SOURCE_REVISION", "synthetic-A")
    assert_release(unstated, "Release cannot be compared")
    first = accept(record(people), people["approver"])
    assert_release(first, "Release matches")
    monkeypatch.setenv("SOURCE_REVISION", "synthetic-B")
    assert_release(first, "Release changed")
    second = accept(record(people), people["approver"])
    first.refresh_from_db()
    assert first.state == UseAcceptance.State.SUPERSEDED
    assert_release(second, "Release matches")
    monkeypatch.delenv("SOURCE_REVISION")
    assert_release(second, "Release cannot be compared")
