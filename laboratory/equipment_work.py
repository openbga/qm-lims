"""Equipment identity, maintenance and repair. All writes serialize on the instrument."""

from datetime import UTC

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from core.audit import record_event, snapshot
from core.services import require_role
from core.uploads import refuse_over_ceiling

from .models import Equipment, EquipmentWork, ServiceReport
from .services import RECORDERS, _bump, lock_account

STALE = "The equipment record changed. Reload the page and review the latest entry."
KEEP_CHECK = "A correction must keep the required check or calibration."


def _locked(equipment, expected_revision):
    current = Equipment.objects.select_for_update().get(pk=equipment.pk)
    if current.revision != expected_revision:
        raise ValidationError(STALE)
    return current


@transaction.atomic
def change_identity(
    *, actor, equipment, expected_revision, manufacturer, model, serial_number, reason
):
    lock_account(actor)
    require_role(actor, "quality")
    if not reason.strip():
        raise ValidationError("Give the reason for changing the equipment identity.")
    item = _locked(equipment, expected_revision)
    before = snapshot(item)
    item.manufacturer = manufacturer.strip()
    item.model = model.strip()
    item.serial_number = serial_number.strip()
    if before == snapshot(item):
        raise ValidationError("Change at least one of the three identity fields.")
    item.revision += 1
    item.full_clean()
    # The database requires the matching event before accepting the new revision.
    record_event(
        actor=actor,
        action="equipment.identity_changed",
        obj=item,
        before=before,
        after=snapshot(item),
        reason=reason.strip(),
    )
    item.save()
    return item


@transaction.atomic
def record_work(
    *,
    actor,
    equipment,
    expected_revision,
    kind,
    performed_at,
    description,
    requires_check,
    performed_by=None,
    provider="",
    report=None,
    corrects=None,
    correction_reason="",
):
    """A correction is a complete, linked entry. No work changes the service state."""
    lock_account(actor)
    require_role(actor, *RECORDERS)
    if performed_at is None or timezone.is_naive(performed_at):
        raise ValidationError("Give the date and time of the work in the laboratory time zone.")
    if performed_at > timezone.now():
        raise ValidationError("The work cannot be in the future.")
    if not description.strip():
        raise ValidationError("Describe the work done.")
    if bool(performed_by) == bool(provider.strip()):
        raise ValidationError("Choose the staff member or name the outside service. Give only one.")
    if not isinstance(requires_check, bool):
        raise ValidationError("Say whether the equipment needs a check or calibration.")
    item = _locked(equipment, expected_revision)
    prior = None
    if corrects:
        prior = EquipmentWork.objects.filter(
            pk=corrects.pk, equipment=item, correction__isnull=True
        ).first()
        if prior is None:
            raise ValidationError(STALE)
        if not correction_reason.strip():
            raise ValidationError("Give the reason for the correction.")
        if prior.requires_check and not requires_check:
            raise ValidationError(KEEP_CHECK)
    elif correction_reason.strip():
        raise ValidationError("A correction needs the earlier entry.")
    if (
        performed_by
        and not (prior and prior.performed_by_id == performed_by.pk)
        and not get_user_model().objects.filter(pk=performed_by.pk, is_active=True).exists()
    ):
        raise ValidationError("Choose an active staff member.")
    stored = prior.report_id if prior else None
    if report is not None:
        from .reagent_files import read_upload

        filename, content, digest = read_upload(report)
        refuse_over_ceiling(len(content))
        stored = ServiceReport.objects.create(
            filename=filename,
            content=content,
            content_type=(getattr(report, "content_type", "") or "")[:100],
            sha256=digest,
            size=len(content),
            uploaded_by=actor,
        ).pk
    entry = EquipmentWork(
        equipment=item,
        kind=kind,
        performed_at=performed_at.astimezone(UTC),
        description=description.strip(),
        performed_by=performed_by,
        provider=provider.strip(),
        requires_check=requires_check,
        report_id=stored,
        corrects=prior,
        correction_reason=correction_reason.strip(),
        recorded_by=actor,
    )
    entry.full_clean()
    entry.save()
    _bump(item)
    after = snapshot(entry)
    if report is not None:
        after.update(filename=filename, sha256=digest, size=len(content))
    record_event(
        actor=actor,
        action="equipment.work_corrected" if prior else "equipment.work_recorded",
        obj=item,
        before=snapshot(prior) if prior else {},
        after=after,
        reason=entry.correction_reason or entry.description,
    )
    return entry
