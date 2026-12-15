"""Historical investigation and calibration measures use the same evidence as their lists."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch
from zoneinfo import ZoneInfo

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from analytical.models import Investigation
from core.services import sign_transition
from laboratory import services as laboratory
from laboratory.tests.helpers import PIN, accept_new_calibration, make_equipment
from planning import figures
from planning.models import Waiting
from tests.overview_counts import listed

from .conftest import lot_tests
from .test_figures import record, submit, url
from .test_quality_dashboard import set_threshold
from .test_quality_figures import PAGE, check_count_links, values

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("plain_static")]
LISTS = ("investigation_figures", "calibration_figures")
DAY = timedelta(days=1)


def at(instant):
    return patch("django.utils.timezone.now", return_value=instant)


def opened(people, key, when):
    with at(when):
        test = lot_tests(people, key, codes=("identity",))["identity"]
        record(people, test, "1.30")
        return submit(people, test)[1]


def conclude(people, case, when, outcome="confirmed"):
    # Use the signature contract to isolate the reporting period from investigation gates.
    def apply(locked):
        locked.phase = Investigation.Phase.CLOSED
        locked.outcome = outcome
        locked.closed_at = timezone.now()
        locked.conclusion = "Synthetic closure"
        if outcome == "confirmed":
            locked.nonconformance = {"kind": "not_needed", "reason": "Synthetic case"}

    with at(when):
        sign_transition(
            actor=people["quality"],
            pin=PIN,
            obj=case,
            expected_revision=case.revision,
            meaning="concluded",
            reason="Synthetic conclusion for the monthly figures",
            permission="quality",
            apply=apply,
        )


def get(client, start, end):
    response = client.get(url(PAGE, start=start, end=end))
    assert response.status_code == 200
    return response


def test_investigations_follow_local_conclusions_and_historical_thresholds(client, people):
    client.force_login(people["quality"])
    with timezone.override(ZoneInfo("America/New_York")):
        first = date(2026, 3, 1)
        start, stop = figures.period_bounds(first, first + 9 * DAY)
        before = opened(people, "SYN-CROSSING", start - 9 * DAY)
        longer = opened(people, "SYN-LONG", start - 6 * DAY)
        on_boundary = opened(people, "SYN-BOUNDARY", start + 6 * DAY)
        after = opened(people, "SYN-AFTER", stop)
        with at(start - 2 * DAY):
            set_threshold(people, Waiting.INVESTIGATION, 20)
        with at(start + 5 * DAY):
            set_threshold(people, Waiting.INVESTIGATION, 3)
        with at(stop):
            set_threshold(people, Waiting.INVESTIGATION, None)
        conclude(people, before, stop, "invalidated")
        conclude(people, longer, start)
        short = opened(people, "SYN-SHORT", start + 8 * DAY)
        conclude(people, short, stop - timedelta(microseconds=1), "invalidated")

        page = get(client, first, first + 9 * DAY)
        current, previous = values(page)
        assert (current["concluded"], current["case_confirmed"], current["case_invalidated"]) == (
            2,
            1,
            1,
        )
        assert (current["case_median"], current["case_ninth"]) == (Decimal("3.5"), 6)
        assert current["threshold"] == 3 and current["beyond"] == 1
        assert previous["threshold"] == 20 and previous["beyond"] == 0
        check_count_links(client, page)
        overdue = client.get(url(LISTS[0], start=first, end=first + 9 * DAY, result="beyond"))
        assert [row.pk for row in overdue.context["page_obj"]] == [before.pk]
        assert on_boundary.pk != before.pk and after.pk != before.pk
        assert "Still open" in overdue.content.decode()
        next_day = get(client, first + 10 * DAY, first + 10 * DAY)
        assert values(next_day)[0]["case_invalidated"] == 1
        assert values(next_day)[0]["beyond"] is None
        assert "No threshold" in next_day.content.decode()
        assert (
            listed(client.get(url(LISTS[0], start=first, end=first + 10 * DAY, result="beyond")))
            == 0
        )
        assert not any(
            cell["url"]
            for row in next_day.context["summary"]
            if "threshold" in row["label"]
            for cell in row["cells"][:1]
        )
        assert values(get(client, first - 30 * DAY, first - 20 * DAY))[0]["beyond"] is None


def test_calibration_uses_last_valid_day_and_service_history(client, people):
    client.force_login(people["auditor"])
    due = datetime(2026, 5, 1, 14, tzinfo=UTC)

    def equipment(key):
        with at(due - 12 * DAY):
            asset = make_equipment(people, key, ready=False, requires_qualification=False)
            accept_new_calibration(people, asset, days_valid=12, performed_hours_ago=0)
            return asset

    def take_out(asset, when):
        with at(when):
            laboratory.take_out_of_service(
                actor=people["analyst"], equipment=asset, reason="Repair"
            )

    with at(due - 20 * DAY):
        unused = make_equipment(people, "NEVER", ready=False)
        retired = make_equipment(people, "RETIRED", ready=False)
    take_out(retired, due - 18 * DAY)
    with at(due - 8 * DAY):
        accept_new_calibration(people, retired, days_valid=8)
    timely, late = equipment("TIMELY"), equipment("LATE")
    early_stop, late_stop = equipment("STOP"), equipment("TOO-LATE")
    pending = equipment("UNREVIEWED")
    failed = equipment("FAILED")
    with at(due):
        accept_new_calibration(people, timely)
        accept_new_calibration(people, pending, accept=False)
        accept_new_calibration(people, failed, outcome="fail")
    with at(due + DAY):
        accept_new_calibration(people, late)
        accept_new_calibration(people, failed)
    take_out(early_stop, due - DAY)
    take_out(late_stop, due + DAY)
    page = get(client, due.date(), due.date())
    current = values(page)[0]
    assert current["calibrations"] == 6
    assert current["calibrated"] == 3
    assert current["calibration_share"] == 50
    check_count_links(client, page)
    for result, keys in (
        ("on_time", {timely.pk, early_stop.pk, failed.pk}),
        ("missed", {late.pk, late_stop.pk, pending.pk}),
    ):
        response = client.get(url(LISTS[1], start=due.date(), end=due.date(), result=result))
        assert {c.equipment_id for c in response.context["page_obj"]} == keys
        assert unused.asset_id not in response.content.decode()
        assert retired.asset_id not in response.content.decode()
    assert (
        b"Out of service"
        in client.get(url(LISTS[1], start=due.date(), end=due.date(), result="on_time")).content
    )


def test_passes_performed_together_follow_the_equipment_order(client, people):
    from laboratory.eligibility import latest_calibration
    from planning.reminders import reminders

    client.force_login(people["auditor"])
    instant = datetime(2026, 4, 21, 15, tzinfo=UTC)
    with at(instant):
        asset = make_equipment(people, "SYN-SAME-TIME", ready=False, requires_qualification=False)
        first = accept_new_calibration(people, asset, days_valid=10, performed_hours_ago=0)
        second = accept_new_calibration(people, asset, days_valid=41, performed_hours_ago=0)
        pending = accept_new_calibration(people, asset, performed_hours_ago=0, accept=False)
    assert first.performed_at == second.performed_at == pending.performed_at
    assert first.pk < second.pk < pending.pk
    with at(instant + 45 * DAY):
        asset.refresh_from_db()
        assert latest_calibration(asset) == second
        due = reminders(timezone.localdate(), 0, kind="calibration")
        assert [row.on for row in due] == [second.due_date]
        page = get(client, first.due_date, second.due_date)
        totals = values(page)[0]
        assert totals["calibrations"] == 2
        assert totals["calibrated"] == totals["missed"] == 1
        assert [m["measures"]["calibrated"] for m in page.context["months"]] == [1, 0]
        check_count_links(client, page)
        for result, expected in (("on_time", first), ("missed", second)):
            response = client.get(
                url(LISTS[1], start=first.due_date, end=second.due_date, result=result)
            )
            (record,) = response.context["page_obj"]
            assert record.pk == expected.pk
            assert record.renewed_on == (instant.date() if expected == first else None)


def test_only_the_current_pass_at_return_contributes_a_deadline(client, people):
    client.force_login(people["quality"])
    due = datetime(2026, 5, 1, 14, tzinfo=UTC)
    with at(due - 24 * DAY):
        equipment = make_equipment(people, "REPAIRED", ready=False, requires_qualification=False)
        laboratory.take_out_of_service(
            actor=people["analyst"], equipment=equipment, reason="Synthetic repair"
        )
    with at(due - 16 * DAY):
        superseded = accept_new_calibration(people, equipment, days_valid=16)
    with at(due - 11 * DAY):
        current = accept_new_calibration(people, equipment, days_valid=11)
    with at(due - 6 * DAY):
        equipment.refresh_from_db()
        laboratory.return_to_service(
            actor=people["quality"],
            pin=PIN,
            equipment=equipment,
            expected_revision=equipment.revision,
            impact_assessment="Synthetic return after independent review",
        )
    with at(due - DAY):
        # A renewal after the return meets the deadline without removing it.
        accept_new_calibration(people, equipment)

    page = get(client, due.date(), due.date())
    totals = values(page)[0]
    assert totals["calibrations"] == totals["calibrated"] == 1
    check_count_links(client, page)
    response = client.get(url(LISTS[1], start=due.date(), end=due.date()))
    assert [row.pk for row in response.context["page_obj"]] == [current.pk]
    assert superseded.pk != current.pk


@pytest.mark.parametrize(
    ("accepted", "change", "covered"),
    [
        pytest.param(-12, None, True, id="before-return"),
        pytest.param(-5, None, True, id="after-return"),
        pytest.param(0, None, True, id="last-valid-day"),
        pytest.param(1, None, False, id="expired-at-acceptance"),
        pytest.param(-5, "renewed", False, id="superseded-before-acceptance"),
        pytest.param(1, "renewed", False, id="superseded-and-expired"),
        pytest.param(-5, "removed", False, id="never-returned-after-acceptance"),
        pytest.param(-5, "returned", True, id="second-return-after-acceptance"),
    ],
)
@timezone.override(ZoneInfo("Australia/Sydney"))
def test_maintenance_pass_must_have_covered_equipment_in_service(
    client, people, accepted, change, covered
):
    from laboratory.eligibility import equipment_eligibility

    client.force_login(people["auditor"])
    # Local midnight falls on the preceding UTC day.
    due = datetime(2026, 4, 20, 14, tzinfo=UTC)
    with at(due - 18 * DAY):
        equipment = make_equipment(people, "SYN-LATE", ready=False, requires_qualification=False)
        laboratory.take_out_of_service(
            actor=people["analyst"], equipment=equipment, reason="Synthetic repair"
        )
    with at(due - 16 * DAY):
        earlier = accept_new_calibration(people, equipment)
    with at(due - 14 * DAY):
        candidate = accept_new_calibration(people, equipment, days_valid=14, accept=False)

    def accept():
        with at(due + accepted * DAY):
            laboratory.accept_calibration(
                actor=people["reviewer"],
                pin=PIN,
                calibration=candidate,
                expected_revision=candidate.revision,
                reason="Independent review",
            )

    def return_equipment():
        equipment.refresh_from_db()
        return laboratory.return_to_service(
            actor=people["quality"],
            pin=PIN,
            equipment=equipment,
            expected_revision=equipment.revision,
            impact_assessment="Synthetic return to service",
        )

    if accepted < -10:
        accept()
    with at(due - 10 * DAY):
        equipment = return_equipment()
        active = candidate if accepted < -10 else earlier
        assert equipment_eligibility(equipment).evidence["calibration"] == active.pk
    if change:
        with at(due - 7 * DAY):
            if change == "renewed":
                accept_new_calibration(people, equipment)
            else:
                equipment = laboratory.take_out_of_service(
                    actor=people["analyst"], equipment=equipment, reason="Second repair"
                )
    if accepted >= -10:
        accept()
    check_day = max(accepted, -10)
    if change == "returned":
        check_day = -3
        with at(due + check_day * DAY):
            equipment = return_equipment()
    with at(due + check_day * DAY):
        evidence = equipment_eligibility(equipment)
        assert (evidence.ok and evidence.evidence["calibration"] == candidate.pk) is covered
    with at(due + 2 * DAY):
        page = get(client, candidate.due_date, candidate.due_date)
        totals = values(page)[0]
        # An outage before acceptance cannot meet this deadline.
        assert totals["calibrations"] == totals["missed"] == int(covered)
        monthly = next(row for row in page.context["monthly_rows"] if row["key"] == "calibrations")
        (cell,) = monthly["cells"]
        assert cell["value"] == int(covered)
        records = client.get(cell["url"]).context["page_obj"]
        assert [row.pk for row in records] == ([candidate.pk] if covered else [])


def test_months_clip_partial_periods_keep_gaps_and_match_all_links(client, people):
    client.force_login(people["reviewer"])
    with timezone.override(ZoneInfo("America/New_York")):
        start, end = date(2026, 2, 26), date(2026, 5, 2)
        midnight = datetime(2026, 3, 1, 5, tzinfo=UTC)
        for index, when in enumerate(
            [midnight - timedelta(seconds=1), midnight, datetime(2026, 5, 2, 3, tzinfo=UTC)]
        ):
            case = opened(people, f"SYN-MONTH-{index}", when - DAY)
            conclude(people, case, when)
        page = get(client, start, end)
        months = page.context["months"]
        assert [(m["start"], m["end"]) for m in months] == [
            (start, date(2026, 2, 28)),
            (date(2026, 3, 1), date(2026, 3, 31)),
            (date(2026, 4, 1), date(2026, 4, 30)),
            (date(2026, 5, 1), end),
        ]
        assert [m["measures"]["concluded"] for m in months] == [1, 1, 0, 1]
        for month in months:
            assert values(get(client, month["start"], month["end"]))[0] == month["measures"]
        for row in page.context["monthly_rows"]:
            for cell in row["cells"]:
                if cell["url"]:
                    assert listed(client.get(cell["url"])) == cell["value"]
        median = next(r for r in page.context["monthly_rows"] if r["key"] == "case_median")
        assert median["chart"]["path"].count("M") == 2
        assert len(median["chart"]["markers"]) == 3
        assert b"Monthly trends" in page.content


def test_measure_lists_require_roles_and_reject_bad_filters(client, people, django_user_model):
    for name in LISTS:
        assert client.get(url(name)).status_code == 302
        for who in ("admin", "reviewer", "auditor", "quality"):
            client.force_login(people[who])
            assert client.get(url(name)).status_code == 200
            for query in ({"result": "bad"}, {"start": "bad"}, {"end": "9999-12-31"}):
                bad = client.get(url(name, **query))
                assert bad.context["invalid"] and listed(bad) == 0
        client.force_login(people["analyst"])
        assert client.get(url(name)).status_code == 403
        client.force_login(
            django_user_model.objects.create_user("unassigned-" + name, is_superuser=True)
        )
        assert client.get(url(name)).status_code == 403
        client.logout()


def test_measures_take_fixed_queries_for_one_day_or_thirteen_months(client, people):
    client.force_login(people["admin"])
    now = timezone.now()
    today = timezone.localdate(now)

    def read(name, length):
        with CaptureQueriesContext(connection) as queries:
            response = client.get(url(name, start=today - length * DAY, end=today))
        assert response.status_code == 200
        return len(queries)

    for name in (PAGE, *LISTS):
        read(name, 0)
    expected = {name: read(name, 0) for name in (PAGE, *LISTS)}
    for index in range(4):
        case = opened(people, f"SYN-COST-{index}", now - DAY)
        conclude(people, case, now)
        accept_new_calibration(
            people, make_equipment(people, f"COST-{index}", ready=False), days_valid=0
        )
    for name in (PAGE, *LISTS):
        assert read(name, 0) == read(name, 365) == expected[name]
    assert len(client.get(reverse("planning:quality_figures")).context["months"]) <= 3


def test_investigation_waits_never_forecast_a_future_threshold_crossing(client, people):
    client.force_login(people["reviewer"])
    today = timezone.localdate()
    opened(people, "SYN-NO-FORECAST", timezone.now() - DAY)
    set_threshold(people, Waiting.INVESTIGATION, 2)
    end = today + 5 * DAY
    page = get(client, today, end)
    assert values(page)[0]["beyond"] is None
    assert b"Period not ended" in page.content
    assert listed(client.get(url(LISTS[0], start=today, end=end, result="beyond"))) == 0


def test_calibration_paging_preserves_order_count_and_last_page_fallback(client, people):
    client.force_login(people["quality"])
    today = timezone.localdate()
    equipment = make_equipment(people, "SYN-DEADLINES", ready=False)
    for index in range(27):
        accept_new_calibration(people, equipment, days_valid=0, performed_hours_ago=index + 1)
    first = client.get(url(LISTS[1], start=today, end=today))
    second = client.get(url(LISTS[1], start=today, end=today, page=2))
    last = client.get(url(LISTS[1], start=today, end=today, page=999))
    assert all(listed(response) == 27 for response in (first, second, last))
    assert list(second.context["page_obj"]) == list(last.context["page_obj"])
    rows = list(first.context["page_obj"]) + list(second.context["page_obj"])
    assert [row.pk for row in rows] == list(
        equipment.calibrations.order_by("pk").values_list("pk", flat=True)
    )


def test_scenario_notice_covers_a_threshold_used_only_in_monthly_values(client, people):
    from core.demo_laboratory.context import Context
    from core.demo_laboratory.history import _scenario_day
    from planning.models import Threshold

    client.force_login(people["quality"])
    with at(datetime(2026, 5, 1, 12, tzinfo=UTC)):
        ctx = Context(people=people, pins={}, now=timezone.now())
        set_threshold(people, Waiting.INVESTIGATION, 7)
        change = Threshold.objects.get(queue=Waiting.INVESTIGATION)
        _scenario_day(ctx, change, -10, actor=people["quality"])
    with at(datetime(2026, 5, 10, 12, tzinfo=UTC)):
        set_threshold(people, Waiting.INVESTIGATION, 4)

    page = get(client, date(2026, 4, 1), date(2026, 5, 31))
    assert not any(period["has_demo"] for period in values(page))
    months = page.context["months"]
    assert [m["measures"]["threshold"] for m in months] == [7, 4]
    assert [m["measures"]["has_demo"] for m in months] == [True, False]
    assert b"This comparison includes synthetic scenario days." in page.content


def test_monthly_record_lists_show_local_calendar_days_but_filter_on_iso_days(
    client, people, settings
):
    settings.DISPLAY_DATE_FORMAT = "month-day-year"
    client.force_login(people["quality"])
    first_day = date(2026, 2, 1)
    last_day = date(2026, 2, 4)
    instant = datetime(2026, 1, 31, 18, 45, tzinfo=UTC)
    with timezone.override(ZoneInfo("Asia/Kathmandu")):
        with at(instant):
            equipment = make_equipment(people, "SYN-CALENDAR", ready=False)
            reading = accept_new_calibration(people, equipment, days_valid=3, performed_hours_ago=0)
        case = opened(people, "SYN-DATES", instant)
        conclude(people, case, instant + 3 * DAY)
        with at(instant + 4 * DAY):
            overview = get(client, first_day, last_day)
            rows = {row["key"]: row["cells"][0] for row in overview.context["monthly_rows"]}
            for key in ("concluded", "calibrations"):
                assert rows[key]["value"] == 1
                link = rows[key]["url"]
                assert "start=2026-02-01" in link and "end=2026-02-04" in link
                response = client.get(link)
                assert response.status_code == 200
                table = response.content.decode().split("<tbody>")[1].split("</tbody>")[0]
                assert "Feb 1, 2026" in table and "Feb 4, 2026" in table
                assert "Jan 31, 2026" not in table
        reading.refresh_from_db()
        assert reading.performed_at == instant
