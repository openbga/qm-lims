"""Synthetic control records reused by container identity tests and the browser journey."""

from datetime import timedelta
from decimal import Decimal

from django.utils import timezone

from catalog import services as catalog
from catalog.tests.factories import (
    PIN,
    approve,
    approved_rules,
    material,
    method_revision,
    numeric_line,
    specification,
)
from quality import services as quality
from sampling import containers, services
from sampling.tests.test_services import plan_revision
from tests.receipts import on_site_receipt


def configure(people, *, mixed=False, basis="all", parameter=None, procedure="", maximum=None):
    author, approver = people["author"], people["approver"]
    material_record = material(author, code="syn-caps")
    method = approve(method_revision(author, code="syn-visual"), approver).method
    data = {
        "people": people,
        "material": material_record,
        "method": method,
        "rules": approved_rules(author),
        "mixed": mixed,
    }
    data["spec"] = version(data)
    data["plan"] = approve(
        plan_revision(
            author,
            material_record,
            basis=basis,
            parameter=parameter,
            validated_procedure=procedure,
            composite_allowed=maximum is not None,
            max_composite=maximum,
            minimum_quantity=Decimal("1"),
        ),
        approver,
    )
    return data


def version(data, scope="general", *, marked=True, name="Identity", code="identity"):
    author = data["people"]["author"]
    _, revision = specification(author, data["material"], code=f"syn-caps-{scope}", scope=scope)
    catalog.add_test_line(
        actor=author,
        revision=revision,
        reason="Individual synthetic test",
        code=code,
        name=name,
        method=data["method"],
        result_type="qualitative",
        expected_text="Matches drawing",
        expected_result="conforms",
        max_retests=2,
        per_container=marked,
    )
    if data["mixed"]:
        numeric_line(author, revision, data["method"], code="finish")
    return approve(revision, data["people"]["approver"])


def receive(data, number="SYN-CAP-01", scopes=None, receipt=None):
    actor = data["people"]["analyst"]
    lot = quality.receive_lot(
        actor=actor,
        number=number,
        material=data["material"].name,
        rules=data["rules"],
        receipt=receipt or on_site_receipt(containers=6),
        reason="Synthetic receipt",
    )
    services.assign_requirements(
        actor=actor,
        lot=lot,
        material=data["material"],
        stage="incoming",
        reason="Use the container plan",
        scopes=scopes,
    )
    lot.refresh_from_db()
    return lot


def item(lot, label, *, identifier="", members=()):
    return containers.Item(
        reference=f"{lot.number}-{label}",
        quantity=Decimal("2.50"),
        storage=f"Synthetic shelf {label}",
        identifier=identifier,
        members=members,
    )


def rows(lot, identifiers):
    return [item(lot, identifier, identifier=identifier) for identifier in identifiers]


def collect(data, lot, *identifiers, total=6, deviation="", extra=(), actor="analyst", **kwargs):
    fields = {
        "actor": data["people"][actor],
        "lot": lot,
        "containers_total": total,
        "items": [*rows(lot, identifiers), *extra],
        "sampled_at": timezone.now() - timedelta(minutes=1),
        "location": "Synthetic packaging",
        "deviation": deviation,
        "reason": "Record individual samples",
        "expected_assignment": services.current_assignment(lot).pk,
    }
    record = containers.record(**{**fields, **kwargs})
    lot.refresh_from_db()
    return record


def assess(data, record, accept=True):
    return services.assess_deviation(
        actor=data["people"]["approver"],
        pin=PIN,
        review=record.deviation_review,
        expected_revision=record.deviation_review.revision,
        accept=accept,
        reason="Independent review of a sampling deviation",
    )


def assign(data, lot, actor="analyst", **kwargs):
    from analytical import services as analytical

    result = analytical.assign_container_tests(
        actor=data["people"][actor],
        lot=lot,
        expected_revision=kwargs.get("expected_revision", lot.revision),
        reason="Assign marked tests",
    )
    lot.refresh_from_db()
    return result


def complete(data, test, *, fail=False, review=True, pin=PIN, value=Decimal("100")):
    from analytical import services as testing

    analyst = data["people"]["analyst"]
    result = {
        "outcome": "does_not_conform" if fail else "conforms",
        "observed_text": "Different drawing" if fail else "Matches drawing",
    }
    testing.record_observation(
        actor=analyst,
        test=test,
        raw_reference=f"SYN-DRAW-{test.pk}",
        reason="Original observation",
        **(result if test.spec.is_qualitative else {"value": value}),
    )
    test.refresh_from_db()
    submitted, investigation = testing.submit_test(
        actor=analyst,
        test=test,
        expected_revision=test.revision,
        reason="Submit for independent review",
    )
    if review:
        testing.review_test(
            actor=data["people"]["reviewer"],
            test=submitted,
            pin=pin,
            expected_revision=submitted.revision,
            reason="Review synthetic evidence",
        )
    test.refresh_from_db()
    return investigation


def qualify(data, pin=PIN):
    from laboratory import services as laboratory

    people = data["people"]
    today = timezone.localdate()
    qualification = laboratory.record_qualification(
        actor=people["author"],
        user=people["analyst"],
        activity=data["method"].code,
        evidence_ref="QUAL-SYN-CAPS",
        valid_from=today - timedelta(days=1),
        valid_until=today + timedelta(days=90),
        reason="Synthetic activity evidence",
    )
    return laboratory.approve_qualification(
        actor=people["approver"],
        pin=pin,
        qualification=qualification,
        expected_revision=qualification.revision,
        reason="Independent synthetic approval",
    )


def review(data, test, pin=PIN):
    from analytical import services as testing

    test.refresh_from_db()
    return testing.review_test(
        actor=data["people"]["reviewer"],
        test=test,
        pin=pin,
        expected_revision=test.revision,
        reason="Review synthetic evidence",
    )


def release(data, lot, pin=PIN):
    lot.refresh_from_db()
    return quality.dispose_lot(
        actor=data["people"]["approver"],
        pin=pin,
        lot=lot,
        expected_revision=lot.revision,
        reason="Independent synthetic release",
    )
