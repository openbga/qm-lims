"""Testing, QC and OOS transitions.

Lock order for every transition: QC batch, investigation, tests (by pk), then lots (by pk).
Assigning tests takes the lot's tests before the lot too, because a repeat links to a test.
Signed transitions go through core.services.sign_transition, which locks its record first.
Every evidence change bumps the lot revision so a disposition opened earlier becomes stale.

Observations and batch QC entries also pass the configured bench (contracts.bench): its
``lock_actor`` runs first inside the transaction, ``authorize`` just before the row is created,
and a refusal rolls the entry back before ``record_refusal`` audits it.

A result reported by a contract laboratory is recorded as the test's observations, every
replicate at once, behind the same bench: ``authorize_contract`` checks the laboratory's approval
for the method instead of the analyst and the resources. A test is tested at this bench or
reported by a contract laboratory, never both.

A supplier's certificate result accepted in place of a test is never an observation. While a
proposal or an acceptance stands for a requirement of the lot, a test of that requirement takes
no observation, no reported result, no raw-data file and no QC batch (``supplier_refusal``),
and no test is assigned for it.

A test belongs to the testing of a lot, to a stability pull or to the reassessment of a
released lot. For the test of a pull or a reassessment, that subject stands where the lot
stands: ``_lock_subjects`` locks the lots (by pk), then the pulls and their studies (through
``contracts.stability_pulls``), then the reassessments (through ``contracts.reassessments``),
refuses a lot that left quarantine and a pull or reassessment that takes no more testing, and
every evidence change advances the revision of what it locked. Such a test names no lot, so
the lot whose material it examines is neither locked nor changed.
"""

import datetime
import json
import math
from decimal import Decimal
from fractions import Fraction

from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from psycopg.errors import UniqueViolation

from core import decision_rules, mpn, plate_counts, stage_tests
from core.audit import record_event
from core.models import AuditEvent
from core.services import (
    require_role,
    sign_transition,
    validate_approved_rules,
    validate_rules,
)
from nonconformances import handoff, lab_ops
from nonconformances import services as nonconformances
from quality.models import Lot, Sample

from . import isolates as lot_isolates
from . import lots as reagent_lots
from . import mass_variation
from .contracts import (
    CONTRACT,
    LESS_THAN,
    Reading,
    WorkRefused,
    batch_methods,
    bench,
    canonical_hash,
    container_records,
    contract_source,
    detached_source,
    inspection_refusal,
    parse_method,
    reassessments,
    reported_source,
    require_additional_rules,
    resolve,
    resolve_cleaning_sample,
    resolve_pull,
    resolve_reassessment,
    reviewers,
    sample_refusal,
    sample_refusals,
    stability_pulls,
    supplier_standing,
)
from .gates import data_author_ids, investigation_author_ids
from .models import (
    DETACHED,
    AnalyticalTest,
    Investigation,
    InvestigationEntry,
    Observation,
    PlateSet,
    QCBatch,
    QCResult,
)

ANALYST = "analyst"
REVIEWER = "reviewer"
QUALITY = "quality"
OPEN_STATES = {AnalyticalTest.State.OPEN, AnalyticalTest.State.SUBMITTED}
COUNTING_STATES = OPEN_STATES | {AnalyticalTest.State.REVIEWED}
# Closed by a signed record of their own, keeping what they held: never invalidated or rerun.
CLOSED_BY_RECORD = {AnalyticalTest.State.SUPERSEDED, AnalyticalTest.State.NOT_COMPLETED}
BATCH_NUMBER_CONSTRAINT = "analytical_qcbatch_number_key"


def _require_reason(reason):
    if not reason or not reason.strip():
        raise ValidationError("A reason is required.")


def _lock_test_writer(actor, role):
    """Serialize unsigned work with the same person's linked worksheet signature.

    A signer locks the account before the batch and test. Take it in the same
    order here, before the deferred references at commit, and check the role
    again in case it changed while this transaction was waiting.
    """
    get_user_model().objects.select_for_update(no_key=True).get(pk=actor.pk)
    require_role(actor, role)


def _raise(refusal):
    if refusal:
        raise ValidationError(refusal)


# A lot rejected or cancelled while in quarantine keeps its tests wherever they stood.
DECIDED_WITHOUT_RELEASE = frozenset({"rejected", "cancelled"})


def quarantine_refusal(lot):
    """Reason analytical evidence cannot change on this lot, or None."""
    if lot.state != "quarantine":
        return f"Lot {lot.number} is no longer in quarantine."
    return None


def _lock_lots(*lot_ids, refuse=True):
    lots = list(Lot.objects.select_for_update().filter(pk__in=set(lot_ids)).order_by("pk"))
    for lot in lots if refuse else ():
        _raise(quarantine_refusal(lot))
    return lots


def _lock_subjects(*tests):
    """Before further testing, require the original inspection basis under the lot lock."""
    subjects = _lock_evidence(*tests)
    for test in tests:
        _raise(inspection_refusal(test))
    return subjects


def _lock_evidence(*tests):
    """Lock what the tests belong to and return it: their lots, then their stability pulls,
    then their reassessments, then the verifications of their cleaning samples. A lot that
    left quarantine and a subject that takes no more testing are refused."""
    lots = _lock_lots(*(test.lot_id for test in tests if test.lot_id is not None))
    subjects = [*lots]
    for field in DETACHED:
        ids = {getattr(t, f"{field}_id") for t in tests} - {None}
        if ids:
            subjects.extend(detached_source(field).lock(ids))
    return subjects


def subject_refusal(test):
    """Reason the test cannot take further work. The services recheck under lock."""
    return evidence_refusal(test) or inspection_refusal(test)


def _unit_refusal(spec, observations):
    if spec.unit_plan and [o.replicate for o in observations] != list(
        range(1, spec.unit_plan.n + 1)
    ):
        return f"Record one result for each sample unit from 1 to {spec.unit_plan.n}."
    return None


def evidence_refusal(test):
    """Why existing data can no longer be reviewed or investigated.

    A receipt correction holds further inspection. It cannot set aside a failure
    that must be reviewed against the requirement frozen on the test.
    """
    if test.lot_id is not None:
        return quarantine_refusal(test.lot)
    field = test.subject_field
    try:
        return detached_source(field).refusal(getattr(test, field))
    except ValidationError as exc:
        return " ".join(exc.messages)


def _bump(*subjects):
    """Advance the revision of each locked lot, stability pull or reassessment: a
    disposition, an acceptance or a conclusion opened before this change is then stale."""
    for subject in subjects:
        subject.revision += 1
        subject.save(update_fields=["revision"])


STALE = "Record changed. Reload and review before continuing."
# Tests whose evidence can still change: of a lot in quarantine, of a stability pull that
# was pulled and not yet accepted, in a study that is still active, of an open
# reassessment, or of a sample of an open cleaning verification.
IN_PROGRESS_SUBJECT = (
    Q(lot__state="quarantine")
    | Q(pull__state="pulled", pull__study__state="active")
    | Q(reassessment__state="open")
    | Q(cleaning_sample__verification__state="open")
)


def _check_revision(record, expected_revision):
    if expected_revision is not None and record.revision != expected_revision:
        raise ValidationError(STALE)


def _touch(record):
    record.revision += 1
    record.save()


def _test_authors(test):
    return data_author_ids(test)


def supplier_refusal(test):
    """Why this test takes no laboratory work now, or None: a supplier's certificate result is
    proposed or accepted in place of it. Shared by the pages and the locked services. A
    supplier's result never stands in for a test of a stability pull or a reassessment."""
    if test.lot_id is None:
        return None
    label = supplier_standing(test.lot).get(test.test_code)
    if label is None:
        return None
    return (
        f"A supplier's result is proposed or accepted in place of this test ({label}). "
        "Withdraw it on the lot record before testing the requirement in the laboratory."
    )


# Test assignment and observations ----------------------------------------------------------


def _lineages(tests):
    """Ordered tests by original sample and test code, including repeats on replacement samples."""
    by_pk = {test.pk: test for test in tests}
    lineages = {}
    for test in tests:
        root = test
        while root.kind != AnalyticalTest.Kind.ORIGINAL:
            root = by_pk[root.parent_id]
        lineages.setdefault((root.sample_id, test.test_code), []).append(test)
    return lineages


def assign_tests(*, actor, sample, reason, supplementary=False):
    """Assign missing requirements of one sample, respecting its role on a marked lot."""
    return _assign_tests(actor=actor, reason=reason, sample=sample, supplementary=supplementary)


def assign_container_tests(*, actor, lot, expected_revision, reason):
    """Assign all missing marked tests together. Keep any receipt refusals visible."""
    return _assign_tests(
        actor=actor, reason=reason, lot_id=lot.pk, expected_revision=expected_revision
    )


@transaction.atomic
def _assign_tests(
    *, actor, reason, lot_id=None, sample=None, expected_revision=None, supplementary=False
):
    require_role(actor, ANALYST)
    _require_reason(reason)
    _lock_test_writer(actor, ANALYST)
    if sample is not None:
        sample = Sample.objects.get(pk=sample.pk)
        lot_id = sample.lot_id
    # Tests before the lot, matching replacement and batch rejection. Read them again
    # after the lock, as a concurrent assignment may have added tests in the meantime.
    list(
        AnalyticalTest.objects.select_for_update(no_key=True)
        .filter(lot_id=lot_id)
        .order_by("pk")
        .values_list("pk", flat=True)
    )
    (lot,) = _lock_lots(lot_id)
    tests = list(AnalyticalTest.objects.filter(lot_id=lot.pk).order_by("pk"))
    tested = {test.sample_id for test in tests}
    if sample is not None:
        _raise(sample_refusal(sample, sample.pk in tested))
    elif type(expected_revision) is not int or expected_revision != lot.revision:
        raise ValidationError(STALE)
    validate_rules(lot.rules)
    require_additional_rules(lot)
    accepted, holds = resolve(lot)
    if not accepted and holds:
        # A new hold can supersede a marked assignment without losing its samples.
        # The lot's own reasons take precedence over a missing-sample message.
        return [], holds
    marked = {code for code, payload in accepted.items() if payload.get("per_container")}
    read = container_records([lot_id]).get(lot_id) if marked else None
    if marked and (not read or read.codes != marked):
        raise ValidationError("Individual container sampling evidence is unavailable.")
    if supplementary and (not read or sample.pk not in read.composites):
        raise ValidationError("Only a recorded composite can take a supplementary test.")
    if sample is None:
        if not read or not read.individuals:
            raise ValidationError(
                "Record individual container samples before assigning their tests."
            )
        targets = list(Sample.objects.filter(lot=lot, pk__in=read.individuals).order_by("pk"))
        refused = sample_refusals(lot, targets, tested)
    else:
        if read and sample.pk not in read.records:
            raise ValidationError(
                "Assign only to a recorded sample. A replacement answers through its original test."
            )
        targets = [sample]
        refused = {}
    lineages = _lineages(tests)
    relied = supplier_standing(lot)
    created = []
    for target in targets:
        if reason_held := refused.get(target.pk):
            holds.append(reason_held)
            continue
        for code, payload in accepted.items():
            if code in relied:
                continue
            if read:
                wants_marked = target.pk in read.individuals or supplementary
                if (code in marked) != wants_marked:
                    continue
                if code not in marked and any(
                    other != target.pk and existing == code for other, existing in lineages
                ):
                    continue  # one original unmarked lineage for this lot
            test = _assign_line(
                lot,
                target,
                code,
                payload,
                lineages.get((target.pk, code), []),
                actor,
                reason,
                supplementary,
            )
            if test is not None:
                created.append(test)
    if created:
        _bump(lot)
    return created, holds


def _assign_line(lot, sample, code, payload, lineage, actor, reason, supplementary):
    """An unchanged lineage carries over. A superseded one receives a revised test."""
    superseded = [t for t in lineage if t.state == AnalyticalTest.State.SUPERSEDED]
    if lineage and (
        not superseded
        or any(t.state in OPEN_STATES | {AnalyticalTest.State.REVIEWED} for t in lineage)
    ):
        # The lineage has a test in progress or reviewed, or was closed by an
        # investigation or a rejected batch, which decide what follows.
        return None
    parent = superseded[-1] if superseded else None
    test = AnalyticalTest.objects.create(
        lot=lot,
        sample_id=parent.sample_id if parent else sample.pk,
        test_code=code,
        requirement=payload,
        requirement_hash=canonical_hash(payload),
        kind=AnalyticalTest.Kind.REVISED if parent else AnalyticalTest.Kind.ORIGINAL,
        parent=parent,
        created_by=actor,
    )
    record_event(
        actor=actor,
        action="test.assigned",
        obj=test,
        after={
            "sample": test.sample_id,
            **({"supplementary_composite": True} if supplementary else {}),
            "test_code": code,
            "requirement": payload["source"],
            "requirement_hash": test.requirement_hash,
            **({"repeats": parent.pk} if parent else {}),
        },
        reason=reason,
    )
    return test


def pull_criteria_hash(accepted):
    """Token of the acceptance criteria a page showed for a pull's or a reassessment's tests:
    the payloads ``resolve_pull`` or ``resolve_reassessment`` returned, which name the
    specification and method versions."""
    return canonical_hash(accepted)


CRITERIA_CHANGED = (
    "The acceptance criteria in force changed since this page was opened. Review the "
    "criteria shown now before assigning the tests."
)


def _assign_detached(*, actor, field, subject, source, resolve, reason, criteria_hash):
    """Create the tests of a stability pull or a reassessment (``field`` names the column),
    one for each test its source requires now. See ``assign_pull_tests``."""
    # Quality chooses the tests of a complaint or return at opening. Recheck the purpose
    # and role under the lock, including for callers outside the form.
    additional = field == "reassessment" and bool(subject.event)
    require_role(actor, QUALITY if additional else ANALYST)
    _require_reason(reason)
    with transaction.atomic():
        # Same order as ``assign_tests``: the account, the subject's tests, then the subject.
        get_user_model().objects.select_for_update(no_key=True).get(pk=actor.pk)
        list(
            AnalyticalTest.objects.select_for_update(no_key=True)
            .filter(**{f"{field}_id": subject.pk})
            .order_by("pk")
            .values_list("pk", flat=True)
        )
        (locked,) = source().lock([subject.pk])
        if field == "reassessment" and bool(locked.event) != additional:
            raise ValidationError(STALE)
        require_role(actor, QUALITY if additional else ANALYST)
        # Read after the subject lock: tests another analyst assigned while this waited are
        # seen.
        existing = set(
            AnalyticalTest.objects.filter(**{f"{field}_id": locked.pk}).values_list(
                "test_code", flat=True
            )
        )
        accepted, holds = resolve(locked)
        if holds:
            raise ValidationError(holds)
        if pull_criteria_hash(accepted) != criteria_hash:
            raise ValidationError(CRITERIA_CHANGED)
        created = []
        for code, payload in accepted.items():
            if code in existing:
                continue  # its lineage decides what follows: review, rerun or investigation
            test = AnalyticalTest.objects.create(
                **{field: locked},
                test_code=code,
                requirement=payload,
                requirement_hash=canonical_hash(payload),
                created_by=actor,
            )
            created.append(test)
            record_event(
                actor=actor,
                action="test.assigned",
                obj=test,
                after={
                    field: locked.pk,
                    "test_code": code,
                    "requirement": payload["source"],
                    "requirement_hash": test.requirement_hash,
                },
                reason=reason,
            )
        if created:
            _bump(locked)
        return created


def assign_pull_tests(*, actor, pull, reason, criteria_hash):
    """Create the tests of a stability pull: one for each test of its time point, under the
    acceptance criteria of the protocol as they are in force now. Returns the tests created.

    ``criteria_hash`` is ``pull_criteria_hash`` of the criteria the analyst was shown; the
    criteria are read again under the pull lock and a difference is refused, so nothing
    approved in between is frozen unseen. All or nothing: when a test of the time point
    cannot be resolved nothing is assigned and the reasons are raised. The tests belong to
    the pull and name no lot.
    """
    return _assign_detached(
        actor=actor,
        field="pull",
        subject=pull,
        source=stability_pulls,
        resolve=resolve_pull,
        reason=reason,
        criteria_hash=criteria_hash,
    )


def assign_reassessment_tests(*, actor, reassessment, reason, criteria_hash):
    """Create the tests of a reassessment of a released lot: one for each required test of
    the specifications in force for the lot's material, stage and scopes, frozen now, as for a
    pull (``assign_pull_tests``). The tests belong to the reassessment and name no lot."""
    return _assign_detached(
        actor=actor,
        field="reassessment",
        subject=reassessment,
        source=reassessments,
        resolve=resolve_reassessment,
        reason=reason,
        criteria_hash=criteria_hash,
    )


def assign_cleaning_tests(*, actor, sample, reason):
    """Create the tests of a sample taken after cleaning: one for each residue of its location,
    under the method version and limit of the approved plan version it was taken under. The
    cleaning module calls it in the transaction that logs the sample, holding its verification
    locked, so nothing else is assigned to the sample. All or nothing: a residue that cannot be
    resolved (its method version no longer in force) assigns nothing and raises the reasons.
    The tests belong to the sample and name no lot."""
    require_role(actor, ANALYST)
    _require_reason(reason)
    with transaction.atomic():
        accepted, holds = resolve_cleaning_sample(sample)
        if holds:
            raise ValidationError(holds)
        if not accepted:
            raise ValidationError("The location has no residue to test.")
        created = []
        for code, payload in accepted.items():
            test = AnalyticalTest.objects.create(
                cleaning_sample=sample,
                test_code=code,
                requirement=payload,
                requirement_hash=canonical_hash(payload),
                created_by=actor,
            )
            created.append(test)
            record_event(
                actor=actor,
                action="test.assigned",
                obj=test,
                after={
                    "cleaning_sample": sample.pk,
                    "test_code": code,
                    "requirement": payload["source"],
                    "requirement_hash": test.requirement_hash,
                },
                reason=reason,
            )
        return created


def _reading(spec, value, qualifier, outcome, observed_text):
    """Validate a reading against the frozen requirement; return (reading, text as recorded)."""
    reading = Reading(value=value, qualifier=qualifier or "", outcome=outcome or "")
    spec.check_reading(reading)
    if spec.is_qualitative:
        if not (observed_text or "").strip():
            raise ValidationError(
                "Describe what was observed; the outcome alone is not a complete record."
            )
        return reading, dict(spec.outcomes)[reading.outcome]
    # As written, never in exponent form (0.0000001, not 1E-7).
    return reading, f"{reading.qualifier}{format(value, 'f')}"


PLATES_ONLY = (
    "This result is counted on plates: record the plates as they go into the incubator, then "
    "read them. Correct a count by correcting the plates' colonies."
)
TUBES_ONLY = (
    "This result is a most probable number: record the tubes as they go into the incubator, "
    "then read them. Correct a count by correcting the positive tubes."
)


def counted_only(spec):
    """Why a result of this requirement is not entered: it is counted on plates or in tubes."""
    return TUBES_ONLY if spec.plate_count.mpn else PLATES_ONLY


def _entry(spec, *, value, qualifier, outcome, observed_text, inputs):
    """Observation fields for an entered or a calculated result, validated against the spec."""
    if spec.plate_count is not None:
        raise ValidationError(counted_only(spec))
    calculation = spec.calculation
    if calculation is None:
        if inputs:
            raise ValidationError("This method has no calculation; enter the observed value.")
        reading, text = _reading(spec, value, qualifier, outcome, observed_text)
        return {
            "value": reading.value,
            "qualifier": reading.qualifier,
            "outcome": reading.outcome,
            "value_text": text,
            "observed_text": observed_text,
            "inputs": [],
            "calculation": {},
        }
    if value is not None or qualifier or outcome:
        raise ValidationError(
            "This result is calculated from its inputs; enter the inputs, not the value. "
            "A calculated result cannot be reported as less than a value."
        )
    number, entered = calculation.compute(inputs)
    spec.check_reading(Reading(value=number))
    return {
        "value": number,
        "qualifier": "",
        "outcome": "",
        "value_text": format(number, "f"),
        "observed_text": "",
        "inputs": entered,
        "calculation": calculation.record(spec.method),
    }


def _check_sample_count(spec, number, fields):
    """Refuse the count of sample ``number`` of a sampling plan that the plan cannot judge: more
    nonconforming units than the sample holds, or a sample the plan does not inspect."""
    if not (spec.is_staged and spec.stages.by_count):
        return
    try:
        spec.stages.check_count(number, fields["value"])
    except stage_tests.StageTableError as exc:
        raise ValidationError(str(exc)) from exc


def _recheck_calculations(spec, observations, refusal):
    """Recompute every calculated observation from its stored inputs with the frozen formula."""
    calculation = spec.calculation
    for observation in observations:
        if observation.is_plate_count:
            continue  # recalculated from its plates (``plates.recheck``)
        if calculation is None and not observation.is_calculated:
            continue
        try:
            if calculation is None or observation.calculation != calculation.record(spec.method):
                raise ValidationError("The calculation applied differs from the frozen method.")
            number, _ = calculation.compute({i["code"]: i["value"] for i in observation.inputs})
        except (ValidationError, KeyError, TypeError) as exc:
            raise ValidationError(refusal) from exc
        if number != observation.value or format(number, "f") != observation.value_text:
            raise ValidationError(refusal)


def _recheck_imports(test, observations, refusal):
    """Read each stored export again; refuse when an imported replicate differs from it."""
    from .imports import recheck_imports

    recheck_imports(test, observations, refusal)


def _recheck_readings(test, observations, refusal):
    """Read each recorded instrument reading again; refuse when it no longer agrees."""
    from .readings import recheck

    recheck(test, observations, refusal)


def _claim_readings(desk, *, actor, test, readings, fields, equipment_ids):
    """Lock and check the instrument readings an entry records (``readings``: target -> id)."""
    from .readings import VALUE, claim

    if not readings:
        return []
    entered = {i["code"]: i["value"] for i in fields["inputs"]} or {VALUE: fields["value_text"]}
    return claim(
        desk,
        actor=actor,
        test=test,
        readings=readings,
        entered=entered,
        equipment_ids=equipment_ids,
    )


def _link_readings(claimed, observation):
    from .readings import evidence, link

    link(claimed, observation)
    return {"readings": evidence(claimed)} if claimed else {}


def _bench_observations(observations):
    """Observations made at this bench. A value reported by a contract laboratory is entered as
    reported and has no stored inputs to recalculate from."""
    return [o for o in observations if o.contract is None]


def _reading_record(observation):
    """The reading as recorded, for audit events."""
    return {
        "value": observation.value_text,
        "qualifier": observation.qualifier,
        "outcome": observation.outcome,
        "observed": observation.observed_text,
        "inputs": observation.inputs,
        "calculation": observation.calculation,
    }


def _resource_ids(ids, label):
    try:
        return sorted({int(i) for i in ids or ()})
    except (TypeError, ValueError) as exc:
        raise ValidationError(f"Unknown {label} selected.") from exc


def _with_bench(actor, work, refused="record_refusal"):
    """Run ``work(desk, attempt)`` in one transaction behind the configured bench.

    ``lock_actor`` is the first statement. The work fills ``attempt`` before calling the bench,
    so a WorkRefused rolls everything back and is then audited by the bench's ``refused`` method.
    """
    desk = bench()
    attempt = {}
    try:
        with transaction.atomic():
            desk.lock_actor(actor)
            # Account changes can commit while an analyst waits for this lock.
            require_role(actor, ANALYST)
            return work(desk, attempt)
    except WorkRefused as exc:
        if attempt:
            getattr(desk, refused)(actor=actor, refusals=exc.refusals, **attempt)
        raise


def _authorize(
    desk,
    attempt,
    *,
    actor,
    method,
    test_code,
    context,
    equipment_ids,
    reagent_ids,
    reason,
    resources=True,
):
    """Refuse missing required resources, then ask the bench; return the frozen evidence.

    ``resources=False`` is work that uses no instrument or lot of its own, such as reading plates
    whose incubator and lots were checked when they went in: the bench then checks the analyst's
    qualification only (no method version is named, so no suitable-resource line applies)."""
    errors = {}
    if not resources and (equipment_ids or reagent_ids):
        raise ValidationError("This work records no instrument or lot of its own.")
    if resources and method.requires_equipment and not equipment_ids:
        errors["equipment_ids"] = (
            f"Method {method.code} requires at least one instrument; select the equipment used."
        )
    if resources and method.requires_reagent and not reagent_ids:
        errors["reagent_ids"] = (
            f"Method {method.code} requires at least one reagent or standard lot; select the "
            "lots used."
        )
    if errors:
        raise ValidationError(errors)
    context_type, context_id = context
    attempt.update(
        method_code=method.code,
        test_code=test_code,
        context_type=context_type,
        context_id=context_id,
        reason=reason,
    )
    evidence = desk.authorize(
        actor=actor,
        method_code=method.code,
        method_revision=method.revision if resources else None,
        test_code=test_code,
        context_type=context_type,
        context_id=context_id,
        equipment_ids=equipment_ids,
        reagent_ids=reagent_ids,
        reason=reason,
    )
    if not isinstance(evidence, dict):
        raise ValidationError("Bench evidence is missing.")
    if CONTRACT in evidence:
        # Only record_contract_result marks an observation as reported by a contract laboratory;
        # that mark waives this laboratory's batch QC and recalculation.
        raise ValidationError("Bench evidence cannot name a contract laboratory.")
    json.dumps(evidence)  # must be storable as frozen evidence
    return evidence


def record_observation(
    *,
    actor,
    test,
    raw_reference,
    value=None,
    qualifier="",
    outcome="",
    observed_text="",
    inputs=None,
    equipment_ids=(),
    reagent_ids=(),
    reason="",
    readings=None,
    expected_revision=None,
    worksheet=None,
):
    """Record the next replicate: a number (optionally reported as less than it), an outcome,
    or, when the method has a calculation, the inputs the value is calculated from.

    ``readings`` maps a value (``value`` or an input code) to the instrument reading it was read
    from (``analytical.readings``); every other value was typed. A reviewed worksheet
    can identify the preparation for one manual observation, never its value."""
    require_role(actor, ANALYST)
    if not raw_reference.strip():
        raise ValidationError("Record where the original observation is kept.")
    equipment_ids = _resource_ids(equipment_ids, "equipment")
    reagent_ids = _resource_ids(reagent_ids, "reagent or standard lot")

    def work(desk, attempt):
        if worksheet is None:
            locked = AnalyticalTest.objects.select_for_update().get(pk=test.pk)
        else:
            from worksheets import readings as worksheet_readings

            if readings or qualifier or inputs or outcome or observed_text:
                raise ValidationError(worksheet_readings.MANUAL)
            sheet, locked = worksheet_readings.locked(
                actor=actor,
                test_id=test.pk,
                reference=worksheet,
                equipment_ids=equipment_ids,
                reagent_ids=reagent_ids,
            )
        subjects = _lock_subjects(locked)
        if locked.state != AnalyticalTest.State.OPEN:
            raise ValidationError("This test is not accepting observations.")
        _raise(supplier_refusal(locked))
        spec = locked.spec
        # Two entries opened together must not move a reading to a different unit or group.
        # Check the form revision (or the caller's test revision) under the unit assignment lock.
        if spec.unit_plan or spec.stages == stage_tests.TEST_B_TABLE:
            _check_revision(
                locked, test.revision if expected_revision is None else expected_revision
            )
        if locked.contract_source() is not None:
            raise ValidationError(REPORTED)
        if spec.method.requires_batch and locked.batch_id is None:
            raise ValidationError("Assign this test to a QC batch before recording results.")
        current = list(locked.current_observations())
        count = len(current)
        if count >= spec.most_units:
            raise ValidationError(all_recorded(spec))
        _raise(stage_decided_refusal(spec, current))
        _raise(mass_variation.recording_refusal(locked, current))
        fields = _entry(
            spec,
            value=value,
            qualifier=qualifier,
            outcome=outcome,
            observed_text=observed_text,
            inputs=inputs,
        )
        _check_sample_count(spec, count + 1, fields)
        eligibility = _authorize(
            desk,
            attempt,
            actor=actor,
            method=spec.method,
            test_code=locked.test_code,
            context=("analytical.analyticaltest", locked.pk),
            equipment_ids=equipment_ids,
            reagent_ids=reagent_ids,
            reason=reason or f"Replicate {count + 1} of {locked.label} {locked.test_code}",
        )
        claimed = _claim_readings(
            desk,
            actor=actor,
            test=locked,
            readings=readings,
            fields=fields,
            equipment_ids=equipment_ids,
        )
        observation = Observation(
            test=locked,
            replicate=count + 1,
            unit=spec.reading_unit,
            raw_reference=raw_reference,
            reason=reason,
            eligibility=eligibility,
            recorded_by=actor,
            **fields,
        )
        observation.full_clean()
        observation.save()
        read = _link_readings(claimed, observation)
        _touch(locked)
        _bump(*subjects)
        if worksheet is not None:
            read["worksheet"] = {"id": sheet.pk, "revision": sheet.revision}
        record_event(
            actor=actor,
            action="observation.recorded",
            obj=locked,
            after={
                "observation": observation.pk,
                "replicate": observation.replicate,
                **_reading_record(observation),
                "unit": spec.reading_unit,
                "raw_reference": raw_reference,
                "eligibility": eligibility,
                **read,
            },
            reason=reason or "Observation recorded.",
        )
        if worksheet is not None:
            worksheet_readings.record_origin(sheet, observation)
        return observation

    return _with_bench(actor, work)


def correct_observation(
    *,
    actor,
    observation,
    raw_reference,
    reason,
    value=None,
    qualifier="",
    outcome="",
    observed_text="",
    inputs=None,
    equipment_ids=(),
    reagent_ids=(),
    readings=None,
):
    """Add a linked correction; the original row (and its inputs) is preserved and visible.
    ``readings`` as for ``record_observation``."""
    require_role(actor, ANALYST)
    _require_reason(reason)
    equipment_ids = _resource_ids(equipment_ids, "equipment")
    reagent_ids = _resource_ids(reagent_ids, "reagent or standard lot")

    def work(desk, attempt):
        test = AnalyticalTest.objects.select_for_update().get(pk=observation.test_id)
        subjects = _lock_subjects(test)
        if test.state != AnalyticalTest.State.OPEN:
            raise ValidationError(
                "Only open tests can be corrected. A reviewer must return a submitted test first."
            )
        original = Observation.objects.get(pk=observation.pk)
        if Observation.objects.filter(supersedes=original).exists():
            raise ValidationError("This observation has already been corrected.")
        if original.contract is not None:
            raise ValidationError(CONTRACT_REPLICATE)
        spec = test.spec
        fields = _entry(
            spec,
            value=value,
            qualifier=qualifier,
            outcome=outcome,
            observed_text=observed_text,
            inputs=inputs,
        )
        _check_sample_count(spec, original.replicate, fields)
        eligibility = _authorize(
            desk,
            attempt,
            actor=actor,
            method=spec.method,
            test_code=test.test_code,
            context=("analytical.analyticaltest", test.pk),
            equipment_ids=equipment_ids,
            reagent_ids=reagent_ids,
            reason=reason,
        )
        claimed = _claim_readings(
            desk,
            actor=actor,
            test=test,
            readings=readings,
            fields=fields,
            equipment_ids=equipment_ids,
        )
        correction = Observation(
            test=test,
            replicate=original.replicate,
            unit=original.unit,
            raw_reference=raw_reference,
            supersedes=original,
            reason=reason,
            eligibility=eligibility,
            recorded_by=actor,
            **fields,
        )
        correction.full_clean()
        correction.save()
        read = _link_readings(claimed, correction)
        # A count an isolate was picked from keeps a replicate that shows colonies.
        _raise(lot_isolates.correction_refusal(test))
        _touch(test)
        _bump(*subjects)
        record_event(
            actor=actor,
            action="observation.corrected",
            obj=test,
            before={
                "observation": original.pk,
                **_reading_record(original),
                "raw_reference": original.raw_reference,
            },
            after={
                "observation": correction.pk,
                **_reading_record(correction),
                "raw_reference": raw_reference,
                "eligibility": eligibility,
                **read,
            },
            reason=reason,
        )
        return correction

    return _with_bench(actor, work)


# Results reported by a contract laboratory ---------------------------------------------------

NOT_ACCEPTING = "This test is not accepting results."
ALL_RECORDED = "All replicates are recorded. Correct a value instead."
ALL_RECORDED_STAGES = (
    "Every unit of the acceptance table's stages is recorded. Correct a value instead."
)
ALL_RECORDED_PLAN = "Every sample of the sampling plan is recorded. Correct a count instead."


def all_recorded(spec):
    """Why no further replicate is recorded once the test holds as many as it can."""
    if spec.unit_plan:
        return "All sample units are recorded. Correct a result instead."
    if spec.is_staged and spec.stages.by_count:
        return ALL_RECORDED_PLAN
    return ALL_RECORDED_STAGES if spec.is_staged else ALL_RECORDED


def stage_decided_refusal(spec, current):
    """Why no further unit is recorded on a test judged in stages, or None: its table decided it
    before the last stage, because the units of a stage leave no later stage open (a table of
    units that conform, such as three of the first six units of a disintegration test). Shared
    by the page and the locked service."""
    if not spec.is_staged:
        return None
    try:
        progress = spec.progress([o.reading for o in current])
    except stage_tests.StageTableError:
        return None
    if progress.complete and not progress.optional and progress.reached < len(spec.stages.stages):
        if spec.stages.by_count:
            verdict = "accepts" if progress.conforms else "rejects"
            return (
                f"Sample {progress.reached} of the sampling plan {verdict}: no further sample is "
                "inspected. Submit the result; correct a count only if it was recorded wrongly."
            )
        return (
            f"The acceptance table decided this test at stage {progress.reached}: no later stage "
            "can be met. Submit the result; correct a value only if it was recorded wrongly."
        )
    return None


MASS_VARIATION_CONTRACT = (
    "Mass variation is judged here from each unit's mass and the reviewed assay result A. "
    "A contract laboratory report needs one reviewed, conforming assay result that counts "
    "for the same material."
)
IN_BATCH = (
    "This test is in a QC batch of this laboratory. It is tested here; a contract laboratory's "
    "result cannot be recorded on it."
)
OWN_OBSERVATIONS = (
    "This test holds observations made in this laboratory. A test is tested here or reported "
    "by a contract laboratory, never both."
)
REPORTED = (
    "This test holds a result reported by a contract laboratory. It takes no observation made "
    "in this laboratory; correct the contract laboratory result instead."
)
OWN_PLATES = (
    "This test holds plates or tubes incubated in this laboratory. A test is tested here or "
    "reported by a contract laboratory, never both."
)
CONTRACT_REPLICATE = (
    "This replicate was reported by a contract laboratory. Correct the contract laboratory "
    "result as a whole."
)
# One replicate as the report states it. Every key is required; nothing is defaulted.
CONTRACT_READING = ("value", "qualifier", "outcome", "observed_text")
REPORT_NUMBER_LENGTH = 120


def stage_siblings(test):
    """The other tests judged in stages on the same dosage units as ``test``: tests of the same
    sample (or stability pull or reassessment), frozen to the same method version, in the same
    investigation (none for the lot's own tests), that still count. The time points of an
    extended-release test, and the acid and buffer stages of a delayed-release one, are separate
    lines of the specification tested on the same units. A table of the acceptance value or of
    units that conform is judged on its own and has none."""
    spec = test.spec
    if not spec.is_staged or not spec.stages.couples:
        return []
    method = (spec.method.code, spec.method.revision)
    candidates = (
        AnalyticalTest.objects.filter(
            lot_id=test.lot_id,
            sample_id=test.sample_id,
            pull_id=test.pull_id,
            reassessment_id=test.reassessment_id,
            cleaning_sample_id=test.cleaning_sample_id,
            investigation_id=test.investigation_id,
            state__in=COUNTING_STATES,
        )
        .exclude(pk=test.pk)
        .order_by("pk")
    )
    siblings = []
    for other in candidates:
        other_spec = other.spec
        if (
            other_spec.is_staged
            and other_spec.stages.couples
            and (other_spec.method.code, other_spec.method.revision) == method
        ):
            siblings.append(other)
    return siblings


def stage_refusal(test, current=None):
    """Why a test judged in stages cannot be submitted or reviewed yet because of another test
    of the same dosage units (``stage_siblings``), or None. The stages apply to every time point
    of the same units together: each is judged on as many units as the others have recorded
    and as the stage any of them reached asks for. A sibling already reviewed is final and is
    not waited for."""
    if not test.spec.is_staged:
        return None
    current = list(test.current_observations()) if current is None else current
    count = len(current)
    for other in stage_siblings(test):
        other_current = list(other.current_observations())
        recorded = len(other_current)
        if recorded < count and other.state != AnalyticalTest.State.REVIEWED:
            returned = " (return it first)" if other.state == AnalyticalTest.State.SUBMITTED else ""
            # A contract laboratory's result gains units only by a correction of the whole.
            what = (
                f"correct its contract laboratory result to state its units up to {count}"
                if reported_source(other_current) is not None
                else f"record its units up to {count}"
            )
            return (
                f"{other.label} {other.test_code}, tested on the same dosage units, has "
                f"{recorded} units recorded, fewer than the {count} of this test. The stages apply "
                f"to every time point of the same units together: {what}{returned}."
            )
        due = other.units_due(other_current)
        if due > count:
            # At review the test is submitted: it is returned before its units change.
            returned = " (return it first)" if test.state == AnalyticalTest.State.SUBMITTED else ""
            what = (
                f"correct the contract laboratory result of this test to state its units up to "
                f"{due}"
                if reported_source(current) is not None
                else f"record the units of this test up to {due}"
            )
            return (
                f"{other.label} {other.test_code}, tested on the same dosage units, goes on to "
                f"{due} units. The stages apply to every time point of the same units together: "
                f"{what}{returned}."
            )
    return None


def contract_entry(test, current=None):
    """(Reviewed assay for a mass report, reason entry is unavailable). A correction
    may replace the report, so check the assay that counts now even if the original named
    another. The service reads it under the same subject lock as submission."""
    if test.state != AnalyticalTest.State.OPEN:
        return None, NOT_ACCEPTING
    if test.batch_id is not None:
        return None, IN_BATCH
    current = list(test.current_observations()) if current is None else current
    if current and reported_source(current) is None:
        return None, OWN_OBSERVATIONS
    if test.plate_sets.exists():
        return None, OWN_PLATES
    if test.spec.is_mass_variation:
        source, _ = mass_variation.assay_source(test)
        if source is None:
            return None, MASS_VARIATION_CONTRACT
        return mass_variation.frozen(source), None
    return None, None


def contract_refusal(test, current=None):
    """Why a contract laboratory's result cannot be recorded or corrected here, or None."""
    return contract_entry(test, current)[1]


def fewer_units(spec, recorded):
    """Why a correction of a contract laboratory's result of a test judged in stages cannot state
    fewer units than are recorded."""
    what = "samples" if spec.stages.by_count else "units"
    return (
        f"The result holds {recorded} {what}. A correction states each of them again and may add "
        f"the {what} of a later stage the report reached; {what} recorded are never removed. A "
        "report that states fewer is recorded on a repeat of the test, once quality has recorded "
        "that this one cannot be completed."
    )


def contract_units_text(spec, recorded=0, time_points=False):
    """What a contract laboratory's report of a test judged in stages is recorded with, for the
    page that records it. ``time_points``: other time points are tested on the same units
    (``stage_siblings``)."""
    totals = contract_stage_totals(spec)
    if spec.stages.by_count:
        text = (
            f"The count found in each sample the report inspected, {_in_words(totals)} "
            f"sample{'s' if totals[-1] != 1 else ''}: a further sample only where the one before "
            "neither accepts nor rejects."
        )
    else:
        text = (
            f"Every unit of each stage the report reached, {_in_words(totals)} units in all: the "
            "units of a further stage only where the stage before is not met"
            + (
                ", or where another time point tested on the same units needs them."
                if time_points
                else "."
            )
        )
    if recorded:
        what = "samples" if spec.stages.by_count else "units"
        text += f" The correction states the {recorded} {what} recorded"
        # Every unit of the last stage recorded: nothing can be added.
        text += " and may add more." if recorded < totals[-1] else "."
    return text


def contract_unit_label(spec, number):
    """How a contract laboratory's reported replicate is named: a replicate, a unit of a test
    judged in stages, or a sample of a plan of sampling by attributes."""
    if spec.is_staged and spec.stages.by_count:
        return f"Sample {number}"
    return f"Unit {number}" if spec.is_staged or spec.unit_plan else f"Replicate {number}"


def contract_stage_totals(spec):
    """The numbers of units a contract laboratory's report of a test judged in stages can state:
    the units by the end of each stage, or for a plan of sampling by attributes the samples."""
    if spec.stages.by_count:
        return tuple(range(1, len(spec.stages.stages) + 1))
    return spec.stages.totals


def _in_words(numbers):
    numbers = [str(n) for n in numbers]
    return numbers[0] if len(numbers) == 1 else f"{', '.join(numbers[:-1])} or {numbers[-1]}"


def contract_stage_refusal(spec, readings, recorded=0, time_points=False):
    """Why the units a contract laboratory's report states cannot be recorded as its result of a
    test judged in stages, or None. The report is complete: it states every unit of each stage
    it reached, and the acceptance table decides the test with them (a stage met, the last
    stage, or a stage that leaves no later one open), as the units recorded here would. A report
    states no units past a stage that decided the test, nor past a stage met, except where other
    time points of a dissolution test are tested on the same dosage units (``time_points``, from
    ``stage_siblings``), one of which may need them; the stages then apply to all of them
    together when the result is submitted (``stage_refusal``). A correction that states no more
    units than the ``recorded`` ones is judged on all of them, as a correction of units recorded
    here is."""
    plan = spec.stages.by_count
    totals = contract_stage_totals(spec)
    count = len(readings)
    if count not in totals:
        if plan:
            return (
                f"Enter the count of each sample the report inspected: {_in_words(totals)} "
                f"sample{'s' if totals[-1] != 1 else ''}."
            )
        return f"Enter every unit of each stage the report reached: {_in_words(totals)} units."
    try:
        for total in totals:
            if total >= count or count <= recorded:
                break
            early = spec.progress(readings[:total])
            if not early.complete or (early.optional and time_points):
                continue
            if plan:
                verdict = "accepts" if early.conforms else "rejects"
                return (
                    f"Sample {early.reached} of the sampling plan {verdict}: the report cannot "
                    "state a further sample."
                )
            if early.optional:
                return (
                    f"Stage {early.reached} of the acceptance table is met with the first {total} "
                    "units: the report cannot state units of a later stage."
                )
            return (
                f"The acceptance table decided this test at stage {early.reached} with the first "
                f"{total} units: the report cannot state units of a later stage."
            )
        progress = spec.progress(readings)
    except stage_tests.StageTableError as exc:
        return str(exc)
    if progress.complete:
        return None
    if plan:
        return (
            f"Sample {count} of the sampling plan neither accepts nor rejects: enter the count "
            f"of sample {count + 1} the report states."
        )
    return (
        f"Stage {progress.reached - 1} of the acceptance table is not met with {count} units: "
        f"enter the units of stage {progress.reached}, {progress.due} in all, the report states."
    )


def _contract_readings(spec, readings, recorded=0, time_points=False):
    """Observation fields for each replicate a report states, checked against the requirement.

    The value is entered as reported, also when the method has a calculation: the inputs stay in
    the contract laboratory's own records. A test judged in stages takes every unit of each stage
    the report reached (``contract_stage_refusal``).
    """
    if not isinstance(readings, (list, tuple)):
        raise ValidationError("The contract laboratory result is incomplete.")
    if not spec.is_staged and len(readings) != spec.replicates:
        if spec.unit_plan:
            raise ValidationError(f"Enter all {spec.replicates} sample-unit results.")
        raise ValidationError(
            f"Enter the {spec.replicates} replicate result{'s' if spec.replicates != 1 else ''} "
            "the report states."
        )
    if spec.is_staged and len(readings) not in contract_stage_totals(spec):
        # The count alone is refused before any value is read.
        _raise(contract_stage_refusal(spec, readings))
    fields = []
    for number, item in enumerate(readings, start=1):
        if not isinstance(item, dict) or set(item) != set(CONTRACT_READING):
            raise ValidationError("The contract laboratory result is incomplete.")
        value = item["value"]
        try:
            if value is not None and not isinstance(value, Decimal):
                raise ValidationError("Enter the result as an exact decimal number.")
            if spec.is_qualitative and not (item["observed_text"] or "").strip():
                raise ValidationError("Enter the wording of the result on the report.")
            if not spec.is_qualitative and value is None:
                raise ValidationError("Enter the value the report states.")
            reading, text = _reading(
                spec, value, item["qualifier"], item["outcome"], item["observed_text"]
            )
            field = {
                "value": reading.value,
                "qualifier": reading.qualifier,
                "outcome": reading.outcome,
                "value_text": text,
                "observed_text": (item["observed_text"] or "").strip()
                if spec.is_qualitative
                else "",
                "inputs": [],
                "calculation": {},
            }
            _check_sample_count(spec, number, field)
        except ValidationError as exc:
            label = contract_unit_label(spec, number)
            raise ValidationError(
                [m if m.startswith(label) else f"{label}: {m}" for m in exc.messages]
            ) from exc
        fields.append(field)
    if spec.is_staged:
        stated = [_field_reading(f) for f in fields]
        _raise(contract_stage_refusal(spec, stated, recorded, time_points))
    return fields


def _field_reading(fields):
    return Reading(value=fields["value"], qualifier=fields["qualifier"], outcome=fields["outcome"])


def _contract_record(observations):
    """A contract laboratory result as audit evidence: what was reported, by whom and where."""
    first = observations[0]
    source = first.contract or {}
    return {
        "observations": [o.pk for o in observations],
        "replicates": [_reading_record(o) for o in observations],
        "raw_reference": first.raw_reference,
        "laboratory": source.get("laboratory", {}).get("code"),
        "report": source.get("report"),
        "approval": source.get("approval", {}).get("id"),
        **({"assay": source["assay"]} if "assay" in source else {}),
    }


def record_contract_result(
    *,
    actor,
    test,
    expected_revision,
    laboratory_id,
    report_number,
    report_date,
    raw_reference,
    readings,
    reported_assay=None,
    expected_assay_id=None,
    reason="",
):
    """Record what a contract laboratory's report states for a test: every replicate at once.

    The laboratory needs a signed approval for the test's method that covers the date of the
    report; the evidence relied on is frozen on each observation. A test that already holds a
    contract laboratory's result is corrected the same way: each replicate gets a linked row,
    the originals stay, and a reason is required. Adding units or relying on a different
    laboratory, report or reviewed assay is a new acceptance and needs an approval check.
    """
    require_role(actor, ANALYST)
    report_number = (report_number or "").strip()
    raw_reference = (raw_reference or "").strip()
    errors = {}
    if not report_number:
        errors["report_number"] = "Enter the number of the laboratory's report."
    elif len(report_number) > REPORT_NUMBER_LENGTH:
        errors["report_number"] = (
            f"The report number has at most {REPORT_NUMBER_LENGTH} characters."
        )
    if not raw_reference:
        errors["raw_reference"] = "Record where the laboratory's report is kept."
    if not isinstance(report_date, datetime.date) or isinstance(report_date, datetime.datetime):
        errors["report_date"] = "Enter the date of the report."
    elif report_date > timezone.localdate():
        errors["report_date"] = "The report cannot be dated in the future."
    if errors:
        raise ValidationError(errors)
    if isinstance(expected_revision, bool) or not isinstance(expected_revision, int):
        # The page always states the revision it showed; without one a stale entry could
        # replace a result recorded since.
        raise ValidationError(STALE)

    def work(desk, attempt):
        locked = AnalyticalTest.objects.select_for_update().get(pk=test.pk)
        _check_revision(locked, expected_revision)
        subjects = _lock_subjects(locked)
        current = list(locked.current_observations().order_by("replicate", "pk"))
        assay, refusal = contract_entry(locked, current)
        _raise(refusal or supplier_refusal(locked))
        spec = locked.spec
        if assay is not None:
            assay = mass_variation.report_assay(assay, expected_assay_id, reported_assay)
            spec = spec.with_assay(Decimal(assay["result"]["value"]))
        elif reported_assay is not None or expected_assay_id is not None:
            raise ValidationError("Only a report of mass variation takes an assay result.")
        if spec.is_staged and isinstance(readings, (list, tuple)) and len(readings) < len(current):
            # Each unit recorded stays in the record: a correction can only add the units of a
            # later stage the report reached.
            raise ValidationError(fewer_units(spec, len(current)))
        # Units past a stage met are stated only where another time point of the same dosage
        # units may need them.
        time_points = spec.is_staged and bool(stage_siblings(locked))
        fields = _contract_readings(spec, readings, len(current), time_points)
        if current:
            _require_reason(reason)
            if not spec.is_staged and len(current) != spec.replicates:
                raise ValidationError(NOT_ACCEPTING)

        report = {"number": report_number, "date": report_date.isoformat()}
        before = current[0].contract if current else None
        # More units or reliance on another assay need the approval checked again.
        same_report = (
            before is not None
            and before["laboratory"].get("id") == laboratory_id
            and before["report"] == report
            and (not assay or before.get("assay", {}).get("result") == assay["result"])
            and len(fields) <= len(current)
        )
        if same_report:
            # The same report of the same laboratory: the acceptance already made stands and
            # nothing new is relied on, so a transcription error can be corrected whatever has
            # happened to the approval since.
            evidence = before
            unchanged = (
                len(fields) == len(current)
                and before.get("assay") == assay
                and all(o.raw_reference == raw_reference for o in current)
                and all(
                    (o.value, o.qualifier, o.outcome, o.value_text, o.observed_text)
                    == (
                        new["value"],
                        new["qualifier"],
                        new["outcome"],
                        new["value_text"],
                        new["observed_text"],
                    )
                    for o, new in zip(current, fields, strict=False)
                )
            )
            if unchanged:
                raise ValidationError("The correction changes nothing.")
        else:
            # A first entry, another laboratory or another report: a new acceptance, checked
            # against the laboratory's approval for the method.
            context = ("analytical.analyticaltest", locked.pk)
            note = reason or f"Contract laboratory result for {locked.label} {locked.test_code}"
            attempt.update(
                method_code=spec.method.code,
                test_code=locked.test_code,
                context_type=context[0],
                context_id=context[1],
                laboratory_id=laboratory_id,
                report_number=report_number,
                report_date=report_date,
                reason=note,
            )
            evidence = desk.authorize_contract(
                actor=actor,
                laboratory_id=laboratory_id,
                method_code=spec.method.code,
                test_code=locked.test_code,
                context_type=context[0],
                context_id=context[1],
                report_number=report_number,
                report_date=report_date,
            )
            if contract_source({CONTRACT: evidence}) is None:
                raise ValidationError("Contract laboratory evidence is missing.")
            json.dumps(evidence)  # must be storable as frozen evidence
        if assay is not None:
            evidence = {**evidence, "assay": assay}
        observations = []
        for index, values in enumerate(fields):
            observation = Observation(
                test=locked,
                replicate=index + 1,
                unit=spec.reading_unit,
                raw_reference=raw_reference,
                # A correction of a test judged in stages may add the units of a later stage.
                supersedes=current[index] if index < len(current) else None,
                reason=reason,
                eligibility={CONTRACT: evidence},
                recorded_by=actor,
                **values,
            )
            observation.full_clean()
            observation.save()
            observations.append(observation)
        if current:
            _raise(lot_isolates.correction_refusal(locked))
        _touch(locked)
        _bump(*subjects)
        record_event(
            actor=actor,
            action="contract_result.corrected" if current else "contract_result.recorded",
            obj=locked,
            before=_contract_record(current) if current else None,
            after={
                **_contract_record(observations),
                "unit": spec.reading_unit,
                "contract": evidence,
            },
            reason=reason or "Contract laboratory result recorded.",
        )
        return observations

    return _with_bench(actor, work, refused="record_contract_refusal")


TRIGGER_LENGTH = Investigation._meta.get_field("trigger").max_length


def _oos_trigger(test, readings):
    """Why a submitted result opened an investigation, worded for its result type."""
    spec = test.judged_spec
    if spec.is_staged and spec.stages.by_count:
        progress = spec.progress(readings)
        # The sample that rejected, with the count found in every sample to it.
        number = progress.reached
        found = stage_tests.plain(sum((r.value for r in readings[:number]), Decimal(0)))
        inspected = spec.stages.inspected[number - 1]
        decided = spec.stages.stages[number - 1].criteria[0]
        text = (
            f"Out-of-specification {test.test_code}: sample {number} of the sampling plan "
            f"rejects, {found} {spec.stages.counted} found in the {inspected} units inspected "
            f"(accept with at most {decided.outside}, reject with {decided.reject} or more)"
        )
    elif spec.is_staged and spec.stages.by_outcome:
        progress = spec.progress(readings)
        last = progress.stages[progress.reached - 1]
        missed = "; ".join(text for text, held in last.criteria if held is False)
        deviating = sum(1 for r in readings if r.outcome != spec.expected_result)
        text = (
            f"Out-of-specification {test.test_code}: stage {last.number} of the acceptance "
            f"table not met ({missed}); {deviating} of {last.total} units do not conform"
        )
    elif spec.is_qualitative:
        text = (
            f"Out-of-specification {test.test_code}: observed {test.reportable_display}, "
            f"expected {spec.expected_label}"
        )
    elif any(r.qualifier == LESS_THAN for r in readings):
        text = (
            f"Out-of-specification {test.test_code}: {test.reportable_with_unit} cannot be "
            f"shown to meet {spec.acceptance}"
        )
    elif spec.is_staged:
        progress = spec.progress(readings)
        last = progress.stages[progress.reached - 1]
        missed = "; ".join(text for text, held in last.criteria if held is False)
        text = (
            f"Out-of-specification {test.test_code}: stage {last.number} of the acceptance "
            f"table not met ({missed}); {spec.stages.quantity} of {last.total} units "
            f"{test.reportable_with_unit}"
        )
    elif spec.is_guarded:
        # The result may lie inside the specification's limits, in the guard band of U. What
        # was not accepted is the reportable value or, when it is, a replicate the line judges.
        what = f"reportable {test.reportable_with_unit}"
        if test.reportable_value is not None and spec.conforms(test.reportable_value):
            failing = next(
                (o for o in test.current_observations() if not spec.conforms(o.reading)), None
            )
            if failing is not None:
                what = f"replicate {failing.replicate} {failing.value_text} {spec.unit}"
        lower, upper = spec.acceptance_limits
        accepted = decision_rules.accepted_text(
            lower, upper, spec.lower_inclusive, spec.upper_inclusive, spec.unit
        )
        rule = spec.decision
        # A guard band other than U, as briefly as the trigger's length allows.
        band = (
            ""
            if rule.band_is_u
            else f", w = {decision_rules.plain(rule.multiplier)} U"
            if rule.band == rule.multiplier * rule.uncertainty
            else f", w = {decision_rules.plain(rule.band)}"
        )
        text = (
            f"Out-of-specification {test.test_code}: {what} not accepted under guarded "
            f"acceptance, accepted {accepted} (U = {decision_rules.plain(rule.uncertainty)} "
            f"{spec.unit}, k = {decision_rules.plain(rule.coverage_factor)}{band})"
        )
    elif spec.is_non_binary:
        # Conformity is judged against the limits as stated; the statement says how far out. What
        # does not conform is the reportable value or, when it does, the replicate stated worst.
        what = f"reportable {test.reportable_with_unit}"
        statement = spec.statement(readings)
        if test.reportable_value is not None and spec.conforms(test.reportable_value):
            failing = max(
                (o for o in test.current_observations() if not spec.conforms(o.reading)),
                key=lambda o: decision_rules.ORDER.index(spec.stated(o.reading)),
                default=None,
            )
            if failing is not None:
                what = f"replicate {failing.replicate} {failing.value_text} {spec.unit}"
                statement = spec.stated(failing.reading)
        text = (
            f"Out-of-specification {test.test_code}: {what}, stated as a "
            f"{decision_rules.STATEMENTS[statement].lower()} under a non-binary decision rule "
            f"(guard band w = {decision_rules.plain(spec.decision.band)} {spec.unit})"
        )
    else:
        text = f"Out-of-specification {test.test_code}: reportable {test.reportable_with_unit}"
    return investigation_trigger(text)


def _open_investigation(*, actor, test, trigger):
    if test.lot_id and test.requirement.get("per_container"):
        read = container_records([test.lot_id]).get(test.lot_id)
        if read:
            root = _root_sample_id(test)
            if root in read.individuals:
                trigger = investigation_trigger(f"Container {read.individuals[root]} · {trigger}")
            elif root in read.composites:
                trigger = investigation_trigger(f"Composite {test.sample.reference} · {trigger}")
    investigation = Investigation.objects.create(
        lot_id=test.lot_id, test=test, trigger=trigger, opened_by=actor
    )
    record_event(
        actor=actor,
        action="investigation.opened",
        obj=investigation,
        after={"test": test.pk, "trigger": trigger},
        reason=trigger,
    )
    return investigation


def submit_test(*, actor, test, expected_revision, reason):
    """Freeze the calculation; an out-of-specification result opens an investigation and hold."""
    require_role(actor, ANALYST)
    _require_reason(reason)
    with transaction.atomic():
        _lock_test_writer(actor, ANALYST)
        batch_id = AnalyticalTest.objects.get(pk=test.pk).batch_id
        batch = QCBatch.objects.select_for_update().get(pk=batch_id) if batch_id else None
        test = AnalyticalTest.objects.select_for_update().get(pk=test.pk)
        _check_revision(test, expected_revision)
        subjects = _lock_subjects(test)
        if test.state != AnalyticalTest.State.OPEN or test.batch_id != batch_id:
            raise ValidationError("This test cannot be submitted.")
        spec = test.spec
        current = list(test.current_observations())
        _raise(_unit_refusal(spec, current))
        # A contract laboratory runs the method's QC itself; its report is the evidence and
        # the reviewer checks it there. A test reported by one is never in a batch here.
        reported = test.batch_id is None and reported_source(current) is not None
        if spec.method.requires_batch and not reported:
            if batch is None or batch.state != QCBatch.State.OPEN:
                raise ValidationError("An open QC batch is required.")
            status, _ = batch.qc_status()
            if status != "passed":
                raise ValidationError(f"Batch QC is {status}; tests cannot be submitted.")
        _recheck_calculations(
            spec,
            _bench_observations(current),
            "Calculated result changed; correct the observation before submitting.",
        )
        from .plates import recheck as recheck_plates  # plates imports this module

        recheck_plates(
            test,
            _bench_observations(current),
            (
                "A count no longer agrees with its tubes; correct the positive tubes before "
                "submitting."
            )
            if spec.plate_count is not None and spec.plate_count.mpn
            else (
                "A count no longer agrees with its plates; correct the colonies before submitting."
            ),
        )
        _recheck_imports(
            test,
            current,
            "An imported replicate no longer agrees with the file it was read from; correct "
            "it before submitting.",
        )
        _recheck_readings(
            test,
            current,
            "An instrument reading no longer agrees with what the device sent; correct the "
            "replicate before submitting.",
        )
        readings = [o.reading for o in current]
        assay = {}
        if spec.is_mass_variation:
            # The assay result A that counts now, read under the lock on the lot (or pull or
            # reassessment) that every change to it takes, and frozen with the result.
            assay, refusal = mass_variation.assay_for_units(test, current)
            _raise(refusal)
            spec = spec.with_assay(Decimal(assay["value"]))
            test.assay_result = assay
        test.mean_value, test.reportable_value, test.reportable_text, test.conforms = spec.evaluate(
            readings
        )
        # Another time point of the same units may ask for more units first (rolled back).
        _raise(stage_refusal(test, current))
        test.evaluated_at = timezone.now()
        test.submitted_by = actor
        test.state = AnalyticalTest.State.SUBMITTED
        _touch(test)
        _bump(*subjects)
        record_event(
            actor=actor,
            action="test.submitted",
            obj=test,
            after={
                "values": [o.value_text for o in current],
                "mean": None if test.mean_value is None else str(test.mean_value),
                "reportable": test.reportable_display,
                "conforms": test.conforms,
                "requirement_hash": test.requirement_hash,
                # Present only for mass variation: the assay result A it was judged with.
                **({"assay_result": assay} if assay else {}),
                # Present only under a non-binary decision rule: the statement of the result.
                **({"statement": spec.statement(readings)} if spec.is_non_binary else {}),
            },
            reason=reason,
        )
        investigation = None
        if not test.conforms and test.investigation_id is None:
            investigation = _open_investigation(
                actor=actor, test=test, trigger=_oos_trigger(test, readings)
            )
        return test, investigation


# Refusal predicates: shared by the locked service transitions (authoritative) and by the views,
# which call them before rendering an action or signing form so impossible actions show a reason
# instead of a PIN prompt. Each returns a user-facing reason, or None when the action may proceed.


def reviewer_check(actor, test, lock=False):
    """(evidence, refusal) of the reviewer qualification the test's method version asks for:
    the evidence to freeze on the test at review ({} where none is asked for, or no check is
    configured), or why ``actor`` may not review or return it. With ``lock`` the qualifications
    relied on are locked, so a revocation waits for the review or follows it."""
    check = reviewers()
    if check is None:
        return {}, None
    method = test.spec.method
    return check.check(
        actor=actor, method_code=method.code, method_revision=method.revision, lock=lock
    )


def reviewer_refusal(actor, test):
    return reviewer_check(actor, test)[1]


def reviewer_asked(test):
    """Whether the test's method version asks for a reviewer qualified to review it."""
    check = reviewers()
    if check is None:
        return False
    method = test.spec.method
    return check.asks(method_code=method.code, method_revision=method.revision)


def reviewer_evidence(test):
    """The reviewer's qualification frozen on the reviewed test, as {"label", "href"}, or
    None."""
    check = reviewers()
    return check.describe(test.review_evidence) if check and test.review_evidence else None


def return_state_refusal(actor, test):
    if test.state != AnalyticalTest.State.SUBMITTED:
        return "Only submitted tests can be returned."
    if actor.pk in _test_authors(test):
        return "You cannot review your own test."
    if not test.conforms:
        return (
            "Out-of-specification results cannot be returned for correction; "
            "the investigation decides whether the result is invalid."
        )
    return None


def return_refusal(actor, test):
    return return_state_refusal(actor, test) or reviewer_refusal(actor, test)


def review_state_refusal(actor, test):
    """Why ``actor`` may not review the test now, or None. Every lot its result rests on is
    checked again for the day it was used (``analytical.lots``); the signed review locks those
    lots before it asks."""
    if test.state != AnalyticalTest.State.SUBMITTED:
        return "This test is not awaiting review."
    if actor.pk in _test_authors(test):
        return "You cannot review your own test."
    if test.spec.unit_plan and (refusal := _unit_refusal(test.spec, test.current_observations())):
        return refusal
    if refusal := stage_refusal(test):
        return refusal
    if refusal := mass_variation.review_refusal(test):
        return refusal
    from .holding import review_refusal as holding_refusal  # holding imports this module

    if refusal := holding_refusal(test):
        return refusal
    if test.batch_id:
        batch = QCBatch.objects.get(pk=test.batch_id)
        if batch.state != QCBatch.State.OPEN or batch.qc_status()[0] != "passed":
            return "Batch QC no longer passes; this test cannot be reviewed."
    return reagent_lots.review_refusal(test, reagent_lots.findings([test]).get(test.pk, []))


def review_refusal(actor, test):
    return review_state_refusal(actor, test) or reviewer_refusal(actor, test)


def _locked_reviewer_evidence(actor, test):
    """The reviewer check under lock, inside the transition; raises its refusal."""
    evidence, refusal = reviewer_check(actor, test, lock=True)
    _raise(refusal)
    return evidence


def results_submitted(batch):
    """True once a test of the batch has been submitted: the batch's QC is then fixed and it
    takes no more tests. A test superseded before it was ever submitted does not count; one
    superseded after submission does, because its result relied on the QC as it stood. A test
    recorded as not completed was never submitted."""
    return (
        batch.tests.exclude(state=AnalyticalTest.State.OPEN)
        .exclude(
            state__in=[AnalyticalTest.State.SUPERSEDED, AnalyticalTest.State.NOT_COMPLETED],
            evaluated_at__isnull=True,
        )
        .exists()
    )


def batch_join_refusal(batch):
    """Batch-side preconditions for adding a test: open and no results submitted yet."""
    if batch.state != QCBatch.State.OPEN:
        return "Only open tests can join an open batch."
    if results_submitted(batch):
        return "This batch already has submitted results; start a new batch."
    return None


def batching_refusal(test):
    """Test-side preconditions for joining a QC batch (batch-side checks stay in the service)."""
    if test.state != AnalyticalTest.State.OPEN:
        return "Only open tests can join an open batch."
    if test.batch_id is not None or test.observations.exists():
        return "This test already has a batch or recorded observations."
    return None


def return_test(*, actor, test, expected_revision, reason):
    """Reviewer sends a conforming submission back for correction; OOS results cannot return."""
    require_role(actor, REVIEWER)
    _require_reason(reason)
    with transaction.atomic():
        _lock_test_writer(actor, REVIEWER)
        test = AnalyticalTest.objects.select_for_update().get(pk=test.pk)
        _check_revision(test, expected_revision)
        subjects = _lock_subjects(test)
        _raise(return_state_refusal(actor, test))
        reviewer = _locked_reviewer_evidence(actor, test)
        before = {
            "mean": None if test.mean_value is None else str(test.mean_value),
            "reportable": test.reportable_display,
            **({"assay_result": test.assay_result} if test.assay_result else {}),
        }
        test.state = AnalyticalTest.State.OPEN
        test.mean_value = test.reportable_value = test.conforms = test.evaluated_at = None
        test.reportable_text = ""
        test.submitted_by = None
        test.assay_result = {}
        _touch(test)
        _bump(*subjects)
        record_event(
            actor=actor,
            action="test.returned",
            obj=test,
            before=before,
            # The reviewer's qualification relied on, where the method version asks for one.
            after={"reviewer": reviewer} if reviewer else None,
            reason=reason,
        )
        return test


def review_test(*, actor, pin, test, expected_revision, reason):
    """Sign the independent review of a submitted test. A review refused for the lots its
    result rests on is audited after the rollback (``test.review_refused``)."""

    def apply(locked):
        subjects = _lock_evidence(locked)
        # The lots are locked before the reviewer's qualifications, as an entry locks them
        # before the analyst's: a rejection signed meanwhile waits for this review, and the
        # refusal below reads them under these locks.
        found = reagent_lots.findings([locked], lock=True).get(locked.pk, [])
        refusal = review_state_refusal(actor, locked)
        if refusal and refusal == reagent_lots.review_refusal(locked, found):
            raise reagent_lots.Refused(refusal, found)
        _raise(refusal)
        locked.review_evidence = _locked_reviewer_evidence(actor, locked)
        # The review evaluates what was recorded against the requirement frozen on the test.
        # It does not need the lot's rule version to be in force still: that is checked when
        # tests are assigned and at disposition, so a version retired meanwhile strands
        # neither a result awaiting review nor the investigation of a failing one. A stability
        # pull is under no rule set: its criteria are those of its protocol.
        if locked.lot_id is not None:
            validate_approved_rules(subjects[0].rules)
        current = list(locked.current_observations())
        _recheck_calculations(
            locked.spec,
            _bench_observations(current),
            "Calculated result changed; return the test for resubmission.",
        )
        from .plates import recheck as recheck_plates  # plates imports this module

        recheck_plates(
            locked,
            _bench_observations(current),
            "A count no longer agrees with its tubes; return the test for resubmission."
            if locked.spec.plate_count is not None and locked.spec.plate_count.mpn
            else "A count no longer agrees with its plates; return the test for resubmission.",
        )
        _recheck_imports(
            locked,
            current,
            "An imported replicate no longer agrees with the file it was read from; return "
            "the test for correction.",
        )
        _recheck_readings(
            locked,
            current,
            "An instrument reading no longer agrees with what the device sent; return the test "
            "for correction.",
        )
        readings = [o.reading for o in current]
        # Mass variation is judged with the assay result A frozen at submission.
        _, reportable, text, conforms = locked.judged_spec.evaluate(readings)
        # Tests submitted before the reportable text was frozen carry none to compare.
        text_changed = bool(locked.reportable_text) and text != locked.reportable_text
        if reportable != locked.reportable_value or conforms != locked.conforms or text_changed:
            raise ValidationError("Calculated result changed; return the test for resubmission.")
        locked.state = AnalyticalTest.State.REVIEWED
        _bump(*subjects)

    try:
        return sign_transition(
            actor=actor,
            pin=pin,
            obj=test,
            expected_revision=expected_revision,
            meaning="reviewed",
            reason=reason,
            permission=REVIEWER,
            apply=apply,
        )
    except reagent_lots.Refused as refused:
        reagent_lots.record_refusal(actor, test, refused)
        raise


# A test that cannot be completed --------------------------------------------------------------

NOT_COMPLETED_SCHEMA = "oq.test-not-completed/1"
CAUSE = AnalyticalTest.NotCompletedCause
SAME, OTHER_SAMPLE = "same", "sample"
# What follows the record, decided by the test and never by the signer's choice alone.
REPEATED, UNDER_INVESTIGATION, OPENS_INVESTIGATION = "repeat", "investigation", "opens"
SELF_NOT_COMPLETED = (
    "You recorded or submitted data on this test, recorded QC of its batch or attached its raw "
    "data, or you produced the result its investigation is about or investigated it. Another "
    "quality person must record that it cannot be completed."
)


def corrections(test):
    """Each reading of the test that a correction replaced: what was recorded, what replaced it
    and why, and whether the replaced reading showed a failure. A test that is not submitted
    is reviewed by nobody, so whoever closes it sees these, and its record keeps them."""
    spec = test.spec
    replaced = test.observations.filter(correction__isnull=False).select_related("correction")
    return [
        {
            "replicate": o.replicate,
            "recorded": o.value_text,
            "corrected_to": o.correction.value_text,
            "reason": o.correction.reason,
            "outside_limits": spec.fails_alone(o.reading, o.replicate),
        }
        for o in replaced.order_by("replicate", "pk")
    ]


def outside_limits(test):
    """The current readings of a test that was not submitted that show a failure: each one that
    fails the frozen requirement on its own (``fails_alone``), all the units of a test judged in
    stages that no stage still open to them can accept (``cannot_conform``) or, when every
    replicate is recorded, all of them if the result submission would calculate fails. Batch
    rejection, lot rejection and the record that a test cannot be completed all judge unsubmitted
    readings with it. Mass variation is judged with the assay result A that counts now; without
    one its units are not judged."""
    spec = test.judged_spec
    current = list(test.current_observations())
    outside = [o.value_text for o in current if spec.fails_alone(o.reading, o.replicate)]
    if not outside and current and spec.cannot_conform([o.reading for o in current]):
        # Units judged in stages that no stage still open to them can accept.
        outside = [o.value_text for o in current]
    if not outside and current and spec.complete([o.reading for o in current]):
        try:
            conforms = spec.evaluate([o.reading for o in current])[3]
        except ValidationError:
            conforms = True  # cannot be calculated, so it could not be submitted either
        if not conforms:
            outside = [o.value_text for o in current]
    return outside + _plates_outside(test, spec)


def _plates_outside(test, spec):
    """Plates without a count that cannot be shown to meet the limits: plates found not
    countable whose least crowded plates already show more than the upper limit, and plates set
    aside unread once they could be read (what they showed is not on the record). Tubes of a
    most probable number that are all positive show more than the highest MPN with one tube
    negative: they are outside the limits when that reaches the upper limit."""
    if spec.plate_count is None:
        return []
    vessels = spec.plate_count.vessels
    tubes = spec.plate_count.mpn
    outside = []
    for plate_set in test.plate_sets.exclude(outcome__in=["", PlateSet.Outcome.READ]):
        if plate_set.outcome == PlateSet.Outcome.SET_ASIDE:
            opens = plate_set.started_at + datetime.timedelta(hours=spec.plate_count.min_hours)
            if plate_set.ended_at >= opens:
                outside.append(
                    f"{vessels} of replicate {plate_set.replicate}: set aside unread once they "
                    "could be read, not shown to meet the limits"
                )
            continue
        bound = plate_counts.lower_bound(
            spec.plate_count, plate_counts.from_data(plate_set.counted_dilutions)
        )
        upper = None if spec.upper is None else Fraction(spec.upper)
        if bound is None or upper is None:
            continue
        if tubes and bound >= upper:
            outside.append(
                f"tubes of replicate {plate_set.replicate}: every tube positive, more than "
                f"{format(mpn.two_figures(Decimal(bound.numerator) / bound.denominator), 'f')} "
                f"{spec.unit}, not countable"
            )
        elif not tubes and (bound > upper or (bound == upper and not spec.upper_inclusive)):
            outside.append(
                f"plates of replicate {plate_set.replicate}: at least {math.floor(bound)} "
                f"{spec.unit}, not countable"
            )
    return outside


def investigation_trigger(text):
    """An investigation's trigger, shortened to fit its field."""
    return text if len(text) <= TRIGGER_LENGTH else text[: TRIGGER_LENGTH - 1] + "…"


def not_completed_follow_up(test, outside=None):
    """What follows when the open test is recorded as not completed: the investigation it
    belongs to decides (an authorized retest or resample, or a rerun of one); readings outside
    the limits open an investigation, which decides; otherwise the test is repeated."""
    if test.investigation_id is not None:
        return UNDER_INVESTIGATION
    if outside is None:
        outside = outside_limits(test)
    return OPENS_INVESTIGATION if outside else REPEATED


def not_completed_refusal(actor, test):
    """Why ``actor`` cannot record now that this test cannot be completed, or None."""
    if test.state == AnalyticalTest.State.SUBMITTED:
        return (
            "This test awaits review: its result is reviewed or, when it conforms, returned "
            "for correction. Only an open test is recorded as not completed."
        )
    if test.state != AnalyticalTest.State.OPEN:
        return "Only an open test is recorded as not completed."
    if refusal := supplier_refusal(test):
        return refusal
    if incubating := list(
        test.plate_sets.filter(outcome=PlateSet.Outcome.INCUBATING).values_list(
            "replicate", flat=True
        )
    ):
        vessels = test.spec.plate_count.vessels if test.spec.plate_count else "plates"
        return (
            f"{vessels.capitalize()} of replicate "
            + ", ".join(str(n) for n in incubating)
            + " are still in the incubator. An analyst reads them or sets them aside first, so "
            "that what they show is on the record."
        )
    if actor.pk in not_completed_authors(test):
        return SELF_NOT_COMPLETED
    # An unfinished failure still needs an investigation. Never start a repeat
    # under a plan whose receipt needs reconciling.
    if (held := inspection_refusal(test)) and not_completed_follow_up(test) == REPEATED:
        return held
    return None


def not_completed_authors(test):
    """Who must not record that the test cannot be completed: its data authors and, for a test
    of an investigation, everyone who may not conclude that investigation (the data authors of
    the result investigated and the investigation's own authors)."""
    authors = _test_authors(test)
    if test.investigation_id is not None:
        investigation = Investigation.objects.filter(pk=test.investigation_id)
        authors |= investigation_author_ids(investigation)
        for investigated in (investigation.get().test, *investigation.get().tests.all()):
            authors |= _test_authors(investigated)
    return authors


def _root_sample_id(test):
    while test.kind != AnalyticalTest.Kind.ORIGINAL:
        test = AnalyticalTest.objects.get(pk=test.parent_id)
    return test.sample_id


def replacement_sample_ids(test):
    """A marked result can only follow its own container. A blend cannot replace it."""
    if not test.lot_id:
        return None
    read = container_records([test.lot_id]).get(test.lot_id)
    if not read:
        return set() if test.requirement.get("per_container") else None
    root = _root_sample_id(test)
    if test.requirement.get("per_container"):
        return {sample for sample, original in read.resamples.items() if original == root}
    return read.lot_samples | set(read.composites)


def repeat_samples(test):
    """The other samples of the test's lot that a repeat may be made on: a sample recorded
    after the test was assigned (by the server time of its ``sample.collected`` audit event,
    not the sampling time entered), holding no original test, whose every test answers for the
    same sample as this one, so that a new sample stands in for one sample of the lot, never
    for several, and a routine sample awaiting its own tests is never taken for one. Empty for
    a stability pull or a reassessment, which is repeated on the material taken for it."""
    if test.lot_id is None:
        return Sample.objects.none()
    lot_samples = [
        str(pk) for pk in Sample.objects.filter(lot_id=test.lot_id).values_list("pk", flat=True)
    ]
    recorded_after = AuditEvent.objects.filter(
        object_type="quality.sample",
        action="sample.collected",
        object_id__in=lot_samples,
        occurred_at__gt=test.created_at,
    ).values_list("object_id", flat=True)
    root = _root_sample_id(test)
    allowed = replacement_sample_ids(test)
    if allowed is not None:
        recorded_after = recorded_after.filter(object_id__in=[str(pk) for pk in allowed])
    tests = AnalyticalTest.objects.filter(lot_id=test.lot_id).exclude(sample_id=test.sample_id)
    blocked = set()
    tested = set()
    for other in tests.select_related("parent"):
        tested.add(other.sample_id)
        if other.kind == AnalyticalTest.Kind.ORIGINAL or _root_sample_id(other) != root:
            blocked.add(other.sample_id)
    # A sample whose receipt awaits assessment, was rejected, or is required and missing
    # takes no tests, a repeat included.
    blocked |= {
        sample.pk
        for sample in Sample.objects.filter(lot_id=test.lot_id).exclude(pk=test.sample_id)
        if sample_refusal(sample, sample.pk in tested)
    }
    return (
        Sample.objects.filter(lot_id=test.lot_id, pk__in=[int(pk) for pk in recorded_after])
        .exclude(pk=test.sample_id)
        .exclude(pk__in=blocked)
        .order_by("-pk")
    )


def record_not_completed(
    *, actor, pin, test, expected_revision, cause, reason, repeat="", sample=None
):
    """Quality signs that an open test cannot be completed, keeping everything it holds.

    The signer recorded none of its data. What follows depends on the test, not on a choice:
    a test of an investigation (an authorized retest or resample) is left to that
    investigation; a test holding current readings outside its limits opens an investigation
    on itself, so that they are investigated; any other test is repeated by a linked test of
    the kind ``repeat``, on the same sample or material (``repeat="same"``) or on another
    sample of the lot that stands in for this one (``repeat="sample"``). The record freezes
    the cause, the readings and what follows on the test, signed with the meaning
    ``not_completed``.
    """
    if cause not in CAUSE.values:
        raise ValidationError("Choose the cause.")
    held = {}

    def prepare():
        # An investigation is locked before its tests, as in every other transition.
        investigation_id = (
            AnalyticalTest.objects.filter(pk=test.pk).values_list("investigation_id", flat=True)
        ).get()
        if investigation_id is not None:
            held["investigation"] = Investigation.objects.select_for_update().get(
                pk=investigation_id
            )

    def apply(locked):
        subjects = _lock_evidence(locked)
        _raise(not_completed_refusal(actor, locked))
        if locked.investigation_id != getattr(held.get("investigation"), "pk", None):
            raise ValidationError(STALE)
        current = list(locked.current_observations())
        outside = outside_limits(locked)
        follow = not_completed_follow_up(locked, outside)
        investigation = held.get("investigation")
        child = None
        if follow != REPEATED:
            if repeat:
                raise ValidationError(
                    "This test is not repeated: the investigation decides what follows."
                )
        elif repeat == SAME:
            child = _repeat(actor, locked, locked.sample_id)
        elif repeat == OTHER_SAMPLE:
            if locked.lot_id is None:
                raise ValidationError(no_other_sample(locked))
            if sample is None or not repeat_samples(locked).filter(pk=sample.pk).exists():
                raise ValidationError(
                    "Choose a sample of this lot recorded after this test was assigned, that "
                    "holds no tests of its own and stands in for no other sample."
                )
            child = _repeat(actor, locked, sample.pk)
        else:
            raise ValidationError("Choose where the test is repeated.")
        if follow == UNDER_INVESTIGATION:
            if not investigation.is_open:
                raise ValidationError("This test's investigation is closed.")
            # A conclusion page opened before this record is stale.
            _touch(investigation)
        elif follow == OPENS_INVESTIGATION:
            investigation = _open_investigation(
                actor=actor,
                test=locked,
                trigger=investigation_trigger(
                    f"Out-of-limit {locked.test_code} values {', '.join(outside)} in a test "
                    "that could not be completed"
                ),
            )
        files = locked.raw_files.count()
        locked.state = AnalyticalTest.State.NOT_COMPLETED
        locked.not_completed_record = {
            "schema": NOT_COMPLETED_SCHEMA,
            "cause": cause,
            "recorded": [o.value_text for o in current],
            "outside_limits": outside,
            "corrections": corrections(locked),
            "raw_data_files": files,
            "batch": locked.batch.number if locked.batch_id else None,
            # Anything recorded on the test, corrected readings included: such a test used
            # an authorized retest even though it gave no result.
            "held_work": bool(files or locked.observations.exists() or locked.plate_sets.exists()),
            "follow_up": follow,
            "repeat": None
            if child is None
            else {"test": child.pk, "sample": child.sample.reference if child.sample_id else None},
            "investigation": None
            if investigation is None
            else {"id": investigation.pk, "label": investigation.label},
        }
        # Only a test that holds plates carries the key.
        if plates_held := [
            {
                "replicate": p.replicate,
                "outcome": p.outcome,
                "counts": p.counts,
                "note": p.note,
            }
            for p in locked.plate_sets.order_by("replicate")
        ]:
            locked.not_completed_record["plates"] = plates_held
        _bump(*subjects)

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=test,
        expected_revision=expected_revision,
        meaning="not_completed",
        reason=reason,
        permission=QUALITY,
        apply=apply,
        prepare=prepare,
    )


def _repeat(actor, test, sample_id):
    """The linked test that repeats ``test`` under the requirement frozen on it."""
    child = AnalyticalTest.objects.create(
        lot_id=test.lot_id,
        sample_id=sample_id if test.lot_id is not None else None,
        pull_id=test.pull_id,
        reassessment_id=test.reassessment_id,
        cleaning_sample_id=test.cleaning_sample_id,
        test_code=test.test_code,
        requirement=test.requirement,
        requirement_hash=test.requirement_hash,
        kind=AnalyticalTest.Kind.REPEAT,
        parent=test,
        created_by=actor,
    )
    record_event(
        actor=actor,
        action="test.assigned",
        obj=child,
        after={
            "sample": child.sample_id,
            "pull": child.pull_id,
            "reassessment": child.reassessment_id,
            "cleaning_sample": child.cleaning_sample_id,
            "test_code": child.test_code,
            "requirement_hash": child.requirement_hash,
            "repeats": test.pk,
        },
        reason=f"Repeat of {test.label}, which could not be completed",
    )
    return child


# QC batches ---------------------------------------------------------------------------------


NO_EARLIER_BATCH = (
    "No test in progress is frozen to this method revision. A new QC batch uses the revision "
    "in force."
)


def earlier_batch_methods():
    """{(code, revision): method payload} of method revisions that are not the one in force
    and that open tests of lots in quarantine, of stability pulls being tested or of open
    reassessments, not yet in a batch, are frozen to.

    A lot keeps the versions frozen for it, so such a test still gets a QC batch of its own
    method revision: without one a test that cannot be superseded (a retest under an open
    investigation, a test that holds raw data) would have no way forward. The payload is the
    one frozen on the test; a revision nothing in progress needs gets no new batch.
    """
    in_force = {code: payload["revision"] for code, payload in batch_methods().items()}
    found = {}
    waiting = AnalyticalTest.objects.filter(
        IN_PROGRESS_SUBJECT,
        state=AnalyticalTest.State.OPEN,
        batch__isnull=True,
        requirement__method__requires_batch=True,
    )
    for test in waiting.order_by("pk"):
        method = test.requirement["method"]
        key = (method.get("code"), method.get("revision"))
        if key in found or in_force.get(key[0]) == key[1]:
            continue
        try:
            parse_method(method)
        except ValidationError:
            continue
        found[key] = method
    return found


def create_batch(*, actor, number, method_code, reason, revision=None):
    """A QC batch of the method revision in force or, when ``revision`` names an earlier one,
    of the revision that tests in progress are frozen to (``earlier_batch_methods``)."""
    require_role(actor, ANALYST)
    _require_reason(reason)
    methods = batch_methods()
    payload = methods.get(method_code)
    if revision is not None and (payload is None or payload["revision"] != revision):
        payload = earlier_batch_methods().get((method_code, revision))
        if payload is None:
            raise ValidationError(NO_EARLIER_BATCH)
    elif payload is None:
        raise ValidationError("No approved batch method with this code.")
    try:
        with transaction.atomic():
            return _create_batch(actor, number, method_code, payload, reason)
    except IntegrityError as exc:
        # Only a concurrent insert of the same number is expected; anything else is a real fault.
        cause = exc.__cause__
        if not (
            isinstance(cause, UniqueViolation)
            and cause.diag.constraint_name == BATCH_NUMBER_CONSTRAINT
        ):
            raise
        raise ValidationError("This batch number already exists.") from exc


def _create_batch(actor, number, method_code, payload, reason):
    if QCBatch.objects.filter(number=number).exists():
        raise ValidationError("This batch number already exists.")
    batch = QCBatch.objects.create(
        number=number,
        method_code=method_code,
        method=payload,
        method_hash=canonical_hash(payload),
        created_by=actor,
    )
    record_event(
        actor=actor,
        action="batch.created",
        obj=batch,
        after={
            "number": number,
            "method": method_code,
            "revision": payload["revision"],
            "method_hash": batch.method_hash,
        },
        reason=reason,
    )
    return batch


def assign_to_batch(*, actor, test, batch, reason):
    require_role(actor, ANALYST)
    _require_reason(reason)
    with transaction.atomic():
        _lock_test_writer(actor, ANALYST)
        batch = QCBatch.objects.select_for_update().get(pk=batch.pk)
        test = AnalyticalTest.objects.select_for_update().get(pk=test.pk)
        subjects = _lock_subjects(test)
        _raise(batch_join_refusal(batch) or batching_refusal(test) or supplier_refusal(test))
        method = test.spec.method
        if not method.requires_batch or (method.code, method.revision) != (
            batch.method_spec.code,
            batch.method_spec.revision,
        ):
            raise ValidationError("The test's method revision does not match this batch.")
        test.batch = batch
        _touch(test)
        _touch(batch)
        _bump(*subjects)
        record_event(
            actor=actor,
            action="test.batched",
            obj=test,
            after={"batch": batch.number},
            reason=reason,
        )
        return test


def _qc_guard(batch):
    if batch.state != QCBatch.State.OPEN:
        raise ValidationError("This batch is closed to QC entries.")
    if results_submitted(batch):
        raise ValidationError("QC cannot change after test results in this batch are submitted.")


def _qc_reason(batch, check_code):
    return f"QC check {check_code} of batch {batch.number}"


def record_qc(
    *,
    actor,
    batch,
    check_code,
    value,
    raw_reference,
    equipment_ids=(),
    reagent_ids=(),
    reason="",
):
    require_role(actor, ANALYST)
    if not raw_reference.strip():
        raise ValidationError("Record where the original QC observation is kept.")
    equipment_ids = _resource_ids(equipment_ids, "equipment")
    reagent_ids = _resource_ids(reagent_ids, "reagent or standard lot")

    def work(desk, attempt):
        locked = QCBatch.objects.select_for_update().get(pk=batch.pk)
        _qc_guard(locked)
        method = locked.method_spec
        check = method.check(check_code)
        if locked.current_qc().filter(check_code=check_code).exists():
            raise ValidationError("This QC check is recorded. Correct it instead.")
        eligibility = _authorize(
            desk,
            attempt,
            actor=actor,
            method=method,
            test_code=check_code,
            context=("analytical.qcbatch", locked.pk),
            equipment_ids=equipment_ids,
            reagent_ids=reagent_ids,
            reason=reason or _qc_reason(locked, check_code),
        )
        result = QCResult(
            batch=locked,
            check_code=check_code,
            value=value,
            value_text=str(value),
            unit=check.unit,
            raw_reference=raw_reference,
            reason=reason,
            eligibility=eligibility,
            recorded_by=actor,
        )
        result.full_clean()
        result.save()
        _touch(locked)
        record_event(
            actor=actor,
            action="qc.recorded",
            obj=locked,
            after={
                "qc_result": result.pk,
                "check": check_code,
                "value": str(value),
                "unit": check.unit,
                "conforms": check.conforms(value),
                "raw_reference": raw_reference,
                "eligibility": eligibility,
            },
            reason=reason or "QC observation recorded.",
        )
        return result

    return _with_bench(actor, work)


def correct_qc(*, actor, qc_result, value, raw_reference, reason, equipment_ids=(), reagent_ids=()):
    require_role(actor, ANALYST)
    _require_reason(reason)
    equipment_ids = _resource_ids(equipment_ids, "equipment")
    reagent_ids = _resource_ids(reagent_ids, "reagent or standard lot")

    def work(desk, attempt):
        batch = QCBatch.objects.select_for_update().get(pk=qc_result.batch_id)
        _qc_guard(batch)
        original = QCResult.objects.get(pk=qc_result.pk)
        if QCResult.objects.filter(supersedes=original).exists():
            raise ValidationError("This QC result has already been corrected.")
        eligibility = _authorize(
            desk,
            attempt,
            actor=actor,
            method=batch.method_spec,
            test_code=original.check_code,
            context=("analytical.qcbatch", batch.pk),
            equipment_ids=equipment_ids,
            reagent_ids=reagent_ids,
            reason=reason,
        )
        correction = QCResult(
            batch=batch,
            check_code=original.check_code,
            value=value,
            value_text=str(value),
            unit=original.unit,
            raw_reference=raw_reference,
            supersedes=original,
            reason=reason,
            eligibility=eligibility,
            recorded_by=actor,
        )
        correction.full_clean()
        correction.save()
        _touch(batch)
        record_event(
            actor=actor,
            action="qc.corrected",
            obj=batch,
            before={"qc_result": original.pk, "value": original.value_text},
            after={"qc_result": correction.pk, "value": str(value), "eligibility": eligibility},
            reason=reason,
        )
        return correction

    return _with_bench(actor, work)


def reject_batch(*, actor, pin, batch, expected_revision, reason):
    """Invalidate a QC-failed run; add linked reruns and investigate any out-of-limit values."""

    def apply(locked):
        if locked.state != QCBatch.State.OPEN:
            raise ValidationError("Only open batches can be rejected.")
        if locked.qc_status()[0] != "failed":
            raise ValidationError("Only a batch with failed QC can be rejected.")
        # The investigations its tests belong to come before the tests, as in every other
        # transition: a rerun of an authorized retest is inserted with a link to one of them.
        # The batch is locked, so no test joins it meanwhile.
        investigation_ids = set(
            locked.tests.exclude(investigation=None).values_list("investigation_id", flat=True)
        )
        list(
            Investigation.objects.select_for_update()
            .filter(pk__in=investigation_ids)
            .order_by("pk")
            .values_list("pk", flat=True)
        )
        members = list(locked.tests.select_for_update().order_by("pk"))
        recorders = set(locked.qc_results.values_list("recorded_by_id", flat=True))
        for test in members:
            recorders |= _test_authors(test)
        if actor.pk in recorders:
            raise ValidationError("You cannot reject a batch containing your own work.")
        # A superseded test is closed and stays as it is: it is not invalidated or rerun,
        # though whoever worked on it is still an author of the batch. So is an open test of a
        # stability pull or a reassessment that takes no more testing (a pull missed or its
        # study closed, a reassessment concluded or withdrawn): it held nothing but its place
        # in the batch, which must not keep the batch from rejection.
        # A test of a rejected lot stays with the lot's record as it was signed, for the same
        # reason: the rejection ended the lot's testing wherever its tests stood. A test
        # recorded as not completed is closed by its own signed record, which kept what it held.
        tests = [t for t in members if t.state not in CLOSED_BY_RECORD]
        lots = _lock_lots(*(t.lot_id for t in tests if t.lot_id is not None), refuse=False)
        ended = {lot.pk for lot in lots if lot.state in DECIDED_WITHOUT_RELEASE}
        for lot in lots:
            if lot.pk not in ended:
                _raise(quarantine_refusal(lot))
        pull_ids = {t.pull_id for t in tests if t.pull_id is not None}
        pulls = stability_pulls().lock(pull_ids, refuse=False) if pull_ids else []
        closed = {pull.pk for pull in pulls if pull.closed}
        reassessment_ids = {t.reassessment_id for t in tests if t.reassessment_id is not None}
        reassessed = (
            reassessments().lock(reassessment_ids, refuse=False) if reassessment_ids else []
        )
        finished = {item.pk for item in reassessed if item.closed}
        # A cleaning sample's tests are locked through its verification: the source returns
        # the verifications, each with the ids of its samples.
        cleaning_ids = {t.cleaning_sample_id for t in tests if t.cleaning_sample_id is not None}
        verifications = (
            detached_source("cleaning_sample").lock(cleaning_ids, refuse=False)
            if cleaning_ids
            else []
        )
        concluded = {
            sample_id for item in verifications if item.closed for sample_id in item.sample_ids
        }
        tests = [
            t
            for t in tests
            if t.pull_id not in closed
            and t.reassessment_id not in finished
            and t.cleaning_sample_id not in concluded
            and t.lot_id not in ended
        ]
        subjects = [
            *(lot for lot in lots if lot.pk not in ended),
            *(pull for pull in pulls if pull.pk not in closed),
            *(item for item in reassessed if item.pk not in finished),
            *(item for item in verifications if not item.closed),
        ]
        for test in tests:
            if test.state not in OPEN_STATES:
                raise ValidationError(
                    "Only open or awaiting-review tests can be invalidated by batch rejection."
                )
            out_of_limits = outside_limits(test)
            test.state = AnalyticalTest.State.INVALIDATED
            _touch(test)
            # A rerun of an authorized retest stays inside that investigation's lineage.
            rerun = AnalyticalTest.objects.create(
                lot_id=test.lot_id,
                sample_id=test.sample_id,
                pull_id=test.pull_id,
                reassessment_id=test.reassessment_id,
                cleaning_sample_id=test.cleaning_sample_id,
                test_code=test.test_code,
                requirement=test.requirement,
                requirement_hash=test.requirement_hash,
                kind=test.kind if test.investigation_id else AnalyticalTest.Kind.RERUN,
                parent=test,
                investigation_id=test.investigation_id,
                created_by=actor,
            )
            record_event(
                actor=actor,
                action="test.invalidated",
                obj=test,
                after={
                    "batch": locked.number,
                    "rerun": rerun.pk,
                    "out_of_limit_values": out_of_limits,
                },
                reason=reason,
            )
            if out_of_limits and test.investigation_id is None:
                _open_investigation(
                    actor=actor,
                    test=test,
                    trigger=investigation_trigger(
                        f"Out-of-limit {test.test_code} values {', '.join(out_of_limits)} "
                        f"in QC-failed batch {locked.number}"
                    ),
                )
        locked.state = QCBatch.State.REJECTED
        _bump(*subjects)

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=batch,
        expected_revision=expected_revision,
        meaning="rejected",
        reason=reason,
        permission=REVIEWER,
        apply=apply,
    )


# Investigations -----------------------------------------------------------------------------


def add_entry(*, actor, investigation, kind, text, external_reference=""):
    require_role(actor, ANALYST, REVIEWER, QUALITY)
    if kind not in {
        InvestigationEntry.Kind.ASSESSMENT,
        InvestigationEntry.Kind.HYPOTHESIS,
        InvestigationEntry.Kind.EVIDENCE,
        InvestigationEntry.Kind.IMPACT,
    }:
        raise ValidationError("Choose an investigation entry type.")
    _require_reason(text)
    with transaction.atomic():
        investigation = Investigation.objects.select_for_update().get(pk=investigation.pk)
        if not investigation.is_open:
            raise ValidationError("This investigation is closed.")
        entry = InvestigationEntry.objects.create(
            investigation=investigation,
            kind=kind,
            text=text,
            external_reference=external_reference,
            author=actor,
        )
        _touch(investigation)
        record_event(
            actor=actor,
            action=f"investigation.{kind}",
            obj=investigation,
            after={"entry": entry.pk, "external_reference": external_reference},
            reason=text,
        )
        return entry


def escalate(
    *, actor, investigation, expected_revision, reason, nonconformance=None, lab_ops_severity=""
):
    """Escalate to a full-scale investigation; ``nonconformance`` (a
    ``nonconformances.services.Reference``) records the nonconformance raised with it."""
    require_role(actor, REVIEWER, QUALITY)
    _require_reason(reason)
    if lab_ops_severity and not lab_ops.enabled(fresh=True):
        raise ValidationError(lab_ops.UNAVAILABLE)
    with transaction.atomic():
        investigation = Investigation.objects.select_for_update().get(pk=investigation.pk)
        _check_revision(investigation, expected_revision)
        if investigation.phase != Investigation.Phase.LABORATORY:
            raise ValidationError("Only a Phase I investigation can be escalated.")
        investigation.phase = Investigation.Phase.FULL
        InvestigationEntry.objects.create(
            investigation=investigation, kind="escalation", text=reason, author=actor
        )
        _touch(investigation)
        record_event(
            actor=actor,
            action="investigation.escalated",
            obj=investigation,
            before={"phase": "laboratory"},
            after={"phase": "full"},
            reason=reason,
        )
        if lab_ops_severity:
            handoff.save_request(
                actor=actor,
                subject=investigation,
                step=nonconformances.STEP.ESCALATION,
                severity=lab_ops_severity,
                entered=nonconformance,
            )
        elif nonconformance is not None:
            nonconformances.write(
                actor=actor,
                subject=investigation,
                step=nonconformances.STEP.ESCALATION,
                entered=nonconformance,
            )
        return investigation


def record_nonconformance(*, actor, investigation, expected_revision, entered, reason=""):
    """Record the investigation's nonconformance from its record, or correct the one recorded
    (with a reason), while it is open. A reviewer or a quality person; not a signature."""
    require_role(actor, REVIEWER, QUALITY)
    with transaction.atomic():
        investigation = Investigation.objects.select_for_update().get(pk=investigation.pk)
        if not investigation.is_open:
            raise ValidationError("This investigation is closed.")
        _check_revision(investigation, expected_revision)
        row = nonconformances.write(
            actor=actor,
            subject=investigation,
            step=nonconformances.STEP.RECORD,
            entered=entered,
            reason=reason,
        )
        _touch(investigation)
        return row


def _assessment_refusal(investigation):
    if not investigation.entries.filter(kind=InvestigationEntry.Kind.ASSESSMENT).exists():
        return "Record the laboratory assessment first."
    return None


def retests_used(investigation):
    """How many of the specification's retests or resamples the investigation has used. A run
    invalidated by a rejected QC batch is replaced by a linked rerun and does not count. An
    authorized test recorded as not completed before it held any result, correction or raw-data
    file gave no result and does not count either; one that held any does."""
    used = 0
    for test in investigation.tests.exclude(state=AnalyticalTest.State.INVALIDATED):
        record = test.not_completed_record
        if test.state == AnalyticalTest.State.NOT_COMPLETED and not record.get("held_work"):
            continue
        used += 1
    return used


def authorize_refusal(actor, investigation, original):
    if not investigation.is_open:
        return "This investigation is closed."
    if actor.pk in _test_authors(original):
        return "You cannot authorize retesting of your own result."
    if refusal := _assessment_refusal(investigation):
        return refusal
    if retests_used(investigation) >= original.spec.max_retests:
        return "The approved specification allows no further retests or resamples."
    return None


def conclude_refusal(actor, investigation, original, children):
    """Outcome-independent preconditions; outcome-specific rules are checked on signing."""
    if not investigation.is_open:
        return "This investigation is already closed."
    # Same independence set as lot disposition: data authors and investigators.
    authors = investigation_author_ids(Investigation.objects.filter(pk=investigation.pk))
    authors |= _test_authors(original)
    for child in children:
        authors |= _test_authors(child)
    if actor.pk in authors:
        return "You cannot conclude an investigation of your own work."
    if refusal := _assessment_refusal(investigation):
        return refusal
    # A test recorded as not completed opened its investigation with readings outside the
    # limits: those readings are what is investigated, and they are never reviewed as a result.
    if original.state not in {
        AnalyticalTest.State.REVIEWED,
        AnalyticalTest.State.INVALIDATED,
        AnalyticalTest.State.NOT_COMPLETED,
    }:
        return "The original result needs independent data review first."
    if any(c.state in OPEN_STATES for c in children):
        return "Authorized retests or resamples are still incomplete."
    return None


PULL_RESAMPLE = (
    "A stability pull has no other sample: authorize a retest of the material that was pulled."
)
REASSESSMENT_RESAMPLE = (
    "A reassessment is tested on the sample taken for it: authorize a retest of that sample."
)
CLEANING_RESAMPLE = (
    "A cleaning sample has no other sample: authorize a retest of that sample, or clean again "
    "and start a new verification."
)


def no_other_sample(test):
    """Why a test of a stability pull, a reassessment or a cleaning sample is not resampled."""
    if test.pull_id is not None:
        return PULL_RESAMPLE
    if test.cleaning_sample_id is not None:
        return CLEANING_RESAMPLE
    if test.reassessment.event:
        return "Additional testing uses one sample. Authorize a retest of that sample."
    return REASSESSMENT_RESAMPLE


def authorize_retest(*, actor, pin, investigation, expected_revision, kind, reason, sample=None):
    """Quality authorizes one justified retest/resample within the specification's limit."""
    if kind not in {AnalyticalTest.Kind.RETEST, AnalyticalTest.Kind.RESAMPLE}:
        raise ValidationError("Choose retest or resample.")

    def apply(locked):
        original = AnalyticalTest.objects.select_for_update().get(pk=locked.test_id)
        subjects = _lock_subjects(original)
        _raise(authorize_refusal(actor, locked, original))
        if kind == AnalyticalTest.Kind.RETEST:
            target = original.sample_id
        elif original.lot_id is None:
            raise ValidationError(no_other_sample(original))
        else:
            if sample is None:
                raise ValidationError("Choose the newly collected sample to test.")
            fresh = Sample.objects.get(pk=sample.pk)
            if (
                fresh.lot_id != original.lot_id
                or fresh.pk == original.sample_id
                or AnalyticalTest.objects.filter(sample=fresh).exists()
            ):
                raise ValidationError("A resample must be a new, untested sample of this lot.")
            allowed = replacement_sample_ids(original)
            if allowed is not None and fresh.pk not in allowed:
                raise ValidationError(
                    "Use a replacement sample from the same container or lot sample."
                )
            _raise(sample_refusal(fresh, False))
            target = fresh.pk
        child = AnalyticalTest.objects.create(
            lot_id=original.lot_id,
            sample_id=target,
            pull_id=original.pull_id,
            reassessment_id=original.reassessment_id,
            cleaning_sample_id=original.cleaning_sample_id,
            test_code=original.test_code,
            requirement=original.requirement,
            requirement_hash=original.requirement_hash,
            kind=kind,
            parent=original,
            investigation=locked,
            created_by=actor,
        )
        InvestigationEntry.objects.create(
            investigation=locked,
            kind="plan",
            text=reason,
            author=actor,
            external_reference=f"{child.label} {kind}",
        )
        _bump(*subjects)

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=investigation,
        expected_revision=expected_revision,
        meaning="authorized",
        reason=reason,
        permission=QUALITY,
        apply=apply,
    )


def conclude(
    *,
    actor,
    pin,
    investigation,
    expected_revision,
    outcome,
    assignable_cause,
    reason,
    nonconformance=None,
    no_nonconformance_reason="",
):
    """Independent quality conclusion. Invalidation needs a cause and conforming retest data.
    The conclusion keeps the investigation's nonconformance: the one recorded, or
    ``nonconformance`` entered now, or ``no_nonconformance_reason``; a confirmed result needs
    one of them."""
    if outcome not in Investigation.Outcome.values:
        raise ValidationError("Choose an investigation outcome.")

    def apply(locked):
        original = AnalyticalTest.objects.select_for_update().get(pk=locked.test_id)
        children = list(locked.tests.select_for_update().order_by("pk"))
        subjects = _lock_evidence(original)
        _raise(conclude_refusal(actor, locked, original, children))
        if outcome == Investigation.Outcome.INVALIDATED:
            if not assignable_cause.strip():
                raise ValidationError("Invalidation requires a documented assignable cause.")
            reviewed = [c for c in children if c.state == AnalyticalTest.State.REVIEWED]
            unfinished = [c.label for c in children if c.not_completed_record.get("outside_limits")]
            if unfinished:
                raise ValidationError(
                    f"{', '.join(unfinished)} could not be completed and held readings outside "
                    "the limits; the result cannot be invalidated."
                )
            if any(not c.conforms for c in reviewed):
                raise ValidationError(
                    "A retest or resample is also out of specification; the result cannot be "
                    "invalidated."
                )
            if not reviewed:
                raise ValidationError(
                    "Invalidation requires a reviewed retest or resample result to report."
                )
            if original.state == AnalyticalTest.State.REVIEWED:
                original.state = AnalyticalTest.State.INVALIDATED
                _touch(original)
        locked.nonconformance = nonconformances.settle(
            actor=actor,
            subject=locked,
            required=nonconformances.REQUIRED_INVESTIGATION
            if outcome == Investigation.Outcome.CONFIRMED
            else "",
            entered=nonconformance,
            not_needed=no_nonconformance_reason,
        )
        locked.outcome = outcome
        locked.assignable_cause = assignable_cause
        locked.conclusion = reason
        locked.phase = Investigation.Phase.CLOSED
        locked.closed_at = timezone.now()
        _bump(*subjects)

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=investigation,
        expected_revision=expected_revision,
        meaning="concluded",
        reason=reason,
        permission=QUALITY,
        apply=apply,
    )
