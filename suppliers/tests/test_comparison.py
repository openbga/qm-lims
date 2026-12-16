"""A comparison signs current records, never an inferred tolerance or a changed receipt."""

from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone

from analytical import services as testing
from core import services as signing
from core.models import AuditEvent, ElectronicSignature, PINCredential
from quality import certificates, reliance
from quality import services as quality
from suppliers import comparison, intervals
from suppliers.models import Reconfirmation
from suppliers.tests.test_reconfirmation import (
    certificate,
    day,
    lab_test,
    pending,
    qualify,
    receive,
    refused,
    result,
)
from suppliers.tests.test_reconfirmation import supply as supply  # noqa: F401
from tests.receipts import supplier_receipt
from tests.test_integrated_journey import PIN
from tests.test_integrated_journey import integrated as integrated  # noqa: F401
from tests.test_supplier_certificates import correct
from tests.test_supplier_reliance import accept, propose

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("approved_issuer")]


def ready(data, lot, **changes):
    cert = certificate(data, lot, **changes)
    test = lab_test(data, lot)
    lot.refresh_from_db()
    return cert, test


def sign(data, item, lot, **changes):
    lot.refresh_from_db()
    return comparison.sign(
        **{
            "actor": data["people"]["approver"],
            "pin": PIN,
            "item": item,
            "lot": lot,
            "basis": comparison.preview(item, lot).basis,
            "expected_revision": item.revision,
            "outcome": "confirmed",
            "reason": "Synthetic independent comparison",
            **changes,
        }
    )


def test_four_lots_confirming_third_lifts_hold_and_restarts_at_signature(supply):
    old = qualify(supply)
    q = qualify(supply, every_lots=3, every_months=6)
    one, two, three, four = [receive(supply, n, on=day(n - 5)) for n in range(1, 5)]
    for lot in (one, two):
        assert accept(supply, propose(supply, certificate(supply, lot))).qualification == q
    item = pending(q)
    third = certificate(supply, three)
    fourth = certificate(supply, four)
    for cert in (third, fourth):
        refused(supply, cert)
    with pytest.raises(ValidationError, match="must complete"):
        sign(supply, item, three)
    test = lab_test(supply, three, review=False)
    with pytest.raises(ValidationError, match="independently review"):
        sign(supply, item, three)
    test = testing.review_test(
        actor=supply["people"]["reviewer"],
        pin=PIN,
        test=test,
        expected_revision=test.revision,
        reason="Synthetic independent review",
    )
    three.refresh_from_db()
    before = three.revision
    frozen = comparison.preview(item, three)
    (row,) = frozen.evidence["rows"]
    assert row["supplier"]["result"] == third.results.get().value_text == "99.60"
    assert row["lab"] == "100.25" and row["difference"] == "0.65"
    assert row["lab_conforms"] and row["supplier"]["conforms"]
    signed = sign(supply, item, three, basis=frozen.basis)
    assert signed.state == "confirmed" and signed.lot == three
    signature = ElectronicSignature.objects.get(
        object_type="suppliers.reconfirmation", object_id=str(item.pk)
    )
    assert signature.content["evidence"] == signed.evidence == frozen.evidence
    assert signature.audit_event.after == signature.content
    assert signature.signed_at == signed.signed_at
    assert not q.reconfirmations.filter(active=True).exists()
    assert accept(supply, propose(supply, fourth)).qualification == q
    three.refresh_from_db()
    assert three.revision == before
    plan = intervals.schedules(q.supplier)[q.pk]
    assert plan.remaining == 3 and plan.counted == ()
    assert plan.due_month == intervals.months_after(timezone.localdate(signed.signed_at), 6)
    new = receive(supply, 5)
    assert [r.pk for r in intervals.schedules(q.supplier)[q.pk].counted] == [new.pk]
    old.refresh_from_db()
    assert old.state == "approved"
    with pytest.raises(ValidationError, match="Record changed"):
        sign(supply, item, three)
    with pytest.raises(DatabaseError), transaction.atomic():
        Reconfirmation.objects.filter(pk=signed.pk).update(reason="Changed")
    with pytest.raises(DatabaseError), transaction.atomic():
        Reconfirmation.objects.filter(pk=signed.pk).delete()


def test_failure_revokes_in_the_same_signature_and_requires_later_full_work(supply):
    old = qualify(supply)
    q = qualify(supply, every_lots=2)
    first, second, third, fourth = [receive(supply, key) for key in range(4)]
    accepted = accept(supply, propose(supply, certificate(supply, first)))
    ready(supply, second)
    fourth_cert = certificate(supply, fourth)
    before = ElectronicSignature.objects.count()
    failed = sign(supply, pending(q), second, outcome="not_confirmed")
    q.refresh_from_db()
    assert q.state == "revoked" and q.revoked_at == failed.signed_at
    assert failed.evidence["revocation"]["revision"] == q.revision
    assert ElectronicSignature.objects.count() == before + 1
    decision = ElectronicSignature.objects.get(object_type="suppliers.reconfirmation")
    assert decision.meaning == "supplier_not_confirmed"
    assert decision.content["evidence"]["revocation"]["qualification"] == q.pk
    assert (
        AuditEvent.objects.get(action="supplier_qualification.revoked").after["comparison"]
        == failed.pk
    )
    assert accepted in q.acceptances.all()
    assert not reliance.standing_problems(accepted)
    recovery = pending(q)
    assert recovery.trigger == "recovery"
    refused(supply, fourth_cert)
    with pytest.raises(ValidationError, match="not due"):
        sign(supply, recovery, second)
    with pytest.raises(ValidationError):
        sign(supply, recovery, third)
    ready(supply, third)
    resolved = sign(supply, recovery, third)
    assert resolved.state == "confirmed"
    assert not q.reconfirmations.filter(active=True).exists()
    assert accept(supply, propose(supply, fourth_cert)).qualification == old
    q.refresh_from_db()
    assert q.state == "revoked"


def test_initial_lots_compared_independently_before_the_first_interval(supply):
    q = qualify(supply, initial_lots=2, every_lots=2, every_months=1)
    first, second, third = [receive(supply, n, on=day(n - 5)) for n in range(3)]
    ready(supply, first)
    ready(supply, second)
    cert = certificate(supply, third)
    refused(supply, cert)
    one = pending(q)
    assert one.trigger == "initial"
    assert one.basis["counted"].keys() == {str(first.pk), str(second.pk)}
    sign(supply, one, second)
    refused(supply, cert)
    two = pending(q)
    assert two.trigger == "initial" and two.basis["due_lot"] == first.pk
    with pytest.raises(ValidationError, match="not due"):
        sign(supply, two, second)
    signed = sign(supply, two, first)
    assert accept(supply, propose(supply, cert)).qualification == q
    plan = intervals.schedules(q.supplier)[q.pk]
    assert plan.initial_remaining == 0 and plan.remaining == 2
    assert plan.due_month == intervals.months_after(timezone.localdate(signed.signed_at), 1)
    receive(supply, 4)
    last = receive(supply, 5)
    assert pending(q).basis["due_lot"] == last.pk


def test_qualification_recorders_are_distinct_from_comparison_authors_and_pin_denials_survive(
    supply,
):
    q = qualify(supply, every_lots=1)
    lot = receive(supply, 1)
    ready(supply, lot)
    item = pending(q)
    people = supply["people"]
    for role in ("receiver", "analyst", "reviewer"):
        actor = people[role]
        actor.groups.add(Group.objects.get(name="quality"))
        with pytest.raises(PermissionDenied, match="Another quality"):
            sign(supply, item, lot, actor=actor)
    with pytest.raises(ValidationError, match="Record changed"):
        sign(supply, item, lot, expected_revision=99)
    with pytest.raises(ValidationError, match="PIN was not accepted"):
        sign(supply, item, lot, pin="incorrect")
    assert PINCredential.objects.get(user=people["approver"]).failures == 1
    assert not ElectronicSignature.objects.filter(object_type="suppliers.reconfirmation").exists()
    assert pending(q) == item
    assert sign(supply, item, lot, actor=people["author"]).state == "confirmed"


def test_stale_certificate_correction_withdrawal_and_receipt_change(supply):
    q = qualify(supply, every_lots=1)
    lot = receive(supply, 1)
    cert, test = ready(supply, lot)
    item = pending(q)
    original = comparison.preview(item, lot)
    revised = correct(supply, cert, [result("99.20")], actor="analyst", number=cert.number)
    with pytest.raises(ValidationError, match="comparison changed"):
        sign(supply, item, lot, basis=original.basis)
    before_withdrawal = comparison.preview(item, lot)
    assert before_withdrawal.evidence["rows"][0]["difference"] == "1.05"
    certificates.withdraw_certificate(
        actor=supply["people"]["analyst"], certificate=revised, reason="Wrong record"
    )
    with pytest.raises(ValidationError, match="current certificate"):
        sign(supply, item, lot, basis=before_withdrawal.basis)
    certificate(supply, lot, value="100.10")
    receipt = quality.current_receipt(lot)
    quality.correct_receipt(
        actor=supply["people"]["receiver"],
        receipt=receipt,
        reason="Correction of date",
        **supplier_receipt(supply["supplier"], received_on=day(-1)),
    )
    with pytest.raises(ValidationError, match="Record changed"):
        sign(supply, item, lot)
    replacement = pending(q)
    assert replacement != item
    assert sign(supply, replacement, lot).evidence["rows"][0]["test"] == test.pk


def test_signed_basis_and_decision_roll_back_with_revocation(supply, monkeypatch):
    q = qualify(supply, every_lots=1)
    lot = receive(supply, 1)
    ready(supply, lot)
    item = pending(q)

    def fail(**kwargs):
        raise RuntimeError("Synthetic audit failure")

    with monkeypatch.context() as patch:
        patch.setattr(signing, "record_event", fail)
        with pytest.raises(RuntimeError, match="audit failure"):
            sign(supply, item, lot, outcome="not_confirmed")
    q.refresh_from_db()
    assert q.state == "approved" and pending(q) == item
    assert not AuditEvent.objects.filter(action="supplier_qualification.revoked").exists()
    assert not ElectronicSignature.objects.filter(object_type="suppliers.reconfirmation").exists()


def test_nonconforming_supplier_value_shows_exact_difference_without_inferred_tolerance(supply):
    q = qualify(supply, every_lots=1)
    first = receive(supply, 1)
    ready(supply, first, value="95")
    item = sign(supply, pending(q), first, outcome="not_confirmed")
    row = item.evidence["rows"][0]
    assert not row["supplier"]["conforms"] and row["lab_conforms"]
    assert Decimal(row["difference"]) == Decimal("5.25")


def test_no_arithmetic_on_censored_qualitative_or_different_units():
    from types import SimpleNamespace

    lab = SimpleNamespace(
        reportable_value=Decimal("0.00000002"),
        reportable_display="0.00000002",
        spec=SimpleNamespace(unit="g"),
    )
    line = SimpleNamespace(value=Decimal("0.00000003"), qualifier="", requirement={"unit": "g"})
    assert comparison.difference(lab, line) == "-0.00000001"
    line.qualifier = "<"
    assert comparison.difference(lab, line) is None
    line.qualifier = ""
    lab.reportable_display = "<0.00000002"
    assert comparison.difference(lab, line) is None
    lab.reportable_display = "0.00000002"
    line.requirement = {"unit": "kg"}
    assert comparison.difference(lab, line) is None
    line.value = lab.reportable_value = None
    assert comparison.difference(lab, line) is None


def test_an_estimated_display_prevents_subtraction_even_with_a_stored_number():
    from analytical.fixtures import requirement_payload
    from analytical.models import AnalyticalTest
    from quality.models import SupplierCertificateResult

    requirement = requirement_payload("identity")
    lab = AnalyticalTest(
        requirement=requirement, reportable_value=Decimal("1.02"), reportable_text="est. 1.02"
    )
    stated = SupplierCertificateResult(requirement=requirement, value=Decimal("1.01"))
    assert comparison.difference(lab, stated) is None
    assert lab.reportable_display == "est. 1.02"
    assert lab.reportable_value == Decimal("1.02")

    # Older exact results without frozen display text still use their stored value.
    lab.reportable_text = ""
    assert comparison.difference(lab, stated) == "0.01"


def test_signing_requires_an_answer_for_each_sample_and_rechecks_the_lot(supply):
    q = qualify(supply, every_lots=1)
    lot = receive(supply, 1)
    ready(supply, lot)
    item = pending(q)
    preview = comparison.preview(item, lot)
    assert not preview.reasons
    quality.add_sample(
        actor=supply["people"]["analyst"],
        lot=lot,
        reference="SYN-RC-S2",
        collected_at=timezone.now(),
        reason="New independent sample",
    )
    with pytest.raises(ValidationError, match="must complete"):
        sign(supply, item, lot, basis=preview.basis)
    assert pending(q).pk == item.pk


def test_competing_signatures_commit_only_the_first_comparison(monkeypatch, supply):
    from laboratory.tests.helpers import run_interleaved

    q = qualify(supply, every_lots=1)
    lot = receive(supply, 1)
    ready(supply, lot)
    item = pending(q)
    shown = comparison.preview(item, lot)
    outcome = run_interleaved(
        monkeypatch,
        signing,
        "record_event",
        lambda: sign(supply, item, lot, basis=shown.basis),
        lambda: sign(
            supply,
            item,
            lot,
            basis=shown.basis,
            actor=supply["people"]["author"],
            outcome="not_confirmed",
        ),
    )
    assert outcome["first"].state == "confirmed", outcome
    assert isinstance(outcome["second"], ValidationError) and "Record changed" in str(
        outcome["second"]
    ), outcome
    assert ElectronicSignature.objects.filter(object_type="suppliers.reconfirmation").count() == 1
    q.refresh_from_db()
    assert q.state == "approved" and not q.reconfirmations.filter(active=True).exists()


def test_signed_comparison_leaves_issued_evidence_and_original_pdf_unchanged(supply):
    from reporting import services as reporting
    from tests.test_integrated_journey import dispose

    people = supply["people"]
    q = qualify(supply, every_lots=1)
    lot = receive(supply, 1)
    ready(supply, lot)
    duty = pending(q)
    reviewed = comparison.preview(duty, lot)
    lot = dispose({"lot": lot}, people["approver"])
    assert lot.state == "released"
    evidence, digest, blockers = reporting.preview(lot)
    assert not blockers
    report = reporting.issue_report(
        actor=people["approver"],
        pin=PIN,
        lot=lot,
        recipient="Synthetic recipient",
        evidence_hash=digest,
        reason="Synthetic issue",
    )
    version = report.versions.get(number=1)
    original = bytes(version.pdf), reporting.signature_for(version).content_hash
    frozen = lot.revision, lot.disposition_evidence
    with pytest.raises(ValidationError, match="comparison changed"):
        sign(supply, duty, lot, basis=reviewed.basis)
    signed = sign(supply, duty, lot)
    assert signed.evidence["lot_revision"] == lot.revision
    lot.refresh_from_db()
    version.refresh_from_db()
    assert (lot.revision, lot.disposition_evidence) == frozen
    assert (bytes(version.pdf), reporting.signature_for(version).content_hash) == original
    assert reporting.preview(lot) == (evidence, digest, blockers)


def test_distinct_receipt_and_certificate_correctors_cannot_sign_even_with_quality(
    supply, django_user_model
):
    from tests.test_supplier_certificates import certify
    from tests.test_supplier_reliance import person

    people = supply["people"]
    roles = ("receipt_corrector", "original_transcriber", "correcting_transcriber")
    for role in roles:
        people[role] = person(django_user_model, "synthetic_" + role, "quality", "analyst")
    q = qualify(supply, every_lots=1)
    lot = receive(supply, 1)
    quality.correct_receipt(
        actor=people["receipt_corrector"],
        receipt=quality.current_receipt(lot),
        reason="Correct delivery reference",
        **supplier_receipt(supply["supplier"], shipment_ref="SYN-RC-CORRECT"),
    )
    cert = certify(supply, [result("99.65")], actor="original_transcriber", lot=lot)
    correct(supply, cert, [result("99.60")], actor="correcting_transcriber")
    test = lab_test(supply, lot)
    item = pending(q)
    for role in roles:
        with pytest.raises(PermissionDenied, match="Another quality"):
            sign(supply, item, lot, actor=people[role])
    assert sign(supply, item, lot).evidence["rows"][0]["test"] == test.pk


def test_covered_work_follows_individual_requirements_and_lot_tests(monkeypatch):
    from types import SimpleNamespace

    from analytical import contracts

    lot = SimpleNamespace(pk=81)
    # Two individual samples, a composite, a rejected lot sample and an authorized
    # retest from a replacement of C2. Every result still needs its own signed review.
    sources = SimpleNamespace(
        codes={"identity"},
        ordinary={"finish"},
        individuals={1: "C1", 2: "C2"},
        lot_samples={4},
        composites={3: (1, 2)},
        rejected={4},
        resamples={5: 2},
        blockers=[],
        holds=[],
    )
    read = SimpleNamespace(container_records=lambda ids: {81: sources} if 81 in ids else {})
    monkeypatch.setattr(contracts, "provider", lambda: read)

    def answer(sample, code="identity"):
        return SimpleNamespace(sample_id=sample, test_code=code)

    first, retest = answer(1), answer(5)
    extra, lot_test = answer(3), answer(3, "finish")
    rejected = answer(4, "finish")
    roots = [(1, first), (2, retest), (3, extra), (3, lot_test), (4, rejected)]

    def check(answers=roots, codes=("identity", "finish")):
        return comparison._container_tests(lot, {"identity"}, set(codes), answers)

    assert check() == ([first, retest, lot_test], False)
    assert check(codes=["finish"]) == ([lot_test], False)
    assert check(codes=["identity"]) == ([first, retest], False)
    assert check(roots[1:])[1]
    assert check(roots[:3] + roots[4:])[1]
    sources.resamples = {5: 1}
    assert check()[1]
    sources.resamples = {5: 2}
    sources.rejected.add(5)
    assert check()[1]
    sources.rejected.remove(5)
    sources.holds = ["Awaiting receipt review"]
    assert check()[1]
    sources.holds.clear()
    sources.blockers = ["One sample short"]
    assert check()[1]
    monkeypatch.setattr(contracts, "provider", object)
    assert check()[1]
