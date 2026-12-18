"""Assistant access, second increment: look-up groups and the lot look-up.

The acceptance checks of the roadmap card (website/roadmap.html#assistant-access) for the first
look-up group, with synthetic accounts and lots and Django's test client in place of an assistant.
"""

import json
from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection as db
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts.services import ROLES, assign_roles
from assistants import lookups, mcp
from assistants.models import AssistantCall
from assistants.services import current_access
from assistants.tests.test_connections import (
    CLIENT,
    PIN,
    authorize_params,
    call,
    connect,
    sign,
    with_second_factor,
)
from assistants.tests.test_connections import client as client  # noqa: F401
from assistants.tests.test_connections import enabled as enabled  # noqa: F401
from assistants.tests.test_connections import users as users  # noqa: F401
from core.audit import snapshot
from core.models import AuditEvent, ElectronicSignature, RuleSet
from quality.models import Lot

pytestmark = pytest.mark.django_db(transaction=True)
NUMBER = "SYN-LOT-0042"


@pytest.fixture
def lots(users):
    rules = RuleSet.objects.create(
        code="synthetic-assistant-lots",
        segment="chemical",
        author=users["admin"],
        status="approved",
        effective_from=timezone.now() - timedelta(hours=1),
        policy={"required_tests": ["assay"]},
    )

    def lot(number, state):
        return Lot.objects.create(
            number=number,
            material="Synthetic material",
            rules=rules,
            created_by=users["admin"],
            state=state,
        )

    return {"quarantine": lot(NUMBER, "quarantine"), "released": lot("SYN-LOT-0043", "released")}


@pytest.fixture
def lot_lookups(users, enabled):
    return sign(users["admin"], lookups=["lots"])


def find_lot(client, token, arguments):
    return call(client, token, "tools/call", {"name": "find_lot", "arguments": arguments})


def tool_names(client, token):
    return [t["name"] for t in call(client, token, "tools/list").json()["result"]["tools"]]


def staff_link(lot):
    return "https://testserver" + reverse("quality:lot_detail", args=[lot.pk])


# Settings


def test_look_ups_start_off_and_an_administrator_signs_each_group(users, enabled):
    assert current_access().lookups == []
    sign(users["admin"], lookups=["lots"])
    access = current_access()
    assert (access.lookups, access.revision) == (["lots"], 3)
    event = AuditEvent.objects.get(
        action="signed.assistant_access_authorized", electronicsignature__revision=3
    )
    assert (event.before["lookups"], event.after["lookups"]) == ([], ["lots"])
    assert event.electronicsignature.revision == 3
    with pytest.raises(ValidationError, match="look-up groups"):
        sign(users["admin"], lookups=["lots", "audit_trail"])
    with pytest.raises(ValidationError, match="already have these values"):
        sign(users["admin"], lookups=["lots"])
    assert current_access().revision == 3


def test_the_pages_show_and_sign_the_look_ups(client, users, enabled):
    client.force_login(users["admin"])
    change = reverse("assistants:access_change")
    form = client.get(change).content.decode()
    assert 'name="lookups" value="lots"' in form
    response = client.post(
        change,
        {
            "enabled": "on",
            "roles": ["quality"],
            "second_factor_required": "on",
            "lookups": ["lots"],
            "assistants": " | ".join(
                [CLIENT["client_id"], CLIENT["name"], CLIENT["redirect_uris"][0]]
            ),
            "reason": "Synthetic lot look-up pilot",
            "signature_username": "synthetic_admin",
            "pin": PIN,
            "revision": current_access().revision,
        },
    )
    assert response.status_code == 302, response.content.decode()
    assert current_access().lookups == ["lots"]
    page = client.get(reverse("assistants:access")).content.decode()
    assert lookups.GROUPS["lots"] in page
    assert "Look-ups: lots" in page


def test_the_approval_page_names_what_the_look_ups_read(client, users, lot_lookups):
    with_second_factor(client, users["quality"])
    page = client.get(reverse("assistants:authorize"), authorize_params("v" * 48))
    assert page.status_code == 200
    assert lookups.GROUPS["lots"] in page.content.decode()
    assert "a change applies to this connection too" in page.content.decode()


def test_the_approval_records_the_look_ups_it_listed(client, users, lot_lookups):
    connect(client, users["quality"])
    approved = AuditEvent.objects.get(action="assistant.connection_approved")
    assert approved.after["lookups"] == ["lots"]


# The lot look-up


def test_a_quality_person_finds_a_lot_by_its_exact_number(client, users, lot_lookups, lots):
    token = connect(client, users["quality"])["access_token"]
    assert tool_names(client, token) == ["who_am_i", "find_lot"]
    listed = call(client, token, "tools/list").json()["result"]["tools"][1]
    assert listed["annotations"]["readOnlyHint"] is True

    result = find_lot(client, token, {"number": NUMBER}).json()["result"]
    lot = lots["quarantine"]
    assert result["isError"] is False
    assert result["structuredContent"] == {
        "number": NUMBER,
        "qc_state": "Quarantine",
        "url": staff_link(lot),
    }
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    released = find_lot(client, token, {"number": "SYN-LOT-0043"}).json()["result"]
    assert released["structuredContent"]["qc_state"] == "Released"

    # The link opens the staff page, which asks for the usual sign-in.
    client.logout()
    assert client.get(staff_link(lot)).status_code == 302


@pytest.mark.parametrize("number", ["SYN-LOT-9999", "syn-lot-0042", f" {NUMBER}", "SYN-LOT"])
def test_an_unknown_or_inexact_number_answers_as_not_found(
    client, users, lot_lookups, lots, number
):
    token = connect(client, users["quality"])["access_token"]
    response = find_lot(client, token, {"number": number})
    assert response.status_code == 200
    result = response.json()["result"]
    assert result["isError"] is True
    assert result["content"] == [{"type": "text", "text": lookups.LOT_NOT_FOUND}]
    assert "structuredContent" not in result
    recorded = AssistantCall.objects.filter(operation="tools/call find_lot").get()
    assert (recorded.outcome, recorded.refusal) == (AssistantCall.ANSWERED, "")


def test_a_lot_the_person_may_not_open_answers_exactly_as_not_found(
    client, users, lot_lookups, lots, monkeypatch
):
    token = connect(client, users["quality"])["access_token"]
    unknown = find_lot(client, token, {"number": "SYN-LOT-9999"}).json()["result"]

    def refused(user):
        raise PermissionDenied

    monkeypatch.setattr("quality.views.access", refused)
    hidden = find_lot(client, token, {"number": NUMBER}).json()["result"]
    assert hidden == unknown


@pytest.mark.parametrize("role", sorted(ROLES))
def test_each_role_allowed_reads_only_what_its_lot_page_shows(client, users, lots, role):
    sign(users["admin"], enabled=True, roles=[role], clients=[CLIENT], lookups=["lots"])
    person = users[role]
    token = connect(client, person)["access_token"]
    facts = find_lot(client, token, {"number": NUMBER}).json()["result"]["structuredContent"]
    assert set(facts) == {"number", "qc_state", "url"}

    client.force_login(person)
    page = client.get(facts["url"])
    assert page.status_code == 200
    shown = page.content.decode()
    assert facts["number"] in shown and facts["qc_state"] in shown


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"number": 42},
        {"number": ""},
        {"number": "S" * 81},
        {"number": NUMBER, "material": "Synthetic material"},
    ],
)
def test_arguments_that_do_not_fit_are_a_tool_error_the_model_can_correct(
    client, users, lot_lookups, lots, arguments
):
    """Input validation errors are tool execution errors (revision 2026-07-28, Tools, Error
    Handling), refused in the record of calls."""
    token = connect(client, users["quality"])["access_token"]
    body = find_lot(client, token, arguments).json()
    assert "error" not in body
    result = body["result"]
    assert result["isError"] is True and "structuredContent" not in result
    assert "exact lot number" in result["content"][0]["text"]
    recorded = AssistantCall.objects.filter(operation="tools/call find_lot").get()
    assert (recorded.outcome, recorded.refusal) == (AssistantCall.REFUSED, "invalid_request")


def test_arguments_that_are_not_an_object_are_a_protocol_error(client, users, lot_lookups, lots):
    token = connect(client, users["quality"])["access_token"]
    body = find_lot(client, token, [NUMBER]).json()
    assert body["error"]["code"] == mcp.INVALID_PARAMS and "result" not in body
    recorded = AssistantCall.objects.filter(operation="tools/call find_lot").get()
    assert (recorded.outcome, recorded.refusal) == (AssistantCall.REFUSED, "invalid_request")


@pytest.mark.parametrize("number", ["SYN\u0000LOT", "SYN-\ud800"])
def test_characters_no_lot_number_can_hold_answer_as_not_found(
    client, users, lot_lookups, lots, number
):
    """A NUL or a lone surrogate never reaches PostgreSQL, which would refuse it."""
    token = connect(client, users["quality"])["access_token"]
    # json.dumps in the test client sends them as \u escapes, as an assistant would.
    body = find_lot(client, token, {"number": number})
    assert body.status_code == 200
    assert body.json()["result"]["content"][0]["text"] == lookups.LOT_NOT_FOUND
    recorded = AssistantCall.objects.filter(operation="tools/call find_lot").get()
    assert recorded.outcome == AssistantCall.ANSWERED


def test_a_call_that_fails_on_the_server_is_still_recorded(
    client, users, lot_lookups, lots, monkeypatch
):
    token = connect(client, users["quality"])["access_token"]

    def broken(call, arguments):
        raise RuntimeError("synthetic failure")

    monkeypatch.setitem(lookups.TOOLS, "find_lot", lookups.Tool(lookups.FIND_LOT, "lots", broken))
    response = find_lot(client, token, {"number": NUMBER})
    assert response.status_code == 500
    assert response.json()["error"]["code"] == mcp.INTERNAL_ERROR
    assert NUMBER not in response.content.decode()
    recorded = AssistantCall.objects.filter(operation="tools/call find_lot").get()
    assert (recorded.outcome, recorded.refusal) == (AssistantCall.REFUSED, "server_error")


def test_switching_the_group_off_removes_the_look_up_from_the_next_call(
    client, users, lot_lookups, lots
):
    token = connect(client, users["quality"])["access_token"]
    assert find_lot(client, token, {"number": NUMBER}).json()["result"]["isError"] is False
    sign(users["admin"], lookups=[])
    assert tool_names(client, token) == ["who_am_i"]
    body = find_lot(client, token, {"number": NUMBER}).json()
    assert body["error"]["code"] == mcp.INVALID_PARAMS
    refused = AssistantCall.objects.filter(operation="tools/call find_lot").first()
    assert (refused.outcome, refused.refusal) == (AssistantCall.REFUSED, "unknown_method")


def test_removing_the_role_stops_the_next_look_up(client, users, lot_lookups, lots):
    token = connect(client, users["quality"])["access_token"]
    assert find_lot(client, token, {"number": NUMBER}).status_code == 200
    assign_roles(actor=users["admin"], user=users["quality"], roles=[], reason="End pilot")
    response = find_lot(client, token, {"number": NUMBER})
    assert response.status_code == 401
    assert NUMBER not in response.content.decode()


# Nothing a look-up reaches signs or changes a record, and the record of calls holds no content


def test_the_lot_look_up_only_reads(client, users, lot_lookups, lots):
    token = connect(client, users["quality"])["access_token"]
    lot = lots["quarantine"]
    before = snapshot(lot)
    signatures, events = ElectronicSignature.objects.count(), AuditEvent.objects.count()
    with CaptureQueriesContext(db) as queries:
        assert find_lot(client, token, {"number": NUMBER}).status_code == 200
        assert find_lot(client, token, {"number": "SYN-LOT-9999"}).status_code == 200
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
    lot.refresh_from_db()
    assert snapshot(lot) == before
    assert (ElectronicSignature.objects.count(), AuditEvent.objects.count()) == (signatures, events)

    source = open(lookups.__file__).read()
    for forbidden in (
        "sign_transition",
        "record_event",
        "verify_pin",
        ".save(",
        ".create(",
        ".update(",
    ):
        assert forbidden not in source, forbidden
    for tool in lookups.TOOLS.values():
        assert tool.definition["annotations"]["readOnlyHint"] is True
        assert tool.definition["outputSchema"]["additionalProperties"] is False


def test_the_record_of_calls_never_holds_the_number_asked_for(client, users, lot_lookups, lots):
    token = connect(client, users["quality"])["access_token"]
    find_lot(client, token, {"number": NUMBER})
    find_lot(client, token, {"number": "SYN-LOT-9999"})
    for row in AssistantCall.objects.values():
        assert not any("SYN-LOT" in str(value) for value in row.values()), row
    assert AssistantCall.objects.filter(operation="tools/call find_lot").count() == 2


def test_every_tool_belongs_to_no_group_or_a_listed_one():
    assert {tool.group for tool in lookups.TOOLS.values()} <= {"", *lookups.GROUPS}
    assert [n for n, t in lookups.TOOLS.items() if not t.group] == ["who_am_i"]
