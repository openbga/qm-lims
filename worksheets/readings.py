"""One optional route into Testing, anchored to a signed, read-only worksheet.

Only Testing records the observation, authorizes its resources and owns the
transaction. Neither the preparatory notes nor the signature supply a value.
"""

from dataclasses import dataclass

from django.core.exceptions import ValidationError

from analytical.contracts import NUMERIC, canonical_hash
from analytical.models import AnalyticalTest
from core.audit import record_event, snapshot
from core.models import ElectronicSignature
from core.services import require_role
from laboratory.models import ResourceUse

from . import links, services
from .models import ReadingOrigin, Worksheet

DIRECT = "This option is only for one direct numeric reading on an original lot test."
MANUAL = "Enter one number by hand. Use the ordinary test form for other observations."
REVIEW = "Start from a reviewed worksheet with the reading option approved for this test."
CHANGED = "Test evidence changed after review. Check the test in Testing."
USED = "The steps already record resource use. Record the observation separately in Testing."


@dataclass(frozen=True)
class Reference:
    worksheet_id: int
    token: str


def token(sheet, source):
    """Two worksheets can cite the same test revision. Bind the form to just one."""
    return canonical_hash({"id": sheet.pk, "revision": sheet.revision, "test": source.record})


def _signed(obj, meaning):
    return (
        ElectronicSignature.objects.filter(
            object_type=obj._meta.label_lower,
            object_id=str(obj.pk),
            revision=obj.revision,
            meaning=meaning,
            content=snapshot(obj),
        )
        .exclude(signer_id=obj.created_by_id)
        .exists()
    )


def refusal(actor, sheet, source):
    """Preview and locked checks. The native bench still checks every new use and performer."""
    if actor.pk != sheet.created_by_id:
        return "Only the analyst who opened this worksheet can record its reading."
    if (
        sheet.state != Worksheet.State.REVIEWED
        or not source
        or not sheet.checklist.allow_reading
        or (sheet.submission.get("checklist") or {}).get("allow_reading") is not True
    ):
        return REVIEW
    if denial := services.checklist_refusal(sheet.checklist) or source.refusal("submit"):
        return denial
    test = source.test
    spec = test.spec
    if (
        test.kind != AnalyticalTest.Kind.ORIGINAL
        or test.state != AnalyticalTest.State.OPEN
        or spec.result_type != NUMERIC
        or spec.replicates != 1
        or spec.is_staged
        or spec.decision
        or spec.calculation
        or spec.method.file_import
        or spec.plate_count
    ):
        return DIRECT
    if test.observations.exists():
        return "An observation is already recorded on this test."
    if sheet.review_evidence.get("linked_test") != source.record:
        return CHANGED
    if not source.exact_requirement():
        return "This test cites an earlier assignment. Use the ordinary test form."
    if not (
        _signed(sheet.checklist, "checklist_approved") and _signed(sheet, "worksheet_reviewed")
    ):
        return REVIEW
    if (
        any(
            row["eligibility"].get("equipment") or row["eligibility"].get("reagents")
            for row in sheet.submission["entries"]
        )
        or ResourceUse.objects.filter(
            context_type=sheet._meta.label_lower, context_id=str(sheet.pk)
        ).exists()
    ):
        return USED
    return ""


def locked(*, actor, test_id, reference, equipment_ids, reagent_ids):
    """Called with the bench account lock, before Testing takes any other locks."""
    require_role(actor, "analyst")
    if not isinstance(reference, Reference):
        raise ValidationError(REVIEW)
    sheet = (
        services.worksheets()
        .select_for_update(of=("self",))
        .filter(pk=reference.worksheet_id, test_id=test_id)
        .first()
    )
    if not sheet:
        raise ValidationError(REVIEW)
    source = services.linked_source(
        sheet, lock=True, equipment_ids=equipment_ids, reagent_ids=reagent_ids
    )
    if denial := refusal(actor, sheet, source):
        raise ValidationError(denial)
    if reference.token != token(sheet, source):
        raise ValidationError(links.STALE)
    return sheet, source.test


def record_origin(sheet, observation):
    origin = ReadingOrigin.objects.create(
        worksheet=sheet, worksheet_revision=sheet.revision, observation=observation
    )
    record_event(
        actor=observation.recorded_by,
        obj=origin,
        action="worksheet.reading_recorded",
        after=snapshot(origin),
        reason="Recorded a manual observation in Testing after independent worksheet review.",
    )
