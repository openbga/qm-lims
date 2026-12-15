"""The dashboard, lists and records share a calendar without editing signed or entered dates."""

from datetime import timedelta

import pytest
from django.test import override_settings
from django.urls import reverse
from django.utils import dateformat, timezone

from core.models import AuditEvent, ElectronicSignature
from laboratory.ui import when
from validation import reviews

from .test_auditor_dashboard import AUDITOR, FINDINGS, section
from .test_periodic_reviews import conclude, finding, open_review
from .test_rehearsals import accept as accept_rehearsal
from .test_rehearsals import attach, rehearse
from .test_use_acceptance import accept, record

pytestmark = pytest.mark.django_db(transaction=True)


def calendar(day, style="j M Y"):
    return f'<time datetime="{day.isoformat()}">{dateformat.format(day, style)}</time>'


def page(client, name, *args):
    response = client.get(reverse(f"validation:{name}", args=args))
    assert response.status_code == 200
    return response.content.decode()


def test_auditor_follows_due_dates_without_changing_review_evidence(client, people, settings):
    auditor = people["auditor"]
    today = timezone.localdate()
    review = open_review(auditor, kind="system", period_end=today - timedelta(days=1))
    due = today + timedelta(days=11)
    reference = "SYN-10000.0000"
    item = finding(
        review,
        auditor,
        due_on=due,
        description=f"Entered {due.isoformat()}",
        quality_reference=reference,
    )
    undated = finding(review, auditor, due_on=None)
    client.force_login(auditor)
    settings.DISPLAY_DATE_FORMAT = "day-month-year"
    settings.DISPLAY_NUMBER_FORMAT = "grouped-comma"
    # Decision forms always carry the exact record, including in the signing summary.
    signing = page(client, "review_conclude", review.pk)
    assert f"{review.period_start} to {review.period_end}" in signing
    assert dateformat.format(review.period_start, "j M Y") not in signing
    close = page(client, "finding_close", item.pk)
    assert str(due) in close and dateformat.format(due, "j M Y") not in close
    review = conclude(review, auditor, outcome="findings", next_due=today + timedelta(days=21))
    original = review.evidence
    assert original["findings"][0]["due_on"] == due.isoformat()
    signatures = list(ElectronicSignature.objects.order_by("pk").values())
    audit = list(AuditEvent.objects.order_by("pk").values())
    assert signatures
    dashboard = client.get(AUDITOR)
    (scheduled,) = section(dashboard, "periodic-reviews").items
    assert scheduled.when == review.next_due
    assert calendar(review.next_due) in dashboard.content.decode()
    opened, late = section(dashboard, "findings").queues
    assert (opened.url, opened.count, late.count) == (FINDINGS + "?status=open", 2, 0)
    assert opened.oldest == item.recorded_at
    assert when(item.recorded_at) in dashboard.content.decode()
    listed = client.get(opened.url + "&sort=due")
    assert list(listed.context["page_obj"]) == [item, undated]
    dated_row, undated_row = listed.context["rows"]
    assert dated_row[0]["href"] == scheduled.url + "#findings-heading"
    assert dated_row[5]["text"] == when(item.recorded_at)
    assert undated_row[4]["text"] == ""
    assert calendar(due) in listed.content.decode()
    detail = client.get(scheduled.url).content.decode()
    for html in (detail, listed.content.decode()):
        assert calendar(due) in html
        assert f"Entered {due.isoformat()}" in html and reference in html
    for html in (detail, page(client, "review_list")):
        assert calendar(review.period_start) in html and calendar(review.period_end) in html
        assert calendar(review.next_due) in html
    reminders = client.get(
        reverse("planning:reminders"), {"kind": "periodic_review", "within": "30"}
    )
    assert [row.on for row in reminders.context["page_obj"]] == [due, review.next_due]
    assert dateformat.format(due, "j M Y") in reminders.content.decode()
    review.refresh_from_db()
    assert review.evidence == original and review.evidence_sha256 == reviews.checksum(original)
    assert list(ElectronicSignature.objects.order_by("pk").values()) == signatures
    assert list(AuditEvent.objects.order_by("pk").values()) == audit

    client.force_login(people["admin"])
    assert calendar(due) in page(client, "finding_list")
    assert client.get(AUDITOR).status_code == 403
    client.force_login(people["analyst"])
    assert client.get(FINDINGS).status_code == 403
    assert client.get(scheduled.url).status_code == 403


@override_settings(TIME_ZONE="Asia/Kathmandu", DISPLAY_DATE_FORMAT="month-day-year")
def test_use_and_rehearsal_day_agree_with_the_oversight_tabs(
    client, people, configured, monkeypatch
):
    now = timezone.now().replace(hour=18, minute=20, second=2, microsecond=765432)
    monkeypatch.setattr(timezone, "now", lambda: now)
    today = timezone.localdate()
    assert today == now.date() + timedelta(days=1)
    approval = accept(record(people), people["approver"])
    client.force_login(people["auditor"])
    dashboard = client.get(AUDITOR)
    (item,) = section(dashboard, "intended-use").items
    assert item.when == today
    shown = calendar(today, "M j, Y")
    assert shown in dashboard.content.decode()
    listed = page(client, "use_list")
    assert listed.count(shown) >= 2
    assert f"accepted on {dateformat.format(today, 'M j, Y')}." in listed
    assert when(approval.accepted_at) in client.get(item.url).content.decode()

    done = today - timedelta(days=4)
    exercise = rehearse(people["admin"], performed_on=done)
    attach(people["admin"], exercise)
    client.force_login(people["author"])
    approval_form = page(client, "rehearsal_accept", exercise.pk)
    assert str(done) in approval_form and dateformat.format(done, "M j, Y") not in approval_form
    exercise = accept_rehearsal(exercise, people["author"])
    client.force_login(people["admin"])
    dashboard = client.get(reverse("quality:admin_dashboard"))
    (accepted,) = section(dashboard, "rehearsals").items
    assert accepted.when == done
    for html in (
        dashboard.content.decode(),
        page(client, "rehearsal_list"),
        client.get(accepted.url).content.decode(),
    ):
        assert calendar(done, "M j, Y") in html
    approval.refresh_from_db()
    assert approval.accepted_at == now
    assert exercise.performed_on == done
