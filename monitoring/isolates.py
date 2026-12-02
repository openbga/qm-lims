"""Isolates of monitoring samples and their identifications: every change, with its locks.

An analyst records an isolate picked from a sample's plate: the count it came from, whose
current reading shows growth, and what the colony looked like. Once the identification is done
(in house or by a contract laboratory) an analyst records it: what the isolate was identified as
(species, genus, only its Gram stain and cell form, or that it was not identified, and why), by
which method and when. A reviewer who recorded neither the isolate nor that identification signs
its review, which freezes it. A later identification replaces the current one with a reason; the
earlier one stays, reviewed or not, and the new one is reviewed in its turn.

Locks, in order: the actor's account (``lock_account``, or the signer's in ``sign_transition``),
the sample (recording an isolate, as recording and correcting readings hold it), the isolate,
then the identification. Which colonies to pick, to what level and by which method they are
identified, and what an organism means for the area and the products are the laboratory's
decisions: nothing here judges an organism.
"""

import hashlib
import re

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from core.audit import record_event
from core.services import require_role, sign_transition
from laboratory.services import lock_account

from .models import Identification, Isolate, LimitLine, Reading, Sample
from .services import ANALYST, REVIEWER, _check_revision, current_readings, reading_content

LEVEL = Identification.Level
INDEPENDENT_IDENTIFICATION_REVIEW = (
    "You recorded this isolate or its identification; another reviewer reviews it."
)
IDENTIFICATION_FIELDS = (
    "level",
    "genus",
    "species",
    "gram",
    "form",
    "method",
    "system",
    "confidence",
    "identified_on",
    "contract_laboratory",
    "report_reference",
    "note",
)
GENUS = re.compile(r"^[A-Za-z][A-Za-z-]*$")
SPECIES = re.compile(r"^[A-Za-z][A-Za-z .-]*$")


def _words(value):
    return " ".join((value or "").split())


def is_growth_count(line):
    """A parameter an isolate can come from: a count in colony-forming units."""
    return line.result_type == LimitLine.ResultType.COUNT and line.unit.startswith("CFU")


def shows_growth(reading):
    """A count reading that shows colonies: more than a value, or equal to a value above 0."""
    if reading.qualifier == Reading.Qualifier.MORE:
        return True
    return reading.qualifier == Reading.Qualifier.EQUAL and reading.value > 0


def growth_readings(sample):
    """The sample's current count readings in CFU that show growth, by parameter."""
    if sample.no_reading or sample.state == Sample.State.AWAITING_READINGS:
        return []
    return [
        reading
        for reading in current_readings(sample)
        if is_growth_count(reading.line) and shows_growth(reading)
    ]


def current_identification(isolate):
    """The identification no later one replaces, or None before the first."""
    return (
        Identification.objects.filter(isolate=isolate, replaced_by__isnull=True)
        .select_related("contract_laboratory", "recorded_by")
        .first()
    )


def is_identified(identification):
    return identification is not None and identification.state == Identification.State.REVIEWED


def isolate_content(isolate):
    sample = isolate.sample
    line = isolate.line
    return {
        "id": isolate.pk,
        "identifier": isolate.identifier,
        "sample": sample.identifier,
        "point": sample.point.code,
        "parameter": line.code,
        "occupancy": line.occupancy,
        "unit": line.unit,
        "colony": isolate.colony,
        "recorded_by": isolate.recorded_by.get_username(),
        "recorded_at": isolate.recorded_at.isoformat() if isolate.recorded_at else None,
    }


def identification_content(identification):
    laboratory = identification.contract_laboratory
    return {
        "id": identification.pk,
        "level": identification.level,
        "organism": identification.organism,
        "genus": identification.genus,
        "species": identification.species,
        "gram": identification.gram,
        "form": identification.form,
        "method": identification.method,
        "system": identification.system,
        "confidence": identification.confidence,
        "identified_on": identification.identified_on.isoformat(),
        "contract_laboratory": laboratory.code if laboratory else None,
        "report_reference": identification.report_reference,
        "note": identification.note,
        "replaces": identification.replaces_id,
        "reason": identification.reason,
        "recorded_by": identification.recorded_by.get_username(),
        "recorded_at": identification.recorded_at.isoformat()
        if identification.recorded_at
        else None,
    }


# Isolates -------------------------------------------------------------------------------------


@transaction.atomic
def record_isolate(*, actor, sample, line, colony):
    """Record an isolate picked from ``sample``'s plate for the count ``line``, whose current
    reading shows growth."""
    require_role(actor, ANALYST)
    colony = (colony or "").strip()
    if not colony:
        raise ValidationError({"colony": "Describe the colony."})
    lock_account(actor)
    locked = Sample.objects.select_for_update().select_related("point").get(pk=sample.pk)
    if locked.no_reading or locked.state == Sample.State.AWAITING_READINGS:
        raise ValidationError(
            f"{locked.identifier} has no readings: an isolate is taken from a count that shows "
            "growth."
        )
    wanted = getattr(line, "pk", line)
    reading = next((r for r in growth_readings(locked) if r.line_id == wanted), None)
    if reading is None:
        raise ValidationError({"line": "Choose a count in CFU of this sample that shows growth."})
    isolate = Isolate(sample=locked, line=reading.line, colony=colony, recorded_by=actor)
    isolate.full_clean()
    isolate.save()
    record_event(
        actor=actor,
        action="monitoring_isolate.recorded",
        obj=isolate,
        after={**isolate_content(isolate), "reading": reading_content(reading)},
    )
    return isolate


# Identifications ------------------------------------------------------------------------------


def _name(value, pattern, field, example):
    value = _words(value)
    if value and not pattern.match(value):
        raise ValidationError({field: f"Use letters only, for example {example}."})
    return value


def identification_values(values, isolate):
    """``values`` checked and tidied as an identification of ``isolate`` stores them: the genus
    capitalised, the species in lower case, what each level needs and nothing it does not."""
    level = values.get("level") or ""
    if level not in LEVEL.values:
        raise ValidationError({"level": "Choose what the isolate was identified to."})
    genus = _name(values.get("genus"), GENUS, "genus", "Staphylococcus")
    species = _name(values.get("species"), SPECIES, "species", "epidermidis")
    genus = genus[:1].upper() + genus[1:].lower()
    species = species.lower()
    gram = values.get("gram") or ""
    form = values.get("form") or ""
    method = values.get("method") or ""
    note = (values.get("note") or "").strip()
    errors = {}
    if gram not in Identification.Gram.values:
        errors["gram"] = "Choose the Gram stain."
    if form not in Identification.Form.values:
        errors["form"] = "Choose the cell form."
    if method not in Identification.Method.values:
        errors["method"] = "Choose the method."
    if level in (LEVEL.SPECIES, LEVEL.GENUS) and not genus:
        errors["genus"] = "Enter the genus."
    if level == LEVEL.SPECIES and not species:
        errors["species"] = "Enter the species."
    if level != LEVEL.SPECIES and species:
        errors["species"] = "Leave the species empty unless the isolate was identified to species."
    if level in (LEVEL.CHARACTERISED, LEVEL.NONE) and genus:
        errors["genus"] = "Leave the genus empty unless the isolate was identified to genus."
    if level == LEVEL.CHARACTERISED and not form:
        errors["form"] = "Record the cell form seen."
    if level != LEVEL.NONE and not method:
        errors["method"] = "Choose the method used."
    if level == LEVEL.NONE and not note:
        errors["note"] = "State why the isolate was not identified."
    identified_on = values.get("identified_on")
    if identified_on is None:
        errors["identified_on"] = "Enter the day of the result."
    elif identified_on > timezone.localdate():
        errors["identified_on"] = "The day of the result cannot be in the future."
    elif identified_on < timezone.localtime(isolate.sample.taken_at).date():
        errors["identified_on"] = "The day of the result cannot be before the sample was taken."
    if errors:
        raise ValidationError(errors)
    laboratory = values.get("contract_laboratory")
    return {
        "level": level,
        "genus": genus,
        "species": species,
        "gram": gram,
        "form": form,
        "method": method,
        "system": _words(values.get("system")),
        "confidence": _words(values.get("confidence")),
        "identified_on": identified_on,
        "contract_laboratory": laboratory,
        "report_reference": _words(values.get("report_reference")),
        "note": note,
    }


@transaction.atomic
def record_identification(*, actor, isolate, expected_revision, reason="", **values):
    """Record what ``isolate`` was identified as. A later identification replaces the current
    one, with ``reason``; the earlier one is kept as it was."""
    require_role(actor, ANALYST)
    lock_account(actor)
    locked = Isolate.objects.select_for_update().select_related("sample", "line").get(pk=isolate.pk)
    _check_revision(locked, expected_revision)
    current = current_identification(locked)
    reason = (reason or "").strip() if current else ""
    if current and not reason:
        raise ValidationError({"reason": "State why this identification replaces the earlier one."})
    cleaned = identification_values(values, locked)
    if current and all(getattr(current, name) == cleaned[name] for name in IDENTIFICATION_FIELDS):
        raise ValidationError("Nothing was changed.")
    identification = Identification(
        isolate=locked, replaces=current, reason=reason, recorded_by=actor, **cleaned
    )
    identification.full_clean()
    identification.save()
    locked.revision += 1
    locked.save(update_fields=["revision"])
    record_event(
        actor=actor,
        action="monitoring_isolate.identification_recorded",
        obj=locked,
        before={"identification": identification_content(current)} if current else None,
        after={"identification": identification_content(identification)},
        reason=reason,
    )
    return identification


def review_denial(actor, isolate, identification):
    """Why ``actor`` cannot review ``identification`` of ``isolate`` now, or ""."""
    if identification is None:
        return f"{isolate.identifier} has no identification yet."
    if identification.state == Identification.State.REVIEWED:
        return f"The identification of {isolate.identifier} is already reviewed."
    if actor.pk in (isolate.recorded_by_id, identification.recorded_by_id):
        return INDEPENDENT_IDENTIFICATION_REVIEW
    return ""


def frozen_identification(identification):
    from catalog.services import digest

    isolate = identification.isolate
    reading = current_readings(isolate.sample).filter(line=isolate.line).first()
    content = {
        "schema": "oq.isolate-identification/1",
        "isolate": isolate_content(isolate),
        "reading": reading_content(reading) if reading else None,
        "identification": identification_content(identification),
    }
    return content, digest(content)


@sensitive_variables("pin")
def review_identification(*, actor, pin, identification, expected_revision, reason):
    """Review the current identification of an isolate with a signature that freezes it."""

    def lock():
        # The isolate first: recording a later identification holds it, so one never replaces
        # the identification while it is being reviewed.
        Isolate.objects.select_for_update().get(pk=identification.isolate_id)

    def apply(locked):
        if locked.state != Identification.State.AWAITING_REVIEW:
            raise ValidationError(
                f"The identification of {locked.isolate.identifier} is already reviewed."
            )
        if Identification.objects.filter(replaces=locked).exists():
            raise ValidationError(
                "A later identification replaces this one: review the current identification."
            )
        isolate = locked.isolate
        if actor.pk in (isolate.recorded_by_id, locked.recorded_by_id):
            raise PermissionDenied(INDEPENDENT_IDENTIFICATION_REVIEW)
        locked.content, locked.content_hash = frozen_identification(locked)
        locked.state = Identification.State.REVIEWED
        locked.reviewed_at = locked._signing_timestamp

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


# Investigations -------------------------------------------------------------------------------


def isolates_of(samples):
    """The isolates of ``samples``, with each one's current identification as ``current``."""
    isolates = list(
        Isolate.objects.filter(sample__in=[s.pk for s in samples])
        .select_related("sample__point", "line", "recorded_by")
        .order_by("pk")
    )
    current = {
        i.isolate_id: i
        for i in Identification.objects.filter(
            isolate__in=[i.pk for i in isolates], replaced_by__isnull=True
        ).select_related("contract_laboratory", "recorded_by")
    }
    for isolate in isolates:
        isolate.current = current.get(isolate.pk)
    return isolates


def seen(samples):
    """The isolates of ``samples`` as a page shows them, in a short digest: each isolate with
    its current identification and that identification's state. A signature that freezes them
    compares it with what its page showed."""
    parts = sorted(
        f"{i.pk}:{i.current.pk if i.current else 0}:{i.current.state if i.current else ''}"
        for i in isolates_of(samples)
    )
    return hashlib.sha256("|".join(parts).encode()).hexdigest()


def lock(samples):
    """Lock the isolates of ``samples`` in id order (after the samples, before what freezes
    them), so that none is identified, replaced or reviewed meanwhile."""
    list(
        Isolate.objects.select_for_update(no_key=True)
        .filter(sample__in=[s.pk for s in samples])
        .order_by("pk")
        .values_list("pk", flat=True)
    )


def unidentified(samples):
    """The isolates of ``samples`` with no reviewed current identification."""
    return [i for i in isolates_of(samples) if not is_identified(i.current)]


def authors(samples):
    """Who recorded an isolate of ``samples`` or an identification of one."""
    isolates = Isolate.objects.filter(sample__in=[s.pk for s in samples])
    ids = set(isolates.values_list("recorded_by_id", flat=True))
    ids.update(
        Identification.objects.filter(isolate__in=isolates).values_list("recorded_by_id", flat=True)
    )
    return ids


def frozen_isolates(samples):
    """The isolates of ``samples`` with the identification each has, as an investigation's
    conclusion freezes them."""
    return [
        {
            **isolate_content(isolate),
            "identification": identification_content(isolate.current) if isolate.current else None,
            "identification_hash": isolate.current.content_hash if isolate.current else "",
        }
        for isolate in isolates_of(samples)
    ]
