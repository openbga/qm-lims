"""The quality dashboard (quality/quality_dashboard.py), kept beside the reviewer's and the
analyst's whose frame and attention thresholds it shares: who is offered the tab, the sections in
order, each count equal to the rows of the list it opens, decisions and approvals counted by the
signer's own rules (no author, recorder or editor counts their own record, whatever roles they
hold), the part beyond the quality-assessment and investigation thresholds, a module not
installed, a section that fails and a cost that does not grow with the records."""

import re
from dataclasses import replace
from datetime import timedelta
from html import unescape

import pytest
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from analytical.models import Investigation
from catalog import services as catalog
from core.services import save_rule, set_pin
from laboratory.tests.helpers import PASSWORD
from planning import services as planning
from planning.models import Waiting
from planning.tests.conftest import PIN, lot_tests
from planning.tests.test_analyst_dashboard import (
    ANALYST,
    FLOW,
    HOME,
    assert_counts_equal_their_lists,
    sections,
    tab_labels,
    user_with,
)
from planning.tests.test_reviewer_dashboard import submitted
from quality import quality_dashboard, role_dashboards

pytestmark = pytest.mark.django_db

QUALITY = reverse("quality:quality_dashboard")
REVIEWER = reverse("quality:reviewer_dashboard")
TITLES = [
    "Decisions waiting",
    "Assessments waiting",
    "Approvals waiting for me",
    "Open investigations",
    "Unassigned signals",
    "Dates that block work",
    "Figures",
]
# The ceiling of the quality dashboard with a few records in its queues (measured: see
# test_the_cost_does_not_grow_with_the_records).
MAX_QUERIES = 110


def queue_counts(response):
    """{queue label: count} of every queue the page shows, linked or not (the total of
    Approvals waiting for me opens no list)."""
    html = response.content.decode()
    found = re.findall(
        r'<(?:a|span) class="vr-queue-label"[^>]*>([^<]+)</(?:a|span)>'
        r'<span class="vr-queue-count"[^>]*>(\d+)<',
        html,
    )
    return {unescape(label): int(n) for label, n in found}


def assert_calculated(page, keys=None):
    """Every section (or those of ``keys``) is on the page and calculated: a section that
    failed shows "Not calculated" and its queues vanish, which a count-to-list check alone
    would not notice."""
    html = page.content.decode()
    for key in keys or [s.key for s in quality_dashboard.SECTIONS]:
        assert f'id="section-{key}-heading"' in html, key
        part = html.split(f'id="section-{key}-heading"')[1].split('id="section-')[0]
        assert "Not calculated" not in part, key


def section(html, key):
    return html.split(f'id="section-{key}-heading"')[1].split("Calculated")[0]


def set_threshold(people, kind, days, reason="Synthetic: the quality procedure"):
    current = planning.current_thresholds()
    planning.set_thresholds(
        actor=people["quality"],
        days={**{q: (t.days if t else None) for q, t in current.items()}, kind: days},
        expected={q: (t.pk if t else None) for q, t in current.items()},
        reason=reason,
    )


def quality_author(django_user_model, name="qd-author"):
    """A person holding quality, analyst and reviewer, with a signature PIN."""
    user = user_with(django_user_model, name, "quality", "analyst", "reviewer")
    user.set_password(PASSWORD)
    user.save()
    set_pin(actor=user, pin=PIN, password=PASSWORD)
    return user


def drafts(author, n=1, prefix="qd"):
    """``n`` draft rule sets and ``n`` draft specification versions by ``author``."""
    now = timezone.now()
    for i in range(n):
        save_rule(
            actor=author,
            code=f"{prefix}-rules-{i}",
            segment="chemical",
            policy={
                "required_tests": ["identity"],
                "review_meaning": "reviewed",
                "disposition_meaning": "approved",
            },
            effective_from=now,
            effective_until=now + timedelta(days=365),
            reason="Synthetic draft",
        )
        material = catalog.create_material(
            actor=author,
            code=f"{prefix}-material-{i}",
            name="Synthetic material",
            kind="raw_material",
            reason="Synthetic master data",
        )
        catalog.create_specification(
            actor=author,
            code=f"{prefix}-spec-{i}",
            title="Synthetic specification",
            material=material,
            stage="incoming",
            scope="general",
            basis="Synthetic limits",
            effective_from=now,
            effective_until=now + timedelta(days=365),
            reason="Synthetic draft",
        )


def out_of_specification(people, number):
    """A submitted failing water test: it opens a phase I investigation."""
    failing = submitted(people, lot_tests(people, number=number)["water"], value="9.90")
    assert failing.conforms is False
    return Investigation.objects.get(test=failing)


def opened_days_ago(investigation, days):
    with connection.cursor() as cursor:
        cursor.execute("SET CONSTRAINTS ALL IMMEDIATE")
        cursor.execute("ALTER TABLE analytical_investigation DISABLE TRIGGER USER")
        Investigation.objects.filter(pk=investigation.pk).update(
            opened_at=timezone.now() - timedelta(days=days)
        )
        cursor.execute("ALTER TABLE analytical_investigation ENABLE TRIGGER USER")


# --- The tab ----------------------------------------------------------------------------------


def test_the_home_page_opens_the_quality_tab_first_for_quality(client, django_user_model):
    for roles, expected in (
        (("quality",), QUALITY),
        (("quality", "reviewer", "analyst"), QUALITY),
        (("reviewer",), REVIEWER),
        (("analyst",), ANALYST),
        (("auditor",), reverse("quality:auditor_dashboard")),
        (("admin",), reverse("quality:admin_dashboard")),
    ):
        client.force_login(user_with(django_user_model, "qhome-" + "-".join(roles), *roles))
        response = client.get(HOME)
        assert response.status_code == 302 and response.url == expected, roles


def test_the_quality_tab_is_served_only_to_a_holder_of_the_quality_role(client, django_user_model):
    for role in ("analyst", "reviewer", "auditor", "admin"):
        client.force_login(user_with(django_user_model, f"qtab-{role}", role))
        assert client.get(QUALITY).status_code == 403
        assert "Quality" not in tab_labels(client.get(FLOW))
    client.force_login(user_with(django_user_model, "qtab-quality", "quality"))
    page = client.get(QUALITY)
    assert page.status_code == 200
    html = page.content.decode()
    assert '<h1 class="vr-page-title">Quality dashboard</h1>' in html
    assert tab_labels(page) == ["Quality", "QC flow"]
    assert "New material lot" not in html  # receiving is the analyst's
    # The sidebar marks Dashboard on this tab too.
    current = re.findall(r'aria-current="page">(?:(?!</a>).)*data-label="([^"]+)"', html, re.S)
    assert current == ["Dashboard"]
    client.force_login(user_with(django_user_model, "qtab-all", "quality", "reviewer", "analyst"))
    assert tab_labels(client.get(QUALITY)) == ["Quality", "Reviewer", "Analyst", "QC flow"]


def test_the_sections_come_in_order_and_fit_the_frame(client, people):
    assert [s.title for s in quality_dashboard.SECTIONS] == TITLES
    assert len(quality_dashboard.SECTIONS) <= role_dashboards.MAX_SECTIONS
    kinds = [s.kind for s in quality_dashboard.SECTIONS]
    assert kinds == sorted(kinds, key=role_dashboards.KIND_ORDER.index)
    client.force_login(people["quality"])
    page = client.get(QUALITY)
    assert [title for title, _ in sections(page)] == TITLES
    assert "Not calculated" not in page.content.decode()  # every section works when empty


# --- Approvals ----------------------------------------------------------------------------------


def test_my_own_drafts_never_wait_for_my_approval_whatever_roles_i_hold(
    client, people, django_user_model
):
    author = quality_author(django_user_model)
    drafts(author)
    client.force_login(author)
    page = client.get(QUALITY)
    counts = queue_counts(page)
    assert counts["Awaiting my approval"] == 0
    assert "Rule sets" not in counts and "Specifications" not in counts
    assert "Nothing awaits your approval." in section(page.content.decode(), "approvals")
    assert_calculated(page)
    assert_counts_equal_their_lists(client, page)
    # Another quality person has both kinds to approve, each opening its list.
    client.force_login(people["quality"])
    page = client.get(QUALITY)
    counts = queue_counts(page)
    assert counts["Awaiting my approval"] == 2
    assert counts["Rule sets"] == 1 and counts["Specifications"] == 1
    html = section(page.content.decode(), "approvals")
    assert f'href="{reverse("core:rules")}?status=mine"' in html
    assert f'href="{reverse("catalog:specifications")}?status=mine"' in html
    assert_calculated(page)
    assert_counts_equal_their_lists(client, page)
    # Without the quality role nobody approves anything: the lists say so too.
    client.force_login(people["reviewer"])
    assert client.get(QUALITY).status_code == 403
    rules = client.get(reverse("core:rules") + "?status=mine")
    assert len(rules.context["revisions"]) == 0


# --- Investigations and thresholds --------------------------------------------------------------


def test_investigations_by_phase_with_and_without_a_threshold(client, people):
    old = out_of_specification(people, "SYN-QD-OOS-1")
    out_of_specification(people, "SYN-QD-OOS-2")
    opened_days_ago(old, 9)
    client.force_login(people["quality"])
    page = client.get(QUALITY)
    html = section(page.content.decode(), "investigations")
    counts = queue_counts(page)
    assert counts["Out of specification, phase I laboratory"] == 2
    assert counts["Out of specification, phase II full-scale"] == 0
    assert "No attention threshold for investigation or impact assessment is set" in html
    assert "waiting over" not in html
    assert_calculated(page)
    assert_counts_equal_their_lists(client, page)

    set_threshold(people, Waiting.INVESTIGATION, 3)
    html = section(client.get(QUALITY).content.decode(), "investigations")
    assert "1 waiting over 3 days" in html
    assert "No attention threshold for impact assessment is set" in html
    assert "for investigation" not in html


def test_without_a_quality_assessment_threshold_only_ages_are_shown(client, people):
    client.force_login(people["quality"])
    html = section(client.get(QUALITY).content.decode(), "assessments")
    assert "No attention threshold for quality assessment is set" in html
    set_threshold(people, Waiting.QUALITY_ASSESSMENT, 5)
    html = section(client.get(QUALITY).content.decode(), "assessments")
    assert "No attention threshold" not in html


def test_empty_quality_queues_calculate_with_attention_thresholds(client, people):
    for kind in Waiting.values:
        set_threshold(people, kind, 3)
    client.force_login(people["quality"])

    page = client.get(QUALITY)
    assert_calculated(page)
    counts = queue_counts(page)
    assert counts["Lots awaiting my decision"] == 0
    assert counts["Sampling deviations to assess"] == 0
    assert counts["Sample receipts to assess"] == 0
    assert counts["Impact assessments open"] == 0
    assert_counts_equal_their_lists(client, page)


# --- The frame's rules ------------------------------------------------------------------------


def test_a_module_not_installed_is_left_out(client, people, monkeypatch):
    absent = {"monitoring", "trending", "laboratory", "validation", "suppliers", "reporting"}
    monkeypatch.setattr(quality_dashboard, "installed", lambda module: module not in absent)
    client.force_login(people["quality"])
    page = client.get(QUALITY)
    counts = queue_counts(page)
    for label in (
        "Monitoring investigations open",
        "Out-of-trend evaluations open",
        "Monitoring excursions without an investigation",
        "Equipment overdue for calibration",
        "Certificates to issue",
        "Withdrawn certificates, no recipient notification recorded",
        "Staff and equipment qualifications",
    ):
        assert label not in counts, label
    assert "Retest due" in counts and "Lots awaiting my decision" in counts
    assert_calculated(page)
    assert_counts_equal_their_lists(client, page)


def test_a_lot_queue_reads_only_its_own_modules(people, monkeypatch):
    """Without the certificates module, the lot queues that do not need it still calculate."""
    import sys

    from quality.dashboard import lot_queue

    monkeypatch.setitem(sys.modules, "reporting.models", None)
    monkeypatch.setattr(quality_dashboard, "installed", lambda module: module != "reporting")
    for key in ("not-assigned", "awaiting-sampling", "supplier-results", "results-reviewed"):
        assert lot_queue(key).count() == 0, key
    decisions = quality_dashboard.decisions(people["quality"], None, None).queues
    assert [queue.label for queue in decisions] == ["Lots awaiting my decision"]
    with pytest.raises(ImportError):
        lot_queue("certificate")


def test_a_section_that_fails_says_so_and_the_others_still_show(client, people, monkeypatch):
    first = quality_dashboard.APPROVALS[0]
    monkeypatch.setattr(
        quality_dashboard,
        "APPROVALS",
        (replace(first, rows="planning.tests.test_quality_dashboard.broken_rows"),)
        + quality_dashboard.APPROVALS[1:],
    )
    client.force_login(people["quality"])
    html = client.get(QUALITY).content.decode()
    assert html.count("Not calculated") == 1
    assert "Approvals waiting for me" in html and "Decisions waiting" in html
    assert "Dates that block work" in html


def broken_rows(user):
    raise RuntimeError("synthetic failure")


def test_the_cost_does_not_grow_with_the_records(client, people, django_user_model):
    author = quality_author(django_user_model)
    drafts(author, 1, prefix="qd-few")
    out_of_specification(people, "SYN-QD-COST-1")
    client.force_login(people["quality"])
    client.get(QUALITY)  # the first visit keeps What's new as read
    with CaptureQueriesContext(connection) as few:
        client.get(QUALITY)
    drafts(author, 3, prefix="qd-more")
    for n in range(2, 5):
        out_of_specification(people, f"SYN-QD-COST-{n}")
    with CaptureQueriesContext(connection) as more:
        page = client.get(QUALITY)
    counts = queue_counts(page)
    assert counts["Awaiting my approval"] == 8
    assert counts["Out of specification, phase I laboratory"] == 4
    assert len(more) == len(few) and len(more) <= MAX_QUERIES, len(more)


# --- Decisions ----------------------------------------------------------------------------------


@pytest.fixture
def catalog_requirements(settings):
    """The deployment's own requirements and bench, not planning's synthetic ones: the lot
    below is built from approved catalog records (tests/test_result_types_journey.py)."""
    settings.ANALYTICAL_REQUIREMENT_PROVIDER = "config.integrations.CatalogRequirementProvider"
    settings.ANALYTICAL_BENCH = "config.integrations.LaboratoryBench"


@pytest.mark.django_db(transaction=True)
def test_a_lot_whose_data_i_recorded_does_not_wait_for_my_decision(
    client, django_user_model, catalog_requirements
):
    """rt_analyst holds analyst, reviewer and quality and recorded the lot's results: the lot is
    ready for a decision, but not theirs; rt_approver may decide it."""
    from tests.test_decision_authorization import ready
    from tests.test_result_types_journey import build_world

    world = ready(build_world(django_user_model))
    people = world["people"]
    client.force_login(people["analyst"])
    page = client.get(QUALITY)
    assert queue_counts(page)["Lots awaiting my decision"] == 0
    assert_calculated(page)
    assert_counts_equal_their_lists(client, page)
    client.force_login(people["approver"])
    page = client.get(QUALITY)
    assert queue_counts(page)["Lots awaiting my decision"] == 1
    listed = client.get(reverse("quality:lot_list") + "?queue=results-reviewed-mine")
    assert [lot.pk for lot in listed.context["page_obj"]] == [world["lot"].pk]
    assert_calculated(page)
    assert_counts_equal_their_lists(client, page)


@pytest.mark.django_db(transaction=True)
def test_a_lot_whose_release_is_reserved_waits_for_the_unqualified_too(
    client, django_user_model, catalog_requirements
):
    """They may reject it (tests/test_lot_decision_queue.py signs the rejection); the release
    keeps refusing them."""
    from quality import authority
    from tests.test_decision_authorization import RESERVED, ready
    from tests.test_result_types_journey import build_world

    world = ready(build_world(django_user_model, extra_policy=RESERVED))
    approver = world["people"]["approver"]  # holds no release qualification
    assert authority.refusal(approver, world["lot"], authority.RELEASE)
    client.force_login(approver)
    page = client.get(QUALITY)
    assert queue_counts(page)["Lots awaiting my decision"] == 1
    assert_calculated(page)
    assert_counts_equal_their_lists(client, page)


# --- The demonstration ------------------------------------------------------------------------


def check_seeded_quality_dashboard(client, people):
    """On the demonstration laboratory (tests/test_demo_laboratory.py): demo_quality lands on the
    quality tab and sees the lots ready for decision, the phase I investigations, the monitoring
    excursion and demo_config_author's drafts, each count the rows of the list it opens;
    demo_config_author, who also holds the quality role, sees none of their own drafts."""
    client.force_login(people["quality"])
    assert client.get(HOME).url == QUALITY
    with CaptureQueriesContext(connection) as captured:
        page = client.get(QUALITY)
    assert len(captured) <= MAX_QUERIES, len(captured)
    counts = queue_counts(page)
    assert counts["Lots awaiting my decision"] == 2  # 0007 and the fully tested supplier lot RC-3
    assert counts["Certificates to issue"] >= 1
    assert counts["Out of specification, phase I laboratory"] == 2
    assert counts["Monitoring excursions without an investigation"] == 1
    assert counts["Rule sets"] == 1 and counts["Specifications"] == 1
    assert counts["Rehearsals"] == 1
    assert counts["Awaiting my approval"] >= 3
    assert_calculated(page)
    assert_counts_equal_their_lists(client, page)
    client.force_login(people["config_author"])
    page = client.get(QUALITY)
    counts = queue_counts(page)
    assert "Rule sets" not in counts and "Specifications" not in counts
    assert_calculated(page)
    assert_counts_equal_their_lists(client, page)


def test_the_tab_and_the_note_have_their_markup(client, people):
    client.force_login(people["quality"])
    html = client.get(QUALITY).content.decode()
    assert re.search(r'<p class="vr-muted vr-dashboard-note">No attention threshold', html)
