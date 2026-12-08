"""The quantity of a lot sample each test used, and what it was taken from: the test's own sample
or one of its aliquots (21 CFR 211.194(a)(3), "a statement of the weight or measure of sample used
for each test, where appropriate").

An analyst records it on an open test of a lot in quarantine: what the portion was taken from,
the quantity in a unit of the kind the sample was received in (converted exactly; in any unit for
a sample whose receipt was not recorded, from which nothing is deducted), when it was used and an
optional note. A test may record several, a portion for each preparation for example. A quantity
is refused beyond what is left of what it is taken from: for the sample, the quantity received
less its aliquots and what tests used from it directly; for an aliquot, its quantity less what
tests used from it. Nothing is taken from a sample disposed of or whose receipt is not accepted,
nor from an aliquot disposed of or withdrawn; an aliquot recorded used up still takes the uses
that used it up. Whoever records a use generated the test's data and does not review it.

A use recorded in error is withdrawn with a reason while the test is open: it stays in the record,
marked withdrawn, and its quantity counts as left again. Recording and withdrawing lock the
account, the test, its lot, the sample and the aliquot, in that order, advance the test's and the
lot's revisions and are audited. Uses are never changed or deleted (migration 0021).

Testing never imports sampling: what a portion is taken from and what is left of it come from
settings.ANALYTICAL_SAMPLE_MATERIAL (``sources``, ``lock``); sampling reads the uses back through
``of_sample`` (settings.SAMPLING_TESTING). Tests of stability pulls and of reassessments record no
quantity here.
"""

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import transaction
from django.urls import reverse
from django.utils import timezone
from django.utils.module_loading import import_string

from catalog.units import plain
from core.audit import record_event
from core.services import require_role
from laboratory.services import lock_account

from .models import AnalyticalTest, SampleUse, SampleUseWithdrawal

ANALYST = "analyst"
SAMPLE = "sample"
ALIQUOT = "aliquot-"


def material():
    """The configured source of what a test's portion is taken from
    (settings.ANALYTICAL_SAMPLE_MATERIAL), or None: then no quantity is recorded."""
    path = getattr(settings, "ANALYTICAL_SAMPLE_MATERIAL", "")
    return import_string(path)() if path else None


def _raise(refusal):
    if refusal:
        raise ValidationError(refusal)


# --- Reading ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class Use:
    """A use as sampling reads it: what it took from, how much, and which test."""

    aliquot_id: int | None
    quantity: Decimal
    unit: str
    withdrawn: bool
    test_label: str
    test_code: str
    test_url: str
    used_at: datetime
    recorded_by: object
    note: str


def of_sample(sample):
    """Every use of the sample and of its aliquots, withdrawn ones included, in the order used."""
    rows = (
        SampleUse.objects.filter(sample_id=sample.pk)
        .select_related("test", "withdrawal", "recorded_by")
        .order_by("used_at", "pk")
    )
    return [
        Use(
            aliquot_id=row.aliquot_id,
            quantity=row.quantity,
            unit=row.quantity_unit,
            withdrawn=withdrawal_of(row) is not None,
            test_label=row.test.label,
            test_code=row.test.test_code,
            test_url=reverse("analytical:test_detail", args=[row.test_id]),
            used_at=row.used_at,
            recorded_by=row.recorded_by,
            note=row.note,
        )
        for row in rows
    ]


def withdrawal_of(use):
    try:
        return use.withdrawal
    except SampleUseWithdrawal.DoesNotExist:
        return None


def of_test(test):
    """The test's uses, withdrawn ones included, in the order used."""
    return list(
        SampleUse.objects.filter(test_id=test.pk)
        .select_related("sample", "aliquot", "recorded_by", "withdrawal__withdrawn_by")
        .order_by("used_at", "pk")
    )


def summary(uses):
    """The uses that stand, in words: "250 mg of S-1-A1; 1.2 g of S-1", or ""."""
    return "; ".join(
        f"{use.amount} of {use.taken_from}" for use in uses if withdrawal_of(use) is None
    )


def record_refusal(test):
    """Why no quantity of sample is recorded on the test now, or None. Read again under the
    locks by ``record_use``."""
    from .services import subject_refusal, supplier_refusal  # services imports testing modules

    if test.lot_id is None:
        return (
            "The quantity of sample used is recorded on the tests of a lot, not on those of a "
            "stability pull or a reassessment."
        )
    if test.state != AnalyticalTest.State.OPEN:
        return f"{test.label} is {test.get_state_display().lower()}: it records nothing more."
    if refusal := subject_refusal(test) or supplier_refusal(test):
        return refusal
    if material() is None:
        return "Sample quantities are not configured in this deployment."
    return None


def withdraw_refusal(use, test=None):
    """Why the use cannot be withdrawn now, or None."""
    from .services import subject_refusal

    test = test or use.test
    if withdrawal_of(use) is not None:
        return "This use was already withdrawn."
    if test.state != AnalyticalTest.State.OPEN:
        return (
            f"{test.label} is {test.get_state_display().lower()}: what it used is kept as recorded."
        )
    return subject_refusal(test)


def sources(test):
    """What the test may take its portion from, each with what is left and why not, if so."""
    found = material()
    return found.sources(test.sample) if found is not None else []


# --- Recording -------------------------------------------------------------------------------


def _quantity(quantity):
    try:
        quantity = Decimal(quantity)
    except ArithmeticError, TypeError, ValueError:
        raise ValidationError({"quantity": "Enter the quantity used as a number."}) from None
    if not quantity.is_finite() or quantity <= 0:
        raise ValidationError({"quantity": "Enter the quantity used, more than zero."})
    if quantity.as_tuple().exponent < -4:
        raise ValidationError({"quantity": "Give the quantity with at most 4 decimals."})
    if quantity >= Decimal("1e10"):
        raise ValidationError({"quantity": "Enter a quantity of less than 10 digits."})
    return quantity


def _aliquot_id(source):
    if source == SAMPLE:
        return None
    if isinstance(source, str) and source.startswith(ALIQUOT) and source[len(ALIQUOT) :].isdigit():
        return int(source[len(ALIQUOT) :])
    raise ValidationError({"source": "Choose the sample or one of its aliquots."})


def _lock(actor, test):
    """The account, the test and its lot; the test must still take a use."""
    from .services import _bump, _lock_subjects  # services imports testing modules

    lock_account(actor)
    locked = AnalyticalTest.objects.select_for_update().get(pk=test.pk)
    if locked.lot_id is None:
        _raise(record_refusal(locked))
    subjects = _lock_subjects(locked)
    return locked, lambda: _bump(*subjects)


def _touch(test):
    test.revision += 1
    test.save(update_fields=["revision"])


def record_use(*, actor, test, source, quantity, quantity_unit, used_at, note=""):
    """Record the quantity of sample an open test of a lot used, and what it was taken from
    (``source``: "sample" or "aliquot-<id>")."""
    require_role(actor, ANALYST)
    aliquot_id = _aliquot_id(source)
    quantity = _quantity(quantity)
    with transaction.atomic():
        locked, bump = _lock(actor, test)
        _raise(record_refusal(locked))
        found = material().lock(locked.sample, aliquot_id)
        if found.refusal:
            raise ValidationError({"source": found.refusal})
        if errors := found.quantity_refusal(quantity, quantity_unit):
            raise ValidationError(errors)
        if used_at is None:
            raise ValidationError({"used_at": "Enter when the portion was used."})
        if used_at > timezone.now():
            raise ValidationError({"used_at": "The time used cannot be in the future."})
        # Times are entered to the minute: the minute the source arrived or was taken counts.
        if used_at < found.since.replace(second=0, microsecond=0):
            raise ValidationError(
                {"used_at": f"Nothing was used from {found.identifier} before {found.since_words}."}
            )
        use = SampleUse(
            test=locked,
            sample_id=locked.sample_id,
            aliquot_id=aliquot_id,
            quantity=quantity,
            quantity_unit=quantity_unit,
            used_at=used_at,
            note=(note or "").strip(),
            recorded_by=actor,
        )
        use.full_clean()
        use.save()
        _touch(locked)
        bump()
        left = material().lock(locked.sample, aliquot_id)
        record_event(
            actor=actor,
            action="sample_use.recorded",
            obj=locked,
            after={
                "sample_use": use.pk,
                "sample": locked.sample.reference,
                "taken_from": found.identifier,
                "quantity": plain(use.quantity),
                "unit": use.quantity_unit,
                "used_at": use.used_at.isoformat(),
                "note": use.note,
                "left": plain(left.left) if left.left is not None else None,
                "left_unit": left.unit or None,
            },
            reason=use.note or f"{use.amount} of {found.identifier} used",
        )
        return use


def withdraw_use(*, actor, use, reason):
    """Withdraw a use recorded in error, while its test is open: it stays, marked withdrawn, and
    its quantity counts as left again."""
    require_role(actor, ANALYST)
    if not (reason or "").strip():
        raise ValidationError({"reason": "A reason is required."})
    with transaction.atomic():
        locked, bump = _lock(actor, use.test)
        # The sample and the aliquot after the lot, as every writer of what is left takes them.
        source = material()
        if source is not None:
            source.lock(locked.sample, use.aliquot_id)
        use = SampleUse.objects.select_related("sample", "aliquot").get(pk=use.pk)
        _raise(withdraw_refusal(use, locked))
        withdrawal = SampleUseWithdrawal.objects.create(
            use=use, reason=reason.strip(), withdrawn_by=actor
        )
        _touch(locked)
        bump()
        left = source.lock(locked.sample, use.aliquot_id) if source is not None else None
        record_event(
            actor=actor,
            action="sample_use.withdrawn",
            obj=locked,
            after={
                "sample_use": use.pk,
                "taken_from": use.taken_from,
                "quantity": plain(use.quantity),
                "unit": use.quantity_unit,
                "left": plain(left.left) if left is not None and left.left is not None else None,
                "left_unit": (left.unit or None) if left is not None else None,
            },
            reason=withdrawal.reason,
        )
        return withdrawal
