"""What a microorganism picked from a plate was identified as: the levels, Gram stains, cell
forms and methods an identification records, the checks it passes and the content its review
freezes. Shared by the isolates of monitoring samples (``monitoring.isolates``) and of a lot's
tests (``analytical.isolates``); each keeps its own tables, locks, review and gates.

Which colonies to pick, to what level and by which method they are identified, and what an
organism means for an area or a product are the laboratory's decisions: nothing here judges an
organism.
"""

import re

from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q
from django.utils import timezone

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


class State(models.TextChoices):
    AWAITING_REVIEW = "awaiting_review", "Awaiting review"
    REVIEWED = "reviewed", "Reviewed"


class Level(models.TextChoices):
    SPECIES = "species", "Species"
    GENUS = "genus", "Genus"
    CHARACTERISED = "characterised", "Gram stain and cell form only"
    NONE = "none", "Not identified"


class Gram(models.TextChoices):
    NOT_STAINED = "", "Not stained"
    POSITIVE = "positive", "Gram-positive"
    NEGATIVE = "negative", "Gram-negative"
    VARIABLE = "variable", "Gram-variable"


class Form(models.TextChoices):
    NOT_RECORDED = "", "Not recorded"
    COCCI = "cocci", "Cocci"
    RODS = "rods", "Rods"
    SPORE_RODS = "spore_rods", "Spore-forming rods"
    YEAST = "yeast", "Yeast"
    MOULD = "mould", "Mould"
    OTHER = "other", "Other"


class Method(models.TextChoices):
    NONE = "", "None"
    MALDI = "maldi", "MALDI-TOF mass spectrometry"
    BIOCHEMICAL = "biochemical", "Biochemical or phenotypic panel"
    SEQUENCING = "sequencing", "Gene sequencing (such as 16S rRNA or ITS)"
    MICROSCOPY = "microscopy", "Gram stain and microscopy"
    OTHER = "other", "Other (described in the note)"


def characterised(gram, form):
    """A Gram stain and cell form in words, for example "Gram-positive cocci" or "Mould"."""
    words = []
    if gram:
        words.append(Gram(gram).label)
    if form:
        label = Form(form).label
        words.append(label.lower() if words else label)
    return " ".join(words) or "Not characterised"


class IdentificationRecord(models.Model):
    """What an isolate was identified as, how and when, reviewed with a signature by a reviewer
    who recorded neither the isolate nor this identification. A later identification (a more
    discriminating method, a result from a contract laboratory, a correction) replaces it with a
    reason; the earlier one stays. A concrete table adds its ``isolate`` and the constraints of
    ``identification_constraints``."""

    State = State
    Level = Level
    Gram = Gram
    Form = Form
    Method = Method

    level = models.CharField("Identified to", max_length=16, choices=Level.choices)
    genus = models.CharField(
        max_length=80, blank=True, help_text="The genus, for example Staphylococcus."
    )
    species = models.CharField(
        max_length=80,
        blank=True,
        help_text="The species epithet, for example epidermidis; left empty at genus level.",
    )
    gram = models.CharField(
        "Gram stain", max_length=10, choices=Gram.choices, blank=True, default=""
    )
    form = models.CharField(
        "Cell form", max_length=12, choices=Form.choices, blank=True, default=""
    )
    method = models.CharField(max_length=12, choices=Method.choices, blank=True, default="")
    system = models.CharField(
        "System and library",
        max_length=160,
        blank=True,
        help_text="The instrument or kit and the version of the library or database it matched "
        "against, where the method uses one.",
    )
    confidence = models.CharField(
        "Score or match",
        max_length=80,
        blank=True,
        help_text="The score, probability or match the method reports, as it reports it.",
    )
    identified_on = models.DateField(
        "Identified on", help_text="The day the identification result was obtained."
    )
    contract_laboratory = models.ForeignKey(
        "laboratory.ContractLaboratory",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="+",
        verbose_name="Contract laboratory",
    )
    report_reference = models.CharField(
        "Report reference",
        max_length=120,
        blank=True,
        help_text="The contract laboratory's report or sample number.",
    )
    note = models.TextField(
        blank=True,
        help_text="Anything the reviewer needs; why the isolate was not identified (no growth "
        "on subculture, lost) when it was not.",
    )
    replaces = models.OneToOneField(
        "self",
        null=True,
        blank=True,
        on_delete=models.PROTECT,
        related_name="replaced_by",
        verbose_name="Replaces",
    )
    reason = models.TextField("Why it replaces the earlier identification", blank=True)
    recorded_by = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+"
    )
    recorded_at = models.DateTimeField(auto_now_add=True)
    state = models.CharField(max_length=16, choices=State.choices, default=State.AWAITING_REVIEW)
    reviewed_at = models.DateTimeField(null=True, blank=True)
    content = models.JSONField(null=True, blank=True)
    content_hash = models.CharField(max_length=64, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        abstract = True

    def __str__(self):
        return f"{self.isolate.identifier}: {self.organism}"

    @property
    def organism(self):
        """The organism in words: the species, the genus, the Gram stain and cell form, or that
        it was not identified."""
        match self.level:
            case Level.SPECIES:
                return f"{self.genus} {self.species}"
            case Level.GENUS:
                return f"{self.genus} sp."
            case Level.CHARACTERISED:
                return characterised(self.gram, self.form)
        return "Not identified"

    @property
    def is_reviewed(self):
        return self.state == State.REVIEWED


def identification_constraints(prefix):
    """The constraints of an identification table, named after its app."""
    return [
        # One first identification of an isolate; later ones chain from it.
        models.UniqueConstraint(
            fields=["isolate"],
            condition=Q(replaces__isnull=True),
            name=f"{prefix}_identification_one_first",
        ),
        models.CheckConstraint(
            condition=Q(replaces__isnull=True, reason="")
            | Q(replaces__isnull=False) & ~Q(reason__regex=r"^\s*$"),
            name=f"{prefix}_identification_replacement_reason",
        ),
        models.CheckConstraint(
            condition=Q(level="species") & ~Q(genus="") & ~Q(species="") & ~Q(method="")
            | Q(level="genus", species="") & ~Q(genus="") & ~Q(method="")
            | Q(level="characterised", genus="", species="") & ~Q(form="") & ~Q(method="")
            | Q(level="none", genus="", species="") & ~Q(note__regex=r"^\s*$"),
            name=f"{prefix}_identification_level",
        ),
        models.CheckConstraint(
            condition=Q(
                state="awaiting_review",
                reviewed_at__isnull=True,
                content__isnull=True,
                content_hash="",
            )
            | Q(
                ~Q(content_hash=""),
                state="reviewed",
                reviewed_at__isnull=False,
                content__isnull=False,
            ),
            name=f"{prefix}_identification_states",
        ),
    ]


def _words(value):
    return " ".join((value or "").split())


def _name(value, pattern, field, example):
    value = _words(value)
    if value and not pattern.match(value):
        raise ValidationError({field: f"Use letters only, for example {example}."})
    return value


def identification_values(values, earliest):
    """``values`` checked and tidied as an identification stores them: the genus capitalised,
    the species in lower case, what each level needs and nothing it does not. The day of the
    result is neither in the future nor before ``earliest``, the day the sample was taken."""
    level = values.get("level") or ""
    if level not in Level.values:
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
    if gram not in Gram.values:
        errors["gram"] = "Choose the Gram stain."
    if form not in Form.values:
        errors["form"] = "Choose the cell form."
    if method not in Method.values:
        errors["method"] = "Choose the method."
    if level in (Level.SPECIES, Level.GENUS) and not genus:
        errors["genus"] = "Enter the genus."
    if level == Level.SPECIES and not species:
        errors["species"] = "Enter the species."
    if level != Level.SPECIES and species:
        errors["species"] = "Leave the species empty unless the isolate was identified to species."
    if level in (Level.CHARACTERISED, Level.NONE) and genus:
        errors["genus"] = "Leave the genus empty unless the isolate was identified to genus."
    if level == Level.CHARACTERISED and not form:
        errors["form"] = "Record the cell form seen."
    if level != Level.NONE and not method:
        errors["method"] = "Choose the method used."
    if level == Level.NONE and not note:
        errors["note"] = "State why the isolate was not identified."
    identified_on = values.get("identified_on")
    if identified_on is None:
        errors["identified_on"] = "Enter the day of the result."
    elif identified_on > timezone.localdate():
        errors["identified_on"] = "The day of the result cannot be in the future."
    elif identified_on < earliest:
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


def unchanged(current, cleaned):
    """Whether ``cleaned`` repeats the ``current`` identification field for field."""
    return current is not None and all(
        getattr(current, name) == cleaned[name] for name in IDENTIFICATION_FIELDS
    )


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


def review_denial(actor, isolate, identification):
    """Why ``actor`` cannot review ``identification`` of ``isolate`` now, or ""."""
    if identification is None:
        return f"{isolate.identifier} has no identification yet."
    if identification.state == State.REVIEWED:
        return f"The identification of {isolate.identifier} is already reviewed."
    if actor.pk in (isolate.recorded_by_id, identification.recorded_by_id):
        return INDEPENDENT_IDENTIFICATION_REVIEW
    return ""


def review_refusal(actor, identification, replaced):
    """Why the locked ``identification`` cannot be reviewed by ``actor``, raised: it is already
    reviewed, a later one replaces it (``replaced``), or ``actor`` recorded it or its isolate."""
    from django.core.exceptions import PermissionDenied

    if identification.state != State.AWAITING_REVIEW:
        raise ValidationError(
            f"The identification of {identification.isolate.identifier} is already reviewed."
        )
    if replaced:
        raise ValidationError(
            "A later identification replaces this one: review the current identification."
        )
    if actor.pk in (identification.isolate.recorded_by_id, identification.recorded_by_id):
        raise PermissionDenied(INDEPENDENT_IDENTIFICATION_REVIEW)
