"""Laboratory-operations transitions. Every mutation authorizes on the server, locks and rechecks
current state, and commits state, attributed audit event (and signature when signed) together.

Independence: the person who recorded evidence, the person it is about, and the signer must be
different individuals, whatever roles they hold.

Lock order: every unsigned write locks its actor's account first (`lock_account`), as signing
does; then records, with reagent lineages newest first, as releasing a lot does.
"""

import datetime

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, transaction
from django.db.models import Q, prefetch_related_objects
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from catalog.units import plain
from core.audit import record_event, snapshot
from core.services import require_role, sign_transition

from . import check_status, growth, stock, suitability
from .eligibility import (
    AUTHORITY_MISSING,
    affected_uses,
    authority_eligibility,
    awaits_opening,
    awaits_standardization,
    check_use,
    equipment_queryset,
    equipment_status,
    failed_in_use_check,
    failed_in_use_exists,
    first_use,
    growth_checks_in_force,
    growth_refusal,
    last_day_at,
    latest_calibration,
    qualification_valid,
    reagent_fitness,
    reagent_lineage,
    reagent_status,
    reviewer_eligibility,
    standardization_at,
    unassessed_failures,
)
from .models import (
    COMPONENTS_MAX,
    IN_USE_DAYS_MAX,
    Calibration,
    DeviceConnection,
    Equipment,
    GrowthPromotionCheck,
    PreparationComponent,
    Qualification,
    ReagentCertificate,
    ReagentLot,
    Requalification,
    ResourceUse,
    Standardization,
    StockEntry,
    StockItem,
    TrainingRecord,
)

RECORDERS = ("analyst", "quality")
ANY_SCIENTIFIC = ("analyst", "reviewer", "quality")
# Release decisions and certificates are signed by the quality role; a qualification for them is
# recorded only for a person who holds it.
AUTHORIZING_ROLE = "quality"
AUTHORITY_ROLE_NEEDED = {
    Qualification.Work.RELEASE: "Release decisions are signed with the quality role: choose a "
    "person who holds it.",
    Qualification.Work.CERTIFY: "Certificates are issued with the quality role: choose a person "
    "who holds it.",
}


class UseBlocked(ValidationError):
    """Raised when eligibility gates refuse work; carries the findings."""

    def __init__(self, findings):
        self.findings = findings
        messages = [f"{f.subject}: {reason}" for f in findings if not f.ok for reason in f.reasons]
        super().__init__(messages)


def lock_account(actor):
    """Lock the actor's account row first in every unsigned write, FOR NO KEY UPDATE.

    Signing locks the signer's account (FOR UPDATE) before any record, and this lock conflicts
    with it, so the same person's write and signature serialize before either holds a record.
    It does not conflict with the FOR KEY SHARE that foreign-key checks on the account take at
    commit, so rows referencing the account never wait on it.
    """
    get_user_model().objects.select_for_update(no_key=True).get(pk=actor.pk)


def _lock(model, obj):
    return model.objects.select_for_update().get(pk=obj.pk)


def _lock_lineage(reagents):
    """Lock the reagents and every lot they were prepared from, at any depth, newest first, so a
    rejection of any of them serializes with use and release. A solution is recorded after the
    lots it is prepared from, so its id is higher than theirs and releasing a lot (it, then its
    sources) follows the same order. Accepts lots or plain ids."""
    ids, frontier = set(), {getattr(r, "pk", r) for r in reagents}
    while frontier:
        ids |= frontier
        frontier = (
            set(
                PreparationComponent.objects.filter(solution_id__in=frontier)
                .values_list("source_id", flat=True)
                .distinct()
            )
            - ids
        )
    list(ReagentLot.objects.select_for_update(of=("self",)).filter(pk__in=ids).order_by("-pk"))


def _bump(obj, **changes):
    for name, value in changes.items():
        setattr(obj, name, value)
    obj.revision += 1
    obj.full_clean()
    obj.save()
    return obj


# --- Equipment -------------------------------------------------------------------------------


@transaction.atomic
def register_equipment(*, actor, reason, **values):
    require_role(actor, *RECORDERS)
    if any(values.get(key) for key in ("manufacturer", "model", "serial_number")):
        raise ValidationError("Quality records the equipment identity after registration.")
    lock_account(actor)
    equipment = Equipment(created_by=actor, **values)
    equipment.full_clean()
    equipment.save()
    record_event(
        actor=actor,
        action="equipment.registered",
        obj=equipment,
        after=snapshot(equipment),
        reason=reason,
    )
    return equipment


def _set_state(equipment, actor, state, action, reason):
    before = snapshot(equipment)
    _bump(
        equipment,
        state=state,
        status_changed_by=actor,
        status_changed_at=timezone.now(),
    )
    record_event(
        actor=actor,
        action=action,
        obj=equipment,
        before=before,
        after=snapshot(equipment),
        reason=reason,
    )


@transaction.atomic
def take_out_of_service(*, actor, equipment, reason):
    """Protective, so any scientific role may do it; returning to service needs a signature."""
    require_role(actor, *ANY_SCIENTIFIC)
    if not reason.strip():
        raise ValidationError("State why the equipment is unfit for use.")
    lock_account(actor)
    equipment = _lock(Equipment, equipment)
    if equipment.state == Equipment.State.OUT_OF_SERVICE:
        raise ValidationError("Equipment is already out of service.")
    _set_state(equipment, actor, Equipment.State.OUT_OF_SERVICE, "equipment.out_of_service", reason)
    return equipment


def impact_scope(equipment):
    """(affected use ids, unassessed failed calibration ids) a return to service assesses."""
    uses = list(affected_uses(equipment).values_list("pk", flat=True))
    failures = list(unassessed_failures(equipment).values_list("pk", flat=True))
    return uses, failures


@sensitive_variables()
def return_to_service(
    *,
    actor,
    pin,
    equipment,
    expected_revision,
    impact_assessment,
    assessed=None,
    assessed_checks=None,
):
    # `assessed` is the scope shown to the signer when the page opened (read now if not given).
    # It is rechecked under the equipment lock before signing: a failure recorded meanwhile
    # does not change the equipment revision, and recording a use locks the same equipment row.
    assessed = (
        impact_scope(equipment) if assessed is None else (list(assessed[0]), list(assessed[1]))
    )

    if assessed_checks is None:
        assessed_checks = [name for name, _, _ in check_status.failed_checks(equipment)]

    def apply(locked):
        if locked.state != Equipment.State.OUT_OF_SERVICE:
            raise ValidationError("Equipment is already in service.")
        if locked.status_changed_by_id == actor.pk:
            raise PermissionDenied(
                "The person who removed equipment from service cannot return it."
            )
        checks = check_status.failed_checks(locked)
        if any(who == actor.pk for _, _, who in checks):
            raise PermissionDenied("You cannot assess your own failed instrument check.")
        if impact_scope(locked) != assessed or [name for name, _, _ in checks] != assessed_checks:
            raise ValidationError(
                "Recorded uses or failures changed while you assessed them. Reload and reassess."
            )
        now = timezone.now()
        latest = latest_calibration(locked, now)
        if latest is None or latest.outcome != Calibration.Outcome.PASS:
            raise ValidationError(
                "A passing calibration after any failure must be independently accepted first."
            )
        if latest.due_date < timezone.localdate():
            raise ValidationError("The latest accepted calibration has expired.")
        if locked.requires_qualification and not any(
            qualification_valid(q, now) for q in locked.qualifications.all()
        ):
            raise ValidationError("Approved, current qualification evidence is required.")
        locked.state = Equipment.State.IN_SERVICE
        locked.status_changed_by = actor
        locked.status_changed_at = now

    uses, failures = assessed
    if not impact_assessment.strip():
        raise ValidationError("Give an impact assessment.")
    reason = (
        f"{impact_assessment.strip()}\n"
        f"Failed instrument checks assessed: {assessed_checks or 'none'}\n"
        f"Failed calibrations assessed: {failures or 'none'}\n"
        f"Affected uses assessed: {uses or 'none'}"
    )
    return sign_transition(
        actor=actor,
        pin=pin,
        obj=equipment,
        expected_revision=expected_revision,
        meaning="approved",
        reason=reason,
        permission="quality",
        apply=apply,
    )


# --- Data connections ------------------------------------------------------------------------

CONNECTION_CHANGED = (
    "The data connection of this equipment changed while you were editing. Reload the page and "
    "check the current connection."
)


def _current_connection(equipment):
    return (
        DeviceConnection.objects.select_for_update()
        .filter(equipment=equipment, ended_at__isnull=True)
        .first()
    )


def _connection_record(connection):
    return {"connection": connection.pk, **snapshot(connection)}


def _end(connection, actor):
    before = _connection_record(connection)
    _bump(connection, ended_at=timezone.now(), ended_by=actor)
    return before


@transaction.atomic
def set_connection(*, actor, equipment, reason, replacing, **values):
    """Record how readings are taken from ``equipment``; ends its current connection.

    ``replacing`` is the id of the connection the person saw as current (None when there was
    none): a connection set or ended meanwhile refuses the change.
    """
    require_role(actor, "quality")
    if not reason.strip():
        raise ValidationError("State why the data connection is set.")
    lock_account(actor)
    equipment = _lock(Equipment, equipment)
    current = _current_connection(equipment)
    if (current.pk if current else None) != replacing:
        raise ValidationError(CONNECTION_CHANGED)
    before = _end(current, actor) if current else None
    connection = DeviceConnection(equipment=equipment, recorded_by=actor, **values)
    connection.full_clean()
    connection.save()
    record_event(
        actor=actor,
        action="equipment.connection_set",
        obj=equipment,
        before=before,
        after=_connection_record(connection),
        reason=reason,
    )
    return connection


@transaction.atomic
def end_connection(*, actor, equipment, reason, connection_id):
    """End the current data connection: no further reading is taken or recorded through it."""
    require_role(actor, "quality")
    if not reason.strip():
        raise ValidationError("State why the data connection ends.")
    lock_account(actor)
    equipment = _lock(Equipment, equipment)
    current = _current_connection(equipment)
    if current is None or current.pk != connection_id:
        raise ValidationError(CONNECTION_CHANGED)
    before = _end(current, actor)
    record_event(
        actor=actor,
        action="equipment.connection_ended",
        obj=equipment,
        before=before,
        after=_connection_record(current),
        reason=reason,
    )
    return current


def current_connections(equipment_ids=None):
    """{equipment id: current DeviceConnection}, for the given equipment or all of it. Reads
    without locking; recording a reading rechecks under the equipment locks."""
    query = DeviceConnection.objects.filter(ended_at__isnull=True).select_related("equipment")
    if equipment_ids is not None:
        query = query.filter(equipment_id__in=list(equipment_ids))
    return {c.equipment_id: c for c in query}


# --- Calibration -----------------------------------------------------------------------------


@transaction.atomic
def record_calibration(*, actor, equipment, reason, **values):
    require_role(actor, *RECORDERS)
    lock_account(actor)
    equipment = _lock(Equipment, equipment)
    calibration = Calibration(equipment=equipment, recorded_by=actor, **values)
    if calibration.performed_at and calibration.performed_at > timezone.now():
        raise ValidationError("A calibration cannot be performed in the future.")
    calibration.full_clean()
    calibration.save()
    record_event(
        actor=actor,
        action="calibration.recorded",
        obj=calibration,
        after=snapshot(calibration),
        reason=reason,
    )
    if calibration.outcome == Calibration.Outcome.FAIL:
        if equipment.state == Equipment.State.IN_SERVICE:
            _set_state(
                equipment,
                actor,
                Equipment.State.OUT_OF_SERVICE,
                "equipment.out_of_service",
                f"Failed calibration {calibration.pk}: prior results need impact assessment.",
            )
    return calibration


def accept_calibration(*, actor, pin, calibration, expected_revision, reason):
    def prepare():
        # Calibration acceptance can lift a work hold. Use the same lock order as
        # recording work, taking a check and using this equipment.
        Equipment.objects.select_for_update(of=("self",)).get(calibrations=calibration)

    def apply(locked):
        if locked.state != Calibration.State.RECORDED:
            raise ValidationError("This calibration has already been accepted.")
        if locked.recorded_by_id == actor.pk:
            raise PermissionDenied("You cannot accept a calibration you recorded.")
        locked.state = Calibration.State.ACCEPTED
        locked.accepted_at = timezone.now()

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=calibration,
        expected_revision=expected_revision,
        meaning="reviewed",
        reason=reason,
        permission="reviewer",
        prepare=prepare,
        apply=apply,
    )


# --- Training --------------------------------------------------------------------------------


@transaction.atomic
def record_training(*, actor, reason, trainee, **values):
    """Record a person's training. It is evidence only: nobody is qualified by it, and the
    trainee acknowledges it with a signature before a qualification can rely on it."""
    require_role(actor, *ANY_SCIENTIFIC)
    if trainee.pk == actor.pk:
        raise PermissionDenied("You cannot record your own training.")
    if not trainee.is_active:
        raise ValidationError("The trainee's account is inactive.")
    if not trainee.groups.filter(name__in=ANY_SCIENTIFIC).exists():
        # Only an analyst, a reviewer or a quality person can sign the acknowledgement.
        raise ValidationError(
            "The trainee needs the analyst, reviewer or quality role to acknowledge training."
        )
    if values.get("completed_on") and values["completed_on"] > timezone.localdate():
        raise ValidationError({"completed_on": "Training cannot be completed in the future."})
    lock_account(actor)
    training = TrainingRecord(trainee=trainee, recorded_by=actor, **values)
    training.full_clean()
    training.save()
    record_event(
        actor=actor,
        action="training.recorded",
        obj=training,
        after=snapshot(training),
        reason=reason,
    )
    return training


def acknowledge_training(*, actor, pin, training, expected_revision, reason):
    """The trainee confirms, with their signature, that the record of their training is
    right. Only the trainee can; whoever recorded it is someone else."""

    def apply(locked):
        if locked.trainee_id != actor.pk:
            raise PermissionDenied("Only the trainee can acknowledge this training record.")
        if locked.state != TrainingRecord.State.RECORDED:
            raise ValidationError("This training record is already acknowledged.")
        locked.state = TrainingRecord.State.ACKNOWLEDGED
        locked.acknowledged_at = timezone.now()

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=training,
        expected_revision=expected_revision,
        meaning="acknowledged",
        reason=reason,
        permission=ANY_SCIENTIFIC,
        apply=apply,
    )


TRAINING_RECORDER_APPROVES = (
    "You recorded training this qualification relies on; another quality person approves it."
)


def training_refusal(training, user, activity):
    """Why ``training`` cannot support a qualification of ``user`` for ``activity``, or None."""
    if training.trainee_id != getattr(user, "pk", None):
        return f"{training.identifier} is the training of another person."
    if training.activity.strip().casefold() != (activity or "").strip().casefold():
        return f"{training.identifier} is training in “{training.activity}”, not this activity."
    if training.state != TrainingRecord.State.ACKNOWLEDGED:
        return f"{training.identifier} is not acknowledged by the trainee yet."
    if training.outcome == TrainingRecord.Outcome.NOT_YET_COMPETENT:
        return f"{training.identifier} found the trainee not yet competent."
    return None


def _training_of(qualification):
    """The training records a qualification relies on, locked, in id order."""
    ids = qualification.training or []
    found = list(TrainingRecord.objects.select_for_update().filter(pk__in=ids).order_by("pk"))
    if len(found) != len(set(ids)):
        raise ValidationError("A training record this evidence relies on does not exist.")
    return found


# --- Qualification ---------------------------------------------------------------------------


@transaction.atomic
def record_qualification(*, actor, reason, user=None, equipment=None, training=(), **values):
    require_role(actor, *ANY_SCIENTIFIC)
    if user is not None and user.pk == actor.pk:
        raise PermissionDenied("You cannot record qualification evidence for yourself.")
    if user is not None:
        from workspaces.access import laboratory_users

        if not user.is_active:
            raise ValidationError("The qualified person's account is inactive.")
        if not laboratory_users().filter(pk=user.pk, is_active=True).exists():
            raise ValidationError({"user": "Choose an active person assigned to this laboratory."})
    if equipment is not None and (training or values.get("work", "perform") != "perform"):
        raise ValidationError(
            "An instrument is qualified for its use; it has no training and reviews nothing."
        )
    if (
        user is not None
        and values.get("work") in AUTHORITY_MISSING
        and not user.groups.filter(name=AUTHORIZING_ROLE).exists()
    ):
        raise ValidationError({"user": AUTHORITY_ROLE_NEEDED[values["work"]]})
    lock_account(actor)
    ids = sorted({item.pk for item in training})
    records = list(TrainingRecord.objects.filter(pk__in=ids).order_by("pk"))
    if len(records) != len(ids):
        raise ValidationError({"training": "A selected training record does not exist."})
    refusals = [
        refusal
        for item in records
        if (refusal := training_refusal(item, user, values.get("activity")))
    ]
    if refusals:
        raise ValidationError({"training": refusals})
    qualification = Qualification(
        user=user, equipment=equipment, recorded_by=actor, training=ids, **values
    )
    qualification.full_clean()
    qualification.save()
    record_event(
        actor=actor,
        action="qualification.recorded",
        obj=qualification,
        after=snapshot(qualification),
        reason=reason,
    )
    return qualification


def approve_qualification(*, actor, pin, qualification, expected_revision, reason):
    def apply(locked):
        if locked.state != Qualification.State.RECORDED:
            raise ValidationError("Only recorded qualifications can be approved.")
        if actor.pk in (locked.recorded_by_id, locked.user_id):
            raise PermissionDenied(
                "The recorder and the qualified person cannot approve this qualification."
            )
        if locked.valid_until < timezone.localdate():
            raise ValidationError("The qualification has already expired.")
        training = _training_of(locked)
        if any(item.recorded_by_id == actor.pk for item in training):
            raise PermissionDenied(TRAINING_RECORDER_APPROVES)
        refusals = [
            refusal
            for item in training
            if (refusal := training_refusal(item, locked.user, locked.activity))
        ]
        if refusals:
            raise ValidationError(refusals)
        locked.state = Qualification.State.APPROVED
        locked.approved_at = timezone.now()

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=qualification,
        expected_revision=expected_revision,
        meaning="approved",
        reason=reason,
        permission="quality",
        apply=apply,
    )


def revoke_qualification(*, actor, pin, qualification, expected_revision, reason):
    def apply(locked):
        if locked.state != Qualification.State.APPROVED:
            raise ValidationError("Only approved qualifications can be revoked.")
        if locked.user_id == actor.pk:
            raise PermissionDenied("You cannot revoke your own qualification.")
        locked.state = Qualification.State.REVOKED
        locked.revoked_at = timezone.now()

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=qualification,
        expected_revision=expected_revision,
        meaning="revoked",
        reason=reason,
        permission="quality",
        apply=apply,
    )


def review_finding(*, actor, activity, lock=False):
    """Whether ``actor`` holds an approved, current qualification to review results of
    ``activity`` (a method code). With ``lock``, inside the review's transaction (which has
    locked the reviewer's account), those qualifications are locked before they are read, so a
    revocation signed meanwhile waits for the review to commit, or the review sees it."""
    if lock:
        if not connection.in_atomic_block:
            raise RuntimeError("The reviewer check must run in the review's transaction.")
        list(
            Qualification.objects.select_for_update()
            .filter(user=actor, work=Qualification.Work.REVIEW, activity__iexact=activity.strip())
            .order_by("pk")
        )
    return reviewer_eligibility(actor, activity)


def authority_finding(*, actor, activity, work, lock=False):
    """Whether ``actor`` holds an approved, current qualification of kind ``work`` (release or
    certify) for ``activity``, the activity a rule set names for the decisions it reserves. With
    ``lock``, inside the decision's transaction (which has locked the signer's account and the
    record signed), those qualifications are locked before they are read, so a revocation signed
    meanwhile waits for the decision to commit, or the decision sees it."""
    if work not in AUTHORITY_MISSING:
        raise ValueError(f"Not a qualification for authorizing a decision: {work}")
    if lock:
        if not connection.in_atomic_block:
            raise RuntimeError("The authorization check must run in the decision's transaction.")
        list(
            Qualification.objects.select_for_update()
            .filter(user=actor, work=work, activity__iexact=activity.strip())
            .order_by("pk")
        )
    return authority_eligibility(actor, activity, work)


# --- Reagents and standards ------------------------------------------------------------------


@transaction.atomic
def receive_reagent(*, actor, reason, **values):
    """Record a reagent or reference standard lot received.

    It names its supplier from the register, whose name is kept with it, states its storage
    condition and may have an in-use period after opening. A prepared solution is recorded with
    the lots it was made from (``prepare_solution``)."""
    require_role(actor, *RECORDERS)
    if values["kind"] == ReagentLot.Kind.PREPARED:
        raise ValidationError("Record a prepared solution with the lots it was prepared from.")
    quantity, unit = _first_stock(values, "received")
    values.pop("supplier", None)
    registered = values.get("registered_supplier")
    values["storage_condition"] = (values.get("storage_condition") or "").strip()
    if not values["storage_condition"]:
        raise ValidationError("State the lot's storage condition.")
    if values["received_on"] > timezone.localdate():
        raise ValidationError("Receipt or preparation cannot be dated in the future.")
    if registered is None:
        raise ValidationError("Choose the lot's supplier from the supplier register.")
    if values.get("culture_medium") and values["kind"] != ReagentLot.Kind.REAGENT:
        raise ValidationError("A reference standard is not a culture medium.")
    lock_account(actor)
    values["item"] = _lot_item(values.get("item"), values["kind"], unit)
    values["supplier"] = registered.name
    reagent = ReagentLot(recorded_by=actor, **values)
    reagent.full_clean()
    reagent.save()
    reagent.refresh_from_db(fields=["last_use_on"])
    entry = (
        _append_stock(reagent, actor, StockEntry.Kind.RECEIVED, quantity, unit=unit)
        if quantity is not None
        else None
    )
    record_event(
        actor=actor,
        action="reagent.received",
        obj=reagent,
        after={**_lot_snapshot(reagent), **_stock_record(entry)},
        reason=reason,
    )
    return reagent


def preparation_moment(prepared_on):
    """The moment a preparation dated ``prepared_on`` is checked for: now when it is dated
    today, otherwise the end of that day."""
    if prepared_on >= timezone.localdate():
        return timezone.now()
    zone = timezone.get_current_timezone()
    end = datetime.datetime.combine(prepared_on + datetime.timedelta(days=1), datetime.time.min)
    return timezone.make_aware(end, zone) - datetime.timedelta(microseconds=1)


def _components(components):
    """The lots used, as ``[(lot id, quantity, unit)]`` in the order given: at least one, at
    most ``COMPONENTS_MAX``, each lot once, each with a quantity above zero and its unit."""
    rows = []
    for item in components or ():
        lot, quantity, unit = item["lot"], item["quantity"], (item.get("unit") or "").strip()
        if quantity is None or quantity <= 0:
            raise ValidationError("Give the quantity taken of each lot, above zero.")
        if not unit:
            raise ValidationError("Give the unit of the quantity taken of each lot.")
        rows.append((getattr(lot, "pk", lot), quantity, unit))
    if not rows:
        raise ValidationError("List the lots the solution was prepared from.")
    if len(rows) > COMPONENTS_MAX:
        raise ValidationError(f"A preparation lists at most {COMPONENTS_MAX} lots.")
    if len({pk for pk, _, _ in rows}) != len(rows):
        raise ValidationError("List each lot once, with the whole quantity taken of it.")
    return rows


def component_refusal(lot, prepared_on, at):
    """Why ``lot`` may not be listed in a solution prepared on ``prepared_on`` (checked for the
    moment ``at``): it is rejected or used up now, was opened after that day, or was not fit
    for use that day (``reagent_fitness``). Empty when it may."""
    if lot.state == ReagentLot.State.REJECTED:
        return f"Lot {lot.identifier} was rejected."
    if lot.used_up_at is not None:
        return f"Lot {lot.identifier} is recorded as used up: no solution is prepared from it."
    if lot.opened_on is not None and prepared_on < lot.opened_on:
        return (
            f"Lot {lot.identifier} was opened on {lot.opened_on.isoformat()}: a solution is "
            "not prepared from it before."
        )
    reasons, rejected = reagent_fitness(lot, at)
    reasons += [f"Lot {other.identifier} it was prepared from was rejected." for other in rejected]
    if reasons:
        return (
            f"Lot {lot.identifier} was not fit for use on {prepared_on.isoformat()}: "
            + " ".join(reasons)
        )
    return ""


def calculated_last_day(prepared_on, period_days, lots, at=None):
    """The latest last day of use a solution can have: the earliest of its components' last
    days of use in force at ``at`` (the moment the preparation is checked for) and the last day
    of its own period, the preparation day being the first. Returns ``(day, what sets it)``."""
    at = at or preparation_moment(prepared_on)
    own = prepared_on + datetime.timedelta(days=period_days - 1)
    day, why = own, f"the end of its {period_days}-day period from preparation"
    for lot in lots:
        last = last_day_at(lot, at).day
        if last < day:
            day, why = last, f"the last day of use of lot {lot.identifier}"
    return day, why


@transaction.atomic
def prepare_solution(
    *,
    actor,
    reason,
    components,
    received_on,
    period_days,
    expiry_date=None,
    storage_condition="",
    **values,
):
    """Record a solution prepared from one or more released lots, each with the quantity taken.

    Every lot listed is fit for use on the day of preparation (``component_refusal``). The
    solution's last day of use is the earliest of its components' last days of use and the end
    of its own period from preparation (``calculated_last_day``); the analyst may set an
    earlier day, never a later one. Each component keeps its last day of use at preparation. A
    volumetric solution is then used only once its standardization is recorded. The solution
    awaits release like any lot."""
    require_role(actor, *RECORDERS)
    prepared_quantity, prepared_unit = _first_stock(values, "prepared")
    for field in ("registered_supplier", "supplier", "in_use_days", "parent"):
        if values.pop(field, None):
            raise ValidationError(
                "A prepared solution has no supplier and no in-use period: its last day of use "
                "comes from the lots it was prepared from and its period from preparation."
            )
    storage_condition = (storage_condition or "").strip()
    if not storage_condition:
        raise ValidationError("State the solution's storage condition.")
    today = timezone.localdate()
    if received_on > today:
        raise ValidationError("A preparation cannot be dated in the future.")
    if period_days is None or not 1 <= period_days <= IN_USE_DAYS_MAX:
        raise ValidationError(
            f"Give the solution's period from preparation, from 1 to {IN_USE_DAYS_MAX} days."
        )
    if values.get("culture_medium") and values.get("volumetric"):
        raise ValidationError("A volumetric solution is not a culture medium.")
    rows = _components(components)
    lock_account(actor)
    ids = [pk for pk, _, _ in rows]
    _lock_lineage(ids)
    lots = {
        lot.pk: lot
        for lot in ReagentLot.objects.select_for_update(of=("self",))
        .filter(pk__in=ids)
        .order_by("-pk")
    }
    if len(lots) != len(ids):
        raise ValidationError("A selected lot does not exist.")
    # After the lots, as a lot's stock item is changed (lot, then item).
    values["item"] = _lot_item(values.get("item"), ReagentLot.Kind.PREPARED, prepared_unit)
    at = preparation_moment(received_on)
    refusals = [component_refusal(lots[pk], received_on, at) for pk in ids]
    if any(refusals):
        raise ValidationError([refusal for refusal in refusals if refusal])
    taken = _stock_taken(lots, rows, received_on)
    latest, why = calculated_last_day(received_on, period_days, [lots[pk] for pk in ids], at)
    if expiry_date is None:
        expiry_date = latest
    elif expiry_date > latest:
        raise ValidationError(
            "A prepared solution cannot outlive the lots it was prepared from or its own "
            f"period: its last day of use is at most {latest.isoformat()}, {why}. Leave the "
            "day empty or choose an earlier one."
        )
    elif expiry_date < received_on:
        raise ValidationError("The last day of use cannot be before the preparation day.")
    solution = ReagentLot(
        kind=ReagentLot.Kind.PREPARED,
        recorded_by=actor,
        received_on=received_on,
        expiry_date=expiry_date,
        period_days=period_days,
        storage_condition=storage_condition,
        supplier="",
        **{key: value for key, value in values.items() if key != "kind"},
    )
    solution.full_clean()
    solution.save()
    solution.refresh_from_db(fields=["last_use_on"])
    made = []
    for position, (pk, quantity, unit) in enumerate(rows, start=1):
        source = lots[pk]
        standardization = standardization_at(source, at) if source.volumetric else None
        component = PreparationComponent(
            solution=solution,
            source=source,
            position=position,
            quantity=quantity,
            unit=unit,
            source_last_use_on=last_day_at(source, at).day,
            source_factor=standardization.factor if standardization else None,
            source_standardized_on=standardization.standardized_on if standardization else None,
        )
        try:
            component.full_clean(exclude=["solution", "source"])
        except ValidationError as exc:
            raise ValidationError(
                f"Lot {source.identifier}: the quantity taken has at most 10 digits before the "
                "decimal point and 6 after it."
            ) from exc
        component.save()
        made.append(component)
    prepared = (
        _append_stock(
            solution, actor, StockEntry.Kind.PREPARED, prepared_quantity, unit=prepared_unit
        )
        if prepared_quantity is not None
        else None
    )
    entries = {
        component.source_id: _append_stock(
            lots[component.source_id],
            actor,
            StockEntry.Kind.TAKEN,
            -taken[component.source_id],
            component=component,
            entered=(component.quantity, component.unit),
        )
        for component in made
        if component.source_id in taken
    }
    record_event(
        actor=actor,
        action="reagent.prepared",
        obj=solution,
        after={
            **_lot_snapshot(solution),
            "components": [
                {
                    "lot": component.source_id,
                    "identifier": lots[component.source_id].identifier,
                    "quantity": str(component.quantity),
                    "unit": component.unit,
                    "last_use_on": component.source_last_use_on.isoformat(),
                    **(
                        {
                            "stock_taken": plain(-entries[component.source_id].change),
                            "stock_left": plain(entries[component.source_id].balance),
                            "stock_unit": entries[component.source_id].unit,
                        }
                        if component.source_id in entries
                        else {}
                    ),
                    **(
                        {
                            "factor": str(component.source_factor),
                            "standardized_on": component.source_standardized_on.isoformat(),
                        }
                        if component.source_factor is not None
                        else {}
                    ),
                }
                for component in made
            ],
            "calculated_last_use_on": latest.isoformat(),
            **_stock_record(prepared),
        },
        reason=reason,
    )
    for source_id, entry in entries.items():
        _settle(
            lots[source_id],
            actor,
            entry,
            f"Nothing is left after the preparation of {solution.identifier}.",
        )
    return solution


@transaction.atomic
def record_standardization(*, actor, reagent, standardized_on, factor, note, expected_revision):
    """Record a standardization of a volumetric solution with the factor found: from the moment
    it is recorded the solution may be used (if otherwise fit), and each use keeps the factor
    that holds. A standardization is not dated before the preparation, after today or the
    solution's last day of use, before its last use (a use or a preparation from it), or before
    the latest one already recorded. Whoever records one does not release the solution."""
    require_role(actor, *RECORDERS)
    note = (note or "").strip()
    if not note:
        raise ValidationError("Say how the solution was standardized.")
    if factor is None or factor <= 0:
        raise ValidationError("The factor is above zero.")
    lock_account(actor)
    lot = _lock(ReagentLot, reagent)
    if lot.revision != expected_revision:
        raise ValidationError("This lot changed since you opened it. Review it and try again.")
    if not lot.volumetric:
        raise ValidationError("Only a volumetric solution is standardized.")
    if lot.state == ReagentLot.State.REJECTED or lot.used_up_at is not None:
        raise ValidationError("A rejected or used-up solution is not standardized.")
    if standardized_on > timezone.localdate():
        raise ValidationError("A standardization cannot be dated in the future.")
    if standardized_on < lot.received_on:
        raise ValidationError(
            f"The solution was prepared on {lot.received_on.isoformat()}: it was not "
            "standardized before."
        )
    if standardized_on > lot.last_use_on:
        raise ValidationError(
            f"The solution's last day of use is {lot.last_use_on.isoformat()}: it is not "
            "standardized after that day."
        )
    last_used = _last_use_day(lot)
    if last_used is not None and standardized_on < last_used:
        raise ValidationError(
            f"The solution was last used on {last_used.isoformat()}: a standardization is not "
            "dated before its last use."
        )
    latest = lot.standardizations.order_by("-standardized_on").first()
    if latest is not None and standardized_on < latest.standardized_on:
        raise ValidationError(
            "Standardizations are recorded in order: the latest is dated "
            f"{latest.standardized_on.isoformat()}."
        )
    standardization = Standardization(
        lot=lot,
        standardized_on=standardized_on,
        factor=factor,
        note=note,
        recorded_by=actor,
    )
    standardization.full_clean()
    standardization.save()
    _bump(lot)
    record_event(
        actor=actor,
        action="reagent.standardized",
        obj=lot,
        after={
            "standardization": standardization.pk,
            "standardized_on": standardized_on.isoformat(),
            "factor": str(standardization.factor),
            "note": note,
        },
        reason=note,
    )
    return standardization


def _lot_snapshot(lot):
    """The lot's fields for the audit trail, with its last day of use (computed by the
    database, so not an editable field)."""
    return {**snapshot(lot), "last_use_on": lot.last_use_on.isoformat()}


def _last_use_day(lot):
    """The latest day the lot was used: a recorded use, a quantity of it recorded as used or a
    solution prepared from it."""
    days = [
        timezone.localdate(moment)
        for moment in [
            *lot.uses.order_by("-used_at").values_list("used_at", flat=True)[:1],
            *_stock_uses(lot).order_by("-recorded_at").values_list("recorded_at", flat=True)[:1],
        ]
    ] + list(
        ReagentLot.objects.filter(components__source=lot)
        .order_by("-received_on")
        .values_list("received_on", flat=True)[:1]
    )
    return max(days, default=None)


def _first_use_day(lot):
    """The earliest day the lot was used: a recorded use, a quantity of it recorded as used or a
    solution prepared from it."""
    days = [
        timezone.localdate(moment)
        for moment in [
            *lot.uses.order_by("used_at").values_list("used_at", flat=True)[:1],
            *_stock_uses(lot).order_by("recorded_at").values_list("recorded_at", flat=True)[:1],
        ]
    ] + list(
        ReagentLot.objects.filter(components__source=lot)
        .order_by("received_on")
        .values_list("received_on", flat=True)[:1]
    )
    return min(days, default=None)


@transaction.atomic
def open_reagent(*, actor, reagent, opened_on, expected_revision, note=""):
    """Record the day a purchased lot was opened, once. Where the lot has an in-use period its
    last day of use becomes the earlier of the expiry date and the period's last day, the
    opening day counting as the first; a lot with one is not used before this is recorded."""
    require_role(actor, *RECORDERS)
    lock_account(actor)
    lot = _lock(ReagentLot, reagent)
    if lot.revision != expected_revision:
        raise ValidationError("This lot changed since you opened it. Review it and try again.")
    if lot.kind == ReagentLot.Kind.PREPARED:
        raise ValidationError(
            "A prepared solution is not opened: its preparation and expiry dates are its dates."
        )
    if lot.state == ReagentLot.State.REJECTED:
        raise ValidationError("A rejected lot is not opened.")
    if lot.used_up_at is not None:
        raise ValidationError("A used-up lot is not opened.")
    if lot.opened_on is not None:
        raise ValidationError(f"The opening was already recorded: {lot.opened_on.isoformat()}.")
    if opened_on > timezone.localdate():
        raise ValidationError("The opening cannot be dated in the future.")
    if opened_on < lot.received_on:
        raise ValidationError(
            f"The lot was received on {lot.received_on.isoformat()}: it was not opened before."
        )
    first_use = _first_use_day(lot)
    if first_use is not None and opened_on > first_use:
        raise ValidationError(
            f"The lot was first used on {first_use.isoformat()}: it was opened that day or before."
        )
    before = _lot_snapshot(lot)
    _bump(lot, opened_on=opened_on, opened_by=actor, opened_at=timezone.now())
    lot.refresh_from_db(fields=["last_use_on"])
    record_event(
        actor=actor,
        action="reagent.opened",
        obj=lot,
        before=before,
        after=_lot_snapshot(lot),
        reason=note.strip(),
    )
    return lot


@transaction.atomic
def use_up_reagent(*, actor, reagent, expected_revision, reason):
    """Record that a released lot is used up. Irreversible: the lot takes no further use and
    no solution is prepared from it; solutions already prepared from it are not affected."""
    require_role(actor, *ANY_SCIENTIFIC)
    if not reason.strip():
        raise ValidationError("State why the lot is used up.")
    lock_account(actor)
    lot = _lock(ReagentLot, reagent)
    if lot.revision != expected_revision:
        raise ValidationError("This lot changed since you opened it. Review it and try again.")
    if lot.used_up_at is not None:
        raise ValidationError("The lot is already recorded as used up.")
    if lot.state != ReagentLot.State.RELEASED:
        raise ValidationError("Only a released lot is recorded as used up; reject it instead.")
    before = _lot_snapshot(lot)
    written_off = write_off_stock(lot, actor, reason)
    _bump(lot, used_up_at=timezone.now(), used_up_by=actor)
    close_pending_requalification(lot, actor, "The lot was recorded as used up.")
    record_event(
        actor=actor,
        action="reagent.used_up",
        obj=lot,
        before=before,
        after={**_lot_snapshot(lot), **_stock_record(written_off)},
        reason=reason,
    )
    return lot


# --- Stock ----------------------------------------------------------------------------------

STOCK_NOT_COUNTED = (
    "The stock of this lot is not counted yet: record a stock count to start counting it."
)
STOCK_CHANGED = (
    "The stock of this lot changed since you opened this page. Check your count against the "
    "latest entries and record it again."
)


def _stock_uses(lot):
    return StockEntry.objects.filter(lot_id=lot.pk, kind=StockEntry.Kind.USED)


def latest_stock(lot):
    """The lot's latest stock entry: its balance is what is left. None while its stock is not
    counted."""
    return StockEntry.objects.filter(lot_id=lot.pk).order_by("-position").first()


def _first_stock(values, verb):
    """The quantity a lot is recorded with and its unit, taken out of ``values``: both or
    neither, and a reminder level only with them."""
    quantity = values.pop("stock_quantity", None)
    unit = values.pop("stock_unit", "") or ""
    if quantity is None and not unit and values.get("stock_reminder") is None:
        return None, ""
    if quantity is None or quantity <= 0 or not unit:
        raise ValidationError(f"Give the quantity {verb}, above zero, with its unit.")
    if unit not in dict(stock.STOCK_UNITS):
        raise ValidationError("Choose the unit the lot's stock is counted in from the list.")
    reminder = values.get("stock_reminder")
    if reminder is not None and reminder <= 0:
        raise ValidationError("The stock reminder level is above zero.")
    return quantity, unit


def _stock_taken(lots, rows, prepared_on):
    """What each preparation line takes from its lot's stock, in that stock's unit: ``{lot id:
    quantity}`` for the lots whose stock is counted. A lot counted in units (containers or
    items) is taken from only by a quantity given in units; a quantity of what is in one of its
    containers leaves the count alone. A lot counted on a later day than ``prepared_on`` (a
    preparation recorded after the day it is dated) is not taken from: that count already found
    what the preparation left. Refused when a quantity cannot be converted or more is taken than
    is left."""
    taken, refusals = {}, []
    for pk, quantity, unit in rows:
        lot = lots[pk]
        latest = latest_stock(lot)
        if latest is None or counted_after(lot, prepared_on):
            continue
        if latest.unit == "units" and stock.unit_of(unit) != "units":
            continue
        try:
            value = stock.in_stock_unit(quantity, unit, latest.unit, lot.identifier)
        except ValidationError as exc:
            refusals.extend(exc.messages)
            continue
        if value > latest.balance:
            refusals.append(_more_than_left(lot, latest))
            continue
        taken[pk] = value
    if refusals:
        raise ValidationError(refusals)
    return taken


def counted_after(lot, day):
    """Whether a stock count of ``lot`` was recorded on a later day than ``day``."""
    zone = timezone.get_current_timezone()
    after = timezone.make_aware(
        datetime.datetime.combine(day + datetime.timedelta(days=1), datetime.time.min), zone
    )
    return StockEntry.objects.filter(
        lot_id=lot.pk, kind=StockEntry.Kind.COUNTED, recorded_at__gte=after
    ).exists()


def _more_than_left(lot, latest):
    return (
        f"Only {stock.quantity_text(latest.balance, latest.unit)} of lot {lot.identifier} is "
        "left in stock. Record a stock count first if more is there."
    )


def _append_stock(lot, actor, kind, change, *, unit="", note="", entered=None, component=None):
    """Append a stock entry to the locked ``lot``: ``change`` in its stock unit (``unit`` for its
    first entry). The caller then records it (``_stock_record``) and settles a lot it emptied
    (``_settle``)."""
    latest = latest_stock(lot)
    entry = StockEntry(
        lot=lot,
        position=latest.position + 1 if latest else 1,
        kind=kind,
        change=change,
        balance=(latest.balance if latest else 0) + change,
        unit=latest.unit if latest else unit,
        entered_quantity=entered[0] if entered else None,
        entered_unit=entered[1] if entered else "",
        component=component,
        note=note,
        recorded_by=actor,
    )
    if entry.entered_quantity is not None and (
        abs(entry.entered_quantity).adjusted() >= 10
        or entry.entered_quantity.normalize().as_tuple().exponent < -6
    ):
        raise ValidationError(
            f"Lot {lot.identifier}: a quantity has at most 10 digits before the decimal point "
            "and 6 after it."
        )
    if abs(entry.balance).adjusted() >= stock.DIGITS - stock.PLACES:
        raise ValidationError(
            f"Lot {lot.identifier}: a quantity in stock has at most "
            f"{stock.DIGITS - stock.PLACES} digits before the decimal point."
        )
    entry.save()
    return entry


def _settle(lot, actor, entry, reason):
    """A released lot that ``entry`` left with nothing is recorded as used up, under the
    caller's lock and in its transaction, after the entry's own audit event."""
    if entry.balance != 0 or lot.state != ReagentLot.State.RELEASED or lot.used_up_at is not None:
        return
    before = _lot_snapshot(lot)
    _bump(lot, used_up_at=timezone.now(), used_up_by=actor)
    close_pending_requalification(lot, actor, "The lot was recorded as used up.")
    record_event(
        actor=actor,
        action="reagent.used_up",
        obj=lot,
        before=before,
        after=_lot_snapshot(lot),
        reason=reason,
    )


def write_off_stock(lot, actor, reason):
    """Write off what is left of the locked ``lot`` when it is recorded as used up or rejected,
    so its stock ends at zero. None when its stock is not counted or nothing is left, and for a
    lot already used up or rejected (whose stock no longer changes: a release before stock was
    counted could record a lot used up without writing it off)."""
    if lot.used_up_at is not None or lot.state == ReagentLot.State.REJECTED:
        return None
    latest = latest_stock(lot)
    if latest is None or latest.balance == 0:
        return None
    return _append_stock(
        lot, actor, StockEntry.Kind.WRITTEN_OFF, -latest.balance, note=reason.strip()
    )


def _stock_record(entry):
    """A stock entry for an audit event: empty without one."""
    if entry is None:
        return {}
    return {
        "stock": {
            "entry": entry.pk,
            "kind": entry.kind,
            "change": plain(entry.change),
            "left": plain(entry.balance),
            "unit": entry.unit,
            **(
                {"given": f"{plain(entry.entered_quantity)} {entry.entered_unit}"}
                if entry.entered_unit
                else {}
            ),
        }
    }


def _lot_in_use(lot):
    if lot.state == ReagentLot.State.REJECTED:
        raise ValidationError("The lot is rejected: its stock is no longer counted.")
    if lot.used_up_at is not None:
        raise ValidationError("The lot is recorded as used up: nothing is left in stock.")


def lock_stock_item(item):
    """Lock a stock item FOR NO KEY UPDATE: two changes to it wait on each other, and a lot
    recorded with it (whose foreign key takes FOR KEY SHARE at commit) does not wait on them."""
    return StockItem.objects.select_for_update(no_key=True).get(pk=item.pk)


def _lot_item(item, kind, unit=""):
    """The locked stock item of a lot being recorded, so its unit cannot change meanwhile;
    refused when it is of another kind than the lot, or added up in another kind of unit than
    the lot's stock is counted in. None without one."""
    if item is None:
        return None
    item = lock_stock_item(item)
    refusal = stock.item_refusal(item, kind, unit)
    if refusal:
        raise ValidationError(refusal)
    return item


@transaction.atomic
def record_stock_use(*, actor, reagent, quantity, unit, note):
    """Record a quantity of a released lot used, with what it was used for: what is left goes
    down by it, converted to the unit the lot's stock is counted in. Refused when the lot is not
    fit for use now (``reagent_fitness``), when its stock is not counted or when more is used
    than is left. A lot with nothing left after it is recorded as used up. This records stock;
    the check of the work the lot is used for is made where that work is recorded."""
    require_role(actor, *ANY_SCIENTIFIC)
    note = (note or "").strip()
    if not note:
        raise ValidationError("Say what the quantity was used for.")
    if quantity is None or quantity <= 0:
        raise ValidationError("The quantity used is above zero.")
    lock_account(actor)
    _lock_lineage([reagent])
    lot = _lock(ReagentLot, reagent)
    _lot_in_use(lot)
    if lot.state != ReagentLot.State.RELEASED:
        raise ValidationError("A lot awaiting release is not used: its release comes first.")
    reasons, rejected = reagent_fitness(lot, timezone.now())
    reasons += [f"Lot {other.identifier} it was prepared from was rejected." for other in rejected]
    if reasons:
        raise ValidationError([f"Lot {lot.identifier} is not fit for use now.", *reasons])
    latest = latest_stock(lot)
    if latest is None:
        raise ValidationError(STOCK_NOT_COUNTED)
    value = stock.in_stock_unit(quantity, unit, latest.unit, lot.identifier)
    if value > latest.balance:
        raise ValidationError(_more_than_left(lot, latest))
    entry = _append_stock(
        lot, actor, StockEntry.Kind.USED, -value, note=note, entered=(quantity, unit)
    )
    record_event(
        actor=actor, action="reagent.stock_used", obj=lot, after=_stock_record(entry), reason=note
    )
    _settle(lot, actor, entry, "Nothing is left in stock.")
    return entry


@transaction.atomic
def record_stock_count(*, actor, reagent, quantity, unit, note, expected_position):
    """Record what a count found of a lot neither rejected nor used up, with why it was counted:
    what is left becomes the quantity found, and the entry keeps the difference. The first
    count of a lot recorded without a quantity starts counting its stock in the unit given.
    ``expected_position`` is the latest entry the person saw (0 for none): a count is refused
    once another entry was recorded since. A released lot found empty is recorded as used up; a
    lot awaiting release is not found empty (it is rejected instead)."""
    require_role(actor, *ANY_SCIENTIFIC)
    note = (note or "").strip()
    if not note:
        raise ValidationError("Say why the lot was counted.")
    if quantity is None or quantity < 0:
        raise ValidationError("The quantity found is zero or more.")
    lock_account(actor)
    lot = _lock(ReagentLot, reagent)
    _lot_in_use(lot)
    latest = latest_stock(lot)
    if (latest.position if latest else 0) != expected_position:
        raise ValidationError(STOCK_CHANGED)
    if latest is None:
        if unit not in dict(stock.STOCK_UNITS):
            raise ValidationError("Choose the unit the lot's stock is counted in from the list.")
        refusal = stock.item_refusal(lot.item, lot.kind, unit)
        if refusal:
            raise ValidationError(refusal)
        if quantity == 0:
            raise ValidationError(
                "Nothing found: record the lot used up, or reject it, instead of starting to "
                "count its stock."
            )
        found = quantity
        entered = None
    else:
        found = stock.in_stock_unit(quantity, unit, latest.unit, lot.identifier)
        entered = (quantity, unit)
    if found == 0 and lot.state != ReagentLot.State.RELEASED:
        raise ValidationError("Nothing is left of a lot awaiting release: reject it instead.")
    entry = _append_stock(
        lot,
        actor,
        StockEntry.Kind.COUNTED,
        found - (latest.balance if latest else 0),
        unit=unit,
        note=note,
        entered=entered,
    )
    record_event(
        actor=actor,
        action="reagent.stock_counted",
        obj=lot,
        after=_stock_record(entry),
        reason=note,
    )
    _settle(lot, actor, entry, f"Nothing was found in a stock count: {note}")
    return entry


@transaction.atomic
def set_stock_reminder(*, actor, reagent, level, expected_revision, reason=""):
    """Set, change or clear (``level`` None) the level of a lot in use whose stock is counted at
    which planning reminds the laboratory, in the unit its stock is counted in."""
    require_role(actor, *RECORDERS)
    if level is not None and level <= 0:
        raise ValidationError("The stock reminder level is above zero.")
    lock_account(actor)
    lot = _lock(ReagentLot, reagent)
    if lot.revision != expected_revision:
        raise ValidationError("This lot changed since you opened it. Review it and try again.")
    _lot_in_use(lot)
    if latest_stock(lot) is None:
        raise ValidationError(STOCK_NOT_COUNTED)
    if level == lot.stock_reminder:
        raise ValidationError("The lot already has this stock reminder level.")
    before = _lot_snapshot(lot)
    _bump(lot, stock_reminder=level)
    record_event(
        actor=actor,
        action="reagent.stock_reminder",
        obj=lot,
        before=before,
        after=_lot_snapshot(lot),
        reason=(reason or "").strip(),
    )
    return lot


# --- Requalification -------------------------------------------------------------------------

# A typing guard on the new last day of use: at most ten years from the day it is recorded.
REQUALIFICATION_DAYS_MAX = IN_USE_DAYS_MAX
REQUALIFICATION_PENDING = "A requalification of this lot already awaits approval."
REQUALIFICATION_NOT_PENDING = "This requalification no longer awaits approval."
SELF_REQUALIFICATION = (
    "You recorded this requalification, so you cannot approve it. Another quality person does."
)
REQUALIFICATION_WITHDRAWERS = (
    "Only the person who recorded a requalification or a quality person withdraws it."
)


def requalification_refusal(lot, new_last_use_on, today=None):
    """Why ``lot`` cannot be requalified to ``new_last_use_on`` now. Empty when it can. Only a
    released reagent or reference standard that is not used up is requalified, to a day later
    than its last day of use in force and not before today; a prepared solution is prepared
    again."""
    today = today or timezone.localdate()
    if not lot.purchased:
        return "A prepared solution is not requalified: prepare it again from lots fit for use."
    if lot.state == ReagentLot.State.REJECTED:
        return "A rejected lot is not requalified."
    if lot.state != ReagentLot.State.RELEASED:
        return "Only a released lot is requalified: this one awaits release."
    if lot.used_up_at is not None:
        return "A used-up lot is not requalified."
    if new_last_use_on <= lot.last_use_on:
        return (
            f"The lot's last day of use is {lot.last_use_on.isoformat()}: a requalification "
            "sets a later day. To stop using the lot earlier, record it used up or reject it."
        )
    if new_last_use_on < today:
        return "The new last day of use cannot be before today."
    if new_last_use_on > today + datetime.timedelta(days=REQUALIFICATION_DAYS_MAX):
        return "The new last day of use is at most ten years from today."
    return ""


@transaction.atomic
def record_requalification(
    *, actor, reagent, tested_on, procedure, evidence, new_last_use_on, expected_revision
):
    """Record the evidence that a lot is still fit for use and the later last day of use it
    supports. It changes nothing until a quality person who did not record it approves it
    (``approve_requalification``). One requalification of a lot awaits approval at a time."""
    require_role(actor, *RECORDERS)
    procedure = (procedure or "").strip()
    evidence = (evidence or "").strip()
    if not procedure:
        raise ValidationError("Name the procedure that allows the lot to be requalified.")
    if not evidence:
        raise ValidationError("State what was tested or examined and the results.")
    today = timezone.localdate()
    if tested_on > today:
        raise ValidationError("The testing cannot be dated in the future.")
    lock_account(actor)
    lot = _lock(ReagentLot, reagent)
    if lot.revision != expected_revision:
        raise ValidationError("This lot changed since you opened it. Review it and try again.")
    if refusal := requalification_refusal(lot, new_last_use_on, today):
        raise ValidationError(refusal)
    if tested_on < lot.received_on:
        raise ValidationError(
            f"The lot was received on {lot.received_on.isoformat()}: it was not tested before."
        )
    if lot.requalifications.filter(state=Requalification.State.PROPOSED).exists():
        raise ValidationError(REQUALIFICATION_PENDING)
    requalification = Requalification(
        lot=lot,
        tested_on=tested_on,
        procedure=procedure,
        evidence=evidence,
        new_last_use_on=new_last_use_on,
        recorded_by=actor,
    )
    requalification.full_clean()
    requalification.save()
    record_event(
        actor=actor,
        action="reagent.requalification_recorded",
        obj=requalification,
        after={**snapshot(requalification), "last_use_on": lot.last_use_on.isoformat()},
        reason=evidence,
    )
    return requalification


@sensitive_variables("pin")
def approve_requalification(
    *, actor, pin, requalification, expected_revision, lot_revision, reason
):
    """Approve a requalification with quality's signature (meaning ``requalified``): from that
    moment the lot's last day of use is the new day (``ReagentLot.requalified_until``). The
    approver did not record it, whatever roles they hold. The lot is checked again as it stands
    (``requalification_refusal``) and must be at the revision the approver reviewed; the earlier
    last day of use is kept with the requalification and in the lot's audit event. The lot is
    locked before the requalification, as every write to them does."""
    locked_lot = {}

    def prepare():
        locked_lot["lot"] = _lock(ReagentLot, requalification.lot)

    def apply(locked):
        lot = locked_lot["lot"]
        if locked.state != Requalification.State.PROPOSED:
            raise ValidationError(REQUALIFICATION_NOT_PENDING)
        if locked.recorded_by_id == actor.pk:
            raise PermissionDenied(SELF_REQUALIFICATION)
        if lot.revision != lot_revision:
            raise ValidationError(
                "The lot changed since you opened this page. Review it and sign again."
            )
        if refusal := requalification_refusal(lot, locked.new_last_use_on):
            raise ValidationError(refusal)
        moment = locked._signing_timestamp
        before = _lot_snapshot(lot)
        locked.state = Requalification.State.APPROVED
        locked.previous_last_use_on = lot.last_use_on
        locked.approved_by = actor
        locked.approved_at = moment
        _bump(lot, requalified_until=locked.new_last_use_on, requalified_at=moment)
        lot.refresh_from_db(fields=["last_use_on"])
        record_event(
            actor=actor,
            action="reagent.requalified",
            obj=lot,
            before=before,
            after=_lot_snapshot(lot),
            reason=reason,
        )

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=requalification,
        expected_revision=expected_revision,
        meaning="requalified",
        reason=reason,
        permission="quality",
        apply=apply,
        prepare=prepare,
    )


@transaction.atomic
def withdraw_requalification(*, actor, requalification, expected_revision, reason):
    """Withdraw a requalification awaiting approval, with a reason: the person who recorded it
    or a quality person. The lot's dates do not change; a new one can then be recorded."""
    require_role(actor, *RECORDERS)
    reason = (reason or "").strip()
    if not reason:
        raise ValidationError("State why the requalification is withdrawn.")
    lock_account(actor)
    _lock(ReagentLot, requalification.lot)
    locked = _lock(Requalification, requalification)
    if locked.recorded_by_id != actor.pk and not actor.groups.filter(name="quality").exists():
        raise PermissionDenied(REQUALIFICATION_WITHDRAWERS)
    if locked.revision != expected_revision:
        raise ValidationError("This requalification changed since you opened it. Review it.")
    if locked.state != Requalification.State.PROPOSED:
        raise ValidationError(REQUALIFICATION_NOT_PENDING)
    before = snapshot(locked)
    locked.state = Requalification.State.WITHDRAWN
    locked.withdrawn_by = actor
    locked.withdrawn_at = timezone.now()
    locked.withdrawal_reason = reason
    _bump(locked)
    record_event(
        actor=actor,
        action="reagent.requalification_withdrawn",
        obj=locked,
        before=before,
        after=snapshot(locked),
        reason=reason,
    )
    return locked


def close_pending_requalification(lot, actor, reason):
    """Withdraw the lot's requalification awaiting approval, if any, when the lot is rejected or
    recorded as used up: it can no longer be approved. Runs in the caller's transaction, under
    its lock on the lot, and records the withdrawal under the caller's name."""
    pending = (
        Requalification.objects.select_for_update()
        .filter(lot_id=lot.pk, state=Requalification.State.PROPOSED)
        .first()
    )
    if pending is None:
        return None
    before = snapshot(pending)
    pending.state = Requalification.State.WITHDRAWN
    pending.withdrawn_by = actor
    pending.withdrawn_at = timezone.now()
    pending.withdrawal_reason = reason
    _bump(pending)
    record_event(
        actor=actor,
        action="reagent.requalification_withdrawn",
        obj=pending,
        before=before,
        after=snapshot(pending),
        reason=reason,
    )
    return pending


GROWTH_NOT_MEDIUM = "Only a culture medium has a growth-promotion check."
GROWTH_NOT_AWAITING = (
    "Growth-promotion checks are recorded and set aside while the lot awaits release."
)
IN_USE_NOT_RELEASED = (
    "A check of the medium in use is recorded and set aside while the lot is released, and "
    "recorded only while it is not used up."
)
GROWTH_NOT_IN_FORCE = "This check is already set aside."
SELF_SET_ASIDE = "You recorded this check, so you cannot set it aside. Another quality person does."


def same_medium(lot):
    """Lots of the same medium as ``lot``: culture media of its name, compared without regard to
    case or surrounding spaces."""
    return ReagentLot.objects.filter(culture_medium=True, name__iexact=lot.name.strip())


def comparison_lots(lot):
    """The approved lots a check of ``lot`` may compare with: other lots of the same medium,
    released, not used up and without a failed check of them in use in force. Whether one was
    within its last day of use on the day read is checked when the check is recorded
    (``compared_with_refusal``)."""
    return (
        same_medium(lot)
        .filter(state=ReagentLot.State.RELEASED, used_up_at__isnull=True)
        .exclude(failed_in_use_exists())
        .exclude(pk=lot.pk)
        .order_by("-released_at", "-pk")
    )


def compared_with_refusal(lot, compared_with, read_on):
    """Why ``compared_with`` cannot be the approved lot a check of ``lot`` compares with: it is
    another lot of the same medium, released, not used up and within its last day of use on the
    day the check was read. Empty when it can."""
    if compared_with is None:
        return ""
    if compared_with.pk == lot.pk:
        return "Compare with another lot: an approved lot of the same medium."
    if not compared_with.culture_medium or compared_with.name.strip().casefold() != (
        lot.name.strip().casefold()
    ):
        return f"The lot compared with is a lot of the same medium, {lot.name}."
    if compared_with.state != ReagentLot.State.RELEASED or compared_with.used_up_at is not None:
        return "The lot compared with is an approved lot in use: released and not used up."
    if failed := failed_in_use_check(compared_with):
        return (
            f"Lot {compared_with.identifier} failed a check of it in use, read on "
            f"{failed.read_on.isoformat()}: it is not an approved lot in use."
        )
    if compared_with.last_use_on < read_on:
        return (
            f"Lot {compared_with.identifier} was last used on "
            f"{compared_with.last_use_on.isoformat()}: it was not an approved lot in use on the "
            "day read."
        )
    return ""


def reference_media():
    """The lots a check may name as its reference medium: released culture media of any medium
    (a non-selective reference medium or an approved lot of the medium checked), those recorded
    used up too, since the last plates may have gone into the check being recorded. Whether one
    was in use on the day read is checked when the check is recorded
    (``reference_medium_refusal``); a lot with a failed check of it in use in force is not
    offered."""
    return ReagentLot.objects.filter(culture_medium=True, state=ReagentLot.State.RELEASED).exclude(
        failed_in_use_exists()
    )


def reference_medium_refusal(lot, reference_medium, read_on):
    """Why ``reference_medium`` cannot be the reference medium of a check of ``lot`` read on
    ``read_on``: it is another culture medium, released, received by the day read, within its
    last day of use on it and not recorded used up before it. Empty when it can."""
    if reference_medium is None:
        return ""
    if reference_medium.pk == lot.pk:
        return "The reference medium is another lot, inoculated alongside the medium checked."
    if not reference_medium.culture_medium:
        return f"Lot {reference_medium.identifier} is not a culture medium."
    if reference_medium.state != ReagentLot.State.RELEASED:
        return "The reference medium is a released lot."
    if (
        reference_medium.used_up_at is not None
        and timezone.localdate(reference_medium.used_up_at) < read_on
    ):
        return (
            f"Lot {reference_medium.identifier} was recorded used up on "
            f"{timezone.localdate(reference_medium.used_up_at).isoformat()}: it was not in use "
            "on the day read."
        )
    if reference_medium.received_on > read_on:
        return (
            f"Lot {reference_medium.identifier} was received on "
            f"{reference_medium.received_on.isoformat()}: it was not inoculated alongside on the "
            "day read."
        )
    if reference_medium.last_use_on < read_on:
        return (
            f"Lot {reference_medium.identifier} was last used on "
            f"{reference_medium.last_use_on.isoformat()}: it was not in use on the day read."
        )
    if failed := failed_in_use_check(reference_medium):
        return (
            f"Lot {reference_medium.identifier} failed a check of it in use, read on "
            f"{failed.read_on.isoformat()}: it is not used as a reference medium."
        )
    return ""


@transaction.atomic
def record_growth_check(
    *,
    actor,
    reagent,
    read_on,
    procedure,
    results,
    expected_revision,
    compared_with=None,
    reference_medium=None,
    note="",
    purpose=GrowthPromotionCheck.Purpose.RELEASE,
):
    """Record a growth-promotion check of a culture medium: the day it was read, the procedure,
    the approved lot compared with and the reference medium, if any, and the results, each
    evaluated by ``growth.evaluate``. A check for release (``purpose`` release) is recorded
    while the lot awaits release, and whoever records one does not release the lot; a check of
    the medium in use (``in_use``), after storage or handling, while the lot is released and not
    used up, read from the day it was released (also after its last day of use: plates are read
    after incubation, and a check at the end of storage evaluates its shelf life). The lot's
    revision advances, so a page opened before shows the change."""
    require_role(actor, *RECORDERS)
    procedure = (procedure or "").strip()
    note = (note or "").strip()
    if purpose not in GrowthPromotionCheck.Purpose.values:
        raise ValidationError("A check is for release or of the medium in use.")
    in_use = purpose == GrowthPromotionCheck.Purpose.IN_USE
    if not procedure:
        raise ValidationError("Name the procedure the check followed, with its version.")
    if read_on > timezone.localdate():
        raise ValidationError("The check cannot be read in the future.")
    lock_account(actor)
    lot = _lock(ReagentLot, reagent)
    if lot.revision != expected_revision:
        raise ValidationError("This lot changed since you opened it. Review it and try again.")
    if not lot.culture_medium:
        raise ValidationError(GROWTH_NOT_MEDIUM)
    if in_use:
        if lot.state != ReagentLot.State.RELEASED or lot.used_up_at is not None:
            raise ValidationError(IN_USE_NOT_RELEASED)
        released_on = timezone.localdate(lot.released_at)
        if read_on < released_on:
            raise ValidationError(
                f"The lot was released on {released_on.isoformat()}: a check of it in use is "
                "read from that day."
            )
    elif lot.state != ReagentLot.State.RECEIVED:
        raise ValidationError(GROWTH_NOT_AWAITING)
    if read_on < lot.received_on:
        raise ValidationError(
            f"The lot was received or prepared on {lot.received_on.isoformat()}: it was not "
            "read before."
        )
    if refusal := compared_with_refusal(lot, compared_with, read_on):
        raise ValidationError(refusal)
    if reference_medium is not None:
        # Read as it stands now, not as the form loaded it.
        reference_medium = ReagentLot.objects.get(pk=reference_medium.pk)
    if refusal := reference_medium_refusal(lot, reference_medium, read_on):
        raise ValidationError(refusal)
    evaluated, passed = growth.evaluate_all(results, compared_with, reference_medium)
    check = GrowthPromotionCheck(
        lot=lot,
        read_on=read_on,
        procedure=procedure,
        compared_with=compared_with,
        reference_medium=reference_medium,
        results=evaluated,
        passed=passed,
        note=note,
        recorded_by=actor,
        purpose=purpose,
    )
    check.full_clean()
    check.save()
    _bump(lot)
    what = "Check of the medium in use" if in_use else "Growth-promotion check"
    record_event(
        actor=actor,
        action="reagent.growth_check_recorded",
        obj=check,
        after=snapshot(check),
        reason=note or f"{what} read on {read_on.isoformat()}.",
    )
    return check


def set_aside_state_refusal(check, lot):
    """Why ``check`` cannot be set aside for the state of its ``lot``: a check for release while
    the lot awaits release, a check of the medium in use while it is released. Empty when it
    can."""
    if check.purpose == GrowthPromotionCheck.Purpose.IN_USE:
        return "" if lot.state == ReagentLot.State.RELEASED else IN_USE_NOT_RELEASED
    return "" if lot.state == ReagentLot.State.RECEIVED else GROWTH_NOT_AWAITING


@sensitive_variables("pin")
def set_aside_growth_check(*, actor, pin, check, expected_revision, lot_revision, reason):
    """Set a growth-promotion check aside with quality's signature (meaning ``set_aside``),
    when the test itself was not valid: it no longer counts for the lot's release, or for its
    use, and stays in its record. The signer did not record it, whatever roles they hold; the
    lot is in the state the check was recorded in (awaiting release for a check for release,
    released for a check of the medium in use) and at the revision the signer reviewed. The lot
    is locked before the check, and its revision advances."""
    locked_lot = {}

    def prepare():
        locked_lot["lot"] = _lock(ReagentLot, check.lot)

    def apply(locked):
        lot = locked_lot["lot"]
        if locked.state != GrowthPromotionCheck.State.RECORDED:
            raise ValidationError(GROWTH_NOT_IN_FORCE)
        if locked.recorded_by_id == actor.pk:
            raise PermissionDenied(SELF_SET_ASIDE)
        if refusal := set_aside_state_refusal(locked, lot):
            raise ValidationError(refusal)
        if lot.revision != lot_revision:
            raise ValidationError(
                "The lot changed since you opened this page. Review it and sign again."
            )
        locked.state = GrowthPromotionCheck.State.SET_ASIDE
        locked.set_aside_by = actor
        locked.set_aside_at = locked._signing_timestamp
        locked.set_aside_reason = reason.strip()
        _bump(lot)
        record_event(
            actor=actor,
            action="reagent.growth_check_set_aside",
            obj=lot,
            after={
                "check": locked.pk,
                "purpose": locked.purpose,
                "passed": locked.passed,
                "read_on": str(locked.read_on),
            },
            reason=reason,
        )

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=check,
        expected_revision=expected_revision,
        meaning="set_aside",
        reason=reason,
        permission="quality",
        apply=apply,
        prepare=prepare,
    )


def release_refusal(lot, actor):
    """Why ``actor`` may not release the lot: they recorded it, recorded its opening, attached
    one of its certificate files, recorded one of its standardizations or one of its
    growth-promotion checks, or set one of those checks aside, whatever roles they hold. Empty
    when they may."""
    if lot.recorded_by_id == actor.pk:
        return "You cannot release a lot you recorded."
    if lot.opened_by_id == actor.pk:
        return "You recorded this lot's opening, so you cannot release it."
    if ReagentCertificate.objects.filter(lot_id=lot.pk, uploaded_by=actor).exists():
        return "You attached a certificate file of this lot, so you cannot release it."
    if Standardization.objects.filter(lot_id=lot.pk, recorded_by=actor).exists():
        return "You recorded a standardization of this solution, so you cannot release it."
    if GrowthPromotionCheck.objects.filter(lot_id=lot.pk, recorded_by=actor).exists():
        return "You recorded a growth-promotion check of this lot, so you cannot release it."
    if GrowthPromotionCheck.objects.filter(lot_id=lot.pk, set_aside_by=actor).exists():
        return "You set aside a growth-promotion check of this lot, so you cannot release it."
    return ""


def release_reagent(*, actor, pin, reagent, expected_revision, reason):
    def apply(locked):
        if locked.state != ReagentLot.State.RECEIVED:
            raise ValidationError("This lot is not awaiting release.")
        if refusal := release_refusal(locked, actor):
            raise PermissionDenied(refusal)
        if locked.last_use_on < timezone.localdate():
            raise ValidationError("The lot has already expired.")
        if locked.received_on > timezone.localdate():
            raise ValidationError("Receipt or preparation cannot be dated in the future.")
        # Checks are recorded and set aside under the lot's lock, so these hold until the
        # release commits.
        if refusal := growth_refusal(locked, growth_checks_in_force(locked)):
            raise ValidationError(refusal)
        if locked.kind == ReagentLot.Kind.PREPARED:
            _lock_lineage([locked])
            if any(source.state != ReagentLot.State.RELEASED for source in reagent_lineage(locked)):
                raise ValidationError(
                    "Every lot the solution was prepared from must be released for use."
                )
        locked.state = ReagentLot.State.RELEASED
        locked.released_at = timezone.now()

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=reagent,
        expected_revision=expected_revision,
        meaning="reviewed",
        reason=reason,
        permission="reviewer",
        apply=apply,
    )


USED_REJECTION = (
    "This lot has been used. A quality person rejects it with a signature, and the work done "
    "with it is decided in an impact assessment."
)


@transaction.atomic
def reject_reagent(*, actor, reagent, reason):
    """Protective and irreversible: a rejected lot never returns; prepared lots follow it.

    Only a lot that was never used, directly or through a solution prepared from it, is
    rejected this way; a lot that was used is rejected by quality with a signature
    (``reject_used_reagent``). The lot is locked first, and every use and preparation locks it
    too, so the check holds until the rejection commits."""
    require_role(actor, *ANY_SCIENTIFIC)
    if not reason.strip():
        raise ValidationError("State why the lot is rejected.")
    lock_account(actor)
    reagent = _lock(ReagentLot, reagent)
    if reagent.state == ReagentLot.State.REJECTED:
        raise ValidationError("The lot is already rejected.")
    if first_use(reagent) is not None:
        raise ValidationError(USED_REJECTION)
    before = _lot_snapshot(reagent)
    written_off = write_off_stock(reagent, actor, reason)
    _bump(reagent, state=ReagentLot.State.REJECTED)
    close_pending_requalification(reagent, actor, "The lot was rejected.")
    record_event(
        actor=actor,
        action="reagent.rejected",
        obj=reagent,
        before=before,
        after={**_lot_snapshot(reagent), **_stock_record(written_off)},
        reason=reason,
    )
    return reagent


@sensitive_variables("pin")
def reject_used_reagent(*, actor, pin, reagent, expected_revision, reason):
    """Reject a lot with quality's signature (meaning ``rejected``): the way a lot that has been
    used is rejected. Protective and irreversible, like ``reject_reagent``. The results it was
    used for are then held until an impact assessment of the lot decides them; whoever
    rejects it is offered that assessment from the lot's first use (``first_use``)."""

    def apply(locked):
        if locked.state == ReagentLot.State.REJECTED:
            raise ValidationError("The lot is already rejected.")
        # What is left is written off while the lot is still in use, in the signed transaction.
        written_off = write_off_stock(locked, actor, reason)
        if written_off is not None:
            record_event(
                actor=actor,
                action="reagent.stock_written_off",
                obj=locked,
                after=_stock_record(written_off),
                reason=reason,
            )
        locked.state = ReagentLot.State.REJECTED
        close_pending_requalification(locked, actor, "The lot was rejected.")

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=reagent,
        expected_revision=expected_revision,
        meaning="rejected",
        reason=reason,
        permission="quality",
        apply=apply,
    )


# --- Use authorization -----------------------------------------------------------------------


def _lock_and_check(*, actor, activity, equipment_ids, reagent_ids, suitable=None):
    """Lock, then check. Returns (locked equipment, locked reagents, findings).

    ``suitable`` are the lines of the method version's suitable resources (``suitability``);
    findings then also refuse what the version does not list, and end with a finding of the
    method when a required line is not answered.

    Lock order is fixed so concurrent state changes cannot interleave with the check: account,
    equipment, reagent lineage, qualifications. Approval and revocation lock the qualification row
    they sign, so locking the analyst's and the equipment's rows serializes this check with them.
    Evidence is read only after the locks are held.
    """
    lock_account(actor)
    locked_equipment = list(
        Equipment.objects.select_for_update().filter(pk__in=equipment_ids).order_by("pk")
    )
    _lock_lineage(reagent_ids)
    locked_reagents = list(
        ReagentLot.objects.select_for_update(of=("self",)).filter(pk__in=reagent_ids).order_by("pk")
    )
    missing = (set(equipment_ids) - {e.pk for e in locked_equipment}) | (
        set(reagent_ids) - {r.pk for r in locked_reagents}
    )
    if missing:
        raise ValidationError("A selected equipment item or reagent lot does not exist.")
    list(
        Qualification.objects.select_for_update()
        .filter(
            Q(user=actor, work=Qualification.Work.PERFORM, activity__iexact=activity.strip())
            | Q(equipment__in=locked_equipment)
        )
        .order_by("pk")
    )
    prefetch_related_objects(locked_equipment, "calibrations", "qualifications")
    findings = check_use(
        analyst=actor, activity=activity, equipment=locked_equipment, reagents=locked_reagents
    )
    findings = suitability.apply(
        findings,
        suitable,
        activity=activity,
        equipment=locked_equipment,
        reagents=locked_reagents,
    )
    return locked_equipment, locked_reagents, findings


def _record_uses(
    *,
    actor,
    context_type,
    context_id,
    activity,
    test_code,
    profile_ref,
    equipment,
    reagents,
    findings,
    reason,
):
    """Write one ResourceUse per resource with its evidence, and the audit event (if any)."""
    analyst_evidence = findings[0].evidence
    uses = []
    items = [*equipment, *reagents]
    for item, finding in zip(items, findings[1 : 1 + len(items)], strict=True):
        uses.append(
            ResourceUse.objects.create(
                equipment=item if isinstance(item, Equipment) else None,
                reagent_lot=item if isinstance(item, ReagentLot) else None,
                context_type=context_type,
                context_id=str(context_id),
                activity=activity.strip(),
                test_code=test_code,
                profile_ref=profile_ref,
                used_by=actor,
                eligibility={**finding.evidence, "analyst": analyst_evidence},
            )
        )
    if uses:
        record_event(
            actor=actor,
            action="resource.used",
            obj=uses[0],
            after={
                "context": f"{context_type}:{context_id}",
                "activity": activity.strip(),
                "uses": [u.pk for u in uses],
            },
            reason=reason,
        )
    return uses


def _refusals(findings):
    return [{"subject": f.subject, "reasons": list(f.reasons)} for f in findings if not f.ok]


def record_blocked_use(*, actor, activity, context_type, context_id, refusals, reason):
    """Audit a refused use in its own transaction, so it survives the caller's rollback."""
    with transaction.atomic():
        record_event(
            actor=actor,
            action="resource.use_blocked",
            obj=actor,
            after={
                "context": f"{context_type}:{context_id}",
                "activity": (activity or "").strip(),
                "refusals": [
                    {"subject": r["subject"], "reasons": list(r["reasons"])} for r in refusals
                ],
            },
            reason=reason,
        )


def authorize_use(
    *,
    actor,
    context_type,
    context_id,
    activity,
    test_code="",
    profile_ref="",
    equipment=(),
    reagents=(),
    reason,
):
    """Gate and record the use of equipment/reagents by a qualified analyst for one test.

    Refusals are recorded as attributed audit events in their own transaction (they survive the
    rejection) and raise UseBlocked. Success writes one ResourceUse row per resource, each with
    the evidence relied on, atomically with the audit event.
    """
    require_role(actor, "analyst")
    if not (equipment or reagents):
        raise ValidationError("Select at least one piece of equipment or reagent lot.")
    if not reason.strip():
        raise ValidationError("A reason is required.")
    blocked = None
    try:
        with transaction.atomic():
            locked_equipment, locked_reagents, findings = _lock_and_check(
                actor=actor,
                activity=activity,
                equipment_ids=[e.pk for e in equipment],
                reagent_ids=[r.pk for r in reagents],
            )
            if not all(f.ok for f in findings):
                blocked = UseBlocked(findings)
                raise blocked
            return _record_uses(
                actor=actor,
                context_type=context_type,
                context_id=context_id,
                activity=activity,
                test_code=test_code,
                profile_ref=profile_ref,
                equipment=locked_equipment,
                reagents=locked_reagents,
                findings=findings,
                reason=reason,
            )
    except UseBlocked:
        pass
    record_blocked_use(
        actor=actor,
        activity=activity,
        context_type=context_type,
        context_id=context_id,
        refusals=_refusals(blocked.findings),
        reason=reason,
    )
    raise blocked


def _ids(values, noun):
    try:
        return sorted({int(v) for v in values})
    except TypeError, ValueError:
        raise ValidationError(f"A selected {noun} is not valid.") from None


def use_in_work(
    *,
    actor,
    activity,
    context_type,
    context_id,
    test_code="",
    equipment_ids=(),
    reagent_ids=(),
    reason,
    suitable=None,
):
    """Check the analyst and the selected resources for work being recorded by the caller, and
    record their use, inside the caller's transaction.

    ``suitable`` are the lines of the suitable resources of the method version the work is
    recorded under (see ``suitability``); without them any fit resource may be used.

    The caller owns authorization of the actor's role and the lock on its own records. Nothing is
    written when a check fails (UseBlocked); the caller rolls back and then calls
    `record_blocked_use` outside its transaction. Returns the evidence relied on.
    """
    if not connection.in_atomic_block:
        raise RuntimeError("Resource use must be recorded in the caller's transaction.")
    equipment_ids = _ids(equipment_ids, "equipment item")
    reagent_ids = _ids(reagent_ids, "reagent lot")
    locked_equipment, locked_reagents, findings = _lock_and_check(
        actor=actor,
        activity=activity,
        equipment_ids=equipment_ids,
        reagent_ids=reagent_ids,
        suitable=suitable,
    )
    if not all(f.ok for f in findings):
        raise UseBlocked(findings)
    uses = _record_uses(
        actor=actor,
        context_type=context_type,
        context_id=context_id,
        activity=activity,
        test_code=test_code,
        profile_ref="",
        equipment=locked_equipment,
        reagents=locked_reagents,
        findings=findings,
        reason=reason,
    )
    by_resource = {(u.equipment_id, u.reagent_lot_id): u for u in uses}
    # Findings: the analyst, each instrument, each lot (all passed, so nothing follows them).
    split = 1 + len(locked_equipment)
    return {
        "user": actor.pk,
        "activity": activity.strip(),
        "qualification": findings[0].evidence.get("qualification"),
        "equipment": [
            {
                **finding.evidence,
                "id": item.pk,
                "asset_id": item.asset_id,
                "use": by_resource[(item.pk, None)].pk,
            }
            for item, finding in zip(locked_equipment, findings[1:split], strict=True)
        ],
        "reagents": [
            {
                **finding.evidence,
                "id": item.pk,
                "identifier": item.identifier,
                "use": by_resource[(None, item.pk)].pk,
            }
            for item, finding in zip(locked_reagents, findings[split:], strict=True)
        ],
    }


def recheck_uses(uses, lock=False):
    """Each lot used for a piece of work, checked again for the moment it was used
    (``reagent_fitness``). ``uses`` is ``{key: [(reagent id, moment), ...]}``; returns
    ``{key: [(lot, day, reasons, rejected lots)]}`` with only the lots that were not fit that day
    or were rejected since, one entry per lot and day. With ``lock`` the lots and their source
    lots are locked as every use locks them (newest first), so a rejection waits for the
    caller's transaction and the check holds until it commits."""
    ids = {reagent_id for pairs in uses.values() for reagent_id, _ in pairs}
    if not ids:
        return {}
    if lock:
        _lock_lineage(ids)
    lots = {lot.pk: lot for lot in ReagentLot.objects.filter(pk__in=ids)}
    found = {}
    for key, pairs in uses.items():
        seen = set()
        for reagent_id, moment in sorted(pairs, key=lambda pair: (pair[1], pair[0])):
            lot = lots.get(reagent_id)
            day = timezone.localdate(moment)
            if lot is None or (lot.pk, day) in seen:
                continue
            seen.add((lot.pk, day))
            reasons, rejected = reagent_fitness(lot, moment)
            if reasons or rejected:
                found.setdefault(key, []).append((lot, day, reasons, rejected))
    return found


# --- Choices for work entry -------------------------------------------------------------------


def bench_choices(suitable=None, activity=""):
    """Equipment and reagent lots offered when recording work: (pk, label) pairs.

    Labels name the item and its current status in words. Rejected lots are not offered. With
    the lines of a method version's suitable resources (``suitable``) only what it lists is
    offered (``suitability.narrow``)."""
    today = timezone.localdate()
    equipment = [
        (item.pk, f"{item.asset_id} · {item.description} · {equipment_status(item, today)[0]}")
        for item in equipment_queryset(today).order_by("asset_id", "pk")
    ]
    reagents = [
        (
            lot.pk,
            f"{lot.identifier} · {lot.name} ({lot.get_kind_display()}) · "
            + _bench_word(lot, today),
        )
        for lot in ReagentLot.objects.exclude(state=ReagentLot.State.REJECTED)
        .filter(used_up_at__isnull=True)
        .annotate(failed_in_use=failed_in_use_exists())
        .order_by("identifier", "pk")
    ]
    choices = {"equipment": equipment, "reagents": reagents}
    return suitability.narrow(choices, suitable, activity=activity)


def _bench_word(lot, today):
    word = reagent_status(lot, today)[0]
    if word in ("Released", "Expiring soon") and awaits_opening(lot, today):
        return "Opening not recorded"
    if word in ("Released", "Expiring soon") and awaits_standardization(lot):
        return "Standardization not recorded"
    return "Ready" if word == "Released" else word
