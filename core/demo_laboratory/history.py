"""Six months of synthetic scenarios for Lots and investigations.

The dates the scenarios represent are separate audit evidence. The services use the real clock
for each signature and transition, including for checking the versions and qualifications in use.
"""

from django.db import transaction
from django.views.decorators.debug import sensitive_variables

from analytical import services as analytical
from core.audit import record_event
from planning import services as planning
from planning.figures import DEMO_DAY_ACTION, DEMO_REVIEW_ACTION
from planning.models import Waiting

from .lots import CONFORMING, OUT_OF_SPECIFICATION, Lots

FORCE = "break-force"


@transaction.atomic
def _scenario_day(ctx, record, offset, *, actor, conclusion=None):
    day = ctx.day(offset).isoformat()
    dates = {"day": day}
    if conclusion is not None:
        dates["concluded"] = ctx.day(conclusion).isoformat()
    record_event(
        actor=actor,
        action=DEMO_DAY_ACTION,
        obj=record,
        after=dates,
        reason=ctx.reason(f"scenario day {day} for the quality figures"),
    )


@transaction.atomic
def _review_days(ctx, test, *, assigned, due, reviewed):
    """The demonstration's separate calendar, recorded by the reviewing account."""
    dates = {"assigned": assigned, "due": due, "reviewed": reviewed}
    record_event(
        actor=ctx.people["reviewer"],
        action=DEMO_REVIEW_ACTION,
        obj=test,
        after={key: ctx.day(offset).isoformat() for key, offset in dates.items()},
        reason=ctx.reason(f"scenario day {ctx.day(reviewed)} for the review"),
    )


def _reviewed_set(lots, tests, offset):
    lots.recorded(tests, review=True)
    for code, test in tests.items():
        # A two-day deadline. The dimension check takes one day longer.
        _review_days(
            lots.ctx,
            test,
            assigned=offset - 4,
            due=offset - 2,
            reviewed=offset - (1 if code == "length" else 2),
        )


@sensitive_variables()
def _failing_force(lots, test, offset, outcome=""):
    ctx = lots.ctx
    lots.record(test, OUT_OF_SPECIFICATION[FORCE])
    submitted, investigation = lots.submit(test)
    _scenario_day(ctx, submitted, offset, actor=submitted.submitted_by)
    lots.review(test)
    _review_days(ctx, test, assigned=offset - 1, due=offset + 1, reviewed=offset)
    if not outcome:
        _scenario_day(ctx, investigation, offset, actor=lots.analyst)
        return

    analytical.add_entry(
        actor=lots.analyst,
        investigation=investigation,
        kind="assessment",
        text=ctx.reason("examined the fixture and checked the original result"),
    )
    signer = {"actor": ctx.people["quality"], "pin": ctx.pin("quality")}
    cause = ""
    if outcome == "invalidated":
        cause = ctx.reason("the fixture was found misaligned")
        investigation.refresh_from_db()
        analytical.authorize_retest(
            **signer,
            investigation=investigation,
            expected_revision=investigation.revision,
            kind="retest",
            reason=cause,
        )
        retest = investigation.tests.get()
        lots.record(retest, CONFORMING[FORCE])
        lots.submit(retest)
        lots.review(retest)
        _review_days(ctx, retest, assigned=offset, due=offset + 1, reviewed=offset + 1)
    investigation.refresh_from_db()
    analytical.conclude(
        **signer,
        investigation=investigation,
        expected_revision=investigation.revision,
        outcome=outcome,
        assignable_cause=cause,
        reason=ctx.reason("independent conclusion of the tensile force investigation"),
        no_nonconformance_reason=ctx.reason("tracked as a synthetic training case"),
    )
    _scenario_day(
        ctx,
        investigation,
        offset,
        actor=signer["actor"],
        conclusion=offset + (1 if outcome == "invalidated" else 3),
    )


def seed_quality_history(ctx):
    lots = Lots(ctx)
    quality = ctx.people["quality"]
    thresholds = planning.current_thresholds()
    if thresholds[Waiting.INVESTIGATION] is None:
        [threshold] = planning.set_thresholds(
            actor=quality,
            days={Waiting.INVESTIGATION: 7},
            expected={queue: value.pk if value else None for queue, value in thresholds.items()},
            reason=ctx.reason("draw attention to investigations waiting over one week"),
        )
        _scenario_day(ctx, threshold, -180, actor=quality)
    for month, offset in enumerate((-7, -37, -67, -97, -127, -157), start=1):
        released, tests = lots.received_with_tests(
            f"H{month}-R", received_on=ctx.day(offset - 3 - month)
        )
        if month <= 2:
            original = tests.pop(FORCE)
            _failing_force(lots, original, offset - 2, outcome="invalidated")
        _reviewed_set(lots, tests, offset)
        _scenario_day(ctx, lots.dispose(released), offset, actor=quality)

        rejected, tests = lots.received_with_tests(
            f"H{month}-F", received_on=ctx.day(offset - 8 - month)
        )
        original = tests.pop(FORCE)
        _reviewed_set(lots, tests, offset)
        _failing_force(lots, original, offset - 4, outcome="confirmed")
        _scenario_day(ctx, lots.reject(rejected, grounds="results"), offset, actor=quality)

    # The live scenario supplies an open case in the selected period. Add one in the previous
    # period as well, so the distinction between all failures and concluded ones can be seen.
    _, tests = lots.received_with_tests("H2-O", received_on=ctx.day(-44))
    _reviewed_set(lots, {code: test for code, test in tests.items() if code != FORCE}, -38)
    _failing_force(lots, tests[FORCE], -39)
    ctx.write("Six months of synthetic lot and investigation scenarios seeded.")
