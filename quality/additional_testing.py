"""Additional testing after release, separate from both disposition and retest dates.

An event uses the same detached sample and test owner as a reassessment. Quality chooses
the tests once, from the assignment frozen by the release. The same lock orders changes
to their evidence and the signed comparison. No change is made to the lot.
"""

import datetime

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from analytical import outcomes
from analytical import services as analytical
from analytical.isolates import frozen, isolates_of
from analytical.models import IsolateIdentification
from core.audit import record_event, snapshot
from core.models import AuditEvent, ElectronicSignature
from core.services import require_role, sign_transition
from impact.models import Assessment
from reporting.evidence import frozen_assignment_payload
from sampling.services import frozen_test_requirements
from stability.models import ReserveCustody

from . import events, reassessment, reliance
from .models import Lot, LotState, QualityEventLink, Reassessment

COMPARISON = Reassessment.Comparison
ORIGIN = Reassessment.Origin
OPEN = Reassessment.State.OPEN
MEANING = "results_compared"
SELF_CONCLUSION = (
    "You opened this testing, worked on it or reviewed its results. "
    "Another quality person must sign the comparison."
)
NEED_FOLLOW_UP = "When the results differ, link an impact assessment or explain why none is needed."
NOT_OPEN = "Only open additional testing can be concluded."


def release_requirements(lot):
    """One portion can answer single-sample requirements only. Never substitute today's plan."""
    if lot.state != LotState.RELEASED:
        raise ValidationError("Only a released lot can have additional testing.")
    payload = frozen_assignment_payload(lot)
    if not payload or not lot.disposition_evidence.get("analytical"):
        raise ValidationError("The specification signed at release cannot be verified.")
    requirements = frozen_test_requirements(payload, lot.disposition_evidence["assignment_hash"])
    eligible = {code: line for code, line in requirements.items() if not line.get("per_container")}
    if not eligible:
        raise ValidationError("No test at release can be performed on a single sample.")
    if not all(release_results(lot, eligible).values()):
        raise ValidationError("The results signed at release cannot be verified.")
    return eligible


def _selection(requirements, codes):
    if (
        not isinstance(codes, (list, tuple))
        or not codes
        or any(not isinstance(code, str) or code not in requirements for code in codes)
        or len(codes) != len(set(codes))
    ):
        raise ValidationError({"selected_tests": "Select tests from the specification at release."})
    return {code: requirements[code] for code in codes}


def selected_requirements(item):
    """The actual selection, also used by the analytical requirements adapter."""
    return _selection(release_requirements(item.lot), item.selected_tests)


def release_results(lot, codes):
    """The results the signer compares, with their source, from the signed lot only."""
    analytical_record = lot.disposition_evidence["analytical"]
    by_code = {code: [] for code in codes}
    for row in analytical_record.get("results", []):
        if row["test_code"] in by_code:
            value = row["reportable"]
            if row["unit"] and not row.get("unit_plan"):
                value = f"{value} {row['unit']}"
            by_code[row["test_code"]].append(f"{row['sample']} · {value}")
    for row in analytical_record.get("supplier_results", []):
        if row["test_code"] in by_code:
            by_code[row["test_code"]].append(
                f"Supplier certificate {row['certificate']['number']} · {reliance.stated_text(row)}"
            )
    return by_code


def linked_events(item):
    """Current lot links, not a new copy of the event or a change to what was signed."""
    return events.active(
        QualityEventLink.objects.filter(lot_id=item.lot_id, number__iexact=item.event_number)
    )


def withdrawals(lot):
    return (
        ReserveCustody.objects.filter(
            reserve__lot=lot,
            kind=ReserveCustody.Kind.WITHDRAWN,
            additional_testing__isnull=True,
        )
        .select_related("reserve", "from_location")
        .order_by("-recorded_at", "-pk")
    )


def _sample(
    lot,
    origin,
    withdrawal,
    sample_reference,
    sampled_on,
    quantity,
    quantity_unit,
    containers,
    storage,
):
    if origin == ORIGIN.RESERVE:
        if any(
            (sample_reference, sampled_on, quantity is not None, quantity_unit, containers, storage)
        ):
            raise ValidationError(
                "For a reserve withdrawal, leave the other sample details blank. "
                "They come from custody."
            )
        step = withdrawals(lot).filter(pk=getattr(withdrawal, "pk", None)).first()
        if step is None:
            raise ValidationError({"withdrawal": "Choose an unused withdrawal from this lot."})
        return {
            "withdrawal": step,
            "sample_reference": step.identifier,
            "sampled_on": timezone.localdate(step.recorded_at),
            "quantity": step.quantity,
            "quantity_unit": step.reserve.quantity_unit,
            "containers": step.reserve.container_description,
            "storage": step.from_location.label
            if step.from_location
            else step.reserve.storage_location,
        }
    if withdrawal is not None:
        raise ValidationError({"withdrawal": "Only a reserve sample uses a withdrawal."})
    if (
        not isinstance(sampled_on, datetime.date)
        or isinstance(sampled_on, datetime.datetime)
        or sampled_on > timezone.localdate()
    ):
        raise ValidationError(
            {"sampled_on": "Enter the date taken or returned, no later than today."}
        )
    sample = {
        "sample_reference": (sample_reference or "").strip(),
        "sampled_on": sampled_on,
        "quantity": reassessment._quantity(quantity),
        "quantity_unit": quantity_unit,
        "containers": (containers or "").strip(),
        "storage": (storage or "").strip(),
    }
    if not sample["storage"]:
        raise ValidationError({"storage": "Record where this sample is stored."})
    return sample


@transaction.atomic
def start(
    *,
    actor,
    lot,
    expected_revision,
    criteria,
    event,
    event_number,
    selected_tests,
    origin,
    withdrawal=None,
    sample_reference="",
    sampled_on=None,
    quantity=None,
    quantity_unit="",
    containers="",
    storage="",
):
    """Open and assign the chosen tests together. The lot lock serializes competing withdrawals."""
    require_role(actor, "quality")
    actor = get_user_model().objects.select_for_update(no_key=True).get(pk=actor.pk)
    require_role(actor, "quality")
    lot = Lot.objects.select_for_update().get(pk=lot.pk)
    if lot.revision != expected_revision:
        raise ValidationError("The lot changed. Review the release again.")
    required = release_requirements(lot)
    if criteria != analytical.pull_criteria_hash(required):
        raise ValidationError("The release requirements differ. Review the specification again.")
    selected = _selection(required, selected_tests)
    if event not in Reassessment.Event.values or not (event_number or "").strip():
        raise ValidationError("Choose the reason for testing and enter the event number.")
    if origin not in ORIGIN.values:
        raise ValidationError({"origin": "Choose the origin of the sample."})
    item = Reassessment(
        lot=lot,
        event=event,
        event_number=event_number.strip(),
        origin=origin,
        reason=f"{Reassessment.Event(event).label} {event_number.strip()}",
        selected_tests=list(selected),
        dates_basis=reassessment._basis(lot),
        started_by=actor,
        **_sample(
            lot,
            origin,
            withdrawal,
            sample_reference,
            sampled_on,
            quantity,
            quantity_unit,
            containers,
            storage,
        ),
    )
    item.full_clean()
    try:
        with transaction.atomic():
            item.save()
    except IntegrityError as exc:
        if not Reassessment.objects.filter(sample_reference=item.sample_reference).exists():
            raise
        raise ValidationError("This sample already has a testing record.") from exc
    record_event(
        actor=actor,
        action="lot.additional_testing_started",
        obj=item,
        reason=item.reason,
        after=snapshot(item),
    )
    analytical.assign_reassessment_tests(
        actor=actor,
        reassessment=item,
        reason=item.reason,
        criteria_hash=analytical.pull_criteria_hash(selected),
    )
    item.refresh_from_db()
    return item


def participants(item):
    """Exclude all data authors and every reviewer, including a returned submission."""
    ids = reassessment.author_ids(item)
    test_ids = [str(pk) for pk in item.tests.values_list("pk", flat=True)]
    tests = Q(object_type="analytical.analyticaltest", object_id__in=test_ids)
    # A replacement keeps the earlier identification and its review in the history.
    identifications = IsolateIdentification.objects.filter(isolate__test__reassessment_id=item.pk)
    reviews = tests | Q(
        object_type="analytical.isolateidentification",
        object_id__in=[str(pk) for pk in identifications.values_list("pk", flat=True)],
    )
    ids.update(
        ElectronicSignature.objects.filter(reviews, meaning="reviewed").values_list(
            "signer_id", flat=True
        )
    )
    ids.update(
        AuditEvent.objects.filter(
            tests, action__in=["test.returned", "test.submitted"]
        ).values_list("actor_id", flat=True)
    )
    return ids


def denial(actor, item, found, involved):
    """Opening the signature page and the locked transition use identical readiness rules."""
    if not item.event or item.state != OPEN:
        return NOT_OPEN
    if actor.pk in involved:
        return SELF_CONCLUSION
    if found.blockers or not found.outcome or found.assigned != set(item.selected_tests):
        return "Complete the selected tests and investigations first."
    return ""


def follow_up_refusal(outcome, assessment, explanation):
    if outcome == COMPARISON.DIFFER:
        if not assessment and not explanation:
            return NEED_FOLLOW_UP
        if assessment and explanation:
            return "Link the assessment or give a reason for none. Choose one."
    elif assessment or explanation:
        return "Record a follow-up here only when the results differ."
    return ""


@sensitive_variables("pin")
def conclude(
    *,
    actor,
    pin,
    item,
    expected_revision,
    outcome,
    reason,
    impact_assessment=None,
    no_assessment_reason="",
):
    """Freeze the comparison independently. Only the event record changes."""
    explanation = (no_assessment_reason or "").strip()
    assessment = None

    def prepare():
        nonlocal assessment
        if impact_assessment is not None:
            assessment = (
                Assessment.objects.select_for_update(no_key=True)
                .filter(
                    pk=impact_assessment.pk,
                )
                .exclude(state=Assessment.State.WITHDRAWN)
                .first()
            )
            if not assessment:
                raise ValidationError("Link an impact assessment that has not been withdrawn.")

    def apply(locked):
        if not locked.event or locked.state != OPEN:
            raise ValidationError(NOT_OPEN)
        involved = participants(locked)
        found = reassessment.review(locked)
        if refusal := denial(actor, locked, found, involved):
            if refusal == SELF_CONCLUSION:
                raise PermissionDenied(refusal)
            raise ValidationError([refusal, *found.blockers])
        if outcome not in COMPARISON.values:
            raise ValidationError("Say whether the results agree with those at release.")
        if found.outcome == outcomes.FAILS and outcome == COMPARISON.AGREE:
            raise ValidationError("A confirmed failure differs from the results at release.")
        if refusal := follow_up_refusal(outcome, assessment, explanation):
            raise ValidationError(refusal)
        locked.impact_assessment = assessment
        locked.no_assessment_reason = explanation
        locked.outcome = outcome
        locked.state = Reassessment.State.CONCLUDED
        locked.decision_reason = reason.strip()
        locked.decided_at = locked._signing_timestamp
        evidence = locked.lot.disposition_evidence
        locked.result_evidence = {
            "schema": "oq.additional-testing/1",
            "lot": {"id": locked.lot_id, "number": locked.lot.number},
            "assignment_id": evidence["assignment_id"],
            "assignment_hash": evidence["assignment_hash"],
            "at_release": release_results(locked.lot, locked.selected_tests),
            "results": outcomes.frozen_rows(found.rows),
            "investigations": outcomes.frozen_investigations(found.investigations),
            "isolates": frozen(isolates_of(test__reassessment_id=locked.pk)),
            "participant_ids": sorted(involved),
            "impact_assessment": {
                "id": assessment.pk,
                "label": assessment.label,
                "revision": assessment.revision,
            }
            if assessment
            else None,
        }

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=item,
        expected_revision=expected_revision,
        meaning=MEANING,
        reason=reason,
        permission="quality",
        prepare=prepare,
        apply=apply,
    )
