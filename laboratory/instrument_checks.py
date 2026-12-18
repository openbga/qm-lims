"""Approved instrument checks between calibrations.

Serialize changes with result entry on the equipment row. Only approval needs
a signature. Checks, corrections and the original device responses are
attributed separately and a failed reading always stops use immediately.
"""

from decimal import Decimal, InvalidOperation, localcontext

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.validators import DecimalValidator
from django.db import transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from catalog.units import INPUT_UNITS
from core import device_formats
from core.audit import record_event, snapshot
from core.services import require_role, sign_transition

from . import services
from .check_status import current_plans
from .models import CheckReading, Equipment, InstrumentCheck, InstrumentCheckPlan

MAX_POINTS = 20
MAX_INTERVAL = 32767
DIGITS = device_formats.MAX_DIGITS
PLACES = device_formats.MAX_DECIMALS
STALE = "The instrument check version changed. Reload the equipment record."
OWN_PLAN = "You cannot approve an instrument check you drafted."
STALE_ENTRY = "A check or correction was recorded meanwhile. Reload the equipment record."
BAD_CAPTURE = "This device reading cannot be used here. Read again or type the value."


def _number(value):
    """Use the device precision for both typed and connected values."""
    if not isinstance(value, (str, Decimal, int)) or isinstance(value, bool):
        raise ValidationError("Enter an exact decimal number.")
    try:
        number = Decimal(value)
    except InvalidOperation as exc:
        raise ValidationError("Enter an exact decimal number.") from exc
    DecimalValidator(DIGITS, PLACES)(number)
    return number


def _reference(text):
    if not isinstance(text, str) or not text.strip() or len(text.strip()) > 200:
        raise ValidationError("Enter the reference, up to 200 characters.")
    return text.strip()


def _point(point):
    expected = _number(point.get("expected"))
    tolerance = _number(point.get("tolerance"))
    if tolerance < 0:
        raise ValidationError("Tolerance cannot be negative.")
    if point.get("unit") not in dict(INPUT_UNITS):
        raise ValidationError("Select the unit for this point.")
    return {
        "reference": _reference(point.get("reference")),
        "expected": format(expected, "f"),
        "tolerance": format(tolerance, "f"),
        "unit": point["unit"],
    }


def _passes(point, number):
    with localcontext() as ctx:
        ctx.prec = DIGITS + 1  # even subtracting opposite extremes is exact
        return abs(number - Decimal(point["expected"])) <= Decimal(point["tolerance"])


def _lock(actor, role, equipment_id):
    services.lock_account(actor)
    require_role(actor, role)
    return Equipment.objects.select_for_update().get(pk=equipment_id)


@transaction.atomic
def draft_plan(*, actor, equipment, expected_version, interval_days, blocks_use, points, reason):
    item = _lock(actor, "quality", equipment.pk)
    latest = item.check_plans.first()
    if expected_version != (latest.version if latest else 0):
        raise ValidationError(STALE)
    if not reason.strip():
        raise ValidationError("State why this check is needed.")
    if not 1 <= len(points) <= MAX_POINTS:
        raise ValidationError(f"List between 1 and {MAX_POINTS} check points.")
    if type(interval_days) is not int or not 1 <= interval_days <= MAX_INTERVAL:
        raise ValidationError(f"Enter an interval of 1 to {MAX_INTERVAL} whole days.")
    if not isinstance(blocks_use, bool):
        raise ValidationError("Say whether a missing check blocks use.")
    plan = InstrumentCheckPlan(
        equipment=item,
        version=expected_version + 1,
        interval_days=interval_days,
        blocks_use=blocks_use,
        points=[_point(point) for point in points],
        created_by=actor,
    )
    plan.full_clean()
    plan.save()
    record_event(
        actor=actor,
        action="instrument_check.drafted",
        obj=plan,
        after=snapshot(plan),
        reason=reason,
    )
    return plan


def approval_refusal(plan, actor):
    if plan.created_by_id == actor.pk:
        return OWN_PLAN
    if plan.approved_at or plan.equipment.check_plans.filter(version__gt=plan.version).exists():
        return STALE
    return ""


@sensitive_variables()
def approve_plan(*, actor, pin, plan, expected_revision, reason):
    def prepare():
        Equipment.objects.select_for_update().get(pk=plan.equipment_id)

    def apply(locked):
        if locked.equipment_id != plan.equipment_id:
            raise ValidationError(STALE)
        refusal = approval_refusal(locked, actor)
        if refusal == OWN_PLAN:
            raise PermissionDenied(refusal)
        if refusal:
            raise ValidationError(refusal)
        locked.approved_at = locked._signing_timestamp

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=plan,
        expected_revision=expected_revision,
        permission="quality",
        meaning="approved",
        reason=reason,
        prepare=prepare,
        apply=apply,
    )


def _stop(item, actor, failure):
    if item.state == Equipment.State.IN_SERVICE:
        services._set_state(
            item,
            actor,
            Equipment.State.OUT_OF_SERVICE,
            "equipment.out_of_service",
            f"{failure} failed. Assess prior results before returning to service.",
        )


def _current(item, plan_id):
    plan = current_plans().filter(equipment=item).first()
    if not plan or plan.pk != plan_id:
        raise ValidationError(STALE)
    return plan


@transaction.atomic
def take_reading(*, actor, plan, position, connection_id, response):
    """Pass the browser response through the same parser and checks as a test."""
    from analytical.readings import _response, read_device

    item = _lock(actor, "analyst", plan.equipment_id)
    plan = _current(item, plan.pk)
    if not 1 <= position <= len(plan.points):
        raise ValidationError("Choose a point on this check.")
    point = plan.points[position - 1]
    connection = item.connection
    if not connection or connection.pk != connection_id:
        raise ValidationError("This instrument's data connection changed. Reload the page.")
    evidence = connection.evidence()
    text = _response(response)
    device = read_device(evidence, text, point["unit"])
    reading = CheckReading(
        plan=plan,
        position=position,
        read_by=actor,
        connection=evidence,
        request=connection.format.request(),
        response=text,
        value_text=device.text,
        unit=device.unit,
        serial_number=device.serial_number,
        passed=_passes(point, device.value),
    )
    reading.full_clean()
    reading.save()
    record_event(
        actor=actor,
        action="instrument_check.read",
        obj=reading,
        after=snapshot(reading),
        reason=f"Point {position} read from {item.asset_id}",
    )
    if not reading.passed:
        _stop(item, actor, f"Device reading {reading.pk}")
    return reading


def _claim(*, actor, item, plan, position, row, now):
    """Check who took the reading, where, when and what it said, before linking it once."""
    from analytical.readings import read_device

    capture = (
        CheckReading.objects.select_for_update()
        .filter(pk=row["capture"], plan=plan, position=position, read_by=actor, entry__isnull=True)
        .first()
    )
    connection = item.connection
    if (
        not capture
        or not connection
        or capture.connection != connection.evidence()
        or timezone.localdate(capture.read_at) != timezone.localdate(now)
        or capture.value_text != row["value"]
    ):
        raise ValidationError(BAD_CAPTURE)
    device = read_device(capture.connection, capture.response, plan.points[position - 1]["unit"])
    if device.text != capture.value_text:
        raise ValidationError(BAD_CAPTURE)
    return capture


@transaction.atomic
def record_check(*, actor, plan, readings, expected_latest, corrects=None, reason=""):
    item = _lock(actor, "analyst", plan.equipment_id)
    now = timezone.now()
    if corrects:
        prior = (
            InstrumentCheck.objects.select_for_update(of=("self",))
            .select_related("plan")
            .get(pk=corrects.pk)
        )
        if prior.plan_id != plan.pk or prior.plan.equipment_id != item.pk:
            raise ValidationError(STALE)
        if expected_latest != prior.pk or hasattr(prior, "correction"):
            raise ValidationError(STALE_ENTRY)
        if not reason.strip():
            raise ValidationError("Give a reason for this correction.")
        plan = prior.plan
    else:
        plan = _current(item, plan.pk)
        if expected_latest != plan.last_entry:
            raise ValidationError(STALE_ENTRY)

    if len(readings) != len(plan.points):
        raise ValidationError("Record one reading and reference for every point.")
    evidence, captures = [], []
    for i, (point, row) in enumerate(zip(plan.points, readings, strict=True), 1):
        value = _number(row.get("value"))
        reading = {
            "reference": _reference(row.get("reference")),
            "value": format(value, "f"),
            "passed": _passes(point, value),
        }
        if row.get("capture") is not None:
            if corrects:
                raise ValidationError("Record new measurements as a new check.")
            capture = _claim(actor=actor, item=item, plan=plan, position=i, row=row, now=now)
            captures.append(capture)
            reading.update(capture=capture.pk, value=capture.value_text)
        evidence.append(reading)

    passed = all(r["passed"] for r in evidence)
    checked_at = prior.checked_at if corrects else now
    if captures:
        # A retained device response cannot become a new pass after a later
        # check or a service change. Keep a failure even when the failed
        # reading itself took the instrument out of service.
        checked_at = min(c.read_at for c in captures)
        if passed and (
            (item.status_changed_at and item.status_changed_at > checked_at)
            or plan.checks.filter(recorded_at__gt=checked_at).exists()
        ):
            raise ValidationError(BAD_CAPTURE)

    entry = InstrumentCheck(
        plan=plan,
        readings=evidence,
        passed=passed,
        checked_at=checked_at,
        recorded_by=actor,
        recorded_at=now,
        corrects=corrects,
        reason=reason.strip(),
    )
    entry.full_clean()
    entry.save()
    for capture in captures:
        capture.entry = entry
        capture.save(update_fields=["entry"])
    record_event(
        actor=actor,
        action="instrument_check.corrected" if corrects else "instrument_check.recorded",
        obj=entry,
        after=snapshot(entry),
        reason=entry.reason or f"Instrument check for {item.asset_id}",
    )
    if not entry.passed:
        _stop(item, actor, str(entry))
    return entry
