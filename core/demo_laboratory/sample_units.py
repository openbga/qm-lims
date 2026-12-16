"""Two open food lots with the same synthetic sample-unit criteria."""

from dataclasses import replace
from decimal import Decimal

from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from catalog import services as catalog
from core.sample_units import SCHEMA
from core.services import approve_rule, save_rule
from laboratory import services as laboratory
from sampling import services as sampling

from .lots import Lots

MATERIAL = "syn-unit-food"
METHOD = "syn-unit-record"


@sensitive_variables()
def seed_sample_units(ctx):
    """Leave all six tests ready for demo_analyst to enter synthetic observations."""
    author, quality = ctx.people["config_author"], ctx.people["quality"]
    reason = ctx.reason("compare outcomes on separate sample units")
    window = {
        "effective_from": timezone.now().replace(second=0, microsecond=0),
        "effective_until": ctx.at(days=365),
    }

    def approve(revision):
        revision.refresh_from_db()
        catalog.approve_revision(
            actor=quality,
            pin=ctx.pin("quality"),
            revision=revision,
            expected_revision=revision.revision,
            reason=reason,
        )

    method, revision = catalog.create_method(
        actor=author,
        code=METHOD,
        title="Synthetic unit observations",
        technique="Direct entry of synthetic counts and marker observations",
        document_ref=ctx.number("UNIT-RECORD"),
        suitability_kind="validation",
        suitability_ref=ctx.number("UNIT-VALIDATION"),
        reason=reason,
        **window,
    )
    approve(revision)
    qualification = laboratory.record_qualification(
        actor=author,
        user=ctx.people["analyst"],
        activity=method.code,
        evidence_ref=ctx.number("QUAL-UNIT-RECORD"),
        valid_from=ctx.day(-60),
        valid_until=ctx.day(300),
        reason=reason,
    )
    laboratory.approve_qualification(
        actor=quality,
        pin=ctx.pin("quality"),
        qualification=qualification,
        expected_revision=qualification.revision,
        reason=reason,
    )
    material = catalog.create_material(
        actor=author,
        code=MATERIAL,
        name="Synthetic food sample units",
        kind="raw_material",
        reason=reason,
    )
    ctx.materials[MATERIAL] = material
    _, version = catalog.create_specification(
        actor=author,
        code=f"{MATERIAL}-incoming",
        title="Synthetic food sample-unit criteria",
        material=material,
        stage="incoming",
        scope="general",
        basis=reason,
        reason=reason,
        **window,
    )
    for position, mode, label in ((1, 3, "three"), (2, 2, "two")):
        catalog.add_test_line(
            actor=author,
            revision=version,
            reason=reason,
            position=position,
            code=f"count-{label}",
            name=f"Unit count with {label} outcomes",
            method=method,
            result_type="count",
            unit="count",
            upper_limit=Decimal("20"),
            unit_plan={"schema": SCHEMA, "n": 5, "c": 2, "m": "10", "M": "20", "outcomes": mode},
        )
    catalog.add_test_line(
        actor=author,
        revision=version,
        reason=reason,
        position=3,
        code="detection",
        name="Synthetic marker detection",
        method=method,
        result_type="qualitative",
        expected_result="absent",
        expected_text="Synthetic marker absent",
        unit_plan={"schema": SCHEMA, "n": 5, "c": 0, "m": None, "M": None, "outcomes": 2},
    )
    approve(version)
    _, plan = sampling.create_plan(
        actor=author,
        code=f"{MATERIAL}-plan",
        title="Synthetic food sampling",
        material=material,
        stage="incoming",
        basis="fixed",
        parameter=Decimal("3"),
        minimum_quantity=Decimal("120"),
        quantity_unit="g",
        instructions="Use the synthetic sample record for each lot.",
        rationale=reason,
        reason=reason,
        **window,
    )
    approve(plan)
    # The starter food preset requires an unrelated identity line. Give only these lots
    # a separate signed rule that requires all three sample-unit tests.
    rule = save_rule(
        actor=author,
        code="food-units",
        segment="food",
        policy=ctx.rules["food"].policy
        | {"required_tests": ["count-three", "count-two", "detection"]},
        reason=reason,
        **window,
    )
    approved = approve_rule(
        actor=quality,
        pin=ctx.pin("quality"),
        rule=rule,
        expected_revision=rule.revision,
        reason=reason,
    )
    work = Lots(replace(ctx, rules=ctx.rules | {"food": approved}))
    for key in ("UNITS-A", "UNITS-B"):
        work.received_with_tests(key, MATERIAL, "food")
    ctx.write("2 synthetic food lots with unit counts and detection ready for entry.")
