"""Assistant access, second increment: the stability study look-up group.

The acceptance checks of the roadmap card (website/roadmap.html#assistant-access) for the
Stability group, with synthetic accounts, protocols, lots and studies made through the production
services, and Django's test client in place of an assistant.
"""

import json
import re

import pytest
from django.core.exceptions import PermissionDenied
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
from laboratory.tests.conftest import people as people  # noqa: F401
from stability import services
from stability.models import Pull, Study
from stability.tests.helpers import PIN, approved_protocol, make_lot, started_study

pytestmark = pytest.mark.django_db(transaction=True)
PROTOCOL = "SYN-STAB v1"
# Each study of the fixture: its lot and its state on the staff study list.
STUDIES = {
    "STB-SYN-1": ("SYN-STAB-LOT-1", "Active"),
    "STB-SYN-2": ("SYN-STAB-LOT-2", "Completed"),
    "STB-SYN-3": ("SYN-STAB-LOT-3", "Terminated"),
}
ACTIVE = "STB-SYN-1"


@pytest.fixture
def studies(people):
    """One study in each state, through the stability services. Every pull window has closed,
    so the completed study's pulls are marked missed before a quality person closes it."""
    protocol = approved_protocol(people)
    found = {}
    for identifier, (lot_number, _state) in STUDIES.items():
        found[identifier] = started_study(
            people,
            protocol=protocol,
            lot=make_lot(people, lot_number),
            days_ago=200,
            identifier=identifier,
        )

    def close(identifier, outcome):
        study = Study.objects.get(identifier=identifier)
        services.close_study(
            actor=people["quality"],
            pin=PIN,
            study=study,
            expected_revision=study.revision,
            outcome=outcome,
            reason="Synthetic closing reason kept off the look-up",
        )

    for pull in Pull.objects.filter(study__identifier="STB-SYN-2"):
        services.mark_pull_missed(
            actor=people["analyst"], pull=pull, reason="Synthetic missed reason"
        )
    close("STB-SYN-2", Study.State.COMPLETED)
    close("STB-SYN-3", Study.State.TERMINATED)
    found = {s.identifier: s for s in Study.objects.select_related("lot", "protocol")}
    assert {i: s.get_state_display() for i, s in found.items()} == {
        i: state for i, (_lot, state) in STUDIES.items()
    }
    return found


def find(client, token, arguments):
    return call(
        client, token, "tools/call", {"name": "find_stability_study", "arguments": arguments}
    )


def tool_names(client, token):
    return [t["name"] for t in call(client, token, "tools/list").json()["result"]["tools"]]


def staff_link(study):
    return "https://testserver" + reverse("stability:study_detail", args=[study.pk])


def expected(identifier, study):
    lot_number, state = STUDIES[identifier]
    return {
        "identifier": identifier,
        "state": state,
        "protocol": PROTOCOL,
        "lot_number": lot_number,
        "url": staff_link(study),
    }


def recorded():
    return AssistantCall.objects.filter(operation="tools/call find_stability_study")


# Settings


def test_an_administrator_signs_the_group_on(client, users, enabled):
    sign(users["admin"], lookups=["stability"])
    assert current_access().lookups == ["stability"]
    event = AuditEvent.objects.get(
        action="signed.assistant_access_authorized",
        electronicsignature__revision=current_access().revision,
    )
    assert (event.before["lookups"], event.after["lookups"]) == ([], ["stability"])

    client.force_login(users["admin"])
    assert (
        'name="lookups" value="stability"'
        in client.get(reverse("assistants:access_change")).content.decode()
    )
    assert lookups.GROUPS["stability"] in client.get(reverse("assistants:access")).content.decode()


def test_the_group_offers_only_its_own_look_up(client, users, enabled):
    sign(users["admin"], lookups=["stability"])
    token = connect(client, users["quality"])["access_token"]
    assert tool_names(client, token) == ["who_am_i", "find_stability_study"]
    sign(users["admin"], lookups=["lots"])
    assert tool_names(client, token) == ["who_am_i", "find_lot"]
    sign(users["admin"], lookups=list(lookups.GROUPS))
    assert tool_names(client, token) == list(lookups.TOOLS)
    assert tool_names(client, token)[-1] == "find_stability_study"


def test_the_identifier_length_is_the_one_a_study_can_hold():
    assert lookups.STUDY_IDENTIFIER_LENGTH == Study._meta.get_field("identifier").max_length


# The look-up


def test_a_quality_person_finds_a_study_by_its_exact_identifier(client, users, enabled, studies):
    sign(users["admin"], lookups=["stability"])
    token = connect(client, users["quality"])["access_token"]
    listed = call(client, token, "tools/list").json()["result"]["tools"][1]
    assert listed["name"] == "find_stability_study"
    assert listed["annotations"]["readOnlyHint"] is True

    study = studies[ACTIVE]
    result = find(client, token, {"identifier": ACTIVE}).json()["result"]
    assert result["isError"] is False
    assert result["structuredContent"] == expected(ACTIVE, study)
    assert set(result["structuredContent"]) == set(listed["outputSchema"]["required"])
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]

    # The link opens the staff page, which asks for the usual sign-in.
    client.logout()
    assert client.get(staff_link(study)).status_code == 302


@pytest.mark.parametrize("identifier", list(STUDIES))
def test_record_facts_only_no_pulls_dates_results_or_closing_text(
    client, users, enabled, studies, identifier
):
    sign(users["admin"], lookups=["stability"])
    token = connect(client, users["quality"])["access_token"]
    text = find(client, token, {"identifier": identifier}).json()["result"]["content"][0]["text"]
    study = studies[identifier]
    for withheld in (
        "Synthetic powder",  # the protocol's product, written by a person
        "Synthetic stability protocol",
        "Synthetic marketed container",
        "Synthetic closing reason",
        "Synthetic missed reason",
        "Long-term",
        "days",
        "rules-",
        str(study.start_date),
        study.start_date.strftime("%d %b"),
        "identity",
    ):
        assert withheld not in text


@pytest.mark.parametrize(
    "identifier",
    [
        "STB-SYN-9",
        "stb-syn-1",
        "STB-SYN-",
        "STB-SYN-10",
        f" {ACTIVE}",
        f"{ACTIVE} ",
        "STB-SYN-%",
        "STB-SYN-_",
        "SYN-STAB-LOT-1",
        PROTOCOL,
    ],
)
def test_an_unknown_or_inexact_identifier_answers_as_not_found(
    client, users, enabled, studies, identifier
):
    sign(users["admin"], lookups=["stability"])
    token = connect(client, users["quality"])["access_token"]
    response = find(client, token, {"identifier": identifier})
    assert response.status_code == 200
    result = response.json()["result"]
    assert result["isError"] is True
    assert result["content"] == [{"type": "text", "text": lookups.STUDY_NOT_FOUND}]
    assert "structuredContent" not in result
    assert [(c.outcome, c.refusal) for c in recorded()] == [(AssistantCall.ANSWERED, "")]


def test_the_primary_key_is_not_a_study_identifier(client, users, enabled, studies):
    sign(users["admin"], lookups=["stability"])
    token = connect(client, users["quality"])["access_token"]
    pk = str(studies[ACTIVE].pk)
    result = find(client, token, {"identifier": pk}).json()["result"]
    assert result["content"][0]["text"] == lookups.STUDY_NOT_FOUND


def test_a_study_the_person_may_not_open_answers_exactly_as_not_found(
    client, users, enabled, studies, monkeypatch
):
    sign(users["admin"], lookups=["stability"])
    token = connect(client, users["quality"])["access_token"]
    unknown = find(client, token, {"identifier": "STB-SYN-NONE"}).json()["result"]

    checked = []

    def refused(actor):
        checked.append(actor)
        raise PermissionDenied

    # The rule the staff study list and page apply (stability.views.access). Every laboratory
    # role passes it today, so the refusal is simulated. The look-up must call it through the
    # module for this replacement to apply.
    monkeypatch.setattr("stability.views.access", refused)
    hidden = find(client, token, {"identifier": ACTIVE}).json()["result"]
    assert checked == [users["quality"]], "the look-up must apply stability.views.access"
    assert hidden == unknown
    # The record of calls cannot tell them apart either.
    assert [(c.outcome, c.refusal) for c in recorded()] == [(AssistantCall.ANSWERED, "")] * 2


@pytest.mark.parametrize("role", sorted(ROLES))
def test_each_role_allowed_reads_only_what_its_pages_show(client, users, studies, role):
    sign(users["admin"], enabled=True, roles=[role], clients=[CLIENT], lookups=["stability"])
    person = users[role]
    token = connect(client, person)["access_token"]
    client.force_login(person)
    for identifier, study in studies.items():
        facts = find(client, token, {"identifier": identifier}).json()["result"]
        facts = facts["structuredContent"]
        assert facts == expected(identifier, study)
        page = client.get(facts["url"])
        assert page.status_code == 200
        content = page.content.decode()
        for shown in ("identifier", "protocol", "lot_number"):
            assert facts[shown] in content
        # The state as the record's header pill shows it.
        header = re.search(r'<span class="vr-status is-lg"[^>]*>(.*?)</span>', content, re.S)
        assert re.sub(r"<[^>]+>", "", header[1]).strip() == facts["state"]
        # The state as the list's own row shows it.
        listing = client.get(reverse("stability:study_list"), {"q": identifier})
        link = f'href="{reverse("stability:study_detail", args=[study.pk])}"'
        row = listing.content.decode().split(link, 1)[1].split("</tr>", 1)[0]
        for shown in ("state", "protocol", "lot_number"):
            assert facts[shown] in row


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"identifier": 42},
        {"identifier": ""},
        {"identifier": "S" * 61},
        {"number": ACTIVE},
        {"identifier": ACTIVE, "lot": "SYN-STAB-LOT-1"},
    ],
)
def test_arguments_that_do_not_fit_are_a_tool_error_the_model_can_correct(
    client, users, enabled, arguments
):
    sign(users["admin"], lookups=["stability"])
    token = connect(client, users["quality"])["access_token"]
    body = find(client, token, arguments).json()
    assert "error" not in body
    result = body["result"]
    assert result["isError"] is True and "structuredContent" not in result
    assert "exact study identifier" in result["content"][0]["text"]
    assert [(c.outcome, c.refusal) for c in recorded()] == [
        (AssistantCall.REFUSED, "invalid_request")
    ]


@pytest.mark.parametrize("identifier", ["STB\u0000SYN", "STB-\ud800"])
def test_characters_no_identifier_can_hold_answer_as_not_found(client, users, enabled, identifier):
    sign(users["admin"], lookups=["stability"])
    token = connect(client, users["quality"])["access_token"]
    body = find(client, token, {"identifier": identifier})
    assert body.status_code == 200
    assert body.json()["result"]["content"][0]["text"] == lookups.STUDY_NOT_FOUND


def test_switching_the_group_off_or_removing_the_role_stops_the_next_look_up(
    client, users, enabled, studies
):
    sign(users["admin"], lookups=["stability"])
    token = connect(client, users["quality"])["access_token"]
    assert find(client, token, {"identifier": ACTIVE}).json()["result"]["isError"] is False
    sign(users["admin"], lookups=["lots"])
    assert tool_names(client, token) == ["who_am_i", "find_lot"]
    assert "result" not in find(client, token, {"identifier": ACTIVE}).json()
    sign(users["admin"], lookups=["stability"])
    assert find(client, token, {"identifier": ACTIVE}).status_code == 200
    assign_roles(actor=users["admin"], user=users["quality"], roles=[], reason="End pilot")
    response = find(client, token, {"identifier": ACTIVE})
    assert response.status_code == 401
    assert ACTIVE not in response.content.decode()


# Nothing the look-up reaches signs or changes a record, and the record of calls holds no content


def test_the_look_up_only_reads(client, users, enabled, studies):
    sign(users["admin"], lookups=["stability"])
    token = connect(client, users["quality"])["access_token"]
    every = list(studies.values())
    before = [snapshot(s) for s in every]
    pulls = list(Pull.objects.order_by("pk").values())
    signatures, events = ElectronicSignature.objects.count(), AuditEvent.objects.count()
    with CaptureQueriesContext(db) as queries:
        for identifier in [*studies, "STB-SYN-NONE"]:
            assert find(client, token, {"identifier": identifier}).status_code == 200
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
    # The pulls and their results are never read.
    reads = " ".join(q["sql"] for q in queries.captured_queries)
    assert '"stability_pull"' not in reads
    assert '"analytical_analyticaltest"' not in reads
    for record in every:
        record.refresh_from_db()
    assert [snapshot(s) for s in every] == before
    assert list(Pull.objects.order_by("pk").values()) == pulls
    assert (ElectronicSignature.objects.count(), AuditEvent.objects.count()) == (signatures, events)


def test_the_record_of_calls_never_holds_the_identifier_asked_for(client, users, enabled, studies):
    sign(users["admin"], lookups=["stability"])
    token = connect(client, users["quality"])["access_token"]
    find(client, token, {"identifier": ACTIVE})
    find(client, token, {"identifier": "STB-SYN-NONE"})
    for row in AssistantCall.objects.values():
        assert not any(
            fragment in str(value) for value in row.values() for fragment in ("STB-", "SYN-")
        ), row
    assert recorded().count() == 2
