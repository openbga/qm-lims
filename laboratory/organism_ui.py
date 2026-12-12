"""What the pages of isolates show of their identifications, shared by the isolates of
monitoring samples and of a lot's tests (HTTP only; the rules are in ``laboratory.organisms``)."""

from django.utils import timezone

from core.people import person

from .organisms import IDENTIFICATION_FIELDS, Form, Level, State, characterised
from .ui import cell, day, status
from .ui import when as stamp

STATES = [
    ("awaiting_identification", "Awaiting identification"),
    ("awaiting_review", "Awaiting review"),
    ("identified", "Identified"),
]
FORMS = [(value, label) for value, label in Form.choices if value]


def isolate_state(identification):
    if identification is None:
        return status("Awaiting identification", "progress")
    if identification.state == State.AWAITING_REVIEW:
        return status("Awaiting review", "warning")
    return status("Identified", "success")


def organism_cell(identification, sub=""):
    if identification is None:
        return cell("Not identified yet", muted=True, sub=sub)
    return cell(identification.organism, sub=sub or identification.get_level_display())


def current_map(model, isolate_ids):
    """{isolate id: its current identification} of the identification table ``model``."""
    return {
        i.isolate_id: i
        for i in model.objects.filter(
            isolate__in=isolate_ids, replaced_by__isnull=True
        ).select_related("contract_laboratory")
    }


IDENTIFICATION_COLUMNS = [
    ("Organism", False),
    ("Identified to", False),
    ("Method", False, "low"),
    ("Where", False, "low"),
    ("Identified on", False),
    ("Recorded by", False, "low"),
    ("Review", False),
]


def _review_cell(identification, replaced):
    if identification.state == State.REVIEWED:
        return status("Reviewed", "success")
    if replaced:
        return status("Replaced before review", "neutral")
    return status("Awaiting review", "warning")


def identification_rows(found):
    """The identifications of an isolate, latest first, as the rows of IDENTIFICATION_COLUMNS."""
    replaced = {i.replaces_id for i in found if i.replaces_id}
    rows = []
    for identification in reversed(found):
        laboratory = identification.contract_laboratory
        where = "In house"
        if laboratory:
            where = cell(laboratory.code, sub=identification.report_reference)
        sub = ""
        if identification.replaces_id:
            sub = f"Replaces the earlier identification: {identification.reason}"
        stain = ""
        if identification.level != Level.CHARACTERISED and (
            identification.gram or identification.form
        ):
            stain = characterised(identification.gram, identification.form)
        result = " · ".join(v for v in (identification.system, identification.confidence) if v)
        rows.append(
            [
                cell(identification.organism, sub=sub, wrap=True),
                cell(identification.get_level_display(), sub=stain),
                cell(identification.get_method_display(), sub=result, wrap=True),
                where,
                day(identification.identified_on),
                cell(person(identification.recorded_by), sub=stamp(identification.recorded_at)),
                _review_cell(identification, identification.pk in replaced),
            ]
        )
    return rows


def identification_initial(current):
    """The identification form's first values: today's date, and the current identification's
    values when it is being replaced."""
    if current is None:
        return {"identified_on": timezone.localdate()}
    return {
        **{name: getattr(current, name) for name in IDENTIFICATION_FIELDS},
        "contract_laboratory": current.contract_laboratory_id,
        "identified_on": timezone.localdate(),
    }


def identification_facts(current):
    """What the review page shows of the identification it signs (none before the first)."""
    if current is None:
        return []
    laboratory = current.contract_laboratory
    facts = [
        ("Organism", current.organism),
        ("Identified to", current.get_level_display()),
        ("Gram stain and cell form", characterised(current.gram, current.form)),
        ("Method", current.get_method_display()),
        ("System and library", current.system),
        ("Score or match", current.confidence),
        ("Identified on", day(current.identified_on)),
        ("Where", f"{laboratory.code} · {laboratory.name}" if laboratory else "In house"),
        ("Report reference", current.report_reference),
        ("Note", cell(current.note, wrap=True)),
        ("Recorded by", person(current.recorded_by)),
    ]
    if current.replaces_id:
        facts.append(("Why it replaces the earlier one", cell(current.reason, wrap=True)))
    return facts
