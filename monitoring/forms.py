from datetime import date

from django import forms
from django.conf import settings

from catalog.forms import AssessmentChoice, GroupedForm, _text, reason_field
from core.forms import LocalDateTimeInput
from core.lookups import RemoteSelect, user_label
from laboratory.forms import SigningForm, date_field

from . import services
from .models import (
    TREND_SETTINGS,
    UNITS,
    WEEKDAYS,
    Identification,
    Investigation,
    Isolate,
    LimitLine,
    Limits,
    Missed,
    Occupancy,
    Point,
    Route,
    Sample,
    Schedule,
    TrendRule,
)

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


def _setting(label, low, high):
    """A whole-number setting of a trend rule, refused outside its range in the words the
    service uses."""
    message = f"Enter a whole number from {low} to {high}."
    return forms.IntegerField(
        label=label,
        required=False,
        min_value=low,
        max_value=high,
        error_messages={"min_value": message, "max_value": message, "invalid": message},
    )


class TrendRulesForm(GroupedForm):
    """The trend rules of a draft limits version and their settings."""

    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    trend_rules = forms.MultipleChoiceField(
        label="Trend rules",
        choices=TrendRule.choices,
        required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text="The patterns that raise a trend alert, judged for each parameter separately "
        "and for samples at rest and in operation separately. Choose none to judge each reading "
        "only against its alert level and action limit.",
    )
    row_count = _setting("Samples in a row", 2, 10)
    frequent_count = _setting("Excursions", 2, 20)
    frequent_days = _setting("Within days", 1, 366)
    action_count = _setting("Action-limit excursions", 2, 10)
    action_days = _setting("Within days", 1, 366)
    drift_count = _setting("Results in a row", 5, 10)
    reason = reason_field()
    groups = [
        ("Trend rules", ["trend_rules"]),
        ("Excursions in a row", ["row_count"]),
        ("Excursions within a number of days", ["frequent_count", "frequent_days"]),
        ("Action-limit excursions within a number of days", ["action_count", "action_days"]),
        ("Results in a row each nearer the limit", ["drift_count"]),
        ("Change control", ["reason"]),
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for name in services.TREND_FIELDS[1:]:
            self.fields[name].help_text = _help(Limits, name)

    def clean(self):
        data = super().clean()
        chosen = set(data.get("trend_rules") or ())
        for rule, fields in TREND_SETTINGS.items():
            if rule.value not in chosen:
                continue
            for name, _, _ in fields:
                if data.get(name) is None and name not in self.errors:
                    self.add_error(name, f"Needed for the rule “{rule.label}”.")
        return data

    def values(self):
        return {name: self.cleaned_data.get(name) for name in services.TREND_FIELDS}


class ExcursionsForm(GroupedForm):
    """The excursions and trend alerts to investigate: ``choices`` and ``alert_choices`` are
    (reading id, label). A list with nothing to choose is left out."""

    expected_revision = forms.IntegerField(widget=forms.HiddenInput, required=False)
    excursions = forms.TypedMultipleChoiceField(
        label="Excursions",
        coerce=int,
        required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text=f"The readings this investigation covers, at most {services.MAX_EXCURSIONS}.",
    )
    alerts = forms.TypedMultipleChoiceField(
        label="Trend alerts",
        coerce=int,
        required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text="The readings whose trend alert this investigation covers, at most "
        f"{services.MAX_EXCURSIONS}.",
    )
    reason = reason_field("Reason")
    groups = [
        ("Excursions", ["excursions"]),
        ("Trend alerts", ["alerts"]),
        ("Change control", ["reason"]),
    ]

    def __init__(self, *args, choices=(), alert_choices=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["excursions"].choices = list(choices)
        self.fields["alerts"].choices = list(alert_choices)
        for name, found in (("excursions", choices), ("alerts", alert_choices)):
            if not found:
                del self.fields[name]
        self.groups = [
            (legend, names)
            for legend, names in type(self).groups
            if all(name in self.fields for name in names)
        ]

    def clean(self):
        data = super().clean()
        if not data.get("excursions") and not data.get("alerts") and not self.errors:
            raise forms.ValidationError("Choose at least one excursion or trend alert.")
        return data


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
    # The isolates of the covered samples as the page showed them (``isolates.seen``): signing
    # is refused if any was recorded, replaced or reviewed since.
    isolates = forms.CharField(widget=forms.HiddenInput)
    outcome = forms.ChoiceField(
        label="Outcome",
        choices=Investigation.Outcome.choices,
        widget=forms.RadioSelect,
        help_text="Confirmed: the area or utility was beyond its level or limit, or the adverse "
        "trend is real, and the actions say what was done. Not confirmed: the investigation "
        "found a sampling or laboratory error that explains the results.",
    )
    conclusion = _text(
        "Conclusion",
        rows=4,
        help_text="What the investigation concludes about the excursions and trend alerts and the "
        "products made meanwhile.",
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


class ScheduleForm(GroupedForm):
    occupancy = forms.ChoiceField(
        choices=Occupancy.choices,
        widget=forms.RadioSelect,
        help_text=_help(Schedule, "occupancy"),
    )
    every = forms.IntegerField(
        label="Every",
        min_value=1,
        max_value=366,
        initial=1,
        help_text="With the unit below: every 1 day, every 2 weeks, every 3 months. From 1 to "
        "366 days, 52 weeks or 24 months.",
    )
    unit = forms.ChoiceField(label="Unit", choices=Schedule.Unit.choices, initial="week")
    weekdays = forms.MultipleChoiceField(
        label="Days sampled",
        choices=WEEKDAYS,
        required=False,
        initial=[day for day, _ in WEEKDAYS],
        widget=forms.CheckboxSelectMultiple,
        help_text=_help(Schedule, "weekdays") + " Ignored for weeks and months.",
    )
    starts_on = date_field(label="First day", help_text=_help(Schedule, "starts_on"))
    basis = _text("Basis of the frequency", help_text=_help(Schedule, "basis"))
    reason = reason_field("Reason")
    groups = [
        ("Samples", ["occupancy"]),
        ("Frequency", ["every", "unit", "weekdays", "starts_on", "basis"]),
        ("Change control", ["reason"]),
    ]

    def values(self):
        data = {name: self.cleaned_data[name] for name in services.SCHEDULE_FIELDS}
        data["weekdays"] = "".join(sorted(self.cleaned_data["weekdays"] or []))
        return data


class MissedForm(GroupedForm):
    """Why the samples of the chosen missed periods were not taken: ``choices`` are (first day
    as YYYY-MM-DD, label)."""

    periods = forms.TypedMultipleChoiceField(
        label="Missed samples",
        coerce=date.fromisoformat,
        widget=forms.CheckboxSelectMultiple,
        help_text=f"The periods this reason explains, at most {services.MAX_MISSED}.",
    )
    reason = _text("Why it was not taken", help_text=_help(Missed, "reason"))
    quality_reference = forms.CharField(
        label="Quality-system reference",
        max_length=200,
        required=False,
        help_text=_help(Missed, "quality_reference"),
    )
    groups = [("Missed samples", ["periods"]), ("Reason", ["reason", "quality_reference"])]

    def __init__(self, *args, choices=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["periods"].choices = list(choices)


class RouteForm(GroupedForm):
    code = forms.CharField(
        max_length=40,
        help_text=_help(Route, "code") + " It cannot be changed later.",
        validators=Route._meta.get_field("code").validators,
    )
    name = forms.CharField(max_length=160, help_text=_help(Route, "name"))
    description = _text("Description", required=False, help_text=_help(Route, "description"))
    reason = reason_field("Reason")
    groups = [("Route", ["code", "name", "description"]), ("Change control", ["reason"])]

    def values(self):
        return {name: self.cleaned_data[name] for name in services.ROUTE_FIELDS}


class StopForm(GroupedForm):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    point = PointChoice(
        queryset=None,
        widget=RemoteSelect("monitoring-points"),
        help_text="A point in use with approved limits.",
    )
    position = forms.IntegerField(
        label="Place in the order",
        min_value=1,
        required=False,
        help_text="1 is sampled first. Leave empty to add it at the end.",
    )
    reason = reason_field()
    groups = [("Point", ["point", "position"]), ("Change control", ["reason"])]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["point"].queryset = services.sampled_points()


class OrderForm(GroupedForm):
    """A place for each point of the route: ``stops`` in their current order."""

    expected_revision = forms.IntegerField(widget=forms.HiddenInput)

    def __init__(self, *args, stops=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.stops = list(stops)
        names = []
        for stop in self.stops:
            name = f"place_{stop.pk}"
            self.fields[name] = forms.IntegerField(
                label=f"{stop.point.code} · {stop.point.name}",
                min_value=1,
                initial=stop.position,
            )
            names.append(name)
        self.fields["reason"] = reason_field()
        self.groups = [
            ("Order", names),
            ("Change control", ["reason"]),
        ]

    def places(self):
        return {stop.pk: self.cleaned_data[f"place_{stop.pk}"] for stop in self.stops}


class RouteLogForm(GroupedForm):
    """The samples taken on a route: who took them and in which state, then each point sampled
    (``rows``: (stop, note on what is due, checked)) with its own time where it differs."""

    taken_at = forms.DateTimeField(
        label=f"Taken ({TZ})",
        widget=LocalDateTimeInput(),
        help_text="When the samples were taken; give a point its own time below where it differs.",
    )
    taken_by = SamplerChoice(
        label="Taken by",
        queryset=None,
        widget=RemoteSelect("analysts"),
        help_text="The analyst who took the samples.",
    )
    occupancy = forms.ChoiceField(
        choices=Occupancy.choices,
        widget=forms.RadioSelect,
        help_text=_help(Sample, "occupancy"),
    )
    note = _text(
        "Note",
        required=False,
        help_text=_help(Sample, "note") + " It is logged with each sample.",
    )

    # The points the page listed, so that a change of the route meanwhile is refused rather
    # than a ticked point dropped.
    shown = forms.CharField(widget=forms.HiddenInput)

    def __init__(self, *args, rows=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["taken_by"].queryset = services.samplers()
        self.rows = list(rows)
        self.listed = ",".join(str(stop.pk) for stop, _, _ in self.rows)
        self.fields["shown"].initial = self.listed
        self.groups = [("Samples", ["taken_at", "taken_by", "occupancy", "note"])]
        for stop, due, checked in self.rows:
            sampled, own = f"sampled_{stop.pk}", f"taken_{stop.pk}"
            self.fields[sampled] = forms.BooleanField(
                label="Sampled", required=False, initial=checked, help_text=due
            )
            self.fields[own] = forms.DateTimeField(
                label=f"Its own time ({TZ})",
                widget=LocalDateTimeInput(),
                required=False,
                help_text="Leave empty to use the time above.",
            )
            self.groups.append(
                (f"{stop.position}. {stop.point.code} · {stop.point.name}", [sampled, own])
            )

    def clean(self):
        data = super().clean()
        if data.get("shown") != self.listed:
            raise forms.ValidationError(
                "The route's points, or which of them take a sample, changed. Reload the page."
            )
        if not any(data.get(f"sampled_{stop.pk}") for stop, _, _ in self.rows):
            self.add_error(None, "Tick the points sampled.")
        for stop, _, _ in self.rows:
            if data.get(f"taken_{stop.pk}") and not data.get(f"sampled_{stop.pk}"):
                self.add_error(f"sampled_{stop.pk}", "Tick it, or clear its time.")
        return data

    def entries(self):
        common = self.cleaned_data["taken_at"]
        return [
            (stop.point, self.cleaned_data.get(f"taken_{stop.pk}") or common)
            for stop, _, _ in self.rows
            if self.cleaned_data.get(f"sampled_{stop.pk}")
        ]


class IsolateForm(GroupedForm):
    """The count an isolate was picked from, among the sample's counts that show growth, and
    what its colony looks like."""

    line = forms.ChoiceField(
        label="Picked from",
        widget=forms.RadioSelect,
        help_text="The count whose plate the colony was picked from.",
    )
    colony = _text("Colony", help_text=_help(Isolate, "colony"))
    groups = [("Isolate", ["line", "colony"])]

    def __init__(self, *args, readings=(), **kwargs):
        super().__init__(*args, **kwargs)
        from catalog.units import plain

        self.lines = {str(r.line_id): r.line for r in readings}
        self.fields["line"].choices = [
            (str(r.line_id), f"{line_title(r.line)}: {r.qualifier}{plain(r.value)} {r.line.unit}")
            for r in readings
        ]
        if len(self.lines) == 1:
            self.fields["line"].initial = next(iter(self.lines))

    def clean_line(self):
        return self.lines[self.cleaned_data["line"]]


class ContractLaboratoryChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.code} · {obj.name}"


class IdentificationForm(GroupedForm):
    """What an isolate was identified as, by which method and when; replacing the current
    identification asks why."""

    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    level = forms.ChoiceField(
        label="Identified to",
        choices=[
            (Identification.Level.SPECIES, "The species"),
            (Identification.Level.GENUS, "The genus only"),
            (Identification.Level.CHARACTERISED, "Gram stain and cell form only"),
            (Identification.Level.NONE, "Not identified"),
        ],
        widget=forms.RadioSelect,
        help_text="Species or genus when the method named the organism; Gram stain and cell form "
        "only when that is all that was done; not identified when no result could be had.",
    )
    genus = forms.CharField(max_length=80, required=False, help_text=_help(Identification, "genus"))
    species = forms.CharField(
        max_length=80, required=False, help_text=_help(Identification, "species")
    )
    gram = forms.ChoiceField(
        label="Gram stain", choices=Identification.Gram.choices, required=False
    )
    form = forms.ChoiceField(
        label="Cell form",
        choices=Identification.Form.choices,
        required=False,
        help_text="Required when only the Gram stain and cell form were recorded.",
    )
    method = forms.ChoiceField(
        choices=Identification.Method.choices,
        required=False,
        help_text="Required unless the isolate was not identified.",
    )
    system = forms.CharField(
        label="System and library",
        max_length=160,
        required=False,
        help_text=_help(Identification, "system"),
    )
    confidence = forms.CharField(
        label="Score or match",
        max_length=80,
        required=False,
        help_text=_help(Identification, "confidence"),
    )
    identified_on = date_field(
        label="Identified on", help_text=_help(Identification, "identified_on")
    )
    contract_laboratory = ContractLaboratoryChoice(
        label="Contract laboratory",
        queryset=None,
        required=False,
        widget=RemoteSelect("contract-laboratories"),
        help_text="The contract laboratory that identified it; leave empty when identified in "
        "house.",
    )
    report_reference = forms.CharField(
        label="Report reference",
        max_length=120,
        required=False,
        help_text=_help(Identification, "report_reference"),
    )
    note = _text("Note", required=False, help_text=_help(Identification, "note"))

    def __init__(self, *args, replacing=False, **kwargs):
        super().__init__(*args, **kwargs)
        from laboratory.models import ContractLaboratory

        self.fields["contract_laboratory"].queryset = ContractLaboratory.objects.all()
        self.groups = [
            ("Identification", ["level", "genus", "species", "gram", "form"]),
            ("Method", ["method", "system", "confidence", "identified_on"]),
            ("Where", ["contract_laboratory", "report_reference"]),
            ("Note", ["note"]),
        ]
        if replacing:
            self.fields["reason"] = reason_field("Why it replaces the earlier identification")
            self.groups.append(("Change control", ["reason"]))

    def values(self):
        from .isolates import IDENTIFICATION_FIELDS

        return {name: self.cleaned_data.get(name) for name in IDENTIFICATION_FIELDS}


class IdentificationReviewForm(SigningForm):
    """The identification the page showed: signing is refused if a later one replaced it."""

    identification = forms.IntegerField(widget=forms.HiddenInput)
