import json

from django import forms
from django.conf import settings
from django.utils import timezone

from catalog.models import Material, Specification
from core.forms import LocalDateTimeInput, mark_required_when
from core.lookups import LOOKUPS, RemoteSelect
from laboratory.eligibility import equipment_findings
from laboratory.forms import (
    DATE,
    ReasonForm,
    SigningForm,
    date_field,
    reason_field,
)
from laboratory.models import Equipment
from quality.models import Lot, LotState

from . import enrolment
from .models import (
    Hold,
    Protocol,
    ProtocolCondition,
    ProtocolTimepoint,
    ReserveCustody,
    ReserveExamination,
    ReserveSample,
    RetentionObligation,
    StorageExcursion,
    StorageLocation,
    Study,
)

# A lot cancelled as received in error has no material to keep, study or hold.
WITH_MATERIAL = Lot.objects.exclude(state=LotState.CANCELLED)

__all__ = ["ReasonForm", "SigningForm"]


class SpecificationChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return (
            f"{obj.code} · {obj.title} ({obj.material.code}, {obj.get_stage_display()}, "
            f"scope {obj.scope})"
        )


class ProtocolForm(forms.ModelForm):
    material = forms.ModelChoiceField(
        label="Ongoing stability material",
        queryset=Material.objects.all(),
        widget=RemoteSelect("materials"),
        required=False,
        help_text="Choose the catalog material for yearly enrolment. Leave both this "
        "and the yearly counts blank for a protocol without a yearly programme.",
    )
    annual_batches = forms.CharField(
        label="Yearly batches by primary packaging",
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="One packaging type and required lot count per line, for example "
        "Bottle = 2. Use each type once.",
    )
    specification = SpecificationChoiceField(
        queryset=Specification.objects.none(),
        widget=RemoteSelect("specifications"),
        required=False,
        label="Acceptance criteria (specification)",
        help_text="The specification whose approved version in force states the acceptance "
        "criterion of each test, for example the shelf-life specification of the product. "
        "Pulls are then tested in the system. Leave empty to link samples or external "
        "evidence instead. It cannot be changed later; a new protocol version names another.",
    )
    reason = reason_field(max_length=2000)

    class Meta:
        model = Protocol
        fields = [
            "code",
            "title",
            "product",
            "document_ref",
            "document_url",
            "test_profile_ref",
            "specification",
            "material",
            "annual_batches",
            "basis",
        ]
        widgets = {"basis": forms.Textarea(attrs={"rows": 3})}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["specification"].queryset = Specification.objects.select_related(
            "material"
        ).order_by("code")

    def clean_annual_batches(self):
        lines = []
        for row in self.cleaned_data["annual_batches"].splitlines():
            if not row.strip():
                continue
            name, _, count = row.rpartition("=")
            try:
                batches = int(count.strip())
            except ValueError:
                batches = 0
            if not name.strip() or not count.strip().isdecimal() or batches < 1:
                raise forms.ValidationError(
                    "Use a packaging type = positive whole number on each line."
                )
            lines.append({"type": " ".join(name.split()), "batches": batches})
        if lines:
            enrolment.validate_packaging([item["type"] for item in lines])
        return lines


class ConditionForm(forms.ModelForm):
    reason = reason_field(max_length=2000)

    class Meta:
        model = ProtocolCondition
        fields = ["label", "setpoint", "temperature_c", "humidity_pct"]
        labels = {"temperature_c": "Temperature (°C)", "humidity_pct": "Relative humidity (%)"}


class TimepointForm(forms.ModelForm):
    test_codes = forms.CharField(
        label="Tests", help_text="Test codes separated by commas, from the approved profile."
    )
    reason = reason_field(max_length=2000)

    class Meta:
        model = ProtocolTimepoint
        fields = ["condition", "label", "interval_days", "window_days", "test_codes"]
        labels = {"interval_days": "Interval (days)", "window_days": "Window (± days)"}

    def __init__(self, *args, protocol, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["condition"].queryset = protocol.conditions.all()

    def clean_test_codes(self):
        codes = [c.strip() for c in self.cleaned_data["test_codes"].split(",") if c.strip()]
        if not codes or len(set(codes)) != len(codes):
            raise forms.ValidationError("List one or more distinct test codes.")
        return codes


class StudyForm(forms.Form):
    identifier = forms.CharField(max_length=60)
    protocol = forms.ModelChoiceField(queryset=Protocol.objects.none(), label="Approved protocol")
    lot = forms.ModelChoiceField(queryset=Lot.objects.none(), widget=RemoteSelect("study-lots"))
    packaging = forms.ChoiceField(
        label="Primary packaging",
        required=False,
        help_text="For an ongoing programme, select a type on the approved protocol.",
    )
    container_closure = forms.CharField(max_length=200, label="Container and closure")
    start_date = date_field(
        label="Time zero", help_text="Date the study actually started; today or earlier."
    )
    additional_reason = forms.ChoiceField(
        label="Additional study",
        required=False,
        choices=[("", "No"), *Study.Additional.choices],
        help_text="Select a reason only for work beyond the yearly count. Explain it below.",
    )
    reason = reason_field(max_length=2000)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["protocol"].queryset = Protocol.objects.filter(state="approved")
        selected = self["protocol"].value()
        versions = self.fields["protocol"].queryset.filter(material__isnull=False)
        rules = {str(pk): rule for pk, rule in versions.values_list("pk", "annual_batches")}
        available = [rules.get(str(selected), [])] if selected else rules.values()
        names = {item["type"] for rule in available for item in rule}
        self.fields["packaging"].choices = [("", "—"), *((name, name) for name in sorted(names))]
        if rules:
            mark_required_when(self, "packaging", "protocol", *rules)
            # The browser can switch protocols before submitting. Keep the choice field
            # above limited to the submitted version even when scripts are unavailable.
            groups = {
                pk: [(name, name) for name in sorted(item["type"] for item in rule)]
                for pk, rule in rules.items()
            }
            for field, choices in (
                ("packaging", groups),
                ("additional_reason", dict.fromkeys(rules, Study.Additional.choices)),
            ):
                self.fields[field].widget.attrs["data-vr-options-when"] = json.dumps(
                    [self["protocol"].html_name, choices]
                )
        elif not any(self.data.get(key) for key in ("packaging", "additional_reason")):
            del self.fields["packaging"]
            del self.fields["additional_reason"]
        self.fields["lot"].queryset = Lot.objects.exclude(
            state__in=[LotState.REJECTED, LotState.CANCELLED]
        ).order_by("number")

    def clean_identifier(self):
        identifier = self.cleaned_data["identifier"]
        if Study.objects.filter(identifier=identifier).exists():
            raise forms.ValidationError("This study identifier already exists.")
        return identifier

    def clean_start_date(self):
        start = self.cleaned_data["start_date"]
        if start > timezone.localdate():
            raise forms.ValidationError(
                "Time zero cannot be in the future: this workflow records studies that have "
                "actually started."
            )
        return start


class ProductionForm(forms.Form):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    expected_id = forms.IntegerField(required=False, widget=forms.HiddenInput)
    year = forms.IntegerField(
        min_value=1,
        max_value=9999,
        label="Year of manufacture",
        required=False,
        help_text="Give the year or the full date of manufacture.",
    )
    manufactured_on = date_field(label="Date of manufacture", required=False)
    packaging = forms.MultipleChoiceField(
        label="Primary packaging types",
        widget=forms.CheckboxSelectMultiple,
        help_text="Select every type the lot was filled into, including any since retired.",
    )
    basis = forms.CharField(
        label="Basis", max_length=500, help_text="For example, the batch record reference."
    )
    reason = reason_field(max_length=2000)

    def __init__(self, *args, material_id, **kwargs):
        super().__init__(*args, **kwargs)
        names = enrolment.packaging_types(material_id)
        self.fields["packaging"].choices = [(name, name) for name in names]
        if self.initial.get("packaging"):
            keys = {enrolment.packaging_key(label) for label in self.initial["packaging"]}
            self.initial["packaging"] = [
                name for name in names if enrolment.packaging_key(name) in keys
            ]


class PullForm(forms.Form):
    pulled_on = date_field()
    quantity = forms.DecimalField(max_digits=14, decimal_places=4, min_value=0)
    quantity_unit = forms.CharField(max_length=20)
    storage_location = forms.CharField(max_length=120, label="Where the pull is held")
    chamber = forms.ModelChoiceField(
        queryset=Equipment.objects.none(),
        required=False,
        label="Storage chamber",
        help_text="Only equipment fit for use now is listed; fitness is checked again on save.",
    )
    deviation_reason = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Required when the pull is outside its window.",
    )
    reason = reason_field(max_length=2000)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Same fitness predicate as the locked check when the pull is saved; the save still
        # rechecks, because fitness can change between opening the form and submitting it.
        items = list(Equipment.objects.prefetch_related("calibrations", "qualifications"))
        fit = [
            item.pk
            for item, finding in zip(items, equipment_findings(items), strict=True)
            if finding.ok
        ]
        self.fields["chamber"].queryset = Equipment.objects.filter(pk__in=fit)


class PullTestsForm(ReasonForm):
    """Assign a pull's tests. ``criteria`` is the token of the acceptance criteria the page
    shows; the service refuses the assignment when the criteria in force differ from it."""

    criteria = forms.CharField(widget=forms.HiddenInput, max_length=64)


class WithdrawProtocolForm(ReasonForm):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)


class EvidenceForm(forms.Form):
    sample_reference = forms.CharField(
        max_length=80,
        required=False,
        help_text="Sample registered for testing, exactly as recorded.",
    )
    external_sample_ref = forms.CharField(
        max_length=120, required=False, label="External sample ID"
    )
    evidence_ref = forms.CharField(
        max_length=200, required=False, label="External evidence reference"
    )
    evidence_url = forms.URLField(max_length=500, required=False, label="External evidence link")
    reason = reason_field(max_length=2000)

    def clean_evidence_url(self):
        from laboratory.models import http_url

        url = self.cleaned_data["evidence_url"]
        if url:
            http_url(url)
        return url


class CloseStudyForm(SigningForm):
    outcome = forms.ChoiceField(
        choices=[
            ("completed", "Completed: every pull accepted or missed"),
            ("terminated", "Terminated early"),
        ]
    )
    field_order = ["expected_revision", "outcome", "reason", "signature_username", "pin"]


class LocationChoiceField(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.label} ({obj.condition})"


def location_field(label="Storage location", **kwargs):
    return LocationChoiceField(
        queryset=StorageLocation.objects.filter(state=StorageLocation.State.IN_USE),
        label=label,
        **kwargs,
    )


class LocationForm(forms.ModelForm):
    reason = reason_field(max_length=2000)

    class Meta:
        model = StorageLocation
        fields = ["code", "name", "condition", "equipment"]
        labels = {"condition": "Storage condition"}
        widgets = {"equipment": RemoteSelect("equipment")}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["equipment"].queryset = Equipment.objects.all()
        self.fields["equipment"].label_from_instance = LOOKUPS["equipment"].label


class RetireLocationForm(forms.Form):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    reason = reason_field("Reason for retiring it", max_length=2000)


class ReserveForm(forms.ModelForm):
    location = location_field(help_text="Where the reserve sample is kept, from the register.")
    retained_on = date_field()
    reason = reason_field(max_length=2000)

    class Meta:
        model = ReserveSample
        fields = [
            "identifier",
            "lot",
            "container_description",
            "location",
            "quantity",
            "test_quantity",
            "quantity_unit",
            "minimum_multiple",
            "retained_on",
            "examination",
            "examination_basis",
        ]
        widgets = {"lot": RemoteSelect("lots"), "examination": forms.RadioSelect}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["lot"].queryset = WITH_MATERIAL.order_by("number")

    def clean(self):
        data = super().clean()
        if data.get("examination") == ReserveSample.Examination.YEARLY:
            data["examination_basis"] = ""
        elif data.get("examination") and not (data.get("examination_basis") or "").strip():
            self.add_error(
                "examination_basis", "Say why this reserve sample is not examined yearly."
            )
        return data


class ExaminationPlanForm(forms.Form):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    examination = forms.ChoiceField(
        label="Visual examination",
        choices=ReserveSample.Examination.choices,
        widget=forms.RadioSelect,
        help_text=ReserveSample._meta.get_field("examination").help_text,
    )
    examination_basis = forms.CharField(
        label="Why it is not examined yearly",
        max_length=200,
        required=False,
        help_text=ReserveSample._meta.get_field("examination_basis").help_text,
    )
    reason = reason_field("Reason for the change", max_length=2000)

    def clean(self):
        data = super().clean()
        if data.get("examination") == ReserveSample.Examination.YEARLY:
            data["examination_basis"] = ""
        elif data.get("examination") and not (data.get("examination_basis") or "").strip():
            self.add_error(
                "examination_basis", "Say why this reserve sample is not examined yearly."
            )
        return data


class MoveReserveForm(forms.Form):
    to_location = location_field("Move to")
    reason = reason_field("Reason for the move", max_length=2000)

    def __init__(self, *args, current=None, **kwargs):
        super().__init__(*args, **kwargs)
        if current is not None:
            self.fields["to_location"].queryset = self.fields["to_location"].queryset.exclude(
                pk=current.pk
            )


class WithdrawForm(forms.Form):
    quantity = forms.DecimalField(
        max_digits=14, decimal_places=4, min_value=0, label="Quantity withdrawn"
    )
    purpose = forms.ChoiceField(choices=ReserveCustody.Purpose.choices)
    reference = forms.CharField(
        max_length=200,
        required=False,
        help_text=ReserveCustody._meta.get_field("reference").help_text,
    )
    reason = reason_field(max_length=2000)

    def __init__(self, *args, unit="", **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["quantity"].widget = forms.NumberInput(attrs={"unit": unit})

    def clean_quantity(self):
        quantity = self.cleaned_data["quantity"]
        if quantity is not None and quantity <= 0:
            raise forms.ValidationError("Enter the quantity withdrawn, more than zero.")
        return quantity


class ExaminationForm(forms.Form):
    examined_on = date_field(label="Examined on")
    finding = forms.ChoiceField(
        choices=ReserveExamination.Finding.choices, widget=forms.RadioSelect
    )
    observations = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3}),
        required=False,
        max_length=2000,
        help_text=ReserveExamination._meta.get_field("observations").help_text,
    )

    def clean_examined_on(self):
        day = self.cleaned_data["examined_on"]
        if day and day > timezone.localdate():
            raise forms.ValidationError("The examination date cannot be in the future.")
        return day

    def clean(self):
        data = super().clean()
        finding = data.get("finding")
        if finding and finding != ReserveExamination.Finding.NO_DETERIORATION:
            if not (data.get("observations") or "").strip():
                self.add_error(
                    "observations",
                    "Describe the evidence of deterioration."
                    if finding == ReserveExamination.Finding.DETERIORATION
                    else "Say why the reserve sample was not examined.",
                )
        return data


class DisposeReserveForm(SigningForm):
    method = forms.CharField(
        max_length=200,
        label="How it was disposed of",
        help_text="For example: destroyed by incineration under the laboratory's procedure.",
    )
    reference = forms.CharField(
        max_length=200,
        required=False,
        label="Reference",
        help_text="The destruction record or quality-system reference, if any.",
    )
    field_order = [
        "expected_revision",
        "method",
        "reference",
        "reason",
        "signature_username",
        "pin",
    ]


class ObligationForm(forms.ModelForm):
    anchor_date = forms.DateField(widget=DATE, required=False, help_text="Leave blank if unknown.")
    reason = reason_field(max_length=2000)

    class Meta:
        model = RetentionObligation
        fields = ["anchor_kind", "anchor_date", "offset_months", "basis"]
        labels = {"offset_months": "Months retained after the anchor"}

    def __init__(self, *args, with_lot=False, **kwargs):
        super().__init__(*args, **kwargs)
        if with_lot:
            self.fields["lot"] = forms.ModelChoiceField(
                queryset=WITH_MATERIAL.order_by("number"), widget=RemoteSelect("lots")
            )
            self.order_fields(["lot", *self.Meta.fields, "reason"])


class AnchorForm(forms.Form):
    anchor_date = date_field()
    reason = reason_field(max_length=2000)


class HoldForm(forms.Form):
    lot = forms.ModelChoiceField(queryset=Lot.objects.none(), widget=RemoteSelect("lots"))
    kind = forms.ChoiceField(choices=Hold.Kind.choices)
    reference = forms.CharField(
        max_length=200, required=False, help_text="Investigation, CAPA or matter ID."
    )
    reason = reason_field("Reason for hold", max_length=2000)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["lot"].queryset = WITH_MATERIAL.order_by("number")


# --- Shelf-life evaluations ----------------------------------------------------------------------


def _shelf_life_help(name):
    from .models import ShelfLifeEvaluation

    return ShelfLifeEvaluation._meta.get_field(name).help_text


def shelf_life_study_label(study):
    return (
        f"{study.identifier} · {study.protocol.code} · lot {study.lot.number} · "
        f"{study.container_closure}"
    )


def evaluable_studies():
    """Studies whose protocol names a specification: their pulls are tested in the system."""
    return Study.objects.filter(protocol__specification__isnull=False).select_related(
        "protocol", "lot"
    )


class StudyChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return shelf_life_study_label(obj)


class ShelfLifeStudyForm(forms.Form):
    """The first step of a new evaluation: a study of the protocol and container closure."""

    study = StudyChoice(
        queryset=Study.objects.none(),
        widget=RemoteSelect("shelf-life-studies"),
        help_text="Any study of the protocol and container closure to evaluate: the evaluation "
        "uses every study of both, and you can leave some out afterwards. Only studies whose "
        "protocol names a specification are tested in the system.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["study"].queryset = evaluable_studies()


DIRECTION_HELP = (
    "Expected to decrease: the lower one-sided 95 % confidence limit is compared with the lower "
    "limit, as for an assay. Expected to increase: the upper one-sided limit with the upper "
    "limit, as for a degradation product. Either way or not known: two-sided 95 % limits with "
    "both."
)


class ShelfLifeForm(forms.Form):
    """A new evaluation for one study's protocol: the condition and test choices are its own."""

    condition = forms.ChoiceField(
        label="Storage condition",
        help_text="The protocol's condition whose results are evaluated, usually the long-term "
        "one. A study's time-zero result counts at every condition that has none of its own.",
    )
    test_code = forms.ChoiceField(
        label="Test",
        help_text="A numeric or count test of the protocol with a limit, as the version in "
        "force of its specification states it now. That criterion is kept with the evaluation.",
    )
    direction = forms.ChoiceField(
        label="Expected change",
        choices=[],
        widget=forms.RadioSelect,
        help_text=DIRECTION_HELP,
    )
    purpose = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3}),
        max_length=2000,
        help_text=_shelf_life_help("purpose"),
    )
    reason = reason_field(max_length=2000)

    def __init__(self, *args, conditions=(), lines=(), **kwargs):
        from .models import ShelfLifeEvaluation

        super().__init__(*args, **kwargs)
        self.fields["condition"].choices = [(label, label) for label in conditions]
        self.fields["test_code"].choices = [(line.code, line.label) for line in lines]
        self.fields["direction"].choices = ShelfLifeEvaluation.Direction.choices


class ShelfLifeChangeForm(forms.Form):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    studies = forms.TypedMultipleChoiceField(
        coerce=int,
        widget=forms.CheckboxSelectMultiple,
        help_text="The studies whose results are evaluated: the primary batches of the product "
        "in this container closure, at least three where the data exist.",
    )
    direction = forms.ChoiceField(
        label="Expected change", choices=[], widget=forms.RadioSelect, help_text=DIRECTION_HELP
    )
    purpose = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3}),
        max_length=2000,
        help_text=_shelf_life_help("purpose"),
    )
    reason = reason_field(max_length=2000)

    def __init__(self, *args, studies=(), **kwargs):
        from .models import ShelfLifeEvaluation

        super().__init__(*args, **kwargs)
        self.fields["studies"].choices = [
            (study.pk, f"{study.identifier} · lot {study.lot.number} · {study.protocol.identifier}")
            for study in studies
        ]
        self.fields["direction"].choices = ShelfLifeEvaluation.Direction.choices


class ShelfLifeWithdrawForm(ReasonForm):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)


class ShelfLifeConcludeForm(SigningForm):
    data_hash = forms.CharField(widget=forms.HiddenInput, max_length=64)
    outcome = forms.ChoiceField(
        label="Outcome",
        choices=[],
        widget=forms.RadioSelect,
        help_text="Supported: the shelf life you record, in whole months, is no longer than the "
        "estimate. None supported: the data do not support a shelf life yet, or at all.",
    )
    shelf_life_months = forms.IntegerField(
        label="Shelf life (months)",
        required=False,
        min_value=1,
        max_value=999,
        help_text="Whole months, at most the estimate rounded down. Leave empty when none is "
        "supported.",
    )
    conclusion = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 4}),
        max_length=4000,
        help_text="What the data support and on what basis: the model, the batches, any "
        "extrapolation beyond the period the data cover and the supporting data it rests on.",
    )
    field_order = [
        "expected_revision",
        "data_hash",
        "outcome",
        "shelf_life_months",
        "conclusion",
        "reason",
        "signature_username",
        "pin",
    ]

    def __init__(self, *args, **kwargs):
        from .models import ShelfLifeEvaluation

        super().__init__(*args, **kwargs)
        self.fields["outcome"].choices = ShelfLifeEvaluation.Outcome.choices


# --- Storage excursions ----------------------------------------------------------------------

TZ = settings.TIME_ZONE


class ExcursionForm(forms.Form):
    """Record a storage excursion. The service checks the times, the reading and an overlap with
    another excursion at the location."""

    location = forms.ModelChoiceField(
        queryset=StorageLocation.objects.order_by("code"),
        label="Storage location",
        help_text="The room, cabinet, refrigerator, freezer or chamber that was outside the "
        "condition it keeps.",
    )
    started_at = forms.DateTimeField(label=f"Began ({TZ})", widget=LocalDateTimeInput())
    ended_at = forms.DateTimeField(
        label=f"Ended ({TZ})",
        widget=LocalDateTimeInput(),
        required=False,
        help_text="Leave it empty while the excursion goes on, and record the end once it is "
        "back within the condition.",
    )
    parameter = forms.ChoiceField(
        label="What went outside", choices=StorageExcursion.Parameter.choices
    )
    extreme = forms.DecimalField(
        label="Most extreme reading",
        max_digits=9,
        decimal_places=3,
        required=False,
        help_text="The highest or lowest value the monitoring system recorded during it: in °C "
        "for temperature, in % RH for relative humidity. Optional for another condition.",
    )
    unit = forms.CharField(
        label="Unit of the reading",
        max_length=20,
        required=False,
        help_text="For another condition only, for example lux.",
    )
    description = forms.CharField(
        label="What happened",
        widget=forms.Textarea(attrs={"rows": 4}),
        max_length=4000,
        help_text="How it was found, the cause if known, and what the monitoring record shows.",
    )
    immediate_action = forms.CharField(
        label="Action taken",
        widget=forms.Textarea(attrs={"rows": 2}),
        max_length=4000,
        required=False,
        help_text="For example: door closed, samples moved to another location, service called.",
    )
    monitoring_system = forms.CharField(
        label="Monitoring system",
        max_length=200,
        help_text="The monitoring system, data logger or sensor whose record shows the excursion.",
    )
    monitoring_reference = forms.CharField(
        label="Evidence reference",
        max_length=200,
        help_text="The alarm, report or export of the monitoring system that shows it.",
    )
    monitoring_url = StorageExcursion._meta.get_field("monitoring_url").formfield(
        label="Evidence link", help_text="Where the report or export is kept, if it has an address."
    )

    def clean(self):
        data = super().clean()
        parameter = data.get("parameter")
        if parameter in StorageExcursion.UNITS:
            if data.get("extreme") is None and "extreme" not in self.errors:
                self.add_error("extreme", "Enter the most extreme reading.")
            data["unit"] = ""
        elif data.get("extreme") is not None and not (data.get("unit") or "").strip():
            self.add_error("unit", "Give the unit of the reading.")
        return data


class ExcursionEndForm(forms.Form):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    ended_at = forms.DateTimeField(label=f"Ended ({TZ})", widget=LocalDateTimeInput())
    reason = reason_field(
        "How the end is known",
        max_length=2000,
        help_text="For example: the monitoring record shows the temperature back within the "
        "condition from this time.",
    )


class ExcursionConclusionForm(SigningForm):
    outcome = forms.ChoiceField(
        label="Conclusion",
        choices=StorageExcursion.Outcome.choices,
        widget=forms.RadioSelect,
    )
    reason = reason_field(
        "Reason for the conclusion",
        max_length=4000,
        help_text="What the monitoring evidence shows and why it has no effect on what was "
        "stored, or the impact assessment that assessed it.",
    )
    # The records found when the page opened (``excursions.Held.token``).
    held = forms.CharField(widget=forms.HiddenInput, strip=False)
    field_order = [
        "expected_revision",
        "held",
        "outcome",
        "reason",
        "signature_username",
        "pin",
    ]


class ExcursionWithdrawalForm(SigningForm):
    reason = reason_field("Why it was recorded in error", max_length=2000)


# --- Stability reports ---------------------------------------------------------------------------


class ReportForm(forms.Form):
    """A report's conclusion; what it holds is read from the record when it is written."""

    kind = forms.ChoiceField(
        choices=[("interim", "Interim"), ("final", "Final"), ("summary", "Summary")],
        widget=forms.HiddenInput,
    )
    conclusion = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 5}),
        max_length=8000,
        help_text="Interim or final: whether the product remains within its criteria under the "
        "stored conditions, and whether the results still support the shelf life or retest "
        "period. A summary also states any interim conclusions.",
    )
    reason = reason_field(max_length=2000)


class ReportWithdrawForm(ReasonForm):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)


class ReportSignForm(SigningForm):
    pass


class SummaryIntervalForm(forms.Form):
    interval_months = forms.IntegerField(
        label="Review every (months)",
        required=False,
        min_value=1,
        max_value=120,
        help_text="How often quality reviews a new signed summary of every study of this "
        "protocol, counted from the latest signed summary. Leave empty to stop the reviews.",
    )
    reason = reason_field(max_length=2000)
