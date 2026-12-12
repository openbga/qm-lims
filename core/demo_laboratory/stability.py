"""A stability study with work waiting: a pull due now and a pull awaiting acceptance."""

from datetime import timedelta
from decimal import Decimal

from django.views.decorators.debug import sensitive_variables

from analytical import services as analytical
from analytical.contracts import resolve_pull
from stability import services

# Time zero is a month back. The first pull (14 days) was collected on its due date and waits for
# acceptance; the second (30 days, window 7) is due today, so it is inside its window from 7
# days before to 7 days after the seed's day. The third (90 days) is upcoming.
START_DAYS_AGO = 30
PULLED_AT = 14
DUE_AT = 30
UPCOMING_AT = 90
WINDOW_DAYS = 7
TESTS = ["length", "break-force"]
# What the analyst records on the pulled time point: both conform to the housing specification.
RECORDED = {"length": Decimal("10.02"), "break-force": Decimal("61.8")}


@sensitive_variables()
def seed_stability(ctx, lot):
    """Draft, approve and start a stability protocol on ``lot`` and pull its first time point.

    The protocol is drafted by the configuration author and approved by quality; the analyst
    pulls. No one accepts the pull, so it stays awaiting acceptance.
    """
    author = ctx.people["config_author"]
    code = ctx.number("STAB-DEMO")
    protocol = services.create_protocol(
        actor=author,
        code=code,
        title="Synthetic moulded housing stability protocol",
        product=lot.material,
        document_ref=ctx.number("DOC-STAB r1"),
        document_url="",
        test_profile_ref="",
        specification=ctx.materials["syn-housing"].specifications.get(),
        basis=ctx.reason("illustrative schedule, not a regulatory default"),
        reason=ctx.reason("draft stability protocol"),
    )
    condition = services.add_condition(
        actor=author,
        protocol=protocol,
        label="Long-term",
        setpoint="Synthetic condition, 25 C and 60 % relative humidity",
        temperature_c=Decimal("25.0"),
        humidity_pct=Decimal("60.0"),
        reason=ctx.reason("storage condition"),
    )
    for label, interval, window in (
        (f"{PULLED_AT} days", PULLED_AT, 0),
        (f"{DUE_AT} days", DUE_AT, WINDOW_DAYS),
        (f"{UPCOMING_AT} days", UPCOMING_AT, WINDOW_DAYS),
    ):
        services.add_timepoint(
            actor=author,
            protocol=protocol,
            condition=condition,
            label=label,
            interval_days=interval,
            window_days=window,
            test_codes=TESTS,
            reason=ctx.reason(f"time point {label}"),
        )
    protocol.refresh_from_db()
    protocol = services.approve_protocol(
        actor=ctx.people["quality"],
        pin=ctx.pin("quality"),
        protocol=protocol,
        expected_revision=protocol.revision,
        reason=ctx.reason("approve stability protocol"),
    )
    study = services.start_study(
        actor=author,
        identifier=ctx.number("STAB-STUDY-1"),
        protocol=protocol,
        lot=lot,
        container_closure="Synthetic sealed bag",
        start_date=ctx.day(-START_DAYS_AGO),
        reason=ctx.reason("start stability study"),
    )
    pulled = services.record_pull(
        actor=ctx.people["analyst"],
        pull=study.pulls.get(timepoint__interval_days=PULLED_AT),
        pulled_on=ctx.day(-START_DAYS_AGO) + timedelta(days=PULLED_AT),
        quantity=Decimal("3"),
        quantity_unit="units",
        storage_location="Synthetic stability shelf",
        reason=ctx.reason("pull collected on its due date"),
    )
    analyst = ctx.people["analyst"]
    tests = analytical.assign_pull_tests(
        actor=analyst,
        pull=pulled,
        reason=ctx.reason("tests of the time point"),
        criteria_hash=analytical.pull_criteria_hash(resolve_pull(pulled)[0]),
    )
    for test in tests:
        analytical.record_observation(
            actor=analyst,
            test=test,
            value=RECORDED[test.test_code],
            raw_reference=f"{ctx.number('NB-STAB')}-{test.pk} p1",
            reason=ctx.reason("original observation"),
        )
        test.refresh_from_db()
        test, _ = analytical.submit_test(
            actor=analyst,
            test=test,
            expected_revision=test.revision,
            reason=ctx.reason("submitted for review"),
        )
        test.refresh_from_db()
        analytical.review_test(
            actor=ctx.people["reviewer"],
            pin=ctx.pin("reviewer"),
            test=test,
            expected_revision=test.revision,
            reason=ctx.reason("independent review of the original data"),
        )
    pulled.refresh_from_db()
    due = study.pulls.get(timepoint__interval_days=DUE_AT)
    ctx.write(f"Stability: {study.identifier}, one pull due now, one awaiting acceptance")
    return {"study": study, "due": due, "pulled": pulled}
