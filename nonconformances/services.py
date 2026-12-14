"""Recording the nonconformance of an investigation or an impact assessment, and what their
signed conclusions keep of it.

The owning app (``analytical`` for an investigation, ``impact`` for an assessment) authorizes
the actor, locks the investigation or assessment, checks that it is open and the revision its
page showed, calls ``write`` or ``settle`` here inside that transaction and advances its own
revision, so a conclusion page opened before a change goes stale. Locks: the investigation or
assessment, then its nonconformance row. The database guard (migration 0002) repeats the
essentials: one row per investigation or assessment, never deleted, written only while it is
open, and every correction advances the row's revision.

Nothing here is a signature: the reference is recorded with an audit event, and the signed
conclusion of the investigation or assessment freezes a copy (``frozen``) or the reason no
nonconformance is needed.
"""

import re
from dataclasses import dataclass
from urllib.parse import urlsplit

from django.core.exceptions import ValidationError
from django.utils import timezone

from core.audit import record_event

from .models import Nonconformance, http_url

STEP = Nonconformance.Step
# The steps a Lab Ops request saved from the record's nonconformance page can name: the record
# itself, or its conclusion page, which links there. Escalation and start save theirs in their
# own transitions.
FROM_RECORD = (STEP.RECORD, STEP.CONCLUSION)
REFERENCE = "reference"
NOT_NEEDED = "not_needed"
# The fields of a form that offers a nonconformance, and the keys of the errors raised here.
SYSTEM, NUMBER, LINK, NONE_NEEDED = (
    "nonconformance_system",
    "nonconformance_number",
    "nonconformance_link",
    "no_nonconformance_reason",
)
SUBJECTS = {"analytical.investigation": "investigation", "impact.assessment": "assessment"}
ALREADY = "A nonconformance is already recorded. Correct it from the record if it is the wrong one."
BOTH = "Give either the nonconformance or the reason none is needed, not both."
STOPPED = (
    "Lab Ops delivery stopped for this request, so the conclusion cannot keep it. Quality "
    "cancels the request and enters a reference by hand first."
)
REQUIRED_INVESTIGATION = (
    "A confirmed out-of-specification result is concluded with its nonconformance, or with the "
    "reason none is needed."
)
REQUIRED_ASSESSMENT = (
    "An assessment that found a record affected is concluded with its nonconformance, or with "
    "the reason none is needed."
)
# Printable text on one line: no control characters (tabs, line breaks, escape sequences), no
# line or paragraph separators and no bidirectional or invisible format characters, which would
# let a number read differently from what is stored.
ONE_LINE = re.compile(r"[^\x00-\x1f\x7f-\x9f\u200b-\u200f\u2028-\u202e\u2060-\u2069\ufeff]*")
STEP_REASONS = {
    STEP.RECORD: "Nonconformance recorded from the record.",
    STEP.ESCALATION: "Nonconformance recorded at the escalation.",
    STEP.START: "Nonconformance recorded at the start of the assessment.",
    STEP.CONCLUSION: "Nonconformance recorded at the conclusion.",
}


@dataclass(frozen=True)
class Reference:
    """A nonconformance as entered: the system that holds it, its number and an optional link."""

    system: str
    number: str
    link: str = ""


def _text(value):
    return (value or "").strip()


def reference(system="", number="", link=""):
    """The reference entered, checked, or None when no number and no link were entered (the
    forms offer the system last used, so a system alone is not a reference). Errors are keyed by
    the form fields that offer it."""
    system, number, link = _text(system), _text(number), _text(link)
    if not (number or link):
        return None
    errors = {}
    field = Nonconformance._meta.get_field
    if not system:
        errors[SYSTEM] = "Name the system that holds the nonconformance."
    elif len(system) > field("system").max_length or not ONE_LINE.fullmatch(system):
        errors[SYSTEM] = "Give the system's name on one line, in at most 80 characters."
    if not number:
        errors[NUMBER] = "Give the nonconformance number."
    elif len(number) > field("number").max_length or not ONE_LINE.fullmatch(number):
        errors[NUMBER] = "Give the number on one line, in at most 60 characters."
    if link:
        try:
            http_url(link)
        except ValidationError:
            errors[LINK] = "Give an address that starts with https:// or http://."
        else:
            if len(link) > field("link").max_length:
                errors[LINK] = "Give an address of at most 500 characters."
            elif "@" in urlsplit(link).netloc:
                errors[LINK] = "Give the address without a user name or password."
    if errors:
        raise ValidationError(errors)
    return Reference(system, number, link)


def _field(subject):
    return SUBJECTS[subject._meta.label_lower]


def current(subject):
    """The nonconformance recorded for the investigation or assessment, or None."""
    return (
        Nonconformance.objects.select_related("recorded_by", "corrected_by")
        .filter(**{_field(subject): subject.pk})
        .first()
    )


def rows(subject):
    """The nonconformance row of the subject as a list (empty or one), for history panels."""
    return list(Nonconformance.objects.filter(**{_field(subject): subject.pk}))


def _locked(subject):
    return (
        Nonconformance.objects.select_for_update().filter(**{_field(subject): subject.pk}).first()
    )


def content(row):
    """The row as audit evidence and as the signed conclusion keeps it."""
    return {
        "kind": REFERENCE,
        "system": row.system,
        "number": row.number,
        "link": row.link,
        "step": row.step,
        "recorded_by": row.recorded_by_id,
        "recorded_at": row.recorded_at.isoformat(),
        "revision": row.revision,
    }


def checked(entered):
    """``entered`` checked again as ``reference`` checks it: the services take a Reference from
    any caller, not only from the forms."""
    if not isinstance(entered, Reference):
        raise ValidationError("Give the nonconformance's system and number.")
    again = reference(entered.system, entered.number, entered.link)
    if again is None:
        raise ValidationError({NUMBER: "Give the nonconformance number."})
    return again


def write(*, actor, subject, step, entered, reason=""):
    """Record the nonconformance of ``subject`` (an investigation or an assessment, locked and
    open in the caller's transaction), or correct it from the record with a reason."""
    from .handoff import current as handoff_for

    if (item := handoff_for(subject)) and item.active:
        raise ValidationError("This record has an active Lab Ops request.")
    entered = checked(entered)
    row = _locked(subject)
    if row is None:
        row = Nonconformance.objects.create(
            **{_field(subject): subject},
            system=entered.system,
            number=entered.number,
            link=entered.link,
            step=step,
            recorded_by=actor,
        )
        record_event(
            actor=actor,
            action="nonconformance.recorded",
            obj=row,
            after={"subject": subject.label, **content(row)},
            reason=_text(reason) or STEP_REASONS[step],
        )
        return row
    if step != STEP.RECORD:
        raise ValidationError(ALREADY)
    if not _text(reason):
        raise ValidationError({"reason": "Say why the reference is corrected."})
    if (row.system, row.number, row.link) == (entered.system, entered.number, entered.link):
        raise ValidationError("The reference entered is the one recorded; nothing changed.")
    before = content(row)
    row.system, row.number, row.link = entered.system, entered.number, entered.link
    row.corrected_by = actor
    row.corrected_at = timezone.now()
    row.revision += 1
    row.save()
    record_event(
        actor=actor,
        action="nonconformance.corrected",
        obj=row,
        before=before,
        after={"subject": subject.label, **content(row)},
        reason=_text(reason),
    )
    return row


def settle(*, actor, subject, required, entered=None, not_needed=""):
    """What the signed conclusion of ``subject`` keeps, inside its signed transition: the
    nonconformance recorded before, or entered now (recorded here), or the reason none is
    needed; {} when there is none and none is required. ``required`` is the refusal to raise
    when nothing is given, or "" when nothing is required."""
    row = _locked(subject)
    from .handoff import current as handoff_for

    item = handoff_for(subject)
    not_needed = _text(not_needed)
    if item and item.active:
        # Only a request that is waiting for delivery, or delivered, is kept. One whose
        # delivery stopped would leave the closed record with a nonconformance that can never
        # exist: nothing can deliver, cancel or replace it after the signature.
        if item.stopped:
            raise ValidationError(STOPPED)
        if entered is not None or not_needed:
            raise ValidationError("This record has an active Lab Ops request.")
        return item.frozen()
    if entered is not None and row is not None:
        raise ValidationError(ALREADY)
    if (entered is not None or row is not None) and not_needed:
        raise ValidationError(BOTH)
    if entered is not None:
        row = write(actor=actor, subject=subject, step=STEP.CONCLUSION, entered=entered)
    if row is not None:
        return content(row)
    if not_needed:
        return {"kind": NOT_NEEDED, "reason": not_needed}
    if required:
        raise ValidationError(required)
    return {}


def label(row):
    """The reference as a summary fact shows it: system, number and link."""
    return " · ".join(part for part in (row.system, row.number, row.link) if part)


def shown(row, kept):
    """What a record page or an export shows: the row while its investigation or assessment is
    open; once concluded, the system, number and link the signed conclusion kept (the row then
    only says who recorded and corrected it, and the guard keeps it unchanged)."""
    if row is None:
        return None
    values = {
        "system": row.system,
        "number": row.number,
        "link": row.link,
        "row": row,
        "kept": False,
    }
    if kept.get("kind") == REFERENCE:
        values.update(
            system=kept["system"], number=kept["number"], link=kept.get("link", ""), kept=True
        )
    return values


def stated(row, item, kept):
    """The nonconformance of a record as a list or an export states it: its ``text`` and
    ``link``, both "" when there is none.

    What the signed conclusion kept comes first. A reference it kept (entered by hand, or
    returned by Lab Ops before the signature) reads as its system and number. A conclusion that
    kept a waiting Lab Ops request (``item``) states what became of the request since, marked as
    such, because the number was not on the record when it was signed. While the record is open
    it is the reference recorded, or the state of its Lab Ops request."""
    kind = kept.get("kind")
    if values := shown(row, kept):
        return {"text": f"{values['system']} · {values['number']}", "link": values["link"]}
    if kind == REFERENCE:
        return {"text": f"{kept['system']} · {kept['number']}", "link": kept.get("link", "")}
    if item is None or kind == NOT_NEEDED:
        return {"text": "", "link": ""}
    state = {
        "delivered": item.number,
        "waiting": "waiting for delivery",
        "stopped": "delivery stopped",
        "cancelled": "request cancelled",
    }[item.state]
    if kind == "lab_ops_request":
        state += (
            " · delivered after the signed conclusion"
            if item.number
            else " · kept by the signed conclusion"
        )
    return {"text": f"{item.SYSTEM} · {state}", "link": item.link}
