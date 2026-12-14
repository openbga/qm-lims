"""Site-authored method checklists and supplemental worksheets.

The method version serializes checklist approvals and the start of guided work. A worksheet
serializes entries, corrections and signatures. Its optional sample and test are references
only. A worksheet cannot produce a result, consume a sample or change a disposition.
"""

import re
from datetime import date

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import Exists, Max, OuterRef
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from analytical.contracts import WorkRefused, bench, reviewers
from catalog.models import MethodRevision
from catalog.services import digest
from core.audit import record_event, snapshot
from core.services import applies_at, require_role, sign_transition
from laboratory.eligibility import analyst_eligibility
from laboratory.services import lock_account
from quality.models import Sample

from . import links
from .models import (
    CITATION_FIELDS,
    COPY_FIELDS,
    REFERENCE_FIELDS,
    SHA256_PATTERN,
    Checklist,
    Entry,
    Worksheet,
)

AUTHORS = ("analyst", "quality")
STALE = "The worksheet changed. Reload it and review the entries."
INACTIVE = "The method version is no longer in force."
REPLACED = "A later checklist for this method version has been approved."
INDEPENDENT = "Another quality person must approve this checklist."
STATE = Worksheet.State
MEANINGS = {
    "submit": "worksheet_submitted",
    "review": "worksheet_reviewed",
    "return": "worksheet_returned",
    "cancel": "worksheet_cancelled",
}


def _required(reason):
    if not (reason or "").strip():
        raise ValidationError("Give a reason.")
    return reason.strip()


def _create(actor, obj, action, reason):
    reason = _required(reason)
    obj.full_clean()
    obj.save()
    record_event(actor=actor, obj=obj, action=action, after=snapshot(obj), reason=reason)
    return obj


def _effective(method):
    return (
        method.is_effective(timezone.now())
        and method.approved_content
        and method.approved_hash == digest(method.approved_content)
    )


def checklists():
    later = Checklist.objects.filter(
        method=OuterRef("method_id"), version__gt=OuterRef("version"), approved_at__isnull=False
    )
    return Checklist.objects.select_related("method__method", "created_by").annotate(
        replaced=Exists(later)
    )


def available():
    methods = MethodRevision.objects.filter(applies_at(timezone.now()))
    return checklists().filter(approved_at__isnull=False, replaced=False, method__in=methods)


def checklist_refusal(item, *, lock=False, approver=None):
    """Take the same method lock as checklist creation and approval for every guided write."""
    method = links.lock_method(item.method_id) if lock else item.method
    if not _effective(method) or item.method_hash != method.approved_hash:
        return INACTIVE
    if approver:
        if item.approved_at:
            return "Only a draft checklist can be approved."
        if item.created_by_id == approver.pk:
            return INDEPENDENT
    elif not item.approved_at:
        return "The checklist has not been approved."
    if Checklist.objects.filter(
        method=method, version__gt=item.version, approved_at__isnull=False
    ).exists():
        return REPLACED
    return ""


@transaction.atomic
def create_checklist(*, actor, method, steps, reason, allow_reading=False):
    lock_account(actor)
    require_role(actor, *AUTHORS)
    method = links.lock_method(method.pk)
    if not _effective(method):
        raise ValidationError(INACTIVE)
    if type(allow_reading) is not bool:
        raise ValidationError({"allow_reading": "Choose whether to allow a reading."})
    if allow_reading and (
        method.requires_equipment
        or method.requires_reagent
        or method.approved_content.get("resources")
        or method.approved_content.get("calculation")
        or method.file_import
        or method.plate_count
    ):
        raise ValidationError(
            {"allow_reading": "Choose a direct method without required resources or file import."}
        )
    labels = [line.strip() for line in steps.splitlines() if line.strip()]
    if not 1 <= len(labels) <= 100 or any(len(label) > 200 for label in labels):
        raise ValidationError({"steps": "Give 1 to 100 steps, each up to 200 characters."})
    last = Checklist.objects.filter(method=method).aggregate(last=Max("version"))["last"]
    item = Checklist(
        method=method,
        method_hash=method.approved_hash,
        version=(last or 0) + 1,
        steps=labels,
        allow_reading=allow_reading,
        created_by=actor,
    )
    return _create(actor, item, "worksheet.checklist_created", reason)


@sensitive_variables("pin")
def approve_checklist(*, actor, checklist, expected_revision, pin, reason):
    def apply(locked):
        if denial := checklist_refusal(locked, lock=True, approver=actor):
            raise ValidationError(denial)
        locked.approved_at = locked._signing_timestamp

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=checklist,
        expected_revision=expected_revision,
        permission="quality",
        meaning="checklist_approved",
        reason=reason,
        apply=apply,
    )


def worksheets():
    return Worksheet.objects.select_related(
        "checklist__method__method", "sample__lot", "created_by"
    )


def linked_worksheets(test):
    return (
        Worksheet.objects.filter(test=test)
        .select_related("checklist")
        .only("title", "state", "checklist__version")
    )


def _performer(actor, method, *, lock):
    if lock:
        from laboratory.models import Qualification

        # Use the same order and work type as the bench's check for a performer.
        list(
            Qualification.objects.select_for_update()
            .filter(
                user=actor, work=Qualification.Work.PERFORM, activity__iexact=method.method.code
            )
            .order_by("pk")
        )
    finding = analyst_eligibility(actor, method.method.code)
    return " ".join(finding.reasons)


def start_refusal(actor, checklist, *, lock=False):
    return checklist_refusal(checklist, lock=lock) or _performer(actor, checklist.method, lock=lock)


def for_test(actor, test):
    """The one currently available checklist for this test, with a reason if held."""
    method = test.spec.method
    checklist = (
        available()
        .filter(method__method__code=method.code, method__version=method.revision)
        .first()
    )
    if not checklist:
        return None, None, "No approved checklist is available for this test's method version."
    source = links.read(test.pk, checklist)
    return checklist, source, source.refusal("open") or start_refusal(actor, checklist)


def linked_source(sheet, *, lock=False, equipment_ids=(), reagent_ids=()):
    if sheet.test_id:
        return links.read(
            sheet.test_id,
            sheet.checklist,
            lock=lock,
            equipment_ids=equipment_ids,
            reagent_ids=reagent_ids,
        )
    return None


def _check_source(source, token):
    if source:
        source.check(token)
    elif token is not None:
        raise ValidationError("A test reference needs a linked worksheet.")


@transaction.atomic
def create_worksheet(
    *, actor, title, reason, checklist=None, sample=None, test=None, source_token=None
):
    lock_account(actor)
    require_role(actor, "analyst")
    if checklist:
        checklist = checklists().get(pk=checklist.pk)
    source = links.read(test.pk, checklist, lock=True) if test else None
    _check_source(source, source_token)
    if source:
        if denial := source.refusal("open"):
            raise ValidationError(denial)
        test = source.test
        if sample and sample.pk != test.sample_id:
            raise ValidationError("The worksheet must use the linked test's own sample.")
        sample = test.sample
    elif sample:
        sample = Sample.objects.get(pk=sample.pk)
    if checklist and (denial := start_refusal(actor, checklist, lock=True)):
        raise ValidationError(denial)
    sheet = Worksheet(
        title=title.strip(), checklist=checklist, sample=sample, test=test, created_by=actor
    )
    return _create(actor, sheet, "worksheet.created", reason)


def current(sheet):
    return sheet.entries.filter(replaced_by__isnull=True).order_by("number")


def _owner(actor, sheet):
    if actor.pk != sheet.created_by_id:
        return "Only the analyst who opened this worksheet can change it."
    if not sheet.editable:
        return "This worksheet is no longer open for entries."
    return ""


def entry_refusal(actor, sheet, *, correcting=False, lock=False, source=None):
    if denial := _owner(actor, sheet):
        return denial
    source = source or linked_source(sheet, lock=lock)
    if source and (denial := source.refusal("entry")):
        return denial
    if sheet.checklist_id:
        if denial := checklist_refusal(sheet.checklist, lock=lock):
            return denial
        if not correcting and current(sheet).count() >= len(sheet.checklist.steps):
            return "All checklist steps are recorded."
        if correcting or not lock:
            return _performer(actor, sheet.checklist.method, lock=lock)
    return ""


def _resources(actor, sheet, equipment_ids, reagent_ids, attempt):
    if not sheet.checklist_id:
        if equipment_ids or reagent_ids:
            raise ValidationError("Free-form notes cannot record resource use.")
        return {}
    method = sheet.checklist.method
    if method.requires_equipment and not equipment_ids:
        raise ValidationError({"equipment_ids": "Select the equipment used for this step."})
    if method.requires_reagent and not reagent_ids:
        raise ValidationError({"reagent_ids": "Select the reagent or standard lots used."})
    attempt.update(
        method_code=method.method.code,
        context_type=sheet._meta.label_lower,
        context_id=str(sheet.pk),
        test_code="",
        reason=f"Record a guided step on {sheet.identifier}.",
    )
    evidence = bench().authorize(
        actor=actor,
        method_revision=method.version,
        equipment_ids=equipment_ids,
        reagent_ids=reagent_ids,
        **attempt,
    )
    if (
        not isinstance(evidence, dict)
        or not evidence.get("qualification")
        or "contract" in evidence
    ):
        raise ValidationError("The bench did not confirm the analyst's qualification.")
    return evidence


def _copy_details(values, prior, retain_copy):
    """Keep the site's text exactly as supplied. Never interpret it or open a file."""
    notation = values["structure_text"]
    label = values["structure_format"]
    digest = values["record_sha256"]
    if notation and not label:
        raise ValidationError({"structure_format": "Name the format used for the notation."})
    if label and not notation:
        raise ValidationError({"structure_text": "Enter the notation or clear its format."})
    if notation and not values["structure_record_id"]:
        raise ValidationError({"structure_text": "Notation needs a structure record ID."})
    if digest and not values["source_register"]:
        raise ValidationError({"record_sha256": "Cite the record this checksum belongs to."})
    if digest and not re.fullmatch(SHA256_PATTERN, digest):
        raise ValidationError({"record_sha256": "Enter exactly 64 hexadecimal characters."})
    if not prior:
        return
    changed = any(values[key] != getattr(prior, key) for key in CITATION_FIELDS)
    same_text = notation and notation == prior.structure_text
    same_copy = digest and digest.lower() == prior.record_sha256.lower()
    if (
        (same_text and (changed or label != prior.structure_format)) or (same_copy and changed)
    ) and retain_copy is not True:
        raise ValidationError(
            {"retain_copy": "Update or clear the details, or choose to keep them."}
        )


def _references(sheet, prior, changes, retain_copy):
    """A correction keeps omitted fields. Only an explicit edit can remove a reference."""
    if changes.keys() - set(REFERENCE_FIELDS):
        raise ValidationError("Unknown worksheet reference field.")
    if sheet.checklist_id and (changes or retain_copy):
        raise ValidationError("Only free-form entries can include plans or record references.")
    values = {}
    for key in REFERENCE_FIELDS:
        default = None if key == "planned_date" else ""
        value = changes.get(key, getattr(prior, key, default))
        if key == "planned_date":
            if value is not None and type(value) is not date:
                raise ValidationError({key: "Choose a calendar date."})
        else:
            if not isinstance(value, str) or not value.isprintable():
                raise ValidationError({key: "Use one line of plain text."})
            if key in COPY_FIELDS and value != value.strip():
                raise ValidationError({key: "Remove any spaces at the start or end."})
            value = value.strip()
        values[key] = value

    if values["planned_date"] and not values["plan_reference"]:
        raise ValidationError({"plan_reference": "Give a plan reference with the planned date."})
    if values["plan_reference"] and not values["planned_date"]:
        raise ValidationError({"planned_date": "Choose a planned date with the plan reference."})
    structure, archive = values["structure_record_id"], values["archive_record_id"]
    if structure and archive:
        raise ValidationError("Cite one record per entry. Choose a structure or an archive ID.")
    if structure or archive:
        errors = {}
        if not values["record_revision"]:
            errors["record_revision"] = "Give the revision of the cited record."
        if not values["source_register"]:
            errors["source_register"] = "Name the register that holds this record."
        if errors:
            raise ValidationError(errors)
    elif values["source_register"] or values["record_revision"]:
        raise ValidationError("Give a structure record ID or an archive record ID.")
    _copy_details(values, prior, retain_copy)
    return values


def _entry_snapshot(entry):
    """Leave submissions from before optional references byte-for-byte comparable."""
    data = snapshot(entry)
    for key in REFERENCE_FIELDS:
        if key in data and not data[key]:
            del data[key]
    return data


def record_entry(
    *,
    actor,
    worksheet,
    expected_revision,
    number,
    note,
    deviation="",
    deviation_reason="",
    replaces=None,
    correction_reason="",
    equipment_ids=(),
    reagent_ids=(),
    source_token=None,
    retain_copy=False,
    **references,
):
    """Append exactly the next step, or correct text while keeping the actual use of resources."""
    attempt = {}
    try:
        with transaction.atomic():
            lock_account(actor)
            require_role(actor, "analyst")
            sheet = worksheets().select_for_update(of=("self",)).get(pk=worksheet.pk)
            if sheet.revision != expected_revision:
                raise ValidationError(STALE)
            source = linked_source(
                sheet, lock=True, equipment_ids=equipment_ids, reagent_ids=reagent_ids
            )
            _check_source(source, source_token)
            if denial := entry_refusal(
                actor, sheet, correcting=replaces is not None, lock=True, source=source
            ):
                raise ValidationError(denial)
            note, deviation, deviation_reason = (
                note.strip(),
                deviation.strip(),
                deviation_reason.strip(),
            )
            if not note:
                raise ValidationError({"note": "Enter a note."})
            if bool(deviation) != bool(deviation_reason):
                raise ValidationError("Give both the deviation and its reason.")
            prior = None
            if replaces is not None:
                prior = current(sheet).filter(pk=replaces, number=number).first()
                if not prior:
                    raise ValidationError(
                        "Only the current entry on this worksheet can be corrected."
                    )
                if equipment_ids or reagent_ids:
                    raise ValidationError("A correction keeps the resources originally recorded.")
                correction_reason = _required(correction_reason)
            fields = _references(sheet, prior, references, retain_copy)
            if prior:
                wording = (note, deviation, deviation_reason)
                if wording == (prior.note, prior.deviation, prior.deviation_reason) and all(
                    getattr(prior, key) == value for key, value in fields.items()
                ):
                    raise ValidationError("The correction changes nothing.")
                evidence = prior.eligibility
            else:
                if number != current(sheet).count() + 1 or correction_reason:
                    raise ValidationError("Record the next entry in order.")
                evidence = _resources(actor, sheet, equipment_ids, reagent_ids, attempt)
                if source:
                    evidence = {**evidence, "linked_test": source.at_entry()}
            sheet.revision += 1
            entry = Entry(
                worksheet=sheet,
                worksheet_revision=sheet.revision,
                number=number,
                note=note,
                deviation=deviation,
                deviation_reason=deviation_reason,
                eligibility=evidence,
                recorded_by=actor,
                replaces=prior,
                correction_reason=correction_reason,
                **fields,
            )
            entry.full_clean()
            entry.save()
            sheet.save(update_fields=["revision"])
            record_event(
                actor=actor,
                obj=entry,
                action="worksheet.entry_corrected" if prior else "worksheet.entry_recorded",
                before=_entry_snapshot(prior) if prior else None,
                after=_entry_snapshot(entry),
                reason=correction_reason or deviation_reason or "Worksheet entry recorded.",
            )
            return entry
    except WorkRefused as exc:
        # The scientific write rolls back before the bench records the refusal.
        bench().record_refusal(actor=actor, refusals=exc.refusals, **attempt)
        raise


def _content(sheet):
    rows = [
        {**_entry_snapshot(row), "id": row.pk, "recorded_at": row.recorded_at.isoformat()}
        for row in sheet.entries.order_by("worksheet_revision")
    ]
    # Compare the local work against its submitted version. Current test evidence
    # can progress independently and is captured separately at each signature.
    checklist = snapshot(sheet.checklist) if sheet.checklist_id else None
    if checklist and not checklist["allow_reading"]:
        # Older submissions did not have a reading option. Absence still means no.
        del checklist["allow_reading"]
    return {
        "entries": rows,
        "checklist": checklist,
        "sample": sheet.sample.reference if sheet.sample_id else "",
        **{
            key: sheet.submission[key]
            for key in ("linked_test", "linked_exceptions")
            if sheet.test_id and key in sheet.submission
        },
    }


def _reviewer(actor, sheet, *, lock, source):
    if actor.pk == sheet.created_by_id:
        return {}, "You cannot review or return your own worksheet."
    if sheet.state != STATE.SUBMITTED:
        return {}, "Only a submitted worksheet can be reviewed or returned."
    if not sheet.checklist_id:
        return {}, ""
    if source:
        submitted = sheet.submission.get("linked_test", {})
        if submitted.get("id") != sheet.test_id:
            return {}, "The signed test reference is missing or does not match."
        if actor.pk in submitted["authors"] or actor.pk in source.record["authors"]:
            return {}, links.AUTHOR
    method = sheet.checklist.method
    check = reviewers()
    if check is None:
        return (
            {},
            "No reviewer qualification check is configured."
            if method.requires_review_qualification
            else "",
        )
    evidence, refusal = check.check(
        actor=actor, method_code=method.method.code, method_revision=method.version, lock=lock
    )
    if method.requires_review_qualification and not (refusal or evidence):
        return {}, "The reviewer needs an approved qualification for the method."
    return evidence or {}, refusal or ""


def sign_refusal(actor, sheet, action, *, lock=False, source=None):
    """Recheck under the worksheet lock. Review concerns the work as submitted."""
    source = source or linked_source(sheet, lock=lock)
    if action in ("review", "return"):
        evidence, denial = _reviewer(actor, sheet, lock=lock, source=source)
        if not denial and source:
            denial = source.refusal(action)
        if lock and not denial:
            sheet.review_evidence = evidence
            if source:
                sheet.review_evidence.update(source.signing_evidence())
        return denial
    if denial := _owner(actor, sheet):
        return denial
    if source and (denial := source.refusal(action)):
        return denial
    if action == "cancel":
        return ""
    if action != "submit":
        return "Unknown worksheet action."
    entries = current(sheet)
    if not entries.exists():
        return "Record an entry before submitting the worksheet."
    if sheet.checklist_id:
        if denial := start_refusal(actor, sheet.checklist, lock=lock):
            return denial
        if entries.count() != len(sheet.checklist.steps):
            return "Record every checklist step before submitting the worksheet."
    if sheet.state == STATE.RETURNED and _content(sheet) == sheet.submission:
        return "Change the returned worksheet before submitting it again."
    return ""


@sensitive_variables("pin")
def sign_worksheet(*, actor, worksheet, expected_revision, action, pin, reason, source_token=None):
    if action not in MEANINGS:
        raise ValidationError("Unknown worksheet action.")
    deciding = action in ("review", "return")

    def apply(locked):
        source = linked_source(locked, lock=True)
        _check_source(source, source_token)
        if denial := sign_refusal(actor, locked, action, lock=True, source=source):
            raise ValidationError(denial)
        content = _content(locked)
        if deciding:
            if locked.submission != content:
                raise ValidationError("The entries differ from the signed submission.")
            locked.state = STATE.REVIEWED if action == "review" else STATE.RETURNED
        else:
            locked.review_evidence = {}
            if source:
                content.pop("linked_exceptions", None)
                content.update(source.signing_evidence())
            locked.submission = content
            locked.state = STATE.SUBMITTED if action == "submit" else STATE.CANCELLED

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=worksheet,
        expected_revision=expected_revision,
        permission="reviewer" if deciding else "analyst",
        meaning=MEANINGS[action],
        reason=reason,
        apply=apply,
    )
