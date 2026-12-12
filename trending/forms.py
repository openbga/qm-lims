from datetime import date

from django import forms

from catalog.forms import AssessmentChoice, GroupedForm, _date, _text, reason_field
from core.lookups import RemoteSelect
from laboratory.forms import SigningForm
from laboratory.organism_ui import FORMS, STATES
from laboratory.organisms import Level

from . import flora, review, services
from .models import CONFIDENCE_LEVELS, RELEASE_RULES, STABILITY_RULES, Evaluation, Limits, Rule
from .rules import MAX_SHELF_LIFE, MIN_STUDIES, MIN_TIMES


def _help(model, name):
    return model._meta.get_field(name).help_text


class LineChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return services.line_label(obj)


class ChartForm(GroupedForm):
    line = LineChoice(
        label="Test",
        queryset=None,
        widget=RemoteSelect("trend-lines"),
        help_text="A numeric or count test of a specification version in force. The chart "
        "follows this test for the specification's material and stage, in its unit.",
    )
    reason = reason_field("Reason")
    groups = [("Chart", ["line"]), ("Change control", ["reason"])]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["line"].queryset = services.chart_lines(uncharted=True)


def _decimal(label, help_text=""):
    return forms.DecimalField(
        label=label, max_digits=20, decimal_places=8, required=False, help_text=help_text
    )


class LimitsForm(GroupedForm):
    """A draft of a chart's limits and rules."""

    expected_revision = forms.IntegerField(widget=forms.HiddenInput, required=False)
    basis = forms.ChoiceField(
        label="Limits",
        choices=[(basis, Limits.Basis(basis).label) for basis in ("computed", "entered")],
        widget=forms.RadioSelect,
        help_text="Computed: the center line is the mean of the baseline results and the limits "
        "are 3σ either side, σ from the average moving range divided by 1.128. Entered: your "
        "own alert limits, for example from a procedure or a longer history.",
    )
    baseline_from = _date(
        "Baseline from", _help(Limits, "baseline_from") + " Computed limits only.", False
    )
    baseline_to = _date(
        "Baseline to", _help(Limits, "baseline_to") + " Computed limits only.", False
    )
    center = _decimal(
        "Center line", "Entered limits only. Needed by the run, 2 of 3 and 4 of 5 rules."
    )
    sigma = _decimal(
        "Standard deviation (σ)",
        "Entered limits only, optional. Needed by the 2 of 3 and 4 of 5 rules.",
    )
    lower = _decimal(
        "Lower limit", "Entered limits only. Enter a lower limit, an upper limit or both."
    )
    upper = _decimal("Upper limit", "Entered limits only.")
    rules = forms.MultipleChoiceField(
        label="Rules",
        choices=[(rule, Rule(rule).label) for rule in RELEASE_RULES],
        required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text="A result outside the limits always raises an alert. Each further rule finds "
        "smaller shifts and also raises more alerts on results that are only chance variation.",
    )
    run_length = forms.IntegerField(
        label="Results in a run",
        min_value=6,
        max_value=12,
        initial=8,
        help_text="For the run rule: how many results in a row on one side of the center line.",
    )
    trend_length = forms.IntegerField(
        label="Results in a trend",
        min_value=5,
        max_value=10,
        initial=6,
        help_text="For the trend rule: how many results in a row, each higher or each lower.",
    )
    rationale = _text("Basis of the limits", help_text=_help(Limits, "rationale"))
    reason = reason_field()

    groups = [
        ("Limits", ["basis", "baseline_from", "baseline_to", "center", "sigma", "lower", "upper"]),
        ("Rules", ["rules", "run_length", "trend_length"]),
        ("Basis", ["rationale"]),
        ("Change control", ["reason"]),
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["rules"].initial = [Rule.BEYOND]

    def values(self):
        return {name: self.cleaned_data.get(name) for name in services.LIMIT_FIELDS}


class StabilityChartForm(GroupedForm):
    """A chart of stability results for one study's protocol: the condition and test choices
    are its own."""

    condition = forms.ChoiceField(
        label="Storage condition",
        help_text="The protocol's condition whose results the chart follows. A study's "
        "time-zero result counts at every condition that has none of its own.",
    )
    test_code = forms.ChoiceField(
        label="Test",
        help_text="A numeric or count test of the protocol, as the version in force of its "
        "specification states it now. The chart follows it in that unit.",
    )
    reason = reason_field("Reason")
    groups = [("Chart", ["condition", "test_code"]), ("Change control", ["reason"])]

    def __init__(self, *args, conditions=(), lines=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["condition"].choices = [(label, label) for label in conditions]
        self.fields["test_code"].choices = [
            (line.code, f"{line.code} · {line.name} ({line.unit})") for line in lines
        ]


class MediaChartForm(GroupedForm):
    """A chart of media performance: the medium, test organism, strain and quantity, from those
    the growth-promotion checks in force hold a result of and no chart follows yet."""

    combination = forms.ChoiceField(
        label="Medium, organism and quantity",
        help_text="The culture medium (its lots of the same name), the test organism and strain, "
        "and the productivity ratio against the reference medium or the recovery of a counted "
        "check. Listed from the growth-promotion checks in force.",
    )
    reason = reason_field("Reason")
    groups = [("Chart", ["combination"]), ("Change control", ["reason"])]

    def __init__(self, *args, combinations=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["combination"].choices = [(c.value, c.label) for c in combinations]


class StabilityRulesForm(GroupedForm):
    """A draft of the rules of a chart of stability results and their settings."""

    expected_revision = forms.IntegerField(widget=forms.HiddenInput, required=False)
    rules = forms.MultipleChoiceField(
        label="Rules",
        choices=[(rule, Rule(rule).label) for rule in STABILITY_RULES],
        widget=forms.CheckboxSelectMultiple,
        help_text="Each rule chosen judges every result reviewed while the version is in force. "
        "More rules find more out-of-trend results, and raise more alerts on chance variation.",
    )
    confidence = forms.TypedChoiceField(
        label="Confidence of the prediction intervals",
        choices=[(level, f"{level} %") for level in CONFIDENCE_LEVELS],
        coerce=int,
        initial=99,
        widget=forms.RadioSelect,
        help_text="99 % raises fewer alerts on chance variation; 95 % finds smaller departures. "
        "Used by the two prediction-interval rules.",
    )
    min_times = forms.IntegerField(
        label="Earlier time points needed",
        min_value=MIN_TIMES[0],
        max_value=MIN_TIMES[1],
        initial=4,
        help_text="The study's earlier time points with a result before its own line judges a "
        "new result. With few, the interval is wide and finds little.",
    )
    min_studies = forms.IntegerField(
        label="Other studies needed",
        min_value=MIN_STUDIES[0],
        max_value=MIN_STUDIES[1],
        initial=3,
        help_text="The other studies with a result at the time point before they judge a new one.",
    )
    change_amount = _decimal(
        "Change from the initial result",
        "For the change rule: the change, either way, that raises an alert, in the chart's unit "
        "or as a percentage of the initial result.",
    )
    change_percent = forms.BooleanField(
        label="The change is a percentage of the initial result",
        required=False,
        help_text="For the change rule.",
    )
    shelf_life_months = forms.IntegerField(
        label="Shelf life (months)",
        min_value=1,
        max_value=MAX_SHELF_LIFE,
        required=False,
        help_text="For the projection rule: where the study's line is compared with the "
        "acceptance criterion, usually the shelf life proposed or approved.",
    )
    rationale = _text("Basis of the rules", help_text=_help(Limits, "rationale"))
    reason = reason_field()

    groups = [
        ("Rules", ["rules", "confidence", "min_times", "min_studies"]),
        ("Change and projection", ["change_amount", "change_percent", "shelf_life_months"]),
        ("Basis", ["rationale"]),
        ("Change control", ["reason"]),
    ]

    def values(self):
        return {name: self.cleaned_data.get(name) for name in services.STABILITY_FIELDS}


class AlertsForm(GroupedForm):
    """The open alerts of a chart to evaluate: ``choices`` are (key, label), the key a test id
    or, on a chart of media performance (``media``), "check-place"."""

    expected_revision = forms.IntegerField(widget=forms.HiddenInput, required=False)
    alerts = forms.TypedMultipleChoiceField(
        label="Alerts",
        coerce=int,
        widget=forms.CheckboxSelectMultiple,
        help_text=f"The results whose alerts this evaluation covers, at most "
        f"{services.MAX_ALERTS}.",
    )
    reason = reason_field("Reason")
    groups = [("Alerts", ["alerts"]), ("Change control", ["reason"])]

    def __init__(self, *args, choices=(), media=False, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["alerts"].choices = list(choices)
        if media:
            self.fields["alerts"].coerce = str


class FindingsForm(GroupedForm):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    laboratory_check = _text(
        "Laboratory check", help_text=_help(Evaluation, "laboratory_check"), required=False
    )
    cause = _text("Cause", help_text=_help(Evaluation, "cause"), required=False)
    effect = _text(
        "Lots and results affected", help_text=_help(Evaluation, "effect"), required=False
    )
    actions = _text("Actions", help_text=_help(Evaluation, "actions"), required=False)
    quality_reference = forms.CharField(
        label="Quality-system reference",
        max_length=200,
        required=False,
        help_text=_help(Evaluation, "quality_reference"),
    )
    impact_assessment = AssessmentChoice(
        label="Impact assessment",
        queryset=None,
        required=False,
        widget=RemoteSelect("impact-assessments"),
        help_text="Optional: an impact assessment of the lots and results affected. It must be "
        "concluded before the evaluation is.",
    )
    reason = reason_field()

    groups = [
        ("Findings", ["laboratory_check", "cause", "effect"]),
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
        choices=Evaluation.Outcome.choices,
        widget=forms.RadioSelect,
        help_text="Confirmed: the results show a real shift or trend, and the actions say what "
        "was done. Not confirmed: chance variation, or a laboratory error that was corrected.",
    )
    conclusion = _text(
        "Conclusion",
        rows=4,
        help_text="What the evaluation concludes about the results and the lots behind them.",
    )


class MaterialChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.code} · {obj.name}"


class ReviewForm(forms.Form):
    """The material and period of a product review. GET-bound so the address is the whole
    state; the period defaults to the twelve months ending today."""

    material = MaterialChoice(
        label="Material",
        queryset=None,
        required=False,
        empty_label="Choose a material",
        widget=RemoteSelect("materials"),
    )
    start = _date("From", required=False)
    end = _date("To", required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        from catalog.models import Material

        self.fields["material"].queryset = Material.objects.all()

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("start"), cleaned.get("end")
        if start and end:
            if start > end:
                self.add_error("end", "The period ends before it starts.")
            elif (end - start).days >= review.MAX_PERIOD_DAYS:
                self.add_error(
                    "end", f"Choose a period of at most {review.MAX_PERIOD_DAYS:,} days."
                )
        return cleaned

    def period(self, today):
        """(start, end) asked for, the default filling what is missing: From alone runs a year
        from it, at most to today; To alone ends a year's period."""
        data = self.cleaned_data if self.is_bound and self.is_valid() else {}
        start, end = data.get("start"), data.get("end")
        if start and not end:
            end = max(start, min(today, review.year_from(start)))
        if end and not start:
            start = review.default_period(end)[0]
        if not start:
            start, end = review.default_period(today)
        return start, end


class ReviewExportForm(forms.Form):
    purpose = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3}),
        max_length=review.PURPOSE_MAX,
        label="Purpose of the export",
        help_text="For example the annual product review of 2026. It is kept with the export in "
        "the material's audit trail.",
    )


FLORA_EARLIEST, FLORA_LATEST = date(1900, 1, 1), date(2999, 12, 31)


class FloraForm(forms.Form):
    """The period and filters of the flora by organism. GET-bound so the address is the whole
    state; the period defaults to the twelve months ending today. A value the address names
    that the records no longer offer stays a choice (it finds nothing) rather than an error."""

    q = forms.CharField(required=False, label="Search", max_length=100)
    start = _date("From", required=False)
    end = _date("To", required=False)
    source = forms.ChoiceField(
        label="Found in", required=False, choices=[("", "All"), *flora.SOURCES]
    )
    area = forms.ChoiceField(label="Area", required=False)
    classification = forms.ChoiceField(label="Classification", required=False)
    material = forms.ChoiceField(label="Material", required=False)
    level = forms.ChoiceField(
        label="Identified to", required=False, choices=[("", "All"), *Level.choices]
    )
    form = forms.ChoiceField(label="Cell form", required=False, choices=[("", "All"), *FORMS])
    status = forms.ChoiceField(label="Status", required=False, choices=[("", "All"), *STATES])

    def __init__(self, *args, areas=(), classifications=(), materials=(), **kwargs):
        super().__init__(*args, **kwargs)
        asked = self.data if self.is_bound else {}
        for name, values, everything in (
            ("area", areas, "Any area"),
            ("classification", classifications, "Any classification"),
            ("material", materials, "Any material"),
        ):
            values = list(values)
            if asked.get(name) and asked[name] not in values:
                values.append(asked[name])
            self.fields[name].choices = [("", everything), *((v, v) for v in values)]

    def _within(self, name):
        value = self.cleaned_data.get(name)
        if value and not FLORA_EARLIEST <= value <= FLORA_LATEST:
            raise forms.ValidationError(f"Enter a date from {FLORA_EARLIEST} to {FLORA_LATEST}.")
        return value

    def clean_start(self):
        return self._within("start")

    def clean_end(self):
        return self._within("end")

    def clean(self):
        cleaned = super().clean()
        start, end = cleaned.get("start"), cleaned.get("end")
        if start and end:
            if start > end:
                self.add_error("end", "The period ends before it starts.")
            elif (end - start).days >= flora.MAX_PERIOD_DAYS:
                self.add_error("end", f"Choose a period of at most {flora.MAX_PERIOD_DAYS:,} days.")
        return cleaned

    def period(self, today):
        """(start, end) asked for, the default filling what is missing: From alone runs a year
        from it, at most to today; To alone ends a year's period; neither, or an invalid
        period, is the twelve months ending today."""
        data = self.cleaned_data if self.is_bound and self.is_valid() else {}
        start, end = data.get("start"), data.get("end")
        if start and not end:
            end = max(start, min(today, review.year_from(start)))
        if end and not start:
            start = review.default_period(end)[0]
        if not start:
            start, end = review.default_period(today)
        return start, end
