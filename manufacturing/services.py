"""References to the manufacturer's records, independent of a lot's signed QC evidence.

A writer locks their account, the batch, then the material lot on a new material link. A stale
form cannot add a shipment or change a link against a different set of materials. Each change
adds a dated, attributed record. The batch and lot rows themselves never change.
"""

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Max

from core.audit import record_event, snapshot
from core.services import require_role
from quality.models import Lot, LotState

from .models import Batch, Link

STALE = "The batch links changed. Reload the batch and check the current links before continuing."


def current():
    return Link.objects.filter(replaced_by__isnull=True, withdrawn=False)


def _writer(actor):
    require_role(actor, "quality")
    actor = get_user_model().objects.select_for_update().get(pk=actor.pk)
    require_role(actor, "quality")
    return actor


def _locked(batch, expected_revision):
    locked = Batch.objects.select_for_update().get(pk=batch.pk)
    if expected_revision != locked.links.aggregate(latest=Max("revision"))["latest"]:
        raise ValidationError(STALE)
    return locked


def _field(model, name, value):
    field = model._meta.get_field(name)
    text = value.strip() if isinstance(value, str) else ""
    if not text or not text.isprintable() or len(text) > field.max_length:
        raise ValidationError(
            {
                name: f"Enter {field.verbose_name.lower()} on one line, at most "
                f"{field.max_length} characters."
            }
        )
    return text


def _save(
    *,
    actor,
    batch,
    revision,
    lot,
    shipment,
    document,
    version,
    reason,
    replaces=None,
    withdrawn=False,
):
    reason = reason.strip() if isinstance(reason, str) else ""
    if not reason or "\x00" in reason:
        raise ValidationError({"reason": "Give a reason for the change."})
    document = _field(Link, "document", document)
    version = _field(Link, "version", version)
    if replaces is None:
        action = "manufacturing.link_recorded"
        if current().filter(batch=batch, lot=lot, shipment=shipment).exists():
            raise ValidationError("This batch already has the link. Check its source document.")
    elif withdrawn:
        action = "manufacturing.link_withdrawn"
    else:
        action = "manufacturing.link_corrected"
        if (replaces.document, replaces.version) == (document, version):
            raise ValidationError("The source document and version have not changed.")
    link = Link.objects.create(
        batch=batch,
        revision=revision,
        lot=lot,
        shipment=shipment,
        document=document,
        version=version,
        replaces=replaces,
        withdrawn=withdrawn,
        reason=reason,
        recorded_by=actor,
    )
    record_event(
        actor=actor,
        obj=link,
        action=action,
        reason=reason,
        before=snapshot(replaces) if replaces else None,
        after=snapshot(link),
    )
    return link


def _material(lot):
    if not isinstance(lot, Lot) or not lot.pk:
        raise ValidationError({"lot": "Choose a material lot."})
    found = Lot.objects.select_for_update().filter(pk=lot.pk).first()
    if found is None or found.state == LotState.CANCELLED:
        raise ValidationError({"lot": "Choose an existing lot that has not been cancelled."})
    return found


@transaction.atomic
def record_batch(*, actor, system, number, lot, document, version, reason):
    """Register a manufacturing batch with its first material. Never silently reuse a batch."""
    actor = _writer(actor)
    batch, created = Batch.objects.get_or_create(
        system=_field(Batch, "system", system),
        number=_field(Batch, "number", number),
        defaults={"recorded_by": actor},
    )
    if not created:
        raise ValidationError(
            "This source system already has that batch. Open the batch to add a link."
        )
    record_event(
        actor=actor,
        obj=batch,
        action="manufacturing.batch_recorded",
        after=snapshot(batch),
        reason="Registered a batch from the manufacturing record.",
    )
    _save(
        actor=actor,
        batch=batch,
        revision=1,
        lot=_material(lot),
        shipment="",
        document=document,
        version=version,
        reason=reason,
    )
    return batch


@transaction.atomic
def record_link(
    *, actor, batch, expected_revision, document, version, reason, lot=None, shipment=""
):
    actor = _writer(actor)
    locked = _locked(batch, expected_revision)
    if lot is None:
        shipment = _field(Link, "shipment", shipment)
    else:
        if shipment:
            raise ValidationError("Record each material or shipment on its own.")
        lot = _material(lot)
    return _save(
        actor=actor,
        batch=locked,
        revision=expected_revision + 1,
        lot=lot,
        shipment=shipment,
        document=document,
        version=version,
        reason=reason,
    )


@transaction.atomic
def revise_link(*, actor, link, expected_revision, reason, document="", version="", withdraw=False):
    """For a wrong lot, batch or shipment withdraw the link and record the right one."""
    actor = _writer(actor)
    batch = _locked(link.batch, expected_revision)
    previous = current().filter(batch=batch, pk=link.pk).first()
    if previous is None:
        raise ValidationError(STALE)
    if withdraw:
        document, version = previous.document, previous.version
    return _save(
        actor=actor,
        batch=batch,
        revision=expected_revision + 1,
        lot=previous.lot,
        shipment=previous.shipment,
        document=document,
        version=version,
        reason=reason,
        replaces=previous,
        withdrawn=withdraw,
    )
