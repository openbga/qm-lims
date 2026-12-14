"""Laboratory resources with work waiting: calibrations, reagent lots and a training record."""

from decimal import Decimal

from django.views.decorators.debug import sensitive_variables

from laboratory import services

from .context import demo_supplier

# All of it relative to the seed's day, so that the same work is waiting every day.
BALANCE_CALIBRATED_DAYS_AGO = 70
BALANCE_VALID_DAYS = 20  # last valid day: inside the 30 days of "due soon"
METER_CALIBRATED_DAYS_AGO = 150
METER_VALID_DAYS = 200
METER_RECALIBRATED_DAYS_AGO = 1  # recorded, waiting for acceptance
RECALIBRATION_VALID_DAYS = 365
NEW_LOT_RECEIVED_DAYS_AGO = 2
NEW_LOT_EXPIRES_DAYS = 300
OLD_LOT_RECEIVED_DAYS_AGO = 70
OLD_LOT_EXPIRES_DAYS = 20  # released, expiring inside the 30 days
TRAINING_COMPLETED_DAYS_AGO = 3


def _calibration(ctx, equipment, *, days_ago, valid_days, note):
    return services.record_calibration(
        actor=ctx.people["analyst"],
        equipment=equipment,
        performed_at=ctx.at(days=-days_ago),
        due_date=ctx.day(valid_days),
        outcome="pass",
        standard_ref=ctx.number("CERT-STD"),
        certificate_ref="",
        certificate_url="",
        tolerance_note=note,
        reason=ctx.reason("calibration performed"),
    )


@sensitive_variables()
def _accept(ctx, calibration):
    return services.accept_calibration(
        actor=ctx.people["reviewer"],
        pin=ctx.pin("reviewer"),
        calibration=calibration,
        expected_revision=calibration.revision,
        reason=ctx.reason("certificate and tolerances checked"),
    )


def _register(ctx, asset, description, category, location):
    return services.register_equipment(
        actor=ctx.people["analyst"],
        asset_id=ctx.number(asset),
        description=description,
        category=category,
        location=location,
        requires_qualification=False,
        reason=ctx.reason("equipment registered"),
    )


def _lot(ctx, identifier, name, lot_number, *, received_days_ago, expires_in_days):
    return services.receive_reagent(
        actor=ctx.people["analyst"],
        identifier=ctx.number(identifier),
        kind="reagent",
        name=name,
        registered_supplier=demo_supplier(),
        lot_number=ctx.number(lot_number),
        received_on=ctx.day(-received_days_ago),
        expiry_date=ctx.day(expires_in_days),
        storage_condition="15-25 C, dry",
        assigned_purity=None,
        purity_unit="",
        certificate_ref=ctx.number("COA"),
        certificate_url="",
        stock_quantity=Decimal("500"),
        stock_unit="mL",
        reason=ctx.reason("lot received"),
    )


@sensitive_variables()
def _calibration_history(ctx):
    """Six deadlines with alternating late and early passes, ending with a current pass."""
    gauge = _register(ctx, "GAUGE-01", "Synthetic pressure gauge", "gauge", "Room 1")
    performed = -187
    for index, due in enumerate((-157, -127, -97, -67, -37, -7, 90)):
        _accept(
            ctx,
            _calibration(
                ctx,
                gauge,
                days_ago=-performed,
                valid_days=due,
                note="Synthetic pressure readings within tolerance.",
            ),
        )
        performed = due + (1 if index % 2 == 0 else -1)


@sensitive_variables()
def seed_resources(ctx):
    """A gauge with six past deadlines, two other instruments, two lots and a training record.

    The analyst registers the equipment, records its calibrations, receives the lots and is the
    trainee. Another person accepts, releases and records: the reviewer accepts the balance's
    calibration and releases the older lot, and quality records the training. Waiting: the
    balance's calibration is valid for 20 more days; the pH meter's new calibration awaits
    acceptance; the new lot awaits release; the analyst has not acknowledged the training.
    """
    analyst = ctx.people["analyst"]

    _calibration_history(ctx)
    balance = _register(ctx, "BAL-01", "Synthetic analytical balance", "balance", "Room 1")
    balance_calibration = _accept(
        ctx,
        _calibration(
            ctx,
            balance,
            days_ago=BALANCE_CALIBRATED_DAYS_AGO,
            valid_days=BALANCE_VALID_DAYS,
            note="Synthetic as-found and as-left values within limits.",
        ),
    )

    meter = _register(ctx, "PH-01", "Synthetic pH meter", "pH meter", "Room 2")
    _accept(
        ctx,
        _calibration(
            ctx,
            meter,
            days_ago=METER_CALIBRATED_DAYS_AGO,
            valid_days=METER_VALID_DAYS,
            note="Synthetic two-point calibration.",
        ),
    )
    awaiting = _calibration(
        ctx,
        meter,
        days_ago=METER_RECALIBRATED_DAYS_AGO,
        valid_days=RECALIBRATION_VALID_DAYS,
        note="Synthetic three-point calibration awaiting acceptance.",
    )

    waiting = _lot(
        ctx,
        "RG-NEW",
        "Synthetic phosphate buffer",
        "LOT-NEW",
        received_days_ago=NEW_LOT_RECEIVED_DAYS_AGO,
        expires_in_days=NEW_LOT_EXPIRES_DAYS,
    )
    expiring = _lot(
        ctx,
        "RG-OLD",
        "Synthetic acetonitrile",
        "LOT-OLD",
        received_days_ago=OLD_LOT_RECEIVED_DAYS_AGO,
        expires_in_days=OLD_LOT_EXPIRES_DAYS,
    )
    expiring = services.release_reagent(
        actor=ctx.people["reviewer"],
        pin=ctx.pin("reviewer"),
        reagent=expiring,
        expected_revision=expiring.revision,
        reason=ctx.reason("certificate and expiry checked"),
    )

    training = services.record_training(
        actor=ctx.people["quality"],
        trainee=analyst,
        activity="Synthetic sample handling",
        document_ref=ctx.number("SOP-001 rev 1"),
        kind="instruction",
        outcome="completed",
        trainer="Synthetic Trainer",
        completed_on=ctx.day(-TRAINING_COMPLETED_DAYS_AGO),
        evidence_ref=ctx.number("TRAIN-FORM"),
        evidence_url="",
        note="",
        reason=ctx.reason("training recorded"),
    )

    ctx.write(
        f"Resources: {balance.asset_id} calibration valid until {balance_calibration.due_date}, "
        f"{awaiting.equipment.asset_id} calibration awaiting acceptance, lot {waiting.identifier} "
        f"awaiting release, lot {expiring.identifier} expiring {expiring.expiry_date}, "
        "training awaiting the analyst's acknowledgement."
    )
    return {
        "equipment_due_soon": balance,
        "equipment_awaiting_calibration": meter,
        "calibration_awaiting": awaiting,
        "lot_awaiting_release": waiting,
        "lot_expiring": expiring,
        "training": training,
    }
