"""A person connects a listed assistant in a real browser, the assistant reads whom it acts for
and looks up a lot, a sample, an aliquot, a sampling plan, a preparation, a test, an
out-of-specification investigation, a specification, a test method, a method evidence record, a
certificate of analysis, a stability study, a piece of equipment, a reagent lot, a supplier and
an impact assessment by their exact identifiers and the records of a nonconformance by its exact
number, and the person ends the connection under Account access
(website/roadmap.html#assistant-access).

The browser must be allowed to follow the approval's redirect to the assistant: the page's
content security policy names that one address in form-action.
"""

import base64
import hashlib
import re
import secrets
from datetime import timedelta
from decimal import Decimal
from urllib.parse import parse_qs, urlencode, urlsplit

import pytest
import requests
from django.contrib.auth.models import Group
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from playwright.sync_api import expect, sync_playwright

from analytical import services as analytical
from analytical.contracts import canonical_hash
from analytical.fixtures import requirement_payload
from analytical.models import AnalyticalTest, Investigation
from assistants.lookups import CLASSES, GROUPS
from assistants.services import change_access, current_access
from assistants.tests.test_trend_lookups import approved, entered
from catalog.evidence import withdraw_evidence
from catalog.services import create_material, create_method, create_specification
from catalog.tests import test_method_evidence as evidence_records
from catalog.tests.factories import approve
from core.models import RuleSet
from core.services import set_pin
from impact.models import Assessment, Item
from laboratory import services as laboratory_services
from laboratory.models import Equipment, ReagentLot
from laboratory.tests import helpers as laboratory
from monitoring import services as monitoring
from monitoring.models import Reading
from monitoring.tests.conftest import log, make_people, make_point, read
from nonconformances.models import Nonconformance
from quality import rejection
from quality.models import Lot, Sample
from quality.services import receive_lot
from reporting import services as reporting
from reporting.services import open_report
from reporting.tests import conftest as certification
from sampling import aliquots, receipts
from sampling.models import ReceiptStatus, SampleAliquot, SamplePreparation, SampleReceipt
from sampling.services import (
    assess_deviation,
    assign_requirements,
    create_plan,
    record_sampling,
)
from stability import services as stability_services
from stability.models import Protocol, StorageLocation, Study
from stability.tests import helpers as stability
from suppliers import qualification as supplier_qualifications
from suppliers.models import Supplier, SupplierQualification
from tests.receipts import on_site_receipt
from trending import services as trending
from trending.tests.conftest import PIN as TREND_PIN
from trending.tests.conftest import make_trend, reviewed_lot

PASSWORD = "Synthetic-assistant-browser-2026!"
PIN = "48261937"
REDIRECT = "http://127.0.0.1:8765/callback"


def mcp(base, token, method, params=None):
    params = dict(params or {})
    params["_meta"] = {
        "io.modelcontextprotocol/protocolVersion": "2026-07-28",
        "io.modelcontextprotocol/clientInfo": {"name": "synthetic-client", "version": "1"},
        "io.modelcontextprotocol/clientCapabilities": {},
    }
    headers = {
        "Authorization": f"Bearer {token}",
        "MCP-Protocol-Version": "2026-07-28",
        "Mcp-Method": method,
        "Accept": "application/json, text/event-stream",
    }
    if method == "tools/call":
        headers["Mcp-Name"] = params["name"]
    body = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params}
    return requests.post(f"{base}/assistant/mcp", json=body, headers=headers, timeout=10)


@pytest.mark.django_db(transaction=True)
def test_a_person_connects_an_assistant_and_ends_it(
    live_server, django_user_model, artifacts, approved_issuer
):
    admin = django_user_model.objects.create_user("admin.test", password=PASSWORD)
    admin.groups.add(Group.objects.get_or_create(name="admin")[0])
    set_pin(actor=admin, pin=PIN, password=PASSWORD)
    person = django_user_model.objects.create_user(
        "quality.test", password=PASSWORD, first_name="Test", last_name="Quality"
    )
    person.groups.add(Group.objects.get_or_create(name="quality")[0])
    change_access(
        actor=admin,
        pin=PIN,
        expected_revision=current_access().revision,
        enabled=True,
        roles=["quality"],
        clients=[
            {
                "client_id": "synthetic-assistant",
                "name": "Synthetic assistant",
                "redirect_uris": [REDIRECT],
            }
        ],
        second_factor_required=False,
        lookups=[
            "lots",
            "samples",
            "aliquots",
            "sampling_plans",
            "preparations",
            "tests",
            "investigations",
            "specifications",
            "methods",
            "method_evidence",
            "certificates",
            "stability",
            "equipment",
            "reagents",
            "suppliers",
            "impact_assessments",
            "nonconformances",
            "monitoring_samples",
            "excursion_investigations",
            "monitoring_points",
            "trend_charts",
            "trend_evaluations",
            "training_records",
            "qualifications",
        ],
        classes=[
            "personnel_records",
            "results",
            "specifications_methods",
            "suppliers_recipients",
            "written_text",
        ],
        reason="Synthetic browser journey",
    )
    rules = RuleSet.objects.create(
        code="synthetic-assistant-journey",
        segment="chemical",
        author=admin,
        status="approved",
        effective_from=timezone.now() - timedelta(hours=1),
        policy={"required_tests": ["assay", "identity"]},
    )
    lot = Lot.objects.create(
        number="LOT-TEST-001", material="Synthetic material", rules=rules, created_by=admin
    )
    # A lot the quality person rejected with a signature.
    set_pin(actor=person, pin=PIN, password=PASSWORD)
    refused_lot = Lot.objects.create(
        number="LOT-TEST-REJECTED",
        material="Synthetic material",
        rules=rules,
        created_by=admin,
    )
    rejection.reject_lot(
        actor=person,
        pin=PIN,
        lot=refused_lot,
        expected_revision=refused_lot.revision,
        grounds="receipt",
        reason="Synthetic: two containers arrived open.",
        reference="NCR-SYN-0001",
        basis=rejection.rejection_preview(refused_lot).basis,
    )
    sample = Sample.objects.create(
        lot=lot, reference="SMP-TEST-001", collected_at=timezone.now(), created_by=admin
    )
    fridge = StorageLocation.objects.create(
        code="FRIDGE-TEST", name="Synthetic refrigerator", condition="2–8 °C", created_by=admin
    )
    # Minutes in the past: the database refuses a preparation after its own clock, which can lag
    # this process's.
    portioned = Sample.objects.create(
        lot=lot,
        reference="SMP-TEST-002",
        collected_at=timezone.now() - timedelta(minutes=3),
        created_by=admin,
    )
    SampleReceipt.objects.create(
        sample=portioned,
        received_at=timezone.now() - timedelta(minutes=2),
        received_by=admin,
        quantity=Decimal("50"),
        quantity_unit="g",
        identity_ok=True,
        container_ok=True,
        quantity_ok=True,
        condition="kept",
        location=fridge,
        status=ReceiptStatus.ACCEPTED,
    )
    aliquot = SampleAliquot.objects.create(
        sample=portioned,
        number=1,
        identifier="SMP-TEST-002-A1",
        quantity=Decimal("5"),
        quantity_unit="g",
        purpose="Synthetic: for the assay, in duplicate",
        location=fridge,
        taken_at=timezone.now() - timedelta(minutes=1),
        taken_by=admin,
    )
    # A second aliquot, withdrawn as recorded in error with a reason.
    withdrawn_aliquot = SampleAliquot.objects.create(
        sample=portioned,
        number=2,
        identifier="SMP-TEST-002-A2",
        quantity=Decimal("5"),
        quantity_unit="g",
        purpose="Synthetic assay portion",
        location=fridge,
        taken_at=aliquot.taken_at,
        taken_by=admin,
    )
    aliquot_reason = "Synthetic: portion recorded twice"
    aliquots.withdraw_aliquot(actor=person, aliquot=withdrawn_aliquot, reason=aliquot_reason)
    # A third, moved and then used up, each with a reason.
    used_aliquot = SampleAliquot.objects.create(
        sample=portioned,
        number=3,
        identifier="SMP-TEST-002-A3",
        quantity=Decimal("5"),
        quantity_unit="g",
        purpose="Synthetic assay portion",
        location=fridge,
        taken_at=aliquot.taken_at,
        taken_by=admin,
    )
    shelf = StorageLocation.objects.create(
        code="SYN-SHELF-B",
        name="Synthetic shelf",
        condition="15–25 °C",
        created_by=admin,
    )
    move_reason = "Synthetic: brought to the bench shelf"
    aliquots.move_aliquot(actor=person, aliquot=used_aliquot, to_location=shelf, reason=move_reason)
    used_reason = "Synthetic: all of it went into the assay"
    aliquots.use_up_aliquot(actor=person, aliquot=used_aliquot, reason=used_reason)
    # A sample rejected on receipt, then moved and disposed of, each with a reason.
    refused_sample = Sample.objects.create(
        lot=lot,
        reference="SMP-TEST-003",
        collected_at=portioned.collected_at,
        created_by=admin,
    )
    refused_receipt = SampleReceipt.objects.create(
        sample=refused_sample,
        received_at=timezone.now() - timedelta(minutes=2),
        received_by=admin,
        quantity=Decimal("50"),
        quantity_unit="g",
        identity_ok=True,
        container_ok=False,
        quantity_ok=True,
        condition="kept",
        observations="Synthetic: cap loose",
        location=fridge,
        status=ReceiptStatus.PENDING,
    )
    # Only a signed assessment decides a pending receipt.
    sample_assessment = "Synthetic: the contents were exposed"
    receipts.assess_receipt(
        actor=person,
        pin=PIN,
        receipt=refused_receipt,
        expected_revision=refused_receipt.revision,
        accept=False,
        reason=sample_assessment,
    )
    sample_move = "Synthetic: put with the rejected samples"
    receipts.move_sample(actor=person, sample=refused_sample, to_location=shelf, reason=sample_move)
    sample_reason = "Synthetic: container leaked, nothing left to test"
    receipts.dispose_sample(
        actor=person, sample=refused_sample, method="Synthetic incineration", reason=sample_reason
    )
    preparation = SamplePreparation.objects.create(
        sample=portioned,
        aliquot=aliquot,
        procedure="SYN-PROC-GRIND",
        procedure_version="2",
        work="Synthetic grinding of the portion.",
        prepared_at=aliquot.taken_at,
        prepared_by=admin,
        recorded_by=admin,
        reason="Synthetic: ground for the assay",
    )
    # A second preparation, corrected with a reason.
    corrected_preparation = SamplePreparation.objects.create(
        sample=portioned,
        aliquot=aliquot,
        procedure="SYN-PROC-GRIND",
        procedure_version="1",
        work="Synthetic grinding.",
        prepared_at=aliquot.taken_at,
        prepared_by=admin,
        recorded_by=admin,
        reason="Synthetic browser journey",
    )
    preparation_correction_reason = "Synthetic: version 2 was used"
    preparation_correction = SamplePreparation.objects.create(
        sample=portioned,
        aliquot=aliquot,
        procedure="SYN-PROC-GRIND",
        procedure_version="2",
        work="Synthetic grinding.",
        prepared_at=aliquot.taken_at,
        prepared_by=admin,
        recorded_by=admin,
        reason=preparation_correction_reason,
        corrects=corrected_preparation,
    )
    # A third preparation, withdrawn with a reason.
    withdrawn_preparation = SamplePreparation.objects.create(
        sample=portioned,
        aliquot=aliquot,
        procedure="SYN-PROC-GRIND",
        procedure_version="2",
        work="Synthetic grinding recorded twice.",
        prepared_at=aliquot.taken_at,
        prepared_by=admin,
        recorded_by=admin,
        reason="Synthetic browser journey",
    )
    preparation_reason = "Synthetic: recorded twice by mistake"
    preparation_withdrawal = SamplePreparation.objects.create(
        sample=portioned,
        aliquot=aliquot,
        procedure="SYN-PROC-GRIND",
        procedure_version="2",
        work="Synthetic grinding recorded twice.",
        prepared_at=aliquot.taken_at,
        prepared_by=admin,
        recorded_by=admin,
        reason=preparation_reason,
        corrects=withdrawn_preparation,
        withdrawn=True,
    )
    payload = requirement_payload("assay")
    test = AnalyticalTest.objects.create(
        lot=lot,
        sample=sample,
        test_code="assay",
        requirement=payload,
        requirement_hash=canonical_hash(payload),
        created_by=admin,
    )
    # An identity result of 1.50 against limits of 0.90 to 1.10, as submitted by an analyst,
    # and the investigation its submission opens.
    analyst = django_user_model.objects.create_user(
        "analyst.test", password=PASSWORD, first_name="Test", last_name="Analyst"
    )
    analyst.groups.add(Group.objects.get_or_create(name="analyst")[0])
    identity = requirement_payload("identity")
    failed = AnalyticalTest.objects.create(
        lot=lot,
        sample=sample,
        test_code="identity",
        requirement=identity,
        requirement_hash=canonical_hash(identity),
        state=AnalyticalTest.State.SUBMITTED,
        mean_value=Decimal("1.50"),
        reportable_value=Decimal("1.50"),
        reportable_text="1.50",
        conforms=False,
        evaluated_at=timezone.now(),
        submitted_by=analyst,
        created_by=analyst,
    )
    investigation = Investigation.objects.create(
        lot=lot,
        test=failed,
        trigger="Out-of-specification identity result 1.50",
        opened_by=analyst,
    )
    entry = analytical.add_entry(
        actor=analyst,
        investigation=investigation,
        kind="assessment",
        text="Synthetic: weighing and dilution checked, no error.",
        external_reference="DEV-SYN-0042",
    )
    material = create_material(
        actor=person,
        code="mat-test-001",
        name="Synthetic material",
        kind="raw_material",
        reason="Synthetic browser journey",
    )
    plan, _draft = create_plan(
        actor=person,
        code="plan-test-001",
        title="Synthetic sampling plan",
        material=material,
        stage="incoming",
        reason="Synthetic browser journey",
        basis="sqrt_plus_one",
        minimum_quantity=Decimal("50"),
        quantity_unit="g",
        instructions="Synthetic instructions.",
        rationale="Synthetic rationale.",
        effective_from=timezone.now() - timedelta(days=1),
        effective_until=timezone.now() + timedelta(days=365),
    )
    specification, _draft = create_specification(
        actor=person,
        code="spec-test-001",
        title="Synthetic specification",
        material=material,
        stage="incoming",
        scope="general",
        basis="Synthetic limits for a browser journey",
        effective_from=timezone.now() - timedelta(days=1),
        effective_until=timezone.now() + timedelta(days=365),
        reason="Synthetic browser journey",
    )
    method, _draft = create_method(
        actor=person,
        code="method-test-001",
        title="Synthetic method",
        technique="HPLC-UV",
        document_ref="SOP-SYN-001 rev 1",
        suitability_kind="validation",
        suitability_ref="VAL-SYN-001",
        effective_from=timezone.now() - timedelta(days=1),
        effective_until=timezone.now() + timedelta(days=365),
        reason="Synthetic browser journey",
    )
    # A certificate series opened for a released lot and not yet issued (reporting.services).
    certificate = open_report(
        actor=person,
        lot=Lot.objects.create(
            number="LOT-TEST-002",
            material="Synthetic material",
            rules=rules,
            state="released",
            created_by=admin,
        ),
        recipient="Synthetic Customer A",
    )
    # A certificate issued with remarks. The numeric entry its lot is made with is for development.
    certifiers = {
        name: certification.make_user(django_user_model, f"cert-{name}", name)
        for name in ("analyst", "reviewer", "quality")
    }
    with override_settings(DEBUG=True):
        certified_lot = certification.build_lot(certifiers, "LOT-TEST-003")
    certificate_remarks = "Synthetic: made to order PO-SYN-0001."
    remarked_certificate = reporting.issue_report(
        actor=certifiers["quality"],
        pin=certification.PIN,
        lot=certified_lot,
        recipient="Synthetic Customer A",
        evidence_hash=reporting.preview(certified_lot)[1],
        reason="Synthetic browser journey",
        remarks=certificate_remarks,
    )
    # An active stability study of the first lot on an approved protocol.
    study = Study.objects.create(
        identifier="STB-TEST-001",
        protocol=Protocol.objects.create(
            code="STAB-TEST",
            title="Synthetic stability protocol",
            product="Synthetic material",
            document_ref="DOC-SYN-STAB r1",
            basis="Synthetic basis",
            author=admin,
            state="approved",
        ),
        lot=lot,
        container_closure="Synthetic container",
        start_date=timezone.localdate(),
        rule_basis="synthetic-assistant-journey v1 r1",
        created_by=admin,
    )
    # A second study with a reviewed result at its first time point, its second one pulled late
    # and then missed and none at its third, terminated before that one was due.
    plan_author = person
    stability_people = {}
    for name, roles in laboratory.ROLES.items():
        person = django_user_model.objects.create_user(
            username=f"synthetic_stb_{name}", password=PASSWORD
        )
        person.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in roles])
        if name not in ("auditor", "admin"):
            set_pin(actor=person, pin=laboratory.PIN, password=PASSWORD)
        stability_people[name] = person
    # A second plan of the same material whose version another quality person approved.
    approved_plan, plan_version = create_plan(
        actor=plan_author,
        code="plan-test-002",
        title="Synthetic approved plan",
        material=material,
        stage="in_process",
        reason="Synthetic browser journey",
        basis="sqrt_plus_one",
        minimum_quantity=Decimal("50"),
        quantity_unit="g",
        instructions="Synthetic: clean scoop, top and bottom",
        rationale="Synthetic: uniform in three lots",
        effective_from=timezone.now() - timedelta(days=1),
        effective_until=timezone.now() + timedelta(days=365),
    )
    approve(plan_version, stability_people["quality"], pin=laboratory.PIN)
    # A second method whose version another quality person approved, with a summary.
    approved_method, method_version = create_method(
        actor=plan_author,
        code="method-test-002",
        title="Synthetic approved method",
        technique="HPLC-UV",
        document_ref="SOP-SYN-002 rev 1",
        suitability_kind="validation",
        suitability_ref="VAL-SYN-002",
        summary="Synthetic: dilute, filter and inject twice",
        effective_from=timezone.now() - timedelta(days=1),
        effective_until=timezone.now() + timedelta(days=365),
        reason="Synthetic browser journey",
    )
    approve(method_version, stability_people["quality"], pin=laboratory.PIN)
    # An approved record of the evidence for that method.
    evidence_record = evidence_records.record(
        plan_author,
        approved_method,
        title="Synthetic: validation of the assay in coated tablets",
        procedure_ref="SOP-SYN-002 draft C",
        source="Synthetic compendium 3, text 2.1",
        protocol_ref="VP-SYN-002 rev 1",
        report_ref="VR-SYN-002 rev 4",
        intended_use="Synthetic: release of coated tablets, 80 to 120 % of the claim.",
        statement="Synthetic: suitable for tablets, 80 to 120 %.",
        deviations="Synthetic: one series was run a day late, without effect on recovery.",
    )
    evidence_records.characteristic(plan_author, evidence_record)
    evidence_records.approve_record(
        evidence_record, stability_people["quality"], pin=laboratory.PIN
    )
    # Another one that quality approved and then withdrew with a signed reason.
    withdrawn_record = evidence_records.record(plan_author, approved_method)
    evidence_records.characteristic(plan_author, withdrawn_record)
    withdrawn_record = evidence_records.approve_record(
        withdrawn_record, stability_people["quality"], pin=laboratory.PIN
    )
    withdraw_evidence(
        actor=stability_people["quality"],
        pin=laboratory.PIN,
        evidence=withdrawn_record,
        expected_revision=withdrawn_record.revision,
        reason="Synthetic: the reference used in the study was mislabelled.",
    )
    tested_study, _config = stability.specified_study(stability_people, intervals=(30, 60, 300))
    (stability_test,) = stability.assign(
        stability_people, stability.pulled(stability_people, tested_study, 30)
    )
    stability.reviewed(stability_people, stability_test, "100.2")
    missed_pull = tested_study.pulls.get(timepoint__interval_days=60)
    pull_deviation = "Synthetic: pulled after the holiday"
    missed_pull = stability_services.record_pull(
        actor=stability_people["analyst"],
        pull=missed_pull,
        pulled_on=timezone.localdate(),
        quantity=Decimal("5"),
        quantity_unit="g",
        storage_location="Synthetic shelf",
        reason="Synthetic pull",
        deviation_reason=pull_deviation,
    )
    missed_reason = "Synthetic: the chamber was out of service"
    stability_services.mark_pull_missed(
        actor=stability_people["analyst"], pull=missed_pull, reason=missed_reason
    )
    tested_study.refresh_from_db()
    closing_reason = "Synthetic: development of this strength ended"
    stability_services.close_study(
        actor=stability_people["quality"],
        pin=laboratory.PIN,
        study=tested_study,
        expected_revision=tested_study.revision,
        outcome=Study.State.TERMINATED,
        reason=closing_reason,
    )
    # A balance never calibrated, another one taken out of service with a reason, a reagent lot
    # awaiting release and another one rejected with a reason.
    balance = Equipment.objects.create(
        asset_id="BAL-TEST-001",
        description="Synthetic balance",
        category="balance",
        created_by=admin,
    )
    service_reason = "Synthetic: the reading drifts after the move"
    laboratory_services.take_out_of_service(
        actor=analyst,
        equipment=Equipment.objects.create(
            asset_id="BAL-TEST-002",
            description="Synthetic balance out of service",
            category="balance",
            created_by=admin,
        ),
        reason=service_reason,
    )
    reagent = ReagentLot.objects.create(
        identifier="RG-TEST-001",
        kind="reagent",
        name="Synthetic buffer",
        lot_number="SUP-TEST-1",
        received_on=timezone.localdate(),
        expiry_date=timezone.localdate() + timedelta(days=90),
        recorded_by=admin,
    )
    rejection_reason = "Synthetic: the seal was broken on receipt"
    laboratory_services.reject_reagent(
        actor=analyst,
        reagent=ReagentLot.objects.create(
            identifier="RG-TEST-002",
            kind="reagent",
            name="Synthetic buffer rejected",
            lot_number="SUP-TEST-2",
            received_on=timezone.localdate(),
            expiry_date=timezone.localdate() + timedelta(days=90),
            recorded_by=admin,
        ),
        reason=rejection_reason,
    )
    # A supplier whose qualification evidence awaits its approval signature, beside an earlier
    # qualification revoked with a signed reason.
    supplier = Supplier.objects.create(
        code="sup-test-001",
        name="Synthetic Supply Company",
        location="Synthetic Town",
        created_by=admin,
    )
    supplier_revoked, _waiting = (
        SupplierQualification.objects.create(
            supplier=supplier,
            material=material,
            test_codes=["assay"],
            basis="Synthetic comparison of three lots",
            evidence_ref=evidence_ref,
            valid_from=timezone.localdate(),
            valid_until=timezone.localdate() + timedelta(days=365),
            recorded_by=admin,
        )
        for evidence_ref in ("SQR-TEST-0", "SQR-TEST-1")
    )
    supplier_reason = "Synthetic: the site moved to another town"
    quality = django_user_model.objects.get(username="quality.test")
    for service, reason in (
        (supplier_qualifications.approve_qualification, "Synthetic approval"),
        (supplier_qualifications.revoke_qualification, supplier_reason),
    ):
        supplier_revoked = service(
            actor=quality,
            pin=PIN,
            qualification=supplier_revoked,
            expected_revision=supplier_revoked.revision,
            reason=reason,
        )
    # An open assessment of what the balance's failed check affected.
    assessment = Assessment.objects.create(
        cause="equipment",
        equipment=balance,
        title="Synthetic balance check out of tolerance",
        description="Synthetic: the weekly check failed.",
        found_on=timezone.localdate(),
        period_from=timezone.localdate() - timedelta(days=7),
        period_until=timezone.localdate(),
        started_by=admin,
    )
    # The lot is in it, decided as affected; a record is added undecided.
    assessed = Item.objects.create(
        assessment=assessment,
        kind="lot",
        lot=lot,
        origin="added",
        basis="Synthetic basis",
        added_by=admin,
    )
    assessed.decision = "affected"
    assessed.rationale = "Synthetic: weighed on the balance"
    assessed.follow_up = "Synthetic: weigh the lot again"
    assessed.decided_by, assessed.decided_at = admin, timezone.now()
    assessed.revision += 1
    assessed.save()
    # The nonconformance raised with it in the laboratory's quality system.
    Nonconformance.objects.create(
        assessment=assessment,
        system="Synthetic QMS",
        number="NC-SYN-0500",
        link="https://qms.example.test/nc/500",
        step="start",
        recorded_by=admin,
    )
    # A monitoring sample with an excursion awaiting review, and its open investigation.
    em_people = make_people(django_user_model)
    em_point, _limits = make_point(
        em_people, code="SYN-EM-01", description="Synthetic: 1 m above the floor, by the door"
    )
    old_point, _limits = make_point(em_people, code="SYN-EM-02")
    old_point.refresh_from_db()
    monitoring.retire_point(
        actor=em_people["author"],
        point=old_point,
        expected_revision=old_point.revision,
        reason="Synthetic: the room was rebuilt",
    )
    em_sample = log(em_people, em_point, note="Synthetic: media lot SYN-TSA-01")
    read(em_people, em_sample, {"viable-air": ("", "51")})
    em_sample.refresh_from_db()
    correction_reason = "Synthetic: the digits were swapped"
    monitoring.correct_reading(
        actor=em_people["analyst"],
        reading=Reading.objects.get(sample=em_sample),
        expected_revision=em_sample.revision,
        qualifier="",
        value=Decimal("15"),
        reason=correction_reason,
    )
    em_investigation = monitoring.open_investigation(
        actor=em_people["quality3"],
        readings=[Reading.objects.get(sample=em_sample, replaced_by__isnull=True).pk],
        reason="Synthetic excursion",
    )
    monitoring.record_findings(
        actor=em_people["quality3"],
        investigation=em_investigation,
        expected_revision=em_investigation.revision,
        reason="Synthetic findings",
        laboratory_check="Synthetic: incubation records checked, no error.",
        cause="Synthetic: door left open during an intervention.",
    )
    # A trend chart with approved limits, a result beyond them and its open evaluation.
    trend = make_trend(django_user_model, prefix="synthetic_tr_")
    chart = trending.create_chart(
        actor=trend["people"]["author"], line=trend["line"], reason="Follow the assay"
    )
    approved(trend["people"], entered(trend["people"], chart))
    chart_title = chart.title  # read here: the browser steps run in an async context
    beyond = reviewed_lot(trend, "103.0")
    beyond_lot = beyond.lot.number
    # A sample taken with a deviation that quality accepted.
    deviating_lot = receive_lot(
        actor=trend["people"]["receiver"],
        number="LOT-TEST-DEVIATION",
        material="Synthetic trend substance",
        rules=trend["rules"],
        reason="Synthetic receipt",
        receipt=on_site_receipt(),
    )
    assign_requirements(
        actor=trend["people"]["analyst"],
        lot=deviating_lot,
        material=trend["material"],
        stage="incoming",
        reason="Assign approved synthetic policy",
    )
    sampling_reason = "Synthetic: sampled on the day of receipt"
    sampling_deviation = "Synthetic: sampled at the dock, the booth was closed"
    deviating = record_sampling(
        actor=trend["people"]["analyst"],
        lot=deviating_lot,
        reference="SMP-TEST-DEVIATION",
        sampled_at=timezone.now(),
        containers_total=1,
        containers_sampled=1,
        container_ids="SYN-C001",
        quantity=Decimal("10"),
        quantity_unit="g",
        location="Synthetic dock",
        deviation=sampling_deviation,
        reason=sampling_reason,
    )
    sampling_decision = "Synthetic: the container stayed closed until the booth was free"
    assess_deviation(
        actor=trend["people"]["quality3"],
        pin=TREND_PIN,
        review=deviating.deviation_review,
        expected_revision=deviating.deviation_review.revision,
        accept=True,
        reason=sampling_decision,
    )
    evaluation = trending.open_evaluation(
        actor=trend["people"]["author"], chart=chart, tests=[beyond.pk], reason="Look into it"
    )
    trending.record_findings(
        actor=trend["people"]["quality3"],
        evaluation=evaluation,
        expected_revision=evaluation.revision,
        reason="Synthetic findings",
        laboratory_check="Synthetic: titrant and calculations checked, no error.",
        cause="Synthetic: a new supplier lot of the starting material.",
    )
    # A training record awaiting the trainee's acknowledgement and an approved qualification.
    lab_people = {}
    for name in ("analyst", "reviewer", "quality"):
        member = django_user_model.objects.create_user(
            f"lab.{name}.test", password=laboratory.PASSWORD
        )
        member.groups.add(Group.objects.get_or_create(name=name)[0])
        set_pin(actor=member, pin=laboratory.PIN, password=laboratory.PASSWORD)
        lab_people[name] = member
    training = laboratory.record_training(lab_people, lab_people["analyst"], "HPLC-TEST")
    qualification = laboratory.qualify_analyst(lab_people, lab_people["analyst"], "HPLC-TEST")
    # Another one, revoked with a signed reason.
    revoked = laboratory.qualify_analyst(lab_people, lab_people["analyst"], "KF-TEST")
    revocation_reason = "Synthetic: the method changed and retraining is due"
    laboratory_services.revoke_qualification(
        actor=lab_people["quality"],
        pin=laboratory.PIN,
        qualification=revoked,
        expected_revision=revoked.revision,
        reason=revocation_reason,
    )
    base = live_server.url
    resource = f"{base}/assistant/mcp"
    verifier = secrets.token_urlsafe(48)
    challenge = (
        base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    )
    query = urlencode(
        {
            "response_type": "code",
            "client_id": "synthetic-assistant",
            "redirect_uri": REDIRECT,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "resource": resource,
            "state": "synthetic-state",
        }
    )
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(headless=True)
        page = browser.new_page(viewport={"width": 1280, "height": 1000})
        page.goto(f"{base}/assistant/authorize?{query}")
        page.get_by_label(re.compile(r"^Username\b")).fill("quality.test")
        page.get_by_label(re.compile(r"^Password\b")).fill(PASSWORD)
        page.get_by_role("button", name="Sign in", exact=True).click()
        expect(page.get_by_role("heading", name="Connect an assistant")).to_be_visible()
        expect(page.get_by_text("cannot change or sign anything", exact=False)).to_be_visible()
        expect(page.get_by_text(GROUPS["lots"], exact=False)).to_be_visible()
        expect(page.get_by_text(GROUPS["samples"], exact=False)).to_be_visible()
        expect(page.get_by_text(GROUPS["aliquots"], exact=False)).to_be_visible()
        expect(page.get_by_text(GROUPS["sampling_plans"], exact=False)).to_be_visible()
        expect(page.get_by_text(GROUPS["preparations"], exact=False)).to_be_visible()
        expect(page.get_by_text(GROUPS["tests"], exact=False)).to_be_visible()
        expect(page.get_by_text(GROUPS["investigations"], exact=False)).to_be_visible()
        expect(page.get_by_text(GROUPS["specifications"], exact=False)).to_be_visible()
        expect(page.get_by_text(GROUPS["methods"], exact=False)).to_be_visible()
        expect(page.get_by_text(GROUPS["method_evidence"], exact=False)).to_be_visible()
        expect(page.get_by_text(GROUPS["certificates"], exact=False)).to_be_visible()
        expect(page.get_by_text(GROUPS["stability"], exact=False)).to_be_visible()
        expect(page.get_by_text(GROUPS["equipment"], exact=False)).to_be_visible()
        expect(page.get_by_text(GROUPS["reagents"], exact=False)).to_be_visible()
        expect(page.get_by_text(GROUPS["suppliers"], exact=False)).to_be_visible()
        expect(page.get_by_text(GROUPS["impact_assessments"], exact=False)).to_be_visible()
        expect(page.get_by_text(GROUPS["nonconformances"], exact=False)).to_be_visible()
        expect(page.get_by_text(GROUPS["monitoring_samples"], exact=False)).to_be_visible()
        expect(page.get_by_text(GROUPS["excursion_investigations"], exact=False)).to_be_visible()
        expect(page.get_by_text(GROUPS["monitoring_points"], exact=False)).to_be_visible()
        expect(page.get_by_text(GROUPS["trend_charts"], exact=False)).to_be_visible()
        expect(page.get_by_text(GROUPS["trend_evaluations"], exact=False)).to_be_visible()
        expect(page.get_by_text(GROUPS["training_records"], exact=False)).to_be_visible()
        expect(page.get_by_text(GROUPS["qualifications"], exact=False)).to_be_visible()
        expect(page.get_by_text(CLASSES["personnel_records"], exact=False)).to_be_visible()
        expect(page.get_by_text(CLASSES["results"], exact=False)).to_be_visible()
        expect(page.get_by_text(CLASSES["specifications_methods"], exact=False)).to_be_visible()
        expect(page.get_by_text(CLASSES["suppliers_recipients"], exact=False)).to_be_visible()
        expect(page.get_by_text(CLASSES["written_text"], exact=False)).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-approval.png"), full_page=True)
        with page.expect_request(lambda r: r.url.startswith(REDIRECT)) as sent:
            page.get_by_role("button", name="Approve", exact=True).click()
        returned = parse_qs(urlsplit(sent.value.url).query)
        assert returned["state"] == ["synthetic-state"] and returned["iss"] == [base]

        tokens = requests.post(
            f"{base}/assistant/token",
            data={
                "grant_type": "authorization_code",
                "client_id": "synthetic-assistant",
                "code": returned["code"][0],
                "redirect_uri": REDIRECT,
                "code_verifier": verifier,
                "resource": resource,
            },
            timeout=10,
        ).json()
        answer = mcp(base, tokens["access_token"], "tools/call", {"name": "who_am_i"}).json()
        assert answer["result"]["structuredContent"]["username"] == "quality.test"
        found = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_lot", "arguments": {"number": lot.number}},
        ).json()["result"]["structuredContent"]
        assert found == {
            "number": "LOT-TEST-001",
            "qc_state": "Quarantine",
            "url": base + reverse("quality:lot_detail", args=[lot.pk]),
            # The class of text that people wrote is on. A lot in quarantine has no decision.
            "decision_reason": None,
        }
        page.goto(found["url"])
        expect(page.get_by_text("LOT-TEST-001").first).to_be_visible()
        rejected = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_lot", "arguments": {"number": refused_lot.number}},
        ).json()["result"]["structuredContent"]
        assert rejected == {
            "number": "LOT-TEST-REJECTED",
            "qc_state": "Rejected",
            "url": base + reverse("quality:lot_detail", args=[refused_lot.pk]),
            "decision_reason": "Synthetic: two containers arrived open.",
        }
        page.goto(rejected["url"])
        decision = page.get_by_role("region", name="Rejection")
        expect(decision.get_by_text(rejected["decision_reason"], exact=True)).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-rejected-lot-page.png"), full_page=True)
        held = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_sample", "arguments": {"reference": sample.reference}},
        ).json()["result"]["structuredContent"]
        assert held == {
            "reference": "SMP-TEST-001",
            "state": "Not received",
            "lot_number": "LOT-TEST-001",
            "url": base + reverse("sampling:sample_detail", args=[sample.pk]),
            "sampling_reason": None,
            "sampling_deviation": None,
            "sampling_assessment": None,
            "sampling_assessment_reason": None,
            "receipt_observations": None,
            "receipt_assessment_reason": None,
            "disposal_reason": None,
            "last_move_reason": None,
        }
        page.goto(held["url"])
        expect(page.get_by_text("SMP-TEST-001").first).to_be_visible()
        expect(page.get_by_text("Not received").first).to_be_visible()
        # The one disposed of gives the reasons its page shows, also of its move before, what was
        # observed on its receipt and why quality rejected it. In this window Custody has no room
        # for its Reason column; History shows them.
        gone = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_sample", "arguments": {"reference": refused_sample.reference}},
        ).json()["result"]["structuredContent"]
        assert (gone["state"], gone["disposal_reason"]) == ("Disposed of", sample_reason)
        assert gone["last_move_reason"] == sample_move
        assert gone["receipt_observations"] == "Synthetic: cap loose"
        assert gone["receipt_assessment_reason"] == sample_assessment
        page.goto(gone["url"])
        expect(page.get_by_text("Disposed of", exact=True).first).to_be_visible()
        step = page.locator("[data-audit-action='sample.disposed']")
        expect(step.get_by_text(sample_reason)).to_be_visible()
        step = page.locator("[data-audit-action='sample.moved']")
        expect(step.get_by_text(sample_move)).to_be_visible()
        step = page.locator("[data-audit-action='signed.rejected']")
        expect(step.get_by_text(sample_assessment)).to_be_visible()
        expect(page.get_by_text("Synthetic: cap loose")).to_have_count(1)
        expect(page.get_by_text("Synthetic: cap loose")).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-sample-disposal-page.png"), full_page=True)
        # One taken with a deviation gives the reason of its sampling record, the deviation and
        # what quality signed on it as the sampling page of its lot shows them, which the page of
        # the sample links to.
        deviated = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_sample", "arguments": {"reference": "SMP-TEST-DEVIATION"}},
        ).json()["result"]["structuredContent"]
        assert deviated["sampling_reason"] == sampling_reason
        assert deviated["sampling_deviation"] == sampling_deviation
        assert deviated["sampling_assessment"] == "Accepted by quality"
        assert deviated["sampling_assessment_reason"] == sampling_decision
        page.goto(deviated["url"])
        page.get_by_role("main").get_by_role("link", name="LOT-TEST-DEVIATION").first.click()
        records = page.get_by_role("region", name="Sampling records")
        expect(records.get_by_text(sampling_deviation)).to_be_visible()
        expect(records.get_by_text("Accepted by quality")).to_be_visible()
        step = page.locator("[data-audit-action='signed.accepted']")
        expect(step.get_by_text(sampling_decision)).to_be_visible()
        step = page.locator("[data-audit-action='sampling.recorded']")
        expect(step.get_by_text(sampling_reason)).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-sampling-page.png"), full_page=True)
        portion = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_aliquot", "arguments": {"identifier": aliquot.identifier}},
        ).json()["result"]["structuredContent"]
        assert portion == {
            "identifier": "SMP-TEST-002-A1",
            "state": "Stored",
            "sample_reference": "SMP-TEST-002",
            "lot_number": "LOT-TEST-001",
            "url": base + reverse("sampling:aliquot_detail", args=[aliquot.pk]),
            "purpose": "Synthetic: for the assay, in duplicate",
            "used_up_reason": None,
            "disposal_reason": None,
            "withdrawal_reason": None,
            "last_move_reason": None,
        }
        page.goto(portion["url"])
        expect(page.get_by_text("SMP-TEST-002-A1").first).to_be_visible()
        expect(page.get_by_text("Stored", exact=True).first).to_be_visible()
        # What it is for, as Details of the page shows it.
        fact = page.locator("dl.vr-facts > div").filter(has=page.get_by_text("What it is for"))
        expect(fact.locator("dd")).to_have_text(portion["purpose"])
        page.screenshot(path=str(artifacts / "assistant-aliquot-page.png"), full_page=True)
        # The withdrawn one gives the reason its page shows. In this window Custody has no room for
        # its Reason column; History shows it.
        ended = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_aliquot", "arguments": {"identifier": withdrawn_aliquot.identifier}},
        ).json()["result"]["structuredContent"]
        assert (ended["state"], ended["withdrawal_reason"]) == ("Withdrawn", aliquot_reason)
        page.goto(ended["url"])
        expect(page.get_by_text("Withdrawn", exact=True).first).to_be_visible()
        step = page.locator("[data-audit-action='aliquot.withdrawn']")
        expect(step.get_by_text(aliquot_reason)).to_be_visible()
        page.screenshot(
            path=str(artifacts / "assistant-aliquot-withdrawal-page.png"), full_page=True
        )
        # So does the one used up, under the name of that end, with the reason it was moved before.
        spent = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_aliquot", "arguments": {"identifier": used_aliquot.identifier}},
        ).json()["result"]["structuredContent"]
        assert (spent["state"], spent["used_up_reason"]) == ("Used up", used_reason)
        assert (spent["disposal_reason"], spent["withdrawal_reason"]) == (None, None)
        assert spent["last_move_reason"] == move_reason
        page.goto(spent["url"])
        expect(page.get_by_text("Used up", exact=True).first).to_be_visible()
        step = page.locator("[data-audit-action='aliquot.used_up']")
        expect(step.get_by_text(used_reason)).to_be_visible()
        step = page.locator("[data-audit-action='aliquot.moved']")
        expect(step.get_by_text(move_reason)).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-aliquot-used-up-page.png"), full_page=True)
        planned = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_sampling_plan", "arguments": {"code": plan.code}},
        ).json()["result"]["structuredContent"]
        assert planned == {
            "code": "plan-test-001",
            "material_code": "mat-test-001",
            "stage": "Incoming material",
            "status": "No approved version",
            "draft_pending": True,
            "url": base + reverse("sampling:plan", args=[plan.pk]),
            # Nothing of the draft.
            "version_in_force": None,
            "instructions": None,
            "rationale": None,
        }
        page.goto(planned["url"])
        expect(page.get_by_role("heading", name="plan-test-001")).to_be_visible()
        expect(page.get_by_text("Incoming material").first).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-plan-page.png"), full_page=True)
        page.goto(base + reverse("sampling:plans") + "?q=plan-test-001")
        row = page.get_by_role("row").filter(has_text="plan-test-001")
        expect(row.get_by_text("No approved version")).to_be_visible()
        expect(row.get_by_text("Draft pending")).to_be_visible()
        # The text of an approved version in force comes with its number.
        in_force = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_sampling_plan", "arguments": {"code": approved_plan.code}},
        ).json()["result"]["structuredContent"]
        assert in_force == {
            "code": "plan-test-002",
            "material_code": "mat-test-001",
            "stage": "In-process",
            "url": base + reverse("sampling:plan", args=[approved_plan.pk]),
            "status": "Has approved version",
            "draft_pending": False,
            "version_in_force": 1,
            "instructions": "Synthetic: clean scoop, top and bottom",
            "rationale": "Synthetic: uniform in three lots",
        }
        page.goto(in_force["url"])
        version = page.get_by_role("region", name="Version 1")
        for text in (in_force["instructions"], in_force["rationale"]):
            expect(version.get_by_role("definition").filter(has_text=text)).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-plan-approved-page.png"), full_page=True)
        prepared = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_preparation", "arguments": {"identifier": preparation.identifier}},
        ).json()["result"]["structuredContent"]
        assert prepared == {
            "identifier": f"PREP-{preparation.pk}",
            "status": "Current",
            "sample_reference": "SMP-TEST-002",
            "aliquot_identifier": "SMP-TEST-002-A1",
            "lot_number": "LOT-TEST-001",
            "url": base + reverse("sampling:preparation_detail", args=[preparation.pk]),
            "procedure": "SYN-PROC-GRIND",
            "procedure_version": "2",
            "work": "Synthetic grinding of the portion.",
            "reason": "Synthetic: ground for the assay",
            "corrected_by": None,
            "withdrawal": None,
        }
        page.goto(prepared["url"])
        expect(page.get_by_role("heading", name="Sample preparation")).to_be_visible()
        expect(page.get_by_text(prepared["identifier"], exact=True).first).to_be_visible()
        expect(page.get_by_text("Current", exact=True).first).to_be_visible()
        expect(page.get_by_text("SMP-TEST-002-A1").first).to_be_visible()
        expect(page.get_by_text(prepared["procedure"], exact=True)).to_be_visible()
        expect(page.get_by_text(prepared["work"], exact=True)).to_be_visible()
        expect(page.get_by_text(prepared["reason"], exact=True).first).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-preparation-page.png"), full_page=True)
        # The corrected one names its correction, whose page shows the reason.
        corrected = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {
                "name": "find_preparation",
                "arguments": {"identifier": corrected_preparation.identifier},
            },
        ).json()["result"]["structuredContent"]
        assert (corrected["status"], corrected["withdrawal"]) == ("Superseded", None)
        assert corrected["corrected_by"] == {
            "identifier": preparation_correction.identifier,
            "reason": preparation_correction_reason,
            "url": base + reverse("sampling:preparation_detail", args=[preparation_correction.pk]),
        }
        page.goto(corrected["url"])
        expect(page.get_by_text("Corrected by", exact=True)).to_be_visible()
        page.get_by_role("link", name=preparation_correction.identifier).first.click()
        expect(page).to_have_url(corrected["corrected_by"]["url"])
        expect(page.get_by_text(preparation_correction_reason).first).to_be_visible()
        # The withdrawn one names the record that withdraws it, whose page shows the reason.
        superseded = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {
                "name": "find_preparation",
                "arguments": {"identifier": withdrawn_preparation.identifier},
            },
        ).json()["result"]["structuredContent"]
        assert superseded["status"] == "Superseded"
        assert superseded["work"] == "Synthetic grinding recorded twice."
        assert superseded["withdrawal"] == {
            "identifier": preparation_withdrawal.identifier,
            "reason": preparation_reason,
            "url": base + reverse("sampling:preparation_detail", args=[preparation_withdrawal.pk]),
        }
        page.goto(superseded["url"])
        page.get_by_role("link", name=preparation_withdrawal.identifier).first.click()
        expect(page).to_have_url(superseded["withdrawal"]["url"])
        expect(page.get_by_text("Withdrawn", exact=True).first).to_be_visible()
        expect(page.get_by_text(preparation_reason).first).to_be_visible()
        page.screenshot(
            path=str(artifacts / "assistant-preparation-withdrawal-page.png"), full_page=True
        )
        tested = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_test", "arguments": {"identifier": test.label}},
        ).json()["result"]["structuredContent"]
        assert tested == {
            "identifier": f"T-{test.pk}",
            "test_code": "assay",
            "kind": "Original",
            "state": "Open",
            "lot_number": "LOT-TEST-001",
            "url": base + reverse("analytical:test_detail", args=[test.pk]),
            # The results class is on: an open test has no result yet.
            "reportable_result": None,
            "result_note": None,
            "conformity": None,
            "statement_of_conformity": None,
        }
        page.goto(tested["url"])
        expect(page.get_by_role("heading", name=re.compile(tested["identifier"]))).to_be_visible()
        header = page.locator(".vr-page-meta")
        expect(header.get_by_text("Open", exact=True)).to_be_visible()
        expect(header.get_by_text("LOT-TEST-001")).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-test-page.png"), full_page=True)
        failing = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_test", "arguments": {"identifier": failed.label}},
        ).json()["result"]["structuredContent"]
        assert failing == {
            "identifier": failed.label,
            "test_code": "identity",
            "kind": "Original",
            "state": "Awaiting review",
            "lot_number": "LOT-TEST-001",
            "url": base + reverse("analytical:test_detail", args=[failed.pk]),
            "reportable_result": "1.50 ratio",
            "result_note": None,
            "conformity": "Out of specification",
            "statement_of_conformity": None,
        }
        page.goto(failing["url"])
        reportable = page.locator("dt", has_text="Reportable").locator("+ dd")
        expect(reportable).to_contain_text(failing["conformity"])
        expect(reportable).to_contain_text(failing["reportable_result"])
        page.screenshot(path=str(artifacts / "assistant-test-result-page.png"), full_page=True)
        investigated = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_investigation", "arguments": {"identifier": investigation.label}},
        ).json()["result"]["structuredContent"]
        assert investigated == {
            "identifier": f"INV-{investigation.pk}",
            "status": "Phase I open · lot held",
            "test_identifier": failed.label,
            "test_code": "identity",
            "lot_number": "LOT-TEST-001",
            "url": base + reverse("analytical:investigation_detail", args=[investigation.pk]),
            # The class of text that people wrote is on: the entries as the page shows them,
            # without the reference. An open investigation has no conclusion yet.
            "entries": [{"kind": "Laboratory assessment", "text": entry.text}],
            "outcome": None,
            "assignable_cause": None,
            "conclusion": None,
            "page": 1,
            "next_page": None,
        }
        page.goto(investigated["url"])
        expect(
            page.get_by_role("heading", name=re.compile(investigated["identifier"]))
        ).to_be_visible()
        expect(page.get_by_text(investigated["status"], exact=True).first).to_be_visible()
        header = page.locator(".vr-page-meta")
        expect(header.get_by_text("LOT-TEST-001")).to_be_visible()
        row = page.get_by_role("row", name=re.compile(failed.label))
        expect(row.get_by_text("Out of specification", exact=False)).to_be_visible()
        for shown in investigated["entries"]:
            expect(page.get_by_text(shown["kind"], exact=True)).to_be_visible()
            expect(page.get_by_text(shown["text"], exact=True).first).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-investigation-page.png"), full_page=True)
        specified = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_specification", "arguments": {"code": specification.code}},
        ).json()["result"]["structuredContent"]
        assert specified == {
            "code": "spec-test-001",
            "material_code": "mat-test-001",
            "stage": "Incoming material",
            "status": "No approved version",
            "draft_pending": True,
            "url": base + reverse("catalog:specification", args=[specification.pk]),
            # The specifications and methods class is on: as Title and Scope on the staff page,
            # and no version in force, basis or tests while its only version is a draft.
            "title": specification.title,
            "scope": specification.scope,
            "version_in_force": None,
            "basis": None,
            "tests": None,
            "page": 1,
            "next_page": None,
        }
        page.goto(specified["url"])
        expect(page.get_by_text(specification.title, exact=True).first).to_be_visible()
        expect(page.locator("dt", has_text="Scope").locator("+ dd")).to_have_text(
            specification.scope
        )
        expect(page.get_by_role("heading", name="spec-test-001")).to_be_visible()
        expect(page.locator(".vr-page-meta")).not_to_contain_text("in force")
        expect(page.get_by_text("Incoming material").first).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-specification-page.png"), full_page=True)
        page.goto(base + reverse("catalog:specifications") + "?q=spec-test-001")
        row = page.get_by_role("row").filter(has_text="spec-test-001")
        expect(row.get_by_text("No approved version")).to_be_visible()
        expect(row.get_by_text("Draft pending")).to_be_visible()
        described = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_method", "arguments": {"code": method.code}},
        ).json()["result"]["structuredContent"]
        assert described == {
            "code": "method-test-001",
            "status": "No approved version",
            "draft_pending": True,
            "url": base + reverse("catalog:method", args=[method.pk]),
            # The specifications and methods class is on: as the staff page shows it, and no
            # version in force, technique, controlled procedure, suitability evidence or resources
            # while its only version is a draft.
            "title": method.title,
            "version_in_force": None,
            "technique": None,
            "controlled_procedure": None,
            "suitability_kind": None,
            "suitability_evidence": None,
            "evidence_record": None,
            "resources": None,
            # The class of text that people wrote is on, and nothing of the draft is returned.
            "summary": None,
        }
        page.goto(described["url"])
        expect(page.get_by_text(method.title, exact=True).first).to_be_visible()
        expect(page.get_by_role("heading", name="method-test-001")).to_be_visible()
        expect(page.locator(".vr-page-meta")).not_to_contain_text("in force")
        page.screenshot(path=str(artifacts / "assistant-method-page.png"), full_page=True)
        page.goto(base + reverse("catalog:methods") + "?q=method-test-001")
        row = page.get_by_role("row").filter(has_text="method-test-001")
        expect(row.get_by_text("No approved version")).to_be_visible()
        expect(row.get_by_text("Draft pending")).to_be_visible()
        # The summary of an approved version in force comes with its number.
        summarized = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_method", "arguments": {"code": approved_method.code}},
        ).json()["result"]["structuredContent"]
        assert summarized == {
            "code": "method-test-002",
            "status": "Has approved version",
            "draft_pending": False,
            "url": base + reverse("catalog:method", args=[approved_method.pk]),
            "title": "Synthetic approved method",
            "version_in_force": 1,
            "technique": "HPLC-UV",
            "controlled_procedure": "SOP-SYN-002 rev 1",
            "suitability_kind": "Method validation",
            "suitability_evidence": "VAL-SYN-002",
            "evidence_record": None,
            "resources": [],
            "summary": "Synthetic: dilute, filter and inject twice",
        }
        page.goto(summarized["url"])
        expect(page.locator(".vr-page-meta")).to_contain_text("Version 1 in force")
        version = page.get_by_role("region", name="Version 1")
        expect(
            version.get_by_role("definition").filter(has_text=summarized["summary"])
        ).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-method-approved-page.png"), full_page=True)
        evidenced = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {
                "name": "find_method_evidence",
                "arguments": {"identifier": evidence_record.identifier},
            },
        ).json()["result"]["structuredContent"]
        assert evidenced == {
            "identifier": f"MEV-{evidence_record.pk}",
            "method_code": "method-test-002",
            "state": "Approved",
            "url": base + reverse("catalog:evidence_detail", args=[evidence_record.pk]),
            # The class of text that people wrote is on: as its staff page shows them.
            "title": "Synthetic: validation of the assay in coated tablets",
            "procedure_studied": "SOP-SYN-002 draft C",
            "procedure_source": "Synthetic compendium 3, text 2.1",
            "protocol": "VP-SYN-002 rev 1",
            "report": "VR-SYN-002 rev 4",
            "intended_use": "Synthetic: release of coated tablets, 80 to 120 % of the claim.",
            "conclusion": "Suitable for the intended use",
            "statement": "Synthetic: suitable for tablets, 80 to 120 %.",
            "deviations": "Synthetic: one series was run a day late, without effect on recovery.",
            "characteristics": [
                {
                    "characteristic": "Accuracy: Recovery at 80, 100 and 120 %",
                    "acceptance_criterion": "Mean recovery 98.0 to 102.0 %",
                    "result_obtained": "99.6 %",
                    "criterion": "Met",
                }
            ],
            "withdrawal_reason": None,
        }
        page.goto(evidenced["url"])
        expect(page.locator(".vr-page-meta")).to_contain_text(evidenced["identifier"])
        expect(page.get_by_role("heading", level=1)).to_contain_text(evidenced["title"])
        for said in (
            evidenced["procedure_studied"],
            evidenced["procedure_source"],
            evidenced["protocol"],
            evidenced["report"],
            evidenced["intended_use"],
            evidenced["conclusion"],
            evidenced["statement"],
            evidenced["deviations"],
        ):
            expect(page.get_by_role("definition").filter(has_text=said).first).to_be_visible()
        evaluated = page.get_by_role("table", name="Characteristics evaluated")
        (line,) = evidenced["characteristics"]
        for said in line.values():
            expect(evaluated.locator("tbody tr")).to_contain_text(said)
        page.screenshot(path=str(artifacts / "assistant-method-evidence-page.png"), full_page=True)
        withdrawn_evidence = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {
                "name": "find_method_evidence",
                "arguments": {"identifier": withdrawn_record.identifier},
            },
        ).json()["result"]["structuredContent"]
        assert withdrawn_evidence["state"] == "Withdrawn"
        withdrawal_reason = "Synthetic: the reference used in the study was mislabelled."
        assert withdrawn_evidence["withdrawal_reason"] == withdrawal_reason
        page.goto(withdrawn_evidence["url"])
        withdrawal = page.locator('[data-audit-action="signed.withdrawn"]')
        expect(withdrawal).to_contain_text(withdrawal_reason)
        page.screenshot(
            path=str(artifacts / "assistant-method-evidence-withdrawn-page.png"), full_page=True
        )
        certified = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_certificate", "arguments": {"number": certificate.number}},
        ).json()["result"]["structuredContent"]
        assert certified == {
            "number": "CoA-LOT-TEST-002-1",
            "status": "Not issued",
            "lot_number": "LOT-TEST-002",
            "url": base + reverse("reporting:detail", args=[certificate.pk]),
            # The suppliers and recipients class is on: as Issued to on the staff page.
            "recipient": "Synthetic Customer A",
            # The class of text that people wrote is on. Only an amended or a withdrawn
            # certificate has a reason, and only an issued one can have remarks.
            "amendment_reason": None,
            "withdrawal_reason": None,
            "remarks": None,
        }
        page.goto(certified["url"])
        expect(page.get_by_role("heading", name="CoA-LOT-TEST-002-1")).to_be_visible()
        expect(page.get_by_text("Not issued").first).to_be_visible()
        expect(page.get_by_text("Synthetic Customer A").first).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-certificate-page.png"), full_page=True)
        remarked = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_certificate", "arguments": {"number": remarked_certificate.number}},
        ).json()["result"]["structuredContent"]
        assert (remarked["status"], remarked["remarks"]) == ("Issued", certificate_remarks)
        page.goto(remarked["url"])
        heading = page.get_by_role("heading", name="Remarks", exact=True)
        expect(heading.locator("xpath=following-sibling::p[1]")).to_have_text(certificate_remarks)
        page.screenshot(
            path=str(artifacts / "assistant-certificate-remarks-page.png"), full_page=True
        )
        page.goto(base + reverse("reporting:list") + "?q=CoA-LOT-TEST-002-1")
        row = page.get_by_role("row").filter(has_text="CoA-LOT-TEST-002-1")
        expect(row.get_by_text("Not issued").first).to_be_visible()
        studied = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_stability_study", "arguments": {"identifier": "STB-TEST-001"}},
        ).json()["result"]["structuredContent"]
        assert studied == {
            "identifier": "STB-TEST-001",
            "state": "Active",
            "protocol": "STAB-TEST v1",
            "lot_number": "LOT-TEST-001",
            "url": base + reverse("stability:study_detail", args=[study.pk]),
            # The class of text that people wrote is on. This study was stored without the event
            # of its start, and only a closed study has a closing reason.
            "starting_reason": None,
            "closing_reason": None,
            "missed_pulls": [],
            "pull_deviations": [],
            # The results class is on, and no pull of this study has tests of its own.
            "results": [],
            "page": 1,
            "next_page": None,
        }
        page.goto(studied["url"])
        expect(
            page.get_by_role("heading", name="Synthetic material · LOT-TEST-001")
        ).to_be_visible()
        expect(page.get_by_text("STB-TEST-001").first).to_be_visible()
        expect(page.get_by_text("Active").first).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-study-page.png"), full_page=True)
        page.goto(base + reverse("stability:study_list") + "?q=STB-TEST-001")
        row = page.get_by_role("row").filter(has_text="STB-TEST-001")
        expect(row.get_by_text("Active")).to_be_visible()
        expect(row.get_by_text("STAB-TEST v1")).to_be_visible()
        results = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_stability_study", "arguments": {"identifier": tested_study.identifier}},
        ).json()["result"]["structuredContent"]
        assert [
            (r["time_point"], r["status"], [v["reportable_result"] for v in r["reported"]])
            for r in results["results"]
        ] == [
            ("30 days", "Conforms", ["100.2 %"]),
            ("60 days", "Missed", []),
            ("300 days", "Not pulled yet", []),
        ]
        assert results["missed_pulls"] == [
            {"condition": "Long-term", "time_point": "60 days", "reason": missed_reason}
        ]
        assert results["pull_deviations"] == [
            {"condition": "Long-term", "time_point": "60 days", "deviation": pull_deviation}
        ]
        assert (results["state"], results["closing_reason"]) == ("Terminated", closing_reason)
        assert results["starting_reason"] == "Synthetic study start"
        page.goto(results["url"])
        expect(
            page.locator('[data-audit-action="signed.approved"]').get_by_text(closing_reason)
        ).to_be_visible()
        started = page.locator('[data-audit-action="study.started"]')
        expect(started.get_by_text(results["starting_reason"])).to_be_visible()
        shown = page.get_by_role("region", name="Results · Long-term")
        expect(shown.get_by_role("row").filter(has_text="30 days")).to_contain_text("100.2 %")
        expect(shown.get_by_role("row").filter(has_text="300 days")).to_contain_text(
            "Not pulled yet"
        )
        page.screenshot(path=str(artifacts / "assistant-study-results-page.png"), full_page=True)
        page.goto(base + reverse("stability:pull_detail", args=[missed_pull.pk]))
        expect(page.get_by_role("definition").filter(has_text=missed_reason)).to_be_visible()
        expect(page.get_by_role("definition").filter(has_text=pull_deviation)).to_be_visible()
        instrument = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_equipment", "arguments": {"asset_id": "BAL-TEST-001"}},
        ).json()["result"]["structuredContent"]
        assert instrument == {
            "asset_id": "BAL-TEST-001",
            "fitness": "Not calibrated",
            "url": base + reverse("laboratory:equipment_detail", args=[balance.pk]),
            "out_of_service_reason": None,
        }
        page.goto(instrument["url"])
        expect(page.get_by_role("heading", name="Synthetic balance")).to_be_visible()
        expect(page.get_by_text("Not calibrated").first).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-equipment-page.png"), full_page=True)
        page.goto(base + reverse("laboratory:equipment_list") + "?q=BAL-TEST-001")
        row = page.get_by_role("row").filter(has_text="BAL-TEST-001")
        expect(row.get_by_text("Not calibrated")).to_be_visible()
        # The one out of service comes with the reason its History shows.
        stopped = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_equipment", "arguments": {"asset_id": "BAL-TEST-002"}},
        ).json()["result"]["structuredContent"]
        assert (stopped["fitness"], stopped["out_of_service_reason"]) == (
            "Out of service",
            service_reason,
        )
        page.goto(stopped["url"])
        expect(
            page.locator('[data-audit-action="equipment.out_of_service"]').get_by_text(
                service_reason
            )
        ).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-out-of-service-page.png"), full_page=True)
        reagent_facts = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_reagent_lot", "arguments": {"identifier": "RG-TEST-001"}},
        ).json()["result"]["structuredContent"]
        assert reagent_facts == {
            "identifier": "RG-TEST-001",
            "kind": "Reagent",
            "state": "Awaiting release",
            "url": base + reverse("laboratory:reagent_detail", args=[reagent.pk]),
            "rejection_reason": None,
        }
        page.goto(reagent_facts["url"])
        expect(page.get_by_role("heading", name="Synthetic buffer")).to_be_visible()
        expect(page.get_by_text("Awaiting release").first).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-reagent-page.png"), full_page=True)
        page.goto(base + reverse("laboratory:reagent_list") + "?q=RG-TEST-001")
        row = page.get_by_role("row").filter(has_text="RG-TEST-001")
        expect(row.get_by_text("Reagent", exact=True)).to_be_visible()
        expect(row.get_by_text("Awaiting release")).to_be_visible()
        # The rejected one comes with the reason its History shows.
        refused = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_reagent_lot", "arguments": {"identifier": "RG-TEST-002"}},
        ).json()["result"]["structuredContent"]
        assert (refused["state"], refused["rejection_reason"]) == ("Rejected", rejection_reason)
        page.goto(refused["url"])
        expect(
            page.locator('[data-audit-action="reagent.rejected"]').get_by_text(rejection_reason)
        ).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-rejected-lot-page.png"), full_page=True)
        supplier_facts = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_supplier", "arguments": {"code": "sup-test-001"}},
        ).json()["result"]["structuredContent"]
        assert supplier_facts == {
            "code": "sup-test-001",
            "qualification": "Awaiting approval",
            "url": base + reverse("suppliers:detail", args=[supplier.pk]),
            # The suppliers and recipients class is on.
            "name": "Synthetic Supply Company",
            "location": "Synthetic Town",
            # The class of text that people wrote is on.
            "revoked_qualifications": [
                {
                    "identifier": supplier_revoked.label,
                    "reason": supplier_reason,
                    "url": base
                    + reverse("suppliers:qualification_detail", args=[supplier_revoked.pk]),
                }
            ],
            "page": 1,
            "next_page": None,
        }
        page.goto(supplier_facts["url"])
        expect(page.get_by_role("heading", name="sup-test-001")).to_be_visible()
        expect(page.get_by_text("Synthetic Supply Company").first).to_be_visible()
        expect(page.get_by_text("Synthetic Town").first).to_be_visible()
        expect(page.get_by_text("Awaiting approval").first).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-supplier-page.png"), full_page=True)
        # The revoked qualification comes with the reason its History shows.
        page.goto(supplier_facts["revoked_qualifications"][0]["url"])
        expect(
            page.locator('[data-audit-action="signed.revoked"]').get_by_text(supplier_reason)
        ).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-supplier-revoked-page.png"), full_page=True)
        page.goto(base + reverse("suppliers:list") + "?q=sup-test-001")
        row = page.get_by_role("row").filter(has_text="sup-test-001")
        expect(row.get_by_text("Awaiting approval")).to_be_visible()
        assessment_facts = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_impact_assessment", "arguments": {"identifier": assessment.label}},
        ).json()["result"]["structuredContent"]
        assert assessment_facts == {
            "identifier": assessment.label,
            "cause": "Equipment",
            "status": "Open",
            "url": base + reverse("impact:detail", args=[assessment.pk]),
            # The class of text that people wrote is on: as the heading and What happened of the
            # page show them. An open assessment has no reason for a decision yet.
            "title": assessment.title,
            "what_happened": assessment.description,
            "decision_reason": None,
            # As its Lots table shows them.
            "records": [
                {
                    "kind": "Lot",
                    "identifier": lot.number,
                    "decision": "Affected",
                    "reason": assessed.rationale,
                    "follow_up": assessed.follow_up,
                }
            ],
            "page": 1,
            "next_page": None,
        }
        page.goto(assessment_facts["url"])
        heading = page.get_by_role("heading", name=re.compile(assessment.label))
        expect(heading).to_contain_text(assessment.title)
        expect(page.get_by_text(assessment.description, exact=True)).to_be_visible()
        assessed_row = page.get_by_role("row").filter(has_text=lot.number)
        expect(assessed_row.get_by_text("Affected", exact=True)).to_be_visible()
        expect(assessed_row.get_by_text(assessed.follow_up, exact=True)).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-assessment-page.png"), full_page=True)
        page.goto(base + reverse("impact:list") + "?q=" + assessment.label)
        row = page.get_by_role("row").filter(has_text=assessment.label)
        expect(row.get_by_text("Equipment", exact=False)).to_be_visible()
        expect(row.get_by_text("Open", exact=True)).to_be_visible()
        nonconformance_facts = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_nonconformance", "arguments": {"number": "NC-SYN-0500"}},
        ).json()["result"]["structuredContent"]
        assert nonconformance_facts == {
            "number": "NC-SYN-0500",
            "records": [
                {
                    "system": "Synthetic QMS",
                    "kind": "Impact assessment",
                    "identifier": assessment.label,
                    "status": "Open",
                    "url": base + reverse("impact:detail", args=[assessment.pk]),
                }
            ],
            "page": 1,
            "next_page": None,
        }
        page.goto(nonconformance_facts["records"][0]["url"])
        expect(page.get_by_text("Synthetic QMS · NC-SYN-0500")).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-nonconformance-page.png"), full_page=True)
        monitoring_facts = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_monitoring_sample", "arguments": {"identifier": em_sample.identifier}},
        ).json()["result"]["structuredContent"]
        assert monitoring_facts == {
            "identifier": em_sample.identifier,
            "point_code": "SYN-EM-01",
            "state": "Awaiting review",
            "url": base + reverse("monitoring:sample_detail", args=[em_sample.pk]),
            # The class of text that people wrote is on: as the page shows it.
            "note": em_sample.note,
            "no_reading_reason": None,
            # The results class is on.
            "readings": [
                {
                    "code": "viable-air",
                    "name": "Viable particles",
                    "applies_to": "Taken at any time",
                    "reading": "15 CFU/m³",
                    "judgement": "Beyond the action limit",
                    # Both classes are on.
                    "correction_reason": correction_reason,
                }
            ],
            "page": 1,
            "next_page": None,
        }
        page.goto(monitoring_facts["url"])
        expect(page.locator("dd").filter(has_text=em_sample.note).first).to_be_visible()
        # The row of the correction; the original stays on the page, marked as corrected.
        reading_row = page.get_by_role("row").filter(has_text=correction_reason)
        expect(page.get_by_role("row").filter(has_text="51 CFU/m³")).to_contain_text("Corrected")
        expect(reading_row).to_contain_text(monitoring_facts["readings"][0]["reading"])
        expect(reading_row).to_contain_text(monitoring_facts["readings"][0]["judgement"])
        expect(
            page.get_by_role("heading", name=re.compile(em_sample.identifier)).first
        ).to_be_visible()
        page.screenshot(
            path=str(artifacts / "assistant-monitoring-sample-page.png"), full_page=True
        )
        page.goto(base + reverse("monitoring:sample_list") + "?q=" + em_sample.identifier)
        row = page.get_by_role("row").filter(has_text=em_sample.identifier)
        expect(row.get_by_text("Awaiting review", exact=True)).to_be_visible()
        excursion_facts = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {
                "name": "find_excursion_investigation",
                "arguments": {"identifier": em_investigation.identifier},
            },
        ).json()["result"]["structuredContent"]
        assert excursion_facts == {
            "identifier": em_investigation.identifier,
            "status": "Open",
            "url": base + reverse("monitoring:investigation_detail", args=[em_investigation.pk]),
            # The class of text that people wrote is on: the findings as the page shows them.
            "laboratory_check": "Synthetic: incubation records checked, no error.",
            "identification": None,
            "cause": "Synthetic: door left open during an intervention.",
            "effect": None,
            "actions": None,
            "outcome": None,
            "conclusion": None,
        }
        page.goto(excursion_facts["url"])
        for finding in ("laboratory_check", "cause"):
            expect(page.get_by_text(excursion_facts[finding], exact=True)).to_be_visible()
        expect(
            page.get_by_role("heading", name=re.compile(em_investigation.identifier)).first
        ).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-excursion-page.png"), full_page=True)
        point_facts = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_monitoring_point", "arguments": {"code": "SYN-EM-01"}},
        ).json()["result"]["structuredContent"]
        assert point_facts == {
            "code": "SYN-EM-01",
            "kind": "Air, active sampling",
            "status": "In use",
            "limits": "Approved limits in force",
            "draft_pending": False,
            "url": base + reverse("monitoring:point_detail", args=[em_point.pk]),
            # The specifications and methods class is on: the version of its limits in force.
            "version_in_force": 1,
            "classification": "Grade B",
            "basis": "Synthetic limits for tests",
            "trend_rules": [],
            "parameters": [
                {
                    "code": "viable-air",
                    "name": "Viable particles",
                    "applies_to": "Taken at any time",
                    "unit": "CFU/m³",
                    "result_type": "Count",
                    "limits_are": "Not more than",
                    "alert_level": "5",
                    "action_limit": "10",
                }
            ],
            "page": 1,
            "next_page": None,
            # So is the class of text that people wrote: as the staff page shows them.
            "name": em_point.name,
            "area": em_point.area,
            "description": em_point.description,
            "retirement_reason": None,  # in use
        }
        page.goto(point_facts["url"])
        for text in (em_point.name, em_point.area, em_point.description):
            expect(page.locator("dd").filter(has_text=text).first).to_be_visible()
        expect(page.get_by_role("heading", name=re.compile("SYN-EM-01")).first).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-monitoring-point-page.png"), full_page=True)
        retired = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_monitoring_point", "arguments": {"code": "SYN-EM-02"}},
        ).json()["result"]["structuredContent"]
        assert (retired["status"], retired["retirement_reason"]) == (
            "Retired",
            "Synthetic: the room was rebuilt",
        )
        assert retired["description"] is None  # none was written
        page.goto(retired["url"])
        # The Retired notice; the History of the page repeats the reason.
        expect(
            page.get_by_role("status").filter(has_text=retired["retirement_reason"])
        ).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-retired-point-page.png"), full_page=True)
        page.goto(base + reverse("monitoring:point_list") + "?status=in_use")
        expect(page.get_by_role("row").filter(has_text="SYN-EM-01")).to_be_visible()
        chart_facts = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_trend_chart", "arguments": {"identifier": chart.identifier}},
        ).json()["result"]["structuredContent"]
        assert chart_facts == {
            "identifier": chart.identifier,
            "kind": "Release results",
            "test_code": "assay",
            "version": "Approved version in force",
            "draft_pending": False,
            "url": base + reverse("trending:chart_detail", args=[chart.pk]),
            # The specifications and methods class is on: the version of its limits in force.
            "version_in_force": 1,
            "limits_from": "Entered",
            "basis": "Synthetic alert limits from SOP-SYN-TREND",
            "unit": "%",
            "center_line": "100",
            "standard_deviation": None,
            "lower_limit": "98.5",
            "upper_limit": "101.5",
            "rules": ["A result outside the limits"],
            # The results class is on: the result beyond the limits and its evaluation.
            "older_results": False,
            "not_plotted": False,
            "open_alert": False,
            "results": [
                {
                    "test": beyond.label,
                    "lot_number": beyond_lot,
                    "study": None,
                    "time_point": None,
                    "medium_lot": None,
                    "result": "103.00 %",
                    "result_note": None,
                    "judged": True,
                    "flag": "Alert",
                    "evaluation": evaluation.identifier,
                }
            ],
            "page": 1,
            "next_page": None,
        }
        page.goto(chart_facts["url"])
        expect(page.get_by_role("heading", name=chart_title)).to_be_visible()
        expect(page.locator(".vr-record-foot")).to_contain_text(chart.identifier)
        listed = page.get_by_role("row").filter(has_text=beyond.label)
        expect(listed).to_contain_text("103.00 %")
        expect(listed).to_contain_text(evaluation.identifier)
        page.screenshot(path=str(artifacts / "assistant-trend-chart-page.png"), full_page=True)
        evaluation_facts = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_trend_evaluation", "arguments": {"identifier": evaluation.identifier}},
        ).json()["result"]["structuredContent"]
        assert evaluation_facts == {
            "identifier": evaluation.identifier,
            "status": "Open",
            "chart": chart.identifier,
            "url": base + reverse("trending:evaluation_detail", args=[evaluation.pk]),
            # The class of text that people wrote is on: the findings as the page shows them.
            "laboratory_check": "Synthetic: titrant and calculations checked, no error.",
            "cause": "Synthetic: a new supplier lot of the starting material.",
            "effect": None,
            "actions": None,
            "outcome": None,
            "conclusion": None,
        }
        page.goto(evaluation_facts["url"])
        for finding in ("laboratory_check", "cause"):
            expect(page.get_by_text(evaluation_facts[finding], exact=True)).to_be_visible()
        expect(page.get_by_role("heading", name=re.compile(re.escape(chart_title)))).to_be_visible()
        expect(page.locator(".vr-record-foot")).to_contain_text(evaluation.identifier)
        page.screenshot(path=str(artifacts / "assistant-trend-evaluation-page.png"), full_page=True)
        page.goto(base + reverse("trending:evaluation_list") + "?status=open")
        expect(page.get_by_role("row").filter(has_text=evaluation.identifier)).to_be_visible()
        training_facts = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_training_record", "arguments": {"identifier": training.identifier}},
        ).json()["result"]["structuredContent"]
        assert training_facts == {
            "identifier": training.identifier,
            "kind": "Instruction or demonstration",
            "state": "Awaiting acknowledgement",
            "url": base + reverse("laboratory:training_detail", args=[training.pk]),
            # The personnel records class is on: as the staff page shows them.
            "trainee": "lab.analyst.test",
            "outcome": "Completed",
            "completed_on": training.completed_on.isoformat(),
            # So is the class of text that people wrote.
            "activity": "HPLC-TEST",
            "procedure": training.document_ref,
            "trainer": training.trainer,
        }
        page.goto(training_facts["url"])
        for text in (training.document_ref, training.trainer):
            expect(page.locator("dd").filter(has_text=text).first).to_be_visible()
        expect(page.locator("dd").filter(has_text="lab.analyst.test").first).to_be_visible()
        expect(page.get_by_role("heading", name="HPLC-TEST")).to_be_visible()
        expect(page.locator(".vr-record-foot")).to_contain_text(training.identifier)
        page.screenshot(path=str(artifacts / "assistant-training-page.png"), full_page=True)
        page.goto(base + reverse("laboratory:training_list") + "?status=recorded")
        expect(page.get_by_role("row").filter(has_text=training.identifier)).to_be_visible()
        qualification_id = f"QUAL-{qualification.pk}"
        qualification_facts = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_qualification", "arguments": {"identifier": qualification_id}},
        ).json()["result"]["structuredContent"]
        assert qualification_facts == {
            "identifier": qualification_id,
            "type": "Person",
            "qualified_for": "Performing the work",
            "state": "Approved",
            "url": base + reverse("laboratory:qualification_detail", args=[qualification.pk]),
            # The personnel records class is on: as the staff page shows them.
            "subject": "lab.analyst.test",
            "valid_from": qualification.valid_from.isoformat(),
            "valid_until": qualification.valid_until.isoformat(),
            # So is the class of text that people wrote.
            "activity": "HPLC-TEST",
            "scope": qualification.scope_note or None,
            "revocation_reason": None,
        }
        page.goto(qualification_facts["url"])
        expect(page.locator("dd").filter(has_text="lab.analyst.test").first).to_be_visible()
        expect(page.get_by_role("heading", name="HPLC-TEST")).to_be_visible()
        expect(page.locator(".vr-record-foot")).to_contain_text(qualification_id)
        page.screenshot(path=str(artifacts / "assistant-qualification-page.png"), full_page=True)
        page.goto(base + reverse("laboratory:qualification_list") + "?status=approved")
        detail = reverse("laboratory:qualification_detail", args=[qualification.pk])
        expect(page.locator(f'tr:has(a[href="{detail}"])')).to_be_visible()
        # The revoked one comes with the reason its History shows.
        revoked_facts = mcp(
            base,
            tokens["access_token"],
            "tools/call",
            {"name": "find_qualification", "arguments": {"identifier": f"QUAL-{revoked.pk}"}},
        ).json()["result"]["structuredContent"]
        assert (revoked_facts["state"], revoked_facts["revocation_reason"]) == (
            "Revoked",
            revocation_reason,
        )
        page.goto(revoked_facts["url"])
        expect(
            page.locator('[data-audit-action="signed.revoked"]').get_by_text(revocation_reason)
        ).to_be_visible()
        page.screenshot(path=str(artifacts / "assistant-revoked-page.png"), full_page=True)

        page.goto(f"{base}/accounts/access/")
        panel = page.get_by_role("region", name=re.compile("Assistant connections"))
        expect(panel.get_by_text("Synthetic assistant")).to_be_visible()
        panel.get_by_role("link", name="End connection").click()
        dialog = page.locator("#vr-form-dialog")
        expect(dialog.get_by_text("Ending the connection stops", exact=False)).to_be_visible()
        dialog.get_by_role("button", name="End connection").click()
        expect(page.get_by_text("Assistant connection ended.")).to_be_visible()
        expect(page.get_by_text("No assistant connected")).to_be_visible()
        browser.close()
    refused = mcp(base, tokens["access_token"], "tools/call", {"name": "who_am_i"})
    assert refused.status_code == 401
