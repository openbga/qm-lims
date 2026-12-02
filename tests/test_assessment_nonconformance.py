"""The nonconformance of an impact assessment: recorded at the start or from the record,
corrected with a reason, required at the conclusion of an assessment that found a record
affected and kept by it, guarded in the database, and listed by the lot record export and the
product review data (synthetic data only)."""

import json

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, connection, transaction

from impact import services
from nonconformances import services as nonconformances
from nonconformances.models import Nonconformance
from nonconformances.services import Reference
from reporting import lot_record
from tests.test_impact_assessment import (
    DECISION,
    begin,
    conclude,
    decide_all,
    fresh,
    reviewed_world,
    used,
)

pytestmark = pytest.mark.django_db(transaction=True)

NC = Reference("Synthetic QMS", "NC-SYN-0100", "https://qms.example.invalid/nc/100")


@pytest.fixture
def world(django_user_model):
    return reviewed_world(django_user_model)


def assessed(world, **values):
    used(world, world["tests"]["impurity"], world["balance"])
    return begin(world, **values)


def note(world, assessment, entered=NC, who="author", reason=""):
    assessment = fresh(assessment)
    return services.record_nonconformance(
        actor=world["people"][who],
        assessment=assessment,
        expected_revision=assessment.revision,
        entered=entered,
        reason=reason,
    )


def test_the_start_records_the_nonconformance_raised_with_it(world):
    assessment = assessed(world, nonconformance=NC)
    row = nonconformances.current(assessment)
    assert (row.step, row.recorded_by, row.number) == (
        "start",
        world["people"]["author"],
        "NC-SYN-0100",
    )
    assert assessment.revision == 1  # part of the start, not a change after it
    assert assessment.quality_reference == "DEV-SYN-0042"  # the reference by hand stays beside it


def test_quality_records_and_corrects_it_from_the_record(world):
    assessment = assessed(world)
    revision = fresh(assessment).revision
    with pytest.raises(PermissionDenied):
        note(world, assessment, who="reviewer")  # an assessment's reference is quality's
    row = note(world, assessment)
    assert fresh(assessment).revision == revision + 1
    with pytest.raises(ValidationError, match="changed since you opened it"):
        services.record_nonconformance(
            actor=world["people"]["author"],
            assessment=fresh(assessment),
            expected_revision=revision,
            entered=Reference("Synthetic QMS", "NC-SYN-0101"),
            reason="Stale page",
        )
    corrected = note(
        world, assessment, Reference("Synthetic QMS", "NC-SYN-0101"), reason="Mistyped"
    )
    assert (corrected.pk, corrected.number, corrected.revision) == (row.pk, "NC-SYN-0101", 2)
    with pytest.raises(ValidationError, match="already recorded"):
        decide_all(world, assessment, decision=DECISION.AFFECTED, follow_up="Retest")
        conclude(world, assessment, nonconformance=Reference("Other QMS", "NC-1"))


def test_an_assessment_that_found_a_record_affected_keeps_its_nonconformance(world):
    assessment = assessed(world)
    decide_all(world, assessment, decision=DECISION.AFFECTED, follow_up="Retest")
    with pytest.raises(ValidationError, match="found a record affected"):
        conclude(world, assessment)
    with pytest.raises(ValidationError, match="not both"):
        conclude(world, assessment, nonconformance=NC, no_nonconformance_reason="Not needed")
    assert fresh(assessment).state == "open"
    done = conclude(world, assessment, nonconformance=NC)
    row = nonconformances.current(done)
    assert (row.step, row.recorded_by) == ("conclusion", world["people"]["approver"])
    assert done.evidence["nonconformance"] == nonconformances.content(row)
    # The reference is no longer changed once the assessment is concluded.
    with pytest.raises(ValidationError, match="no longer open"):
        note(world, done, Reference("Synthetic QMS", "NC-SYN-0102"), reason="Late")


def test_the_reason_none_is_needed_is_kept_and_nothing_is_kept_when_none_is_needed(world):
    assessment = assessed(world)
    decide_all(world, assessment, decision=DECISION.AFFECTED, follow_up="Retest")
    done = conclude(world, assessment, no_nonconformance_reason="Synthetic: handled by NC-0")
    assert done.evidence["nonconformance"] == {
        "kind": "not_needed",
        "reason": "Synthetic: handled by NC-0",
    }
    clear = assessed(world, title="A second synthetic check")
    decide_all(world, clear)  # not affected
    concluded = conclude(world, clear)
    assert "nonconformance" not in concluded.evidence  # the evidence keeps its shape


def test_the_database_keeps_the_reference_of_an_assessment(world):
    assessment = assessed(world)
    row = note(world, assessment)

    def raw(sql, params):
        with pytest.raises(DatabaseError):
            with transaction.atomic(), connection.cursor() as cursor:
                cursor.execute(sql, params)

    raw("DELETE FROM nonconformances_nonconformance WHERE id = %s", [row.pk])
    raw(
        "INSERT INTO nonconformances_nonconformance (assessment_id, investigation_id, system, "
        "number, link, step, recorded_by_id, recorded_at, revision) VALUES (%s, %s, 'QMS', "
        "'NC-2', '', 'record', %s, now(), 1)",
        [assessment.pk, world["tests"]["impurity"].pk, world["people"]["author"].pk],
    )  # one subject only
    decide_all(world, assessment, decision=DECISION.AFFECTED, follow_up="Retest")
    # Concluded with a record affected and nothing kept: refused by the guard.
    evidence = json.dumps({"schema": "oq.impact-assessment/1", "affected": 1, "records": []})
    raw(
        "UPDATE impact_assessment SET state = 'concluded', decided_at = now(), "
        "decision_reason = 'x', evidence = %s, revision = revision + 1 WHERE id = %s",
        [evidence, assessment.pk],
    )
    done = conclude(world, assessment)
    raw(
        "UPDATE nonconformances_nonconformance SET number = 'NC-X', revision = 2, "
        "corrected_at = now(), corrected_by_id = recorded_by_id WHERE id = %s",
        [row.pk],
    )
    assert fresh(done).evidence["nonconformance"]["number"] == "NC-SYN-0100"
    assert Nonconformance.objects.get(pk=row.pk).number == "NC-SYN-0100"


def test_the_lot_record_export_lists_the_nonconformances(world):
    from tests.test_lot_record_export import section, unpack

    assessment = assessed(world, nonconformance=NC)
    decide_all(world, assessment)
    package = lot_record.export_lot_record(
        actor=world["people"]["approver"], lot_pk=world["lot"].pk, purpose="Synthetic review"
    )
    _, _, members = unpack(package)
    record = json.loads(members["record.json"])
    (row,) = section(record, "nonconformances")["records"]
    assert row["id"] == nonconformances.current(assessment).pk
    events = [
        e for e in record["audit_trail"] if e["fields"]["action"] == "nonconformance.recorded"
    ]
    assert len(events) == 1
