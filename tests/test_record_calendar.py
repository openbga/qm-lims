"""Calendar dates on operational pages use the same day as their source records."""

from datetime import UTC, date, datetime, timedelta
from decimal import Decimal

import pytest
from django.template.loader import render_to_string
from django.test import override_settings
from django.urls import reverse
from django.utils import dateformat, timezone

from catalog.tests.conftest import people as catalog_people  # noqa: F401
from catalog.tests.factories import method_revision
from catalog.tests.test_method_evidence import characteristic, record
from catalog.tests.test_proficiency import ready
from core.models import ElectronicSignature
from laboratory.tests.conftest import people as lab_people  # noqa: F401
from laboratory.tests.helpers import (
    accept_new_calibration,
    approve_contract_laboratory,
    make_contract_laboratory,
    make_equipment,
    make_reagent,
    qualify_equipment,
    record_training,
)
from laboratory.tests.test_consumables_views import consumable, receive
from laboratory.tests.test_stock_items_views import add
from laboratory.ui import calendar_day, calendar_period, cell, day, when
from reporting.services import preview
from stability.models import add_months
from stability.tests.helpers import make_lot, started_study
from stability.tests.test_reserve_custody import make_location, make_reserve, run_through
from tests import test_impact_assessment as impact
from tests import test_reassessment as reassessment
from tests.test_supplier_reliance import build_reliance_world, qualify


@pytest.fixture(autouse=True)
def laboratory_calendar(settings):
    settings.DISPLAY_DATE_FORMAT = "month-day-year"
    settings.DISPLAY_NUMBER_FORMAT = "grouped-comma"


def html(client, name, *args):
    response = client.get(reverse(name, args=args))
    assert response.status_code == 200, name
    return response.content.decode()


def displayed(value):
    return f'<time datetime="{value.isoformat()}">{dateformat.format(value, "M j, Y")}</time>'


def test_calendar_cells_leave_text_precise_instants_and_empty_dates_alone(settings):
    leap = date(2024, 2, 29)
    assert calendar_day(leap) == '<time datetime="2024-02-29">Feb 29, 2024</time>'
    assert calendar_period(leap, date(2024, 3, 1)) == (
        '<time datetime="2024-02-29">Feb 29, 2024</time> to '
        '<time datetime="2024-03-01">Mar 1, 2024</time>'
    )
    instant = datetime(2024, 2, 29, 23, 59, 58, 765432, tzinfo=UTC)
    assert calendar_day(instant) == day(instant) == "2024-02-29T23:59:58.765432+00:00"
    assert calendar_day("2024-02-29") == "2024-02-29"
    value = Decimal("1234.5000")
    assert calendar_day(value) is value
    assert calendar_day(None) == ""
    assert day(leap) == "2024-02-29"
    assert "&lt;text&gt;" in render_to_string(
        "ops/_cell.html", {"cell": cell(calendar_day("<text>"))}
    )
    assert 'aria-label="none"' in render_to_string(
        "ops/_cell.html", {"cell": cell(calendar_day(None))}
    )
    settings.DISPLAY_DATE_FORMAT = "iso"
    assert calendar_day(leap) == '<time datetime="2024-02-29">2024-02-29</time>'


@pytest.mark.django_db(transaction=True)
def test_equipment_and_training_calendars_preserve_signing_facts(client, lab_people):  # noqa: F811
    equipment = make_equipment(lab_people, ready=False)
    calibration = accept_new_calibration(lab_people, equipment, days_valid=7, accept=False)
    qualification = qualify_equipment(lab_people, equipment)
    trainee = lab_people["analyst"]
    training = record_training(lab_people, trainee, activity="SYN-ADMIN-10000")
    client.force_login(lab_people["reviewer"])
    listing = html(client, "laboratory:calibration_list")
    assert when(calibration.performed_at) in listing
    assert displayed(calibration.due_date) in listing
    approval = html(client, "laboratory:calibration_accept", calibration.pk)
    assert str(calibration.due_date) in approval and displayed(calibration.due_date) not in approval
    detail = html(client, "laboratory:equipment_detail", equipment.pk)
    assert displayed(calibration.due_date) in detail
    for page in (
        detail,
        html(client, "laboratory:qualification_list"),
        html(client, "laboratory:qualification_detail", qualification.pk),
    ):
        assert displayed(qualification.valid_from) in page
        assert displayed(qualification.valid_until) in page
    client.force_login(trainee)
    for page in (
        html(client, "laboratory:training_list"),
        html(client, "laboratory:training_detail", training.pk),
    ):
        assert displayed(training.completed_on) in page and "SYN-ADMIN-10000" in page
    signing = html(client, "laboratory:training_acknowledge", training.pk)
    assert str(training.completed_on) in signing and displayed(training.completed_on) not in signing


@pytest.mark.django_db(transaction=True)
def test_supplies_keep_quantities_and_contract_dates_match_the_lab(client, lab_people):  # noqa: F811
    expiry = timezone.localdate() + timedelta(days=8)
    supply = consumable(lab_people)
    lot = receive(lab_people, supply, quantity="1234", expiry_date=expiry)
    stock = add(lab_people)
    reagent = make_reagent(
        lab_people, item=stock, stock_quantity=Decimal("1234.567"), stock_unit="mL"
    )
    lab = make_contract_laboratory(lab_people)
    approval = approve_contract_laboratory(lab_people, lab, sign=False)
    client.force_login(lab_people["auditor"])
    for page in (
        html(client, "laboratory:consumable_list"),
        html(client, "laboratory:consumable_detail", lot.pk),
        html(client, "laboratory:stock_item_detail", supply.pk),
    ):
        assert displayed(expiry) in page and "1234 units" in page
    for page in (
        html(client, "laboratory:reagent_list"),
        html(client, "laboratory:reagent_detail", reagent.pk),
        html(client, "laboratory:stock_item_detail", stock.pk),
    ):
        assert displayed(reagent.last_use_on) in page
    for page in (
        html(client, "laboratory:contract_laboratory_detail", lab.pk),
        html(client, "laboratory:contract_approval_detail", approval.pk),
    ):
        assert displayed(approval.valid_from) in page and displayed(approval.valid_until) in page
    client.force_login(lab_people["quality2"])
    signing = html(client, "laboratory:contract_approval_approve", approval.pk)
    assert f"{approval.valid_from} to {approval.valid_until}" in signing


@pytest.mark.django_db(transaction=True)
def test_calendar_dates_on_catalog_records_keep_the_approval_and_edit_values(
    client,
    catalog_people,  # noqa: F811
):
    analyst = catalog_people["analyst"]
    method = method_revision(catalog_people["author"]).method
    evidence = record(analyst, method)
    characteristic(analyst, evidence)
    round_ = ready(catalog_people, method)
    client.force_login(analyst)
    completed = evidence.completed_on
    for page in (
        html(client, "catalog:evidence_list"),
        html(client, "catalog:evidence_detail", evidence.pk),
    ):
        assert displayed(completed) in page
    edit = html(client, "catalog:evidence_edit", evidence.pk)
    assert f'name="completed_on" value="{completed}"' in edit
    assert displayed(round_.results_due) in html(client, "catalog:proficiency_list")
    detail = html(client, "catalog:proficiency_detail", round_.pk)
    client.force_login(catalog_people["approver"])
    signing = html(client, "catalog:proficiency_review", round_.pk)
    for value in (round_.results_due, round_.received_on, round_.reported_on, round_.report_on):
        assert displayed(value) in detail
        assert str(value) in signing and displayed(value) not in signing
    approval = html(client, "catalog:evidence_approve", evidence.pk)
    assert str(completed) in approval and displayed(completed) not in approval


@pytest.mark.django_db(transaction=True)
def test_study_schedule_pull_and_window_share_the_source_days(client, lab_people):  # noqa: F811
    study = started_study(lab_people)
    pull = study.pulls.order_by("due_date").first()
    before = list(ElectronicSignature.objects.order_by("pk").values())
    assert before
    client.force_login(lab_people["analyst"])
    study_page = html(client, "stability:study_detail", study.pk)
    assert displayed(study.start_date) in html(client, "stability:study_list")
    assert displayed(study.start_date) in study_page
    assert displayed(timezone.localdate(study.protocol.approved_at)) in html(
        client, "stability:protocol_list"
    )
    # Header, next scheduled date and first row must all use the same ISO attribute.
    assert study_page.count(displayed(pull.due_date)) == 3
    first, last = pull.window
    for page in (
        study_page,
        html(client, "stability:pull_list"),
        html(client, "stability:pull_detail", pull.pk),
    ):
        assert displayed(pull.due_date) in page
        assert f"{displayed(first)} to {displayed(last)}" in page
    entry = html(client, "stability:pull_record", pull.pk)
    assert f"Window {first} to {last}" in entry
    assert list(ElectronicSignature.objects.order_by("pk").values()) == before


@pytest.mark.django_db(transaction=True)
def test_reserve_and_location_keep_the_same_retention_and_examination_days(client, lab_people):  # noqa: F811
    location = make_location(lab_people)
    retained = add_months(timezone.localdate(), -13)
    reserve = make_reserve(lab_people, make_lot(lab_people), location, retained_on=retained)
    obligation = run_through(lab_people, reserve)
    client.force_login(lab_people["reviewer"])
    listed = html(client, "stability:reserve_list")
    detail = html(client, "stability:reserve_detail", reserve.pk)
    for page in (listed, detail, html(client, "stability:location_detail", location.pk)):
        assert displayed(retained) in page
    due = add_months(retained, 12)
    for page in (listed, detail):
        assert displayed(obligation.retain_until) in page
        assert f"Overdue since {dateformat.format(due, 'M j, Y')}" in page
    assert displayed(obligation.anchor_date) in detail
    client.force_login(lab_people["quality"])
    signing = html(client, "stability:reserve_dispose", reserve.pk)
    assert str(retained) in signing and displayed(retained) not in signing


@pytest.mark.django_db(transaction=True)
def test_supplier_record_and_qualification_keep_the_signed_period(client, django_user_model):
    data = build_reliance_world(django_user_model)
    qualification = qualify(data, sign=False)
    client.force_login(data["people"]["approver"])
    for page in (
        html(client, "suppliers:detail", data["supplier"].pk),
        html(client, "suppliers:qualification_detail", qualification.pk),
    ):
        assert displayed(qualification.valid_from) in page
        assert displayed(qualification.valid_until) in page
    approval = html(client, "suppliers:qualification_approve", qualification.pk)
    assert f"{qualification.valid_from} to {qualification.valid_until}" in approval


@pytest.mark.django_db(transaction=True)
def test_reassessment_keeps_the_frozen_date_basis_and_quantity(client, django_user_model):
    world = reassessment.released_world(django_user_model)
    item = reassessment.begin(world, quantity="1234.5000")
    with override_settings(DISPLAY_DATE_FORMAT="iso", DISPLAY_NUMBER_FORMAT="plain"):
        source = reassessment.lot_record(world["lot"])
        certificate = preview(world["lot"])
    client.force_login(world["people"]["reviewer"])
    page = html(client, "quality:reassessment_detail", item.pk)
    assert displayed(item.sampled_on) in page
    assert f"{item.quantity_text} {item.quantity_unit}" in page
    assert item.dates_basis["retest_on"] in page and item.dates_basis["expiry_on"] in page
    assert reassessment.lot_record(world["lot"]) == source
    assert preview(world["lot"]) == certificate


@pytest.mark.django_db(transaction=True)
def test_impact_period_display_preserves_the_signed_summary(client, django_user_model):
    world = impact.reviewed_world(django_user_model)
    assessment = impact.begin(world)
    client.force_login(world["people"]["author"])
    assert displayed(assessment.found_on) in html(client, "impact:list")
    page = html(client, "impact:detail", assessment.pk)
    assert displayed(assessment.found_on) in page
    assert f"{displayed(assessment.period_from)} to {displayed(assessment.period_until)}" in page
    signing = html(client, "impact:withdraw", assessment.pk)
    assert f"{assessment.period_from} to {assessment.period_until}" in signing
