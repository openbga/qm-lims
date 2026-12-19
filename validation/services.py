"""Validation records: the laboratory's acceptance of the system for its intended use, and its
rehearsals of recovery, downtime and upgrades.

One person records, a different quality person accepts with a signature; the recorder or any
quality person withdraws a record that will not be accepted. Recorded content is never edited.
The software holds no work because of these records: what changed since an acceptance is
shown for the laboratory to assess under its own change control.

Lock order: the actor's account first, then the validation rows. Accepting a use locks every
use-acceptance row in id order (there are few), so two acceptances serialize and the one
accepted before is superseded by exactly one.
"""

import hashlib
import json
import os

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, connection, transaction
from django.db.models import Q
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from core.audit import record_event, snapshot
from core.services import require_role, sign_transition

from . import reviews
from .models import (
    AccessDecision,
    PeriodicReview,
    Rehearsal,
    RehearsalFile,
    ReviewFinding,
    UseAcceptance,
)

KEEPER = "quality"
REHEARSAL_RECORDERS = ("quality", "admin")
READ_ROLES = ("analyst", "reviewer", "quality", "admin", "auditor")
OWNER_ROLES = ("analyst", "reviewer", "quality", "admin")
MAX_METHODS = 200
MAX_FILES = 20
USE = UseAcceptance.State
REHEARSAL = Rehearsal.State

# The approved configuration kinds frozen by an acceptance, in the order they are shown.
KINDS = (
    ("rule_sets", "Rule set"),
    ("specifications", "Specification"),
    ("methods", "Method"),
    ("sampling_plans", "Sampling plan"),
    ("stability_protocols", "Stability protocol"),
)


def _require_reason(reason):
    if not (reason or "").strip():
        raise ValidationError("A reason is required.")


def lock_account(actor):
    """The same first lock as signing and every other unsigned write (FOR NO KEY UPDATE)."""
    get_user_model().objects.select_for_update(no_key=True).get(pk=actor.pk)


def has_role(user, *roles):
    return user.groups.filter(name__in=roles).exists()


def running_release():
    """The source revision of the running release, as the deployment states it, or ""."""
    value = os.environ.get("SOURCE_REVISION") or os.environ.get("RENDER_GIT_COMMIT") or ""
    return value.strip()[:80]


def release_drift(acceptance, release):
    """Compare the stated running and accepted releases without reading configuration."""
    accepted = acceptance.accepted_release
    if not release:
        return (
            "unknown",
            "The deployment does not state its release (set SOURCE_REVISION), so the running "
            "release cannot be compared with the accepted one.",
        )
    if not accepted:
        return (
            "unknown",
            f"No release was stated when this record was accepted, so the running release "
            f"({release}) cannot be compared with it.",
        )
    if release != accepted:
        return "changed", f"The running release ({release}) is not the accepted one ({accepted})."
    return "", ""


def owner_candidates():
    """Active accounts holding a working role: a process or system owner is one of them."""
    return (
        get_user_model()
        .objects.filter(is_active=True, groups__name__in=OWNER_ROLES)
        .distinct()
        .order_by("username")
    )


# --- The approved configuration in force ---------------------------------------------------


def _in_force(queryset, at):
    return queryset.filter(
        Q(superseded_from__isnull=True) | Q(superseded_from__gt=at),
        status="approved",
        effective_from__lte=at,
    )


def configuration_in_force(at=None):
    """Every approved version in force at ``at``, by kind, each sorted by code.

    A version is identified by its record, code and version number, and by the hash of its
    approved content where it has one, so a frozen copy shows exactly what applied.
    """
    from catalog.models import MethodRevision, SpecificationRevision
    from core.models import RuleSet
    from sampling.models import SamplingPlanRevision
    from stability.models import Protocol

    at = at or timezone.now()

    def controlled(model, parent):
        rows = _in_force(model.objects.filter(effective_until__gt=at), at).select_related(parent)
        return [
            {
                "id": row.pk,
                "code": getattr(row, parent).code,
                "version": row.version,
                "hash": row.approved_hash,
            }
            for row in rows
        ]

    rule_sets = _in_force(
        RuleSet.objects.filter(Q(effective_until__isnull=True) | Q(effective_until__gt=at)), at
    )
    protocols = Protocol.objects.filter(state=Protocol.State.APPROVED)
    found = {
        "rule_sets": [
            {"id": r.pk, "code": r.code, "version": r.version, "segment": r.segment}
            for r in rule_sets
        ],
        "specifications": controlled(SpecificationRevision, "specification"),
        "methods": controlled(MethodRevision, "method"),
        "sampling_plans": controlled(SamplingPlanRevision, "plan"),
        "stability_protocols": [
            {"id": p.pk, "code": p.code, "version": p.version, "hash": p.content_digest}
            for p in protocols
        ],
    }
    return {
        key: sorted(rows, key=lambda e: (e["code"], e["version"])) for key, rows in found.items()
    }


def method_choices(at=None):
    """{code: title} of the methods with an approved version in force: the supported assays
    an acceptance can name."""
    from catalog.models import Method

    codes = {entry["code"] for entry in configuration_in_force(at)["methods"]}
    return dict(Method.objects.filter(code__in=codes).order_by("code").values_list("code", "title"))


def supported_versions(method_codes, configuration):
    """The version in force of each supported method, and the codes that have none."""
    in_force = {entry["code"]: entry for entry in configuration["methods"]}
    found = [in_force[code] for code in method_codes if code in in_force]
    missing = [code for code in method_codes if code not in in_force]
    return found, missing


def outside_assays(method_codes, configuration):
    """Codes of methods in force that are not among the supported assays."""
    return [e["code"] for e in configuration["methods"] if e["code"] not in method_codes]


def _canonical(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"))


def current_acceptance():
    return UseAcceptance.objects.filter(state=USE.ACCEPTED).first()


def acceptance_token(acceptance, configuration, release, current):
    """What the signer reviews before accepting: the configuration that will be frozen, the
    running release, the supported assays and the acceptance that would be superseded."""
    return hashlib.sha256(
        _canonical(
            {
                "configuration": configuration,
                "release": release,
                "methods": list(acceptance.method_codes),
                "supersedes": current.pk if current else None,
            }
        ).encode()
    ).hexdigest()


def configuration_changes(frozen, current):
    """Rows for each code whose version in force differs from the frozen configuration."""
    rows = []
    for key, label in KINDS:
        then = {entry["code"]: entry for entry in frozen.get(key, [])}
        now = {entry["code"]: entry for entry in current.get(key, [])}
        for code in sorted(set(then) | set(now)):
            before, after = then.get(code), now.get(code)
            if before and after and before["id"] == after["id"]:
                continue
            if before and after:
                change = "Another version in force"
            elif before:
                change = "No longer in force"
            else:
                change = "Newly in force"
            rows.append(
                {
                    "kind": label,
                    "code": code,
                    "accepted": f"v{before['version']}" if before else "",
                    "now": f"v{after['version']}" if after else "",
                    "change": change,
                }
            )
    return rows


# --- Acceptance for intended use -----------------------------------------------------------


def _owner(user, field):
    if user is None or not owner_candidates().filter(pk=user.pk).exists():
        raise ValidationError({field: "Choose an active account that holds a working role."})
    return user


def _supported(method_codes):
    if not isinstance(method_codes, (list, tuple)) or not method_codes:
        raise ValidationError({"method_codes": "Select at least one supported assay."})
    codes = []
    for code in method_codes:
        if not isinstance(code, str) or not code.strip():
            raise ValidationError({"method_codes": "Select at least one supported assay."})
        if code.strip() not in codes:
            codes.append(code.strip())
    if len(codes) > MAX_METHODS:
        raise ValidationError(
            {"method_codes": f"An acceptance names at most {MAX_METHODS} supported assays."}
        )
    in_force = method_choices()
    unknown = [code for code in codes if code not in in_force]
    if unknown:
        raise ValidationError(
            {
                "method_codes": f"{', '.join(unknown)} has no approved version in force. "
                "Choose methods that are in force."
            }
        )
    return sorted(codes)


@transaction.atomic
def record_use_acceptance(
    *,
    actor,
    title,
    intended_use,
    method_codes,
    process_owner,
    system_owner,
    validation_ref,
    reason,
    exclusions="",
    other_responsibilities="",
    validation_url="",
    open_issues="",
):
    """Record the intended use for acceptance. It accepts nothing until a different quality
    person signs it."""
    require_role(actor, KEEPER)
    _require_reason(reason)
    lock_account(actor)
    acceptance = UseAcceptance(
        title=(title or "").strip(),
        intended_use=(intended_use or "").strip(),
        exclusions=(exclusions or "").strip(),
        method_codes=_supported(method_codes),
        process_owner=_owner(process_owner, "process_owner"),
        system_owner=_owner(system_owner, "system_owner"),
        other_responsibilities=(other_responsibilities or "").strip(),
        validation_ref=(validation_ref or "").strip(),
        validation_url=validation_url or "",
        open_issues=(open_issues or "").strip(),
        recorded_by=actor,
    )
    acceptance.full_clean()
    acceptance.save()
    record_event(
        actor=actor,
        action="use_acceptance.recorded",
        obj=acceptance,
        after=snapshot(acceptance),
        reason=reason,
    )
    return acceptance


SELF_ACCEPTANCE = "You cannot accept a validation record you recorded."


def owner_refusal(acceptance):
    """Why the owners named can no longer be accepted, or ""."""
    active = set(
        owner_candidates()
        .filter(pk__in=[acceptance.process_owner_id, acceptance.system_owner_id])
        .values_list("pk", flat=True)
    )
    for label, user_id in (
        ("process owner", acceptance.process_owner_id),
        ("system owner", acceptance.system_owner_id),
    ):
        if user_id not in active:
            return (
                f"The {label} named is no longer an active account with a working role. "
                "Withdraw this record and record the intended use again."
            )
    return ""


def use_denial(actor, acceptance, *, accept):
    """Why this person cannot accept or withdraw this record now, or "". Repeated under lock."""
    return (
        use_state_refusal(acceptance)
        or use_person_refusal(actor, acceptance, accept=accept)
        or (owner_refusal(acceptance) if accept else "")
    )


def use_state_refusal(acceptance):
    if acceptance.state != USE.RECORDED:
        return (
            f"This record is {acceptance.get_state_display().lower()}; only a record awaiting "
            "acceptance can be accepted or withdrawn."
        )
    return ""


def use_person_refusal(actor, acceptance, *, accept):
    if accept:
        if not has_role(actor, KEEPER):
            return "Only a quality person accepts the intended use."
        if acceptance.recorded_by_id == actor.pk:
            return SELF_ACCEPTANCE
        return ""
    if not has_role(actor, KEEPER):
        return "Only a quality person withdraws a record of the intended use."
    return ""


def accept_use(*, actor, pin, acceptance, expected_revision, reason, token):
    """Sign the acceptance: freeze the approved configuration in force and the running release,
    and supersede the acceptance accepted before, if any."""
    locked_rows = {}

    def prepare():
        # Every row, in id order: a second acceptance waits here until this one commits.
        locked_rows["all"] = list(UseAcceptance.objects.select_for_update().order_by("pk"))

    def apply(locked):
        if locked.state != USE.RECORDED:
            raise ValidationError("Only a record awaiting acceptance can be accepted.")
        if locked.recorded_by_id == actor.pk:
            raise PermissionDenied(SELF_ACCEPTANCE)
        if refusal := owner_refusal(locked):
            raise ValidationError(refusal)
        moment = locked._signing_timestamp
        # Five reads, each of committed rows: an approval committing during them shows up as
        # a change since acceptance on the next view, never as a silent difference.
        configuration = configuration_in_force(moment)
        supported, missing = supported_versions(locked.method_codes, configuration)
        if missing:
            raise ValidationError(
                f"{', '.join(missing)} no longer has an approved version in force. Withdraw "
                "this record and record the intended use again."
            )
        release = running_release()
        previous = [
            row for row in locked_rows["all"] if row.state == USE.ACCEPTED and row.pk != locked.pk
        ]
        current = previous[0] if previous else None
        if acceptance_token(locked, configuration, release, current) != token:
            raise ValidationError(
                "The approved configuration, the running release or the current acceptance "
                "changed since this page was opened. Review them again before signing."
            )
        frozen = {"schema": "oq.use-configuration/1", "at": moment.isoformat(), **configuration}
        frozen["supported_assays"] = supported
        for row in previous:
            before = snapshot(row)
            row.state = USE.SUPERSEDED
            row.superseded_at = moment
            row.superseded_by = locked
            row.revision += 1
            row.full_clean()
            row.save()
            record_event(
                actor=actor,
                action="use_acceptance.superseded",
                obj=row,
                before=before,
                after=snapshot(row),
                reason=f"Superseded by {locked.label}. {reason}",
            )
        locked.configuration = frozen
        locked.configuration_hash = hashlib.sha256(_canonical(frozen).encode()).hexdigest()
        locked.accepted_release = release
        locked.accepted_at = moment
        locked.state = USE.ACCEPTED

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=acceptance,
        expected_revision=expected_revision,
        meaning="accepted",
        reason=reason,
        permission=KEEPER,
        apply=apply,
        prepare=prepare,
    )


@transaction.atomic
def withdraw_use(*, actor, acceptance, expected_revision, reason):
    """Withdraw a record that will not be accepted; any quality person, its recorder included."""
    require_role(actor, KEEPER)
    _require_reason(reason)
    lock_account(actor)
    locked = UseAcceptance.objects.select_for_update().get(pk=acceptance.pk)
    if refusal := use_state_refusal(locked):
        raise ValidationError(refusal)
    if refusal := use_person_refusal(actor, locked, accept=False):
        raise PermissionDenied(refusal)
    if locked.revision != expected_revision:
        raise ValidationError("Record changed. Reload before withdrawing.")
    before = snapshot(locked)
    locked.state = USE.WITHDRAWN
    locked.withdrawn_at = timezone.now()
    locked.revision += 1
    locked.full_clean()
    locked.save()
    record_event(
        actor=actor,
        action="use_acceptance.withdrawn",
        obj=locked,
        before=before,
        after=snapshot(locked),
        reason=reason,
    )
    return locked


# --- Rehearsals ------------------------------------------------------------------------------


@transaction.atomic
def record_rehearsal(
    *,
    actor,
    kind,
    title,
    performed_on,
    release,
    environment,
    procedure_ref,
    acceptance_criteria,
    outcome,
    observations,
    reason,
    previous_release="",
    issues_and_actions="",
):
    """Record a rehearsal that took place. Its recorder attaches the evidence; a different
    quality person accepts it."""
    require_role(actor, *REHEARSAL_RECORDERS)
    _require_reason(reason)
    if performed_on and performed_on > timezone.localdate():
        raise ValidationError({"performed_on": "A rehearsal is recorded after it took place."})
    lock_account(actor)
    rehearsal = Rehearsal(
        kind=kind,
        title=(title or "").strip(),
        performed_on=performed_on,
        release=(release or "").strip(),
        previous_release=(previous_release or "").strip(),
        environment=(environment or "").strip(),
        procedure_ref=(procedure_ref or "").strip(),
        acceptance_criteria=(acceptance_criteria or "").strip(),
        outcome=outcome,
        observations=(observations or "").strip(),
        issues_and_actions=(issues_and_actions or "").strip(),
        recorded_by=actor,
    )
    if rehearsal.kind == Rehearsal.Kind.UPGRADE and not rehearsal.previous_release:
        raise ValidationError({"previous_release": "An upgrade names the release before it."})
    if rehearsal.outcome == Rehearsal.Outcome.NOT_MET and not rehearsal.issues_and_actions:
        raise ValidationError(
            {"issues_and_actions": "State what was not met and the actions taken or planned."}
        )
    rehearsal.full_clean()
    rehearsal.save()
    record_event(
        actor=actor,
        action="rehearsal.recorded",
        obj=rehearsal,
        after=snapshot(rehearsal),
        reason=reason,
    )
    return rehearsal


def file_denial(actor, rehearsal):
    if rehearsal.state != REHEARSAL.RECORDED:
        return "Evidence is attached only while the rehearsal awaits acceptance."
    if rehearsal.recorded_by_id != actor.pk:
        return "Only the person who recorded the rehearsal attaches its evidence."
    return ""


def attach_rehearsal_file(*, actor, rehearsal, upload, description):
    """Store an uploaded file of evidence unchanged, with its checksum. The rehearsal's revision
    advances, so a signing page opened before shows the record as changed."""

    from analytical.rawdata import clean_filename, max_bytes
    from core.uploads import refuse_over_ceiling, size_text

    require_role(actor, *REHEARSAL_RECORDERS)
    description = (description or "").strip()
    if not description:
        raise ValidationError("Describe what the file is.")
    limit_description = RehearsalFile._meta.get_field("description").max_length
    if len(description) > limit_description:
        raise ValidationError(f"The description is longer than {limit_description} characters.")
    filename = clean_filename(getattr(upload, "name", ""))
    limit = max_bytes()
    if upload.size > limit:
        raise ValidationError(f"The file is larger than the limit of {size_text(limit)}.")
    upload.seek(0)
    content = upload.read(limit + 1)
    if len(content) > limit:
        raise ValidationError(f"The file is larger than the limit of {size_text(limit)}.")
    if not content:
        raise ValidationError("The file is empty.")
    digest = hashlib.sha256(content).hexdigest()
    with transaction.atomic():
        lock_account(actor)
        locked = Rehearsal.objects.select_for_update().get(pk=rehearsal.pk)
        if refusal := file_denial(actor, locked):
            raise ValidationError(refusal)
        existing = RehearsalFile.objects.filter(rehearsal=locked)
        if existing.count() >= MAX_FILES:
            raise ValidationError(f"A rehearsal holds at most {MAX_FILES} files.")
        if existing.filter(sha256=digest).exists():
            raise ValidationError("This file content is already attached to this rehearsal.")
        refuse_over_ceiling(len(content))
        stored = RehearsalFile.objects.create(
            rehearsal=locked,
            filename=filename,
            content_type=(getattr(upload, "content_type", "") or "")[:100],
            size=len(content),
            sha256=digest,
            content=content,
            description=description,
            uploaded_by=actor,
        )
        # The database advances the rehearsal's revision for each file (validation.0002).
        record_event(
            actor=actor,
            action="rehearsal.file_attached",
            obj=locked,
            after={
                "file": stored.pk,
                "filename": filename,
                "size": stored.size,
                "sha256": digest,
                "description": description,
            },
            reason=description,
        )
        return stored


def rehearsal_denial(actor, rehearsal, *, accept):
    """Why this person cannot accept or withdraw this rehearsal now, or "". Repeated under lock."""
    return rehearsal_state_refusal(rehearsal, accept=accept) or rehearsal_person_refusal(
        actor, rehearsal, accept=accept
    )


def rehearsal_state_refusal(rehearsal, *, accept):
    if rehearsal.state != REHEARSAL.RECORDED:
        return (
            f"This rehearsal is {rehearsal.get_state_display().lower()}; only a rehearsal "
            "awaiting acceptance can be accepted or withdrawn."
        )
    if accept and not rehearsal.files.exists():
        return "Attach the evidence of the rehearsal before it is accepted."
    return ""


def rehearsal_person_refusal(actor, rehearsal, *, accept):
    if accept:
        if not has_role(actor, KEEPER):
            return "Only a quality person accepts a rehearsal."
        if rehearsal.recorded_by_id == actor.pk:
            return SELF_ACCEPTANCE
        return ""
    if rehearsal.recorded_by_id != actor.pk and not has_role(actor, KEEPER):
        return "Only the person who recorded the rehearsal or a quality person withdraws it."
    return ""


def accept_rehearsal(*, actor, pin, rehearsal, expected_revision, reason):
    """Sign the rehearsal record as a true account, with the outcome it states."""

    def apply(locked):
        if refusal := rehearsal_state_refusal(locked, accept=True):
            raise ValidationError(refusal)
        if refusal := rehearsal_person_refusal(actor, locked, accept=True):
            raise PermissionDenied(refusal)
        locked.evidence = [
            {"id": f.pk, "filename": f.filename, "size": f.size, "sha256": f.sha256}
            for f in locked.files.order_by("pk")
        ]
        locked.state = REHEARSAL.ACCEPTED
        locked.accepted_at = locked._signing_timestamp

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=rehearsal,
        expected_revision=expected_revision,
        meaning="accepted",
        reason=reason,
        permission=KEEPER,
        apply=apply,
    )


@transaction.atomic
def withdraw_rehearsal(*, actor, rehearsal, expected_revision, reason):
    require_role(actor, *REHEARSAL_RECORDERS)
    _require_reason(reason)
    lock_account(actor)
    locked = Rehearsal.objects.select_for_update().get(pk=rehearsal.pk)
    if refusal := rehearsal_state_refusal(locked, accept=False):
        raise ValidationError(refusal)
    if refusal := rehearsal_person_refusal(actor, locked, accept=False):
        raise PermissionDenied(refusal)
    if locked.revision != expected_revision:
        raise ValidationError("Record changed. Reload before withdrawing.")
    before = snapshot(locked)
    locked.state = REHEARSAL.WITHDRAWN
    locked.withdrawn_at = timezone.now()
    locked.revision += 1
    locked.full_clean()
    locked.save()
    record_event(
        actor=actor,
        action="rehearsal.withdrawn",
        obj=locked,
        before=before,
        after=snapshot(locked),
        reason=reason,
    )
    return locked


def rehearsal_status(rehearsal):
    """Display status: (label, tone)."""
    if rehearsal.state == REHEARSAL.WITHDRAWN:
        return "Withdrawn", "neutral"
    if rehearsal.state == REHEARSAL.RECORDED:
        return "Awaiting acceptance", "progress"
    if rehearsal.outcome == Rehearsal.Outcome.MET:
        return "Accepted: criteria met", "success"
    return "Accepted: criteria not met", "danger"


def use_status(acceptance):
    tones = {
        USE.RECORDED: "progress",
        USE.ACCEPTED: "success",
        USE.SUPERSEDED: "neutral",
        USE.WITHDRAWN: "neutral",
    }
    return acceptance.get_state_display(), tones[acceptance.state]


# --- Periodic reviews --------------------------------------------------------------------------
#
# The person who opens a review is its reviewer: they record its decisions and findings and
# conclude it, and must have taken no part in what it covers (reviews.involvement). The decision
# on the reviewer's own account is made by another quality person or auditor. Findings are
# closed with a signature by any quality person or auditor, before or after the conclusion.
#
# Lock order: the actor's account, the review, then its findings.

REVIEW = PeriodicReview.State
FINDING = ReviewFinding.State
REVIEW_READERS = reviews.READERS
REVIEWERS = reviews.REVIEWERS
REVIEWER_ONLY = "Only the reviewer who opened this review records its decisions and findings."


def can_read_reviews(user):
    return has_role(user, *REVIEW_READERS)


def can_review(user):
    """Whether this person holds a reviewing role (read once per request object)."""
    cached = getattr(user, "_periodic_reviewer", None)
    if cached is None:
        cached = has_role(user, *REVIEWERS)
        user._periodic_reviewer = cached
    return cached


def _lock_review(review):
    return PeriodicReview.objects.select_for_update().get(pk=review.pk)


def _bump(review):
    review.revision += 1
    review.save(update_fields=["revision"])


def open_review_of(kind, exclude=None):
    found = PeriodicReview.objects.filter(kind=kind, state=REVIEW.OPEN)
    if exclude is not None:
        found = found.exclude(pk=exclude.pk)
    return found.order_by("pk").first()


def _check_period(start, end, today):
    if start is None or end is None:
        raise ValidationError("Enter the first and last day of the period.")
    if end < start:
        raise ValidationError({"period_end": "The period ends on or after its first day."})
    if end >= today:
        raise ValidationError(
            {"period_end": "Review a period that has ended: its last day is before today."}
        )
    if (end - start).days + 1 > reviews.LONGEST_PERIOD_DAYS:
        raise ValidationError(
            {"period_start": f"A period is at most {reviews.LONGEST_PERIOD_DAYS} days long."}
        )


@transaction.atomic
def open_review(*, actor, kind, period_start, period_end, procedure_ref, sample_size=0):
    """Open a periodic review of a period that has ended. An audit trail review draws its random
    sample now, from events that are not the reviewer's own, and keeps it."""
    require_role(actor, *REVIEWERS)
    if kind not in PeriodicReview.Kind.values:
        raise ValidationError({"kind": "Choose what the review covers."})
    _check_period(period_start, period_end, timezone.localdate())
    if not (procedure_ref or "").strip():
        raise ValidationError({"procedure_ref": "Name the procedure the review follows."})
    sample_size = sample_size or 0
    if kind != PeriodicReview.Kind.AUDIT_TRAIL:
        sample_size = 0
    elif not 0 <= sample_size <= reviews.SAMPLE_LIMIT:
        raise ValidationError(
            {"sample_size": f"Draw from 0 to {reviews.SAMPLE_LIMIT} events at random."}
        )
    lock_account(actor)
    if other := open_review_of(kind):
        raise ValidationError(_still_open(other))
    review = PeriodicReview(
        kind=kind,
        period_start=period_start,
        period_end=period_end,
        procedure_ref=procedure_ref.strip(),
        sample_size=sample_size,
        reviewer=actor,
    )
    if refusal := reviews.involvement_refusal(review, actor):
        raise PermissionDenied(refusal)
    review.sample = reviews.draw_sample(review, actor, sample_size)
    review.full_clean(validate_constraints=False)
    try:
        with transaction.atomic():
            review.save()
    except IntegrityError:
        # Another review of this kind was opened meanwhile (periodic_review_one_open).
        raise ValidationError(_still_open(open_review_of(kind))) from None
    record_event(
        actor=actor,
        action="periodic_review.opened",
        obj=review,
        after=snapshot(review),
        reason=f"{review.get_kind_display()} review of {period_start} to {period_end}",
    )
    return review


def _still_open(other):
    if other is None:
        return "Another review of this kind is open. Reload and try again."
    return (
        f"{other.label}, a {other.get_kind_display().lower()} review, is still open. "
        "Conclude or cancel it before opening another."
    )


def review_state_refusal(review):
    if review.state != REVIEW.OPEN:
        return f"{review.label} is {review.get_state_display().lower()}; nothing more is recorded."
    return ""


def entry_denial(actor, review):
    """Why this person cannot record a finding on this review now, or ""."""
    if refusal := review_state_refusal(review):
        return refusal
    if not can_review(actor):
        return "Only a quality person or an auditor works on a periodic review."
    if review.reviewer_id != actor.pk:
        return REVIEWER_ONLY
    return reviews.involvement_refusal(review, actor)


def decision_denial(actor, review, account):
    """Why this person cannot record a decision on this account now, or ""."""
    if review.kind != PeriodicReview.Kind.ACCESS:
        return "Decisions on accounts belong to an access review."
    if refusal := review_state_refusal(review):
        return refusal
    if not can_review(actor):
        return "Only a quality person or an auditor works on a periodic review."
    if account.pk == actor.pk:
        return "You cannot decide on your own access: another quality person or auditor does."
    if account.pk != review.reviewer_id and review.reviewer_id != actor.pk:
        return REVIEWER_ONLY
    # The reviewer, or for the reviewer's own account another person who may review: either
    # took no part in the changes to other people's accounts since the period began.
    return reviews.involvement_refusal(review, actor)


def _new_finding(review, actor, *, description, action, quality_reference, due_on, account=None):
    if not (description or "").strip() or not (action or "").strip():
        raise ValidationError("State what was found and the action to take.")
    if due_on is not None and due_on < timezone.localdate():
        raise ValidationError({"due_on": "The action falls due today or later."})
    number = (review.findings.order_by("-number").values_list("number", flat=True).first() or 0) + 1
    finding = ReviewFinding(
        review=review,
        number=number,
        account=account,
        description=description.strip(),
        action=action.strip(),
        quality_reference=(quality_reference or "").strip(),
        due_on=due_on,
        recorded_by=actor,
    )
    finding.full_clean()
    finding.save()
    return finding


@transaction.atomic
def record_decision(
    *,
    actor,
    review,
    account,
    decision,
    note,
    expected_revision,
    action="",
    quality_reference="",
    due_on=None,
):
    """Record the decision on one account of an access review, with the account's roles now. A
    change needed opens a finding with the action to take."""
    from accounts.administration import role_names

    require_role(actor, *REVIEWERS)
    lock_account(actor)
    # The rows written below reference the account: hold its key share now, before the review,
    # so that a signer holding their own account and waiting for this review never deadlocks.
    with connection.cursor() as cursor:
        cursor.execute(
            f"SELECT 1 FROM {get_user_model()._meta.db_table} WHERE id = %s FOR KEY SHARE",
            [account.pk],
        )
    locked = _lock_review(review)
    if locked.revision != expected_revision:
        raise ValidationError("The review changed. Reload it before recording the decision.")
    if refusal := decision_denial(actor, locked, account):
        raise PermissionDenied(refusal)
    if decision not in AccessDecision.Decision.values:
        raise ValidationError({"decision": "Choose a decision."})
    from workspaces.access import review_users

    account = review_users().filter(pk=account.pk).first()
    if account is None:
        raise PermissionDenied("This account is outside the laboratory's access review.")
    finding = None
    if decision == AccessDecision.Decision.CHANGE:
        if not (note or "").strip():
            raise ValidationError({"note": "Say what needs to change."})
        finding = _new_finding(
            locked,
            actor,
            description=f"{account.get_username()}: {note.strip()}",
            action=action,
            quality_reference=quality_reference,
            due_on=due_on,
            account=account,
        )
    made = AccessDecision(
        review=locked,
        account=account,
        decision=decision,
        note=(note or "").strip(),
        roles=sorted(role_names(account)),
        active=account.is_active,
        finding=finding,
        recorded_by=actor,
    )
    made.full_clean()
    made.save()
    _bump(locked)
    record_event(
        actor=actor,
        action="periodic_review.decision_recorded",
        obj=locked,
        after={
            "account": account.pk,
            "username": account.get_username(),
            "decision": made.decision,
            "roles": made.roles,
            "active": made.active,
            "finding": finding.number if finding else None,
        },
        reason=made.note or made.get_decision_display(),
    )
    return made


@transaction.atomic
def record_finding(
    *, actor, review, description, action, quality_reference, due_on, expected_revision
):
    require_role(actor, *REVIEWERS)
    lock_account(actor)
    locked = _lock_review(review)
    if locked.revision != expected_revision:
        raise ValidationError("The review changed. Reload it before recording the finding.")
    if refusal := entry_denial(actor, locked):
        raise PermissionDenied(refusal)
    finding = _new_finding(
        locked,
        actor,
        description=description,
        action=action,
        quality_reference=quality_reference,
        due_on=due_on,
    )
    _bump(locked)
    record_event(
        actor=actor,
        action="periodic_review.finding_recorded",
        obj=finding,
        after=snapshot(finding),
        reason=finding.description,
    )
    return finding


def withdraw_finding_denial(actor, finding):
    """Why this person cannot withdraw this finding now, or "": the person who recorded it
    withdraws it while the review is open, never one about their own account."""
    if finding.state != FINDING.OPEN:
        return f"Finding {finding.label} is {finding.get_state_display().lower()}."
    if refusal := review_state_refusal(finding.review):
        return refusal
    if not can_review(actor):
        return "Only a quality person or an auditor works on a periodic review."
    if finding.account_id == actor.pk:
        return "A finding about your own account is not yours to withdraw."
    if finding.recorded_by_id != actor.pk:
        return "Only the person who recorded a finding withdraws it."
    return ""


@transaction.atomic
def withdraw_finding(*, actor, finding, expected_revision, reason):
    """Withdraw a finding recorded in error, while its review is open."""
    require_role(actor, *REVIEWERS)
    _require_reason(reason)
    lock_account(actor)
    review = _lock_review(finding.review)
    locked = ReviewFinding.objects.select_for_update().select_related("review").get(pk=finding.pk)
    locked.review = review
    if refusal := withdraw_finding_denial(actor, locked):
        raise PermissionDenied(refusal)
    if locked.revision != expected_revision:
        raise ValidationError("The finding changed. Reload before withdrawing it.")
    before = snapshot(locked)
    locked.state = FINDING.WITHDRAWN
    locked.withdrawn_at = timezone.now()
    locked.revision += 1
    locked.full_clean()
    locked.save()
    _bump(review)
    record_event(
        actor=actor,
        action="periodic_review.finding_withdrawn",
        obj=locked,
        before=before,
        after=snapshot(locked),
        reason=reason,
    )
    return locked


def close_denial(actor, finding):
    if finding.state != FINDING.OPEN:
        return f"Finding {finding.label} is {finding.get_state_display().lower()}."
    if finding.review.state == REVIEW.CANCELLED:
        return f"{finding.review.label} was cancelled."
    if not can_review(actor):
        return "Only a quality person or an auditor closes a finding."
    if finding.account_id == actor.pk:
        return "A finding about your own account is closed by someone else."
    return ""


@sensitive_variables("pin")
def close_finding(*, actor, pin, finding, expected_revision, reason, closure):
    """Sign that the action of a finding is done, with what was done."""

    def prepare():
        _lock_review(finding.review)

    def apply(locked):
        locked.review = PeriodicReview.objects.get(pk=locked.review_id)
        if refusal := close_denial(actor, locked):
            raise PermissionDenied(refusal)
        if not (closure or "").strip():
            raise ValidationError({"closure": "Say what was done."})
        locked.state = FINDING.CLOSED
        locked.closure = closure.strip()
        locked.closed_at = locked._signing_timestamp

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=finding,
        expected_revision=expected_revision,
        meaning="closed",
        reason=reason,
        permission=REVIEWERS,
        apply=apply,
        prepare=prepare,
    )


def conclusion_denial(actor, review):
    """Why this person cannot conclude this review now, or "" (repeated under the lock)."""
    if refusal := review_state_refusal(review):
        return refusal
    if not can_review(actor):
        return "Only a quality person or an auditor concludes a periodic review."
    if review.reviewer_id != actor.pk:
        return "Only the reviewer who opened this review concludes it."
    return reviews.involvement_refusal(review, actor)


def outcome_refusal(review, outcome, findings):
    if outcome not in PeriodicReview.Outcome.values:
        return "Choose the outcome."
    if outcome == PeriodicReview.Outcome.REVALIDATION and review.kind != "system":
        return "Only a system review concludes that changes or re-validation are needed."
    if outcome == PeriodicReview.Outcome.NO_FINDINGS and findings:
        return (
            f"The review has {findings} finding{'s' if findings != 1 else ''}: conclude it with "
            "findings, or withdraw a finding recorded in error."
        )
    if outcome != PeriodicReview.Outcome.NO_FINDINGS and not findings:
        return "Record the findings before concluding that there are findings."
    return ""


def conclusion_refusals(review, evidence):
    """What stands in the way of concluding, from the evidence as it stands."""
    found = []
    if review.kind == PeriodicReview.Kind.ACCESS:
        missing = reviews.undecided(evidence["access"])
        if missing:
            names = ", ".join(account["username"] for account in missing[:10])
            more = f" and {len(missing) - 10} more" if len(missing) > 10 else ""
            found.append(
                f"{len(missing)} active account{'s' if len(missing) != 1 else ''} without a "
                f"current decision: {names}{more}."
            )
    return found


@sensitive_variables("pin")
def conclude_review(
    *,
    actor,
    pin,
    review,
    expected_revision,
    reason,
    outcome,
    summary,
    next_due,
    token,
    quality_records="",
):
    """Sign the review's conclusion: freeze the evidence gathered now, with its checksum, the
    outcome, the summary and when the next review of this kind is due."""

    def apply(locked):
        if refusal := conclusion_denial(actor, locked):
            if locked.state != REVIEW.OPEN:
                raise ValidationError(refusal)
            raise PermissionDenied(refusal)
        findings = reviews.active_findings(locked).count()
        if refusal := outcome_refusal(locked, outcome, findings):
            raise ValidationError({"outcome": refusal})
        if not (summary or "").strip():
            raise ValidationError({"summary": "Summarize what the review found."})
        if locked.kind == PeriodicReview.Kind.SYSTEM and not (quality_records or "").strip():
            raise ValidationError(
                {
                    "quality_records": "List the incidents, deviations, changes and corrective "
                    "actions considered, or state that there were none."
                }
            )
        today = timezone.localdate()
        if next_due is None or next_due <= today:
            raise ValidationError({"next_due": "The next review falls due after today."})
        evidence = reviews.gather(locked)
        if refusals := conclusion_refusals(locked, evidence):
            raise ValidationError(" ".join(refusals))
        if reviews.token(evidence) != token:
            raise ValidationError(
                "The evidence changed since this page was opened. Reload it and review what "
                "changed before signing."
            )
        locked.evidence = evidence
        locked.evidence_sha256 = reviews.checksum(evidence)
        locked.state = REVIEW.CONCLUDED
        locked.outcome = outcome
        locked.summary = summary.strip()
        locked.quality_records = (quality_records or "").strip()
        locked.next_due = next_due
        locked.concluded_at = locked._signing_timestamp

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=review,
        expected_revision=expected_revision,
        meaning="concluded",
        reason=reason,
        permission=REVIEWERS,
        apply=apply,
    )


def cancel_denial(actor, review):
    if refusal := review_state_refusal(review):
        return refusal
    if not can_review(actor):
        return "Only a quality person or an auditor cancels a periodic review."
    if review.reviewer_id != actor.pk:
        if not has_role(actor, KEEPER):
            return "Only the reviewer or a quality person cancels a periodic review."
        if refusal := reviews.involvement_refusal(review, actor):
            return refusal
    if review.findings.filter(state=FINDING.OPEN).exists():
        return "Close or withdraw the review's open findings before cancelling it."
    return ""


@transaction.atomic
def cancel_review(*, actor, review, expected_revision, reason):
    """Cancel an open review that will not be concluded; it stays in the record."""
    require_role(actor, *REVIEWERS)
    _require_reason(reason)
    lock_account(actor)
    locked = _lock_review(review)
    if refusal := cancel_denial(actor, locked):
        if locked.state != REVIEW.OPEN:
            raise ValidationError(refusal)
        raise PermissionDenied(refusal)
    if locked.revision != expected_revision:
        raise ValidationError("The review changed. Reload before cancelling it.")
    before = snapshot(locked)
    locked.state = REVIEW.CANCELLED
    locked.cancelled_at = timezone.now()
    locked.revision += 1
    locked.full_clean()
    locked.save()
    record_event(
        actor=actor,
        action="periodic_review.cancelled",
        obj=locked,
        before=before,
        after=snapshot(locked),
        reason=reason,
    )
    return locked


def review_status(review, open_findings=None, *, count_text=str):
    """Display status: (label, tone)."""
    if review.state == REVIEW.OPEN:
        return "Open", "progress"
    if review.state == REVIEW.CANCELLED:
        return "Cancelled", "neutral"
    if open_findings is None:
        open_findings = review.findings.filter(state=FINDING.OPEN).count()
    if review.outcome == PeriodicReview.Outcome.REVALIDATION:
        return "Concluded: re-validation needed", "danger"
    if open_findings:
        count = count_text(open_findings)
        label = f"Concluded: {count} action{'s' if open_findings != 1 else ''} open"
        return label, "warning"
    return "Concluded", "success"


def finding_status(finding, *, today=None):
    if finding.state == FINDING.CLOSED:
        return "Closed", "success"
    if finding.state == FINDING.WITHDRAWN:
        return "Withdrawn", "neutral"
    if finding.due_on and finding.due_on < (today or timezone.localdate()):
        return "Open: overdue", "danger"
    return "Open", "warning"
