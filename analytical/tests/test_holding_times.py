"""Sample holding times of tests (analytical.holding): the deadline from sampling, the start of
testing recorded or read from the first replicate or plate set, the review held after a late
start until quality accepts it, and who may record and sign what. Uses the synthetic fixture
provider and bench, with a synthetic holding-time source (see conftest)."""

import re
from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, connection, transaction
from django.urls import reverse
from django.utils import timezone

from analytical import fixtures, holding, services
from analytical.models import AnalyticalTest, LateStartAcceptance, StartOfTesting
from core import holding as core_holding
from core.models import AuditEvent, ElectronicSignature
from quality.services import add_sample

from .conftest import PIN, fresh, login, record, review, start, submit

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("plain_static")]

DAY = {"hours": 24, "condition": "2-8 °C"}


@pytest.fixture(autouse=True)
def holding_source(settings):
    settings.ANALYTICAL_HOLDING_TIMES = "analytical.fixtures.SyntheticHoldingTimes"
    fixtures.SyntheticHoldingTimes.TIMES = {("SYN-IR", 1): DAY}
    yield
    fixtures.SyntheticHoldingTimes.TIMES = {}


def identity(people, make_lot, number="SYN-HOLD", hours_ago=1):
    """An identity test on a sample taken ``hours_ago``."""
    lot, _ = make_lot(number=number, tests=("identity",))
    sample = add_sample(
        actor=people["analyst"],
        lot=lot,
        reference=f"{number}-S2",
        collected_at=timezone.now() - timedelta(hours=hours_ago),
        reason="Synthetic sample",
    )
    (test,), holds = services.assign_tests(actor=people["analyst"], sample=sample, reason="Assign")
    assert holds == []
    return test


def record_start(people, test, who="analyst"):
    test = fresh(test)
    return holding.record_start(actor=people[who], test=test, expected_revision=test.revision)


def accept(people, test, who="quality2", **changes):
    test = fresh(test)
    kwargs = {
        "actor": people[who],
        "pin": PIN,
        "test": test,
        "expected_revision": test.revision,
        "reason": "Synthetic: stability data cover 30 h at 2-8 °C",
    }
    kwargs.update(changes)
    return holding.accept_late_start(**kwargs)


# The holding time and its text ----------------------------------------------------------------


def test_holding_times_are_whole_hours_from_one_hour_to_a_year():
    assert core_holding.from_amount(2, "days", "2-8 °C") == core_holding.HoldingTime(48, "2-8 °C")
    assert core_holding.from_amount(None, "hours", "") is None
    assert core_holding.parse(None) is None
    assert core_holding.parse(DAY).sentence == (
        "Start testing within 1 day of sampling; held at 2-8 °C"
    )
    assert core_holding.duration_text(36) == "36 hours"
    assert core_holding.duration_text(1) == "1 hour"
    assert core_holding.HoldingTime(48, "").form_initial() == {
        "holding_amount": 2,
        "holding_unit": "days",
        "holding_condition": "",
    }
    for bad, message in (
        ((None, "2-8 °C"), "condition applies"),
        ((0, ""), "from 1 hour"),
        ((8761, ""), "from 1 hour"),
        ((True, ""), "whole number"),
        ((24, " cold"), "leading or trailing"),
        ((24, "x" * 121), "at most 120"),
    ):
        with pytest.raises(core_holding.HoldingTimeError, match=message):
            core_holding.make(*bad)
    with pytest.raises(core_holding.HoldingTimeError, match="nothing else"):
        core_holding.parse({"hours": 24})
    assert core_holding.lateness_text(timedelta(minutes=185)) == "3 h 05 min"
    assert core_holding.lateness_text(timedelta(days=2, hours=4)) == "2 days 4 h"
    assert core_holding.lateness_text(timedelta(seconds=10)) == "1 min"


# The deadline and the start -------------------------------------------------------------------


def test_a_test_starts_by_its_sampling_time_plus_the_holding_time(people, make_lot):
    test = identity(people, make_lot, hours_ago=2)
    found = holding.of(test)
    collected = fresh(test).sample.collected_at
    assert found.held_from == collected and not found.from_day
    assert found.start_by == collected + timedelta(hours=24)
    assert not found.started and not found.late and not found.passed()
    label, tone = found.status("open")
    assert label.startswith("Start by ") and tone == "warning"
    # A method version that states none gives the test none.
    fixtures.SyntheticHoldingTimes.TIMES = {}
    assert holding.of(test) is None


def test_an_analyst_records_that_testing_started_once(people, make_lot):
    test = identity(people, make_lot)
    revision = fresh(test).revision
    begun = record_start(people, test)
    assert fresh(test).revision == revision + 1
    found = holding.of(test)
    assert found.started_at == begun.started_at and found.started_how == holding.RECORDED
    assert not found.late
    event = AuditEvent.objects.get(action="test.started", object_id=str(test.pk))
    assert event.actor == people["analyst"]
    assert event.after["late"] is False and event.after["holding_time"] == DAY
    with pytest.raises(ValidationError, match="already started"):
        record_start(people, test)
    # A later replicate does not move the start back or forth.
    record(people, test, "1.00")
    assert holding.of(test).started_at == begun.started_at
    # The recorder took the sample for the test: they are one of its data authors.
    assert people["analyst"].pk in services.data_author_ids(fresh(test))


def test_recording_the_start_is_refused_where_it_does_not_apply(people, make_lot, assigned):
    test = identity(people, make_lot)
    with pytest.raises(PermissionDenied):
        record_start(people, test, who="quality")
    with pytest.raises(ValidationError, match="Record changed"):
        holding.record_start(
            actor=people["analyst"], test=fresh(test), expected_revision=fresh(test).revision - 1
        )
    _, _, tests = assigned  # SYN-HPLC states no holding time
    with pytest.raises(ValidationError, match="states no sample holding time"):
        record_start(people, tests["assay"])
    assert not StartOfTesting.objects.exists()


def test_without_a_recorded_start_the_first_replicate_or_plate_set_starts_testing(
    people, make_lot, tamc
):
    test = identity(people, make_lot)
    record(people, test, "1.00")
    found = holding.of(test)
    assert found.started_how == holding.REPLICATE
    assert found.started_at == fresh(test).observations.get().recorded_at
    with pytest.raises(ValidationError, match="already started"):
        record_start(people, test)
    fixtures.SyntheticHoldingTimes.TIMES = {("SYN-TAMC", 1): DAY}
    plates = start(people, tamc)
    found = holding.of(tamc)
    assert found.started_how == holding.PLATES and found.started_at == plates.started_at


def test_starts_and_acceptances_are_never_changed_or_deleted(people, make_lot):
    test = identity(people, make_lot, hours_ago=30)
    begun = record_start(people, test)
    record(people, test, "1.00")
    submit(people, test)
    accepted = accept(people, test)
    for row, change in ((begun, "started_at"), (accepted, "reason")):
        with pytest.raises(Exception, match="append-only"), transaction.atomic():
            type(row).objects.filter(pk=row.pk).update(
                **{change: timezone.now() if change == "started_at" else "Changed"}
            )
        with pytest.raises(Exception, match="append-only"), transaction.atomic():
            type(row).objects.filter(pk=row.pk).delete()
    with pytest.raises(IntegrityError), transaction.atomic():
        StartOfTesting.objects.create(test=test, started_by=people["analyst2"])


# A late start ---------------------------------------------------------------------------------


def test_a_late_start_holds_the_review_until_quality_accepts_it(people, make_lot):
    test = identity(people, make_lot, hours_ago=30)
    record(people, test, "1.00")
    submit(people, test)
    found = holding.of(test)
    assert found.late and found.started_how == holding.REPLICATE
    refusal = services.review_state_refusal(people["reviewer"], fresh(test))
    assert refusal.startswith("Testing started 6 h") and "holding time of 1 day" in refusal
    assert "a reviewer returns it and quality records" in refusal
    with pytest.raises(ValidationError, match="accepts the late start"):
        review(people, test)
    acceptance = accept(people, test)
    assert acceptance.accepted_by == people["quality2"]
    record_ = acceptance.record
    assert record_["schema"] == "oq.late-start/1" and record_["holding_time"] == DAY
    assert record_["started_how"] == "replicate" and record_["late_by_minutes"] >= 360
    signature = ElectronicSignature.objects.get(
        object_type="analytical.analyticaltest",
        object_id=str(test.pk),
        meaning="late_start_accepted",
    )
    assert signature.signer == people["quality2"]
    assert signature.revision == fresh(test).revision
    event = AuditEvent.objects.get(action="test.late_start_accepted", object_id=str(test.pk))
    assert event.after == record_ and event.reason.startswith("Synthetic")
    label, tone = holding.of(test).status("submitted")
    assert label.endswith("late, accepted by quality") and tone == "neutral"
    assert fresh(review(people, test)).state == AnalyticalTest.State.REVIEWED


def test_the_acceptance_of_a_late_start_is_refused_where_it_does_not_apply(people, make_lot):
    in_time = identity(people, make_lot, number="SYN-HOLD-OK")
    record(people, in_time, "1.00")
    submit(people, in_time)
    with pytest.raises(ValidationError, match="within the holding time"):
        accept(people, in_time)
    late = identity(people, make_lot, number="SYN-HOLD-LATE", hours_ago=30)
    with pytest.raises(ValidationError, match="once the test's results are submitted"):
        accept(people, late)
    record_start(people, late, who="multi")  # analyst, reviewer and quality
    record(people, late, "1.00")
    with pytest.raises(ValidationError, match="once the test's results are submitted"):
        accept(people, late)
    assert "Once the results are submitted" in holding.review_refusal(fresh(late))
    submit(people, late)
    # Whoever recorded the start or the data does not accept the late start, whatever roles.
    with pytest.raises(ValidationError, match="Another quality person"):
        accept(people, late, who="multi")
    with pytest.raises(PermissionDenied):
        accept(people, late, who="reviewer")
    with pytest.raises(ValidationError, match="Record changed"):
        accept(people, late, expected_revision=fresh(late).revision - 1)
    with pytest.raises(ValidationError):
        accept(people, late, pin="00000000")
    assert AuditEvent.objects.filter(action="signature.denied", actor=people["quality2"]).exists()
    assert not LateStartAcceptance.objects.exists()
    accept(people, late)
    with pytest.raises(ValidationError, match="already accepted"):
        accept(people, late, who="quality")
    # The reviewer who recorded the start is one of its authors.
    with pytest.raises(ValidationError, match="your own test"):
        review(people, late, who="multi")


def test_a_late_test_can_be_recorded_as_not_completed_instead(people, make_lot):
    test = identity(people, make_lot, hours_ago=30)
    record_start(people, test)
    found = holding.of(test)
    assert found.late
    closed = services.record_not_completed(
        actor=people["quality2"],
        pin=PIN,
        test=fresh(test),
        expected_revision=fresh(test).revision,
        cause="sample",
        reason="Synthetic: tested after its holding time",
        repeat="same",
    )
    assert closed.state == AnalyticalTest.State.NOT_COMPLETED
    with pytest.raises(ValidationError, match="once the test's results are submitted"):
        accept(people, closed)


# Pages ----------------------------------------------------------------------------------------


def test_the_test_page_shows_the_deadline_and_offers_the_start(client, people, make_lot):
    test = identity(people, make_lot)
    page = login(client, people["analyst"]).get(reverse("analytical:test_detail", args=[test.pk]))
    html = page.content.decode()
    assert "Sample holding time" in html
    assert "Start testing within 1 day of sampling; held at 2-8 °C" in html
    assert reverse("analytical:test_start", args=[test.pk]) in html
    response = client.post(
        reverse("analytical:test_start", args=[test.pk]),
        {"expected_revision": fresh(test).revision},
    )
    assert response.status_code == 302 and StartOfTesting.objects.filter(test=test).exists()
    html = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "Started within the holding time" in html
    assert reverse("analytical:test_start", args=[test.pk]) not in html
    # A stale page is refused with a message, nothing recorded twice.
    response = client.post(
        reverse("analytical:test_start", args=[test.pk]), {"expected_revision": "0"}
    )
    assert response.status_code == 302 and StartOfTesting.objects.filter(test=test).count() == 1


def test_quality_accepts_a_late_start_from_the_test_page(client, people, make_lot):
    test = identity(people, make_lot, hours_ago=30)
    record(people, test, "1.00")
    submit(people, test)
    url = reverse("analytical:test_late_start", args=[test.pk])
    html = (
        login(client, people["analyst"])
        .get(reverse("analytical:test_detail", args=[test.pk]))
        .content.decode()
    )
    assert "Late start" in html and "accepts the late start" in html and url not in html
    assert client.get(url).status_code == 403
    login(client, people["quality2"])
    assert url in client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    page = client.get(url)
    assert page.status_code == 200 and "Late by" in page.content.decode()
    response = client.post(
        url,
        {
            "signature_username": "quality2",
            "pin": PIN,
            "reason": "Synthetic: covered by the hold study",
            "expected_revision": fresh(test).revision,
        },
    )
    assert response.status_code == 302
    assert LateStartAcceptance.objects.filter(test=test).exists()
    html = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "accepted by quality" in html and "covered by the hold study" in html


def test_a_deadline_passed_before_any_start_is_said_on_the_page(client, people, make_lot):
    test = identity(people, make_lot, hours_ago=30)
    html = (
        login(client, people["analyst"])
        .get(reverse("analytical:test_detail", args=[test.pk]))
        .content.decode()
    )
    assert "Holding time ended" in html and "testing has not started" in html


def test_the_trigger_refuses_changes_outside_the_application(people, make_lot):
    test = identity(people, make_lot)
    record_start(people, test)
    with pytest.raises(Exception, match="append-only"), connection.cursor() as cursor:
        cursor.execute(
            "UPDATE analytical_startoftesting SET started_by_id = %s", [people["analyst2"].pk]
        )


# Planning ---------------------------------------------------------------------------------------


def test_reminders_list_the_tests_to_start_before_their_holding_time_ends(people, make_lot):
    from planning.reminders import reminders

    soon = identity(people, make_lot, number="SYN-HOLD-SOON", hours_ago=20)
    passed = identity(people, make_lot, number="SYN-HOLD-PAST", hours_ago=30)
    begun = identity(people, make_lot, number="SYN-HOLD-BEGUN", hours_ago=20)
    record_start(people, begun)
    today = timezone.localdate()
    found = {r.href: r for r in reminders(today, 0) if r.kind == "holding"}
    assert set(found) <= {reverse("analytical:test_detail", args=[t.pk]) for t in (soon, passed)}
    late = found[reverse("analytical:test_detail", args=[passed.pk])]
    assert late.status.startswith("Holding time ended") and late.tone == "danger"
    assert late.kind_label == "Sample holding time"
    assert "start testing within 1 day of sampling" in late.detail
    week = {r.href for r in reminders(today, 7, kind="holding")}
    assert reverse("analytical:test_detail", args=[soon.pk]) in week
    assert reverse("analytical:test_detail", args=[begun.pk]) not in week


def test_the_holding_time_filter_and_the_analyst_dashboard_keep_the_same_tests(
    client, people, make_lot
):
    """The work list's Holding time filter keeps the open tests not started whose holding time
    ends within 24 hours or has ended; the analyst's dashboard counts them, lists the five
    soonest, and costs the same number of queries whatever their number."""
    from django.db import connection
    from django.test.utils import CaptureQueriesContext

    from planning.tests.test_analyst_dashboard import MAX_QUERIES

    fixtures.SyntheticHoldingTimes.TIMES[("SYN-HPLC", 1)] = {"hours": 48, "condition": ""}
    passed = identity(people, make_lot, number="SYN-HOLD-PAST", hours_ago=30)
    begun = identity(people, make_lot, number="SYN-HOLD-BEGUN", hours_ago=20)
    record_start(people, begun)
    recorded = identity(people, make_lot, number="SYN-HOLD-REC", hours_ago=20)
    record(people, recorded, "1.00")
    lot, _ = make_lot(number="SYN-HOLD-LONG", tests=("assay",))
    later = add_sample(
        actor=people["analyst"],
        lot=lot,
        reference="SYN-HOLD-LONG-S2",
        collected_at=timezone.now() - timedelta(hours=1),
        reason="Synthetic sample",
    )
    (longer,), _ = services.assign_tests(actor=people["analyst"], sample=later, reason="Assign")
    dashboard = reverse("quality:analyst_dashboard")
    login(client, people["analyst"]).get(dashboard)  # the first page also sets What's new seen

    def measured():
        with CaptureQueriesContext(connection) as captured:
            page = client.get(dashboard)
        return len(captured), page.content.decode()

    few, page = measured()
    assert "1 ended" in page and f"T-{passed.pk}" in page
    soon = [
        identity(people, make_lot, number=f"SYN-HOLD-SOON-{n}", hours_ago=23 - n) for n in range(5)
    ]
    many, page = measured()
    assert few == many <= MAX_QUERIES
    work = client.get(reverse("planning:work_list") + "?holding=soon")
    listed = {test.pk for test in work.context["page_obj"]}
    assert listed == {passed.pk, *(t.pk for t in soon)}
    assert not listed & {begun.pk, recorded.pk, longer.pk}
    assert 'aria-expanded="true"' in work.content.decode()  # More filters open: it shows
    count = re.search(
        r"Not started, holding time ends within 24 hours</a>"
        r'<span class="vr-queue-count"[^>]*>(\d+)<',
        page,
    )
    assert int(count.group(1)) == len(listed) == 6
    table = page[page.index("Soonest to start") :]
    shown = [int(pk) for pk in re.findall(r'href="/testing/tests/(\d+)/"', table)]
    assert shown == [passed.pk, *(t.pk for t in soon[:4])]  # the five soonest, soonest first


def test_the_work_list_shows_when_testing_must_start(client, people, make_lot):
    waiting = identity(people, make_lot, number="SYN-HOLD-WAIT", hours_ago=2)
    late = identity(people, make_lot, number="SYN-HOLD-LATE", hours_ago=30)
    record(people, late, "1.00")
    html = login(client, people["analyst"]).get(reverse("planning:work_list")).content.decode()
    assert f"T-{waiting.pk}" in html and "Start by " in html
    assert "after the holding time" in html


def test_a_late_result_out_of_specification_goes_on_to_its_investigation(people, make_lot):
    test = identity(people, make_lot, hours_ago=30)
    record(people, test, "0.50")  # outside 0.90 to 1.10
    _, investigation = submit(people, test)
    assert investigation is not None
    refusal = services.review_state_refusal(people["reviewer"], fresh(test))
    assert "the investigation then decides whether the result is valid" in refusal
    accept(people, test)
    assert fresh(review(people, test)).state == AnalyticalTest.State.REVIEWED


def test_a_result_reported_by_a_contract_laboratory_is_not_held(people, make_lot):
    from analytical.tests.test_contract_results import report

    test = identity(people, make_lot, hours_ago=30)
    report(people, test, "1.00")
    found = holding.of(test)
    assert found.contract and not found.late and not found.passed()
    assert found.status("open")[0].startswith("Reported by a contract laboratory")
    submit(people, test)
    assert holding.review_refusal(fresh(test)) is None
    with pytest.raises(ValidationError, match="its report states when it tested"):
        accept(people, test)


def test_nothing_is_started_or_accepted_once_the_lot_left_quarantine(people, make_lot):
    from quality import rejection

    test = identity(people, make_lot, hours_ago=30)
    lot = fresh(test).lot
    rejection.reject_lot(
        actor=people["quality"],
        pin=PIN,
        lot=lot,
        expected_revision=lot.revision,
        grounds="other",
        reason="Synthetic rejection",
        basis=rejection.rejection_preview(lot).basis,
    )
    with pytest.raises(ValidationError, match="no longer in quarantine"):
        record_start(people, test)
    assert not StartOfTesting.objects.exists()


def test_a_deployment_without_the_holding_time_source_fails_the_system_check(settings):
    from analytical.apps import holding_times_configured

    assert holding_times_configured(None) == []
    settings.ANALYTICAL_HOLDING_TIMES = ""
    (error,) = holding_times_configured(None)
    assert error.id == "analytical.E002"
