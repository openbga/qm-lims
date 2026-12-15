"""Signed, site-wide laboratory details and the provenance printed with a lot."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.views.decorators.debug import sensitive_variables

from core.audit import record_event, snapshot
from core.models import ElectronicSignature
from core.services import require_role, sign_transition
from quality.models import ReceiptSource
from quality.services import current_receipt
from stability.models import ProductionFacts

from .models import IssuingLaboratory

MISSING = (
    "A second quality person must approve the issuing laboratory details before issue or amendment."
)
MEANING = "issuing_laboratory_approved"


def _serialize_changes():
    # Also covers concurrent first drafts, when there is no record to lock yet.
    with connection.cursor() as cursor:
        cursor.execute("LOCK TABLE reporting_issuinglaboratory IN SHARE ROW EXCLUSIVE MODE")


def lock_current():
    # Concurrent certificates may share the same version. Approval waits until issue commits.
    with connection.cursor() as cursor:
        cursor.execute("LOCK TABLE reporting_issuinglaboratory IN SHARE MODE")


def latest_version():
    return IssuingLaboratory.objects.values_list("version", flat=True).first() or 0


@transaction.atomic
def draft(*, actor, expected_version, name, address, telephone, reason):
    from .services import lock_account

    lock_account(actor)
    require_role(actor, "quality")
    _serialize_changes()
    if latest_version() != expected_version:
        raise ValidationError("The laboratory details changed. Review the latest version.")
    if not reason.strip():
        raise ValidationError("Give a reason for the new version.")
    item = IssuingLaboratory(
        version=expected_version + 1,
        author=actor,
        name=name.strip(),
        address=address.strip(),
        telephone=telephone.strip(),
    )
    item.full_clean()
    item.save()
    record_event(
        actor=actor,
        action="issuer.drafted",
        obj=item,
        before={},
        after=snapshot(item),
        reason=reason.strip(),
    )
    return item


def refusal(item, actor):
    if item.approved_at or item.version != latest_version():
        return "Only the latest unsigned version can be approved."
    if item.author_id == actor.pk:
        return "You cannot approve laboratory details you recorded."
    return ""


@sensitive_variables("pin")
def approve(*, actor, pin, item, revision, reason):
    def apply(locked):
        if problem := refusal(locked, actor):
            if locked.author_id == actor.pk:
                raise PermissionDenied(problem)
            raise ValidationError(problem)
        locked.approved_at = locked._signing_timestamp
        locked.approved_by = actor

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=item,
        expected_revision=revision,
        meaning=MEANING,
        reason=reason,
        permission="quality",
        prepare=_serialize_changes,
        apply=apply,
    )


def current():
    item = IssuingLaboratory.objects.filter(approved_at__isnull=False).first()
    if item is None:
        return None
    signed = ElectronicSignature.objects.filter(
        object_type=item._meta.label_lower,
        object_id=str(item.pk),
        revision=item.revision,
        meaning=MEANING,
        signer_id=item.approved_by_id,
        signed_at=item.approved_at,
    ).first()
    if not signed or signed.content != snapshot(item):
        return None
    return {
        "version": item.version,
        "name": item.name,
        "address": item.address,
        "telephone": item.telephone,
    }


def provenance(lot, laboratory):
    receipt = current_receipt(lot)
    facts = ProductionFacts.objects.filter(lot=lot, correction__isnull=True).first()
    values = {}
    if facts and facts.manufactured_on:
        values["manufactured_on"] = facts.manufactured_on.isoformat()
    if receipt and receipt.source == ReceiptSource.SUPPLIER:
        if receipt.manufacturer:
            values["manufacturer"] = receipt.manufacturer
            if receipt.manufacturer_location:
                values["manufacturer_location"] = receipt.manufacturer_location
            if receipt.manufacturer_lot:
                values["manufacturer_batch"] = receipt.manufacturer_lot
        if receipt.supplier.name.casefold() != receipt.manufacturer.casefold():
            values["supplier"] = receipt.supplier.name
    elif receipt and receipt.source == ReceiptSource.ON_SITE and laboratory:
        values.update(manufacturer=laboratory["name"], manufacturer_location=laboratory["address"])
    return values


def provenance_authors(lot, values):
    authors = set(lot.receipts.values_list("recorded_by_id", flat=True))
    if values.get("manufactured_on"):
        authors.update(
            ProductionFacts.objects.filter(lot=lot).values_list("recorded_by_id", flat=True)
        )
    return authors


@sensitive_variables("pin")
def seed_synthetic(author, approver, pin):
    """For a fresh demonstration or acceptance laboratory only."""
    reason = "Synthetic laboratory details"
    item = draft(
        actor=author,
        expected_version=0,
        name="Synthetic Quality Laboratory",
        address="10 Example Street, Synthetic City",
        telephone="+1 202 555 0100",
        reason=reason,
    )
    return approve(actor=approver, pin=pin, item=item, revision=item.revision, reason=reason)
