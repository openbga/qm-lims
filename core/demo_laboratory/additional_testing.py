"""A synthetic complaint with a withdrawn portion waiting for additional testing."""

from decimal import Decimal

from quality import events
from stability import services


def seed_additional_testing(ctx, lot):
    """Use an already certified lot so staff can compare its unchanged certificate."""
    actor = ctx.people["analyst"]
    location = services.record_location(
        actor=actor,
        code=ctx.number("STORE-216"),
        name="Synthetic reserve store",
        condition="Dry cabinet",
        reason=ctx.reason("reserve storage"),
    )
    reserve = services.record_reserve(
        actor=actor,
        lot=lot,
        location=location,
        identifier=ctx.number("RESERVE-216"),
        container_description="Synthetic sealed cartons",
        quantity=Decimal("60"),
        quantity_unit="units",
        test_quantity=Decimal("5"),
        retained_on=ctx.today,
        reason=ctx.reason("reserve for testing after release"),
    )
    reference = ctx.number("COMPLAINT-216")
    step = services.withdraw_from_reserve(
        actor=actor,
        reserve=reserve,
        quantity=Decimal("10"),
        purpose="complaint",
        reference=reference,
        reason=ctx.reason("portion taken for a complaint"),
    )
    lot.refresh_from_db()
    events.record_link(
        actor=ctx.people["quality"],
        subject=lot,
        expected_revision=lot.revision,
        kind="complaint",
        system="Synthetic quality system",
        number=reference,
        reason=ctx.reason("complaint received after release"),
    )
    return step
