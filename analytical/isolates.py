"""Isolates of microbiological tests and their identifications: every change, with its locks,
and what the decisions on the tests' lot, stability pull or reassessment read of them.

An analyst records an isolate picked from a test of a lot, of a stability pull or of the
reassessment of a released lot: a count in CFU once a current replicate shows colonies, or a test
for the presence or absence of a microorganism at any time, since its suspect colonies are
confirmed by identification before its result is decided. Once
the identification is done (in house or by a contract laboratory) an analyst records it; a
reviewer who recorded neither the isolate nor that identification signs its review, which
freezes it. A later identification replaces the current one with a reason; the earlier one
stays. The rules of an identification are shared with the isolates of monitoring samples
(``laboratory.organisms``).

The lot is not released while an isolate of its tests has no reviewed current identification,
and whoever recorded an isolate or an identification authored the lot's data. Once the lot is
released its isolates and identifications no longer change; a rejected lot still takes them,
for the investigation that follows. The test's own state does not matter: an isolate of a test
later found invalid, superseded or not completed still waits for its identification, which the
laboratory chose to make and an investigation may need.

A stability pull or a reassessment stands where the lot stands (``analytical.outcomes``): its
isolates change while its tests take work (a pull pulled in an active study, an open
reassessment), an isolate without a reviewed current identification is work in progress that
keeps the pull from being accepted or recorded as missed, its study from closing and the
reassessment from being concluded or withdrawn, and whoever recorded an isolate or an
identification of its tests neither accepts the pull nor concludes the reassessment.

Locks, in order: the actor's account (``lock_account``, or the signer's in
``sign_transition``), the test, what it belongs to (the lot, or the pull then its study, or the
reassessment, as recording and correcting replicates hold them), the isolate, then the
identification. Every change advances the revision of a lot in quarantine, of the pull or of the
reassessment, so a disposition, acceptance or conclusion page opened before it is refused.
Nothing here judges an organism: what it means for the material is the laboratory's decision,
taken at the disposition, the pull's acceptance or the reassessment's conclusion.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from catalog.services import digest
from core.audit import record_event
from core.services import require_role, sign_transition
from laboratory import organisms
from laboratory.organisms import identification_content
from laboratory.services import lock_account
from quality.models import Lot, LotState

from .contracts import COUNT, QUALITATIVE, reassessments, stability_pulls
from .models import AnalyticalTest, Isolate, IsolateIdentification

ANALYST = "analyst"
REVIEWER = "reviewer"
SCHEMA = "oq.lot-isolate-identification/1"
STALE = "Record changed. Reload and review before continuing."
# A lot that is not released still takes isolates and identifications: in quarantine, and
# rejected (the investigation of a failed test goes on). A cancelled lot has no tests.
OPEN_LOTS = (LotState.QUARANTINE, LotState.REJECTED)
DETECTION = ("absent", "present")


CLEANING = "No isolate is recorded from a cleaning sample's test."


def is_growth_count(spec):
    """A count in colony-forming units."""
    return spec.result_type == COUNT and spec.unit.startswith("CFU")


def is_detection(spec):
    """A test for the presence or absence of a microorganism."""
    return spec.result_type == QUALITATIVE and spec.expected_result in DETECTION


def takes_isolates(test):
    """Whether isolates can be picked from ``test``: a count in CFU or a test for the presence
    or absence of a microorganism, of a lot, a stability pull or a reassessment. A cleaning
    sample's count takes none: the database refuses them (migration 0018)."""
    if test.cleaning_sample_id is not None:
        return False
    return is_growth_count(test.spec) or is_detection(test.spec)


def shows_colonies(observation):
    """A count replicate equal to a value above 0 (a less-than value shows none)."""
    return observation.qualifier == "" and observation.value is not None and observation.value > 0


def growth_replicates(test):
    return [o for o in test.current_observations() if shows_colonies(o)]


def lot_refusal(lot):
    """Why the isolates of ``lot``'s tests no longer change, or ""."""
    if lot.state not in OPEN_LOTS:
        return (
            f"Lot {lot.number} is {lot.get_state_display().lower()}: the isolates of its tests "
            "and their identifications no longer change."
        )
    return ""


def isolates_closed(test):
    """Why the isolates of ``test`` and their identifications no longer change, or "": its lot
    was released, or its stability pull or reassessment takes no more testing (a pull accepted
    or missed, or of a closed study; a reassessment concluded or withdrawn). A pull or a
    reassessment that ``_lock`` holds carries ``closed``, read under its lock. Unlike
    ``services.subject_refusal`` (whether a test's results still change), a rejected lot's
    isolates still change, for the investigation that follows."""
    if test.lot_id is not None:
        return lot_refusal(test.lot)
    if test.cleaning_sample_id is not None:
        return CLEANING
    subject = test.pull if test.pull_id is not None else test.reassessment
    if hasattr(subject, "closed"):
        return subject.closed or ""
    try:
        source = stability_pulls() if test.pull_id is not None else reassessments()
        return source.refusal(subject) or ""
    except ValidationError as exc:
        return " ".join(exc.messages)


def isolate_refusal(test):
    """Why no isolate can be recorded from ``test`` now, or ""."""
    if test.cleaning_sample_id is not None:
        return CLEANING
    spec = test.spec
    if not (is_growth_count(spec) or is_detection(spec)):
        return (
            f"{test.label} {test.test_code} is neither a count in CFU nor a test for the "
            "presence or absence of a microorganism: no isolate is taken from it."
        )
    if refusal := isolates_closed(test):
        return refusal
    if is_growth_count(spec) and not growth_replicates(test):
        return (
            f"{test.label} {test.test_code} has no replicate that shows colonies: an isolate is "
            "taken from a count once it shows growth."
        )
    return ""


def current_identification(isolate):
    """The identification no later one replaces, or None before the first."""
    return (
        IsolateIdentification.objects.filter(isolate=isolate, replaced_by__isnull=True)
        .select_related("contract_laboratory", "recorded_by")
        .first()
    )


def is_identified(identification):
    return identification is not None and identification.is_reviewed


def found_on(test):
    """The local day the material ``test`` examines was sampled: its lot sample's collection,
    its stability pull's or its reassessment's sampling."""
    if test.lot_id is not None:
        return timezone.localdate(test.sample.collected_at)
    if test.pull_id is not None:
        return test.pull.pulled_on
    return test.reassessment.sampled_on


def test_content(test):
    """The test an isolate was picked from, as frozen: with its lot and sample, or with the
    stability pull (study, condition and time point) or the reassessment it belongs to."""
    spec = test.spec
    content = {
        "id": test.pk,
        "label": test.label,
        "test_code": test.test_code,
        "name": spec.name,
        "result_type": spec.result_type,
        "unit": spec.unit,
        "acceptance": spec.acceptance,
    }
    if test.lot_id is not None:
        return {**content, "lot": test.lot.number, "sample": test.sample.reference}
    if test.pull_id is not None:
        pull = test.pull
        return {
            **content,
            "stability_pull": {
                "id": pull.pk,
                "study": pull.study.identifier,
                "lot": pull.study.lot.number,
                "condition": pull.timepoint.condition.label,
                "timepoint": pull.timepoint.label,
                "pulled_on": pull.pulled_on.isoformat() if pull.pulled_on else None,
            },
        }
    item = test.reassessment
    return {
        **content,
        "reassessment": {
            "id": item.pk,
            "label": item.label,
            "lot": item.lot.number,
            "sample": item.sample_reference,
            "sampled_on": item.sampled_on.isoformat(),
        },
    }


def isolate_content(isolate):
    return {
        "id": isolate.pk,
        "identifier": isolate.identifier,
        "test": test_content(isolate.test),
        "colony": isolate.colony,
        "recorded_by": isolate.recorded_by.get_username(),
        "recorded_at": isolate.recorded_at.isoformat() if isolate.recorded_at else None,
    }


def _replicates(observations):
    return [{"replicate": o.replicate, "value": o.value_text} for o in observations]


def _lock(test_id):
    """Lock the test, then what it belongs to: its lot, its stability pull and the pull's study
    or its reassessment (``closed`` on a pull or reassessment says why it takes no more
    testing). Return both."""
    test = (
        AnalyticalTest.objects.select_for_update(of=("self",))
        .select_related("sample")
        .get(pk=test_id)
    )
    if test.lot_id is not None:
        test.lot = Lot.objects.select_for_update().get(pk=test.lot_id)
        return test, test.lot
    if test.pull_id is not None:
        [test.pull] = stability_pulls().lock([test.pull_id], refuse=False)
        return test, test.pull
    if test.cleaning_sample_id is not None:
        raise ValidationError(CLEANING)
    [test.reassessment] = reassessments().lock([test.reassessment_id], refuse=False)
    return test, test.reassessment


def _bump(subject):
    """Advance the revision of the locked lot in quarantine, stability pull or reassessment, so
    that a disposition, acceptance or conclusion page opened before this change is refused. A
    rejected lot never changes again; a pull or a reassessment is changed only while it takes
    testing."""
    if isinstance(subject, Lot) and subject.state != LotState.QUARANTINE:
        return
    subject.revision += 1
    subject.save(update_fields=["revision"])


# Isolates -------------------------------------------------------------------------------------


@transaction.atomic
def record_isolate(*, actor, test, colony):
    """Record an isolate picked from ``test``, a microbiological test of a lot, a stability
    pull or a reassessment."""
    require_role(actor, ANALYST)
    colony = (colony or "").strip()
    if not colony:
        raise ValidationError({"colony": "Describe the colony."})
    lock_account(actor)
    locked, subject = _lock(test.pk)
    if refusal := isolate_refusal(locked):
        raise ValidationError(refusal)
    isolate = Isolate(test=locked, colony=colony, recorded_by=actor)
    isolate.full_clean()
    isolate.save()
    _bump(subject)
    after = isolate_content(isolate)
    if is_growth_count(locked.spec):
        after["replicates"] = _replicates(growth_replicates(locked))
    record_event(actor=actor, action="lot_isolate.recorded", obj=isolate, after=after)
    return isolate


# Identifications ------------------------------------------------------------------------------


def identification_values(values, isolate):
    """``values`` checked and tidied as an identification of ``isolate`` stores them
    (``laboratory.organisms.identification_values``): the day of the result is not before the
    day the material was sampled (``found_on``)."""
    return organisms.identification_values(values, found_on(isolate.test))


@transaction.atomic
def record_identification(*, actor, isolate, expected_revision, reason="", **values):
    """Record what ``isolate`` was identified as. A later identification replaces the current
    one, with ``reason``; the earlier one is kept as it was."""
    require_role(actor, ANALYST)
    lock_account(actor)
    test_id = Isolate.objects.values_list("test_id", flat=True).get(pk=isolate.pk)
    test, subject = _lock(test_id)
    locked = Isolate.objects.select_for_update().get(pk=isolate.pk)
    locked.test = test
    if locked.revision != expected_revision:
        raise ValidationError(STALE)
    if refusal := isolates_closed(test):
        raise ValidationError(refusal)
    current = current_identification(locked)
    reason = (reason or "").strip() if current else ""
    if current and not reason:
        raise ValidationError({"reason": "State why this identification replaces the earlier one."})
    cleaned = identification_values(values, locked)
    if organisms.unchanged(current, cleaned):
        raise ValidationError("Nothing was changed.")
    identification = IsolateIdentification(
        isolate=locked, replaces=current, reason=reason, recorded_by=actor, **cleaned
    )
    identification.full_clean()
    identification.save()
    locked.revision += 1
    locked.save(update_fields=["revision"])
    _bump(subject)
    record_event(
        actor=actor,
        action="lot_isolate.identification_recorded",
        obj=locked,
        before={"identification": identification_content(current)} if current else None,
        after={"identification": identification_content(identification)},
        reason=reason,
    )
    return identification


def review_denial(actor, isolate, identification):
    """Why ``actor`` cannot review ``identification`` of ``isolate`` now, or ""."""
    if refusal := isolates_closed(isolate.test):
        return refusal
    return organisms.review_denial(actor, isolate, identification)


def frozen_identification(identification):
    isolate = identification.isolate
    content = {
        "schema": SCHEMA,
        "isolate": isolate_content(isolate),
        "identification": identification_content(identification),
    }
    return content, digest(content)


@sensitive_variables("pin")
def review_identification(*, actor, pin, identification, expected_revision, reason):
    """Review the current identification of an isolate with a signature that freezes it."""
    held = {}

    def lock():
        # The test and the lot first, as recording a replicate or an isolate holds them, then
        # the isolate: recording a later identification holds it, so one never replaces the
        # identification while it is being reviewed.
        test_id = (
            Isolate.objects.filter(pk=identification.isolate_id)
            .values_list("test_id", flat=True)
            .get()
        )
        held["test"], held["subject"] = _lock(test_id)
        Isolate.objects.select_for_update().get(pk=identification.isolate_id)

    def apply(locked):
        organisms.review_refusal(
            actor, locked, IsolateIdentification.objects.filter(replaces=locked).exists()
        )
        if refusal := isolates_closed(held["test"]):
            raise ValidationError(refusal)
        locked.isolate.test = held["test"]
        locked.content, locked.content_hash = frozen_identification(locked)
        locked.state = IsolateIdentification.State.REVIEWED
        locked.reviewed_at = locked._signing_timestamp
        _bump(held["subject"])

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=identification,
        expected_revision=expected_revision,
        meaning="reviewed",
        reason=reason,
        permission=REVIEWER,
        apply=apply,
        prepare=lock,
    )


# Corrections of a count -----------------------------------------------------------------------


def correction_refusal(test):
    """Why the corrections just made to ``test`` (locked) cannot stand, or "": a count with an
    isolate keeps a replicate that shows colonies."""
    if not is_growth_count(test.spec) or growth_replicates(test):
        return ""
    picked = list(Isolate.objects.filter(test=test).order_by("pk"))
    if not picked:
        return ""
    names = ", ".join(i.identifier for i in picked)
    return (
        f"{names} was picked from this count: it keeps a replicate that shows colonies. A "
        "count corrected to no growth would leave the isolate without the colonies it came "
        "from."
    )


# What the decisions read: the lot's QC disposition, a pull's acceptance, a reassessment's ------
# conclusion ------------------------------------------------------------------------------------


def isolates_of(**lookup):
    """The isolates of the tests ``lookup`` selects (``test__lot_id=...``, ``test__in=...``),
    oldest first, each with its current identification as ``current``; two queries."""
    found = list(
        Isolate.objects.filter(**lookup)
        .select_related(
            "test__sample",
            "test__lot",
            "test__pull__study__lot",
            "test__pull__timepoint__condition",
            "test__reassessment__lot",
            "recorded_by",
        )
        .order_by("pk")
    )
    current = {
        i.isolate_id: i
        for i in IsolateIdentification.objects.filter(
            isolate__in=[i.pk for i in found], replaced_by__isnull=True
        ).select_related("contract_laboratory", "recorded_by")
    }
    for isolate in found:
        isolate.current = current.get(isolate.pk)
    return found


def isolates_of_lot(lot):
    """The isolates of ``lot``'s tests, with each one's current identification as ``current``."""
    return isolates_of(test__lot_id=lot.pk)


def isolates_of_tests(tests):
    """The isolates of ``tests`` (test records or ids), each with its current identification as
    ``current``."""
    return isolates_of(test__in=[getattr(test, "pk", test) for test in tests])


def _source(isolate):
    test = isolate.test
    if test.pull_id is not None:
        return f"{test.label} {test.test_code} of pull {test.pull.study.identifier}-P{test.pull_id}"
    if test.reassessment_id is not None:
        return f"{test.label} {test.test_code} of {test.reassessment.label}"
    return f"{test.label} {test.test_code}, sample {test.sample.reference}"


def blockers(found):
    """What the isolates ``found`` (``isolates_of``) leave to do before the lot's disposition,
    the pull's acceptance or the reassessment's conclusion: one reason for each isolate without
    a reviewed current identification."""
    messages = []
    for isolate in found:
        if isolate.current is None:
            messages.append(f"{isolate.identifier} from {_source(isolate)} awaits identification.")
        elif not isolate.current.is_reviewed:
            messages.append(
                f"The identification of {isolate.identifier} from {_source(isolate)} awaits "
                "independent review."
            )
    return messages


def author_ids(lot):
    """Who recorded an isolate of ``lot``'s tests or an identification of one."""
    return authors_of(test__lot_id=lot.pk)


def authors_of(**lookup):
    """Who recorded an isolate of the tests ``lookup`` selects, or an identification of one:
    authors of the lot's data, of the pull's or of the reassessment's."""
    isolates = Isolate.objects.filter(**lookup)
    ids = set(isolates.values_list("recorded_by_id", flat=True))
    ids.update(
        IsolateIdentification.objects.filter(isolate__in=isolates).values_list(
            "recorded_by_id", flat=True
        )
    )
    return ids


def _named(isolate):
    test = f"{isolate.test.label} {isolate.test.test_code}"
    if isolate.current is None:
        return f"{isolate.identifier} awaiting identification ({test})"
    if not isolate.current.is_reviewed:
        return f"{isolate.identifier} {isolate.current.organism}, awaiting review ({test})"
    return f"{isolate.identifier} {isolate.current.organism} ({test})"


def named(found):
    """The isolates ``found`` with what each was identified as, in words, for a signing page."""
    return "; ".join(_named(i) for i in found)


def notice(found):
    """The isolates as the disposition signer sees them, or "" when there are none. Those not
    yet identified and reviewed also block (``blockers``)."""
    if not found:
        return ""
    names = named(found)
    return (
        f"Isolates from the lot's tests: {names}. What each organism means for the material is "
        "the laboratory's judgement; an identified organism does not block the disposition by "
        "itself."
    )


def frozen(found):
    """The isolates ``found`` with the identification each has, as the lot's disposition, the
    pull's acceptance or the reassessment's conclusion freezes them."""
    return [
        {
            **isolate_content(isolate),
            "identification": identification_content(isolate.current) if isolate.current else None,
            "identification_hash": isolate.current.content_hash if isolate.current else "",
            "reviewed": is_identified(isolate.current),
        }
        for isolate in found
    ]
