"""Assistant access, second increment: the monitoring point look-up group.

The acceptance checks of the roadmap card (website/roadmap.html#assistant-access) for the
Monitoring points group, with synthetic accounts, monitoring points, limits and samples made
through the production services, and Django's test client in place of an assistant.
"""

import json
import re

import pytest
from django.db import connection as db
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from accounts.services import ROLES, assign_roles
from assistants import lookups
from assistants.models import AssistantCall
from assistants.services import current_access
from assistants.tests.test_connections import CLIENT, call, connect, sign
from assistants.tests.test_connections import client as client  # noqa: F401
from assistants.tests.test_connections import enabled as enabled  # noqa: F401
from assistants.tests.test_connections import users as users  # noqa: F401
from core.audit import snapshot
from core.models import AuditEvent, ElectronicSignature
from monitoring import services as monitoring
from monitoring.models import Limits, Point
from monitoring.tests.conftest import approve, log, make_people, make_point, read, review

pytestmark = pytest.mark.django_db(transaction=True)

POINT_NAME = "Synthetic air sampler position"
AREA = "Synthetic grade B room"
RETIRE_REASON = "Synthetic: the room was rebuilt."
# Each point of the fixture: its code, kind, and the facts the look-up states.
POINTS = {
    "in_use": ("SYN-B-01", "air_active", "Air, active sampling", "In use", True, False),
    "drafted": ("SYN-B-02", "surface", "Surface", "In use", True, True),
    "no_limits": ("SYN-W-01", "water", "Water", "In use", False, True),
    "retired": ("SYN-P-01", "personnel", "Personnel", "Retired", True, False),
}
DAY = re.compile(r"\d{4}-\d{2}-\d{2}|\d{1,2} [A-Z][a-z]{2} \d{4}|\d{1,2}:\d{2}")


def fresh(obj):
    return type(obj).objects.get(pk=obj.pk)


@pytest.fixture
def em_people(django_user_model):
    return make_people(django_user_model)


@pytest.fixture
def points(em_people):
    """A point in use with approved limits and an excursion nobody investigated yet, one whose
    next version is drafted, one with a draft never approved and one retired, through the
    monitoring services."""
    people = em_people
    made = {}
    for key, (code, kind, *_facts) in POINTS.items():
        point, _limits = make_point(people, code=code, kind=kind, approved=key != "no_limits")
        made[key] = point
    sample = log(people, made["in_use"])
    read(people, sample, {"viable-air": ("", "15")})  # beyond the action limit of 10
    review(people, sample)
    monitoring.draft_limits(
        actor=people["author"],
        point=made["drafted"],
        reason="Synthetic next version",
        classification="Grade B",
        rationale="Synthetic limits for tests",
    )
    retired = fresh(made["retired"])
    monitoring.retire_point(
        actor=people["author"],
        point=retired,
        expected_revision=retired.revision,
        reason=RETIRE_REASON,
    )
    return {key: fresh(point) for key, point in made.items()}


def find(client, token, arguments):
    return call(
        client, token, "tools/call", {"name": "find_monitoring_point", "arguments": arguments}
    )


def tool_names(client, token):
    return [t["name"] for t in call(client, token, "tools/list").json()["result"]["tools"]]


def link(point):
    return "https://testserver" + reverse("monitoring:point_detail", args=[point.pk])


def expected(key, point):
    code, _kind, kind, status, limits, draft = POINTS[key]
    return {
        "code": code,
        "kind": kind,
        "status": status,
        "limits": "Approved limits in force" if limits else "No approved limits",
        "draft_pending": draft,
        "url": link(point),
    }


def recorded():
    return AssistantCall.objects.filter(operation="tools/call find_monitoring_point")


def listed(client, point, status):
    """Whether the staff point list, filtered by ``status``, shows ``point``."""
    listing = client.get(reverse("monitoring:point_list"), {"status": status})
    assert listing.status_code == 200
    return f'href="{reverse("monitoring:point_detail", args=[point.pk])}"' in (
        listing.content.decode()
    )


# Settings


def test_an_administrator_signs_the_group_on(client, users, enabled):
    sign(users["admin"], lookups=["monitoring_points"])
    assert current_access().lookups == ["monitoring_points"]
    event = AuditEvent.objects.get(
        action="signed.assistant_access_authorized",
        electronicsignature__revision=current_access().revision,
    )
    assert (event.before["lookups"], event.after["lookups"]) == ([], ["monitoring_points"])

    client.force_login(users["admin"])
    assert (
        'name="lookups" value="monitoring_points"'
        in client.get(reverse("assistants:access_change")).content.decode()
    )
    page = client.get(reverse("assistants:access")).content.decode()
    assert lookups.GROUPS["monitoring_points"] in page


def test_the_group_offers_only_its_own_look_up(client, users, enabled):
    sign(users["admin"], lookups=["monitoring_points"])
    token = connect(client, users["quality"])["access_token"]
    assert tool_names(client, token) == ["who_am_i", "find_monitoring_point"]
    sign(users["admin"], lookups=["monitoring_samples", "excursion_investigations"])
    assert "find_monitoring_point" not in tool_names(client, token)


# The look-up


def test_a_quality_person_finds_a_monitoring_point_by_its_exact_code(
    client, users, enabled, points
):
    sign(users["admin"], lookups=["monitoring_points"])
    token = connect(client, users["quality"])["access_token"]
    definition = call(client, token, "tools/list").json()["result"]["tools"][1]
    assert definition["name"] == "find_monitoring_point"
    assert definition["annotations"]["readOnlyHint"] is True
    target = points["in_use"]
    result = find(client, token, {"code": target.code}).json()["result"]
    assert result["isError"] is False
    assert result["structuredContent"] == expected("in_use", target)
    assert set(result["structuredContent"]) == set(definition["outputSchema"]["required"])
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]

    # The link opens the staff page, which asks for the usual sign-in.
    client.logout()
    assert client.get(link(target)).status_code == 302


@pytest.mark.parametrize("key", list(POINTS))
def test_record_facts_only_no_name_area_limits_excursions_dates_or_people(
    client, users, enabled, points, key
):
    sign(users["admin"], lookups=["monitoring_points"])
    token = connect(client, users["quality"])["access_token"]
    point = points[key]
    result = find(client, token, {"code": point.code}).json()["result"]
    text = result["content"][0]["text"]
    assert result["structuredContent"] == expected(key, point)
    assert json.loads(text) == result["structuredContent"]
    for withheld in (
        POINT_NAME,  # what people wrote belongs to the class of text people wrote
        AREA,
        RETIRE_REASON,
        "Grade B",  # the classification and limits belong to the specifications class
        "CFU",
        "Viable",
        "xcursion",  # the excursions and trend alerts waiting come from the readings
        "trend",
        "MS-",  # its samples
        " v1",  # the version in force
        "synthetic_em_",  # who created, drafted, approved or retired it
        "Synthetic",
    ):
        assert withheld not in text
    assert not DAY.search(text), "no date or time at all"


@pytest.mark.parametrize(
    "value",
    ["SYN-B-99", "syn-b-01", "SYN-B-0", "SYN-B-01 ", " SYN-B-01", "SYN-B-01.", "SYN-B-0_"]
    + ["SYN-B-%", "SYN%", "%", "_YN-B-01", "SYN B 01", "{pk}", "MS-{pk}", "TC-{pk}"]
    + ["Synthetic air sampler position", "Synthetic grade B room", "9" * 40],
)
def test_an_unknown_or_inexact_code_answers_as_not_found(client, users, enabled, points, value):
    sign(users["admin"], lookups=["monitoring_points"])
    token = connect(client, users["quality"])["access_token"]
    response = find(client, token, {"code": value.format(pk=points["in_use"].pk)})
    assert response.status_code == 200
    result = response.json()["result"]
    assert result["isError"] is True
    assert result["content"] == [{"type": "text", "text": lookups.MONITORING_POINT_NOT_FOUND}]
    assert "structuredContent" not in result
    assert [(c.outcome, c.refusal) for c in recorded()] == [(AssistantCall.ANSWERED, "")]


def test_a_point_the_person_may_not_open_answers_exactly_as_not_found(
    client, users, enabled, points, monkeypatch
):
    sign(users["admin"], lookups=["monitoring_points"])
    token = connect(client, users["quality"])["access_token"]
    unknown = find(client, token, {"code": "SYN-B-99"}).json()["result"]
    # Every laboratory role reads the monitoring pages today, so the staff rule is narrowed
    # here. The staff pages and the look-up both read it through monitoring.services.
    monkeypatch.setattr("monitoring.services.READ_ROLES", ("analyst",))
    target = points["in_use"]
    client.force_login(users["quality"])
    assert client.get(reverse("monitoring:point_detail", args=[target.pk])).status_code == 403
    assert client.get(reverse("monitoring:point_list")).status_code == 403
    hidden = find(client, token, {"code": target.code}).json()["result"]
    assert hidden == unknown
    # The record of calls cannot tell them apart either.
    assert [(c.outcome, c.refusal) for c in recorded()] == [(AssistantCall.ANSWERED, "")] * 2


@pytest.mark.parametrize("role", sorted(ROLES))
def test_each_role_allowed_reads_only_what_its_pages_show(client, users, points, role):
    sign(
        users["admin"],
        enabled=True,
        roles=[role],
        clients=[CLIENT],
        lookups=["monitoring_points"],
    )
    person = users[role]
    token = connect(client, person)["access_token"]
    client.force_login(person)
    for key, point in points.items():
        facts = find(client, token, {"code": point.code}).json()["result"]["structuredContent"]
        assert facts == expected(key, point)
        page = client.get(facts["url"])
        assert page.status_code == 200
        html = page.content.decode()
        assert point.code in html and facts["kind"] in html
        # The list's Status filter: In use or Retired, No approved limits, Version drafted.
        assert listed(client, point, "in_use") == (facts["status"] == "In use")
        assert listed(client, point, "retired") == (facts["status"] == "Retired")
        assert listed(client, point, "no_limits") == (facts["limits"] == "No approved limits")
        assert listed(client, point, "draft") == facts["draft_pending"]


def test_in_use_does_not_say_that_nothing_waits(client, users, enabled, points):
    """The list's State column puts the excursions waiting first; the look-up's status is the
    Status filter's In use, which says nothing of them."""
    sign(users["admin"], lookups=["monitoring_points"])
    token = connect(client, users["quality"])["access_token"]
    point = points["in_use"]
    client.force_login(users["quality"])
    assert listed(client, point, "excursions")
    facts = find(client, token, {"code": point.code}).json()["result"]["structuredContent"]
    assert facts["status"] == "In use"


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"code": 42},
        {"code": ""},
        {"code": "S" * 41},
        {"identifier": "SYN-B-01"},
        {"code": "SYN-B-01", "kind": "air_active"},
    ],
)
def test_arguments_that_do_not_fit_are_a_tool_error_the_model_can_correct(
    client, users, enabled, arguments
):
    sign(users["admin"], lookups=["monitoring_points"])
    token = connect(client, users["quality"])["access_token"]
    body = find(client, token, arguments).json()
    assert "error" not in body
    result = body["result"]
    assert result["isError"] is True and "structuredContent" not in result
    assert "exact monitoring point code (1 to 40 characters)" in result["content"][0]["text"]
    assert [(c.outcome, c.refusal) for c in recorded()] == [
        (AssistantCall.REFUSED, "invalid_request")
    ]


@pytest.mark.parametrize("value", ["SYN\u0000", "SYN\ud800"])
def test_characters_no_code_can_hold_answer_as_not_found(client, users, enabled, value):
    sign(users["admin"], lookups=["monitoring_points"])
    token = connect(client, users["quality"])["access_token"]
    body = find(client, token, {"code": value})
    assert body.status_code == 200
    assert body.json()["result"]["content"][0]["text"] == lookups.MONITORING_POINT_NOT_FOUND


def test_the_longest_code_fits():
    length = Point._meta.get_field("code").max_length
    assert lookups.MONITORING_POINT_CODE_LENGTH == length
    schema = lookups.FIND_MONITORING_POINT["inputSchema"]["properties"]["code"]
    assert schema["maxLength"] == length


def test_switching_the_group_off_or_removing_the_role_stops_the_next_look_up(
    client, users, enabled, points
):
    sign(users["admin"], lookups=["monitoring_points"])
    token = connect(client, users["quality"])["access_token"]
    arguments = {"code": points["in_use"].code}
    assert find(client, token, arguments).json()["result"]["isError"] is False
    sign(users["admin"], lookups=["lots"])
    assert tool_names(client, token) == ["who_am_i", "find_lot"]
    assert "result" not in find(client, token, arguments).json()
    sign(users["admin"], lookups=["monitoring_points"])
    assert find(client, token, arguments).json()["result"]["isError"] is False
    assign_roles(actor=users["admin"], user=users["quality"], roles=[], reason="End pilot")
    response = find(client, token, arguments)
    assert response.status_code == 401
    assert points["in_use"].code not in response.content.decode()


def test_the_facts_follow_the_point_as_it_stands(client, users, enabled, em_people, points):
    """Approving the draft and retiring the point after a look-up change the next answer, as
    they change the staff pages."""
    sign(users["admin"], lookups=["monitoring_points"])
    token = connect(client, users["quality"])["access_token"]
    point = points["no_limits"]
    arguments = {"code": point.code}

    def facts():
        return find(client, token, arguments).json()["result"]["structuredContent"]

    before = facts()
    assert (before["limits"], before["draft_pending"]) == ("No approved limits", True)
    approve(Limits.objects.get(point=point, state=Limits.State.DRAFT), em_people["approver"])
    assert facts() == before | {"limits": "Approved limits in force", "draft_pending": False}
    point = fresh(point)
    monitoring.retire_point(
        actor=em_people["author"],
        point=point,
        expected_revision=point.revision,
        reason=RETIRE_REASON,
    )
    assert facts()["status"] == "Retired"

    # A superseded version: the next one approved is the one in force.
    point = points["drafted"]
    arguments = {"code": point.code}
    before = facts()
    approve(Limits.objects.get(point=point, state=Limits.State.DRAFT), em_people["approver"])
    assert Limits.objects.filter(point=point, superseded_at__isnull=False).count() == 1
    assert facts() == before | {"draft_pending": False}


def test_a_draft_left_on_a_retired_point_stays_pending_as_the_list_shows_it(
    client, users, enabled, em_people, points
):
    """Retiring keeps a draft, which can then never be approved; the list's Version drafted
    filter still shows the point, and so does the look-up."""
    sign(users["admin"], lookups=["monitoring_points"])
    token = connect(client, users["quality"])["access_token"]
    point = fresh(points["drafted"])
    monitoring.retire_point(
        actor=em_people["author"],
        point=point,
        expected_revision=point.revision,
        reason=RETIRE_REASON,
    )
    facts = find(client, token, {"code": point.code}).json()["result"]["structuredContent"]
    assert (facts["status"], facts["limits"], facts["draft_pending"]) == (
        "Retired",
        "Approved limits in force",
        True,
    )
    client.force_login(users["quality"])
    assert listed(client, point, "draft") and listed(client, point, "retired")


# Nothing the look-up reaches signs or changes a record, and the record of calls holds no content


def test_the_look_up_only_reads(client, users, enabled, points):
    sign(users["admin"], lookups=["monitoring_points"])
    token = connect(client, users["quality"])["access_token"]
    kept = [*Point.objects.order_by("pk"), *Limits.objects.order_by("pk")]
    before = [snapshot(r) for r in kept]
    signatures, events = ElectronicSignature.objects.count(), AuditEvent.objects.count()
    with CaptureQueriesContext(db) as queries:
        for point in points.values():
            assert find(client, token, {"code": point.code}).status_code == 200
        assert find(client, token, {"code": "SYN-B-99"}).status_code == 200
    writes = [
        q["sql"]
        for q in queries.captured_queries
        if not q["sql"].lstrip().upper().startswith("SELECT")
    ]
    # Only the record of calls and the connection's time of last call are written.
    assert writes and all(
        sql.split()[0] in ("INSERT", "UPDATE")
        and any(
            table in sql
            for table in ('"assistants_assistantcall"', '"assistants_assistantconnection"')
        )
        for sql in writes
    ), writes
    # The limit lines, samples, readings, excursions, trend alerts and schedules are never read.
    reads = " ".join(q["sql"] for q in queries.captured_queries)
    for table in (
        "monitoring_limitline",
        "monitoring_sample",
        "monitoring_reading",
        "monitoring_investigation",
        "monitoring_covered",
        "monitoring_coveredtrend",
        "monitoring_schedule",
        "monitoring_route",
    ):
        assert f'"{table}"' not in reads
    for record in kept:
        record.refresh_from_db()
    assert [snapshot(r) for r in kept] == before
    assert (ElectronicSignature.objects.count(), AuditEvent.objects.count()) == (signatures, events)


def test_the_record_of_calls_never_holds_the_value_asked_for(client, users, enabled, points):
    sign(users["admin"], lookups=["monitoring_points"])
    token = connect(client, users["quality"])["access_token"]
    find(client, token, {"code": points["in_use"].code})
    find(client, token, {"code": "SYN-Q-987"})
    for row in AssistantCall.objects.values():
        assert not any(
            fragment in str(value)
            for value in row.values()
            for fragment in ("SYN-B-01", "SYN-Q-987")
        ), row
    assert recorded().count() == 2
