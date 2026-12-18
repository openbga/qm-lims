"""The quantity of sample each test used, and what it was taken from: for a test of a lot, the
test's own sample or one of its aliquots (21 CFR 211.194(a)(3), "a statement of the weight or
measure of sample used for each test, where appropriate"; 211.194(e) for stability testing).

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
``of_sample`` (settings.SAMPLING_TESTING).

A test of a stability pull takes its portion from the material pulled, and a test of a
reassessment from the sample taken for it, as their sources describe them (``material`` of
settings.ANALYTICAL_STABILITY_PULLS and settings.ANALYTICAL_REASSESSMENTS): recorded while the test
is open and the pull or reassessment still takes testing. What is left of it is the quantity
recorded less what every test of that pull or reassessment used, in a unit of its kind; a pull
recorded in a unit the laboratory does not count in (tablets, for example) takes any unit and
nothing is deducted. Recording and withdrawing lock the account, the test and the pull (with its
study) or the reassessment, so what is left is read under the lock every writer takes.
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
from laboratory.stock import convert, portion_refusal, portion_units, quantity_text, unit_of

from .contracts import reassessments, stability_pulls
from .models import AnalyticalTest, SampleUse, SampleUseWithdrawal

ANALYST = "analyst"
SAMPLE = "sample"
ALIQUOT = "aliquot-"
# What a test of a stability pull or a reassessment takes its portion from.
MATERIAL = "material"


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


CLEANING_SAMPLE = (
    "A swab or rinse sample is taken for its tests and has no quantity to deduct: no quantity "
    "used is recorded on it."
)
READ_WITH = (
    "sample",
    "aliquot",
    "recorded_by",
    "withdrawal__withdrawn_by",
    "test__pull__study",
    "test__pull__timepoint__condition",
    "test__reassessment",
)


def of_test(test):
    """The test's uses, withdrawn ones included, in the order used."""
    return list(
        SampleUse.objects.filter(test_id=test.pk)
        .select_related(*READ_WITH)
        .order_by("used_at", "pk")
    )


def _subject_uses(pull_id=None, reassessment_id=None):
    """The uses of every test of the pull or of the reassessment (one of them is given)."""
    if pull_id is not None:
        return SampleUse.objects.filter(test__pull_id=pull_id)
    if reassessment_id is None:
        raise ValueError("Name the stability pull or the reassessment whose uses are read.")
    return SampleUse.objects.filter(test__reassessment_id=reassessment_id)


def of_subject(*, pull=None, reassessment=None):
    """Every use of the tests of the stability pull or of the reassessment, withdrawn ones
    included, in the order used: what the pull's and the reassessment's pages list."""
    return list(
        _subject_uses(
            pull_id=pull.pk if pull is not None else None,
            reassessment_id=reassessment.pk if reassessment is not None else None,
        )
        .select_related(*READ_WITH)
        .order_by("used_at", "pk")
    )


def summary(uses):
    """The uses that stand, in words: "250 mg of S-1-A1; 1.2 g of S-1", or ""."""
    return "; ".join(
        f"{use.amount} of {use.taken_from}" for use in uses if withdrawal_of(use) is None
    )


# --- What a test of a stability pull or a reassessment takes its portion from ----------------


def _door(test=None, *, pull=None, reassessment=None):
    """The configured source of the pull or the reassessment (the test's, or the one given)
    when it describes the material its tests use (``material``), else None."""
    if test is not None and test.cleaning_sample_id is not None:
        return None  # a cleaning sample records no quantity (``record_refusal``)
    is_pull = pull is not None or (test is not None and test.pull_id is not None)
    try:
        door = stability_pulls() if is_pull else reassessments()
    except ValidationError:
        return None
    return door if hasattr(door, "material") else None


@dataclass(frozen=True)
class Held:
    """What a test of a stability pull or a reassessment takes its portion from: the material
    pulled or the sample taken for the reassessment, with what is left of it. It answers as
    ``sampling.aliquots.Source`` does, so the form and the panel treat both alike."""

    key: str
    aliquot_id: None
    identifier: str
    title: str
    url: str
    unit: str  # the unit it is counted in; "" when its recorded unit is not one the lab counts
    recorded: str  # the quantity as recorded: "30 tablets"
    left: Decimal | None  # None when not counted: nothing is deducted from it
    since: datetime | None
    since_words: str
    ended: str
    refusal: str | None

    @property
    def label(self):
        what = f"{self.title} {self.identifier}"
        if self.left is None:
            return f"{what} · {self.recorded or 'quantity not recorded'}, nothing deducted"
        return f"{what} · {quantity_text(self.left, self.unit)} left"

    @property
    def left_text(self):
        return quantity_text(self.left, self.unit) if self.left is not None else ""

    def units(self):
        """The units a portion of it is given in: of the kind it is counted in, or any."""
        return portion_units(self.unit)

    def quantity_refusal(self, quantity, unit):
        """{field: message} when ``quantity`` in ``unit`` cannot be taken from it, else {}."""
        return portion_refusal(self.identifier, self.unit, self.left, quantity, unit)


def _held(found, uses):
    """``found`` (a ``contracts.Material``) with what is left of it after the standing ``uses``
    of its tests."""
    counted = unit_of(found.unit) if found.quantity is not None else ""
    left = None
    if counted:
        left = convert(found.quantity, found.unit, counted)
        for quantity, unit in uses.filter(withdrawal__isnull=True).values_list(
            "quantity", "quantity_unit"
        ):
            used = convert(quantity, unit, counted)
            if used is None:  # a unit of another kind: what is left is not known
                left = None
                break
            left -= used
    recorded = f"{plain(found.quantity)} {found.unit}".strip() if found.quantity is not None else ""
    return Held(
        key=MATERIAL,
        aliquot_id=None,
        identifier=found.identifier,
        title=found.title,
        url=found.url,
        unit=counted if left is not None else "",
        recorded=recorded,
        left=left,
        since=found.since,
        since_words=found.since_words,
        ended="",
        refusal=f"Nothing is left of {found.identifier}."
        if left is not None and left <= 0
        else None,
    )


def held(*, pull=None, reassessment=None):
    """What is left of the stability pull or of the reassessment's sample after what its tests
    used (``Held``), or None where its source describes no material."""
    door = _door(pull=pull, reassessment=reassessment)
    if door is None:
        return None
    subject = pull if pull is not None else reassessment
    uses = _subject_uses(
        pull_id=pull.pk if pull is not None else None,
        reassessment_id=reassessment.pk if reassessment is not None else None,
    )
    return _held(door.material(subject), uses)


def _subject(test):
    return test.pull if test.pull_id is not None else test.reassessment


def record_refusal(test):
    """Why no quantity of sample is recorded on the test now, or None. Read again under the
    locks by ``record_use``."""
    from .services import subject_refusal, supplier_refusal  # services imports testing modules

    if test.state != AnalyticalTest.State.OPEN:
        return f"{test.label} is {test.get_state_display().lower()}: it records nothing more."
    if refusal := subject_refusal(test) or supplier_refusal(test):
        return refusal
    if test.cleaning_sample_id is not None:
        return CLEANING_SAMPLE
    if (material() if test.lot_id is not None else _door(test)) is None:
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
    """What the test may take its portion from, each with what is left and why not, if so: the
    sample or its aliquots for a test of a lot, the pull or the reassessment's sample otherwise."""
    if test.lot_id is None:
        door = _door(test)
        if door is None:
            return []
        return [
            _held(
                door.material(_subject(test)),
                _subject_uses(pull_id=test.pull_id, reassessment_id=test.reassessment_id),
            )
        ]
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


def _aliquot_id(source, test):
    if test.lot_id is None:
        if source == MATERIAL:
            return None
        what = (
            "the stability pull" if test.pull_id is not None else f"the {test.holder_word} sample"
        )
        raise ValidationError({"source": f"Choose {what}: the test takes its portion from it."})
    if source == SAMPLE:
        return None
    if isinstance(source, str) and source.startswith(ALIQUOT) and source[len(ALIQUOT) :].isdigit():
        return int(source[len(ALIQUOT) :])
    raise ValidationError({"source": "Choose the sample or one of its aliquots."})


def _lock(actor, test):
    """The account, the test and what it belongs to (its lot, its stability pull with the
    pull's study, or its reassessment), refused when that takes no more testing."""
    from .services import _bump, _lock_subjects  # services imports testing modules

    lock_account(actor)
    locked = AnalyticalTest.objects.select_for_update().get(pk=test.pk)
    subjects = _lock_subjects(locked)
    return locked, subjects, lambda: _bump(*subjects)


def _source_now(locked, subjects, aliquot_id=None):
    """What the locked test takes its portion from, with what is left of it, read under the
    locks: for a test of a lot the sample and the aliquot are locked after the lot, as every
    writer of what is left takes them; for a test of a pull or a reassessment, ``_lock``
    already holds it. None where the deployment describes no material."""
    if locked.lot_id is not None:
        found = material()
        return found.lock(locked.sample, aliquot_id) if found is not None else None
    door = _door(locked)
    if door is None:
        return None
    return _held(
        door.material(subjects[0]),
        _subject_uses(pull_id=locked.pull_id, reassessment_id=locked.reassessment_id),
    )


def _touch(test):
    test.revision += 1
    test.save(update_fields=["revision"])


def record_use(*, actor, test, source, quantity, quantity_unit, used_at, note=""):
    """Record the quantity of sample an open test used, and what it was taken from
    (``source``: "sample" or "aliquot-<id>" for a test of a lot, ``MATERIAL`` for a test of a
    stability pull or a reassessment)."""
    require_role(actor, ANALYST)
    aliquot_id = _aliquot_id(source, test)
    quantity = _quantity(quantity)
    with transaction.atomic():
        locked, subjects, bump = _lock(actor, test)
        _raise(record_refusal(locked))
        found = _source_now(locked, subjects, aliquot_id)
        if found.refusal:
            raise ValidationError({"source": found.refusal})
        if errors := found.quantity_refusal(quantity, quantity_unit):
            raise ValidationError(errors)
        if used_at is None:
            raise ValidationError({"used_at": "Enter when the portion was used."})
        if used_at > timezone.now():
            raise ValidationError({"used_at": "The time used cannot be in the future."})
        # Times are entered to the minute: the minute the source arrived or was taken counts.
        if found.since is not None and used_at < found.since.replace(second=0, microsecond=0):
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
        left = _source_now(locked, subjects, aliquot_id)
        record_event(
            actor=actor,
            action="sample_use.recorded",
            obj=locked,
            after={
                "sample_use": use.pk,
                "sample": locked.sample.reference if locked.sample_id else None,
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
        locked, subjects, bump = _lock(actor, use.test)
        # The sample and the aliquot after the lot, as every writer of what is left takes them.
        _source_now(locked, subjects, use.aliquot_id)
        use = SampleUse.objects.select_related(*READ_WITH).get(pk=use.pk)
        _raise(withdraw_refusal(use, locked))
        withdrawal = SampleUseWithdrawal.objects.create(
            use=use, reason=reason.strip(), withdrawn_by=actor
        )
        _touch(locked)
        bump()
        left = _source_now(locked, subjects, use.aliquot_id)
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
