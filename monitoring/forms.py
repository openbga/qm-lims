from django import forms
from django.conf import settings

from catalog.forms import AssessmentChoice, GroupedForm, _text, reason_field
from core.forms import LocalDateTimeInput
from core.lookups import RemoteSelect, user_label
from laboratory.forms import SigningForm

from . import services
from .models import UNITS, Investigation, LimitLine, Limits, Occupancy, Point, Sample

TZ = settings.TIME_ZONE


def _help(model, name):
    return model._meta.get_field(name).help_text


def _decimal(label, help_text="", required=True, unit=None, minimum=None):
    attrs = {}
    if unit:
        attrs["unit"] = unit
    if minimum is not None:
        attrs["min"] = minimum
    return forms.DecimalField(
        label=label,
        max_digits=20,
        decimal_places=8,
        required=required,
        help_text=help_text,
        widget=forms.NumberInput(attrs=attrs or None),
    )


class PointForm(GroupedForm):
    code = forms.CharField(
        max_length=40,
        help_text=_help(Point, "code") + " It cannot be changed later.",
        validators=Point._meta.get_field("code").validators,
    )
    name = forms.CharField(max_length=160, help_text=_help(Point, "name"))
    area = forms.CharField(max_length=120, help_text=_help(Point, "area"))
    kind = forms.ChoiceField(label="Kind", choices=Point.Kind.choices)
    description = _text("Description", required=False, help_text=_help(Point, "description"))
    reason = reason_field("Reason")
    groups = [
        ("Point", ["code", "name", "area", "kind", "description"]),
        ("Change control", ["reason"]),
    ]

    def values(self):
        return {name: self.cleaned_data[name] for name in services.POINT_FIELDS}


class ReasonForm(forms.Form):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    reason = reason_field("Reason")


class LimitsForm(GroupedForm):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput, required=False)
    classification = forms.CharField(
        max_length=60, required=False, help_text=_help(Limits, "classification")
    )
    rationale = _text("Basis of the limits", help_text=_help(Limits, "rationale"))
    reason = reason_field()
    groups = [("Limits", ["classification", "rationale"]), ("Change control", ["reason"])]

    def values(self):
        return {name: self.cleaned_data[name] for name in services.LIMIT_FIELDS}


class LineForm(GroupedForm):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    code = forms.SlugField(
        label="Parameter code", max_length=60, help_text=_help(LimitLine, "code")
    )
    name = forms.CharField(
        label="Parameter",
        max_length=160,
        help_text="What is measured, for example Viable particles, Total organic carbon or "
        "Particles ≥ 0.5 µm.",
    )
    unit = forms.ChoiceField(choices=UNITS)
    result_type = forms.ChoiceField(
        label="Result type",
        choices=LimitLine.ResultType.choices,
        widget=forms.RadioSelect,
        initial=LimitLine.ResultType.COUNT,
        help_text="Count: colonies or particles counted, a whole number. Numeric: a measured "
        "value such as conductivity or TOC.",
    )
    direction = forms.ChoiceField(
        label="Limits are",
        choices=LimitLine._meta.get_field("direction").choices,
        widget=forms.RadioSelect,
        initial="max",
        help_text="Not more than: a result above a level is an excursion (counts, TOC). Not "
        "less than: a result below it is one (for example steam dryness).",
    )
    alert = _decimal("Alert level", _help(LimitLine, "alert"), required=False)
    action = _decimal("Action limit", _help(LimitLine, "action"))
    occupancy = forms.ChoiceField(
        label="Applies to samples",
        choices=LimitLine._meta.get_field("occupancy").choices,
        initial="any",
        help_text=_help(LimitLine, "occupancy"),
    )
    reason = reason_field()
    groups = [
        ("Parameter", ["code", "name", "unit", "result_type"]),
        ("Limits", ["direction", "alert", "action", "occupancy"]),
        ("Change control", ["reason"]),
    ]

    def values(self):
        return {name: self.cleaned_data[name] for name in services.LINE_FIELDS}


class PointChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.code} · {obj.name} · {obj.area}"


class SamplerChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return user_label(obj)


class SampleForm(GroupedForm):
    point = PointChoice(
        queryset=None,
        widget=RemoteSelect("monitoring-points"),
        help_text="A point in use with approved limits.",
    )
    taken_at = forms.DateTimeField(
        label=f"Taken ({TZ})",
        widget=LocalDateTimeInput(),
        help_text="When the sample was taken: for a settle plate, when the exposure ended. The "
        "point's limits in force at that moment judge it.",
    )
    taken_by = SamplerChoice(
        label="Taken by",
        queryset=None,
        widget=RemoteSelect("analysts"),
        help_text="The analyst who took the sample.",
    )
    occupancy = forms.ChoiceField(
        choices=Occupancy.choices,
        widget=forms.RadioSelect,
        initial=Occupancy.NOT_APPLICABLE,
        help_text=_help(Sample, "occupancy"),
    )
    note = _text("Note", required=False, help_text=_help(Sample, "note"))
    groups = [("Sample", ["point", "taken_at", "taken_by", "occupancy", "note"])]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["point"].queryset = services.sampled_points()
        self.fields["taken_by"].queryset = services.samplers()


QUALIFIERS = [("", "="), ("<", "<"), (">", ">")]


class ReadingsForm(GroupedForm):
    """One value (and how it is reported) for each parameter of the sample not yet read, and,
    while nothing is read, why there is no reading."""

    expected_revision = forms.IntegerField(widget=forms.HiddenInput)

    def __init__(self, *args, lines=(), allow_no_reading=True, **kwargs):
        super().__init__(*args, **kwargs)
        self.lines = list(lines)
        self.groups = []
        for line in self.lines:
            count = line.result_type == LimitLine.ResultType.COUNT
            self.fields[f"qualifier_{line.pk}"] = forms.ChoiceField(
                label="Reported as",
                choices=QUALIFIERS,
                required=False,
                help_text="Equal to the value, less than it (below what the method detects or "
                "counts) or more than it (too many to count).",
            )
            self.fields[f"value_{line.pk}"] = _decimal(
                "Value",
                limit_text(line),
                required=False,
                unit=line.unit,
                minimum=0 if count else None,
            )
            self.groups.append((line_title(line), [f"qualifier_{line.pk}", f"value_{line.pk}"]))
        if allow_no_reading:
            self.fields["no_reading"] = _text(
                "Why there is no reading",
                required=False,
                help_text=_help(Sample, "no_reading") + " Leave empty when you enter readings.",
            )
            self.groups.append(("No reading", ["no_reading"]))

    def clean(self):
        data = super().clean()
        for line in self.lines:
            if data.get(f"qualifier_{line.pk}") and data.get(f"value_{line.pk}") is None:
                self.add_error(f"value_{line.pk}", "Enter the value it is reported against.")
        return data

    def values(self):
        return {
            line.pk: (
                self.cleaned_data.get(f"qualifier_{line.pk}") or "",
                self.cleaned_data.get(f"value_{line.pk}"),
            )
            for line in self.lines
        }


class CorrectionForm(GroupedForm):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    qualifier = forms.ChoiceField(label="Reported as", choices=QUALIFIERS, required=False)
    value = _decimal("Value")
    reason = reason_field("Reason for the correction")
    groups = [("Corrected reading", ["qualifier", "value"]), ("Change control", ["reason"])]

    def __init__(self, *args, line=None, **kwargs):
        super().__init__(*args, **kwargs)
        if line is not None:
            self.fields["value"].widget.attrs["unit"] = line.unit
            self.fields["value"].help_text = limit_text(line)


class ExcursionsForm(GroupedForm):
    """The excursions to investigate: ``choices`` are (reading id, label)."""

    expected_revision = forms.IntegerField(widget=forms.HiddenInput, required=False)
    excursions = forms.TypedMultipleChoiceField(
        label="Excursions",
        coerce=int,
        widget=forms.CheckboxSelectMultiple,
        help_text=f"The readings this investigation covers, at most {services.MAX_EXCURSIONS}.",
    )
    reason = reason_field("Reason")
    groups = [("Excursions", ["excursions"]), ("Change control", ["reason"])]

    def __init__(self, *args, choices=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["excursions"].choices = list(choices)


class FindingsForm(GroupedForm):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    laboratory_check = _text(
        "Laboratory and sampling check",
        help_text=_help(Investigation, "laboratory_check"),
        required=False,
    )
    identification = _text(
        "Microorganisms identified",
        help_text=_help(Investigation, "identification"),
        required=False,
    )
    cause = _text("Cause", help_text=_help(Investigation, "cause"), required=False)
    effect = _text(
        "Products and lots affected", help_text=_help(Investigation, "effect"), required=False
    )
    actions = _text("Actions", help_text=_help(Investigation, "actions"), required=False)
    quality_reference = forms.CharField(
        label="Quality-system reference",
        max_length=200,
        required=False,
        help_text=_help(Investigation, "quality_reference"),
    )
    impact_assessment = AssessmentChoice(
        label="Impact assessment",
        queryset=None,
        required=False,
        widget=RemoteSelect("impact-assessments"),
        help_text="Optional: the impact assessment that holds and decides on the lots affected. "
        "It must be concluded before the investigation is.",
    )
    reason = reason_field()
    groups = [
        ("Findings", ["laboratory_check", "identification", "cause", "effect"]),
        ("Follow-up", ["actions", "quality_reference", "impact_assessment"]),
        ("Change control", ["reason"]),
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["impact_assessment"].queryset = services.assessment_choices()

    def values(self):
        return {name: self.cleaned_data[name] for name in services.FINDING_FIELDS}


class ConcludeForm(SigningForm):
    outcome = forms.ChoiceField(
        label="Outcome",
        choices=Investigation.Outcome.choices,
        widget=forms.RadioSelect,
        help_text="Confirmed: the area or utility was beyond its level or limit, and the actions "
        "say what was done. Not confirmed: the investigation found a sampling or laboratory "
        "error that explains the result.",
    )
    conclusion = _text(
        "Conclusion",
        rows=4,
        help_text="What the investigation concludes about the excursions and the products made "
        "meanwhile.",
    )


def limit_text(line):
    """A line's alert level and action limit in words, for a page or a field's help."""
    from catalog.units import plain

    words = line.get_direction_display().lower()
    parts = []
    if line.alert is not None:
        parts.append(f"alert level {words} {plain(line.alert)} {line.unit}")
    parts.append(f"action limit {words} {plain(line.action)} {line.unit}")
    text = ", ".join(parts)
    return text[:1].upper() + text[1:] + "."


def line_title(line):
    if line.occupancy == "any":
        return f"{line.name} ({line.unit})"
    return f"{line.name} ({line.unit}), {line.get_occupancy_display().lower()}"
