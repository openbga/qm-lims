"""Typed dashboard and reminder dates keep the filters and evidence they describe."""

from datetime import date, timedelta
from unittest.mock import patch

import pytest
from django.test import SimpleTestCase
from django.urls import reverse
from django.utils import dateformat, timezone, translation
from django.utils.translation import trans_real

from accounts.inactivity import change_threshold
from core.models import AuditEvent, ElectronicSignature
from core.services import set_pin
from laboratory.tests.helpers import PASSWORD, PIN, accept_new_calibration, make_equipment
from monitoring.schedules import Period
from planning import reminders
from planning.forms import ReminderFilterForm
from quality.reviewer_dashboard import _days
from tests.receipts import on_site_receipt
from tests.test_lot_dates import put
from tests.test_lot_receipt import approved_rules, receive

from .conftest import login


def test_schedule_reminder_days_are_inclusive_without_changing_the_record_label(settings):
    settings.DISPLAY_DATE_FORMAT = "month-day-year"
    start = date(2024, 2, 29)
    one = Period(start, date(2024, 3, 1), "due")
    two = Period(start, date(2024, 3, 2), "due")
    assert reminders._period(one) == "Feb 29, 2024"
    assert reminders._period(two) == "Feb 29, 2024 to Mar 1, 2024"
    assert one.label == "2024-02-29" and two.label == "2024-02-29 to 2024-03-01"


def test_grouped_ages_never_change_the_urgency_or_plural(settings):
    settings.DISPLAY_NUMBER_FORMAT = "grouped-point"
    today = date(2026, 3, 1)
    assert _days(1) == "1 day"
    assert _days(1234) == "1,234 days"
    assert reminders._status(today - timedelta(days=1234), today) == (
        "Overdue by 1,234 days",
        "danger",
    )
    assert reminders._status(today - timedelta(days=1), today) == ("Overdue by 1 day", "danger")
    assert reminders._status(today, today) == ("Due today", "warning")
    assert reminders._status(today + timedelta(days=1), today) == ("Due in 1 day", "warning")
    assert reminders._status(today + timedelta(days=7), today) == ("Due in 7 days", "warning")
    assert reminders._status(today + timedelta(days=8), today) == ("Due in 8 days", "neutral")
    assert reminders._expires_in(1) == "Expires in 1 day"


def test_reminder_messages_use_context_and_raw_plurals_at_render_time(settings, monkeypatch):
    settings.DISPLAY_NUMBER_FORMAT = "grouped-comma"
    # Sentinels in memory only. The choice labels were declared before activation.
    catalog = trans_real.DjangoTranslation("en-us")
    key = "Planning reminder\x04Overdue by %(days)s day"
    catalog._catalog[key, 0] = "SYN-ONE %(days)s"
    catalog._catalog[key, 1] = "SYN-MANY %(days)s"
    catalog._catalog["Planning reminder kind\x04Calibration"] = "SYN-KIND"
    catalog._catalog["Reminder filter\x04Calibrations"] = "SYN-FILTER"
    catalog._catalog["Reminder window\x04Today"] = "SYN-TODAY"
    monkeypatch.setitem(trans_real._translations, "xx", catalog)
    today = date(2026, 3, 1)
    with translation.override("xx"):
        one = reminders._status(today - timedelta(days=1), today)
        many = reminders._status(today - timedelta(days=1234), today)
        assert one == ("SYN-ONE 1", "danger") and many == ("SYN-MANY 1.234", "danger")
        assert str(reminders.KINDS["calibration"]) == "SYN-KIND"
        filters = ReminderFilterForm({"kind": "calibration", "within": "0"})
        assert filters.is_valid() and filters.cleaned_data == {"kind": "calibration", "within": 0}
        SimpleTestCase().assertInHTML(
            '<option value="calibration" selected>SYN-FILTER</option>', str(filters["kind"])
        )
        SimpleTestCase().assertInHTML(
            '<option value="0" selected>SYN-TODAY</option>', str(filters["within"])
        )
    assert str(reminders.KINDS["calibration"]) == "Calibration"


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("plain_static")
def test_reminders_keep_due_order_links_signatures_and_role_limits(client, settings, people):
    late = make_equipment(people, "SYN-10000", ready=False, requires_qualification=False)
    early = make_equipment(people, "SYN-20000", ready=False, requires_qualification=False)
    later = accept_new_calibration(people, late, days_valid=10)
    sooner = accept_new_calibration(people, early, days_valid=1)
    login(client, people["analyst"])
    url = reverse("planning:reminders")
    params = {"kind": "calibration", "within": "14"}
    original = client.get(url, params)
    signatures = list(ElectronicSignature.objects.order_by("pk").values())
    assert signatures
    settings.DISPLAY_DATE_FORMAT = "month-day-year"
    settings.DISPLAY_NUMBER_FORMAT = "grouped-point"
    result = client.get(url, params)
    assert result.status_code == 200
    rows = list(result.context["page_obj"])
    assert [r.on for r in rows] == [sooner.due_date, later.due_date]
    assert [(r.on, r.label, r.href, r.status, r.tone) for r in rows] == [
        (r.on, r.label, r.href, r.status, r.tone) for r in original.context["page_obj"]
    ]
    html = result.content.decode()
    assert "What falls due by " + dateformat.format(result.context["until"], "M j, Y") in html
    assert 'value="periodic_review"' not in html
    for row in rows:
        day = dateformat.format(row.on, "M j, Y")
        assert row.detail == f"Calibration valid until {day}"
        assert f">{day}</td>" in html and f'href="{row.href}"' in html
    assert all(
        r.kind != "periodic_review"
        for r in client.get(url, {"kind": "periodic_review"}).context["page_obj"]
    )
    assert list(ElectronicSignature.objects.order_by("pk").values()) == signatures
    login(client, people["quality"])
    assert 'value="periodic_review"' in client.get(url).content.decode()


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("plain_static")
def test_expired_notice_uses_the_unformatted_count_for_plurals(client, people, settings):
    settings.DISPLAY_NUMBER_FORMAT = "grouped-comma"
    login(client, people["analyst"])
    with patch.object(reminders, "expired_reagents") as lots:
        for count, phrase in (
            (1, "1 released reagent or standard lot is past its last day of use."),
            (1234, "1.234 released reagent or standard lots are past their last day of use."),
        ):
            lots.return_value.count.return_value = count
            html = client.get(reverse("planning:reminders"), {"kind": "reagent"}).content.decode()
            assert phrase in html
            assert f'href="{reverse("laboratory:reagent_list")}?status=expired"' in html


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("plain_static")
def test_dates_in_a_quality_queue_and_its_lot_list_keep_the_same_evidence(client, settings, people):
    today = timezone.localdate()
    receipt = today - timedelta(days=60)
    retest = today - timedelta(days=5)
    expiry = today + timedelta(days=60)
    lot = receive(
        people, approved_rules(people), on_site_receipt(received_on=receipt), number="SYN-10000.00"
    )
    put(people, lot, retest_on=retest, expiry_on=expiry)
    evidence = AuditEvent.objects.get(action="lot.dates_recorded")
    login(client, people["quality"])
    settings.DISPLAY_DATE_FORMAT = "day-month-year"
    settings.DISPLAY_NUMBER_FORMAT = "grouped-comma"
    html = client.get(reverse("quality:quality_dashboard")).content.decode()
    assert f'href="{reverse("quality:lot_list")}?dates=retest_due"' in html
    assert (
        f'<time datetime="{retest.isoformat()}">{dateformat.format(retest, "j M Y")}</time>' in html
    )
    listed = client.get(reverse("quality:lot_list"), {"dates": "retest_due"})
    assert [found.pk for found in listed.context["page_obj"]] == [lot.pk]
    html = listed.content.decode()
    assert "SYN-10000.00" in html
    for day in (receipt, retest, expiry):
        assert (
            f'<time datetime="{day.isoformat()}">{dateformat.format(day, "j M Y")}</time>' in html
        )
    evidence.refresh_from_db()
    assert evidence.after["retest_on"] == retest.isoformat()
    assert evidence.after["expiry_on"] == expiry.isoformat()


@pytest.mark.django_db(transaction=True)
@pytest.mark.usefixtures("plain_static")
def test_admin_threshold_note_groups_days_without_changing_the_signed_policy(
    client, people, settings
):
    admin = people["admin"]
    set_pin(actor=admin, pin=PIN, password=PASSWORD)
    change_threshold(
        actor=admin, pin=PIN, expected_revision=1, days=1234, reason="Synthetic policy"
    )
    login(client, admin)
    settings.DISPLAY_NUMBER_FORMAT = "grouped-point"
    html = client.get(reverse("quality:admin_dashboard")).content.decode()
    assert "Inactivity threshold: 1,234 days." in html
    signature = ElectronicSignature.objects.get(meaning="inactivity_threshold_changed")
    assert signature.audit_event.after["days"] == 1234
