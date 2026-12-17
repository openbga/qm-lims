"""Cleaning verification of a synthetic granulator: a failure investigated, then a pass after
cleaning again.

demo_config_author (quality) writes the plan: two swab locations and a final rinse, each with a
synthetic limit that is not a health-based limit. demo_quality approves it and the swab method
version, and demo_analyst's qualification for that method. After a cleaning, demo_analyst logs
the samples and records the results; one swab is above its limit and opens an investigation,
which demo_quality concludes as confirmed after demo_analyst's assessment, and demo_reviewer
reviews every result. demo_quality, who did none of the verification's work, concludes that it
did not meet the plan. demo_analyst then verifies the cleaning again, every result passes, and
demo_quality concludes that it met the plan. The failed verification stays on the record.
"""

from datetime import timedelta
from decimal import Decimal

from django.views.decorators.debug import sensitive_variables

from analytical import services as analytical
from analytical.models import AnalyticalTest, Investigation
from catalog import services as catalog
from cleaning import services
from cleaning.models import Verification
from laboratory import services as laboratory

PLAN_CODE = "SYNTHETIC-CV-GRAN-01"
EQUIPMENT = "SYNTHETIC-GRANULATOR-01"
METHOD = "syn-swab-hplc"
# (location, technique, residue, kind, unit, limit): synthetic limits, entered as approved.
LINES = (
    ("bowl-wall", "swab", "api-residue", "product", "µg/swab", "10.0"),
    ("impeller", "swab", "api-residue", "product", "µg/swab", "10.0"),
    ("final-rinse", "rinse", "toc", "toc", "ppb", "500"),
)
# What demo_analyst records: the first cleaning leaves the bowl wall above its limit.
FIRST = {"bowl-wall": "14.2", "impeller": "3.1", "final-rinse": "180"}
AGAIN = {"bowl-wall": "1.8", "impeller": "1.2", "final-rinse": "95"}


@sensitive_variables()
def _method(ctx):
    author, quality = ctx.people["config_author"], ctx.people["quality"]
    _, revision = catalog.create_method(
        actor=author,
        code=METHOD,
        title="Synthetic swab residue by HPLC",
        technique="HPLC-UV",
        document_ref=ctx.number("SOP-SWAB rev 1"),
        suitability_kind="validation",
        suitability_ref=ctx.number("VAL-SWAB rev 1"),
        requires_batch=False,
        effective_from=ctx.at(days=-90),
        effective_until=ctx.at(days=730),
        reason=ctx.reason("swab method for cleaning verification"),
    )
    revision.refresh_from_db()
    revision = catalog.approve_revision(
        actor=quality,
        pin=ctx.pin("quality"),
        revision=revision,
        expected_revision=revision.revision,
        reason=ctx.reason("swab method approved"),
    )
    qualification = laboratory.record_qualification(
        actor=author,
        user=ctx.people["analyst"],
        activity=METHOD,
        evidence_ref=ctx.number("QUAL-SWAB"),
        valid_from=ctx.day(-60),
        valid_until=ctx.day(300),
        reason=ctx.reason("analyst qualification evidence"),
    )
    laboratory.approve_qualification(
        actor=quality,
        pin=ctx.pin("quality"),
        qualification=qualification,
        expected_revision=qualification.revision,
        reason=ctx.reason("qualification reviewed"),
    )
    return revision


@sensitive_variables()
def _plan(ctx, method):
    author, quality = ctx.people["config_author"], ctx.people["quality"]
    plan = services.create_plan(
        actor=author,
        code=PLAN_CODE,
        equipment=EQUIPMENT,
        title="Synthetic granulator after product changeover",
        basis=ctx.number("CVP-GRAN rev 1: synthetic limits, not health-based limits"),
        visual_inspection="No visible residue on product-contact surfaces under the lamp.",
        clean_hold_hours=72,
        reason=ctx.reason("cleaning verification plan"),
    )
    version = services.draft_of(plan)
    for code, technique, residue, kind, unit, limit in LINES:
        version.refresh_from_db()
        location = services.add_location(
            actor=author,
            version=version,
            expected_revision=version.revision,
            reason=ctx.reason("sampling location"),
            code=code,
            name=f"Synthetic {code.replace('-', ' ')}",
            technique=technique,
        )
        version.refresh_from_db()
        services.add_residue(
            actor=author,
            location=location,
            expected_revision=version.revision,
            reason=ctx.reason("residue limit as approved"),
            code=residue,
            name="Synthetic active ingredient" if kind == "product" else "Total organic carbon",
            kind=kind,
            method=method,
            unit=unit,
            limit=Decimal(limit),
            reporting_decimals=1 if kind == "product" else 0,
        )
    version.refresh_from_db()
    services.approve_version(
        actor=quality,
        pin=ctx.pin("quality"),
        version=version,
        expected_revision=version.revision,
        reason=ctx.reason("cleaning verification plan approved"),
    )
    return plan


@sensitive_variables()
def _verify(ctx, plan, values, hours_ago, follows=None):
    """Start a verification, log its samples, record and submit every result and review the
    conforming ones; return the verification and the investigations opened."""
    analyst, reviewer = ctx.people["analyst"], ctx.people["reviewer"]
    verification = services.start_verification(
        actor=analyst,
        plan=plan,
        cleaning_reference=ctx.number(f"CLEAN-{hours_ago:03d}"),
        product="Synthetic product A",
        batch=ctx.number(f"BATCH-A{hours_ago:03d}"),
        cleaned_at=ctx.at(hours=-hours_ago),
        reason=ctx.reason("cleaning finished"),
        follows=follows,
    )
    for location in services.unsampled(verification):
        verification.refresh_from_db()
        services.log_sample(
            actor=analyst,
            verification=verification,
            expected_revision=verification.revision,
            location=location,
            taken_at=ctx.at(hours=-hours_ago) + timedelta(hours=1),
            taken_by=analyst,
        )
    opened = []
    tests = AnalyticalTest.objects.filter(cleaning_sample__verification=verification)
    for test in tests.select_related("cleaning_sample__location").order_by("pk"):
        analytical.record_observation(
            actor=analyst,
            test=test,
            value=Decimal(values[test.cleaning_sample.location.code]),
            raw_reference=ctx.number("RAW-SWAB rev 1"),
            reason=ctx.reason("swab result"),
        )
        test.refresh_from_db()
        test, investigation = analytical.submit_test(
            actor=analyst, test=test, expected_revision=test.revision, reason=ctx.reason("submit")
        )
        if investigation is not None:
            opened.append(investigation)
        test.refresh_from_db()
        analytical.review_test(
            actor=reviewer,
            pin=ctx.pin("reviewer"),
            test=test,
            expected_revision=test.revision,
            reason=ctx.reason("independent review of the swab result"),
        )
    verification.refresh_from_db()
    services.record_visual(
        actor=analyst,
        verification=verification,
        expected_revision=verification.revision,
        visual=Verification.Visual.PASSED,
        note="",
        reference="",
        reason=ctx.reason("visual inspection after cleaning"),
    )
    return verification, opened


@sensitive_variables()
def _conclude(ctx, verification, outcome, text):
    verification.refresh_from_db()
    return services.conclude(
        actor=ctx.people["quality"],
        pin=ctx.pin("quality"),
        verification=verification,
        expected_revision=verification.revision,
        outcome=outcome,
        conclusion=text,
        reason=ctx.reason("verification concluded"),
    )


@sensitive_variables()
def seed_cleaning(ctx):
    """The plan, a failed verification with its investigation and a passing one after it."""
    plan = _plan(ctx, _method(ctx))
    first, opened = _verify(ctx, plan, FIRST, hours_ago=30)
    for investigation in opened:
        analytical.add_entry(
            actor=ctx.people["analyst"],
            investigation=investigation,
            kind="assessment",
            text="Synthetic: extraction, standard and instrument checked; no laboratory error.",
        )
        investigation.refresh_from_db()
        analytical.conclude(
            actor=ctx.people["quality"],
            pin=ctx.pin("quality"),
            investigation=investigation,
            expected_revision=investigation.revision,
            outcome=Investigation.Outcome.CONFIRMED,
            assignable_cause="",
            no_nonconformance_reason=ctx.reason("the equipment is cleaned again under the plan"),
            reason=ctx.reason("residue above the limit confirmed"),
        )
    _conclude(
        ctx,
        first,
        Verification.Outcome.NOT_MET,
        "Synthetic: residue on the bowl wall above its limit; clean again.",
    )
    second, _ = _verify(ctx, plan, AGAIN, hours_ago=8, follows=first)
    _conclude(
        ctx,
        second,
        Verification.Outcome.MET,
        "Synthetic: every residue within its limit and the visual inspection passed.",
    )
    return plan
