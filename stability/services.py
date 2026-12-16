"""Stability, reserve, retention and hold transitions.

Same contract as the other domain modules: authorize on the server, lock and recheck current
state, and commit state, attributed audit event and any signature in one transaction.
Independence: whoever authored, pulled or placed something cannot be the signer for it.

A pull is tested in the system (`testing`, with the tests assigned and worked in the testing
module) or linked to a sample of its lot or to external evidence, never both. Accepting a
pull tested in the system records how its reviewed results compare with the acceptance
criteria frozen on its tests and freezes those results with the signature.
"""

import hashlib
import json
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from decimal import Decimal

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection, models, transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from analytical.models import AnalyticalTest
from catalog.units import plain
from core import stage_tests
from core.audit import record_event, snapshot
from core.models import AuditEvent
from core.services import require_role, sign_transition
from laboratory.eligibility import equipment_eligibility
from laboratory.models import Qualification, ResourceUse
from laboratory.services import lock_account
from quality.models import Lot, LotState, Sample

from . import enrolment, excursions, gates, reserves, testing
from .evidence import (
    frozen_results,
    has_tests,
    pull_results,
    pull_testing_in_progress,
    sample_evidence,
    test_author_ids,
    testing_in_progress,
)
from .models import (
    Hold,
    Protocol,
    ProtocolCondition,
    ProtocolTimepoint,
    Pull,
    ReserveCustody,
    ReserveExamination,
    ReserveSample,
    RetentionObligation,
    StorageExcursion,
    StorageLocation,
    Study,
)

AUTHORS = ("analyst", "quality")
ANY_SCIENTIFIC = ("analyst", "reviewer", "quality")
PROTOCOL_LOCK = 681242


def _lock(model, obj):
    return model.objects.select_for_update().get(pk=obj.pk)


def _bump(obj, **changes):
    for name, value in changes.items():
        setattr(obj, name, value)
    obj.revision += 1
    obj.full_clean()
    obj.save()
    return obj


def _touch_lot(lot_id):
    """Make an in-flight lot signature stale. Released lots are immutable and need no bump."""
    lot = Lot.objects.select_for_update().get(pk=lot_id)
    if lot.state == "quarantine":
        lot.revision += 1
        lot.save(update_fields=["revision"])
    return lot


def _need_reason(reason):
    if not reason or not reason.strip():
        raise ValidationError("A reason is required.")


def _refuse_cancelled(lot):
    """A lot cancelled as received in error has no material: nothing is kept, studied or held."""
    if lot.state == LotState.CANCELLED:
        raise ValidationError(
            f"Lot {lot.number} was cancelled as received in error; it has no material."
        )


# --- Protocols -------------------------------------------------------------------------------


def protocol_digest(protocol):
    payload = {
        "conditions": [
            {
                "label": c.label,
                "setpoint": c.setpoint,
                "temperature_c": None if c.temperature_c is None else str(c.temperature_c),
                "humidity_pct": None if c.humidity_pct is None else str(c.humidity_pct),
                "timepoints": [
                    {
                        "label": t.label,
                        "interval_days": t.interval_days,
                        "window_days": t.window_days,
                        "test_codes": t.test_codes,
                    }
                    for t in c.timepoints.order_by("interval_days")
                ],
            }
            for c in protocol.conditions.order_by("pk")
        ]
    }
    if protocol.material_id:
        payload["material"] = protocol.material_id
        payload["annual_batches"] = protocol.annual_batches
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()


@transaction.atomic
def create_protocol(*, actor, code, reason, **values):
    require_role(actor, *AUTHORS)
    _need_reason(reason)
    lock_account(actor)
    require_role(actor, *AUTHORS)  # Authority may have changed while waiting for the account.
    with connection.cursor() as cursor:
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", [PROTOCOL_LOCK])
    latest = Protocol.objects.filter(code=code).order_by("-version").first()
    if latest and latest.state == Protocol.State.DRAFT:
        raise ValidationError(f"{latest.identifier} is still a draft; approve or leave it.")
    # ``values`` may name the specification that states the acceptance criteria; like the
    # rest of the header it is fixed from here on (a new version names another).
    protocol = Protocol(
        code=code, version=latest.version + 1 if latest else 1, author=actor, **values
    )
    protocol.full_clean()
    protocol.save()
    record_event(
        actor=actor,
        action="protocol.created",
        obj=protocol,
        after=snapshot(protocol),
        reason=reason,
    )
    return protocol


def _draft_for_author(actor, protocol):
    protocol = _lock(Protocol, protocol)
    if protocol.state != Protocol.State.DRAFT:
        raise ValidationError(
            f"{protocol.identifier} is {protocol.get_state_display().lower()} and frozen; "
            "create a new version."
        )
    if protocol.author_id != actor.pk:
        raise PermissionDenied("Only the protocol author edits a draft.")
    return protocol


def _refresh_digest(actor, protocol, action, obj, reason):
    before = snapshot(protocol)
    protocol.content_digest = protocol_digest(protocol)
    _bump(protocol)
    record_event(
        actor=actor,
        action=action,
        obj=obj,
        before={"protocol_revision": before["revision"]},
        after={**snapshot(obj), "protocol_revision": protocol.revision},
        reason=reason,
    )


@transaction.atomic
def add_condition(*, actor, protocol, reason, **values):
    require_role(actor, *AUTHORS)
    _need_reason(reason)
    lock_account(actor)
    protocol = _draft_for_author(actor, protocol)
    condition = ProtocolCondition(protocol=protocol, **values)
    condition.full_clean()
    condition.save()
    _refresh_digest(actor, protocol, "protocol.condition_added", condition, reason)
    return condition


@transaction.atomic
def add_timepoint(*, actor, protocol, condition, reason, **values):
    require_role(actor, *AUTHORS)
    _need_reason(reason)
    lock_account(actor)
    protocol = _draft_for_author(actor, protocol)
    if condition.protocol_id != protocol.pk:
        raise ValidationError("The condition belongs to a different protocol.")
    timepoint = ProtocolTimepoint(protocol=protocol, condition=condition, **values)
    timepoint.full_clean()
    timepoint.save()
    _refresh_digest(actor, protocol, "protocol.timepoint_added", timepoint, reason)
    return timepoint


@sensitive_variables("pin")
def approve_protocol(*, actor, pin, protocol, expected_revision, reason):
    def apply(locked):
        if locked.state != Protocol.State.DRAFT:
            raise ValidationError("Only a draft protocol can be approved.")
        if locked.author_id == actor.pk:
            raise PermissionDenied("The protocol author cannot approve it.")
        conditions = list(locked.conditions.all())
        if not conditions:
            raise ValidationError("The protocol has no storage conditions.")
        if any(not c.timepoints.exists() for c in conditions):
            raise ValidationError("Every storage condition needs at least one timepoint.")
        if protocol_digest(locked) != locked.content_digest:
            raise ValidationError("Protocol content changed. Reload and review before signing.")
        # A protocol that names a specification is approved only while the version in force
        # states every test of every time point, with a method in force.
        if problems := testing.protocol_problems(locked):
            raise ValidationError(problems)
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", [PROTOCOL_LOCK])
        for older in Protocol.objects.select_for_update().filter(
            code=locked.code, state=Protocol.State.APPROVED
        ):
            before = snapshot(older)
            _bump(older, state=Protocol.State.SUPERSEDED)
            record_event(
                actor=actor,
                action="protocol.superseded",
                obj=older,
                before=before,
                after=snapshot(older),
                reason=f"Superseded by {locked.identifier}.",
            )
        locked.state = Protocol.State.APPROVED
        locked.approved_at = locked._signing_timestamp

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=protocol,
        expected_revision=expected_revision,
        meaning="approved",
        reason=reason,
        permission="quality",
        apply=apply,
    )


@transaction.atomic
def withdraw_protocol(*, actor, protocol, expected_revision, reason):
    """Withdraw a draft that will not be approved, for example one whose specification cannot
    state a test of a time point. The draft keeps its content; the next version of the code
    can then be drafted. Its author or a quality person withdraws it, with a reason."""
    require_role(actor, *AUTHORS)
    _need_reason(reason)
    lock_account(actor)
    # The row lock serializes this with approval and with edits of the draft. Approval takes
    # the row before the protocol lock, so this takes no protocol lock: a new version drafted
    # meanwhile reads the draft as it was committed and is refused until this commits.
    locked = _lock(Protocol, protocol)
    if locked.state != Protocol.State.DRAFT:
        raise ValidationError("Only a draft protocol can be withdrawn.")
    if locked.author_id != actor.pk and not actor.groups.filter(name="quality").exists():
        raise PermissionDenied("Only the draft's author or a quality person withdraws it.")
    if locked.revision != expected_revision:
        raise ValidationError("Record changed. Reload before withdrawing.")
    before = snapshot(locked)
    _bump(locked, state=Protocol.State.WITHDRAWN)
    record_event(
        actor=actor,
        action="protocol.withdrawn",
        obj=locked,
        before=before,
        after=snapshot(locked),
        reason=reason,
    )
    return locked


# --- Studies and pulls -----------------------------------------------------------------------


@transaction.atomic
def start_study(
    *,
    actor,
    identifier,
    protocol,
    lot,
    container_closure,
    start_date,
    reason,
    packaging="",
    additional_reason="",
):
    require_role(actor, *AUTHORS)
    _need_reason(reason)
    if start_date > timezone.localdate():
        raise ValidationError(
            "Time zero cannot be in the future: this workflow records studies that have "
            "actually started."
        )
    lock_account(actor)
    require_role(actor, *AUTHORS)  # Authority may have changed while waiting for the account.
    protocol = _lock(Protocol, protocol)
    if protocol.state != Protocol.State.APPROVED:
        raise ValidationError("Studies start only on the current approved protocol revision.")
    lot = Lot.objects.select_for_update().get(pk=lot.pk)
    _refuse_cancelled(lot)
    if lot.state == LotState.REJECTED:
        raise ValidationError(
            f"Lot {lot.number} was rejected. A study starts on a lot in quarantine or released."
        )
    if problem := testing.material_problem(protocol, lot):
        raise ValidationError(problem)
    enrolment.check_study(protocol, lot, packaging, additional_reason)
    rules = lot.rules
    study = Study(
        identifier=identifier,
        protocol=protocol,
        lot=lot,
        container_closure=container_closure,
        packaging=packaging,
        additional_reason=additional_reason,
        start_date=start_date,
        rule_basis=f"{rules.code} v{rules.version} r{rules.revision}",
        created_by=actor,
    )
    study.full_clean()
    study.save()  # the transaction rolls back if the schedule is refused below
    pulls = []
    for tp in protocol.timepoints.select_related("condition").order_by(
        "interval_days", "condition_id"
    ):
        try:
            pull = Pull(
                study=study, timepoint=tp, due_date=start_date + timedelta(days=tp.interval_days)
            )
            pull.window  # noqa: B018  (both window ends must be representable dates)
        except OverflowError:
            raise ValidationError(
                f"{tp.condition.label} {tp.label}: the pull date or its window falls outside "
                "the supported calendar range from this time zero."
            ) from None
        pulls.append(pull)
    Pull.objects.bulk_create(pulls)
    record_event(
        actor=actor,
        action="study.started",
        obj=study,
        after={**snapshot(study), "pulls": len(pulls), "protocol": protocol.identifier},
        reason=reason,
    )
    return study


def _resolve_sample(study, reference):
    reference = (reference or "").strip()
    if not reference:
        return None
    sample = Sample.objects.filter(reference=reference).first()
    if sample is None:
        raise ValidationError("No sample has this reference.")
    if sample.lot_id != study.lot_id:
        raise ValidationError("The sample belongs to a different lot than the study.")
    return sample


def _pull_start(pull):
    return timezone.make_aware(datetime.combine(pull.pulled_on, time.min))


def _check_pull_sample(pull, sample):
    """A sample is evidence for exactly one pull and must have been collected for it."""
    collected_on = timezone.localdate(sample.collected_at)
    if collected_on != pull.pulled_on:
        raise ValidationError(
            f"The sample was collected on {collected_on.isoformat()}, not on the pull date "
            f"{pull.pulled_on.isoformat()}; it cannot be this pull's evidence."
        )
    if sample.collected_at > timezone.now():
        raise ValidationError("The sample cannot be collected in the future.")
    other = Pull.objects.filter(sample=sample).exclude(pk=pull.pk).select_related("timepoint")
    reused = other.first()
    if reused is not None:
        raise ValidationError(
            f"The sample is already evidence for {reused.label}; each pull needs its own sample."
        )


@transaction.atomic
def record_pull(
    *,
    actor,
    pull,
    pulled_on,
    quantity,
    quantity_unit,
    storage_location,
    reason,
    chamber=None,
    deviation_reason="",
):
    require_role(actor, "analyst")
    _need_reason(reason)
    lock_account(actor)
    pull = _lock(Pull, pull)
    study = _lock(Study, pull.study)
    if study.state != Study.State.ACTIVE:
        raise ValidationError("The study is no longer active.")
    if pull.state != Pull.State.SCHEDULED:
        raise ValidationError("This pull is not awaiting collection.")
    if pulled_on > timezone.localdate():
        raise ValidationError("A pull cannot be dated in the future.")
    opens, closes = pull.window
    if not opens <= pulled_on <= closes and not deviation_reason.strip():
        raise ValidationError(
            f"The pull is outside its window ({opens.isoformat()} to {closes.isoformat()}); "
            "record the deviation reason."
        )
    if chamber is not None:
        chamber = _lock(type(chamber), chamber)
        # Approval and revocation lock the qualification row they sign; locking the chamber's
        # rows serializes this check with them, and eligibility reads them after the lock.
        list(Qualification.objects.select_for_update().filter(equipment=chamber).order_by("pk"))
        finding = equipment_eligibility(chamber)
        if not finding.ok:
            raise ValidationError(f"{chamber.asset_id}: " + " ".join(finding.reasons))
        ResourceUse.objects.create(
            equipment=chamber,
            context_type="stability.pull",
            context_id=str(pull.pk),
            activity="stability-storage",
            used_by=actor,
            eligibility=finding.evidence,
        )
    before = snapshot(pull)
    _bump(
        pull,
        state=Pull.State.PULLED,
        pulled_on=pulled_on,
        pulled_by=actor,
        quantity=quantity,
        quantity_unit=quantity_unit,
        storage_location=storage_location,
        chamber=chamber,
        deviation_reason=deviation_reason.strip(),
    )
    record_event(
        actor=actor,
        action="pull.recorded",
        obj=pull,
        before=before,
        after=snapshot(pull),
        reason=reason,
    )
    return pull


TESTED_HERE = (
    "This pull is tested in the system: its own tests are its evidence. A pull is tested in "
    "the system or linked to other evidence, never both."
)


@transaction.atomic
def attach_pull_evidence(
    *,
    actor,
    pull,
    reason,
    sample_reference="",
    external_sample_ref="",
    evidence_ref="",
    evidence_url="",
):
    """Link the testing spine (a sample) or an external stability system's evidence. Allowed
    until acceptance; before/after values are retained in the audit trail."""
    require_role(actor, "analyst")
    _need_reason(reason)
    lock_account(actor)
    pull = _lock(Pull, pull)
    study = _lock(Study, pull.study)
    if study.state != Study.State.ACTIVE or pull.state != Pull.State.PULLED:
        raise ValidationError("Evidence can be linked only to a pulled, unaccepted pull.")
    if has_tests(pull):
        raise ValidationError(TESTED_HERE)
    sample = _resolve_sample(study, sample_reference)
    if sample is not None:
        _check_pull_sample(pull, sample)
    if not (sample or (external_sample_ref.strip() and evidence_ref.strip())):
        raise ValidationError("Link a sample, or give the external sample and evidence references.")
    before = snapshot(pull)
    _bump(
        pull,
        sample=sample,
        external_sample_ref=external_sample_ref.strip(),
        evidence_ref=evidence_ref.strip(),
        evidence_url=evidence_url,
        evidence_recorded_by=actor,
    )
    record_event(
        actor=actor,
        action="pull.evidence_linked",
        obj=pull,
        before=before,
        after=snapshot(pull),
        reason=reason,
    )
    return pull


def missed_refusal(pull, study=None):
    """Why the pull cannot be recorded as missed now, or None. A scheduled pull is missed
    once its window has closed. A pulled pull is missed when its material cannot be tested
    (lost or insufficient): nothing of its testing may be in progress, it may not be ready for
    acceptance (missing it would skip the reviewer's signed outcome), and no result of it may
    have failed (a failure is recorded through acceptance). Its conforming reviewed results
    stay in the record and its untouched tests take no more work."""
    study = study or pull.study
    if study.state != Study.State.ACTIVE:
        return "Only a pull of an active study can be marked missed."
    if pull.state == Pull.State.SCHEDULED:
        if timezone.localdate() <= pull.window[1]:
            return "The pull window has not closed yet."
        return None
    if pull.state == Pull.State.PULLED:
        if reasons := pull_testing_in_progress(pull):
            return "Testing of this pull is in progress; finish it first: " + " ".join(reasons)
        _, rows, outcome = pull_results(pull)
        if outcome:
            return (
                "Every test of this pull has a decided result: a reviewer accepts the pull "
                "with its outcome instead."
            )
        failing = [
            test.label
            for row in rows
            for test in row["lineage"]
            if test.state == AnalyticalTest.State.REVIEWED and test.conforms is False
        ]
        if failing or any(row["outcome"] == "fails" for row in rows):
            return (
                f"A result of this pull did not meet the acceptance criteria "
                f"({', '.join(failing)}); it is not recorded as missed. Complete its tests "
                "and have a reviewer accept the pull, or terminate the study."
            )
        return None
    return "Only a scheduled or pulled pull can be marked missed."


@transaction.atomic
def mark_pull_missed(*, actor, pull, reason):
    """A missed pull stays visible forever; it is never deleted or silently rescheduled.

    Locks the pull, then its study; testing locks a test before its pull, so work recorded
    on a test at the same moment either commits first and refuses this, or is refused."""
    require_role(actor, *AUTHORS)
    _need_reason(reason)
    lock_account(actor)
    pull = _lock(Pull, pull)
    study = _lock(Study, pull.study)
    if refusal := missed_refusal(pull, study):
        raise ValidationError(refusal)
    before = snapshot(pull)
    _bump(pull, state=Pull.State.MISSED, missed_reason=reason.strip())
    record_event(
        actor=actor,
        action="pull.missed",
        obj=pull,
        before=before,
        after=snapshot(pull),
        reason=reason,
    )
    return pull


def pull_author_ids(pull):
    """Users who may not accept the pull: its puller, everyone who ever linked its evidence,
    for a linked sample the sample's creator and every data or investigation author of its
    tests, and for a pull tested in the system every data or investigation author of the
    pull's own tests; for both, whoever recorded an isolate of those tests or an identification
    of one."""
    from analytical.gates import data_author_ids, investigation_author_ids
    from analytical.isolates import authors_of as isolate_authors
    from analytical.models import AnalyticalTest, Investigation

    ids = {pull.pulled_by_id, pull.evidence_recorded_by_id}
    # Re-linking overwrites `evidence_recorded_by`; the append-only audit trail keeps every
    # earlier recorder (and the puller) attributed.
    ids.update(
        AuditEvent.objects.filter(
            object_type=Pull._meta.label_lower,
            object_id=str(pull.pk),
            action__in=("pull.recorded", "pull.evidence_linked"),
        ).values_list("actor_id", flat=True)
    )
    if pull.sample_id:
        ids.add(Sample.objects.values_list("created_by_id", flat=True).get(pk=pull.sample_id))
        for test in AnalyticalTest.objects.filter(sample_id=pull.sample_id):
            ids |= data_author_ids(test)
        ids |= investigation_author_ids(Investigation.objects.filter(test__sample=pull.sample_id))
        ids |= isolate_authors(test__sample_id=pull.sample_id)
    ids |= test_author_ids(pull)
    ids.discard(None)
    return ids


def accept_pull(*, actor, pin, pull, expected_revision, reason):
    def apply(locked):
        study = Study.objects.select_for_update().get(pk=locked.study_id)
        if study.state != Study.State.ACTIVE or locked.state != Pull.State.PULLED:
            raise ValidationError("This pull is not awaiting acceptance.")
        if actor.pk in pull_author_ids(locked):
            raise PermissionDenied(
                "You cannot accept a pull you pulled, documented, produced test data for or "
                "recorded an isolate or an identification of an isolate for."
            )
        if blockers := excursions.pull_blockers(locked):
            raise ValidationError(" ".join(blockers))
        if has_tests(locked):
            # Tested in the system. Every evidence change of the pull's tests advanced this
            # pull's revision under its lock, so what is read here is what the signer saw.
            results = pull_results(locked)
            blockers, _, outcome = results
            if blockers or not outcome:
                raise ValidationError("Testing is not complete: " + " ".join(blockers))
            locked.outcome = outcome
            locked.result_evidence = frozen_results(locked, results)
        elif locked.sample_id:
            _check_pull_sample(locked, locked.sample)
            codes = list(locked.timepoint.test_codes)
            blockers, _ = sample_evidence(locked.sample, codes, _pull_start(locked))
            if blockers:
                raise ValidationError("Testing is not complete: " + " ".join(blockers))
        elif not (locked.external_sample_ref and locked.evidence_ref):
            raise ValidationError(
                "Assign and complete the pull's tests, or link a sample or external "
                "stability evidence first."
            )
        locked.state = Pull.State.ACCEPTED
        locked.accepted_at = timezone.now()

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=pull,
        expected_revision=expected_revision,
        meaning="reviewed",
        reason=reason,
        permission="reviewer",
        apply=apply,
    )


def close_study(*, actor, pin, study, expected_revision, outcome, reason):
    if outcome not in (Study.State.COMPLETED, Study.State.TERMINATED):
        raise ValidationError("Choose completed or terminated.")

    def apply(locked):
        if locked.state != Study.State.ACTIVE:
            raise ValidationError("This study is already closed.")
        if locked.created_by_id == actor.pk:
            raise PermissionDenied("The person who started a study cannot close it.")
        # Every testing transition locks the study after its tests and pull, so what is read
        # here under the study lock cannot gain work before this commits.
        if reasons := testing_in_progress(locked):
            raise ValidationError(
                "Testing of the study's pulls is in progress; finish it first: " + " ".join(reasons)
            )
        pending = locked.pulls.filter(state__in=[Pull.State.SCHEDULED, Pull.State.PULLED])
        if outcome == Study.State.COMPLETED and pending.exists():
            raise ValidationError(
                f"{pending.count()} pull(s) are not accepted or missed; terminate instead "
                "or finish them."
            )
        locked.state = outcome
        locked.closed_at = timezone.now()

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=study,
        expected_revision=expected_revision,
        meaning="approved",
        reason=reason,
        permission="quality",
        apply=apply,
    )


# --- Reserves and retention ------------------------------------------------------------------


# --- Storage locations -----------------------------------------------------------------------

LOCATION_RETIRERS = ("quality",)
LOCATION_HOLDS = (
    "{location} holds {count} retained reserve sample(s). Move them to another location before "
    "retiring it."
)
LOT_SAMPLES_HELD = (
    "{location} holds {count} lot sample(s) not disposed of. Move them to another location or "
    "record their disposal before retiring it."
)
ALIQUOTS_HELD = (
    "{location} holds {count} aliquot(s) of lot samples. Move them to another location, or "
    "record them used up or disposed of, before retiring it."
)


def _usable_location(location):
    """Lock a storage location a reserve is placed in or moved to; it must be in use. The lock
    lets the key checks of other custody records that name it as where a reserve was through
    (FOR NO KEY UPDATE), so two moves between the same two locations cannot deadlock; a
    retirement, which updates the row, still waits for it."""
    location = StorageLocation.objects.select_for_update(no_key=True).get(pk=location.pk)
    if location.state != StorageLocation.State.IN_USE:
        raise ValidationError(f"Storage location {location.code} is retired.")
    return location


@transaction.atomic
def record_location(*, actor, reason, **values):
    """Add a storage location to the register."""
    require_role(actor, *AUTHORS)
    _need_reason(reason)
    lock_account(actor)
    location = StorageLocation(created_by=actor, **values)
    location.full_clean()
    location.save()
    record_event(
        actor=actor,
        action="storage.recorded",
        obj=location,
        after=snapshot(location),
        reason=reason,
    )
    return location


@transaction.atomic
def retire_location(*, actor, location, expected_revision, reason):
    """Retire a storage location that holds no retained reserve sample, no lot sample not
    disposed of and no aliquot not ended: nothing is placed in it or moved to it afterwards. Its
    history stays."""
    require_role(actor, *LOCATION_RETIRERS)
    _need_reason(reason)
    lock_account(actor)
    location = StorageLocation.objects.select_for_update().get(pk=location.pk)
    if location.revision != expected_revision:
        raise ValidationError("Record changed. Reload and review before retiring it.")
    if location.state != StorageLocation.State.IN_USE:
        raise ValidationError(f"Storage location {location.code} is already retired.")
    if count := reserves.held_at(location).count():
        raise ValidationError(LOCATION_HOLDS.format(location=location.code, count=count))
    from sampling.receipts import held_at as lot_samples_held_at

    if count := lot_samples_held_at(location).count():
        raise ValidationError(LOT_SAMPLES_HELD.format(location=location.code, count=count))
    from sampling.aliquots import held_at as aliquots_held_at

    if count := aliquots_held_at(location).count():
        raise ValidationError(ALIQUOTS_HELD.format(location=location.code, count=count))
    before = snapshot(location)
    location.state = StorageLocation.State.RETIRED
    location.retired_at = timezone.now()
    location.revision += 1
    location.full_clean()
    location.save()
    record_event(
        actor=actor,
        action="storage.retired",
        obj=location,
        before=before,
        after=snapshot(location),
        reason=reason,
    )
    return location


# --- Reserves and retention ------------------------------------------------------------------

DISPOSED = "Reserve sample {identifier} was disposed of; nothing more is recorded on it."


def _refuse_disposed(reserve):
    if reserve.state != ReserveSample.State.RETAINED:
        raise ValidationError(DISPOSED.format(identifier=reserve.identifier))


def _lock_reserve(reserve):
    """Lock the reserve's lot, then the reserve (the order holds and disposal take), and refuse
    a reserve that was disposed of."""
    lot = Lot.objects.select_for_update().get(pk=reserve.lot_id)
    locked = ReserveSample.objects.select_for_update().get(pk=reserve.pk)
    _refuse_disposed(locked)
    return lot, locked


def _advance(reserve):
    """A custody record or an examination makes a disposal page opened before it stale."""
    reserve.revision += 1
    reserve.save(update_fields=["revision"])


@transaction.atomic
def record_reserve(*, actor, lot, reason, location=None, **values):
    require_role(actor, *AUTHORS)
    _need_reason(reason)
    lock_account(actor)
    lot = Lot.objects.select_for_update().get(pk=lot.pk)
    _refuse_cancelled(lot)
    if location is not None:
        location = _usable_location(location)
    reserve = ReserveSample(lot=lot, recorded_by=actor, location=location, **values)
    reserve.full_clean()
    reserve.save()
    record_event(
        actor=actor,
        action="reserve.recorded",
        obj=reserve,
        after={**snapshot(reserve), "meets_minimum": reserve.meets_minimum},
        reason=reason,
    )
    return reserve


@transaction.atomic
def add_obligation(*, actor, lot, reason, reserve=None, **values):
    require_role(actor, *AUTHORS)
    _need_reason(reason)
    lock_account(actor)
    lot = Lot.objects.select_for_update().get(pk=lot.pk)
    _refuse_cancelled(lot)
    if reserve is not None and reserve.lot_id != lot.pk:
        raise ValidationError("The reserve sample belongs to a different lot.")
    if reserve is not None:
        _refuse_disposed(ReserveSample.objects.get(pk=reserve.pk))
    obligation = RetentionObligation(lot=lot, reserve=reserve, recorded_by=actor, **values)
    obligation.full_clean()
    obligation.save()
    record_event(
        actor=actor,
        action="retention.recorded",
        obj=obligation,
        after={**snapshot(obligation), "retain_until": str(obligation.retain_until)},
        reason=reason,
    )
    return obligation


@transaction.atomic
def set_anchor(*, actor, obligation, anchor_date, reason):
    require_role(actor, *AUTHORS)
    _need_reason(reason)
    lock_account(actor)
    obligation = _lock(RetentionObligation, obligation)
    if obligation.anchor_date is not None:
        raise ValidationError(
            "The anchor is already set. Record a new obligation if the anchor moved."
        )
    before = snapshot(obligation)
    obligation.anchor_date = anchor_date
    obligation.anchor_set_by = actor
    obligation.anchor_set_at = timezone.now()
    obligation.full_clean()
    obligation.save()
    record_event(
        actor=actor,
        action="retention.anchor_set",
        obj=obligation,
        before=before,
        after={**snapshot(obligation), "retain_until": str(obligation.retain_until)},
        reason=reason,
    )
    return obligation


@transaction.atomic
def move_reserve(*, actor, reserve, to_location, reason):
    """Record that a reserve sample was moved to another storage location in use."""
    require_role(actor, *AUTHORS)
    _need_reason(reason)
    lock_account(actor)
    lot = Lot.objects.select_for_update().get(pk=reserve.lot_id)
    to_location = _usable_location(to_location)
    _, reserve = _lock_reserve(reserve)
    here = reserves.current_location(reserve)
    if here is not None and here.pk == to_location.pk:
        raise ValidationError(f"Reserve sample {reserve.identifier} is already in {here.code}.")
    step = ReserveCustody(
        reserve=reserve,
        kind=ReserveCustody.Kind.MOVED,
        from_location=here,
        to_location=to_location,
        reason=reason.strip(),
        recorded_by=actor,
    )
    step.full_clean()
    step.save()
    _advance(reserve)
    record_event(
        actor=actor,
        action="reserve.moved",
        obj=step,
        after={**snapshot(step), "lot": lot.number, "reserve": reserve.identifier},
        reason=reason,
    )
    return step


@transaction.atomic
def withdraw_from_reserve(*, actor, reserve, quantity, purpose, reason, reference=""):
    """Record a quantity taken from a reserve sample, in the reserve's unit, for a stated purpose:
    at most what is left. What is left afterwards is kept with the record."""
    require_role(actor, *AUTHORS)
    _need_reason(reason)
    lock_account(actor)
    lot, reserve = _lock_reserve(reserve)
    quantity = Decimal(quantity)
    if not quantity.is_finite() or quantity <= 0:
        raise ValidationError("Enter the quantity withdrawn, more than zero.")
    left = reserves.remaining(reserve)
    if quantity > left:
        raise ValidationError(
            f"Only {plain(left)} {reserve.quantity_unit} is left in reserve sample "
            f"{reserve.identifier}."
        )
    step = ReserveCustody(
        reserve=reserve,
        kind=ReserveCustody.Kind.WITHDRAWN,
        from_location=reserves.current_location(reserve),
        quantity=quantity,
        remaining=left - quantity,
        purpose=purpose,
        reference=reference.strip(),
        reason=reason.strip(),
        recorded_by=actor,
    )
    step.full_clean()
    step.save()
    _advance(reserve)
    record_event(
        actor=actor,
        action="reserve.withdrawn",
        obj=step,
        after={
            **snapshot(step),
            "lot": lot.number,
            "reserve": reserve.identifier,
            "meets_minimum": reserves.meets_minimum(reserve, step.remaining),
        },
        reason=reason,
    )
    return step


@transaction.atomic
def examine_reserve(*, actor, reserve, examined_on, finding, observations=""):
    """Record a reserve sample's visual examination, or that it was not examined and why.
    Evidence of deterioration places an investigation hold on the reserve in the same
    transaction: it blocks the reserve's disposal (and the lot's QC disposition while the lot is
    in quarantine) until quality releases it."""
    require_role(actor, *AUTHORS)
    lock_account(actor)
    observations = (observations or "").strip()
    Finding = ReserveExamination.Finding
    if finding != Finding.NO_DETERIORATION and not observations:
        raise ValidationError(
            "Describe the evidence of deterioration."
            if finding == Finding.DETERIORATION
            else "Say why the reserve sample was not examined."
        )
    if finding == Finding.DETERIORATION:
        lot = _touch_lot(reserve.lot_id)  # a hold makes an open signature on the lot stale
    else:
        lot = Lot.objects.select_for_update().get(pk=reserve.lot_id)
    reserve = ReserveSample.objects.select_for_update().get(pk=reserve.pk)
    _refuse_disposed(reserve)
    today = timezone.localdate()
    if examined_on > today:
        raise ValidationError("The examination date cannot be in the future.")
    if examined_on < reserve.retained_on:
        raise ValidationError("The examination date cannot be before the reserve was retained.")
    hold = None
    if finding == Finding.DETERIORATION:
        hold = Hold(
            lot=lot,
            reserve=reserve,
            kind=Hold.Kind.INVESTIGATION,
            reason=(
                f"The visual examination of reserve sample {reserve.identifier} on "
                f"{examined_on.isoformat()} found evidence of deterioration: {observations}"
            )[:2000],
            placed_by=actor,
        )
        hold.full_clean()
        hold.save()
    examination = ReserveExamination(
        reserve=reserve,
        examined_on=examined_on,
        finding=finding,
        observations=observations,
        hold=hold,
        recorded_by=actor,
    )
    examination.full_clean()
    examination.save()
    _advance(reserve)
    reason = f"Visual examination: {examination.get_finding_display().lower()}"
    if hold is not None:
        record_event(
            actor=actor, action="hold.placed", obj=hold, after=snapshot(hold), reason=hold.reason
        )
    record_event(
        actor=actor,
        action="reserve.examined",
        obj=examination,
        after={**snapshot(examination), "lot": lot.number, "reserve": reserve.identifier},
        reason=reason,
    )
    return examination


DISPOSAL_STALE = "The reserve sample changed after this page was opened. Reload it and sign again."
SELF_DISPOSAL = (
    "You recorded or anchored a retention obligation this disposal relies on. Another quality "
    "person signs the disposal."
)
EXAMINATION_PLANNERS = ("quality",)


def _applying_obligations(reserve):
    """The retention obligations that apply to the reserve: its own and its lot's."""
    return RetentionObligation.objects.filter(lot_id=reserve.lot_id).filter(
        models.Q(reserve__isnull=True) | models.Q(reserve=reserve)
    )


def disposal_denial(actor, reserve):
    """Why ``actor`` may not sign the reserve's disposal, or "": whoever recorded or anchored an
    obligation the disposal relies on does not also sign that it has run through."""
    if (
        _applying_obligations(reserve)
        .filter(models.Q(recorded_by=actor) | models.Q(anchor_set_by=actor))
        .exists()
    ):
        return SELF_DISPOSAL
    return ""


@transaction.atomic
def change_examination(
    *, actor, reserve, expected_revision, examination, reason, examination_basis=""
):
    """Quality changes whether a retained reserve is examined visually every year, as the
    laboratory's selection of lots changes; not examining it yearly needs the basis. Audited with
    the reason; the revision advances."""
    require_role(actor, *EXAMINATION_PLANNERS)
    _need_reason(reason)
    lock_account(actor)
    _, reserve = _lock_reserve(reserve)
    if reserve.revision != expected_revision:
        raise ValidationError("Record changed. Reload and review before changing it.")
    basis = (
        (examination_basis or "").strip() if examination == ReserveSample.Examination.NONE else ""
    )
    if (reserve.examination, reserve.examination_basis) == (examination, basis):
        raise ValidationError("The examination plan is already as chosen.")
    before = snapshot(reserve)
    reserve.examination = examination
    reserve.examination_basis = basis
    reserve.revision += 1
    reserve.full_clean()
    reserve.save(update_fields=["examination", "examination_basis", "revision"])
    record_event(
        actor=actor,
        action="reserve.examination_changed",
        obj=reserve,
        before=before,
        after=snapshot(reserve),
        reason=reason,
    )
    return reserve


def disposal_basis(reserve, today=None):
    """What the disposal signature freezes: every retention obligation that applied to the
    reserve with the day it ran through, and every hold placed on it or on its lot, released."""
    today = today or timezone.localdate()
    obligations = _applying_obligations(reserve)
    holds = Hold.objects.filter(lot_id=reserve.lot_id).filter(
        models.Q(reserve__isnull=True) | models.Q(reserve=reserve)
    )
    return {
        "schema": "oq.reserve-disposal/1",
        "reserve": reserve.identifier,
        "lot": reserve.lot.number,
        "checked_on": today.isoformat(),
        "remaining": plain(reserves.remaining(reserve)),
        "unit": reserve.quantity_unit,
        "location": reserves.place(reserve),
        "obligations": [
            {
                "anchor": o.anchor_kind,
                "anchor_date": o.anchor_date.isoformat() if o.anchor_date else None,
                "offset_months": o.offset_months,
                "retain_until": o.retain_until.isoformat() if o.retain_until else None,
                "basis": o.basis,
                "reserve": o.reserve_id is not None,
            }
            for o in obligations.order_by("pk")
        ],
        "holds": [
            {
                "hold": h.identifier,
                "kind": h.kind,
                "state": h.state,
                "released_at": h.released_at.isoformat() if h.released_at else None,
            }
            for h in holds.order_by("pk")
        ],
    }


@sensitive_variables("pin")
def dispose_reserve(*, actor, pin, reserve, expected_revision, method, reason, reference=""):
    """Quality signs that a reserve sample was disposed of, once every retention obligation that
    applies to it has run through and no hold on it or on its lot is active. The lot is locked
    before the reserve, as holds and obligations lock it, and everything is checked again under
    those locks. The obligations and holds as they stood are frozen with the signature."""
    if not (method or "").strip():
        raise ValidationError("Say how the reserve sample was disposed of.")

    def prepare():
        Lot.objects.select_for_update().get(pk=reserve.lot_id)

    def apply(locked):
        _refuse_disposed(locked)
        if denial := disposal_denial(actor, locked):
            raise PermissionDenied(denial)
        if blockers := gates.disposal_blockers(locked.lot, reserve=locked):
            raise ValidationError(
                "The reserve sample cannot be disposed of yet: " + " ".join(blockers)
            )
        locked.state = ReserveSample.State.DISPOSED
        locked.disposed_at = locked._signing_timestamp
        locked.disposal_method = method.strip()
        locked.disposal_reference = (reference or "").strip()
        locked.disposal_basis = disposal_basis(locked)

    try:
        return sign_transition(
            actor=actor,
            pin=pin,
            obj=reserve,
            expected_revision=expected_revision,
            meaning="disposed",
            reason=reason,
            permission="quality",
            apply=apply,
            prepare=prepare,
        )
    except ValidationError as exc:
        if "Record changed" in " ".join(exc.messages):
            raise ValidationError(DISPOSAL_STALE) from exc
        raise


# --- Holds -----------------------------------------------------------------------------------


@transaction.atomic
def place_hold(*, actor, lot, kind, reason, reference="", reserve=None):
    """Protective, so any scientific role may place one; release needs an independent signature."""
    require_role(actor, *ANY_SCIENTIFIC)
    _need_reason(reason)
    lock_account(actor)
    lot = _touch_lot(lot.pk)
    _refuse_cancelled(lot)
    if reserve is not None and reserve.lot_id != lot.pk:
        raise ValidationError("The reserve sample belongs to a different lot.")
    if reserve is not None:
        _refuse_disposed(ReserveSample.objects.get(pk=reserve.pk))
    hold = Hold(
        lot=lot,
        reserve=reserve,
        kind=kind,
        reason=reason.strip(),
        reference=reference,
        placed_by=actor,
    )
    hold.full_clean()
    hold.save()
    record_event(actor=actor, action="hold.placed", obj=hold, after=snapshot(hold), reason=reason)
    return hold


def release_hold(*, actor, pin, hold, expected_revision, reason):
    def apply(locked):
        if locked.state != Hold.State.ACTIVE:
            raise ValidationError("This hold is already released.")
        if locked.placed_by_id == actor.pk:
            raise PermissionDenied("The person who placed a hold cannot release it.")
        _touch_lot(locked.lot_id)
        locked.state = Hold.State.RELEASED
        locked.released_at = timezone.now()

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=hold,
        expected_revision=expected_revision,
        meaning="approved",
        reason=reason,
        permission="quality",
        apply=apply,
    )


# --- Shelf-life evaluations ------------------------------------------------------------------

SHELF_LIFE_DRAFTERS = ("shelf_life.drafted", "shelf_life.changed")
INDEPENDENT_SHELF_LIFE = (
    "You drafted or changed this evaluation, or produced data of a result it uses; another "
    "quality person concludes it."
)
STALE_SHELF_LIFE = (
    "The results or the evaluation changed since this page was opened. Reload it and review "
    "the figures before signing."
)


@dataclass(frozen=True)
class ShelfLifeLine:
    """A test line of the protocol's specification in force, as an evaluation keeps it."""

    code: str
    name: str
    unit: str
    decimals: int | None
    lower_limit: Decimal | None
    upper_limit: Decimal | None

    @property
    def criterion(self):
        lower, upper = self.lower_limit, self.upper_limit
        if lower is not None and upper is not None:
            return f"{plain(lower)} to {plain(upper)} {self.unit}"
        if lower is not None:
            return f"not less than {plain(lower)} {self.unit}"
        return f"not more than {plain(upper)} {self.unit}"

    @property
    def label(self):
        return f"{self.name} ({self.code}) · {self.criterion}"


def shelf_life_lines(protocol, at=None, *, limited=True):
    """The test lines a shelf-life evaluation of ``protocol``'s studies can follow: the numeric
    and count lines with a lower or upper limit that the version in force of the protocol's
    specification states for the tests the protocol names. (revision, [line]) or (None, []).
    With ``limited`` false, also the lines without a limit (a trend chart follows those too)."""
    from analytical.contracts import RequirementHold

    from .shelf_life import USED_TYPES

    specification = protocol.specification
    if specification is None:
        return None, []
    try:
        read, revision = testing._read(specification, at)
    except RequirementHold:
        return None, []
    codes = []
    for timepoint in protocol.timepoints.order_by("pk"):
        codes += [code for code in timepoint.test_codes if code not in codes]
    lines = []
    for code in codes:
        line, _ = testing._line(read, revision, specification, code)
        if line is None or line["result_type"] not in USED_TYPES:
            continue
        if (line.get("stages") or {}).get("schema") == stage_tests.SCHEMA_V4:
            # A count judged by a sampling plan has no limit a trend could be compared with.
            continue
        lower, upper = (
            None if line[name] in (None, "") else Decimal(str(line[name]))
            for name in ("lower_limit", "upper_limit")
        )
        if lower is not None or upper is not None or not limited:
            lines.append(
                ShelfLifeLine(
                    code=line["code"],
                    name=line["name"],
                    unit=line["unit"],
                    decimals=line["reporting_decimals"],
                    lower_limit=lower,
                    upper_limit=upper,
                )
            )
    return revision, lines


def _direction_problem(direction, lower, upper):
    from .models import ShelfLifeEvaluation

    Direction = ShelfLifeEvaluation.Direction
    if direction not in Direction.values:
        return "Choose how the result is expected to change."
    if direction == Direction.DECREASES and lower is None:
        return "The test has no lower limit, so a decrease never meets it: choose another."
    if direction == Direction.INCREASES and upper is None:
        return "The test has no upper limit, so an increase never meets it: choose another."
    return None


def _evaluation_studies(protocol_code, container_closure, study_ids):
    from .shelf_life import MAX_STUDIES, studies_of

    wanted = {int(pk) for pk in study_ids}
    if not wanted:
        raise ValidationError({"studies": "Choose at least one study."})
    if len(wanted) > MAX_STUDIES:
        raise ValidationError({"studies": f"An evaluation uses at most {MAX_STUDIES} studies."})
    found = list(studies_of(protocol_code, container_closure).filter(pk__in=wanted))
    if len(found) != len(wanted):
        raise ValidationError(
            {"studies": f"Choose studies of protocol {protocol_code} in {container_closure}."}
        )
    return found


SHELF_LIFE_LOCK = 681243


def _lock_scope(*parts):
    """Serialize the drafts of one scope (protocol code, container closure, condition, test),
    so two are never drafted at once. An advisory lock, so no protocol row is locked against
    an approval; the partial unique constraint stays the backstop."""
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(%s, hashtext(%s))",
            [SHELF_LIFE_LOCK, "\x1f".join(parts)],
        )


def _shelf_life_after(evaluation, studies):
    return {**snapshot(evaluation), "studies": [study.identifier for study in studies]}


@transaction.atomic
def draft_shelf_life(*, actor, study, condition, test_code, direction, purpose, reason):
    """Draft a shelf-life evaluation of ``test_code`` at ``condition`` for the studies of
    ``study``'s protocol code and container closure, all of them to begin with. The acceptance
    criterion is the one the protocol's specification in force states now."""
    from .models import ShelfLifeEvaluation, ShelfLifeStudy
    from .shelf_life import MAX_STUDIES, studies_of

    require_role(actor, "quality")
    _need_reason(reason)
    lock_account(actor)
    study = Study.objects.select_related("protocol__specification").get(pk=study.pk)
    protocol = study.protocol
    errors = {}
    if condition not in set(protocol.conditions.values_list("label", flat=True)):
        errors["condition"] = f"Choose a storage condition of {protocol.identifier}."
    revision, lines = shelf_life_lines(protocol)
    line = next((line for line in lines if line.code == test_code), None)
    if line is None:
        errors["test_code"] = (
            "Choose a numeric or count test with a limit that the protocol names and its "
            "specification in force states."
        )
    elif problem := _direction_problem(direction, line.lower_limit, line.upper_limit):
        errors["direction"] = problem
    if not (purpose or "").strip():
        errors["purpose"] = "State why the shelf life is evaluated."
    if errors:
        raise ValidationError(errors)
    _lock_scope(protocol.code, study.container_closure, condition, line.code)
    if ShelfLifeEvaluation.objects.filter(
        protocol_code=protocol.code,
        container_closure=study.container_closure,
        condition=condition,
        test_code=line.code,
        state=ShelfLifeEvaluation.State.DRAFT,
    ).exists():
        raise ValidationError(
            "A draft evaluation of this test at this condition exists: change it, or withdraw "
            "it first."
        )
    evaluation = ShelfLifeEvaluation(
        protocol_code=protocol.code,
        product=protocol.product,
        container_closure=study.container_closure,
        condition=condition,
        specification=protocol.specification,
        specification_version=revision.version,
        test_code=line.code,
        name=line.name,
        unit=line.unit,
        decimals=line.decimals,
        lower_limit=line.lower_limit,
        upper_limit=line.upper_limit,
        direction=direction,
        purpose=purpose.strip(),
        drafted_by=actor,
    )
    evaluation.full_clean()
    evaluation.save()
    studies = list(studies_of(protocol.code, study.container_closure)[:MAX_STUDIES])
    if study not in studies:
        studies[-1:] = [study]
    ShelfLifeStudy.objects.bulk_create(
        ShelfLifeStudy(evaluation=evaluation, study=item) for item in studies
    )
    record_event(
        actor=actor,
        action="shelf_life.drafted",
        obj=evaluation,
        after={
            **_shelf_life_after(evaluation, studies),
            "specification": {"code": protocol.specification.code, "version": revision.version},
        },
        reason=reason,
    )
    return evaluation


def _locked_shelf_life(evaluation, expected_revision):
    from .models import ShelfLifeEvaluation

    locked = ShelfLifeEvaluation.objects.select_for_update().get(pk=evaluation.pk)
    if locked.state != ShelfLifeEvaluation.State.DRAFT:
        raise ValidationError(
            f"{locked.identifier} is {locked.get_state_display().lower()}: it no longer changes."
        )
    if expected_revision is None or locked.revision != expected_revision:
        raise ValidationError("Record changed. Reload before saving.")
    return locked


def _linked_studies(evaluation):
    return list(
        Study.objects.filter(shelf_life_links__evaluation=evaluation).order_by("start_date", "pk")
    )


@transaction.atomic
def change_shelf_life(*, actor, evaluation, expected_revision, reason, studies, direction, purpose):
    """Change a draft's studies (ids), expected change or purpose. Whoever changes a draft
    cannot conclude it."""
    from .models import ShelfLifeStudy

    require_role(actor, "quality")
    _need_reason(reason)
    lock_account(actor)
    locked = _locked_shelf_life(evaluation, expected_revision)
    chosen = _evaluation_studies(locked.protocol_code, locked.container_closure, studies)
    errors = {}
    if problem := _direction_problem(direction, locked.lower_limit, locked.upper_limit):
        errors["direction"] = problem
    if not (purpose or "").strip():
        errors["purpose"] = "State why the shelf life is evaluated."
    if errors:
        raise ValidationError(errors)
    current = _linked_studies(locked)
    if (
        {study.pk for study in current} == {study.pk for study in chosen}
        and direction == locked.direction
        and purpose.strip() == locked.purpose
    ):
        raise ValidationError("Nothing was changed.")
    before = _shelf_life_after(locked, current)
    removed = {study.pk for study in current} - {study.pk for study in chosen}
    added = [study for study in chosen if study.pk not in {s.pk for s in current}]
    ShelfLifeStudy.objects.filter(evaluation=locked, study_id__in=removed).delete()
    ShelfLifeStudy.objects.bulk_create(
        ShelfLifeStudy(evaluation=locked, study=study) for study in added
    )
    locked.direction = direction
    locked.purpose = purpose.strip()
    locked.revision += 1
    locked.full_clean()
    locked.save()
    record_event(
        actor=actor,
        action="shelf_life.changed",
        obj=locked,
        before=before,
        after=_shelf_life_after(locked, _linked_studies(locked)),
        reason=reason,
    )
    return locked


@transaction.atomic
def withdraw_shelf_life(*, actor, evaluation, expected_revision, reason):
    """Withdraw a draft that will not be concluded; a new draft of its scope can follow."""
    from .models import ShelfLifeEvaluation

    require_role(actor, "quality")
    _need_reason(reason)
    lock_account(actor)
    locked = _locked_shelf_life(evaluation, expected_revision)
    before = snapshot(locked)
    locked.state = ShelfLifeEvaluation.State.WITHDRAWN
    locked.withdrawn_at = timezone.now()
    locked.revision += 1
    locked.full_clean()
    locked.save()
    record_event(
        actor=actor,
        action="shelf_life.withdrawn",
        obj=locked,
        before=before,
        after=snapshot(locked),
        reason=reason,
    )
    return locked


def shelf_life_drafters(evaluation):
    return set(
        AuditEvent.objects.filter(
            object_type=evaluation._meta.label_lower,
            object_id=str(evaluation.pk),
            action__in=SHELF_LIFE_DRAFTERS,
        ).values_list("actor_id", flat=True)
    ) | {evaluation.drafted_by_id}


def shelf_life_authors(evaluation, result):
    """Who may not conclude the evaluation: its drafters and the authors of its results' data.
    Reviewing a result or accepting a pull is not authorship."""
    from .evidence import results_author_ids

    return shelf_life_drafters(evaluation) | results_author_ids(result.tests)


def shelf_life_problems(result, outcome=None, months=None):
    """Why a conclusion with ``outcome`` and ``months`` cannot be signed, in the page's words."""
    from .models import ShelfLifeEvaluation

    Outcome = ShelfLifeEvaluation.Outcome
    if result.analysis is None:
        return [result.problem]
    problems = []
    longest = result.longest_supported
    if outcome == Outcome.SUPPORTED:
        if longest == 0 and result.estimate.months == 0:
            problems.append(
                "The confidence limit meets the acceptance criterion at time zero, so the data "
                "support no shelf life."
            )
        elif longest == 0:
            problems.append(
                "The estimate is under one month, so the data support no whole month of shelf life."
            )
        elif months is None or months < 1:
            problems.append("State the shelf life in whole months.")
        elif months > longest:
            problems.append(
                f"The data support at most {longest} months: the estimate rounded down to "
                "whole months."
            )
    elif outcome == Outcome.NOT_SUPPORTED and months is not None:
        problems.append("Leave the shelf life empty when the data support none.")
    elif outcome is not None and outcome not in Outcome.values:
        problems.append("Choose the outcome.")
    return problems


def shelf_life_denial(actor, evaluation, result):
    """Why ``actor`` cannot conclude ``evaluation`` now, or "". Signing checks again under
    lock."""
    from .models import ShelfLifeEvaluation

    if evaluation.state != ShelfLifeEvaluation.State.DRAFT:
        return f"{evaluation.identifier} is {evaluation.get_state_display().lower()}."
    if actor.pk in shelf_life_authors(evaluation, result):
        return INDEPENDENT_SHELF_LIFE
    if problems := shelf_life_problems(result):
        return "Not ready to conclude. " + " ".join(problems)
    return ""


@sensitive_variables("pin")
def conclude_shelf_life(
    *,
    actor,
    pin,
    evaluation,
    expected_revision,
    data_hash,
    reason,
    outcome,
    shelf_life_months,
    conclusion,
):
    """Conclude a draft with a signature that freezes its results, its figures and the shelf
    life recorded. The signer saw the figures of ``data_hash``; a change since refuses it."""
    from .models import ShelfLifeEvaluation
    from .shelf_life import data_digest, frozen
    from .shelf_life import of as result_of

    def lock():
        # A pull acceptance locks its study, so no result of these studies is added while the
        # conclusion reads them.
        list(
            Study.objects.select_for_update(no_key=True)
            .filter(shelf_life_links__evaluation_id=evaluation.pk)
            .order_by("pk")
        )

    def apply(locked):
        if locked.state != ShelfLifeEvaluation.State.DRAFT:
            raise ValidationError(
                f"{locked.identifier} is {locked.get_state_display().lower()}: it no longer "
                "changes."
            )
        result = result_of(locked)
        if actor.pk in shelf_life_authors(locked, result):
            raise PermissionDenied(INDEPENDENT_SHELF_LIFE)
        if data_digest(locked, result) != data_hash:
            raise ValidationError(STALE_SHELF_LIFE)
        if outcome not in ShelfLifeEvaluation.Outcome.values:
            raise ValidationError({"outcome": "Choose the outcome."})
        if not (conclusion or "").strip():
            raise ValidationError({"conclusion": "State the conclusion and its basis."})
        if problems := shelf_life_problems(result, outcome, shelf_life_months):
            raise ValidationError(problems)
        locked.outcome = outcome
        locked.shelf_life_months = (
            shelf_life_months if outcome == ShelfLifeEvaluation.Outcome.SUPPORTED else None
        )
        locked.conclusion = conclusion.strip()
        locked.content, locked.content_hash = frozen(locked, result)
        locked.state = ShelfLifeEvaluation.State.CONCLUDED
        locked.concluded_at = locked._signing_timestamp

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=evaluation,
        expected_revision=expected_revision,
        meaning="concluded",
        reason=reason,
        permission="quality",
        apply=apply,
        prepare=lock,
    )


# --- Storage excursions ----------------------------------------------------------------------

EXCURSION = StorageExcursion
EXCURSION_RECORDERS = ANY_SCIENTIFIC
EXCURSION_REVIEWER = "quality"
EXCURSION_NOT_AWAITING = "This excursion is no longer awaiting review."
EXCURSION_STALE = "The excursion changed since you opened it. Reload and review it."
EXCURSION_HELD_CHANGED = (
    "The records held at the location during the excursion changed since you opened the page. "
    "Reload and review them before signing."
)
EXCURSION_SELF_REVIEW = "You recorded this excursion or its end. Another quality person reviews it."
EXCURSION_ASSESSMENT_CAUSE = "storage_excursion"


def _excursion_problems(location, started_at, ended_at, exclude=None):
    """{field: message} for the times of an excursion at the location, and the excursion not
    withdrawn at the same location whose times it overlaps, read under the location's lock."""
    errors = {}
    now = timezone.now()
    if started_at > now:
        errors["started_at"] = "An excursion cannot begin in the future."
    if ended_at is not None:
        if ended_at > now:
            errors["ended_at"] = "Record the end once it has happened; leave it empty meanwhile."
        elif ended_at <= started_at:
            errors["ended_at"] = "The excursion ends after it begins."
    if errors:
        return errors
    others = StorageExcursion.objects.filter(location_id=location.pk).exclude(
        state=StorageExcursion.State.WITHDRAWN
    )
    if exclude is not None:
        others = others.exclude(pk=exclude.pk)
    if ended_at is not None:
        others = others.filter(started_at__lt=ended_at)
    others = others.filter(models.Q(ended_at__isnull=True) | models.Q(ended_at__gt=started_at))
    if other := others.order_by("started_at", "pk").first():
        errors["started_at"] = (
            f"{other.identifier} at {location.code} already covers part of this time. Record "
            "one excursion for one time outside the condition."
        )
    return errors


def _reading(parameter, extreme, unit):
    """(extreme, unit, errors) for the reading as recorded."""
    errors = {}
    if parameter not in StorageExcursion.Parameter.values:
        errors["parameter"] = "Choose what went outside the condition."
        return extreme, unit, errors
    fixed = StorageExcursion.UNITS.get(parameter)
    if fixed is not None:
        if extreme is None:
            errors["extreme"] = "Enter the most extreme reading of the monitoring system."
        return extreme, fixed, errors
    unit = (unit or "").strip()
    if extreme is not None and not unit:
        errors["unit"] = "Give the unit of the reading."
    if extreme is None:
        unit = ""
    return extreme, unit, errors


@transaction.atomic
def record_excursion(
    *,
    actor,
    location,
    started_at,
    parameter,
    description,
    monitoring_system,
    monitoring_reference,
    ended_at=None,
    extreme=None,
    unit="",
    monitoring_url="",
    immediate_action="",
):
    """Record a time the location was outside the condition it keeps, with the evidence of the
    monitoring system. Anyone in the laboratory records it; its end may follow later."""
    require_role(actor, *EXCURSION_RECORDERS)
    extreme, unit, errors = _reading(parameter, extreme, unit)
    if not (description or "").strip():
        errors["description"] = "Say what happened and how it was found."
    if not (monitoring_system or "").strip():
        errors["monitoring_system"] = "Name the monitoring system that shows the excursion."
    if not (monitoring_reference or "").strip():
        errors["monitoring_reference"] = "Give the reference of its alarm, report or export."
    if errors:
        raise ValidationError(errors)
    lock_account(actor)
    # The location's lock serializes the overlap check with another recording at it.
    location = StorageLocation.objects.select_for_update(no_key=True).get(pk=location.pk)
    if errors := _excursion_problems(location, started_at, ended_at):
        raise ValidationError(errors)
    excursion = StorageExcursion(
        location=location,
        started_at=started_at,
        ended_at=ended_at,
        parameter=parameter,
        extreme=extreme,
        unit=unit,
        description=description.strip(),
        monitoring_system=monitoring_system.strip(),
        monitoring_reference=monitoring_reference.strip(),
        monitoring_url=(monitoring_url or "").strip(),
        immediate_action=(immediate_action or "").strip(),
        recorded_by=actor,
    )
    excursion.full_clean()
    excursion.save()
    record_event(
        actor=actor,
        action="excursion.recorded",
        obj=excursion,
        after=snapshot(excursion),
        reason=excursion.description,
    )
    return excursion


@transaction.atomic
def record_excursion_end(*, actor, excursion, expected_revision, ended_at, reason):
    """Record when an excursion that was still going on ended; once."""
    require_role(actor, *EXCURSION_RECORDERS)
    _need_reason(reason)
    lock_account(actor)
    location = StorageLocation.objects.select_for_update(no_key=True).get(pk=excursion.location_id)
    locked = StorageExcursion.objects.select_for_update().get(pk=excursion.pk)
    if locked.state != StorageExcursion.State.AWAITING:
        raise ValidationError(EXCURSION_NOT_AWAITING)
    if locked.revision != expected_revision:
        raise ValidationError(EXCURSION_STALE)
    if locked.ended_at is not None:
        raise ValidationError("The end of this excursion is already recorded.")
    if errors := _excursion_problems(location, locked.started_at, ended_at, exclude=locked):
        if "started_at" in errors and "ended_at" not in errors:
            errors["ended_at"] = errors.pop("started_at")
        raise ValidationError(errors)
    before = snapshot(locked)
    locked.ended_at = ended_at
    locked.end_recorded_by = actor
    locked.end_recorded_at = timezone.now()
    locked.revision += 1
    locked.full_clean()
    locked.save()
    record_event(
        actor=actor,
        action="excursion.ended",
        obj=locked,
        before=before,
        after=snapshot(locked),
        reason=reason,
    )
    return locked


def excursion_assessments(excursion):
    """The impact assessments of the excursion that were not withdrawn, newest first."""
    from impact.models import Assessment

    return (
        Assessment.objects.filter(cause=EXCURSION_ASSESSMENT_CAUSE, excursion_id=excursion.pk)
        .exclude(state=Assessment.State.WITHDRAWN)
        .order_by("-started_at", "-pk")
    )


def excursion_denial(actor, excursion):
    """Why the actor cannot review the excursion, before any PIN is asked; "" when they can."""
    if excursion.state != StorageExcursion.State.AWAITING:
        return EXCURSION_NOT_AWAITING
    if actor.pk in (excursion.recorded_by_id, excursion.end_recorded_by_id):
        return EXCURSION_SELF_REVIEW
    return ""


def review_problems(excursion):
    """What keeps the excursion from being concluded whatever the conclusion: an end not yet
    recorded, or an impact assessment of it still open."""
    if excursion.ended_at is None:
        return ["Record when the excursion ended first."]
    if still := [a for a in excursion_assessments(excursion) if a.state == a.State.OPEN]:
        return [f"{still[0].label} of this excursion is still open: conclude or withdraw it."]
    return []


def conclusion_problems(excursion, outcome):
    """(problems, assessment): what keeps the excursion from concluding with ``outcome``, and the
    concluded impact assessment an assessed outcome rests on."""
    if problems := review_problems(excursion):
        return problems, None
    if outcome not in StorageExcursion.Outcome.values:
        return ["Choose the conclusion."], None
    concluded = next(
        (a for a in excursion_assessments(excursion) if a.state == a.State.CONCLUDED), None
    )
    if outcome == StorageExcursion.Outcome.ASSESSED and concluded is None:
        return ["Conclude an impact assessment of this excursion first."], None
    if outcome == StorageExcursion.Outcome.NO_EFFECT and concluded is not None:
        return [
            f"{concluded.label} assessed the effect of this excursion: conclude it as assessed."
        ], None
    return [], concluded


@sensitive_variables("pin")
def conclude_excursion(*, actor, pin, excursion, expected_revision, outcome, reason, held=None):
    """A quality person who recorded neither the excursion nor its end signs its review: no
    effect on what was stored, or the effect assessed in a concluded impact assessment of it.
    ``held`` is the token of the records the page showed; the records found are frozen."""

    def apply(locked):
        if denial := excursion_denial(actor, locked):
            if denial == EXCURSION_SELF_REVIEW:
                raise PermissionDenied(denial)
            raise ValidationError(denial)
        problems, assessment = conclusion_problems(locked, outcome)
        if problems:
            raise ValidationError(problems)
        found = excursions.held(locked)
        if held is not None and found.token() != held:
            raise ValidationError(EXCURSION_HELD_CHANGED)
        locked.state = StorageExcursion.State.CONCLUDED
        locked.outcome = outcome
        locked.decided_at = locked._signing_timestamp
        locked.decision_reason = reason.strip()
        locked.evidence = excursions.frozen(locked, found, assessment)

    try:
        return sign_transition(
            actor=actor,
            pin=pin,
            obj=excursion,
            expected_revision=expected_revision,
            meaning="excursion_reviewed",
            reason=reason,
            permission=EXCURSION_REVIEWER,
            apply=apply,
        )
    except ValidationError as exc:
        if "Record changed" in " ".join(exc.messages):
            raise ValidationError(EXCURSION_STALE) from exc
        raise


def withdrawal_problems(excursion):
    if assessments := list(excursion_assessments(excursion)):
        return [
            f"{assessments[0].label} assesses this excursion: withdraw it first, or conclude the "
            "excursion."
        ]
    return []


@sensitive_variables("pin")
def withdraw_excursion(*, actor, pin, excursion, expected_revision, reason):
    """A quality person who recorded neither the excursion nor its end signs that it was
    recorded in error. It stays on record and holds nothing back."""

    def apply(locked):
        if denial := excursion_denial(actor, locked):
            if denial == EXCURSION_SELF_REVIEW:
                raise PermissionDenied(denial)
            raise ValidationError(denial)
        if problems := withdrawal_problems(locked):
            raise ValidationError(problems)
        locked.state = StorageExcursion.State.WITHDRAWN
        locked.decided_at = locked._signing_timestamp
        locked.decision_reason = reason.strip()

    try:
        return sign_transition(
            actor=actor,
            pin=pin,
            obj=excursion,
            expected_revision=expected_revision,
            meaning="withdrawn",
            reason=reason,
            permission=EXCURSION_REVIEWER,
            apply=apply,
        )
    except ValidationError as exc:
        if "Record changed" in " ".join(exc.messages):
            raise ValidationError(EXCURSION_STALE) from exc
        raise


# --- Stability reports and protocol summaries ------------------------------------------------

REPORT_LOCK = 681244
REPORT_SELF_SIGN = "You wrote this report. Another quality person signs it."
REPORT_DATA_AUTHOR = (
    "You produced data of a result this report holds. A quality person who did not signs it."
)
REPORT_NOT_AWAITING = "{report} is {state}: it no longer changes."


def _locked_studies(studies):
    """Lock the studies a report reads, in key order: a pull acceptance and every testing
    transition lock their study, so no result of these studies changes while it is read."""
    return list(
        Study.objects.select_for_update(no_key=True)
        .filter(pk__in=[study.pk for study in studies])
        .order_by("pk")
    )


def report_refusal(kind, *, study=None, protocol=None):
    """Why a report of ``kind`` cannot be written now, or "". Writing checks again under lock."""
    from .models import StabilityReport
    from .reports import MAX_STUDIES, summary_studies

    Kind = StabilityReport.Kind
    if kind not in Kind.values:
        return "Choose the kind of report."
    if kind == Kind.SUMMARY:
        if protocol is None or protocol.state not in (
            Protocol.State.APPROVED,
            Protocol.State.SUPERSEDED,
        ):
            return "Choose an approved protocol."
        count = summary_studies(protocol.code).count()
        if not count:
            return f"No study of {protocol.code} has started yet."
        if count > MAX_STUDIES:
            return f"A summary holds at most {MAX_STUDIES} studies; {protocol.code} has {count}."
        awaiting = StabilityReport.objects.filter(
            protocol_code=protocol.code, kind=Kind.SUMMARY, state=StabilityReport.State.AWAITING
        ).first()
        if awaiting:
            return f"{awaiting.identifier} awaits signature: sign or withdraw it first."
        return ""
    if study is None:
        return "Choose the study."
    if kind == Kind.FINAL and study.state == Study.State.ACTIVE:
        return "A final report is of a closed study. Close the study first."
    if kind == Kind.INTERIM and study.state != Study.State.ACTIVE:
        return "The study is closed: write its final report."
    awaiting = study.reports.filter(state=StabilityReport.State.AWAITING).first()
    if awaiting:
        return f"{awaiting.identifier} awaits signature: sign or withdraw it first."
    return ""


@transaction.atomic
def record_report_print(*, actor, report):
    """Record that ``actor`` printed the report, with the content its copy holds."""
    from laboratory.ui import READERS

    require_role(actor, *READERS)
    record_event(
        actor=actor,
        action="stability_report.printed",
        obj=report,
        after={"state": report.state, "content_hash": report.content_hash},
    )


@transaction.atomic
def write_report(*, actor, kind, conclusion, reason, study=None, protocol=None):
    """Write a report with its conclusion: what the record holds now is frozen with it. ``kind``
    is the one the author chose; a study closed or reopened since refuses it (report_refusal)."""
    from .models import StabilityReport, StabilityReportStudy
    from .reports import MAX_STUDIES, content_of, digest, summary_protocol, summary_studies

    require_role(actor, "quality")
    _need_reason(reason)
    if not (conclusion or "").strip():
        raise ValidationError({"conclusion": "State the conclusion."})
    lock_account(actor)
    summary = kind == StabilityReport.Kind.SUMMARY
    scope = protocol.code if summary and protocol else str(study.pk if study else "")
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(%s, hashtext(%s))", [REPORT_LOCK, f"{kind}\x1f{scope}"]
        )
    if summary and protocol is not None:
        # A summary is of the protocol code: of its version in force, whichever was chosen.
        protocol = summary_protocol(protocol.code) or Protocol.objects.get(pk=protocol.pk)
        # One more than a summary holds is enough to refuse it: never lock the rest.
        locked = _locked_studies(list(summary_studies(protocol.code)[: MAX_STUDIES + 1]))
        # Read again under the lock, in the summary's order: only the studies locked are frozen.
        studies = list(summary_studies(protocol.code).filter(pk__in=[s.pk for s in locked]))
    elif study is not None:
        studies = _locked_studies([study])
        study = studies[0] if studies else study
    else:
        studies = []
    if refusal := report_refusal(kind, study=study, protocol=protocol):
        raise ValidationError(refusal)
    content = content_of(kind, study=study, protocol=protocol, studies=studies if summary else None)
    code = protocol.code if summary else study.protocol.code
    previous = StabilityReport.objects.filter(state=StabilityReport.State.SIGNED)
    previous = (
        previous.filter(kind=StabilityReport.Kind.SUMMARY, protocol_code=code)
        if summary
        else previous.filter(study=study)
    )
    report = StabilityReport(
        kind=kind,
        protocol=protocol if summary else study.protocol,
        protocol_code=code,
        study=None if summary else study,
        previous=previous.order_by("-signed_at", "-pk").first(),
        conclusion=conclusion.strip(),
        content=content,
        content_hash=digest(content),
        written_by=actor,
    )
    report.full_clean()
    report.save()
    StabilityReportStudy.objects.bulk_create(
        StabilityReportStudy(report=report, study_id=block["id"]) for block in content["studies"]
    )
    record_event(
        actor=actor,
        action="stability_report.written",
        obj=report,
        after={**snapshot(report), "content": {"content_hash": report.content_hash}},
        reason=reason,
    )
    return report


def report_result_keys(report):
    """(pull, test code) of each result the report holds, and the tests its investigations are
    of: every test behind them, retests' originals and failures recorded without a reviewed
    value included, is the report's data."""
    keys = {
        (result["pull"], result["test_code"])
        for block in report.content.get("studies", [])
        for result in block.get("results", [])
    }
    investigated = {
        inv["test"]
        for block in report.content.get("studies", [])
        for inv in block.get("investigations", [])
    }
    return keys, investigated


def report_data_authors(report):
    """Users who produced data of a result the report holds: like the author, none of them
    signs it. Reviewing a result or accepting a pull is not authorship."""
    from analytical.models import AnalyticalTest

    from .evidence import results_author_ids

    keys, investigated = report_result_keys(report)
    match = models.Q(pk__in=investigated)
    for pull, code in keys:
        match |= models.Q(pull_id=pull, test_code=code)
    if not keys and not investigated:
        return set()
    return results_author_ids(AnalyticalTest.objects.filter(match))


def _report_self_review(actor, report):
    if report.written_by_id == actor.pk:
        return REPORT_SELF_SIGN
    if actor.pk in report_data_authors(report):
        return REPORT_DATA_AUTHOR
    return ""


def report_denial(actor, report):
    """Why ``actor`` cannot sign ``report`` now, or "". Signing checks again under lock."""
    from .models import StabilityReport

    if report.state != StabilityReport.State.AWAITING:
        return REPORT_NOT_AWAITING.format(
            report=report.identifier, state=report.get_state_display().lower()
        )
    return _report_self_review(actor, report)


@sensitive_variables("pin")
def sign_report(*, actor, pin, report, expected_revision, reason):
    """A second quality person, who did not write it, signs the report as written."""
    from .models import StabilityReport

    def apply(locked):
        if locked.state != StabilityReport.State.AWAITING:
            raise ValidationError(
                REPORT_NOT_AWAITING.format(
                    report=locked.identifier, state=locked.get_state_display().lower()
                )
            )
        if denial := _report_self_review(actor, locked):
            raise PermissionDenied(denial)
        locked.state = StabilityReport.State.SIGNED
        locked.signed_at = locked._signing_timestamp

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=report,
        expected_revision=expected_revision,
        meaning="approved",
        reason=reason,
        permission="quality",
        apply=apply,
    )


@transaction.atomic
def withdraw_report(*, actor, report, expected_revision, reason):
    """Withdraw a report awaiting signature; it stays in the record and a new one can follow."""
    from .models import StabilityReport

    require_role(actor, "quality")
    _need_reason(reason)
    lock_account(actor)
    locked = StabilityReport.objects.select_for_update().get(pk=report.pk)
    if locked.state != StabilityReport.State.AWAITING:
        raise ValidationError(
            REPORT_NOT_AWAITING.format(
                report=locked.identifier, state=locked.get_state_display().lower()
            )
        )
    if locked.revision != expected_revision:
        raise ValidationError("The report changed since you opened it. Reload and try again.")
    before = snapshot(locked)
    locked.state = StabilityReport.State.WITHDRAWN
    locked.withdrawn_at = timezone.now()
    locked.revision += 1
    locked.full_clean()
    locked.save()
    record_event(
        actor=actor,
        action="stability_report.withdrawn",
        obj=locked,
        before={k: v for k, v in before.items() if k != "content"},
        after={k: v for k, v in snapshot(locked).items() if k != "content"},
        reason=reason,
    )
    return locked


@transaction.atomic
def set_summary_interval(*, actor, protocol, interval_months, reason):
    """Set how often the summary of the protocol's studies is reviewed; None stops the reviews."""
    from .models import SummarySchedule
    from .reports import schedule_of, summary_protocol

    require_role(actor, "quality")
    _need_reason(reason)
    lock_account(actor)
    # A code no version of which was approved has no summary to review.
    if protocol.state == Protocol.State.DRAFT or summary_protocol(protocol.code) is None:
        raise ValidationError("Set the summary review of an approved protocol.")
    with connection.cursor() as cursor:
        cursor.execute(
            "SELECT pg_advisory_xact_lock(%s, hashtext(%s))",
            [REPORT_LOCK, f"schedule\x1f{protocol.code}"],
        )
    current = schedule_of(protocol.code)
    if (current.interval_months if current else None) == interval_months:
        raise ValidationError(
            "That is already the interval in force."
            if interval_months
            else "No summary review interval is set."
        )
    schedule = SummarySchedule(
        protocol_code=protocol.code,
        interval_months=interval_months,
        reason=reason.strip(),
        set_by=actor,
    )
    schedule.full_clean()
    schedule.save()
    record_event(
        actor=actor,
        action="stability_summary.interval_set",
        obj=schedule,
        before={"interval_months": current.interval_months} if current else None,
        after=snapshot(schedule),
        reason=reason,
    )
    return schedule
