"""Assistant access, second increment: the equipment and the reagents and standards look-up groups.

The acceptance checks of the roadmap card (website/roadmap.html#assistant-access) for the
Equipment and Reagents groups, with synthetic accounts, equipment and reagent lots made through
the production services, and Django's test client in place of an assistant.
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
from laboratory import services
from laboratory.models import Calibration, Equipment, ReagentLot
from laboratory.tests.conftest import people as people  # noqa: F401
from laboratory.tests.helpers import (
    accept_new_calibration,
    make_equipment,
    make_medium,
    make_reagent,
    record_growth_check,
)
from laboratory.tests.test_growth_promotion import FAILING

pytestmark = pytest.mark.django_db(transaction=True)

# Each piece of equipment of the fixture and its fitness on the staff equipment list.
EQUIPMENT = {
    "EQ-SYN-1": "Ready",
    "EQ-SYN-2": "Not calibrated",
    "EQ-SYN-3": "Not qualified",
    "EQ-SYN-4": "Out of service",
}
READY = "EQ-SYN-1"
# Each lot of the fixture: its kind and its state on the staff reagents and standards list.
REAGENTS = {
    "RG-SYN-1": ("Reagent", "Released"),
    "RG-SYN-2": ("Reference standard", "Awaiting release"),
    "RG-SYN-3": ("Reagent", "Rejected"),
    "RG-SYN-4": ("Reagent", "Expiring soon"),
    "RG-SYN-5": ("Reagent", "Failed in use"),
    "RG-SYN-6": ("Reagent", "Used up"),
}
RELEASED = "RG-SYN-1"
DAY = re.compile(r"\d{4}-\d{2}-\d{2}|\d{1,2} [A-Z][a-z]{2} \d{4}")


@pytest.fixture
def equipment(people):
    """One piece of equipment in each fitness, through the laboratory services."""
    make_equipment(people, "EQ-SYN-1")
    make_equipment(people, "EQ-SYN-2", ready=False)
    # Calibrated, but without the qualification it requires.
    accept_new_calibration(people, make_equipment(people, "EQ-SYN-3", ready=False))
    out = make_equipment(people, "EQ-SYN-4")
    services.take_out_of_service(
        actor=people["analyst"], equipment=out, reason="Synthetic reason kept off the look-up"
    )
    found = {e.asset_id: e for e in Equipment.objects.all()}
    assert set(found) == set(EQUIPMENT)
    return found


@pytest.fixture
def reagents(people):
    """One lot in each state, through the laboratory services."""
    make_reagent(people, "RG-SYN-1")
    make_reagent(people, "RG-SYN-2", release=False, kind="reference_standard")
    rejected = make_reagent(people, "RG-SYN-3", release=False)
    services.reject_reagent(
        actor=people["analyst"], reagent=rejected, reason="Synthetic rejection kept off"
    )
    make_reagent(people, "RG-SYN-4", expiry_days=3)
    medium = make_medium(people, "RG-SYN-5", release=True)
    record_growth_check(people, medium, FAILING, purpose="in_use")
    used = make_reagent(people, "RG-SYN-6")
    services.use_up_reagent(
        actor=people["analyst"], reagent=used, expected_revision=used.revision, reason="Finished"
    )
    found = {lot.identifier: lot for lot in ReagentLot.objects.filter(identifier__in=REAGENTS)}
    assert set(found) == set(REAGENTS)
    return found


def find(client, token, name, arguments):
    return call(client, token, "tools/call", {"name": name, "arguments": arguments})


def tool_names(client, token):
    return [t["name"] for t in call(client, token, "tools/list").json()["result"]["tools"]]


def equipment_link(item):
    return "https://testserver" + reverse("laboratory:equipment_detail", args=[item.pk])


def reagent_link(lot):
    return "https://testserver" + reverse("laboratory:reagent_detail", args=[lot.pk])


def expected_equipment(asset_id, item):
    return {"asset_id": asset_id, "fitness": EQUIPMENT[asset_id], "url": equipment_link(item)}


def expected_reagent(identifier, lot):
    kind, state = REAGENTS[identifier]
    return {"identifier": identifier, "kind": kind, "state": state, "url": reagent_link(lot)}


def recorded(name):
    return AssistantCall.objects.filter(operation=f"tools/call {name}")


def header_state(content):
    """The state as the record's header pill shows it."""
    header = re.search(r'<span class="vr-status is-lg"[^>]*>(.*?)</span>', content, re.S)
    return re.sub(r"<[^>]+>", "", header[1]).strip()


def list_row(client, list_name, query, detail_name, pk):
    listing = client.get(reverse(list_name), {"q": query})
    link = f'href="{reverse(detail_name, args=[pk])}"'
    return listing.content.decode().split(link, 1)[1].split("</tr>", 1)[0]


# Settings


@pytest.mark.parametrize("group", ["equipment", "reagents"])
def test_an_administrator_signs_the_group_on(client, users, enabled, group):
    sign(users["admin"], lookups=[group])
    assert current_access().lookups == [group]
    event = AuditEvent.objects.get(
        action="signed.assistant_access_authorized",
        electronicsignature__revision=current_access().revision,
    )
    assert (event.before["lookups"], event.after["lookups"]) == ([], [group])

    client.force_login(users["admin"])
    assert (
        f'name="lookups" value="{group}"'
        in client.get(reverse("assistants:access_change")).content.decode()
    )
    assert lookups.GROUPS[group] in client.get(reverse("assistants:access")).content.decode()


def test_each_group_offers_only_its_own_look_up(client, users, enabled):
    sign(users["admin"], lookups=["equipment"])
    token = connect(client, users["quality"])["access_token"]
    assert tool_names(client, token) == ["who_am_i", "find_equipment"]
    sign(users["admin"], lookups=["reagents"])
    assert tool_names(client, token) == ["who_am_i", "find_reagent_lot"]
    sign(users["admin"], lookups=list(lookups.GROUPS))
    assert tool_names(client, token) == list(lookups.TOOLS)
    assert tool_names(client, token)[-2:] == ["find_equipment", "find_reagent_lot"]


def test_the_lengths_are_the_ones_the_records_can_hold():
    assert lookups.ASSET_ID_LENGTH == Equipment._meta.get_field("asset_id").max_length
    assert lookups.REAGENT_IDENTIFIER_LENGTH == ReagentLot._meta.get_field("identifier").max_length


# The look-ups


def test_a_quality_person_finds_equipment_and_a_lot_by_their_exact_identifiers(
    client, users, enabled, equipment, reagents
):
    sign(users["admin"], lookups=["equipment", "reagents"])
    token = connect(client, users["quality"])["access_token"]
    listed = {t["name"]: t for t in call(client, token, "tools/list").json()["result"]["tools"][1:]}
    assert list(listed) == ["find_equipment", "find_reagent_lot"]
    for name, arguments, expected in (
        (
            "find_equipment",
            {"asset_id": READY},
            expected_equipment(READY, equipment[READY]),
        ),
        (
            "find_reagent_lot",
            {"identifier": RELEASED},
            expected_reagent(RELEASED, reagents[RELEASED]),
        ),
    ):
        assert listed[name]["annotations"]["readOnlyHint"] is True
        result = find(client, token, name, arguments).json()["result"]
        assert result["isError"] is False
        assert result["structuredContent"] == expected
        assert set(result["structuredContent"]) == set(listed[name]["outputSchema"]["required"])
        assert json.loads(result["content"][0]["text"]) == result["structuredContent"]

    # The links open the staff pages, which ask for the usual sign-in.
    client.logout()
    assert client.get(equipment_link(equipment[READY])).status_code == 302
    assert client.get(reagent_link(reagents[RELEASED])).status_code == 302


@pytest.mark.parametrize("asset_id", list(EQUIPMENT))
def test_equipment_record_facts_only_no_dates_calibrations_or_text(
    client, users, enabled, equipment, asset_id
):
    sign(users["admin"], lookups=["equipment"])
    token = connect(client, users["quality"])["access_token"]
    result = find(client, token, "find_equipment", {"asset_id": asset_id}).json()["result"]
    text = result["content"][0]["text"]
    item = Equipment.objects.get(asset_id=asset_id)
    assert result["structuredContent"] == expected_equipment(asset_id, item)
    for withheld in (
        "Synthetic analytical balance",  # the description, written by a person
        "balance",
        "Room 1",
        "CERT-SYN-1",
        "QUAL-SYN-1",
        "Synthetic reason",
        "Synthetic calibration",
        str(item.created_at.date()),
    ):
        assert withheld not in text
    assert not DAY.search(text), "no date at all"


@pytest.mark.parametrize("identifier", list(REAGENTS))
def test_reagent_record_facts_only_no_name_supplier_dates_or_certificates(
    client, users, enabled, reagents, identifier
):
    sign(users["admin"], lookups=["reagents"])
    token = connect(client, users["quality"])["access_token"]
    result = find(client, token, "find_reagent_lot", {"identifier": identifier}).json()["result"]
    text = result["content"][0]["text"]
    assert result["structuredContent"] == expected_reagent(identifier, reagents[identifier])
    lot = reagents[identifier]
    for withheld in (
        "Synthetic buffer",  # the name, written by a person
        "Synthetic casein",
        "Synthetic Supply",
        "SUP-1",
        "COA-SYN-1",
        "15–25",
        "Synthetic rejection",
        "Staphylococcus",
        "Bacillus",  # the failed check of the medium in use
        str(lot.expiry_date),
    ):
        assert withheld not in text
    assert not DAY.search(text), "no date at all"


NOT_FOUND = {
    "find_equipment": ("asset_id", lookups.EQUIPMENT_NOT_FOUND),
    "find_reagent_lot": ("identifier", lookups.REAGENT_NOT_FOUND),
}


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("find_equipment", "EQ-SYN-9"),
        ("find_equipment", "eq-syn-1"),
        ("find_equipment", "EQ-SYN-"),
        ("find_equipment", "EQ-SYN-10"),
        ("find_equipment", f" {READY}"),
        ("find_equipment", f"{READY} "),
        ("find_equipment", "EQ-SYN-%"),
        ("find_equipment", "EQ-SYN-_"),
        ("find_equipment", RELEASED),
        ("find_reagent_lot", "RG-SYN-9"),
        ("find_reagent_lot", "rg-syn-1"),
        ("find_reagent_lot", "RG-SYN-"),
        ("find_reagent_lot", f"{RELEASED} "),
        ("find_reagent_lot", "RG-SYN-%"),
        ("find_reagent_lot", "RG-SYN-_"),
        ("find_reagent_lot", "SUP-1"),  # the supplier's lot number
        ("find_reagent_lot", READY),
    ],
)
def test_an_unknown_or_inexact_value_answers_as_not_found(
    client, users, enabled, equipment, reagents, name, value
):
    sign(users["admin"], lookups=["equipment", "reagents"])
    token = connect(client, users["quality"])["access_token"]
    argument, message = NOT_FOUND[name]
    response = find(client, token, name, {argument: value})
    assert response.status_code == 200
    result = response.json()["result"]
    assert result["isError"] is True
    assert result["content"] == [{"type": "text", "text": message}]
    assert "structuredContent" not in result
    assert [(c.outcome, c.refusal) for c in recorded(name)] == [(AssistantCall.ANSWERED, "")]


def test_the_primary_key_is_not_an_identifier(client, users, enabled, equipment, reagents):
    sign(users["admin"], lookups=["equipment", "reagents"])
    token = connect(client, users["quality"])["access_token"]
    for name, record in (
        ("find_equipment", equipment[READY]),
        ("find_reagent_lot", reagents[RELEASED]),
    ):
        argument, message = NOT_FOUND[name]
        result = find(client, token, name, {argument: str(record.pk)}).json()["result"]
        assert result["content"][0]["text"] == message


@pytest.mark.parametrize(
    ("name", "value"), [("find_equipment", READY), ("find_reagent_lot", RELEASED)]
)
def test_a_record_the_person_may_not_open_answers_exactly_as_not_found(
    client, users, enabled, equipment, reagents, monkeypatch, name, value
):
    sign(users["admin"], lookups=["equipment", "reagents"])
    token = connect(client, users["quality"])["access_token"]
    argument, _message = NOT_FOUND[name]
    unknown = find(client, token, name, {argument: "SYN-NONE"}).json()["result"]

    checked = []

    def refused(actor):
        checked.append(actor)
        raise PermissionDenied

    # The rule the staff equipment and reagent lists and pages apply (laboratory.views.access).
    # Every laboratory role passes it today, so the refusal is simulated. The look-up must call
    # it through the module for this replacement to apply.
    monkeypatch.setattr("laboratory.views.access", refused)
    hidden = find(client, token, name, {argument: value}).json()["result"]
    assert checked == [users["quality"]], "the look-up must apply laboratory.views.access"
    assert hidden == unknown
    # The record of calls cannot tell them apart either.
    assert [(c.outcome, c.refusal) for c in recorded(name)] == [(AssistantCall.ANSWERED, "")] * 2


@pytest.mark.parametrize("role", sorted(ROLES))
def test_each_role_allowed_reads_only_what_its_pages_show(client, users, equipment, reagents, role):
    sign(
        users["admin"],
        enabled=True,
        roles=[role],
        clients=[CLIENT],
        lookups=["equipment", "reagents"],
    )
    person = users[role]
    token = connect(client, person)["access_token"]
    client.force_login(person)
    for asset_id, item in equipment.items():
        facts = find(client, token, "find_equipment", {"asset_id": asset_id}).json()["result"]
        facts = facts["structuredContent"]
        assert facts == expected_equipment(asset_id, item)
        page = client.get(facts["url"])
        assert page.status_code == 200
        content = page.content.decode()
        assert asset_id in content
        assert header_state(content) == facts["fitness"]
        row = list_row(
            client, "laboratory:equipment_list", asset_id, "laboratory:equipment_detail", item.pk
        )
        assert facts["fitness"] in row
    for identifier, lot in reagents.items():
        facts = find(client, token, "find_reagent_lot", {"identifier": identifier}).json()
        facts = facts["result"]["structuredContent"]
        assert facts == expected_reagent(identifier, lot)
        page = client.get(facts["url"])
        assert page.status_code == 200
        content = page.content.decode()
        assert identifier in content
        assert header_state(content) == facts["state"]
        row = list_row(
            client, "laboratory:reagent_list", identifier, "laboratory:reagent_detail", lot.pk
        )
        for shown in ("kind", "state"):
            assert facts[shown] in row


@pytest.mark.parametrize("name", list(NOT_FOUND))
@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"value": 42},
        {"value": ""},
        {"value": "S" * 61},
        {"number": "EQ-SYN-1"},
        {"value": "EQ-SYN-1", "lot": "SYN-LOT-1"},
    ],
)
def test_arguments_that_do_not_fit_are_a_tool_error_the_model_can_correct(
    client, users, enabled, name, arguments
):
    sign(users["admin"], lookups=["equipment", "reagents"])
    token = connect(client, users["quality"])["access_token"]
    argument, _message = NOT_FOUND[name]
    arguments = {argument if k == "value" else k: v for k, v in arguments.items()}
    body = find(client, token, name, arguments).json()
    assert "error" not in body
    result = body["result"]
    assert result["isError"] is True and "structuredContent" not in result
    what = "exact asset ID" if name == "find_equipment" else "exact lot identifier"
    assert what in result["content"][0]["text"]
    assert [(c.outcome, c.refusal) for c in recorded(name)] == [
        (AssistantCall.REFUSED, "invalid_request")
    ]


@pytest.mark.parametrize("name", list(NOT_FOUND))
@pytest.mark.parametrize("value", ["EQ\u0000SYN", "RG-\ud800"])
def test_characters_no_identifier_can_hold_answer_as_not_found(client, users, enabled, name, value):
    sign(users["admin"], lookups=["equipment", "reagents"])
    token = connect(client, users["quality"])["access_token"]
    argument, message = NOT_FOUND[name]
    body = find(client, token, name, {argument: value})
    assert body.status_code == 200
    assert body.json()["result"]["content"][0]["text"] == message


def test_switching_a_group_off_or_removing_the_role_stops_the_next_look_up(
    client, users, enabled, equipment, reagents
):
    sign(users["admin"], lookups=["equipment", "reagents"])
    token = connect(client, users["quality"])["access_token"]
    asset = {"asset_id": READY}
    lot = {"identifier": RELEASED}
    assert find(client, token, "find_equipment", asset).json()["result"]["isError"] is False
    sign(users["admin"], lookups=["reagents"])
    assert tool_names(client, token) == ["who_am_i", "find_reagent_lot"]
    assert "result" not in find(client, token, "find_equipment", asset).json()
    assert find(client, token, "find_reagent_lot", lot).json()["result"]["isError"] is False
    sign(users["admin"], lookups=["equipment"])
    assert "result" not in find(client, token, "find_reagent_lot", lot).json()
    assert find(client, token, "find_equipment", asset).status_code == 200
    assign_roles(actor=users["admin"], user=users["quality"], roles=[], reason="End pilot")
    response = find(client, token, "find_equipment", asset)
    assert response.status_code == 401
    assert READY not in response.content.decode()


def test_the_fitness_follows_the_equipment_as_it_stands(client, users, enabled, people, equipment):
    """A calibration accepted after the look-up changes the next answer, as it changes the list."""
    sign(users["admin"], lookups=["equipment"])
    token = connect(client, users["quality"])["access_token"]
    arguments = {"asset_id": "EQ-SYN-2"}
    before = find(client, token, "find_equipment", arguments).json()["result"]
    assert before["structuredContent"]["fitness"] == "Not calibrated"
    accept_new_calibration(people, equipment["EQ-SYN-2"])
    after = find(client, token, "find_equipment", arguments).json()["result"]
    # Calibrated now, but its qualification is still missing.
    assert after["structuredContent"]["fitness"] == "Not qualified"


# Nothing the look-ups reach signs or changes a record, and the record of calls holds no content


def test_the_look_ups_only_read(client, users, enabled, equipment, reagents):
    sign(users["admin"], lookups=["equipment", "reagents"])
    token = connect(client, users["quality"])["access_token"]
    records = [*equipment.values(), *reagents.values()]
    for record in records:
        record.refresh_from_db()
    before = [snapshot(r) for r in records]
    calibrations = list(Calibration.objects.order_by("pk").values())
    signatures, events = ElectronicSignature.objects.count(), AuditEvent.objects.count()
    with CaptureQueriesContext(db) as queries:
        for asset_id in [*equipment, "EQ-SYN-NONE"]:
            response = find(client, token, "find_equipment", {"asset_id": asset_id})
            assert response.status_code == 200
        for identifier in [*reagents, "RG-SYN-NONE"]:
            response = find(client, token, "find_reagent_lot", {"identifier": identifier})
            assert response.status_code == 200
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
    # Uses, certificates, service reports, stock and suppliers are never read.
    reads = " ".join(q["sql"] for q in queries.captured_queries)
    for table in (
        "laboratory_resourceuse",
        "laboratory_reagentcertificate",
        "laboratory_servicereport",
        "laboratory_stockentry",
        "suppliers_supplier",
    ):
        assert f'"{table}"' not in reads
    for record in records:
        record.refresh_from_db()
    assert [snapshot(r) for r in records] == before
    assert list(Calibration.objects.order_by("pk").values()) == calibrations
    assert (ElectronicSignature.objects.count(), AuditEvent.objects.count()) == (signatures, events)


def test_the_record_of_calls_never_holds_the_value_asked_for(
    client, users, enabled, equipment, reagents
):
    sign(users["admin"], lookups=["equipment", "reagents"])
    token = connect(client, users["quality"])["access_token"]
    find(client, token, "find_equipment", {"asset_id": READY})
    find(client, token, "find_equipment", {"asset_id": "EQ-SYN-NONE"})
    find(client, token, "find_reagent_lot", {"identifier": RELEASED})
    find(client, token, "find_reagent_lot", {"identifier": "RG-SYN-NONE"})
    for row in AssistantCall.objects.values():
        assert not any(
            fragment in str(value) for value in row.values() for fragment in ("EQ-", "RG-", "SYN")
        ), row
    assert recorded("find_equipment").count() == 2
    assert recorded("find_reagent_lot").count() == 2
