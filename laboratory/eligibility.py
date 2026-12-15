"""Read-only eligibility gates published for analytical/testing and reporting modules.

Each gate returns a `Finding` with the current reasons for refusal and the evidence relied on.
`at` allows boundary evaluation of dated evidence; state flags (out of service, rejected) are the
current state, so historical use is proven by `ResourceUse`, never re-derived.
"""

from dataclasses import dataclass, field
from datetime import UTC, timedelta

from django.contrib.auth import get_user_model
from django.db.models import BooleanField, Case, Exists, F, OuterRef, Q, Subquery, When
from django.db.models.expressions import RawSQL
from django.db.models.functions import Least, TruncMinute, TruncSecond
from django.utils import timezone

from . import check_status, growth
from .models import (
    Calibration,
    Equipment,
    EquipmentWork,
    GrowthPromotionCheck,
    InstrumentCheck,
    PreparationComponent,
    Qualification,
    ReagentLot,
    Requalification,
    ResourceUse,
    StockEntry,
    last_day_with,
)

EQUIPMENT_STATES = Equipment.State
DUE_SOON_DAYS = 30


@dataclass(frozen=True)
class Finding:
    subject: str
    ok: bool
    reasons: tuple[str, ...] = ()
    evidence: dict = field(default_factory=dict)


def _today(at):
    return timezone.localdate(at)


def counted_calibrations(equipment, at):
    """Calibrations that decide fitness: any failure, and independently accepted passes."""
    return [
        c
        for c in equipment.calibrations.all()
        if c.performed_at <= at
        and (
            c.outcome == Calibration.Outcome.FAIL
            or (c.state == Calibration.State.ACCEPTED and c.accepted_at and c.accepted_at <= at)
        )
    ]


def latest_calibration(equipment, at=None):
    at = at or timezone.now()
    return max(
        counted_calibrations(equipment, at), key=lambda c: (c.performed_at, c.pk), default=None
    )


def qualification_valid(qualification, at):
    return (
        qualification.state in (Qualification.State.APPROVED, Qualification.State.REVOKED)
        and qualification.approved_at is not None
        and qualification.approved_at <= at
        and qualification.valid_from <= _today(at) <= qualification.valid_until
        and (qualification.revoked_at is None or qualification.revoked_at > at)
    )


def equipment_eligibility(equipment, at=None):
    return equipment_findings([equipment], at)[0]


def work_rechecks(at):
    """Only a later measurement counts. Recording, correcting or accepting it later is
    insufficient. One pass must cover every outstanding requirement."""
    # At the precision entered, a reading in the same interval could predate the work.
    # Saving the work proves it was complete, even if the clock still shows that time.
    start = F("performed_at")
    after = Least(
        "recorded_at",
        Case(
            When(
                performed_at=TruncMinute("performed_at", tzinfo=UTC),
                then=start + timedelta(seconds=59, microseconds=999999),
            ),
            When(
                performed_at=TruncSecond("performed_at", tzinfo=UTC),
                then=start + timedelta(microseconds=999999),
            ),
            default=start,
        ),
    )
    checks = (
        InstrumentCheck.objects.filter(
            plan__equipment_id=OuterRef("equipment_id"),
            checked_at__gt=OuterRef("verify_after"),
            recorded_at__lte=at,
            passed=True,
        )
        .exclude(correction__recorded_at__lte=at)
        .order_by("-checked_at", "-pk")
    )
    calibrations = Calibration.objects.filter(
        equipment_id=OuterRef("equipment_id"),
        performed_at__gt=OuterRef("verify_after"),
        performed_at__lte=at,
        accepted_at__lte=at,
        state=Calibration.State.ACCEPTED,
        outcome=Calibration.Outcome.PASS,
    ).order_by("-performed_at", "-pk")
    return (
        EquipmentWork.objects.filter(requires_check=True, recorded_at__lte=at)
        .exclude(correction__recorded_at__lte=at)
        .alias(verify_after=after)
        .annotate(
            passing_check=Subquery(checks.values("pk")[:1]),
            passing_calibration=Subquery(calibrations.values("pk")[:1]),
        )
        .order_by("equipment_id", "-verify_after", "-performed_at", "-pk")
    )


def work_refusal(kind):
    return (
        f"After this {kind}, record a passing instrument check or have a passing "
        "calibration independently accepted. It must be performed after the work."
    )


def equipment_findings(items, at=None):
    """Fetch check and service evidence in batches for the selected instruments."""
    at = at or timezone.now()
    items = list(items)
    ids = [item.pk for item in items]
    plans = check_status.current_plans(at).filter(equipment_id__in=ids)
    by_equipment = {plan.equipment_id: plan for plan in plans}
    current_work = work_rechecks(at).filter(equipment_id__in=ids).distinct("equipment_id")
    work = {entry.equipment_id: entry for entry in current_work}
    return [
        _equipment_finding(item, at, by_equipment.get(item.pk), work.get(item.pk)) for item in items
    ]


def _equipment_finding(equipment, at, plan, work):
    reasons = []
    evidence = {"asset_id": equipment.asset_id}
    if equipment.state != EQUIPMENT_STATES.IN_SERVICE:
        reasons.append("Equipment is out of service.")
    if work:
        evidence["equipment_work"] = {
            "work": work.pk,
            "check": work.passing_check,
            "calibration": work.passing_calibration,
        }
        if not (work.passing_check or work.passing_calibration):
            reasons.append(work_refusal(work.kind))
    latest = latest_calibration(equipment, at)
    if latest is None:
        reasons.append("No independently accepted calibration is on record.")
    elif latest.outcome == Calibration.Outcome.FAIL:
        reasons.append(
            "The latest calibration failed; a passing calibration after the failure must be "
            "independently accepted."
        )
    else:
        evidence["calibration"] = latest.pk
        evidence["calibration_due"] = latest.due_date.isoformat()
        if _today(at) > latest.due_date:
            reasons.append(f"Calibration expired after {latest.due_date.isoformat()}.")
    if plan:
        evidence["instrument_check"] = {
            "plan": plan.pk,
            "entry": plan.last_entry,
            "due": plan.due_on.isoformat(),
            "blocks_use": plan.blocks_use,
        }
        if plan.blocks_use and plan.due_on <= _today(at):
            reasons.append(f"Missing required instrument check, due {plan.due_on.isoformat()}.")
    if equipment.requires_qualification:
        qualified = [q for q in equipment.qualifications.all() if qualification_valid(q, at)]
        if qualified:
            evidence["qualification"] = max(qualified, key=lambda q: q.pk).pk
        else:
            reasons.append("No approved, current qualification evidence for this equipment.")
    return Finding(equipment.asset_id, not reasons, tuple(reasons), evidence)


def reagent_lineage(reagent):
    """Every lot the reagent was prepared from, at any depth, nearest first: a prepared
    solution's components, then theirs (a component may itself be a prepared solution). Each
    lot appears once, at its nearest depth."""
    chain, seen, frontier = [], {reagent.pk}, [reagent.pk] if reagent_prepared(reagent) else []
    while frontier:
        rows = (
            PreparationComponent.objects.filter(solution_id__in=frontier)
            .select_related("source")
            .order_by("solution_id", "position", "pk")
        )
        frontier = []
        for row in rows:
            if row.source_id in seen:
                continue
            seen.add(row.source_id)
            chain.append(row.source)
            if reagent_prepared(row.source):
                frontier.append(row.source_id)
    return chain


def reagent_prepared(lot):
    return lot.kind == ReagentLot.Kind.PREPARED


def standardization_at(lot, at=None):
    """The standardization of a volumetric solution that holds at ``at``: the latest dated among
    those recorded by then, or None."""
    at = at or timezone.now()
    recorded = [s for s in lot.standardizations.all() if s.recorded_at <= at]
    return max(recorded, key=lambda s: (s.standardized_on, s.recorded_at, s.pk), default=None)


def factor_text(standardization):
    return f"{standardization.factor.normalize():f}"


GROWTH_NONE = (
    "Culture medium with no growth-promotion check: record one, read before the lot is released."
)
GROWTH_STERILITY_ONLY = (
    "Culture medium checked for sterility only: record a growth-promotion check of it, read "
    "before the lot is released."
)
GROWTH_FAILED = (
    "A growth-promotion check of this culture medium, read on {day}, failed: reject the lot, or "
    "a quality person who did not record the check sets it aside when the test itself was not "
    "valid."
)


IN_USE_FAILED = (
    "A check of this culture medium in use, read on {day}, failed: it is not used. Reject the "
    "lot, or a quality person who did not record the check sets it aside when the test itself "
    "was not valid."
)


# A check with a result of a test organism (``growth.tests_growth``), in SQL: the database
# guard of a medium's release (laboratory migration 0018) reads it the same way.
TESTS_GROWTH = RawSQL(
    "EXISTS (SELECT 1 FROM jsonb_array_elements(results) AS result "
    "WHERE result->>'property' <> %s)",
    [growth.STERILITY],
    output_field=BooleanField(),
)


def growth_checks_in_force(lot):
    """The lot's growth-promotion checks for release not set aside, newest first."""
    return list(
        GrowthPromotionCheck.objects.filter(
            lot_id=lot.pk,
            state=GrowthPromotionCheck.State.RECORDED,
            purpose=GrowthPromotionCheck.Purpose.RELEASE,
        ).order_by("-recorded_at", "-pk")
    )


def in_use_checks(lot, at=None):
    """The lot's checks of the medium in use not set aside, recorded by ``at``, the latest read
    first."""
    at = at or timezone.now()
    return GrowthPromotionCheck.objects.filter(
        lot_id=lot.pk,
        state=GrowthPromotionCheck.State.RECORDED,
        purpose=GrowthPromotionCheck.Purpose.IN_USE,
        recorded_at__lte=at,
    ).order_by("-read_on", "-recorded_at", "-pk")


def failed_in_use_check(lot, at=None):
    """The latest check of the medium in use in force, recorded by ``at``, that failed, or
    None. While there is one the lot is not used: a later check that passed does not undo it,
    only setting it aside does (the test itself was not valid)."""
    if not lot.culture_medium:
        return None
    return in_use_checks(lot, at).filter(passed=False).first()


def in_use_failure_refusal(lot, at=None):
    """Why ``lot`` is not used for a failed check of it in use, or empty."""
    failed = failed_in_use_check(lot, at)
    return IN_USE_FAILED.format(day=failed.read_on.isoformat()) if failed else ""


def failed_in_use_exists():
    """Annotation: a check of the medium in use in force that failed (``failed_in_use``)."""
    return Exists(
        GrowthPromotionCheck.objects.filter(
            lot=OuterRef("pk"),
            state=GrowthPromotionCheck.State.RECORDED,
            purpose=GrowthPromotionCheck.Purpose.IN_USE,
            passed=False,
        )
    )


def growth_refusal(lot, checks=None):
    """Why a culture medium cannot be released for its growth promotion: no check in force,
    a check in force that failed (sterility included), or checks of its sterility alone. Empty
    when it can, and for any other lot."""
    if not lot.culture_medium:
        return ""
    checks = growth_checks_in_force(lot) if checks is None else checks
    failed = [check for check in checks if not check.passed]
    if failed:
        return GROWTH_FAILED.format(day=failed[0].read_on.isoformat())
    if not checks:
        return GROWTH_NONE
    if not any(growth.tests_growth(check.results) for check in checks):
        return GROWTH_STERILITY_ONLY
    return ""


def passing_growth_check(lot, at=None):
    """The check a culture medium was released on: the latest passing check in force recorded
    by ``at`` with a result of a test organism (not sterility alone), or None."""
    at = at or timezone.now()
    return next(
        (
            c
            for c in growth_checks_in_force(lot)
            if c.passed and c.recorded_at <= at and growth.tests_growth(c.results)
        ),
        None,
    )


def awaits_standardization(lot, at=None):
    """A volumetric solution with no standardization recorded: it is not used until one is."""
    return lot.volumetric and standardization_at(lot, at) is None


@dataclass(frozen=True)
class LastDay:
    """A lot's last day of use at a moment, what set it (``expiry``, ``in_use`` or
    ``requalified``) and the requalification in force then, if any."""

    day: object
    set_by: str
    requalification: object = None


def requalification_at(lot, at=None):
    """The approved requalification of the lot in force at ``at``: the latest approved by then,
    or None. A requalification counts from the moment it is approved."""
    if lot.requalified_at is None:
        return None
    at = at or timezone.now()
    return (
        Requalification.objects.filter(
            lot_id=lot.pk, state=Requalification.State.APPROVED, approved_at__lte=at
        )
        .order_by("-approved_at", "-pk")
        .first()
    )


def last_day_at(lot, at=None):
    """The lot's last day of use as it stood at ``at`` (now by default): its expiry date, the
    end of its in-use period once it was opened by that day, or the requalification approved by
    then (``models.last_day_of_use``, read for that moment). A check made for a moment before a
    requalification uses the dates in force then, so what was refused stays refused."""
    at = at or timezone.now()
    requalification = requalification_at(lot, at)
    requalified = (
        (requalification.new_last_use_on, requalification.approved_at) if requalification else None
    )
    opened = lot.opened_on is not None and lot.opened_on <= _today(at)
    day, set_by = last_day_with(lot, requalified, opened)
    return LastDay(day, set_by, requalification if set_by == "requalified" else None)


def reagent_eligibility(reagent, at=None):
    """Whether the lot may be used at ``at``: released and not rejected, received and (where it
    has an in-use period) opened by that day, not recorded as used up by then, within its last
    day of use and, for a volumetric solution, standardized; the lots it was prepared from
    released, not rejected and within theirs. A source lot used up later does not stop a
    solution already prepared from it."""
    at = at or timezone.now()
    today = _today(at)
    reasons = []
    evidence = {"identifier": reagent.identifier}
    if reagent.state == ReagentLot.State.REJECTED:
        reasons.append("Lot was rejected.")
    elif reagent.state != ReagentLot.State.RELEASED or (
        reagent.released_at is None or reagent.released_at > at
    ):
        reasons.append("Lot has not been independently released for use.")
    else:
        evidence["released_at"] = reagent.released_at.isoformat()
    if reagent.used_up_at is not None and reagent.used_up_at <= at:
        reasons.append(
            f"Lot was recorded as used up on {timezone.localdate(reagent.used_up_at).isoformat()}."
        )
    if reagent.received_on > today:
        reasons.append(
            f"Receipt or preparation is dated {reagent.received_on.isoformat()}, in the future."
        )
    opened = reagent.opened_on is not None and reagent.opened_on <= today
    if reagent.in_use_days and not opened:
        reasons.append(
            f"Lot has an in-use period of {reagent.in_use_days} days: record the day it was "
            "opened before it is used."
        )
    last = last_day_at(reagent, at)
    if today > last.day:
        if last.set_by == "in_use":
            reasons.append(
                f"In-use period ended after {last.day.isoformat()} (opened "
                f"{reagent.opened_on.isoformat()}, {reagent.in_use_days} days)."
            )
        elif last.set_by == "requalified":
            reasons.append(
                f"Lot's last day of use after its requalification, {last.day.isoformat()}, "
                "has passed."
            )
        else:
            reasons.append(f"Lot expired after {reagent.expiry_date.isoformat()}.")
    if reagent.volumetric:
        standardization = standardization_at(reagent, at)
        if standardization is None:
            reasons.append(
                "Volumetric solution with no standardization recorded: record its "
                "standardization and factor before it is used."
            )
        else:
            evidence["factor"] = factor_text(standardization)
            evidence["standardized_on"] = standardization.standardized_on.isoformat()
    if reagent.culture_medium:
        check = passing_growth_check(reagent, at)
        if check is None:
            reasons.append("Culture medium with no passing growth-promotion check.")
        else:
            evidence["growth_promotion"] = check.pk
        in_use = list(in_use_checks(reagent, at))
        failed = next((c for c in in_use if not c.passed), None)
        if failed is not None:
            reasons.append(
                f"A check of the medium in use, read on {failed.read_on.isoformat()}, failed."
            )
        elif in_use:
            evidence["in_use_check"] = in_use[0].pk
    if reagent.opened_on is not None:
        evidence["opened_on"] = reagent.opened_on.isoformat()
    evidence["last_use_on"] = last.day.isoformat()
    if last.requalification is not None:
        evidence["requalification"] = last.requalification.pk
    ancestors = reagent_lineage(reagent)
    for source in ancestors:
        if source.state == ReagentLot.State.REJECTED:
            reasons.append(f"Source lot {source.identifier} was rejected.")
        elif source.state != ReagentLot.State.RELEASED:
            reasons.append(f"Source lot {source.identifier} is not released.")
        if today > last_day_at(source, at).day:
            reasons.append(f"Source lot {source.identifier} expired.")
    if ancestors:
        evidence["lineage"] = [source.identifier for source in ancestors]
    return Finding(reagent.identifier, not reasons, tuple(reasons), evidence)


def reagent_fitness(reagent, at):
    """Whether a lot used at ``at`` was fit for use on that day, judged again on its record as
    it stands now: ``(reasons, rejected)``.

    ``reasons`` say why it was not: it was not yet released, already recorded as used up, not
    yet received, not yet opened although it has an in-use period, past its last day of use, or
    a volumetric solution with no standardization recorded by then, or a culture medium with a
    failed check of it in use recorded by then and not set aside; or one of the lots it was
    prepared from was not yet released or past its own last day of use. The last day of use is
    the one in force at ``at`` (``last_day_at``): a lot's dates never change once it is recorded
    and a requalification counts only from its approval, so these agree with the check made
    when the lot was used. ``rejected`` lists the lot and its source lots rejected since, the
    lot itself first: a rejection is the one state that changes after a use (a rejected lot is
    refused at entry, so it was rejected after the use)."""
    today = _today(at)
    reasons = []
    if reagent.released_at is None or reagent.released_at > at:
        reasons.append("It had not been released for use.")
    if reagent.used_up_at is not None and reagent.used_up_at <= at:
        reasons.append(
            f"It was recorded as used up on {timezone.localdate(reagent.used_up_at).isoformat()}."
        )
    if reagent.received_on > today:
        reasons.append(f"It was received or prepared later, on {reagent.received_on.isoformat()}.")
    opened = reagent.opened_on is not None and reagent.opened_on <= today
    if reagent.in_use_days and not opened:
        reasons.append(
            f"It had an in-use period of {reagent.in_use_days} days and had not been opened."
        )
    last = last_day_at(reagent, at).day
    if today > last:
        reasons.append(f"Its last day of use was {last.isoformat()}.")
    if reagent.volumetric and standardization_at(reagent, at) is None:
        reasons.append("It was a volumetric solution with no standardization recorded.")
    if failed := failed_in_use_check(reagent, at):
        reasons.append(f"A check of it in use, read on {failed.read_on.isoformat()}, had failed.")
    ancestors = reagent_lineage(reagent)
    for source in ancestors:
        if source.released_at is None or source.released_at > at:
            reasons.append(f"Source lot {source.identifier} had not been released for use.")
        if today > last_day_at(source, at).day:
            reasons.append(f"Source lot {source.identifier} was past its last day of use.")
    rejected = [lot for lot in (reagent, *ancestors) if lot.state == ReagentLot.State.REJECTED]
    return reasons, rejected


def preparations(reagent_id):
    """The ids of the lot and of every solution prepared from it, at any depth (through any of
    their components)."""
    found, frontier = {reagent_id}, {reagent_id}
    while frontier:
        children = set(
            PreparationComponent.objects.filter(source_id__in=frontier).values_list(
                "solution_id", flat=True
            )
        )
        frontier = children - found
        found |= frontier
    return found


def first_use(reagent):
    """The first day the lot was used, directly or through a solution prepared from it (its
    preparation counts as a use, and so does a quantity recorded as used from its stock), or
    None when it never was."""
    lineage = preparations(reagent.pk)
    moments = [
        moment
        for moment in (
            ResourceUse.objects.filter(reagent_lot_id__in=lineage)
            .order_by("used_at")
            .values_list("used_at", flat=True)
            .first(),
            StockEntry.objects.filter(lot_id__in=lineage, kind=StockEntry.Kind.USED)
            .order_by("recorded_at")
            .values_list("recorded_at", flat=True)
            .first(),
        )
        if moment is not None
    ]
    used = min(moments, default=None)
    prepared = (
        ReagentLot.objects.filter(pk__in=lineage - {reagent.pk})
        .order_by("received_on")
        .values_list("received_on", flat=True)
        .first()
    )
    days = [timezone.localdate(used)] if used else []
    return min([*days, *([prepared] if prepared else [])], default=None)


def _person_eligibility(user, activity, work, at, missing):
    at = at or timezone.now()
    activity = (activity or "").strip()
    reasons = []
    evidence = {"user": user.pk, "activity": activity}
    if not user.is_active:
        reasons.append("The account is inactive.")
    candidates = Qualification.objects.filter(user=user, work=work, activity__iexact=activity)
    qualified = [q for q in candidates if qualification_valid(q, at)] if activity else []
    if qualified:
        evidence["qualification"] = max(qualified, key=lambda q: q.pk).pk
    else:
        reasons.append(missing.format(activity=activity or "activity"))
    return Finding(user.get_username(), not reasons, tuple(reasons), evidence)


def analyst_eligibility(user, activity, at=None):
    """Whether ``user`` may perform ``activity`` (a method code): an approved qualification to
    perform it, current at ``at``. A qualification to review does not count."""
    return _person_eligibility(
        user,
        activity,
        Qualification.Work.PERFORM,
        at,
        "No approved, current qualification for “{activity}”.",
    )


def reviewer_eligibility(user, activity, at=None):
    """Whether ``user`` may review results of ``activity`` (a method code) where its method
    version asks for qualified reviewers: an approved qualification to review it, current at
    ``at``. A qualification to perform the method does not count."""
    return _person_eligibility(
        user,
        activity,
        Qualification.Work.REVIEW,
        at,
        "No approved, current qualification to review “{activity}”.",
    )


AUTHORITY_MISSING = {
    Qualification.Work.RELEASE: "No approved, current qualification for release decisions in "
    "“{activity}”.",
    Qualification.Work.CERTIFY: "No approved, current qualification for issuing certificates "
    "in “{activity}”.",
}


def authority_eligibility(user, activity, work, at=None):
    """Whether ``user`` may sign a decision that a rule set reserves for people qualified for
    ``activity``: an approved, current qualification of that kind (``work`` release or certify).
    A qualification to perform or to review does not count, nor one kind for the other."""
    return _person_eligibility(user, activity, work, at, AUTHORITY_MISSING[work])


def check_use(*, analyst, activity, equipment=(), reagents=(), at=None):
    """All findings for one proposed piece of work; the work is allowed only if every one is ok."""
    at = at or timezone.now()
    findings = [analyst_eligibility(analyst, activity, at)]
    findings += equipment_findings(equipment, at)
    findings += [reagent_eligibility(item, at) for item in reagents]
    return findings


def unassessed_failures(equipment):
    """Failed calibrations recorded since the last signed return to service (or ever)."""
    returned = check_status.last_return(equipment)
    failures = equipment.calibrations.filter(outcome=Calibration.Outcome.FAIL)
    if returned is not None:
        failures = failures.filter(recorded_at__gt=returned)
    return failures.order_by("performed_at", "pk")


def affected_uses(equipment):
    """Combine the impact windows of every failure awaiting a signed assessment."""
    first = unassessed_failures(equipment).first()
    checks = check_status.failed_checks(equipment)
    if first is None and not checks:
        return ResourceUse.objects.none()
    starts = []
    if first:
        starts.append(
            equipment.calibrations.filter(
                outcome=Calibration.Outcome.PASS,
                state=Calibration.State.ACCEPTED,
                performed_at__lt=first.performed_at,
            )
            .order_by("-performed_at")
            .values_list("performed_at", flat=True)
            .first()
        )
    if checks:
        starts.append(check_status.affected_since(equipment, checks))
    uses = ResourceUse.objects.filter(equipment=equipment)
    if None not in starts:
        uses = uses.filter(used_at__gte=min(starts))
    return uses.order_by("used_at", "pk")


def equipment_queryset(today=None):
    """Equipment annotated with the latest deciding calibration and qualification status, so
    list filters and sorting run over the whole authorized queryset in SQL."""
    today = today or timezone.localdate()
    now = timezone.now()
    counted = Calibration.objects.filter(equipment=OuterRef("pk"), performed_at__lte=now).filter(
        Q(outcome=Calibration.Outcome.FAIL)
        | Q(state=Calibration.State.ACCEPTED, accepted_at__lte=now)
    )
    latest = counted.order_by("-performed_at", "-id")
    qualified = Qualification.objects.filter(
        equipment=OuterRef("pk"),
        state__in=[Qualification.State.APPROVED, Qualification.State.REVOKED],
        approved_at__lte=now,
        valid_from__lte=today,
        valid_until__gte=today,
    ).filter(Q(revoked_at__isnull=True) | Q(revoked_at__gt=now))
    return Equipment.objects.annotate(
        pending_work=Subquery(
            work_rechecks(now)
            .filter(
                equipment_id=OuterRef("pk"),
                passing_check__isnull=True,
                passing_calibration__isnull=True,
            )
            .values("kind")[:1]
        ),
        last_outcome=Subquery(latest.values("outcome")[:1]),
        last_due=Subquery(latest.values("due_date")[:1]),
        qualified=Exists(qualified),
        missing_check=Exists(
            check_status.current_plans(now).filter(
                equipment=OuterRef("pk"), blocks_use=True, due_on__lte=today
            )
        ),
    )


def equipment_status(equipment, today=None):
    """Display status from annotations: (label, tone, key). Agrees with equipment_eligibility."""
    today = today or timezone.localdate()
    if equipment.state != EQUIPMENT_STATES.IN_SERVICE:
        return "Out of service", "danger", "out_of_service"
    if equipment.last_outcome is None:
        return "Not calibrated", "warning", "unfit"
    if equipment.last_outcome == Calibration.Outcome.FAIL:
        return "Calibration failed", "danger", "unfit"
    if today > equipment.last_due:
        return "Calibration overdue", "danger", "overdue"
    if equipment.requires_qualification and not equipment.qualified:
        return "Not qualified", "warning", "unfit"
    if equipment.pending_work:
        return f"Check after {equipment.pending_work}", "warning", "check_required"
    if equipment.missing_check:
        return "Check required", "warning", "check_required"
    if (equipment.last_due - today).days <= DUE_SOON_DAYS:
        return "Due soon", "warning", "due_soon"
    return "Ready", "success", "ready"


def reagent_status(lot, today):
    """The lot's one status, (label, tone): awaiting release, released (expiring soon within
    ``DUE_SOON_DAYS`` of its last day of use), expired, used up, rejected, or failed in use (a
    released culture medium with a failed check of it in use in force). Expired follows from the
    last day of use; it is never set by hand. Agrees with ``reagent_filter``."""
    if lot.state == "rejected":
        return "Rejected", "danger"
    if lot.state == "received":
        return "Awaiting release", "progress"
    if lot.used_up_at is not None:
        return "Used up", "neutral"
    if lot.culture_medium:
        # Annotated by lists (``failed_in_use_exists``); read for a lot shown on its own.
        failed = getattr(lot, "failed_in_use", None)
        if failed is None:
            failed = failed_in_use_check(lot) is not None
        if failed:
            return "Failed in use", "danger"
    if lot.last_use_on < today:
        return "Expired", "danger"
    if (lot.last_use_on - today).days <= DUE_SOON_DAYS:
        return "Expiring soon", "warning"
    return "Released", "success"


def awaits_opening(lot, today=None):
    """A released lot with an in-use period whose opening is not recorded: it is not used until
    an analyst records the day it was opened."""
    today = today or timezone.localdate()
    return bool(lot.in_use_days) and (lot.opened_on is None or lot.opened_on > today)


def in_use(queryset=None):
    """Released lots not recorded as used up (whatever their dates)."""
    queryset = ReagentLot.objects.all() if queryset is None else queryset
    return queryset.filter(state=ReagentLot.State.RELEASED, used_up_at__isnull=True)


def with_stock(queryset):
    """The lots annotated with what is left in stock (``stock_left``) and the unit it is counted
    in (``stock_unit``), from their latest stock entry; both null while it is not counted."""
    latest = StockEntry.objects.filter(lot=OuterRef("pk")).order_by("-position")
    return queryset.annotate(
        stock_left=Subquery(latest.values("balance")[:1]),
        stock_unit=Subquery(latest.values("unit")[:1]),
    )


def low_in_stock(queryset):
    """The lots neither rejected nor used up whose stock is at or below their reminder level."""
    return (
        with_stock(queryset)
        .exclude(state=ReagentLot.State.REJECTED)
        .filter(
            used_up_at__isnull=True,
            stock_reminder__isnull=False,
            stock_left__lte=F("stock_reminder"),
        )
    )


def _failed_in_use():
    return Q(culture_medium=True) & Q(failed_in_use_exists())


def reagent_filter(queryset, key, today=None):
    """SQL equivalent of ``reagent_status`` labels, for server-side filtering: received,
    released (not expired), expiring (within ``DUE_SOON_DAYS``), expired, used_up, rejected;
    low_stock: at or below the lot's stock reminder level (``low_in_stock``); requalification:
    a requalification awaits approval; growth: a culture medium awaiting release that
    cannot be released for its growth promotion (``growth_refusal``); and in_use_failed: a
    released culture medium not used up with a failed check of it in use in force (shown as
    failed in use, whatever its dates)."""
    from datetime import timedelta

    today = today or timezone.localdate()
    match key:
        case "received" | "rejected":
            return queryset.filter(state=key)
        case "used_up":
            return queryset.filter(state=ReagentLot.State.RELEASED, used_up_at__isnull=False)
        case "released":
            return in_use(queryset).filter(last_use_on__gte=today).exclude(_failed_in_use())
        case "expiring":
            return (
                in_use(queryset)
                .filter(
                    last_use_on__gte=today,
                    last_use_on__lte=today + timedelta(days=DUE_SOON_DAYS),
                )
                .exclude(_failed_in_use())
            )
        case "expired":
            return in_use(queryset).filter(last_use_on__lt=today).exclude(_failed_in_use())
        case "in_use_failed":
            return in_use(queryset).filter(_failed_in_use())
        case "growth":
            return queryset.filter(culture_medium=True, state=ReagentLot.State.RECEIVED).exclude(
                Exists(
                    GrowthPromotionCheck.objects.filter(
                        lot=OuterRef("pk"), state=GrowthPromotionCheck.State.RECORDED, passed=True
                    ).filter(TESTS_GROWTH)
                )
                & ~Exists(
                    GrowthPromotionCheck.objects.filter(
                        lot=OuterRef("pk"), state=GrowthPromotionCheck.State.RECORDED, passed=False
                    )
                )
            )
        case "low_stock":
            return low_in_stock(queryset)
        case "requalification":
            return queryset.filter(
                Exists(
                    Requalification.objects.filter(
                        lot=OuterRef("pk"), state=Requalification.State.PROPOSED
                    )
                )
            )
    return queryset


def equipment_filter(queryset, key, today=None):
    """SQL equivalent of equipment_status keys, for server-side filtering."""
    from datetime import timedelta

    today = today or timezone.localdate()
    in_service = Q(state=EQUIPMENT_STATES.IN_SERVICE)
    passing = Q(last_outcome=Calibration.Outcome.PASS)
    fit_q = Q(requires_qualification=False) | Q(qualified=True)
    if key == "check_required":
        return queryset.filter(
            in_service,
            passing,
            fit_q,
            Q(missing_check=True) | Q(pending_work__isnull=False),
            last_due__gte=today,
        )
    if key == "out_of_service":
        return queryset.exclude(in_service)
    if key == "overdue":
        return queryset.filter(in_service, passing, last_due__lt=today)
    if key == "due_soon":
        return queryset.filter(
            in_service,
            passing,
            fit_q,
            missing_check=False,
            pending_work__isnull=True,
            last_due__gte=today,
            last_due__lte=today + timedelta(days=DUE_SOON_DAYS),
        )
    if key == "ready":
        return queryset.filter(
            in_service,
            passing,
            fit_q,
            missing_check=False,
            pending_work__isnull=True,
            last_due__gt=today + timedelta(days=DUE_SOON_DAYS),
        )
    if key == "unfit":
        return queryset.filter(in_service).filter(
            Q(last_outcome__isnull=True)
            | Q(last_outcome=Calibration.Outcome.FAIL)
            | (passing & Q(last_due__gte=today) & ~fit_q)
        )
    return queryset


def users_with_roles():
    return get_user_model().objects.filter(is_active=True).order_by("username")
