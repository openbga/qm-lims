"""Isolates of a lot's tests and their identifications: the services, their refusals, what the
lot's QC disposition reads of them and the database guards, on PostgreSQL."""

from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.utils import timezone

from analytical import gates, isolates, services
from analytical.models import Isolate, IsolateIdentification
from core.models import AuditEvent, ElectronicSignature
from quality.models import Lot

from .conftest import PIN, fresh

pytestmark = pytest.mark.django_db(transaction=True)

CODES = ("tamc", "pathogen", "appearance")
OBSERVED = "Synthetic: no characteristic colonies after enrichment"
SPECIES = {
    "level": "species",
    "genus": "Bacillus",
    "species": "subtilis",
    "gram": "positive",
    "form": "spore_rods",
    "method": "maldi",
    "system": "Synthetic mass spectrometer, library v1",
    "confidence": "2.30",
    "contract_laboratory": None,
    "report_reference": "",
    "note": "",
}


@pytest.fixture
def micro(people, make_lot):
    lot, sample = make_lot("SYN-ISO-LOT", tests=CODES)
    created, holds = services.assign_tests(
        actor=people["analyst"], sample=sample, reason="Required tests"
    )
    assert holds == []
    return lot, {t.test_code: t for t in created}


def count(people, test, *values, who="analyst"):
    for value in values:
        qualifier = "<" if value.startswith("<") else ""
        services.record_observation(
            actor=people[who],
            test=test,
            value=Decimal(value.lstrip("<")),
            qualifier=qualifier,
            raw_reference="Synthetic plate record MB-1",
        )
    return fresh(test)


def outcome(people, test, *outcomes):
    for code in outcomes:
        services.record_observation(
            actor=people["analyst"],
            test=test,
            outcome=code,
            observed_text=OBSERVED,
            raw_reference="Synthetic enrichment record MB-2",
        )
    return fresh(test)


def pick(people, test, who="analyst"):
    return isolates.record_isolate(
        actor=people[who], test=fresh(test), colony="Synthetic: large cream rough colony, 1:10"
    )


def identify(people, isolate, who="analyst2", reason="", **values):
    isolate.refresh_from_db()
    return isolates.record_identification(
        actor=people[who],
        isolate=isolate,
        expected_revision=isolate.revision,
        reason=reason,
        **{**SPECIES, "identified_on": timezone.localdate(), **values},
    )


def sign(people, identification, who="reviewer"):
    identification.refresh_from_db()
    return isolates.review_identification(
        actor=people[who],
        pin=PIN,
        identification=identification,
        expected_revision=identification.revision,
        reason="Synthetic identification review",
    )


def guarded(sql, params=(), match=None):
    with pytest.raises(DatabaseError, match=match):
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(sql, params)


# Recording an isolate -------------------------------------------------------------------------


def test_an_isolate_comes_from_a_count_that_shows_colonies(people, micro):
    lot, tests = micro
    tamc = tests["tamc"]
    assert isolates.takes_isolates(tamc)
    assert "no replicate that shows colonies" in isolates.isolate_refusal(fresh(tamc))
    with pytest.raises(ValidationError, match="no replicate that shows colonies"):
        pick(people, tamc)
    tamc = count(people, tamc, "<10", "0")
    with pytest.raises(ValidationError, match="no replicate that shows colonies"):
        pick(people, tamc)
    corrected = tamc.current_observations().get(replicate=2)
    services.correct_observation(
        actor=people["analyst"],
        observation=corrected,
        value=Decimal("20"),
        raw_reference="Synthetic plate record MB-1",
        reason="Synthetic: colonies on the 1:10 plate were missed",
    )
    revision = fresh(lot).revision
    isolate = pick(people, tamc)
    assert isolate.identifier == f"LI-{isolate.pk}"
    assert (isolate.test_id, isolate.revision) == (tamc.pk, 1)
    assert fresh(lot).revision == revision + 1
    event = AuditEvent.objects.get(action="lot_isolate.recorded")
    assert event.actor == people["analyst"]
    assert event.after["identifier"] == isolate.identifier
    assert event.after["test"]["test_code"] == "tamc"
    assert event.after["replicates"] == [{"replicate": 2, "value": "20"}]


def test_a_presence_or_absence_test_takes_isolates_before_its_result(people, micro):
    _, tests = micro
    pathogen = tests["pathogen"]
    assert isolates.isolate_refusal(fresh(pathogen)) == ""
    isolate = pick(people, pathogen)  # a suspect colony, confirmed by identification
    assert isolate.test_id == pathogen.pk
    assert "replicates" not in AuditEvent.objects.get(action="lot_isolate.recorded").after


def test_other_tests_roles_and_colony_are_refused(people, micro):
    _, tests = micro
    appearance = tests["appearance"]
    assert not isolates.takes_isolates(appearance)
    with pytest.raises(ValidationError, match="neither a count in CFU nor a test for"):
        pick(people, appearance)
    pathogen = tests["pathogen"]
    for who in ("reviewer", "quality", "auditor"):
        with pytest.raises(PermissionDenied):
            pick(people, pathogen, who=who)
    with pytest.raises(ValidationError) as refused:
        isolates.record_isolate(actor=people["analyst"], test=pathogen, colony="   ")
    assert "colony" in refused.value.message_dict
    assert not Isolate.objects.exists()
    assert not AuditEvent.objects.filter(action="lot_isolate.recorded").exists()


def test_a_released_lot_takes_no_isolate_but_a_rejected_one_does(people, micro, make_lot):
    lot, tests = micro
    decision = {"decision": "rejected", "schema": "synthetic/1"}
    Lot.objects.filter(pk=lot.pk).update(state="rejected", disposition_evidence=decision)
    revision = fresh(lot).revision
    isolate = pick(people, tests["pathogen"])
    sign(people, identify(people, isolate))
    assert fresh(lot).revision == revision  # a rejected lot never changes again
    other, sample = make_lot("SYN-ISO-RELEASED", tests=CODES)
    created, _ = services.assign_tests(actor=people["analyst"], sample=sample, reason="Tests")
    Lot.objects.filter(pk=other.pk).update(state="released")
    pathogen = next(t for t in created if t.test_code == "pathogen")
    with pytest.raises(ValidationError, match="released: the isolates of its tests"):
        pick(people, pathogen)


# Identifications ------------------------------------------------------------------------------


def test_identification_is_recorded_replaced_and_reviewed_independently(people, micro):
    lot, tests = micro
    isolate = pick(people, tests["pathogen"])
    first = identify(people, isolate, level="genus", species="", genus=" bacillus ")
    assert (first.genus, first.organism, first.state) == (
        "Bacillus",
        "Bacillus sp.",
        "awaiting_review",
    )
    assert fresh(isolate).revision == 2
    # The recorder of the isolate or of the identification never reviews it.
    for who in ("analyst", "analyst2"):
        assert isolates.review_denial(people[who], fresh(isolate), first)
    multi_isolate = pick(people, tests["pathogen"], who="multi")
    by_multi = identify(people, multi_isolate)
    with pytest.raises(PermissionDenied):
        sign(people, by_multi, who="multi")
    # A replacement needs a reason and a change; the earlier one is kept.
    with pytest.raises(ValidationError) as refused:
        identify(people, isolate, level="genus", species="", genus="Bacillus")
    assert "reason" in refused.value.message_dict
    with pytest.raises(ValidationError, match="Nothing was changed"):
        identify(people, isolate, level="genus", species="", genus="Bacillus", reason="Again")
    second = identify(people, isolate, reason="Synthetic: MALDI-TOF named the species")
    assert second.replaces_id == first.pk and second.organism == "Bacillus subtilis"
    with pytest.raises(ValidationError, match="later identification replaces"):
        sign(people, first)
    revision = fresh(lot).revision
    signed = sign(people, second)
    assert signed.state == "reviewed" and signed.content["schema"] == SCHEMA
    assert signed.content["isolate"]["test"]["lot"] == lot.number
    assert signed.content["identification"]["organism"] == "Bacillus subtilis"
    assert fresh(lot).revision == revision + 1
    signature = ElectronicSignature.objects.get(
        object_type="analytical.isolateidentification", object_id=str(second.pk)
    )
    assert (signature.meaning, signature.signer) == ("reviewed", people["reviewer"])
    assert AuditEvent.objects.filter(action="lot_isolate.identification_recorded").count() == 3
    with pytest.raises(ValidationError, match="already reviewed"):
        sign(people, second, who="reviewer2")


SCHEMA = isolates.SCHEMA


def test_identification_checks_and_stale_pages(people, micro):
    _, tests = micro
    isolate = pick(people, tests["pathogen"])
    with pytest.raises(PermissionDenied):
        identify(people, isolate, who="reviewer")
    with pytest.raises(ValidationError) as refused:
        identify(people, isolate, identified_on=timezone.localdate().replace(year=2000))
    assert "identified_on" in refused.value.message_dict
    with pytest.raises(ValidationError) as refused:
        identify(people, isolate, level="none", genus="", species="", method="", note="")
    assert "note" in refused.value.message_dict
    with pytest.raises(ValidationError, match="Record changed"):
        isolates.record_identification(
            actor=people["analyst2"],
            isolate=isolate,
            expected_revision=isolate.revision + 1,
            **{**SPECIES, "identified_on": timezone.localdate()},
        )
    identification = identify(people, isolate)
    with pytest.raises(ValidationError, match="Record changed"):
        isolates.review_identification(
            actor=people["reviewer"],
            pin=PIN,
            identification=identification,
            expected_revision=identification.revision + 1,
            reason="Synthetic",
        )


def test_a_wrong_pin_signs_nothing_and_its_failure_is_kept(people, micro):
    _, tests = micro
    identification = identify(people, pick(people, tests["pathogen"]))
    with pytest.raises(ValidationError):
        isolates.review_identification(
            actor=people["reviewer"],
            pin="00000000",
            identification=identification,
            expected_revision=identification.revision,
            reason="Synthetic",
        )
    assert fresh(identification).state == "awaiting_review"
    assert AuditEvent.objects.filter(action="signature.denied", actor=people["reviewer"]).exists()


def test_the_isolates_of_a_released_lot_do_not_change(people, micro):
    lot, tests = micro
    isolate = pick(people, tests["pathogen"])
    sign(people, identify(people, isolate))
    Lot.objects.filter(pk=lot.pk).update(state="released")
    with pytest.raises(ValidationError, match="released"):
        identify(people, isolate, reason="Synthetic", level="genus", species="")
    with pytest.raises(ValidationError, match="released"):
        pick(people, tests["pathogen"])
    isolate = Isolate.objects.select_related("test__lot").get(pk=isolate.pk)
    assert "released" in isolates.review_denial(
        people["reviewer"], isolate, isolates.current_identification(isolate)
    )


# A count corrected to no growth ---------------------------------------------------------------


def test_a_count_an_isolate_came_from_keeps_its_colonies(people, micro):
    _, tests = micro
    tamc = count(people, tests["tamc"], "<10", "30")
    pick(people, tamc)
    growth = tamc.current_observations().get(replicate=2)
    with pytest.raises(ValidationError, match="keeps a replicate that shows colonies"):
        services.correct_observation(
            actor=people["analyst"],
            observation=growth,
            value=Decimal("10"),
            qualifier="<",
            raw_reference="Synthetic plate record MB-1",
            reason="Synthetic",
        )
    assert tamc.current_observations().get(replicate=2).value_text == "30"
    # Another value that still shows colonies is accepted.
    services.correct_observation(
        actor=people["analyst"],
        observation=growth,
        value=Decimal("40"),
        raw_reference="Synthetic plate record MB-1",
        reason="Synthetic: transcription error",
    )


# The lot's QC disposition ---------------------------------------------------------------------


def test_the_disposition_waits_for_reviewed_identifications(people, micro):
    lot, tests = micro
    isolate = pick(people, tests["pathogen"])
    found = [b for b in gates.lot_blockers(lot) if isolate.identifier in b]
    assert found == [
        f"{isolate.identifier} from {tests['pathogen'].label} pathogen, sample "
        "SYN-ISO-LOT-S1 awaits identification."
    ]
    identification = identify(people, isolate)
    assert any("awaits independent review" in b for b in gates.lot_blockers(lot))
    sign(people, identification)
    assert not any(isolate.identifier in b for b in gates.lot_blockers(lot))
    # Whoever recorded the isolate or its identification authored the lot's data.
    authors = gates.lot_author_ids(lot)
    assert {people["analyst"].pk, people["analyst2"].pk} <= authors
    assert people["reviewer"].pk not in authors
    notices = [n for n in gates.lot_notices(lot) if "Isolates from the lot's tests" in n]
    assert notices and "Bacillus subtilis" in notices[0]
    frozen = gates.lot_evidence(lot)["isolates"]
    assert [(i["identifier"], i["reviewed"]) for i in frozen] == [(isolate.identifier, True)]
    assert frozen[0]["identification_hash"] == fresh(identification).content_hash


def test_evidence_of_a_lot_without_isolates_keeps_its_shape(people, micro):
    lot, _ = micro
    assert "isolates" not in gates.lot_evidence(lot)
    assert not any("Isolates" in n for n in gates.lot_notices(lot))


# Database guards ------------------------------------------------------------------------------


def test_the_database_guards_isolates_and_identifications(people, micro):
    lot, tests = micro
    isolate = pick(people, tests["pathogen"])
    identification = identify(people, isolate)
    guarded("DELETE FROM analytical_isolate WHERE id = %s", [isolate.pk], "never deleted")
    guarded(
        "UPDATE analytical_isolate SET colony = 'x', revision = revision + 1 WHERE id = %s",
        [isolate.pk],
        "never changed",
    )
    guarded(
        "INSERT INTO analytical_isolate (test_id, colony, recorded_by_id, recorded_at, revision)"
        " VALUES (%s, 'x', %s, now(), 1)",
        [tests["appearance"].pk, people["analyst"].pk],
        "count in CFU or a test for the presence",
    )
    guarded(
        "INSERT INTO analytical_isolate (test_id, colony, recorded_by_id, recorded_at, revision)"
        " VALUES (%s, 'x', %s, now(), 1)",
        [tests["tamc"].pk, people["analyst"].pk],
        "shows colonies",
    )
    guarded(
        "DELETE FROM analytical_isolateidentification WHERE id = %s",
        [identification.pk],
        "never deleted",
    )
    guarded(
        "UPDATE analytical_isolateidentification SET genus = 'Other' WHERE id = %s",
        [identification.pk],
        "changes only once",
    )
    with pytest.raises(IntegrityError):
        with transaction.atomic():
            IsolateIdentification.objects.filter(pk=identification.pk).update(
                state="reviewed", revision=2
            )
    # A lot is not released while an isolate of its tests has no reviewed identification.
    guarded(
        "UPDATE quality_lot SET state = 'released' WHERE id = %s",
        [lot.pk],
        "reviewed identification",
    )
    sign(people, identification)
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute("UPDATE quality_lot SET state = 'released' WHERE id = %s", [lot.pk])
    guarded(
        "INSERT INTO analytical_isolate (test_id, colony, recorded_by_id, recorded_at, revision)"
        " VALUES (%s, 'x', %s, now(), 1)",
        [tests["pathogen"].pk, people["analyst"].pk],
        "released lot",
    )


def test_the_database_refuses_a_count_corrected_to_no_growth(people, micro):
    _, tests = micro
    tamc = count(people, tests["tamc"], "<10", "30")
    pick(people, tamc)
    growth = tamc.current_observations().get(replicate=2)
    with pytest.raises(DatabaseError, match="not corrected to no growth"):
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(
                "INSERT INTO analytical_observation (test_id, replicate, value, qualifier, "
                "outcome, value_text, observed_text, unit, raw_reference, supersedes_id, reason, "
                "eligibility, recorded_by_id, recorded_at, inputs, calculation, source) "
                "SELECT test_id, replicate, 10, '<', '', '<10', '', unit, raw_reference, id, "
                "'x', eligibility, recorded_by_id, now(), inputs, calculation, source "
                "FROM analytical_observation WHERE id = %s",
                [growth.pk],
            )


def test_a_contract_laboratory_correction_keeps_the_colonies(people, micro):
    from .test_contract_results import report

    _, tests = micro
    tamc = tests["tamc"]
    report(people, tamc, "30", "10")
    pick(people, tamc)
    with pytest.raises(ValidationError, match="keeps a replicate that shows colonies"):
        report(
            people,
            tamc,
            readings=[
                {"value": Decimal("10"), "qualifier": "<", "outcome": "", "observed_text": ""}
            ]
            * 2,
            reason="Synthetic: the laboratory corrected its report",
        )
    # Replacing each replicate in turn, the count still shows colonies at the end.
    report(people, tamc, "10", "40", reason="Synthetic: replicates were swapped")


def test_a_stability_or_reassessment_test_takes_no_isolate():
    from analytical.models import AnalyticalTest

    assert "not of a stability pull or a reassessment" in isolates.isolate_refusal(
        AnalyticalTest(lot=None)
    )


def test_a_page_without_a_revision_replaces_nothing(people, micro):
    _, tests = micro
    isolate = pick(people, tests["pathogen"])
    with pytest.raises(ValidationError, match="Record changed"):
        isolates.record_identification(
            actor=people["analyst2"],
            isolate=isolate,
            expected_revision=None,
            **{**SPECIES, "identified_on": timezone.localdate()},
        )


def test_the_notice_says_which_isolates_still_wait(people, micro):
    lot, tests = micro
    waiting = pick(people, tests["pathogen"])
    unreviewed = pick(people, tests["pathogen"])
    identify(people, unreviewed)
    notice = next(n for n in gates.lot_notices(lot) if n.startswith("Isolates"))
    assert f"{waiting.identifier} awaiting identification" in notice
    assert f"{unreviewed.identifier} Bacillus subtilis, awaiting review" in notice
    assert "does not block the disposition by itself" in notice


def test_the_database_refuses_identifications_once_released_or_replaced(people, micro):
    lot, tests = micro
    isolate = pick(people, tests["pathogen"])
    first = identify(people, isolate)
    second = identify(people, isolate, reason="Synthetic: sequenced", species="cereus")
    guarded(
        "UPDATE analytical_isolateidentification SET state = 'reviewed', revision = 2, "
        "reviewed_at = now(), content = '{}', content_hash = 'x' WHERE id = %s",
        [first.pk],
        "replaced identification is not reviewed",
    )
    sign(people, second)
    Lot.objects.filter(pk=lot.pk).update(state="released")
    guarded(
        "INSERT INTO analytical_isolateidentification (isolate_id, level, genus, species, gram, "
        "form, method, system, confidence, identified_on, report_reference, note, replaces_id, "
        "reason, recorded_by_id, recorded_at, state, content_hash, revision) VALUES (%s, "
        "'genus', 'Bacillus', '', '', '', 'maldi', '', '', current_date, '', '', %s, 'x', %s, "
        "now(), 'awaiting_review', '', 1)",
        [isolate.pk, second.pk, people["analyst"].pk],
        "released lot",
    )
