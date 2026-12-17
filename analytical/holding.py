"""Sample holding times of tests (``core.holding``).

A test whose approved method version states a holding time (settings.ANALYTICAL_HOLDING_TIMES)
must start within it after its sample was taken. The time runs from the sampling time recorded
for the sample: the sample's own for a test of a lot, the pull's sample for a stability pull (or,
without one, the start of the day it was pulled), and the start of the day it was sampled for a
reassessment, whose record keeps only that day. Testing starts when an analyst records that it
started (``StartOfTesting``) or, at the latest, when its first replicate or plate set is
recorded; the times are the server's. Every one of them is read again when asked, so nothing here
is stored but the start recorded and the acceptance.

A test started after the deadline is reviewed only after a quality person who recorded none of its
data signs the acceptance of the late start once its results are submitted
(``LateStartAcceptance``, meaning ``late_start_accepted``); otherwise quality records that the
test cannot be completed and it is repeated (a submitted test is returned first; for a result out
of specification the investigation decides whether it is valid). A result reported by a contract
laboratory is not held: its report states when it tested the sample. A test not yet started
shows the deadline, and the reminders list the tests whose holding time ends soon or has ended.
"""

from dataclasses import dataclass
from datetime import datetime, time, timedelta

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Exists, Min, OuterRef
from django.utils import timezone
from django.utils.formats import date_format
from django.utils.module_loading import import_string

from core import holding as core_holding
from core.audit import record_event
from core.services import require_role, sign_transition

from .contracts import CONTRACT
from .gates import data_author_ids
from .models import AnalyticalTest, LateStartAcceptance, Observation, PlateSet, StartOfTesting

ANALYST, QUALITY = "analyst", "quality"
MEANING = "late_start_accepted"
RECORDED, REPLICATE, PLATES = "recorded", "replicate", "plates"
STARTED_HOW = {
    RECORDED: "recorded at the bench",
    REPLICATE: "when its first replicate was recorded",
    PLATES: "when its first plates or tubes went into the incubator",
}
OPEN_STATES = (AnalyticalTest.State.OPEN, AnalyticalTest.State.SUBMITTED)
SELF_ACCEPT = (
    "You recorded or submitted data on this test, or that its testing started. Another quality "
    "person accepts its late start."
)


def when(moment):
    return date_format(timezone.localtime(moment), "Y-m-d H:i T")


def source():
    """The configured source of the method versions' holding times, or None."""
    path = getattr(settings, "ANALYTICAL_HOLDING_TIMES", "")
    return import_string(path)() if path else None


def _day_start(day):
    return timezone.make_aware(datetime.combine(day, time.min))


@dataclass(frozen=True)
class Holding:
    """The holding time of one test, read now."""

    time: core_holding.HoldingTime
    held_from: datetime
    from_day: bool  # the record keeps only the day the sample was taken
    held_from_words: str  # "sampled", "pulled" or "sampled on"
    started_at: datetime | None
    started_how: str  # RECORDED, REPLICATE, PLATES or ""
    acceptance: LateStartAcceptance | None
    # Reported by a contract laboratory: its report, which the reviewer checks, states when it
    # tested the sample; the time the report was entered here is not a start.
    contract: bool = False

    @property
    def start_by(self):
        return self.held_from + self.time.duration

    @property
    def started(self):
        return self.started_at is not None

    @property
    def late(self):
        return not self.contract and self.started and self.started_at > self.start_by

    @property
    def late_by(self):
        return self.started_at - self.start_by if self.late else None

    def passed(self, now=None):
        """Not started and the deadline is behind."""
        return not self.contract and not self.started and (now or timezone.now()) > self.start_by

    @property
    def held_from_text(self):
        """E.g. "sampled 2026-12-07 08:00 UTC" or "pulled on 2026-12-07 (from the start of
        that day)"."""
        if self.from_day:
            day = timezone.localdate(self.held_from).isoformat()
            return f"{self.held_from_words} {day} (from the start of that day)"
        return f"{self.held_from_words} {when(self.held_from)}"

    @property
    def started_text(self):
        return f"{when(self.started_at)}, {STARTED_HOW[self.started_how]}" if self.started else ""

    def status(self, test_state, now=None):
        """(label, tone) of the holding time for display."""
        now = now or timezone.now()
        if self.contract:
            return "Reported by a contract laboratory: its report states when it tested", "neutral"
        if self.late:
            late = core_holding.lateness_text(self.late_by)
            if self.acceptance is not None:
                return f"Started {late} late, accepted by quality", "neutral"
            return f"Started {late} after the holding time", "danger"
        if self.started:
            return "Started within the holding time", "success"
        if test_state not in OPEN_STATES:
            return "Not started", "neutral"
        if now > self.start_by:
            return (
                f"Holding time ended {core_holding.lateness_text(now - self.start_by)} ago",
                "danger",
            )
        left = self.start_by - now
        return (
            f"Start by {when(self.start_by)}",
            "warning" if left.total_seconds() <= 24 * 3600 else "neutral",
        )

    def record(self):
        """What the signed acceptance freezes."""
        return {
            "schema": LateStartAcceptance.SCHEMA,
            "holding_time": self.time.content(),
            "held_from": self.held_from.isoformat(),
            "from_day": self.from_day,
            "start_by": self.start_by.isoformat(),
            "started_at": self.started_at.isoformat(),
            "started_how": self.started_how,
            "late_by_minutes": -(-int(self.late_by.total_seconds()) // 60),
        }


def _versions(test):
    method = (test.requirement or {}).get("method") or {}
    return method.get("code"), method.get("revision")


def holding_times(tests):
    """{test pk: HoldingTime} of the tests whose frozen method version states one."""
    found_source = source()
    if found_source is None or not tests:
        return {}
    wanted = {test.pk: _versions(test) for test in tests}
    found = found_source.holding_times(set(wanted.values()))
    return {pk: core_holding.parse(found[key]) for pk, key in wanted.items() if key in found}


def _held_from(test_ids):
    """{test pk: (moment, from_day, words)}: when each test's sample was taken."""
    rows = AnalyticalTest.objects.filter(pk__in=test_ids).values_list(
        "pk",
        "lot_id",
        "sample__collected_at",
        "pull_id",
        "pull__sample__collected_at",
        "pull__pulled_on",
        "reassessment__sampled_on",
        "cleaning_sample__taken_at",
    )
    found = {}
    for pk, lot_id, collected, pull_id, pull_collected, pulled_on, sampled_on, swabbed in rows:
        if swabbed is not None:
            found[pk] = (swabbed, False, "sampled")
        elif lot_id is not None and collected is not None:
            found[pk] = (collected, False, "sampled")
        elif pull_id is not None and pull_collected is not None:
            found[pk] = (pull_collected, False, "pulled")
        elif pull_id is not None and pulled_on is not None:
            found[pk] = (_day_start(pulled_on), True, "pulled on")
        elif sampled_on is not None:
            found[pk] = (_day_start(sampled_on), True, "sampled on")
    return found


def _starts(test_ids):
    """{test pk: (moment, how)}: the earliest of the start recorded, the first replicate and
    the first plate set."""
    starts = {
        test_id: (at, RECORDED)
        for test_id, at in StartOfTesting.objects.filter(test_id__in=test_ids).values_list(
            "test_id", "started_at"
        )
    }
    for model, field, how in (
        (Observation, "recorded_at", REPLICATE),
        (PlateSet, "started_at", PLATES),
    ):
        firsts = (
            model.objects.filter(test_id__in=test_ids)
            .values("test_id")
            .annotate(first=Min(field))
            .values_list("test_id", "first")
        )
        for test_id, at in firsts:
            if test_id not in starts or at < starts[test_id][0]:
                starts[test_id] = (at, how)
    return starts


def _reported(test_ids):
    """The tests holding a result reported by a contract laboratory (a test never mixes the
    two origins)."""
    return set(
        Observation.objects.filter(test_id__in=test_ids, eligibility__has_key=CONTRACT)
        .values_list("test_id", flat=True)
        .distinct()
    )


def for_tests(tests):
    """{test pk: Holding} of the tests whose method version states a holding time."""
    tests = list(tests)
    times = holding_times(tests)
    if not times:
        return {}
    ids = list(times)
    held = _held_from(ids)
    starts = _starts(ids)
    reported = _reported(ids)
    accepted = {a.test_id: a for a in LateStartAcceptance.objects.filter(test_id__in=ids)}
    result = {}
    for pk, holding_time in times.items():
        if pk not in held:
            continue
        moment, from_day, words = held[pk]
        started_at, how = starts.get(pk, (None, ""))
        result[pk] = Holding(
            holding_time,
            moment,
            from_day,
            words,
            started_at,
            how,
            accepted.get(pk),
            contract=pk in reported,
        )
    return result


# The window of "ends soon": the work list's Holding time filter and the analyst's dashboard.
ENDS_SOON = timedelta(hours=24)


def awaiting_start(until=None):
    """[(test, Holding)] of the open tests whose lot, pull or reassessment is still in progress,
    whose method version states a sample holding time and on which testing has not started,
    soonest deadline first. With ``until`` (a moment), only those whose holding time ends by
    then or has ended. A test whose requirement a supplier's result stands in for takes no work
    and is left out. The number of queries does not grow with the number of tests."""
    from .services import IN_PROGRESS_SUBJECT  # services imports this module
    from .views import mark_supplier_results

    found_source = source()
    if found_source is None:
        return []
    candidates = (
        AnalyticalTest.objects.filter(IN_PROGRESS_SUBJECT, state=AnalyticalTest.State.OPEN)
        .exclude(Exists(StartOfTesting.objects.filter(test=OuterRef("pk"))))
        .exclude(Exists(Observation.objects.filter(test=OuterRef("pk"))))
        .exclude(Exists(PlateSet.objects.filter(test=OuterRef("pk"))))
    )
    # Only the tests whose method version states a holding time are loaded in full.
    versions = {
        pk: (code, revision)
        for pk, code, revision in candidates.values_list(
            "pk", "requirement__method__code", "requirement__method__revision"
        )
    }
    held = found_source.holding_times(set(versions.values()))
    wanted = [pk for pk, version in versions.items() if version in held]
    if not wanted:
        return []
    tests = mark_supplier_results(
        AnalyticalTest.objects.filter(pk__in=wanted)
        .select_related(
            "lot",
            "sample",
            "pull__study__lot",
            "pull__timepoint__condition",
            "reassessment__lot",
            "cleaning_sample__verification__version__plan",
        )
        .order_by("pk")
    )
    found = for_tests(tests)
    pending = [
        (test, found[test.pk])
        for test in tests
        if test.pk in found and not test.supplier_result and not found[test.pk].started
    ]
    if until is not None:
        pending = [(test, holding) for test, holding in pending if holding.start_by <= until]
    return sorted(pending, key=lambda pair: (pair[1].start_by, pair[0].pk))


def of(test):
    """The test's Holding, or None when its method version states no holding time."""
    return for_tests([test]).get(test.pk)


def review_refusal(test, found=None):
    """Why the test cannot be reviewed for its holding time, or None: it started after the
    deadline and quality has not accepted the late start."""
    found = found or of(test)
    if found is None or not found.late or found.acceptance is not None:
        return None
    return (
        f"Testing started {core_holding.lateness_text(found.late_by)} after the sample's "
        f"holding time of {found.time.text} ended (start by {when(found.start_by)}, started "
        f"{when(found.started_at)}). {next_step(test)}"
    )


def next_step(test):
    """What follows a late start, by where the test stands."""
    if test.state == AnalyticalTest.State.OPEN:
        return (
            "Once the results are submitted, a quality person accepts the late start before "
            "they are reviewed. If the sample may no longer give a valid result, quality records "
            "now that the test cannot be completed."
        )
    if test.conforms is False:
        return (
            "A quality person accepts the late start before the result is reviewed; the "
            "investigation then decides whether the result is valid."
        )
    return (
        "A quality person accepts the late start before the result is reviewed. To repeat the "
        "test instead, a reviewer returns it and quality records that it cannot be completed."
    )


def start_refusal(test, found=None):
    """Why an analyst cannot record now that testing started, or None."""
    if test.state != AnalyticalTest.State.OPEN:
        return "Only an open test takes the start of testing."
    found = found or of(test)
    if found is None:
        return "This test's method version states no sample holding time."
    if found.started:
        return f"Testing already started: {found.started_text}."
    return None


def accept_refusal(actor, test, found=None):
    """Why ``actor`` cannot accept the test's late start now, or None."""
    if test.state != AnalyticalTest.State.SUBMITTED:
        return (
            "A late start is accepted once the test's results are submitted, before their review."
        )
    found = found or of(test)
    if found is None:
        return "This test's method version states no sample holding time."
    if found.contract:
        return (
            "A result reported by a contract laboratory is not held for the holding time: its "
            "report states when it tested the sample."
        )
    if found.acceptance is not None:
        return "Quality already accepted this test's late start."
    if not found.started:
        return "Testing has not started on this test."
    if not found.late:
        return "Testing started within the holding time; there is no late start to accept."
    if actor.pk in data_author_ids(test):
        return SELF_ACCEPT
    return None


def _raise(refusal):
    if refusal:
        raise ValidationError(refusal)


def record_start(*, actor, test, expected_revision):
    """An analyst records that testing started on an open test whose method version states a
    holding time, at the server's time, once."""
    from .services import STALE, _lock_subjects, supplier_refusal  # services imports this module

    require_role(actor, ANALYST)
    with transaction.atomic():
        # The account first, as every other writer of a test's evidence takes it.
        get_user_model().objects.select_for_update(no_key=True).get(pk=actor.pk)
        locked = AnalyticalTest.objects.select_for_update().get(pk=test.pk)
        if expected_revision is not None and locked.revision != expected_revision:
            raise ValidationError(STALE)
        _lock_subjects(locked)
        _raise(supplier_refusal(locked))
        found = of(locked)
        _raise(start_refusal(locked, found))
        start = StartOfTesting.objects.create(test=locked, started_by=actor)
        locked.revision += 1
        locked.save()
        record_event(
            actor=actor,
            action="test.started",
            obj=locked,
            after={
                "started_at": start.started_at.isoformat(),
                "start_by": found.start_by.isoformat(),
                "holding_time": found.time.content(),
                "late": start.started_at > found.start_by,
            },
        )
        return start


def accept_late_start(*, actor, pin, test, expected_revision, reason):
    """Quality signs the acceptance of a test started after its sample's holding time, so that
    its result can be reviewed. The signer recorded none of the test's data."""
    from .services import _lock_evidence  # services imports this module

    held = {}

    def apply(locked):
        _lock_evidence(locked)
        found = of(locked)
        _raise(accept_refusal(actor, locked, found))
        held["acceptance"] = LateStartAcceptance.objects.create(
            test=locked, record=found.record(), reason=reason, accepted_by=actor
        )
        # What was accepted, beside the signed test revision.
        record_event(
            actor=actor,
            action="test.late_start_accepted",
            obj=locked,
            after=held["acceptance"].record,
            reason=reason,
        )

    sign_transition(
        actor=actor,
        pin=pin,
        obj=test,
        expected_revision=expected_revision,
        meaning=MEANING,
        reason=reason,
        permission=QUALITY,
        apply=apply,
    )
    return held["acceptance"]
