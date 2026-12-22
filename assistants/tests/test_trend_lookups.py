"""Assistant access, second increment: the trend chart and out-of-trend evaluation look-up
groups, and the specifications and methods class of fields, which adds the version of a chart's
limits or rules in force with its basis, limits and rules.

The acceptance checks of the roadmap card (website/roadmap.html#assistant-access) for the Trend
charts and Out-of-trend evaluations groups, with synthetic accounts, a chart of release results,
its limits, reviewed results and evaluations made through the production services, and Django's
test client in place of an assistant.
"""

import json
import re
from decimal import Decimal

import pytest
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
from trending import services as trending
from trending.models import Chart, Evaluation, EvaluationAlert, Limits
from trending.tests.conftest import BASELINE, PIN, make_trend, reviewed_lot

pytestmark = pytest.mark.django_db(transaction=True)

GROUPS = ["trend_charts", "trend_evaluations"]
RATIONALE = "Synthetic alert limits from SOP-SYN-TREND"
CHECK = "Synthetic: calculations, balance and titrant checked, no error."
CAUSE = "Synthetic: a new supplier lot of the starting material."
EFFECT = "Synthetic: both lots conform, nothing reported is affected."
ACTIONS = "Synthetic: supplier informed, next three lots watched."
REFERENCE = "DEV-SYN-031"
CONCLUSION = "Synthetic: a supplier change shifted the assay."
NUMBERED = ("identifier", "chart", "url")
DAY = re.compile(r"\d{4}-\d{2}-\d{2}|\d{1,2} [A-Z][a-z]{2} \d{4}|\d{1,2}:\d{2}")


def fresh(obj):
    return type(obj).objects.get(pk=obj.pk)


def entered(people, chart, actor="author"):
    """Draft the next version of ``chart``'s limits, entered from a procedure."""
    return trending.draft_limits(
        actor=people[actor],
        chart=chart,
        reason="Synthetic limits",
        basis="entered",
        center=Decimal("100"),
        lower=Decimal("98.5"),
        upper=Decimal("101.5"),
        rules=["beyond"],
        run_length=8,
        trend_length=6,
        rationale=RATIONALE,
    )


def approved(people, limits):
    limits = fresh(limits)
    return trending.approve_limits(
        actor=people["approver"],
        pin=PIN,
        limits=limits,
        expected_revision=limits.revision,
        reason="Independent synthetic review of the limits",
    )


def conclude(people, evaluation):
    evaluation = trending.record_findings(
        actor=people["quality3"],
        evaluation=evaluation,
        expected_revision=evaluation.revision,
        reason="Synthetic findings",
        laboratory_check=CHECK,
        cause=CAUSE,
        effect=EFFECT,
        actions=ACTIONS,
        quality_reference=REFERENCE,
        impact_assessment=None,
    )
    return trending.conclude_evaluation(
        actor=people["approver"],
        pin=PIN,
        evaluation=evaluation,
        expected_revision=evaluation.revision,
        reason="Synthetic conclusion",
        outcome=Evaluation.Outcome.CONFIRMED,
        conclusion=CONCLUSION,
    )


@pytest.fixture
def trend(django_user_model):
    # Prefixed: the assistant tests' own accounts are synthetic_admin, synthetic_quality, ...
    return make_trend(django_user_model, prefix="synthetic_tr_")


@pytest.fixture
def chart(trend):
    """A chart of the assay of release results, with nothing approved or drafted yet."""
    return trending.create_chart(
        actor=trend["people"]["author"], line=trend["line"], reason="Follow the assay"
    )


@pytest.fixture
def records(trend, chart):
    """The chart with approved limits and its next version drafted, two results beyond the
    limits, an evaluation of the first concluded (confirmed) and one of the second open,
    through the trending services."""
    people = trend["people"]
    approved(people, entered(people, chart))
    first = reviewed_lot(trend, "103.0")
    second = reviewed_lot(trend, "96.0")
    concluded = conclude(
        people,
        trending.open_evaluation(
            actor=people["author"], chart=chart, tests=[first.pk], reason="Look into it"
        ),
    )
    opened = trending.open_evaluation(
        actor=people["author"], chart=chart, tests=[second.pk], reason="Look into it"
    )
    entered(people, chart)
    return {
        "trend": trend,
        "people": people,
        "chart": fresh(chart),
        "concluded": fresh(concluded),
        "open": fresh(opened),
        "tests": [first, second],
    }


def find_chart(client, token, arguments):
    return call(client, token, "tools/call", {"name": "find_trend_chart", "arguments": arguments})


def find_evaluation(client, token, arguments):
    return call(
        client, token, "tools/call", {"name": "find_trend_evaluation", "arguments": arguments}
    )


def tool_names(client, token):
    return [t["name"] for t in call(client, token, "tools/list").json()["result"]["tools"]]


def chart_link(chart):
    return "https://testserver" + reverse("trending:chart_detail", args=[chart.pk])


def evaluation_link(evaluation):
    return "https://testserver" + reverse("trending:evaluation_detail", args=[evaluation.pk])


def chart_facts(chart, version, draft):
    return {
        "identifier": f"TC-{chart.pk}",
        "kind": "Release results",
        "test_code": "assay",
        "version": version,
        "draft_pending": draft,
        "url": chart_link(chart),
    }


def evaluation_facts(evaluation, status):
    return {
        "identifier": f"OOT-{evaluation.pk}",
        "status": status,
        "chart": f"TC-{evaluation.chart_id}",
        "url": evaluation_link(evaluation),
    }


def recorded(name):
    return AssistantCall.objects.filter(operation=f"tools/call {name}")


def listed(client, view, record, status):
    """Whether the staff list ``view``, filtered by ``status``, links to ``record``."""
    listing = client.get(reverse(f"trending:{view}_list"), {"status": status})
    assert listing.status_code == 200
    return f'href="{reverse(f"trending:{view}_detail", args=[record.pk])}"' in (
        listing.content.decode()
    )


# Settings


def test_an_administrator_signs_the_groups_on(client, users, enabled):
    sign(users["admin"], lookups=GROUPS)
    assert current_access().lookups == GROUPS
    event = AuditEvent.objects.get(
        action="signed.assistant_access_authorized",
        electronicsignature__revision=current_access().revision,
    )
    assert (event.before["lookups"], event.after["lookups"]) == ([], GROUPS)

    client.force_login(users["admin"])
    change = client.get(reverse("assistants:access_change")).content.decode()
    page = client.get(reverse("assistants:access")).content.decode()
    for group in GROUPS:
        assert f'name="lookups" value="{group}"' in change
        assert lookups.GROUPS[group] in page


def test_each_group_offers_only_its_own_look_up(client, users, enabled):
    sign(users["admin"], lookups=["trend_charts"])
    token = connect(client, users["quality"])["access_token"]
    assert tool_names(client, token) == ["who_am_i", "find_trend_chart"]
    sign(users["admin"], lookups=["trend_evaluations"])
    assert tool_names(client, token) == ["who_am_i", "find_trend_evaluation"]
    sign(users["admin"], lookups=["monitoring_points", "excursion_investigations"])
    assert not {"find_trend_chart", "find_trend_evaluation"} & set(tool_names(client, token))


# The look-ups


def test_a_quality_person_finds_a_chart_and_an_evaluation_by_their_exact_identifiers(
    client, users, enabled, records
):
    sign(users["admin"], lookups=GROUPS)
    token = connect(client, users["quality"])["access_token"]
    definitions = call(client, token, "tools/list").json()["result"]["tools"][1:]
    assert [d["name"] for d in definitions] == ["find_trend_chart", "find_trend_evaluation"]
    assert all(d["annotations"]["readOnlyHint"] is True for d in definitions)
    chart, evaluation = records["chart"], records["open"]
    for find, record, facts, definition in (
        (
            find_chart,
            chart,
            chart_facts(chart, "Approved version in force", True),
            definitions[0],
        ),
        (find_evaluation, evaluation, evaluation_facts(evaluation, "Open"), definitions[1]),
    ):
        result = find(client, token, {"identifier": record.identifier}).json()["result"]
        assert result["isError"] is False
        assert result["structuredContent"] == facts
        assert set(facts) == set(definition["outputSchema"]["required"])
        assert json.loads(result["content"][0]["text"]) == facts
        # The link opens the staff page, which asks for the usual sign-in.
        client.logout()
        assert client.get(facts["url"]).status_code == 302


@pytest.mark.parametrize("key", ["chart", "concluded", "open"])
def test_record_facts_only_no_results_limits_findings_outcome_dates_or_people(
    client, users, enabled, records, key
):
    sign(users["admin"], lookups=GROUPS)
    token = connect(client, users["quality"])["access_token"]
    record = records[key]
    if key == "chart":
        find, facts = find_chart, chart_facts(record, "Approved version in force", True)
    else:
        status = "Open" if key == "open" else "Concluded"
        find, facts = find_evaluation, evaluation_facts(record, status)
    result = find(client, token, {"identifier": record.identifier}).json()["result"]
    assert result["isError"] is False
    assert result["structuredContent"] == facts
    text = result["content"][0]["text"]
    assert json.loads(text) == facts
    # The exact match above already pins every field; this names what stays out. The
    # identifiers and link hold record numbers, which the withheld numbers could match.
    text = json.dumps({name: facts[name] for name in facts if name not in NUMBERED})
    for withheld in (
        "syn-trend-api",  # the material it follows
        "Synthetic trend substance",
        "Assay",  # the test's name; its code, assay, is returned
        "SYN-TREND-",  # the lots behind the results
        "T-",  # the results
        "103",
        "96",
        "98.5",  # the limits and rules belong to the specifications class
        "101.5",
        "beyond",
        "SOP-SYN",
        " v1",  # the versions
        " v2",
        "lert",  # the open alerts come from the results
        CHECK,  # what people wrote belongs to the class of text people wrote
        CAUSE,
        EFFECT,
        ACTIONS,
        REFERENCE,
        CONCLUSION,
        "onfirmed",  # the outcome says what the conclusion found
        "synthetic_tr_",  # who created, drafted, approved, opened or concluded it
        "Synthetic",
    ):
        assert withheld not in text, withheld
    assert not DAY.search(text), "no date or time at all"


@pytest.mark.parametrize(
    "value",
    ["TC-999999", "tc-{chart}", "TC-0{chart}", "TC-{chart} ", " TC-{chart}", "TC{chart}"]
    + ["TC -{chart}", "TC-{chart}.0", "TC-+{chart}", "TC--{chart}", "TC-%", "TC-_", "TC-"]
    + ["TC-１", "{chart}", "OOT-{chart}", "T-{chart}", "TC-{chart}0", "TC-" + "9" * 18],
)
def test_an_unknown_or_inexact_chart_identifier_answers_as_not_found(
    client, users, enabled, records, value
):
    sign(users["admin"], lookups=GROUPS)
    token = connect(client, users["quality"])["access_token"]
    response = find_chart(client, token, {"identifier": value.format(chart=records["chart"].pk)})
    assert response.status_code == 200
    result = response.json()["result"]
    assert result["isError"] is True
    assert result["content"] == [{"type": "text", "text": lookups.TREND_CHART_NOT_FOUND}]
    assert "structuredContent" not in result
    assert [(c.outcome, c.refusal) for c in recorded("find_trend_chart")] == [
        (AssistantCall.ANSWERED, "")
    ]


@pytest.mark.parametrize(
    "value",
    ["OOT-999999", "oot-{e}", "OOT-0{e}", "OOT-{e} ", " OOT-{e}", "OOT{e}", "OOT-{e}.0"]
    + ["OOT-+{e}", "OOT-%", "OOT-", "OOT-１", "{e}", "TC-{e}", "EI-{e}", "INV-{e}"]
    + ["OOT-{e}0", "OOT-" + "9" * 18],
)
def test_an_unknown_or_inexact_evaluation_identifier_answers_as_not_found(
    client, users, enabled, records, value
):
    sign(users["admin"], lookups=GROUPS)
    token = connect(client, users["quality"])["access_token"]
    response = find_evaluation(client, token, {"identifier": value.format(e=records["open"].pk)})
    assert response.status_code == 200
    result = response.json()["result"]
    assert result["isError"] is True
    assert result["content"] == [{"type": "text", "text": lookups.TREND_EVALUATION_NOT_FOUND}]
    assert "structuredContent" not in result
    assert [(c.outcome, c.refusal) for c in recorded("find_trend_evaluation")] == [
        (AssistantCall.ANSWERED, "")
    ]


def test_a_record_the_person_may_not_open_answers_exactly_as_not_found(
    client, users, enabled, records, monkeypatch
):
    sign(users["admin"], lookups=GROUPS)
    token = connect(client, users["quality"])["access_token"]
    unknown_chart = find_chart(client, token, {"identifier": "TC-999999"}).json()["result"]
    unknown_evaluation = find_evaluation(client, token, {"identifier": "OOT-999999"}).json()[
        "result"
    ]
    # Every laboratory role reads the trend pages today, so the staff rule is narrowed here.
    # The staff pages and the look-ups both apply it through trending.views.access.
    monkeypatch.setattr("trending.services.READ_ROLES", ("analyst",))
    chart, evaluation = records["chart"], records["open"]
    client.force_login(users["quality"])
    for name in ("chart_list", "evaluation_list"):
        assert client.get(reverse(f"trending:{name}")).status_code == 403
    assert client.get(reverse("trending:chart_detail", args=[chart.pk])).status_code == 403
    assert (
        client.get(reverse("trending:evaluation_detail", args=[evaluation.pk])).status_code == 403
    )
    hidden = find_chart(client, token, {"identifier": chart.identifier}).json()["result"]
    assert hidden == unknown_chart
    hidden = find_evaluation(client, token, {"identifier": evaluation.identifier}).json()["result"]
    assert hidden == unknown_evaluation
    # The record of calls cannot tell them apart either.
    for name in ("find_trend_chart", "find_trend_evaluation"):
        assert [(c.outcome, c.refusal) for c in recorded(name)] == [
            (AssistantCall.ANSWERED, "")
        ] * 2


@pytest.mark.parametrize("role", sorted(ROLES))
def test_each_role_allowed_reads_only_what_its_pages_show(client, users, records, role):
    sign(users["admin"], enabled=True, roles=[role], clients=[CLIENT], lookups=GROUPS)
    person = users[role]
    token = connect(client, person)["access_token"]
    client.force_login(person)
    chart = records["chart"]
    facts = find_chart(client, token, {"identifier": chart.identifier}).json()["result"][
        "structuredContent"
    ]
    assert facts == chart_facts(chart, "Approved version in force", True)
    page = client.get(facts["url"])
    assert page.status_code == 200
    assert chart.identifier in page.content.decode()
    # The list's Status filter: No approved version and Version drafted.
    no_version = facts["version"] == "No approved version"
    assert listed(client, "chart", chart, "no_limits") == no_version
    assert listed(client, "chart", chart, "draft") == facts["draft_pending"]
    for key, status in (("open", "Open"), ("concluded", "Concluded")):
        evaluation = records[key]
        facts = find_evaluation(client, token, {"identifier": evaluation.identifier}).json()[
            "result"
        ]["structuredContent"]
        assert facts == evaluation_facts(evaluation, status)
        page = client.get(facts["url"])
        assert page.status_code == 200
        assert evaluation.identifier in page.content.decode()
        assert facts["chart"] in page.content.decode()
        # The list's Status filter: Open or Concluded.
        assert listed(client, "evaluation", evaluation, "open") == (status == "Open")
        assert listed(client, "evaluation", evaluation, "concluded") == (status == "Concluded")


def test_a_version_in_force_does_not_say_that_no_alert_waits(client, users, enabled, records):
    """The list's State column puts the open alerts first; the look-up says only whether an
    approved version is in force."""
    reviewed_lot(records["trend"], "104.0")
    chart = records["chart"]
    sign(users["admin"], lookups=GROUPS)
    token = connect(client, users["quality"])["access_token"]
    client.force_login(users["quality"])
    assert listed(client, "chart", chart, "alerts")
    facts = find_chart(client, token, {"identifier": chart.identifier}).json()["result"][
        "structuredContent"
    ]
    assert facts == chart_facts(chart, "Approved version in force", True)


CHART_USAGE = "exact trend chart identifier (1 to 21 characters)"
EVALUATION_USAGE = "exact out-of-trend evaluation identifier (1 to 22 characters)"


@pytest.mark.parametrize(
    ("name", "arguments"),
    [
        ("find_trend_chart", {}),
        ("find_trend_chart", {"identifier": 42}),
        ("find_trend_chart", {"identifier": ""}),
        ("find_trend_chart", {"identifier": "TC-" + "1" * 19}),
        ("find_trend_chart", {"code": "TC-1"}),
        ("find_trend_chart", {"identifier": "TC-1", "kind": "release"}),
        ("find_trend_evaluation", {}),
        ("find_trend_evaluation", {"identifier": None}),
        ("find_trend_evaluation", {"identifier": "OOT-" + "1" * 19}),
        ("find_trend_evaluation", {"identifier": "OOT-1", "chart": "TC-1"}),
    ],
)
def test_arguments_that_do_not_fit_are_a_tool_error_the_model_can_correct(
    client, users, enabled, name, arguments
):
    sign(users["admin"], lookups=GROUPS)
    token = connect(client, users["quality"])["access_token"]
    body = call(client, token, "tools/call", {"name": name, "arguments": arguments}).json()
    assert "error" not in body
    result = body["result"]
    assert result["isError"] is True and "structuredContent" not in result
    usage = CHART_USAGE if name == "find_trend_chart" else EVALUATION_USAGE
    assert usage in result["content"][0]["text"]
    assert [(c.outcome, c.refusal) for c in recorded(name)] == [
        (AssistantCall.REFUSED, "invalid_request")
    ]


@pytest.mark.parametrize(
    ("find", "not_found"),
    [
        (find_chart, lookups.TREND_CHART_NOT_FOUND),
        (find_evaluation, lookups.TREND_EVALUATION_NOT_FOUND),
    ],
)
@pytest.mark.parametrize("value", ["TC-1\u0000", "OOT-1\u0000", "TC-\ud800", "OOT-\ud800"])
def test_characters_no_identifier_can_hold_answer_as_not_found(
    client, users, enabled, find, not_found, value
):
    sign(users["admin"], lookups=GROUPS)
    token = connect(client, users["quality"])["access_token"]
    body = find(client, token, {"identifier": value})
    assert body.status_code == 200
    assert body.json()["result"]["content"] == [{"type": "text", "text": not_found}]


def test_the_longest_identifier_fits():
    """The prefix and the longest canonical record number (laboratory.ui.CANONICAL_ID)."""
    assert lookups.TREND_CHART_IDENTIFIER_LENGTH == len("TC-" + "9" * 18)
    assert lookups.TREND_EVALUATION_IDENTIFIER_LENGTH == len("OOT-" + "9" * 18)
    for definition, length in (
        (lookups.FIND_TREND_CHART, lookups.TREND_CHART_IDENTIFIER_LENGTH),
        (lookups.FIND_TREND_EVALUATION, lookups.TREND_EVALUATION_IDENTIFIER_LENGTH),
    ):
        assert definition["inputSchema"]["properties"]["identifier"]["maxLength"] == length


def test_switching_a_group_off_or_removing_the_role_stops_the_next_look_up(
    client, users, enabled, records
):
    sign(users["admin"], lookups=GROUPS)
    token = connect(client, users["quality"])["access_token"]
    chart = {"identifier": records["chart"].identifier}
    evaluation = {"identifier": records["open"].identifier}
    assert find_chart(client, token, chart).json()["result"]["isError"] is False
    assert find_evaluation(client, token, evaluation).json()["result"]["isError"] is False
    sign(users["admin"], lookups=["trend_evaluations"])
    assert "result" not in find_chart(client, token, chart).json()
    assert find_evaluation(client, token, evaluation).json()["result"]["isError"] is False
    sign(users["admin"], lookups=["trend_charts"])
    assert "result" not in find_evaluation(client, token, evaluation).json()
    assert find_chart(client, token, chart).json()["result"]["isError"] is False
    assign_roles(actor=users["admin"], user=users["quality"], roles=[], reason="End pilot")
    response = find_chart(client, token, chart)
    assert response.status_code == 401
    assert chart["identifier"] not in response.content.decode()


def test_the_facts_follow_the_records_as_they_stand(client, users, enabled, trend, chart):
    """Drafting and approving versions and concluding an evaluation after a look-up change the
    next answer, as they change the staff pages."""
    people = trend["people"]
    sign(users["admin"], lookups=GROUPS)
    token = connect(client, users["quality"])["access_token"]
    client.force_login(users["quality"])

    def facts():
        return find_chart(client, token, {"identifier": chart.identifier}).json()["result"][
            "structuredContent"
        ]

    assert facts() == chart_facts(chart, "No approved version", False)
    assert listed(client, "chart", chart, "no_limits")
    first = entered(people, chart)
    assert facts() == chart_facts(chart, "No approved version", True)
    approved(people, first)
    assert facts() == chart_facts(chart, "Approved version in force", False)
    assert not listed(client, "chart", chart, "no_limits")
    # A superseded version: the next one approved is the one in force.
    approved(people, entered(people, chart))
    assert Limits.objects.filter(chart=chart, superseded_at__isnull=False).count() == 1
    assert facts() == chart_facts(chart, "Approved version in force", False)

    beyond = reviewed_lot(trend, "103.0")
    evaluation = trending.open_evaluation(
        actor=people["author"], chart=chart, tests=[beyond.pk], reason="Look into it"
    )
    arguments = {"identifier": evaluation.identifier}
    found = find_evaluation(client, token, arguments).json()["result"]["structuredContent"]
    assert found == evaluation_facts(evaluation, "Open")
    conclude(people, fresh(evaluation))
    found = find_evaluation(client, token, arguments).json()["result"]["structuredContent"]
    assert found == evaluation_facts(evaluation, "Concluded")


@pytest.fixture
def lab_people(django_user_model):
    """The accounts the stability builders (stability.tests.helpers) expect, by role name."""
    from django.contrib.auth.models import Group

    from core.services import set_pin
    from laboratory.tests import helpers

    people = {}
    for name, roles in helpers.ROLES.items():
        person = django_user_model.objects.create_user(name, password=helpers.PASSWORD)
        person.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in roles])
        if name not in ("auditor", "admin"):
            set_pin(actor=person, pin=helpers.PIN, password=helpers.PASSWORD)
        people[name] = person
    return people


def test_a_chart_of_stability_results_states_its_kind_and_its_rules_as_a_version(
    client, users, enabled, lab_people, settings
):
    """A chart of stability results has rules, not limits; the look-up names a version of them
    as it names a version of limits, as the list's Status filter does."""
    from trending.tests import studies

    settings.ANALYTICAL_REQUIREMENT_PROVIDER = "analytical.fixtures.FixtureProvider"
    (study, *_others), _config = studies.history(lab_people, series=studies.FALLING[:1])
    chart = studies.chart_of(lab_people, study)
    sign(users["admin"], lookups=["trend_charts"])
    token = connect(client, users["quality"])["access_token"]
    client.force_login(users["quality"])

    def facts():
        return find_chart(client, token, {"identifier": chart.identifier}).json()["result"][
            "structuredContent"
        ]

    stated = {"kind": "Stability results", "test_code": "assay"}
    assert facts() == {
        **chart_facts(chart, "No approved version", False),
        **stated,
    }
    page = client.get(reverse("trending:chart_detail", args=[chart.pk])).content.decode()
    assert "No approved rules" in page
    assert listed(client, "chart", chart, "no_limits")
    rules = studies.drafted(lab_people, chart)
    assert facts() == {**chart_facts(chart, "No approved version", True), **stated}
    assert listed(client, "chart", chart, "draft")
    studies.approved(lab_people, rules)
    assert facts() == {**chart_facts(chart, "Approved version in force", False), **stated}
    assert not listed(client, "chart", chart, "no_limits")


def test_a_chart_of_media_performance_states_its_kind_and_quantity_followed(
    client, users, enabled, lab_people
):
    """A chart of media performance follows a growth-promotion quantity, not a test of a
    specification: the look-up names its kind and that quantity as the test code, and its
    version of limits as for a chart of release results."""
    from datetime import timedelta

    from django.utils import timezone

    from laboratory.tests.helpers import make_medium
    from trending.tests import test_media_charts as media

    reference = make_medium(
        lab_people,
        "REF-TSA",
        release=True,
        name="Synthetic reference agar",
        received_on=timezone.localdate() - timedelta(days=90),
    )
    _lot, check = media.history(lab_people, reference, [90, 92, 88])[-1]
    chart = media.create(lab_people, check)
    sign(users["admin"], lookups=["trend_charts"])
    token = connect(client, users["quality"])["access_token"]
    client.force_login(users["quality"])

    def facts():
        return find_chart(client, token, {"identifier": chart.identifier}).json()["result"][
            "structuredContent"
        ]

    stated = {"kind": "Media performance", "test_code": "productivity"}
    assert fresh(chart).kind == Chart.Kind.MEDIA
    assert facts() == {**chart_facts(chart, "No approved version", False), **stated}
    assert listed(client, "chart", chart, "no_limits")
    limits = media.draft_entered(lab_people, chart)
    assert facts() == {**chart_facts(chart, "No approved version", True), **stated}
    media.approve(lab_people, limits)
    assert facts() == {**chart_facts(chart, "Approved version in force", False), **stated}
    assert not listed(client, "chart", chart, "no_limits")


# Nothing the look-ups reach signs or changes a record, and the record of calls holds no content


def test_the_look_ups_only_read(client, users, enabled, records):
    sign(users["admin"], lookups=GROUPS)
    token = connect(client, users["quality"])["access_token"]
    kept = [
        *Chart.objects.order_by("pk"),
        *Limits.objects.order_by("pk"),
        *Evaluation.objects.order_by("pk"),
        *EvaluationAlert.objects.order_by("pk"),
    ]
    before = [snapshot(r) for r in kept]
    signatures, events = ElectronicSignature.objects.count(), AuditEvent.objects.count()
    reads = {}
    for name, find, identifiers in (
        ("chart", find_chart, [records["chart"].identifier, "TC-999999"]),
        (
            "evaluation",
            find_evaluation,
            [records["open"].identifier, records["concluded"].identifier, "OOT-999999"],
        ),
    ):
        with CaptureQueriesContext(db) as queries:
            for identifier in identifiers:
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
        reads[name] = " ".join(q["sql"] for q in queries.captured_queries)
    # The results, alerts and evaluations are never read for a chart, and the alerts, results,
    # limits and impact assessments never for an evaluation.
    for table in (
        "trending_evaluation",
        "trending_evaluationalert",
        "analytical_analyticaltest",
        "quality_lot",
    ):
        assert f'"{table}"' not in reads["chart"], table
    for table in (
        "trending_chart",
        "trending_limits",
        "trending_evaluationalert",
        "analytical_analyticaltest",
        "impact_assessment",
    ):
        assert f'"{table}"' not in reads["evaluation"], table
    for record in kept:
        record.refresh_from_db()
    assert [snapshot(r) for r in kept] == before
    assert (ElectronicSignature.objects.count(), AuditEvent.objects.count()) == (signatures, events)


def test_the_record_of_calls_never_holds_the_value_asked_for(client, users, enabled, records):
    sign(users["admin"], lookups=GROUPS)
    token = connect(client, users["quality"])["access_token"]
    asked = [records["chart"].identifier, "TC-987654", records["open"].identifier, "OOT-876543"]
    find_chart(client, token, {"identifier": asked[0]})
    find_chart(client, token, {"identifier": asked[1]})
    find_evaluation(client, token, {"identifier": asked[2]})
    find_evaluation(client, token, {"identifier": asked[3]})
    for row in AssistantCall.objects.values():
        assert not any(fragment in str(value) for value in row.values() for fragment in asked), row
    assert recorded("find_trend_chart").count() == 2
    assert recorded("find_trend_evaluation").count() == 2


# The specifications and methods class: the limits and rules of the version in force

CLASS = lookups.SPECIFICATIONS_METHODS
HELD = (
    "version_in_force",
    "limits_from",
    "basis",
    "unit",
    "center_line",
    "standard_deviation",
    "lower_limit",
    "upper_limit",
    "rules",
)
ENTERED = {
    "version_in_force": 1,
    "limits_from": "Entered",
    "basis": RATIONALE,
    "unit": "%",
    "center_line": "100",
    "standard_deviation": None,
    "lower_limit": "98.5",
    "upper_limit": "101.5",
    "rules": ["A result outside the limits"],
}


def answer(client, token, chart):
    result = find_chart(client, token, {"identifier": chart.identifier}).json()["result"]
    assert result["isError"] is False, result
    assert json.loads(result["content"][0]["text"]) == result["structuredContent"]
    return result["structuredContent"]


def held(facts):
    return {name: facts[name] for name in HELD}


def definition(client, token):
    tools = call(client, token, "tools/list").json()["result"]["tools"]
    return {t["name"]: t for t in tools}["find_trend_chart"]


def page_facts(client, name, pk):
    page = client.get(reverse(f"trending:{name}", args=[pk]))
    assert page.status_code == 200
    return {
        label: value["text"] if isinstance(value, dict) else value
        for label, value in page.context["facts"]
    }


def assert_as_the_pages_show(client, chart, facts):
    """The class's fields say what the staff chart page and the page of the version show."""
    stability = facts["kind"] == "Stability results"
    shown = page_facts(client, "chart_detail", chart.pk)
    noun = "Rules" if stability else "Limits"
    assert shown[f"{noun} in force"] == f"v{facts['version_in_force']}"
    assert shown["Rules"] == "; ".join(facts["rules"])
    assert shown.get("Unit", "") == facts["unit"]
    limits = Limits.objects.get(chart=chart, version=facts["version_in_force"])
    version = page_facts(client, "limits_detail", limits.pk)
    assert version["Rules"] == "; ".join(facts["rules"])
    assert version[f"Basis of the {noun.lower()}"] == facts["basis"]
    assert version.get("Basis") == facts["limits_from"]
    for label, field in (
        ("Center line", "center_line"),
        ("Standard deviation", "standard_deviation"),
        ("Lower limit", "lower_limit"),
        ("Upper limit", "upper_limit"),
    ):
        value = facts[field]
        with_unit = "" if value is None else f"{value} {facts['unit']}".strip()
        assert version.get(label, "") == with_unit, label


def test_the_class_adds_the_version_in_force_and_switching_it_off_removes_it(
    client, users, enabled, records
):
    chart = records["chart"]
    sign(users["admin"], lookups=["trend_charts"])
    token = connect(client, users["quality"])["access_token"]
    base = answer(client, token, chart)
    assert base == chart_facts(chart, "Approved version in force", True)
    off = definition(client, token)
    # One schema fits both answers: the fields are declared but never required.
    properties = off["outputSchema"]["properties"]
    assert set(properties) == {*base, *HELD}
    assert set(off["outputSchema"]["required"]) == set(base)
    for field in HELD:
        kind = {"version_in_force": "integer", "rules": "array"}.get(field, "string")
        assert properties[field]["type"] == [kind, "null"]
    assert "which the laboratory has not switched on" in off["description"]

    # Another class adds nothing to this look-up.
    sign(users["admin"], classes=[lookups.SUPPLIERS_RECIPIENTS])
    assert answer(client, token, chart) == base
    assert definition(client, token) == off

    # The same connection: the next call reads the class, and the fields come back exactly.
    sign(users["admin"], classes=[CLASS])
    facts = answer(client, token, chart)
    assert facts == base | ENTERED
    on = definition(client, token)
    assert on["outputSchema"] == off["outputSchema"]
    assert "switched the specifications and methods class on" in on["description"]
    client.force_login(users["quality"])
    assert_as_the_pages_show(client, chart, facts)

    sign(users["admin"], classes=[])
    assert answer(client, token, chart) == base
    assert definition(client, token) == off


def test_only_the_version_in_force_is_returned_never_a_draft(client, users, enabled, trend, chart):
    people = trend["people"]
    sign(users["admin"], lookups=["trend_charts"], classes=[CLASS])
    token = connect(client, users["quality"])["access_token"]
    client.force_login(users["quality"])
    nothing = dict.fromkeys(HELD)
    assert held(answer(client, token, chart)) == nothing
    first = entered(people, chart)
    # A draft alone puts nothing in force.
    facts = answer(client, token, chart)
    assert (held(facts), facts["draft_pending"]) == (nothing, True)
    assert page_facts(client, "chart_detail", chart.pk)["Limits in force"] == "None"
    approved(people, first)
    assert held(answer(client, token, chart)) == ENTERED

    # The next version has one limit, no center line and rules with other lengths.
    draft = trending.draft_limits(
        actor=people["author"],
        chart=chart,
        reason="Synthetic limits",
        basis="entered",
        center=None,
        lower=Decimal("97.250"),
        upper=None,
        rules=["beyond", "trend"],
        run_length=8,
        trend_length=7,
        rationale="Synthetic draft basis",
    )
    facts = answer(client, token, chart)
    assert (held(facts), facts["draft_pending"]) == (ENTERED, True)
    approved(people, draft)
    facts = answer(client, token, chart)
    assert held(facts) == {
        "version_in_force": 2,
        "limits_from": "Entered",
        "basis": "Synthetic draft basis",
        "unit": "%",
        "center_line": None,
        "standard_deviation": None,
        "lower_limit": "97.25",
        "upper_limit": None,
        "rules": [
            "A result outside the limits",
            "7 results in a row each higher, or each lower, than the one before",
        ],
    }
    assert_as_the_pages_show(client, chart, facts)


def test_computed_limits_come_without_their_baseline(client, users, enabled, trend, chart):
    from django.utils import timezone

    people = trend["people"]
    tests = [reviewed_lot(trend, value) for value in BASELINE]
    today = timezone.localdate()
    limits = trending.draft_limits(
        actor=people["author"],
        chart=chart,
        reason="Synthetic computed limits",
        basis="computed",
        baseline_from=today,
        baseline_to=today,
        rules=["beyond", "run", "trend", "two_of_three", "four_of_five"],
        run_length=9,
        trend_length=6,
        rationale=RATIONALE,
    )
    approved(people, limits)
    sign(users["admin"], lookups=["trend_charts"], classes=[CLASS])
    token = connect(client, users["quality"])["access_token"]
    with CaptureQueriesContext(db) as queries:
        facts = answer(client, token, chart)
    limits = fresh(limits)
    assert facts == chart_facts(chart, "Approved version in force", False) | {
        "version_in_force": 1,
        "limits_from": "Computed from a baseline of results",
        "basis": RATIONALE,
        "unit": "%",
        # The mean of the baseline, its average moving range / 1.128, and the mean ± 3σ.
        "center_line": "100",
        "standard_deviation": "0.2561",
        "lower_limit": "99.2317",
        "upper_limit": "100.7683",
        "rules": [
            "A result outside the limits",
            "9 results in a row on the same side of the center line",
            "6 results in a row each higher, or each lower, than the one before",
            "2 of 3 results in a row more than 2σ from the center line",
            "4 of 5 results in a row more than 1σ from the center line",
        ],
    }
    text = json.dumps({name: facts[name] for name in facts if name not in NUMBERED})
    assert not DAY.search(text), "no baseline period and no time it was worked out"
    for withheld in ("SYN-TREND-0", *(f"T-{test.pk}" for test in tests), "100.3", "99.7"):
        assert withheld not in text, withheld
    # The frozen results of the baseline are not even read.
    reads = " ".join(q["sql"] for q in queries.captured_queries)
    assert '"trending_limits"."center"' in reads
    for column in ("baseline", "content"):
        assert f'"trending_limits"."{column}"' not in reads
    client.force_login(users["quality"])
    assert_as_the_pages_show(client, chart, facts)


def test_a_chart_of_stability_results_answers_with_rules_and_no_limits(
    client, users, enabled, lab_people, settings
):
    from trending.tests import studies

    settings.ANALYTICAL_REQUIREMENT_PROVIDER = "analytical.fixtures.FixtureProvider"
    (study, *_others), _config = studies.history(lab_people, series=studies.FALLING[:1])
    chart = studies.ruled(
        lab_people, study, rules=["prediction", "time_point", "change", "projection"]
    )
    sign(users["admin"], lookups=["trend_charts"], classes=[CLASS])
    token = connect(client, users["quality"])["access_token"]
    facts = answer(client, token, chart)
    assert facts["kind"] == "Stability results"
    unit = fresh(chart).unit
    assert held(facts) == {
        "version_in_force": 1,
        "limits_from": None,
        "basis": "Synthetic stability trend procedure",
        "unit": unit,
        "center_line": None,
        "standard_deviation": None,
        "lower_limit": None,
        "upper_limit": None,
        # Each rule states its own settings, so none is returned apart from it.
        "rules": [
            "A result outside the 99 % prediction interval of its study's results at earlier "
            "time points, once they cover 3",
            "A result outside the 99 % prediction interval of the other studies at its time "
            "point, once there are 3",
            f"A change from the study's initial result of 2 {unit} or more, either way",
            "The study's line outside the acceptance criterion at 12 months",
        ],
    }
    client.force_login(users["quality"])
    assert_as_the_pages_show(client, chart, facts)


def test_a_chart_of_media_performance_answers_with_its_limits(client, users, enabled, lab_people):
    from datetime import timedelta

    from django.utils import timezone

    from laboratory.tests.helpers import make_medium
    from trending.tests import test_media_charts as media

    reference = make_medium(
        lab_people,
        "REF-TSA",
        release=True,
        name="Synthetic reference agar",
        received_on=timezone.localdate() - timedelta(days=90),
    )
    _lot, check = media.history(lab_people, reference, [90, 92, 88])[-1]
    chart = media.create(lab_people, check)
    media.approve(lab_people, media.draft_entered(lab_people, chart))
    sign(users["admin"], lookups=["trend_charts"], classes=[CLASS])
    token = connect(client, users["quality"])["access_token"]
    facts = answer(client, token, chart)
    assert held(facts) == {
        "version_in_force": 1,
        "limits_from": "Entered",
        "basis": "ISO 11133 Annex G rules on the laboratory's validation data.",
        "unit": "",  # a productivity ratio has none
        "center_line": "0.9",
        "standard_deviation": "0.0667",
        "lower_limit": "0.7",
        "upper_limit": "1.1",
        "rules": [
            "A result outside the limits",
            "9 results in a row on the same side of the center line",
            "6 results in a row each higher, or each lower, than the one before",
            "2 of 3 results in a row more than 2σ from the center line",
        ],
    }
    client.force_login(users["quality"])
    assert_as_the_pages_show(client, chart, facts)


def test_with_the_class_a_chart_the_person_may_not_open_answers_as_not_found(
    client, users, enabled, records, monkeypatch
):
    sign(users["admin"], lookups=["trend_charts"], classes=[CLASS])
    token = connect(client, users["quality"])["access_token"]
    unknown = find_chart(client, token, {"identifier": "TC-999999"}).json()["result"]
    monkeypatch.setattr("trending.services.READ_ROLES", ("analyst",))
    hidden = find_chart(client, token, {"identifier": records["chart"].identifier})
    assert hidden.json()["result"] == unknown
    assert RATIONALE not in hidden.content.decode()


def test_with_the_class_the_chart_look_up_still_only_reads(client, users, enabled, records):
    sign(users["admin"], lookups=GROUPS, classes=[CLASS])
    token = connect(client, users["quality"])["access_token"]
    kept = [*Chart.objects.order_by("pk"), *Limits.objects.order_by("pk")]
    before = [snapshot(r) for r in kept]
    signatures, events = ElectronicSignature.objects.count(), AuditEvent.objects.count()
    with CaptureQueriesContext(db) as queries:
        assert held(answer(client, token, records["chart"])) == ENTERED
    writes = [
        q["sql"]
        for q in queries.captured_queries
        if not q["sql"].lstrip().upper().startswith("SELECT")
    ]
    assert writes and all(
        any(
            table in sql
            for table in ('"assistants_assistantcall"', '"assistants_assistantconnection"')
        )
        for sql in writes
    ), writes
    # The class reads the version, but never a result, alert or evaluation.
    reads = " ".join(q["sql"] for q in queries.captured_queries)
    for table in (
        "trending_evaluation",
        "trending_evaluationalert",
        "analytical_analyticaltest",
        "quality_lot",
    ):
        assert f'"{table}"' not in reads, table
    for record in kept:
        record.refresh_from_db()
    assert [snapshot(r) for r in kept] == before
    assert (ElectronicSignature.objects.count(), AuditEvent.objects.count()) == (signatures, events)
    # The evaluation look-up declares no class: it answers as before.
    evaluation = records["open"]
    found = find_evaluation(client, token, {"identifier": evaluation.identifier}).json()
    assert found["result"]["structuredContent"] == evaluation_facts(evaluation, "Open")
