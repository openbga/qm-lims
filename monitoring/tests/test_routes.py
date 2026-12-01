"""Sampling routes: who creates and changes them, the order of their points, retirement, the
database guards, and logging a route's samples in one go. Synthetic data."""

from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone

from core.models import AuditEvent
from monitoring import services
from monitoring.models import Route, Sample, Stop

from .conftest import make_point

pytestmark = pytest.mark.django_db(transaction=True)


def new_route(people, code="SYN-R-B", who="author"):
    return services.create_route(
        actor=people[who],
        reason="Synthetic sampling round",
        code=code,
        name="Synthetic grade B round",
        description="Start at the airlock.",
    )


def add(people, route, point, position=None, who="author"):
    route.refresh_from_db()
    return services.add_stop(
        actor=people[who],
        route=route,
        point=point,
        position=position,
        expected_revision=route.revision,
        reason="Synthetic route change",
    )


def order(route):
    return services.route_order(route)


@pytest.fixture
def points(people):
    return [make_point(people, code=f"SYN-B-0{n}")[0] for n in (1, 2, 3)]


def test_quality_creates_a_route_with_a_code_told_apart_without_case(people):
    route = new_route(people)
    assert route.revision == 1
    assert AuditEvent.objects.filter(action="monitoring_route.created").count() == 1
    with pytest.raises(ValidationError) as refused:
        new_route(people, code="syn-r-b")
    assert "code" in refused.value.message_dict
    for who in ("analyst", "reviewer", "admin", "auditor"):
        with pytest.raises(PermissionDenied):
            new_route(people, code=f"SYN-{who}", who=who)


def test_points_are_added_in_order_or_at_a_place(people, points):
    route = new_route(people)
    add(people, route, points[0])
    add(people, route, points[1])
    add(people, route, points[2], position=1)
    route.refresh_from_db()
    assert order(route) == ["SYN-B-03", "SYN-B-01", "SYN-B-02"]
    assert route.revision == 4
    event = (
        AuditEvent.objects.filter(action="monitoring_route.point_added")
        .order_by("occurred_at")
        .last()
    )
    assert event.before == {"points": "SYN-B-01, SYN-B-02"}
    assert event.after == {"points": "SYN-B-03, SYN-B-01, SYN-B-02"}


def test_a_point_is_on_a_route_once_and_a_retired_point_is_not_added(people, points):
    route = new_route(people)
    add(people, route, points[0])
    with pytest.raises(ValidationError, match="already on"):
        add(people, route, points[0])
    with pytest.raises(ValidationError) as refused:
        add(people, route, points[1], position=3)
    assert "position" in refused.value.message_dict
    points[2].refresh_from_db()
    services.retire_point(
        actor=people["author"],
        point=points[2],
        expected_revision=points[2].revision,
        reason="Synthetic",
    )
    points[2].refresh_from_db()
    with pytest.raises(ValidationError, match="retired"):
        add(people, route, points[2])
    # A point can be on several routes.
    other = new_route(people, code="SYN-R-C")
    add(people, other, points[0])


def test_route_changes_name_the_revision_they_were_made_on(people, points):
    route = new_route(people)
    with pytest.raises(ValidationError, match="Reload"):
        services.add_stop(
            actor=people["author"],
            route=route,
            point=points[0],
            expected_revision=5,
            reason="Synthetic",
        )
    with pytest.raises(PermissionDenied):
        add(people, route, points[0], who="analyst")
    assert not Stop.objects.exists()


def test_removing_a_point_closes_the_gap(people, points):
    route = new_route(people)
    for point in points:
        add(people, route, point)
    route.refresh_from_db()
    middle = route.stops.get(point=points[1])
    services.remove_stop(
        actor=people["author"], stop=middle, expected_revision=route.revision, reason="Synthetic"
    )
    assert list(route.stops.values_list("position", flat=True)) == [1, 2]
    assert order(route) == ["SYN-B-01", "SYN-B-03"]
    route.refresh_from_db()
    with pytest.raises(ValidationError, match="no longer on the route"):
        services.remove_stop(
            actor=people["author"],
            stop=middle,
            expected_revision=route.revision,
            reason="Synthetic",
        )


def test_quality_puts_the_points_in_a_new_order(people, points):
    route = new_route(people)
    for point in points:
        add(people, route, point)
    route.refresh_from_db()
    stops = {s.point.code: s.pk for s in route.stops.select_related("point")}
    services.reorder_route(
        actor=people["author"],
        route=route,
        expected_revision=route.revision,
        places={stops["SYN-B-01"]: 3, stops["SYN-B-02"]: 1, stops["SYN-B-03"]: 1},
        reason="Synthetic: sample the cleanest first",
    )
    assert order(route) == ["SYN-B-02", "SYN-B-03", "SYN-B-01"]
    route.refresh_from_db()
    with pytest.raises(ValidationError, match="unchanged"):
        services.reorder_route(
            actor=people["author"],
            route=route,
            expected_revision=route.revision,
            places={stops["SYN-B-01"]: 9, stops["SYN-B-02"]: 1, stops["SYN-B-03"]: 2},
            reason="Synthetic",
        )
    with pytest.raises(ValidationError, match="changed"):
        services.reorder_route(
            actor=people["author"],
            route=route,
            expected_revision=route.revision,
            places={stops["SYN-B-01"]: 1},
            reason="Synthetic",
        )


def test_a_retired_route_no_longer_changes(people, points):
    route = new_route(people)
    add(people, route, points[0])
    route.refresh_from_db()
    services.retire_route(
        actor=people["author"], route=route, expected_revision=route.revision, reason="Synthetic"
    )
    route.refresh_from_db()
    with pytest.raises(ValidationError, match="retired"):
        add(people, route, points[1])
    with pytest.raises(ValidationError, match="retired"):
        services.retire_route(
            actor=people["author"],
            route=route,
            expected_revision=route.revision,
            reason="Synthetic",
        )
    with pytest.raises(ValidationError, match="retired"):
        services.log_route(
            actor=people["analyst"],
            route=route,
            entries=[(points[0], timezone.now())],
            taken_by=people["analyst"],
            occupancy="in_operation",
        )


def test_the_database_keeps_routes_and_freezes_a_retired_routes_points(people, points):
    route = new_route(people)
    add(people, route, points[0])
    stop = route.stops.get()
    for change in (
        lambda: Route.objects.filter(pk=route.pk).delete(),
        lambda: Route.objects.filter(pk=route.pk).update(name="Changed", revision=99),
        lambda: Stop.objects.filter(pk=stop.pk).update(point=points[1]),
    ):
        with pytest.raises(DatabaseError), transaction.atomic():
            change()
    route.refresh_from_db()
    services.retire_route(
        actor=people["author"], route=route, expected_revision=route.revision, reason="Synthetic"
    )
    for change in (
        lambda: Stop.objects.filter(pk=stop.pk).delete(),
        lambda: Stop.objects.filter(pk=stop.pk).update(position=2),
        lambda: Stop.objects.create(route=route, point=points[1], position=2),
        lambda: Route.objects.filter(pk=route.pk).update(revision=99),
    ):
        with pytest.raises(DatabaseError), transaction.atomic():
            change()


# Logging a route's samples ------------------------------------------------------------------


def test_an_analyst_logs_a_routes_samples_in_its_order(people, points):
    route = new_route(people)
    for point in points:
        add(people, route, point)
    now = timezone.now()
    # Within the clock tolerance: the limits were approved moments ago.
    own_time = now + timedelta(minutes=1)
    samples = services.log_route(
        actor=people["analyst"],
        route=route,
        entries=[(points[2], own_time), (points[0], now)],
        taken_by=people["analyst2"],
        occupancy="in_operation",
        note="Synthetic round",
    )
    assert [s.point for s in samples] == [points[2], points[0]]
    assert samples[0].pk < samples[1].pk
    assert samples[0].taken_at == own_time
    assert {s.taken_by for s in samples} == {people["analyst2"]}
    assert {s.logged_by for s in samples} == {people["analyst"]}
    assert {s.note for s in samples} == {"Synthetic round"}
    assert AuditEvent.objects.filter(action="monitoring_sample.logged").count() == 2


def test_if_one_sample_of_a_route_is_refused_none_is_logged(people, points):
    route = new_route(people)
    at_rest, _ = make_point(people, code="SYN-B-REST", lines=[{"occupancy": "at_rest"}])
    for point in [points[0], at_rest]:
        add(people, route, point)
    with pytest.raises(ValidationError) as refused:
        services.log_route(
            actor=people["analyst"],
            route=route,
            entries=[(points[0], timezone.now()), (at_rest, timezone.now())],
            taken_by=people["analyst"],
            occupancy="in_operation",
        )
    assert any(m.startswith("SYN-B-REST:") for m in refused.value.messages)
    assert not Sample.objects.exists()
    assert not AuditEvent.objects.filter(action="monitoring_sample.logged").exists()


def test_only_an_analyst_logs_and_only_the_routes_points(people, points):
    route = new_route(people)
    add(people, route, points[0])
    for who in ("author", "reviewer", "admin", "auditor"):
        with pytest.raises(PermissionDenied):
            services.log_route(
                actor=people[who],
                route=route,
                entries=[(points[0], timezone.now())],
                taken_by=people["analyst"],
                occupancy="in_operation",
            )
    with pytest.raises(ValidationError, match="changed"):
        services.log_route(
            actor=people["analyst"],
            route=route,
            entries=[(points[1], timezone.now())],
            taken_by=people["analyst"],
            occupancy="in_operation",
        )
    with pytest.raises(ValidationError, match="Choose"):
        services.log_route(
            actor=people["analyst"],
            route=route,
            entries=[],
            taken_by=people["analyst"],
            occupancy="in_operation",
        )
    assert not Sample.objects.exists()


def test_a_point_moved_down_lands_on_the_place_given(people, points):
    route = new_route(people)
    for point in points:
        add(people, route, point)

    def move(code, place):
        route.refresh_from_db()
        stops = {s.point.code: s for s in route.stops.select_related("point")}
        services.reorder_route(
            actor=people["author"],
            route=route,
            expected_revision=route.revision,
            places={s.pk: place if c == code else s.position for c, s in stops.items()},
            reason="Synthetic",
        )
        return order(route)

    assert move("SYN-B-01", 2) == ["SYN-B-02", "SYN-B-01", "SYN-B-03"]
    assert move("SYN-B-02", 3) == ["SYN-B-01", "SYN-B-03", "SYN-B-02"]
    assert move("SYN-B-02", 1) == ["SYN-B-02", "SYN-B-01", "SYN-B-03"]
