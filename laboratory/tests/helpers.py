"""Synthetic builders shared by laboratory and stability tests (synthetic data only)."""

from datetime import timedelta

from django.utils import timezone

from core.models import RuleSet
from laboratory import contract, services
from quality.services import add_sample, receive_lot
from tests.receipts import on_site_receipt

PIN = "82519374"
PASSWORD = "synthetic-test-password-847"
ROLES = {
    "analyst": ["analyst"],
    "analyst2": ["analyst"],
    "reviewer": ["reviewer"],
    "reviewer2": ["reviewer"],
    "quality": ["quality"],
    "quality2": ["quality"],
    "auditor": ["auditor"],
    "admin": ["admin"],
}


def make_equipment(people, asset="BAL-001", *, requires_qualification=True, ready=True):
    """Register equipment; when `ready`, give it an accepted passing calibration (and approved
    qualification when required) from independent people."""
    equipment = services.register_equipment(
        actor=people["analyst"],
        asset_id=asset,
        description="Synthetic analytical balance",
        category="balance",
        location="Room 1",
        requires_qualification=requires_qualification,
        reason="Synthetic registration",
    )
    if ready:
        accept_new_calibration(people, equipment)
        if requires_qualification:
            qualify_equipment(people, equipment)
    return equipment


def accept_new_calibration(
    people, equipment, *, days_valid=90, outcome="pass", accept=True, performed_hours_ago=1
):
    calibration = services.record_calibration(
        actor=people["analyst"],
        equipment=equipment,
        performed_at=timezone.now() - timedelta(hours=performed_hours_ago),
        due_date=timezone.localdate() + timedelta(days=days_valid),
        outcome=outcome,
        standard_ref="CERT-SYN-1",
        certificate_ref="",
        certificate_url="",
        tolerance_note="Synthetic",
        reason="Synthetic calibration",
    )
    if accept:
        calibration = services.accept_calibration(
            actor=people["reviewer"],
            pin=PIN,
            calibration=calibration,
            expected_revision=calibration.revision,
            reason="Evidence checked",
        )
    return calibration


def qualify_equipment(people, equipment, *, activity="IQ/OQ/PQ"):
    today = timezone.localdate()
    qualification = services.record_qualification(
        actor=people["analyst"],
        equipment=equipment,
        activity=activity,
        scope_note="",
        evidence_ref="QUAL-SYN-1",
        evidence_url="",
        valid_from=today - timedelta(days=30),
        valid_until=today + timedelta(days=365),
        reason="Synthetic qualification evidence",
    )
    return services.approve_qualification(
        actor=people["quality"],
        pin=PIN,
        qualification=qualification,
        expected_revision=qualification.revision,
        reason="Independent approval",
    )


def qualify_analyst(people, user, activity="HPLC-ASSAY", *, days=365):
    today = timezone.localdate()
    qualification = services.record_qualification(
        actor=people["reviewer"],
        user=user,
        activity=activity,
        scope_note="",
        evidence_ref="TRAIN-SYN-1",
        evidence_url="",
        valid_from=today - timedelta(days=30),
        valid_until=today + timedelta(days=days),
        reason="Synthetic training record",
    )
    return services.approve_qualification(
        actor=people["quality"],
        pin=PIN,
        qualification=qualification,
        expected_revision=qualification.revision,
        reason="Independent approval",
    )


def record_training(
    people, trainee, activity="HPLC-ASSAY", *, recorder="reviewer", acknowledge=False, **values
):
    """A training record of ``trainee`` recorded by ``recorder``; acknowledged by the trainee
    with their PIN when ``acknowledge``."""
    fields = {
        "document_ref": "SOP-SYN-001 rev 2",
        "kind": "instruction",
        "outcome": "completed",
        "trainer": "Synthetic Trainer",
        "completed_on": timezone.localdate() - timedelta(days=3),
        "evidence_ref": "TRN-FORM-SYN-1",
        "evidence_url": "",
        "note": "",
        **values,
    }
    training = services.record_training(
        actor=people[recorder],
        trainee=trainee,
        activity=activity,
        reason="Synthetic training",
        **fields,
    )
    if acknowledge:
        training = services.acknowledge_training(
            actor=trainee,
            pin=PIN,
            training=training,
            expected_revision=training.revision,
            reason="I received this training",
        )
    return training


def synthetic_supplier(people, code="synthetic-supply"):
    """A supplier in the register for purchased reagent lots (quality adds suppliers)."""
    from suppliers.models import Supplier

    return Supplier.objects.get_or_create(
        code=code,
        defaults={
            "name": "Synthetic Supply",
            "location": "Synthetic Town, Nowhere",
            "created_by": people.get("quality") or people["analyst"],
        },
    )[0]


def make_reagent(people, identifier="RG-001", *, release=True, expiry_days=None, **overrides):
    """Record a lot through the service (and release it). A reagent or reference standard names
    the synthetic supplier from the register. A prepared solution (``kind="prepared_solution"``)
    is prepared from ``parent`` (one lot, 10 mL taken) or from ``components``, with a long
    period from preparation unless one is given: its last day is ``expiry_days`` from today when
    given (refused beyond its components' last days), otherwise the calculated day. A purchased
    lot expires ``expiry_days`` (120 by default) from today."""
    today = timezone.localdate()
    if overrides.get("kind") == "prepared_solution":
        return make_solution(
            people, identifier, release=release, expiry_days=expiry_days, **overrides
        )
    values = {
        "identifier": identifier,
        "kind": "reagent",
        "name": "Synthetic buffer",
        "registered_supplier": synthetic_supplier(people),
        "lot_number": "SUP-1",
        "received_on": today - timedelta(days=5),
        "expiry_date": today + timedelta(days=120 if expiry_days is None else expiry_days),
        "storage_condition": "15–25 °C",
        "assigned_purity": None,
        "purity_unit": "",
        "certificate_ref": "COA-SYN-1",
        "certificate_url": "",
        "reason": "Synthetic receipt",
    }
    values.update(overrides)
    lot = services.receive_reagent(actor=people["analyst"], **values)
    return release_lot(people, lot) if release else lot


def release_lot(people, lot):
    return services.release_reagent(
        actor=people["reviewer"],
        pin=PIN,
        reagent=lot,
        expected_revision=lot.revision,
        reason="Certificate and expiry checked",
    )


def make_solution(
    people, identifier="PREP-1", *, release=True, expiry_days=None, parent=None, **overrides
):
    """Prepare a solution through the service (and release it): from ``parent`` (10 mL taken)
    unless ``components`` are given. ``expiry_days`` asks for an earlier last day of use;
    ``expiry_date`` given directly wins; without either the day is calculated."""
    from decimal import Decimal

    today = timezone.localdate()
    values = {
        "identifier": identifier,
        "kind": "prepared_solution",
        "name": "Synthetic solution",
        "lot_number": "PREP-1",
        "received_on": today,
        "expiry_date": None if expiry_days is None else today + timedelta(days=expiry_days),
        "period_days": 3650,
        "storage_condition": "15–25 °C",
        "preparation_note": "",
        "reason": "Synthetic preparation",
        "components": [{"lot": parent, "quantity": Decimal("10"), "unit": "mL"}]
        if parent is not None
        else [],
    }
    values.update(overrides)
    for field in ("assigned_purity", "purity_unit", "certificate_ref", "certificate_url"):
        values.pop(field, None)
    lot = services.prepare_solution(actor=people["analyst"], **values)
    return release_lot(people, lot) if release else lot


# Results of a passing growth-promotion check of a synthetic agar, as the form gives them.
PASSING_RESULTS = [
    {
        "property": "counted",
        "organism": "Staphylococcus aureus",
        "strain": "ATCC 6538",
        "incubation": "30–35 °C, 3 days",
        "inoculum": "52",
        "colonies": [44, 46],
    },
    {
        "property": "counted",
        "organism": "Candida albicans",
        "strain": "ATCC 10231",
        "incubation": "30–35 °C, 5 days",
        "inoculum": "40",
        "colonies": [31],
    },
]


def make_medium(people, identifier="MED-001", *, release=False, prepared=False, **overrides):
    """Record a culture medium awaiting release: bought ready to use, or prepared (from a
    released synthetic powder) when ``prepared``. With ``release`` a passing check is recorded
    by the analyst and a reviewer releases it."""
    overrides.setdefault("name", "Synthetic casein soya bean digest agar")
    if prepared:
        powder = overrides.pop("parent", None) or make_reagent(people, f"{identifier}-POWDER")
        lot = make_solution(
            people, identifier, parent=powder, release=False, culture_medium=True, **overrides
        )
    else:
        lot = make_reagent(people, identifier, release=False, culture_medium=True, **overrides)
    if release:
        record_growth_check(people, lot)
        from laboratory.models import ReagentLot

        lot = release_lot(people, ReagentLot.objects.get(pk=lot.pk))
    return lot


def record_growth_check(people, lot, results=None, *, who="analyst", **overrides):
    """Record a growth-promotion check of a culture medium (passing unless ``results`` say
    otherwise), read today."""
    from laboratory.models import ReagentLot

    lot = ReagentLot.objects.get(pk=lot.pk)
    values = {
        "read_on": timezone.localdate(),
        "procedure": "SOP-SYN-GP v2",
        "results": PASSING_RESULTS if results is None else results,
        "expected_revision": lot.revision,
        "note": "",
    }
    values.update(overrides)
    return services.record_growth_check(actor=people[who], reagent=lot, **values)


def reject_used(people, lot, who="quality", reason="Synthetic: found defective"):
    """Reject a lot that has been used: quality signs it."""
    from laboratory.models import ReagentLot

    lot = ReagentLot.objects.get(pk=lot.pk)
    return services.reject_used_reagent(
        actor=people[who], pin=PIN, reagent=lot, expected_revision=lot.revision, reason=reason
    )


def run_interleaved(monkeypatch, module, hook_name, first, second, *, pause=0.5):
    """Run `first` here; when it reaches `module.hook_name` (holding its locks by then), start
    `second` in another thread and give it `pause` seconds to queue on those locks before `first`
    continues to commit. Returns each call's result or exception; a lock cycle shows up as
    PostgreSQL's "deadlock detected" error in one of them."""
    import threading
    import time

    from django.db import connection

    main, started, outcome = threading.current_thread(), threading.Event(), {}
    real = getattr(module, hook_name)

    def run_second():
        try:
            outcome["second"] = second()
        except Exception as exc:  # reported to the asserting test
            outcome["second"] = exc
        finally:
            connection.close()

    worker = threading.Thread(target=run_second)

    def hook(*args, **kwargs):
        if threading.current_thread() is main and not started.is_set():
            started.set()
            worker.start()
            time.sleep(pause)
        return real(*args, **kwargs)

    monkeypatch.setattr(module, hook_name, hook)
    try:
        outcome["first"] = first()
    except Exception as exc:
        outcome["first"] = exc
    finally:
        if started.is_set():
            worker.join(30)
    monkeypatch.setattr(module, hook_name, real)
    assert started.is_set(), f"{hook_name} was never reached"
    return outcome


def make_rules(people, code="synthetic-rules"):
    return RuleSet.objects.create(
        code=code,
        segment="chemical",
        author=people["quality"],
        status="approved",
        effective_from=timezone.now() - timedelta(days=1),
        effective_until=timezone.now() + timedelta(days=365),
        policy={
            "required_tests": ["identity"],
            "review_meaning": "reviewed",
            "disposition_meaning": "approved",
        },
    )


def make_lot(people, number="SYN-LOT-1"):
    return receive_lot(
        actor=people["analyst"],
        number=number,
        material="Synthetic powder",
        rules=make_rules(people, f"rules-{number}"),
        reason="Synthetic receipt",
        receipt=on_site_receipt(),
    )


def make_sample(people, lot=None, reference="SYN-S-1", collected_at=None):
    lot = lot or make_lot(people)
    return add_sample(
        actor=people["analyst"],
        lot=lot,
        reference=reference,
        collected_at=collected_at or timezone.now(),
        reason="Synthetic sample",
    )


def make_contract_laboratory(people, code="cl-syn-001"):
    return contract.register_contract_laboratory(
        actor=people["quality"],
        code=code,
        name="Synthetic Contract Analytics",
        location="Synthetic City, Nowhere",
        reason="Synthetic contract laboratory",
    )


def approve_contract_laboratory(
    people, laboratory, method_code="HPLC-ASSAY", *, sign=True, days_before=30, days_after=365
):
    """Record approval evidence as "quality"; when `sign`, "quality2" approves it."""
    today = timezone.localdate()
    approval = contract.record_contract_approval(
        actor=people["quality"],
        laboratory=laboratory,
        method_code=method_code,
        scope_note="",
        evidence_ref="QAG-SYN-001 rev 1",
        evidence_url="",
        valid_from=today - timedelta(days=days_before),
        valid_until=today + timedelta(days=days_after),
        reason="Synthetic quality agreement",
    )
    if sign:
        approval = contract.approve_contract_approval(
            actor=people["quality2"],
            pin=PIN,
            approval=approval,
            expected_revision=approval.revision,
            reason="Independent approval",
        )
    return approval
