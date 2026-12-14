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

from .test_periodic_reviews import conclude, open_review
from .test_rehearsals import rehearse
from .test_use_acceptance import accept, record

AUDITOR = reverse("quality:auditor_dashboard")
ADMIN = reverse("quality:admin_dashboard")
FINDINGS = reverse("validation:finding_list")
HOME = reverse("quality:dashboard")
RELEASE_TONES = {
    "Release matches": "neutral",
    "Release changed": "warning",
    "Release cannot be compared": "info",
}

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
        for item in expected:  # The list template wraps them, within two lines.
            clamped = f'<td class="vr-wrap"><span class="vr-clamp" title="{item.description}">'
            assert clamped in response.content.decode()
    assert list(client.get(FINDINGS + "?status=closed").context["page_obj"]) == [closed]
    assert list(client.get(FINDINGS + "?status=withdrawn").context["page_obj"]) == [withdrawn]


@pytest.mark.parametrize(
    ("zone", "utc_hour", "days_ahead"),
    [
        # 12:30 UTC is already the next day in Auckland (12 or 13 hours on) ...
        ("Pacific/Auckland", 12, 1),
        # ... and 03:30 UTC is still the previous day in Los Angeles (7 or 8 hours behind).
        ("America/Los_Angeles", 3, -1),
    ],
)
def test_overdue_follows_the_laboratory_date_not_utc(
    client, people, settings, monkeypatch, zone, utc_hour, days_ahead
):
    """Where the laboratory's date is not UTC's, a finding due on the laboratory's today is open
    and one due on its yesterday is overdue, on the dashboard and on the list alike."""
    settings.TIME_ZONE = zone
    moment = timezone.now().replace(hour=utc_hour, minute=30, second=0, microsecond=0)
    monkeypatch.setattr(timezone, "now", lambda: moment)
    today = timezone.localdate()
    assert today == moment.date() + timedelta(days=days_ahead)
    review = open_review(people["auditor"], kind="system", period_end=today - timedelta(days=2))
    due_today, overdue = ReviewFinding.objects.bulk_create(
        [finding(review, 1, today), finding(review, 2, today - timedelta(days=1))]
    )
    client.force_login(people["auditor"])
    opened, late = section(client.get(AUDITOR), "findings").queues
    assert (opened.count, late.count) == (2, 1)
    assert list(client.get(late.url).context["page_obj"]) == [overdue]
    rows = client.get(opened.url).context["rows"]
    assert [row[1]["text"] for row in rows] == ["Open", "Open: overdue"]
    assert [row[0]["text"] for row in rows] == [due_today.label, overdue.label]


def assert_finding_links(response, findings, review):
    target = reverse("validation:review_detail", args=[review.pk]) + "#findings-heading"
    for row, item in zip(response.context["rows"], findings, strict=True):
        assert (row[0]["text"], row[0]["href"]) == (item.label, target)
        # What was found and Action are free text: they wrap, as on the review page, so the
        # column fit does not hide the list's main content behind one long line.
        assert (row[2]["text"], row[2]["wrap"]) == (item.description, True)
        assert (row[3]["text"], row[3]["wrap"]) == (item.action, True)


def test_dashboard_query_count_is_fixed_as_records_grow(client, people, configured):
    """Every section reads a fixed number of queries, however many reviews of each kind,
    findings, rehearsals and acceptances there are."""
    client.force_login(people["auditor"])
    client.get(AUDITOR)  # Warm the shared What's new preference.
    today = timezone.localdate()
    with CaptureQueriesContext(connection) as empty:
        response = client.get(AUDITOR)
        assert section(response, "findings").queues[0].count == 0
        assert section(response, "intended-use").note == "No accepted intended use."
    # A concluded review with a scheduled successor, and reviews of the other kinds in progress.
    yesterday = today - timedelta(days=1)
    conclude(open_review(people["auditor"], kind="system", period_end=yesterday), people["auditor"])
    held = open_review(people["auditor"], kind="audit_trail", period_end=yesterday)
    open_review(people["auditor"], kind="access", period_end=yesterday)
    ReviewFinding.objects.bulk_create([finding(held, n, yesterday) for n in range(1, 79)])
    for n in range(3):
        rehearse(people["admin"], title=f"Synthetic rehearsal {n}")
    for _ in range(2):
        accept(record(people), people["approver"])
    with CaptureQueriesContext(connection) as full:
        response = client.get(AUDITOR)
        opened, late = section(response, "findings").queues
        assert opened.count == late.count == 78
        assert len(section(response, "periodic-reviews").items) == 3
        assert section(response, "rehearsals").queues[0].count == 3
        assert len(section(response, "intended-use").items) == 1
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
        # Only the release is compared, never the configuration: a match is not a success.
        assert item.tone == RELEASE_TONES[expected]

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
