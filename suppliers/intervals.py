"""Supplier certificate reconfirmation intervals.

Every receipt, material assignment, cancellation, approval and comparison that can move a
threshold takes the supplier lock in the same transaction as the change. The same lock is
taken after the lot and before checking reliance. No other lot is locked to read the count.
Prior decisions are never rewritten. A change to a pending count supersedes its snapshot.
"""

from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime

from django.db.models import OuterRef, Q, Subquery
from django.utils import timezone

from core.audit import record_event, snapshot

from .models import Reconfirmation, Supplier, SupplierQualification

STATE = Reconfirmation.State
TRIGGER = Reconfirmation.Trigger
APPROVED = SupplierQualification.State.APPROVED
SIGNED = (STATE.CONFIRMED, STATE.FAILED)


def months_after(day, months):
    """An anniversary on the same day, or the final day of the shorter month."""
    if not months:
        return None
    year, month = divmod(day.year * 12 + day.month - 1 + months, 12)
    if year > date.max.year:
        return None
    return date(year, month + 1, min(day.day, monthrange(year, month + 1)[1]))


def lock_suppliers(*ids):
    return list(
        Supplier.objects.filter(pk__in={pk for pk in ids if pk})
        .select_for_update(no_key=True)
        .order_by("pk")
    )


def lock_for_qualification(pk):
    """Never select a supplier lock from a caller's copy of the qualification."""
    return Supplier.objects.select_for_update(of=("self",), no_key=True).get(qualifications=pk)


def current_holds(supplier, material):
    return Reconfirmation.objects.filter(
        qualification__supplier=supplier, qualification__material=material, active=True
    ).select_related("qualification")


def hold_text(item):
    if item.trigger == TRIGGER.RECOVERY:
        action = "a confirmed comparison of a later lot tested in full"
    elif item.trigger == TRIGGER.INITIAL and len(item.basis["receipts"]) > 1:
        action = "a confirmed comparison of each initial lot"
    else:
        action = f"a confirmed comparison of lot {item.basis['due_number']}"
    return (
        f"{item.qualification.label} requires {action}. From {item.basis['due_number']} onward "
        f"in receipt order, do not rely on supplier results for "
        f"{', '.join(item.qualification.test_codes)} under any qualification."
    )


def holds_receipt(item, receipt):
    """Resolve same-day ties by receipt recording time, then ID. Missing order fails closed."""
    if receipt is None:
        return True
    return (receipt.received_on, receipt.recorded_at, receipt.pk) >= (
        item.due_on,
        datetime.fromisoformat(item.basis["due_recorded"]),
        item.basis["due_receipt"],
    )


def hold_reason(supplier, material, test_code, received_on, *, receipt=None):
    """Check all active holds before considering any covering qualification."""
    holds = (
        current_holds(supplier, material)
        .filter(due_on__lte=received_on, qualification__test_codes__contains=[test_code])
        .order_by("due_on", "pk")
    )
    return next((hold_text(item) for item in holds if holds_receipt(item, receipt)), "")


@dataclass(frozen=True)
class Receipt:
    pk: int
    number: str
    day: date
    recorded: datetime
    receipt_id: int
    codes: frozenset | None


def _receipts(supplier, material, omit):
    """Use the assigned material, else every matching code or name, as in product review.

    An ambiguous name counts conservatively for both until assigned. It cannot itself be
    compared without an assignment. Receipt corrections only contribute their current head.
    """
    from quality.models import LotReceipt
    from sampling.models import LotAssignment

    current = LotAssignment.objects.filter(lot_id=OuterRef("lot_id")).order_by(
        "-assigned_at", "-id"
    )
    rows = (
        LotReceipt.objects.filter(supplier=supplier, corrected_by__isnull=True)
        .exclude(lot__state="cancelled")
        .exclude(lot_id=omit)
        .annotate(
            material_id=Subquery(current.values("material_id")[:1]),
            tests=Subquery(current.values("payload__tests")[:1]),
        )
        .filter(
            Q(material_id=material.pk)
            | Q(material_id__isnull=True)
            & (Q(lot__material__iexact=material.code) | Q(lot__material__iexact=material.name))
        )
        .order_by("received_on", "recorded_at", "pk")
        .values_list("lot_id", "lot__number", "received_on", "recorded_at", "pk", "tests")
    )
    for lot_id, number, day, recorded, receipt_id, tests in rows:
        # When requirements are not known yet, do not let a gap in assignment release a hold.
        codes = None if tests is None else frozenset(t["code"] for t in tests if t["required"])
        yield Receipt(lot_id, number, day, recorded, receipt_id, codes)


@dataclass
class Schedule:
    qualification: SupplierQualification
    latest: Reconfirmation | None
    pending: Reconfirmation | None
    initial_remaining: int
    due_month: date | None = None
    remaining: int | None = None
    counted: tuple = ()
    # The next duty, if reached, as (trigger, receipt day, frozen basis).
    threshold: tuple | None = None


def _next_window(latest, receipts):
    """Both clocks start at confirmation. Exclude receipts already known during the hold."""
    start = timezone.localdate(latest.signed_at)
    return start, [
        (row, codes)
        for row, codes in receipts
        if row.day >= start and row.recorded > latest.signed_at
    ]


def _plan(qualification, receipts, history):
    latest = next((item for item in history if item.state in SIGNED), None)
    pending = next((item for item in history if item.active), None)
    confirmed = {item.lot_id for item in history if item.state == STATE.CONFIRMED}
    initial = max(0, (qualification.initial_lots or 0) - len(confirmed))
    plan = Schedule(qualification, latest, pending, initial)
    if latest and latest.state == STATE.FAILED:
        # No later approval, revocation or date change erases a failed comparison.
        plan.threshold = (
            TRIGGER.RECOVERY,
            latest.due_on,
            {
                "prior": latest.pk,
                "due_lot": latest.basis["due_lot"],
                "due_number": latest.basis["due_number"],
                "due_recorded": latest.basis["due_recorded"],
                "due_receipt": latest.basis["due_receipt"],
                "after_lot": latest.lot_id,
                "after_day": latest.evidence["received_on"],
                "after_recorded": latest.evidence["receipt_recorded"],
                "after_receipt": latest.evidence["receipt"],
            },
        )
        return plan
    if qualification.state != APPROVED and not pending:
        return plan
    anchor = qualification.valid_from
    receipts = [(r, codes) for r, codes in receipts if r.pk not in confirmed]
    trigger = None
    if initial:
        receipts = receipts[:initial]
        if receipts:
            trigger = TRIGGER.INITIAL
            due = receipts[0][0]
    else:
        if latest:
            anchor, receipts = _next_window(latest, receipts)
        anniversary = months_after(anchor, qualification.every_months)
        if anniversary and anniversary <= qualification.valid_until:
            plan.due_month = anniversary
        if qualification.every_lots:
            plan.remaining = max(0, qualification.every_lots - len(receipts))
        for index, (receipt, _) in enumerate(receipts, start=1):
            if plan.due_month and receipt.day >= plan.due_month:
                trigger = TRIGGER.MONTHS
            elif qualification.every_lots and index >= qualification.every_lots:
                trigger = TRIGGER.LOTS
            else:
                continue
            due = receipt
            receipts = receipts[:index]
            break
    plan.counted = tuple(row for row, _ in receipts)
    if trigger:
        plan.threshold = (
            trigger,
            due.day,
            {
                "prior": latest.pk if latest else None,
                "anchor": anchor.isoformat(),
                "due_lot": due.pk,
                "due_number": due.number,
                "due_recorded": due.recorded.isoformat(),
                "due_receipt": due.receipt_id,
                "counted": {str(r.pk): sorted(codes) for r, codes in receipts},
                "receipts": [
                    {
                        "lot": r.pk,
                        "number": r.number,
                        "day": r.day.isoformat(),
                        "recorded": r.recorded.isoformat(),
                        "receipt": r.receipt_id,
                    }
                    for r, _ in receipts
                ],
            },
        )
    return plan


def schedules(supplier, *, changing=None, signing=None, omit=None):
    """Compute each material once, accounting for transitions in progress, before their save.

    Each test has one controlling qualification per receipt. A material receipt counts once
    for a qualification even if several tests are in scope. Once an interval has come due,
    subsequent approvals cannot take its counted tests. A cancelled or reattributed receipt
    is absent from its former count. Insert backdated receipts by receipt day and time recorded.
    """
    qualifications = list(
        SupplierQualification.objects.filter(supplier=supplier)
        .select_related("material")
        .prefetch_related("reconfirmations")
        .order_by("-pk")
    )
    materials, history, scopes = {}, {}, {}
    for item in qualifications:
        events = list(item.reconfirmations.all())
        if changing and item.pk == changing.pk:
            item = changing
        if signing and item.pk == signing.qualification_id:
            events = [signing if row.pk == signing.pk else row for row in events]
        history[item.pk] = events
        scopes.setdefault(item.material_id, []).append(item)
        if item.has_interval and (item.state == APPROVED or events):
            materials[item.material_id] = item.material
    plans = {}
    for material_id, material in materials.items():
        group = scopes[material_id]
        receipts = list(_receipts(supplier, material, omit))
        plans.update(_material_plans(group, receipts, history))
    return plans


def _counted(basis):
    for lot_id, codes in basis.get("counted", {}).items():
        for code in codes:
            yield int(lot_id), code


def _material_plans(group, receipts, history):
    """Protect signed counts and the part of each pending count that is still due.

    A cancelled, corrected or backdated receipt can free a test for a newer qualification.
    That can move a second threshold. Resolve all such transfers before recording any new
    duties. Each additional pass removes at least one pending claim, with no further reads.
    """
    signed, pending = {}, {}
    for item in group:
        for event in history[item.pk]:
            if event.state in SIGNED:
                signed.update(dict.fromkeys(_counted(event.basis), item.pk))
            elif event.active:
                pending.update(dict.fromkeys(_counted(event.basis), item.pk))

    while True:
        protected = pending | signed
        counts = {item.pk: [] for item in group}
        for receipt in receipts:
            claimed = set()
            for item in group:
                if not item.valid_from <= receipt.day <= item.valid_until:
                    continue
                codes = set()
                for code in item.test_codes:
                    if receipt.codes is not None and code not in receipt.codes:
                        continue
                    owner = protected.get((receipt.pk, code))
                    if code not in claimed and (
                        owner == item.pk or owner is None and item.state == APPROVED
                    ):
                        codes.add(code)
                if codes:
                    counts[item.pk].append((receipt, codes))
                    claimed.update(codes)
        plans = {
            item.pk: _plan(item, counts[item.pk], history[item.pk])
            for item in group
            if item.has_interval
        }
        retained = {
            key: pk
            for pk, plan in plans.items()
            if plan.threshold
            for key in _counted(plan.threshold[2])
            if pending.get(key) == pk
        }
        if retained == pending:
            return plans
        pending = retained


def reconcile(actor, supplier, *, changing=None, signing=None, omit=None):
    """Inside the supplier lock, record only changes to the pending obligations."""
    for plan in schedules(supplier, changing=changing, signing=signing, omit=omit).values():
        pending = plan.pending
        if pending:
            if (pending.trigger, pending.due_on, pending.basis) == plan.threshold:
                continue
            before = snapshot(pending)
            pending.state = STATE.SUPERSEDED
            pending.active = None
            pending.revision += 1
            pending.reason = "The receipts counted for this interval changed."
            pending.save()
            record_event(
                actor=actor,
                obj=pending,
                action="supplier_comparison.superseded",
                before=before,
                after=snapshot(pending),
                reason=pending.reason,
            )
        if plan.threshold:
            trigger, due_on, basis = plan.threshold
            comparison = Reconfirmation.objects.create(
                qualification=plan.qualification, trigger=trigger, due_on=due_on, basis=basis
            )
            record_event(
                actor=actor,
                obj=comparison,
                action="supplier_comparison.due",
                after=snapshot(comparison),
                reason=f"{comparison.get_trigger_display()} for {plan.qualification.label}.",
            )


def receipt_changed(actor, *supplier_ids, omit=None):
    for supplier in lock_suppliers(*supplier_ids):
        reconcile(actor, supplier, omit=omit)


def lot_changed(actor, lot, *, cancelling=False):
    from quality.services import current_receipt

    receipt = current_receipt(lot)
    if receipt and receipt.supplier_id:
        receipt_changed(actor, receipt.supplier_id, omit=lot.pk if cancelling else None)
