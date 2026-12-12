"""Storage excursions: the records held at the location during one, the lot's QC disposition held
back until quality reviews it, its signed conclusion or withdrawal, the impact assessment of it
and the database guards (synthetic data only)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone

from core.models import AuditEvent, ElectronicSignature
from impact import services as impact
from impact.models import Assessment, Item
from quality import services as quality
from sampling import receipts
from sampling import services as sampling
from stability import excursions, gates
from stability import services as stability
from stability.models import StorageExcursion

from .test_integrated_journey import (
    PIN,
    dispose,
    integrated,  # noqa: F401  (fixture)
    observed_test,
)
from .test_result_types_journey import review

pytestmark = pytest.mark.django_db(transaction=True)

OUTCOME = StorageExcursion.Outcome


def now():
    return timezone.now()


def assign_and_sample(data):
    """The lot's requirements assigned and a sample taken twelve hours ago."""
    actor = data["people"]["analyst"]
    sampling.assign_requirements(
        actor=actor,
        lot=data["lot"],
        material=data["material"],
        stage="incoming",
        reason="Assign approved synthetic policy",
    )
    return sampling.record_sampling(
        actor=actor,
        lot=data["lot"],
        reference="SYN-EXC-S001",
        sampled_at=now() - timedelta(hours=12),
        containers_total=1,
        containers_sampled=1,
        container_ids="SYN-C001",
        quantity=Decimal("10"),
        quantity_unit="g",
        location="Synthetic sampling booth",
        reason="Synthetic controlled sampling",
    ).sample


def store(data, code="SYN-QC-FRIDGE"):
    return stability.record_location(
        actor=data["people"]["receiver"],
        code=code,
        name=f"Synthetic QC refrigerator {code}",
        condition="2–8 °C",
        reason="Synthetic register",
    )


def receive(data, sample, location, received_at=None, ok=True):
    return receipts.record_receipt(
        actor=data["people"]["receiver"],
        sample=sample,
        received_at=received_at or now() - timedelta(hours=6),
        quantity=Decimal("10"),
        identity_ok=True,
        container_ok=True,
        quantity_ok=ok,
        condition="kept",
        location=location,
        observations="" if ok else "Less than half the container (synthetic).",
    )


def record(data, location, actor="receiver", **values):
    fields = {
        "actor": data["people"][actor],
        "location": location,
        "started_at": now() - timedelta(hours=3),
        "ended_at": now() - timedelta(hours=2),
        "parameter": "temperature",
        "extreme": Decimal("11.40"),
        "description": "Door alarm overnight; the refrigerator warmed (synthetic).",
        "monitoring_system": "Synthetic monitoring system, sensor F-01",
        "monitoring_reference": "ALARM-SYN-0001",
    }
    fields.update(values)
    return stability.record_excursion(**fields)


def conclude(data, excursion, actor="approver", outcome=OUTCOME.NO_EFFECT, **values):
    excursion.refresh_from_db()
    fields = {
        "actor": data["people"][actor],
        "pin": PIN,
        "excursion": excursion,
        "expected_revision": excursion.revision,
        "outcome": outcome,
        "reason": "Within the product's stability allowance (synthetic).",
        "held": excursions.held(excursion).token(),
    }
    fields.update(values)
    return stability.conclude_excursion(**fields)


def test_an_excursion_holds_back_the_lot_until_quality_reviews_it(integrated):  # noqa: F811
    data, people = integrated, integrated["people"]
    sample = assign_and_sample(data)
    fridge = store(data)
    receive(data, sample, fridge)
    test, _ = observed_test(data, sample, "100.25")
    review(data, test)
    excursion = record(data, fridge)
    assert excursion.identifier == f"EXC-{excursion.pk}" and excursion.unit == "°C"
    assert excursion.reading == "11.4 °C"
    found = excursions.held(excursion)
    assert [s.reference for s, _ in found.samples] == [sample.reference]
    assert found.reserves == [] and found.studies == []
    blocker = f"{excursion.identifier} at SYN-QC-FRIDGE awaits review: it held sample"
    assert any(b.startswith(blocker) for b in gates.lot_blockers(data["lot"]))
    assert any(b.startswith(blocker) for b in quality.disposition_blockers(data["lot"]))
    with pytest.raises(ValidationError, match="awaits review"):
        dispose(data, people["approver"])
    event = AuditEvent.objects.get(action="excursion.recorded", object_id=str(excursion.pk))
    assert event.actor == people["receiver"] and event.after["monitoring_reference"]

    # Only quality reviews it, and never the person who recorded it.
    with pytest.raises(PermissionDenied):
        conclude(data, excursion, actor="receiver")
    concluded = conclude(data, excursion)
    assert concluded.state == "concluded" and concluded.outcome == "no_effect"
    assert concluded.evidence["schema"] == "stability.storage-excursion/1"
    assert concluded.evidence["lot_samples"][0]["sample"] == sample.reference
    assert concluded.evidence["monitoring"]["reference"] == "ALARM-SYN-0001"
    assert concluded.evidence["assessment"] is None
    signature = ElectronicSignature.objects.get(
        object_type="stability.storageexcursion", object_id=str(excursion.pk)
    )
    assert signature.meaning == "excursion_reviewed" and signature.signer == people["approver"]
    assert gates.lot_blockers(data["lot"]) == []
    assert excursions.for_sample(sample) == [concluded]
    assert dispose(data, people["approver"]).state == "released"


def test_records_held_follow_the_custody_records(integrated):  # noqa: F811
    data = integrated
    sample = assign_and_sample(data)
    fridge, other = store(data), store(data, "SYN-QC-FRIDGE-2")
    receive(data, sample, fridge, received_at=now() - timedelta(hours=10))
    before = record(
        data,
        fridge,
        started_at=now() - timedelta(hours=9),
        ended_at=now() - timedelta(hours=8),
    )
    step = receipts.move_sample(
        actor=data["people"]["receiver"], sample=sample, to_location=other, reason="Synthetic"
    )
    # Moved out before it began: not held there. Still there after it began: held.
    after = record(
        data, fridge, started_at=step.recorded_at + timedelta(microseconds=1), ended_at=None
    )
    assert [s.reference for s, _ in excursions.held_samples(before)] == [sample.reference]
    stay = excursions.held_samples(before)[0][1]
    assert stay.location_id == fridge.pk and stay.end == step.recorded_at
    assert excursions.held_samples(after) == []
    there = record(data, other, started_at=now() - timedelta(minutes=1), ended_at=None)
    assert [s.reference for s, _ in excursions.held_samples(there)] == [sample.reference]
    assert {e.pk for e in excursions.for_sample(sample)} == {before.pk, there.pk}
    # A reserve sample: where it was placed, then where it was moved.
    reserve = stability.record_reserve(
        actor=data["people"]["receiver"],
        lot=data["lot"],
        identifier="RES-SYN-EXC",
        container_description="Synthetic package",
        location=other,
        quantity="20",
        test_quantity="5",
        quantity_unit="g",
        minimum_multiple="2",
        retained_on=timezone.localdate(),
        reason="Synthetic reserve",
    )
    assert [r.identifier for r, _ in excursions.held_reserves(there)] == ["RES-SYN-EXC"]
    assert excursions.for_reserve(reserve) == [there]
    stability.move_reserve(
        actor=data["people"]["receiver"], reserve=reserve, to_location=fridge, reason="Synthetic"
    )
    assert [r.identifier for r, _ in excursions.held_reserves(after)] == ["RES-SYN-EXC"]
    # A reserve recorded with its place as text is found from its first move into the register.
    shelf = stability.record_reserve(
        actor=data["people"]["receiver"],
        lot=data["lot"],
        identifier="RES-SYN-TEXT",
        container_description="Synthetic package",
        storage_location="Old shelf B",
        quantity="20",
        test_quantity="5",
        quantity_unit="g",
        minimum_multiple="2",
        retained_on=timezone.localdate(),
        reason="Synthetic reserve",
    )
    assert excursions.for_reserve(shelf) == []
    stability.move_reserve(
        actor=data["people"]["receiver"], reserve=shelf, to_location=fridge, reason="Synthetic"
    )
    held = [r.identifier for r, _ in excursions.held_reserves(after)]
    assert held == ["RES-SYN-EXC", "RES-SYN-TEXT"]
    assert excursions.held_reserves(before) == []
    assert excursions.for_reserve(shelf) == [after]


def test_a_sample_rejected_on_receipt_is_not_held(integrated):  # noqa: F811
    data = integrated
    sample = assign_and_sample(data)
    fridge = store(data)
    pending = receive(data, sample, fridge, ok=False)
    excursion = record(data, fridge)
    assert [s.reference for s, _ in excursions.held_samples(excursion)] == [sample.reference]
    receipts.assess_receipt(
        actor=data["people"]["approver"],
        pin=PIN,
        receipt=pending,
        expected_revision=pending.revision,
        accept=False,
        reason="Synthetic rejection",
    )
    assert excursions.held_samples(excursion) == []
    assert not [b for b in gates.lot_blockers(data["lot"]) if excursion.identifier in b]


def test_what_is_recorded_is_checked(integrated):  # noqa: F811
    data = integrated
    fridge = store(data)
    with pytest.raises(ValidationError, match="future"):
        record(data, fridge, started_at=now() + timedelta(hours=1), ended_at=None)
    with pytest.raises(ValidationError, match="ends after it begins"):
        record(data, fridge, ended_at=now() - timedelta(hours=4))
    with pytest.raises(ValidationError, match="once it has happened"):
        record(data, fridge, ended_at=now() + timedelta(hours=1))
    with pytest.raises(ValidationError, match="most extreme reading"):
        record(data, fridge, extreme=None)
    with pytest.raises(ValidationError, match="unit"):
        record(data, fridge, parameter="other", extreme=Decimal("900"))
    with pytest.raises(ValidationError, match="monitoring system"):
        record(data, fridge, monitoring_system=" ")
    power = record(
        data,
        fridge,
        parameter="other",
        extreme=None,
        unit="ignored",
        description="Power cut (synthetic).",
    )
    assert power.unit == "" and power.reading == ""
    humidity = record(
        data,
        store(data, "SYN-ROOM"),
        parameter="humidity",
        extreme=Decimal("71"),
        unit="ignored",
    )
    assert humidity.unit == "% RH"
    # One excursion for one time outside the condition at a location.
    with pytest.raises(ValidationError, match=f"{power.identifier} at SYN-QC-FRIDGE already"):
        record(data, fridge, started_at=now() - timedelta(hours=2, minutes=30))
    stability.withdraw_excursion(
        actor=data["people"]["approver"],
        pin=PIN,
        excursion=power,
        expected_revision=power.revision,
        reason="Recorded in error (synthetic).",
    )
    assert record(data, fridge).state == "awaiting"


def test_the_end_is_recorded_once_and_reviewed_by_someone_else(integrated):  # noqa: F811
    data, people = integrated, integrated["people"]
    fridge = store(data)
    going = record(data, fridge, started_at=now() - timedelta(hours=1), ended_at=None)
    assert excursions.window(going) == (going.started_at, None)
    with pytest.raises(ValidationError, match="Record when the excursion ended first"):
        conclude(data, going)
    with pytest.raises(ValidationError, match="ends after it begins"):
        stability.record_excursion_end(
            actor=people["author"],
            excursion=going,
            expected_revision=going.revision,
            ended_at=going.started_at,
            reason="Synthetic",
        )
    with pytest.raises(ValidationError, match="changed since you opened"):
        stability.record_excursion_end(
            actor=people["author"],
            excursion=going,
            expected_revision=going.revision + 1,
            ended_at=now(),
            reason="Synthetic",
        )
    ended = stability.record_excursion_end(
        actor=people["author"],
        excursion=going,
        expected_revision=going.revision,
        ended_at=now() - timedelta(minutes=5),
        reason="The monitoring record shows it back within 2–8 °C (synthetic).",
    )
    assert ended.revision == 2 and ended.end_recorded_by == people["author"]
    assert AuditEvent.objects.filter(action="excursion.ended", object_id=str(going.pk)).exists()
    with pytest.raises(ValidationError, match="already recorded"):
        stability.record_excursion_end(
            actor=people["author"],
            excursion=ended,
            expected_revision=ended.revision,
            ended_at=now(),
            reason="Synthetic",
        )
    # Whoever recorded the end does not review it either.
    with pytest.raises(PermissionDenied, match="recorded this excursion or its end"):
        conclude(data, ended, actor="author")
    with pytest.raises(ValidationError, match="changed since you opened"):
        conclude(data, ended, expected_revision=1)
    with pytest.raises(ValidationError, match="held at the location .* changed"):
        conclude(data, ended, held="0" * 32)
    denied = AuditEvent.objects.filter(action="signature.denied").count()
    with pytest.raises(ValidationError):
        conclude(data, ended, pin="000000")
    assert AuditEvent.objects.filter(action="signature.denied").count() == denied + 1
    ended.refresh_from_db()
    assert ended.state == "awaiting" and ended.revision == 2
    assert conclude(data, ended).state == "concluded"
    with pytest.raises(ValidationError, match="no longer awaiting"):
        conclude(data, ended)


def test_the_database_keeps_what_was_recorded(integrated):  # noqa: F811
    data = integrated
    fridge = store(data)
    excursion = record(data, fridge)
    rows = StorageExcursion.objects.filter(pk=excursion.pk)
    with pytest.raises(DatabaseError), transaction.atomic():
        rows.update(description="Changed", revision=excursion.revision + 1)
    with pytest.raises(DatabaseError), transaction.atomic():
        rows.update(ended_at=now(), revision=excursion.revision + 1)
    with pytest.raises(DatabaseError), transaction.atomic():
        rows.update(state="concluded", outcome="no_effect", decided_at=now(), revision=9)
    with pytest.raises(DatabaseError), transaction.atomic():
        rows.delete()
    concluded = conclude(data, excursion)
    with pytest.raises(DatabaseError), transaction.atomic():
        StorageExcursion.objects.filter(pk=concluded.pk).update(revision=concluded.revision + 1)


def test_an_assessed_excursion_rests_on_a_concluded_impact_assessment(integrated):  # noqa: F811
    data, people = integrated, integrated["people"]
    sample = assign_and_sample(data)
    fridge = store(data)
    receive(data, sample, fridge)
    excursion = record(data, fridge)
    with pytest.raises(ValidationError, match="Conclude an impact assessment"):
        conclude(data, excursion, outcome=OUTCOME.ASSESSED)
    initial = impact.excursion_start(excursion.pk)
    assert initial["period_from"] == timezone.localdate(excursion.started_at)
    assert initial["title"].startswith(f"{excursion.identifier}: SYN-QC-FRIDGE outside 2–8 °C")
    assessment = impact.start(
        actor=people["author"],
        cause=Assessment.Cause.EXCURSION,
        excursion=excursion,
        **{k: v for k, v in initial.items()},
    )
    (item,) = assessment.items.all()
    assert item.kind == Item.Kind.LOT and item.lot_id == data["lot"].pk
    assert sample.reference in item.basis and excursion.identifier in item.basis
    assert impact.source_label(assessment).startswith(f"{excursion.identifier} · SYN-QC-FRIDGE")
    with pytest.raises(ValidationError, match="still open"):
        conclude(data, excursion)
    with pytest.raises(ValidationError, match="withdraw it first"):
        stability.withdraw_excursion(
            actor=people["approver"],
            pin=PIN,
            excursion=excursion,
            expected_revision=excursion.revision,
            reason="Synthetic",
        )
    item = impact.decide(
        actor=people["author"],
        item=item,
        expected_revision=item.revision,
        decision=Item.Decision.NOT_AFFECTED,
        rationale="Within the stability allowance (synthetic).",
    )
    assessment.refresh_from_db()
    impact.conclude(
        actor=people["approver"],
        pin=PIN,
        assessment=assessment,
        expected_revision=assessment.revision,
        reason="Nothing affected (synthetic).",
    )
    with pytest.raises(ValidationError, match="conclude it as assessed"):
        conclude(data, excursion)
    done = conclude(data, excursion, outcome=OUTCOME.ASSESSED)
    assert done.outcome == "assessed" and done.evidence["assessment"] == assessment.label
    # A withdrawn excursion is not assessed.
    other = record(data, store(data, "SYN-ROOM"))
    stability.withdraw_excursion(
        actor=people["approver"],
        pin=PIN,
        excursion=other,
        expected_revision=other.revision,
        reason="Recorded in error (synthetic).",
    )
    with pytest.raises(ValidationError, match="was withdrawn"):
        impact.start(
            actor=people["author"],
            cause=Assessment.Cause.EXCURSION,
            excursion=other,
            **impact.excursion_start(other.pk),
        )
    with pytest.raises(ValidationError, match="Only the record of the cause"):
        impact.start(
            actor=people["author"],
            cause=Assessment.Cause.OTHER,
            excursion=excursion,
            **impact.excursion_start(excursion.pk),
        )


def test_a_withdrawn_excursion_holds_nothing_back(integrated):  # noqa: F811
    data, people = integrated, integrated["people"]
    sample = assign_and_sample(data)
    fridge = store(data)
    receive(data, sample, fridge)
    excursion = record(data, fridge, actor="approver")
    assert gates.lot_blockers(data["lot"])
    with pytest.raises(PermissionDenied, match="recorded this excursion"):
        stability.withdraw_excursion(
            actor=people["approver"],
            pin=PIN,
            excursion=excursion,
            expected_revision=excursion.revision,
            reason="Synthetic",
        )
    withdrawn = stability.withdraw_excursion(
        actor=people["author"],
        pin=PIN,
        excursion=excursion,
        expected_revision=excursion.revision,
        reason="Recorded at the wrong location (synthetic).",
    )
    assert withdrawn.state == "withdrawn" and withdrawn.evidence == {}
    assert gates.lot_blockers(data["lot"]) == []
    assert excursions.for_sample(sample) == []
