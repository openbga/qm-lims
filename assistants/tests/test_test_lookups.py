"""Assistant access, second increment: the analytical test look-up group.

The acceptance checks of the roadmap card (website/roadmap.html#assistant-access) for the Tests
group, with synthetic accounts, lots, samples, stability pulls, cleaning samples and tests made
through the production services, and Django's test client in place of an assistant.
"""

import json
import re
from decimal import Decimal
from html import unescape

import pytest
from django.core.exceptions import PermissionDenied
from django.db import connection as db
from django.template.loader import render_to_string
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags

from accounts.services import ROLES, assign_roles
from analytical import fixtures
from analytical import services as analytical
from analytical.contracts import SCHEMA_V9, canonical_hash
from analytical.models import AnalyticalTest
from assistants import lookups
from assistants.models import AssistantCall
from assistants.services import current_access
from assistants.tests.test_connections import CLIENT, call, connect, sign
from assistants.tests.test_connections import client as client  # noqa: F401
from assistants.tests.test_connections import enabled as enabled  # noqa: F401
from assistants.tests.test_connections import users as users  # noqa: F401
from cleaning.tests import conftest as cleaning
from config.integrations import AcceptedSupplierResults
from core import sample_units
from core.audit import snapshot
from core.models import AuditEvent, ElectronicSignature
from laboratory.tests.conftest import people as people  # noqa: F401
from laboratory.tests.helpers import PIN, make_lot, make_sample
from quality.models import Lot
from stability.tests import helpers as stability
from tests import test_reassessment as reassessment
from tests.issuer_setup import approved_issuer as approved_issuer  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)
LOT_NUMBER = "SYN-LOT-0089"
STUDIED_LOT = "SYN-STB-LOT-1"  # stability.tests.helpers.lot_of
SUPPLIED_LOT = "SYN-LOT-0092"
# Each test of the fixture: its kind, state and lot number as the look-up returns them.
TESTS = {
    "open": ("Original", "Open", LOT_NUMBER),
    "awaiting review": ("Original", "Awaiting review", "SYN-LOT-0090"),
    "reviewed": ("Original", "Reviewed", "SYN-LOT-0091"),
    "supplier result": ("Original", lookups.TEST_SUPPLIER_RESULT, SUPPLIED_LOT),
    # Out of specification: the page says so, the look-up gives only the state.
    "out of specification": ("Original", "Awaiting review", "SYN-LOT-0093"),
    "repeat": ("Repeat under replaced requirements", "Open", LOT_NUMBER),
    "stability": ("Original", "Open", STUDIED_LOT),
    "cleaning": ("Original", "Open", None),
}


CLASS = lookups.RESULTS
CLASS_FIELDS = {"reportable_result", "result_note", "conformity", "statement_of_conformity"}
# What the results class adds for each test of the fixture: the reportable result and conformity.
RESULTS = {
    "awaiting review": ("1.00 ratio", None),
    "reviewed": ("1.00 ratio", "Conforms"),
    "out of specification": ("1.50 ratio", "Out of specification"),
}


# The lot numbers a supplier's result stands for, as if proposed after the lot's tests were
# assigned (assigning skips a requirement a supplier's result already stands for).
STANDING = set()


class SyntheticSupplierResults(AcceptedSupplierResults):
    """The deployment's source of supplier results, with a supplier's result standing for the
    identity requirement of each lot in STANDING: its test takes no work while that stands."""

    def standing(self, lot):
        if lot.number in STANDING:
            return {"identity": "SYN-SUP-COA-0001"}
        return super().standing(lot)

    def standing_by_lot(self, lot_ids):
        standing = super().standing_by_lot(lot_ids)
        for lot in Lot.objects.filter(pk__in=lot_ids, number__in=STANDING):
            standing[(lot.pk, "identity")] = "SYN-SUP-COA-0001"
        return standing


@pytest.fixture
def synthetic_testing(settings):
    """Synthetic requirements, bench and supplier results are explicit test overrides, never
    deployment defaults."""
    settings.ANALYTICAL_REQUIREMENT_PROVIDER = "analytical.fixtures.FixtureProvider"
    settings.ANALYTICAL_BENCH = "analytical.fixtures.SyntheticBench"
    settings.ANALYTICAL_SUPPLIER_RESULTS = f"{__name__}.SyntheticSupplierResults"
    STANDING.clear()
    fixtures.BENCH_LOG.clear()
    fixtures.UNQUALIFIED.clear()
    yield
    STANDING.clear()
    fixtures.BENCH_LOG.clear()
    fixtures.UNQUALIFIED.clear()


def lot_test(people, number, reference):
    sample = make_sample(people, make_lot(people, number), reference)
    (test,), holds = analytical.assign_tests(
        actor=people["analyst"], sample=sample, reason="Required tests"
    )
    assert holds == []
    return test


def fresh(test):
    return AnalyticalTest.objects.get(pk=test.pk)


@pytest.fixture
def tests(synthetic_testing, people, django_user_model):
    """Keyed as TESTS: tests of five lots (open, awaiting review, reviewed, with a supplier's
    result standing and out of specification), a repeat, a test of a stability pull and one of
    a cleaning sample."""
    found = {
        key: lot_test(people, TESTS[key][2], f"SYN-SMP-{index}")
        for index, key in enumerate(
            ("open", "awaiting review", "reviewed", "supplier result", "out of specification")
        )
    }
    STANDING.add(SUPPLIED_LOT)
    for key, value in (
        ("awaiting review", "1.00"),
        ("reviewed", "1.00"),
        ("out of specification", "1.50"),  # the identity limits are 0.90 to 1.10
    ):
        test = found[key]
        analytical.record_observation(
            actor=people["analyst"], test=test, value=Decimal(value), raw_reference="NB-MCP p1"
        )
        test = fresh(test)
        analytical.submit_test(
            actor=people["analyst"], test=test, expected_revision=test.revision, reason="Complete"
        )
    test = fresh(found["reviewed"])
    analytical.review_test(
        actor=people["reviewer"],
        pin=PIN,
        test=test,
        expected_revision=test.revision,
        reason="Raw data checked",
    )
    parent = found["open"]
    found["repeat"] = AnalyticalTest.objects.create(
        lot=parent.lot,
        sample=parent.sample,
        test_code=parent.test_code,
        requirement=parent.requirement,
        requirement_hash=parent.requirement_hash,
        kind=AnalyticalTest.Kind.REVISED,
        parent=parent,
        created_by=people["quality"],
    )
    study, _config = stability.specified_study(people)
    (found["stability"],) = stability.assign(people, stability.pulled(people, study))
    crew = cleaning.make_people(django_user_model)
    verification = cleaning.start(crew, cleaning.make_plan(crew, cleaning.make_method(crew)))
    cleaning.log_all(crew, verification)
    found["cleaning"] = AnalyticalTest.objects.filter(
        cleaning_sample__verification=verification
    ).first()
    return {key: fresh(test) for key, test in found.items()}


@pytest.fixture
def test_lookups(users, enabled):
    return sign(users["admin"], lookups=["tests"])


def find_test(client, token, arguments):
    return call(client, token, "tools/call", {"name": "find_test", "arguments": arguments})


def tool_names(client, token):
    return [t["name"] for t in call(client, token, "tools/list").json()["result"]["tools"]]


def staff_link(test):
    return "https://testserver" + reverse("analytical:test_detail", args=[test.pk])


# Settings


def test_an_administrator_signs_the_tests_group_on_its_own(client, users, enabled):
    sign(users["admin"], lookups=["tests"])
    assert current_access().lookups == ["tests"]
    event = AuditEvent.objects.get(
        action="signed.assistant_access_authorized",
        electronicsignature__revision=current_access().revision,
    )
    assert (event.before["lookups"], event.after["lookups"]) == ([], ["tests"])

    client.force_login(users["admin"])
    assert (
        'name="lookups" value="tests"'
        in client.get(reverse("assistants:access_change")).content.decode()
    )
    page = client.get(reverse("assistants:access")).content.decode()
    assert lookups.GROUPS["tests"] in page


def test_each_group_offers_only_its_own_look_up(client, users, enabled):
    sign(users["admin"], lookups=["tests"])
    token = connect(client, users["quality"])["access_token"]
    assert tool_names(client, token) == ["who_am_i", "find_test"]
    sign(users["admin"], lookups=["preparations"])
    assert tool_names(client, token) == ["who_am_i", "find_preparation"]


def test_the_identifier_length_fits_every_canonical_record_number():
    longest = lookups.TEST_PREFIX + "9" * 18
    assert len(longest) == lookups.TEST_IDENTIFIER_LENGTH
    assert AnalyticalTest(pk=int("9" * 18)).label == longest


# The test look-up


def test_a_quality_person_finds_a_test_by_its_exact_identifier(client, users, test_lookups, tests):
    token = connect(client, users["quality"])["access_token"]
    listed = call(client, token, "tools/list").json()["result"]["tools"][1]
    assert listed["name"] == "find_test"
    assert listed["annotations"]["readOnlyHint"] is True

    test = tests["reviewed"]
    result = find_test(client, token, {"identifier": test.label}).json()["result"]
    assert result["isError"] is False
    assert result["structuredContent"] == {
        "identifier": test.label,
        "test_code": "identity",
        "kind": "Original",
        "state": "Reviewed",
        "lot_number": "SYN-LOT-0091",
        "url": staff_link(test),
    }
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    # Record facts only: not the result, whether it conforms, the observation, the people or
    # the times.
    text = result["content"][0]["text"]
    for withheld in ("1.00", "conform", "NB-MCP", "analyst", "reviewer", "_at"):
        assert withheld not in text, withheld

    # The link opens the staff page, which asks for the usual sign-in.
    client.logout()
    assert client.get(staff_link(test)).status_code == 302


def test_an_unknown_or_inexact_identifier_answers_as_not_found(client, users, test_lookups, tests):
    token = connect(client, users["quality"])["access_token"]
    pk = tests["open"].pk
    asked = [
        f"T-{AnalyticalTest.objects.order_by('-pk').first().pk + 1}",
        f"t-{pk}",
        f"T-0{pk}",
        f"T-{pk} ",
        f" T-{pk}",
        f"T- {pk}",
        f"T-+{pk}",
        f"T{pk}",
        f"T-{pk}.0",
        str(pk),
        "T-",
        "T-0",
        "T-%",
        "T-١",  # a non-ASCII digit
        "T-" + "9" * 18,
        f"PREP-{pk}",
        LOT_NUMBER,
    ]
    for identifier in asked:
        response = find_test(client, token, {"identifier": identifier})
        assert response.status_code == 200
        result = response.json()["result"]
        assert result["isError"] is True, identifier
        assert result["content"] == [{"type": "text", "text": lookups.TEST_NOT_FOUND}]
        assert "structuredContent" not in result
    recorded = AssistantCall.objects.filter(operation="tools/call find_test")
    assert [(c.outcome, c.refusal) for c in recorded] == [(AssistantCall.ANSWERED, "")] * len(asked)


def test_a_test_the_person_may_not_open_answers_exactly_as_not_found(
    client, users, test_lookups, tests, monkeypatch
):
    token = connect(client, users["quality"])["access_token"]
    unknown = find_test(client, token, {"identifier": "T-999999"}).json()["result"]

    def refused(user):
        raise PermissionDenied

    # The rule the staff test page applies (analytical.views.test_detail). Every laboratory role
    # passes it today, so the refusal is simulated. find_test must call it through the module
    # (analytical.views.access) for this replacement to apply.
    monkeypatch.setattr("analytical.views.access", refused)
    hidden = find_test(client, token, {"identifier": tests["open"].label}).json()["result"]
    assert hidden == unknown
    # The record of calls cannot tell them apart either.
    recorded = AssistantCall.objects.filter(operation="tools/call find_test")
    assert [(c.outcome, c.refusal) for c in recorded] == [(AssistantCall.ANSWERED, "")] * 2


@pytest.mark.parametrize("role", sorted(ROLES))
def test_each_role_allowed_reads_only_what_its_test_page_shows(client, users, tests, role):
    sign(users["admin"], enabled=True, roles=[role], clients=[CLIENT], lookups=["tests"])
    person = users[role]
    token = connect(client, person)["access_token"]
    client.force_login(person)
    assert set(tests) == set(TESTS)
    for key, test in tests.items():
        kind, state, lot_number = TESTS[key]
        result = find_test(client, token, {"identifier": test.label}).json()["result"]
        facts = result["structuredContent"]
        assert facts == {
            "identifier": test.label,
            "test_code": test.test_code,
            "kind": kind,
            "state": state,
            "lot_number": lot_number,
            "url": staff_link(test),
        }, key
        page = client.get(facts["url"])
        assert page.status_code == 200, key
        # The page shows the same test, with the kind the look-up gave, a status that begins
        # with its state (the page may add whether the result conforms), its code and its lot;
        # it names the kind only when the test is not an original.
        shown = page.context["test"]
        assert shown.pk == test.pk and shown.get_kind_display() == kind, key
        status = " ".join(
            strip_tags(render_to_string("analytical/_test_status.html", {"test": shown})).split()
        )
        if key == "out of specification":
            assert status == "Out of specification · awaiting review", status
        else:
            assert status == state or status.startswith(f"{state} · "), (key, status)
        content = page.content.decode()
        assert status in " ".join(strip_tags(content).split()), key
        assert test.label in content and test.test_code in content, key
        if kind != "Original":
            assert kind in content, key
        if lot_number:
            assert lot_number in content, key


def test_a_reassessment_test_names_the_lot_reassessed(
    client, users, test_lookups, django_user_model, approved_issuer
):
    world = reassessment.released_world(django_user_model)
    item = reassessment.begin(world)
    test = next(iter(reassessment.assign(world, item).values()))
    token = connect(client, users["quality"])["access_token"]
    facts = find_test(client, token, {"identifier": test.label}).json()["result"]
    assert facts["structuredContent"] == {
        "identifier": test.label,
        "test_code": test.test_code,
        "kind": "Original",
        "state": "Open",
        "lot_number": world["lot"].number,
        "url": staff_link(test),
    }
    client.force_login(users["quality"])
    page = client.get(staff_link(test)).content.decode()
    assert item.label in page and world["lot"].number in page


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"identifier": 42},
        {"identifier": ""},
        {"identifier": "T-" + "1" * 19},
        {"number": "T-1"},
        {"identifier": "T-1", "lot_number": LOT_NUMBER},
    ],
)
def test_arguments_that_do_not_fit_are_a_tool_error_the_model_can_correct(
    client, users, test_lookups, arguments
):
    token = connect(client, users["quality"])["access_token"]
    body = find_test(client, token, arguments).json()
    assert "error" not in body
    result = body["result"]
    assert result["isError"] is True and "structuredContent" not in result
    assert "exact test identifier" in result["content"][0]["text"]
    recorded = AssistantCall.objects.filter(operation="tools/call find_test").get()
    assert (recorded.outcome, recorded.refusal) == (AssistantCall.REFUSED, "invalid_request")


@pytest.mark.parametrize("identifier", ["T-\u00001", "T-\ud800"])
def test_characters_no_identifier_can_hold_answer_as_not_found(
    client, users, test_lookups, identifier
):
    token = connect(client, users["quality"])["access_token"]
    body = find_test(client, token, {"identifier": identifier})
    assert body.status_code == 200
    assert body.json()["result"]["content"][0]["text"] == lookups.TEST_NOT_FOUND


def test_switching_the_group_off_or_removing_the_role_stops_the_next_look_up(
    client, users, test_lookups, tests
):
    token = connect(client, users["quality"])["access_token"]
    identifier = tests["open"].label
    found = find_test(client, token, {"identifier": identifier}).json()
    assert found["result"]["isError"] is False
    sign(users["admin"], lookups=[g for g in lookups.GROUPS if g != "tests"])
    assert "find_test" not in tool_names(client, token)
    refused = find_test(client, token, {"identifier": identifier}).json()
    assert "result" not in refused
    sign(users["admin"], lookups=["tests"])
    assert find_test(client, token, {"identifier": identifier}).status_code == 200
    assign_roles(actor=users["admin"], user=users["quality"], roles=[], reason="End pilot")
    response = find_test(client, token, {"identifier": identifier})
    assert response.status_code == 401
    assert identifier not in response.content.decode()


# The results class of fields


def class_facts(result, conformity, statement=None, note=None):
    return {
        "reportable_result": result,
        "result_note": note,
        "conformity": conformity,
        "statement_of_conformity": statement,
    }


def answer(client, token, test):
    result = find_test(client, token, {"identifier": test.label}).json()["result"]
    assert result["isError"] is False
    return result["structuredContent"]


def class_answer(client, token, test):
    facts = answer(client, token, test)
    return {name: facts[name] for name in facts if name in CLASS_FIELDS}


def text_of(html):
    return " ".join(unescape(strip_tags(html.replace("<", " <"))).split())


def page_shows(client, test, facts):
    """Check the class fields of an answer against the staff test page, rendered for the
    signed-in person: its Reportable and Statement of conformity facts and its status."""
    page = client.get(staff_link(test))
    assert page.status_code == 200
    shown = {
        text_of(label): text_of(value)
        for label, value in re.findall(
            r"<dt[^>]*>(.*?)</dt>\s*<dd[^>]*>(.*?)</dd>", page.content.decode(), re.S
        )
    }
    reportable = facts["reportable_result"] or "Calculated on submission"
    if facts["conformity"] == lookups.OUT_OF_SPECIFICATION:
        # The page leaves the note out for a failing result, where the look-up keeps it.
        reportable = f"Out of specification {reportable}"
    elif facts["result_note"]:
        reportable = f"{reportable} {facts['result_note']}"
    assert shown["Reportable"] == reportable
    statement = facts["statement_of_conformity"]
    if statement is None:
        assert "Statement of conformity" not in shown
    else:
        assert shown["Statement of conformity"].startswith(statement)
    status = text_of(
        render_to_string("analytical/_test_status.html", {"test": page.context["test"]})
    ).lower()
    for conformity in (lookups.OUT_OF_SPECIFICATION, lookups.CONDITIONAL_PASS, lookups.CONFORMS):
        assert (conformity.lower() in status) == (facts["conformity"] == conformity), status


def test_switching_the_results_class_on_adds_its_fields_and_off_removes_them(
    client, users, test_lookups, tests
):
    token = connect(client, users["quality"])["access_token"]
    test = tests["out of specification"]

    def listed():
        return call(client, token, "tools/list").json()["result"]["tools"][1]

    base = answer(client, token, test)
    off = listed()
    assert not CLASS_FIELDS & set(base)
    # One schema fits both answers: the class's fields are declared but never required.
    assert set(off["outputSchema"]["properties"]) == set(base) | CLASS_FIELDS
    assert set(off["outputSchema"]["required"]) == set(base)
    assert "which the laboratory has not switched on" in off["description"]

    # Another class adds nothing to this look-up.
    others = [name for name in lookups.CLASSES if name != CLASS]
    sign(users["admin"], classes=others)
    assert answer(client, token, test) == base
    assert listed() == off

    # The same connection: the next call reads the class.
    sign(users["admin"], classes=[CLASS])
    assert answer(client, token, test) == base | class_facts("1.50 ratio", "Out of specification")
    on = listed()
    assert on["outputSchema"] == off["outputSchema"]
    assert "switched the results class on" in on["description"]
    assert "not returned: they belong to the results class" not in on["description"]

    sign(users["admin"], classes=[])
    assert answer(client, token, test) == base
    assert listed() == off


@pytest.mark.parametrize("role", sorted(ROLES))
def test_with_the_class_on_each_role_reads_the_result_its_test_page_shows(
    client, users, tests, role
):
    sign(
        users["admin"],
        enabled=True,
        roles=[role],
        clients=[CLIENT],
        lookups=["tests"],
        classes=[CLASS],
    )
    person = users[role]
    token = connect(client, person)["access_token"]
    client.force_login(person)
    for key, test in tests.items():
        facts = answer(client, token, test)
        kind, state, lot_number = TESTS[key]
        assert facts == {
            "identifier": test.label,
            "test_code": test.test_code,
            "kind": kind,
            "state": state,
            "lot_number": lot_number,
            "url": staff_link(test),
        } | class_facts(*RESULTS.get(key, (None, None))), key
        page_shows(client, test, facts)


def test_a_result_returned_for_correction_is_no_longer_returned(
    client, users, people, test_lookups, tests
):
    sign(users["admin"], classes=[CLASS])
    token = connect(client, users["quality"])["access_token"]
    test = tests["awaiting review"]
    assert class_answer(client, token, test) == class_facts("1.00 ratio", None)
    analytical.return_test(
        actor=people["reviewer"],
        test=test,
        expected_revision=test.revision,
        reason="Synthetic transcription check",
    )
    facts = answer(client, token, test)
    assert facts["state"] == "Open"
    assert {name: facts[name] for name in CLASS_FIELDS} == class_facts(None, None)
    client.force_login(users["quality"])
    page_shows(client, test, facts)


@pytest.mark.parametrize(
    ("state", "shown"), [("invalidated", "Invalidated"), ("superseded", "Superseded")]
)
@pytest.mark.parametrize("key", ["reviewed", "out of specification"])
def test_a_result_that_no_longer_stands_comes_without_conformity(
    client, users, test_lookups, tests, key, state, shown
):
    sign(users["admin"], classes=[CLASS])
    token = connect(client, users["quality"])["access_token"]
    test = tests[key]
    # The transition itself is not under test: only how a kept result is described after it.
    AnalyticalTest.objects.filter(pk=test.pk).update(state=state)
    facts = answer(client, token, test)
    assert facts["state"] == shown
    assert {name: facts[name] for name in CLASS_FIELDS} == class_facts(RESULTS[key][0], None)
    client.force_login(users["quality"])
    page_shows(client, test, facts)


@pytest.mark.parametrize(
    ("values", "reportable", "statement", "submitted", "reviewed"),
    [
        (("100.0", "100.2"), "100.1", "Pass", None, "Conforms"),
        (("95.4", "95.6"), "95.5", "Conditional pass", "Conditional pass", "Conditional pass"),
        (
            ("94.4", "94.6"),
            "94.5",
            "Conditional fail",
            "Out of specification",
            "Out of specification",
        ),
        (("90.0", "90.2"), "90.1", "Fail", "Out of specification", "Out of specification"),
    ],
)
def test_a_non_binary_decision_rule_adds_its_statement(
    client,
    users,
    people,
    test_lookups,
    synthetic_testing,
    values,
    reportable,
    statement,
    submitted,
    reviewed,
):
    sign(users["admin"], classes=[CLASS])
    token = connect(client, users["quality"])["access_token"]
    sample = make_sample(people, make_lot(people, "SYN-LOT-0094"), "SYN-SMP-NB")
    payload = fixtures.requirement_payload("assay_non_binary")
    test = AnalyticalTest.objects.create(
        lot=sample.lot,
        sample=sample,
        test_code="assay_non_binary",
        requirement=payload,
        requirement_hash=canonical_hash(payload),
        created_by=people["analyst"],
    )
    for value in values:
        analytical.record_observation(
            actor=people["analyst"], test=test, value=Decimal(value), raw_reference="NB-MCP p2"
        )
    test = fresh(test)
    analytical.submit_test(
        actor=people["analyst"], test=test, expected_revision=test.revision, reason="Complete"
    )
    client.force_login(users["quality"])
    unit = payload["unit"]
    for state, conformity in (("submitted", submitted), ("reviewed", reviewed)):
        # Reviewing is not under test: only what is said of the result in each state.
        AnalyticalTest.objects.filter(pk=test.pk).update(state=state)
        facts = answer(client, token, test)
        assert {name: facts[name] for name in CLASS_FIELDS} == class_facts(
            f"{reportable} {unit}", conformity, statement
        )
        page_shows(client, test, facts)


def requirement_of(code):
    """The synthetic requirement of a code; "sample_units" is a count judged by a plan of five
    sample units (n=5, c=2, m=10, M=20)."""
    if code != "sample_units":
        return fixtures.requirement_payload(code)
    payload = fixtures.requirement_payload("tamc")
    return payload | {
        "schema": SCHEMA_V9,
        "result_schema": payload["schema"],
        "unit_plan": {
            "schema": sample_units.SCHEMA,
            "n": 5,
            "c": 2,
            "m": "10",
            "M": "20",
            "outcomes": 3,
        },
        "replicates": 1,
        "reporting_decimals": None,
        "upper_limit": "20",
    }


def recorded_as(value):
    if value.startswith("<"):
        return {"value": Decimal(value[1:]), "qualifier": "<"}
    if value[0].isdigit():
        return {"value": Decimal(value)}
    return {"outcome": value, "observed_text": "Synthetic observation"}


ACCEPTANCE_VALUE = lookups.ACCEPTANCE_VALUE_NOTE
OOS = lookups.OUT_OF_SPECIFICATION


@pytest.mark.parametrize(
    ("code", "values", "result", "conforms", "note"),
    [
        ("tamc", ("120", "130"), "125 CFU/g", True, None),
        ("tamc", ("<10", "<10"), "<10 CFU/g", True, None),
        ("tamc", ("<10", "20"), "<10; 20 CFU/g", True, None),
        ("pathogen", ("absent", "absent"), "Absent", True, None),
        ("pathogen", ("absent", "present"), "Present", False, None),
        ("sample_units", ("0", "10", "10", "11", "20"), "Acceptable", True, None),
        ("sample_units", ("0", "10", "10", "10", "21"), "Unsatisfactory", False, None),
        # The acceptance value, not the mean content of 100.0: the note says so.
        (
            "content_uniformity",
            ("98.0",) * 5 + ("102.0",) * 5,
            "5.1 % of label claim",
            True,
            ACCEPTANCE_VALUE,
        ),
        # Out of specification at the second stage, still an acceptance value.
        (
            "content_uniformity",
            ("74.0",) + ("100.0",) * 9 + ("80.0", "120.0") * 10,
            "34.5 % of label claim",
            False,
            ACCEPTANCE_VALUE,
        ),
        ("disintegration", ("conforms",) * 6, "Conforms", True, None),
        ("inspection_major", ("0",), "0 count", True, None),
    ],
)
def test_each_type_of_result_comes_as_the_test_page_shows_it(
    client,
    users,
    people,
    test_lookups,
    synthetic_testing,
    code,
    values,
    result,
    conforms,
    note,
):
    sign(users["admin"], classes=[CLASS])
    token = connect(client, users["quality"])["access_token"]
    sample = make_sample(people, make_lot(people, "SYN-LOT-0095"), "SYN-SMP-TYPE")
    payload = requirement_of(code)
    test = AnalyticalTest.objects.create(
        lot=sample.lot,
        sample=sample,
        test_code=payload["test_code"],
        requirement=payload,
        requirement_hash=canonical_hash(payload),
        created_by=people["analyst"],
    )
    for value in values:
        analytical.record_observation(
            actor=people["analyst"],
            test=test,
            raw_reference="NB-MCP p3",
            expected_revision=fresh(test).revision,
            **recorded_as(value),
        )
    client.force_login(users["quality"])
    assert class_answer(client, token, test) == class_facts(None, None)
    test = fresh(test)
    analytical.submit_test(
        actor=people["analyst"], test=test, expected_revision=test.revision, reason="Complete"
    )
    for state, conformity in (("submitted", None), ("reviewed", "Conforms")):
        AnalyticalTest.objects.filter(pk=test.pk).update(state=state)
        facts = answer(client, token, test)
        assert {name: facts[name] for name in CLASS_FIELDS} == class_facts(
            result, conformity if conforms else OOS, note=note
        )
        page_shows(client, test, facts)


def test_a_result_older_than_the_frozen_text_is_formatted_as_the_page_does(
    client, users, people, test_lookups, synthetic_testing
):
    sign(users["admin"], classes=[CLASS])
    token = connect(client, users["quality"])["access_token"]
    sample = make_sample(people, make_lot(people, "SYN-LOT-0096"), "SYN-SMP-OLD")
    payload = fixtures.requirement_payload("identity")
    test = AnalyticalTest.objects.create(
        lot=sample.lot,
        sample=sample,
        test_code="identity",
        requirement=payload,
        requirement_hash=canonical_hash(payload),
        state=AnalyticalTest.State.SUBMITTED,
        mean_value=Decimal("1"),
        reportable_value=Decimal("1"),
        reportable_text="",
        conforms=True,
        evaluated_at=timezone.now(),
        submitted_by=people["analyst"],
        created_by=people["analyst"],
    )
    assert class_answer(client, token, test) == class_facts("1.00 ratio", None)
    client.force_login(users["quality"])
    page_shows(client, test, class_answer(client, token, test))


def test_a_test_recorded_as_not_completed_has_no_result(client, users, people, test_lookups, tests):
    sign(users["admin"], classes=[CLASS])
    token = connect(client, users["quality"])["access_token"]
    test = tests["stability"]
    analytical.record_not_completed(
        actor=people["quality"],
        pin=PIN,
        test=test,
        expected_revision=test.revision,
        cause="sample",
        reason="Synthetic sample lost",
        repeat="same",
    )
    facts = answer(client, token, test)
    assert facts["state"] == "Not completed"
    assert {name: facts[name] for name in CLASS_FIELDS} == class_facts(None, None)
    client.force_login(users["quality"])
    page_shows(client, test, facts)


def test_with_the_class_on_the_evidence_and_criteria_stay_withheld(
    client, users, test_lookups, tests
):
    sign(users["admin"], classes=list(lookups.CLASSES))
    token = connect(client, users["quality"])["access_token"]
    for test in tests.values():
        body = find_test(client, token, {"identifier": test.label}).json()["result"]
        text = body["content"][0]["text"]
        assert json.loads(text) == body["structuredContent"]
        # Not the criteria (0.90 to 1.10), the raw data reference, the mean, people or times.
        for withheld in ("0.90", "1.10", "NB-MCP", "SYN-SPEC", "mean", "analyst", "_at"):
            assert withheld not in text, withheld


def test_with_the_class_on_a_hidden_test_still_answers_as_not_found(
    client, users, test_lookups, tests, monkeypatch
):
    sign(users["admin"], classes=[CLASS])
    token = connect(client, users["quality"])["access_token"]
    unknown = find_test(client, token, {"identifier": "T-999999"}).json()["result"]

    def refused(user):
        raise PermissionDenied

    monkeypatch.setattr("analytical.views.access", refused)
    hidden = find_test(client, token, {"identifier": tests["reviewed"].label}).json()["result"]
    assert hidden == unknown and "structuredContent" not in hidden


# Nothing the look-up reaches signs or changes a record, and the record of calls holds no content


@pytest.mark.parametrize("classes", [[], [CLASS]])
def test_the_test_look_up_only_reads(client, users, test_lookups, tests, classes):
    if classes:
        sign(users["admin"], classes=classes)
    token = connect(client, users["quality"])["access_token"]
    before = [snapshot(t) for t in tests.values()]
    lot = Lot.objects.get(number=LOT_NUMBER)
    revision = lot.revision
    signatures, events = ElectronicSignature.objects.count(), AuditEvent.objects.count()
    with CaptureQueriesContext(db) as queries:
        for test in tests.values():
            assert find_test(client, token, {"identifier": test.label}).status_code == 200
        assert find_test(client, token, {"identifier": "T-999999"}).status_code == 200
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
    assert [snapshot(fresh(t)) for t in tests.values()] == before
    lot.refresh_from_db()
    assert lot.revision == revision
    assert (ElectronicSignature.objects.count(), AuditEvent.objects.count()) == (signatures, events)


def test_the_record_of_calls_never_holds_the_identifier_asked_for(
    client, users, test_lookups, tests
):
    token = connect(client, users["quality"])["access_token"]
    find_test(client, token, {"identifier": tests["open"].label})
    find_test(client, token, {"identifier": "T-999999"})
    for row in AssistantCall.objects.values():
        assert not any(
            f"T-{tests['open'].pk}" in str(v) or "T-999999" in str(v) for v in row.values()
        ), row
    assert AssistantCall.objects.filter(operation="tools/call find_test").count() == 2
