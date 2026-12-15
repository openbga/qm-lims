"""Two additional synthetic balances, one with a check due after a signed return."""

from django.core.files.uploadedfile import SimpleUploadedFile
from django.views.decorators.debug import sensitive_variables

from laboratory import equipment_work, services
from laboratory import instrument_checks as checks
from quality.models import Sample

from .resources import _accept, _calibration, _register


@sensitive_variables()
def _work(ctx, item):
    item = equipment_work.change_identity(
        actor=ctx.people["quality"],
        equipment=item,
        expected_revision=item.revision,
        manufacturer="Synthetic Instruments",
        model="Precision 100",
        serial_number=ctx.number("SERIAL-A"),
        reason=ctx.reason("Checked the balance nameplate"),
    )
    equipment_work.record_work(
        actor=ctx.people["analyst"],
        equipment=item,
        expected_revision=item.revision,
        kind="maintenance",
        performed_at=ctx.at(days=-3),
        description="Cleaned and levelled the balance.",
        performed_by=ctx.people["analyst"],
        requires_check=False,
    )
    item = services.take_out_of_service(
        actor=ctx.people["analyst"], equipment=item, reason=ctx.reason("Replace the weighing pan")
    )
    equipment_work.record_work(
        actor=ctx.people["analyst"],
        equipment=item,
        expected_revision=item.revision,
        kind="repair",
        performed_at=item.status_changed_at,
        description="Replaced the weighing pan and checked its alignment.",
        provider="Synthetic Balance Service",
        requires_check=True,
        report=SimpleUploadedFile(
            "synthetic-repair.txt", b"Synthetic service report. Replaced the weighing pan."
        ),
    )
    item.refresh_from_db()
    return services.return_to_service(
        actor=ctx.people["quality"],
        pin=ctx.pin("quality"),
        equipment=item,
        expected_revision=item.revision,
        impact_assessment=ctx.reason("No prior uses. Verify the replacement with a passing check."),
    )


@sensitive_variables()
def _weigh_sample(ctx, item):
    # The isolated instrument example can run before lots exist. The full seed
    # records use on a real, open sample rather than inventing a work reference.
    sample = Sample.objects.filter(lot__number=ctx.number("LOT-0003")).first()
    if sample is None:
        return
    activity = "Synthetic sample weighing"
    qualification = services.record_qualification(
        actor=ctx.people["config_author"],
        user=ctx.people["analyst"],
        activity=activity,
        evidence_ref=ctx.number("QUAL-WEIGH"),
        valid_from=ctx.day(-30),
        valid_until=ctx.day(180),
        reason=ctx.reason("Weighing procedure demonstrated"),
    )
    services.approve_qualification(
        actor=ctx.people["quality"],
        pin=ctx.pin("quality"),
        qualification=qualification,
        expected_revision=qualification.revision,
        reason=ctx.reason("Independent weighing review"),
    )
    services.authorize_use(
        actor=ctx.people["analyst"],
        context_type="quality.sample",
        context_id=sample.pk,
        activity=activity,
        equipment=[item],
        reason=ctx.reason("Sample weighed after verification"),
    )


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
        if letter == "A":
            item = _work(ctx, item)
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
        if entry.passed:
            _weigh_sample(ctx, item)
        else:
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
