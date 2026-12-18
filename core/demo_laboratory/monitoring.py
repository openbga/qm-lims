"""Environmental monitoring with work waiting: a point with limits and a schedule, a sample
awaiting review and a reading beyond its alert level.

Quality (demo_config_author) drafts the limits and demo_quality signs them; the schedule is
added by demo_quality. The analyst takes the sample and records its readings. Nobody reviews the
sample and nobody investigates the excursion: both stay open for the person demonstrating.
"""

from decimal import Decimal

from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from monitoring import services
from monitoring.models import Level, Occupancy, Schedule

POINT_CODE = "SYNTHETIC-EM-B01"


@sensitive_variables()
def seed_monitoring(ctx):
    """Create the monitoring point, schedule, sample and excursion; return what was created."""
    author, quality, analyst = (ctx.people[k] for k in ("config_author", "quality", "analyst"))
    point = services.create_point(
        actor=author,
        reason=ctx.reason("monitoring point for the demonstration"),
        code=POINT_CODE,
        name="Synthetic air sampler position",
        area="Synthetic grade B filling room",
        kind="air_active",
        description="Synthetic point: 1 m above the synthetic filling line.",
    )
    limits = services.draft_limits(
        actor=author,
        point=point,
        reason=ctx.reason("limits drafted for the demonstration"),
        classification="Synthetic grade B",
        rationale="Synthetic alert level and action limit, not a regulatory limit.",
    )
    line = services.add_line(
        actor=author,
        limits=limits,
        expected_revision=limits.revision,
        reason=ctx.reason("parameter of the demonstration point"),
        code="viable-air",
        name="Viable particles",
        unit="CFU/m³",
        result_type="count",
        direction="max",
        alert=Decimal("5"),
        action=Decimal("10"),
        occupancy="any",
    )
    limits.refresh_from_db()
    limits = services.approve_limits(
        actor=quality,
        pin=ctx.pin("quality"),
        limits=limits,
        expected_revision=limits.revision,
        reason=ctx.reason("limits reviewed for the demonstration only"),
    )
    # A weekly schedule from tomorrow: its first sample is upcoming on every day of the seed.
    schedule = services.create_schedule(
        actor=quality,
        point=point,
        reason=ctx.reason("weekly sampling of the demonstration point"),
        occupancy=Occupancy.IN_OPERATION,
        every=1,
        unit=Schedule.Unit.WEEK,
        starts_on=ctx.day(1),
        basis="Synthetic sampling plan",
    )
    # A sample must be taken after the limits it is judged by were approved (just now).
    sample = services.log_sample(
        actor=analyst,
        point=point,
        taken_at=timezone.now(),
        taken_by=analyst,
        occupancy=Occupancy.IN_OPERATION,
        note="Synthetic sample, one count above the alert level",
    )
    sample = services.record_readings(
        actor=analyst,
        sample=sample,
        expected_revision=sample.revision,
        values={line.pk: ("", Decimal("7"))},
    )
    reading = services.excursions().get(sample=sample)
    if reading.level != Level.ALERT:
        raise ValueError(f"{sample.identifier}: the reading is not beyond the alert level only.")
    ctx.write(
        f"Monitoring: {point.code} with limits v{limits.version}, schedule {schedule.identifier}, "
        f"{sample.identifier} awaiting review with an open alert-level excursion."
    )
    return {
        "point": point,
        "limits": limits,
        "schedule": schedule,
        "sample": sample,
        "reading": reading,
    }
