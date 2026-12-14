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

    def raw(sql, params, match):
        with pytest.raises(DatabaseError, match=match):
            with transaction.atomic(), connection.cursor() as cursor:
                cursor.execute(sql, params)

    raw("DELETE FROM nonconformances_nonconformance WHERE id = %s", [row.pk], "never removed")
    raw(
        "UPDATE nonconformances_nonconformance SET assessment_id = %s, revision = 2, "
        "corrected_at = now(), corrected_by_id = recorded_by_id WHERE id = %s",
        [assessed(world, title="Another synthetic check").pk, row.pk],
        "belongs to is immutable",
    )
    decide_all(world, assessment, decision=DECISION.AFFECTED, follow_up="Retest")
    # Concluded with a record affected and nothing kept, or with a kept value of the wrong shape:
    # refused by the guard.
    conclusion = (
        "UPDATE impact_assessment SET state = 'concluded', decided_at = now(), "
        "decision_reason = 'x', evidence = %s, revision = revision + 1 WHERE id = %s"
    )
    frozen = {"schema": "oq.impact-assessment/1", "affected": 1, "records": []}
    raw(conclusion, [json.dumps(frozen), assessment.pk], "keeps its nonconformance")
    for kept in (None, {}, {"kind": "not_needed", "reason": ""}, {"kind": "reference"}):
        raw(
            conclusion,
            [json.dumps({**frozen, "nonconformance": kept}), assessment.pk],
            "a reference with its number or a reason",
        )
    done = conclude(world, assessment)
    raw(
        "UPDATE nonconformances_nonconformance SET number = 'NC-X', revision = 2, "
        "corrected_at = now(), corrected_by_id = recorded_by_id WHERE id = %s",
        [row.pk],
        "no longer open",
    )
    assert fresh(done).evidence["nonconformance"]["number"] == "NC-SYN-0100"
    assert Nonconformance.objects.get(pk=row.pk).number == "NC-SYN-0100"


def test_the_assessment_services_check_a_reference_from_any_caller(world):
    bad = Reference("QMS", "NC-1", "javascript:alert(1)")
    with pytest.raises(ValidationError):
        assessed(world, nonconformance=bad)
    assessment = assessed(world)
    with pytest.raises(ValidationError):
        note(world, assessment, bad)
    decide_all(world, assessment, decision=DECISION.AFFECTED, follow_up="Retest")
    with pytest.raises(ValidationError):
        conclude(world, assessment, nonconformance=bad)
    assert not Nonconformance.objects.exists()
    assert fresh(assessment).state == "open"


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


def test_the_lot_record_export_lists_the_lab_ops_request_of_an_assessment(
    world, settings, monkeypatch
):
    """The request of an assessment that names one of the lot's records, here cancelled: who
    cancelled it and why are on the request, as the assessment itself is not in the package."""
    from nonconformances import handoff
    from tests.lab_ops import connect
    from tests.test_lot_record_export import section, unpack

    connect(settings, monkeypatch)
    assessment = assessed(world, lab_ops_severity="minor")
    item = handoff.current(assessment)
    handoff.cancel(
        actor=world["people"]["approver"],
        subject=assessment,
        expected_revision=assessment.revision,
        reason="Synthetic: raised by hand instead",
    )
    package = lot_record.export_lot_record(
        actor=world["people"]["approver"], lot_pk=world["lot"].pk, purpose="Synthetic review"
    )
    _, _, members = unpack(package)
    record = json.loads(members["record.json"])
    (row,) = section(record, "lab_ops_requests")["records"]
    fields = row["fields"]
    assert (row["id"], fields["assessment"], fields["investigation"]) == (
        item.pk,
        assessment.pk,
        None,
    )
    assert (fields["step"], fields["requested_by"]) == ("start", world["people"]["author"].pk)
    assert fields["cancelled_by"] == world["people"]["approver"].pk and fields["cancelled_at"]
    assert fields["cancellation_reason"] == "Synthetic: raised by hand instead"
    assert (fields["number"], fields["next_attempt_at"]) == ("", None)
    assert section(record, "nonconformances") is None


def test_one_lot_export_keeps_the_receipt_without_other_lots_in_the_request(
    world, settings, monkeypatch
):
    from nonconformances import handoff
    from quality import services as quality
    from reporting.tests.test_certificate_pdf import pdf_text
    from suppliers.models import Supplier
    from tests.lab_ops import connect
    from tests.receipts import supplier_receipt
    from tests.test_lot_record_export import section, unpack

    lab = connect(settings, monkeypatch)
    people = world["people"]
    supplier = Supplier.objects.create(
        code="syn-trace", name="Synthetic trace", location="Nowhere", created_by=people["author"]
    )
    lots = [
        quality.receive_lot(
            actor=people["analyst"],
            number=number,
            material=world["material"].name,
            rules=world["lot"].rules,
            reason="Synthetic receipt",
            receipt=supplier_receipt(supplier),
        )
        for number in ("SYNLOCAL", "SYNSIBLING")
    ]
    assessment = begin(world, cause="supplier", supplier=supplier, lab_ops_severity="minor")
    request = handoff.current(assessment)
    assert all(lot.number in request.body for lot in lots)
    assert handoff.deliver_waiting() == 1
    request.refresh_from_db()
    for chosen, other in [lots, lots[::-1]]:
        package = lot_record.export_lot_record(
            actor=people["approver"], lot_pk=chosen.pk, purpose="Synthetic review"
        )
        _, _, members = unpack(package)
        text = members["record.json"].decode()
        printed = " ".join(pdf_text(members["record.pdf"]).split())
        (row,) = section(json.loads(text), "lab_ops_requests")["records"]
        fields = row["fields"]
        assert row["id"] == request.pk and fields["assessment"] == assessment.pk
        assert fields["number"] == request.number and fields["link"] == lab.link(request.number)
        assert fields["delivered_at"] and fields["attempts"] == 1
        for content in (text, printed):
            assert request.number in content and chosen.number in content
            assert other.number not in content
            assert str(request.key) not in content
        assert {"body", "endpoint", "key"}.isdisjoint(fields)
    assert all(lot.number in fresh(request).body for lot in lots)
