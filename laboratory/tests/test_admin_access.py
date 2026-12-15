"""Admin role boundary for laboratory pages: read everything, mutate nothing without a role."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from core.models import AuditEvent
from laboratory import equipment_work, instrument_checks, services, urls
from laboratory.consumables import receive_consumable
from laboratory.models import (
    Calibration,
    CheckReading,
    ConsumableLot,
    ConsumableStockEntry,
    ContractApproval,
    ContractLaboratory,
    ContractUse,
    DeviceConnection,
    Equipment,
    EquipmentWork,
    GrowthPromotionCheck,
    InstrumentCheck,
    InstrumentCheckPlan,
    PreparationComponent,
    Qualification,
    ReagentCertificate,
    ReagentLot,
    Requalification,
    ResourceUse,
    ServiceReport,
    Standardization,
    StockEntry,
    StockItem,
    TrainingRecord,
)
from laboratory.reagent_files import attach_certificate
from laboratory.stock_items import add_stock_item

from .access import check_boundary, make_user, route_names
from .helpers import (
    PIN,
    accept_new_calibration,
    approve_contract_laboratory,
    make_contract_laboratory,
    make_equipment,
    make_medium,
    make_reagent,
    make_solution,
    qualify_analyst,
    record_growth_check,
    record_training,
)

pytestmark = pytest.mark.django_db(transaction=True)

READ_ROUTES = {
    "laboratory:overview",
    "laboratory:equipment_list",
    "laboratory:equipment_detail",
    "laboratory:equipment_work_detail",
    "laboratory:service_report_download",
    "laboratory:calibration_list",
    "laboratory:qualification_list",
    "laboratory:qualification_detail",
    "laboratory:training_list",
    "laboratory:training_detail",
    "laboratory:reagent_list",
    "laboratory:reagent_detail",
    "laboratory:reagent_certificate_download",
    "laboratory:stock_item_list",
    "laboratory:stock_item_detail",
    "laboratory:consumable_list",
    "laboratory:consumable_detail",
    "laboratory:use_list",
    "laboratory:contract_laboratory_list",
    "laboratory:contract_laboratory_detail",
    "laboratory:contract_approval_detail",
}
MUTATION_ROUTES = {
    "laboratory:check_plan_new",
    "laboratory:check_plan_approve",
    "laboratory:check_new",
    "laboratory:check_correct",
    "laboratory:equipment_new",
    "laboratory:equipment_identity",
    "laboratory:equipment_work_new",
    "laboratory:equipment_work_correct",
    "laboratory:calibration_new",
    "laboratory:equipment_out_of_service",
    "laboratory:equipment_return",
    "laboratory:equipment_connection_new",
    "laboratory:equipment_connection_end",
    "laboratory:equipment_qualification_new",
    "laboratory:calibration_accept",
    "laboratory:qualification_new",
    "laboratory:qualification_approve",
    "laboratory:qualification_revoke",
    "laboratory:training_new",
    "laboratory:training_acknowledge",
    "laboratory:reagent_new",
    "laboratory:reagent_prepare",
    "laboratory:reagent_standardize",
    "laboratory:reagent_release",
    "laboratory:reagent_reject",
    "laboratory:reagent_open",
    "laboratory:reagent_used_up",
    "laboratory:reagent_stock_use",
    "laboratory:reagent_stock_count",
    "laboratory:reagent_stock_reminder",
    "laboratory:reagent_stock_item",
    "laboratory:stock_item_new",
    "laboratory:stock_item_edit",
    "laboratory:consumable_new",
    "laboratory:consumable_use",
    "laboratory:consumable_count",
    "laboratory:consumable_write_off",
    "laboratory:reagent_certificate_new",
    "laboratory:reagent_requalify",
    "laboratory:requalification_approve",
    "laboratory:requalification_withdraw",
    "laboratory:reagent_growth_check",
    "laboratory:growth_check_set_aside",
    "laboratory:use_new",
    "laboratory:contract_laboratory_new",
    "laboratory:contract_approval_new",
    "laboratory:contract_approval_approve",
    "laboratory:contract_approval_revoke",
}
TRACKED = [
    Equipment,
    EquipmentWork,
    ServiceReport,
    DeviceConnection,
    Calibration,
    CheckReading,
    InstrumentCheck,
    InstrumentCheckPlan,
    Qualification,
    ReagentLot,
    ReagentCertificate,
    PreparationComponent,
    Standardization,
    Requalification,
    GrowthPromotionCheck,
    ResourceUse,
    StockEntry,
    StockItem,
    ConsumableLot,
    ConsumableStockEntry,
    TrainingRecord,
    ContractLaboratory,
    ContractApproval,
    ContractUse,
]


def test_every_laboratory_route_is_classified_exactly_once():
    names = route_names(urls)
    assert READ_ROUTES | MUTATION_ROUTES | {"laboratory:check_read"} == names
    assert not READ_ROUTES & MUTATION_ROUTES


@pytest.fixture
def world(people, django_user_model):
    """Real records so every parameterised route resolves for an authorized user."""
    ready = make_equipment(people, "E-READY")
    services.set_connection(
        actor=people["quality"],
        equipment=ready,
        reason="Balance connected",
        replacing=None,
        device_format="and_standard",
        baud_rate=2400,
        data_bits=7,
        parity="even",
        stop_bits=1,
        verification_ref="VER-E-READY",
    )

    def proposal(version):
        return instrument_checks.draft_plan(
            actor=people["quality"],
            equipment=ready,
            expected_version=version,
            interval_days=7,
            blocks_use=True,
            reason="Synthetic plan",
            points=[
                {"reference": "Weight set", "unit": "g", "tolerance": "0.01", "expected": "10"}
            ],
        )

    plan = instrument_checks.approve_plan(
        actor=people["quality2"], pin=PIN, plan=proposal(0), expected_revision=1, reason="Approved"
    )
    entry = instrument_checks.record_check(
        actor=people["analyst"],
        plan=plan,
        expected_latest=None,
        readings=[{"reference": "Weight 1", "value": "10.00"}],
    )
    stopped = make_equipment(people, "E-OOS")
    work = equipment_work.record_work(
        actor=people["analyst"],
        equipment=stopped,
        expected_revision=stopped.revision,
        kind=EquipmentWork.Kind.MAINTENANCE,
        performed_at=timezone.now(),
        description="Cleaned weighing pan",
        requires_check=False,
        performed_by=people["analyst"],
        report=SimpleUploadedFile("service.txt", b"Synthetic service report"),
    )
    services.take_out_of_service(actor=people["analyst"], equipment=stopped, reason="Drift")
    awaiting = make_equipment(people, "E-CAL", ready=False)
    calibration = accept_new_calibration(people, awaiting, accept=False)
    today_user = people["analyst2"]
    pending = services.record_qualification(
        actor=people["reviewer"],
        user=today_user,
        activity="ASSAY-A",
        scope_note="",
        evidence_ref="T-1",
        evidence_url="",
        valid_from="2026-01-01",
        valid_until="2099-01-01",
        reason="Training record",
    )
    approved = qualify_analyst(people, people["analyst2"], "ASSAY-B")
    training = record_training(people, people["analyst2"], "ASSAY-A")
    reagent = make_reagent(people, "R-NEW", release=False)
    released = make_reagent(people, "R-OK", in_use_days=30)
    volumetric = make_solution(
        people, "VS-1", parent=make_reagent(people, "R-SRC"), volumetric=True, release=False
    )
    certificate = attach_certificate(
        actor=people["analyst"],
        reagent=released,
        upload=SimpleUploadedFile("coa.txt", b"Synthetic certificate of analysis"),
        description="Synthetic certificate",
        expected_revision=released.revision,
    )
    requalification = services.record_requalification(
        actor=people["analyst"],
        reagent=ReagentLot.objects.get(pk=released.pk),
        tested_on=released.received_on,
        procedure="SOP-SYN-RQ v1",
        evidence="Synthetic requalification evidence",
        new_last_use_on=released.last_use_on + timedelta(days=30),
        expected_revision=ReagentLot.objects.get(pk=released.pk).revision,
    )
    medium = make_medium(people, "MED-AWAIT")
    check = record_growth_check(people, medium)
    outside = make_contract_laboratory(people)
    waiting = approve_contract_laboratory(people, outside, "ASSAY-A", sign=False)
    signed = approve_contract_laboratory(people, outside, "ASSAY-B")
    item = add_stock_item(
        actor=people["analyst"],
        code="SI-BUF",
        name="Synthetic buffer",
        kind="reagent",
        unit="mL",
        reorder_level=Decimal("500"),
        reason="Synthetic stock item",
    )
    consumable = receive_consumable(
        actor=people["analyst"],
        item=add_stock_item(
            actor=people["analyst"],
            code="CN-VIAL",
            name="Synthetic vial",
            kind="consumable",
            unit="units",
            reason="Synthetic consumable",
        ),
        quantity=Decimal("100"),
        unit="units",
        received_on=timezone.localdate(),
    )
    users = dict(people)
    for name, roles in {
        "admin_analyst": ["admin", "analyst"],
        "admin_reviewer": ["admin", "reviewer"],
        "admin_quality": ["admin", "quality"],
    }.items():
        users[name] = make_user(django_user_model, name, roles)
    return {
        "users": users,
        "ready": ready,
        "plan": plan,
        "draft": proposal(1),
        "entry": entry,
        "work": work,
        "stopped": stopped,
        "awaiting": awaiting,
        "calibration": calibration,
        "pending": pending,
        "approved": approved,
        "training": training,
        "reagent": reagent,
        "released": released,
        "volumetric": volumetric,
        "certificate": certificate,
        "requalification": requalification,
        "medium": medium,
        "check": check,
        "outside": outside,
        "waiting": waiting,
        "signed": signed,
        "item": item,
        "consumable": consumable,
    }


def routes(world):
    ready, stopped = world["ready"], world["stopped"]
    reads = [
        ("laboratory:overview", [], None),
        ("laboratory:equipment_list", [], None),
        ("laboratory:equipment_detail", [world["awaiting"].pk], None),
        ("laboratory:equipment_detail", [stopped.pk], None),
        ("laboratory:equipment_work_detail", [world["work"].pk], None),
        ("laboratory:service_report_download", [world["work"].report_id], None),
        ("laboratory:calibration_list", [], None),
        ("laboratory:qualification_list", [], None),
        ("laboratory:qualification_detail", [world["pending"].pk], None),
        ("laboratory:training_list", [], None),
        ("laboratory:training_detail", [world["training"].pk], None),
        ("laboratory:reagent_list", [], None),
        ("laboratory:reagent_detail", [world["reagent"].pk], None),
        ("laboratory:reagent_detail", [world["released"].pk], None),
        ("laboratory:reagent_detail", [world["volumetric"].pk], None),
        ("laboratory:reagent_detail", [world["medium"].pk], None),
        ("laboratory:reagent_certificate_download", [world["certificate"].pk], None),
        ("laboratory:stock_item_list", [], None),
        ("laboratory:stock_item_detail", [world["item"].pk], None),
        ("laboratory:consumable_list", [], None),
        ("laboratory:consumable_detail", [world["consumable"].pk], None),
        ("laboratory:use_list", [], None),
        ("laboratory:contract_laboratory_list", [], None),
        ("laboratory:contract_laboratory_detail", [world["outside"].pk], None),
        ("laboratory:contract_approval_detail", [world["waiting"].pk], None),
        ("laboratory:contract_approval_detail", [world["signed"].pk], None),
    ]
    mutations = [
        ("laboratory:check_plan_new", [ready.pk], "quality"),
        ("laboratory:check_plan_approve", [world["draft"].pk], "quality2"),
        ("laboratory:check_new", [world["plan"].pk], "analyst"),
        ("laboratory:check_correct", [world["entry"].pk], "analyst"),
        ("laboratory:equipment_new", [], "analyst"),
        ("laboratory:equipment_identity", [stopped.pk], "quality"),
        ("laboratory:equipment_work_new", [stopped.pk], "analyst"),
        ("laboratory:equipment_work_correct", [world["work"].pk], "analyst"),
        ("laboratory:calibration_new", [ready.pk], "analyst"),
        ("laboratory:equipment_out_of_service", [ready.pk], "reviewer"),
        ("laboratory:equipment_return", [stopped.pk], "quality"),
        ("laboratory:equipment_connection_new", [ready.pk], "quality"),
        ("laboratory:equipment_connection_end", [ready.pk], "quality"),
        ("laboratory:equipment_qualification_new", [ready.pk], "analyst"),
        ("laboratory:calibration_accept", [world["calibration"].pk], "reviewer"),
        ("laboratory:qualification_new", [], "reviewer"),
        ("laboratory:qualification_approve", [world["pending"].pk], "quality"),
        ("laboratory:qualification_revoke", [world["approved"].pk], "quality"),
        ("laboratory:training_new", [], "reviewer"),
        # Only the trainee acknowledges their training.
        ("laboratory:training_acknowledge", [world["training"].pk], "analyst2"),
        ("laboratory:reagent_new", [], "analyst"),
        ("laboratory:reagent_prepare", [], "quality"),
        ("laboratory:reagent_standardize", [world["volumetric"].pk], "analyst"),
        ("laboratory:reagent_release", [world["reagent"].pk], "reviewer"),
        ("laboratory:reagent_reject", [world["reagent"].pk], "analyst"),
        ("laboratory:reagent_open", [world["released"].pk], "analyst"),
        ("laboratory:reagent_used_up", [world["released"].pk], "reviewer"),
        ("laboratory:reagent_stock_use", [world["released"].pk], "reviewer"),
        ("laboratory:reagent_stock_count", [world["released"].pk], "analyst"),
        ("laboratory:reagent_stock_reminder", [world["released"].pk], "quality"),
        ("laboratory:reagent_stock_item", [world["released"].pk], "analyst"),
        ("laboratory:stock_item_new", [], "quality"),
        ("laboratory:stock_item_edit", [world["item"].pk], "analyst"),
        ("laboratory:consumable_new", [], "quality"),
        ("laboratory:consumable_use", [world["consumable"].pk], "reviewer"),
        ("laboratory:consumable_count", [world["consumable"].pk], "analyst"),
        ("laboratory:consumable_write_off", [world["consumable"].pk], "analyst"),
        ("laboratory:reagent_certificate_new", [world["released"].pk], "quality"),
        ("laboratory:reagent_requalify", [world["released"].pk], "analyst"),
        # Recorded by "analyst": a quality person approves it or withdraws it.
        ("laboratory:requalification_approve", [world["requalification"].pk], "quality"),
        ("laboratory:requalification_withdraw", [world["requalification"].pk], "quality"),
        ("laboratory:reagent_growth_check", [world["medium"].pk], "analyst"),
        # Recorded by "analyst": a quality person sets it aside.
        ("laboratory:growth_check_set_aside", [world["check"].pk], "quality"),
        ("laboratory:use_new", [], "analyst"),
        ("laboratory:contract_laboratory_new", [], "quality"),
        ("laboratory:contract_approval_new", [world["outside"].pk], "quality"),
        # Recorded by "quality", so a second quality person signs the approval.
        ("laboratory:contract_approval_approve", [world["waiting"].pk], "quality2"),
        ("laboratory:contract_approval_revoke", [world["signed"].pk], "quality"),
    ]
    assert {n for n, _, _ in reads} == READ_ROUTES
    assert {n for n, _, _ in mutations} == MUTATION_ROUTES
    return reads, mutations


def test_admin_reads_every_page_and_cannot_reach_any_mutation(client, world):
    reads, mutations = routes(world)
    # Read routes with identifiers also resolve for Admin through a real record, not a 404.
    read_url = reverse("laboratory:check_read", args=[world["plan"].pk])
    client.force_login(world["users"]["admin"])
    assert client.post(read_url, {"target": 1}).status_code == 403
    assert client.get(read_url).status_code == 405
    check_boundary(
        client,
        reads=reads,
        mutations=mutations,
        users=world["users"],
        admin_only=world["users"]["admin"],
        tracked=TRACKED,
    )


def test_admin_with_a_role_keeps_exactly_that_roles_actions(client, world):
    users = world["users"]
    awaiting = reverse("laboratory:equipment_detail", args=[world["awaiting"].pk])
    accept = reverse("laboratory:calibration_accept", args=[world["calibration"].pk])
    record = reverse("laboratory:calibration_new", args=[world["awaiting"].pk])
    new_equipment = reverse("laboratory:equipment_new")
    listing = reverse("laboratory:equipment_list")

    client.force_login(users["admin"])
    page = client.get(awaiting).content.decode()
    assert f'href="{accept}' not in page and f'href="{record}' not in page
    assert f'href="{new_equipment}' not in client.get(listing).content.decode()

    client.force_login(users["admin_analyst"])
    assert f'href="{record}' in client.get(awaiting).content.decode()
    assert f'href="{new_equipment}' in client.get(listing).content.decode()
    assert client.get(new_equipment).status_code == 200
    assert client.get(accept).status_code == 403  # analyst role cannot accept calibrations

    client.force_login(users["admin_reviewer"])
    assert f'href="{accept}' in client.get(awaiting).content.decode()
    assert client.get(accept).status_code == 200
    assert client.get(new_equipment).status_code == 403  # reviewer role cannot register equipment


def test_multi_role_admin_is_not_a_self_review_bypass(client, world, people, django_user_model):
    # Admin who holds analyst + reviewer: records a calibration, then cannot accept it.
    recorder = make_user(django_user_model, "admin_recorder", ["admin", "analyst", "reviewer"])
    own = accept_new_calibration(people, world["ready"], accept=False)
    mine = services.record_calibration(
        actor=recorder,
        equipment=world["ready"],
        performed_at=own.performed_at,
        due_date=own.due_date,
        outcome="pass",
        standard_ref="CERT",
        certificate_ref="",
        certificate_url="",
        tolerance_note="",
        reason="Own calibration",
    )
    client.force_login(recorder)
    url = reverse("laboratory:calibration_accept", args=[mine.pk])
    denied = client.get(url)
    assert denied.status_code == 403 and "cannot accept" in denied.content.decode()
    posted = client.post(
        url,
        {
            "signature_username": recorder.username,
            "expected_revision": mine.revision,
            "pin": "82519374",
            "reason": "Self review",
        },
    )
    assert posted.status_code == 403
    mine.refresh_from_db()
    assert mine.state == "recorded"
    # The same admin may accept someone else's calibration.
    other = reverse("laboratory:calibration_accept", args=[world["calibration"].pk])
    assert client.get(other).status_code == 200
    assert AuditEvent.objects.filter(action="signed.reviewed", actor=recorder).count() == 0
