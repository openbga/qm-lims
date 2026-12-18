"""A positive case for every queue of the quality dashboard (quality/quality_dashboard.py).

The parity check of test_quality_dashboard.py compares each count with its list, so a record both
leave out, or a section that fails and takes its queues with it, would still pass. Each test here
builds records that belong in a queue (and some that must not), opens the dashboard as an eligible
person and asserts first the count and the exact members of every queue that counts any, then that
the section calculated, then the parity, so a member swapped for another record keeping the count
fails before the parity is read (synthetic data only)."""

import re
from datetime import timedelta
from decimal import Decimal
from html import unescape

import pytest
from django.core.paginator import Page
from django.utils import timezone

from catalog.tests.factories import approve as approve_revision
from catalog.tests.factories import (
    approved_rules,
    approved_specification,
    material,
    person,
)
from laboratory.tests.helpers import PIN
from planning.tests.test_analyst_dashboard import assert_counts_equal_their_lists
from planning.tests.test_quality_dashboard import (
    QUALITY,
    TITLES,
    drafts,
    quality_author,
    queue_counts,
)
from quality import quality_dashboard
from sampling import services as sampling
from sampling.tests.test_sample_receipt import deviating, place
from sampling.tests.test_services import plan_revision
from sampling.tests.test_services import sample as take_sample
from tests.test_certificate_withdrawal import notify, withdraw
from tests.test_certificate_withdrawal import world as certificate_world  # noqa: F401
from tests.test_integrated_journey import integrated  # noqa: F401

pytestmark = pytest.mark.django_db

HEADINGS = dict(
    zip(
        ("decisions", "assessments", "approvals", "investigations", "signals", "dates", "figures"),
        TITLES,
        strict=True,
    )
)


def section_html(html, key):
    """The HTML of one section, from its heading to the next section's (or the page's end)."""
    marker = f'id="section-{key}-heading"'
    assert marker in html, f"the {key} section is missing"
    rest = html.split(marker, 1)[1]
    return re.split(r'id="section-[a-z-]+-heading"', rest, maxsplit=1)[0]


def assert_calculated(page, *keys):
    """Each section is present, under its heading, and was calculated."""
    html = page.content.decode()
    for key in keys:
        assert HEADINGS[key] in html, key
        assert "Not calculated" not in section_html(html, key), f"{key} was not calculated"


def rows_of(client, page, label):
    """The primary keys of the rows of the list a queue links to, opened now."""
    html = page.content.decode()
    url = re.search(r'<a class="vr-queue-label" href="([^"]+)">' + re.escape(label) + "<", html)
    assert url, f"{label} has no link"
    response = client.get(unescape(url[1]))
    assert response.status_code == 200
    return response


def member_pks(client, page, label):
    """The primary keys of the rows, over all pages, of the list a queue links to, sorted."""
    context = rows_of(client, page, label).context
    for key in ("page_obj", "page"):
        if isinstance(found := context.get(key), Page):
            return sorted(row.pk for row in found.paginator.object_list)
    return sorted(row.pk for row in context["revisions"])  # Rule sets: one page


# Counts that open no list: the total of the approvals is the sum of the kinds below it.
UNLISTED = {"Awaiting my approval"}


def check(client, user, expected, *keys, members=None):
    """Open the dashboard as ``user``: the counts first, then the exact members (primary keys)
    of every expected queue that counts any, then that the sections calculated, then the parity
    of every count with its list."""
    members = {label: sorted(pks) for label, pks in (members or {}).items()}
    client.force_login(user)
    page = client.get(QUALITY)
    assert page.status_code == 200
    counts = queue_counts(page)
    for label, count in expected.items():
        assert counts.get(label) == count, (label, counts.get(label), count)
    unnamed = [n for n, count in expected.items() if count and n not in {*members, *UNLISTED}]
    assert not unnamed, f"name the members of {unnamed}"
    for label, pks in members.items():
        assert len(pks) == expected[label], (label, pks)
        assert member_pks(client, page, label) == pks, label
    assert_calculated(page, *keys)
    assert_counts_equal_their_lists(client, page)
    return page


# --- Decisions ----------------------------------------------------------------------------------


@pytest.fixture
def production_adapters(settings):
    """The deployment's own requirements and bench, not planning's synthetic ones."""
    settings.ANALYTICAL_REQUIREMENT_PROVIDER = "config.integrations.CatalogRequirementProvider"
    settings.ANALYTICAL_BENCH = "config.integrations.LaboratoryBench"


@pytest.fixture
def world(production_adapters, certificate_world):  # noqa: F811
    return certificate_world


@pytest.mark.django_db(transaction=True)
def test_certificates_to_issue_and_withdrawn_certificates_without_a_notification(client, world):
    approver = world["people"]["approver"]
    lot = world["lot"]
    gone = "Withdrawn certificates, recipients waiting for a notice"
    # The released lot has its certificate: nothing to issue, nothing withdrawn.
    check(client, approver, {"Certificates to issue": 0, gone: 0}, "decisions")
    withdraw(world)
    check(
        client,
        approver,
        {"Certificates to issue": 1, gone: 1},
        "decisions",
        members={"Certificates to issue": [lot.pk], gone: [world["report"].pk]},
    )
    # A second listed recipient keeps it waiting after the first notice.
    from reporting.services import add_recipient

    add_recipient(
        actor=approver,
        report=world["report"],
        name="Synthetic Distributor",
        reason="Synthetic: found in the distribution record",
    )
    notify(world)
    check(
        client,
        approver,
        {"Certificates to issue": 1, gone: 1},
        "decisions",
        members={"Certificates to issue": [lot.pk], gone: [world["report"].pk]},
    )
    # A notice to each listed recipient takes it out; the lot still needs a certificate.
    notify(world, recipient="Synthetic Distributor")
    check(
        client,
        approver,
        {"Certificates to issue": 1, gone: 0},
        "decisions",
        members={"Certificates to issue": [lot.pk]},
    )


# --- Assessments --------------------------------------------------------------------------------


@pytest.fixture
def catalog_people(db):
    """The people of the catalog, sampling, suppliers and validation tests."""
    return {
        "author": person("qa-author", "quality"),
        "approver": person("qa-approver", "quality"),
        "analyst": person("analyst-a", "analyst"),
        "reviewer": person("reviewer-a", "reviewer"),
        "dual": person("dual-role", "quality", "analyst", "reviewer"),
        "admin": person("admin-a", "admin"),
    }


@pytest.fixture
def sampled_lot(catalog_people):
    """A lot in quarantine with approved requirements and plan, ready to be sampled."""
    from quality.services import receive_lot
    from tests.receipts import on_site_receipt

    people = catalog_people
    mat = material(people["author"])
    approved_specification(people["author"], people["approver"], mat)
    approve_revision(plan_revision(people["author"], mat), people["approver"])
    lot = receive_lot(
        actor=people["analyst"],
        number="SYN-QDQ-LOT",
        material=mat.name,
        rules=approved_rules(people["author"]),
        reason="Synthetic receipt",
        receipt=on_site_receipt(),
    )
    sampling.assign_requirements(
        actor=people["analyst"],
        lot=lot,
        material=mat,
        stage="incoming",
        reason="Assign approved requirements",
    )
    return lot


@pytest.mark.django_db(transaction=True)
def test_sampling_deviations_and_sample_receipts_to_assess(client, catalog_people, sampled_lot):
    people = catalog_people
    deviations = "Sampling deviations to assess"
    receipts = "Sample receipts to assess"
    # A conforming sampling and a conforming receipt wait for nothing.
    plain = take_sample(people, {"lot": sampled_lot}, reference="SYN-QDQ-S0")
    check(client, people["approver"], {deviations: 0, receipts: 0}, "assessments")
    # A deviation awaits its assessment; a deviating receipt does too.
    take_sample(
        people,
        {"lot": sampled_lot},
        reference="SYN-QDQ-S1",
        deviation="Two containers damaged (synthetic).",
    )
    taken = take_sample(people, {"lot": sampled_lot}, reference="SYN-QDQ-S2").sample
    deviating(people, taken, place(people))
    assert plain.sample.pk != taken.pk
    check(
        client,
        people["approver"],
        {deviations: 1, receipts: 1},
        "assessments",
        members={deviations: [sampled_lot.pk], receipts: [taken.pk]},
    )


def test_storage_excursions_to_review(client, people):
    from stability import services as stability

    label = "Storage excursions to review"
    location = stability.record_location(
        actor=people["analyst"],
        code="SYN-QDQ-FRIDGE",
        name="Synthetic store",
        condition="2–8 °C",
        reason="Synthetic register",
    )
    check(client, people["quality"], {label: 0}, "assessments")
    excursion = stability.record_excursion(
        actor=people["analyst"],
        location=location,
        started_at=timezone.now() - timedelta(hours=5),
        ended_at=timezone.now() - timedelta(hours=1),
        parameter="temperature",
        extreme=Decimal("31.2"),
        description="Compressor fault (synthetic).",
        monitoring_system="Synthetic monitoring",
        monitoring_reference="ALARM-7",
    )
    assert excursion.state == "awaiting"
    check(client, people["quality"], {label: 1}, "assessments", members={label: [excursion.pk]})


# --- Approvals ----------------------------------------------------------------------------------

APPROVAL_LABELS = tuple(approval.label for approval in quality_dashboard.APPROVALS)
TOTAL = "Awaiting my approval"


def check_approvals(client, viewer, members):
    """The approval kinds of ``members`` {label: primary keys} are the only ones shown, each
    counts and lists exactly those records, the total is their sum, and every kind opens a list
    of as many rows (the parity check)."""
    expected = {label: len(pks) for label, pks in members.items()}
    page = check(
        client,
        viewer,
        {**expected, TOTAL: sum(expected.values())},
        "approvals",
        members=members,
    )
    counts = queue_counts(page)
    shown = {label: n for label, n in counts.items() if label in APPROVAL_LABELS}
    assert shown == expected, shown
    assert counts[TOTAL] == sum(shown.values())
    return page


@pytest.mark.django_db(transaction=True)
def test_catalog_and_sampling_approvals_count_the_parent_once(client, catalog_people):
    from catalog import services as catalog
    from catalog.tests.factories import method_revision, specification, window
    from catalog.tests.test_method_evidence import record
    from catalog.views import methods_to_approve, specifications_to_approve  # noqa: F401

    people = catalog_people
    author, dual, approver = people["author"], people["dual"], people["approver"]
    mat = material(author)
    start, end = window()
    # A specification with two drafts, both of which the approver may approve.
    spec, first = specification(author, mat)
    catalog.new_specification_revision(
        actor=dual,
        specification=spec,
        basis="Synthetic second draft",
        effective_from=first.effective_from,
        effective_until=first.effective_until,
        reason="Second draft",
    )
    # A method with two drafts.
    method_draft = method_revision(author, code="qdq-method")
    method_revision(dual, code="qdq-method", method=method_draft.method)
    # A sampling plan with two drafts.
    plan_draft = plan_revision(author, mat)
    sampling.new_plan_revision(
        actor=dual,
        plan=plan_draft.plan,
        basis="sqrt_plus_one",
        minimum_quantity="50",
        quantity_unit="g",
        instructions="Sample from the top third.",
        rationale="Synthetic second draft.",
        effective_from=start,
        effective_until=end,
        reason="Second draft",
    )
    # One recorded evidence of a method (method suitability counts the records themselves).
    approved_method = approve_revision(method_revision(author, code="qdq-approved"), approver)
    suitability = record(people["analyst"], approved_method.method)
    # A method with an approved version only waits for nothing.
    approve_revision(method_revision(author, code="qdq-settled"), approver)

    expected = {
        "Specifications": [spec.pk],
        "Methods": [method_draft.method_id],
        "Sampling plans": [plan_draft.plan_id],
        "Method suitability": [suitability.pk],
    }
    check_approvals(client, approver, expected)
    # The people who wrote the drafts have the other one to approve, never their own alone.
    check_approvals(client, author, expected)


def test_rule_sets_and_specifications_count_every_draft_the_person_may_approve(
    client, people, django_user_model
):
    from catalog.models import Specification
    from core.models import RuleSet

    author = quality_author(django_user_model)
    drafts(author, 2)
    rules = list(RuleSet.objects.filter(code__startswith="qd-rules-").values_list("pk", flat=True))
    specs = Specification.objects.filter(code__startswith="qd-spec-").values_list("pk", flat=True)
    assert len(rules) == len(specs) == 2
    check_approvals(client, people["quality"], {"Rule sets": rules, "Specifications": list(specs)})
    # The author holds quality, analyst and reviewer and still approves none of their own.
    check_approvals(client, author, {})


@pytest.mark.django_db(transaction=True)
def test_monitoring_limits_count_each_point_with_a_draft_once(client, django_user_model):
    from monitoring import services as monitoring
    from monitoring.tests.conftest import make_people, make_point

    people = make_people(django_user_model)
    # A point with an approved version and a new draft, and a point with a first draft.
    first, _ = make_point(people, code="SYN-QDQ-01")
    monitoring.draft_limits(
        actor=people["author"],
        point=first,
        reason="Synthetic change",
        classification="Grade B",
        rationale="Synthetic",
    )
    second, _ = make_point(people, code="SYN-QDQ-02", approved=False)
    # An approved point with no draft waits for nothing.
    make_point(people, code="SYN-QDQ-03")
    check_approvals(client, people["approver"], {"Monitoring limits": [first.pk, second.pk]})
    # The drafter does not approve their own drafts.
    check_approvals(client, people["author"], {})


@pytest.mark.django_db(transaction=True)
def test_trend_limits_count_each_chart_with_a_draft_once(client, django_user_model):
    from trending.tests.conftest import make_trend
    from trending.tests.test_charts_awaiting_my_approval import another_chart, entered
    from trending.tests.test_services import chart_of

    trend = make_trend(django_user_model)
    one = chart_of(trend)
    two = another_chart(trend, one, "finished")
    entered(trend, one)
    entered(trend, two)
    check_approvals(client, trend["people"]["approver"], {"Trend limits": [one.pk, two.pk]})
    check_approvals(client, trend["people"]["author"], {})


@pytest.mark.django_db(transaction=True)
def test_stability_protocols_count_every_draft_protocol(client, people):
    from stability.tests.helpers import approved_protocol, draft_protocol

    first = draft_protocol(people, "SYN-QDQ-P1")
    second = draft_protocol(people, "SYN-QDQ-P2")
    approved_protocol(people, "SYN-QDQ-P3")
    check_approvals(client, people["quality"], {"Stability protocols": [first.pk, second.pk]})


@pytest.mark.django_db(transaction=True)
def test_staff_equipment_and_contract_laboratory_approvals(client, people):
    from laboratory.tests.helpers import make_contract_laboratory, make_equipment
    from laboratory.tests.test_awaiting_my_approval import contract_approval, qualification

    # One equipment qualification and one staff qualification wait for quality2.
    equipment = qualification(people["analyst"], equipment=make_equipment(people, ready=False))
    staff = qualification(people["reviewer"], user=people["analyst2"], activity="QDQ-STAFF")
    laboratory = make_contract_laboratory(people, "cl-qdq")
    contract_approval(people["quality"], laboratory, "GC-RESIDUAL")
    contract_approval(people["quality"], laboratory, "HPLC-ASSAY")
    check_approvals(
        client,
        people["quality2"],
        {
            "Staff and equipment qualifications": [equipment.pk, staff.pk],
            "Contract laboratory approvals": [laboratory.pk],
        },
    )


@pytest.mark.django_db(transaction=True)
def test_supplier_qualifications_count_the_supplier_once(client, catalog_people):
    from suppliers.tests.test_suppliers_awaiting_my_approval import evidence, supplier

    people = catalog_people
    item = material(people["author"])
    waiting = supplier(people, "sup-qdq")
    evidence(people["author"], waiting, item)
    evidence(people["dual"], waiting, item)
    check_approvals(client, people["approver"], {"Supplier qualifications": [waiting.pk]})


@pytest.mark.django_db(transaction=True)
def test_intended_use_and_rehearsal_acceptances(client, catalog_people):
    from validation.tests.test_rehearsals import attach, rehearse
    from validation.tests.test_use_acceptance import record

    people = catalog_people
    approved_rules(people["author"])
    approved_specification(people["author"], people["approver"], material(people["author"]))
    use = record(people, actor=people["dual"])
    done = rehearse(people["dual"])
    attach(people["dual"], done)
    bare = rehearse(people["author"], title="Synthetic downtime rehearsal")  # no file yet
    check_approvals(
        client,
        people["approver"],
        {"Intended use": [use.pk], "Rehearsals": [done.pk, bare.pk]},
    )


# --- Investigations -----------------------------------------------------------------------------

PHASE_I = "Out of specification, phase I laboratory"
PHASE_II = "Out of specification, phase II full-scale"


def test_out_of_specification_investigations_by_phase(client, people):
    from analytical import services as analytical
    from planning.tests.test_quality_dashboard import out_of_specification

    check(client, people["quality"], {PHASE_I: 0, PHASE_II: 0}, "investigations")
    laboratory = out_of_specification(people, "SYN-QDQ-OOS-1")
    full = out_of_specification(people, "SYN-QDQ-OOS-2")
    analytical.escalate(
        actor=people["reviewer"],
        investigation=full,
        expected_revision=full.revision,
        reason="Synthetic: the laboratory phase found no cause",
    )
    check(
        client,
        people["quality"],
        {PHASE_I: 1, PHASE_II: 1},
        "investigations",
        members={PHASE_I: [laboratory.pk], PHASE_II: [full.pk]},
    )


def test_impact_assessments_open(client, people):
    from datetime import date

    from impact import services as impact
    from laboratory import services as laboratory_services

    label = "Impact assessments open"
    check(client, people["quality"], {label: 0}, "investigations")
    balance = laboratory_services.register_equipment(
        actor=people["analyst"],
        asset_id="SYN-QDQ-BAL",
        description="Synthetic analytical balance",
        category="balance",
        location="Synthetic laboratory",
        requires_qualification=False,
        reason="Synthetic equipment",
    )
    today: date = timezone.localdate()
    assessment = impact.start(
        actor=people["quality"],
        cause="equipment",
        equipment=balance,
        title="Balance failed its calibration check",
        description="Synthetic: the weekly check was out of tolerance.",
        found_on=today,
        period_from=today - timedelta(days=7),
        period_until=today,
        quality_reference="DEV-SYN-0042",
    )
    check(client, people["quality"], {label: 1}, "investigations", members={label: [assessment.pk]})


@pytest.mark.django_db(transaction=True)
def test_monitoring_investigations_and_the_signals_they_clear(client, django_user_model):
    from monitoring import services as monitoring
    from monitoring.tests.conftest import make_people, make_point
    from monitoring.tests.test_schedules import backdated
    from monitoring.tests.test_trend_views import ruled

    people = make_people(django_user_model)
    viewer = people["approver"]
    excursions = "Monitoring excursions without an investigation"
    alerts = "Trend alerts without an investigation"
    missed = "Schedules with missed samples without a reason"
    open_ones = "Monitoring investigations open"
    nothing = {excursions: 0, alerts: 0, missed: 0, open_ones: 0}
    check(client, viewer, nothing, "signals", "investigations")
    from monitoring.models import Reading

    # Two samples beyond the limits, the second raising a trend alert; a daily schedule missed.
    _, _, first, _, reading = ruled(people)
    earlier = Reading.objects.get(sample=first)
    other, _ = make_point(people, code="SYN-QDQ-SCHED")
    schedule = backdated(people, other, 2)
    check(
        client,
        viewer,
        {excursions: 2, alerts: 1, missed: 1, open_ones: 0},
        "signals",
        "investigations",
        members={
            excursions: [earlier.pk, reading.pk],
            alerts: [reading.pk],
            missed: [schedule.pk],
        },
    )
    # Investigating the earlier excursion and the alert leaves the other excursion alone.
    investigation = monitoring.open_investigation(
        actor=people["author"], readings=[earlier.pk], alerts=[reading.pk], reason="Synthetic"
    )
    check(
        client,
        viewer,
        {excursions: 1, alerts: 0, missed: 1, open_ones: 1},
        "signals",
        "investigations",
        members={
            excursions: [reading.pk],
            missed: [schedule.pk],
            open_ones: [investigation.pk],
        },
    )


@pytest.mark.django_db(transaction=True)
def test_out_of_trend_alerts_and_evaluations(client, django_user_model, production_adapters):
    from trending import services as trending
    from trending.tests.conftest import BASELINE, make_trend, reviewed_lot
    from trending.tests.test_services import approved, chart_of, computed

    trend = make_trend(django_user_model)
    viewer = trend["people"]["approver"]
    unevaluated = "Charts with out-of-trend alerts not evaluated"
    evaluations = "Out-of-trend evaluations open"
    for value in BASELINE:
        reviewed_lot(trend, value)
    chart = chart_of(trend)
    approved(trend, computed(trend, chart))
    check(client, viewer, {unevaluated: 0, evaluations: 0}, "signals", "investigations")
    breaking = reviewed_lot(trend, "103.0")
    check(
        client,
        viewer,
        {unevaluated: 1, evaluations: 0},
        "signals",
        "investigations",
        members={unevaluated: [chart.pk]},
    )
    evaluation = trending.open_evaluation(
        actor=trend["people"]["author"], chart=chart, tests=[breaking.pk], reason="Synthetic"
    )
    check(
        client,
        viewer,
        {unevaluated: 0, evaluations: 1},
        "signals",
        "investigations",
        members={evaluations: [evaluation.pk]},
    )


# --- Dates that block work ----------------------------------------------------------------------


@pytest.mark.django_db(transaction=True)
def test_lots_due_for_retest_expired_or_expiring_soon(client, django_user_model):
    from quality import dates
    from tests.receipts import on_site_receipt
    from tests.test_lot_dates import put
    from tests.test_lot_receipt import approved_rules as lot_rules
    from tests.test_lot_receipt import receive, staff

    people = staff(django_user_model)
    rules = lot_rules(people)
    today = timezone.localdate()
    retest = receive(people, rules, on_site_receipt(), number="SYN-QDQ-RETEST")
    put(people, retest, retest_on=today)
    expired = receive(people, rules, on_site_receipt(), number="SYN-QDQ-EXPIRED")
    put(people, expired, expiry_on=today - timedelta(days=1))
    soon = receive(people, rules, on_site_receipt(), number="SYN-QDQ-SOON")
    put(people, soon, expiry_on=today + timedelta(days=dates.SOON_DAYS))
    later = receive(people, rules, on_site_receipt(), number="SYN-QDQ-LATER")
    put(people, later, retest_on=today + timedelta(days=dates.SOON_DAYS + 1))
    receive(people, rules, on_site_receipt(), number="SYN-QDQ-NONE")
    horizon = f"Retest or expiry within {dates.SOON_DAYS} days"
    check(
        client,
        people["quality"],
        {"Retest due": 1, "Expired": 1, horizon: 1},
        "dates",
        members={"Retest due": [retest.pk], "Expired": [expired.pk], horizon: [soon.pk]},
    )


@pytest.mark.django_db(transaction=True)
def test_active_holds_and_equipment_overdue_for_calibration(client, people):
    from laboratory.tests.helpers import accept_new_calibration, make_equipment, qualify_equipment
    from stability import services as stability
    from stability.tests.helpers import make_lot

    holds, overdue = "Active holds", "Equipment overdue for calibration"
    check(client, people["quality"], {holds: 0, overdue: 0}, "dates")
    lot = make_lot(people, "QDQ-HOLD-LOT")
    hold = stability.place_hold(
        actor=people["reviewer"], lot=lot, kind="legal", reason="Synthetic litigation hold"
    )
    released = stability.place_hold(
        actor=people["reviewer"], lot=lot, kind="quality", reason="Synthetic quality hold"
    )
    stability.release_hold(
        actor=people["quality2"],
        pin=PIN,
        hold=released,
        expected_revision=released.revision,
        reason="Ended",
    )
    late = make_equipment(people, "BAL-QDQ-OLD", ready=False)
    accept_new_calibration(people, late, days_valid=-1, performed_hours_ago=240)
    qualify_equipment(people, late)
    make_equipment(people, "BAL-QDQ-OK")  # calibrated and in date
    check(
        client,
        people["quality"],
        {holds: 1, overdue: 1},
        "dates",
        members={holds: [hold.pk], overdue: [late.pk]},
    )


@pytest.mark.django_db(transaction=True)
def test_reagent_lots_past_their_last_day_of_use_with_stock_left(client, people, monkeypatch):
    """Review finding 5: a culture medium past its last day with stock left counts even when a
    check of it in use failed; a lot used up, one with no stock and one never counted do not."""
    from laboratory import services as laboratory_services
    from laboratory.tests.helpers import make_medium, make_reagent
    from laboratory.tests.test_liquid_media_checks import in_use_check, survival, use_up
    from laboratory.views import reagents_past_use_with_stock

    label = "Reagent lots past their last day of use, stock left"
    stock = {"stock_quantity": Decimal("500"), "stock_unit": "mL", "expiry_days": 10}
    plain = make_reagent(people, "RG-QDQ-LEFT", **stock)
    medium = make_medium(people, "MED-QDQ-FAILED", release=True, **stock)
    in_use_check(people, medium, [survival(held=(60,))])  # failed in use, still in force
    from laboratory.eligibility import failed_in_use_check

    assert failed_in_use_check(type(medium).objects.get(pk=medium.pk)) is not None
    used = make_reagent(people, "RG-QDQ-USED", **stock)
    use_up(people, used)
    emptied = make_reagent(people, "RG-QDQ-EMPTY", **{**stock, "stock_quantity": Decimal("100")})
    laboratory_services.record_stock_use(
        actor=people["analyst"],
        reagent=emptied,
        quantity=Decimal("100"),
        unit="mL",
        note="Synthetic assay",
    )
    make_reagent(people, "RG-QDQ-UNCOUNTED", expiry_days=10)
    make_reagent(people, "RG-QDQ-CURRENT", **{**stock, "expiry_days": 120})
    later = timezone.localdate() + timedelta(days=30)
    monkeypatch.setattr(timezone, "localdate", lambda *args, **kwargs: later)
    assert {lot.pk for lot in reagents_past_use_with_stock(later)} == {plain.pk, medium.pk}
    check(client, people["quality"], {label: 2}, "dates", members={label: [plain.pk, medium.pk]})
