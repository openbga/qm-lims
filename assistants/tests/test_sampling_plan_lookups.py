"""Assistant access, second increment: the sampling plan look-up group.

The acceptance checks of the roadmap card (website/roadmap.html#assistant-access) for the Sampling
plans group, with synthetic accounts, materials and plans and Django's test client in place of an
assistant. With the class of text that people wrote, the look-up also returns the version in force
with its instructions and rationale.
"""

import json
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied
from django.db import DatabaseError
from django.db import connection as db
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.html import escape

from accounts.services import ROLES, assign_roles
from assistants import lookups
from assistants.models import AssistantCall
from assistants.services import current_access
from assistants.tests.test_connections import CLIENT, call, connect, sign
from assistants.tests.test_connections import client as client  # noqa: F401
from assistants.tests.test_connections import enabled as enabled  # noqa: F401
from assistants.tests.test_connections import users as users  # noqa: F401
from catalog import services as catalog_services
from catalog.services import effective_revision
from catalog.tests.factories import approve, material, person, window
from core.audit import snapshot
from core.models import AuditEvent, ElectronicSignature
from sampling import services as sampling_services
from sampling.models import SamplingPlan, SamplingPlanRevision

pytestmark = pytest.mark.django_db(transaction=True)
CODE = "syn-plan-approved"
MATERIAL = "syn-mat-0077"
TEXT = ("version_in_force", "instructions", "rationale")  # with the class of written text
# Each plan of the fixture: its stage label, the Status column of the staff plan list and
# whether that column also shows Draft pending.
INSTRUCTIONS = "Synthetic instructions: clean scoop <A>,\n top, middle & bottom; ask J. Example."
RATIONALE = 'Synthetic rationale: "uniform" in three lots of Example Supply.'
SECOND = ("Synthetic instructions, version 2.", "Synthetic rationale, version 2.")
# The version in force of each plan with its instructions and rationale, as the class of text that
# people wrote returns them: never those of a draft, a withdrawn draft or a version that expired or
# was superseded.
IN_FORCE = {
    "syn-plan-approved": (1, INSTRUCTIONS, RATIONALE),
    "syn-plan-draft": (None, None, None),
    "syn-plan-revising": (1, INSTRUCTIONS, RATIONALE),
    "syn-plan-withdrawn": (None, None, None),
    "syn-plan-expired": (None, None, None),
    "syn-plan-superseded": (2, *SECOND),
}
PLANS = {
    "syn-plan-approved": ("Incoming material", "Has approved version", False),
    "syn-plan-draft": ("In-process", "No approved version", True),
    "syn-plan-revising": ("Finished product", "Has approved version", True),
    "syn-plan-withdrawn": ("Stability", "No approved version", False),
    # An approved version keeps counting once it has expired or been superseded, as on the list.
    "syn-plan-expired": ("Incoming material", "Has approved version", False),
    "syn-plan-superseded": ("In-process", "Has approved version", False),
}


@pytest.fixture
def plans():
    author = person("syn-plan-author", "quality")
    approver = person("syn-plan-approver", "quality")
    mat = material(author, code=MATERIAL)
    start, end = window()

    def plan(code, stage, of=mat, start=start, end=end):
        return sampling_services.create_plan(
            actor=author,
            code=code,
            title="Synthetic plan",
            material=of,
            stage=stage,
            reason="Synthetic plan",
            basis="sqrt_plus_one",
            minimum_quantity=Decimal("50"),
            quantity_unit="g",
            instructions=INSTRUCTIONS,
            rationale=RATIONALE,
            effective_from=start,
            effective_until=end,
        )

    approved, first = plan("syn-plan-approved", "incoming")
    approve(first, approver)
    draft, _ = plan("syn-plan-draft", "in_process")
    revising, first = plan("syn-plan-revising", "finished")
    approve(first, approver)
    sampling_services.new_plan_revision(
        actor=author,
        plan=revising,
        basis="all",
        minimum_quantity=Decimal("60"),
        quantity_unit="g",
        instructions=SECOND[0],
        rationale=SECOND[1],
        effective_from=start,
        effective_until=end,
        reason="Synthetic revision",
    )
    withdrawn, first = plan("syn-plan-withdrawn", "stability")
    first.refresh_from_db()
    catalog_services.withdraw_revision(
        actor=author, revision=first, expected_revision=first.revision, reason="Synthetic"
    )
    other = material(author, code="syn-mat-0078")
    expired, first = plan("syn-plan-expired", "incoming", other, *window(-30, -1))
    approve(first, approver)
    superseded, first = plan("syn-plan-superseded", "in_process", other)
    approve(first, approver)
    second = sampling_services.new_plan_revision(
        actor=author,
        plan=superseded,
        basis="all",
        minimum_quantity=Decimal("60"),
        quantity_unit="g",
        instructions=SECOND[0],
        rationale=SECOND[1],
        effective_from=start,
        effective_until=end,
        reason="Synthetic revision",
    )
    approve(second, approver)
    first.refresh_from_db()
    assert first.superseded_by == second
    assert not SamplingPlanRevision.objects.filter(plan=expired).get().is_effective(timezone.now())
    return {p.code: p for p in (approved, draft, revising, withdrawn, expired, superseded)}


@pytest.fixture
def plan_lookups(users, enabled):
    return sign(users["admin"], lookups=["sampling_plans"])


def find_plan(client, token, arguments):
    return call(client, token, "tools/call", {"name": "find_sampling_plan", "arguments": arguments})


def tool_names(client, token):
    return [t["name"] for t in call(client, token, "tools/list").json()["result"]["tools"]]


def staff_link(plan):
    return "https://testserver" + reverse("sampling:plan", args=[plan.pk])


# Settings


def test_an_administrator_signs_the_sampling_plans_group_on_its_own(client, users, enabled):
    sign(users["admin"], lookups=["sampling_plans"])
    assert current_access().lookups == ["sampling_plans"]
    event = AuditEvent.objects.get(
        action="signed.assistant_access_authorized",
        electronicsignature__revision=current_access().revision,
    )
    assert (event.before["lookups"], event.after["lookups"]) == ([], ["sampling_plans"])

    client.force_login(users["admin"])
    assert (
        'name="lookups" value="sampling_plans"'
        in client.get(reverse("assistants:access_change")).content.decode()
    )
    page = client.get(reverse("assistants:access")).content.decode()
    assert lookups.GROUPS["sampling_plans"] in page


def test_each_group_offers_only_its_own_look_up(client, users, enabled):
    sign(users["admin"], lookups=["sampling_plans"])
    token = connect(client, users["quality"])["access_token"]
    assert tool_names(client, token) == ["who_am_i", "find_sampling_plan"]
    sign(users["admin"], lookups=["aliquots"])
    assert tool_names(client, token) == ["who_am_i", "find_aliquot"]
    sign(users["admin"], lookups=list(lookups.GROUPS))
    assert tool_names(client, token) == [
        "who_am_i",
        "find_lot",
        "find_sample",
        "find_aliquot",
        "find_sampling_plan",
        "find_preparation",
        "find_test",
        "find_investigation",
        "find_specification",
        "find_method",
        "find_method_evidence",
        "find_certificate",
        "find_stability_study",
        "find_equipment",
        "find_reagent_lot",
        "find_supplier",
        "find_impact_assessment",
        "find_nonconformance",
        "find_monitoring_sample",
        "find_excursion_investigation",
        "find_monitoring_point",
        "find_trend_chart",
        "find_trend_evaluation",
        "find_training_record",
        "find_qualification",
    ]


def test_the_code_length_is_the_one_a_plan_can_hold():
    assert lookups.PLAN_CODE_LENGTH == SamplingPlan._meta.get_field("code").max_length


# The sampling plan look-up


def test_a_quality_person_finds_a_plan_by_its_exact_code(client, users, plan_lookups, plans):
    token = connect(client, users["quality"])["access_token"]
    listed = call(client, token, "tools/list").json()["result"]["tools"][1]
    assert listed["name"] == "find_sampling_plan"
    assert listed["annotations"]["readOnlyHint"] is True

    result = find_plan(client, token, {"code": CODE}).json()["result"]
    assert result["isError"] is False
    assert result["structuredContent"] == {
        "code": CODE,
        "material_code": MATERIAL,
        "stage": "Incoming material",
        "status": "Has approved version",
        "draft_pending": False,
        "url": staff_link(plans[CODE]),
    }
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    # Record facts only: not the title, instructions, rationale or any version's content.
    assert "Synthetic" not in result["content"][0]["text"]

    # The link opens the staff page, which asks for the usual sign-in.
    client.logout()
    assert client.get(staff_link(plans[CODE])).status_code == 302


@pytest.mark.parametrize(
    "code",
    [
        "syn-plan-none",
        "SYN-PLAN-APPROVED",
        "syn-plan-approve",
        f" {CODE}",
        f"{CODE} ",
        "syn-plan",
        "syn-plan-%",
        MATERIAL,
    ],
)
def test_an_unknown_or_inexact_code_answers_as_not_found(client, users, plan_lookups, plans, code):
    token = connect(client, users["quality"])["access_token"]
    response = find_plan(client, token, {"code": code})
    assert response.status_code == 200
    result = response.json()["result"]
    assert result["isError"] is True
    assert result["content"] == [{"type": "text", "text": lookups.PLAN_NOT_FOUND}]
    assert "structuredContent" not in result
    recorded = AssistantCall.objects.filter(operation="tools/call find_sampling_plan").get()
    assert (recorded.outcome, recorded.refusal) == (AssistantCall.ANSWERED, "")


def test_a_plan_the_person_may_not_open_answers_exactly_as_not_found(
    client, users, plan_lookups, plans, monkeypatch
):
    token = connect(client, users["quality"])["access_token"]
    unknown = find_plan(client, token, {"code": "syn-plan-none"}).json()["result"]

    def refused(request):
        raise PermissionDenied

    # The rule the staff plan pages apply (sampling.views.plan_list and plan_detail). Every
    # laboratory role passes it today, so the refusal is simulated. find_sampling_plan must call
    # it through the module (catalog.web.read_access) for this replacement to apply.
    monkeypatch.setattr("catalog.web.read_access", refused)
    hidden = find_plan(client, token, {"code": CODE}).json()["result"]
    assert hidden == unknown
    # The record of calls cannot tell them apart either.
    recorded = AssistantCall.objects.filter(operation="tools/call find_sampling_plan")
    assert [(c.outcome, c.refusal) for c in recorded] == [(AssistantCall.ANSWERED, "")] * 2


@pytest.mark.parametrize("role", sorted(ROLES))
def test_each_role_allowed_reads_only_what_its_plan_pages_show(client, users, plans, role):
    sign(users["admin"], enabled=True, roles=[role], clients=[CLIENT], lookups=["sampling_plans"])
    person_ = users[role]
    token = connect(client, person_)["access_token"]
    client.force_login(person_)
    assert set(plans) == set(PLANS)
    for code, plan in plans.items():
        stage, status, draft_pending = PLANS[code]
        result = find_plan(client, token, {"code": code}).json()["result"]
        facts = result["structuredContent"]
        assert facts == {
            "code": code,
            "material_code": plan.material.code,
            "stage": stage,
            "status": status,
            "draft_pending": draft_pending,
            "url": staff_link(plan),
        }
        page = client.get(facts["url"])
        assert page.status_code == 200
        assert page.context["plan"] == plan
        content = page.content.decode()
        assert facts["material_code"] in content and facts["stage"] in content
        # The status as the plan list's own row shows it.
        listing = client.get(reverse("sampling:plans"), {"q": code})
        assert [p.code for p in listing.context["page_obj"]] == [code]
        link = f'href="{reverse("sampling:plan", args=[plan.pk])}"'
        row = listing.content.decode().split(link, 1)[1].split("</tr>", 1)[0]
        assert status in row
        assert ("Draft pending" in row) is draft_pending


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"code": 42},
        {"code": ""},
        {"code": "a" * 61},
        {"reference": CODE},
        {"code": CODE, "material_code": MATERIAL},
    ],
)
def test_arguments_that_do_not_fit_are_a_tool_error_the_model_can_correct(
    client, users, plan_lookups, plans, arguments
):
    token = connect(client, users["quality"])["access_token"]
    body = find_plan(client, token, arguments).json()
    assert "error" not in body
    result = body["result"]
    assert result["isError"] is True and "structuredContent" not in result
    assert "exact plan code" in result["content"][0]["text"]
    recorded = AssistantCall.objects.filter(operation="tools/call find_sampling_plan").get()
    assert (recorded.outcome, recorded.refusal) == (AssistantCall.REFUSED, "invalid_request")


@pytest.mark.parametrize("code", ["syn\u0000plan", "syn-\ud800"])
def test_characters_no_code_can_hold_answer_as_not_found(client, users, plan_lookups, plans, code):
    token = connect(client, users["quality"])["access_token"]
    body = find_plan(client, token, {"code": code})
    assert body.status_code == 200
    assert body.json()["result"]["content"][0]["text"] == lookups.PLAN_NOT_FOUND


def test_switching_the_group_off_or_removing_the_role_stops_the_next_look_up(
    client, users, plan_lookups, plans
):
    token = connect(client, users["quality"])["access_token"]
    found = find_plan(client, token, {"code": CODE}).json()
    assert found["result"]["isError"] is False
    sign(users["admin"], lookups=["lots", "samples", "aliquots"])
    assert tool_names(client, token) == ["who_am_i", "find_lot", "find_sample", "find_aliquot"]
    refused = find_plan(client, token, {"code": CODE}).json()
    assert "result" not in refused
    sign(users["admin"], lookups=["sampling_plans"])
    assert find_plan(client, token, {"code": CODE}).status_code == 200
    assign_roles(actor=users["admin"], user=users["quality"], roles=[], reason="End pilot")
    response = find_plan(client, token, {"code": CODE})
    assert response.status_code == 401
    assert CODE not in response.content.decode()


# The class of text that people wrote


def text_of(facts):
    return facts["version_in_force"], facts["instructions"], facts["rationale"]


def test_the_text_class_adds_the_version_in_force_with_its_text_and_off_removes_it(
    client, users, plan_lookups, plans
):
    token = connect(client, users["quality"])["access_token"]

    def definition():
        return call(client, token, "tools/list").json()["result"]["tools"][1]

    base = find_plan(client, token, {"code": CODE}).json()["result"]["structuredContent"]
    off = definition()
    assert not set(TEXT) & set(base)
    # One schema fits both answers: the fields are declared but never required.
    assert set(off["outputSchema"]["properties"]) == set(base) | set(TEXT)
    assert set(off["outputSchema"]["required"]) == set(base)
    assert "which the laboratory has not switched on" in off["description"]

    # The same connection: the next call reads the class.
    sign(users["admin"], classes=[lookups.WRITTEN_TEXT])
    result = find_plan(client, token, {"code": CODE}).json()["result"]
    facts = result["structuredContent"]
    # Exactly as it was typed, line break and markup included.
    assert facts == base | dict(zip(TEXT, IN_FORCE[CODE], strict=True))
    assert json.loads(result["content"][0]["text"]) == facts
    on = definition()
    assert on["outputSchema"] == off["outputSchema"]
    assert lookups.TEXT_IS_DATA in on["description"]

    # Another class adds nothing to this look-up, and switching the class off removes the text.
    sign(users["admin"], classes=[c for c in lookups.CLASSES if c != lookups.WRITTEN_TEXT])
    assert find_plan(client, token, {"code": CODE}).json()["result"]["structuredContent"] == base
    assert definition() == off


@pytest.mark.parametrize("role", sorted(ROLES))
def test_each_role_reads_the_text_of_the_version_in_force_as_its_plan_page_shows_it(
    client, users, plans, role
):
    sign(
        users["admin"],
        enabled=True,
        roles=[role],
        clients=[CLIENT],
        lookups=["sampling_plans"],
        classes=[lookups.WRITTEN_TEXT],
    )
    token = connect(client, users[role])["access_token"]
    client.force_login(users[role])
    for code in plans:
        facts = find_plan(client, token, {"code": code}).json()["result"]["structuredContent"]
        assert text_of(facts) == IN_FORCE[code], code
        # An approved version that expired counts for the status and is not in force.
        assert facts["status"] == PLANS[code][1]
        version, instructions, rationale = text_of(facts)
        if version is None:
            continue
        content = client.get(facts["url"]).content.decode()
        panel = content.split(f"Version {version} · ", 1)[1].split("</section>", 1)[0]
        shown = escape(instructions).replace("\n", "<br>")
        assert shown in panel and escape(rationale) in panel
        # What stays on the page: the numbers of the version, its dates and people.
        assert not {"basis", "minimum_quantity", "effective_from", "author"} & set(facts)


def test_a_version_approved_for_later_takes_over_only_when_it_starts(
    client, users, plan_lookups, plans, monkeypatch
):
    sign(users["admin"], classes=[lookups.WRITTEN_TEXT])
    token = connect(client, users["quality"])["access_token"]
    plan = plans[CODE]
    start, end = window(30, 400)
    later = sampling_services.new_plan_revision(
        actor=person("syn-plan-author-2", "quality"),
        plan=plan,
        basis="all",
        minimum_quantity=Decimal("60"),
        quantity_unit="g",
        instructions=SECOND[0],
        rationale=SECOND[1],
        effective_from=start,
        effective_until=end,
        reason="Synthetic revision",
    )

    def found():
        return find_plan(client, token, {"code": CODE}).json()["result"]["structuredContent"]

    assert text_of(found()) == IN_FORCE[CODE]  # a draft is never returned
    approve(later, person("syn-plan-approver-2", "quality"))
    assert text_of(found()) == IN_FORCE[CODE]

    # The moment asked for is now: the same call from the start of the later version on.
    monkeypatch.setattr(
        "catalog.services.effective_revision",
        lambda model, parent, at: effective_revision(model, parent, start),
    )
    assert text_of(found()) == (2, *SECOND)


def test_quality_signed_the_text_that_is_returned(client, users, plan_lookups, plans):
    """The description says so: the approved content holds both texts and the database refuses to
    change them afterwards."""
    revision = SamplingPlanRevision.objects.get(plan=plans[CODE])
    assert revision.approved_content["instructions"] == INSTRUCTIONS
    assert revision.approved_content["rationale"] == RATIONALE
    signature = ElectronicSignature.objects.get(
        object_type="sampling.samplingplanrevision", object_id=str(revision.pk)
    )
    assert signature.meaning == "approved"
    assert signature.content["instructions"] == INSTRUCTIONS
    assert signature.content["rationale"] == RATIONALE
    with pytest.raises(DatabaseError):
        SamplingPlanRevision.objects.filter(pk=revision.pk).update(instructions="Changed")


def test_the_text_is_neither_returned_nor_read_without_the_class(
    client, users, plan_lookups, plans
):
    token = connect(client, users["quality"])["access_token"]

    def read():
        with CaptureQueriesContext(db) as queries:
            answer = find_plan(client, token, {"code": CODE}).content.decode()
        return answer, " ".join(q["sql"] for q in queries.captured_queries)

    answer, sql = read()
    assert "Synthetic" not in answer
    assert '"instructions"' not in sql and '"rationale"' not in sql
    sign(users["admin"], classes=[lookups.WRITTEN_TEXT])
    answer, sql = read()
    assert "clean scoop" in answer
    assert '"instructions"' in sql and '"rationale"' in sql


def test_a_person_who_may_not_open_the_plan_gets_none_of_its_text(
    client, users, plan_lookups, plans, monkeypatch
):
    sign(users["admin"], classes=[lookups.WRITTEN_TEXT])
    token = connect(client, users["quality"])["access_token"]
    unknown = find_plan(client, token, {"code": "syn-plan-none"}).json()["result"]

    def refused(request):
        raise PermissionDenied

    monkeypatch.setattr("catalog.web.read_access", refused)
    assert find_plan(client, token, {"code": CODE}).json()["result"] == unknown


# Nothing the look-up reaches signs or changes a record, and the record of calls holds no content


@pytest.mark.parametrize("classes", [[], [lookups.WRITTEN_TEXT]])
def test_the_plan_look_up_only_reads(client, users, plan_lookups, plans, classes):
    if classes:
        sign(users["admin"], classes=classes)
    token = connect(client, users["quality"])["access_token"]
    before = [snapshot(p) for p in plans.values()]
    revisions = list(SamplingPlanRevision.objects.order_by("pk").values())
    signatures, events = ElectronicSignature.objects.count(), AuditEvent.objects.count()
    with CaptureQueriesContext(db) as queries:
        for code in [*plans, "syn-plan-none"]:
            assert find_plan(client, token, {"code": code}).status_code == 200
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
    for plan in plans.values():
        plan.refresh_from_db()
    assert [snapshot(p) for p in plans.values()] == before
    assert list(SamplingPlanRevision.objects.order_by("pk").values()) == revisions
    assert (ElectronicSignature.objects.count(), AuditEvent.objects.count()) == (signatures, events)


def test_the_record_of_calls_never_holds_the_code_asked_for(client, users, plan_lookups, plans):
    token = connect(client, users["quality"])["access_token"]
    find_plan(client, token, {"code": CODE})
    find_plan(client, token, {"code": "syn-plan-none"})
    sign(users["admin"], classes=[lookups.WRITTEN_TEXT])
    assert "clean scoop" in find_plan(client, token, {"code": CODE}).content.decode()
    for row in AssistantCall.objects.values():
        held = [str(value) for value in row.values()]
        assert not any("syn-plan" in value or "scoop" in value for value in held), row
    assert AssistantCall.objects.filter(operation="tools/call find_sampling_plan").count() == 3
