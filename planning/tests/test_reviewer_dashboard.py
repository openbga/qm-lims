"""The reviewer's dashboard (quality/reviewer_dashboard.py) and the attention thresholds it reads
(planning.Threshold), kept beside the turnaround targets they are set with: who is offered the
tab, the sections in order, each count equal to the rows of the list it opens, a test whose data
the reviewer recorded counted under Not mine to sign and nowhere else, the part waiting longer
than the threshold, and the thresholds' changes (quality only, with a reason, never in place)."""

import re
from dataclasses import replace
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, connection, transaction
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from analytical import services as analytical
from analytical.models import AnalyticalTest
from core.models import AuditEvent
from planning import services as planning
from planning.models import Threshold, Waiting
from planning.tests.conftest import fresh, lot_tests
from planning.tests.test_analyst_dashboard import (
    ANALYST,
    HOME,
    assert_counts_equal_their_lists,
    sections,
    tab_labels,
    user_with,
)
from quality import reviewer_dashboard, role_dashboards
from tests.test_supplier_certificates import certify
from tests.test_supplier_reliance import build_reliance_world, fully_stated, propose, qualify

pytestmark = pytest.mark.django_db

REVIEWER = reverse("quality:reviewer_dashboard")
TARGETS = reverse("planning:targets")
CHANGE = reverse("planning:thresholds_change")
# The ceiling of the reviewer's dashboard with a few records in each queue (measured: 62).
MAX_QUERIES = 90
TITLES = [
    "Tests to review",
    "Monitoring samples and isolates",
    "Stability pulls",
    "Supplier results",
    "Laboratory records to accept",
    "Waiting too long",
    "Not mine to sign",
]


def submitted(people, test, who="analyst", value="1.00"):
    analytical.record_observation(
        actor=people[who], test=test, value=Decimal(value), raw_reference="NB-REV p1"
    )
    test = fresh(test)
    analytical.submit_test(
        actor=people[who], test=test, expected_revision=test.revision, reason="Complete"
    )
    return fresh(test)


def queue_counts(response):
    return {label: count for _, queues in sections(response) for label, _, count in queues if label}


def set_review_threshold(people, days, reason="Synthetic: the review procedure"):
    planning.set_thresholds(
        actor=people["quality"],
        days={**dict.fromkeys(Waiting.values), Waiting.REVIEW: days},
        expected={q: (t.pk if t else None) for q, t in planning.current_thresholds().items()},
        reason=reason,
    )


@pytest.fixture
def awaiting(people):
    """Two tests submitted by the analyst, and one whose data planner_analyst (analyst and
    reviewer) recorded."""
    first = lot_tests(people, number="SYN-REV-1")
    second = lot_tests(people, number="SYN-REV-2")
    return {
        "identity": submitted(people, first["identity"]),
        "water": submitted(people, first["water"], value="0.20"),
        "own": submitted(people, second["identity"], who="planner_analyst"),
    }


# --- The tab ----------------------------------------------------------------------------------


def test_the_home_page_opens_the_reviewer_tab_first_for_reviewers(client, django_user_model):
    for roles, expected in (
        (("reviewer",), REVIEWER),
        (("analyst", "reviewer"), REVIEWER),  # the reviewer's tab comes before the analyst's
        (("analyst",), ANALYST),
        (("quality",), reverse("quality:quality_dashboard")),
        (("quality", "reviewer"), reverse("quality:quality_dashboard")),  # quality's comes first
        (("auditor",), reverse("quality:auditor_dashboard")),
    ):
        client.force_login(user_with(django_user_model, "rhome-" + "-".join(roles), *roles))
        response = client.get(HOME)
        assert response.status_code == 302 and response.url == expected, roles


def test_the_reviewer_tab_is_served_only_to_a_holder_of_the_reviewer_role(
    client, django_user_model
):
    for role in ("analyst", "quality", "auditor", "admin"):
        client.force_login(user_with(django_user_model, f"rtab-{role}", role))
        assert client.get(REVIEWER).status_code == 403
    client.force_login(user_with(django_user_model, "rtab-reviewer", "reviewer"))
    page = client.get(REVIEWER)
    assert page.status_code == 200
    assert '<h1 class="vr-page-title">Reviewer dashboard</h1>' in page.content.decode()
    assert tab_labels(page) == ["Reviewer", "QC flow"]
    assert "New material lot" not in page.content.decode()  # receiving is the analyst's
    client.force_login(user_with(django_user_model, "rtab-both", "analyst", "reviewer"))
    assert tab_labels(client.get(REVIEWER)) == ["Reviewer", "Analyst", "QC flow"]


def test_the_sections_come_in_order_and_fit_the_frame():
    assert [s.title for s in reviewer_dashboard.SECTIONS] == TITLES
    assert len(reviewer_dashboard.SECTIONS) <= role_dashboards.MAX_SECTIONS
    kinds = [s.kind for s in reviewer_dashboard.SECTIONS]
    assert kinds == sorted(kinds, key=role_dashboards.KIND_ORDER.index)


# --- Queues -----------------------------------------------------------------------------------


def test_supplier_results_are_empty_with_a_review_threshold_and_no_proposals(client, people):
    set_review_threshold(people, 3)
    client.force_login(people["reviewer"])

    page = client.get(REVIEWER)
    html = page.content.decode()
    assert "No supplier result awaits your acceptance." in html
    assert "Not calculated" not in html
    assert queue_counts(page)["Lots with supplier results awaiting my acceptance"] == 0
    assert_counts_equal_their_lists(client, page)


@pytest.mark.django_db(transaction=True)
def test_supplier_results_age_an_eligible_proposal_and_exclude_its_author(
    client, django_user_model, settings, monkeypatch
):
    settings.ANALYTICAL_REQUIREMENT_PROVIDER = "config.integrations.CatalogRequirementProvider"
    settings.ANALYTICAL_BENCH = "config.integrations.LaboratoryBench"
    world = build_reliance_world(django_user_model)
    people = world["people"]
    people["analyst"].groups.add(people["reviewer"].groups.get(name="reviewer"))
    qualify(world)
    proposal = propose(world, certify(world, fully_stated()))
    set_review_threshold(people, 3)
    later = proposal.proposed_at + timedelta(days=9)
    monkeypatch.setattr(timezone, "now", lambda: later)

    client.force_login(people["reviewer"])
    page = client.get(REVIEWER)
    html = page.content.decode()
    assert "Not calculated" not in html
    supplier = html.split('id="section-supplier-heading"')[1].split("Calculated")[0]
    assert "1 waiting over 3 days" in supplier
    assert "Oldest proposal" in supplier
    assert timezone.localtime(proposal.proposed_at).isoformat() in supplier
    waiting = html.split('id="section-waiting-heading"')[1].split("Calculated")[0]
    assert re.search(r"Waiting longer than 3 days</span><span[^>]*>1<", waiting)
    [(_, url, count)] = dict(sections(page))["Supplier results"]
    assert count == 1
    assert list(client.get(url).context["page_obj"]) == [world["lot"]]

    client.force_login(people["analyst"])
    page = client.get(REVIEWER)
    html = page.content.decode()
    assert "No supplier result awaits your acceptance." in html
    assert "Not calculated" not in html
    [(_, url, count)] = dict(sections(page))["Supplier results"]
    assert count == client.get(url).context["page_obj"].paginator.count == 0


def test_a_test_whose_data_i_recorded_is_not_mine_to_sign_on_the_dashboard_and_the_list(
    client, people, awaiting
):
    client.force_login(people["planner_analyst"])
    page = client.get(REVIEWER)
    counts = queue_counts(page)
    assert counts["Tests awaiting my review"] == 2
    assert counts["Tests awaiting review whose data I recorded"] == 1
    assert_counts_equal_their_lists(client, page)
    mine = client.get(reverse("analytical:test_list") + "?state=to_review")
    shown = {t.pk for t in mine.context["page_obj"]}
    assert awaiting["own"].pk not in shown
    assert shown == {awaiting["identity"].pk, awaiting["water"].pk}
    not_mine = client.get(reverse("analytical:test_list") + "?state=review_mine")
    assert [t.pk for t in not_mine.context["page_obj"]] == [awaiting["own"].pk]
    # Another reviewer takes all three, and has nothing in Not mine to sign.
    client.force_login(people["reviewer"])
    page = client.get(REVIEWER)
    counts = queue_counts(page)
    assert counts["Tests awaiting my review"] == 3
    assert counts["Tests awaiting review whose data I recorded"] == 0
    assert_counts_equal_their_lists(client, page)


def test_the_tests_queue_shows_the_parts_out_of_specification_overdue_and_due_today(
    client, people, awaiting
):
    today = timezone.localdate()
    planning.plan_tests(
        actor=people["reviewer"],
        token=planning.selection_token([awaiting["identity"]]),
        due_on=today - timedelta(days=1),
    )
    planning.plan_tests(
        actor=people["reviewer"],
        token=planning.selection_token([awaiting["water"]]),
        due_on=today,
    )
    failing = lot_tests(people, number="SYN-REV-OOS")["water"]
    failing = submitted(people, failing, value="9.90")  # beyond the synthetic water limit
    assert failing.conforms is False
    client.force_login(people["reviewer"])
    html = client.get(REVIEWER).content.decode()
    tests_section = html.split('id="section-tests-heading"')[1].split("Calculated")[0]
    for text in ("1 out of specification", "1 overdue", "1 due today", "Oldest submission"):
        assert text in tests_section, text


def test_a_supplier_query_that_fails_says_so_and_the_others_still_show(client, people, monkeypatch):
    def broken(user):
        with connection.cursor() as cursor:
            cursor.execute("SELECT 1 / 0")

    source = reviewer_dashboard.SOURCES["supplier"]
    monkeypatch.setitem(
        reviewer_dashboard.SOURCES,
        "supplier",
        replace(source, rows=broken),
    )
    set_review_threshold(people, 3)
    client.force_login(people["reviewer"])
    page = client.get(REVIEWER)
    html = page.content.decode()
    assert {s.section.key for s in page.context["sections"] if s.failed} == {"supplier", "waiting"}
    assert html.count("Not calculated") == 2
    assert "No supplier result awaits your acceptance." not in html
    counts = queue_counts(page)
    assert counts["Tests awaiting my review"] == 0
    assert counts["Tests awaiting review whose data I recorded"] == 0


def test_the_cost_does_not_grow_with_the_tests_waiting(client, people, awaiting):
    client.force_login(people["reviewer"])
    client.get(REVIEWER)  # the first visit keeps What's new as read
    with CaptureQueriesContext(connection) as few:
        client.get(REVIEWER)
    for n in range(3):
        for test in lot_tests(people, number=f"SYN-REV-MORE-{n}").values():
            submitted(people, test, value="1.00" if test.test_code == "identity" else "0.20")
    with CaptureQueriesContext(connection) as more:
        page = client.get(REVIEWER)
    assert queue_counts(page)["Tests awaiting my review"] == 9
    assert len(more) == len(few) and len(more) <= MAX_QUERIES


def test_each_queue_is_built_once_per_page(client, people, awaiting, monkeypatch):
    built = []
    for key, source in list(reviewer_dashboard.SOURCES.items()):

        def counted(user, source=source):
            built.append(source.key)
            return source.rows(user)

        monkeypatch.setitem(reviewer_dashboard.SOURCES, key, replace(source, rows=counted))
    client.force_login(people["reviewer"])
    client.get(REVIEWER)
    assert sorted(built) == sorted(reviewer_dashboard.SOURCES)


def test_counts_equal_their_lists_for_a_reviewer_without_the_method_qualification(
    client, people, awaiting, monkeypatch
):
    """The identity tests' method version asks for qualified reviewers; nobody holds the
    qualification, so they are left out of the count and of the list alike."""
    from config.integrations import LaboratoryReviewers

    monkeypatch.setattr(
        LaboratoryReviewers,
        "asks",
        lambda self, *, method_code, method_revision: method_code == "SYN-IR",
    )
    client.force_login(people["reviewer"])
    page = client.get(REVIEWER)
    assert queue_counts(page)["Tests awaiting my review"] == 1  # the water test only
    assert_counts_equal_their_lists(client, page)


def test_the_oldest_items_join_only_what_their_labels_read(people, awaiting):
    """Waiting too long names its five oldest items per queue: a source without related fields
    reads its own rows and joins nothing more (select_related() without fields would follow
    every non-null foreign key); a source with them joins exactly those."""
    reviewer = people["reviewer"]
    sources = reviewer_dashboard.installed(reviewer_dashboard.SOURCES)
    plain = {s.key for s in sources if not s.related}
    assert plain >= {"tests", "test-isolates", "supplier", "reagents"}

    def paths(tree, above=""):
        for name, below in tree.items():
            yield above + name
            yield from paths(below, above + name + "__")

    for source in sources:
        oldest = reviewer_dashboard.oldest_rows(source, reviewer)
        if source.related:
            asked = {
                "__".join(path.split("__")[: n + 1])
                for path in source.related
                for n in range(path.count("__") + 1)
            }
            assert set(paths(oldest.query.select_related)) == asked, source.key
        else:
            rows = reviewer_dashboard.rows_of(source, reviewer)
            base = rows.order_by("waiting_since", "pk")[: reviewer_dashboard.OLDEST]
            assert oldest.query.select_related is False, source.key
            if base.query.is_empty():
                assert oldest.query.is_empty(), source.key
            else:
                assert str(oldest.query) == str(base.query), source.key
    # The tests queue has rows here; following every foreign key would have widened its query.
    tests = reviewer_dashboard.SOURCES["tests"]
    rows = reviewer_dashboard.rows_of(tests, reviewer)
    assert str(rows.select_related().query).count(" JOIN ") > str(rows.query).count(" JOIN ")
    assert len(reviewer_dashboard.oldest_rows(tests, reviewer)) == 3


# --- Waiting too long and the thresholds ------------------------------------------------------


def age(test, days):
    """Submitted ``days`` calendar days ago (the submission is what a review waits from)."""
    with connection.cursor() as cursor:
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")  # no deferred events pending
        cursor.execute("ALTER TABLE analytical_analyticaltest DISABLE TRIGGER USER")
        AnalyticalTest.objects.filter(pk=test.pk).update(
            evaluated_at=timezone.now() - timedelta(days=days)
        )
        cursor.execute("ALTER TABLE analytical_analyticaltest ENABLE TRIGGER USER")


def test_without_a_threshold_only_ages_are_shown(client, people, awaiting):
    age(awaiting["identity"], 9)
    client.force_login(people["reviewer"])
    html = client.get(REVIEWER).content.decode()
    waiting = html.split('id="section-waiting-heading"')[1].split("Calculated")[0]
    assert "No attention threshold for review is set" in waiting
    assert "Waiting 9 days" in waiting
    assert "waiting over" not in html
    # The oldest comes first in the five oldest.
    assert waiting.index("Waiting 9 days") < waiting.index("Waiting since today")


def test_with_a_threshold_each_queue_counts_the_part_waiting_too_long(client, people, awaiting):
    age(awaiting["identity"], 9)
    age(awaiting["water"], 3)  # three days: not more than the threshold
    set_review_threshold(people, 3)
    client.force_login(people["reviewer"])
    page = client.get(REVIEWER)
    html = page.content.decode()
    tests_section = html.split('id="section-tests-heading"')[1].split("Calculated")[0]
    assert "1 waiting over 3 days" in tests_section
    waiting = html.split('id="section-waiting-heading"')[1].split("Calculated")[0]
    assert re.search(r"Waiting longer than 3 days</span><span[^>]*>1<", waiting)
    assert_counts_equal_their_lists(client, page)


def test_thresholds_are_set_by_quality_with_a_reason_and_never_changed_in_place(people):
    with pytest.raises(PermissionDenied):
        planning.set_thresholds(
            actor=people["reviewer"],
            days={Waiting.REVIEW: 5},
            expected=dict.fromkeys(Waiting.values),
            reason="Synthetic",
        )
    with pytest.raises(ValidationError, match="reason"):
        set_review_threshold(people, 5, reason=" ")
    set_review_threshold(people, 5)
    first = Threshold.objects.get()
    event = AuditEvent.objects.get(action="attention_threshold.set")
    assert event.before == {"queue": "review", "days": None}
    assert event.after == {"queue": "review", "days": 5}
    assert event.actor_id == people["quality"].pk
    with pytest.raises(ValidationError, match="Nothing changed"):
        set_review_threshold(people, 5)
    with pytest.raises(ValidationError, match="changed after this page was opened"):
        planning.set_thresholds(
            actor=people["quality"],
            days={Waiting.REVIEW: 7},
            expected=dict.fromkeys(Waiting.values),  # the page showed no threshold
            reason="Synthetic",
        )
    set_review_threshold(people, None)  # no threshold from now on
    assert planning.threshold_days(Waiting.REVIEW) is None
    assert Threshold.objects.count() == 2
    for change in (
        lambda: Threshold.objects.filter(pk=first.pk).update(days=9),
        lambda: Threshold.objects.filter(pk=first.pk).delete(),
    ):
        with pytest.raises(DatabaseError, match="append-only"), transaction.atomic():
            change()


def test_the_thresholds_page_shows_them_and_only_quality_changes_them(client, people):
    client.force_login(people["reviewer"])
    page = client.get(TARGETS)
    html = page.content.decode()
    assert "Attention thresholds in force" in html and "No threshold set yet" in html
    assert CHANGE not in html
    assert client.get(CHANGE).status_code == 403
    assert client.post(CHANGE, {"review": "4", "reason": "x"}).status_code == 403
    client.force_login(people["quality"])
    form = client.get(CHANGE).context["form"]
    data = {"expected": form.initial["expected"], "review": "4", "reason": "Synthetic SOP-REV"}
    response = client.post(CHANGE, data)
    assert response.status_code == 302 and response.url == TARGETS
    assert planning.threshold_days(Waiting.REVIEW) == 4
    html = client.get(TARGETS).content.decode()
    assert "Synthetic SOP-REV" in html and CHANGE in html
    # The same page again, now stale: refused, nothing added.
    response = client.post(CHANGE, {**data, "review": "6"})
    assert response.status_code == 422 and "changed after this page was opened" in (
        response.content.decode()
    )
    assert Threshold.objects.count() == 1


def test_the_threshold_history_pages_apart_from_the_target_history(client, people):
    """More changes of each than one page holds: each history has its own pager and rows per
    page (?thresholds-page=, ?thresholds-per_page=), and moving one leaves the other where it
    is."""
    from planning.tests.test_services import targets

    for n in range(26):
        set_review_threshold(people, n + 1)
        targets(people, lot=n + 1)
    client.force_login(people["reviewer"])
    page = client.get(TARGETS)
    thresholds, changes = page.context["threshold_history"], page.context["page_obj"]
    assert (thresholds.number, thresholds.paginator.num_pages, len(thresholds)) == (1, 2, 25)
    assert (changes.number, changes.paginator.num_pages, len(changes)) == (1, 2, 25)
    html = page.content.decode()
    assert html.count('aria-label="Threshold changes pages"') == 1
    assert html.count('aria-label="Changes pages"') == 1
    assert 'href="?thresholds-page=2"' in html and 'href="?page=2"' in html
    assert 'name="thresholds-per_page"' in html and 'name="per_page"' in html

    page = client.get(TARGETS, {"thresholds-page": 2, "page": 1})
    thresholds, changes = page.context["threshold_history"], page.context["page_obj"]
    assert (thresholds.number, len(thresholds), changes.number) == (2, 1, 1)
    assert thresholds[0].days == 1  # the first threshold set, oldest last
    html = page.content.decode()
    # The target pager keeps the threshold page, and the reverse.
    assert 'href="?thresholds-page=2&amp;page=2"' in html
    assert 'href="?thresholds-page=1&amp;page=1"' in html

    # Both histories on page 2, and a parameter named lists, which once shadowed QueryDict.lists
    # in the pager's template. Each rows-per-page form keeps the other history's page and every
    # other parameter, not its own page: submitted as it stands, it returns only its own history
    # to page 1.
    page = client.get(TARGETS, {"thresholds-page": 2, "page": 2, "lists": ""})
    assert (page.context["threshold_history"].number, page.context["page_obj"].number) == (2, 2)
    forms = rows_per_page_forms(page.content.decode())
    assert forms == {
        "thresholds-per_page": [("page", "2"), ("lists", "")],
        "per_page": [("thresholds-page", "2"), ("lists", "")],
    }
    for size_key, resized, kept in (
        ("thresholds-per_page", "threshold_history", "page_obj"),
        ("per_page", "page_obj", "threshold_history"),
    ):
        page = client.get(TARGETS, {**dict(forms[size_key]), size_key: 25})
        assert (page.context[resized].number, page.context[kept].number) == (1, 2)

    page = client.get(TARGETS, {"thresholds-per_page": 50, "page": 2})
    thresholds, changes = page.context["threshold_history"], page.context["page_obj"]
    assert (thresholds.paginator.num_pages, len(thresholds)) == (1, 26)
    assert (changes.number, changes.paginator.per_page, len(changes)) == (2, 25, 1)
    page = client.get(TARGETS, {"per_page": 50})
    thresholds, changes = page.context["threshold_history"], page.context["page_obj"]
    assert (thresholds.paginator.per_page, changes.paginator.per_page) == (25, 50)


def rows_per_page_forms(html):
    """Each rows-per-page form on the page, by its select's name: the hidden (name, value) pairs
    that form submits."""
    forms = {}
    for form in re.findall(r"<form[^>]*method=\"get\".*?</form>", html, re.S):
        size = re.search(r'<select name="([^"]*per_page)"', form)
        if size:
            forms[size.group(1)] = re.findall(
                r'<input type="hidden" name="([^"]*)" value="([^"]*)">', form
            )
    return forms


# --- The demonstration ------------------------------------------------------------------------


def check_seeded_reviewer_dashboard(client, people):
    """On the demonstration laboratory (tests/test_demo_laboratory.py): demo_reviewer lands on
    the reviewer tab and sees the seeded tests, pull, monitoring sample, calibration and reagent
    lot, each count the rows of the list it opens; holding only the reviewer role, it recorded
    no test's data."""
    client.force_login(people["reviewer"])
    assert client.get(HOME).url == REVIEWER
    page = client.get(REVIEWER)
    counts = queue_counts(page)
    for label in (
        "Tests awaiting my review",
        "Monitoring samples awaiting my review",
        "Pulls awaiting my acceptance",
        "Calibrations awaiting my acceptance",
        "Reagent lots awaiting my release",
    ):
        assert counts[label] >= 1, label
    assert counts["Tests awaiting review whose data I recorded"] == 0
    assert_counts_equal_their_lists(client, page)
