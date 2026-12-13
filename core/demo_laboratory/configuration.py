"""Approve the configuration the seed drafted: demo_config_author wrote it, demo_quality signs."""

from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from catalog import services as catalog
from catalog.models import (
    Material,
    MethodRevision,
    RevisionStatus,
    Specification,
    SpecificationRevision,
)
from core.models import RuleSet
from core.services import approve_rule, save_rule
from sampling.management.commands.seed_qc_profiles import METHODS, PROFILES
from sampling.models import SamplingPlanRevision

SEGMENTS = ("pharma", "supplement", "food", "chemical", "device")
# The segments and materials the laboratory's records use.
NEEDED_SEGMENTS = ("device", "supplement")
NEEDED_MATERIALS = ("syn-housing", "syn-botanical")
# The changes demo_config_author proposes and leaves for demo_quality to approve: a rule set
# drafted from the chemical one (under a code of its own, so that the seeded presets stay as
# seed_demo checks them) and a new version of a specification that no seeded lot is under.
DRAFTED_RULE_SET = "chemical-proposal"
DRAFTED_FROM = "chemical"
DRAFTED_SPECIFICATION = "syn-solvent-finished"


def seeded_drafts():
    """The draft methods, specifications and sampling plans seed_qc_profiles wrote, by code:
    a draft someone else wrote under demo_config_author is never signed by the seed."""
    specifications = [f"{p['material'][0]}-{p['stage']}" for p in PROFILES]
    return (
        (MethodRevision, {"method__code__in": list(METHODS)}),
        (SpecificationRevision, {"specification__code__in": specifications}),
        (SamplingPlanRevision, {"plan__code__in": [f"{code}-plan" for code in specifications]}),
    )


def _allow_demo_retest(ctx, revision):
    """Allow one investigated retest of tensile force in the synthetic housing profile."""
    author = ctx.people["config_author"]
    line = revision.tests.get(code="break-force")
    housing = next(profile for profile in PROFILES if profile["material"][0] == "syn-housing")
    fields = next(test for test in housing["tests"] if test["code"] == line.code)
    reason = ctx.reason("allow one authorized retest for the synthetic investigation")
    method, position = line.method, line.position
    revision = catalog.remove_test_line(actor=author, line=line, reason=reason)
    catalog.add_test_line(
        actor=author,
        revision=revision,
        reason=reason,
        position=position,
        **(fields | {"method": method, "max_retests": 1}),
    )
    revision.refresh_from_db()
    return revision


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
            if (
                model is SpecificationRevision
                and revision.specification.code == "syn-housing-incoming"
            ):
                revision = _allow_demo_retest(ctx, revision)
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


def draft_changes(ctx):
    """demo_config_author drafts a rule set from the chemical one and a new version of the
    solvent's specification, unsigned: the quality dashboard shows them under Approvals waiting
    for me to demo_quality, and not to their author."""
    author = ctx.people["config_author"]
    reason = ctx.reason("a proposed change left for demo_quality to approve")
    now = timezone.now()
    rule = RuleSet.objects.filter(code=DRAFTED_FROM, status="approved").latest("version")
    save_rule(
        actor=author,
        code=DRAFTED_RULE_SET,
        segment=rule.segment,
        policy=rule.policy,
        effective_from=now,
        effective_until=rule.effective_until,
        reason=reason,
    )
    specification = Specification.objects.get(code=DRAFTED_SPECIFICATION)
    approved = specification.revisions.filter(status=RevisionStatus.APPROVED).latest("version")
    catalog.new_specification_revision(
        actor=author,
        specification=specification,
        basis=approved.basis,
        effective_from=now,
        effective_until=approved.effective_until,
        reason=reason,
    )
    ctx.write("2 configuration drafts by demo_config_author left for approval.")
