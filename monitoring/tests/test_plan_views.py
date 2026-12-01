"""Schedule and route pages: what each role reads and is offered, the forms through the web,
refusals by role, and the reminders page. Synthetic data."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from monitoring import services
from monitoring.models import Missed, Route, Sample, Schedule

from .conftest import make_point
from .test_schedules import DAILY, backdated

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def plain_static(settings):
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


@pytest.fixture
def planned(people, plain_static):
    """Two points on a route; the first with a daily schedule that started two days ago (two
    missed samples), the second with a weekly schedule from today."""
    first, _ = make_point(people, code="SYN-B-01")
    second, _ = make_point(people, code="SYN-B-02")
    daily = backdated(people, first, 2)
    weekly = services.create_schedule(
        actor=people["author"],
        point=second,
        reason="Synthetic programme",
        **{**DAILY, "unit": "week", "starts_on": timezone.localdate()},
    )
    route = services.create_route(
        actor=people["author"], reason="Synthetic", code="SYN-R-B", name="Synthetic round"
    )
    for point in (first, second):
        route.refresh_from_db()
        services.add_stop(
            actor=people["author"],
            route=route,
            point=point,
            expected_revision=route.revision,
            reason="Synthetic",
        )
    route.refresh_from_db()
    return {
        "people": people,
        "first": first,
        "second": second,
        "daily": daily,
        "weekly": weekly,
        "route": route,
        "stop": route.stops.get(point=second),
    }


def login(client, user):
    client.force_login(user)
    return client


READ_PAGES = [
    ("monitoring:schedule_list", None),
    ("monitoring:schedule_detail", "daily"),
    ("monitoring:route_list", None),
    ("monitoring:route_detail", "route"),
    ("monitoring:point_detail", "first"),
]


@pytest.mark.parametrize("role", ["analyst", "reviewer", "author", "admin", "auditor"])
def test_every_laboratory_role_reads_schedules_and_routes(client, planned, role):
    login(client, planned["people"][role])
    for name, key in READ_PAGES:
        args = [planned[key].pk] if key else []
        response = client.get(reverse(name, args=args))
        assert response.status_code == 200, name
    detail = client.get(reverse("monitoring:schedule_detail", args=[planned["daily"].pk]))
    assert "2 samples missed" in detail.text
    assert ("Record why missed" in detail.text) == (role in ("analyst", "author"))
    assert ("End schedule" in detail.text) == (role == "author")
    route = client.get(reverse("monitoring:route_detail", args=[planned["route"].pk]))
    assert ("Log samples" in route.text) == (role == "analyst")
    assert ("Add point" in route.text) == (role == "author")
    point = client.get(reverse("monitoring:point_detail", args=[planned["first"].pk]))
    assert "Sampling schedules" in point.text
    assert "Missed samples" in point.text
    assert ("New schedule" in point.text) == (role == "author")


def test_a_person_without_a_laboratory_role_reads_nothing(client, planned, django_user_model):
    nobody = django_user_model.objects.create_user("synthetic_em_none", password="x-Synthetic-1")
    login(client, nobody)
    for name, key in READ_PAGES:
        args = [planned[key].pk] if key else []
        assert client.get(reverse(name, args=args)).status_code == 403, name


@pytest.mark.parametrize(
    ("name", "args", "allowed"),
    [
        ("monitoring:schedule_new", ["first"], {"author"}),
        ("monitoring:schedule_end", ["daily"], {"author"}),
        ("monitoring:missed_record", ["daily"], {"author", "analyst"}),
        ("monitoring:route_new", [], {"author"}),
        ("monitoring:stop_add", ["route"], {"author"}),
        ("monitoring:stop_remove", ["route", "stop"], {"author"}),
        ("monitoring:route_order", ["route"], {"author"}),
        ("monitoring:route_retire", ["route"], {"author"}),
        ("monitoring:route_log", ["route"], {"analyst"}),
    ],
)
def test_forms_are_refused_to_other_roles(client, planned, name, args, allowed):
    url = reverse(name, args=[planned[key].pk for key in args])
    for role in ("analyst", "reviewer", "author", "admin", "auditor"):
        login(client, planned["people"][role])
        response = client.get(url)
        if role in allowed:
            assert response.status_code == 200, (name, role)
        else:
            assert response.status_code == 403, (name, role)


def test_the_lists_filter_due_and_missed_schedules_and_routes(client, planned):
    login(client, planned["people"]["reviewer"])
    url = reverse("monitoring:schedule_list")
    missed = client.get(url, {"status": "missed"})
    assert planned["daily"].identifier in missed.text
    assert planned["weekly"].identifier not in missed.text
    due = client.get(url, {"status": "due"})
    assert planned["daily"].identifier in due.text
    assert planned["weekly"].identifier in due.text
    on_route = client.get(url, {"route": str(planned["route"].pk)})
    assert planned["weekly"].identifier in on_route.text
    routes = client.get(reverse("monitoring:route_list"))
    assert "SYN-R-B" in routes.text


def test_quality_adds_and_ends_a_schedule_through_the_web(client, planned):
    people = planned["people"]
    login(client, people["author"])
    point = planned["first"]
    url = reverse("monitoring:schedule_new", args=[point.pk])
    page = client.get(url)
    assert "New schedule" in page.text
    response = client.post(
        url,
        {
            "occupancy": "at_rest",
            "every": "1",
            "unit": "month",
            "starts_on": timezone.localdate().isoformat(),
            "basis": "Synthetic plan SP-02",
            "reason": "Synthetic programme",
        },
    )
    schedule = Schedule.objects.get(point=point, occupancy="at_rest")
    assert response.status_code == 302
    assert response.url == reverse("monitoring:schedule_detail", args=[schedule.pk])
    refused = client.post(
        url,
        {
            "occupancy": "at_rest",
            "every": "1",
            "unit": "week",
            "starts_on": timezone.localdate().isoformat(),
            "basis": "Synthetic",
            "reason": "Synthetic",
        },
    )
    assert refused.status_code == 422
    assert "has a schedule in use" in refused.text
    end = reverse("monitoring:schedule_end", args=[schedule.pk])
    response = client.post(end, {"expected_revision": "1", "reason": "Synthetic"})
    assert response.status_code == 302
    schedule.refresh_from_db()
    assert schedule.ended_at is not None
    stale = client.post(
        reverse("monitoring:schedule_end", args=[planned["weekly"].pk]),
        {"expected_revision": "9", "reason": "Synthetic"},
    )
    assert stale.status_code == 422


def test_an_analyst_records_why_samples_were_missed_through_the_web(client, planned):
    people = planned["people"]
    login(client, people["analyst"])
    daily = planned["daily"]
    url = reverse("monitoring:missed_record", args=[daily.pk])
    first = (timezone.localdate() - timedelta(days=2)).isoformat()
    page = client.get(url, {"period": first})
    assert page.status_code == 200
    assert f'value="{first}" checked' in page.text or "checked" in page.text
    response = client.post(
        url, {"periods": [first], "reason": "Synthetic: no production", "quality_reference": ""}
    )
    assert response.status_code == 302
    assert Missed.objects.filter(schedule=daily).count() == 1
    detail = client.get(reverse("monitoring:schedule_detail", args=[daily.pk]))
    assert "Synthetic: no production" in detail.text
    assert "1 sample missed" in detail.text
    empty = client.post(url, {"periods": [], "reason": "Synthetic"})
    assert empty.status_code == 422


def test_quality_changes_a_route_through_the_web(client, planned):
    people = planned["people"]
    login(client, people["author"])
    response = client.post(
        reverse("monitoring:route_new"),
        {"code": "SYN-R-W", "name": "Synthetic water loop", "description": "", "reason": "S"},
    )
    route = Route.objects.get(code="SYN-R-W")
    assert response.url == reverse("monitoring:route_detail", args=[route.pk])
    route = planned["route"]
    stops = {s.point.code: s for s in route.stops.select_related("point")}
    response = client.post(
        reverse("monitoring:route_order", args=[route.pk]),
        {
            "expected_revision": str(route.revision),
            f"place_{stops['SYN-B-01'].pk}": "2",
            f"place_{stops['SYN-B-02'].pk}": "1",
            "reason": "Synthetic",
        },
    )
    assert response.status_code == 302
    assert services.route_order(route) == ["SYN-B-02", "SYN-B-01"]
    route.refresh_from_db()
    response = client.post(
        reverse("monitoring:stop_remove", args=[route.pk, stops["SYN-B-01"].pk]),
        {"expected_revision": str(route.revision), "reason": "Synthetic"},
    )
    assert response.status_code == 302
    assert services.route_order(route) == ["SYN-B-02"]
    route.refresh_from_db()
    response = client.post(
        reverse("monitoring:stop_add", args=[route.pk]),
        {
            "expected_revision": str(route.revision),
            "point": str(planned["first"].pk),
            "position": "1",
            "reason": "Synthetic",
        },
    )
    assert response.status_code == 302
    assert services.route_order(route) == ["SYN-B-01", "SYN-B-02"]
    route.refresh_from_db()
    response = client.post(
        reverse("monitoring:route_retire", args=[route.pk]),
        {"expected_revision": str(route.revision), "reason": "Synthetic"},
    )
    assert response.status_code == 302
    assert client.get(reverse("monitoring:stop_add", args=[route.pk])).status_code == 302


def test_an_analyst_logs_a_routes_samples_through_the_web(client, planned):
    people = planned["people"]
    login(client, people["analyst"])
    route = planned["route"]
    stops = {s.point.code: s for s in route.stops.select_related("point")}
    url = reverse("monitoring:route_log", args=[route.pk])
    page = client.get(url)
    assert page.status_code == 200
    assert "1. SYN-B-01" in page.text and "2. SYN-B-02" in page.text
    # The next minute: the form takes whole minutes, and the limits were approved moments ago.
    taken = timezone.localtime().replace(second=0, microsecond=0) + timedelta(minutes=1)
    nothing = client.post(
        url,
        {
            "shown": page.context["form"]["shown"].value(),
            "taken_at": taken.strftime("%Y-%m-%dT%H:%M"),
            "taken_by": str(people["analyst"].pk),
            "occupancy": "in_operation",
        },
    )
    assert nothing.status_code == 422
    shown = page.context["form"]["shown"].value()
    response = client.post(
        url,
        {
            "shown": shown,
            "taken_at": taken.strftime("%Y-%m-%dT%H:%M"),
            "taken_by": str(people["analyst"].pk),
            "occupancy": "in_operation",
            "note": "Synthetic round",
            f"sampled_{stops['SYN-B-01'].pk}": "on",
            f"sampled_{stops['SYN-B-02'].pk}": "on",
        },
    )
    assert response.status_code == 302, response.context["form"].errors.as_data()
    assert list(Sample.objects.order_by("pk").values_list("point__code", flat=True)) == [
        "SYN-B-01",
        "SYN-B-02",
    ]
    detail = client.get(reverse("monitoring:schedule_detail", args=[planned["weekly"].pk]))
    assert "Sampled" in detail.text


def test_a_schedules_log_sample_names_its_state(client, planned):
    login(client, planned["people"]["analyst"])
    url = reverse("monitoring:sample_new") + f"?point={planned['first'].pk}&occupancy=at_rest"
    page = client.get(url)
    assert page.context["form"]["occupancy"].value() == "at_rest"


def test_the_reminders_page_lists_scheduled_samples(client, planned):
    login(client, planned["people"]["reviewer"])
    page = client.get(reverse("planning:reminders"), {"kind": "sampling"})
    assert page.status_code == 200
    assert "Missed, no reason recorded" in page.text
    assert f"SYN-B-02 · {planned['weekly'].identifier}" in page.text
    assert "Monitoring sample" in page.text


def test_a_route_log_is_refused_when_the_route_changed_meanwhile(client, planned):
    people = planned["people"]
    route = planned["route"]
    stops = {s.point.code: s for s in route.stops.select_related("point")}
    login(client, people["analyst"])
    url = reverse("monitoring:route_log", args=[route.pk])
    shown = client.get(url).context["form"]["shown"].value()
    services.remove_stop(
        actor=people["author"],
        stop=stops["SYN-B-02"],
        expected_revision=route.revision,
        reason="Synthetic",
    )
    taken = timezone.localtime().replace(second=0, microsecond=0) + timedelta(minutes=1)
    response = client.post(
        url,
        {
            "shown": shown,
            "taken_at": taken.strftime("%Y-%m-%dT%H:%M"),
            "taken_by": str(people["analyst"].pk),
            "occupancy": "in_operation",
            f"sampled_{stops['SYN-B-01'].pk}": "on",
            f"sampled_{stops['SYN-B-02'].pk}": "on",
        },
    )
    assert response.status_code == 422
    assert "changed. Reload the page." in response.text
    assert not Sample.objects.exists()


def test_forms_explain_what_they_need_before_opening(client, planned, people):
    login(client, people["author"])
    draft, _ = make_point(people, code="SYN-DRAFT-02", approved=False)
    response = client.get(reverse("monitoring:schedule_new", args=[draft.pk]), follow=True)
    assert "has no approved limits in force" in response.text
    lone = services.create_route(
        actor=people["author"], reason="Synthetic", code="SYN-R-ONE", name="Synthetic"
    )
    response = client.get(reverse("monitoring:route_order", args=[lone.pk]), follow=True)
    assert "fewer than two points" in response.text
