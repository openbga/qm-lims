"""Reconfirmation protects new reliance, preserving earlier signed evidence (OQ-006)."""

from datetime import date, timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone

from analytical import services as testing
from core.models import AuditEvent, ElectronicSignature
from core.services import approve_rule, save_rule
from quality import rejection, reliance
from quality import services as quality
from quality.models import SupplierResultAcceptance
from sampling import services as sampling
from suppliers import intervals, qualification
from suppliers.models import Reconfirmation, SupplierQualification
from suppliers.services import create_supplier
from tests.receipts import supplier_receipt
from tests.test_integrated_journey import PIN
from tests.test_integrated_journey import integrated as integrated  # noqa: F401
from tests.test_supplier_certificates import certify, stated
from tests.test_supplier_reliance import accept, propose, sign_qualification, take_back
from tests.test_supplier_reliance import world as world  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def supply(integrated):
    data = integrated
    people = data["people"]
    data["supplier"] = create_supplier(
        actor=people["author"],
        code="synthetic-source",
        name="Synthetic Supply",
        location="Fictional Town",
        reason="Test reference",
    )
    rules = save_rule(
        actor=people["author"],
        code="syn-reconfirm",
        segment="chemical",
        policy={**data["lot"].rules.policy, "supplier_results": {"own_tests": []}},
        effective_from=timezone.now() - timedelta(days=1),
        effective_until=timezone.now() + timedelta(days=360),
        reason="Synthetic reliance permitted",
    )
    data["rules"] = approve_rule(
        actor=people["approver"],
        pin=PIN,
        rule=rules,
        expected_revision=rules.revision,
        reason="Checked the synthetic policy",
    )
    return data


def day(offset=0):
    return timezone.localdate() + timedelta(days=offset)


def qualify(data, *, sign=True, codes=("assay",), **changes):
    item = qualification.record_qualification(
        **{
            "actor": data["people"]["author"],
            "supplier": data["supplier"],
            "material": data["material"],
            "test_codes": list(codes),
            "basis": "Synthetic site assessment",
            "evidence_ref": "SYN-REPORT-1",
            "valid_from": day(-100),
            "valid_until": day(365),
            "reason": "Synthetic evidence",
            **changes,
        }
    )
    return sign_qualification(data, item) if sign else item


def assign(data, lot):
    assignment = sampling.assign_requirements(
        actor=data["people"]["analyst"],
        lot=lot,
        material=data["material"],
        stage="incoming",
        reason="Assign synthetic requirements",
    )
    assert assignment.status == "ready"
    lot.refresh_from_db()
    return assignment


def receive(data, key, *, on=None, assigned=True, text=None, supplier=None):
    lot = quality.receive_lot(
        actor=data["people"]["receiver"],
        number=f"SYN-LOT-{key}",
        material=text or data["material"].name,
        rules=data["rules"],
        reason="Synthetic receipt",
        receipt=supplier_receipt(supplier or data["supplier"], received_on=on or day()),
    )
    if assigned:
        assign(data, lot)
    return lot


def result(value="99.60", **changes):
    return stated("assay", value, method="Synthetic reference", limits="98 to 102 %", **changes)


def certificate(data, lot, value="99.60", **changes):
    return certify(
        data, [result(value, **changes)], lot=lot, actor="analyst", number=f"SYN-CERT-{lot.pk}"
    )


def lab_test(data, lot, *, value="100.25", review=True):
    analyst = data["people"]["analyst"]
    record = sampling.record_sampling(
        actor=analyst,
        lot=lot,
        reference=f"{lot.number}-S1",
        sampled_at=timezone.now(),
        containers_total=1,
        containers_sampled=1,
        container_ids="C1",
        quantity=Decimal("10"),
        quantity_unit="g",
        location="Synthetic",
        reason="Synthetic sample",
    )
    tests, holds = testing.assign_tests(actor=analyst, sample=record.sample, reason="Assign tests")
    assert holds == [] and len(tests) == 1
    test = tests[0]
    testing.record_observation(
        actor=analyst,
        test=test,
        value=Decimal(value),
        raw_reference="SYN-RAW-1",
        reason="Synthetic original",
    )
    test.refresh_from_db()
    test, _ = testing.submit_test(
        actor=analyst,
        test=test,
        expected_revision=test.revision,
        reason="Synthetic submission",
    )
    if not review:
        return test
    return testing.review_test(
        actor=data["people"]["reviewer"],
        pin=PIN,
        test=test,
        expected_revision=test.revision,
        reason="Independent review",
    )


def pending(item):
    return item.reconfirmations.get(active=True)


def refused(data, cert):
    assert "confirmed comparison" in reliance.proposal_refusal(cert.lot, cert.results.get())
    with pytest.raises(reliance.RelianceRefused, match="confirmed comparison"):
        propose(data, cert)


def test_no_defaults_and_signing_covers_all_intervals(supply):
    old = qualify(supply)
    assert not old.has_interval and not old.reconfirmations.exists()
    assert "reconfirmation" not in qualification.qualification_evidence(old)
    for field, invalid in (("every_lots", 0), ("every_months", -1), ("initial_lots", True)):
        with pytest.raises(ValidationError, match="positive"):
            qualify(supply, **{field: invalid})
    q = qualify(supply, sign=False, every_lots=3, every_months=4, initial_lots=2)
    with pytest.raises(PermissionDenied):
        sign_qualification(supply, q, "author")
    with pytest.raises(PermissionDenied):
        sign_qualification(supply, q, "reviewer")
    q = sign_qualification(supply, q)
    signature = ElectronicSignature.objects.get(
        object_type="suppliers.supplierqualification", object_id=str(q.pk)
    )
    assert [signature.content[k] for k in ("every_lots", "every_months", "initial_lots")] == [
        3,
        4,
        2,
    ]
    for key in ("every_lots", "every_months", "initial_lots"):
        with pytest.raises(DatabaseError), transaction.atomic():
            SupplierQualification.objects.filter(pk=q.pk).update(**{key: 1})


def test_receipt_order_hold_precedes_any_qualification_even_at_acceptance(supply):
    old = qualify(supply)
    lots = [receive(supply, key) for key in range(1, 5)]
    certs = [certificate(supply, lot) for lot in lots]
    proposals = [propose(supply, cert) for cert in certs]
    assert all(row.qualification == old for row in proposals)
    active = qualify(supply, every_lots=3)
    due = pending(active)
    assert due.basis["due_lot"] == lots[2].pk
    assert due.trigger == "lots"
    for proposal in proposals[:2]:
        assert accept(supply, proposal).qualification == old
    newer = qualify(supply)
    assert newer.pk > active.pk and pending(active) == due
    for proposal, cert in zip(proposals[2:], certs[2:], strict=True):
        with pytest.raises(ValidationError, match="confirmed comparison"):
            accept(supply, proposal)
        assert any("confirmed comparison" in p for p in reliance.standing_problems(proposal))
        with pytest.raises(DatabaseError, match="supplier comparison"), transaction.atomic():
            SupplierResultAcceptance.objects.filter(pk=proposal.pk).update(
                state="accepted",
                accepted_at=timezone.now(),
                revision=2,
            )
        take_back(supply, proposal)
        refused(supply, cert)
    assert AuditEvent.objects.filter(action="supplier_result.refused").count() == 4
    assert SupplierResultAcceptance.objects.filter(state="accepted").count() == 2
    assert pending(active) == due


@pytest.mark.parametrize(
    ("lots", "months", "trigger"), [(1, 2, "lots"), (None, 1, "months"), (3, 1, "months")]
)
def test_earlier_threshold_including_month_only_and_calendar_end(supply, lots, months, trigger):
    assert intervals.months_after(date(2024, 1, 31), 1) == date(2024, 2, 29)
    assert intervals.months_after(date(2024, 2, 29), 12) == date(2025, 2, 28)
    q = qualify(supply, valid_from=day(-40), every_lots=lots, every_months=months)
    receive(supply, 0, on=day(-41))
    first = receive(supply, 1, on=day(-39))
    if trigger == "months":
        assert not q.reconfirmations.exists()
    second = receive(supply, 2, on=day(-1))
    item = pending(q)
    assert item.trigger == trigger
    assert item.basis["due_lot"] == (first if trigger == "lots" else second).pk


def test_cancellation_correction_backdating_and_receipt_before_assignment(supply):
    q = qualify(supply, every_lots=2)
    first = receive(supply, 1, on=day(-6), assigned=False, text=supply["material"].code.upper())
    second = receive(supply, 2, on=day(-3))
    original = pending(q)
    assert original.basis["due_lot"] == second.pk
    third = receive(supply, 3, on=day(-1))
    original_cert = certificate(supply, third)
    refused(supply, original_cert)
    rejection.cancel_receipt(
        actor=supply["people"]["approver"],
        pin=PIN,
        lot=first,
        expected_revision=first.revision,
        basis=rejection.cancellation_preview(first).basis,
        reason="Entered twice",
    )
    original.refresh_from_db()
    assert original.state == "superseded" and pending(q).basis["due_lot"] == third.pk
    early = receive(supply, 4, on=day(-10), assigned=False)
    assert pending(q).basis["due_lot"] == second.pk
    earlier = quality.current_receipt(early)
    quality.correct_receipt(
        actor=supply["people"]["receiver"],
        receipt=earlier,
        reason="Receipt date corrected",
        **supplier_receipt(supply["supplier"], received_on=day()),
    )
    assert pending(q).basis["due_lot"] == third.pk
    assert propose(supply, certificate(supply, second)).qualification_id == q.pk
    refused(supply, original_cert)
    assert AuditEvent.objects.filter(action="supplier_comparison.superseded").count() == 3


def test_each_required_test_counts_only_for_its_controlling_qualification(world):
    # The fixture includes two same-day receipts of this supplier and material.
    lower = qualify(world, codes=("assay", "impurity"), every_lots=3)
    upper = qualify(world, codes=("assay",), every_lots=3)
    dates_only = qualify(world, codes=("identity",))
    schedule = intervals.schedules(world["supplier"])
    assert len(schedule[lower.pk].counted) == len(schedule[upper.pk].counted) == 2
    assert dates_only.pk not in schedule
    qualify(world, codes=("impurity",))
    schedule = intervals.schedules(world["supplier"])
    assert not schedule[lower.pk].counted
    assert len(schedule[upper.pk].counted) == 2


def test_forward_and_reverse_guards_leave_signed_date_only_qualifications_alone(supply):
    from django.db import connection
    from django.db.migrations.executor import MigrationExecutor

    from core.services import sign_transition

    old = qualify(supply)
    before = ElectronicSignature.objects.get(
        object_type="suppliers.supplierqualification", object_id=str(old.pk)
    )
    target = [("suppliers", "0004_qualification_guards")]
    executor = MigrationExecutor(connection)
    leaves = executor.loader.graph.leaf_nodes()
    assert {m.app_label for m, _ in executor.migration_plan(target)} == {"suppliers"}
    try:
        executor.migrate(target)
        assert Reconfirmation._meta.db_table not in connection.introspection.table_names()
        with connection.cursor() as cursor:
            cursor.execute("SELECT to_regprocedure('suppliers_reconfirmation_reliance()')")
            assert cursor.fetchone() == (None,)

        # Sign using the actual pre-interval model. An upgrade must not add fields to
        # that signature's content or change how an old qualification can be relied on.
        legacy_model = executor.loader.project_state(target).apps.get_model(
            "suppliers", "SupplierQualification"
        )
        legacy = legacy_model.objects.create(
            supplier_id=old.supplier_id,
            material_id=old.material_id,
            recorded_by_id=old.recorded_by_id,
            test_codes=old.test_codes,
            basis=old.basis,
            evidence_ref="SYN-OLD-1",
            valid_from=old.valid_from,
            valid_until=old.valid_until,
        )

        def approve(record):
            record.state = "approved"
            record.approved_at = record._signing_timestamp

        sign_transition(
            actor=supply["people"]["approver"],
            pin=PIN,
            obj=legacy,
            expected_revision=legacy.revision,
            meaning="approved",
            reason="Synthetic approval under the old schema",
            permission="quality",
            apply=approve,
        )
        original = ElectronicSignature.objects.get(
            object_type="suppliers.supplierqualification", object_id=str(legacy.pk)
        )
        assert "every_lots" not in original.content
    finally:
        MigrationExecutor(connection).migrate(leaves)
    old.refresh_from_db()
    assert old.state == "approved" and not old.has_interval
    assert ElectronicSignature.objects.get(pk=before.pk).content_hash == before.content_hash
    upgraded = SupplierQualification.objects.get(pk=legacy.pk)
    assert not upgraded.has_interval and upgraded.state == "approved"
    assert ElectronicSignature.objects.get(pk=original.pk).content == original.content
    lot = receive(supply, "legacy")
    assert accept(supply, propose(supply, certificate(supply, lot))).qualification == upgraded
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT count(*) FROM pg_trigger WHERE tgname='suppliers_reconfirmation_hold'"
        )
        assert cursor.fetchone() == (1,)


def test_an_ambiguous_receipt_counts_conservatively_until_a_material_is_assigned(supply):
    from catalog.services import create_material

    material = supply["material"]
    other = create_material(
        actor=supply["people"]["author"],
        code="syn-other",
        name=material.name,
        kind=material.kind,
        reason="Distinct code with the same synthetic name",
    )
    q = qualify(supply, every_lots=1)
    lot = receive(supply, 1, text=material.name.lower(), assigned=False)
    first = pending(q)
    assert first.basis["due_lot"] == lot.pk
    for matching in (material, other):
        assert [r.pk for r in intervals._receipts(supply["supplier"], matching, None)] == [lot.pk]
    assignment = sampling.assign_requirements(
        actor=supply["people"]["analyst"],
        lot=lot,
        material=other,
        stage="incoming",
        reason="Identify by controlled material code",
    )
    assert assignment.material == other
    first.refresh_from_db()
    assert first.state == "superseded" and not q.reconfirmations.filter(active=True).exists()
    assert list(intervals._receipts(supply["supplier"], material, None)) == []


def test_receipt_correction_moves_the_hold_between_suppliers_without_rewriting_signed_evidence(
    supply,
):
    other = create_supplier(
        actor=supply["people"]["author"],
        code="syn-correct",
        name="Synthetic Second Supply",
        location="Fictional Town",
        reason="Alternate supplier",
    )
    primary = qualify(supply, every_lots=1)
    alternative = qualify(supply, supplier=other, every_lots=1)
    lot = receive(supply, 1)
    now_due = pending(primary)
    before = now_due.basis
    quality.correct_receipt(
        actor=supply["people"]["receiver"],
        receipt=quality.current_receipt(lot),
        reason="Different supplier",
        **supplier_receipt(other, received_on=day()),
    )
    now_due.refresh_from_db()
    assert now_due.state == "superseded" and now_due.basis == before
    assert pending(alternative).basis["due_lot"] == lot.pk
    assert not primary.reconfirmations.filter(active=True).exists()


def test_backdated_receipt_lock_prevents_concurrent_acceptance(monkeypatch, supply):
    from laboratory.tests.helpers import run_interleaved

    q = qualify(supply, every_lots=2)
    later = receive(supply, "later")
    proposal = propose(supply, certificate(supply, later))
    outcome = run_interleaved(
        monkeypatch,
        intervals,
        "record_event",
        lambda: receive(supply, "earlier", on=day(-1), assigned=False),
        lambda: accept(supply, proposal),
    )
    assert outcome["first"].number == "SYN-LOT-earlier", outcome
    assert isinstance(outcome["second"], reliance.RelianceRefused), outcome
    assert "confirmed comparison" in str(outcome["second"])
    assert pending(q).basis["due_lot"] == later.pk
    proposal.refresh_from_db()
    assert proposal.state == "proposed"


def test_approval_waits_on_the_same_supplier_as_a_concurrent_proposal(monkeypatch, supply):
    from laboratory.tests.helpers import run_interleaved

    qualify(supply)
    new = qualify(supply, sign=False, every_lots=1)
    lot = receive(supply, 1)
    cert = certificate(supply, lot)
    shown = reliance.basis_token(reliance.proposal_basis(lot, cert.results.get()))
    outcome = run_interleaved(
        monkeypatch,
        intervals,
        "record_event",
        lambda: sign_qualification(supply, new),
        lambda: propose(supply, cert, basis=shown),
    )
    assert outcome["first"].state == "approved", outcome
    assert isinstance(outcome["second"], reliance.RelianceRefused), outcome
    assert "confirmed comparison" in str(outcome["second"])
    assert pending(new).basis["due_lot"] == lot.pk
    assert not SupplierResultAcceptance.objects.exists()


def test_an_earlier_acceptance_is_not_reopened_when_a_backdated_lot_makes_its_lot_due(supply):
    q = qualify(supply, every_lots=2)
    lot = receive(supply, 1)
    signed = accept(supply, propose(supply, certificate(supply, lot)))
    before = signed.evidence
    receive(supply, 2, on=day(-2))
    assert pending(q).basis["due_lot"] == lot.pk
    signed.refresh_from_db()
    assert signed.state == "accepted" and signed.evidence == before
    assert not reliance.standing_problems(signed)
    # An authorised withdrawal is still possible during the hold.
    assert take_back(supply, signed, who="reviewer").state == "withdrawn"


def test_exact_recording_time_tie_uses_receipt_id_not_lot_number(monkeypatch, supply):
    q = qualify(supply, every_lots=2)
    stamp = timezone.now()
    with monkeypatch.context() as clock:
        clock.setattr(timezone, "now", lambda: stamp)
        first = receive(supply, "Z")
        due = receive(supply, "A")
        later = receive(supply, "B")
    duty = pending(q)
    rows = duty.basis["receipts"]
    assert rows[0]["recorded"] == rows[1]["recorded"]
    assert rows[0]["receipt"] < rows[1]["receipt"]
    assert duty.basis["due_lot"] == due.pk
    assert accept(supply, propose(supply, certificate(supply, first))).qualification == q
    refused(supply, certificate(supply, due))
    refused(supply, certificate(supply, later))


def test_a_count_cannot_be_edited_deleted_or_closed_without_evidence(supply):
    q = qualify(supply, every_lots=1)
    lot = receive(supply, 1)
    item = pending(q)
    row = Reconfirmation.objects.filter(pk=item.pk)
    with pytest.raises(DatabaseError), transaction.atomic():
        row.update(basis={**item.basis, "due_number": "SYN-OTHER"})
    with pytest.raises(DatabaseError), transaction.atomic():
        row.delete()
    with pytest.raises(DatabaseError), transaction.atomic():
        row.update(state="superseded", active=None, revision=2, reason="Without a change of count")
    with pytest.raises(DatabaseError), transaction.atomic():
        row.update(
            state="confirmed",
            active=None,
            lot=lot,
            revision=2,
            signed_at=timezone.now(),
            signed_by=supply["people"]["approver"],
            reason="Without signing",
            evidence={"schema": "suppliers.comparison/1"},
        )
    assert pending(q).basis == item.basis


@pytest.mark.parametrize("change", ["cancel", "correct", "backdate"])
def test_changed_count_reassigns_a_freed_receipt_before_reliance(supply, change):
    original = qualify(supply, every_lots=2)
    first = receive(supply, "first", on=day(-1), assigned=False)
    second = receive(supply, "second")
    cert = certificate(supply, second)
    old = pending(original)
    assert old.basis["due_lot"] == second.pk
    newer = qualify(supply, valid_from=day(), every_lots=1)
    assert pending(original) == old
    assert not newer.reconfirmations.exists()

    if change == "cancel":
        rejection.cancel_receipt(
            actor=supply["people"]["approver"],
            pin=PIN,
            lot=first,
            expected_revision=first.revision,
            basis=rejection.cancellation_preview(first).basis,
            reason="Duplicate receipt",
        )
    elif change == "correct":
        quality.correct_receipt(
            actor=supply["people"]["receiver"],
            receipt=quality.current_receipt(first),
            reason="Outside the first qualification's dates",
            **supplier_receipt(supply["supplier"], received_on=day(-101)),
        )
    else:
        receive(supply, "earlier", on=day(-2), assigned=False)
        assert pending(original).basis["due_lot"] == first.pk

    old.refresh_from_db()
    assert old.state == "superseded" and old.basis["due_lot"] == second.pk
    refused(supply, cert)
    assert pending(newer).basis["due_lot"] == second.pk
    assert intervals.schedules(supply["supplier"])[newer.pk].remaining == 0


def test_receipt_reassignment_can_move_a_second_count_in_the_same_change(supply):
    original = qualify(supply, every_lots=2)
    first = receive(supply, 1, on=day(-9), assigned=False)
    second = receive(supply, 2, on=day(-5))
    middle = qualify(supply, valid_from=day(-6), every_lots=2)
    third = receive(supply, 3, on=day(-3))
    last = receive(supply, 4, on=day(-1))
    cert = certificate(supply, last)
    newest = qualify(supply, valid_from=day(-1), every_lots=1)
    assert pending(original).basis["due_lot"] == second.pk
    prior = pending(middle)
    assert prior.basis["due_lot"] == last.pk
    assert not newest.reconfirmations.exists()

    rejection.cancel_receipt(
        actor=supply["people"]["approver"],
        pin=PIN,
        lot=first,
        expected_revision=first.revision,
        basis=rejection.cancellation_preview(first).basis,
        reason="Duplicate receipt",
    )
    assert not original.reconfirmations.filter(active=True).exists()
    assert pending(middle).basis["due_lot"] == third.pk
    assert set(pending(middle).basis["counted"]) == {str(second.pk), str(third.pk)}
    assert pending(newest).basis["due_lot"] == last.pk
    refused(supply, cert)
    prior.refresh_from_db()
    assert prior.state == "superseded"
    # Only the final duties are recorded, with no intermediate speculative counts.
    assert Reconfirmation.objects.count() == 4
