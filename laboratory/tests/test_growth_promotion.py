"""Growth-promotion checks of culture media: each result judged as the harmonised pharmacopoeial
tests do, a check recorded by an analyst or quality person on a medium awaiting release, the
release refused until a check in force passed and none failed, a check set aside with a
quality signature, and the database guards (synthetic data only)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError, transaction
from django.utils import timezone

from core.models import AuditEvent, ElectronicSignature
from laboratory import growth, services
from laboratory.eligibility import growth_refusal, reagent_eligibility, reagent_filter
from laboratory.models import GrowthPromotionCheck, ReagentLot

from .helpers import (
    PASSING_RESULTS,
    PIN,
    make_medium,
    make_reagent,
    record_growth_check,
    release_lot,
    run_interleaved,
)


def fresh(obj):
    return type(obj).objects.get(pk=obj.pk)


def counted(inoculum, colonies, **extra):
    return {
        "property": "counted",
        "organism": "Bacillus subtilis",
        "strain": "ATCC 6633",
        "incubation": "30–35 °C, 3 days",
        "inoculum": inoculum,
        "colonies": colonies,
        **extra,
    }


def observed(kind, observation, inoculum="50", organism="Pseudomonas aeruginosa"):
    return {
        "property": kind,
        "organism": organism,
        "strain": "ATCC 9027",
        "incubation": "30–35 °C, 3 days",
        "inoculum": inoculum,
        "observation": observation,
    }


FAILING = [counted("50", [20])]


# --- Each result, as the harmonised texts judge it (no database) -----------------------------


@pytest.mark.parametrize(
    ("inoculum", "colonies", "passed"),
    [
        ("50", [25], True),  # half the inoculum: not more than a factor of 2 below
        ("50", [100], True),  # twice the inoculum
        ("50", [24, 25], False),  # mean 24.5: just more than a factor of 2 below
        ("50", [100, 101], False),  # mean 100.5: just more than a factor of 2 above
        ("30", [15, 15, 14], False),  # mean 44/3, exactly: below 15
        ("30", [15, 15, 15], True),
        ("1", [2], True),
        ("100", [0, 0], False),
    ],
)
def test_a_counted_result_passes_within_a_factor_of_2_of_the_inoculum(inoculum, colonies, passed):
    result = growth.evaluate(counted(inoculum, colonies), 1)
    assert result["passed"] is passed
    assert Decimal(result["expected"]) == Decimal(inoculum) and result["reference"] is None


def test_the_mean_is_shown_rounded_but_judged_exactly():
    result = growth.evaluate(counted("30", [15, 15, 14]), 1)
    assert result["mean"] == "14.7"
    assert result["passed"] is False
    assert growth.recovery_percent(result) == "49"
    assert "14.7 CFU (plates 15, 15, 14), 49 % of the inoculum (30 CFU)" == growth.result_text(
        result
    )


def test_a_freshly_prepared_inoculum_is_compared_with_the_approved_lots_count():
    approved = object()
    row = counted("80", [30], reference="60")
    with pytest.raises(ValidationError, match="name the approved lot"):
        growth.evaluate(row, 1)
    result = growth.evaluate(row, 1, compared_with=approved)
    # Judged against the approved lot's count, not the inoculum: 30 is half of 60, not of 61.
    assert result["expected"] == "60" and result["passed"] is True
    assert "the approved lot's count (60 CFU)" in growth.result_text(result)
    assert growth.evaluate(counted("80", [30], reference="61"), 1, approved)["passed"] is False
    with pytest.raises(ValidationError, match="above zero"):
        growth.evaluate(counted("80", [30], reference="0"), 1, approved)


@pytest.mark.parametrize(
    ("kind", "observation", "inoculum", "passed"),
    [
        ("growth", "growth", "50", True),
        ("growth", "no_growth", "50", False),
        ("inhibition", "no_growth", "100", True),
        ("inhibition", "growth", "1000000", False),
        ("indication", "as_approved", "80", True),
        ("indication", "different", "80", False),
    ],
)
def test_an_observed_result_passes_on_what_its_property_asks(kind, observation, inoculum, passed):
    assert growth.evaluate(observed(kind, observation, inoculum), 1)["passed"] is passed


def test_the_inoculum_is_small_for_growth_and_large_for_inhibition():
    with pytest.raises(ValidationError, match="not more than 100 CFU"):
        growth.evaluate(counted("100.1", [100]), 1)
    with pytest.raises(ValidationError, match="not more than 100 CFU"):
        growth.evaluate(observed("growth", "growth", "120"), 1)
    with pytest.raises(ValidationError, match="not more than 100 CFU"):
        growth.evaluate(observed("indication", "as_approved", "101"), 1)
    with pytest.raises(ValidationError, match="at least 100 CFU"):
        growth.evaluate(observed("inhibition", "no_growth", "99.9"), 1)
    with pytest.raises(ValidationError, match="above zero"):
        growth.evaluate(counted("0", [1]), 1)
    with pytest.raises(ValidationError, match="at least 1 CFU"):
        growth.evaluate(observed("growth", "growth", "0.5"), 1)
    with pytest.raises(ValidationError, match="one decimal place"):
        growth.evaluate(counted("52.25", [50]), 1)
    assert growth.evaluate(counted("52.10", [50]), 1)["inoculum"] == "52.1"
    with pytest.raises(ValidationError, match="too large"):
        growth.evaluate(observed("inhibition", "no_growth", "1" + "0" * 12), 1)


def test_each_property_takes_its_own_findings():
    with pytest.raises(
        ValidationError, match="Result 2: .Growth on a solid medium, counted. takes no"
    ):
        growth.evaluate(counted("50", [50], observation="growth"), 2)
    with pytest.raises(
        ValidationError, match="Growth in a liquid medium. takes no colonies on the medium"
    ):
        growth.evaluate({**observed("growth", "growth"), "colonies": [5]}, 1)
    with pytest.raises(ValidationError, match="record what was observed"):
        growth.evaluate(observed("growth", "as_approved"), 1)
    with pytest.raises(ValidationError, match="record what was observed"):
        growth.evaluate(observed("indication", "growth"), 1)
    with pytest.raises(ValidationError, match="from 1 to 4 plates"):
        growth.evaluate(counted("50", []), 1)
    with pytest.raises(ValidationError, match="from 1 to 4 plates"):
        growth.evaluate(counted("50", [50] * 5), 1)
    with pytest.raises(ValidationError, match="whole number"):
        growth.evaluate(counted("50", [-1]), 1)
    with pytest.raises(ValidationError, match="choose what the organism checks"):
        growth.evaluate({**counted("50", [50]), "property": "sterility"}, 1)
    for field, message in (
        ("organism", "name the test organism"),
        ("strain", "culture collection"),
        ("incubation", "state the incubation"),
    ):
        with pytest.raises(ValidationError, match=message):
            growth.evaluate({**counted("50", [50]), field: "  "}, 1)


def test_a_check_passes_when_every_result_does():
    results, passed = growth.evaluate_all(PASSING_RESULTS)
    assert passed and [r["passed"] for r in results] == [True, True]
    _, passed = growth.evaluate_all([*PASSING_RESULTS, observed("inhibition", "growth", "200")])
    assert passed is False
    with pytest.raises(ValidationError, match="at least one result"):
        growth.evaluate_all([])
    with pytest.raises(ValidationError, match="at most 8 results"):
        growth.evaluate_all([counted("50", [50], strain=f"ATCC {n}") for n in range(9)])
    with pytest.raises(ValidationError, match="checked once"):
        growth.evaluate_all([counted("50", [50]), counted("40", [40], strain="atcc 6633")])


def test_colonies_are_typed_as_whole_numbers():
    assert growth.colonies_from_text("44, 46") == [44, 46]
    assert growth.colonies_from_text(" 3 4,5 ") == [3, 4, 5]
    assert growth.colonies_from_text("") == []
    with pytest.raises(ValidationError, match="whole numbers"):
        growth.colonies_from_text("44.5")


# --- Lots and checks ----------------------------------------------------------------------

on_db = pytest.mark.django_db(transaction=True)


@on_db
def test_a_culture_medium_is_a_reagent_or_a_prepared_solution(people):
    bought = make_medium(people, "MED-BUY")
    assert bought.culture_medium and bought.kind == ReagentLot.Kind.REAGENT
    prepared = make_medium(people, "MED-PREP", prepared=True)
    assert prepared.culture_medium and prepared.kind == ReagentLot.Kind.PREPARED
    with pytest.raises(ValidationError, match="reference standard is not a culture medium"):
        make_reagent(people, "STD-M", kind="reference_standard", culture_medium=True)
    with pytest.raises(ValidationError, match="volumetric solution is not a culture medium"):
        make_medium(people, "VS-M", prepared=True, volumetric=True)
    # The database refuses it too, and the flag never changes once recorded.
    with pytest.raises(IntegrityError, match="reagent_culture_medium_kind"), transaction.atomic():
        ReagentLot.objects.create(
            identifier="STD-RAW",
            kind="reference_standard",
            name="Synthetic standard",
            lot_number="RAW-1",
            received_on=bought.received_on,
            expiry_date=bought.expiry_date,
            storage_condition="2–8 °C",
            culture_medium=True,
            recorded_by=people["analyst"],
        )
    with pytest.raises(DatabaseError), transaction.atomic():
        ReagentLot.objects.filter(pk=bought.pk).update(
            culture_medium=False, revision=bought.revision + 1
        )
    plain = make_reagent(people, "RG-PLAIN", release=False)
    with pytest.raises(DatabaseError), transaction.atomic():
        ReagentLot.objects.filter(pk=plain.pk).update(
            culture_medium=True, revision=plain.revision + 1
        )


@on_db
def test_an_analyst_records_a_check_and_its_outcome_is_calculated(people):
    lot = make_medium(people)
    revision = lot.revision
    check = record_growth_check(people, lot, note="Inoculum lot SYN-INOC-1")
    assert check.passed is True and check.in_force
    assert [r["passed"] for r in check.results] == [True, True]
    assert check.results[0]["mean"] == "45" and check.results[0]["inoculum"] == "52"
    assert fresh(lot).revision == revision + 1
    event = AuditEvent.objects.get(action="reagent.growth_check_recorded")
    assert event.actor == people["analyst"] and event.reason == "Inoculum lot SYN-INOC-1"
    assert event.after["passed"] is True
    failed = record_growth_check(people, lot, FAILING, who="quality")
    assert failed.passed is False and failed.recorded_by == people["quality"]


@on_db
def test_who_records_a_check_and_on_which_lot(people):
    lot = make_medium(people)
    with pytest.raises(PermissionDenied):
        record_growth_check(people, lot, who="reviewer")
    with pytest.raises(ValidationError, match="Only a culture medium"):
        record_growth_check(people, make_reagent(people, "RG-1", release=False))
    released = make_medium(people, "MED-OK", release=True)
    with pytest.raises(ValidationError, match="while the lot awaits release"):
        record_growth_check(people, released)
    rejected = make_medium(people, "MED-NO")
    services.reject_reagent(actor=people["analyst"], reagent=rejected, reason="Damaged")
    with pytest.raises(ValidationError, match="while the lot awaits release"):
        record_growth_check(people, rejected)
    assert not GrowthPromotionCheck.objects.filter(lot__in=[lot, rejected]).exists()


@on_db
def test_what_a_check_states_is_checked_when_it_is_recorded(people):
    lot = make_medium(people)
    today = timezone.localdate()
    with pytest.raises(ValidationError, match="procedure"):
        record_growth_check(people, lot, procedure="  ")
    with pytest.raises(ValidationError, match="future"):
        record_growth_check(people, lot, read_on=today + timedelta(days=1))
    with pytest.raises(ValidationError, match="not read before"):
        record_growth_check(people, lot, read_on=lot.received_on - timedelta(days=1))
    with pytest.raises(ValidationError, match="changed since"):
        record_growth_check(people, lot, expected_revision=lot.revision - 1)
    with pytest.raises(ValidationError, match="Result 1: give the inoculum"):
        record_growth_check(people, lot, [counted("", [10])])
    # The approved lot compared with is another lot of the same medium, released and in use on
    # the day read.
    with pytest.raises(ValidationError, match="another lot"):
        record_growth_check(people, lot, compared_with=lot)
    with pytest.raises(ValidationError, match="approved lot in use"):
        record_growth_check(people, lot, compared_with=make_medium(people, "MED-WAIT"))
    with pytest.raises(ValidationError, match="same medium"):
        record_growth_check(people, lot, compared_with=make_reagent(people, "RG-REL"))
    other = make_medium(people, "MED-OTHER", release=True, name="Synthetic MacConkey agar")
    with pytest.raises(ValidationError, match="same medium"):
        record_growth_check(people, lot, compared_with=other)
    used_up = make_medium(people, "MED-USED", release=True)
    services.use_up_reagent(
        actor=people["analyst"],
        reagent=fresh(used_up),
        expected_revision=fresh(used_up).revision,
        reason="Finished",
    )
    with pytest.raises(ValidationError, match="approved lot in use"):
        record_growth_check(people, lot, compared_with=fresh(used_up))
    short = make_medium(people, "MED-SHORT", release=True, expiry_days=0)
    tomorrow = timezone.localdate() + timedelta(days=1)
    assert "not an approved lot in use on the day read" in services.compared_with_refusal(
        lot, short, tomorrow
    )
    assert services.compared_with_refusal(lot, short, timezone.localdate()) == ""
    # The same medium is named without regard to case.
    approved = make_medium(
        people, "MED-APPROVED", release=True, name="SYNTHETIC casein soya bean digest agar"
    )
    check = record_growth_check(
        people, lot, [counted("80", [55], reference="60")], compared_with=approved
    )
    assert check.compared_with == approved and check.results[0]["expected"] == "60"
    assert GrowthPromotionCheck.objects.filter(lot=lot).count() == 1


@on_db
def test_a_medium_is_released_only_on_a_passing_check_in_force(people):
    lot = make_medium(people)
    assert growth_refusal(lot).startswith("Culture medium with no growth-promotion check")
    with pytest.raises(ValidationError, match="no growth-promotion check"):
        release_lot(people, fresh(lot))
    failed = record_growth_check(people, lot, FAILING)
    record_growth_check(people, lot)
    with pytest.raises(ValidationError, match=f"read on {failed.read_on.isoformat()}, failed"):
        release_lot(people, fresh(lot))
    assert fresh(lot).state == ReagentLot.State.RECEIVED
    assert not ElectronicSignature.objects.filter(
        object_type="laboratory.reagentlot", object_id=str(lot.pk)
    )
    services.set_aside_growth_check(
        actor=people["quality"],
        pin=PIN,
        check=fresh(failed),
        expected_revision=failed.revision,
        lot_revision=fresh(lot).revision,
        reason="The inoculum's count was 260 CFU: the test was not valid.",
    )
    released = release_lot(people, fresh(lot))
    assert released.state == ReagentLot.State.RELEASED
    # A lot that is not a culture medium is released as before.
    assert release_lot(people, make_reagent(people, "RG-PLAIN", release=False)).released_at


@on_db
def test_whoever_recorded_a_check_does_not_release_the_lot(people):
    both = people["analyst2"]
    both.groups.add(Group.objects.get_or_create(name="reviewer")[0])
    lot = make_medium(people)
    record_growth_check(people, lot, who="analyst2")
    with pytest.raises(PermissionDenied, match="growth-promotion check of this lot"):
        services.release_reagent(
            actor=both,
            pin=PIN,
            reagent=fresh(lot),
            expected_revision=fresh(lot).revision,
            reason="Release",
        )
    assert services.release_refusal(fresh(lot), both)
    assert release_lot(people, fresh(lot)).state == ReagentLot.State.RELEASED


@on_db
def test_whoever_set_a_check_aside_does_not_release_the_lot(people):
    both = people["quality2"]
    both.groups.add(Group.objects.get_or_create(name="reviewer")[0])
    lot = make_medium(people)
    failed = record_growth_check(people, lot, FAILING)
    record_growth_check(people, lot, who="analyst2")
    services.set_aside_growth_check(
        actor=both,
        pin=PIN,
        check=failed,
        expected_revision=failed.revision,
        lot_revision=fresh(lot).revision,
        reason="Inoculum out of range",
    )
    assert "set aside a growth-promotion check" in services.release_refusal(fresh(lot), both)
    with pytest.raises(PermissionDenied, match="set aside a growth-promotion check"):
        services.release_reagent(
            actor=both,
            pin=PIN,
            reagent=fresh(lot),
            expected_revision=fresh(lot).revision,
            reason="Release",
        )
    assert release_lot(people, fresh(lot)).state == ReagentLot.State.RELEASED


@on_db
def test_quality_sets_a_check_aside_with_a_signature(people):
    lot = make_medium(people)
    check = record_growth_check(people, lot, FAILING)
    lot_revision = fresh(lot).revision
    done = services.set_aside_growth_check(
        actor=people["quality"],
        pin=PIN,
        check=check,
        expected_revision=check.revision,
        lot_revision=lot_revision,
        reason="Contaminated plate",
    )
    assert done.state == GrowthPromotionCheck.State.SET_ASIDE and not done.in_force
    assert done.set_aside_by == people["quality"] and done.set_aside_reason == "Contaminated plate"
    assert fresh(lot).revision == lot_revision + 1
    signature = ElectronicSignature.objects.get(
        object_type="laboratory.growthpromotioncheck", object_id=str(check.pk)
    )
    assert signature.meaning == "set_aside" and signature.signer == people["quality"]
    assert AuditEvent.objects.filter(action="reagent.growth_check_set_aside").exists()
    assert growth_refusal(fresh(lot)).startswith("Culture medium with no growth-promotion check")
    with pytest.raises(ValidationError, match="already set aside"):
        services.set_aside_growth_check(
            actor=people["quality2"],
            pin=PIN,
            check=fresh(check),
            expected_revision=fresh(check).revision,
            lot_revision=fresh(lot).revision,
            reason="Again",
        )


@on_db
def test_whoever_recorded_a_check_never_sets_it_aside_whatever_roles_they_hold(people):
    lot = make_medium(people)
    check = record_growth_check(people, lot, FAILING, who="quality")
    with pytest.raises(PermissionDenied, match="You recorded this check"):
        services.set_aside_growth_check(
            actor=people["quality"],
            pin=PIN,
            check=check,
            expected_revision=check.revision,
            lot_revision=fresh(lot).revision,
            reason="Not valid",
        )
    for who in ("analyst", "reviewer"):
        with pytest.raises(PermissionDenied):
            services.set_aside_growth_check(
                actor=people[who],
                pin=PIN,
                check=check,
                expected_revision=check.revision,
                lot_revision=fresh(lot).revision,
                reason="Not valid",
            )
    assert fresh(check).in_force
    assert not ElectronicSignature.objects.filter(object_type="laboratory.growthpromotioncheck")


@on_db
def test_a_wrong_pin_or_a_stale_page_sets_nothing_aside(people):
    lot = make_medium(people)
    check = record_growth_check(people, lot, FAILING)
    with pytest.raises(ValidationError):
        services.set_aside_growth_check(
            actor=people["quality"],
            pin="00000000",
            check=check,
            expected_revision=check.revision,
            lot_revision=fresh(lot).revision,
            reason="Not valid",
        )
    assert AuditEvent.objects.filter(action="signature.denied", actor=people["quality"]).exists()
    stale_lot = fresh(lot).revision
    record_growth_check(people, lot, who="analyst2")
    with pytest.raises(ValidationError, match="lot changed"):
        services.set_aside_growth_check(
            actor=people["quality"],
            pin=PIN,
            check=check,
            expected_revision=check.revision,
            lot_revision=stale_lot,
            reason="Not valid",
        )
    with pytest.raises(ValidationError, match="Record changed"):
        services.set_aside_growth_check(
            actor=people["quality"],
            pin=PIN,
            check=check,
            expected_revision=check.revision - 1,
            lot_revision=fresh(lot).revision,
            reason="Not valid",
        )
    assert fresh(check).in_force


@on_db
def test_a_check_of_a_released_or_rejected_lot_is_never_set_aside(people):
    lot = make_medium(people, release=True)
    check = GrowthPromotionCheck.objects.get(lot=lot)
    with pytest.raises(ValidationError, match="while the lot awaits release"):
        services.set_aside_growth_check(
            actor=people["quality"],
            pin=PIN,
            check=check,
            expected_revision=check.revision,
            lot_revision=fresh(lot).revision,
            reason="Late",
        )
    rejected = make_medium(people, "MED-REJ")
    failed = record_growth_check(people, rejected, FAILING)
    services.reject_reagent(actor=people["reviewer"], reagent=rejected, reason="Failed check")
    with pytest.raises(ValidationError, match="while the lot awaits release"):
        services.set_aside_growth_check(
            actor=people["quality"],
            pin=PIN,
            check=failed,
            expected_revision=failed.revision,
            lot_revision=fresh(rejected).revision,
            reason="Late",
        )


@on_db
def test_a_check_recorded_while_the_lot_is_being_released_stops_the_release(people, monkeypatch):
    lot = make_medium(people)
    record_growth_check(people, lot)
    reviewed = fresh(lot)

    def failing_check():
        return record_growth_check(people, reviewed, FAILING, who="analyst2")

    def release():
        return release_lot(people, reviewed)

    outcome = run_interleaved(monkeypatch, growth, "evaluate_all", failing_check, release)
    assert isinstance(outcome["first"], GrowthPromotionCheck)
    assert isinstance(outcome["second"], ValidationError)
    assert "Record changed" in str(outcome["second"])
    assert fresh(lot).state == ReagentLot.State.RECEIVED


@on_db
def test_a_check_set_aside_while_the_lot_is_being_released_stops_the_release(people, monkeypatch):
    lot = make_medium(people)
    passed = record_growth_check(people, lot)
    reviewed = fresh(lot)

    def set_aside():
        return services.set_aside_growth_check(
            actor=people["quality"],
            pin=PIN,
            check=passed,
            expected_revision=passed.revision,
            lot_revision=reviewed.revision,
            reason="Wrong organism plated",
        )

    def release():
        return release_lot(people, reviewed)

    outcome = run_interleaved(monkeypatch, services, "_bump", set_aside, release)
    assert isinstance(outcome["first"], GrowthPromotionCheck)
    assert isinstance(outcome["second"], ValidationError)
    assert fresh(lot).state == ReagentLot.State.RECEIVED


@on_db
def test_the_bench_names_the_check_a_medium_was_released_on(people):
    lot = make_medium(people, release=True)
    check = GrowthPromotionCheck.objects.get(lot=lot)
    finding = reagent_eligibility(fresh(lot))
    assert finding.ok and finding.evidence["growth_promotion"] == check.pk
    assert "growth_promotion" not in reagent_eligibility(make_reagent(people, "RG-B")).evidence


@on_db
def test_the_list_finds_media_awaiting_a_passing_check(people):
    waiting = make_medium(people, "MED-A")
    failed = make_medium(people, "MED-B")
    record_growth_check(people, failed, FAILING)
    ready = make_medium(people, "MED-C")
    record_growth_check(people, ready)
    make_medium(people, "MED-D", release=True)
    make_reagent(people, "RG-E", release=False)
    found = reagent_filter(ReagentLot.objects.all(), "growth")
    assert {lot.identifier for lot in found} == {waiting.identifier, failed.identifier}


@on_db
def test_the_database_keeps_checks_as_recorded(people):
    lot = make_medium(people)
    check = record_growth_check(people, lot)
    released = make_medium(people, "MED-REL", release=True)
    kept = GrowthPromotionCheck.objects.get(lot=released)
    plain = make_reagent(people, "RG-PLAIN", release=False)
    base = {
        "read_on": timezone.localdate(),
        "procedure": "SOP",
        "results": [{"passed": True}],
        "passed": True,
        "recorded_by": people["analyst"],
    }
    changes = [
        # What a check records never changes, and it is never deleted.
        lambda: GrowthPromotionCheck.objects.filter(pk=check.pk).update(
            results=[], revision=check.revision + 1
        ),
        lambda: GrowthPromotionCheck.objects.filter(pk=check.pk).update(
            passed=False, revision=check.revision + 1
        ),
        lambda: GrowthPromotionCheck.objects.filter(pk=check.pk).delete(),
        # It is set aside only with its marks, advancing its revision, while the lot awaits
        # release.
        lambda: GrowthPromotionCheck.objects.filter(pk=check.pk).update(
            state="set_aside",
            set_aside_by=people["quality"],
            set_aside_at=timezone.now(),
            set_aside_reason="Late",
        ),
        lambda: GrowthPromotionCheck.objects.filter(pk=check.pk).update(
            state="set_aside", revision=check.revision + 1
        ),
        lambda: GrowthPromotionCheck.objects.filter(pk=kept.pk).update(
            state="set_aside",
            set_aside_by=people["quality"],
            set_aside_at=timezone.now(),
            set_aside_reason="After release",
            revision=kept.revision + 1,
        ),
        # A check is inserted in force, for a culture medium awaiting release, passed exactly
        # when every result passed.
        lambda: GrowthPromotionCheck.objects.create(lot=plain, **base),
        lambda: GrowthPromotionCheck.objects.create(lot=released, **base),
        lambda: GrowthPromotionCheck.objects.create(
            lot=lot, **{**base, "results": [{"passed": False}]}
        ),
        lambda: GrowthPromotionCheck.objects.create(lot=lot, **{**base, "results": []}),
        lambda: GrowthPromotionCheck.objects.create(lot=lot, **{**base, "passed": False}),
        lambda: GrowthPromotionCheck.objects.create(
            lot=lot, **{**base, "results": [{"passed": "true"}]}
        ),
        lambda: GrowthPromotionCheck.objects.create(lot=lot, state="set_aside", **base),
    ]
    for change in changes:
        with pytest.raises((DatabaseError, IntegrityError)), transaction.atomic():
            change()
    assert fresh(check).results == check.results and fresh(check).in_force


@on_db
def test_the_database_releases_a_medium_only_on_a_passing_check(people):
    lot = make_medium(people)
    release = {"state": "released", "released_at": timezone.now(), "revision": lot.revision + 1}
    with pytest.raises(DatabaseError, match="passing growth-promotion check"):
        with transaction.atomic():
            ReagentLot.objects.filter(pk=lot.pk).update(**release)
    record_growth_check(people, lot)
    record_growth_check(people, lot, FAILING, who="analyst2")
    release["revision"] = fresh(lot).revision + 1
    with pytest.raises(DatabaseError, match="passing growth-promotion check"):
        with transaction.atomic():
            ReagentLot.objects.filter(pk=lot.pk).update(**release)
    # Never inserted released.
    source = fresh(lot)
    with pytest.raises(DatabaseError, match="recorded awaiting release"):
        with transaction.atomic():
            ReagentLot.objects.create(
                identifier="MED-RAW",
                kind="reagent",
                name="Synthetic agar",
                lot_number="RAW-1",
                received_on=source.received_on,
                expiry_date=source.expiry_date,
                storage_condition="2–8 °C",
                culture_medium=True,
                recorded_by=people["analyst"],
                state="released",
                released_at=timezone.now(),
            )
    assert fresh(lot).state == ReagentLot.State.RECEIVED
