import datetime
from decimal import Decimal

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Q
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from catalog.units import plain
from core.audit import record_event
from core.services import is_additional, require_role, sign_transition, validate_rules

from . import authority
from .models import Lot, LotReceipt, ReceiptCondition, ReceiptSource, Result, Sample

# What a receipt states. Every key is required, exactly as entered; nothing is defaulted.
RECEIPT_FIELDS = (
    "source",
    "supplier",
    "supplier_lot",
    "manufacturer",
    "manufacturer_location",
    "manufacturer_lot",
    "shipment_ref",
    "received_on",
    "quantity",
    "quantity_unit",
    "containers",
    "container_description",
    "condition",
    "condition_notes",
)
RECEIPT_TEXT = (
    "supplier_lot",
    "manufacturer",
    "manufacturer_location",
    "manufacturer_lot",
    "shipment_ref",
    "container_description",
    "condition_notes",
)
OUTSIDE_SOURCE = ("supplier_lot", "manufacturer", "manufacturer_location", "manufacturer_lot")
RECEIPT_STALE = "The receipt details changed. Reload and review them before correcting."


ADDITIONAL_RULES = (
    "Rule set {rules} applies in addition to a lot's own rule set and is selected by the "
    "lot's material, stage and scopes. Choose the lot's own rule set."
)


def effective_rules(rules):
    validate_rules(rules)
    required = rules.policy["required_tests"]
    return required


def current_receipt(lot):
    """The lot's receipt details in force: the record that no correction has replaced."""
    return (
        LotReceipt.objects.filter(lot=lot, corrected_by__isnull=True)
        .select_related("supplier", "recorded_by")
        .first()
    )


def receipt_content(receipt):
    """Receipt details as audit evidence: exact text, plain decimals, the supplier by code."""
    return {
        "lot": receipt.lot_id,
        "source": receipt.source,
        "supplier": receipt.supplier.code if receipt.supplier_id else None,
        "supplier_lot": receipt.supplier_lot,
        "manufacturer": receipt.manufacturer,
        "manufacturer_location": receipt.manufacturer_location,
        "manufacturer_lot": receipt.manufacturer_lot,
        "shipment_ref": receipt.shipment_ref,
        "received_on": receipt.received_on.isoformat(),
        "quantity": plain(receipt.quantity),
        "quantity_unit": receipt.quantity_unit,
        "containers": receipt.containers,
        "container_description": receipt.container_description,
        "condition": receipt.condition,
        "condition_notes": receipt.condition_notes,
        "corrects": receipt.corrects_id,
    }


def _stated(content):
    return {key: value for key, value in content.items() if key != "corrects"}


def _receipt_values(values):
    """Check receipt details as a whole; field formats are checked again by the model."""
    if not isinstance(values, dict) or set(values) != set(RECEIPT_FIELDS):
        raise ValidationError("Receipt details are incomplete.")
    data = dict(values)
    for name in RECEIPT_TEXT:
        data[name] = (data[name] or "").strip()
    errors = {}
    if data["source"] == ReceiptSource.SUPPLIER:
        if data["supplier"] is None:
            errors["supplier"] = "Select the supplier the lot was received from."
    elif data["source"] == ReceiptSource.ON_SITE:
        if data["supplier"] is not None or any(data[name] for name in OUTSIDE_SOURCE):
            errors["source"] = (
                "Material made on site has no supplier, supplier lot or outside manufacturer."
            )
    else:
        errors["source"] = "Choose where the lot came from."
    if not data["manufacturer"] and (data["manufacturer_location"] or data["manufacturer_lot"]):
        errors["manufacturer"] = "Name the manufacturer when giving its location or lot number."
    received = data["received_on"]
    if not isinstance(received, datetime.date) or isinstance(received, datetime.datetime):
        errors["received_on"] = "Enter the date the lot was received."
    elif received > timezone.localdate():
        errors["received_on"] = "The date received cannot be in the future."
    quantity = data["quantity"]
    if not isinstance(quantity, Decimal) or not quantity.is_finite() or quantity <= 0:
        errors["quantity"] = "Enter an exact quantity greater than zero."
    containers = data["containers"]
    if isinstance(containers, bool) or not isinstance(containers, int) or containers < 1:
        errors["containers"] = "Enter the number of containers received, at least one."
    if not data["shipment_ref"]:
        errors["shipment_ref"] = "Enter the delivery or batch document."
    if not data["container_description"]:
        errors["container_description"] = "Describe the containers."
    if data["condition"] == ReceiptCondition.DISCREPANCY and not data["condition_notes"]:
        errors["condition_notes"] = "Describe the discrepancy found on receipt."
    if errors:
        raise ValidationError(errors)
    return data


def lock_quarantined(actor, lot, refusal):
    # Signing locks the actor before the lot; serialize here before taking any record lock.
    # NO KEY UPDATE stays compatible with deferred foreign-key checks on this account.
    get_user_model().objects.select_for_update(no_key=True).get(pk=actor.pk)
    lot = Lot.objects.select_for_update().get(pk=lot.pk)
    if lot.state != "quarantine":
        raise ValidationError(refusal)
    return lot


def _add_receipt(*, actor, lot, reason, values, corrects=None):
    if not (reason or "").strip():
        raise ValidationError("A reason is required.")
    receipt = LotReceipt(
        lot=lot, recorded_by=actor, reason=reason, corrects=corrects, **_receipt_values(values)
    )
    if corrects is not None and _stated(receipt_content(receipt)) == _stated(
        receipt_content(corrects)
    ):
        raise ValidationError("The correction changes nothing.")
    receipt.full_clean()
    receipt.save()
    if receipt.supplier_id or (corrects and corrects.supplier_id):
        from suppliers.intervals import receipt_changed

        receipt_changed(actor, receipt.supplier_id, corrects.supplier_id if corrects else None)
    record_event(
        actor=actor,
        action="lot.receipt_corrected" if corrects else "lot.receipt_recorded",
        obj=receipt,
        reason=reason,
        before=receipt_content(corrects) if corrects else None,
        after=receipt_content(receipt),
    )
    return receipt


@transaction.atomic
def receive_lot(*, actor, number, material, rules, reason, receipt, client=None):
    """Receive a lot into quarantine together with its receipt details, or not at all."""
    if isinstance(receipt, dict) and receipt.get("supplier"):
        # A supplied receipt can move a comparison. Lock the actor before the supplier
        # just as for a receipt correction or signature.
        get_user_model().objects.select_for_update(no_key=True).filter(pk=actor.pk).first()
    require_role(actor, "analyst")
    effective_rules(rules)
    if is_additional(rules):
        raise ValidationError(ADDITIONAL_RULES.format(rules=rules))
    if client is not None:
        from workspaces.models import Client

        client = Client.objects.filter(pk=client.pk).first()
        if client is None:
            raise ValidationError("Choose a registered client.")
    lot = Lot.objects.create(
        number=number, material=material, rules=rules, created_by=actor, client=client
    )
    record_event(
        actor=actor,
        action="lot.received",
        obj=lot,
        reason=reason,
        after={"number": number, "material": material, "rules": rules.pk, **lot.client_identity()},
    )
    _add_receipt(actor=actor, lot=lot, reason=reason, values=receipt)
    return lot


@transaction.atomic
def record_receipt(*, actor, lot, reason, **values):
    """Add receipt details to a quarantined lot that has none (received before they were kept)."""
    require_role(actor, "analyst")
    lot = lock_quarantined(actor, lot, "Only quarantined lots accept receipt details.")
    if LotReceipt.objects.filter(lot=lot).exists():
        raise ValidationError("Receipt details are already recorded; correct them instead.")
    receipt = _add_receipt(actor=actor, lot=lot, reason=reason, values=values)
    lot.revision += 1
    lot.save(update_fields=["revision"])
    return receipt


@transaction.atomic
def correct_receipt(*, actor, receipt, reason, **values):
    """Replace the current receipt details with a linked record; the original is kept."""
    require_role(actor, "analyst")
    lot = lock_quarantined(actor, receipt.lot, "Only quarantined lots accept receipt corrections.")
    current = current_receipt(lot)
    if current is None or current.pk != receipt.pk:
        raise ValidationError(RECEIPT_STALE)
    corrected = _add_receipt(actor=actor, lot=lot, reason=reason, values=values, corrects=current)
    lot.revision += 1
    lot.save(update_fields=["revision"])
    return corrected


def needs_individual_sampling(lot):
    """A hold can supersede the assignment but cannot erase a sampled lot's sources."""
    return lot.qc_assignments.filter(
        Q(superseded_by__isnull=True) | Q(pk__in=lot.sampling_records.values("assignment_id")),
        payload__tests__contains=[{"per_container": True}],
    ).exists()


@transaction.atomic
def add_sample(*, actor, lot, reference, collected_at, reason):
    from sampling.services import current_assignment, requires_plan_sampling

    require_role(actor, "analyst")
    lot = lock_quarantined(actor, lot, "Only quarantined lots accept new samples.")
    require_role(actor, "analyst")  # Check again if a role change held the account lock.
    if needs_individual_sampling(lot):
        raise ValidationError(
            "This lot needs individual container samples. Use Record sampling on its sampling page."
        )
    if requires_plan_sampling(current_assignment(lot)):
        raise ValidationError(
            "Check Requirements and sampling. Use Record sampling once the requirements are ready."
        )
    return _collect_locked_sample(
        actor=actor, lot=lot, reference=reference, collected_at=collected_at, reason=reason
    )


def _collect_locked_sample(*, actor, lot, reference, collected_at, reason):
    """Append a sample inside an approved sampling transaction or add_sample.

    Call after authorization with the account and quarantined lot locked in that order.
    Each linked sample advances the revision of the same locked lot.
    """
    sample = Sample.objects.create(
        lot=lot, reference=reference, collected_at=collected_at, created_by=actor
    )
    lot.revision += 1
    lot.save(update_fields=["revision"])
    record_event(
        actor=actor,
        action="sample.collected",
        obj=sample,
        reason=reason,
        after={"lot": lot.pk, "reference": reference, "collected_at": collected_at.isoformat()},
    )
    return sample


@transaction.atomic
def record_result(*, actor, sample, reason, **values):
    require_role(actor, "analyst")
    lot = Lot.objects.select_for_update().get(pk=sample.lot_id)
    if not settings.DEBUG or lot.qc_assignments.exists():
        raise ValidationError("Record observations through approved native testing requirements.")
    if lot.state != "quarantine":
        raise ValidationError("Only quarantined lots accept results.")
    if values["test_code"] not in effective_rules(lot.rules):
        raise ValidationError("Test is not required by this lot's rule set.")
    result = Result(sample=sample, analyst=actor, **values)
    result.full_clean()
    result.save()
    lot.revision += 1
    lot.save(update_fields=["revision"])
    record_event(
        actor=actor,
        action="result.recorded",
        obj=result,
        reason=reason,
        after={"sample": sample.pk, **{k: str(v) for k, v in values.items()}},
    )
    return result


@sensitive_variables("pin")
def review_result(*, actor, pin, result, expected_revision, reason):
    def apply(locked):
        lot = Lot.objects.select_for_update().get(pk=locked.sample.lot_id)
        if lot.state != "quarantine" or locked.state != "recorded":
            raise ValidationError("This result is not awaiting review.")
        if locked.analyst_id == actor.pk:
            raise ValidationError("You cannot review your own result.")
        if not locked.conforms:
            raise ValidationError("Out-of-specification result: investigation is required.")
        effective_rules(lot.rules)
        locked.state = "reviewed"
        lot.revision += 1
        lot.save(update_fields=["revision"])

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=result,
        expected_revision=expected_revision,
        meaning="reviewed",
        reason=reason,
        permission="reviewer",
        apply=apply,
    )


SELF_DISPOSITION = (
    "You cannot disposition a lot containing your own receipt, supplier certificate, sampling "
    "or test data, an inspection selection you signed, expiry and retest dates you recorded, "
    "or a supplier result you proposed in place of a test."
)


def receipt_author_ids(lot):
    """Everyone who recorded receipt details for the lot, corrected originals included."""
    return set(LotReceipt.objects.filter(lot=lot).values_list("recorded_by_id", flat=True))


def lot_record_author_ids(lot):
    """Everyone who recorded the lot's receipt details, supplier certificates or expiry and
    retest dates, including corrected originals, corrections and withdrawals, and everyone who
    proposed that a supplier's result stands in for a test."""
    from .certificates import certificate_author_ids
    from .dates import dates_author_ids
    from .reliance import acceptance_author_ids

    return (
        receipt_author_ids(lot)
        | certificate_author_ids(lot)
        | acceptance_author_ids(lot)
        | dates_author_ids(lot)
    )


def disposition_authors(lot):
    """Everyone who authored the lot's receipt, supplier certificate, dates, sampling or test
    data; none may sign its disposition.

    Recorders of receipt details, supplier certificates and expiry and retest dates including
    corrected originals and withdrawals, proposers of a supplier's result in place of a test,
    analytical authors (observations including corrected originals, submitters, batch QC,
    investigations), inspection signers, samplers and recorders of every sampling record
    including corrected originals and intermediate corrections, and foundation result
    analysts. Holding several roles never waives this.
    """
    from analytical.gates import lot_author_ids as analytical_author_ids
    from sampling.services import lot_author_ids as sampling_author_ids

    return (
        lot_record_author_ids(lot)
        | analytical_author_ids(lot)
        | sampling_author_ids(lot)
        | set(Result.objects.filter(sample__lot=lot).values_list("analyst_id", flat=True))
    )


def disposition_notices(lot):
    """What a disposition signer should see that does not block the signature: supplier results
    that do not meet the specification, supplier results accepted in place of a laboratory
    test, reported results whose contract laboratory approval has been revoked since,
    requirements replaced during testing with the tests that were superseded, and the expiry and
    retest dates the release freezes, and the lot's results that raised an out-of-trend alert
    no evaluation has concluded."""
    from analytical.gates import lot_notices
    from sampling.services import replacement_notices
    from trending.notices import disposition_notices as trend_notices

    from .certificates import disposition_notices as certificate_notices
    from .dates import disposition_notices as dates_notices
    from .reliance import disposition_notices as reliance_notices

    return [
        *dates_notices(lot),
        *certificate_notices(lot),
        *reliance_notices(lot),
        *lot_notices(lot),
        *replacement_notices(lot),
        *trend_notices(lot),
    ]


def disposition_denial(actor, lot):
    """Read-only preflight shown before any PIN is requested; signing repeats it under lock:
    an author of the lot's records, then a signer without a qualification its rule sets reserve
    the release for."""
    if actor.pk in disposition_authors(lot):
        return SELF_DISPOSITION
    return authority.refusal(actor, lot, authority.RELEASE)


def disposition_authored_by(user_id):
    """A lot filter: the lots whose disposition ``user_id`` may not sign as an author of their
    records, the SQL form of ``disposition_authors`` (keep the two in step:
    tests/test_lot_decision_queue.py compares them)."""
    from django.db.models import Exists, OuterRef

    from analytical.gates import lot_authored_by as analytical_authored_by
    from sampling.services import lot_authored_by as sampling_authored_by

    from .models import (
        LotDates,
        SupplierCertificate,
        SupplierCertificateWithdrawal,
        SupplierResultAcceptance,
    )

    lot = OuterRef("pk")
    return (
        Exists(LotReceipt.objects.filter(lot_id=lot, recorded_by_id=user_id))
        | Exists(SupplierCertificate.objects.filter(lot_id=lot, recorded_by_id=user_id))
        | Exists(
            SupplierCertificateWithdrawal.objects.filter(
                certificate__lot_id=lot, withdrawn_by_id=user_id
            )
        )
        | Exists(SupplierResultAcceptance.objects.filter(lot_id=lot, proposed_by_id=user_id))
        | Exists(LotDates.objects.filter(lot_id=lot, recorded_by_id=user_id))
        | analytical_authored_by(user_id)
        | sampling_authored_by(user_id)
        | Exists(Result.objects.filter(sample__lot_id=lot, analyst_id=user_id))
    )


def lots_to_decide(user, queryset=None):
    """The lots of ``queryset`` (all by default) in the QC flow's "All results reviewed" queue
    (``analytical.gates.nothing_left_to_answer``: every result reviewed or answered by a
    supplier's result the gate counts, nothing in progress, no open investigation) whose disposition
    ``user`` may decide, annotated with ``waiting_since``: when the lot was recorded.

    The person rules both decisions share: the quality role on an active account and not an
    author of any of the lot's records (``disposition_authors``, in SQL as
    ``disposition_authored_by``; holding several roles never waives it). A lot whose rule sets
    reserve its release for a qualification ``user`` lacks still counts: they may reject it
    (``rejection.rejection_denial``), and ``dispose_lot`` keeps refusing them the release.
    Blockers that apply to everyone (an active hold, the lot's dates, the rest of the release
    gate) are not applied: the lot still awaits a decision. The caller's filters and authorship
    narrow the candidates before the queue reads their supplier evidence.
    Without the role the result is empty."""
    from django.db.models import F

    from .dashboard import lots_with_results_reviewed

    queryset = Lot.objects.all() if queryset is None else queryset
    if not (user.pk and user.is_active and user.groups.filter(name="quality").exists()):
        return queryset.none()
    candidates = queryset.exclude(disposition_authored_by(user.pk))
    return lots_with_results_reviewed(candidates).annotate(waiting_since=F("created_at"))


def disposition_blockers(lot):
    """Every message that blocks signing the QC disposition of lot, in the order dispose_lot
    reports them: active stability holds, then, for native evidence or outside DEBUG, the
    sampling and analytical evidence, then the lot's expiry and retest dates. Read-only;
    dispose_lot calls it on the locked row and the lot record shows exactly this list."""
    from analytical.gates import lot_blockers
    from analytical.models import AnalyticalTest
    from sampling.services import current_assignment
    from sampling.services import lot_blockers as sampling_blockers
    from stability.gates import lot_blockers as hold_blockers

    from .dates import lot_blockers as dates_blockers

    problems = hold_blockers(lot)
    native = current_assignment(lot) is not None or AnalyticalTest.objects.filter(lot=lot).exists()
    if native or not settings.DEBUG:
        # Both gates report an insufficient or rejected individual container sample.
        problems += list(dict.fromkeys([*sampling_blockers(lot), *lot_blockers(lot)]))
    return problems + dates_blockers(lot)


@sensitive_variables("pin")
def dispose_lot(*, actor, pin, lot, expected_revision, reason):
    # A signer without a qualification the lot's rule sets reserve its release for is refused
    # before the PIN is checked; ``apply`` checks it again under the locks.
    require_role(actor, "quality")
    if refused := authority.refusal(actor, lot, authority.RELEASE):
        raise ValidationError(refused)

    def apply(locked):
        if locked.state != "quarantine":
            raise ValidationError("This lot has already been dispositioned.")
        from stability.gates import lot_blockers as hold_blockers

        if problems := hold_blockers(locked):
            raise ValidationError(problems)
        required = set(effective_rules(locked.rules))
        from analytical.gates import lot_evidence
        from analytical.models import AnalyticalTest
        from sampling.services import (
            current_assignment,
            current_requirements,
            require_additional_rules,
        )

        assignment = current_assignment(locked)
        native = assignment is not None or AnalyticalTest.objects.filter(lot=locked).exists()
        if native or not settings.DEBUG:
            current_requirements(locked)  # missing or held applicability is a hard stop
            # The lot's own rule set was checked above; so are the ones that apply with it.
            require_additional_rules(locked)
            if not locked.samples.exists():
                raise ValidationError("The lot requires a sampled and tested record.")
            # The holds were found empty above under this lock, so this is the evidence part.
            problems = disposition_blockers(locked)
            if problems:
                raise ValidationError(problems)
            if actor.pk in disposition_authors(locked):
                raise ValidationError(SELF_DISPOSITION)
            if Result.objects.filter(sample__lot=locked).exists():
                raise ValidationError(
                    "Mixed foundation and native evidence requires reconciliation."
                )
            # Under the lot lock, after the signer's: the qualifications the release relies on.
            relied = authority.authorize(actor, locked, authority.RELEASE)
            from .dates import frozen as frozen_dates

            locked.disposition_evidence = {
                "assignment_id": assignment.pk,
                "assignment_hash": assignment.payload_hash,
                "analytical": lot_evidence(locked),
            }
            # A lot with dates releases them with it; evidence of a lot without keeps its shape.
            if (dates := frozen_dates(locked)) is not None:
                locked.disposition_evidence["dates"] = dates
            # So does a lot whose rule sets reserve the release for qualified people.
            if relied:
                locked.disposition_evidence[authority.AUTHORIZATION] = relied
            locked.state = "released"
            return
        from .dates import lot_blockers as dates_blockers

        if problems := dates_blockers(locked):
            raise ValidationError(problems)
        samples = list(locked.samples.all())
        if not samples:
            raise ValidationError("The lot requires a sample and reviewed results.")
        if actor.pk in lot_record_author_ids(locked):
            raise ValidationError(SELF_DISPOSITION)
        for sample in samples:
            results = list(sample.results.all())
            if not required.issubset({r.test_code for r in results}):
                raise ValidationError("Required tests are missing.")
            if any(r.analyst_id == actor.pk for r in results):
                raise ValidationError(SELF_DISPOSITION)
            if any(r.state != "reviewed" or not r.conforms for r in results):
                raise ValidationError("All results must conform and have independent review.")
        # The development-only path freezes no evidence (reporting reads any as native), but a
        # rule set's reservation of the release holds there too.
        authority.authorize(actor, locked, authority.RELEASE)
        locked.state = "released"

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=lot,
        expected_revision=expected_revision,
        meaning="approved",
        reason=reason,
        permission="quality",
        apply=apply,
    )
