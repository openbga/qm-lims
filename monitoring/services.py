"""Monitoring points, their limits, samples and readings, and excursion investigations: every
change, with its locks.

Quality creates a point and drafts its limits (a classification, a basis and one line per
parameter with its alert level and action limit); another quality person approves the version
with a signature, and from that moment samples taken are judged by it. An analyst logs a sample
taken at a point, which freezes the version in force when it was taken, and records its
readings once they are available; each reading is judged once, when recorded, and a reading
beyond a level or limit is an excursion. A correction adds a reading that replaces the earlier
one until the sample is reviewed or the reading is under investigation. A reviewer who did none
of the sample's work signs its review. Quality opens an investigation of excursions, records
what it found and did, and a quality person who recorded none of that and none of the samples'
data concludes it with a signature.

Locks, in order: the actor's account (``lock_account``, or the signer's in ``sign_transition``),
the point, then the limits version; for samples, the samples of the readings concerned (in id
order), then the investigation. Logging a sample and approving limits both hold the point, so
the version frozen on a sample is the one in force when it was taken. Which points to sample,
the levels and limits, and what follows an excursion are the laboratory's decisions: nothing
here holds a lot.
"""

from datetime import timedelta
from decimal import Decimal

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.db.models import Q
from django.db.models.functions import Now
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from catalog.units import plain
from core.audit import record_event, snapshot
from core.models import AuditEvent
from core.services import require_role, sign_transition
from laboratory.services import lock_account

from .levels import level_of
from .models import (
    EVERY_DAY,
    TREND_RULES,
    TREND_SETTINGS,
    Covered,
    CoveredTrend,
    Direction,
    Investigation,
    Isolate,
    Level,
    LimitLine,
    Limits,
    Missed,
    Occupancy,
    Point,
    Reading,
    Route,
    Sample,
    Schedule,
    Stop,
)

QUALITY = "quality"
ANALYST = "analyst"
REVIEWER = "reviewer"
READ_ROLES = ("analyst", "reviewer", "quality", "admin", "auditor")
MAX_EXCURSIONS = 50
MAX_MISSED = 100  # missed periods explained by one reason
MAX_STOPS = 100  # points on one route
EVERY_AT_MOST = {"day": 366, "week": 52, "month": 24}
SCHEDULE_FIELDS = ("occupancy", "every", "unit", "weekdays", "starts_on", "basis")
ROUTE_FIELDS = ("code", "name", "description")
CLOCK_SKEW = timedelta(minutes=5)
POINT_FIELDS = ("code", "name", "area", "kind", "description")
LIMIT_FIELDS = ("classification", "rationale")
TREND_FIELDS = (
    "trend_rules",
    "row_count",
    "frequent_count",
    "frequent_days",
    "action_count",
    "action_days",
    "drift_count",
)
LINE_FIELDS = (
    "code",
    "name",
    "unit",
    "result_type",
    "direction",
    "alert",
    "action",
    "occupancy",
)
FINDING_FIELDS = (
    "laboratory_check",
    "identification",
    "cause",
    "effect",
    "actions",
    "quality_reference",
    "impact_assessment",
)
DRAFT_ACTIONS = (
    "monitoring_limits.drafted",
    "monitoring_limits.changed",
    "monitoring_limits.line_added",
    "monitoring_limits.line_removed",
    "monitoring_limits.trend_rules_set",
)
FINDINGS_ACTION = "excursion_investigation.findings_recorded"
OUTCOME = Investigation.Outcome

INDEPENDENT_APPROVAL = "You drafted or changed this version; another quality person approves it."
INDEPENDENT_REVIEW = (
    "You took, logged or recorded readings of this sample; another reviewer reviews it."
)
INDEPENDENT_CONCLUSION = (
    "You recorded findings of this investigation, or data of a sample it covers; another quality "
    "person concludes it."
)


def _require_reason(reason):
    if not (reason or "").strip():
        raise ValidationError("A reason is required.")


def _strip(value):
    return value.strip() if isinstance(value, str) else value


def _check_revision(locked, expected_revision):
    """Every change names the revision its page showed."""
    if expected_revision is None or locked.revision != expected_revision:
        raise ValidationError("Record changed. Reload before saving.")


def _actors(obj, actions):
    return set(
        AuditEvent.objects.filter(
            object_type=obj._meta.label_lower, object_id=str(obj.pk), action__in=actions
        ).values_list("actor_id", flat=True)
    )


def _lock_point(point):
    """The point row, locked against other writers of its versions and samples. It is updated
    only when retired, so the lock serializes logging samples, approving limits and retiring."""
    return Point.objects.select_for_update(no_key=True).get(pk=point.pk)


def _whole(value):
    return value == value.to_integral_value()


# Points ---------------------------------------------------------------------------------------


@transaction.atomic
def create_point(*, actor, reason, **values):
    require_role(actor, QUALITY)
    _require_reason(reason)
    lock_account(actor)
    data = {name: _strip(values.get(name, "")) or "" for name in POINT_FIELDS}
    if Point.objects.filter(code__iexact=data["code"]).exists():
        raise ValidationError({"code": "A point has this code."})
    point = Point(created_by=actor, **data)
    point.full_clean()
    point.save()
    record_event(
        actor=actor,
        action="monitoring_point.created",
        obj=point,
        after=snapshot(point),
        reason=reason,
    )
    return point


@transaction.atomic
def retire_point(*, actor, point, expected_revision, reason):
    """Retire a point: no new sample is logged there. Samples already logged keep their
    readings and review, and its excursions are still investigated."""
    require_role(actor, QUALITY)
    _require_reason(reason)
    lock_account(actor)
    locked = Point.objects.select_for_update().get(pk=point.pk)
    if locked.retired_at:
        raise ValidationError(f"{locked.code} is already retired.")
    _check_revision(locked, expected_revision)
    locked.retired_at = timezone.now()
    locked.retired_by = actor
    locked.retire_reason = reason.strip()
    locked.revision += 1
    locked.full_clean()
    locked.save()
    record_event(
        actor=actor,
        action="monitoring_point.retired",
        obj=locked,
        before={"retired_at": None, "retire_reason": ""},
        after={"retired_at": locked.retired_at.isoformat(), "retire_reason": locked.retire_reason},
        reason=reason,
    )
    for schedule in locked.schedules.select_for_update().filter(ended_at__isnull=True):
        _end(schedule, actor, f"The point was retired: {locked.retire_reason}")
    return locked


# Limits ---------------------------------------------------------------------------------------


def in_force(point, moment):
    """The approved version of ``point``'s limits in force at ``moment``, or None: approved at
    or before it and not superseded by then."""
    return (
        Limits.objects.filter(point=point, state=Limits.State.APPROVED, approved_at__lte=moment)
        .filter(Q(superseded_at__isnull=True) | Q(superseded_at__gt=moment))
        .order_by("-version")
        .first()
    )


def current_limits(point):
    return in_force(point, timezone.now())


def line_copy(line, limits):
    return LimitLine(limits=limits, **{name: getattr(line, name) for name in LINE_FIELDS})


@transaction.atomic
def draft_limits(*, actor, point, reason, classification="", rationale=""):
    """Draft the next version of ``point``'s limits, starting from the lines of the version in
    force (or the latest approved one). One draft at a time."""
    require_role(actor, QUALITY)
    _require_reason(reason)
    lock_account(actor)
    point = _lock_point(point)
    if point.retired_at:
        raise ValidationError(f"{point.code} is retired: it takes no new limits.")
    if Limits.objects.filter(point=point, state=Limits.State.DRAFT).exists():
        raise ValidationError(f"{point.code} has a draft version: change that draft instead.")
    last = Limits.objects.filter(point=point).order_by("-version").first()
    source = current_limits(point) or (
        Limits.objects.filter(point=point, state=Limits.State.APPROVED).order_by("-version").first()
    )
    limits = Limits(
        point=point,
        version=(last.version + 1 if last else 1),
        classification=_strip(classification) or "",
        rationale=_strip(rationale) or "",
        drafted_by=actor,
        # The draft keeps the trend rules of the version its lines come from.
        **({name: getattr(source, name) for name in TREND_FIELDS} if source else {}),
    )
    limits.full_clean()
    limits.save()
    copied = [line_copy(line, limits) for line in source.lines.all()] if source else []
    LimitLine.objects.bulk_create(copied)
    record_event(
        actor=actor,
        action="monitoring_limits.drafted",
        obj=limits,
        after={
            **snapshot(limits),
            "lines_from": source.version if source else None,
            "lines": [line_content(line) for line in copied],
        },
        reason=reason,
    )
    return limits


def _locked_draft(limits, expected_revision):
    locked = Limits.objects.select_for_update().select_related("point").get(pk=limits.pk)
    if locked.state != Limits.State.DRAFT:
        raise ValidationError(f"{locked.identifier} is approved: draft a new version instead.")
    _check_revision(locked, expected_revision)
    return locked


@transaction.atomic
def change_limits(*, actor, limits, expected_revision, reason, classification="", rationale=""):
    """Change a draft's classification and basis. Whoever changes a draft cannot approve it."""
    require_role(actor, QUALITY)
    _require_reason(reason)
    lock_account(actor)
    _lock_point(limits.point)
    locked = _locked_draft(limits, expected_revision)
    data = {"classification": _strip(classification) or "", "rationale": _strip(rationale) or ""}
    if all(getattr(locked, name) == value for name, value in data.items()):
        raise ValidationError("Nothing was changed.")
    before = snapshot(locked)
    for name, value in data.items():
        setattr(locked, name, value)
    locked.revision += 1
    locked.full_clean()
    locked.save()
    record_event(
        actor=actor,
        action="monitoring_limits.changed",
        obj=locked,
        before=before,
        after=snapshot(locked),
        reason=reason,
    )
    return locked


def trend_problems(rules, settings):
    """Why ``rules`` (codes) with ``settings`` ({field: value}) cannot be the trend rules of a
    version, as {field: message}; empty when they can."""
    problems = {}
    rules = list(rules or ())
    if unknown := sorted(set(rules) - set(TREND_RULES)):
        problems["trend_rules"] = f"Unknown rules: {', '.join(unknown)}."
        return problems
    for rule, fields in TREND_SETTINGS.items():
        if rule.value not in rules:
            continue
        for name, low, high in fields:
            value = settings.get(name)
            if value is None or not low <= value <= high:
                problems[name] = f"Enter a whole number from {low} to {high}."
    return problems


@transaction.atomic
def set_trend_rules(*, actor, limits, expected_revision, reason, trend_rules, **settings):
    """Set the trend rules of a draft and their settings; a rule not chosen keeps none.
    Whoever sets them cannot approve the draft."""
    require_role(actor, QUALITY)
    _require_reason(reason)
    lock_account(actor)
    _lock_point(limits.point)
    locked = _locked_draft(limits, expected_revision)
    unknown = set(settings) - set(TREND_FIELDS)
    if unknown:
        raise ValidationError(f"Unknown fields: {', '.join(sorted(unknown))}.")
    if unknown_rules := sorted(set(trend_rules or ()) - set(TREND_RULES)):
        raise ValidationError({"trend_rules": f"Unknown rules: {', '.join(unknown_rules)}."})
    rules = [rule for rule in TREND_RULES if rule in set(trend_rules or ())]
    if problems := trend_problems(rules, settings):
        raise ValidationError(problems)
    chosen = {name for rule in rules for name, _, _ in TREND_SETTINGS[rule]}
    data = {"trend_rules": rules}
    for name in TREND_FIELDS[1:]:
        data[name] = settings.get(name) if name in chosen else None
    if all(getattr(locked, name) == value for name, value in data.items()):
        raise ValidationError("Nothing was changed.")
    before = snapshot(locked)
    for name, value in data.items():
        setattr(locked, name, value)
    locked.revision += 1
    locked.full_clean()
    locked.save()
    record_event(
        actor=actor,
        action="monitoring_limits.trend_rules_set",
        obj=locked,
        before=before,
        after=snapshot(locked),
        reason=reason,
    )
    return locked


def line_problems(line, siblings=()):
    """Why ``line`` cannot stand in its version beside ``siblings`` (the version's other lines),
    as {field: message}."""
    problems = {}
    if line.result_type == LimitLine.ResultType.COUNT:
        for name in ("alert", "action"):
            value = getattr(line, name)
            if value is not None and (value < 0 or not _whole(value)):
                problems[name] = "A count's level or limit is a whole number, 0 or more."
    if line.alert is not None and line.action is not None:
        if line.direction == Direction.MAX and line.alert >= line.action:
            problems["alert"] = "The alert level is below the action limit."
        if line.direction == Direction.MIN and line.alert <= line.action:
            problems["alert"] = "The alert level is above the action limit."
    for other in siblings:
        if other.code != line.code:
            continue
        if other.occupancy == line.occupancy:
            problems["occupancy"] = "The version has this parameter for these samples."
        elif "any" in (other.occupancy, line.occupancy):
            problems["occupancy"] = (
                "A parameter applies either to samples taken at any time, or separately at rest "
                "and in operation."
            )
        for name in ("unit", "result_type", "direction"):
            if getattr(other, name) != getattr(line, name):
                problems[name] = (
                    f"Parameter {line.code} has the {LimitLine._meta.get_field(name).verbose_name} "
                    f"{getattr(other, f'get_{name}_display')()} in this version."
                )
    return problems


@transaction.atomic
def add_line(*, actor, limits, expected_revision, reason, **values):
    require_role(actor, QUALITY)
    _require_reason(reason)
    lock_account(actor)
    _lock_point(limits.point)
    locked = _locked_draft(limits, expected_revision)
    unknown = set(values) - set(LINE_FIELDS)
    if unknown:
        raise ValidationError(f"Unknown fields: {', '.join(sorted(unknown))}.")
    data = {name: _strip(values.get(name)) for name in LINE_FIELDS}
    data["occupancy"] = data["occupancy"] or "any"
    for name in ("alert", "action"):
        if data[name] in (None, ""):
            data[name] = None
        else:
            try:
                data[name] = Decimal(str(data[name]))
            except ArithmeticError:
                raise ValidationError({name: "Enter a number."}) from None
    if data["action"] is None:
        raise ValidationError({"action": "Enter the action limit."})
    line = LimitLine(limits=locked, **data)
    if problems := line_problems(line, list(locked.lines.all())):
        raise ValidationError(problems)
    line.full_clean()
    line.save()
    locked.revision += 1
    locked.save(update_fields=["revision"])
    record_event(
        actor=actor,
        action="monitoring_limits.line_added",
        obj=locked,
        after={"line": line_content(line)},
        reason=reason,
    )
    return line


@transaction.atomic
def remove_line(*, actor, line, expected_revision, reason):
    require_role(actor, QUALITY)
    _require_reason(reason)
    lock_account(actor)
    _lock_point(line.limits.point)
    locked = _locked_draft(line.limits, expected_revision)
    line = LimitLine.objects.get(pk=line.pk, limits=locked)
    content = line_content(line)
    line.delete()
    locked.revision += 1
    locked.save(update_fields=["revision"])
    record_event(
        actor=actor,
        action="monitoring_limits.line_removed",
        obj=locked,
        before={"line": content},
        reason=reason,
    )
    return locked


def drafters(limits):
    return _actors(limits, DRAFT_ACTIONS) | {limits.drafted_by_id}


def version_problems(limits):
    """Why a draft could not be approved as it stands, as a list; empty when it can."""
    lines = list(limits.lines.all())
    if not lines:
        return ["Add at least one parameter."]
    problems = []
    for index, line in enumerate(lines):
        for message in line_problems(line, lines[:index]).values():
            problems.append(f"{line.code}: {message}")
    return problems


def approval_denial(actor, limits):
    """Why ``actor`` cannot approve ``limits`` now, or "". Signing checks it again under lock."""
    if limits.state != Limits.State.DRAFT:
        return f"{limits.identifier} is already approved."
    if limits.point.retired_at:
        return f"{limits.point.code} is retired: its draft is not approved."
    if actor.pk in drafters(limits):
        return INDEPENDENT_APPROVAL
    if problems := version_problems(limits):
        return "Not ready to approve. " + " ".join(problems)
    return ""


def point_content(point):
    return {"code": point.code, "name": point.name, "area": point.area, "kind": point.kind}


def line_content(line):
    return {
        "code": line.code,
        "name": line.name,
        "unit": line.unit,
        "result_type": line.result_type,
        "direction": line.direction,
        "alert": plain(line.alert),
        "action": plain(line.action),
        "occupancy": line.occupancy,
    }


def trend_content(limits):
    return {name: getattr(limits, name) for name in TREND_FIELDS}


def frozen_limits(limits):
    from catalog.services import digest

    content = {
        "schema": "oq.monitoring-limits/2",
        "point": point_content(limits.point),
        "version": limits.version,
        "classification": limits.classification,
        "rationale": limits.rationale,
        "lines": [line_content(line) for line in limits.lines.order_by("code", "occupancy")],
        "trend": trend_content(limits),
    }
    return content, digest(content)


@sensitive_variables("pin")
def approve_limits(*, actor, pin, limits, expected_revision, reason):
    """Approve a draft with a signature: samples taken from the signing moment are judged by
    it, and the version in force before stops applying."""
    point = limits.point

    def lock():
        _lock_point(point)

    def apply(locked):
        if locked.state != Limits.State.DRAFT:
            raise ValidationError(f"{locked.identifier} is already approved.")
        if Point.objects.get(pk=locked.point_id).retired_at:
            raise ValidationError(f"{locked.point.code} is retired: its draft is not approved.")
        if actor.pk in drafters(locked):
            raise PermissionDenied(INDEPENDENT_APPROVAL)
        if problems := version_problems(locked):
            raise ValidationError(problems)
        moment = locked._signing_timestamp
        later = Sample.objects.filter(
            point_id=locked.point_id, limits__superseded_at__isnull=True, taken_at__gt=moment
        ).first()
        if later is not None:
            # Logged a few minutes ahead of the clock: it is judged by the version in force when
            # it was taken, so this one starts after it.
            raise ValidationError(
                f"{later.identifier} is logged as taken at {later.taken_at:%Y-%m-%d %H:%M %Z}, "
                "after now: approve these limits after that time."
            )
        for previous in Limits.objects.select_for_update().filter(
            point_id=locked.point_id, state=Limits.State.APPROVED, superseded_at__isnull=True
        ):
            before = snapshot(previous)
            previous.superseded_at = moment
            previous.save(update_fields=["superseded_at"])
            record_event(
                actor=actor,
                action="monitoring_limits.superseded",
                obj=previous,
                before=before,
                after=snapshot(previous),
                reason=f"Superseded by version {locked.version}: {reason}",
            )
        locked.content, locked.content_hash = frozen_limits(locked)
        locked.state = Limits.State.APPROVED
        locked.approved_at = moment

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=limits,
        expected_revision=expected_revision,
        meaning="approved",
        reason=reason,
        permission=QUALITY,
        apply=apply,
        prepare=lock,
    )


# Samples and readings -------------------------------------------------------------------------


def samplers():
    """Active accounts holding the analyst role: the people a sample can be taken by."""
    return (
        get_user_model()
        .objects.filter(is_active=True, groups__name=ANALYST)
        .distinct()
        .order_by("username")
    )


def sampled_points():
    """Points that take new samples: not retired, with an approved version in force now."""
    # The database's clock, so that the form's queryset and the lookup's are the same query.
    # One filter() call, so that one version meets every condition.
    now = Now()
    return Point.objects.filter(
        Q(versions__superseded_at__isnull=True) | Q(versions__superseded_at__gt=now),
        retired_at__isnull=True,
        versions__state=Limits.State.APPROVED,
        versions__approved_at__lte=now,
    ).distinct()


def applicable_lines(limits, occupancy):
    """The lines of ``limits`` that judge a sample taken in ``occupancy``."""
    return limits.lines.filter(occupancy__in=["any", occupancy]).order_by("code", "occupancy")


@transaction.atomic
def log_sample(*, actor, point, taken_at, taken_by, occupancy, note=""):
    """Log a sample taken at ``point``. It is judged by the version in force when it was
    taken."""
    require_role(actor, ANALYST)
    lock_account(actor)
    point = _lock_point(point)
    if point.retired_at:
        raise ValidationError({"point": f"{point.code} is retired: it takes no new sample."})
    if taken_at is None:
        raise ValidationError({"taken_at": "State when the sample was taken."})
    if taken_at > timezone.now() + CLOCK_SKEW:
        raise ValidationError({"taken_at": "A sample is logged once it has been taken."})
    if not samplers().filter(pk=getattr(taken_by, "pk", None)).exists():
        raise ValidationError({"taken_by": "Choose an active analyst."})
    if occupancy not in Occupancy.values:
        raise ValidationError({"occupancy": "Choose when the sample was taken."})
    limits = in_force(point, taken_at)
    if limits is None:
        raise ValidationError(
            {"taken_at": f"No approved limits of {point.code} were in force at that time."}
        )
    if not applicable_lines(limits, occupancy).exists():
        raise ValidationError(
            {
                "occupancy": f"No parameter of {limits.identifier} applies to a sample "
                f"{Occupancy(occupancy).label.lower()}."
            }
        )
    sample = Sample(
        point=point,
        limits=limits,
        taken_at=taken_at,
        taken_by=taken_by,
        occupancy=occupancy,
        note=_strip(note) or "",
        logged_by=actor,
    )
    sample.full_clean()
    sample.save()
    record_event(
        actor=actor,
        action="monitoring_sample.logged",
        obj=sample,
        after=snapshot(sample),
        reason="",
    )
    return sample


def current_readings(sample):
    """The sample's readings that no correction replaced."""
    return (
        Reading.objects.filter(sample=sample, replaced_by__isnull=True)
        .select_related("line", "recorded_by")
        .order_by("line__code", "line__occupancy", "id")
    )


def _locked_sample(sample, expected_revision):
    locked = Sample.objects.select_for_update().select_related("point", "limits").get(pk=sample.pk)
    if locked.state == Sample.State.REVIEWED:
        raise ValidationError(f"{locked.identifier} is reviewed: it no longer changes.")
    _check_revision(locked, expected_revision)
    return locked


def _value(line, qualifier, value):
    if value is None or value == "":
        raise ValidationError({f"value_{line.pk}": "Enter the value."})
    try:
        value = Decimal(str(value))
    except ArithmeticError:
        raise ValidationError({f"value_{line.pk}": "Enter a number."}) from None
    if not value.is_finite():
        raise ValidationError({f"value_{line.pk}": "Enter a number."})
    if qualifier not in Reading.Qualifier.values:
        raise ValidationError({f"qualifier_{line.pk}": "Choose how the value is reported."})
    if line.result_type == LimitLine.ResultType.COUNT:
        if value < 0 or not _whole(value):
            raise ValidationError({f"value_{line.pk}": "A count is a whole number, 0 or more."})
        if qualifier == Reading.Qualifier.LESS and value == 0:
            raise ValidationError({f"value_{line.pk}": "A count is never less than 0."})
    return value


def reading_content(reading):
    line = reading.line
    return {
        "id": reading.pk,
        "parameter": line.code,
        "occupancy": line.occupancy,
        "unit": line.unit,
        "qualifier": reading.qualifier,
        "value": plain(reading.value),
        "level": reading.level,
        "direction": line.direction,
        "alert": plain(line.alert),
        "action": plain(line.action),
        "recorded_by": reading.recorded_by.get_username(),
        "recorded_at": reading.recorded_at.isoformat() if reading.recorded_at else None,
        "replaces": reading.replaces_id,
        "reason": reading.reason,
    }


@transaction.atomic
def record_readings(*, actor, sample, expected_revision, values=None, no_reading=""):
    """Record the readings of a sample: ``values`` maps a line of its version to (qualifier,
    value). Readings of parameters not yet read can be added until the sample is reviewed. Or,
    before any reading, record why there is none."""
    require_role(actor, ANALYST)
    lock_account(actor)
    locked = _locked_sample(sample, expected_revision)
    values = {pk: pair for pk, pair in (values or {}).items() if pair[1] is not None}
    no_reading = (no_reading or "").strip()
    if locked.no_reading:
        raise ValidationError(f"{locked.identifier} has no reading: {locked.no_reading}")
    if no_reading:
        if values:
            raise ValidationError("Record either the readings or why there is none, not both.")
        if locked.state != Sample.State.AWAITING_READINGS:
            raise ValidationError(f"{locked.identifier} has readings: correct them instead.")
    elif not values:
        raise ValidationError("Enter at least one reading, or why there is none.")
    lines = {line.pk: line for line in applicable_lines(locked.limits, locked.occupancy)}
    read = set(Reading.objects.filter(sample=locked).values_list("line_id", flat=True))
    readings = []
    for pk, (qualifier, value) in sorted(values.items()):
        line = lines.get(pk)
        if line is None:
            raise ValidationError(f"Parameter {pk} does not apply to {locked.identifier}.")
        if pk in read:
            raise ValidationError(f"{line.name} is already recorded: correct it instead.")
        value = _value(line, qualifier or "", value)
        readings.append(
            Reading(
                sample=locked,
                line=line,
                qualifier=qualifier or "",
                value=value,
                level=level_of(line, qualifier or "", value),
                recorded_by=actor,
            )
        )
    for reading in readings:
        reading.full_clean()
        reading.save()
    if locked.state == Sample.State.AWAITING_READINGS:
        locked.state = Sample.State.AWAITING_REVIEW
        locked.readings_by = actor
        locked.readings_at = timezone.now()
        locked.no_reading = no_reading
    locked.revision += 1
    locked.full_clean()
    locked.save()
    record_event(
        actor=actor,
        action="monitoring_sample.no_reading"
        if no_reading
        else "monitoring_sample.readings_recorded",
        obj=locked,
        after={
            "state": locked.state,
            "no_reading": locked.no_reading,
            "values_recorded": [reading_content(r) for r in readings],
        },
        reason=no_reading,
    )
    return locked


@transaction.atomic
def correct_reading(*, actor, reading, expected_revision, qualifier, value, reason):
    """Correct a reading before the sample is reviewed: a new reading replaces it, with the
    reason, and the original stays. A reading under investigation is not corrected."""
    require_role(actor, ANALYST)
    _require_reason(reason)
    lock_account(actor)
    locked = _locked_sample(reading.sample, expected_revision)
    original = Reading.objects.select_related("line", "recorded_by").get(
        pk=reading.pk, sample=locked
    )
    if Reading.objects.filter(replaces=original).exists():
        raise ValidationError("This reading was corrected already: correct the latest one.")
    if Covered.objects.filter(reading=original).exists() or covering_trend(original):
        raise ValidationError(
            "An investigation covers this reading: record what was found in the investigation."
        )
    line = original.line
    qualifier = qualifier or ""
    value = _value(line, qualifier, value)
    if qualifier == original.qualifier and value == original.value:
        raise ValidationError("Nothing was changed.")
    if qualifier == Reading.Qualifier.LESS or (qualifier == "" and value == 0):
        taken = Isolate.objects.filter(sample=locked, line=line).order_by("pk").first()
        if taken is not None:
            raise ValidationError(
                f"{taken.identifier} was taken from this count: a correction cannot report no "
                "growth."
            )
    correction = Reading(
        sample=locked,
        line=line,
        qualifier=qualifier,
        value=value,
        level=level_of(line, qualifier, value),
        replaces=original,
        reason=reason.strip(),
        recorded_by=actor,
    )
    correction.full_clean()
    correction.save()
    locked.revision += 1
    locked.save(update_fields=["revision"])
    record_event(
        actor=actor,
        action="monitoring_reading.corrected",
        obj=locked,
        before={"reading": reading_content(original)},
        after={"reading": reading_content(correction)},
        reason=reason,
    )
    return correction


def data_authors(samples):
    """Who produced the data of ``samples``: whoever took or logged them, recorded their
    readings or corrected one. They do not review them or conclude an investigation of them."""
    ids = set()
    for sample in samples:
        ids.update({sample.taken_by_id, sample.logged_by_id, sample.readings_by_id})
    ids.update(
        Reading.objects.filter(sample__in=[s.pk for s in samples]).values_list(
            "recorded_by_id", flat=True
        )
    )
    ids.discard(None)
    return ids


def review_denial(actor, sample):
    if sample.state == Sample.State.REVIEWED:
        return f"{sample.identifier} is already reviewed."
    if sample.state != Sample.State.AWAITING_REVIEW:
        return f"{sample.identifier} has no readings yet."
    if actor.pk in data_authors([sample]):
        return INDEPENDENT_REVIEW
    return ""


def frozen_sample(sample):
    from catalog.services import digest

    readings = Reading.objects.filter(sample=sample).select_related("line", "recorded_by")
    current = set(current_readings(sample).values_list("pk", flat=True))
    content = {
        "schema": "oq.monitoring-sample/1",
        "identifier": sample.identifier,
        "point": point_content(sample.point),
        "limits": {"version": sample.limits.version, "content_hash": sample.limits.content_hash},
        "taken_at": sample.taken_at.isoformat(),
        "taken_by": sample.taken_by.get_username(),
        "occupancy": sample.occupancy,
        "note": sample.note,
        "no_reading": sample.no_reading,
        "not_read": [
            {"parameter": line.code, "occupancy": line.occupancy}
            for line in applicable_lines(sample.limits, sample.occupancy).exclude(
                pk__in=readings.values("line_id")
            )
        ],
        "readings": [
            {**reading_content(reading), "current": reading.pk in current}
            for reading in readings.order_by("id")
        ],
    }
    return content, digest(content)


@sensitive_variables("pin")
def review_sample(*, actor, pin, sample, expected_revision, reason):
    """Review a sample with a signature that freezes its readings and their excursions."""

    def apply(locked):
        if locked.state != Sample.State.AWAITING_REVIEW:
            raise ValidationError(review_denial(actor, locked) or "Not awaiting review.")
        if actor.pk in data_authors([locked]):
            raise PermissionDenied(INDEPENDENT_REVIEW)
        locked.content, locked.content_hash = frozen_sample(locked)
        locked.state = Sample.State.REVIEWED
        locked.reviewed_at = locked._signing_timestamp

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=sample,
        expected_revision=expected_revision,
        meaning="reviewed",
        reason=reason,
        permission=REVIEWER,
        apply=apply,
    )


# Excursions and investigations ----------------------------------------------------------------


def excursions():
    """Every excursion: a current reading beyond an alert level or an action limit."""
    return (
        Reading.objects.filter(replaced_by__isnull=True)
        .exclude(level=Level.WITHIN)
        .select_related("sample__point", "line")
    )


def open_excursions():
    """Excursions no investigation covers yet."""
    return excursions().filter(covered__isnull=True)


def _lock_samples(readings, also=()):
    """Lock the samples of ``readings``, and the samples ``also`` (ids), in one batch in id
    order, so that two people covering crossing sets wait for each other rather than
    deadlock."""
    ids = sorted({reading.sample_id for reading in readings} | set(also))
    return list(Sample.objects.select_for_update(no_key=True).filter(pk__in=ids).order_by("pk"))


def _covered_rows(wanted, investigation, actor):
    """The covered rows of the excursions ``wanted`` (reading ids), each still open; their
    samples are locked by the caller."""
    found = {r.pk: r for r in open_excursions().filter(pk__in=wanted)}
    if any(pk not in found for pk in wanted):
        raise ValidationError(
            {"excursions": "No longer open excursions: reload the page and choose again."}
        )
    return [
        Covered(investigation=investigation, reading=found[pk], added_by=actor) for pk in wanted
    ]


def _trend_rows(wanted, before, investigation, actor):
    """The covered rows of the trend alerts of readings ``wanted``, worked out again once their
    samples and the samples their patterns count are locked: each must still be open and find
    what it found before the lock (``before``)."""
    from . import trends

    points = {alert.point for pk, alert in before.items() if pk in wanted}
    found = trends.open_alerts(points)
    changed = [pk for pk in wanted if pk not in found or found[pk].findings != before[pk].findings]
    if changed:
        raise ValidationError(
            {"alerts": "No longer open trend alerts: reload the page and choose again."}
        )
    return [
        CoveredTrend(
            investigation=investigation,
            reading_id=pk,
            findings=found[pk].findings,
            added_by=actor,
        )
        for pk in wanted
    ]


def _cover(excursions, alerts, investigation, actor):
    """The covered rows of the excursions and trend alerts chosen: at least one, at most
    ``MAX_EXCURSIONS`` of each. The samples of both, and the samples the alerts' patterns count,
    are locked together first."""
    from . import trends

    excursions, alerts = sorted(set(excursions or ())), sorted(set(alerts or ()))
    if not excursions and not alerts:
        raise ValidationError({"excursions": "Choose at least one excursion or trend alert."})
    if len(excursions) > MAX_EXCURSIONS:
        raise ValidationError(
            {"excursions": f"An investigation covers at most {MAX_EXCURSIONS} excursions."}
        )
    if len(alerts) > MAX_EXCURSIONS:
        raise ValidationError(
            {"alerts": f"An investigation covers at most {MAX_EXCURSIONS} trend alerts."}
        )
    readings = list(Reading.objects.filter(pk__in=[*excursions, *alerts]).select_related("sample"))
    points = {r.sample.point_id for r in readings if r.pk in set(alerts)}
    before = trends.open_alerts(points) if alerts else {}
    if any(pk not in before for pk in alerts):
        raise ValidationError(
            {"alerts": "No longer open trend alerts: reload the page and choose again."}
        )
    _lock_samples(readings, also=[s for pk in alerts for s in before[pk].samples])
    rows = _covered_rows(excursions, investigation, actor) if excursions else []
    return rows, _trend_rows(alerts, before, investigation, actor) if alerts else []


def covering_trend(reading):
    """The covered trend alert whose pattern holds ``reading``: the alert's own reading, or a
    reading of the same parameter of a sample its rules counted. Such a reading is not
    corrected."""
    return (
        CoveredTrend.objects.filter(
            Q(reading=reading)
            | Q(
                findings__contains=[{"samples": [reading.sample_id]}],
                reading__line__code=reading.line.code,
            )
        )
        .select_related("investigation")
        .first()
    )


def trend_alert_content(row):
    reading = row.reading
    return {
        **excursion_content(reading),
        "findings": row.findings,
        "samples": [
            f"MS-{pk}" for pk in dict.fromkeys(s for f in row.findings for s in f["samples"])
        ],
    }


def excursion_content(reading):
    sample = reading.sample
    return {
        "reading": reading.pk,
        "sample": sample.identifier,
        "point": sample.point.code,
        "taken_at": sample.taken_at.isoformat(),
        "parameter": reading.line.code,
        "unit": reading.line.unit,
        "qualifier": reading.qualifier,
        "value": plain(reading.value),
        "level": reading.level,
        "direction": reading.line.direction,
        "alert": plain(reading.line.alert),
        "action": plain(reading.line.action),
        "limits": sample.limits.version,
    }


@transaction.atomic
def open_investigation(*, actor, readings, reason, alerts=()):
    """Open an investigation of ``readings`` (ids), each an excursion no investigation covers,
    and of ``alerts`` (reading ids), each a trend alert no investigation covers. Excursions and
    alerts of several points that share a cause can be investigated together."""
    require_role(actor, QUALITY)
    _require_reason(reason)
    lock_account(actor)
    investigation = Investigation(opened_by=actor)
    rows, trend_rows = _cover(readings, alerts, investigation, actor)
    investigation.full_clean()
    investigation.save()
    Covered.objects.bulk_create(rows)
    CoveredTrend.objects.bulk_create(trend_rows)
    record_event(
        actor=actor,
        action="excursion_investigation.opened",
        obj=investigation,
        after={
            "excursions": [excursion_content(row.reading) for row in rows],
            "trend_alerts": [trend_alert_content(row) for row in trend_rows],
        },
        reason=reason,
    )
    return investigation


def _locked_open(investigation, expected_revision):
    locked = Investigation.objects.select_for_update().get(pk=investigation.pk)
    if locked.state != Investigation.State.OPEN:
        raise ValidationError(f"{locked.identifier} is concluded: it no longer changes.")
    _check_revision(locked, expected_revision)
    return locked


@transaction.atomic
def add_excursions(*, actor, investigation, readings, expected_revision, reason, alerts=()):
    """Add excursions (``readings``) and trend alerts (``alerts``, reading ids) no investigation
    covers yet to an open investigation."""
    require_role(actor, QUALITY)
    _require_reason(reason)
    lock_account(actor)
    rows, trend_rows = _cover(readings, alerts, investigation, actor)
    locked = _locked_open(investigation, expected_revision)
    if locked.covered.count() + len(rows) > MAX_EXCURSIONS:
        raise ValidationError(
            {"excursions": f"An investigation covers at most {MAX_EXCURSIONS} excursions."}
        )
    if locked.trend_alerts.count() + len(trend_rows) > MAX_EXCURSIONS:
        raise ValidationError(
            {"alerts": f"An investigation covers at most {MAX_EXCURSIONS} trend alerts."}
        )
    for row in [*rows, *trend_rows]:
        row.investigation = locked
    Covered.objects.bulk_create(rows)
    CoveredTrend.objects.bulk_create(trend_rows)
    locked.revision += 1
    locked.save(update_fields=["revision"])
    record_event(
        actor=actor,
        action="excursion_investigation.excursions_added",
        obj=locked,
        after={
            "excursions": [excursion_content(row.reading) for row in rows],
            "trend_alerts": [trend_alert_content(row) for row in trend_rows],
        },
        reason=reason,
    )
    return locked


@transaction.atomic
def record_findings(*, actor, investigation, expected_revision, reason, **values):
    """Record or change what an open investigation found and did. Whoever does cannot conclude
    it."""
    require_role(actor, QUALITY)
    _require_reason(reason)
    lock_account(actor)
    locked = _locked_open(investigation, expected_revision)
    unknown = set(values) - set(FINDING_FIELDS)
    if unknown:
        raise ValidationError(f"Unknown fields: {', '.join(sorted(unknown))}.")
    data = {name: _strip(values.get(name)) for name in FINDING_FIELDS}
    for name in FINDING_FIELDS:
        if data[name] is None and name != "impact_assessment":
            data[name] = ""
    assessment = data["impact_assessment"]
    if assessment is not None and assessment.state == "withdrawn":
        raise ValidationError({"impact_assessment": f"{assessment.label} was withdrawn."})
    if all(getattr(locked, name) == value for name, value in data.items()):
        raise ValidationError("Nothing was changed.")
    before = snapshot(locked)
    for name, value in data.items():
        setattr(locked, name, value)
    locked.revision += 1
    locked.full_clean()
    locked.save()
    record_event(
        actor=actor,
        action=FINDINGS_ACTION,
        obj=locked,
        before=before,
        after=snapshot(locked),
        reason=reason,
    )
    return locked


def covered_samples(investigation):
    """The samples an investigation covers: those of its excursions and of its trend alerts,
    with the earlier samples each alert's rules counted."""
    pattern = {
        sample
        for findings in CoveredTrend.objects.filter(investigation=investigation).values_list(
            "findings", flat=True
        )
        for finding in findings
        for sample in finding.get("samples", [])
    }
    return list(
        Sample.objects.filter(
            Q(readings__covered__investigation=investigation)
            | Q(readings__covered_trend__investigation=investigation)
            | Q(pk__in=pattern)
        )
        .select_related("point")
        .distinct()
        .order_by("pk")
    )


def conclusion_authors(investigation):
    """Who recorded the investigation's findings, or data of a sample it covers (its readings,
    an isolate of it or an identification of one): they do not conclude it. Opening it or adding
    excursions is not authorship."""
    from . import isolates

    samples = covered_samples(investigation)
    return (
        _actors(investigation, (FINDINGS_ACTION,))
        | data_authors(samples)
        | isolates.authors(samples)
    )


def assessment_refusal(assessment):
    if assessment is None:
        return None
    if assessment.state == "withdrawn":
        return f"{assessment.label} was withdrawn: name another impact assessment or none."
    if assessment.state != "concluded":
        return f"{assessment.label} is still open: conclude it before this investigation."
    return None


def conclusion_problems(investigation, outcome=None):
    """What keeps an open investigation from being concluded, in the words of the page."""
    problems = []
    for name, text in (
        ("laboratory_check", "Record the laboratory and sampling check."),
        ("cause", "Record the cause found, or that none was found."),
        ("effect", "Record which products and lots are affected, or that none is."),
    ):
        if not getattr(investigation, name).strip():
            problems.append(text)
    if outcome == OUTCOME.CONFIRMED and not investigation.actions.strip():
        problems.append("Record the actions taken on a confirmed excursion or trend.")
    from . import isolates

    samples = covered_samples(investigation)
    unreviewed = [s.identifier for s in samples if s.state != "reviewed"]
    if unreviewed:
        problems.append(f"Review the samples first: {', '.join(unreviewed)}.")
    if pending := isolates.unidentified(samples):
        problems.append(
            "Record and review the identification of the isolates first: "
            f"{', '.join(i.identifier for i in pending)}."
        )
    if refusal := assessment_refusal(investigation.impact_assessment):
        problems.append(refusal)
    return problems


def conclusion_denial(actor, investigation):
    if investigation.state != Investigation.State.OPEN:
        return f"{investigation.identifier} is already concluded."
    if actor.pk in conclusion_authors(investigation):
        return INDEPENDENT_CONCLUSION
    if problems := conclusion_problems(investigation):
        return "Not ready to conclude. " + " ".join(problems)
    return ""


def frozen_investigation(investigation):
    from catalog.services import digest

    from . import isolates

    assessment = investigation.impact_assessment
    covered = (
        Reading.objects.filter(covered__investigation=investigation)
        .select_related("sample__point", "sample__limits", "line")
        .order_by("sample__taken_at", "pk")
    )
    trend_rows = (
        CoveredTrend.objects.filter(investigation=investigation)
        .select_related("reading__sample__point", "reading__sample__limits", "reading__line")
        .order_by("reading__sample__taken_at", "reading_id")
    )
    content = {
        "schema": "oq.excursion-investigation/3",
        "identifier": investigation.identifier,
        "excursions": [excursion_content(reading) for reading in covered],
        "trend_alerts": [trend_alert_content(row) for row in trend_rows],
        "isolates": isolates.frozen_isolates(covered_samples(investigation)),
        "laboratory_check": investigation.laboratory_check,
        "identification": investigation.identification,
        "cause": investigation.cause,
        "effect": investigation.effect,
        "actions": investigation.actions,
        "quality_reference": investigation.quality_reference,
        "impact_assessment": {"id": assessment.pk, "label": assessment.label}
        if assessment
        else None,
        "outcome": investigation.outcome,
        "conclusion": investigation.conclusion,
    }
    return content, digest(content)


@sensitive_variables("pin")
def conclude_investigation(
    *, actor, pin, investigation, expected_revision, reason, outcome, conclusion, isolates_seen=None
):
    """Conclude an investigation with a signature that freezes it: confirmed (the excursion or
    the adverse trend is real), or not confirmed (a sampling or laboratory error).
    ``isolates_seen`` is the digest of the isolates the signing page showed (``isolates.seen``):
    the conclusion is refused if any was recorded, replaced or reviewed since."""
    from impact.models import Assessment

    from . import isolates

    def lock():
        # The impact assessment named is read under lock, so a withdrawal signed meanwhile
        # waits for the conclusion or the conclusion for it.
        named = Investigation.objects.filter(pk=investigation.pk).values_list(
            "impact_assessment", flat=True
        )
        list(Assessment.objects.select_for_update(no_key=True).filter(pk__in=named))
        # The samples covered, then their isolates, in id order: an isolate recorded,
        # identified or reviewed meanwhile waits for the conclusion, which freezes what it saw.
        covered = [s.pk for s in covered_samples(investigation)]
        samples = list(
            Sample.objects.select_for_update(no_key=True).filter(pk__in=covered).order_by("pk")
        )
        isolates.lock(samples)

    def apply(locked):
        if locked.state != Investigation.State.OPEN:
            raise ValidationError(f"{locked.identifier} is already concluded.")
        if actor.pk in conclusion_authors(locked):
            raise PermissionDenied(INDEPENDENT_CONCLUSION)
        if outcome not in OUTCOME.values:
            raise ValidationError({"outcome": "Choose the outcome."})
        if not (conclusion or "").strip():
            raise ValidationError({"conclusion": "State the conclusion."})
        if problems := conclusion_problems(locked, outcome):
            raise ValidationError(problems)
        if isolates_seen is not None and isolates_seen != isolates.seen(covered_samples(locked)):
            raise ValidationError(
                "The isolates of the samples changed since the page was opened. Reload and "
                "review before signing."
            )
        locked.outcome = outcome
        locked.conclusion = conclusion.strip()
        locked.content, locked.content_hash = frozen_investigation(locked)
        locked.state = Investigation.State.CONCLUDED
        locked.concluded_at = locked._signing_timestamp

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=investigation,
        expected_revision=expected_revision,
        meaning="concluded",
        reason=reason,
        permission=QUALITY,
        apply=apply,
        prepare=lock,
    )


def assessment_choices():
    from impact.models import Assessment

    return Assessment.objects.exclude(state="withdrawn")


# Schedules ------------------------------------------------------------------------------------


def _schedule_values(values):
    data = {name: _strip(values.get(name)) for name in SCHEDULE_FIELDS}
    data["basis"] = data["basis"] or ""
    if data["occupancy"] not in Occupancy.values:
        raise ValidationError({"occupancy": "Choose the state the samples are taken in."})
    if data["unit"] not in Schedule.Unit.values:
        raise ValidationError({"unit": "Choose days, weeks or months."})
    every, most = data["every"], EVERY_AT_MOST[data["unit"]]
    if not isinstance(every, int) or not 1 <= every <= most:
        raise ValidationError({"every": f"Enter a whole number from 1 to {most} {data['unit']}s."})
    # Not given: every day. Given: the days ticked, at least one (for a schedule in days).
    given = EVERY_DAY if data["weekdays"] is None else data["weekdays"]
    weekdays = "".join(sorted(set(given)))
    if data["unit"] != Schedule.Unit.DAY:
        weekdays = EVERY_DAY
    elif not weekdays or not set(weekdays) <= set(EVERY_DAY):
        raise ValidationError({"weekdays": "Choose at least one day of the week."})
    data["weekdays"] = weekdays
    if data["starts_on"] is None:
        raise ValidationError({"starts_on": "Enter the first day."})
    if data["starts_on"] < timezone.localdate():
        raise ValidationError({"starts_on": "A schedule starts today or later."})
    # Every 7 days from a Monday, say, starts no period on a Tuesday: nothing would ever be due.
    starts = (data["starts_on"] + timedelta(days=step * every) for step in range(7))
    if not any(str(day.isoweekday()) in weekdays for day in starts):
        raise ValidationError(
            {"weekdays": "No period of this schedule starts on a day it samples."}
        )
    return data


@transaction.atomic
def create_schedule(*, actor, point, reason, **values):
    """Add a schedule to ``point``: one sample due in each period from its first day. One
    schedule in use for each occupancy; samples of the point must be judged in that occupancy
    by the limits in force."""
    require_role(actor, QUALITY)
    _require_reason(reason)
    data = _schedule_values(values)
    lock_account(actor)
    point = _lock_point(point)
    if point.retired_at:
        raise ValidationError(f"{point.code} is retired: it takes no new schedule.")
    limits = current_limits(point)
    if limits is None:
        raise ValidationError(f"{point.code} has no approved limits in force.")
    occupancy = Occupancy(data["occupancy"])
    if not applicable_lines(limits, occupancy).exists():
        raise ValidationError(
            {
                "occupancy": f"No parameter of {limits.identifier} applies to a sample "
                f"{occupancy.label.lower()}."
            }
        )
    if point.schedules.filter(ended_at__isnull=True, occupancy=occupancy).exists():
        raise ValidationError(
            {
                "occupancy": f"{point.code} has a schedule in use for samples "
                f"{occupancy.label.lower()}: end it first."
            }
        )
    schedule = Schedule(point=point, created_by=actor, **data)
    schedule.full_clean()
    schedule.save()
    record_event(
        actor=actor,
        action="monitoring_schedule.created",
        obj=schedule,
        after=snapshot(schedule),
        reason=reason,
    )
    return schedule


def _end(schedule, actor, reason):
    schedule.ended_at = timezone.now()
    schedule.ended_by = actor
    schedule.end_reason = reason.strip()
    schedule.revision += 1
    schedule.full_clean()
    schedule.save()
    record_event(
        actor=actor,
        action="monitoring_schedule.ended",
        obj=schedule,
        before={"ended_at": None, "end_reason": ""},
        after={"ended_at": schedule.ended_at.isoformat(), "end_reason": schedule.end_reason},
        reason=reason,
    )
    return schedule


@transaction.atomic
def end_schedule(*, actor, schedule, expected_revision, reason):
    """End a schedule: no period is due from then on, and the period under way is neither due
    nor missed. Missed periods before it still wait for their reason."""
    require_role(actor, QUALITY)
    _require_reason(reason)
    lock_account(actor)
    _lock_point(schedule.point)
    locked = (
        Schedule.objects.select_for_update(of=("self",)).select_related("point").get(pk=schedule.pk)
    )
    if locked.ended_at:
        raise ValidationError(f"{locked.identifier} has already ended.")
    _check_revision(locked, expected_revision)
    return _end(locked, actor, reason)


@transaction.atomic
def record_missed(*, actor, schedule, periods, reason, quality_reference=""):
    """Record why no sample was taken in ``periods`` (their first days), each a period of
    ``schedule`` that ended with no sample and no reason recorded yet."""
    from . import schedules as plan

    require_role(actor, ANALYST, QUALITY)
    _require_reason(reason)
    starts = sorted(set(periods or ()))
    if not starts:
        raise ValidationError({"periods": "Choose the missed samples this reason explains."})
    if len(starts) > MAX_MISSED:
        raise ValidationError({"periods": f"Choose at most {MAX_MISSED} at a time."})
    lock_account(actor)
    # The point first, as logging a sample holds it: no sample lands in a period meanwhile.
    _lock_point(schedule.point)
    locked = (
        Schedule.objects.select_for_update(of=("self",)).select_related("point").get(pk=schedule.pk)
    )
    missed = {p.start: p for p in plan.missed_periods(locked, timezone.localdate())}
    unknown = [start for start in starts if start not in missed]
    if unknown:
        raise ValidationError(
            {
                "periods": "No longer missed without a reason: "
                + ", ".join(start.isoformat() for start in unknown)
                + ". Reload the page."
            }
        )
    reference = _strip(quality_reference) or ""
    created = []
    for start in starts:
        row = Missed(
            schedule=locked,
            period_start=start,
            reason=reason.strip(),
            quality_reference=reference,
            recorded_by=actor,
        )
        row.full_clean()
        row.save()
        record_event(
            actor=actor,
            action="monitoring_missed_sample.recorded",
            obj=row,
            after={
                "schedule": locked.identifier,
                "point": locked.point.code,
                "period": missed[start].label,
                "reason": row.reason,
                "quality_reference": reference,
            },
            reason=reason,
        )
        created.append(row)
    return created


# Routes ---------------------------------------------------------------------------------------


@transaction.atomic
def create_route(*, actor, reason, **values):
    require_role(actor, QUALITY)
    _require_reason(reason)
    lock_account(actor)
    data = {name: _strip(values.get(name, "")) or "" for name in ROUTE_FIELDS}
    if Route.objects.filter(code__iexact=data["code"]).exists():
        raise ValidationError({"code": "A route has this code."})
    route = Route(created_by=actor, **data)
    route.full_clean()
    route.save()
    record_event(
        actor=actor,
        action="monitoring_route.created",
        obj=route,
        after=snapshot(route),
        reason=reason,
    )
    return route


def _locked_route(route, expected_revision):
    locked = Route.objects.select_for_update().get(pk=route.pk)
    if locked.retired_at:
        raise ValidationError(f"{locked.code} is retired: it no longer changes.")
    _check_revision(locked, expected_revision)
    return locked


def route_order(route):
    """The codes of the route's points, in the order they are sampled."""
    return list(route.stops.order_by("position").values_list("point__code", flat=True))


def _renumber(route, stops):
    """Write ``stops`` as positions 1, 2, … (the position constraint is deferred)."""
    for position, stop in enumerate(stops, start=1):
        if stop.position != position:
            stop.position = position
            stop.save(update_fields=["position"])


def _route_changed(route, actor, action, before, reason):
    route.revision += 1
    route.save(update_fields=["revision"])
    record_event(
        actor=actor,
        action=action,
        obj=route,
        before={"points": ", ".join(before)},
        after={"points": ", ".join(route_order(route))},
        reason=reason,
    )
    return route


@transaction.atomic
def add_stop(*, actor, route, point, expected_revision, reason, position=None):
    """Add ``point`` to the route at ``position`` (1 is sampled first; the end by default)."""
    require_role(actor, QUALITY)
    _require_reason(reason)
    lock_account(actor)
    locked = _locked_route(route, expected_revision)
    stops = list(locked.stops.select_for_update().order_by("position"))
    if point is None:
        raise ValidationError({"point": "Choose a point."})
    point = _lock_point(point)
    if point.retired_at:
        raise ValidationError({"point": f"{point.code} is retired."})
    if any(stop.point_id == point.pk for stop in stops):
        raise ValidationError({"point": f"{point.code} is already on {locked.code}."})
    if len(stops) >= MAX_STOPS:
        raise ValidationError(f"A route has at most {MAX_STOPS} points.")
    position = len(stops) + 1 if position is None else position
    if not 1 <= position <= len(stops) + 1:
        raise ValidationError({"position": f"Enter a place from 1 to {len(stops) + 1}."})
    before = route_order(locked)
    new = Stop(route=locked, point=point, position=position)
    stops.insert(position - 1, new)
    for index, stop in enumerate(stops, start=1):
        stop.position = index
    for stop in stops:
        if stop is not new and stop.pk:
            stop.save(update_fields=["position"])
    new.full_clean(validate_constraints=False)
    new.save()
    return _route_changed(locked, actor, "monitoring_route.point_added", before, reason)


@transaction.atomic
def remove_stop(*, actor, stop, expected_revision, reason):
    require_role(actor, QUALITY)
    _require_reason(reason)
    lock_account(actor)
    locked = _locked_route(stop.route, expected_revision)
    stops = list(locked.stops.select_for_update().order_by("position"))
    if not any(s.pk == stop.pk for s in stops):
        raise ValidationError("That point is no longer on the route. Reload the page.")
    before = route_order(locked)
    Stop.objects.filter(pk=stop.pk).delete()
    _renumber(locked, [s for s in stops if s.pk != stop.pk])
    return _route_changed(locked, actor, "monitoring_route.point_removed", before, reason)


@transaction.atomic
def reorder_route(*, actor, route, expected_revision, places, reason):
    """Put the route's points in a new order: ``places`` maps each stop id to the place it
    should take. Of points given the same place, one moved up goes before one left in place,
    and one moved down after it; otherwise they keep their current order."""
    require_role(actor, QUALITY)
    _require_reason(reason)
    lock_account(actor)
    locked = _locked_route(route, expected_revision)
    stops = list(locked.stops.select_for_update().order_by("position"))
    if {s.pk for s in stops} != set(places):
        raise ValidationError("The route's points changed. Reload the page.")
    before = route_order(locked)

    def key(stop):
        place = places[stop.pk]
        # Among points given one place: moved up, then left where they were, then moved down,
        # so a point lands on the place asked for in either direction.
        direction = 0 if place < stop.position else 1 if place == stop.position else 2
        return (place, direction, stop.position)

    ordered = sorted(stops, key=key)
    if [s.pk for s in ordered] == [s.pk for s in stops]:
        raise ValidationError("The order is unchanged.")
    _renumber(locked, ordered)
    return _route_changed(locked, actor, "monitoring_route.reordered", before, reason)


@transaction.atomic
def retire_route(*, actor, route, expected_revision, reason):
    """Retire a route: it no longer changes and is no longer offered for logging. Its points,
    their schedules and samples are untouched."""
    require_role(actor, QUALITY)
    _require_reason(reason)
    lock_account(actor)
    locked = _locked_route(route, expected_revision)
    locked.retired_at = timezone.now()
    locked.retired_by = actor
    locked.retire_reason = reason.strip()
    locked.revision += 1
    locked.full_clean()
    locked.save()
    record_event(
        actor=actor,
        action="monitoring_route.retired",
        obj=locked,
        before={"retired_at": None, "retire_reason": ""},
        after={"retired_at": locked.retired_at.isoformat(), "retire_reason": locked.retire_reason},
        reason=reason,
    )
    return locked


@transaction.atomic
def log_route(*, actor, route, entries, taken_by, occupancy, note=""):
    """Log the samples taken on a route in one go: ``entries`` are (point, taken at) in the
    order sampled. Each is logged as ``log_sample`` logs one; if any is refused, none is
    logged, and the refusals name their points."""
    require_role(actor, ANALYST)
    lock_account(actor)
    locked = Route.objects.select_for_update(no_key=True).get(pk=route.pk)
    if locked.retired_at:
        raise ValidationError(f"{locked.code} is retired.")
    if not entries:
        raise ValidationError("Choose the points sampled.")
    on_route = set(locked.stops.values_list("point_id", flat=True))
    if any(point.pk not in on_route for point, _ in entries):
        raise ValidationError("The route's points changed. Reload the page.")
    # The points in id order first, as other writers lock one point at a time.
    list(
        Point.objects.select_for_update(no_key=True)
        .filter(pk__in=[point.pk for point, _ in entries])
        .order_by("pk")
    )
    samples, refusals = [], []
    for point, taken_at in entries:
        try:
            samples.append(
                log_sample(
                    actor=actor,
                    point=point,
                    taken_at=taken_at,
                    taken_by=taken_by,
                    occupancy=occupancy,
                    note=note,
                )
            )
        except ValidationError as exc:
            refusals.append(f"{point.code}: {' '.join(exc.messages)}")
    if refusals:
        raise ValidationError(refusals)
    return samples
