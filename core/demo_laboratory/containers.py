"""Two synthetic receipts of a starting material with one marked identity requirement."""

from decimal import Decimal

from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from catalog import services as catalog
from catalog.models import Method
from sampling import services as sampling

MATERIAL = "syn-resin-granules"
PROCEDURE = "SYN-VAL-RESIN-02"


@sensitive_variables()
def configure(ctx):
    """Use the signed visual method. A future plan illustrates a reduced count."""
    author, quality = ctx.people["config_author"], ctx.people["quality"]
    reason = ctx.reason("individual identity checks on synthetic resin containers")
    # Match the minute precision of a sampling form opened immediately after reset.
    start = timezone.now().replace(second=0, microsecond=0)
    end = ctx.at(days=365)
    material = catalog.create_material(
        actor=author,
        code=MATERIAL,
        name="Synthetic resin granules",
        kind="raw_material",
        reason=reason,
    )
    ctx.materials[MATERIAL] = material
    _, version = catalog.create_specification(
        actor=author,
        code=f"{MATERIAL}-incoming",
        title="Synthetic incoming resin",
        material=material,
        stage="incoming",
        scope="general",
        basis=reason,
        effective_from=start,
        effective_until=end,
        reason=reason,
    )
    catalog.add_test_line(
        actor=author,
        revision=version,
        reason=reason,
        code="identity",
        name="Identity",
        method=Method.objects.get(code="visual-inspection"),
        result_type="qualitative",
        expected_text="Matches the synthetic reference",
        expected_result="conforms",
        per_container=True,
        max_retests=1,
    )

    def approve(revision):
        revision.refresh_from_db()
        catalog.approve_revision(
            actor=quality,
            pin=ctx.pin("quality"),
            revision=revision,
            expected_revision=revision.revision,
            reason=reason,
        )

    approve(version)
    common = {
        "actor": author,
        "minimum_quantity": Decimal("12"),
        "quantity_unit": "g",
        "instructions": "Keep each labelled synthetic sample separate for its own identity check.",
        "rationale": reason,
        "effective_until": end,
        "reason": reason,
    }
    plan, full = sampling.create_plan(
        code=f"{MATERIAL}-plan",
        title="Synthetic resin container sampling",
        material=material,
        stage="incoming",
        basis="all",
        composite_allowed=True,
        max_composite=3,
        effective_from=start,
        **common,
    )
    approve(full)
    reduced = sampling.new_plan_revision(
        plan=plan,
        basis="fixed",
        parameter=Decimal("3"),
        validated_procedure=PROCEDURE,
        effective_from=ctx.at(days=180),
        **common,
    )
    approve(reduced)
    ctx.write("1 marked specification and 2 sampling plan versions approved by demo_quality.")


def _certificate(ctx, lot):
    from quality import certificates

    required, _ = certificates.lot_requirements(lot)
    certificates.record_certificate(
        actor=ctx.people["analyst"],
        lot=lot,
        number=ctx.number("RESIN-COA-01"),
        issued_by="Synthetic materials supplier",
        issued_on=ctx.today,
        stated_lot=ctx.number("SUP-RESIN-A"),
        document_ref=ctx.number("RESIN-DOCUMENT-01"),
        notes="Individual container identity still requires the laboratory's own tests.",
        results=[
            {
                "test_code": "identity",
                "value": None,
                "qualifier": "",
                "outcome": "conforms",
                "stated_text": "Matches synthetic reference",
                "method": "SYN-VIS-1",
                "limits": "Matches reference",
            }
        ],
        basis=certificates.requirements_basis(required),
        reason=ctx.reason("supplier statement on the incoming resin"),
    )


@sensitive_variables()
def seed_lots(ctx):
    """Contrasting holds. A needs a review, B another container despite an accepted deviation."""
    from analytical import services as analytical
    from sampling import containers, receipts
    from stability.services import record_location

    from .lots import Lots

    work = Lots(ctx)
    reason = ctx.reason("individual container identity")
    store = record_location(
        actor=work.analyst,
        code=ctx.number("RESIN-STORE"),
        name="Synthetic resin sample store",
        condition="Synthetic indoor store",
        reason=reason,
    )
    for key, count in (("RESIN-A", 6), ("RESIN-B", 5)):
        lot = work.receive(
            key, MATERIAL, "chemical", containers=6, container_description="Synthetic resin tubs"
        )
        assignment = work.assign(lot, MATERIAL)
        items = [
            containers.Item(
                f"{lot.number}-C{n}", Decimal("12"), f"Synthetic shelf {n}", identifier=f"C{n}"
            )
            for n in range(1, count + 1)
        ]
        if key == "RESIN-A":
            items.append(
                containers.Item(
                    f"{lot.number}-BLEND",
                    Decimal("3"),
                    "Synthetic shelf 7",
                    members=tuple(item.reference for item in items[:3]),
                )
            )
            _certificate(ctx, lot)
        record = containers.record(
            actor=work.analyst,
            lot=lot,
            items=items,
            containers_total=6,
            sampled_at=timezone.now(),
            location="Synthetic sampling booth",
            expected_assignment=assignment.pk,
            reason=reason,
            deviation="" if count == 6 else ctx.reason("sixth container awaits sampling"),
        )
        for source in record.sources.select_related("sample"):
            receipts.record_receipt(
                actor=work.analyst,
                sample=source.sample,
                received_at=timezone.now(),
                quantity=source.quantity,
                identity_ok=True,
                container_ok=True,
                quantity_ok=True,
                condition="kept",
                location=store,
            )
        if record.deviation:
            review = record.deviation_review
            sampling.assess_deviation(
                actor=ctx.people["quality"],
                pin=ctx.pin("quality"),
                review=review,
                expected_revision=review.revision,
                accept=True,
                reason=ctx.reason("assessed deviation, identity still required for all six"),
            )
        lot.refresh_from_db()
        individual, holds = analytical.assign_container_tests(
            actor=work.analyst,
            lot=lot,
            expected_revision=lot.revision,
            reason=reason,
        )
        if holds or len(individual) != count:
            raise ValueError(f"{lot.number}: expected {count} individual tests ({holds}).")
        for test in individual:
            work.record(test, "conforms")
            work.submit(test)
            if test.sample.reference != f"{lot.number}-C6":
                work.review(test)
        if key == "RESIN-A":
            blend = record.sources.get(kind="composite").sample
            (extra,), _ = analytical.assign_tests(
                actor=work.analyst,
                sample=blend,
                supplementary=True,
                reason=ctx.reason("supplementary test on a composite of three samples"),
            )
            work.record(extra, "conforms")
            work.submit(extra)
            work.review(extra)
    ctx.write("Two container lots seeded. One awaits review, one needs another container.")
    return work.lots
