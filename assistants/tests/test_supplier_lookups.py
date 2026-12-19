"""Assistant access, second increment: the supplier look-up group.

The acceptance checks of the roadmap card (website/roadmap.html#assistant-access) for the
Suppliers group, with synthetic accounts, suppliers and supplier qualifications made through the
production services, and Django's test client in place of an assistant.
"""

import json
import re
from datetime import timedelta

import pytest
from django.db import connection as db
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts.services import ROLES, assign_roles
from assistants import lookups
from assistants.models import AssistantCall
from assistants.services import current_access
from assistants.tests.test_connections import CLIENT, call, connect, sign
from assistants.tests.test_connections import client as client  # noqa: F401
from assistants.tests.test_connections import enabled as enabled  # noqa: F401
from assistants.tests.test_connections import users as users  # noqa: F401
from catalog.tests.conftest import people as people  # noqa: F401
from catalog.tests.factories import PIN, material
from core.audit import snapshot
from core.models import AuditEvent, ElectronicSignature
from suppliers import qualification as qualifying
from suppliers.models import Supplier, SupplierQualification
from suppliers.services import create_supplier

pytestmark = pytest.mark.django_db(transaction=True)

# Each supplier of the fixture and its Qualification column on the staff supplier list
# (None where the list shows a dash: no qualification is recorded).
SUPPLIERS = {
    "syn-sup-none": None,
    "syn-sup-wait": "Awaiting approval",
    # Also holds an older revoked and a newer waiting qualification: the best state wins,
    # whichever was recorded first or last.
    "syn-sup-ok": "Approved",
    "syn-sup-soon": "Expiring soon",
    "syn-sup-later": "Approved, starts later",
    "syn-sup-old": "Expired",
    "syn-sup-gone": "Revoked",
}
APPROVED = "syn-sup-ok"
NAME = "Synthetic Ingredients Supply"
LOCATION = "Synthetic Town, Nowhere"
EVIDENCE = "SQR-SYN-001 rev 1"
BASIS = "Three synthetic lots tested in full and compared with the certificates"
DAY = re.compile(r"\d{4}-\d{2}-\d{2}|\d{1,2} [A-Z][a-z]{2} \d{4}")


@pytest.fixture
def suppliers(people):
    """One supplier in each qualification state, through the supplier services. The evidence
    is made directly, as the supplier list's own tests do: the scope check against the
    material's specifications is not what the look-up reads."""
    today = timezone.localdate()
    item = material(people["author"])

    def evidence(source, start=-30, end=300):
        return SupplierQualification.objects.create(
            supplier=source,
            material=item,
            test_codes=["assay"],
            basis=BASIS,
            evidence_ref=EVIDENCE,
            valid_from=today + timedelta(days=start),
            valid_until=today + timedelta(days=end),
            recorded_by=people["author"],
        )

    def approve(record):
        return qualifying.approve_qualification(
            actor=people["approver"],
            pin=PIN,
            qualification=record,
            expected_revision=record.revision,
            reason="Synthetic approval",
        )

    def revoke(record):
        record.refresh_from_db()
        return qualifying.revoke_qualification(
            actor=people["approver"],
            pin=PIN,
            qualification=record,
            expected_revision=record.revision,
            reason="Synthetic revocation kept off the look-up",
        )

    found = {
        code: create_supplier(
            actor=people["author"],
            code=code,
            name=NAME,
            location=LOCATION,
            reason="Synthetic supplier",
        )
        for code in SUPPLIERS
    }
    evidence(found["syn-sup-wait"])
    revoke(approve(evidence(found["syn-sup-ok"])))
    approve(evidence(found["syn-sup-ok"]))
    evidence(found["syn-sup-ok"])
    approve(evidence(found["syn-sup-soon"], end=10))
    approve(evidence(found["syn-sup-later"], start=10))
    approve(evidence(found["syn-sup-old"], start=-400, end=-35))
    revoke(approve(evidence(found["syn-sup-gone"])))
    return found


def find(client, token, arguments):
    return call(client, token, "tools/call", {"name": "find_supplier", "arguments": arguments})


def tool_names(client, token):
    return [t["name"] for t in call(client, token, "tools/list").json()["result"]["tools"]]


def staff_link(supplier):
    return "https://testserver" + reverse("suppliers:detail", args=[supplier.pk])


def expected(code, supplier):
    return {"code": code, "qualification": SUPPLIERS[code], "url": staff_link(supplier)}


def recorded():
    return AssistantCall.objects.filter(operation="tools/call find_supplier")


def list_row(client, code, pk):
    listing = client.get(reverse("suppliers:list"), {"q": code})
    link = f'href="{reverse("suppliers:detail", args=[pk])}"'
    return listing.content.decode().split(link, 1)[1].split("</tr>", 1)[0]


# Settings


def test_an_administrator_signs_the_group_on(client, users, enabled):
    sign(users["admin"], lookups=["suppliers"])
    assert current_access().lookups == ["suppliers"]
    event = AuditEvent.objects.get(
        action="signed.assistant_access_authorized",
        electronicsignature__revision=current_access().revision,
    )
    assert (event.before["lookups"], event.after["lookups"]) == ([], ["suppliers"])

    client.force_login(users["admin"])
    assert (
        'name="lookups" value="suppliers"'
        in client.get(reverse("assistants:access_change")).content.decode()
    )
    assert lookups.GROUPS["suppliers"] in client.get(reverse("assistants:access")).content.decode()


def test_the_group_offers_only_its_own_look_up(client, users, enabled):
    sign(users["admin"], lookups=["suppliers"])
    token = connect(client, users["quality"])["access_token"]
    assert tool_names(client, token) == ["who_am_i", "find_supplier"]
    sign(users["admin"], lookups=["lots"])
    assert tool_names(client, token) == ["who_am_i", "find_lot"]
    sign(users["admin"], lookups=list(lookups.GROUPS))
    assert tool_names(client, token) == list(lookups.TOOLS)
    assert "find_supplier" in tool_names(client, token)


def test_the_code_length_is_the_one_a_supplier_can_hold():
    assert lookups.SUPPLIER_CODE_LENGTH == Supplier._meta.get_field("code").max_length


# The look-up


def test_a_quality_person_finds_a_supplier_by_its_exact_code(client, users, enabled, suppliers):
    sign(users["admin"], lookups=["suppliers"])
    token = connect(client, users["quality"])["access_token"]
    listed = call(client, token, "tools/list").json()["result"]["tools"][1]
    assert listed["name"] == "find_supplier"
    assert listed["annotations"]["readOnlyHint"] is True
    result = find(client, token, {"code": APPROVED}).json()["result"]
    assert result["isError"] is False
    assert result["structuredContent"] == expected(APPROVED, suppliers[APPROVED])
    assert set(result["structuredContent"]) == set(listed["outputSchema"]["required"])
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]

    # The link opens the staff page, which asks for the usual sign-in.
    client.logout()
    assert client.get(staff_link(suppliers[APPROVED])).status_code == 302


@pytest.mark.parametrize("code", list(SUPPLIERS))
def test_record_facts_only_no_name_location_materials_dates_or_evidence(
    client, users, enabled, suppliers, code
):
    sign(users["admin"], lookups=["suppliers"])
    token = connect(client, users["quality"])["access_token"]
    result = find(client, token, {"code": code}).json()["result"]
    text = result["content"][0]["text"]
    assert result["structuredContent"] == expected(code, suppliers[code])
    for withheld in (
        NAME,  # the name and location belong to the suppliers and recipients class
        "Synthetic Town",
        "syn-api-001",  # the material a qualification covers
        "Synthetic syn-api-001",
        "assay",  # the tests it covers
        EVIDENCE,
        BASIS,
        "Synthetic revocation",
        "SQ-",
    ):
        assert withheld not in text
    assert not DAY.search(text), "no date at all"


@pytest.mark.parametrize(
    "value",
    [
        "syn-sup-nine",
        "SYN-SUP-OK",
        "syn-sup-",
        "syn-sup-o",
        "syn-sup-okay",
        f" {APPROVED}",
        f"{APPROVED} ",
        "syn-sup-%",
        "syn-sup-_k",
        NAME,
        "SQ-1",
    ],
)
def test_an_unknown_or_inexact_code_answers_as_not_found(client, users, enabled, suppliers, value):
    sign(users["admin"], lookups=["suppliers"])
    token = connect(client, users["quality"])["access_token"]
    response = find(client, token, {"code": value})
    assert response.status_code == 200
    result = response.json()["result"]
    assert result["isError"] is True
    assert result["content"] == [{"type": "text", "text": lookups.SUPPLIER_NOT_FOUND}]
    assert "structuredContent" not in result
    assert [(c.outcome, c.refusal) for c in recorded()] == [(AssistantCall.ANSWERED, "")]


def test_the_primary_key_is_not_a_code(client, users, enabled, suppliers):
    sign(users["admin"], lookups=["suppliers"])
    token = connect(client, users["quality"])["access_token"]
    result = find(client, token, {"code": str(suppliers[APPROVED].pk)}).json()["result"]
    assert result["content"][0]["text"] == lookups.SUPPLIER_NOT_FOUND


def test_a_supplier_the_person_may_not_open_answers_exactly_as_not_found(
    client, users, enabled, suppliers, monkeypatch
):
    sign(users["admin"], lookups=["suppliers"])
    token = connect(client, users["quality"])["access_token"]
    unknown = find(client, token, {"code": "syn-sup-nine"}).json()["result"]
    # Every laboratory role reads the register today, so the staff rule is narrowed here. The
    # staff pages and the look-up both read it through suppliers.services.
    monkeypatch.setattr("suppliers.services.READ_ROLES", ("analyst",))
    client.force_login(users["quality"])
    assert client.get(reverse("suppliers:detail", args=[suppliers[APPROVED].pk])).status_code == 403
    assert client.get(reverse("suppliers:list")).status_code == 403
    hidden = find(client, token, {"code": APPROVED}).json()["result"]
    assert hidden == unknown
    # The record of calls cannot tell them apart either.
    assert [(c.outcome, c.refusal) for c in recorded()] == [(AssistantCall.ANSWERED, "")] * 2


@pytest.mark.parametrize("role", sorted(ROLES))
def test_each_role_allowed_reads_only_what_its_pages_show(client, users, suppliers, role):
    sign(users["admin"], enabled=True, roles=[role], clients=[CLIENT], lookups=["suppliers"])
    person = users[role]
    token = connect(client, person)["access_token"]
    client.force_login(person)
    for code, supplier in suppliers.items():
        facts = find(client, token, {"code": code}).json()["result"]["structuredContent"]
        assert facts == expected(code, supplier)
        page = client.get(facts["url"])
        assert page.status_code == 200
        assert code in page.content.decode()
        row = list_row(client, code, supplier.pk)
        if facts["qualification"] is None:
            assert 'aria-label="none">—' in row
        else:
            shown = re.findall(r'<span class="vr-status[^"]*"[^>]*>(.*?)</span>', row, re.S)
            assert [re.sub(r"<[^>]+>", "", s).strip() for s in shown] == [facts["qualification"]]


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"code": 42},
        {"code": ""},
        {"code": "s" * 61},
        {"number": APPROVED},
        {"code": APPROVED, "material": "syn-api-001"},
    ],
)
def test_arguments_that_do_not_fit_are_a_tool_error_the_model_can_correct(
    client, users, enabled, arguments
):
    sign(users["admin"], lookups=["suppliers"])
    token = connect(client, users["quality"])["access_token"]
    body = find(client, token, arguments).json()
    assert "error" not in body
    result = body["result"]
    assert result["isError"] is True and "structuredContent" not in result
    assert "exact supplier code" in result["content"][0]["text"]
    assert [(c.outcome, c.refusal) for c in recorded()] == [
        (AssistantCall.REFUSED, "invalid_request")
    ]


@pytest.mark.parametrize("value", ["syn\u0000sup", "syn-\ud800"])
def test_characters_no_code_can_hold_answer_as_not_found(client, users, enabled, value):
    sign(users["admin"], lookups=["suppliers"])
    token = connect(client, users["quality"])["access_token"]
    body = find(client, token, {"code": value})
    assert body.status_code == 200
    assert body.json()["result"]["content"][0]["text"] == lookups.SUPPLIER_NOT_FOUND


def test_switching_the_group_off_or_removing_the_role_stops_the_next_look_up(
    client, users, enabled, suppliers
):
    sign(users["admin"], lookups=["suppliers"])
    token = connect(client, users["quality"])["access_token"]
    arguments = {"code": APPROVED}
    assert find(client, token, arguments).json()["result"]["isError"] is False
    sign(users["admin"], lookups=["lots"])
    assert tool_names(client, token) == ["who_am_i", "find_lot"]
    assert "result" not in find(client, token, arguments).json()
    sign(users["admin"], lookups=["suppliers"])
    assert find(client, token, arguments).json()["result"]["isError"] is False
    assign_roles(actor=users["admin"], user=users["quality"], roles=[], reason="End pilot")
    response = find(client, token, arguments)
    assert response.status_code == 401
    assert APPROVED not in response.content.decode()


def test_the_qualification_follows_the_supplier_as_it_stands(
    client, users, enabled, people, suppliers
):
    """A qualification signed after the look-up changes the next answer, as it changes the
    list."""
    sign(users["admin"], lookups=["suppliers"])
    token = connect(client, users["quality"])["access_token"]
    arguments = {"code": "syn-sup-wait"}
    before = find(client, token, arguments).json()["result"]["structuredContent"]
    assert before["qualification"] == "Awaiting approval"
    waiting = SupplierQualification.objects.get(supplier=suppliers["syn-sup-wait"])
    qualifying.approve_qualification(
        actor=people["approver"],
        pin=PIN,
        qualification=waiting,
        expected_revision=waiting.revision,
        reason="Synthetic approval",
    )
    after = find(client, token, arguments).json()["result"]["structuredContent"]
    assert after["qualification"] == "Approved"


# Nothing the look-up reaches signs or changes a record, and the record of calls holds no content


def test_the_look_up_only_reads(client, users, enabled, suppliers):
    sign(users["admin"], lookups=["suppliers"])
    token = connect(client, users["quality"])["access_token"]
    records = [*suppliers.values(), *SupplierQualification.objects.order_by("pk")]
    before = [snapshot(r) for r in records]
    signatures, events = ElectronicSignature.objects.count(), AuditEvent.objects.count()
    with CaptureQueriesContext(db) as queries:
        for code in [*suppliers, "syn-sup-nine"]:
            assert find(client, token, {"code": code}).status_code == 200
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
    # Lots received, materials, reconfirmations and certificates are never read.
    reads = " ".join(q["sql"] for q in queries.captured_queries)
    for table in (
        "quality_lotreceipt",
        "catalog_material",
        "suppliers_reconfirmation",
        "quality_suppliercertificate",
    ):
        assert f'"{table}"' not in reads
    for record in records:
        record.refresh_from_db()
    assert [snapshot(r) for r in records] == before
    assert (ElectronicSignature.objects.count(), AuditEvent.objects.count()) == (signatures, events)


def test_the_record_of_calls_never_holds_the_value_asked_for(client, users, enabled, suppliers):
    sign(users["admin"], lookups=["suppliers"])
    token = connect(client, users["quality"])["access_token"]
    find(client, token, {"code": APPROVED})
    find(client, token, {"code": "syn-sup-nine"})
    for row in AssistantCall.objects.values():
        assert not any(
            fragment in str(value) for value in row.values() for fragment in ("syn-sup", "SYN")
        ), row
    assert recorded().count() == 2
