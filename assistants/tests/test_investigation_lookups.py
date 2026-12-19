"""Assistant access, second increment: the out-of-specification investigation look-up group.

The acceptance checks of the roadmap card (website/roadmap.html#assistant-access) for the
Investigations group, with synthetic accounts, lots, samples, stability pulls, tests and
investigations made through the production services, and Django's test client in place of an
assistant.
"""

import json
from decimal import Decimal
from itertools import product

import pytest
from django.core.exceptions import PermissionDenied
from django.db import connection as db
from django.template.loader import render_to_string
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils.html import strip_tags

from accounts.services import ROLES, assign_roles
from analytical import fixtures
from analytical import services as analytical
from analytical.models import AnalyticalTest, Investigation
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
from laboratory.tests.helpers import PIN, make_lot, make_sample
from monitoring.models import Investigation as ExcursionInvestigation
from nonconformances.services import Reference
from quality.models import Lot, Reassessment
from stability.tests import helpers as stability

pytestmark = pytest.mark.django_db(transaction=True)
STUDIED_LOT = "SYN-STB-LOT-1"  # stability.tests.helpers.lot_of
# Each investigation of the fixture: its status, test code and lot number as the look-up
# returns them.
INVESTIGATIONS = {
    "phase I": ("Phase I open · lot held", "identity", "SYN-LOT-0094"),
    "phase II": ("Phase II open · lot held", "identity", "SYN-LOT-0095"),
    "confirmed": ("Closed · OOS confirmed", "identity", "SYN-LOT-0096"),
    "stability": ("Phase I open · pull held", "assay", STUDIED_LOT),
}


@pytest.fixture
def synthetic_testing(settings):
    """Synthetic requirements and bench are explicit test overrides, never deployment
    defaults."""
    settings.ANALYTICAL_REQUIREMENT_PROVIDER = "analytical.fixtures.FixtureProvider"
    settings.ANALYTICAL_BENCH = "analytical.fixtures.SyntheticBench"
    fixtures.BENCH_LOG.clear()
    fixtures.UNQUALIFIED.clear()
    yield
    fixtures.BENCH_LOG.clear()
    fixtures.UNQUALIFIED.clear()


def fresh(obj):
    return type(obj).objects.get(pk=obj.pk)


def out_of_specification(people, number, reference):
    """A lot's identity test with a result outside its limits (0.90 to 1.10), submitted: the
    submission opens the investigation."""
    sample = make_sample(people, make_lot(people, number), reference)
    (test,), holds = analytical.assign_tests(
        actor=people["analyst"], sample=sample, reason="Required tests"
    )
    assert holds == []
    analytical.record_observation(
        actor=people["analyst"], test=test, value=Decimal("1.50"), raw_reference="NB-INV p1"
    )
    test = fresh(test)
    _, investigation = analytical.submit_test(
        actor=people["analyst"], test=test, expected_revision=test.revision, reason="Complete"
    )
    assert investigation is not None
    return investigation


@pytest.fixture
def investigations(synthetic_testing, people):
    """Keyed as INVESTIGATIONS: a Phase I, a Phase II and a concluded investigation of three
    lots, and a Phase I investigation of a stability pull."""
    found = {
        key: out_of_specification(people, INVESTIGATIONS[key][2], f"SYN-SMP-INV-{index}")
        for index, key in enumerate(("phase I", "phase II", "confirmed"))
    }
    inv = fresh(found["phase II"])
    analytical.escalate(
        actor=people["reviewer"],
        investigation=inv,
        expected_revision=inv.revision,
        reason="Full-scale investigation",
    )
    inv = fresh(found["confirmed"])
    test = fresh(inv.test)
    analytical.review_test(
        actor=people["reviewer"],
        pin=PIN,
        test=test,
        expected_revision=test.revision,
        reason="Raw data checked",
    )
    analytical.add_entry(
        actor=people["analyst"],
        investigation=inv,
        kind="assessment",
        text="No laboratory error found",
    )
    inv = fresh(inv)
    analytical.conclude(
        actor=people["quality2"],
        pin=PIN,
        investigation=inv,
        expected_revision=inv.revision,
        outcome="confirmed",
        assignable_cause="",
        reason="Independent quality conclusion",
        nonconformance=Reference("Synthetic QMS", "NC-SYN-0001"),
    )
    study, _config = stability.specified_study(people)
    (test,) = stability.assign(people, stability.pulled(people, study))
    stability.observe(people, test, "90.0")  # the assay limits are 95.0 to 105.0
    _, found["stability"] = stability.submit(people, test)
    return {key: fresh(inv) for key, inv in found.items()}


@pytest.fixture
def investigation_lookups(users, enabled):
    return sign(users["admin"], lookups=["investigations"])


def find_investigation(client, token, arguments):
    return call(client, token, "tools/call", {"name": "find_investigation", "arguments": arguments})


def tool_names(client, token):
    return [t["name"] for t in call(client, token, "tools/list").json()["result"]["tools"]]


def staff_link(inv):
    return "https://testserver" + reverse("analytical:investigation_detail", args=[inv.pk])


def shown_status(inv):
    """The status the staff list and record show for ``inv``, in words."""
    rendered = render_to_string(
        "analytical/_investigation_status.html", {"inv": inv, "plain": True}
    )
    return " ".join(strip_tags(rendered).split())


# Settings


def test_an_administrator_signs_the_investigations_group_on_its_own(client, users, enabled):
    sign(users["admin"], lookups=["investigations"])
    assert current_access().lookups == ["investigations"]
    event = AuditEvent.objects.get(
        action="signed.assistant_access_authorized",
        electronicsignature__revision=current_access().revision,
    )
    assert (event.before["lookups"], event.after["lookups"]) == ([], ["investigations"])

    client.force_login(users["admin"])
    assert (
        'name="lookups" value="investigations"'
        in client.get(reverse("assistants:access_change")).content.decode()
    )
    page = client.get(reverse("assistants:access")).content.decode()
    assert lookups.GROUPS["investigations"] in page


def test_each_group_offers_only_its_own_look_up(client, users, enabled):
    sign(users["admin"], lookups=["investigations"])
    token = connect(client, users["quality"])["access_token"]
    assert tool_names(client, token) == ["who_am_i", "find_investigation"]
    sign(users["admin"], lookups=["tests"])
    assert tool_names(client, token) == ["who_am_i", "find_test"]


def test_the_identifier_length_fits_every_canonical_record_number():
    longest = lookups.INVESTIGATION_PREFIX + "9" * 18
    assert len(longest) == lookups.INVESTIGATION_IDENTIFIER_LENGTH
    assert Investigation(pk=int("9" * 18)).label == longest


@pytest.mark.parametrize(
    ("phase", "outcome", "subject", "event"),
    [
        *product(("laboratory", "full"), [""], ("lot", "pull", "cleaning_sample"), [""]),
        *product(("laboratory", "full"), [""], ["reassessment"], ("", "complaint")),
        ("closed", "confirmed", "lot", ""),
        ("closed", "invalidated", "lot", ""),
        ("closed", "confirmed", "pull", ""),
        ("closed", "invalidated", "cleaning_sample", ""),
    ],
)
def test_the_status_is_the_one_the_staff_pages_show(phase, outcome, subject, event):
    """Every branch of analytical/_investigation_status.html, on unsaved records."""
    test = AnalyticalTest(pk=2)
    if subject == "lot":
        test.lot_id = 3
    elif subject == "reassessment":
        test.reassessment = Reassessment(pk=4, event=event)
    else:
        setattr(test, f"{subject}_id", 5)
    inv = Investigation(pk=1, phase=phase, outcome=outcome, lot_id=test.lot_id, test=test)
    assert lookups.investigation_status(inv) == shown_status(inv)


# The investigation look-up


def test_a_quality_person_finds_an_investigation_by_its_exact_identifier(
    client, users, investigation_lookups, investigations
):
    token = connect(client, users["quality"])["access_token"]
    listed = call(client, token, "tools/list").json()["result"]["tools"][1]
    assert listed["name"] == "find_investigation"
    assert listed["annotations"]["readOnlyHint"] is True

    inv = investigations["confirmed"]
    result = find_investigation(client, token, {"identifier": inv.label}).json()["result"]
    assert result["isError"] is False
    assert result["structuredContent"] == {
        "identifier": inv.label,
        "status": "Closed · OOS confirmed",
        "test_identifier": inv.test.label,
        "test_code": "identity",
        "lot_number": "SYN-LOT-0096",
        "url": staff_link(inv),
    }
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    # Record facts only: not the result, the trigger, the entries, the conclusion, the
    # nonconformance, the people or the times.
    text = result["content"][0]["text"]
    for withheld in (
        "1.50",
        "1.5",
        inv.trigger,
        "laboratory error",
        "NC-SYN",
        "Independent",
        "analyst",
        "quality",
        "_at",
    ):
        assert withheld not in text, withheld

    # The link opens the staff page, which asks for the usual sign-in.
    client.logout()
    assert client.get(staff_link(inv)).status_code == 302


def test_an_unknown_or_inexact_identifier_answers_as_not_found(
    client, users, investigation_lookups, investigations
):
    token = connect(client, users["quality"])["access_token"]
    inv = investigations["phase I"]
    pk = inv.pk
    asked = [
        f"INV-{Investigation.objects.order_by('-pk').first().pk + 1}",
        f"inv-{pk}",
        f"INV-0{pk}",
        f"INV-{pk} ",
        f" INV-{pk}",
        f"INV- {pk}",
        f"INV-+{pk}",
        f"INV{pk}",
        f"INV-{pk}.0",
        str(pk),
        "INV-",
        "INV-0",
        "INV-%",
        "INV-١",  # a non-ASCII digit
        "INV-" + "9" * 18,
        inv.test.label,  # the test that opened it
        f"EI-{pk}",  # an environmental excursion investigation's prefix
        INVESTIGATIONS["phase I"][2],
    ]
    assert not ExcursionInvestigation.objects.exists()
    for identifier in asked:
        response = find_investigation(client, token, {"identifier": identifier})
        assert response.status_code == 200
        result = response.json()["result"]
        assert result["isError"] is True, identifier
        assert result["content"] == [{"type": "text", "text": lookups.INVESTIGATION_NOT_FOUND}]
        assert "structuredContent" not in result
    recorded = AssistantCall.objects.filter(operation="tools/call find_investigation")
    assert [(c.outcome, c.refusal) for c in recorded] == [(AssistantCall.ANSWERED, "")] * len(asked)


def test_an_investigation_the_person_may_not_open_answers_exactly_as_not_found(
    client, users, investigation_lookups, investigations, monkeypatch
):
    token = connect(client, users["quality"])["access_token"]
    unknown = find_investigation(client, token, {"identifier": "INV-999999"}).json()["result"]

    def refused(user):
        raise PermissionDenied

    # The rule the staff investigation pages apply (analytical.views.investigation_detail).
    # Every laboratory role passes it today, so the refusal is simulated. find_investigation
    # must call it through the module (analytical.views.access) for this replacement to apply.
    monkeypatch.setattr("analytical.views.access", refused)
    label = investigations["phase I"].label
    hidden = find_investigation(client, token, {"identifier": label}).json()["result"]
    assert hidden == unknown
    # The record of calls cannot tell them apart either.
    recorded = AssistantCall.objects.filter(operation="tools/call find_investigation")
    assert [(c.outcome, c.refusal) for c in recorded] == [(AssistantCall.ANSWERED, "")] * 2


@pytest.mark.parametrize("role", sorted(ROLES))
def test_each_role_allowed_reads_only_what_its_investigation_page_shows(
    client, users, investigations, role
):
    sign(users["admin"], enabled=True, roles=[role], clients=[CLIENT], lookups=["investigations"])
    person = users[role]
    token = connect(client, person)["access_token"]
    client.force_login(person)
    assert set(investigations) == set(INVESTIGATIONS)
    listed = " ".join(
        strip_tags(
            client.get(reverse("analytical:investigation_list"), {"state": "all"}).content.decode()
        ).split()
    )
    for key, inv in investigations.items():
        status, test_code, lot_number = INVESTIGATIONS[key]
        result = find_investigation(client, token, {"identifier": inv.label}).json()["result"]
        facts = result["structuredContent"]
        assert facts == {
            "identifier": inv.label,
            "status": status,
            "test_identifier": inv.test.label,
            "test_code": test_code,
            "lot_number": lot_number,
            "url": staff_link(inv),
        }, key
        # The list shows the same status beside the identifier, and the record the same
        # investigation, test, code and lot.
        assert f"{inv.label} {status}" in listed, key
        page = client.get(facts["url"])
        assert page.status_code == 200, key
        assert page.context["inv"].pk == inv.pk, key
        assert shown_status(page.context["inv"]) == status, key
        content = page.content.decode()
        for shown in (inv.label, inv.test.label, test_code, lot_number):
            assert shown in content, (key, shown)


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"identifier": 42},
        {"identifier": ""},
        {"identifier": "INV-" + "1" * 19},
        {"number": "INV-1"},
        {"identifier": "INV-1", "lot_number": "SYN-LOT-0094"},
    ],
)
def test_arguments_that_do_not_fit_are_a_tool_error_the_model_can_correct(
    client, users, investigation_lookups, arguments
):
    token = connect(client, users["quality"])["access_token"]
    body = find_investigation(client, token, arguments).json()
    assert "error" not in body
    result = body["result"]
    assert result["isError"] is True and "structuredContent" not in result
    assert "exact investigation identifier" in result["content"][0]["text"]
    recorded = AssistantCall.objects.filter(operation="tools/call find_investigation").get()
    assert (recorded.outcome, recorded.refusal) == (AssistantCall.REFUSED, "invalid_request")


@pytest.mark.parametrize("identifier", ["INV-\u00001", "INV-\ud800"])
def test_characters_no_identifier_can_hold_answer_as_not_found(
    client, users, investigation_lookups, identifier
):
    token = connect(client, users["quality"])["access_token"]
    body = find_investigation(client, token, {"identifier": identifier})
    assert body.status_code == 200
    assert body.json()["result"]["content"][0]["text"] == lookups.INVESTIGATION_NOT_FOUND


def test_switching_the_group_off_or_removing_the_role_stops_the_next_look_up(
    client, users, investigation_lookups, investigations
):
    token = connect(client, users["quality"])["access_token"]
    identifier = investigations["phase I"].label
    found = find_investigation(client, token, {"identifier": identifier}).json()
    assert found["result"]["isError"] is False
    sign(users["admin"], lookups=[g for g in lookups.GROUPS if g != "investigations"])
    assert "find_investigation" not in tool_names(client, token)
    refused = find_investigation(client, token, {"identifier": identifier}).json()
    assert "result" not in refused
    sign(users["admin"], lookups=["investigations"])
    assert find_investigation(client, token, {"identifier": identifier}).status_code == 200
    assign_roles(actor=users["admin"], user=users["quality"], roles=[], reason="End pilot")
    response = find_investigation(client, token, {"identifier": identifier})
    assert response.status_code == 401
    assert identifier not in response.content.decode()


# Nothing the look-up reaches signs or changes a record, and the record of calls holds no content


def test_the_investigation_look_up_only_reads(client, users, investigation_lookups, investigations):
    token = connect(client, users["quality"])["access_token"]
    before = [(snapshot(i), snapshot(i.test)) for i in investigations.values()]
    lot = Lot.objects.get(number=INVESTIGATIONS["phase I"][2])
    revision = lot.revision
    signatures, events = ElectronicSignature.objects.count(), AuditEvent.objects.count()
    with CaptureQueriesContext(db) as queries:
        for inv in investigations.values():
            response = find_investigation(client, token, {"identifier": inv.label})
            assert response.json()["result"]["isError"] is False
        assert find_investigation(client, token, {"identifier": "INV-999999"}).status_code == 200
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
    assert [(snapshot(fresh(i)), snapshot(fresh(i.test))) for i in investigations.values()] == (
        before
    )
    lot.refresh_from_db()
    assert lot.revision == revision
    assert (ElectronicSignature.objects.count(), AuditEvent.objects.count()) == (signatures, events)


def test_the_record_of_calls_never_holds_the_identifier_asked_for(
    client, users, investigation_lookups, investigations
):
    token = connect(client, users["quality"])["access_token"]
    asked = investigations["phase I"].label
    find_investigation(client, token, {"identifier": asked})
    find_investigation(client, token, {"identifier": "INV-999999"})
    for row in AssistantCall.objects.values():
        assert not any(asked in str(v) or "INV-999999" in str(v) for v in row.values()), row
    assert AssistantCall.objects.filter(operation="tools/call find_investigation").count() == 2
