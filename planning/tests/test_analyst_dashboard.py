"""The home page's tabs and the analyst's dashboard (quality/role_dashboards.py,
quality/analyst_dashboard.py), kept beside the work list whose filters it counts through: who is
offered which tab, the tab kept with the account's preferences, the sections in order, each count
equal to the rows of the list it opens, a section that fails or whose module is not installed,
and a cost that does not grow with the records."""

import re
from datetime import timedelta
from decimal import Decimal
from html import unescape

import pytest
from django.contrib.auth.models import Group
from django.core.paginator import Page
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from analytical import services as analytical
from core.models import UserPreference
from laboratory import services as laboratory
from laboratory.models import Qualification, TrainingRecord
from planning import services as planning
from planning.tests.conftest import PIN, fresh, lot_tests
from quality import analyst_dashboard, role_dashboards

pytestmark = pytest.mark.django_db

HOME = reverse("quality:dashboard")
FLOW = reverse("quality:flow")
ANALYST = reverse("quality:analyst_dashboard")
# The ceiling of the analyst's dashboard, whatever the number of records (measured: 38 where no
# method states a holding time; the seeded demonstration laboratory, where one does, and the
# holding-time tests in analytical/tests/test_holding_times.py are held to it too).
MAX_QUERIES = 50


def user_with(django_user_model, name, *roles):
    user = django_user_model.objects.create_user(name)
    user.groups.set([Group.objects.get_or_create(name=role)[0] for role in roles])
    return user


def tab_labels(response):
    html = response.content.decode()
    nav = re.search(r'<nav class="vr-section-tabs".*?</nav>', html, re.S)
    if nav is None:
        return []
    return [unescape(t) for t in re.findall(r'class="nav-link[^"]*"[^>]*>([^<]+)</a>', nav[0])]


def sections(response):
    """[(section title, [(queue label, list url, count)])] as the page shows them."""
    html = response.content.decode()
    found = []
    for title, body in re.findall(
        r'<h2 class="[^"]*" id="section-[a-z-]+-heading">([^<]+)</h2>(.*?)Calculated', html, re.S
    ):
        queues = re.findall(
            r'<a class="vr-queue-label" href="([^"]+)">([^<]+)</a>'
            r'<span class="vr-queue-count"[^>]*>(\d+)<',
            body,
        )
        rows = [(unescape(label), unescape(url), int(n)) for url, label, n in queues]
        found.append((unescape(title), rows))
    return found


def listed(response):
    """The number of rows a list returns over all its pages."""
    for key in ("page_obj", "page"):
        page = response.context.get(key)
        if isinstance(page, Page):
            return page.paginator.count
    if (rows := response.context.get("revisions")) is not None:  # Rule sets: one page
        return len(rows)
    raise AssertionError("the list has no page of rows")


def assert_counts_equal_their_lists(client, response):
    """Every queue's count is the number of rows of the list it links to, opened now."""
    shown = [queue for _, queues in sections(response) for queue in queues]
    assert shown, "the dashboard shows no queue"
    for label, url, count in shown:
        opened = client.get(url)
        assert opened.status_code == 200, (label, url)
        assert listed(opened) == count, (label, url)
    return shown


CONFORMING = {"identity": "1.00", "water": "0.20"}


def check_seeded_dashboards(client, people):
    """On the demonstration laboratory (tests/test_demo_laboratory.py): demo_analyst lands on the
    analyst tab, where every section shows seeded work and each count is the rows of the list it
    opens; demo_quality, who holds no analyst role, is not offered it and opens its own tab."""
    client.force_login(people["analyst"])
    assert client.get(HOME).url == ANALYST
    with CaptureQueriesContext(connection) as captured:
        page = client.get(ANALYST)
    assert len(captured) <= MAX_QUERIES
    shown = sections(page)
    assert len(shown) == 7
    for title, queues in shown:
        assert any(count for _, _, count in queues), f"{title} shows no seeded work"
    assert "Soonest to start" in page.content.decode()  # the seeded holding time
    assert_counts_equal_their_lists(client, page)
    client.force_login(people["quality"])
    quality = reverse("quality:quality_dashboard")
    assert client.get(HOME).url == quality and client.get(ANALYST).status_code == 403
    flow = client.get(FLOW)
    assert tab_labels(flow) == ["Quality", "QC flow"] and "Work in progress" in (
        flow.content.decode()
    )


def submitted(people, test, who="analyst"):
    analytical.record_observation(
        actor=people[who],
        test=test,
        value=Decimal(CONFORMING[test.test_code]),
        raw_reference="NB-DASH p1",
    )
    test = fresh(test)
    analytical.submit_test(
        actor=people[who], test=test, expected_revision=test.revision, reason="Complete"
    )
    return fresh(test)


def returned(people, test):
    analytical.return_test(
        actor=people["reviewer"],
        test=test,
        expected_revision=test.revision,
        reason="Synthetic: the raw-data reference names the wrong page",
    )
    return fresh(test)


def plan(people, tests, **changes):
    planning.plan_tests(
        actor=people["reviewer"], token=planning.selection_token(list(tests)), **changes
    )


# --- The frame: tabs, default and the tab kept -------------------------------------------------


def test_the_home_page_opens_the_analyst_tab_for_analysts_and_qc_flow_for_others(
    client, django_user_model
):
    for roles, expected in (
        (("analyst",), ANALYST),
        (("analyst", "quality"), reverse("quality:quality_dashboard")),  # quality's comes first
        (("quality",), reverse("quality:quality_dashboard")),
        (("reviewer",), reverse("quality:reviewer_dashboard")),
        (("auditor",), FLOW),
        (("admin",), FLOW),
    ):
        client.force_login(user_with(django_user_model, "home-" + "-".join(roles), *roles))
        response = client.get(HOME)
        assert response.status_code == 302 and response.url == expected, roles


def test_an_account_with_no_role_goes_to_account_access(client, django_user_model):
    client.force_login(user_with(django_user_model, "home-none", "unrelated"))
    for url in (HOME, FLOW):
        response = client.get(url)
        assert response.status_code == 302 and response.url == reverse("accounts:access")
    assert client.get(ANALYST).status_code == 403


def test_the_analyst_tab_is_served_only_to_a_holder_of_the_analyst_role(client, django_user_model):
    for role in ("reviewer", "quality", "auditor", "admin"):
        client.force_login(user_with(django_user_model, f"tab-{role}", role))
        assert client.get(ANALYST).status_code == 403
        flow = client.get(FLOW)
        assert flow.status_code == 200
        if role not in ("reviewer", "quality"):  # each has a dashboard of its own
            assert tab_labels(flow) == []  # one tab is no choice
    client.force_login(user_with(django_user_model, "tab-analyst", "analyst"))
    page = client.get(ANALYST)
    assert page.status_code == 200
    assert '<h1 class="vr-page-title">Analyst dashboard</h1>' in page.content.decode()
    assert tab_labels(page) == ["Analyst", "QC flow"]
    assert tab_labels(client.get(FLOW)) == ["Analyst", "QC flow"]
    # The sidebar marks Dashboard on every tab.
    for response in (page, client.get(FLOW)):
        current = re.findall(
            r'aria-current="page">(?:(?!</a>).)*data-label="([^"]+)"',
            response.content.decode(),
            re.S,
        )
        assert current == ["Dashboard"]


def test_the_tab_chosen_is_kept_while_it_is_still_offered(client, django_user_model):
    user = user_with(django_user_model, "tab-keeper", "analyst")
    client.force_login(user)
    assert client.get(HOME).url == ANALYST
    page = client.get(ANALYST).content.decode()
    assert f'href="{HOME}?tab=analyst"' in page and f'href="{HOME}?tab=flow"' in page
    client.get(FLOW)  # opened by a link, not chosen with a tab: not kept
    assert not UserPreference.objects.filter(user=user, key="home.tab").exists()
    assert client.get(HOME).url == ANALYST
    assert client.get(HOME + "?tab=flow").url == FLOW  # the QC flow tab
    assert UserPreference.objects.get(user=user, key="home.tab").value == "flow"
    assert client.get(HOME).url == FLOW
    assert client.get(HOME + "?tab=analyst").url == ANALYST
    assert client.get(HOME + "?tab=auditor").url == ANALYST  # not offered: the tab kept
    assert client.get(HOME).url == ANALYST
    # A tab no longer offered is not opened: the analyst role is removed.
    client.get(HOME + "?tab=flow")
    user.groups.set([Group.objects.get_or_create(name="auditor")[0]])
    assert client.get(HOME + "?tab=analyst").url == FLOW


def test_without_a_choice_or_on_a_shared_account_no_tab_is_kept(client, django_user_model):
    auditor = user_with(django_user_model, "tab-single", "auditor")
    client.force_login(auditor)
    assert client.get(HOME + "?tab=flow").url == FLOW  # one tab is no choice
    shared = user_with(django_user_model, "tab-shared", "analyst")
    shared.credentials_locked = True  # a published demonstration account
    shared.save()
    client.force_login(shared)
    assert client.get(HOME + "?tab=flow").url == FLOW
    assert client.get(HOME).url == ANALYST  # every visitor starts from the same tab
    assert not UserPreference.objects.filter(key="home.tab").exists()


def test_a_tab_that_cannot_be_kept_still_opens(client, django_user_model):
    from core import preferences
    from whatsnew import catalogue

    user = user_with(django_user_model, "tab-full", "analyst")
    newest = catalogue.changelog.newest_id(catalogue.load()[0])  # What's new is read already
    UserPreference.objects.bulk_create(
        [
            UserPreference(user=user, key=catalogue.SEEN_KEY, value=newest),
            *(
                UserPreference(user=user, key=f"page:synthetic:{n}", value={"per_page": 25})
                for n in range(preferences.MAX_PREFERENCES - 1)
            ),
        ]
    )
    client.force_login(user)
    assert client.get(HOME + "?tab=flow").url == FLOW
    assert client.get(FLOW).status_code == 200
    assert not UserPreference.objects.filter(user=user, key="home.tab").exists()
    assert client.get(HOME).url == ANALYST


def test_the_kept_tab_is_a_server_setting_and_a_known_tab():
    from core import preferences

    assert preferences.HOME_TABS == role_dashboards.TAB_KEYS
    assert preferences.clean("home.tab", "analyst") == "analyst"
    assert preferences.clean("home.tab", "builder") is None
    assert "home.tab" not in preferences.CLIENT_SETTINGS  # the browser cannot write it


# --- Sections -------------------------------------------------------------------------------


def test_sections_come_in_order_and_a_queue_at_zero_says_so(client, people):
    assert len(analyst_dashboard.SECTIONS) <= role_dashboards.MAX_SECTIONS
    kinds = [s.kind for s in analyst_dashboard.SECTIONS]
    assert kinds == sorted(kinds, key=role_dashboards.KIND_ORDER.index)
    client.force_login(people["analyst"])
    page = client.get(ANALYST)
    body = page.content.decode()
    assert [title for title, _ in sections(page)] == [
        "My tests",
        "Not assigned",
        "Returned for correction",
        "Lots to sample and samples without tests",
        "Holding times",
        "Scheduled samples",
        "My training and qualifications",
    ]
    assert body.count("Calculated <time") == 7
    for empty in (
        "No open test is assigned to you.",
        "Every open test has an analyst.",
        "No test is returned to you for correction.",
        "No lot waits to be sampled.",
        "No test&#x27;s holding time ends within 24 hours.",
        "No stability pull is overdue.",
        "No monitoring sample is due now or missed.",
        "No training record waits for your acknowledgement.",
        "None of your qualifications expires within 30 days.",
    ):
        assert empty in body, empty
    assert_counts_equal_their_lists(client, page)


def test_my_tests_and_not_assigned_count_open_tests_by_their_due_date(client, people):
    today = timezone.localdate()
    first = lot_tests(people, "SYN-DASH-A", codes=("identity", "water", "assay"))
    second = lot_tests(people, "SYN-DASH-B", codes=("identity", "water"))
    plan(people, [first["identity"]], due_on=today - timedelta(days=2), analyst=people["analyst"])
    plan(people, [first["water"]], due_on=today, analyst=people["analyst"])
    plan(people, [first["assay"]], due_on=today + timedelta(days=3), analyst=people["analyst2"])
    # Submitted: awaiting review, no longer the analyst's to pick up.
    submitted(people, fresh(first["water"]))
    plan(people, [second["identity"]], due_on=today - timedelta(days=1))
    client.force_login(people["analyst"])
    page = client.get(ANALYST)
    shown = dict(sections(page))
    assert [(label, n) for label, _, n in shown["My tests"]] == [("Open tests assigned to me", 1)]
    assert [(label, n) for label, _, n in shown["Not assigned"]] == [
        ("Open tests with no analyst", 2)
    ]
    body = page.content.decode()
    assert "1 overdue" in body and "Oldest due" in body
    assert (today - timedelta(days=2)).isoformat() in body
    assert_counts_equal_their_lists(client, page)


def test_a_returned_test_is_returned_to_its_analyst_and_to_who_submitted_it(client, people):
    tests = lot_tests(people, "SYN-DASH-R", codes=("identity", "water"))
    back = returned(people, submitted(people, tests["identity"]))
    plan(people, [back], analyst=people["analyst2"])
    # Submitted by analyst2 and returned, assigned to nobody.
    other = returned(people, submitted(people, tests["water"], who="analyst2"))

    def returned_to(user):
        client.force_login(user)
        page = client.get(ANALYST)
        assert_counts_equal_their_lists(client, page)
        listed_tests = client.get(reverse("analytical:test_list") + "?state=returned")
        return {t.pk for t in listed_tests.context["page_obj"]}, page

    found, page = returned_to(people["analyst"])  # submitted it before the return
    assert found == {back.pk}
    assert "Oldest return" in page.content.decode()
    assert returned_to(people["analyst2"])[0] == {back.pk, other.pk}  # assigned, and submitted
    assert returned_to(people["planner_analyst"])[0] == set()
    # Submitted again: no longer returned to anyone.
    analytical.submit_test(
        actor=people["analyst2"], test=back, expected_revision=back.revision, reason="Corrected"
    )
    assert returned_to(people["analyst"])[0] == set()
    assert returned_to(people["analyst2"])[0] == {other.pk}


@pytest.mark.django_db(transaction=True)
def test_my_training_and_qualifications_and_the_mine_filters(client, people):
    today = timezone.localdate()
    for trainee in ("analyst", "analyst2"):
        laboratory.record_training(
            actor=people["quality"],
            trainee=people[trainee],
            activity="SYN-IR",
            kind=TrainingRecord.Kind.READ,
            document_ref="SOP-SYN-1",
            trainer="Synthetic Trainer",
            completed_on=today - timedelta(days=3),
            outcome=TrainingRecord.Outcome.COMPLETED,
            reason="Synthetic training",
        )
    for person, days in (("analyst", 20), ("analyst", 200), ("analyst2", 10)):
        qualification = laboratory.record_qualification(
            actor=people["reviewer"],
            user=people[person],
            activity=f"SYN-IR-{days}",
            evidence_ref="SYN-EV-1",
            valid_from=today - timedelta(days=30),
            valid_until=today + timedelta(days=days),
            reason="Synthetic evidence",
        )
        laboratory.approve_qualification(
            actor=people["quality"],
            pin=PIN,
            qualification=qualification,
            expected_revision=qualification.revision,
            reason="Synthetic approval",
        )
    assert Qualification.objects.filter(state="approved").count() == 3
    client.force_login(people["analyst"])
    page = client.get(ANALYST)
    shown = dict(sections(page))
    assert [(label, n) for label, _, n in shown["My training and qualifications"]] == [
        ("Training awaiting my acknowledgement", 1),
        ("My qualifications expiring within 30 days", 1),
    ]
    assert_counts_equal_their_lists(client, page)
    everyone = client.get(reverse("laboratory:training_list") + "?status=recorded")
    assert listed(everyone) == 2


def test_a_section_that_fails_says_so_and_the_others_still_show(client, people, monkeypatch):
    def broken(user, today, now):
        from analytical.models import AnalyticalTest

        AnalyticalTest.objects.raw("select no_such_column from analytical_analyticaltest")[0]

    failing = analyst_dashboard.SECTIONS[1]
    monkeypatch.setattr(
        analyst_dashboard,
        "SECTIONS",
        tuple(
            role_dashboards.Section(**{**s.__dict__, "build": broken}) if s is failing else s
            for s in analyst_dashboard.SECTIONS
        ),
    )
    client.force_login(people["analyst"])
    page = client.get(ANALYST)
    assert page.status_code == 200
    body = page.content.decode()
    assert body.count("This section could not be calculated") == 1
    assert len(sections(page)) == 7
    assert dict(sections(page))["Returned for correction"]  # calculated after the rollback


def test_a_section_of_a_module_not_installed_is_left_out(client, people, monkeypatch):
    from django.apps import apps

    installed = apps.is_installed
    monkeypatch.setattr(apps, "is_installed", lambda name: name != "stability" and installed(name))
    client.force_login(people["analyst"])
    titles = [title for title, _ in sections(client.get(ANALYST))]
    assert "Scheduled samples" not in titles and len(titles) == 6


def test_the_cost_does_not_grow_with_the_number_of_records(client, people):
    client.force_login(people["analyst"])
    client.get(ANALYST)  # the first request also keeps the tab with the preferences

    def measured(lots):
        start = len(planning.open_work())
        for n in range(lots):
            tests = lot_tests(people, f"SYN-DASH-Q{start}-{n}", codes=("identity", "water"))
            plan(people, tests.values(), analyst=people["analyst"])
            returned(people, submitted(people, fresh(tests["identity"])))
        with CaptureQueriesContext(connection) as captured:
            assert client.get(ANALYST).status_code == 200
        return len(captured)

    few, many = measured(1), measured(10)  # 2 tests, then 22
    assert few == many <= MAX_QUERIES


def test_reminders_within_today_list_what_is_due_today_or_overdue(client, people):
    client.force_login(people["analyst"])
    response = client.get(reverse("planning:reminders") + "?kind=sampling&within=0")
    assert response.status_code == 200
    assert response.context["within"] == 0
    assert response.context["until"] == timezone.localdate()
    default = client.get(reverse("planning:reminders") + "?within=")
    assert default.context["within"] == 30
