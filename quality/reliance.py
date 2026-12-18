"""Supplier results accepted in place of the laboratory's own tests.

A result stated on a supplier's certificate answers a requirement of a lot only through an
acceptance: an analyst proposes it and a reviewer who authored none of the certificate's records
signs it. The proposal is refused unless the lot's rule set allows reliance for the test, a
signed supplier qualification covers the supplier, the material, the test and the date the lot
was received, the certificate record is the current one and states the method and the limits,
the stated result meets the lot's current requirement, and the laboratory has not started
testing that requirement itself. What was relied on is frozen on the acceptance.

Nothing is edited: an acceptance is signed or withdrawn, and a withdrawn one is replaced by a
new proposal. A proposal is withdrawn with a reason; an acceptance already signed is withdrawn
with a signature. Whatever changes underneath it afterwards (the certificate record, the
receipt, the requirement, another certificate of the lot) does not change the acceptance; it
stops standing and blocks the disposition until it is withdrawn.

Lock order: the actor's account, then the acceptance row when one exists, then the lot, then
the supplier and its qualification rows.

Published for other modules:
- ``lot_reliance(lot)`` -> what the testing gate reads (through ``config.integrations``).
- ``standing_codes(lot)`` -> {test_code: label} of proposals and acceptances that stand.
- ``acceptance_author_ids(lot)`` -> everyone who proposed one; they must not sign the lot's
  QC disposition.
- ``lots_with_results_to_accept(user, queryset=None)`` -> lots in quarantine with a proposal
  this person may accept (``acceptance_denial``), annotated with ``waiting_since``.
- ``disposition_notices(lot)`` -> what a disposition signer should see; never a blocker.
"""

from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import DateTimeField, Exists, OuterRef, Subquery, Value
from django.utils import timezone

from core.audit import record_event
from core.models import ElectronicSignature
from core.services import own_tests, require_role, sign_transition, supplier_reliance_refusal
from core.services import validate_rules as check_rules

from . import certificates
from .models import (
    Lot,
    LotReceipt,
    ReceiptSource,
    SupplierCertificate,
    SupplierCertificateResult,
    SupplierResultAcceptance,
)
from .services import current_receipt

PROPOSER_ROLE = "analyst"
ACCEPTOR_ROLE = "reviewer"
# A proposal is withdrawn by any of these with a reason. An acceptance carries a reviewer's
# signature, so withdrawing it takes a signature of a reviewer or of quality.
WITHDRAW_ROLES = ("analyst", "reviewer", "quality")
SIGNED_WITHDRAW_ROLES = ("reviewer", "quality")
STATE = SupplierResultAcceptance.State
STANDING = (STATE.PROPOSED, STATE.ACCEPTED)
SCHEMA = "quality.supplier-result-acceptance/1"
SIGNED_TYPE = "quality.supplierresultacceptance"

QUARANTINE_ONLY = "Supplier results are accepted only while the lot is in quarantine."
NOT_SUPPLIED = "Only a lot received from a supplier can rely on a supplier's result."
NOT_CURRENT = (
    "This certificate record was corrected or withdrawn. Only the current record of a supplier "
    "certificate can be relied on."
)
REQUIREMENT_CHANGED = (
    "The result was compared with a requirement that is not the lot's current one. Correct the "
    "certificate record so that it is compared with the current requirements first."
)
DOES_NOT_MEET = (
    "The supplier's stated result does not meet the specification, so it cannot stand in for a "
    "test. Test the requirement in the laboratory."
)
CONTAINER_ONLY = (
    "A supplier result cannot answer a test required for each sampled container. "
    "Test the individual samples."
)
STAGED = (
    "This test is judged in stages by an acceptance table, on units tested in the laboratory. A "
    "supplier's stated result cannot stand in for it. Test the requirement in the laboratory."
)
MASS_ASSAY = (
    "This test's result is the assay result A of a test judged by mass variation, which "
    "estimates the content of each unit from it. A supplier's stated result cannot stand in for "
    "it. Test the requirement in the laboratory."
)
NOT_STATED = (
    "The certificate record states no method or no limits for this result. A result is relied "
    "on only when the certificate states how it was obtained and against which limits."
)
ALREADY = (
    "A supplier's result is already proposed or accepted for this requirement of the lot. "
    "Withdraw it before proposing another."
)
STALE = "The record changed. Reload and review it before continuing."
BASIS_CHANGED = (
    "What this proposal relied on has changed since it was made. Withdraw it and propose the "
    "supplier's result again."
)
BASIS_STALE = (
    "What this proposal would rely on changed after the page was opened. Review what is shown "
    "now, then submit again."
)
SELF_ACCEPTANCE = "You cannot accept a supplier's result you proposed."
CERTIFICATE_AUTHOR = (
    "You recorded or corrected the supplier certificate this result comes from; another "
    "reviewer accepts it."
)
RECEIPT_AUTHOR = (
    "You recorded or corrected the receipt details of this lot, which name the supplier and "
    "the date the acceptance relies on; another reviewer accepts it."
)
SIGNATURE_NEEDED = "Withdrawing a supplier result that was accepted takes a signature."
UNREADABLE = "its evidence cannot be read"


class RelianceRefused(ValidationError):
    """Nothing lets the supplier's result be relied on: the rule set does not allow it, or no
    signed qualification covers it. The refusal is audited; ``subject`` names what refused."""

    def __init__(self, subject, reasons):
        self.subject = subject
        self.reasons = [str(reason) for reason in reasons]
        super().__init__(self.reasons)


def _require_reason(reason):
    if not (reason or "").strip():
        raise ValidationError("A reason is required.")


def _lock_account(actor):
    # Signing locks the actor before any record; serialize here before taking a record lock.
    # NO KEY UPDATE stays compatible with deferred foreign-key checks on this account.
    get_user_model().objects.select_for_update(no_key=True).get(pk=actor.pk)


# What is relied on -------------------------------------------------------------------------------


def _chain_author_ids(certificate):
    """Everyone who recorded the certificate record or a record it corrects."""
    ids, record = set(), certificate
    while record is not None:
        ids.add(record.recorded_by_id)
        record = (
            SupplierCertificate.objects.filter(pk=record.corrects_id).first()
            if record.corrects_id
            else None
        )
    return ids


def _receipt_author_ids(lot):
    """Everyone who recorded or corrected the lot's receipt details: the supplier and the date
    of receipt an acceptance relies on are their data."""
    from .services import receipt_author_ids

    return receipt_author_ids(lot)


def _tested_here(lot, test_code):
    from analytical.gates import tested_here

    return tested_here(lot, test_code)


def conflicting_certificates(lot, result, *, heads=None):
    """Numbers of the lot's other current certificate records that state, for the same test, a
    result that does not meet the specification. A supplier's result is not relied on while
    another certificate of the same lot contradicts it."""
    if heads is None:
        heads = (chain[-1] for chain in certificates.lot_chains(lot))
    return [
        head.number
        for head in heads
        if head.pk != result.certificate_id
        and not certificates.is_withdrawn(head)
        and any(
            line.test_code == result.test_code and not line.conforms for line in head.results.all()
        )
    ]


def _conflict_text(numbers, test_code):
    return (
        f"supplier certificate {', '.join(numbers)} states a result for {test_code} that does "
        "not meet the specification"
    )


def basis_token(evidence):
    """One hash of what a proposal would rely on; a page opened before it changed is refused."""
    from analytical.contracts import canonical_hash

    return canonical_hash(evidence)


def _material(lot):
    from sampling.services import current_assignment

    assignment = current_assignment(lot)
    return assignment.material if assignment is not None else None


def _applied_rules(lot):
    """The rule set versions the lot is under: its own, then the ones that apply in addition
    to it. Each of them must allow a supplier's result to be relied on."""
    from sampling.services import applied_rules

    return applied_rules(lot)


def _rules_evidence(rules):
    return {
        "id": rules.pk,
        "code": rules.code,
        "version": rules.version,
        "own_tests": own_tests(rules),
    }


def _evidence(*, lot, result, receipt, qualification):
    """What an acceptance relies on, as frozen with it. Built the same way when the proposal is
    made and when it is signed, so a difference means something underneath has changed."""
    from analytical.contracts import parse_requirement
    from suppliers.qualification import qualification_evidence

    spec = parse_requirement(result.requirement)
    certificate, supplier = result.certificate, receipt.supplier
    rules, *additional = _applied_rules(lot)
    return {
        "schema": SCHEMA,
        "test_code": result.test_code,
        "name": spec.name,
        "result_type": spec.result_type,
        "unit": spec.unit,
        "acceptance": spec.acceptance,
        "requirement_source": spec.source,
        "requirement_hash": result.requirement_hash,
        "method": {"code": spec.method.code, "revision": spec.method.revision},
        "stated": {
            "result": result.value_text,
            "wording": result.stated_text,
            "method": result.method,
            "limits": result.limits,
        },
        "certificate": {
            "id": certificate.pk,
            "number": certificate.number,
            "issued_by": certificate.issued_by,
            "issued_on": certificate.issued_on.isoformat(),
            "stated_lot": certificate.stated_lot,
            "document_ref": certificate.document_ref,
            "author_ids": sorted(_chain_author_ids(certificate)),
        },
        "supplier": {
            "id": supplier.pk,
            "code": supplier.code,
            "name": supplier.name,
            "location": supplier.location,
        },
        "received_on": receipt.received_on.isoformat(),
        "qualification": qualification_evidence(qualification),
        "rules": _rules_evidence(rules),
        # Only when rule sets apply in addition to the lot's own: each allowed the reliance.
        **({"additional_rules": [_rules_evidence(r) for r in additional]} if additional else {}),
    }


def _record_checks(lot, result):
    """The rule set, then the lot's own records; returns the current receipt.

    Raises RelianceRefused when the rule set does not allow the result to be relied on, and
    ValidationError with the reason when it cannot be relied on as the records stand."""
    from analytical.contracts import canonical_hash

    certificate = result.certificate
    if certificate.lot_id != lot.pk:
        raise ValidationError("The supplier result belongs to another lot.")
    if lot.state != "quarantine":
        raise ValidationError(QUARANTINE_ONLY)
    # The rule sets speak first: what one of them keeps with the laboratory is never relied
    # on, whatever the records say. Every rule set version the lot is under must allow it.
    for rules in _applied_rules(lot):
        check_rules(rules)
        if refusal := supplier_reliance_refusal(rules, result.test_code):
            reasons = [refusal]
            if result.requirement.get("per_container"):
                reasons.append(CONTAINER_ONLY)
            raise RelianceRefused(str(rules), reasons)
    if certificates.change_blocker(certificate):
        raise ValidationError(NOT_CURRENT)
    receipt = current_receipt(lot)
    if receipt is None or receipt.source != ReceiptSource.SUPPLIER:
        raise ValidationError(NOT_SUPPLIED)
    required, _ = certificates.lot_requirements(lot)
    code = result.test_code
    if result.requirement.get("per_container") or (
        code in required and required[code][1].per_container
    ):
        raise RelianceRefused(f"Individual samples for {code}", [CONTAINER_ONLY])
    if code not in required or canonical_hash(required[code][0]) != result.requirement_hash:
        raise ValidationError(REQUIREMENT_CHANGED)
    if required[code][1].unit_plan:
        raise ValidationError("A single supplier result cannot replace a sample-unit plan.")
    if required[code][1].is_staged:
        raise ValidationError(STAGED)
    if any(spec.assay_code == code for _, spec in required.values()):
        raise ValidationError(MASS_ASSAY)
    if not result.conforms:
        raise ValidationError(DOES_NOT_MEET)
    if not result.method.strip() or not result.limits.strip():
        raise ValidationError(NOT_STATED)
    if conflict := conflicting_certificates(lot, result):
        text = _conflict_text(conflict, code)
        raise ValidationError(
            f"{text[0].upper()}{text[1:]}. Correct or withdraw that record if it is wrong, or "
            "test the requirement in the laboratory."
        )
    if started := _tested_here(lot, code):
        raise ValidationError(started)
    return receipt


def _authorization(lot, result, receipt, *, lock):
    """The supplier qualification relied on. Raises RelianceRefused when none covers the
    supplier, the material, the test and the day the lot was received."""
    from suppliers.models import SupplierQualification
    from suppliers.qualification import reliance_finding

    code = result.test_code
    material = _material(lot)
    finding = reliance_finding(
        receipt.supplier, material, code, receipt.received_on, lock=lock, receipt=receipt
    )
    if not finding.ok:
        raise RelianceRefused(finding.subject, finding.reasons)
    return SupplierQualification.objects.select_related("supplier", "material").get(
        pk=finding.evidence["id"]
    )


def proposal_refusal(lot, result):
    """Why this stated result cannot be proposed in place of a test now, or "".

    Read-only preflight for pages; the service repeats it under the locks.
    """
    if SupplierResultAcceptance.objects.filter(
        lot=lot, test_code=result.test_code, state__in=STANDING
    ).exists():
        return ALREADY
    try:
        receipt = _record_checks(lot, result)
        _authorization(lot, result, receipt, lock=False)
    except ValidationError as exc:
        return " ".join(exc.messages)
    return ""


def proposal_basis(lot, result):
    """The evidence a proposal made now would freeze, for the page that asks for the reason."""
    receipt = _record_checks(lot, result)
    qualification = _authorization(lot, result, receipt, lock=False)
    return _evidence(lot=lot, result=result, receipt=receipt, qualification=qualification)


def acceptance_content(acceptance):
    """An acceptance as audit evidence."""
    return {
        "lot": acceptance.lot_id,
        "test_code": acceptance.test_code,
        "result": acceptance.result_id,
        "qualification": acceptance.qualification_id,
        "state": acceptance.state,
        "evidence": acceptance.evidence,
    }


# Transitions -------------------------------------------------------------------------------------


def _audit_refusal(actor, lot, result, refusal, reason):
    """A refused proposal is audited on the lot in its own transaction, after the rollback."""
    with transaction.atomic():
        record_event(
            actor=actor,
            action="supplier_result.refused",
            obj=lot,
            after={
                "test_code": result.test_code,
                "result": result.pk,
                "certificate": result.certificate.number,
                "refused_by": refusal.subject,
                "reasons": refusal.reasons,
            },
            reason=reason,
        )


def propose_acceptance(*, actor, result, basis, reason):
    """Propose that a result stated on the supplier's certificate stands in for the laboratory's
    test of that requirement. It answers nothing until a reviewer signs it.

    ``basis`` is the token of what the proposer was shown (``basis_token`` of
    ``proposal_basis``): a proposal never freezes evidence its author has not seen."""
    require_role(actor, PROPOSER_ROLE)
    _require_reason(reason)
    result = SupplierCertificateResult.objects.select_related("certificate__lot").get(pk=result.pk)
    lot = result.certificate.lot
    try:
        with transaction.atomic():
            _lock_account(actor)
            require_role(actor, PROPOSER_ROLE)
            lot = Lot.objects.select_related("rules").select_for_update(of=("self",)).get(pk=lot.pk)
            if lot.state != "quarantine":
                raise ValidationError(QUARANTINE_ONLY)
            if SupplierResultAcceptance.objects.filter(
                lot=lot, test_code=result.test_code, state__in=STANDING
            ).exists():
                raise ValidationError(ALREADY)
            receipt = _record_checks(lot, result)
            qualification = _authorization(lot, result, receipt, lock=True)
            evidence = _evidence(
                lot=lot, result=result, receipt=receipt, qualification=qualification
            )
            if basis != basis_token(evidence):
                raise ValidationError(BASIS_STALE)
            acceptance = SupplierResultAcceptance(
                lot=lot,
                test_code=result.test_code,
                result=result,
                qualification=qualification,
                requirement_hash=result.requirement_hash,
                evidence=evidence,
                reason=reason,
                proposed_by=actor,
            )
            acceptance.full_clean()
            acceptance.save()
            lot.revision += 1
            lot.save(update_fields=["revision"])
            record_event(
                actor=actor,
                action="supplier_result.proposed",
                obj=acceptance,
                after=acceptance_content(acceptance),
                reason=reason,
            )
            return acceptance
    except RelianceRefused as refusal:
        _audit_refusal(actor, lot, result, refusal, reason)
        raise


def acceptance_denial(actor, acceptance):
    """Why this person cannot sign this acceptance now, or "". Signing repeats it under lock."""
    if acceptance.state == STATE.WITHDRAWN:
        return "This proposal was withdrawn. Propose the supplier's result again."
    if acceptance.state == STATE.ACCEPTED:
        return "This supplier result is already accepted."
    if acceptance.proposed_by_id == actor.pk:
        return SELF_ACCEPTANCE
    if actor.pk in _chain_author_ids(acceptance.result.certificate):
        return CERTIFICATE_AUTHOR
    if actor.pk in _receipt_author_ids(acceptance.lot):
        return RECEIPT_AUTHOR
    return ""


def lots_with_results_to_accept(user, queryset=None):
    """The lots of ``queryset`` (all lots by default) in quarantine with at least one proposed
    supplier result that ``user`` may accept, annotated with ``waiting_since``: the earliest
    ``proposed_at`` (a datetime) among the proposals of that lot this person may accept.

    Mirrors ``accept_result`` through its own predicate ``acceptance_denial``: permission
    "reviewer" on an active account, and not the proposer, not a recorder of the certificate
    record or of any record its correction chain corrects, not a recorder or corrector of the
    lot's receipt details. Those walk the correction chain and the receipt history, so the
    allowed proposals are found in Python by calling ``acceptance_denial`` for each proposal on
    a lot in quarantine (proposals awaiting acceptance are few by nature). Refusals that apply
    to everyone (the basis changed, the qualification no longer covers it) are not applied: the
    proposal still awaits acceptance. Without the role the result is empty."""
    queryset = Lot.objects.all() if queryset is None else queryset
    # Empty but annotated like the full answer: an empty subquery would become an untyped NULL
    # in the dashboard's age aggregate, and an aggregate or ordering needs ``waiting_since``.
    empty = queryset.none().annotate(waiting_since=Value(None, output_field=DateTimeField()))
    if not (user.pk and user.is_active and user.groups.filter(name=ACCEPTOR_ROLE).exists()):
        return empty
    proposed = SupplierResultAcceptance.objects.filter(
        state=STATE.PROPOSED, lot__state="quarantine"
    ).select_related("lot", "result__certificate")
    allowed = [acceptance.pk for acceptance in proposed if not acceptance_denial(user, acceptance)]
    if not allowed:
        return empty
    mine = SupplierResultAcceptance.objects.filter(pk__in=allowed, lot=OuterRef("pk"))
    return queryset.filter(Exists(mine), state="quarantine").annotate(
        waiting_since=Subquery(mine.order_by("proposed_at").values("proposed_at")[:1])
    )


def accept_result(*, actor, pin, acceptance, expected_revision, reason):
    """Sign that the supplier's stated result stands in for the laboratory's test. Everything
    the proposal relied on is checked again under the locks and must be unchanged."""

    def apply(locked):
        from suppliers.intervals import hold_reason, lock_suppliers
        from suppliers.models import SupplierQualification
        from suppliers.qualification import covers

        lot = (
            Lot.objects.select_related("rules")
            .select_for_update(of=("self",))
            .get(pk=locked.lot_id)
        )
        if lot.state != "quarantine":
            raise ValidationError(QUARANTINE_ONLY)
        if locked.state != STATE.PROPOSED:
            raise ValidationError(acceptance_denial(actor, locked))
        result = SupplierCertificateResult.objects.select_related("certificate").get(
            pk=locked.result_id
        )
        if actor.pk == locked.proposed_by_id:
            raise PermissionDenied(SELF_ACCEPTANCE)
        if actor.pk in _chain_author_ids(result.certificate):
            raise PermissionDenied(CERTIFICATE_AUTHOR)
        if actor.pk in _receipt_author_ids(lot):
            raise PermissionDenied(RECEIPT_AUTHOR)
        receipt = _record_checks(lot, result)
        # An interval may have come due under any overlapping qualification since proposal.
        lock_suppliers(receipt.supplier_id)
        material = _material(lot)
        if denial := hold_reason(
            receipt.supplier, material, locked.test_code, receipt.received_on, receipt=receipt
        ):
            raise RelianceRefused(str(receipt.supplier), [denial])
        # The qualification the proposal named, locked: a revocation being signed is waited for.
        qualification = (
            SupplierQualification.objects.select_for_update(of=("self",))
            .select_related("supplier", "material")
            .get(pk=locked.qualification_id)
        )
        if not covers(qualification, locked.test_code, receipt.received_on):
            raise ValidationError(
                f"{qualification.label} no longer covers this result: it was revoked, or the "
                "lot's date of receipt is outside its dates. " + BASIS_CHANGED
            )
        if (
            qualification.supplier_id != receipt.supplier_id
            or qualification.material_id != getattr(material, "pk", None)
            or _evidence(lot=lot, result=result, receipt=receipt, qualification=qualification)
            != locked.evidence
        ):
            raise ValidationError(BASIS_CHANGED)
        locked.state = STATE.ACCEPTED
        locked.accepted_at = timezone.now()
        lot.revision += 1
        lot.save(update_fields=["revision"])

    try:
        return sign_transition(
            actor=actor,
            pin=pin,
            obj=acceptance,
            expected_revision=expected_revision,
            meaning="accepted",
            reason=reason,
            permission=ACCEPTOR_ROLE,
            apply=apply,
        )
    except RelianceRefused as refusal:
        _audit_refusal(actor, acceptance.lot, acceptance.result, refusal, reason)
        raise


def withdrawal_refusal(acceptance):
    """Why this proposal or acceptance cannot be withdrawn now, or ""."""
    if acceptance.lot.state != "quarantine":
        return QUARANTINE_ONLY
    if acceptance.state == STATE.WITHDRAWN:
        return "This record is already withdrawn."
    return ""


def withdrawal_roles(acceptance):
    """The roles that may withdraw this record: a signed acceptance takes a signing role."""
    return SIGNED_WITHDRAW_ROLES if acceptance.state == STATE.ACCEPTED else WITHDRAW_ROLES


def _withdraw(locked, lot, actor, reason):
    locked.state = STATE.WITHDRAWN
    locked.withdrawn_by = actor
    locked.withdrawn_at = timezone.now()
    locked.withdrawal_reason = reason.strip()
    lot.revision += 1
    lot.save(update_fields=["revision"])


@transaction.atomic
def withdraw_proposal(*, actor, acceptance, expected_revision, reason):
    """Withdraw a proposal that nobody has accepted: the requirement is then answered by a test
    in the laboratory, or by a new proposal. The record is kept."""
    require_role(actor, *WITHDRAW_ROLES)
    _require_reason(reason)
    _lock_account(actor)
    locked = SupplierResultAcceptance.objects.select_for_update(of=("self",)).get(pk=acceptance.pk)
    if locked.revision != expected_revision:
        raise ValidationError(STALE)
    lot = Lot.objects.select_for_update().get(pk=locked.lot_id)
    locked.lot = lot
    if refusal := withdrawal_refusal(locked):
        raise ValidationError(refusal)
    if locked.state != STATE.PROPOSED:
        raise ValidationError(SIGNATURE_NEEDED)
    _withdraw(locked, lot, actor, reason)
    locked.revision += 1
    locked.full_clean()
    locked.save()
    record_event(
        actor=actor,
        action="supplier_result.withdrawn",
        obj=locked,
        before={"state": STATE.PROPOSED},
        after={"state": locked.state, "test_code": locked.test_code, "lot": lot.pk},
        reason=reason,
    )
    return locked


def withdraw_accepted(*, actor, pin, acceptance, expected_revision, reason):
    """Withdraw an acceptance that was signed. It reverses a signed decision, so a reviewer or
    a quality person signs it; the signer may be the one who accepted it."""
    held = set(actor.groups.filter(name__in=SIGNED_WITHDRAW_ROLES).values_list("name", flat=True))
    permission = next((role for role in SIGNED_WITHDRAW_ROLES if role in held), None)
    if permission is None:
        raise PermissionDenied("Your role does not permit this action.")

    def apply(locked):
        lot = Lot.objects.select_for_update().get(pk=locked.lot_id)
        locked.lot = lot
        if refusal := withdrawal_refusal(locked):
            raise ValidationError(refusal)
        if locked.state != STATE.ACCEPTED:
            raise ValidationError(STALE)
        _withdraw(locked, lot, actor, reason)

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=acceptance,
        expected_revision=expected_revision,
        meaning="withdrawn",
        reason=reason,
        permission=permission,
        apply=apply,
    )


# Reading -----------------------------------------------------------------------------------------


@dataclass
class _StandingRead:
    certificates: dict[int, SupplierCertificate]
    receipt: LotReceipt | None
    requirement_hashes: dict[str, str]
    testing_started: dict[str, str]


def standing_problems(acceptance, lot=None, required=None, *, read=None):
    """Why a proposal or an acceptance no longer stands on what it relied on (empty when it
    does).

    An acceptance already signed stands when its qualification is revoked afterwards: that is
    shown as a notice. A proposal does not: nobody can sign it any more, so it is a problem.
    """
    from analytical.contracts import canonical_hash

    lot = lot or acceptance.lot
    evidence, problems = acceptance.evidence, []
    try:
        supplier_id, received_on = evidence["supplier"]["id"], evidence["received_on"]
    except KeyError, TypeError:
        return [UNREADABLE]
    certificate = acceptance.result.certificate
    changed = (
        certificates.change_blocker(certificate)
        if read is None
        else certificate.pk not in read.certificates
    )
    if changed:
        problems.append(
            f"supplier certificate {certificate.number} was corrected or withdrawn after the "
            "result was taken from it"
        )
    elif conflict := conflicting_certificates(
        lot, acceptance.result, heads=None if read is None else read.certificates.values()
    ):
        problems.append(_conflict_text(conflict, acceptance.test_code))
    receipt = current_receipt(lot) if read is None else read.receipt
    if receipt is None or receipt.source != ReceiptSource.SUPPLIER:
        problems.append("the receipt details no longer name a supplier")
    elif receipt.supplier_id != supplier_id:
        problems.append("the receipt details now name another supplier")
    elif receipt.received_on.isoformat() != received_on:
        problems.append(
            f"the date received was corrected from {received_on} to "
            f"{receipt.received_on.isoformat()}"
        )
    code = acceptance.test_code
    if read is None:
        if required is None:
            required, _ = certificates.lot_requirements(lot)
        current_hash = canonical_hash(required[code][0]) if code in required else None
        started = _tested_here(lot, code)
    else:
        current_hash = read.requirement_hashes.get(code)
        started = read.testing_started.get(code, "")
    if acceptance.result.requirement.get("per_container") or (
        required and code in required and required[code][1].per_container
    ):
        problems.append(CONTAINER_ONLY.rstrip("."))
    if current_hash != acceptance.requirement_hash:
        problems.append("the lot's requirement for this test has changed")
    if started:
        problems.append(started.rstrip("."))
    if acceptance.state == STATE.PROPOSED:
        # Read now, not from a copy loaded with the proposal: a revocation may have followed.
        qualification = type(acceptance.qualification).objects.get(pk=acceptance.qualification_id)
        if qualification.state != qualification.State.APPROVED:
            problems.append(f"{qualification.label} was revoked before the proposal was accepted")
        if receipt and receipt.supplier_id:
            from suppliers.intervals import hold_reason

            if hold := hold_reason(
                receipt.supplier, _material(lot), code, receipt.received_on, receipt=receipt
            ):
                problems.append(hold.rstrip("."))
        for rules in _applied_rules(lot):
            try:
                check_rules(rules)
            except ValidationError:
                problems.append(f"rule set {rules} is no longer approved and effective")
    return problems


def lot_acceptances(lot):
    """Every proposal and acceptance of the lot for display, oldest first, each with the
    reasons it no longer stands and what has happened to its qualification since."""
    from suppliers.qualification import reliance_notice

    rows = list(
        SupplierResultAcceptance.objects.filter(lot=lot).select_related(
            "result__certificate", "qualification", "proposed_by", "withdrawn_by"
        )
    )
    required = certificates.lot_requirements(lot)[0] if rows else {}
    for row in rows:
        row.problems = standing_problems(row, lot, required) if row.stands else []
        row.notice = reliance_notice(row.evidence) if row.state == STATE.ACCEPTED else ""
    return rows


def standing_codes(lot):
    """{test_code: label} of the lot's proposals and acceptances that have not been withdrawn."""
    rows = SupplierResultAcceptance.objects.filter(lot_id=lot.pk, state__in=STANDING)
    return {row.test_code: row.label for row in rows}


def standing_by_lot(lot_ids):
    """{(lot id, test_code): label} for a page of tests; one query."""
    rows = SupplierResultAcceptance.objects.filter(lot_id__in=set(lot_ids), state__in=STANDING)
    return {(row.lot_id, row.test_code): row.label for row in rows}


def _acceptance_signatures():
    return ElectronicSignature.objects.filter(object_type=SIGNED_TYPE, meaning="accepted").order_by(
        "-signed_at", "-pk"
    )


def acceptance_signature(acceptance):
    return _acceptance_signatures().filter(object_id=str(acceptance.pk)).first()


def _gate_entry(acceptance, signature):
    """An accepted supplier result as the lot's analytical evidence holds it."""
    evidence = acceptance.evidence
    qualification = evidence["qualification"]
    return {
        "acceptance": acceptance.pk,
        "label": acceptance.label,
        "test_code": acceptance.test_code,
        "name": evidence["name"],
        "requirement_source": evidence["requirement_source"],
        "requirement_hash": acceptance.requirement_hash,
        "method": evidence["method"],
        "result_type": evidence["result_type"],
        "unit": evidence["unit"],
        "criterion": evidence["acceptance"],
        "stated": evidence["stated"],
        "certificate": {
            key: evidence["certificate"][key]
            for key in ("number", "issued_by", "issued_on", "stated_lot", "document_ref")
        },
        "supplier": {key: evidence["supplier"][key] for key in ("code", "name", "location")},
        "received_on": evidence["received_on"],
        "qualification": {
            key: qualification[key]
            for key in ("id", "label", "evidence_ref", "valid_from", "valid_until")
        },
        "proposed_by": acceptance.proposed_by.get_username(),
        "proposed_at": acceptance.proposed_at.isoformat(),
        "signature": None
        if signature is None
        else {
            "id": signature.pk,
            "signer": signature.signer_name,
            "meaning": signature.meaning,
            "signed_at": signature.signed_at.isoformat(),
            "revision": signature.revision,
            "content_hash": signature.content_hash,
        },
    }


def lot_reliance(lot):
    """What the testing gate reads about the lot's supplier results.

    ``accepted`` holds, by test code, each signed acceptance that still stands; ``blockers``
    name the proposals awaiting a signature and the acceptances that no longer stand;
    ``author_ids`` are the people whose data an accepted result is (the proposer and everyone
    who recorded the certificate).
    """
    rows = [row for row in lot_acceptances(lot) if row.stands]
    accepted, blockers, authors = {}, [], set()
    for row in rows:
        if row.problems:
            kind = "accepted supplier result" if row.state == STATE.ACCEPTED else "proposal"
            blockers.append(
                f"{row.label}: the {kind} for {row.test_code} no longer stands: "
                f"{'; '.join(row.problems)}. Withdraw it, then propose the supplier's result "
                "again or test the requirement in the laboratory."
            )
        elif row.state == STATE.PROPOSED:
            blockers.append(
                f"{row.label}: the supplier's result for {row.test_code} awaits acceptance by "
                "a reviewer."
            )
        else:
            accepted[row.test_code] = _gate_entry(row, acceptance_signature(row))
            authors.add(row.proposed_by_id)
            authors.update(row.evidence["certificate"]["author_ids"])
    return {
        "standing": {row.test_code: row.label for row in rows},
        "accepted": accepted,
        "blockers": blockers,
        "author_ids": sorted(authors),
    }


def lot_answers_by_lot(lots, current):
    """Batch the standing checks and accepted evidence for the read-only decision queue."""
    from analytical.gates import tested_here_by_lot

    lot_by_id = {lot.pk: lot for lot in lots}
    answers = {lot_id: {"standing": {}, "accepted": {}} for lot_id in lot_by_id}
    rows = list(
        SupplierResultAcceptance.objects.filter(
            lot_id__in=lot_by_id, state__in=STANDING
        ).select_related("result__certificate", "proposed_by")
    )
    accepted = []
    for row in rows:
        answers[row.lot_id]["standing"][row.test_code] = row.label
        if row.state == STATE.ACCEPTED:
            accepted.append(row)
    if not accepted:
        return answers

    lot_ids = {row.lot_id for row in accepted}
    heads = {}
    for certificate in (
        SupplierCertificate.objects.filter(
            lot_id__in=lot_ids, corrected_by__isnull=True, withdrawal__isnull=True
        )
        .select_related("withdrawal")
        .prefetch_related("results")
    ):
        heads.setdefault(certificate.lot_id, {})[certificate.pk] = certificate
    receipts = {
        row.lot_id: row
        for row in LotReceipt.objects.filter(lot_id__in=lot_ids, corrected_by__isnull=True)
    }
    started = tested_here_by_lot(lot_ids)
    reads = {
        lot_id: _StandingRead(
            heads.get(lot_id, {}),
            receipts.get(lot_id),
            current[lot_id],
            started.get(lot_id, {}),
        )
        for lot_id in lot_ids
    }
    signatures = {}
    for signature in _acceptance_signatures().filter(object_id__in=[str(r.pk) for r in accepted]):
        signatures.setdefault(signature.object_id, signature)
    for row in accepted:
        if not standing_problems(row, lot_by_id[row.lot_id], read=reads[row.lot_id]):
            answers[row.lot_id]["accepted"][row.test_code] = _gate_entry(
                row, signatures.get(str(row.pk))
            )
    return answers


def acceptance_author_ids(lot):
    """Everyone who proposed a supplier's result for the lot, withdrawn proposals included."""
    return set(
        SupplierResultAcceptance.objects.filter(lot=lot).values_list("proposed_by_id", flat=True)
    )


def stated_text(evidence):
    """The stated result as words: "99.60 %" or "Conforms (stated as: Complies)"."""
    stated = evidence["stated"]
    if stated["wording"]:
        return f"{stated['result']} (stated as: {stated['wording']})"
    return f"{stated['result']} {evidence['unit']}".strip()


def disposition_notices(lot):
    """What a disposition signer should see about supplier results accepted in place of tests:
    which requirements they answer, and a qualification revoked since. Never a blocker."""
    notices = []
    for row in lot_acceptances(lot):
        if row.state != STATE.ACCEPTED or row.problems:
            continue  # A proposal or an acceptance that no longer stands blocks the gate.
        evidence = row.evidence
        notices.append(
            f"{evidence['name']}: the supplier's stated result {stated_text(evidence)} on "
            f"certificate {evidence['certificate']['number']} was accepted in place of a "
            f"laboratory test ({row.label}, {evidence['qualification']['label']})."
            + (f" {row.notice} This does not block the disposition." if row.notice else "")
        )
    return notices
