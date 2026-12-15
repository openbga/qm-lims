from django import forms
from django.conf import settings
from django.utils import timezone
from django.utils.html import escape

from catalog.forms import TZ, GroupedForm, LocalDateTimeInput, _text
from core.forms import SignatureIdentityForm
from laboratory.stock import STOCK_UNITS
from nonconformances import forms as nonconformance_fields
from nonconformances import services as nonconformances

from .models import AnalyticalTest, Investigation, InvestigationEntry, Isolate
from .readings import targets

VALUE = {"max_digits": 20, "decimal_places": 8}


def _reason(label="Reason", help_text=""):
    return forms.CharField(
        label=label,
        help_text=help_text,
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 2}),
    )


def _raw_reference():
    return forms.CharField(
        label="Original record",
        max_length=200,
        help_text="Notebook page, instrument file or worksheet holding the original observation.",
    )


class ReasonForm(forms.Form):
    reason = _reason()


class RevisionReasonForm(ReasonForm):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)


class EscalateForm(RevisionReasonForm):
    """The escalation offers the nonconformance raised with it while none is recorded."""

    def __init__(self, *args, offer_nonconformance=False, offer_lab_ops=False, **kwargs):
        super().__init__(*args, **kwargs)
        if offer_nonconformance:
            nonconformance_fields.offer(self, last_system=nonconformance_fields.last_system())
            if offer_lab_ops:
                nonconformance_fields.offer_handoff(self)

    def clean(self):
        return nonconformance_fields.clean_offered(self, super().clean())


def bench_fields(choices, method):
    """Equipment and reagent or standard lot checkboxes from the bench's choices.

    A kind is required when the method requires it, or when the bench says the method version
    lists one that every result records (``choices["required"]``); a kind with no choices that
    is not required is left out. ``cleaned_data`` keys are the service's ``equipment_ids`` and
    ``reagent_ids``.
    """
    fields = {}
    listed = choices.get("required") or {}
    for key, choice_key, label, required, noun in [
        ("equipment_ids", "equipment", "Equipment used", method.requires_equipment, "instrument"),
        (
            "reagent_ids",
            "reagents",
            "Reagent and standard lots used",
            method.requires_reagent,
            "reagent or standard lot",
        ),
    ]:
        required = required or bool(listed.get(choice_key))
        options = list(choices.get(choice_key, []))
        if not options and not required:
            continue
        if required:
            help_text = f"This method requires at least one {noun}."
            if not options:
                help_text += f" No {noun} is available to select."
        else:
            help_text = f"Select every {noun} used, if any."
        fields[key] = forms.TypedMultipleChoiceField(
            label=label,
            choices=[(str(pk), text) for pk, text in options],
            coerce=int,
            required=required,
            widget=forms.CheckboxSelectMultiple(attrs={"class": "form-check-input"}),
            help_text=help_text,
            error_messages={"required": f"Select the {noun} used; this method requires one."},
        )
    return fields


class BenchForm(forms.Form):
    """A form recording work at the bench: adds the equipment and lot checkboxes before the
    original record. Pass ``choices`` (from the bench) and the frozen ``method``."""

    def __init__(self, *args, choices, method, **kwargs):
        super().__init__(*args, **kwargs)
        extra = bench_fields(choices, method)
        if extra:
            fields = dict(self.fields)
            ordered = {}
            for name, field in fields.items():
                if name == "raw_reference":
                    ordered.update(extra)
                ordered[name] = field
            self.fields = ordered

    def bench_field(self, subject):
        """The checkbox field whose selected choice names ``subject``, or None."""
        for name in ("equipment_ids", "reagent_ids"):
            field = self.fields.get(name)
            selected = {str(v) for v in self.cleaned_data.get(name, [])} if field else set()
            for value, text in field.choices if field else ():
                if value in selected and subject in str(text).split():
                    return name
        return None


class ObservationForm(BenchForm):
    """Batch QC result (batch QC checks stay numeric and directly entered)."""

    value = forms.DecimalField(
        label="Observed value",
        help_text="Exact value as read; at most 8 decimal places. Never enter a nondetect as zero.",
        **VALUE,
    )
    raw_reference = _raw_reference()


class CorrectionForm(ObservationForm):
    """QC result correction (batch QC checks stay numeric)."""

    reason = _reason("Reason for correction", "The original value stays visible in the record.")


class ReadingForm(BenchForm):
    """A test observation shaped by its frozen requirement.

    Numeric and count: a value with an optional "reported as less than" choice. Qualitative: one
    outcome from the requirement's controlled pair plus what was observed. Calculated (the
    method has a calculation): one value per approved input; the server calculates the result.
    ``cleaned_data`` holds exactly the service's arguments. For large-unit Test B the entry
    form also carries the revision at which the next unit and its recording group were shown.
    """

    raw_reference = _raw_reference()

    def __init__(self, *args, spec, choices, expected_revision=None, **kwargs):
        super().__init__(*args, choices=choices, method=spec.method, **kwargs)
        self.spec = spec
        fields = {}
        if expected_revision is not None:
            fields["expected_revision"] = forms.IntegerField(
                widget=forms.HiddenInput, initial=expected_revision
            )
        calculation = spec.calculation
        if calculation is not None:
            for item in calculation.inputs:
                fields[f"input_{item.code}"] = forms.DecimalField(
                    label=item.label,
                    help_text=f"Exact value as read, in {escape(item.unit)}; "
                    "at most 8 decimal places.",
                    widget=forms.NumberInput(attrs={"unit": item.unit}),
                    **VALUE,
                )
        elif spec.is_qualitative:
            fields["outcome"] = forms.ChoiceField(
                label="Observed result",
                choices=spec.outcomes,
                widget=forms.RadioSelect(attrs={"class": "form-check-input"}),
                help_text=f"Acceptance: {escape(spec.acceptance)}.",  # help text renders unescaped
            )
            fields["observed_text"] = forms.CharField(
                label="What was observed",
                max_length=200,
                help_text="Describe the observation itself, e.g. what was seen or how the "
                "test reacted; the outcome is recorded separately.",
            )
        elif spec.is_mass_variation:
            # Mass variation: the unit's mass, from which its content is estimated with the
            # assay result A; never less than a value.
            fields["value"] = forms.DecimalField(
                label="Mass of the unit",
                help_text=f"Exact mass as weighed, in {escape(spec.reading_unit)}, greater than "
                "zero; at most 8 decimal places. For a capsule, the net mass of its contents; for "
                "a liquid, the mass removed from the container.",
                widget=forms.NumberInput(attrs={"unit": spec.reading_unit}),
                **VALUE,
            )
        elif spec.is_staged and spec.stages.by_count:
            # The count of one sample of a plan of sampling by attributes: never less than a
            # value, never rounded.
            most = " and at most the units of the sample" if spec.stages.counts == "items" else ""
            fields["value"] = forms.DecimalField(
                label="Count found in this sample",
                help_text=f"The {spec.stages.counted} found in the units of this sample: a whole "
                f"number of zero or more{most}.",
                widget=forms.NumberInput(attrs={"unit": spec.unit}),
                **VALUE,
            )
        else:
            count = spec.result_type == "count"
            fields["value"] = forms.DecimalField(
                label="Observed count" if count else "Observed value",
                help_text=(
                    "Whole number of zero or more, exactly as read. "
                    if count
                    else "Exact value as read; at most 8 decimal places. "
                )
                + "Never enter a nondetect as zero: enter the reporting limit and choose "
                "\u201cReported as less than this value\u201d.",
                widget=forms.NumberInput(attrs={"unit": spec.unit} if spec.unit else None),
                **VALUE,
            )
            fields["less_than"] = forms.BooleanField(
                label="Reported as less than this value",
                required=False,
                widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
                help_text="For a result below the reporting or detection limit (shown as &lt;10). "
                "It is stored as recorded and never converted to zero or to the number.",
            )
        # The instrument reading each value was read from, filled by the page's script; empty
        # for a typed value (analytical.readings).
        for _, _, name in targets(spec).values():
            fields[f"reading_{name}"] = forms.CharField(
                required=False, max_length=20, widget=forms.HiddenInput
            )
        reason = self.fields.pop("reason", None)
        self.fields = {**fields, **self.fields}
        if reason is not None:
            self.fields["reason"] = reason

    def clean(self):
        data = super().clean()
        readings = {}
        for target, (_, _, name) in targets(self.spec).items():
            if pk := data.pop(f"reading_{name}", ""):
                readings[target] = pk
        data["readings"] = readings
        calculation = self.spec.calculation
        if calculation is not None:
            data["inputs"] = {i.code: data.pop(f"input_{i.code}", None) for i in calculation.inputs}
            data["value"], data["qualifier"] = None, ""
            data["outcome"], data["observed_text"] = "", ""
        elif self.spec.is_qualitative:
            data["value"], data["qualifier"] = None, ""
        else:
            data["qualifier"] = "<" if data.pop("less_than", False) else ""
            data["outcome"], data["observed_text"] = "", ""
        return data


class ContractResultForm(forms.Form):
    """What a contract laboratory's report states for a test: the laboratory, the report and
    every replicate, shaped by the frozen requirement.

    ``cleaned_data`` holds exactly the service's arguments (expected_revision, laboratory_id,
    report_number, report_date, raw_reference, readings, the reported assay and its expected
    test for mass variation and, for a correction, reason).
    """

    laboratory_id = forms.TypedChoiceField(
        label="Contract laboratory",
        coerce=int,
        help_text="Laboratories with a signed approval for this method. The approval must cover "
        "the date of the report.",
        error_messages={"required": "Select the contract laboratory that issued the report."},
    )
    report_number = forms.CharField(
        label="Report number",
        max_length=120,
        help_text="As printed on the laboratory's report or certificate of analysis.",
    )
    report_date = forms.DateField(
        label="Date of the report",
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        help_text="As printed. It cannot be in the future.",
    )
    raw_reference = forms.CharField(
        label="Where the report is kept",
        max_length=200,
        help_text="Document number or location in your controlled records.",
    )
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)

    @classmethod
    def size_refusal(cls, spec):
        # Two controls per unit. Leave room for CSRF and a correction reason so
        # that any report that can be recorded can also be corrected.
        maximum = settings.DATA_UPLOAD_MAX_NUMBER_FIELDS
        if (
            spec.unit_plan
            and maximum is not None
            and 2 * spec.replicates + len(cls.base_fields) + 2 > maximum
        ):
            return (
                "This plan has too many units for a single contract laboratory report form. "
                "Record in-house work one sample unit at a time."
            )
        return ""

    def __init__(self, *args, spec, laboratories, correcting=False, recorded=0, **kwargs):
        super().__init__(*args, **kwargs)
        self.spec = spec
        self.fields["laboratory_id"].choices = [
            ("", "Select the laboratory"),
            *[(str(pk), label) for pk, label in laboratories],
        ]
        if spec.is_staged:
            self._unit_fields(correcting, recorded)
            return
        fields = {}
        for number in range(1, spec.replicates + 1):

            def label(text, number=number):
                if spec.unit_plan:
                    return f"Unit {number} {text[0].lower()}{text[1:]}"
                if spec.replicates == 1:
                    return text
                return f"Replicate {number} {text[0].lower()}{text[1:]}"

            if spec.is_qualitative:
                fields[f"outcome_{number}"] = forms.ChoiceField(
                    label=label("Reported result"),
                    choices=spec.outcomes,
                    widget=forms.RadioSelect(attrs={"class": "form-check-input"}),
                    help_text=f"Acceptance: {escape(spec.acceptance)}.",  # renders unescaped
                )
                fields[f"observed_text_{number}"] = forms.CharField(
                    label=label("Wording on the report"),
                    max_length=200,
                    help_text="The result in the report's own words, e.g. Complies.",
                )
            else:
                count = spec.result_type == "count"
                fields[f"value_{number}"] = forms.DecimalField(
                    label=label("Reported value") + (f" ({spec.unit})" if spec.unit else ""),
                    help_text=(
                        "Whole number of zero or more, as the report states it. "
                        if count
                        else "As the report states it; at most 8 decimal places. "
                    )
                    + "Do not convert a result stated in another unit, and never enter a "
                    "nondetect as zero.",
                    **VALUE,
                )
                fields[f"less_than_{number}"] = forms.BooleanField(
                    label=label("Reported as less than this value"),
                    required=False,
                    widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
                    help_text="For a result printed as &lt;10. It is kept as reported and never "
                    "becomes zero or the number.",
                )
        hidden = self.fields.pop("expected_revision")
        self.fields.update(fields)
        if correcting:
            self.fields["reason"] = _reason(
                "Reason for correction", "The result recorded before stays visible in the record."
            )
        self.fields["expected_revision"] = hidden

    def _unit_fields(self, correcting, recorded):
        """A test judged in stages: a row for every unit of every stage (a count for every
        sample of a sampling plan). The first stage, and the units a correction already holds,
        are required; the report fills the later stages it reached."""
        spec = self.spec
        stages = spec.stages
        plan = stages.by_count
        self.units = len(stages.stages) if plan else stages.total
        first = 1 if plan else stages.totals[0]
        fields = {}
        if spec.is_mass_variation:
            fields["expected_assay_id"] = forms.IntegerField(widget=forms.HiddenInput)
            fields["reported_assay"] = forms.DecimalField(
                label="Assay result A on the report",
                help_text="Check that the report used the reviewed assay shown above. "
                "Enter A exactly as reported, without rounding or converting units.",
                widget=forms.NumberInput(attrs={"unit": spec.unit}),
                **VALUE,
            )
        for number in range(1, self.units + 1):
            required = number <= max(first, recorded)
            if spec.is_qualitative:
                # A unit of a later stage starts as not reported, and can be set back to it.
                fields[f"outcome_{number}"] = forms.ChoiceField(
                    label=f"Unit {number}: reported result",
                    choices=spec.outcomes if required else [("", "Not reported"), *spec.outcomes],
                    required=required,
                    widget=forms.RadioSelect(attrs={"class": "form-check-input"}),
                )
                fields[f"observed_text_{number}"] = forms.CharField(
                    label=f"Unit {number}: wording on the report",
                    max_length=200,
                    required=required,
                    help_text="The unit's result in the report's own words, e.g. Disintegrated "
                    "in 7 minutes."
                    if number == 1
                    else "",
                )
            elif plan:
                sample = stages.stages[number - 1].sample
                fields[f"value_{number}"] = forms.DecimalField(
                    label=f"Count found in sample {number}",
                    required=required,
                    help_text=f"The {stages.counted} the report found in the {sample} units of "
                    "this sample: a whole number of zero or more.",
                    widget=forms.NumberInput(attrs={"unit": spec.unit}),
                    **VALUE,
                )
            else:
                fields[f"value_{number}"] = forms.DecimalField(
                    label=f"Mass of unit {number}" if spec.is_mass_variation else f"Unit {number}",
                    required=required,
                    help_text="As the report states it; at most 8 decimal places. Do not convert "
                    "a result stated in another unit."
                    if number == 1
                    else "",
                    widget=forms.NumberInput(attrs={"unit": spec.reading_unit}),
                    **VALUE,
                )
        hidden = self.fields.pop("expected_revision")
        self.fields.update(fields)
        if correcting:
            self.fields["reason"] = _reason(
                "Reason for correction", "The result recorded before stays visible in the record."
            )
        self.fields["expected_revision"] = hidden

    def _unit_names(self, number):
        if self.spec.is_qualitative:
            return [f"outcome_{number}", f"observed_text_{number}"]
        return [f"value_{number}"]

    def grouped(self):
        """A test judged in stages: the report, then the units of each stage in its own section.
        Any other test lists its fields as they come (None)."""
        if not self.spec.is_staged:
            return None
        stages = self.spec.stages
        report = ["laboratory_id", "report_number", "report_date", "raw_reference"]
        if self.spec.is_mass_variation:
            report.append("reported_assay")
        groups = [("Report", [self[name] for name in report])]
        if stages.by_count:
            for number, stage in enumerate(stages.stages, start=1):
                legend = f"Sample {number}: {stage.sample} units"
                if number > 1:
                    legend += ", when the report inspected it"
                groups.append((legend, [self[name] for name in self._unit_names(number)]))
        else:
            start = 1
            for number, total in enumerate(stages.totals, start=1):
                legend = f"Stage {number}: units {start} to {total}"
                if number > 1:
                    legend += ", when the report reached it"
                names = [n for unit in range(start, total + 1) for n in self._unit_names(unit)]
                groups.append((legend, [self[name] for name in names]))
                start = total + 1
        if "reason" in self.fields:
            groups.append(("Correction", [self["reason"]]))
        return groups

    def _clean_units(self, data):
        """The units entered, in order, up to the last one filled: a unit left blank before a
        filled one, or a qualitative unit with half its fields, is refused on its row."""
        rows = []
        for number in range(1, self.units + 1):
            if self.spec.is_qualitative:
                outcome = data.pop(f"outcome_{number}", "") or ""
                wording = (data.pop(f"observed_text_{number}", "") or "").strip()
                blank = not outcome and not wording
                missing = f"outcome_{number}" if not outcome else f"observed_text_{number}"
                if not blank and not (outcome and wording) and missing not in self.errors:
                    # A required field left empty already says so.
                    self.add_error(
                        missing,
                        "Choose the reported result." if not outcome else "Enter the wording.",
                    )
                reading = {
                    "value": None,
                    "qualifier": "",
                    "outcome": outcome,
                    "observed_text": wording,
                }
            else:
                value = data.pop(f"value_{number}", None)
                blank = value is None and f"value_{number}" not in self.errors
                reading = {"value": value, "qualifier": "", "outcome": "", "observed_text": ""}
            rows.append((number, blank, reading))
        last = max((number for number, blank, _ in rows if not blank), default=0)
        what = "sample" if self.spec.stages.by_count else "unit"
        for number, blank, _ in rows[:last]:
            if blank and self._unit_names(number)[0] not in self.errors:
                self.add_error(
                    self._unit_names(number)[0],
                    f"Enter {what} {number}, or leave every later {what} blank: the report "
                    f"states each {what} of every stage it reached.",
                )
        return [reading for _, _, reading in rows[:last]]

    def clean(self):
        data = super().clean()
        if self.spec.is_staged:
            data["readings"] = self._clean_units(data)
            return data
        readings = []
        for number in range(1, self.spec.replicates + 1):
            if self.spec.is_qualitative:
                readings.append(
                    {
                        "value": None,
                        "qualifier": "",
                        "outcome": data.pop(f"outcome_{number}", ""),
                        "observed_text": data.pop(f"observed_text_{number}", ""),
                    }
                )
            else:
                readings.append(
                    {
                        "value": data.pop(f"value_{number}", None),
                        "qualifier": "<" if data.pop(f"less_than_{number}", False) else "",
                        "outcome": "",
                        "observed_text": "",
                    }
                )
        data["readings"] = readings
        return data

    def bench_field(self, subject):
        """A refusal names the laboratory; show it beside the laboratory selected."""
        return "laboratory_id"

    @staticmethod
    def initial_from(test, observations, *, assay=None):
        """Initial values for correcting a recorded contract laboratory result."""
        source = observations[0].contract
        initial = {
            "laboratory_id": str(source["laboratory"].get("id", "")),
            "report_number": source["report"].get("number", ""),
            "report_date": source["report"].get("date", ""),
            "raw_reference": observations[0].raw_reference,
        }
        # A replacement assay needs a fresh check of the report, even at the same value.
        if assay and source.get("assay", {}).get("result") == assay:
            initial["reported_assay"] = source["assay"]["reported"]
        for observation in observations:
            number = observation.replicate
            if test.spec.is_qualitative:
                initial[f"outcome_{number}"] = observation.outcome
                initial[f"observed_text_{number}"] = observation.observed_text
            else:
                initial[f"value_{number}"] = observation.value_text.removeprefix("<")
                if not test.spec.is_staged:
                    initial[f"less_than_{number}"] = observation.qualifier == "<"
        return initial


class ReadingCorrectionForm(ReadingForm):
    reason = _reason("Reason for correction", "The original result stays visible in the record.")


class BatchForm(forms.Form):
    number = forms.CharField(label="Batch number", max_length=80)
    method_code = forms.ChoiceField(label="Method revision")
    reason = _reason()

    def __init__(self, *args, methods=(), earlier=(), **kwargs):
        """``methods``: (code, payload) of the revisions in force. ``earlier``: (code, revision)
        of earlier revisions that tests in progress are frozen to, offered as ``code@revision``
        (a method code is a slug and holds no ``@``)."""
        super().__init__(*args, **kwargs)
        self.fields["method_code"].choices = [
            (code, f"{code} revision {payload['revision']}") for code, payload in methods
        ] + [
            (
                f"{code}@{revision}",
                f"{code} revision {revision} · earlier version, for tests in progress",
            )
            for code, revision in earlier
        ]

    def batch_data(self):
        """The form's values as ``create_batch`` takes them."""
        data = dict(self.cleaned_data)
        code, _, revision = data["method_code"].partition("@")
        data["method_code"] = code
        if revision:
            data["revision"] = int(revision)
        return data


class BatchAssignForm(forms.Form):
    batch = forms.ModelChoiceField(label="Open QC batch", queryset=None)
    reason = _reason()

    def __init__(self, *args, batches, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["batch"].queryset = batches


class EntryForm(forms.Form):
    kind = forms.ChoiceField(
        label="Entry type",
        choices=[
            (k.value, k.label)
            for k in (
                InvestigationEntry.Kind.ASSESSMENT,
                InvestigationEntry.Kind.HYPOTHESIS,
                InvestigationEntry.Kind.EVIDENCE,
                InvestigationEntry.Kind.IMPACT,
            )
        ],
    )
    text = forms.CharField(label="Entry", max_length=4000, widget=forms.Textarea(attrs={"rows": 4}))
    external_reference = forms.CharField(
        label="Controlled reference",
        max_length=200,
        required=False,
        help_text="Deviation, CAPA or document number in the external quality system, if any.",
    )


class SigningForm(SignatureIdentityForm):
    """Signing username and PIN are checked by the shared signing service, never stored here."""

    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    pin = forms.CharField(
        label="Signature PIN",
        widget=forms.PasswordInput(attrs={"autocomplete": "off", "inputmode": "numeric"}),
    )
    reason = _reason()

    field_order = ["signature_username", "pin", "reason", "expected_revision"]


class RetestForm(SigningForm):
    kind = forms.ChoiceField(
        label="Authorize",
        choices=[
            (AnalyticalTest.Kind.RETEST.value, "Retest of the original sample"),
            (AnalyticalTest.Kind.RESAMPLE.value, "Resample: test a newly collected sample"),
        ],
        widget=forms.RadioSelect,
    )
    sample = forms.ModelChoiceField(
        label="New sample (resample only)", queryset=None, required=False
    )
    reason = _reason("Scientific justification and plan")

    field_order = ["kind", "sample", "reason", "signature_username", "pin", "expected_revision"]

    def __init__(self, *args, samples, material="the material that was pulled", **kwargs):
        """``samples`` are the untested samples a resample may use; ``None`` for the
        investigation of a stability pull or a reassessment, which is retested on the material
        taken for it (``material`` names it)."""
        super().__init__(*args, **kwargs)
        if samples is None:
            del self.fields["sample"]
            self.fields["kind"].choices = [
                (AnalyticalTest.Kind.RETEST.value, f"Retest of {material}"),
            ]
            self.fields["kind"].initial = AnalyticalTest.Kind.RETEST.value
        else:
            self.fields["sample"].queryset = samples


class NotCompletedForm(SigningForm):
    """Signed record that an open test cannot be completed. ``repeat`` and ``sample`` are
    offered only when the test is repeated (``repeated``): a test of an investigation, or one
    holding readings outside its limits, is left to the investigation."""

    cause = forms.ChoiceField(
        label="Cause",
        choices=[("", "Choose the cause")] + AnalyticalTest.NotCompletedCause.choices,
    )
    repeat = forms.ChoiceField(
        label="Repeat the test",
        choices=[
            ("same", "On the same sample"),
            ("sample", "On another sample of the lot"),
        ],
        widget=forms.RadioSelect,
    )
    sample = forms.ModelChoiceField(
        label="Sample for the repeat",
        queryset=None,
        required=False,
        help_text="Only for a repeat on another sample: a sample of this lot recorded after this "
        "test was assigned, holding no tests of its own and standing in for no other sample. It "
        "then stands in for this test's sample, and the lot no longer requires tests of its own "
        "on it: choose the replacement sample, not another routine one.",
    )
    reason = _reason(
        "Why the test cannot be completed",
        "What happened and where it is recorded, for example a deviation number.",
    )

    field_order = [
        "cause",
        "repeat",
        "sample",
        "reason",
        "signature_username",
        "pin",
        "expected_revision",
    ]

    def __init__(self, *args, repeated, samples, material="the material that was pulled", **kwargs):
        """``samples`` are the samples a repeat may use, or ``None`` for the test of a stability
        pull or a reassessment, which is repeated on the material taken for it (``material``
        names it)."""
        super().__init__(*args, **kwargs)
        if not repeated:
            del self.fields["repeat"]
            del self.fields["sample"]
        elif samples is None:
            del self.fields["sample"]
            self.fields["repeat"].choices = [("same", f"On {material}")]
            self.fields["repeat"].initial = "same"
        else:
            self.fields["sample"].queryset = samples
            if not samples.exists():
                self.fields["repeat"].choices = [("same", "On the same sample")]
                self.fields["repeat"].initial = "same"
                self.fields[
                    "repeat"
                ].help_text = (
                    "To repeat it on another sample, record a new sample of the lot first."
                )
                del self.fields["sample"]

    def clean(self):
        data = super().clean()
        if data.get("repeat") == "sample" and not data.get("sample"):
            self.add_error("sample", "Choose the sample the test is repeated on.")
        if data.get("repeat") != "sample":
            data["sample"] = None
        return data


class ConcludeForm(SigningForm):
    outcome = forms.ChoiceField(
        label="Outcome", choices=Investigation.Outcome.choices, widget=forms.RadioSelect
    )
    assignable_cause = forms.CharField(
        label="Assignable laboratory cause",
        required=False,
        max_length=4000,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Required to invalidate the original result; cite the supporting evidence.",
    )
    reason = _reason("Conclusion")

    field_order = [
        "outcome",
        "assignable_cause",
        "reason",
        "signature_username",
        "pin",
        "expected_revision",
    ]

    def __init__(self, *args, offer_nonconformance=False, **kwargs):
        """While no nonconformance is recorded, the conclusion offers one, or the reason none is
        needed; a confirmed result needs one of them."""
        super().__init__(*args, **kwargs)
        if offer_nonconformance:
            nonconformance_fields.offer(
                self, not_needed=True, last_system=nonconformance_fields.last_system()
            )
            self.fields[
                nonconformances.NONE_NEEDED
            ].help_text = "Required for a confirmed result when no nonconformance is given."

    def clean(self):
        data = nonconformance_fields.clean_offered(self, super().clean())
        if data.get("outcome") == Investigation.Outcome.CONFIRMED:
            nonconformance_fields.require_one(self, data, nonconformances.REQUIRED_INVESTIGATION)
        return data


class IsolateForm(GroupedForm):
    """What the colony picked from a lot's test looks like and where it was picked."""

    colony = _text("Colony", help_text=Isolate._meta.get_field("colony").help_text)
    groups = [("Isolate", ["colony"])]


class SampleUseForm(GroupedForm):
    """The quantity of sample a test used and what it was taken from
    (``analytical.sample_use.record_use``)."""

    source = forms.ChoiceField(
        label="Taken from",
        choices=(),
        help_text="The sample itself, or the aliquot of it the portion was taken from.",
    )
    quantity = forms.DecimalField(
        label="Quantity used",
        max_digits=14,
        decimal_places=4,
        min_value=0,
        widget=forms.TextInput(attrs={"inputmode": "decimal"}),
    )
    quantity_unit = forms.ChoiceField(label="Unit", choices=())
    used_at = forms.DateTimeField(
        label=f"Used at ({TZ})", widget=LocalDateTimeInput(), initial=timezone.now
    )
    note = forms.CharField(
        required=False,
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Optional: for example the preparation it was weighed for, or the balance used.",
    )
    groups = [
        ("Portion", ["source", "quantity", "quantity_unit", "used_at"]),
        ("Note", ["note"]),
    ]

    def __init__(self, *args, sources=(), **kwargs):
        super().__init__(*args, **kwargs)
        usable = [s for s in sources if not s.refusal]
        self.fields["source"].choices = [(s.key, s.label) for s in usable]
        if usable:
            self.fields["source"].initial = usable[0].key
        # Every unit any source is given in; the service refuses one of another kind.
        units = {}
        for found in usable:
            units.update(found.units())
        self.fields["quantity_unit"].choices = [
            (unit, label) for unit, label in STOCK_UNITS if unit in units
        ]
        # The unit it is counted in when offered (a count in µg is given in mg, g or kg).
        self.fields["quantity_unit"].initial = next(
            (s.unit for s in usable if s.unit in units), "g" if "g" in units else None
        )
        if usable and usable[0].key == "material":  # a test of a pull or a reassessment
            self.fields["source"].help_text = (
                "Use the material pulled or the sample recorded for the reassessment "
                "or additional testing."
            )

    def clean_quantity(self):
        value = self.cleaned_data["quantity"]
        if value <= 0:
            raise forms.ValidationError("Enter the quantity used, more than zero.")
        return value


class SampleUseWithdrawForm(forms.Form):
    reason = _reason(help_text="Why this quantity was recorded in error.")
