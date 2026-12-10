"""Approve the configuration the seed drafted: demo_config_author wrote it, demo_quality signs."""

from catalog import services as catalog
from catalog.models import Material, MethodRevision, RevisionStatus, SpecificationRevision
from core.models import RuleSet
from core.services import approve_rule
from sampling.management.commands.seed_qc_profiles import PROFILES
from sampling.models import SamplingPlanRevision

SEGMENTS = ("pharma", "supplement", "food", "chemical", "device")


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
    for model in (MethodRevision, SpecificationRevision, SamplingPlanRevision):
        for revision in model.objects.filter(author=author, status=RevisionStatus.DRAFT).order_by(
            "pk"
        ):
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
    ctx.write(f"{approved} seeded configuration records approved by demo_quality.")
    return approved
