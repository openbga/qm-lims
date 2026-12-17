"""Long synthetic histories for the quality dashboard's Unassigned signals (issue #148): a trend
chart with many reviewed results, a monitoring point with many readings and sampling schedules
running for years. One record of each kind is made through the services; the rest are copies of
it written in bulk, so that a history of thousands of rows takes seconds. The copies are what the
calculations read (rows, review signatures, samples, readings), not a substitute for the
services' own tests. Synthetic data only."""

import uuid
from contextlib import contextmanager
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.db import connection
from django.utils import timezone

from analytical.models import AnalyticalTest
from core.models import AuditEvent, ElectronicSignature
from monitoring.models import Reading, Sample, Schedule


def copy_of(record, **values):
    """An unsaved copy of ``record`` with ``values``."""
    fields = {f.attname: getattr(record, f.attname) for f in record._meta.concrete_fields}
    fields.pop(record._meta.pk.attname)
    return type(record)(**{**fields, **values})


@contextmanager
def guards_off(*tables):
    """Past the tables' guards, to write samples taken before their limits were approved (the
    guards' own tests are in the monitoring app)."""
    with connection.cursor() as cursor:
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        for table in tables:
            cursor.execute(f"ALTER TABLE {table} DISABLE TRIGGER USER")
        try:
            yield
        finally:
            for table in tables:
                cursor.execute(f"ALTER TABLE {table} ENABLE TRIGGER USER")


def more_reviewed_results(test, count, values=("100.0", "99.9", "100.1")):
    """``count`` more reviewed results of ``test``'s lot and test code, reviewed after it, one
    second apart, cycling through ``values`` (within the chart's limits). Each is a rerun of
    ``test`` with a copy of its review signature."""
    signature = ElectronicSignature.objects.select_related("audit_event").get(
        meaning="reviewed",
        audit_event__object_type=AnalyticalTest._meta.label_lower,
        audit_event__object_id=str(test.pk),
    )
    copies = AnalyticalTest.objects.bulk_create(
        [
            copy_of(
                test,
                kind=AnalyticalTest.Kind.RERUN,
                parent_id=test.pk,
                mean_value=Decimal(values[index % len(values)]),
                reportable_value=Decimal(values[index % len(values)]),
                reportable_text="",
                conforms=True,
            )
            for index in range(count)
        ],
        batch_size=1000,
    )
    events = [
        copy_of(signature.audit_event, id=uuid.uuid4(), object_id=str(copy.pk)) for copy in copies
    ]
    AuditEvent.objects.bulk_create(events, batch_size=1000)
    ElectronicSignature.objects.bulk_create(
        [
            copy_of(
                signature,
                object_id=str(copy.pk),
                signed_at=signature.signed_at + timedelta(seconds=index + 1),
                audit_event_id=events[index].pk,
            )
            for index, copy in enumerate(copies)
        ],
        batch_size=1000,
    )
    return copies


def earlier_samples(sample, moments, value="1", level=""):
    """Copies of ``sample`` taken at each of ``moments``, each with copies of its current
    readings set to ``value`` at ``level`` (within the limits by default)."""
    readings = list(Reading.objects.filter(sample=sample, replaced_by__isnull=True))
    with guards_off("monitoring_sample", "monitoring_reading"):
        copies = Sample.objects.bulk_create(
            [copy_of(sample, taken_at=moment) for moment in moments], batch_size=1000
        )
        Reading.objects.bulk_create(
            [
                copy_of(reading, sample_id=copy.pk, value=Decimal(value), level=level)
                for copy in copies
                for reading in readings
            ],
            batch_size=1000,
        )
    return copies


def sampled_weekly(schedule, sample, *, skip=()):
    """Copies of ``sample`` taken at noon on the first day of every week of ``schedule`` from its
    first day up to today, except the weeks whose index is in ``skip`` (left missed)."""
    today = timezone.localdate()
    moments = []
    day, index = schedule.starts_on, 0
    while day < today:
        if index not in skip:
            moments.append(timezone.make_aware(datetime.combine(day, time(12))))
        day += timedelta(weeks=1)
        index += 1
    return earlier_samples(sample, moments)


def ended_long_ago(schedule, actor, days):
    """End ``schedule`` ``days`` ago: its end fields only, as its guard allows."""
    Schedule.objects.filter(pk=schedule.pk).update(
        ended_at=timezone.now() - timedelta(days=days),
        ended_by=actor,
        end_reason="Synthetic: the room was closed",
        revision=schedule.revision + 1,
    )
    schedule.refresh_from_db()
    return schedule
