"""Assistant access, second increment: the certificate look-up group.

The acceptance checks of the roadmap card (website/roadmap.html#assistant-access) for the
Certificates group, with synthetic accounts, lots and certificates of analysis made through the
production services, and Django's test client in place of an assistant.
"""

import json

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
from reporting import services as reporting
from reporting.models import RecipientNotification, Report, ReportVersion
from reporting.tests.conftest import PIN, build_lot, make_user
from tests.issuer_setup import approved_issuer as approved_issuer  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)
RECIPIENT = "Synthetic Customer Zeta"
SCOPE_REASON = "Synthetic certificate issue"
# Each certificate of the fixture: its lot and its status on the staff certificate list.
CERTIFICATES = {
    "CoA-SYN-CERT-1-1": ("SYN-CERT-1", "Issued"),
    "CoA-SYN-CERT-2-1": ("SYN-CERT-2", "Amended"),
    "CoA-SYN-CERT-3-1": ("SYN-CERT-3", "Withdrawn"),
    "CoA-SYN-CERT-4-1": ("SYN-CERT-4", "Not issued"),
}
ISSUED = "CoA-SYN-CERT-1-1"


@pytest.fixture
def certificates(settings, django_user_model, approved_issuer):
    """One certificate in each status, through the signed reporting services."""
    settings.DEBUG = True  # the foundation numeric-entry journey (reporting.tests.conftest)
    people = {
        name: make_user(django_user_model, f"cert-{name}", name)
        for name in ("analyst", "reviewer", "quality")
    }

    def issue(lot):
        _, digest, blockers = reporting.preview(lot)
        assert blockers == [], blockers
        return reporting.issue_report(
            actor=people["quality"],
            pin=PIN,
            lot=lot,
            recipient=RECIPIENT,
            evidence_hash=digest,
            reason=SCOPE_REASON,
            remarks="Synthetic remark kept off the look-up",
        )

    def fresh(report):
        return Report.objects.get(pk=report.pk)

    issue(build_lot(people, "SYN-CERT-1"))
    amended = issue(build_lot(people, "SYN-CERT-2"))
    _, digest, _ = reporting.preview(amended.lot)
    reporting.amend_report(
        actor=people["quality"],
        pin=PIN,
        report=fresh(amended),
        expected_version=1,
        evidence_hash=digest,
        reason="Synthetic wording correction",
    )
    withdrawn = fresh(issue(build_lot(people, "SYN-CERT-3")))
    reporting.withdraw_report(
        actor=people["quality"],
        pin=PIN,
        report=withdrawn,
        expected_revision=withdrawn.revision,
        reason="Synthetic withdrawal reason kept off the look-up",
        reference="IA-SYN-9",
    )
    reporting.open_report(
        actor=people["quality"], lot=build_lot(people, "SYN-CERT-4"), recipient=""
    )
    found = {r.number: r for r in Report.objects.select_related("lot")}
    assert set(found) == set(CERTIFICATES)
    return found


def find(client, token, arguments):
    return call(client, token, "tools/call", {"name": "find_certificate", "arguments": arguments})


def tool_names(client, token):
    return [t["name"] for t in call(client, token, "tools/list").json()["result"]["tools"]]


def staff_link(report):
    return "https://testserver" + reverse("reporting:detail", args=[report.pk])


def expected(number, report):
    lot_number, status = CERTIFICATES[number]
    return {"number": number, "status": status, "lot_number": lot_number, "url": staff_link(report)}


def recorded():
    return AssistantCall.objects.filter(operation="tools/call find_certificate")


# Settings


def test_an_administrator_signs_the_group_on(client, users, enabled):
    sign(users["admin"], lookups=["certificates"])
    assert current_access().lookups == ["certificates"]
    event = AuditEvent.objects.get(
        action="signed.assistant_access_authorized",
        electronicsignature__revision=current_access().revision,
    )
    assert (event.before["lookups"], event.after["lookups"]) == ([], ["certificates"])

    client.force_login(users["admin"])
    assert (
        'name="lookups" value="certificates"'
        in client.get(reverse("assistants:access_change")).content.decode()
    )
    assert (
        lookups.GROUPS["certificates"] in client.get(reverse("assistants:access")).content.decode()
    )


def test_the_group_offers_only_its_own_look_up(client, users, enabled):
    sign(users["admin"], lookups=["certificates"])
    token = connect(client, users["quality"])["access_token"]
    assert tool_names(client, token) == ["who_am_i", "find_certificate"]
    sign(users["admin"], lookups=["lots"])
    assert tool_names(client, token) == ["who_am_i", "find_lot"]
    sign(users["admin"], lookups=list(lookups.GROUPS))
    assert tool_names(client, token) == list(lookups.TOOLS)
    assert "find_certificate" in tool_names(client, token)


def test_the_number_length_is_the_one_a_certificate_can_hold():
    assert lookups.CERTIFICATE_NUMBER_LENGTH == Report._meta.get_field("number").max_length


# The look-up


def test_a_quality_person_finds_a_certificate_by_its_exact_number(
    client, users, enabled, certificates
):
    sign(users["admin"], lookups=["certificates"])
    token = connect(client, users["quality"])["access_token"]
    listed = call(client, token, "tools/list").json()["result"]["tools"][1]
    assert listed["name"] == "find_certificate"
    assert listed["annotations"]["readOnlyHint"] is True

    report = certificates[ISSUED]
    result = find(client, token, {"number": ISSUED}).json()["result"]
    assert result["isError"] is False
    assert result["structuredContent"] == expected(ISSUED, report)
    assert set(result["structuredContent"]) == set(listed["outputSchema"]["required"])
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]

    # The link opens the staff page, which asks for the usual sign-in.
    client.logout()
    assert client.get(staff_link(report)).status_code == 302


@pytest.mark.parametrize("number", list(CERTIFICATES))
def test_record_facts_only_no_recipient_scope_contents_or_withdrawal_text(
    client, users, enabled, certificates, number
):
    sign(users["admin"], lookups=["certificates"])
    token = connect(client, users["quality"])["access_token"]
    text = find(client, token, {"number": number}).json()["result"]["content"][0]["text"]
    for withheld in (
        "Synthetic Customer",
        "Synthetic certificate issue",
        "Synthetic remark",
        "wording correction",
        "withdrawal reason",
        "IA-SYN",
        "assay",
        "99.5",
        "Synthetic reference powder",
        "%PDF",
        "sha256",
    ):
        assert withheld not in text


# The suppliers and recipients class


def test_the_class_adds_the_recipient_and_switching_it_off_removes_it(
    client, users, enabled, certificates
):
    sign(users["admin"], lookups=["certificates"])
    token = connect(client, users["quality"])["access_token"]

    def listed():
        tools = call(client, token, "tools/list").json()["result"]["tools"]
        return next(t for t in tools if t["name"] == "find_certificate")

    report = certificates[ISSUED]
    off = listed()
    assert find(client, token, {"number": ISSUED}).json()["result"]["structuredContent"] == (
        expected(ISSUED, report)
    )
    # One schema fits both answers: the recipient is declared but never required.
    assert off["outputSchema"]["properties"]["recipient"] == {"type": ["string", "null"]}
    assert "recipient" not in off["outputSchema"]["required"]
    assert "which the laboratory has not switched on" in off["description"]

    # The same connection: the next call reads the class.
    sign(users["admin"], classes=[lookups.SUPPLIERS_RECIPIENTS])
    for number in (ISSUED, "CoA-SYN-CERT-2-1", "CoA-SYN-CERT-3-1"):
        result = find(client, token, {"number": number}).json()["result"]
        assert result["structuredContent"] == expected(number, certificates[number]) | {
            "recipient": RECIPIENT
        }
        assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    # A general certificate names no recipient, as Issued to on its staff page says.
    general = "CoA-SYN-CERT-4-1"
    assert certificates[general].recipient == ""
    assert find(client, token, {"number": general}).json()["result"]["structuredContent"] == (
        expected(general, certificates[general]) | {"recipient": None}
    )
    on = listed()
    assert on["outputSchema"] == off["outputSchema"]
    assert "switched the suppliers and recipients class on" in on["description"]

    sign(users["admin"], classes=[])
    assert find(client, token, {"number": ISSUED}).json()["result"]["structuredContent"] == (
        expected(ISSUED, report)
    )
    assert listed() == off


@pytest.mark.parametrize("number", list(CERTIFICATES))
def test_with_the_class_on_the_contents_withdrawal_and_notices_stay_withheld(
    client, users, enabled, certificates, number
):
    # A recipient listed after the withdrawal belongs to the notices, which stay on the page.
    withdrawn = certificates["CoA-SYN-CERT-3-1"]
    reporting.add_recipient(
        actor=withdrawn.created_by,
        report=withdrawn,
        name="Synthetic Distributor Omega",
        reason="Synthetic recipient found later",
    )
    sign(users["admin"], lookups=["certificates"], classes=[lookups.SUPPLIERS_RECIPIENTS])
    token = connect(client, users["quality"])["access_token"]
    text = find(client, token, {"number": number}).json()["result"]["content"][0]["text"]
    for withheld in (
        "Synthetic Distributor",
        "Synthetic certificate issue",
        "Synthetic remark",
        "wording correction",
        "withdrawal reason",
        "IA-SYN",
        "assay",
        "99.5",
        "Synthetic reference powder",
        "%PDF",
        "sha256",
    ):
        assert withheld not in text


def test_a_person_who_may_not_open_the_certificate_gets_no_recipient(
    client, users, enabled, certificates, monkeypatch
):
    sign(users["admin"], lookups=["certificates"], classes=[lookups.SUPPLIERS_RECIPIENTS])
    token = connect(client, users["quality"])["access_token"]

    def refused(actor):
        raise PermissionDenied

    monkeypatch.setattr("reporting.services.require_reader", refused)
    result = find(client, token, {"number": ISSUED}).json()["result"]
    assert result["isError"] is True
    assert result["content"] == [{"type": "text", "text": lookups.CERTIFICATE_NOT_FOUND}]
    assert RECIPIENT not in json.dumps(result)


@pytest.mark.parametrize(
    "number",
    [
        "CoA-SYN-CERT-9-1",
        "coa-syn-cert-1-1",
        "CoA-SYN-CERT-1-",
        "CoA-SYN-CERT-1-10",
        f" {ISSUED}",
        f"{ISSUED} ",
        "CoA-SYN-CERT-1",
        "CoA-SYN-CERT-1-%",
        "CoA-SYN-CERT-_-1",
        "SYN-CERT-1",
    ],
)
def test_an_unknown_or_inexact_number_answers_as_not_found(
    client, users, enabled, certificates, number
):
    sign(users["admin"], lookups=["certificates"])
    token = connect(client, users["quality"])["access_token"]
    response = find(client, token, {"number": number})
    assert response.status_code == 200
    result = response.json()["result"]
    assert result["isError"] is True
    assert result["content"] == [{"type": "text", "text": lookups.CERTIFICATE_NOT_FOUND}]
    assert "structuredContent" not in result
    assert [(c.outcome, c.refusal) for c in recorded()] == [(AssistantCall.ANSWERED, "")]


def test_the_primary_key_is_not_a_certificate_number(client, users, enabled, certificates):
    sign(users["admin"], lookups=["certificates"])
    token = connect(client, users["quality"])["access_token"]
    pk = str(certificates[ISSUED].pk)
    result = find(client, token, {"number": pk}).json()["result"]
    assert result["content"][0]["text"] == lookups.CERTIFICATE_NOT_FOUND


def test_a_certificate_the_person_may_not_open_answers_exactly_as_not_found(
    client, users, enabled, certificates, monkeypatch
):
    sign(users["admin"], lookups=["certificates"])
    token = connect(client, users["quality"])["access_token"]
    unknown = find(client, token, {"number": "CoA-SYN-NONE-1"}).json()["result"]

    checked = []

    def refused(actor):
        checked.append(actor)
        raise PermissionDenied

    # The rule the staff certificate list and page apply (reporting.services.require_reader).
    # Every laboratory role passes it today, so the refusal is simulated. The look-up must call
    # it through the module for this replacement to apply.
    monkeypatch.setattr("reporting.services.require_reader", refused)
    hidden = find(client, token, {"number": ISSUED}).json()["result"]
    assert checked == [users["quality"]], "the look-up must apply reporting.services.require_reader"
    assert hidden == unknown
    # The record of calls cannot tell them apart either.
    assert [(c.outcome, c.refusal) for c in recorded()] == [(AssistantCall.ANSWERED, "")] * 2


@pytest.mark.parametrize("role", sorted(ROLES))
def test_each_role_allowed_reads_only_what_its_pages_show(client, users, certificates, role):
    sign(users["admin"], enabled=True, roles=[role], clients=[CLIENT], lookups=["certificates"])
    person = users[role]
    token = connect(client, person)["access_token"]
    client.force_login(person)
    for number, report in certificates.items():
        facts = find(client, token, {"number": number}).json()["result"]["structuredContent"]
        assert facts == expected(number, report)
        page = client.get(facts["url"])
        assert page.status_code == 200
        assert page.context["report"] == report
        content = page.content.decode()
        assert facts["number"] in content and facts["lot_number"] in content
        assert facts["status"] in content
        # The status as the list's own row shows it.
        listing = client.get(reverse("reporting:list"), {"q": number})
        link = f'href="{reverse("reporting:detail", args=[report.pk])}"'
        row = listing.content.decode().split(link, 1)[1].split("</tr>", 1)[0]
        assert facts["status"] in row and facts["lot_number"] in row

    # With the suppliers and recipients class on, the recipient as Issued to on the same page.
    sign(users["admin"], classes=[lookups.SUPPLIERS_RECIPIENTS])
    for number, report in certificates.items():
        facts = find(client, token, {"number": number}).json()["result"]["structuredContent"]
        assert facts == expected(number, report) | {"recipient": report.recipient or None}
        content = client.get(facts["url"]).content.decode()
        issued_to = facts["recipient"] or "General certificate (no named recipient)"
        assert issued_to in content.split("Issued to", 1)[1].split("</dd>", 1)[0]


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"number": 42},
        {"number": ""},
        {"number": "C" * 101},
        {"identifier": ISSUED},
        {"number": ISSUED, "lot": "SYN-CERT-1"},
    ],
)
def test_arguments_that_do_not_fit_are_a_tool_error_the_model_can_correct(
    client, users, enabled, arguments
):
    sign(users["admin"], lookups=["certificates"])
    token = connect(client, users["quality"])["access_token"]
    body = find(client, token, arguments).json()
    assert "error" not in body
    result = body["result"]
    assert result["isError"] is True and "structuredContent" not in result
    assert "exact certificate number" in result["content"][0]["text"]
    assert [(c.outcome, c.refusal) for c in recorded()] == [
        (AssistantCall.REFUSED, "invalid_request")
    ]


@pytest.mark.parametrize("number", ["CoA\u0000SYN", "CoA-\ud800"])
def test_characters_no_number_can_hold_answer_as_not_found(client, users, enabled, number):
    sign(users["admin"], lookups=["certificates"])
    token = connect(client, users["quality"])["access_token"]
    body = find(client, token, {"number": number})
    assert body.status_code == 200
    assert body.json()["result"]["content"][0]["text"] == lookups.CERTIFICATE_NOT_FOUND


def test_switching_the_group_off_or_removing_the_role_stops_the_next_look_up(
    client, users, enabled, certificates
):
    sign(users["admin"], lookups=["certificates"])
    token = connect(client, users["quality"])["access_token"]
    assert find(client, token, {"number": ISSUED}).json()["result"]["isError"] is False
    sign(users["admin"], lookups=["lots"])
    assert tool_names(client, token) == ["who_am_i", "find_lot"]
    assert "result" not in find(client, token, {"number": ISSUED}).json()
    sign(users["admin"], lookups=["certificates"])
    assert find(client, token, {"number": ISSUED}).status_code == 200
    assign_roles(actor=users["admin"], user=users["quality"], roles=[], reason="End pilot")
    response = find(client, token, {"number": ISSUED})
    assert response.status_code == 401
    assert ISSUED not in response.content.decode()


# Nothing the look-up reaches signs or changes a record, and the record of calls holds no content


def test_the_look_up_only_reads(client, users, enabled, certificates):
    sign(users["admin"], lookups=["certificates"])
    token = connect(client, users["quality"])["access_token"]
    every = list(certificates.values())
    before = [snapshot(r) for r in every]
    rows = [
        list(model.objects.order_by("pk").values())
        for model in (ReportVersion, RecipientNotification)
    ]
    signatures, events = ElectronicSignature.objects.count(), AuditEvent.objects.count()
    with CaptureQueriesContext(db) as queries:
        for number in [*certificates, "CoA-SYN-NONE-1"]:
            assert find(client, token, {"number": number}).status_code == 200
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
    # The issued files are never read.
    reads = " ".join(q["sql"] for q in queries.captured_queries)
    assert '"reporting_reportversion"' not in reads
    for record in every:
        record.refresh_from_db()
    assert [snapshot(r) for r in every] == before
    assert [
        list(model.objects.order_by("pk").values())
        for model in (ReportVersion, RecipientNotification)
    ] == rows
    assert (ElectronicSignature.objects.count(), AuditEvent.objects.count()) == (signatures, events)


def test_the_record_of_calls_never_holds_the_number_asked_for(client, users, enabled, certificates):
    sign(users["admin"], lookups=["certificates"])
    token = connect(client, users["quality"])["access_token"]
    find(client, token, {"number": ISSUED})
    find(client, token, {"number": "CoA-SYN-NONE-1"})
    for row in AssistantCall.objects.values():
        assert not any(
            fragment in str(value) for value in row.values() for fragment in ("CoA-", "SYN-")
        ), row
    assert recorded().count() == 2
