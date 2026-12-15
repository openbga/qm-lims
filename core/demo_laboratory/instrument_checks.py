"""Two additional synthetic balances, one with a check due after a signed return."""

from django.views.decorators.debug import sensitive_variables

from laboratory import instrument_checks as checks
from laboratory import services

from .resources import _accept, _calibration, _register


@sensitive_variables()
def seed_instrument_checks(ctx):
    balances = []
    for letter, value in (("A", "100.005"), ("B", "100.012")):
        item = _register(
            ctx, f"BAL-{letter}", f"Synthetic check balance {letter}", "balance", "Room 1"
        )
        _accept(
            ctx, _calibration(ctx, item, days_ago=10, valid_days=90, note="Synthetic calibration")
        )
        draft = checks.draft_plan(
            actor=ctx.people["config_author"],
            equipment=item,
            expected_version=0,
            interval_days=1,
            blocks_use=True,
            points=[
                {
                    "reference": ctx.number("WEIGHT"),
                    "expected": "100.000",
                    "tolerance": "0.010",
                    "unit": "g",
                }
            ],
            reason=ctx.reason("Daily check between calibrations"),
        )
        plan = checks.approve_plan(
            actor=ctx.people["quality"],
            pin=ctx.pin("quality"),
            plan=draft,
            expected_revision=draft.revision,
            reason=ctx.reason("Limits and interval reviewed"),
        )
        entry = checks.record_check(
            actor=ctx.people["analyst"],
            plan=plan,
            expected_latest=None,
            readings=[{"reference": ctx.number("WEIGHT-01"), "value": value}],
        )
        if not entry.passed:
            item.refresh_from_db()
            item = services.return_to_service(
                actor=ctx.people["quality"],
                pin=ctx.pin("quality"),
                equipment=item,
                expected_revision=item.revision,
                impact_assessment=ctx.reason("No prior uses. A new passing check is required."),
            )
        balances.append(item)
    return balances
