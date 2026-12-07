"""Sample holding times end to end through the production adapters: a method version approved
with a holding time, a lot sampled for it, the deadline each test of the lot carries, the review
held after a late start until quality accepts it, and the lot released on the reviewed result.

Uses the production adapters and service-created approvals only (synthetic data).
"""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import ValidationError
from django.utils import timezone

from analytical import holding
from analytical import services as analytical
from analytical.models import AnalyticalTest
from catalog import services as catalog
from core.services import approve_rule, save_rule, set_pin
from laboratory import services as laboratory
from quality import services as quality
from quality.models import Lot
from sampling import services as sampling
from tests.receipts import on_site_receipt
from tests.test_integrated_journey import PASSWORD, PIN, approve

pytestmark = pytest.mark.django_db(transaction=True)

HELD_AT = "2-8 °C, protected from light"
REASON = "Synthetic: the hold study HS-SYN-01 covers 36 h at 2-8 °C"


def sample_taken(data, reference, hours_ago):
    return sampling.record_sampling(
        actor=data["people"]["analyst"],
        lot=data["lot"],
        reference=reference,
        sampled_at=timezone.now() - timedelta(hours=hours_ago),
        containers_total=1,
        containers_sampled=1,
        container_ids="SYN-C001",
        quantity=Decimal("10"),
        quantity_unit="g",
        location="Synthetic sampling booth",
        reason="Synthetic controlled sampling",
    ).sample


@pytest.fixture
def world(django_user_model):
    """A lot whose assay method states a holding time of 24 hours, with one sample taken 30 hours
    ago (its test starts late) and one taken now. The analyst also holds the reviewer role; the
    approver and quality2 authored nothing on the lot."""
    staff = {}
    for name, roles in {
        "author": ["quality"],
        "approver": ["quality"],
        "quality2": ["quality"],
        "analyst": ["analyst"],
        "reviewer": ["reviewer"],
        "receiver": ["analyst"],
    }.items():
        person = django_user_model.objects.create_user(
            username=f"ht_{name}", password=PASSWORD, first_name="Synthetic", last_name=name
        )
        person.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in roles])
        set_pin(actor=person, pin=PIN, password=PASSWORD)
        staff[name] = person
    author, approver = staff["author"], staff["approver"]
    start, end = timezone.now() - timedelta(days=3), timezone.now() + timedelta(days=365)
    rules = save_rule(
        actor=author,
        code="synthetic-holding",
        segment="chemical",
        policy={
            "required_tests": ["assay"],
            "review_meaning": "reviewed",
            "disposition_meaning": "approved",
        },
        effective_from=start,
        effective_until=end,
        reason="Synthetic policy",
    )
    rules = approve_rule(
        actor=approver, pin=PIN, rule=rules, expected_revision=rules.revision, reason="Review"
    )
    material = catalog.create_material(
        actor=author,
        code="synthetic-ht-solution",
        name="Synthetic held solution",
        kind="raw_material",
        reason="Synthetic master data",
    )
    method, method_revision = catalog.create_method(
        actor=author,
        code="synthetic-ht-assay",
        title="Synthetic assay of a held sample",
        technique="Titration",
        document_ref="SOP-SYN-HT rev 1",
        suitability_kind="validation",
        suitability_ref="VAL-SYN-HT rev 1",
        requires_batch=False,
        holding_hours=24,
        holding_condition=HELD_AT,
        effective_from=start,
        effective_until=end,
        reason="Holding time from the validated hold study",
    )
    approve(method_revision, approver)
    _, spec = catalog.create_specification(
        actor=author,
        code="synthetic-ht-spec",
        title="Synthetic specification",
        material=material,
        stage="incoming",
        scope="general",
        basis="Synthetic limits",
        effective_from=start,
        effective_until=end,
        reason="Synthetic specification",
    )
    catalog.add_test_line(
        actor=author,
        revision=spec,
        reason="Synthetic assay",
        code="assay",
        name="Assay",
        method=method,
        result_type="numeric",
        unit="%",
        lower_limit=Decimal("98"),
        upper_limit=Decimal("102"),
        lower_inclusive=True,
        upper_inclusive=True,
        reporting_decimals=1,
        replicates=1,
        replicate_limits=True,
        max_retests=1,
        required=True,
    )
    approve(spec, approver)
    _, plan = sampling.create_plan(
        actor=author,
        code="synthetic-ht-plan",
        title="Synthetic sampling plan",
        material=material,
        stage="incoming",
        basis="all",
        minimum_quantity=Decimal("10"),
        quantity_unit="g",
        instructions="Take one identified sample from each container.",
        rationale="Synthetic single-container lot only",
        effective_from=start,
        effective_until=end,
        reason="Synthetic sampling plan",
    )
    approve(plan, approver)
    qualification = laboratory.record_qualification(
        actor=author,
        user=staff["analyst"],
        activity=method.code,
        evidence_ref="QUAL-SYN-HT rev 1",
        valid_from=start.date(),
        valid_until=end.date(),
        reason="Synthetic training evidence",
    )
    laboratory.approve_qualification(
        actor=approver,
        pin=PIN,
        qualification=qualification,
        expected_revision=qualification.revision,
        reason="Independent training evidence review",
    )
    lot = quality.receive_lot(
        actor=staff["receiver"],
        number="SYN-HT-001",
        material=material.name,
        rules=rules,
        reason="Synthetic receipt",
        receipt=on_site_receipt(),
    )
    sampling.assign_requirements(
        actor=staff["analyst"],
        lot=lot,
        material=material,
        stage="incoming",
        reason="Assign approved synthetic policy",
    )
    data = {"people": staff, "lot": lot}
    for key, reference, hours_ago in (("late", "SYN-HT-S001", 30), ("fresh", "SYN-HT-S002", 0)):
        sample = sample_taken(data, reference, hours_ago)
        (data[key],), holds = analytical.assign_tests(
            actor=staff["analyst"], sample=sample, reason="Assign frozen required tests"
        )
        assert holds == []
    return data


def fresh(test):
    return AnalyticalTest.objects.get(pk=test.pk)


def observe(data, test, value):
    analytical.record_observation(
        actor=data["people"]["analyst"],
        test=fresh(test),
        value=Decimal(value),
        raw_reference="RAW-SYN-HT rev 1",
        reason="Synthetic observation",
    )


def submit(data, test):
    test = fresh(test)
    return analytical.submit_test(
        actor=data["people"]["analyst"],
        test=test,
        expected_revision=test.revision,
        reason="Results complete",
    )


def review(data, test):
    test = fresh(test)
    return analytical.review_test(
        actor=data["people"]["reviewer"],
        pin=PIN,
        test=test,
        expected_revision=test.revision,
        reason="Raw data checked",
    )


def test_each_test_carries_the_holding_time_of_its_approved_method_version(world):
    late, current = holding.of(fresh(world["late"])), holding.of(fresh(world["fresh"]))
    assert late.time.hours == 24 and late.time.condition == HELD_AT
    assert late.held_from == fresh(world["late"]).sample.collected_at
    assert late.passed() and not current.passed()
    assert fresh(world["late"]).requirement["method"]["code"] == "synthetic-ht-assay"


def test_a_late_start_is_accepted_by_quality_before_review_and_the_lot_is_released(world):
    late = world["late"]
    observe(world, late, "100.1")
    submit(world, late)
    with pytest.raises(ValidationError, match="accepts the late start"):
        review(world, late)
    test = fresh(late)
    holding.accept_late_start(
        actor=world["people"]["quality2"],
        pin=PIN,
        test=test,
        expected_revision=test.revision,
        reason=REASON,
    )
    assert review(world, late).state == AnalyticalTest.State.REVIEWED
    started = fresh(world["fresh"])
    holding.record_start(
        actor=world["people"]["analyst"], test=started, expected_revision=started.revision
    )
    observe(world, started, "99.9")
    submit(world, started)
    assert not holding.of(fresh(started)).late
    assert review(world, started).state == AnalyticalTest.State.REVIEWED
    lot = Lot.objects.get(pk=world["lot"].pk)
    released = quality.dispose_lot(
        actor=world["people"]["approver"],
        pin=PIN,
        lot=lot,
        expected_revision=lot.revision,
        reason="All required tests reviewed",
    )
    assert released.state == "released"
