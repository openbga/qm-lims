from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.utils import timezone

from core import file_imports, formulas, holding, plate_counts, sample_units, stage_tests
from core.forms import LocalDateTimeInput, SignatureIdentityForm
from core.lookups import RemoteSelect, user_label
from laboratory.forms import SigningForm

from . import attribute_plans, proficiency
from .models import (
    DecisionRule,
    ExpectedResult,
    Material,
    MaterialKind,
    Method,
    MethodEvidence,
    MethodEvidenceCharacteristic,
    MethodResource,
    MethodRevision,
    ProficiencyOutcome,
    ProficiencyParticipation,
    ProficiencyResult,
    ResultType,
    Specification,
    Stage,
    SuitabilityKind,
)
from .units import CALCULATION_UNITS, INPUT_UNITS, RESULT_UNITS

TZ = settings.TIME_ZONE


def effective_fields():
    zone = timezone.get_current_timezone_name()
    return {
        "effective_from": forms.DateTimeField(
            label=f"Effective from ({zone})", widget=LocalDateTimeInput()
        ),
        "effective_until": forms.DateTimeField(
            label=f"Effective until ({zone})",
            widget=LocalDateTimeInput(),
            help_text="Exclusive end. Approving a later version that overlaps ends this one "
            "earlier.",
        ),
    }


def reason_field(label="Reason for change"):
    return forms.CharField(label=label, max_length=2000, widget=forms.Textarea(attrs={"rows": 2}))


class GroupedForm(forms.Form):
    """Form whose fields render in labelled groups: ``groups = [(legend, [field names])]``."""

    groups = []

    def grouped(self):
        return [(legend, [self[name] for name in names]) for legend, names in self.groups]

    def clean(self):
        data = super().clean()
        start, end = data.get("effective_from"), data.get("effective_until")
        if start and end and end <= start:
            self.add_error("effective_until", "The effective end must be after the start.")
        return data


class MaterialForm(GroupedForm):
    code = forms.SlugField(max_length=60, help_text="Short stable identifier, e.g. api-syn-001.")
    name = forms.CharField(max_length=160)
    kind = forms.ChoiceField(choices=MaterialKind.choices)
    reason = reason_field("Reason")
    groups = [("Material", ["code", "name", "kind"]), ("Change control", ["reason"])]

    def clean_code(self):
        code = self.cleaned_data["code"]
        if Material.objects.filter(code=code).exists():
            raise forms.ValidationError("This material code already exists.")
        return code


class MethodRevisionForm(GroupedForm):
    technique = forms.CharField(max_length=120, help_text="e.g. HPLC-UV, FTIR, plate count.")
    document_ref = forms.CharField(
        label="Controlled procedure",
        max_length=160,
        help_text="Document ID and revision of the approved procedure.",
    )
    suitability_kind = forms.ChoiceField(label="Suitability basis", choices=SuitabilityKind.choices)
    suitability_ref = forms.CharField(
        label="Suitability evidence",
        max_length=200,
        help_text="Stable ID or location of the approved validation or verification report.",
    )
    summary = forms.CharField(required=False, widget=forms.Textarea(attrs={"rows": 3}))
    requires_batch = forms.BooleanField(
        label="Runs in a QC batch",
        required=False,
        help_text="If set, add the batch QC checks to the draft before approval.",
    )
    requires_equipment = forms.BooleanField(
        label="Records an instrument",
        required=False,
        help_text="If set, every result and batch QC entry must record at least one instrument.",
    )
    requires_reagent = forms.BooleanField(
        label="Records a reagent or standard",
        required=False,
        help_text="If set, every result and batch QC entry must record at least one reagent "
        "or standard lot.",
    )
    requires_review_qualification = forms.BooleanField(
        label="Reviewers qualified for the method",
        required=False,
        help_text="If set, whoever reviews or returns a result of this version needs an "
        "approved, current qualification to review this method, beyond the reviewer role.",
    )
    holding_amount = forms.IntegerField(
        label="Holding time",
        required=False,
        min_value=1,
        help_text="The longest time from sampling to the start of testing, as the validated "
        "method states it. Leave blank when it states none.",
    )
    holding_unit = forms.ChoiceField(
        label="Holding time in",
        choices=holding.UNIT_CHOICES,
        initial=holding.HOURS,
        required=False,
    )
    holding_condition = forms.CharField(
        label="Held at",
        required=False,
        max_length=holding.MAX_CONDITION,
        help_text="How the sample is kept until testing, e.g. 2–8 °C, protected from light.",
    )
    reason = reason_field()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields.update(effective_fields())

    groups = [
        ("Procedure", ["technique", "document_ref", "summary", "requires_batch"]),
        ("Resources recorded with results", ["requires_equipment", "requires_reagent"]),
        ("Review", ["requires_review_qualification"]),
        ("Sample holding time", ["holding_amount", "holding_unit", "holding_condition"]),
        ("Suitability", ["suitability_kind", "suitability_ref"]),
        ("Effective period", ["effective_from", "effective_until"]),
        ("Change control", ["reason"]),
    ]

    def clean(self):
        """The holding time as the service takes it: ``holding_hours`` and
        ``holding_condition``."""
        data = super().clean()
        amount = data.pop("holding_amount", None)
        unit = data.pop("holding_unit", "") or holding.HOURS
        condition = data.get("holding_condition", "")
        try:
            found = holding.from_amount(amount, unit, condition)
        except holding.HoldingTimeError as exc:
            self.add_error("holding_amount", str(exc))
            return data
        data["holding_hours"] = found.hours if found else None
        return data


class MethodForm(MethodRevisionForm):
    code = forms.SlugField(max_length=60)
    title = forms.CharField(max_length=200)
    groups = [("Method", ["code", "title"]), *MethodRevisionForm.groups]

    def clean_code(self):
        code = self.cleaned_data["code"]
        if Method.objects.filter(code=code).exists():
            raise forms.ValidationError("This method code already exists.")
        return code


class SpecificationRevisionForm(GroupedForm):
    basis = forms.CharField(
        label="Basis",
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Scientific, compendial or contractual basis for these limits.",
    )
    reason = reason_field()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields.update(effective_fields())

    groups = [
        ("Basis", ["basis"]),
        ("Effective period", ["effective_from", "effective_until"]),
        ("Change control", ["reason"]),
    ]


class SpecificationForm(SpecificationRevisionForm):
    code = forms.SlugField(max_length=60)
    title = forms.CharField(max_length=200)
    material = forms.ModelChoiceField(
        queryset=Material.objects.all(), widget=RemoteSelect("materials")
    )
    stage = forms.ChoiceField(choices=Stage.choices)
    scope = forms.SlugField(
        max_length=60,
        initial="general",
        help_text="general, or a named market or customer overlay such as eu-market. A lot is "
        "assigned under every scope it falls under and each specification applies in full; "
        "where two state a test differently the lot is held for a quality decision.",
    )
    groups = [
        ("Specification", ["code", "title", "material", "stage", "scope"]),
        *SpecificationRevisionForm.groups,
    ]

    def clean_code(self):
        code = self.cleaned_data["code"]
        if Specification.objects.filter(code=code).exists():
            raise forms.ValidationError("This specification code already exists.")
        return code

    def clean(self):
        data = super().clean()
        if (
            data.get("material")
            and data.get("stage")
            and data.get("scope")
            and Specification.objects.filter(
                material=data["material"], stage=data["stage"], scope=data["scope"]
            ).exists()
        ):
            raise forms.ValidationError(
                "A specification already exists for this material, stage and scope. "
                "Create a new version of it instead."
            )
        return data


class TestLineForm(GroupedForm):
    code = forms.SlugField(max_length=80, help_text="Stable test code, e.g. assay or identity.")
    name = forms.CharField(max_length=160)
    method = forms.ModelChoiceField(queryset=Method.objects.all(), widget=RemoteSelect("methods"))
    position = forms.IntegerField(min_value=1, max_value=999, initial=1)
    result_type = forms.ChoiceField(
        choices=ResultType.choices,
        help_text="Numeric and count tests use the unit, limits and rounding fields; count "
        "results and limits are whole numbers of 0 or more. Qualitative tests use the expected "
        "outcome and criterion fields instead.",
    )
    unit = forms.ChoiceField(
        choices=[("", "—")] + RESULT_UNITS,
        required=False,
        help_text="Numeric and count tests only.",
    )
    lower_limit = forms.DecimalField(
        max_digits=20,
        decimal_places=8,
        required=False,
        help_text="For a numeric or count test, enter at least one limit. A plan by lot size "
        "sets its own limits. Equal lower and upper limits must both be inclusive.",
    )
    lower_inclusive = forms.BooleanField(
        label="Lower limit is inclusive (≥)",
        required=False,
        initial=True,
        help_text="Clear for a strict limit (>).",
    )
    upper_limit = forms.DecimalField(max_digits=20, decimal_places=8, required=False)
    upper_inclusive = forms.BooleanField(
        label="Upper limit is inclusive (≤)",
        required=False,
        initial=True,
        help_text="Clear for a strict limit (<).",
    )
    reporting_decimals = forms.IntegerField(
        label="Round to decimals before comparison",
        min_value=0,
        max_value=8,
        required=False,
        help_text="Numeric and count tests only. Leave blank to compare the exact recorded value.",
    )
    expected_result = forms.ChoiceField(
        label="Expected outcome",
        choices=[("", "—")] + ExpectedResult.choices,
        required=False,
        help_text="Qualitative tests only: the outcome that conforms. Conforms is recorded "
        "against Does not conform; Absent or Present against the other.",
    )
    expected_text = forms.CharField(
        label="Criterion",
        max_length=160,
        required=False,
        help_text="Qualitative tests only: the approved wording, e.g. White crystalline powder "
        "or Not detected in 25 g.",
    )
    stage_table = forms.ChoiceField(
        label="Acceptance table in stages",
        choices=[
            ("", "None: judged on its replicates"),
            *stage_tests.PRESETS.items(),
            (attribute_plans.BY_LOT, "Sampling by attributes · by lot size"),
        ],
        required=False,
        help_text="Judged by a harmonised table. Dissolution, numeric in % or % of label claim: "
        "Q as the lower limit only, a stated range as the limits, or the acid-stage limit as the "
        "upper limit only; 6 units, then 6 and 12 more, replicates set to 6. Content uniformity, "
        "numeric: L1 (15.0 unless stated) as the upper limit only; 10 units, then 20 more, "
        "replicates set to 10, at least 1 decimal. Mass variation: the same, with the unit the "
        "masses are weighed in and the assay line below. All need the decimals. Disintegration, "
        "qualitative expected to conform, the criterion stating the time and medium: 6 units, "
        "then 12 more, replicates set to 6. Choose Test B only for an approved large-unit "
        "method using PDG Q-02 Rev 2. Its two groups of 3 form one first stage. "
        "Sampling by attributes, a count in the unit count: "
        "one count per sample. For a fixed plan enter the final accept number as the upper "
        "limit. For a plan by lot size leave both limits and the fixed sample fields blank.",
    )
    plan_counts = forms.ChoiceField(
        label="The plan counts",
        choices=[("", "—"), *((k, v.capitalize()) for k, v in stage_tests.COUNTED.items())],
        required=False,
        help_text="Sampling by attributes only. Nonconforming units: each unit conforms or not, "
        "so a sample holds at most as many as its units. Nonconformities: every one found, "
        "several possible in one unit.",
    )
    plan_procedure = forms.CharField(
        label="Inspection procedure and version",
        max_length=160,
        required=False,
        help_text="Name the approved procedure for selecting and switching plans.",
    )
    plan_level = forms.CharField(
        label="Inspection level",
        max_length=80,
        required=False,
        help_text="The level stated by the site for this test and defect class.",
    )
    plan_bands = forms.CharField(
        label="Lot-size bands",
        required=False,
        max_length=32000,
        widget=forms.Textarea(attrs={"rows": 6}),
        help_text="One row each for normal, tightened and reduced in each band. Use spaces. "
        "Give minimum and maximum items, severity, sample size, accept and reject numbers. "
        "For two samples add second size and both cumulative numbers. "
        "Example format only, 10 20 normal 5 0 1. The last reject number is one above acceptance.",
    )
    plan_sample = forms.IntegerField(
        label="Sample size",
        min_value=1,
        max_value=stage_tests.MAX_SAMPLE,
        required=False,
        help_text="Sampling by attributes only: the units inspected in the sample, or in the "
        "first sample of a double plan. From the laboratory's approved plan.",
    )
    plan_first_accept = forms.IntegerField(
        label="Accept number of the first sample",
        min_value=0,
        max_value=stage_tests.MAX_COUNT,
        required=False,
        help_text="Double sampling only (Ac1): the first sample accepts with at most this count.",
    )
    plan_first_reject = forms.IntegerField(
        label="Reject number of the first sample",
        min_value=1,
        max_value=stage_tests.MAX_COUNT,
        required=False,
        help_text="Double sampling only (Re1): the first sample rejects with this count or "
        "more; a count in between asks for the second sample.",
    )
    plan_second_sample = forms.IntegerField(
        label="Second sample size",
        min_value=1,
        max_value=stage_tests.MAX_SAMPLE,
        required=False,
        help_text="Double sampling only: the units of the second sample. The upper limit is the "
        "accept number (Ac2) of the count found in both samples, which rejects with one more.",
    )
    stage_target = forms.DecimalField(
        label="Target content T",
        required=False,
        max_digits=20,
        decimal_places=8,
        help_text="Content uniformity and mass variation only, in % of label claim: the target "
        "content per unit at manufacture. Blank applies 100.0.",
    )
    stage_deviation = forms.DecimalField(
        label="L2, largest deviation of a unit from M",
        required=False,
        max_digits=20,
        decimal_places=8,
        help_text="Content uniformity and mass variation only, in percent: at the last stage no "
        "unit lies below (1 − L2 × 0.01) M or above (1 + L2 × 0.01) M. Blank applies 25.0.",
    )
    stage_mass_unit = forms.ChoiceField(
        label="Masses weighed in",
        choices=[("", "—"), *((unit, unit) for unit in stage_tests.MASS_UNITS)],
        required=False,
        help_text="Mass variation only: each unit is recorded as its mass (a capsule's net "
        "contents, the liquid removed from a container), and its content is estimated from it "
        "and the assay result A.",
    )
    stage_assay = forms.SlugField(
        label="Assay line",
        max_length=80,
        required=False,
        help_text="Mass variation only: the code of the line of this specification version whose "
        "result is A, the assay of a representative sample in the same unit, e.g. assay. It must "
        "be numeric, judged on its replicates and, when this test is required, required too.",
    )
    required = forms.BooleanField(label="Required for QC disposition", required=False, initial=True)
    unit_n = forms.IntegerField(
        label="Sample units (n)",
        min_value=1,
        max_value=sample_units.MAX_UNITS,
        required=False,
        help_text="Use one replicate. Leave ordinary limits and rounding blank.",
    )
    unit_c = forms.IntegerField(
        label="Number allowed (c)",
        min_value=0,
        required=False,
        help_text="Units above m through M or positive units. Zero with one limit.",
    )
    unit_m = forms.DecimalField(label="Limit m", max_digits=20, decimal_places=8, required=False)
    unit_upper = forms.DecimalField(
        label="Upper limit M", max_digits=20, decimal_places=8, required=False
    )
    unit_modes = forms.TypedChoiceField(
        label="Outcomes",
        choices=(("", "No sample-unit plan"), (2, "Two outcomes"), (3, "Three outcomes")),
        coerce=int,
        required=False,
        help_text="Three outcomes need m and M. Detection needs Absent and no limits.",
    )
    per_container = forms.BooleanField(
        label="For each sampled container",
        required=False,
        help_text="Require a reviewed result from each individual container sample. "
        "A composite or supplier result cannot stand in for it.",
    )
    replicates = forms.IntegerField(
        min_value=1,
        max_value=10,
        initial=1,
        help_text="Determinations averaged into the reportable value.",
    )
    replicate_limits = forms.BooleanField(
        label="Each replicate must meet the limits",
        required=False,
        initial=True,
        help_text="Numeric and count tests. Every replicate of a qualitative test must match "
        "the expected outcome, unless the disintegration table judges its units.",
    )
    max_retests = forms.IntegerField(
        label="Maximum retests",
        min_value=0,
        max_value=3,
        initial=0,
        help_text="Allowed only under an approved investigation; 0 allows none.",
    )
    decision_rule = forms.ChoiceField(
        label="Decision rule",
        choices=DecisionRule.choices,
        initial=DecisionRule.SIMPLE,
        required=False,
        help_text="Numeric tests with U only. Simple acceptance judges results against the limits "
        "as stated. Guarded acceptance moves each limit inside by the guard band w: a result "
        "conforms only when it lies at least w inside every limit. A non-binary statement judges "
        "conformity against the limits as stated and states each result as a pass, a "
        "conditional pass (inside a limit by less than w), a conditional fail (outside by at "
        "most w) or a fail. Use the rule agreed for this specification; pharmacopoeial limits "
        "apply as stated.",
    )
    uncertainty = forms.DecimalField(
        label="Expanded uncertainty U",
        max_digits=20,
        decimal_places=8,
        required=False,
        help_text="Numeric tests only: the expanded measurement uncertainty the laboratory "
        "evaluated for this test at the limits, in the test's unit. Leave blank to state none.",
    )
    coverage_factor = forms.DecimalField(
        label="Coverage factor k",
        max_digits=6,
        decimal_places=3,
        required=False,
        help_text="With U: the coverage factor U was expanded with, from 1 to 10; usually 2.",
    )
    uncertainty_basis = forms.CharField(
        label="Where U was evaluated",
        max_length=200,
        required=False,
        help_text="With U: the laboratory's record of the evaluation, e.g. uncertainty budget "
        "UB-12 rev 3.",
    )
    guard_band_multiplier = forms.DecimalField(
        label="Guard band multiplier r",
        max_digits=3,
        decimal_places=2,
        required=False,
        help_text="Guarded acceptance and non-binary statement: the guard band is w = r U, "
        "rounded up to the precision of the results. Leave blank for w = U; otherwise more than "
        "0 and at most 3, e.g. 1.5 or 0.83.",
    )
    reason = reason_field()
    groups = [
        ("Test", ["code", "name", "method", "position", "required", "per_container"]),
        ("Replication", ["replicates", "replicate_limits", "max_retests"]),
        (
            "Microbiological sample units",
            ["unit_n", "unit_c", "unit_m", "unit_upper", "unit_modes"],
        ),
        (
            "Acceptance criterion",
            [
                "result_type",
                "unit",
                "lower_limit",
                "lower_inclusive",
                "upper_limit",
                "upper_inclusive",
                "reporting_decimals",
                "stage_table",
                "stage_target",
                "stage_deviation",
                "stage_mass_unit",
                "stage_assay",
                "plan_counts",
                "plan_sample",
                "plan_first_accept",
                "plan_first_reject",
                "plan_second_sample",
                "expected_result",
                "expected_text",
            ],
        ),
        ("Inspection by lot size", ["plan_procedure", "plan_level", "plan_bands"]),
        (
            "Measurement uncertainty and decision rule",
            [
                "decision_rule",
                "uncertainty",
                "coverage_factor",
                "uncertainty_basis",
                "guard_band_multiplier",
            ],
        ),
        ("Change control", ["reason"]),
    ]

    def clean(self):
        data = super().clean()
        data["decision_rule"] = data.get("decision_rule") or DecisionRule.SIMPLE
        data["uncertainty_basis"] = (data.get("uncertainty_basis") or "").strip()
        if data.get("uncertainty") is None:
            if data.get("decision_rule") != DecisionRule.SIMPLE:
                rule = {DecisionRule.GUARDED: "Guarded acceptance"}.get(
                    data["decision_rule"], "A non-binary statement"
                )
                self.add_error("uncertainty", f"{rule} needs the expanded uncertainty U.")
            for name in ("coverage_factor", "uncertainty_basis", "guard_band_multiplier"):
                if data.get(name) not in (None, ""):
                    self.add_error(name, "Applies only with the expanded uncertainty U.")
        else:
            if data.get("coverage_factor") is None:
                self.add_error("coverage_factor", "Enter the coverage factor k.")
            if not data["uncertainty_basis"]:
                self.add_error("uncertainty_basis", "Name the record where U was evaluated.")
        if data.get("result_type") == ResultType.QUALITATIVE:
            # Bound and replicate options do not apply to a qualitative test; they are stored as
            # set so the line keeps the one shape the analytical contract accepts.
            data.update(lower_inclusive=True, upper_inclusive=True, replicate_limits=True)
        n, c, m, upper, modes = (
            data.pop(key, None)
            for key in ("unit_n", "unit_c", "unit_m", "unit_upper", "unit_modes")
        )
        kind = data.pop("stage_table", "")
        if any(value not in (None, "") for value in (n, c, m, upper, modes)):
            if kind or data.get("lower_limit") is not None or data.get("upper_limit") is not None:
                self.add_error(
                    "unit_n", "Leave stages and ordinary limits blank for a sample-unit plan."
                )
            plan_data = {
                "schema": sample_units.SCHEMA,
                "n": n,
                "c": c,
                "m": format(m, "f") if m is not None else None,
                "M": format(upper, "f") if upper is not None else None,
                "outcomes": modes,
            }
            try:
                parsed = sample_units.parse(plan_data)
            except ValidationError as exc:
                self.add_error("unit_n", exc)
            else:
                data.update(unit_plan=plan_data, upper_limit=parsed.ceiling, replicate_limits=True)
        target, deviation = data.pop("stage_target", None), data.pop("stage_deviation", None)
        mass_unit = data.pop("stage_mass_unit", "") or None
        assay = data.pop("stage_assay", "") or None
        plan = {name: data.pop(name, None) for name in PLAN_FIELDS}
        data["stages"] = None
        if kind not in stage_tests.ACCEPTANCE_VALUE_PRESETS and (
            target is not None or deviation is not None
        ):
            field = "stage_target" if target is not None else "stage_deviation"
            self.add_error(
                field, "Applies only to the tables of content uniformity and mass variation."
            )
            return data
        if kind != stage_tests.MASS_VARIATION and (mass_unit or assay):
            field = "stage_mass_unit" if mass_unit else "stage_assay"
            self.add_error(field, "Applies only to the table of mass variation.")
            return data
        scheme = {
            name: data.pop(name, "") for name in ("plan_procedure", "plan_level", "plan_bands")
        }
        if kind == attribute_plans.BY_LOT:
            if not self.errors:
                self._scheme(data, plan, scheme)
            return data
        for name, value in scheme.items():
            if value:
                self.add_error(name, "Applies only to inspection by lot size.")
        if kind not in stage_tests.COUNT_PRESETS:
            for name, value in plan.items():
                if value not in (None, ""):
                    self.add_error(name, "Applies only to a plan of sampling by attributes.")
                    return data
        elif kind == stage_tests.SINGLE:
            for name in DOUBLE_FIELDS:
                if plan[name] is not None:
                    self.add_error(name, "Applies only to double sampling.")
                    return data
        if kind in stage_tests.COUNT_PRESETS and not self.errors:
            return self._plan(kind, data, plan)
        if kind and not self.errors:
            if kind in stage_tests.QUALITATIVE_PRESETS:
                if (
                    data.get("result_type") != ResultType.QUALITATIVE
                    or data.get("expected_result") != ExpectedResult.CONFORMS
                ):
                    self.add_error(
                        "stage_table",
                        "The disintegration table judges a qualitative test whose expected "
                        "outcome is Conforms.",
                    )
                    return data
            elif data.get("result_type") != ResultType.NUMERIC:
                self.add_error(
                    "stage_table", "Only a numeric test is judged in stages by this table."
                )
                return data
            try:
                table = stage_tests.preset(
                    kind,
                    data.get("lower_limit"),
                    data.get("upper_limit"),
                    data.get("unit") or "",
                    target=target,
                    deviation=deviation,
                    mass_unit=mass_unit,
                    assay=assay,
                )
            except stage_tests.StageTableError as exc:
                message = str(exc)
                field = (
                    "stage_target"
                    if message.startswith("The target content T")
                    else "stage_deviation"
                    if message.startswith("L2 ")
                    else "stage_mass_unit"
                    if message.startswith("Choose the unit the masses")
                    else "stage_assay"
                    if message.startswith("Choose the assay line")
                    else "stage_table"
                )
                self.add_error(field, message)
                return data
            # The table states the units of each stage; its first stage's units are the
            # replicates, judged by the table rather than each against the limits.
            data.update(
                stages=table, replicates=table["stages"][0]["units"], replicate_limits=False
            )
        return data

    def _scheme(self, data, plan, scheme):
        if (
            data.get("result_type") != ResultType.COUNT
            or data.get("unit") != stage_tests.COUNT_UNIT
        ):
            self.add_error(
                "stage_table", "An inspection by lot size judges a count in the unit count."
            )
        if not data.get("required"):
            self.add_error("required", "An inspection by lot size is a required test.")
        if data.get("lower_limit") is not None or data.get("upper_limit") is not None:
            self.add_error(
                "upper_limit", "Leave both limits blank. The approved band sets the limit."
            )
        if data.get("reporting_decimals") is not None:
            self.add_error(
                "reporting_decimals", "A count judged by a sampling plan is not rounded."
            )
        if not plan["plan_counts"]:
            self.add_error("plan_counts", "Choose what the plan counts.")
        for field in ("plan_sample", *DOUBLE_FIELDS):
            if plan[field] is not None:
                self.add_error(field, "Enter the sample sizes and limits in Lot-size bands only.")
        for field, value in scheme.items():
            if not value:
                self.add_error(field, "Inspection by lot size requires this field.")
        if self.errors:
            return
        try:
            data["stages"] = attribute_plans.build(
                scheme["plan_procedure"],
                scheme["plan_level"],
                plan["plan_counts"],
                scheme["plan_bands"],
            )
        except ValidationError as exc:
            self.add_error("plan_bands", exc)
        data.update(
            replicates=1, replicate_limits=False, upper_inclusive=True, lower_inclusive=True
        )

    def _plan(self, kind, data, plan):
        """A plan of sampling by attributes from the fields: a count in the unit count whose
        upper limit is the accept number of its last sample, not rounded."""
        if (
            data.get("result_type") != ResultType.COUNT
            or data.get("unit") != stage_tests.COUNT_UNIT
        ):
            self.add_error(
                "stage_table",
                "A plan of sampling by attributes judges a count in the unit "
                f"{stage_tests.COUNT_UNIT}.",
            )
            return data
        upper = data.get("upper_limit")
        if data.get("lower_limit") is not None or upper is None or not data.get("upper_inclusive"):
            self.add_error(
                "upper_limit",
                "State the accept number of the last sample as the upper limit, inclusive, with "
                "no lower limit.",
            )
            return data
        if data.get("reporting_decimals") is not None:
            self.add_error(
                "reporting_decimals", "A count judged by a sampling plan is not rounded."
            )
            return data
        if not plan["plan_counts"]:
            self.add_error("plan_counts", "Choose what the plan counts.")
            return data
        if plan["plan_sample"] is None:
            self.add_error("plan_sample", "Enter the sample size.")
            return data
        if upper != upper.to_integral_value() or not 0 <= upper < stage_tests.MAX_COUNT:
            self.add_error(
                "upper_limit",
                f"The accept number is a whole number from 0 to {stage_tests.MAX_COUNT - 1}.",
            )
            return data
        first = None
        sample = plan["plan_sample"]
        if kind == stage_tests.DOUBLE:
            for name in DOUBLE_FIELDS:
                if plan[name] is None:
                    self.add_error(name, "Double sampling states it.")
                    return data
            first = (sample, plan["plan_first_accept"], plan["plan_first_reject"])
            sample = plan["plan_second_sample"]
        try:
            table = stage_tests.attribute_plan(plan["plan_counts"], sample, int(upper), first)
        except stage_tests.StageTableError as exc:
            self.add_error("stage_table", str(exc))
            return data
        data.update(stages=table, replicates=1, replicate_limits=False)
        return data


PLAN_FIELDS = (
    "plan_counts",
    "plan_sample",
    "plan_first_accept",
    "plan_first_reject",
    "plan_second_sample",
)
DOUBLE_FIELDS = ("plan_first_accept", "plan_first_reject", "plan_second_sample")


class QCCheckForm(GroupedForm):
    code = forms.SlugField(max_length=40, help_text="e.g. blank or control.")
    name = forms.CharField(max_length=160)
    unit = forms.ChoiceField(choices=RESULT_UNITS)
    lower_limit = forms.DecimalField(max_digits=20, decimal_places=8, required=False)
    upper_limit = forms.DecimalField(max_digits=20, decimal_places=8, required=False)
    reason = reason_field()
    groups = [
        ("QC check", ["code", "name"]),
        ("Acceptance limits (inclusive)", ["unit", "lower_limit", "upper_limit"]),
        ("Change control", ["reason"]),
    ]


class MethodResourceForm(GroupedForm):
    """A suitable instrument category, reagent, reference standard or prepared solution, chosen
    from the names the laboratory register records for each kind. ``cleaned_data`` holds the
    service's ``kind`` and ``name``."""

    resource = forms.ChoiceField(
        label="Name in the register",
        help_text="An instrument is listed by its equipment category; a reagent, standard or "
        "solution by the name its lots carry.",
    )
    required = forms.BooleanField(
        label="Recorded with every result",
        required=False,
        initial=True,
        help_text="Every result and batch QC entry must record one. Otherwise it may be used.",
    )
    method_qualified = forms.BooleanField(
        label="Qualified for the method",
        required=False,
        help_text="Instruments only: the instrument also needs an approved, current "
        "qualification whose activity is this method's code.",
    )
    reason = reason_field()
    groups = [
        ("Suitable resource", ["resource", "required", "method_qualified"]),
        ("Change control", ["reason"]),
    ]

    def __init__(self, *args, names, **kwargs):
        """``names``: ``{kind: [name, ...]}`` from the laboratory register."""
        super().__init__(*args, **kwargs)
        labels = dict(MethodResource.Kind.choices)
        self.fields["resource"].choices = [("", "Choose from the register")] + [
            (labels[kind], [(f"{kind}|{name}", name) for name in names.get(kind, [])])
            for kind in MethodResource.Kind.values
            if names.get(kind)
        ]

    def clean(self):
        data = super().clean()
        kind, _, name = (data.pop("resource", None) or "").partition("|")
        if kind:
            data["kind"], data["name"] = kind, name
            if data.get("method_qualified") and kind != MethodResource.Kind.INSTRUMENT:
                self.add_error(
                    "method_qualified",
                    "Only an instrument can be asked to be qualified for the method.",
                )
        return data


class CalculationInputForm(GroupedForm):
    code = forms.CharField(
        max_length=40,
        help_text="The name the formula uses: a lower-case letter, then lower-case letters, "
        "digits or underscores, e.g. peak_area.",
    )
    name = forms.CharField(max_length=160, help_text="What the analyst enters, e.g. Sample mass.")
    unit = forms.ChoiceField(choices=INPUT_UNITS)
    reason = reason_field()
    groups = [
        ("Input", ["code", "name", "unit"]),
        ("Change control", ["reason"]),
    ]

    def clean_code(self):
        code = self.cleaned_data["code"].strip()
        if not formulas.is_name(code):
            raise forms.ValidationError(
                "Use a lower-case letter followed by lower-case letters, digits or underscores "
                "(40 at most)."
            )
        return code


class CalculationForm(GroupedForm):
    formula = forms.CharField(
        max_length=formulas.MAX_LENGTH,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Arithmetic over the input codes: + - * / and brackets, e.g. "
        "(peak_area * standard_mass) / (standard_area * sample_mass) * 100. "
        "No functions or exponents.",
    )
    unit = forms.ChoiceField(label="Unit of the calculated result", choices=CALCULATION_UNITS)
    decimals = forms.IntegerField(
        label="Decimals of the calculated result",
        min_value=0,
        max_value=formulas.MAX_DECIMALS,
        help_text="The result is rounded half up to this many decimals when it is recorded.",
    )
    reason = reason_field()
    groups = [
        ("Calculation", ["formula", "unit", "decimals"]),
        ("Change control", ["reason"]),
    ]


class FileImportForm(GroupedForm):
    """How the instrument's export file is read. One column field per calculation input (blank:
    the analyst enters that input), or one for the result when there is no calculation."""

    source = forms.CharField(
        label="Export",
        max_length=file_imports.MAX_SOURCE,
        help_text="What produces the file, for example the spectrometer's result table "
        "export. Analysts see it when they import.",
    )
    delimiter = forms.ChoiceField(label="Column separator", choices=file_imports.DELIMITER_CHOICES)
    decimal = forms.ChoiceField(label="Decimal mark", choices=file_imports.DECIMAL_CHOICES)
    encoding = forms.ChoiceField(label="Text encoding", choices=file_imports.ENCODING_CHOICES)
    header_row = forms.IntegerField(
        label="Row of the column names",
        min_value=1,
        max_value=file_imports.MAX_HEADER_ROW,
        initial=1,
        help_text="1 when the first row names the columns. Rows above it are not read.",
    )
    id_column = forms.CharField(
        label="Column naming the test",
        max_length=file_imports.MAX_COLUMN,
        help_text="The column that holds the test number (for example T-12) on each row, as "
        "the analyst enters it as the sample name on the instrument.",
    )
    filter_column = forms.CharField(
        label="Column selecting rows",
        max_length=file_imports.MAX_COLUMN,
        required=False,
        help_text="Optional: for a file with several rows per sample, such as one per peak or "
        "wavelength.",
    )
    filter_value = forms.CharField(
        label="Value selecting rows",
        max_length=file_imports.MAX_COLUMN,
        required=False,
        help_text="Only rows with this value in the column above are read.",
    )
    reason = reason_field()

    def __init__(self, *args, revision, **kwargs):
        super().__init__(*args, **kwargs)
        self.mapped = []
        if revision.has_calculation:
            for item in revision.calculation_inputs.all():
                name = f"column_{item.code}"
                self.fields[name] = forms.CharField(
                    label=f"Column for {item.name} ({item.code}, {item.unit})",
                    max_length=file_imports.MAX_COLUMN,
                    required=False,
                    help_text="Leave blank when the analyst enters this input for each row.",
                )
                self.mapped.append((item.code, name))
        else:
            self.fields["column_value"] = forms.CharField(
                label="Column holding the result",
                max_length=file_imports.MAX_COLUMN,
                help_text="One row of the file is one replicate.",
            )
            self.mapped.append((file_imports.VALUE, "column_value"))
        self.groups = [
            ("Export", ["source", "delimiter", "decimal", "encoding", "header_row"]),
            ("Rows of the test", ["id_column", "filter_column", "filter_value"]),
            ("Columns", [name for _, name in self.mapped]),
            ("Change control", ["reason"]),
        ]
        current = revision.file_import
        if current and not self.is_bound:
            columns = {c["field"]: c["column"] for c in current.get("columns", [])}
            for key in (
                "source",
                "delimiter",
                "decimal",
                "encoding",
                "header_row",
                "id_column",
                "filter_column",
                "filter_value",
            ):
                self.initial.setdefault(key, current.get(key))
            for field, name in self.mapped:
                self.initial.setdefault(name, columns.get(field, ""))

    def clean(self):
        data = super().clean()
        if self.mapped and not any((data.get(name) or "").strip() for _, name in self.mapped):
            self.add_error(None, "Name the column of at least one input.")
        if bool((data.get("filter_column") or "").strip()) != bool(
            (data.get("filter_value") or "").strip()
        ):
            self.add_error("filter_value", "Give both the column and the value, or neither.")
        return data

    def import_data(self):
        """The service's keyword arguments."""
        data = self.cleaned_data
        return {
            "source": data["source"],
            "delimiter": data["delimiter"],
            "decimal": data["decimal"],
            "encoding": data["encoding"],
            "header_row": data["header_row"],
            "id_column": data["id_column"],
            "filter_column": data["filter_column"],
            "filter_value": data["filter_value"],
            "columns": {field: data.get(name) or "" for field, name in self.mapped},
            "reason": data["reason"],
        }


class PlateCountForm(GroupedForm):
    """How a version's results are counted on agar plates, or in tubes for a most probable
    number (``core.plate_counts``)."""

    medium = forms.CharField(
        max_length=plate_counts.MAX_MEDIUM,
        help_text="The agar the colonies grow on, for example casein soya bean digest agar, or "
        "the broth of the tubes of a most probable number.",
    )
    plates = forms.IntegerField(
        label="Plates or tubes at each dilution",
        min_value=1,
        max_value=plate_counts.MAX_PLATES,
        help_text="The fewest plates poured or spread at each dilution or, for a most probable "
        "number, the fewest tubes inoculated (3, 5 or 10 in the published tables).",
    )
    rule = forms.ChoiceField(
        label="How the count is calculated",
        choices=[
            (
                plate_counts.HARMONISED,
                "Harmonised pharmacopoeial rule: the mean of the plates of the dilution showing "
                "the most colonies below the colony limit, rounded half up",
            ),
            (
                plate_counts.WEIGHTED,
                "Weighted mean of food methods: the colonies of every plate in the counting "
                "range over the product they received, rounded to two significant figures",
            ),
            (
                plate_counts.MPN,
                "Most probable number: tubes at serial dilutions, each read as positive or "
                "negative, and the concentration that makes that outcome most likely, rounded to "
                "two significant figures",
            ),
        ],
        initial=plate_counts.HARMONISED,
        widget=forms.RadioSelect,
    )
    count_limit = forms.IntegerField(
        label="Colony limit of a plate",
        required=False,
        min_value=1,
        max_value=plate_counts.MAX_COUNT_LIMIT,
        help_text="A dilution is counted only when each of its plates shows fewer colonies than "
        "this, for example 250 for bacteria or 50 for yeasts and moulds.",
    )
    count_low = forms.IntegerField(
        label="Fewest colonies counted",
        required=False,
        min_value=1,
        max_value=plate_counts.MAX_COUNT_LIMIT - 1,
        help_text="The lower end of the counting range, included: 15 in the aerobic plate count "
        "of the FDA Bacteriological Analytical Manual (2026), 25 or 30 in other methods. A count "
        "from plates below it is estimated.",
    )
    count_high = forms.IntegerField(
        label="Most colonies counted",
        required=False,
        min_value=2,
        max_value=plate_counts.MAX_COUNT_LIMIT,
        help_text="The upper end of the counting range, included, for example 300 or 250. A "
        "plate with more is too crowded to count.",
    )
    temperature_low = forms.DecimalField(
        label="Lowest temperature (°C)", max_digits=4, decimal_places=1
    )
    temperature_high = forms.DecimalField(
        label="Highest temperature (°C)", max_digits=4, decimal_places=1
    )
    min_hours = forms.IntegerField(
        label="Earliest reading (hours)",
        min_value=1,
        max_value=plate_counts.MAX_HOURS,
        help_text="Hours after the plates or tubes go into the incubator, for example 72 for 3 "
        "days.",
    )
    max_hours = forms.IntegerField(
        label="Latest reading (hours)",
        min_value=1,
        max_value=plate_counts.MAX_HOURS,
        help_text="Plates or tubes not read by then are set aside, for example 120 for 5 days.",
    )
    reason = reason_field()
    groups = [
        ("Plates or tubes", ["medium", "plates"]),
        ("Calculation", ["rule"]),
        ("Harmonised rule", ["count_limit"]),
        ("Weighted mean of food methods", ["count_low", "count_high"]),
        ("Incubation", ["temperature_low", "temperature_high", "min_hours", "max_hours"]),
        ("Change control", ["reason"]),
    ]
    RULE_FIELDS = {
        plate_counts.HARMONISED: ("count_limit",),
        plate_counts.WEIGHTED: ("count_low", "count_high"),
        plate_counts.MPN: (),
    }

    def __init__(self, *args, revision, **kwargs):
        super().__init__(*args, **kwargs)
        current = revision.plate_count
        if current and not self.is_bound:
            for key in self.fields:
                if key in current:
                    self.initial.setdefault(key, current[key])
            self.initial.setdefault("rule", current.get("rule", plate_counts.HARMONISED))

    def clean(self):
        data = super().clean()
        rule = data.get("rule")
        for name in self.RULE_FIELDS.get(rule, ()):
            if data.get(name) is None and name not in self.errors:
                self.add_error(name, "Required by this calculation.")
        # The fields of the other calculation are left out: they are not saved.
        for other, names in self.RULE_FIELDS.items():
            if other != rule:
                for name in names:
                    data[name] = None
        fewest, most = data.get("count_low"), data.get("count_high")
        if fewest is not None and most is not None and most <= fewest:
            self.add_error("count_high", "The most colonies counted must be above the fewest.")
        low, high = data.get("temperature_low"), data.get("temperature_high")
        if low is not None and high is not None and high < low:
            self.add_error(
                "temperature_high", "The highest temperature cannot be below the lowest."
            )
        first, last = data.get("min_hours"), data.get("max_hours")
        if first is not None and last is not None and last < first:
            self.add_error("max_hours", "The latest reading cannot come before the earliest.")
        return data


class ReasonForm(forms.Form):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    reason = reason_field("Reason")


# Method evidence ---------------------------------------------------------------------------


def _text(label=None, rows=3, required=True, help_text=""):
    return forms.CharField(
        label=label,
        required=required,
        max_length=4000,
        widget=forms.Textarea(attrs={"rows": rows}),
        help_text=help_text,
    )


def _model_help(name):
    return MethodEvidence._meta.get_field(name).help_text


class EvidenceChangeForm(GroupedForm):
    """The fields of a method evidence record, as a draft is changed."""

    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    kind = forms.ChoiceField(label="Kind of evidence", choices=SuitabilityKind.choices)
    title = forms.CharField(max_length=160, help_text=_model_help("title"))
    procedure_ref = forms.CharField(
        label="Procedure studied", max_length=200, help_text=_model_help("procedure_ref")
    )
    intended_use = _text("Intended use", help_text=_model_help("intended_use"))
    source = forms.CharField(
        label="Source of the procedure",
        max_length=200,
        required=False,
        help_text=_model_help("source"),
    )
    transfer_approach = forms.ChoiceField(
        label="Transfer approach",
        required=False,
        choices=[("", "Not a transfer"), *MethodEvidence.TransferApproach.choices],
        help_text=_model_help("transfer_approach"),
    )
    protocol_ref = forms.CharField(
        label="Protocol", max_length=200, required=False, help_text=_model_help("protocol_ref")
    )
    report_ref = forms.CharField(
        label="Report", max_length=200, help_text=_model_help("report_ref")
    )
    report_url = forms.URLField(
        label="Report link",
        max_length=500,
        required=False,
        help_text="Optional http or https link to the report in the document system.",
    )
    completed_on = forms.DateField(
        label="Report completed on",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        help_text="Not in the future.",
    )
    conclusion = forms.ChoiceField(choices=MethodEvidence.Conclusion.choices)
    statement = _text("Statement of suitability", help_text=_model_help("statement"))
    deviations = _text("Deviations", required=False, help_text=_model_help("deviations"))
    reason = reason_field()

    groups = [
        ("Evidence", ["kind", "title"]),
        (
            "What was studied",
            ["procedure_ref", "intended_use", "source", "transfer_approach", "protocol_ref"],
        ),
        ("Report", ["report_ref", "report_url", "completed_on"]),
        ("Conclusion", ["conclusion", "statement", "deviations"]),
        ("Change control", ["reason"]),
    ]

    def clean(self):
        data = super().clean()
        kind = data.get("kind")
        if kind == SuitabilityKind.TRANSFER and not data.get("transfer_approach"):
            self.add_error("transfer_approach", "Choose how the transfer was performed.")
        if kind and kind != SuitabilityKind.TRANSFER and data.get("transfer_approach"):
            self.add_error("transfer_approach", "Only a transfer has a transfer approach.")
        return data

    def values(self):
        return {
            name: value
            for name, value in self.cleaned_data.items()
            if name not in ("expected_revision", "reason", "method")
        }


class EvidenceForm(EvidenceChangeForm):
    """A new record: also the method it is for."""

    method = forms.ModelChoiceField(
        queryset=Method.objects.all(),
        widget=RemoteSelect("methods"),
        help_text="The method whose suitability the record shows.",
    )
    groups = [
        ("Evidence", ["method", "kind", "title"]),
        *EvidenceChangeForm.groups[1:],
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        del self.fields["expected_revision"]
        self.fields["reason"].label = "Reason"


class CharacteristicForm(GroupedForm):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    characteristic = forms.ChoiceField(choices=MethodEvidenceCharacteristic.Characteristic.choices)
    detail = forms.CharField(
        max_length=160,
        required=False,
        help_text=MethodEvidenceCharacteristic._meta.get_field("detail").help_text,
    )
    criterion = _text("Acceptance criterion", rows=2)
    result = _text("Result obtained", rows=2)
    outcome = forms.ChoiceField(
        label="Criterion", choices=MethodEvidenceCharacteristic.Outcome.choices
    )
    reason = reason_field("Reason")

    groups = [
        ("Characteristic", ["characteristic", "detail"]),
        ("Criterion and result", ["criterion", "result", "outcome"]),
        ("Change control", ["reason"]),
    ]

    def clean(self):
        data = super().clean()
        if data.get("characteristic") == "other" and not (data.get("detail") or "").strip():
            self.add_error("detail", "Say what was evaluated.")
        return data


class SuitabilityForm(GroupedForm):
    """What a draft method version relies on: an approved record of its method, or an external
    reference only."""

    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    evidence = forms.ModelChoiceField(
        label="Evidence record",
        queryset=MethodEvidence.objects.none(),
        required=False,
        empty_label="None: an external reference only",
        help_text="An approved record of this method that concludes it is suitable. Its kind "
        "and report are used.",
    )
    suitability_kind = forms.ChoiceField(
        label="Suitability basis",
        required=False,
        choices=[("", "Choose"), *SuitabilityKind.choices],
        help_text="Only without an evidence record.",
    )
    suitability_ref = forms.CharField(
        label="Suitability evidence",
        max_length=200,
        required=False,
        help_text="Only without an evidence record: the report and where it is kept.",
    )
    reason = reason_field()

    groups = [
        ("Evidence kept here", ["evidence"]),
        ("Or an external reference", ["suitability_kind", "suitability_ref"]),
        ("Change control", ["reason"]),
    ]

    def __init__(self, *args, choices, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["evidence"].queryset = choices
        self.fields["evidence"].label_from_instance = lambda item: (
            f"{item.identifier} · {item.title} ({item.get_kind_display()}, {item.report_ref})"
        )

    def clean(self):
        data = super().clean()
        if not data.get("evidence"):
            if not data.get("suitability_kind"):
                self.add_error("suitability_kind", "Choose the kind of evidence.")
            if not (data.get("suitability_ref") or "").strip():
                self.add_error("suitability_ref", "Name the report and where it is kept.")
        return data


class ApprovalForm(SignatureIdentityForm):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    reason = forms.CharField(
        label="Approval comment",
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="What you checked before approving.",
    )
    pin = forms.CharField(
        label="Signature PIN",
        widget=forms.PasswordInput(
            attrs={"autocomplete": "off", "inputmode": "numeric"}, render_value=False
        ),
    )

    field_order = ["reason", "signature_username", "pin", "expected_revision"]

    def signing_data(self):
        return {
            "pin": self.cleaned_data["pin"],
            "expected_revision": self.cleaned_data["expected_revision"],
            "reason": self.cleaned_data["reason"],
        }


# Proficiency testing and interlaboratory comparisons --------------------------------------


def _date(label, help_text="", required=True):
    return forms.DateField(
        label=label,
        required=required,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        help_text=help_text,
    )


def _participation_help(name):
    return ProficiencyParticipation._meta.get_field(name).help_text


def _result_help(name):
    return ProficiencyResult._meta.get_field(name).help_text


class AnalystChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return user_label(obj)


class AssessmentChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.label} · {obj.title}"


class ParticipationPlanForm(GroupedForm):
    """The plan of a participation, as quality changes it while it is open."""

    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    kind = forms.ChoiceField(choices=ProficiencyParticipation.Kind.choices)
    provider = forms.CharField(
        label="Provider or organizer", max_length=160, help_text=_participation_help("provider")
    )
    provider_accreditation = forms.CharField(
        label="Provider's accreditation",
        max_length=200,
        required=False,
        help_text=_participation_help("provider_accreditation"),
    )
    scheme = forms.CharField(
        max_length=160, required=False, help_text=_participation_help("scheme")
    )
    round_ref = forms.CharField(
        label="Round", max_length=80, help_text=_participation_help("round_ref")
    )
    test_item = forms.CharField(
        label="Test item", max_length=200, help_text=_participation_help("test_item")
    )
    results_due = _date("Results due", _participation_help("results_due"))
    reason = reason_field()

    groups = [
        ("Comparison", ["kind", "provider", "provider_accreditation", "scheme", "round_ref"]),
        ("Plan", ["test_item", "results_due"]),
        ("Change control", ["reason"]),
    ]

    def values(self):
        return {name: self.cleaned_data[name] for name in proficiency.PLAN_FIELDS}


class ParticipationForm(ParticipationPlanForm):
    """A new participation: also the method it is for."""

    method = forms.ModelChoiceField(
        queryset=Method.objects.all(),
        widget=RemoteSelect("methods"),
        help_text="The method whose results are compared.",
    )
    groups = [
        ("Comparison", ["method", "kind", "provider", "provider_accreditation", "scheme"]),
        ("Plan", ["round_ref", "test_item", "results_due"]),
        ("Change control", ["reason"]),
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        del self.fields["expected_revision"]
        self.fields["reason"].label = "Reason"


class ParticipationReportForm(GroupedForm):
    """The laboratory's report of an open participation."""

    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    method_version = forms.ModelChoiceField(
        label="Method version used",
        queryset=MethodRevision.objects.none(),
        required=False,
        empty_label="Not stated",
        help_text="An approved version of the method.",
    )
    received_on = _date("Item received", required=False)
    reported_on = _date(
        "Results reported", _participation_help("reported_on") + " Not in the future.", False
    )
    data_ref = forms.CharField(
        label="Laboratory records",
        max_length=200,
        required=False,
        help_text=_participation_help("data_ref"),
    )
    report_ref = forms.CharField(
        label="Provider's report",
        max_length=200,
        required=False,
        help_text=_participation_help("report_ref"),
    )
    report_on = _date("Report dated", "Not in the future.", False)
    report_url = forms.URLField(
        label="Report link",
        max_length=500,
        required=False,
        help_text="Optional http or https link to the report.",
    )
    reason = reason_field()

    groups = [
        ("Laboratory", ["method_version", "received_on", "reported_on", "data_ref"]),
        ("Provider's evaluation", ["report_ref", "report_on", "report_url"]),
        ("Change control", ["reason"]),
    ]

    def __init__(self, *args, method, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["method_version"].queryset = proficiency.version_choices(method)

    def values(self):
        return {name: self.cleaned_data[name] for name in proficiency.REPORT_FIELDS}


class ProficiencyResultForm(GroupedForm):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    measurand = forms.CharField(max_length=120, help_text=_result_help("measurand"))
    unit = forms.CharField(max_length=40, required=False)
    reported_value = forms.CharField(
        label="Laboratory's result", max_length=60, help_text=_result_help("reported_value")
    )
    assigned_value = forms.CharField(
        label="Assigned value",
        max_length=60,
        required=False,
        help_text=_result_help("assigned_value"),
    )
    score_kind = forms.ChoiceField(
        label="Score",
        choices=ProficiencyResult.ScoreKind.choices,
        help_text="The kind of score the provider's report gives.",
    )
    score = forms.DecimalField(
        label="Score value",
        max_digits=12,
        decimal_places=4,
        required=False,
        help_text="As the report states it. The outcome follows from it: a z, z′ or ζ score is "
        "satisfactory up to 2 in absolute value, questionable below 3, unsatisfactory from 3; "
        "an En number is satisfactory up to 1.",
    )
    outcome = forms.ChoiceField(
        label="Provider's evaluation",
        choices=[("", "—"), *ProficiencyOutcome.choices],
        required=False,
        help_text="Only for a result without a score: the provider's evaluation as stated.",
    )
    performed_by = AnalystChoice(
        label="Analyst",
        queryset=proficiency.performers(),
        widget=RemoteSelect("analysts"),
        help_text="Who performed the analysis: an active analyst.",
    )
    note = _text("Note", rows=2, required=False, help_text=_result_help("note"))
    reason = reason_field("Reason")

    groups = [
        ("Result", ["measurand", "unit", "reported_value", "assigned_value", "performed_by"]),
        ("Provider's score", ["score_kind", "score", "outcome", "note"]),
        ("Change control", ["reason"]),
    ]

    def clean(self):
        data = super().clean()
        kind, score = data.get("score_kind"), data.get("score")
        if kind == ProficiencyResult.ScoreKind.NONE:
            if score is not None:
                self.add_error("score", "A result without a score has no score value.")
            if not data.get("outcome"):
                self.add_error("outcome", "Choose the provider's evaluation.")
        elif kind:
            if score is None:
                self.add_error("score", "Enter the score the provider gave.")
            if data.get("outcome"):
                self.add_error("outcome", "The outcome follows from the score: leave this empty.")
        return data


class ReviewForm(SigningForm):
    """The review of a participation's outcome, signed."""

    conclusion = _text(
        "Review of the outcome",
        rows=4,
        help_text="How the laboratory performed, compared with its earlier rounds, and whether "
        "anything calls for action.",
    )
    follow_up = forms.BooleanField(
        label="Corrective follow-up",
        required=False,
        help_text="Required when a result is unsatisfactory. The participation then stays open "
        "until another quality person closes the follow-up.",
    )


class FollowUpForm(GroupedForm):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    cause = _text("Cause", help_text=_participation_help("cause"), required=False)
    actions = _text("Corrective actions", help_text=_participation_help("actions"), required=False)
    reported_results = _text(
        "Results already reported",
        help_text=_participation_help("reported_results"),
        required=False,
    )
    impact_assessment = AssessmentChoice(
        label="Impact assessment",
        queryset=None,
        required=False,
        widget=RemoteSelect("impact-assessments"),
        help_text="Optional: the impact assessment of the results already reported. It must be "
        "concluded before the follow-up is closed.",
    )
    quality_reference = forms.CharField(
        label="Quality-system reference",
        max_length=200,
        required=False,
        help_text=_participation_help("quality_reference"),
    )
    effectiveness = _text(
        "Effectiveness check", help_text=_participation_help("effectiveness"), required=False
    )
    reason = reason_field()

    groups = [
        ("Investigation", ["cause", "actions"]),
        ("Results already reported", ["reported_results", "impact_assessment"]),
        ("Effectiveness", ["effectiveness", "quality_reference"]),
        ("Change control", ["reason"]),
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["impact_assessment"].queryset = proficiency.assessment_choices()

    def values(self):
        return {name: self.cleaned_data[name] for name in proficiency.FOLLOW_UP_FIELDS}
