"""Screen and CSV renderings of the same underlying Planning records."""

from datetime import UTC, timedelta
from decimal import Decimal
from html import escape

import pytest
from django.test import override_settings
from django.utils import dateformat, timezone

from core.models import AuditEvent, ElectronicSignature
from laboratory.tests.helpers import accept_new_calibration, make_equipment
from planning import figures, services, views
from planning.models import Plan

from .conftest import login, lot_tests
from .test_figures import csv_rows, done, record, submit, url
from .test_quality_figures import received, sign_lot

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("plain_static")]


def csv_export(client, **filters):
    download = client.get(url("reviewed", export="csv", **filters))
    assert download.status_code == 200 and download.streaming
    return download["Content-Disposition"], b"".join(download.streaming_content)


@override_settings(TIME_ZONE="UTC", DISPLAY_DATE_FORMAT="iso", DISPLAY_NUMBER_FORMAT="plain")
def test_display_settings_preserve_filters_sort_csv_and_review_signatures(client, people, settings):
    today = timezone.localdate()
    assigned = timezone.now() - timedelta(days=1234)
    older = lot_tests(
        people, "SYN-1000000", codes=("identity",), assigned_at=assigned, material="10000.00"
    )["identity"]
    services.plan_tests(
        actor=people["quality"], token=services.selection_token([older]), due_on=assigned.date()
    )
    done(people, older)
    newer = lot_tests(people, "SYN-2000000", codes=("identity",))["identity"]
    done(people, newer)
    login(client, people["reviewer"])
    filters = {"start": today, "end": today, "sort": "-turnaround"}
    before = csv_export(client, **filters)
    signatures = list(ElectronicSignature.objects.order_by("id").values())
    audit = AuditEvent.objects.count()
    page = client.get(url("figures", start=today, end=today, by="material"))
    assert f"from {today} to {today}" in page.content.decode()
    assert b"1234.0" in page.content and b"617.0" in page.content

    settings.DISPLAY_DATE_FORMAT = "day-month-year"
    settings.DISPLAY_NUMBER_FORMAT = "grouped-comma"
    page = client.get(url("figures", start=today, end=today, by="material"))
    html = page.content.decode()
    shown = dateformat.format(today, "j M Y")
    assert f"from {shown} to {shown}" in html
    assert f'name="start" value="{today}"' in html
    assert "1.234,0" in html and "617,0" in html and "10000.00" in html
    assert page.context["totals"]["median"] == Decimal("617.0")
    group = next(row for row in page.context["group_rows"] if row["name"] == "10000.00")
    link = group["reviewed"][1]
    assert f"start={today}" in link and "material=10000.00" in link
    assert escape(link) in html and client.get(link).context["rows"][0]["test"].pk == older.pk

    reviewed = client.get(url("reviewed", **filters))
    rows = reviewed.context["rows"]
    assert [row["test"].pk for row in rows] == [older.pk, newer.pk]
    text = reviewed.content.decode()
    assert "1.234 days" in text and "Late by 1.234 days" in text
    assert "assigned " + dateformat.format(assigned.date(), "j M Y") in text
    assert f'name="end" value="{today}"' in text
    assert f"from {shown} to {shown}" in text
    assert csv_export(client, **filters) == before
    assert f"reviewed-tests-{today}-{today}.csv" in before[0]
    assert b",1234," in before[1] and assigned.date().isoformat().encode() in before[1]
    assert list(ElectronicSignature.objects.order_by("id").values()) == signatures
    assert AuditEvent.objects.count() == audit


@override_settings(DISPLAY_DATE_FORMAT="month-day-year", DISPLAY_NUMBER_FORMAT="grouped-point")
def test_quality_periods_and_both_drilldowns_keep_source_identifiers_and_zero(client, people):
    now = timezone.now()
    today = timezone.localdate(now)
    failed = lot_tests(people, "SYN-OOS-10000", codes=("identity",))["identity"]
    record(people, failed, "1.30")
    submit(people, failed)
    for n in (1234, 1235):
        lot = received(people, failed.lot.rules, f"SYN-LOT-{n}", now, today - timedelta(days=n))
        sign_lot(people, lot, now, "rejected")
    login(client, people["auditor"])
    page = client.get(url("quality_figures", start=today, end=today))
    text = page.content.decode()
    shown = dateformat.format(today, "M j, Y")
    assert f"{shown} to {shown}" in text
    assert "1,234.5" in text and "1,235" in text and "0%" in text
    assert 'aria-label="No value"' in text
    assert 'aria-label="Lots decided, Selected period 2">2</a>' in text
    lots = client.get(url("decided_lots", start=today, end=today, sort="-time"))
    assert [row.qc_days for row in lots.context["page_obj"]] == [1235, 1234]
    text = lots.content.decode()
    assert "SYN-LOT-1235" in text and "1,235" in text
    assert dateformat.format(today - timedelta(days=1235), "M j, Y") in text
    assert f"{shown} to {shown}" in text and f"start={today}" in text
    failures = client.get(url("oos_results", start=today, end=today))
    assert failures.context["page_obj"].paginator.count == 1
    text = failures.content.decode()
    assert f"{shown} to {shown}" in text and "SYN-OOS-10000" in text
    assert text.count(shown) >= 3


@override_settings(DISPLAY_DATE_FORMAT="day-month-year", DISPLAY_NUMBER_FORMAT="grouped-comma")
def test_work_dates_and_the_plan_input_keep_distinct_formats(client, people):
    today = timezone.localdate()
    due = today + timedelta(days=1234)
    equipment = make_equipment(people, "SYN-100000", ready=False, requires_qualification=False)
    accept_new_calibration(people, equipment, days_valid=3)
    test = lot_tests(people, "SYN-WORK-1234", codes=("identity",))["identity"]
    services.plan_tests(
        actor=people["reviewer"],
        token=services.selection_token([test]),
        due_on=due,
        equipment=equipment,
    )
    login(client, people["quality"])
    shown = dateformat.format(due, "j M Y")
    work = client.get(url("work_list", sort="assigned"))
    assert dateformat.format(today, "j M Y") in work.content.decode()
    assert shown in work.content.decode() and b"Due in 1.234 days" in work.content
    load = client.get(url("workload")).content.decode()
    assert shown in load and "SYN-100000" in load
    assert dateformat.format(today + timedelta(days=3), "j M Y") in load
    plan = client.get(url("plan", test=test.pk))
    assert shown in plan.content.decode() and b"Due in 1.234 days" in plan.content
    new_day = due + timedelta(days=1)
    response = client.post(
        url("plan"),
        {
            "token": plan.context["form"].initial["token"],
            "due_on": new_day.isoformat(),
            "reason": "Synthetic schedule",
        },
    )
    assert response.status_code == 302
    assert Plan.objects.get(test=test).due_on == new_day
    assert dateformat.format(new_day, "j M Y") in client.get(url("work_list")).content.decode()


@override_settings(DISPLAY_NUMBER_FORMAT="grouped-comma")
def test_large_counts_agree_in_the_link_text_accessible_name_and_share(client, people, monkeypatch):
    # Exercise display of large counts without creating a thousand unrelated lot records.
    today = timezone.localdate()
    periods = figures.quality_periods

    def large_periods(windows):
        rows = periods(windows)
        # The selected day and its single month have the same cohort.
        assert windows[0] == windows[2] == (today, today)
        for row in (rows[0], rows[2]):
            row.update(decided=1234, released=1234, released_share=Decimal("100"))
        return rows

    monkeypatch.setattr(figures, "quality_periods", large_periods)
    login(client, people["quality"])
    html = client.get(url("quality_figures", start=today, end=today)).content.decode()
    assert 'aria-label="Lots decided, Selected period 1.234">1.234</a>' in html
    assert 'aria-label="Lots decided, Previous period 0">0</a>' in html
    assert f'aria-label="Lots decided, {today:%Y-%m} 1.234">1.234</a>' in html
    assert f"{today:%Y-%m} · 1.234" in html
    totals = dict.fromkeys(views.COUNTS, 0)
    totals.update(reviewed=1234, with_due=1234, on_time=617)
    summary = views._summary(totals, {})
    on_time = next(row for row in summary if row["label"] == "Reviewed on time")
    assert on_time["share"] == "50% of 1.234 with a due date"
    assert on_time["count"] == 617


@override_settings(TIME_ZONE="Asia/Kathmandu", DISPLAY_DATE_FORMAT="month-day-year")
def test_assignment_day_stays_the_laboratory_day_on_the_work_list_review_and_csv(client, people):
    # 18:20 UTC is 00:05 on the following calendar day in Kathmandu.
    moment = timezone.now().astimezone(UTC).replace(hour=18, minute=20) - timedelta(days=2)
    assigned = moment.date() + timedelta(days=1)
    shown = dateformat.format(assigned, "M j, Y")
    test = lot_tests(people, "SYN-MIDNIGHT", codes=("identity",), assigned_at=moment)["identity"]
    login(client, people["auditor"])
    work = client.get(url("work_list"))
    assert work.context["rows"][0]["test"].assigned_on == assigned
    assert shown in work.content.decode()
    done(people, test)
    reviewed = client.get(url("reviewed"))
    assert "assigned " + shown in reviewed.content.decode()
    header, line = csv_rows(client.get(url("reviewed", export="csv")))
    assert line[header.index("Assigned on")] == assigned.isoformat()
