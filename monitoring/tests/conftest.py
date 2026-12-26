"""Synthetic people and monitoring points, through the production services only."""

from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.utils import timezone

from core.services import set_pin
from monitoring import services

PIN = "73519246"
PASSWORD = "Synthetic-monitoring-login-2026!"
ROLES = {
    "author": ["quality"],
    "approver": ["quality"],
    "quality3": ["quality"],
    "analyst": ["analyst"],
    "analyst2": ["analyst"],
    "analyst_reviewer": ["analyst", "reviewer"],
    "quality_analyst": ["quality", "analyst"],
    "reviewer": ["reviewer"],
    "auditor": ["auditor"],
    "admin": ["admin"],
}


def make_people(django_user_model):
    people = {}
    for name, roles in ROLES.items():
        person = django_user_model.objects.create_user(
            username=f"synthetic_em_{name}",
            password=PASSWORD,
            first_name="Synthetic",
            last_name=name.title(),
        )
        person.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in roles])
        if name not in ("auditor", "admin"):
            set_pin(actor=person, pin=PIN, password=PASSWORD)
        people[name] = person
    return people


@pytest.fixture
def people(django_user_model):
    return make_people(django_user_model)


def approve(limits, actor):
    limits.refresh_from_db()
    return services.approve_limits(
        actor=actor,
        pin=PIN,
        limits=limits,
        expected_revision=limits.revision,
        reason="Independent synthetic limits review",
    )


def add_line(limits, actor, **values):
    limits.refresh_from_db()
    data = {
        "code": "viable-air",
        "name": "Viable particles",
        "unit": "CFU/m³",
        "result_type": "count",
        "direction": "max",
        "alert": Decimal("5"),
        "action": Decimal("10"),
        "occupancy": "any",
        **values,
    }
    return services.add_line(
        actor=actor,
        limits=limits,
        expected_revision=limits.revision,
        reason="Synthetic parameter",
        **data,
    )


def make_point(
    people, *, code="SYN-B-01", kind="air_active", description="", lines=None, approved=True
):
    """A point with a version of limits, approved unless told otherwise."""
    point = services.create_point(
        actor=people["author"],
        reason="Synthetic monitoring plan",
        code=code,
        name="Synthetic air sampler position",
        area="Synthetic grade B room",
        kind=kind,
        description=description,
    )
    limits = services.draft_limits(
        actor=people["author"],
        point=point,
        reason="Synthetic limits",
        classification="Grade B",
        rationale="Synthetic limits for tests",
    )
    for values in [{}] if lines is None else lines:
        add_line(limits, people["author"], **values)
    if approved:
        limits = approve(limits, people["approver"])
    return point, limits


def log(
    people,
    point,
    *,
    taken_at=None,
    occupancy="in_operation",
    who="analyst",
    note="Synthetic sample",
):
    return services.log_sample(
        actor=people[who],
        point=point,
        taken_at=taken_at or timezone.now(),
        taken_by=people[who],
        occupancy=occupancy,
        note=note,
    )


def read(people, sample, values, who="analyst"):
    """``values``: {line code: (qualifier, value)} of the sample's applicable lines."""
    sample.refresh_from_db()
    lines = {line.code: line for line in services.applicable_lines(sample.limits, sample.occupancy)}
    return services.record_readings(
        actor=people[who],
        sample=sample,
        expected_revision=sample.revision,
        values={lines[code].pk: (q, Decimal(v)) for code, (q, v) in values.items()},
    )


def review(people, sample, who="reviewer"):
    sample.refresh_from_db()
    return services.review_sample(
        actor=people[who],
        pin=PIN,
        sample=sample,
        expected_revision=sample.revision,
        reason="Synthetic review",
    )
