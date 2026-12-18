"""A synthetic four-lot example and one overdue calendar interval for Reminders."""

from dataclasses import replace
from decimal import Decimal

from django.views.decorators.debug import sensitive_variables

from core.services import approve_rule, save_rule
from quality import certificates, reliance
from suppliers import qualification
from suppliers.models import Supplier

from .lots import DEVICE, Lots

DEVICE_RULE = "device-supplier"
STATED = (
    ("length", "10.00", "9.95 to 10.05 mm", "SYN-DIMENSION"),
    ("break-force", "62.0", "At least 50 N", "SYN-FORCE"),
)


@sensitive_variables()
def _rules(ctx):
    """Leave the seeded device preset alone. Identity still belongs to the laboratory."""
    rule = save_rule(
        actor=ctx.people["config_author"],
        code=DEVICE_RULE,
        segment="device",
        policy=ctx.rules["device"].policy | {"supplier_results": {"own_tests": ["identity"]}},
        effective_from=ctx.at(days=-5),
        effective_until=ctx.at(days=365),
        reason=ctx.reason("allow reliance on qualified dimensional and force results"),
    )
    return approve_rule(
        actor=ctx.people["quality"],
        pin=ctx.pin("quality"),
        rule=rule,
        expected_revision=rule.revision,
        reason=ctx.reason("reviewed the conditions of certificate reliance"),
    )


@sensitive_variables()
def _qualify(ctx, supplier, suffix, material, codes, **interval):
    item = qualification.record_qualification(
        actor=ctx.people["config_author"],
        supplier=supplier,
        material=ctx.materials[material],
        test_codes=codes,
        basis=ctx.reason("supplier audit and comparison report assessed"),
        evidence_ref=ctx.number(f"RC-QUAL-{suffix}"),
        valid_from=ctx.day(-90),
        valid_until=ctx.day(270),
        reason=ctx.reason("evidence recorded"),
        **interval,
    )
    return qualification.approve_qualification(
        actor=ctx.people["quality"],
        pin=ctx.pin("quality"),
        qualification=item,
        expected_revision=item.revision,
        reason=ctx.reason("reviewed supplier scope and evidence"),
    )


def _certificate(ctx, supplier, lot, key, day):
    required, _ = certificates.lot_requirements(lot)
    return certificates.record_certificate(
        actor=ctx.people["analyst"],
        lot=lot,
        reason=ctx.reason("transcribed supplier certificate"),
        basis=certificates.requirements_basis(required),
        number=ctx.number(f"CERT-{key}"),
        issued_by=supplier.name,
        issued_on=day,
        stated_lot=ctx.number(f"SUP-{key}"),
        document_ref=ctx.number(f"DOC-{key}"),
        notes="",
        results=[
            {
                "test_code": code,
                "value": Decimal(value),
                "qualifier": "",
                "outcome": "",
                "stated_text": "",
                "method": method,
                "limits": limits,
            }
            for code, value, limits, method in STATED
        ],
    )


@sensitive_variables()
def seed_reconfirmation(ctx):
    from core.management.commands.seed_demo import SUPPLIERS

    supplier = Supplier.objects.get(code=SUPPLIERS[1][0])
    codes = [row[0] for row in STATED]
    _qualify(ctx, supplier, "A", DEVICE, codes)
    _qualify(ctx, supplier, "B", DEVICE, codes, every_lots=3)
    _qualify(ctx, supplier, "C", "syn-solvent", ["purity"], every_months=2)
    lots = Lots(replace(ctx, rules={"device": _rules(ctx)}))
    for position in range(1, 5):
        key = f"RC-{position}"
        day = ctx.day(position - 4)
        lot = lots.receive(key, supplier=supplier, received_on=day)
        lots.assign(lot)
        certificate = _certificate(ctx, supplier, lot, key, day)
        if position < 3:
            for result in certificate.results.all():
                reliance.propose_acceptance(
                    actor=ctx.people["analyst"],
                    result=result,
                    basis=reliance.basis_token(reliance.proposal_basis(lot, result)),
                    reason=ctx.reason("request independent review of supplier result"),
                )
        elif position == 3:
            lots.recorded(lots.sample(lot), review=True)
    ctx.write("Supplier comparisons: RC-1 and RC-2 proposed, RC-3 tested, RC-4 on hold.")
