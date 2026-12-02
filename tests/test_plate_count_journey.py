"""A test counted on plates across apps, through the production requirement adapter and bench.

Approved method with a plate count -> frozen oq.test-requirement/5 -> plates into a calibrated
incubator with a released medium lot (resource uses recorded) -> read within the incubation
window -> calculated count -> independent review -> QC disposition. An incubator out of
calibration is refused at the bench and the refusal is audited. Synthetic data only.
"""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.utils import timezone

from analytical import gates, plates
from analytical import services as analytical
from analytical.contracts import WorkRefused
from catalog import services as catalog
from core.models import AuditEvent
from core.services import approve_rule, save_rule, set_pin
from laboratory import services as laboratory
from laboratory.models import ResourceUse
from quality import services as quality
from sampling import services as sampling
from tests.receipts import on_site_receipt
from tests.test_calculation_bench_journey import calibrate, qualify, receive_standard
from tests.test_integrated_journey import PASSWORD, PIN, approve, dispose

pytestmark = pytest.mark.django_db(transaction=True)


class Later:
    """django.utils.timezone for analytical.plates, 80 hours from now."""

    localtime = staticmethod(timezone.localtime)

    @staticmethod
    def now():
        return timezone.now() + timedelta(hours=80)


@pytest.fixture
def world(django_user_model):
    people = {}
    for name, roles in {
        "author": ["quality"],
        "approver": ["quality"],
        "analyst": ["analyst"],
        "reader": ["analyst"],
        "reviewer": ["reviewer"],
    }.items():
        person = django_user_model.objects.create_user(
            username=f"pc_{name}", password=PASSWORD, first_name="Synthetic", last_name=name
        )
        person.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in roles])
        set_pin(actor=person, pin=PIN, password=PASSWORD)
        people[name] = person
    author, approver = people["author"], people["approver"]
    window = {
        "effective_from": timezone.now() - timedelta(days=1),
        "effective_until": timezone.now() + timedelta(days=365),
    }
    rules = save_rule(
        actor=author,
        code="synthetic-plate-count",
        segment="chemical",
        policy={
            "required_tests": ["tamc"],
            "review_meaning": "reviewed",
            "disposition_meaning": "approved",
        },
        reason="Synthetic policy",
        **window,
    )
    rules = approve_rule(
        actor=approver, pin=PIN, rule=rules, expected_revision=rules.revision, reason="Review"
    )
    material = catalog.create_material(
        actor=author,
        code="synthetic-pc-material",
        name="Synthetic botanical powder",
        kind="raw_material",
        reason="Synthetic master data",
    )
    method, revision = catalog.create_method(
        actor=author,
        code="synthetic-tamc",
        title="Synthetic total aerobic microbial count",
        technique="Pour plate",
        document_ref="SOP-SYN-MB-001 rev 1",
        suitability_kind="compendial_verification",
        suitability_ref="VER-SYN-MB-001 rev 1",
        requires_batch=False,
        requires_equipment=False,
        requires_reagent=True,
        reason="Synthetic microbiology method",
        **window,
    )
    catalog.set_plate_count(
        actor=author,
        revision=revision,
        reason="Harmonised plate count",
        medium="Synthetic casein soya bean digest agar",
        plates=2,
        count_limit=250,
        temperature_low=Decimal("30"),
        temperature_high=Decimal("35"),
        min_hours=72,
        max_hours=120,
    )
    approve(revision, approver)
    _, spec = catalog.create_specification(
        actor=author,
        code="synthetic-pc-spec",
        title="Synthetic microbial limits",
        material=material,
        stage="incoming",
        scope="general",
        basis="Synthetic limits",
        reason="Synthetic specification",
        **window,
    )
    catalog.add_test_line(
        actor=author,
        revision=spec,
        reason="Synthetic line",
        method=method,
        required=True,
        replicates=1,
        max_retests=0,
        code="tamc",
        name="Total aerobic microbial count",
        result_type="count",
        unit="CFU/g",
        upper_limit=Decimal("2000"),
        upper_inclusive=True,
    )
    approve(spec, approver)
    _, plan = sampling.create_plan(
        actor=author,
        code="synthetic-pc-plan",
        title="Synthetic sampling plan",
        material=material,
        stage="incoming",
        basis="all",
        minimum_quantity=Decimal("10"),
        quantity_unit="g",
        instructions="Take one identified sample aseptically.",
        rationale="Synthetic single-container lot only",
        reason="Synthetic sampling plan",
        **window,
    )
    approve(plan, approver)
    for who in ("analyst", "reader"):
        qualify({**people, "analyst": people[who]}, method.code)
    incubator = laboratory.register_equipment(
        actor=people["analyst"],
        asset_id="SYN-INC-30-01",
        description="Synthetic incubator 30-35 °C",
        category="incubator",
        location="Synthetic microbiology laboratory",
        requires_qualification=False,
        reason="Synthetic equipment",
    )
    calibrate(people, incubator)
    idle = laboratory.register_equipment(
        actor=people["analyst"],
        asset_id="SYN-INC-30-02",
        description="Synthetic incubator, not calibrated",
        category="incubator",
        location="Synthetic microbiology laboratory",
        requires_qualification=False,
        reason="Synthetic equipment",
    )
    medium = receive_standard(people, "SYN-TSA-0042")
    lot = quality.receive_lot(
        actor=people["analyst"],
        number="SYN-PC-001",
        material=material.name,
        rules=rules,
        reason="Synthetic receipt",
        receipt=on_site_receipt(),
    )
    analytical_assignment = sampling.assign_requirements(
        actor=people["analyst"],
        lot=lot,
        material=material,
        stage="incoming",
        reason="Assign approved synthetic policy",
    )
    assert analytical_assignment.status == "ready"
    sample = sampling.record_sampling(
        actor=people["analyst"],
        lot=lot,
        reference="SYN-PC-S001",
        sampled_at=timezone.now(),
        containers_total=1,
        containers_sampled=1,
        container_ids="SYN-C001",
        quantity=Decimal("10"),
        quantity_unit="g",
        location="Synthetic sampling booth",
        reason="Synthetic controlled sampling",
    ).sample
    (test,), holds = analytical.assign_tests(
        actor=people["analyst"], sample=sample, reason="Assign frozen required tests"
    )
    assert holds == []
    return {
        "people": people,
        "lot": lot,
        "test": test,
        "incubator": incubator,
        "idle": idle,
        "medium": medium,
    }


def test_plates_to_a_calculated_count_review_and_disposition(world, monkeypatch):
    people, test = world["people"], world["test"]
    assert test.requirement["schema"] == "oq.test-requirement/5"
    assert test.requirement["method"]["plate_count"]["medium"] == (
        "Synthetic casein soya bean digest agar"
    )
    start = {
        "actor": people["analyst"],
        "test": test,
        "dilutions": [
            {"factor": "10", "volume": "1", "plates": 2},
            {"factor": "100", "volume": "1", "plates": 2},
        ],
        "temperature": Decimal("32.0"),
        "reagent_ids": [world["medium"].pk],
    }
    # An incubator without a current calibration is refused, and the refusal is audited.
    with pytest.raises(WorkRefused, match="SYN-INC-30-02"):
        plates.start_plates(incubator_id=world["idle"].pk, **start)
    assert AuditEvent.objects.filter(action="resource.use_blocked").count() == 1
    plate_set = plates.start_plates(incubator_id=world["incubator"].pk, **start)
    uses = ResourceUse.objects.filter(
        context_type="analytical.analyticaltest", context_id=str(test.pk)
    )
    assert {(u.equipment_id, u.reagent_lot_id) for u in uses} == {
        (world["incubator"].pk, None),
        (None, world["medium"].pk),
    }
    assert plate_set.incubator["asset_id"] == "SYN-INC-30-01"

    monkeypatch.setattr(plates, "timezone", Later)
    observation = plates.read_plates(
        actor=people["reader"],
        plate_set=plate_set,
        counts=[[12, 9], [1, 0]],
        temperature=Decimal("31.5"),
        raw_reference="SYN-MB-WS-001 with plate photographs",
    )
    assert (observation.value_text, observation.unit) == ("105", "CFU/g")
    assert observation.eligibility["user"] == people["reader"].pk
    assert [e["asset_id"] for e in observation.eligibility["equipment"]] == ["SYN-INC-30-01"]
    assert [r["identifier"] for r in observation.eligibility["reagents"]] == ["SYN-TSA-0042"]
    test.refresh_from_db()
    test, investigation = analytical.submit_test(
        actor=people["reader"], test=test, expected_revision=test.revision, reason="Complete"
    )
    assert investigation is None and test.reportable_text == "105"
    # Whoever put the plates in is a data author: not the lot's disposition signer either.
    assert people["analyst"].pk in gates.lot_author_ids(world["lot"])
    analytical.review_test(
        actor=people["reviewer"],
        pin=PIN,
        test=test,
        expected_revision=test.revision,
        reason="Independent review of the plates and the count",
    )
    assert gates.lot_blockers(world["lot"]) == []
    lot = dispose(world, people["approver"])
    assert lot.state == "released"


def test_plates_read_after_their_medium_was_used_up_are_reviewed(world, monkeypatch):
    """The lots of plates are checked again for the moment the plates went in, not when they
    were read: a medium used up meanwhile does not hold the count."""
    people, test, medium = world["people"], world["test"], world["medium"]
    plate_set = plates.start_plates(
        actor=people["analyst"],
        test=test,
        incubator_id=world["incubator"].pk,
        dilutions=[{"factor": "10", "volume": "1", "plates": 2}],
        temperature=Decimal("32.0"),
        reagent_ids=[medium.pk],
    )
    medium.refresh_from_db()
    laboratory.use_up_reagent(
        actor=people["reviewer"],
        reagent=medium,
        expected_revision=medium.revision,
        reason="Synthetic: last bottle poured",
    )
    monkeypatch.setattr(plates, "timezone", Later)
    plates.read_plates(
        actor=people["reader"],
        plate_set=plate_set,
        counts=[[12, 9]],
        temperature=Decimal("31.5"),
        raw_reference="SYN-MB-WS-002",
    )
    test.refresh_from_db()
    test, _ = analytical.submit_test(
        actor=people["reader"], test=test, expected_revision=test.revision, reason="Complete"
    )
    test = analytical.review_test(
        actor=people["reviewer"],
        pin=PIN,
        test=test,
        expected_revision=test.revision,
        reason="Independent review of the plates and the count",
    )
    assert test.state == "reviewed"
