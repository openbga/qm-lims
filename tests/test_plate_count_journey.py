"""A test counted on plates across apps, through the production requirement adapter and bench;
and a most probable number counted in tubes the same way.

Approved method with a plate count -> frozen oq.test-requirement/5 -> plates into a calibrated
incubator with a released medium lot (resource uses recorded) -> read within the incubation
window -> calculated count -> independent review -> QC disposition. An incubator out of
calibration is refused at the bench and the refusal is audited. Synthetic data only.
"""

import io
import json
import zipfile
from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.utils import timezone

from analytical import gates, isolates, plates
from analytical import services as analytical
from analytical.contracts import WorkRefused
from catalog import services as catalog
from core.models import AuditEvent
from core.services import approve_rule, save_rule, set_pin
from laboratory import services as laboratory
from laboratory.models import ResourceUse
from quality import services as quality
from reporting import lot_record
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


HARMONISED = {
    "reason": "Harmonised plate count",
    "medium": "Synthetic casein soya bean digest agar",
    "plates": 2,
    "count_limit": 250,
    "temperature_low": Decimal("30"),
    "temperature_high": Decimal("35"),
    "min_hours": 72,
    "max_hours": 120,
}
# The aerobic plate count of a food method: the weighted mean of the plates with 15 to 300
# colonies, read 46 to 50 hours after the plates go in.
WEIGHTED = {
    "reason": "Food aerobic plate count",
    "medium": "Synthetic plate count agar",
    "plates": 2,
    "rule": "weighted",
    "count_low": 15,
    "count_high": 300,
    "temperature_low": Decimal("30"),
    "temperature_high": Decimal("35"),
    "min_hours": 46,
    "max_hours": 50,
}


# Coliforms by most probable number: 3 tubes of broth at each dilution, read 46 to 50 hours
# after the tubes go in; the test line is numeric in MPN/g.
MPN = {
    "reason": "Coliforms by most probable number",
    "medium": "Synthetic lauryl sulfate tryptose broth",
    "plates": 3,
    "rule": "mpn",
    "temperature_low": Decimal("30"),
    "temperature_high": Decimal("35"),
    "min_hours": 46,
    "max_hours": 50,
}
MPN_LINE = {"result_type": "numeric", "unit": "MPN/g", "upper_limit": Decimal("100")}


@pytest.fixture
def world(django_user_model):
    return build_world(django_user_model, HARMONISED)


@pytest.fixture
def food_world(django_user_model):
    return build_world(django_user_model, WEIGHTED)


@pytest.fixture
def mpn_world(django_user_model):
    return build_world(django_user_model, MPN, line=MPN_LINE)


def build_world(django_user_model, plate_count, line=None):
    """An approved method counted on plates by ``plate_count``, its specification and plan, a
    calibrated incubator, a released medium and a lot whose test is ready for its plates.
    ``line`` changes the test line (a most probable number is numeric in MPN/g)."""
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
    catalog.set_plate_count(actor=author, revision=revision, **plate_count)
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
        **{
            "result_type": "count",
            "unit": "CFU/g",
            "upper_limit": Decimal("2000"),
            "upper_inclusive": True,
            **(line or {}),
        },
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
        "method": method,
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


def test_an_isolate_of_the_count_is_identified_before_the_disposition(
    world, monkeypatch, django_user_model
):
    """An isolate picked from the plates of a count: the count keeps its colonies, the lot waits
    for the reviewed identification, whoever recorded the isolate does not sign the release, and
    the release freezes the isolate with its identification."""
    people, test = world["people"], world["test"]
    plate_set = plates.start_plates(
        actor=people["analyst"],
        test=test,
        incubator_id=world["incubator"].pk,
        dilutions=[{"factor": "10", "volume": "1", "plates": 2}],
        temperature=Decimal("32.0"),
        reagent_ids=[world["medium"].pk],
    )
    monkeypatch.setattr(plates, "timezone", Later)
    observation = plates.read_plates(
        actor=people["reader"],
        plate_set=plate_set,
        counts=[[12, 9]],
        temperature=Decimal("31.5"),
        raw_reference="SYN-MB-WS-003",
    )
    isolate = isolates.record_isolate(
        actor=people["reader"], test=test, colony="Synthetic: cream rough colony, 1:10 plate"
    )
    with pytest.raises(ValidationError, match="keeps a replicate that shows colonies"):
        plates.correct_counts(
            actor=people["reader"],
            observation=observation,
            counts=[[0, 0]],
            raw_reference="SYN-MB-WS-003",
            reason="Synthetic: plates read again",
        )
    test.refresh_from_db()
    test, _ = analytical.submit_test(
        actor=people["reader"], test=test, expected_revision=test.revision, reason="Complete"
    )
    analytical.review_test(
        actor=people["reviewer"],
        pin=PIN,
        test=test,
        expected_revision=test.revision,
        reason="Independent review of the plates and the count",
    )
    assert gates.lot_blockers(world["lot"]) == [
        f"{isolate.identifier} from {test.label} {test.test_code}, sample SYN-PC-S001 awaits "
        "identification."
    ]
    with pytest.raises(ValidationError, match="awaits identification"):
        dispose(world, people["approver"])
    # A quality person who also records identifications does not sign the release.
    dual = django_user_model.objects.create_user(username="pc_dual", password=PASSWORD)
    dual.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in ("analyst", "quality")])
    set_pin(actor=dual, pin=PIN, password=PASSWORD)
    identification = isolates.record_identification(
        actor=dual,
        isolate=isolate,
        expected_revision=isolate.revision,
        level="genus",
        genus="Bacillus",
        species="",
        gram="positive",
        form="spore_rods",
        method="biochemical",
        system="",
        confidence="",
        identified_on=timezone.localdate(),
        contract_laboratory=None,
        report_reference="",
        note="",
    )
    isolates.review_identification(
        actor=people["reviewer"],
        pin=PIN,
        identification=identification,
        expected_revision=identification.revision,
        reason="Synthetic identification review",
    )
    assert people["reader"].pk in gates.lot_author_ids(world["lot"])
    with pytest.raises(ValidationError, match="your own"):
        dispose(world, dual)
    lot = dispose(world, people["approver"])
    assert lot.state == "released"
    frozen = lot.disposition_evidence["analytical"]["isolates"]
    assert [(i["identifier"], i["identification"]["organism"]) for i in frozen] == [
        (isolate.identifier, "Bacillus sp.")
    ]
    # The lot's complete record holds the isolate and its identification.
    auditor = django_user_model.objects.create_user(username="pc_auditor", password=PASSWORD)
    auditor.groups.add(Group.objects.get_or_create(name="auditor")[0])
    package = lot_record.export_lot_record(
        actor=auditor, lot_pk=lot.pk, purpose="Synthetic handover of the lot's record"
    )
    with zipfile.ZipFile(io.BytesIO(package.file.read())) as archive:
        name = next(n for n in archive.namelist() if n.endswith("/record.json"))
        record = json.loads(archive.read(name))
    package.file.close()
    sections = {s["key"]: s["records"] for s in record["sections"]}
    assert [r["id"] for r in sections["plate_sets"]] == [plate_set.pk]
    assert [r["id"] for r in sections["isolates"]] == [isolate.pk]
    assert [r["id"] for r in sections["isolate_identifications"]] == [identification.pk]


class FoodLater:
    """django.utils.timezone for analytical.plates, 48 hours from now."""

    localtime = staticmethod(timezone.localtime)

    @staticmethod
    def now():
        return timezone.now() + timedelta(hours=48)


def test_a_food_count_by_the_weighted_mean_is_estimated_reviewed_and_disposed(
    food_world, monkeypatch, django_user_model
):
    """The weighted mean approved with the method is frozen into the requirement, the plates are
    read 48 hours later and give an estimated count, marked as such through submission, review,
    the disposition and the lot record export."""
    people, test = food_world["people"], food_world["test"]
    frozen = test.requirement["method"]["plate_count"]
    assert (frozen["schema"], frozen["rule"], frozen["count_low"], frozen["count_high"]) == (
        "oq.plate-count/2",
        "weighted",
        15,
        300,
    )
    plate_set = plates.start_plates(
        actor=people["analyst"],
        test=test,
        incubator_id=food_world["incubator"].pk,
        dilutions=[
            {"factor": "10", "volume": "1", "plates": 2},
            {"factor": "100", "volume": "1", "plates": 2},
        ],
        temperature=Decimal("32.0"),
        reagent_ids=[food_world["medium"].pk],
    )
    # 48 hours is before the harmonised method's 72; the food method reads its plates now.
    monkeypatch.setattr(plates, "timezone", FoodLater)
    observation = plates.read_plates(
        actor=people["reader"],
        plate_set=plate_set,
        counts=[[12, 9], [1, 0]],
        temperature=Decimal("31.5"),
        raw_reference="SYN-MB-WS-101 with plate photographs",
    )
    # The harmonised rule gives 105 from these plates; the weighted mean an estimate of 100.
    assert (observation.value_text, observation.unit) == ("est. 100", "CFU/g")
    test.refresh_from_db()
    test, investigation = analytical.submit_test(
        actor=people["reader"], test=test, expected_revision=test.revision, reason="Complete"
    )
    assert investigation is None and test.reportable_text == "est. 100"
    test = analytical.review_test(
        actor=people["reviewer"],
        pin=PIN,
        test=test,
        expected_revision=test.revision,
        reason="Independent review of the plates and the estimate",
    )
    assert test.state == "reviewed"
    assert gates.lot_blockers(food_world["lot"]) == []
    lot = dispose(food_world, people["approver"])
    assert lot.state == "released"
    # The lot's complete record keeps the estimate as recorded and what it was calculated from.
    auditor = django_user_model.objects.create_user(username="pc_food_auditor", password=PASSWORD)
    auditor.groups.add(Group.objects.get_or_create(name="auditor")[0])
    package = lot_record.export_lot_record(
        actor=auditor, lot_pk=lot.pk, purpose="Synthetic handover of the lot's record"
    )
    with zipfile.ZipFile(io.BytesIO(package.file.read())) as archive:
        name = next(n for n in archive.namelist() if n.endswith("/record.json"))
        record = json.loads(archive.read(name))
    package.file.close()
    sections = {s["key"]: s["records"] for s in record["sections"]}
    (exported,) = [r for r in sections["observations"] if r["id"] == observation.pk]
    assert exported["fields"]["value_text"] == "est. 100"
    assert exported["fields"]["calculation"]["estimated"] is True


def test_a_most_probable_number_is_counted_reviewed_and_disposed(
    mpn_world, monkeypatch, django_user_model
):
    """The most probable number approved with the method is frozen into the requirement, the
    tubes are read 48 hours later and the MPN is calculated with its limits and rarity, through
    submission, review, the disposition and the lot record export."""
    people, test = mpn_world["people"], mpn_world["test"]
    frozen = test.requirement["method"]["plate_count"]
    assert (frozen["schema"], frozen["rule"], frozen["plates"]) == ("oq.plate-count/2", "mpn", 3)
    assert (test.requirement["result_type"], test.requirement["unit"]) == ("numeric", "MPN/g")
    tubes = plates.start_plates(
        actor=people["analyst"],
        test=test,
        incubator_id=mpn_world["incubator"].pk,
        dilutions=[
            {"factor": "10", "volume": "1", "tubes": 3},
            {"factor": "100", "volume": "1", "tubes": 3},
            {"factor": "1000", "volume": "1", "tubes": 3},
        ],
        temperature=Decimal("32.0"),
        reagent_ids=[mpn_world["medium"].pk],
    )
    monkeypatch.setattr(plates, "timezone", FoodLater)
    observation = plates.read_plates(
        actor=people["reader"],
        plate_set=tubes,
        counts=[3, 2, 0],
        temperature=Decimal("31.5"),
        raw_reference="SYN-MB-WS-201 tube reading sheet",
    )
    # BAM Appendix 2, Table 1: 3-2-0 at 0.1, 0.01 and 0.001 g is 93 MPN/g.
    assert (observation.value_text, observation.unit) == ("93", "MPN/g")
    assert observation.calculation["limits"] == ["22", "390"]
    test.refresh_from_db()
    test, investigation = analytical.submit_test(
        actor=people["reader"], test=test, expected_revision=test.revision, reason="Complete"
    )
    assert investigation is None and test.reportable_text == "93"
    assert people["analyst"].pk in gates.lot_author_ids(mpn_world["lot"])
    test = analytical.review_test(
        actor=people["reviewer"],
        pin=PIN,
        test=test,
        expected_revision=test.revision,
        reason="Independent review of the tubes and the MPN",
    )
    assert test.state == "reviewed"
    assert gates.lot_blockers(mpn_world["lot"]) == []
    lot = dispose(mpn_world, people["approver"])
    assert lot.state == "released"
    auditor = django_user_model.objects.create_user(username="pc_mpn_auditor", password=PASSWORD)
    auditor.groups.add(Group.objects.get_or_create(name="auditor")[0])
    package = lot_record.export_lot_record(
        actor=auditor, lot_pk=lot.pk, purpose="Synthetic handover of the lot's record"
    )
    with zipfile.ZipFile(io.BytesIO(package.file.read())) as archive:
        name = next(n for n in archive.namelist() if n.endswith("/record.json"))
        record = json.loads(archive.read(name))
    package.file.close()
    sections = {s["key"]: s["records"] for s in record["sections"]}
    (exported,) = [r for r in sections["observations"] if r["id"] == observation.pk]
    assert exported["fields"]["calculation"]["mpn"] == "93.2803…"
    (tube_set,) = [r for r in sections["plate_sets"] if r["id"] == tubes.pk]
    assert tube_set["fields"]["counts"] == [3, 2, 0]
