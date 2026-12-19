"""Assistant access, second increment: the nonconformance look-up group.

The acceptance checks of the roadmap card (website/roadmap.html#assistant-access) for the
Nonconformances group, with synthetic accounts, lots, samples, tests, out-of-specification
investigations, impact assessments and nonconformance references made through the production
services (Lab Ops delivery answered by a synthetic receipt in place of the network), and Django's
test client in place of an assistant.

A nonconformance has no staff page of its own: an investigation or an assessment page shows the
one recorded for it. So the look-up goes the other way from the others: an exact number returns
every record whose page shows it, in pages.
"""

import json
import re
from datetime import timedelta
from decimal import Decimal

import pytest
from django.db import connection as db
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from accounts.services import ROLES, assign_roles
from analytical import fixtures
from analytical import services as analytical
from analytical.models import Investigation
from assistants import lookups
from assistants.models import AssistantCall
from assistants.services import current_access
from assistants.tests.test_connections import CLIENT, call, connect, sign
from assistants.tests.test_connections import client as client  # noqa: F401
from assistants.tests.test_connections import enabled as enabled  # noqa: F401
from assistants.tests.test_connections import users as users  # noqa: F401
from core.audit import snapshot
from core.models import AuditEvent, ElectronicSignature
from impact import services as impact
from impact.models import Assessment
from laboratory.tests.conftest import people as people  # noqa: F401
from laboratory.tests.helpers import PIN, make_lot, make_sample
from nonconformances import handoff, lab_ops
from nonconformances.models import LabOpsRequest, Nonconformance
from nonconformances.services import Reference

pytestmark = pytest.mark.django_db(transaction=True)

NUMBER = "NC-SYN-0300"  # shared by four records in two systems
SYSTEM = "Synthetic QMS"
OTHER_SYSTEM = "Other synthetic QMS"
LINK = "https://qms.example.test/nc/300"
CORRECTED_FROM = "NC-SYN-0298"  # recorded first, then corrected
CORRECTED_TO = "NC-SYN-0299"
LAB_OPS = "https://lab.example.invalid"
LAB_OPS_NUMBER = "NC-000777"
LAB_OPS_LINK = LAB_OPS + "/quality/nonconformances/777/"
TITLE = "Synthetic mislabelled diluent"
DESCRIPTION = "Synthetic: the diluent bottle carried the label of another lot."
CORRECTION = "Synthetic correction kept off the look-up"
CONCLUSION = "Synthetic conclusion kept off the look-up"
DAY = re.compile(r"\d{4}-\d{2}-\d{2}|\d{1,2} [A-Z][a-z]{2} \d{4}")


def fresh(obj):
    return type(obj).objects.get(pk=obj.pk)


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


@pytest.fixture
def lab_ops_receipt(settings, monkeypatch):
    """A configured Lab Ops connection whose delivery returns a synthetic receipt."""
    settings.LAB_OPS_BASE_URL = LAB_OPS
    settings.LAB_OPS_QM_BASE_URL = "https://qm.example.invalid"
    settings.LAB_OPS_TOKEN = "synthetic-token"
    monkeypatch.setattr(lab_ops, "enabled", lambda fresh=False: True)
    monkeypatch.setattr(lab_ops, "deliver", lambda item: (LAB_OPS_NUMBER, LAB_OPS_LINK, "", False))


def out_of_specification(people, number, reference):
    """A lot's identity test with a result outside its limits, submitted: the submission opens
    the investigation."""
    sample = make_sample(people, make_lot(people, number), reference)
    (test,), _holds = analytical.assign_tests(
        actor=people["analyst"], sample=sample, reason="Required tests"
    )
    analytical.record_observation(
        actor=people["analyst"], test=test, value=Decimal("1.50"), raw_reference="NB-NC p1"
    )
    test = fresh(test)
    _, investigation = analytical.submit_test(
        actor=people["analyst"], test=test, expected_revision=test.revision, reason="Complete"
    )
    return investigation


def record(people, inv, reference, reason=""):
    inv = fresh(inv)
    analytical.record_nonconformance(
        actor=people["reviewer"],
        investigation=inv,
        expected_revision=inv.revision,
        entered=reference,
        reason=reason,
    )


def begin(people, **named):
    today = timezone.localdate()
    return impact.start(
        actor=people["quality"],
        cause="other",
        title=TITLE,
        description=DESCRIPTION,
        found_on=today,
        period_from=today - timedelta(days=7),
        period_until=today,
        **named,
    )


@pytest.fixture
def records(synthetic_testing, lab_ops_receipt, people):
    """Investigations and assessments, each showing the nonconformance its key names:

    - "open": an open investigation with NUMBER in SYSTEM, recorded from its record;
    - "closed": a concluded investigation whose signed conclusion kept NUMBER in SYSTEM;
    - "corrected": an open investigation recorded as CORRECTED_FROM, corrected to CORRECTED_TO;
    - "other": an investigation with a longer number that starts with NUMBER;
    - "assessment": an open assessment started with NUMBER in OTHER_SYSTEM and a link;
    - "lab ops": an assessment whose Lab Ops request was delivered as LAB_OPS_NUMBER;
    - "concluded": an assessment concluded with NUMBER in SYSTEM entered at its conclusion.
    """
    found = {
        key: out_of_specification(people, f"SYN-LOT-03{index:02}", f"SYN-SMP-NC-{index}")
        for index, key in enumerate(("open", "closed", "corrected", "other"))
    }
    record(people, found["open"], Reference(SYSTEM, NUMBER, LINK))
    record(people, found["corrected"], Reference(SYSTEM, CORRECTED_FROM))
    record(people, found["corrected"], Reference(SYSTEM, CORRECTED_TO), reason=CORRECTION)
    record(people, found["other"], Reference(SYSTEM, NUMBER + "-B"))
    inv = fresh(found["closed"])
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
        reason=CONCLUSION,
        nonconformance=Reference(SYSTEM, NUMBER),
    )
    found["assessment"] = begin(people, nonconformance=Reference(OTHER_SYSTEM, NUMBER, LINK))
    found["lab ops"] = begin(people, lab_ops_severity="minor")
    assert handoff.deliver_waiting() == 1
    concluded = fresh(begin(people))
    impact.conclude(
        actor=people["quality2"],
        pin=PIN,
        assessment=concluded,
        expected_revision=concluded.revision,
        reason=CONCLUSION,
        nonconformance=Reference(SYSTEM, NUMBER),
    )
    found["concluded"] = concluded
    return {key: fresh(found_record) for key, found_record in found.items()}


def find(client, token, arguments):
    return call(
        client, token, "tools/call", {"name": "find_nonconformance", "arguments": arguments}
    )


def tool_names(client, token):
    return [t["name"] for t in call(client, token, "tools/list").json()["result"]["tools"]]


def staff_link(subject):
    if isinstance(subject, Investigation):
        return "https://testserver" + reverse("analytical:investigation_detail", args=[subject.pk])
    return "https://testserver" + reverse("impact:detail", args=[subject.pk])


def row(system, subject, status):
    investigation = isinstance(subject, Investigation)
    kind = lookups.INVESTIGATION_KIND if investigation else lookups.ASSESSMENT_KIND
    return {
        "system": system,
        "kind": kind,
        "identifier": subject.label,
        "status": status,
        "url": staff_link(subject),
    }


def expected_rows(records):
    """The rows for NUMBER: investigations first, then assessments, each by when made."""
    return [
        row(SYSTEM, records["open"], "Phase I open · lot held"),
        row(SYSTEM, records["closed"], lookups.INVESTIGATION_CLOSED),
        row(OTHER_SYSTEM, records["assessment"], "Open"),
        row(SYSTEM, records["concluded"], "Concluded"),
    ]


def recorded():
    return AssistantCall.objects.filter(operation="tools/call find_nonconformance")


# Settings


def test_an_administrator_signs_the_group_on(client, users, enabled):
    sign(users["admin"], lookups=["nonconformances"])
    assert current_access().lookups == ["nonconformances"]
    event = AuditEvent.objects.get(
        action="signed.assistant_access_authorized",
        electronicsignature__revision=current_access().revision,
    )
    assert (event.before["lookups"], event.after["lookups"]) == ([], ["nonconformances"])

    client.force_login(users["admin"])
    assert (
        'name="lookups" value="nonconformances"'
        in client.get(reverse("assistants:access_change")).content.decode()
    )
    assert (
        lookups.GROUPS["nonconformances"]
        in client.get(reverse("assistants:access")).content.decode()
    )


def test_the_group_offers_only_its_own_look_up(client, users, enabled):
    sign(users["admin"], lookups=["nonconformances"])
    token = connect(client, users["quality"])["access_token"]
    assert tool_names(client, token) == ["who_am_i", "find_nonconformance"]
    sign(users["admin"], lookups=["impact_assessments"])
    assert tool_names(client, token) == ["who_am_i", "find_impact_assessment"]
    sign(users["admin"], lookups=list(lookups.GROUPS))
    assert tool_names(client, token) == list(lookups.TOOLS)


# The look-up


def test_a_number_returns_every_record_whose_page_shows_it(client, users, enabled, records):
    sign(users["admin"], lookups=["nonconformances"])
    token = connect(client, users["quality"])["access_token"]
    listed = call(client, token, "tools/list").json()["result"]["tools"][1]
    assert listed["name"] == "find_nonconformance"
    assert listed["annotations"]["readOnlyHint"] is True
    result = find(client, token, {"number": NUMBER}).json()["result"]
    assert result["isError"] is False
    assert result["structuredContent"] == {
        "number": NUMBER,
        "records": expected_rows(records),
        "page": 1,
        "next_page": None,
    }
    assert set(result["structuredContent"]) == set(listed["outputSchema"]["required"])
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]

    # Each link opens the staff page, which asks for the usual sign-in, and shows the number.
    client.logout()
    assert client.get(staff_link(records["open"])).status_code == 302
    client.force_login(users["quality"])
    for found in result["structuredContent"]["records"]:
        page = client.get(found["url"]).content.decode()
        assert NUMBER in page and found["system"] in page and found["identifier"] in page


def test_a_delivered_lab_ops_request_is_found_by_the_number_lab_ops_gave(
    client, users, enabled, records
):
    sign(users["admin"], lookups=["nonconformances"])
    token = connect(client, users["quality"])["access_token"]
    facts = find(client, token, {"number": LAB_OPS_NUMBER}).json()["result"]["structuredContent"]
    assert facts["records"] == [row(LabOpsRequest.SYSTEM, records["lab ops"], "Open")]
    client.force_login(users["quality"])
    assert LAB_OPS_NUMBER in client.get(facts["records"][0]["url"]).content.decode()


def test_a_corrected_number_is_found_only_as_it_stands(client, users, enabled, records):
    sign(users["admin"], lookups=["nonconformances"])
    token = connect(client, users["quality"])["access_token"]
    now = find(client, token, {"number": CORRECTED_TO}).json()["result"]["structuredContent"]
    assert now["records"] == [row(SYSTEM, records["corrected"], "Phase I open · lot held")]
    before = find(client, token, {"number": CORRECTED_FROM}).json()["result"]
    assert before["content"] == [{"type": "text", "text": lookups.NONCONFORMANCE_NOT_FOUND}]


def test_a_request_not_yet_delivered_or_cancelled_is_not_found(
    client, users, enabled, records, people, monkeypatch
):
    """Only a number the page shows counts: an undelivered request has none, and a cancelled
    request is replaced on the page by the reference entered afterwards."""
    sign(users["admin"], lookups=["nonconformances"])
    token = connect(client, users["quality"])["access_token"]
    monkeypatch.setattr(lab_ops, "deliver", lambda item: ("", "", "Synthetic outage", True))
    waiting = begin(people, lab_ops_severity="major")
    assert handoff.deliver_waiting() == 1
    item = handoff.current(waiting)
    assert item.waiting and item.number == ""
    waiting = fresh(waiting)
    handoff.cancel(
        actor=people["quality"],
        subject=waiting,
        expected_revision=waiting.revision,
        reason="Synthetic: Lab Ops unavailable",
    )
    waiting = fresh(waiting)
    impact.record_nonconformance(
        actor=people["quality"],
        assessment=waiting,
        expected_revision=waiting.revision,
        entered=Reference(SYSTEM, "NC-SYN-0310"),
    )
    facts = find(client, token, {"number": "NC-SYN-0310"}).json()["result"]["structuredContent"]
    assert facts["records"] == [row(SYSTEM, waiting, "Open")]


def conclude_investigation(people, inv):
    inv = fresh(inv)
    test = fresh(inv.test)
    analytical.review_test(
        actor=people["reviewer"],
        pin=PIN,
        test=test,
        expected_revision=test.revision,
        reason="Raw data checked",
    )
    analytical.add_entry(
        actor=people["analyst"], investigation=inv, kind="assessment", text="No error found"
    )
    inv = fresh(inv)
    analytical.conclude(
        actor=people["quality2"],
        pin=PIN,
        investigation=inv,
        expected_revision=inv.revision,
        outcome="confirmed",
        assignable_cause="",
        reason=CONCLUSION,
    )


def test_a_lab_ops_request_counts_once_delivered_before_or_after_the_conclusion(
    client, users, enabled, records, people, monkeypatch
):
    """The page shows the request's number once Lab Ops delivers it: before the conclusion
    (which then keeps the reference, with no row recorded by hand) or after it (the conclusion
    kept the waiting request)."""
    sign(users["admin"], lookups=["nonconformances"])
    token = connect(client, users["quality"])["access_token"]
    late = "NC-000779"
    monkeypatch.setattr(lab_ops, "deliver", lambda item: ("", "", "Synthetic outage", True))
    inv = out_of_specification(people, "SYN-LOT-0399", "SYN-SMP-NC-LATE")
    handoff.request_from_record(
        actor=people["reviewer"],
        subject=inv,
        expected_revision=fresh(inv).revision,
        severity="major",
    )
    assert handoff.deliver_waiting() == 1
    conclude_investigation(people, inv)
    assert fresh(inv).nonconformance["kind"] == "lab_ops_request"
    assert find(client, token, {"number": late}).json()["result"]["content"] == [
        {"type": "text", "text": lookups.NONCONFORMANCE_NOT_FOUND}
    ]
    monkeypatch.setattr(lab_ops, "deliver", lambda item: (late, LAB_OPS + "/nc/779/", "", False))
    LabOpsRequest.objects.filter(investigation=inv).update(next_attempt_at=timezone.now())
    assert handoff.deliver_waiting() == 1
    facts = find(client, token, {"number": late}).json()["result"]["structuredContent"]
    assert facts["records"] == [row(LabOpsRequest.SYSTEM, fresh(inv), lookups.INVESTIGATION_CLOSED)]
    client.force_login(users["quality"])
    assert late in client.get(facts["records"][0]["url"]).content.decode()

    # Delivered before the conclusion: the conclusion keeps the reference, no row exists.
    target = fresh(records["lab ops"])
    impact.conclude(
        actor=people["quality2"],
        pin=PIN,
        assessment=target,
        expected_revision=target.revision,
        reason=CONCLUSION,
    )
    assert fresh(target).evidence["nonconformance"]["number"] == LAB_OPS_NUMBER
    assert not Nonconformance.objects.filter(assessment=target).exists()
    facts = find(client, token, {"number": LAB_OPS_NUMBER}).json()["result"]["structuredContent"]
    assert facts["records"] == [row(LabOpsRequest.SYSTEM, target, "Concluded")]


@pytest.mark.parametrize(
    "value",
    ["NC-SYN-9999", NUMBER.lower(), f" {NUMBER}", f"{NUMBER} ", NUMBER[:-1], "NC-SYN-030%"]
    + ["NC-SYN-030_", NUMBER.replace("-", "‐"), SYSTEM, f"{SYSTEM} · {NUMBER}", LINK, "nc-000777"]
    + ["N" * lookups.NONCONFORMANCE_NUMBER_LENGTH],
)
def test_an_unknown_or_inexact_number_answers_as_not_found(client, users, enabled, records, value):
    sign(users["admin"], lookups=["nonconformances"])
    token = connect(client, users["quality"])["access_token"]
    response = find(client, token, {"number": value})
    assert response.status_code == 200
    result = response.json()["result"]
    assert result["isError"] is True
    assert result["content"] == [{"type": "text", "text": lookups.NONCONFORMANCE_NOT_FOUND}]
    assert "structuredContent" not in result
    assert [(c.outcome, c.refusal) for c in recorded()] == [(AssistantCall.ANSWERED, "")]


def test_records_the_person_may_not_open_are_left_out_and_none_answers_as_not_found(
    client, users, enabled, records, monkeypatch
):
    """Every laboratory role reads investigations and assessments today, so each staff rule is
    narrowed here in turn. The staff pages and the look-up both read it from the same place."""
    sign(users["admin"], lookups=["nonconformances"])
    token = connect(client, users["quality"])["access_token"]
    unknown = find(client, token, {"number": "NC-SYN-9999"}).json()["result"]
    client.force_login(users["quality"])
    every = expected_rows(records)

    monkeypatch.setattr("impact.services.READ_ROLES", ("analyst",))
    assert client.get(reverse("impact:detail", args=[records["assessment"].pk])).status_code == 403
    facts = find(client, token, {"number": NUMBER}).json()["result"]["structuredContent"]
    assert facts["records"] == every[:2]
    assert find(client, token, {"number": LAB_OPS_NUMBER}).json()["result"] == unknown

    monkeypatch.setattr("impact.services.READ_ROLES", ("quality",))
    monkeypatch.setattr("analytical.views.READ_ROLES", ("analyst",))
    inv = records["open"]
    assert client.get(reverse("analytical:investigation_detail", args=[inv.pk])).status_code == 403
    facts = find(client, token, {"number": NUMBER}).json()["result"]["structuredContent"]
    assert facts["records"] == every[2:]
    assert find(client, token, {"number": CORRECTED_TO}).json()["result"] == unknown

    monkeypatch.setattr("impact.services.READ_ROLES", ("analyst",))
    assert find(client, token, {"number": NUMBER}).json()["result"] == unknown
    # The record of calls cannot tell them apart either.
    assert {(c.outcome, c.refusal) for c in recorded()} == {(AssistantCall.ANSWERED, "")}


@pytest.mark.parametrize("role", sorted(ROLES))
def test_each_role_allowed_reads_only_what_its_pages_show(client, users, records, role):
    sign(
        users["admin"],
        enabled=True,
        roles=[role],
        clients=[CLIENT],
        lookups=["nonconformances"],
    )
    person = users[role]
    token = connect(client, person)["access_token"]
    client.force_login(person)
    facts = find(client, token, {"number": NUMBER}).json()["result"]["structuredContent"]
    assert facts["records"] == expected_rows(records)
    for found in facts["records"]:
        page = client.get(found["url"])
        assert page.status_code == 200
        assert NUMBER in page.content.decode()


def test_rows_come_in_pages(client, users, enabled, records, monkeypatch):
    sign(users["admin"], lookups=["nonconformances"])
    token = connect(client, users["quality"])["access_token"]
    monkeypatch.setattr(lookups, "PAGE_SIZE", 3)
    every = expected_rows(records)
    first = find(client, token, {"number": NUMBER}).json()["result"]["structuredContent"]
    assert (first["records"], first["page"], first["next_page"]) == (every[:3], 1, 2)
    second = find(client, token, {"number": NUMBER, "page": 2}).json()["result"]
    assert second["structuredContent"] == {
        "number": NUMBER,
        "records": every[3:],
        "page": 2,
        "next_page": None,
    }
    past = find(client, token, {"number": NUMBER, "page": 3}).json()["result"]
    assert past["isError"] is True and "structuredContent" not in past
    assert past["content"][0]["text"] == (
        "find_nonconformance has 2 pages for this number: ask for a page from 1 to 2"
    )
    assert lookups.FIND_NONCONFORMANCE["outputSchema"]["properties"]["records"]["maxItems"] == 50


@pytest.mark.parametrize(
    "arguments",
    [
        {},
        {"number": 42},
        {"number": ""},
        {"number": "N" * (lookups.NONCONFORMANCE_NUMBER_LENGTH + 1)},
        {"identifier": NUMBER},
        {"number": NUMBER, "system": SYSTEM},
        {"number": NUMBER, "page": 0},
        {"number": NUMBER, "page": -1},
        {"number": NUMBER, "page": 1.0},
        {"number": NUMBER, "page": "1"},
        {"number": NUMBER, "page": True},
        {"number": NUMBER, "page": None},
    ],
)
def test_arguments_that_do_not_fit_are_a_tool_error_the_model_can_correct(
    client, users, enabled, arguments
):
    sign(users["admin"], lookups=["nonconformances"])
    token = connect(client, users["quality"])["access_token"]
    body = find(client, token, arguments).json()
    assert "error" not in body
    result = body["result"]
    assert result["isError"] is True and "structuredContent" not in result
    assert result["content"][0]["text"] == lookups.NONCONFORMANCE_USAGE
    assert [(c.outcome, c.refusal) for c in recorded()] == [
        (AssistantCall.REFUSED, "invalid_request")
    ]


@pytest.mark.parametrize("value", ["NC-\u00001", "NC-\ud800"])
def test_characters_no_number_can_hold_answer_as_not_found(client, users, enabled, value):
    sign(users["admin"], lookups=["nonconformances"])
    token = connect(client, users["quality"])["access_token"]
    body = find(client, token, {"number": value})
    assert body.status_code == 200
    assert body.json()["result"]["content"][0]["text"] == lookups.NONCONFORMANCE_NOT_FOUND


def test_the_longest_number_a_nonconformance_can_have_fits():
    for model in (Nonconformance, LabOpsRequest):
        assert model._meta.get_field("number").max_length == lookups.NONCONFORMANCE_NUMBER_LENGTH
    schema = lookups.FIND_NONCONFORMANCE["inputSchema"]["properties"]["number"]
    assert schema["maxLength"] == lookups.NONCONFORMANCE_NUMBER_LENGTH


def test_record_facts_only_no_link_people_dates_or_text(client, users, enabled, records):
    sign(users["admin"], lookups=["nonconformances"])
    token = connect(client, users["quality"])["access_token"]
    for number in (NUMBER, LAB_OPS_NUMBER, CORRECTED_TO):
        text = find(client, token, {"number": number}).json()["result"]["content"][0]["text"]
        for withheld in (
            LINK,  # the link into the quality system
            "qms.example",
            LAB_OPS_LINK,
            "lab.example",
            TITLE,  # text people wrote
            DESCRIPTION,
            CORRECTION,
            CONCLUSION,
            CORRECTED_FROM,  # the number before its correction
            "SYN-LOT-03",  # the lot under test
            "reviewer",  # who recorded, corrected or concluded
            "quality",
            "analyst",
            "OOS confirmed",  # the investigation's outcome
        ):
            assert withheld not in text, withheld
        assert not DAY.search(text), "no date at all"


def test_the_answer_follows_the_records_as_they_stand(client, users, enabled, people, records):
    """A conclusion signed after a look-up changes the next answer, as it changes the pages."""
    sign(users["admin"], lookups=["nonconformances"])
    token = connect(client, users["quality"])["access_token"]
    arguments = {"number": NUMBER}
    first = find(client, token, arguments).json()["result"]["structuredContent"]["records"]
    assert first[2]["status"] == "Open"
    target = fresh(records["assessment"])
    impact.conclude(
        actor=people["quality2"],
        pin=PIN,
        assessment=target,
        expected_revision=target.revision,
        reason=CONCLUSION,
    )
    after = find(client, token, arguments).json()["result"]["structuredContent"]["records"]
    assert after[2] == first[2] | {"status": "Concluded"}


def test_switching_the_group_off_or_removing_the_role_stops_the_next_look_up(
    client, users, enabled, records
):
    sign(users["admin"], lookups=["nonconformances"])
    token = connect(client, users["quality"])["access_token"]
    arguments = {"number": NUMBER}
    assert find(client, token, arguments).json()["result"]["isError"] is False
    sign(users["admin"], lookups=["lots"])
    assert tool_names(client, token) == ["who_am_i", "find_lot"]
    assert "result" not in find(client, token, arguments).json()
    sign(users["admin"], lookups=["nonconformances"])
    assert find(client, token, arguments).json()["result"]["isError"] is False
    assign_roles(actor=users["admin"], user=users["quality"], roles=[], reason="End pilot")
    response = find(client, token, arguments)
    assert response.status_code == 401
    assert NUMBER not in response.content.decode()


# Nothing the look-up reaches signs or changes a record, and the record of calls holds no content


def test_the_look_up_only_reads(client, users, enabled, records):
    sign(users["admin"], lookups=["nonconformances"])
    token = connect(client, users["quality"])["access_token"]
    rows = [
        *Investigation.objects.order_by("pk"),
        *Assessment.objects.order_by("pk"),
        *Nonconformance.objects.order_by("pk"),
        *LabOpsRequest.objects.order_by("pk"),
    ]
    before = [snapshot(r) for r in rows]
    signatures, events = ElectronicSignature.objects.count(), AuditEvent.objects.count()
    with CaptureQueriesContext(db) as queries:
        for number in (NUMBER, LAB_OPS_NUMBER, CORRECTED_TO, CORRECTED_FROM, "NC-SYN-9999"):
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
    # The records assessed, the results and the entries are never read.
    reads = " ".join(q["sql"] for q in queries.captured_queries)
    for table in ("impact_item", "analytical_observation", "analytical_investigationentry"):
        assert f'"{table}"' not in reads
    for found in rows:
        found.refresh_from_db()
    assert [snapshot(r) for r in rows] == before
    assert (ElectronicSignature.objects.count(), AuditEvent.objects.count()) == (signatures, events)


def test_the_number_of_queries_does_not_grow_with_the_rows(client, users, enabled, records, people):
    sign(users["admin"], lookups=["nonconformances"])
    token = connect(client, users["quality"])["access_token"]

    def queries_for(rows):
        with CaptureQueriesContext(db) as queries:
            facts = find(client, token, {"number": NUMBER}).json()["result"]
        assert len(facts["structuredContent"]["records"]) == rows
        return len(queries.captured_queries)

    before = queries_for(4)
    record(people, records["other"], Reference(SYSTEM, NUMBER), reason=CORRECTION)
    begin(people, nonconformance=Reference(SYSTEM, NUMBER))
    assert queries_for(6) == before


def test_the_record_of_calls_never_holds_the_value_asked_for(client, users, enabled, records):
    sign(users["admin"], lookups=["nonconformances"])
    token = connect(client, users["quality"])["access_token"]
    find(client, token, {"number": NUMBER})
    find(client, token, {"number": "NC-SYN-9876"})
    for call_row in AssistantCall.objects.values():
        assert not any(
            fragment in str(value)
            for value in call_row.values()
            for fragment in (NUMBER, "NC-SYN-9876", "9876", "0300", records["open"].label)
        ), call_row
    assert recorded().count() == 2
