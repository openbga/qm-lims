"""Cleaning verification plans, verifications, their samples and their conclusion.

Quality creates a plan with its first draft version, changes the draft (basis, visual
inspection, clean hold time, locations and residues) and another quality person who changed none
of it approves it with a signature. An analyst starts a verification after a cleaning under the
version in force, logs one sample per location (its tests are assigned at once) and records the
visual inspection. A quality person who did none of the verification's work concludes it with a
signature: met only when every location was sampled within the clean hold time, every residue
has a reviewed conforming result and the visual inspection passed; not met otherwise. A
verification after cleaning again follows a verification concluded as not met, which stays as
it was.

Locks, in order: the actor's account (``lock_account``, or the signer's in ``sign_transition``),
the plan, then the version or the verification. The testing module locks a test, then the
verification of its sample, and advances the verification's revision with every change of the
tests' evidence: a conclusion opened before it is stale.
"""

from datetime import timedelta

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from catalog.models import MethodRevision
from catalog.services import digest
from catalog.units import plain
from core.audit import record_event, snapshot
from core.models import AuditEvent, ElectronicSignature
from core.services import require_role, sign_transition
from laboratory.services import lock_account

from .models import Location, Plan, Residue, Sample, Verification, Version

QUALITY = "quality"
ANALYST = "analyst"
READ_ROLES = ("analyst", "reviewer", "quality", "admin", "auditor")
CLOCK_SKEW = timedelta(minutes=5)
STALE = "Record changed. Reload before saving."
DRAFT_ACTIONS = (
    "cleaning_version.drafted",
    "cleaning_version.changed",
    "cleaning_version.location_added",
    "cleaning_version.location_removed",
    "cleaning_version.residue_added",
    "cleaning_version.residue_removed",
)
INDEPENDENT_APPROVAL = "You drafted or changed this version; another quality person approves it."
INDEPENDENT_CONCLUSION = (
    "You did work of this verification (started it, took or logged a sample, recorded the "
    "visual inspection, recorded, submitted or reviewed a result, or investigated one); a "
    "quality person who did none of it concludes it."
)
VERSION_FIELDS = ("basis", "visual_inspection", "clean_hold_hours")
OUTCOME = Verification.Outcome


def _require_reason(reason):
    if not (reason or "").strip():
        raise ValidationError("A reason is required.")


def _strip(value):
    return value.strip() if isinstance(value, str) else value


def _check_revision(locked, expected_revision):
    if expected_revision is None or locked.revision != expected_revision:
        raise ValidationError(STALE)


def _lock_plan(plan):
    """The plan row, locked against other writers of its versions and verifications. It never
    changes, so the lock only serializes them."""
    return Plan.objects.select_for_update(no_key=True).get(pk=plan.pk)


def _actors(obj, actions):
    return set(
        AuditEvent.objects.filter(
            object_type=obj._meta.label_lower, object_id=str(obj.pk), action__in=actions
        ).values_list("actor_id", flat=True)
    )


# Plans and versions ---------------------------------------------------------------------------


def in_force(plan):
    """The approved version of ``plan`` in force: approved and not superseded, or None."""
    return (
        Version.objects.filter(plan=plan, state=Version.State.APPROVED, superseded_at__isnull=True)
        .order_by("-version")
        .first()
    )


def draft_of(plan):
    return Version.objects.filter(plan=plan, state=Version.State.DRAFT).first()


def _version_values(values):
    data = {name: _strip(values.get(name)) for name in VERSION_FIELDS}
    data["basis"] = data["basis"] or ""
    data["visual_inspection"] = data["visual_inspection"] or ""
    return data


@transaction.atomic
def create_plan(*, actor, code, equipment, title, reason, **values):
    """Create a plan and its first version, a draft."""
    require_role(actor, QUALITY)
    _require_reason(reason)
    lock_account(actor)
    code = _strip(code) or ""
    if Plan.objects.filter(code__iexact=code).exists():
        raise ValidationError({"code": "A plan has this code."})
    plan = Plan(code=code, equipment=_strip(equipment) or "", title=_strip(title) or "")
    plan.created_by = actor
    plan.full_clean()
    plan.save()
    version = Version(plan=plan, version=1, drafted_by=actor, **_version_values(values))
    version.full_clean()
    version.save()
    record_event(
        actor=actor, action="cleaning_plan.created", obj=plan, after=snapshot(plan), reason=reason
    )
    record_event(
        actor=actor,
        action="cleaning_version.drafted",
        obj=version,
        after=snapshot(version),
        reason=reason,
    )
    return plan


@transaction.atomic
def draft_version(*, actor, plan, reason):
    """Draft the next version of ``plan`` from the version in force: its basis, visual
    inspection, clean hold time, locations and residues. One draft at a time."""
    require_role(actor, QUALITY)
    _require_reason(reason)
    lock_account(actor)
    plan = _lock_plan(plan)
    if draft_of(plan) is not None:
        raise ValidationError(f"{plan.code} has a draft version: change that draft instead.")
    source = in_force(plan)
    if source is None:
        raise ValidationError(f"{plan.code} has no approved version to start from.")
    last = Version.objects.filter(plan=plan).order_by("-version").first()
    version = Version(
        plan=plan,
        version=last.version + 1,
        drafted_by=actor,
        **{name: getattr(source, name) for name in VERSION_FIELDS},
    )
    version.full_clean()
    version.save()
    for location in source.locations.prefetch_related("residues"):
        copy = Location.objects.create(
            version=version, code=location.code, name=location.name, technique=location.technique
        )
        Residue.objects.bulk_create(
            Residue(
                location=copy,
                code=residue.code,
                name=residue.name,
                kind=residue.kind,
                method_id=residue.method_id,
                unit=residue.unit,
                limit=residue.limit,
                reporting_decimals=residue.reporting_decimals,
            )
            for residue in location.residues.all()
        )
    record_event(
        actor=actor,
        action="cleaning_version.drafted",
        obj=version,
        after={**snapshot(version), "from_version": source.version, **version_lines(version)},
        reason=reason,
    )
    return version


def _locked_draft(version, expected_revision):
    locked = Version.objects.select_for_update().select_related("plan").get(pk=version.pk)
    if locked.state != Version.State.DRAFT:
        raise ValidationError(f"{locked.identifier} is approved: draft a new version instead.")
    _check_revision(locked, expected_revision)
    return locked


def _touch(locked, actor, action, before, after, reason):
    locked.revision += 1
    locked.full_clean()
    locked.save()
    record_event(actor=actor, action=action, obj=locked, before=before, after=after, reason=reason)


@transaction.atomic
def change_version(*, actor, version, expected_revision, reason, **values):
    """Change a draft's basis, visual inspection and clean hold time."""
    require_role(actor, QUALITY)
    _require_reason(reason)
    lock_account(actor)
    _lock_plan(version.plan)
    locked = _locked_draft(version, expected_revision)
    data = _version_values(values)
    if all(getattr(locked, name) == value for name, value in data.items()):
        raise ValidationError("Nothing was changed.")
    before = snapshot(locked)
    for name, value in data.items():
        setattr(locked, name, value)
    _touch(locked, actor, "cleaning_version.changed", before, snapshot(locked), reason)
    return locked


@transaction.atomic
def add_location(*, actor, version, expected_revision, reason, code, name, technique):
    require_role(actor, QUALITY)
    _require_reason(reason)
    lock_account(actor)
    _lock_plan(version.plan)
    locked = _locked_draft(version, expected_revision)
    code = _strip(code) or ""
    if locked.locations.filter(code__iexact=code).exists():
        raise ValidationError({"code": "The version has a location with this code."})
    location = Location(version=locked, code=code, name=_strip(name) or "", technique=technique)
    location.full_clean()
    location.save()
    _touch(
        locked,
        actor,
        "cleaning_version.location_added",
        None,
        location_content(location),
        reason,
    )
    return location


@transaction.atomic
def remove_location(*, actor, location, expected_revision, reason):
    """Remove a location of a draft with its residues."""
    require_role(actor, QUALITY)
    _require_reason(reason)
    lock_account(actor)
    _lock_plan(location.version.plan)
    locked = _locked_draft(location.version, expected_revision)
    location = Location.objects.get(pk=location.pk, version=locked)
    before = location_content(location)
    location.residues.all().delete()
    location.delete()
    _touch(locked, actor, "cleaning_version.location_removed", before, None, reason)


def residue_problems(values):
    """{field: message} for a residue as entered, else {}."""
    errors = {}
    method = values.get("method")
    if method is not None and not method.is_effective(timezone.now()):
        errors["method"] = "Choose a method version in force."
    limit = values.get("limit")
    decimals = values.get("reporting_decimals")
    if (
        limit is not None
        and decimals is not None
        and limit != limit.quantize(type(limit)(1).scaleb(-decimals))
    ):
        errors["limit"] = f"Give the limit with at most {decimals} decimals, as it is reported."
    if not errors and method is not None and values.get("unit") and limit is not None:
        from .testing import line_problem

        probe = Residue(
            code=values.get("code") or "residue",
            name=values.get("name") or "",
            kind=values.get("kind"),
            method=method,
            unit=values.get("unit"),
            limit=limit,
            reporting_decimals=decimals,
        )
        if problem := line_problem(probe):
            errors["limit"] = f"The testing module would hold this residue: {problem}"
    return errors


@transaction.atomic
def add_residue(*, actor, location, expected_revision, reason, **values):
    """Add a residue tested at a location of a draft, with its method version and limit."""
    require_role(actor, QUALITY)
    _require_reason(reason)
    lock_account(actor)
    _lock_plan(location.version.plan)
    locked = _locked_draft(location.version, expected_revision)
    location = Location.objects.get(pk=location.pk, version=locked)
    code = _strip(values.get("code")) or ""
    if location.residues.filter(code__iexact=code).exists():
        raise ValidationError({"code": "The location already tests a residue with this code."})
    if errors := residue_problems(values):
        raise ValidationError(errors)
    residue = Residue(
        location=location,
        code=code,
        name=_strip(values.get("name")) or "",
        kind=values.get("kind"),
        method=values.get("method"),
        unit=values.get("unit"),
        limit=values.get("limit"),
        reporting_decimals=values.get("reporting_decimals"),
    )
    residue.full_clean()
    residue.save()
    _touch(
        locked,
        actor,
        "cleaning_version.residue_added",
        None,
        {"location": location.code, **residue_content(residue)},
        reason,
    )
    return residue


@transaction.atomic
def remove_residue(*, actor, residue, expected_revision, reason):
    require_role(actor, QUALITY)
    _require_reason(reason)
    lock_account(actor)
    version = residue.location.version
    _lock_plan(version.plan)
    locked = _locked_draft(version, expected_revision)
    residue = Residue.objects.select_related("location").get(
        pk=residue.pk, location__version=locked
    )
    before = {"location": residue.location.code, **residue_content(residue)}
    residue.delete()
    _touch(locked, actor, "cleaning_version.residue_removed", before, None, reason)


def drafters(version):
    return _actors(version, DRAFT_ACTIONS) | {version.drafted_by_id}


def version_problems(version, at=None):
    """Why a draft could not be approved as it stands, as a list; empty when it can."""
    from .testing import line_problem

    at = at or timezone.now()
    locations = list(version.locations.prefetch_related("residues__method__method"))
    if not locations:
        return ["Add at least one sampling location."]
    problems = []
    for location in locations:
        residues = list(location.residues.all())
        if not residues:
            problems.append(f"{location.code}: add at least one residue.")
        for residue in residues:
            if not residue.method.is_effective(at):
                problems.append(
                    f"{location.code} {residue.code}: method {residue.method.method.code} "
                    f"version {residue.method.version} is not in force."
                )
            elif problem := line_problem(residue):
                problems.append(f"{location.code} {residue.code}: {problem}")
    return problems


def approval_denial(actor, version):
    """Why ``actor`` cannot approve ``version`` now, or "". Signing checks it again under lock."""
    if version.state != Version.State.DRAFT:
        return f"{version.identifier} is already approved."
    if actor.pk in drafters(version):
        return INDEPENDENT_APPROVAL
    if problems := version_problems(version):
        return "Not ready to approve. " + " ".join(problems)
    return ""


def residue_content(residue):
    return {
        "code": residue.code,
        "name": residue.name,
        "kind": residue.kind,
        "method": {
            "id": residue.method_id,
            "code": residue.method.method.code,
            "version": residue.method.version,
            "approved_hash": residue.method.approved_hash,
        },
        "unit": residue.unit,
        "limit": plain(residue.limit),
        "reporting_decimals": residue.reporting_decimals,
    }


def location_content(location):
    return {
        "code": location.code,
        "name": location.name,
        "technique": location.technique,
        "residues": [residue_content(r) for r in location.residues.order_by("code", "pk")],
    }


def version_lines(version):
    return {
        "locations": [location_content(loc) for loc in version.locations.order_by("code", "pk")]
    }


def frozen_version(version):
    plan = version.plan
    content = {
        "schema": "oq.cleaning-plan/1",
        "plan": {"code": plan.code, "equipment": plan.equipment, "title": plan.title},
        "version": version.version,
        "basis": version.basis,
        "visual_inspection": version.visual_inspection,
        "clean_hold_hours": version.clean_hold_hours,
        **version_lines(version),
    }
    return content, digest(content)


@sensitive_variables("pin")
def approve_version(*, actor, pin, version, expected_revision, reason):
    """Approve a draft with a signature: verifications started from the signing moment are under
    it, and the version in force before stops applying (verifications started under it keep
    it)."""
    plan = version.plan

    def lock():
        _lock_plan(plan)

    def apply(locked):
        if locked.state != Version.State.DRAFT:
            raise ValidationError(f"{locked.identifier} is already approved.")
        if actor.pk in drafters(locked):
            raise PermissionDenied(INDEPENDENT_APPROVAL)
        moment = locked._signing_timestamp
        if problems := version_problems(locked, moment):
            raise ValidationError(problems)
        for previous in Version.objects.select_for_update().filter(
            plan_id=locked.plan_id, state=Version.State.APPROVED, superseded_at__isnull=True
        ):
            before = snapshot(previous)
            previous.superseded_at = moment
            previous.save(update_fields=["superseded_at"])
            record_event(
                actor=actor,
                action="cleaning_version.superseded",
                obj=previous,
                before=before,
                after=snapshot(previous),
                reason=f"Superseded by version {locked.version}: {reason}",
            )
        locked.content, locked.content_hash = frozen_version(locked)
        locked.state = Version.State.APPROVED
        locked.approved_at = moment

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=version,
        expected_revision=expected_revision,
        meaning="approved",
        reason=reason,
        permission=QUALITY,
        apply=apply,
        prepare=lock,
    )


# Verifications ---------------------------------------------------------------------------------


def samplers():
    """Active accounts holding the analyst role: the people a sample can be taken by."""
    return (
        get_user_model()
        .objects.filter(is_active=True, groups__name=ANALYST)
        .distinct()
        .order_by("username")
    )


def follow_refusal(failed, plan):
    """Why cleaning again cannot follow ``failed``, or ""."""
    if failed.version.plan_id != plan.pk:
        return f"{failed.identifier} is a verification of another plan."
    if failed.state != Verification.State.CONCLUDED or failed.outcome != OUTCOME.NOT_MET:
        return f"{failed.identifier} is not concluded as not meeting the plan."
    if Verification.objects.filter(follows=failed).exists():
        return f"{failed.identifier} is already followed by another verification."
    return ""


@transaction.atomic
def start_verification(
    *, actor, plan, cleaning_reference, product, batch, cleaned_at, reason, follows=None
):
    """Start the verification of one cleaning of the plan's equipment under the version in
    force. ``follows`` is the verification concluded as not met that this cleaning again
    follows."""
    require_role(actor, ANALYST)
    _require_reason(reason)
    lock_account(actor)
    plan = _lock_plan(plan)
    version = in_force(plan)
    if version is None:
        raise ValidationError(f"{plan.code} has no approved version in force.")
    from .testing import method_holds

    residues = Residue.objects.filter(location__version=version).select_related("method__method")
    if holds := method_holds(residues, timezone.now()):
        raise ValidationError(holds)
    if cleaned_at is None:
        raise ValidationError({"cleaned_at": "Enter when the cleaning ended."})
    if cleaned_at > timezone.now() + CLOCK_SKEW:
        raise ValidationError({"cleaned_at": "The cleaning cannot end in the future."})
    if follows is not None:
        failed = Verification.objects.select_for_update().get(pk=follows.pk)
        if refusal := follow_refusal(failed, plan):
            raise ValidationError({"follows": refusal})
        follows = failed
    verification = Verification(
        version=version,
        follows=follows,
        cleaning_reference=_strip(cleaning_reference) or "",
        product=_strip(product) or "",
        batch=_strip(batch) or "",
        cleaned_at=cleaned_at,
        started_by=actor,
    )
    verification.full_clean()
    verification.save()
    record_event(
        actor=actor,
        action="cleaning_verification.started",
        obj=verification,
        after=snapshot(verification),
        reason=reason,
    )
    return verification


def _locked_verification(verification, expected_revision):
    locked = (
        Verification.objects.select_for_update(of=("self",))
        .select_related("version__plan")
        .get(pk=verification.pk)
    )
    if locked.state != Verification.State.OPEN:
        raise ValidationError(f"{locked.identifier} is concluded: it takes no more work.")
    _check_revision(locked, expected_revision)
    return locked


def unsampled(verification):
    """The locations of the verification's plan version without a sample, in code order."""
    return list(
        verification.version.locations.exclude(samples__verification=verification).order_by("code")
    )


@transaction.atomic
def log_sample(*, actor, verification, expected_revision, location, taken_at, taken_by, note=""):
    """Log the sample taken at one location of the verification's plan version and assign its
    tests, one per residue, under the version's limits."""
    from analytical.services import assign_cleaning_tests

    require_role(actor, ANALYST)
    lock_account(actor)
    _lock_plan(verification.version.plan)
    locked = _locked_verification(verification, expected_revision)
    if location.version_id != locked.version_id:
        raise ValidationError({"location": "Choose a location of the verification's plan."})
    if Sample.objects.filter(verification=locked, location=location).exists():
        raise ValidationError({"location": f"{location.code} is already sampled."})
    if taken_at is None:
        raise ValidationError({"taken_at": "Enter when the sample was taken."})
    if taken_at < locked.cleaned_at:
        raise ValidationError({"taken_at": "A sample is taken after the cleaning ended."})
    if taken_at > timezone.now() + CLOCK_SKEW:
        raise ValidationError({"taken_at": "A sample cannot be taken in the future."})
    if not samplers().filter(pk=taken_by.pk).exists():
        raise ValidationError({"taken_by": "Choose an active analyst."})
    sample = Sample(
        verification=locked,
        location=location,
        reference=f"{locked.identifier}-{location.code}",
        taken_at=taken_at,
        taken_by=taken_by,
        note=_strip(note) or "",
        logged_by=actor,
    )
    sample.full_clean()
    sample.save()
    record_event(
        actor=actor,
        action="cleaning_sample.logged",
        obj=sample,
        after=snapshot(sample),
        reason=f"Sample at {location.code} of {locked.identifier}",
    )
    assign_cleaning_tests(
        actor=actor,
        sample=sample,
        reason=f"Residues of {location.code} in {locked.version.identifier}",
    )
    locked.revision += 1
    locked.save(update_fields=["revision"])
    return sample


@transaction.atomic
def record_visual(*, actor, verification, expected_revision, visual, note, reference, reason):
    """Record the visual inspection after cleaning, once. A failed inspection names the
    investigation opened in the site's quality system; the verification cannot meet the plan."""
    require_role(actor, ANALYST)
    _require_reason(reason)
    lock_account(actor)
    _lock_plan(verification.version.plan)
    locked = _locked_verification(verification, expected_revision)
    if locked.visual:
        raise ValidationError("The visual inspection is already recorded.")
    if visual not in (Verification.Visual.PASSED, Verification.Visual.FAILED):
        raise ValidationError({"visual": "Choose whether the visual inspection passed."})
    note = _strip(note) or ""
    reference = _strip(reference) or ""
    if visual == Verification.Visual.FAILED:
        if not note:
            raise ValidationError({"visual_note": "Describe what was seen."})
        if not reference:
            raise ValidationError(
                {"visual_reference": "Name the investigation in the site's quality system."}
            )
    elif reference:
        raise ValidationError(
            {"visual_reference": "A passed visual inspection names no investigation."}
        )
    before = snapshot(locked)
    locked.visual = visual
    locked.visual_note = note
    locked.visual_reference = reference
    locked.visual_by = actor
    locked.visual_at = timezone.now()
    _touch(locked, actor, "cleaning_verification.visual_recorded", before, snapshot(locked), reason)
    return locked


# Conclusion ------------------------------------------------------------------------------------


def tests_of(verification):
    from analytical.models import AnalyticalTest

    return AnalyticalTest.objects.filter(cleaning_sample__verification=verification)


def investigations_of(verification):
    from analytical.models import Investigation

    return Investigation.objects.filter(test__cleaning_sample__verification=verification)


def author_ids(verification):
    """Who may not conclude the verification: whoever started it, took or logged a sample,
    recorded the visual inspection, produced, submitted or reviewed a result of its tests, or
    investigated one. Assigning tests, authorizing a retest or concluding an investigation is
    not this work."""
    from analytical.gates import investigation_author_ids, tests_author_ids

    tests = tests_of(verification)
    ids = {verification.started_by_id, verification.visual_by_id}
    for taken, logged in verification.samples.values_list("taken_by_id", "logged_by_id"):
        ids |= {taken, logged}
    ids |= tests_author_ids(tests)
    ids |= set(
        ElectronicSignature.objects.filter(
            object_type="analytical.analyticaltest",
            object_id__in=[str(pk) for pk in tests.values_list("pk", flat=True)],
            meaning="reviewed",
        ).values_list("signer_id", flat=True)
    )
    ids |= investigation_author_ids(investigations_of(verification))
    return ids - {None}


class Review:
    """What the verification's page and its conclusion show, read once: each location's sample
    with the outcome of its residues, what blocks a conclusion, what blocks meeting the plan."""

    def __init__(self, verification):
        from analytical import outcomes

        self.verification = verification
        version = verification.version
        tests = list(
            tests_of(verification).select_related("cleaning_sample").order_by("test_code", "pk")
        )
        investigations = list(investigations_of(verification).select_related("test").order_by("pk"))
        samples = {s.location_id: s for s in verification.samples.select_related("taken_by")}
        self.locations = []
        self.in_progress = outcomes.work_in_progress(
            tests_of(verification), investigations_of(verification)
        )
        self.not_met = []  # why the plan was not met
        self.blockers = []  # why it is not known yet whether it was
        hold = version.clean_hold_hours
        for location in version.locations.prefetch_related("residues").order_by("code"):
            sample = samples.get(location.pk)
            codes = [residue.code for residue in location.residues.order_by("code")]
            entry = {"location": location, "sample": sample, "rows": [], "outcome": ""}
            if sample is None:
                self.blockers.append(f"{location.code} is not sampled.")
            else:
                own = [t for t in tests if t.cleaning_sample_id == sample.pk]
                related = [
                    inv for inv in investigations if inv.test.cleaning_sample_id == sample.pk
                ]
                blockers, rows, outcome = outcomes.results(codes, own, related)
                entry.update(rows=rows, outcome=outcome, investigations=related)
                self.blockers.extend(f"{sample.reference}: {reason}" for reason in blockers)
                if outcomes.failed(rows):
                    self.not_met.append(f"{sample.reference}: a result is above its limit.")
                if hold and sample.taken_at - verification.cleaned_at > timedelta(hours=hold):
                    self.not_met.append(
                        f"{sample.reference} was taken after the clean hold time of {hold} hours."
                    )
            self.locations.append(entry)
        if verification.visual == Verification.Visual.FAILED:
            self.not_met.append("The visual inspection failed.")
        elif not verification.visual:
            self.blockers.append("The visual inspection is not recorded.")
        self.investigations = investigations

    @property
    def meets(self):
        """Whether the verification met the plan: nothing failed and nothing is pending."""
        return not self.not_met and not self.blockers and not self.in_progress

    def outcome_refusal(self, outcome):
        """Why the verification cannot be concluded with ``outcome`` now, or ""."""
        if self.in_progress:
            return "Work is in progress. " + " ".join(self.in_progress)
        if outcome == OUTCOME.MET and not self.meets:
            return "The plan is not met. " + " ".join(self.not_met + self.blockers)
        return ""


def conclusion_denial(actor, verification):
    """Why ``actor`` cannot conclude ``verification`` now, or ""."""
    if verification.state != Verification.State.OPEN:
        return f"{verification.identifier} is already concluded."
    if actor.pk in author_ids(verification):
        return INDEPENDENT_CONCLUSION
    return ""


def frozen(verification, review, outcome, conclusion):
    from analytical import outcomes

    version = verification.version
    return {
        "schema": "oq.cleaning-verification/1",
        "verification": verification.identifier,
        "plan": {
            "code": version.plan.code,
            "version": version.version,
            "content_hash": version.content_hash,
        },
        "equipment": version.plan.equipment,
        "cleaning_reference": verification.cleaning_reference,
        "product": verification.product,
        "batch": verification.batch,
        "cleaned_at": verification.cleaned_at.isoformat(),
        "follows": verification.follows.identifier if verification.follows_id else None,
        "visual": {
            "result": verification.visual,
            "note": verification.visual_note,
            "reference": verification.visual_reference,
        },
        "locations": [
            {
                "location": entry["location"].code,
                "technique": entry["location"].technique,
                "sample": entry["sample"].reference if entry["sample"] else None,
                "taken_at": entry["sample"].taken_at.isoformat() if entry["sample"] else None,
                "outcome": entry["outcome"],
                "results": outcomes.frozen_rows(entry["rows"]),
            }
            for entry in review.locations
        ],
        "investigations": outcomes.frozen_investigations(review.investigations),
        "not_met": review.not_met,
        "pending": review.blockers,
        "outcome": outcome,
        "conclusion": conclusion,
    }


@sensitive_variables("pin")
def conclude(*, actor, pin, verification, expected_revision, outcome, conclusion, reason):
    """Conclude whether the verification met the plan, with a signature that freezes its
    record. Met only when ``Review.meets``; not met once no work is in progress. The conclusion
    does not release the equipment."""
    conclusion = _strip(conclusion) or ""
    if outcome not in OUTCOME.values:
        raise ValidationError({"outcome": "Choose whether the verification met the plan."})
    if not conclusion:
        raise ValidationError({"conclusion": "State the conclusion."})

    def lock():
        _lock_plan(verification.version.plan)

    def apply(locked):
        if locked.state != Verification.State.OPEN:
            raise ValidationError(f"{locked.identifier} is already concluded.")
        if actor.pk in author_ids(locked):
            raise PermissionDenied(INDEPENDENT_CONCLUSION)
        review = Review(locked)
        if refusal := review.outcome_refusal(outcome):
            raise ValidationError(refusal)
        locked.content = frozen(locked, review, outcome, conclusion)
        locked.content_hash = digest(locked.content)
        locked.state = Verification.State.CONCLUDED
        locked.outcome = outcome
        locked.conclusion = conclusion
        locked.concluded_at = locked._signing_timestamp

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=verification,
        expected_revision=expected_revision,
        meaning="concluded",
        reason=reason,
        permission=QUALITY,
        apply=apply,
        prepare=lock,
    )


def method_versions():
    """Approved method versions in force: what a residue can be tested by."""
    now = timezone.now()
    return [
        revision
        for revision in MethodRevision.objects.filter(status="approved")
        .select_related("method")
        .order_by("method__code", "-version")
        if revision.is_effective(now)
    ]
