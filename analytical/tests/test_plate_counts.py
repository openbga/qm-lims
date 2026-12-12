"""Tests counted on agar plates: plates into the incubator, the reading window, the count calculated
from the colonies, plates not countable or set aside, corrections, submission and review, the
database guards and who may review (analytical.plates). Synthetic data only."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.utils import timezone

from analytical import fixtures, plates, services
from analytical.contracts import Reading, WorkRefused, parse_requirement
from analytical.models import AnalyticalTest, Investigation, Observation, PlateSet
from core.models import AuditEvent

from .conftest import DILUTIONS, INCUBATOR, MEDIUM, PIN, fresh, read, review, start, submit

pytestmark = pytest.mark.django_db(transaction=True)


def test_plates_go_in_and_are_read_into_a_calculated_count(people, tamc, later):
    plate_set = start(people, tamc)
    assert (plate_set.replicate, plate_set.outcome, plate_set.incubator) == (
        1,
        "",
        {"id": INCUBATOR, "asset_id": "SYN-INC-01"},
    )
    assert plate_set.lots == ["SYN-RS-001"]
    assert [d["factor"] for d in plate_set.dilutions] == ["10", "100"]
    started = AuditEvent.objects.get(action="plates.started")
    assert started.after["incubator"]["asset_id"] == "SYN-INC-01"
    assert started.after["temperature_in"] == "32.5"

    later.hours = 80
    observation = read(people, plate_set, [[23, 26], [3, 1]], who="analyst2")
    assert (observation.value, observation.value_text, observation.qualifier) == (
        Decimal(245),
        "245",
        "",
    )
    assert observation.plate_set_id == plate_set.pk
    assert observation.inputs[0] == {"factor": "10", "volume": "1", "plates": 2, "counts": [23, 26]}
    assert observation.calculation["dilution"] == "10"
    assert observation.calculation["mean"] == "49/2"
    assert observation.calculation["plate_count"]["count_limit"] == 250
    # The reader's qualification, with the incubator and the lot relied on when they went in.
    assert observation.equipment_used == ["SYN-INC-01"]
    assert observation.reagents_used == ["SYN-RS-001"]
    plate_set = fresh(plate_set)
    assert (plate_set.outcome, plate_set.counts, plate_set.ended_by) == (
        "read",
        [[23, 26], [3, 1]],
        people["analyst2"],
    )
    event = AuditEvent.objects.get(action="plates.read")
    assert event.after["value"] == "245"
    assert event.actor_id == people["analyst2"].pk
    # The bench was asked for the reader's qualification only: no resources, no version.
    authorize = [d for call, d in fixtures.BENCH_LOG if call == "authorize"]
    assert authorize[0]["equipment_ids"] == [INCUBATOR]
    assert authorize[0]["reagent_ids"] == [MEDIUM]
    assert authorize[-1]["equipment_ids"] == [] and authorize[-1]["method_revision"] is None

    test, investigation = submit(people, tamc)
    assert (test.state, test.reportable_text, test.conforms, investigation) == (
        "submitted",
        "245",
        True,
        None,
    )


def test_no_colony_on_any_plate_is_reported_as_less_than(people, tamc, later):
    plate_set = start(people, tamc)
    later.hours = 72
    observation = read(people, plate_set, [[0, 0], [0, 0]])
    assert (observation.value_text, observation.qualifier) == ("<10", "<")
    test, _ = submit(people, tamc)
    assert (test.reportable_text, test.conforms) == ("<10", True)


def test_a_count_above_the_limit_opens_an_investigation(people, tamc, later):
    plate_set = start(people, tamc)
    later.hours = 100
    read(people, plate_set, [["TNTC", "TNTC"], [31, 27]])
    test, investigation = submit(people, tamc)
    assert (test.reportable_text, test.conforms) == ("2900", False)
    assert investigation is not None


def test_plates_are_read_only_inside_the_incubation_window(people, tamc, later):
    plate_set = start(people, tamc)
    later.hours = 71
    with pytest.raises(ValidationError, match="read from .* after 72 hours"):
        read(people, plate_set, [[1, 2], [0, 0]])
    later.hours = 121
    with pytest.raises(ValidationError, match="closed .* Set them aside"):
        read(people, plate_set, [[1, 2], [0, 0]])
    assert fresh(plate_set).is_open
    assert not Observation.objects.exists()
    # Outside the window they may still be set aside, with the reason.
    with pytest.raises(ValidationError):
        plates.set_aside(actor=people["analyst"], plate_set=plate_set, reason=" ")
    plates.set_aside(actor=people["analyst2"], plate_set=plate_set, reason="Reading window missed")
    plate_set = fresh(plate_set)
    assert (plate_set.outcome, plate_set.note) == ("set_aside", "Reading window missed")
    assert AuditEvent.objects.get(action="plates.set_aside").reason == "Reading window missed"
    with pytest.raises(ValidationError, match="already read"):
        read(people, plate_set, [[1, 2], [0, 0]])
    # That replicate gives no result and none other is started for it.
    with pytest.raises(ValidationError, match="every replicate"):
        start(people, tamc)


def test_the_incubator_temperature_must_be_in_the_approved_range(people, tamc, later):
    with pytest.raises(ValidationError, match="29.9 °C as the plates went in"):
        start(people, tamc, temperature=Decimal("29.9"))
    plate_set = start(people, tamc)
    later.hours = 80
    with pytest.raises(ValidationError, match="36 °C when the plates were read"):
        read(people, plate_set, [[1, 2], [0, 0]], temperature=Decimal("36"))


def test_plating_follows_the_method_and_the_bench(people, tamc):
    with pytest.raises(ValidationError, match="at least 2 plates"):
        start(people, tamc, dilutions=[{"factor": "10", "volume": "1", "plates": 1}])
    with pytest.raises(ValidationError, match="requires at least one reagent"):
        start(people, tamc, reagent_ids=[])
    with pytest.raises(WorkRefused, match="SYN-RS-002"):
        start(people, tamc, reagent_ids=[2])
    with pytest.raises(WorkRefused, match="SYN-UV-02"):
        start(people, tamc, incubator_id=3)
    fixtures.UNQUALIFIED.add("analyst")
    with pytest.raises(WorkRefused, match="qualification"):
        start(people, tamc)
    fixtures.UNQUALIFIED.clear()
    assert not PlateSet.objects.exists()
    # Each refusal by the bench is audited after the entry rolled back.
    refused = [d for call, d in fixtures.BENCH_LOG if call == "record_refusal"]
    assert len(refused) == 3 and not any(d["in_transaction"] for d in refused)
    with pytest.raises(PermissionDenied):
        start(people, tamc, who="reviewer")


def test_plates_that_give_no_count_are_kept_only_when_confirmed(people, tamc, later):
    plate_set = start(people, tamc)
    later.hours = 90
    counts = [["TNTC", "TNTC"], [260, 300]]
    with pytest.raises(ValidationError) as refused:
        read(people, plate_set, counts)
    assert "not_countable" in refused.value.error_dict
    assert fresh(plate_set).is_open
    with pytest.raises(ValidationError):
        read(people, plate_set, counts, not_countable=True, reason="")
    kept = read(people, plate_set, counts, not_countable=True, reason="Overgrown at 1 in 100")
    assert isinstance(kept, PlateSet)
    kept = fresh(kept)
    assert (kept.outcome, kept.counts, kept.note) == (
        "not_countable",
        [["TNTC", "TNTC"], [260, 300]],
        "Overgrown at 1 in 100",
    )
    assert not Observation.objects.exists()
    # What they show at least (260 x 100 = 26000 CFU/g) exceeds the limit: an investigation,
    # not a repeat.
    test = fresh(tamc)
    outside = services.outside_limits(test)
    assert outside == ["plates of replicate 1: at least 26000 CFU/g, not countable"]
    assert services.not_completed_follow_up(test) == services.OPENS_INVESTIGATION
    services.record_not_completed(
        actor=people["quality2"],
        pin=PIN,
        test=test,
        expected_revision=test.revision,
        cause="other",
        reason="Synthetic: plates overgrown at every dilution",
    )
    assert fresh(tamc).state == "not_completed"
    assert Investigation.objects.filter(test=tamc).exists()


def test_a_countable_reading_cannot_be_kept_as_not_countable(people, tamc, later):
    plate_set = start(people, tamc)
    later.hours = 90
    with pytest.raises(ValidationError, match="give a count"):
        read(people, plate_set, [[1, 2], [0, 0]], not_countable=True, reason="x")


def test_set_aside_plates_lead_to_a_repeat(people, tamc):
    plate_set = start(people, tamc)
    plates.set_aside(actor=people["analyst"], plate_set=plate_set, reason="Plates dropped")
    test = fresh(tamc)
    assert services.not_completed_follow_up(test) == services.REPEATED
    # Whoever set the plates aside recorded the test's data and does not close it.
    assert services.not_completed_refusal(people["analyst"], test) == services.SELF_NOT_COMPLETED


def test_a_plate_test_takes_no_typed_result_and_no_contract_result(people, tamc):
    with pytest.raises(ValidationError, match="counted on plates"):
        services.record_observation(
            actor=people["analyst"], test=tamc, value=Decimal(10), raw_reference="NB"
        )
    start(people, tamc)
    assert services.contract_refusal(fresh(tamc)) == services.OWN_PLATES


def test_a_count_is_corrected_from_its_colonies(people, tamc, later):
    plate_set = start(people, tamc)
    later.hours = 80
    original = read(people, plate_set, [[23, 26], [3, 1]])
    with pytest.raises(ValidationError, match="counted on plates"):
        services.correct_observation(
            actor=people["analyst"],
            observation=original,
            value=Decimal(250),
            raw_reference="NB",
            reason="Typo",
        )
    correction = plates.correct_counts(
        actor=people["analyst"],
        observation=original,
        counts=[[32, 26], [3, 1]],
        raw_reference="MB-WS-1 recount",
        reason="Plate 1 recounted",
    )
    assert (correction.value_text, correction.supersedes_id, correction.plate_set_id) == (
        "290",
        original.pk,
        plate_set.pk,
    )
    # The plates as first read and the original count stay.
    assert fresh(plate_set).counts == [[23, 26], [3, 1]]
    assert fresh(original).value_text == "245"
    with pytest.raises(ValidationError, match="already been corrected"):
        plates.correct_counts(
            actor=people["analyst"],
            observation=original,
            counts=[[30, 26], [3, 1]],
            raw_reference="x",
            reason="again",
        )
    with pytest.raises(ValidationError, match="keeps a count"):
        plates.correct_counts(
            actor=people["analyst"],
            observation=correction,
            counts=[["TNTC", "TNTC"], ["TNTC", 300]],
            raw_reference="x",
            reason="Overgrown",
        )
    test, _ = submit(people, tamc)
    assert test.reportable_text == "290"


def test_submission_and_review_calculate_the_count_again(people, tamc, later):
    plate_set = start(people, tamc)
    later.hours = 80
    observation = read(people, plate_set, [[23, 26], [3, 1]])
    # A forged value beside its colonies cannot be written (the row is append-only) ...
    with pytest.raises(DatabaseError), transaction.atomic():
        Observation.objects.filter(pk=observation.pk).update(value=Decimal(24))
    # ... and a forged copy would be refused by the recalculation.
    forged = Observation(
        **{
            f.attname: getattr(observation, f.attname)
            for f in Observation._meta.concrete_fields
            if f.attname not in ("id",)
        }
    )
    forged.value, forged.value_text = Decimal(24), "24"
    with pytest.raises(ValidationError, match="no longer agrees"):
        plates.recheck(fresh(tamc), [forged], "A count no longer agrees with its plates")
    with pytest.raises(ValidationError, match="no longer agrees"):
        plates.recheck(
            fresh(tamc),
            [Observation(test=tamc, value=Decimal(1), value_text="1")],
            "A count no longer agrees with its plates",
        )


def test_whoever_put_plates_in_or_read_them_does_not_review(people, tamc, later):
    plate_set = start(people, tamc, who="multi")
    later.hours = 80
    read(people, plate_set, [[23, 26], [3, 1]], who="analyst2")
    submit(people, tamc, who="analyst2")
    with pytest.raises(ValidationError, match="your own test"):
        review(people, tamc, who="multi")
    test = review(people, tamc, who="reviewer")
    assert fresh(test).state == "reviewed"


def test_the_database_keeps_plate_sets(people, tamc, later):
    plate_set = start(people, tamc)
    with pytest.raises(DatabaseError), transaction.atomic():
        PlateSet.objects.filter(pk=plate_set.pk).update(temperature_in=Decimal(31))
    with pytest.raises(DatabaseError), transaction.atomic():
        PlateSet.objects.filter(pk=plate_set.pk).delete()
    later.hours = 80
    read(people, plate_set, [[23, 26], [3, 1]])
    with pytest.raises(DatabaseError), transaction.atomic():
        PlateSet.objects.filter(pk=plate_set.pk).update(note="changed")
    with pytest.raises(IntegrityError), transaction.atomic():
        PlateSet.objects.create(
            test=tamc,
            replicate=1,
            dilutions=DILUTIONS,
            incubator={"id": INCUBATOR},
            temperature_in=Decimal(32),
            eligibility={},
            started_by=people["analyst"],
            started_at=timezone.now(),
        )


def test_a_count_names_plates_read_for_its_own_replicate(people, tamc, later):
    plate_set = start(people, tamc)
    with connection.cursor() as cursor, pytest.raises(DatabaseError), transaction.atomic():
        # Plates not read yet: the insert is refused whatever the service would do.
        cursor.execute(
            "INSERT INTO analytical_observation (test_id, replicate, value, qualifier, outcome, "
            "value_text, observed_text, unit, raw_reference, reason, eligibility, inputs, "
            "calculation, source, plate_set_id, recorded_by_id, recorded_at) VALUES "
            "(%s, 1, 10, '', '', '10', '', 'CFU/g', 'x', '', '{}', '[{}]', '{\"a\": 1}', '{}', "
            "%s, %s, now())",
            [tamc.pk, plate_set.pk, people["analyst"].pk],
        )


def test_only_open_tests_take_plates(people, tamc, later):
    plate_set = start(people, tamc)
    later.hours = 80
    read(people, plate_set, [[23, 26], [3, 1]])
    submit(people, tamc)
    test = fresh(tamc)
    assert plates.start_refusal(test) == plates.NOT_ACCEPTING
    assert plates.test_refusal(test) == plates.NOT_ACCEPTING
    assert AnalyticalTest.objects.get(pk=tamc.pk).state == "submitted"


def test_duplicate_replicates_each_have_their_plates(people, make_lot, later):
    _, sample = make_lot(number="SYN-MICRO-2", tests=("plate_tamc_duplicate",))
    (test,), _ = services.assign_tests(actor=people["analyst"], sample=sample, reason="Tests")
    first = start(people, test)
    second = start(people, test)
    assert (first.replicate, second.replicate) == (1, 2)
    later.hours = 75
    read(people, second, [[30, 34], [3, 2]])
    read(people, first, [[20, 26], [1, 2]])
    test, _ = submit(people, test)
    # Replicates 230 and 320: mean 275.
    assert (test.reportable_text, test.conforms) == ("275", True)


# Plates without a count: not completed, retests, replacement and rejection ------------------


def test_not_completed_waits_for_plates_in_the_incubator(people, tamc):
    plate_set = start(people, tamc)
    test = fresh(tamc)
    assert "still in the incubator" in services.not_completed_refusal(people["quality2"], test)
    plates.set_aside(actor=people["analyst"], plate_set=plate_set, reason="Incubator failed")
    test = fresh(tamc)
    assert services.not_completed_refusal(people["quality2"], test) is None
    services.record_not_completed(
        actor=people["quality2"],
        pin=PIN,
        test=test,
        expected_revision=test.revision,
        cause="equipment",
        reason="Synthetic: the incubator failed overnight",
        repeat="same",
    )
    record = fresh(tamc).not_completed_record
    assert record["held_work"] is True
    assert record["plates"] == [
        {"replicate": 1, "outcome": "set_aside", "counts": [], "note": "Incubator failed"}
    ]
    assert record["follow_up"] == services.REPEATED


def test_plates_set_aside_once_readable_are_investigated(people, tamc, later):
    plate_set = start(people, tamc)
    later.hours = 90
    plates.set_aside(actor=people["analyst"], plate_set=plate_set, reason="Contaminated")
    test = fresh(tamc)
    assert services.outside_limits(test) == [
        "plates of replicate 1: set aside unread once they could be read, not shown to meet "
        "the limits"
    ]
    assert services.not_completed_follow_up(test) == services.OPENS_INVESTIGATION
    assert AuditEvent.objects.get(action="plates.set_aside").after["readable"] is True


def test_a_retest_counted_on_plates_uses_the_allowance_even_without_a_count(people, tamc, later):
    plate_set = start(people, tamc)
    later.hours = 80
    read(people, plate_set, [["TNTC", "TNTC"], [31, 27]])
    _, investigation = submit(people, tamc)
    services.add_entry(
        actor=people["reviewer"], investigation=investigation, kind="assessment", text="Checked"
    )
    current = Investigation.objects.get(pk=investigation.pk)
    services.authorize_retest(
        actor=people["quality"],
        pin=PIN,
        investigation=current,
        expected_revision=current.revision,
        kind="retest",
        reason="Retest under the investigation",
    )
    retest = current.tests.order_by("-pk").first()
    later.hours = 0
    retest_plates = start(people, retest, who="analyst2")
    plates.set_aside(actor=people["analyst2"], plate_set=retest_plates, reason="Plates dropped")
    retest = fresh(retest)
    services.record_not_completed(
        actor=people["quality2"],
        pin=PIN,
        test=retest,
        expected_revision=retest.revision,
        cause="handling",
        reason="Synthetic: plates dropped",
    )
    assert fresh(retest).not_completed_record["held_work"] is True
    assert services.retests_used(Investigation.objects.get(pk=investigation.pk)) == 1


def test_a_test_holding_only_plates_is_not_replaced_or_rejected_unseen(people, tamc, later):
    from analytical import replacement
    from quality.rejection import rejection_refusals

    plate_set = start(people, tamc)
    lot = fresh(tamc).lot
    rows = replacement.effects(lot, {})
    assert rows[0]["has_results"] is True
    assert "holds results, plates or raw-data files" in replacement.refusals(lot, rows)[0]
    later.hours = 80
    read(
        people,
        plate_set,
        [["TNTC", "TNTC"], ["TNTC", 300]],
        not_countable=True,
        reason="Overgrown",
    )
    (refusal,) = rejection_refusals(fresh(lot))
    assert "at least 25000 CFU/g, not countable" in refusal


def test_every_end_of_plates_checks_the_analyst(people, tamc, later):
    plate_set = start(people, tamc)
    fixtures.UNQUALIFIED.add("analyst2")
    with pytest.raises(WorkRefused, match="qualification"):
        plates.set_aside(actor=people["analyst2"], plate_set=plate_set, reason="Dropped")
    later.hours = 80
    with pytest.raises(WorkRefused, match="qualification"):
        read(
            people,
            plate_set,
            [["TNTC", "TNTC"], ["TNTC", "TNTC"]],
            who="analyst2",
            not_countable=True,
            reason="Overgrown",
        )
    with pytest.raises(WorkRefused, match="qualification"):
        read(people, plate_set, [[1, 2], [0, 0]], who="analyst2")
    assert fresh(plate_set).is_open
    refused = [d for call, d in fixtures.BENCH_LOG if call == "record_refusal"]
    assert len(refused) == 3
    fixtures.UNQUALIFIED.clear()
    kept = read(
        people,
        plate_set,
        [["TNTC", "TNTC"], ["TNTC", "TNTC"]],
        not_countable=True,
        reason="Overgrown",
    )
    kept = fresh(kept)
    assert kept.raw_reference == "MB-WS-1 plates photographed"
    assert kept.end_evidence["user"] == people["analyst"].pk
    event = AuditEvent.objects.get(action="plates.not_countable")
    assert event.after["raw_reference"] == "MB-WS-1 plates photographed"


def test_plates_are_inserted_incubating_only(people, tamc):
    with pytest.raises(DatabaseError), transaction.atomic():
        PlateSet.objects.create(
            test=tamc,
            replicate=1,
            dilutions=DILUTIONS,
            incubator={"id": INCUBATOR},
            temperature_in=Decimal(32),
            eligibility={},
            started_by=people["analyst"],
            started_at=timezone.now() - timedelta(days=4),
            outcome="read",
            counts=[[1, 2], [0, 0]],
            temperature_out=Decimal(32),
            ended_by=people["analyst"],
            ended_at=timezone.now(),
            raw_reference="x",
            end_evidence={"user": 1},
        )


def test_plates_are_laboratory_work_for_every_gate(people, tamc):
    from analytical import gates, outcomes

    tests = AnalyticalTest.objects.filter(pk=tamc.pk)
    assert outcomes.work_in_progress(tests, Investigation.objects.none()) == []
    assert gates.tested_here(fresh(tamc).lot, "plate_tamc") == ""
    start(people, tamc)
    assert outcomes.work_in_progress(tests, Investigation.objects.none()) == [
        f"{tamc.label} plate_tamc holds results or raw data that were not submitted."
    ]
    assert "already holds laboratory work" in gates.tested_here(fresh(tamc).lot, "plate_tamc")
    assert f"{tamc.label} plate_tamc is incomplete." in gates.lot_blockers(fresh(tamc).lot)


# The weighted mean of food methods (SYN-APC: plates with 15 to 300 colonies, read 46 to 50
# hours after they go in; the line allows at most 10000 CFU/g) ---------------------------------


def test_the_weighted_mean_counts_every_plate_in_the_range(people, apc, later):
    plate_set = start(people, apc)
    later.hours = 48
    observation = read(people, plate_set, [[250, 232], [31, 22]], who="analyst2")
    # 535 colonies over 0.22 g of product: 2431.8..., rounded to two significant figures.
    assert (observation.value, observation.value_text, observation.qualifier) == (
        Decimal(2400),
        "2400",
        "",
    )
    record = observation.calculation
    assert record["plate_count"]["schema"] == "oq.plate-count/2"
    assert (record["rule"], record["colonies"], record["product"]) == ("weighted", 535, "11/50")
    assert (record["estimated"], record["less_than"]) == (False, False)
    assert "dilution" not in record and "mean" not in record
    assert plates.calculation_text(observation, "CFU/g") == (
        "Plates with 15 to 300 colonies used (1 in 10: 250, 232; 1 in 100: 31, 22). 535 colonies "
        "÷ 0.22 g of product on those plates = 2431.82… CFU/g, rounded to two significant "
        "figures: 2400 CFU/g."
    )
    assert AuditEvent.objects.get(action="plates.read").after["calculation"] == record
    test, investigation = submit(people, apc)
    assert (test.reportable_text, test.conforms, investigation) == ("2400", True, None)
    assert review(people, apc).state == "reviewed"


def test_an_estimated_count_is_marked_through_to_the_reportable_result(people, apc, later):
    plate_set = start(people, apc)
    later.hours = 46
    observation = read(people, plate_set, [[12, 9], [1, 0]])
    assert (observation.value, observation.value_text, observation.qualifier) == (
        Decimal(100),
        "est. 100",
        "",
    )
    assert observation.calculation["estimated"] is True
    assert observation.reading.estimated
    assert "so the count is estimated" in plates.calculation_text(observation, "CFU/g")
    test, investigation = submit(people, apc)
    assert (test.reportable_text, test.reportable_value, test.conforms) == (
        "est. 100",
        Decimal(100),
        True,
    )
    assert test.reportable_with_unit == "est. 100 CFU/g" and investigation is None
    # Review calculates the count again from the plates, with the mark.
    assert review(people, apc).reportable_text == "est. 100"


def test_an_estimated_count_above_the_limit_opens_an_investigation(people, apc, later):
    rows = [
        {"factor": "1000", "volume": "1", "plates": 2},
        {"factor": "10000", "volume": "1", "plates": 2},
    ]
    plate_set = start(people, apc, dilutions=rows)
    later.hours = 47
    read(people, plate_set, [[13, 11], [1, 0]])  # 25 colonies over 0.0022 g: 11363.6...
    test, investigation = submit(people, apc)
    assert (test.reportable_text, test.conforms) == ("est. 11000", False)
    assert investigation is not None


def test_plates_below_the_range_beside_crowded_plates_give_no_estimate(people, apc, later):
    """Crowded plates of 1 in 10 show at least 3010 CFU/g: the plates of 1 in 100 below the
    range cannot estimate the count. Kept as not countable, the replicate gives no result."""
    plate_set = start(people, apc)
    later.hours = 48
    counts = [["TNTC", "TNTC"], [12, 14]]
    with pytest.raises(ValidationError, match="cannot estimate the count"):
        read(people, plate_set, counts)
    kept = read(people, plate_set, counts, not_countable=True, reason="Overgrown at 1 in 10")
    assert kept.outcome == "not_countable"
    assert not Observation.objects.filter(test=apc).exists()


def test_no_colony_by_the_weighted_mean_is_less_than_and_not_estimated(people, apc, later):
    plate_set = start(people, apc)
    later.hours = 48
    observation = read(people, plate_set, [[0, 0], [0, 0]])
    assert (observation.value_text, observation.qualifier) == ("<10", "<")
    assert observation.calculation["estimated"] is False
    test, _ = submit(people, apc)
    assert (test.reportable_text, test.conforms) == ("<10", True)


def test_weighted_plates_with_no_count_are_kept_as_not_countable(people, apc, later):
    plate_set = start(people, apc)
    later.hours = 48
    counts = [["TNTC", 400], [310, "TNTC"]]
    with pytest.raises(ValidationError, match="each shows more than 300 colonies"):
        read(people, plate_set, counts)
    kept = read(people, plate_set, counts, not_countable=True, reason="Overgrown")
    assert (kept.outcome, kept.counts) == ("not_countable", [["TNTC", 400], [310, "TNTC"]])
    assert not Observation.objects.filter(test=apc).exists()


def test_correcting_the_colonies_of_an_estimate_recalculates_it(people, apc, later):
    plate_set = start(people, apc)
    later.hours = 48
    first = read(people, plate_set, [[12, 9], [1, 0]])
    corrected = plates.correct_counts(
        actor=people["analyst2"],
        observation=first,
        counts=[[120, 90], [12, 9]],
        raw_reference="MB-WS-1 recounted",
        reason="Plates of 1 in 10 recounted",
    )
    # 210 colonies over 0.2 g (the plates of 1 in 100 are below the range and left out): 1050,
    # whose third digit 5 follows an even second digit, so 1000.
    assert (corrected.value_text, corrected.supersedes_id) == ("1000", first.pk)
    assert corrected.calculation["estimated"] is False
    event = AuditEvent.objects.get(action="observation.corrected")
    assert (event.before["value"], event.after["value"]) == ("est. 100", "1000")
    test, _ = submit(people, apc)
    assert test.reportable_text == "1000"


def test_a_reading_marked_estimated_marks_the_reportable_result():
    spec = parse_requirement(fixtures.requirement_payload("plate_apc"))
    estimated = Reading(value=Decimal(1300), text="est. 1300", estimated=True)
    assert spec.evaluate([estimated])[2] == "est. 1300"
    assert spec.evaluate([Reading(value=Decimal(1300))])[2] == "1300"
    # The mark never changes what is compared or whether two readings are the same.
    assert estimated == Reading(value=Decimal(1300))
    assert spec.conforms(estimated) and not spec.conforms(Reading(value=Decimal(10001)))
    # Two replicates: one estimate marks their mean; beside a less-than, each is listed as read.
    duplicate = parse_requirement({**fixtures.requirement_payload("plate_apc"), "replicates": 2})
    counted = Reading(value=Decimal(1000), text="1000")
    assert duplicate.evaluate([estimated, counted])[1:3] == (Decimal(1150), "est. 1150")
    below = Reading(value=Decimal(10), qualifier="<", text="<10")
    assert duplicate.evaluate([below, estimated])[2:] == ("<10; est. 1300", True)
