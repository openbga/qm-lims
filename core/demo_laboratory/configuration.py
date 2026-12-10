"""Approve the configuration the seed drafted: demo_config_author wrote it, demo_quality signs."""

from django.views.decorators.debug import sensitive_variables

from catalog import services as catalog
from catalog.models import Material, MethodRevision, RevisionStatus, SpecificationRevision
from core.models import RuleSet
from core.services import approve_rule
from sampling.management.commands.seed_qc_profiles import METHODS, PROFILES
from sampling.models import SamplingPlanRevision

SEGMENTS = ("pharma", "supplement", "food", "chemical", "device")
# The segments and materials the laboratory's records use.
NEEDED_SEGMENTS = ("device", "supplement")
NEEDED_MATERIALS = ("syn-housing", "syn-botanical")


def seeded_drafts():
    """The draft methods, specifications and sampling plans seed_qc_profiles wrote, by code:
    a draft someone else wrote under demo_config_author is never signed by the seed."""
    specifications = [f"{p['material'][0]}-{p['stage']}" for p in PROFILES]
    return (
        (MethodRevision, {"method__code__in": list(METHODS)}),
        (SpecificationRevision, {"specification__code__in": specifications}),
        (SamplingPlanRevision, {"plan__code__in": [f"{code}-plan" for code in specifications]}),
    )


@sensitive_variables()
def approve_configuration(ctx):
    """Sign every draft rule set, method, specification and sampling plan of the seed.

    Methods come before the specifications that name them. Each approval is a signature by
    demo_quality, who authored none of the drafts.
    """
    author, quality = ctx.people["config_author"], ctx.people["quality"]
    approved = 0
    for rule in RuleSet.objects.filter(code__in=SEGMENTS, author=author, status="draft").order_by(
        "code", "version"
    ):
        approve_rule(
            actor=quality,
            pin=ctx.pin("quality"),
            rule=rule,
            expected_revision=rule.revision,
            reason=ctx.reason("rule set reviewed for the demonstration only"),
        )
        approved += 1
    for model, seeded in seeded_drafts():
        drafts = model.objects.filter(author=author, status=RevisionStatus.DRAFT, **seeded)
        for revision in drafts.order_by("pk"):
            catalog.approve_revision(
                actor=quality,
                pin=ctx.pin("quality"),
                revision=revision,
                expected_revision=revision.revision,
                reason=ctx.reason("configuration reviewed for the demonstration only"),
            )
            approved += 1
    ctx.rules = {
        rule.segment: rule
        for rule in RuleSet.objects.filter(code__in=SEGMENTS, status="approved").order_by("version")
    }
    ctx.materials = {
        material.code: material
        for material in Material.objects.filter(
            code__in=[profile["material"][0] for profile in PROFILES]
        )
    }
    missing = [s for s in NEEDED_SEGMENTS if s not in ctx.rules] + [
        m for m in NEEDED_MATERIALS if m not in ctx.materials
    ]
    if missing:
        raise ValueError(
            "The seeded configuration is incomplete, so the laboratory cannot be seeded: "
            + ", ".join(missing)
            + " not approved. Run reset_demo on a demonstration, or seed an empty database."
        )
    ctx.write(f"{approved} seeded configuration records approved by demo_quality.")
    return approved
