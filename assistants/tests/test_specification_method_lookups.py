"""Assistant access, second increment: the specification and method look-up groups and the
specifications and methods class of fields, which adds their titles, the scope, version in
force and that version's basis and tests of a specification, and the version in force and that
version's technique, controlled procedure, suitability evidence and suitable resources of a
method. With the class of text that people wrote, the method look-up also returns the version in
force with its summary.

The acceptance checks of the roadmap card (website/roadmap.html#assistant-access) for the
Specifications and Methods groups, with synthetic accounts, materials, specifications and methods
and Django's test client in place of an assistant.
"""

import html
import json
import re
from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError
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
from catalog import evidence as method_evidence
from catalog import forms as catalog_forms
from catalog import services as catalog_services
from catalog.models import (
    MAX_METHOD_RESOURCES,
    Method,
    MethodEvidence,
    MethodRevision,
    Specification,
    SpecificationRevision,
)
from catalog.services import effective_revision
from catalog.tests import test_method_evidence as evidence_records
from catalog.tests import test_method_resources as method_resources
from catalog.tests.factories import (
    PIN,
    approve,
    count_line,
    material,
    method_revision,
    numeric_line,
    person,
    specification,
    window,
)
from catalog.tests.test_decision_rules import GUARDED
from catalog.tests.test_sample_units import data as unit_plan_data
from catalog.tests.test_stage_tables import form_data, plan_line
from core.audit import snapshot
from core.models import AuditEvent, ElectronicSignature

pytestmark = pytest.mark.django_db(transaction=True)
SPEC = "syn-spec-approved"
METHOD = "syn-method-approved"
MATERIAL = "syn-mat-0091"
# Each specification of the fixture: its stage label, the Status column of the staff
# specification list and whether that column also shows Draft pending.
SPECIFICATIONS = {
    "syn-spec-approved": ("Incoming material", "Has approved version", False),
    "syn-spec-draft": ("In-process", "No approved version", True),
    "syn-spec-revising": ("Finished product", "Has approved version", True),
    "syn-spec-withdrawn": ("Stability", "No approved version", False),
    # An approved version keeps counting once it has expired or been superseded, as on the list.
    "syn-spec-expired": ("Incoming material", "Has approved version", False),
    "syn-spec-superseded": ("In-process", "Has approved version", False),
}
# Each specification of the fixture: the version in force now, as its staff page shows it, and the
# basis of that version. A pending draft, a withdrawn or expired version is never in force.
IN_FORCE = {
    "syn-spec-approved": (1, "Synthetic limits for testing only"),
    "syn-spec-draft": (None, None),
    "syn-spec-revising": (1, "Synthetic limits for testing only"),
    "syn-spec-withdrawn": (None, None),
    "syn-spec-expired": (None, None),
    "syn-spec-superseded": (2, "Synthetic limits, version 2"),
}
# One test line of a version in force, as the look-up returns it.
ASSAY = {
    "position": 1,
    "code": "assay",
    "name": "Assay",
    "method": METHOD,
    "result_type": "Numeric with limits",
    "criterion": "98 \u2013 102 %",
    "rounding": "Exact",
    "required": "Required",
}
# A line placed second although its code sorts first, judged against an expected outcome.
APPEARANCE = {
    "position": 2,
    "code": "appearance",
    "name": "Appearance",
    "method": METHOD,
    "result_type": "Qualitative (expected outcome)",
    "criterion": "Conforms: White powder",
    "rounding": "Not applicable",
    "required": "Required",
}
# A line version 2 of syn-spec-superseded adds: an upper limit only, rounded, for information.
WATER = {
    "position": 3,
    "code": "water",
    "name": "Water",
    "method": METHOD,
    "result_type": "Numeric with limits",
    "criterion": "\u2264 0.5 %",
    "rounding": "1 decimal",
    "required": "Information only",
}
# The tests of the version in force of each specification of the fixture, or None.
TESTS = {
    "syn-spec-approved": [ASSAY, APPEARANCE],
    "syn-spec-draft": None,
    "syn-spec-revising": [ASSAY],
    "syn-spec-withdrawn": None,
    "syn-spec-expired": None,
    "syn-spec-superseded": [ASSAY, WATER],
}
# Each method of the fixture: the Status column of the staff method list and Draft pending.
METHODS = {
    "syn-method-approved": ("Has approved version", False),
    "syn-method-draft": ("No approved version", True),
    "syn-method-revising": ("Has approved version", True),
    "syn-method-withdrawn": ("No approved version", False),
    "syn-method-expired": ("Has approved version", False),
    "syn-method-superseded": ("Has approved version", False),
    # Its only version is approved but starts later: listed as approved, yet none is in force.
    "syn-method-later": ("Has approved version", False),
}
# A second version of a method, with its own technique and controlled procedure.
SECOND_TECHNIQUE = "Synthetic UV-Vis v2"
SECOND_PROCEDURE = "SOP-SYN-second rev 2"
# Its summary, returned only with the class of text that people wrote.
SECOND_SUMMARY = "Synthetic summary of version 2"
SECOND_EVIDENCE = "VAL-SYN-second"
VALIDATION = "Method validation"
NONE_IN_FORCE = (None, None, None, None, None)
# The pharmacopoeial text an evidence record of a compendial verification names; it stays on the
# record's staff page.
COMPENDIAL_SOURCE = "Synthetic Pharmacopoeia 1.0, chapter 2.2.29"
# Each method of the fixture: the version in force now, as its staff page shows it, and the
# technique, controlled procedure, kind of suitability evidence and its report of that version.
# A pending draft, a withdrawn or expired version is never in force. No fixture version relies
# on an evidence record kept here.
METHODS_IN_FORCE = {
    "syn-method-approved": (
        1,
        "HPLC-UV",
        "SOP-SYN-syn-method-approved rev 1",
        VALIDATION,
        "VAL-SYN-syn-method-approved",
    ),
    "syn-method-draft": NONE_IN_FORCE,
    "syn-method-revising": (
        1,
        "HPLC-UV",
        "SOP-SYN-syn-method-revising rev 1",
        VALIDATION,
        "VAL-SYN-syn-method-revising",
    ),
    "syn-method-withdrawn": NONE_IN_FORCE,
    "syn-method-expired": NONE_IN_FORCE,
    "syn-method-superseded": (
        2,
        SECOND_TECHNIQUE,
        SECOND_PROCEDURE,
        VALIDATION,
        SECOND_EVIDENCE,
    ),
    "syn-method-later": NONE_IN_FORCE,
}


def second_version(author, method, days=None):
    """A new draft version of a method with SECOND_TECHNIQUE and SECOND_PROCEDURE, effective as
    its first version unless days are given."""
    first = method.revisions.get(version=1)
    start, end = window(*days) if days else (first.effective_from, first.effective_until)
    return catalog_services.new_method_revision(
        actor=author,
        method=method,
        technique=SECOND_TECHNIQUE,
        document_ref=SECOND_PROCEDURE,
        suitability_kind="validation",
        suitability_ref=SECOND_EVIDENCE,
        summary=SECOND_SUMMARY,
        effective_from=start,
        effective_until=end,
        reason="Synthetic revision",
    )


def water(author, revision, method):
    """WATER on a draft version."""
    return numeric_line(
        author,
        revision,
        method,
        code="water",
        low=None,
        high="0.5",
        position=3,
        reporting_decimals=1,
        required=False,
    )


def withdraw(revision, actor):
    revision.refresh_from_db()
    catalog_services.withdraw_revision(
        actor=actor, revision=revision, expected_revision=revision.revision, reason="Synthetic"
    )


@pytest.fixture
def records():
    author = person("syn-catalog-author", "quality")
    approver = person("syn-catalog-approver", "quality")

    def method(code, days=(-1, 365)):
        return method_revision(author, code=code, start_days=days[0], end_days=days[1])

    # The approved method lists a suitable instrument; so does the expired one, which is never in
    # force.
    method_resources.equipment(author, "SYN-LC-01", HPLC_LINE["name"])
    approved = method("syn-method-approved")
    method_resources.add(author, approved, method_qualified=True)
    approve(approved, approver)
    method("syn-method-draft")
    revising = method("syn-method-revising")
    approve(revising, approver)
    second_version(author, revising.method)
    withdraw(method("syn-method-withdrawn"), author)
    expired = method("syn-method-expired", (-30, -1))
    method_resources.add(author, expired, method_qualified=True)
    approve(expired, approver)
    superseded = method("syn-method-superseded")
    approve(superseded, approver)
    approve(second_version(author, superseded.method), approver)
    superseded.refresh_from_db()
    assert superseded.superseded_by is not None
    approve(method("syn-method-later", (30, 400)), approver)
    methods = {m.code: m for m in Method.objects.filter(code__in=METHODS)}

    # Each specification tests with the approved method, as approval requires a test line.
    line_method = approved.method
    mat = material(author, code=MATERIAL)
    other = material(author, code="syn-mat-0092")

    def spec(code, stage, of=mat, days=(-1, 365)):
        found, revision = specification(author, of, code=code, stage=stage, days=days)
        numeric_line(author, revision, line_method)
        return found, revision

    found, first = spec("syn-spec-approved", "incoming")
    catalog_services.add_test_line(
        actor=author,
        revision=first,
        reason="Add test",
        code="appearance",
        name="Appearance",
        position=2,
        method=line_method,
        result_type="qualitative",
        expected_result="conforms",
        expected_text="White powder",
    )
    approve(first, approver)
    spec("syn-spec-draft", "in_process")
    revising, first = spec("syn-spec-revising", "finished")
    approve(first, approver)
    start, end = first.effective_from, first.effective_until
    catalog_services.new_specification_revision(
        actor=author,
        specification=revising,
        basis="Synthetic limits, version 2",
        effective_from=start,
        effective_until=end,
        reason="Synthetic revision",
    )
    _, first = spec("syn-spec-withdrawn", "stability")
    withdraw(first, author)
    expired, first = spec("syn-spec-expired", "incoming", other, (-30, -1))
    approve(first, approver)
    superseded, first = spec("syn-spec-superseded", "in_process", other)
    approve(first, approver)
    second = catalog_services.new_specification_revision(
        actor=author,
        specification=superseded,
        basis="Synthetic limits, version 2",
        effective_from=first.effective_from,
        effective_until=first.effective_until,
        reason="Synthetic revision",
    )
    water(author, second, line_method)
    approve(second, approver)
    first.refresh_from_db()
    assert first.superseded_by == second
    assert not SpecificationRevision.objects.get(specification=expired).is_effective(timezone.now())
    specs = {s.code: s for s in Specification.objects.filter(code__in=SPECIFICATIONS)}
    return {"specifications": specs, "methods": methods}


# One entry per group: the tool, the staff page of a record, the list and the constants.
GROUPS = {
    "specifications": (
        "find_specification",
        "catalog:specification",
        "catalog:specifications",
        "spec",
        lookups.SPECIFICATION_NOT_FOUND,
        SPEC,
    ),
    "methods": (
        "find_method",
        "catalog:method",
        "catalog:methods",
        "method",
        lookups.METHOD_NOT_FOUND,
        METHOD,
    ),
}


def find(client, token, group, arguments):
    name = GROUPS[group][0]
    return call(client, token, "tools/call", {"name": name, "arguments": arguments})


def tool_names(client, token):
    return [t["name"] for t in call(client, token, "tools/list").json()["result"]["tools"]]


def staff_link(group, record):
    return "https://testserver" + reverse(GROUPS[group][1], args=[record.pk])


def expected(group, code, record):
    if group == "specifications":
        stage, status, draft_pending = SPECIFICATIONS[code]
        return {
            "code": code,
            "material_code": record.material.code,
            "stage": stage,
            "status": status,
            "draft_pending": draft_pending,
            "url": staff_link(group, record),
        }
    status, draft_pending = METHODS[code]
    return {
        "code": code,
        "status": status,
        "draft_pending": draft_pending,
        "url": staff_link(group, record),
    }


CLASS = lookups.SPECIFICATIONS_METHODS


def model_of(group):
    return Specification if group == "specifications" else Method


def shown_title(group, content):
    """The title as the staff page shows it: the Title fact of a specification, the item after
    the status in the heading line of a method."""
    if group == "specifications":
        return content.split("<dt>Title</dt><dd>", 1)[1].split("</dd>", 1)[0]
    meta = content.split('<ul class="vr-page-meta">', 1)[1].split("</ul>", 1)[0]
    return meta.rsplit("<li>", 1)[1].split("</li>", 1)[0]


def shown_scope(content):
    """The scope as the Scope fact of the staff specification page shows it, without the note that
    follows an overlay."""
    fact = content.split("<dt>Scope</dt><dd>", 1)[1].split("</dd>", 1)[0]
    return fact.split(" (overlay: ", 1)[0]


def shown_in_force(content):
    """The version number the heading line of the staff specification page shows in force, or
    None."""
    meta = content.split('<ul class="vr-page-meta">', 1)[1].split("</ul>", 1)[0]
    if " in force</li>" not in meta:
        return None
    return int(meta.split("Version <strong>", 1)[1].split("</strong>", 1)[0])


def shown_method_in_force(content):
    """The version number the heading line of the staff method page shows in force, or None."""
    meta = content.split('<ul class="vr-page-meta">', 1)[1].split("</ul>", 1)[0]
    found = re.search(r"<li>Version (\d+) in force</li>", meta)
    return int(found.group(1)) if found else None


def shown_method_version(content, record, version):
    """The Technique and Controlled procedure facts of the panel of a version on the staff method
    page."""
    panel = version_panel(content, record, version)
    technique = panel.split("<dt>Technique</dt><dd>", 1)[1].split("</dd>", 1)[0]
    procedure = panel.split("<dt>Controlled procedure</dt><dd>", 1)[1].split("</dd>", 1)[0]
    return text_of(technique), text_of(procedure)


def version_panel(content, record, version):
    revision = record.revisions.get(version=version)
    return content.split(f'id="version-{revision.pk}"', 1)[1].split("</dl>", 1)[0]


def shown_suitability(content, record, version):
    """The Suitability fact of the panel of a version on the staff method page, as the look-up
    returns it: the kind, the report and the evidence record relied on (identifier, whether the
    fact warns that it was withdrawn, and the link), or None for an external reference only."""
    panel = version_panel(content, record, version)
    fact = panel.split("<dt>Suitability</dt><dd>", 1)[1].split("</dd>", 1)[0]
    link = re.search(r'<a class="vr-id-link" href="([^"]+)">([^<]+)</a> · ', fact)
    if link:
        fact = fact[link.end() :]
    kind, rest = fact.split(" · ", 1)
    report = text_of(rest.split("<small>", 1)[0].split("<span", 1)[0])
    record_ = None
    if link:
        state = "Withdrawn" if "Record withdrawn" in fact else "Approved"
        record_ = {"identifier": link.group(2), "state": state, "url": link.group(1)}
    return text_of(kind), report, record_


def shown_basis(client, record, version):
    """The basis as the Basis fact of the staff page of the version shows it."""
    revision = record.revisions.get(version=version)
    page = client.get(reverse("catalog:specification_revision", args=[revision.pk]))
    assert page.status_code == 200
    content = page.content.decode()
    return content.split("<dt>Basis</dt><dd>", 1)[1].split("</dd>", 1)[0]


def text_of(cell):
    return html.unescape(re.sub(r"<[^>]+>", "", cell)).strip()


def shown_tests(client, record, version):
    """The tests as the Tests and acceptance criteria table of the staff page of the version shows
    them, in its order."""
    revision = record.revisions.get(version=version)
    page = client.get(reverse("catalog:specification_revision", args=[revision.pk]))
    assert page.status_code == 200
    content = page.content.decode()
    table = content.split("Tests and acceptance criteria</caption>", 1)[1]
    table = table.split("<tbody>", 1)[1].split("</tbody>", 1)[0]
    shown = []
    for row in re.findall(r"<tr>(.*?)</tr>", table, re.S):
        cells = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)
        code, name = cells[1].split("<br>", 1)
        criterion, result_type = cells[3].split("<br>", 1)
        shown.append(
            {
                "position": int(text_of(cells[0])),
                "code": text_of(code),
                "name": text_of(name),
                "method": text_of(cells[2]),
                "result_type": text_of(result_type.split("</span>", 1)[0]),
                "criterion": text_of(criterion),
                "rounding": text_of(cells[4]),
                "required": text_of(cells[6]),
            }
        )
    return shown


def class_fields(group, record):
    """The fields the specifications and methods class adds to the look-up of a record."""
    if group == "specifications":
        version, basis = IN_FORCE[record.code]
        return {
            "title": record.title,
            "scope": record.scope,
            "version_in_force": version,
            "basis": basis,
            "tests": TESTS[record.code],
            "page": 1,
            "next_page": None,
        }
    version, technique, procedure, kind, report = METHODS_IN_FORCE[record.code]
    return {
        "title": record.title,
        "version_in_force": version,
        "technique": technique,
        "controlled_procedure": procedure,
        "suitability_kind": kind,
        "suitability_evidence": report,
        "evidence_record": None,
        # Only the approved method lists a suitable resource; the others' versions in force show
        # an empty table, and the expired method's instrument is not returned.
        "resources": (
            ([HPLC_LINE] if record.code == METHOD else []) if version is not None else None
        ),
    }


def recorded(group):
    return AssistantCall.objects.filter(operation=f"tools/call {GROUPS[group][0]}")


# Settings


@pytest.mark.parametrize("group", GROUPS)
def test_an_administrator_signs_each_group_on_its_own(client, users, enabled, group):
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
    sign(users["admin"], lookups=["specifications"])
    token = connect(client, users["quality"])["access_token"]
    assert tool_names(client, token) == ["who_am_i", "find_specification"]
    sign(users["admin"], lookups=["methods"])
    assert tool_names(client, token) == ["who_am_i", "find_method"]
    sign(users["admin"], lookups=["specifications", "methods"])
    assert tool_names(client, token) == ["who_am_i", "find_specification", "find_method"]
    sign(users["admin"], lookups=list(lookups.GROUPS))
    assert tool_names(client, token) == list(lookups.TOOLS)


def test_the_code_lengths_are_the_ones_a_record_can_hold():
    assert lookups.SPECIFICATION_CODE_LENGTH == Specification._meta.get_field("code").max_length
    assert lookups.METHOD_CODE_LENGTH == Method._meta.get_field("code").max_length
    assert lookups.MAX_METHOD_RESOURCES == MAX_METHOD_RESOURCES


# The look-ups


@pytest.mark.parametrize("group", GROUPS)
def test_a_quality_person_finds_a_record_by_its_exact_code(client, users, enabled, records, group):
    sign(users["admin"], lookups=[group])
    token = connect(client, users["quality"])["access_token"]
    listed = call(client, token, "tools/list").json()["result"]["tools"][1]
    assert listed["name"] == GROUPS[group][0]
    assert listed["annotations"]["readOnlyHint"] is True

    code = GROUPS[group][5]
    record = records[group][code]
    result = find(client, token, group, {"code": code}).json()["result"]
    assert result["isError"] is False
    assert result["structuredContent"] == expected(group, code, record)
    assert set(result["structuredContent"]) == set(listed["outputSchema"]["required"])
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    # Record facts only: no title, basis, limit, test line, procedure or evidence reference.
    text = result["content"][0]["text"]
    for withheld in ("Synthetic", "SOP-SYN", "VAL-SYN", "HPLC", "assay", "%"):
        assert withheld not in text

    # The link opens the staff page, which asks for the usual sign-in.
    client.logout()
    assert client.get(staff_link(group, record)).status_code == 302


@pytest.mark.parametrize(
    ("group", "code"),
    [
        *[
            ("specifications", code)
            for code in (
                "syn-spec-none",
                "SYN-SPEC-APPROVED",
                "syn-spec-approve",
                f" {SPEC}",
                f"{SPEC} ",
                "syn-spec",
                "syn-spec-%",
                "syn-spec-_pproved",
                MATERIAL,
                METHOD,
            )
        ],
        *[
            ("methods", code)
            for code in (
                "syn-method-none",
                "SYN-METHOD-APPROVED",
                "syn-method-approve",
                f" {METHOD}",
                f"{METHOD} ",
                "syn-method",
                "syn-method-%",
                "syn-method-_pproved",
                SPEC,
            )
        ],
    ],
)
def test_an_unknown_or_inexact_code_answers_as_not_found(
    client, users, enabled, records, group, code
):
    sign(users["admin"], lookups=[group])
    token = connect(client, users["quality"])["access_token"]
    response = find(client, token, group, {"code": code})
    assert response.status_code == 200
    result = response.json()["result"]
    assert result["isError"] is True
    assert result["content"] == [{"type": "text", "text": GROUPS[group][4]}]
    assert "structuredContent" not in result
    assert [(c.outcome, c.refusal) for c in recorded(group)] == [(AssistantCall.ANSWERED, "")]


@pytest.mark.parametrize("group", GROUPS)
def test_a_record_the_person_may_not_open_answers_exactly_as_not_found(
    client, users, enabled, records, monkeypatch, group
):
    # With the class on, a hidden record gives no title either.
    sign(users["admin"], lookups=[group], classes=[CLASS])
    token = connect(client, users["quality"])["access_token"]
    unknown = find(client, token, group, {"code": "syn-none"}).json()["result"]

    checked = []

    def refused(request):
        checked.append(request.user)
        raise PermissionDenied

    # The rule the staff specification and method pages apply (catalog.views, read_access).
    # Every laboratory role passes it today, so the refusal is simulated. The look-ups must call
    # it through the module (catalog.web.read_access) for this replacement to apply.
    monkeypatch.setattr("catalog.web.read_access", refused)
    hidden = find(client, token, group, {"code": GROUPS[group][5]}).json()["result"]
    assert checked == [users["quality"]], "the look-up must apply catalog.web.read_access"
    assert hidden == unknown
    # The record of calls cannot tell them apart either.
    assert [(c.outcome, c.refusal) for c in recorded(group)] == [(AssistantCall.ANSWERED, "")] * 2


@pytest.mark.parametrize("role", sorted(ROLES))
@pytest.mark.parametrize("group", GROUPS)
def test_each_role_allowed_reads_only_what_its_pages_show(client, users, records, group, role):
    sign(users["admin"], enabled=True, roles=[role], clients=[CLIENT], lookups=[group])
    person_ = users[role]
    token = connect(client, person_)["access_token"]
    client.force_login(person_)
    _tool, page_name, list_name, context_name, _missing, _code = GROUPS[group]
    shown = SPECIFICATIONS if group == "specifications" else METHODS
    assert set(records[group]) == set(shown)
    for code, record in records[group].items():
        facts = find(client, token, group, {"code": code}).json()["result"]["structuredContent"]
        assert facts == expected(group, code, record)
        page = client.get(facts["url"])
        assert page.status_code == 200
        assert page.context[context_name] == record
        content = page.content.decode()
        assert facts["code"] in content
        if group == "specifications":
            assert facts["material_code"] in content and facts["stage"] in content
        # The status as the list's own row shows it.
        listing = client.get(reverse(list_name), {"q": code})
        assert [r.code for r in listing.context["page_obj"]] == [code]
        link = f'href="{reverse(page_name, args=[record.pk])}"'
        row = listing.content.decode().split(link, 1)[1].split("</tr>", 1)[0]
        assert facts["status"] in row
        assert ("Draft pending" in row) is facts["draft_pending"]

    # With the specifications and methods class on, the title and a specification's scope and
    # version in force as the same page shows them, and that version's basis as its page does.
    sign(users["admin"], classes=[CLASS])
    for code, record in records[group].items():
        facts = find(client, token, group, {"code": code}).json()["result"]["structuredContent"]
        assert facts == expected(group, code, record) | class_fields(group, record)
        page = client.get(facts["url"]).content.decode()
        assert shown_title(group, page) == html.escape(facts["title"])
        if group == "specifications":
            assert shown_scope(page) == facts["scope"]
            assert shown_in_force(page) == facts["version_in_force"]
            if facts["version_in_force"] is not None:
                shown = shown_basis(client, record, facts["version_in_force"])
                assert shown == html.escape(facts["basis"])
                assert shown_tests(client, record, facts["version_in_force"]) == facts["tests"]
        else:
            # A method's version in force as the same line shows it, and that version's
            # technique, controlled procedure, suitability evidence and suitable resources as its
            # panel on the page shows them.
            assert shown_method_in_force(page) == facts["version_in_force"]
            if facts["version_in_force"] is not None:
                assert shown_method_version(page, record, facts["version_in_force"]) == (
                    facts["technique"],
                    facts["controlled_procedure"],
                )
                assert shown_suitability(page, record, facts["version_in_force"]) == (
                    facts["suitability_kind"],
                    facts["suitability_evidence"],
                    facts["evidence_record"],
                )
                assert (
                    shown_resources(page, record, facts["version_in_force"]) == facts["resources"]
                )


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"code": 42},
        {"code": ""},
        {"code": "a" * 61},
        {"number": "syn-code"},
        {"code": "syn-code", "stage": "incoming"},
    ],
)
@pytest.mark.parametrize("group", GROUPS)
def test_arguments_that_do_not_fit_are_a_tool_error_the_model_can_correct(
    client, users, enabled, group, arguments
):
    sign(users["admin"], lookups=[group])
    token = connect(client, users["quality"])["access_token"]
    body = find(client, token, group, arguments).json()
    assert "error" not in body
    result = body["result"]
    assert result["isError"] is True and "structuredContent" not in result
    what = "specification code" if group == "specifications" else "method code"
    assert f"exact {what}" in result["content"][0]["text"]
    assert [(c.outcome, c.refusal) for c in recorded(group)] == [
        (AssistantCall.REFUSED, "invalid_request")
    ]


@pytest.mark.parametrize("code", ["syn\u0000spec", "syn-\ud800"])
@pytest.mark.parametrize("group", GROUPS)
def test_characters_no_code_can_hold_answer_as_not_found(client, users, enabled, group, code):
    sign(users["admin"], lookups=[group])
    token = connect(client, users["quality"])["access_token"]
    body = find(client, token, group, {"code": code})
    assert body.status_code == 200
    assert body.json()["result"]["content"][0]["text"] == GROUPS[group][4]


@pytest.mark.parametrize("group", GROUPS)
def test_switching_the_group_off_or_removing_the_role_stops_the_next_look_up(
    client, users, enabled, records, group
):
    sign(users["admin"], lookups=[group])
    code = GROUPS[group][5]
    token = connect(client, users["quality"])["access_token"]
    assert find(client, token, group, {"code": code}).json()["result"]["isError"] is False
    other = "methods" if group == "specifications" else "specifications"
    sign(users["admin"], lookups=["lots", other])
    assert tool_names(client, token) == ["who_am_i", "find_lot", GROUPS[other][0]]
    assert "result" not in find(client, token, group, {"code": code}).json()
    sign(users["admin"], lookups=[group])
    assert find(client, token, group, {"code": code}).status_code == 200
    assign_roles(actor=users["admin"], user=users["quality"], roles=[], reason="End pilot")
    response = find(client, token, group, {"code": code})
    assert response.status_code == 401
    assert code not in response.content.decode()


# The specifications and methods class


# A title with characters a page escapes, given when the record is created.
TITLE = "Synthetic assay & identity <HPLC> \u2265 98.0 %"
# An overlay scope naming a synthetic customer, as a specification may be scoped.
SCOPE = "syn-customer-0042"


def titled(group, records):
    """A new draft specification or method named TITLE, and the record facts of its look-up."""
    author = person("syn-catalog-titler", "quality")
    start, end = timezone.localdate(), timezone.localdate() + timedelta(days=365)
    if group == "specifications":
        mat = records["specifications"][SPEC].material
        record = catalog_services.create_specification(
            actor=author,
            code="syn-spec-titled",
            title=TITLE,
            material=mat,
            stage="incoming",
            scope=SCOPE,
            basis="Synthetic limits for testing only",
            effective_from=start,
            effective_until=end,
            reason="Synthetic specification",
        )[0]
        facts = {"material_code": mat.code, "stage": "Incoming material"}
        # Its only version is a draft, so none is in force and no basis comes back.
        added = {
            "title": TITLE,
            "scope": SCOPE,
            "version_in_force": None,
            "basis": None,
            "tests": None,
            "page": 1,
            "next_page": None,
        }
    else:
        record = catalog_services.create_method(
            actor=author,
            code="syn-method-titled",
            title=TITLE,
            technique="HPLC-UV",
            document_ref="SOP-SYN-titled rev 1",
            suitability_kind="validation",
            suitability_ref="VAL-SYN-titled",
            effective_from=start,
            effective_until=end,
            reason="Synthetic method",
        )[0]
        facts = {}
        # Its only version is a draft, so none is in force and no technique, procedure or
        # suitability evidence comes back.
        added = {
            "title": TITLE,
            "version_in_force": None,
            "technique": None,
            "controlled_procedure": None,
            "suitability_kind": None,
            "suitability_evidence": None,
            "evidence_record": None,
            "resources": None,
        }
    return (
        record,
        added,
        {
            "code": record.code,
            **facts,
            "status": "No approved version",
            "draft_pending": True,
            "url": staff_link(group, record),
        },
    )


@pytest.mark.parametrize("group", GROUPS)
def test_the_class_adds_its_fields_and_switching_it_off_removes_them(
    client, users, enabled, records, group
):
    record, added, base = titled(group, records)
    assert record.title == TITLE
    sign(users["admin"], lookups=[group])
    token = connect(client, users["quality"])["access_token"]

    def answer():
        result = find(client, token, group, {"code": record.code}).json()["result"]
        assert result["isError"] is False
        assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
        return result["structuredContent"]

    def listed():
        tools = call(client, token, "tools/list").json()["result"]["tools"]
        return {t["name"]: t for t in tools}[GROUPS[group][0]]

    assert answer() == base
    off = listed()
    # One schema fits both answers: the fields are declared but never required.
    declared = {
        "title": "string",
        "scope": "string",
        "version_in_force": ["integer", "null"],
        "basis": ["string", "null"],
        "tests": ["array", "null"],
        "page": "integer",
        "next_page": ["integer", "null"],
        "technique": ["string", "null"],
        "controlled_procedure": ["string", "null"],
        "suitability_kind": ["string", "null"],
        "suitability_evidence": ["string", "null"],
        "evidence_record": ["object", "null"],
        "resources": ["array", "null"],
    }
    for field in added:
        assert off["outputSchema"]["properties"][field]["type"] == declared[field]
        assert field not in off["outputSchema"]["required"]
    if group == "specifications":
        tests = off["outputSchema"]["properties"]["tests"]
        assert tests["maxItems"] == lookups.PAGE_SIZE
        assert set(tests["items"]["required"]) == set(ASSAY)
        assert tests["items"]["additionalProperties"] is False
    else:
        held = off["outputSchema"]["properties"]["evidence_record"]
        assert set(held["required"]) == {"identifier", "state", "url"}
        assert held["additionalProperties"] is False
        listed_resources = off["outputSchema"]["properties"]["resources"]
        assert listed_resources["maxItems"] == MAX_METHOD_RESOURCES
        assert set(listed_resources["items"]["required"]) == set(HPLC_LINE)
        assert listed_resources["items"]["additionalProperties"] is False
    assert off["outputSchema"]["additionalProperties"] is False
    assert "which the laboratory has not switched on" in off["description"]

    # Another class adds nothing to this look-up.
    sign(users["admin"], classes=[lookups.SUPPLIERS_RECIPIENTS])
    assert answer() == base
    assert listed() == off

    # The same connection: the next call reads the class, and the fields come back exactly.
    sign(users["admin"], classes=[CLASS])
    assert answer() == base | added
    on = listed()
    assert on["outputSchema"] == off["outputSchema"]
    assert "switched the specifications and methods class on" in on["description"]

    # The staff page shows the same title and scope.
    client.force_login(users["quality"])
    page = client.get(base["url"]).content.decode()
    assert shown_title(group, page) == html.escape(TITLE)
    if group == "specifications":
        assert shown_scope(page) == SCOPE

    sign(users["admin"], classes=[])
    assert answer() == base
    assert listed() == off


def test_no_evidence_or_other_version_comes_with_the_fields(client, users, enabled, records):
    """The class adds the tests of a specification's version in force, each naming its method by
    code only: no method's technique, procedure, evidence or resources come with them. A method's
    own look-up adds the technique, controlled procedure, suitability evidence and suitable
    resources of its version in force only, never another version's procedure or evidence, nor
    the version's summary."""
    sign(users["admin"], lookups=list(GROUPS), classes=[CLASS])
    token = connect(client, users["quality"])["access_token"]
    for group in GROUPS:
        for code in records[group]:
            result = find(client, token, group, {"code": code}).json()["result"]
            facts = result["structuredContent"]
            text = result["content"][0]["text"]
            assert facts["title"] == f"Synthetic {code}"
            # The method look-up has no scope; every fixture specification is general.
            assert facts.get("scope") == ("general" if group == "specifications" else None)
            if group == "methods":
                assert set(facts) == {
                    *expected(group, code, records[group][code]),
                    "title",
                    "version_in_force",
                    "technique",
                    "controlled_procedure",
                    "suitability_kind",
                    "suitability_evidence",
                    "evidence_record",
                    "resources",
                }
                # No acceptance limit; the record number in the link can hold any digits.
                assert "98" not in text.replace(facts["url"], "")
                # Only the procedure and evidence of the version in force: version 1 of
                # syn-method-superseded and the pending draft of syn-method-revising stay on the
                # staff page.
                procedures = set(re.findall(r"SOP-SYN-[\w-]+ rev \d", text))
                reports = set(re.findall(r"VAL-SYN-[\w-]+", text))
                in_force = METHODS_IN_FORCE[code]
                assert procedures == ({in_force[2]} if in_force[2] else set())
                assert reports == ({in_force[4]} if in_force[4] else set())
                if code == "syn-method-revising":
                    assert SECOND_TECHNIQUE not in text and SECOND_PROCEDURE not in text
                    assert SECOND_EVIDENCE not in text
                withheld = ("Synthetic summary",)
            else:
                assert facts["tests"] == TESTS[code]
                withheld = ("SOP-SYN", "VAL-SYN", "HPLC")
            for fragment in withheld:
                assert fragment not in text


def test_the_technique_and_procedure_are_the_method_version_in_force_now(
    client, users, enabled, records
):
    """A pending draft's technique, procedure and suitability evidence are never returned; once
    the draft is approved and supersedes the version in force, the next call returns the new
    version with its technique, procedure and evidence. An approved version that starts later is
    not in force yet. Version 2 lists no suitable resources, so its table is empty."""
    sign(users["admin"], lookups=["methods"], classes=[CLASS])
    token = connect(client, users["quality"])["access_token"]
    record = records["methods"]["syn-method-revising"]

    def in_force():
        facts = find(client, token, "methods", {"code": record.code}).json()["result"][
            "structuredContent"
        ]
        return (
            facts["version_in_force"],
            facts["technique"],
            facts["controlled_procedure"],
            facts["suitability_evidence"],
        )

    draft = record.revisions.get(version=2)
    assert draft.status == "draft" and draft.document_ref == SECOND_PROCEDURE
    first = (1, "HPLC-UV", "SOP-SYN-syn-method-revising rev 1", "VAL-SYN-syn-method-revising")
    assert in_force() == first

    approve(draft, person("syn-catalog-approver-2", "quality"))
    second = (2, SECOND_TECHNIQUE, SECOND_PROCEDURE, SECOND_EVIDENCE)
    assert in_force() == second
    client.force_login(users["quality"])
    url = reverse("catalog:method", args=[record.pk])
    page = client.get(url).content.decode()
    assert shown_method_in_force(page) == 2
    assert shown_method_version(page, record, 2) == second[1:3]
    assert shown_suitability(page, record, 2) == (VALIDATION, SECOND_EVIDENCE, None)
    # Neither version lists suitable resources: the panel says none are listed.
    assert shown_resources(page, record, 2) == []

    # An approved version whose effective period has not started yet is not in force.
    later = catalog_services.new_method_revision(
        actor=person("syn-catalog-author-3", "quality"),
        method=record,
        technique="Synthetic GC-FID v3",
        document_ref="SOP-SYN-third rev 3",
        suitability_kind="validation",
        suitability_ref="VAL-SYN-third",
        effective_from=window(30, 400)[0],
        effective_until=window(30, 400)[1],
        reason="Synthetic future revision",
    )
    approve(later, person("syn-catalog-approver-3", "quality"))
    assert in_force() == second
    assert shown_method_in_force(client.get(url).content.decode()) == 2


def test_the_evidence_record_relied_on_comes_with_its_state_and_staff_page(
    client, users, enabled, records
):
    """A method version in force that relies on an evidence record kept here returns the record's
    identifier, state and staff page with the kind and report taken from it, as the version's
    Suitability fact shows them, and nothing else of the record. Once quality withdraws the
    record, the next call says Withdrawn, as the fact warns, and the version stays in force."""
    author = person("syn-evidence-author", "quality")
    analyst = person("syn-evidence-analyst", "analyst")
    checker = person("syn-evidence-checker", "quality")
    draft = method_revision(author, code="syn-method-evidence")
    item = evidence_records.record(
        analyst, draft.method, kind="compendial_verification", source=COMPENDIAL_SOURCE
    )
    evidence_records.characteristic(analyst, item)
    item = evidence_records.approve_record(item, checker)
    method_evidence.set_suitability(
        actor=author, revision=draft, reason="Evidence approved", evidence=item
    )
    approve(draft, person("syn-evidence-approver", "quality"))
    record = draft.method

    sign(users["admin"], lookups=["methods"], classes=[CLASS])
    token = connect(client, users["quality"])["access_token"]
    client.force_login(users["quality"])

    def answer():
        result = find(client, token, "methods", {"code": record.code}).json()["result"]
        return result["structuredContent"], result["content"][0]["text"]

    facts, text = answer()
    held = {
        "identifier": item.identifier,
        "state": "Approved",
        "url": "https://testserver" + reverse("catalog:evidence_detail", args=[item.pk]),
    }
    report = evidence_records.FIELDS["report_ref"]
    assert facts["version_in_force"] == 1
    assert (facts["suitability_kind"], facts["suitability_evidence"]) == (
        "Compendial method verification",
        report,
    )
    assert facts["evidence_record"] == held
    page = client.get(facts["url"]).content.decode()
    assert shown_suitability(page, record, 1) == (
        facts["suitability_kind"],
        report,
        {**held, "url": reverse("catalog:evidence_detail", args=[item.pk])},
    )
    # The record's staff page opens for the same person.
    assert client.get(held["url"]).status_code == 200
    # Nothing else of the record: its title, procedure studied, intended use, source, protocol,
    # report link, conclusion and characteristics stay on its staff page.
    withheld = ("title", "procedure_ref", "intended_use", "protocol_ref", "report_url", "statement")
    for field in withheld:
        assert evidence_records.FIELDS[field] not in text
    assert COMPENDIAL_SOURCE not in text
    for fragment in ("Recovery", "99.6", "accuracy", "Suitable for", '"suitable"'):
        assert fragment not in text

    # A pending draft that relies on another approved record changes nothing: only the record of
    # the version in force is returned.
    second = catalog_services.new_method_revision(
        actor=author,
        method=record,
        technique=SECOND_TECHNIQUE,
        document_ref=SECOND_PROCEDURE,
        suitability_kind="validation",
        suitability_ref=SECOND_EVIDENCE,
        effective_from=window()[0],
        effective_until=window()[1],
        reason="Synthetic revision",
    )
    other = evidence_records.record(analyst, record, report_ref="VR-SYN-other rev 1")
    evidence_records.characteristic(analyst, other)
    other = evidence_records.approve_record(other, checker)
    method_evidence.set_suitability(
        actor=author, revision=second, reason="Evidence approved", evidence=other
    )
    facts, text = answer()
    assert facts["version_in_force"] == 1
    assert facts["evidence_record"] == held
    assert f'"{other.identifier}"' not in text and "VR-SYN-other" not in text

    item.refresh_from_db()
    method_evidence.withdraw_evidence(
        actor=checker,
        pin=PIN,
        evidence=item,
        expected_revision=item.revision,
        reason="Synthetic withdrawal",
    )
    assert MethodEvidence.objects.get(pk=item.pk).state == "withdrawn"
    facts, _text = answer()
    assert facts["version_in_force"] == 1
    assert facts["evidence_record"] == {**held, "state": "Withdrawn"}
    page = client.get(facts["url"]).content.decode()
    assert shown_suitability(page, record, 1) == (
        facts["suitability_kind"],
        report,
        {**held, "state": "Withdrawn", "url": reverse("catalog:evidence_detail", args=[item.pk])},
    )


# The suitable resources a method version may list, one of each kind, as the look-up returns them.
HPLC_LINE = {
    "name": "HPLC",
    "kind": "Instrument category",
    "use": "Recorded with every result",
    "qualified_for_method": True,
}
STANDARD_LINE = {
    "name": "Caffeine RS",
    "kind": "Reference standard",
    "use": "Recorded with every result",
    "qualified_for_method": False,
}
SOLVENT_LINE = {
    "name": "Acetonitrile",
    "kind": "Reagent",
    "use": "May be used",
    "qualified_for_method": False,
}
MOBILE_PHASE_LINE = {
    "name": "Mobile phase A",
    "kind": "Prepared solution",
    "use": "Recorded with every result",
    "qualified_for_method": False,
}
BALANCE_LINE = {
    "name": "Analytical balance",
    "kind": "Instrument category",
    "use": "May be used",
    "qualified_for_method": False,
}


def shown_resources(content, record, version):
    """The Suitable instruments, reagents and standards table of the panel of a version on the
    staff method page, as the look-up returns it, or [] when the panel says none are listed."""
    revision = record.revisions.get(version=version)
    panel = content.split(f'id="version-{revision.pk}"', 1)[1].split('id="version-', 1)[0]
    panel = panel.split("Suitable instruments, reagents and standards</h3>", 1)[1]
    if panel.lstrip().startswith("<p>None listed."):
        return []
    table = panel.split("<tbody>", 1)[1].split("</tbody>", 1)[0]
    shown = []
    for row in re.findall(r"<tr>(.*?)</tr>", table, re.S):
        cells = re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", row, re.S)
        name, kind = cells[0].split("<small", 1)
        use = cells[1].split("<small", 1)
        shown.append(
            {
                "name": text_of(name),
                "kind": text_of("<small" + kind),
                "use": text_of(use[0]),
                "qualified_for_method": f"Qualified for {record.code}" in cells[1],
            }
        )
    return shown


def test_the_resources_are_the_method_version_in_force_now_as_its_table_shows_them(
    client, users, enabled, records
):
    """The resources of the version in force come in the order of its Suitable instruments,
    reagents and standards table, each kind as the table names it, without what the register holds
    now (asset IDs, lots and their states). A pending draft's resources are never returned; once
    it is approved and supersedes the version in force, the next call returns its resources."""
    author = person("syn-resource-author", "quality")
    approver = person("syn-resource-approver", "quality")
    analyst = person("syn-resource-analyst", "analyst")
    method_resources.equipment(analyst, "SYN-LC-07", "HPLC")
    method_resources.equipment(analyst, "SYN-BAL-07", "Analytical balance")
    method_resources.lot(analyst, "SYN-RS-07", "Caffeine RS")
    method_resources.lot(analyst, "SYN-R-07", "Acetonitrile", kind="reagent")
    method_resources.lot(analyst, "SYN-PS-07", "Mobile phase A", kind="prepared_solution")
    draft = method_revision(author, code="syn-method-resources")
    record = draft.method

    def add(revision, line, kind):
        method_resources.add(
            author,
            revision,
            kind=kind,
            name=line["name"],
            required=line["use"] == "Recorded with every result",
            method_qualified=line["qualified_for_method"],
        )

    # Listed in an order no sort of name or kind gives.
    add(draft, STANDARD_LINE, "reference_standard")
    add(draft, HPLC_LINE, "instrument")
    add(draft, SOLVENT_LINE, "reagent")
    add(draft, MOBILE_PHASE_LINE, "prepared_solution")
    first = [STANDARD_LINE, HPLC_LINE, SOLVENT_LINE, MOBILE_PHASE_LINE]

    sign(users["admin"], lookups=["methods"], classes=[CLASS])
    token = connect(client, users["quality"])["access_token"]
    client.force_login(users["quality"])

    def answer():
        result = find(client, token, "methods", {"code": record.code}).json()["result"]
        return result["structuredContent"], result["content"][0]["text"]

    # A draft only: nothing is in force, so no resources come back.
    facts, _text = answer()
    assert (facts["version_in_force"], facts["resources"]) == (None, None)

    approve(draft, approver)
    facts, text = answer()
    assert facts["version_in_force"] == 1
    assert facts["resources"] == first
    page = client.get(facts["url"]).content.decode()
    assert shown_resources(page, record, 1) == first
    # The page shows the register beside each line; the look-up does not.
    assert "SYN-LC-07" in page and "SYN-RS-07" in page
    # Lot numbers are L- and the identifier, so the identifiers cover them too.
    for fragment in ("SYN-LC-01", "SYN-LC-07", "SYN-BAL-07", "SYN-RS-07", "SYN-R-07", "SYN-PS-07"):
        assert fragment not in text

    # A new draft copies the lines; one removed and one added stay on the draft.
    second = catalog_services.new_method_revision(
        actor=author,
        method=record,
        technique=SECOND_TECHNIQUE,
        document_ref=SECOND_PROCEDURE,
        suitability_kind="validation",
        suitability_ref=SECOND_EVIDENCE,
        effective_from=window()[0],
        effective_until=window()[1],
        reason="Synthetic revision",
    )
    catalog_services.remove_method_resource(
        actor=author, item=second.resources.get(name="Acetonitrile"), reason="Not suitable"
    )
    add(second, BALANCE_LINE, "instrument")
    facts, text = answer()
    assert facts["version_in_force"] == 1
    assert facts["resources"] == first
    assert "Analytical balance" not in text

    approve(second, person("syn-resource-approver-2", "quality"))
    facts, text = answer()
    then = [STANDARD_LINE, HPLC_LINE, MOBILE_PHASE_LINE, BALANCE_LINE]
    assert facts["version_in_force"] == 2
    assert facts["resources"] == then
    assert shown_resources(client.get(facts["url"]).content.decode(), record, 2) == then
    assert "Acetonitrile" not in text


def test_the_basis_and_tests_are_the_version_in_force_now_and_follow_approval(
    client, users, enabled, records
):
    """A pending draft's basis and tests are never returned; once the draft is approved and
    supersedes the version in force, the next call returns the new version, its basis and its
    tests."""
    sign(users["admin"], lookups=["specifications"], classes=[CLASS])
    token = connect(client, users["quality"])["access_token"]
    record = records["specifications"]["syn-spec-revising"]

    def in_force():
        facts = find(client, token, "specifications", {"code": record.code}).json()["result"][
            "structuredContent"
        ]
        return facts["version_in_force"], facts["basis"], facts["tests"]

    draft = record.revisions.get(version=2)
    assert draft.status == "draft" and draft.basis == "Synthetic limits, version 2"
    water(person("syn-catalog-author-2", "quality"), draft, Method.objects.get(code=METHOD))
    assert in_force() == (1, "Synthetic limits for testing only", [ASSAY])

    approve(draft, person("syn-catalog-approver-2", "quality"))
    assert in_force() == (2, "Synthetic limits, version 2", [ASSAY, WATER])
    client.force_login(users["quality"])
    url = reverse("catalog:specification", args=[record.pk])
    assert shown_in_force(client.get(url).content.decode()) == 2
    assert shown_basis(client, record, 2) == "Synthetic limits, version 2"
    assert shown_tests(client, record, 2) == [ASSAY, WATER]

    # An approved version whose effective period has not started yet is not in force.
    later_start, later_end = window(30, 400)
    third_author = person("syn-catalog-author-3", "quality")
    later = catalog_services.new_specification_revision(
        actor=third_author,
        specification=record,
        basis="Synthetic limits, version 3",
        effective_from=later_start,
        effective_until=later_end,
        reason="Synthetic future revision",
    )
    catalog_services.remove_test_line(
        actor=third_author,
        line=later.tests.get(code="water"),
        reason="Synthetic removal",
    )
    approve(later, person("syn-catalog-approver-3", "quality"))
    assert in_force() == (2, "Synthetic limits, version 2", [ASSAY, WATER])
    assert shown_in_force(client.get(url).content.decode()) == 2


def test_every_kind_of_line_comes_as_the_staff_table_shows_it(client, users, enabled, records):
    """A line judged in stages, a sample-unit plan, a sampling plan for each sampled container, a
    numeric line with a guarded decision rule and a plain count, each as the version page shows
    it: the criterion holds the decision rule with U and k and the plan or table summary."""
    author = person("syn-catalog-kinds", "quality")
    method = Method.objects.get(code=METHOD)
    record, draft = specification(author, material(author, code="syn-mat-0094"), "syn-spec-kinds")
    for data in (form_data(method), unit_plan_data(method, position="2")):
        form = catalog_forms.TestLineForm(data)
        assert form.is_valid(), form.errors
        catalog_services.add_test_line(actor=author, revision=draft, **form.cleaned_data)
    plan_line(author, draft, method, position=3, per_container=True)
    numeric_line(author, draft, method, low="95.0", high="105.0", position=4, **GUARDED)
    count_line(author, draft, method, position=5)
    approve(draft, person("syn-catalog-approver-5", "quality"))
    sign(users["admin"], lookups=["specifications"], classes=[CLASS])
    token = connect(client, users["quality"])["access_token"]
    facts = find(client, token, "specifications", {"code": record.code}).json()["result"][
        "structuredContent"
    ]
    client.force_login(users["quality"])
    assert facts["tests"] == shown_tests(client, record, 1)
    lines = {t["code"]: t for t in facts["tests"]}
    assert list(lines) == ["dissolution", "units", "major_defects", "assay", "tamc"]
    assert lines["dissolution"]["rounding"] == "0 decimals"
    assert "(acceptance table in stages)" in lines["dissolution"]["criterion"]
    assert "m = 10" in lines["units"]["criterion"]
    assert "(sampling by attributes)" in lines["major_defects"]["criterion"]
    assert lines["major_defects"]["required"] == "Required for each sampled container"
    assert "U = 0.8 %" in lines["assay"]["criterion"]
    assert "k = 2" in lines["assay"]["criterion"]
    assert (lines["tamc"]["result_type"], lines["tamc"]["criterion"]) == (
        "Count (whole number)",
        "\u2264 1000 CFU/g",
    )
    # Where U was evaluated stays on the version page.
    assert GUARDED["uncertainty_basis"] not in json.dumps(facts)


def test_the_tests_come_in_pages_of_at_most_fifty(client, users, enabled, records):
    author = person("syn-catalog-pager", "quality")
    method = Method.objects.get(code=METHOD)
    record, draft = specification(author, material(author, code="syn-mat-0093"), "syn-spec-many")
    for n in range(1, lookups.PAGE_SIZE + 2):
        numeric_line(author, draft, method, code=f"syn-test-{n:03}", position=n)
    approve(draft, person("syn-catalog-approver-4", "quality"))
    sign(users["admin"], lookups=["specifications"], classes=[CLASS])
    token = connect(client, users["quality"])["access_token"]

    def answer(arguments):
        return find(client, token, "specifications", arguments).json()["result"]

    first = answer({"code": record.code})["structuredContent"]
    assert answer({"code": record.code, "page": 1})["structuredContent"] == first
    assert [t["code"] for t in first["tests"]] == [
        f"syn-test-{n:03}" for n in range(1, lookups.PAGE_SIZE + 1)
    ]
    assert (first["page"], first["next_page"]) == (1, 2)
    second = answer({"code": record.code, "page": 2})["structuredContent"]
    assert [t["code"] for t in second["tests"]] == [f"syn-test-{lookups.PAGE_SIZE + 1:03}"]
    assert (second["page"], second["next_page"]) == (2, None)
    # Every page carries the same record facts and class fields.
    assert {k: v for k, v in first.items() if k not in ("tests", "page", "next_page")} == {
        k: v for k, v in second.items() if k not in ("tests", "page", "next_page")
    }
    client.force_login(users["quality"])
    assert shown_tests(client, record, 1) == first["tests"] + second["tests"]

    beyond = answer({"code": record.code, "page": 3})
    assert beyond["isError"] is True and "structuredContent" not in beyond
    assert beyond["content"][0]["text"] == (
        "find_specification has 2 pages of tests for this specification: ask for a page from 1 to 2"
    )
    # Without the class, or without a version in force, there is one page and it holds no test.
    assert answer({"code": "syn-spec-draft", "page": 2})["content"][0]["text"] == (
        lookups.SPECIFICATION_ONE_PAGE
    )
    sign(users["admin"], classes=[])
    assert "tests" not in answer({"code": record.code, "page": 1})["structuredContent"]
    assert answer({"code": record.code, "page": 2})["content"][0]["text"] == (
        lookups.SPECIFICATION_ONE_PAGE
    )
    # A page asked for a specification the person cannot find answers as not found.
    assert answer({"code": "syn-none", "page": 2})["content"][0]["text"] == (
        lookups.SPECIFICATION_NOT_FOUND
    )


@pytest.mark.parametrize("page", [0, -1, True, 1.0, "1", None])
def test_a_page_that_does_not_fit_is_a_tool_error_the_model_can_correct(
    client, users, enabled, page
):
    sign(users["admin"], lookups=["specifications"])
    token = connect(client, users["quality"])["access_token"]
    result = find(client, token, "specifications", {"code": SPEC, "page": page}).json()["result"]
    assert result["isError"] is True and "structuredContent" not in result
    assert result["content"][0]["text"] == lookups.SPECIFICATION_USAGE
    assert [(c.outcome, c.refusal) for c in recorded("specifications")] == [
        (AssistantCall.REFUSED, "invalid_request")
    ]


# The class of text that people wrote: the summary of a method's version in force

TEXT = lookups.WRITTEN_TEXT
# As a person may type it: a line break and markup.
SUMMARY = "Synthetic: dilute 1 in 10 & filter <0.45 \u00b5m>\nRead at 254 nm"
# Each method of the fixture below: the version in force now and its summary.
SUMMARIES = {
    "syn-sum-approved": (1, SUMMARY),
    "syn-sum-none": (1, None),  # none was written: the page leaves the fact out
    "syn-sum-draft": (None, None),
    "syn-sum-withdrawn": (None, None),
    "syn-sum-expired": (None, None),
    "syn-sum-later": (None, None),
    "syn-sum-revising": (1, SUMMARY),
    "syn-sum-superseded": (2, SECOND_SUMMARY),
}


@pytest.fixture
def summarized():
    author = person("syn-summary-author", "quality")
    approver = person("syn-summary-approver", "quality")

    def method(code, days=(-1, 365), summary=SUMMARY):
        start, end = window(*days)
        return catalog_services.create_method(
            actor=author,
            code=code,
            title=f"Synthetic {code}",
            technique="HPLC-UV",
            document_ref=f"SOP-SYN-{code} rev 1",
            suitability_kind="validation",
            suitability_ref=f"VAL-SYN-{code}",
            summary=summary,
            effective_from=start,
            effective_until=end,
            reason="Synthetic method",
        )[1]

    approve(method("syn-sum-approved"), approver)
    approve(method("syn-sum-none", summary=""), approver)
    method("syn-sum-draft")
    withdraw(method("syn-sum-withdrawn"), author)
    approve(method("syn-sum-expired", (-30, -1)), approver)
    approve(method("syn-sum-later", (30, 400)), approver)
    revising = method("syn-sum-revising")
    approve(revising, approver)
    second_version(author, revising.method)
    superseded = method("syn-sum-superseded")
    approve(superseded, approver)
    approve(second_version(author, superseded.method), approver)
    return {m.code: m for m in Method.objects.filter(code__in=SUMMARIES)}


def found_method(client, token, code):
    result = find(client, token, "methods", {"code": code}).json()["result"]
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    return result["structuredContent"]


def shown_summary(content, record, version):
    """The Summary fact of the panel of a version on the staff method page, as its HTML, or None
    when the panel has none."""
    panel = version_panel(content, record, version)
    if "<dt>Summary</dt>" not in panel:
        return None
    return panel.split("<dt>Summary</dt><dd>", 1)[1].split("</dd>", 1)[0]


def test_the_text_class_adds_the_version_in_force_with_its_summary_and_off_removes_it(
    client, users, enabled, summarized
):
    code = "syn-sum-approved"
    sign(users["admin"], lookups=["methods"])
    token = connect(client, users["quality"])["access_token"]

    def definition():
        return call(client, token, "tools/list").json()["result"]["tools"][1]

    base, off = found_method(client, token, code), definition()
    assert not {"version_in_force", "summary"} & set(base)
    # Declared whatever the settings and never required, so one schema fits every answer.
    assert off["outputSchema"]["properties"]["summary"]["type"] == ["string", "null"]
    assert "summary" not in off["outputSchema"]["required"]
    assert "The summary is not returned" in off["description"]
    assert "version in force is returned with either class" in off["description"]

    # The same connection: the next call reads the class. Exactly as it was typed.
    sign(users["admin"], classes=[TEXT])
    text = {"version_in_force": 1, "summary": SUMMARY}
    assert found_method(client, token, code) == base | text
    on = definition()
    assert on["outputSchema"] == off["outputSchema"]
    assert lookups.TEXT_IS_DATA in on["description"]
    assert "The summary is not returned" not in on["description"]
    # What the other class adds is not said to be withheld with it: the version is returned.
    assert "The title, technique, controlled procedure" in on["description"]

    # Each class adds its own fields, and the version in force comes with either.
    sign(users["admin"], classes=[CLASS])
    described = found_method(client, token, code)
    assert described["version_in_force"] == 1 and described["technique"] == "HPLC-UV"
    assert "summary" not in described and "dilute" not in json.dumps(described)
    assert "The summary is not returned" in definition()["description"]
    sign(users["admin"], classes=[CLASS, TEXT])
    assert found_method(client, token, code) == described | text

    # Every other class together adds neither.
    sign(users["admin"], classes=[c for c in lookups.CLASSES if c not in (CLASS, TEXT)])
    assert found_method(client, token, code) == base
    assert definition() == off


@pytest.mark.parametrize("role", sorted(ROLES))
def test_each_role_reads_the_summary_of_the_version_in_force_as_its_method_page_shows_it(
    client, users, summarized, role
):
    sign(
        users["admin"],
        enabled=True,
        roles=[role],
        clients=[CLIENT],
        lookups=["methods"],
        classes=[TEXT],
    )
    token = connect(client, users[role])["access_token"]
    client.force_login(users[role])
    for code, record in summarized.items():
        facts = found_method(client, token, code)
        # The version and its summary, and no other field of the version.
        assert set(facts) == {
            "code",
            "status",
            "draft_pending",
            "url",
            "version_in_force",
            "summary",
        }
        version, summary = facts["version_in_force"], facts["summary"]
        assert (version, summary) == SUMMARIES[code], code
        page = client.get(facts["url"])
        assert page.status_code == 200
        content = page.content.decode()
        assert shown_method_in_force(content) == version
        if version is not None:
            shown = html.escape(summary).replace("\n", "<br>") if summary else None
            assert shown_summary(content, record, version) == shown
    # An approved version that expired or starts later counts for the status only.
    for code in ("syn-sum-expired", "syn-sum-later"):
        assert found_method(client, token, code)["status"] == "Has approved version"


def test_the_summary_of_a_version_approved_for_later_comes_only_when_it_starts(
    client, users, enabled, summarized, monkeypatch
):
    sign(users["admin"], lookups=["methods"], classes=[TEXT])
    token = connect(client, users["quality"])["access_token"]
    record = summarized["syn-sum-approved"]

    def text():
        facts = found_method(client, token, record.code)
        return facts["version_in_force"], facts["summary"]

    later = second_version(person("syn-summary-author-2", "quality"), record, days=(30, 400))
    assert text() == (1, SUMMARY)  # a draft is never returned
    approve(later, person("syn-summary-approver-2", "quality"))
    assert text() == (1, SUMMARY)

    # The moment asked for is now: the same call from the start of the later version on.
    monkeypatch.setattr(
        "catalog.services.effective_revision",
        lambda model, parent, at: effective_revision(model, parent, later.effective_from),
    )
    assert text() == (2, SECOND_SUMMARY)


def test_quality_signed_the_summary_that_is_returned(summarized):
    """The description says so: the approved content holds the summary and the database refuses to
    change it afterwards."""
    revision = summarized["syn-sum-approved"].revisions.get(version=1)
    assert revision.approved_content["summary"] == SUMMARY
    signature = ElectronicSignature.objects.get(
        object_type="catalog.methodrevision", object_id=str(revision.pk)
    )
    assert signature.meaning == "approved"
    assert signature.content["summary"] == SUMMARY
    with pytest.raises(DatabaseError):
        MethodRevision.objects.filter(pk=revision.pk).update(summary="Changed")


def test_the_summary_is_neither_returned_nor_read_while_both_classes_are_off(
    client, users, enabled, summarized
):
    sign(users["admin"], lookups=["methods"])
    token = connect(client, users["quality"])["access_token"]

    def read():
        with CaptureQueriesContext(db) as queries:
            answer = find(client, token, "methods", {"code": "syn-sum-approved"})
        return answer.content.decode(), " ".join(q["sql"] for q in queries.captured_queries)

    answer, sql = read()
    assert "dilute" not in answer and '"summary"' not in sql
    sign(users["admin"], classes=[TEXT])
    answer, sql = read()
    assert "dilute" in answer and '"summary"' in sql


def test_a_person_who_may_not_open_the_method_gets_no_summary(
    client, users, enabled, summarized, monkeypatch
):
    sign(users["admin"], lookups=["methods"], classes=[TEXT])
    token = connect(client, users["quality"])["access_token"]
    unknown = find(client, token, "methods", {"code": "syn-none"}).json()["result"]

    def refused(request):
        raise PermissionDenied

    monkeypatch.setattr("catalog.web.read_access", refused)
    found = find(client, token, "methods", {"code": "syn-sum-approved"}).json()["result"]
    assert found == unknown


# Nothing the look-ups reach signs or changes a record, and the record of calls holds no content


@pytest.mark.parametrize("classes", [[CLASS], [lookups.WRITTEN_TEXT]])
def test_the_look_ups_only_read(client, users, enabled, records, classes):
    sign(users["admin"], lookups=list(GROUPS), classes=classes)
    token = connect(client, users["quality"])["access_token"]
    every = [*records["specifications"].values(), *records["methods"].values()]
    before = [snapshot(r) for r in every]
    versions = [
        list(model.objects.order_by("pk").values())
        for model in (SpecificationRevision, MethodRevision)
    ]
    signatures, events = ElectronicSignature.objects.count(), AuditEvent.objects.count()
    with CaptureQueriesContext(db) as queries:
        for group in GROUPS:
            for code in [*records[group], "syn-none"]:
                assert find(client, token, group, {"code": code}).status_code == 200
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
    for record in every:
        record.refresh_from_db()
    assert [snapshot(r) for r in every] == before
    assert [
        list(model.objects.order_by("pk").values())
        for model in (SpecificationRevision, MethodRevision)
    ] == versions
    assert (ElectronicSignature.objects.count(), AuditEvent.objects.count()) == (signatures, events)


def test_the_record_of_calls_never_holds_the_code_or_summary(client, users, enabled, records):
    sign(users["admin"], lookups=list(GROUPS), classes=[CLASS, lookups.WRITTEN_TEXT])
    token = connect(client, users["quality"])["access_token"]
    for group in GROUPS:
        find(client, token, group, {"code": GROUPS[group][5]})
        find(client, token, group, {"code": "syn-none"})
    answer = find(client, token, "methods", {"code": "syn-method-superseded"})
    assert SECOND_SUMMARY in answer.content.decode()
    for row in AssistantCall.objects.values():
        assert not any(
            fragment in str(value)
            for value in row.values()
            for fragment in ("syn-spec", "syn-m", "ummary of")
        ), row
    assert [recorded(group).count() for group in GROUPS] == [2, 3]
