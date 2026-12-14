import re

from django import forms
from django.utils import timezone

from catalog.forms import TZ, GroupedForm, LocalDateTimeInput, effective_fields, reason_field
from catalog.models import Material, Stage
from catalog.units import QUANTITY_UNITS
from core.forms import SignatureIdentityForm, mark_required_when
from core.lookups import RemoteSelect
from quality.models import Sample
from stability.forms import location_field

from .models import (
    PARAMETER_BASES,
    SamplingBasis,
    SamplingPlan,
    SamplingPurpose,
    SamplingRecord,
    TransportCondition,
)
from .services import MAX_SCOPES, clean_scopes


class PlanRevisionForm(GroupedForm):
    basis = forms.ChoiceField(choices=SamplingBasis.choices, initial=SamplingBasis.FIXED)
    parameter = forms.DecimalField(
        max_digits=8,
        decimal_places=3,
        required=False,
        help_text="Required for a fixed or percentage plan. Enter a positive whole number for "
        "a fixed plan, or a percentage above 0 and up to 100. Leave blank for other bases.",
    )
    minimum_quantity = forms.DecimalField(
        label="Minimum total amount", max_digits=14, decimal_places=4, min_value=0
    )
    quantity_unit = forms.ChoiceField(label="Amount unit", choices=QUANTITY_UNITS)
    validated_procedure = forms.CharField(
        label="Validated procedure reference",
        required=False,
        max_length=200,
        help_text="For a reduced count on marked lines, name the validated procedure. "
        "Leave blank to require every container for those lines.",
    )
    composite_allowed = forms.BooleanField(label="Compositing allowed", required=False)
    max_composite = forms.IntegerField(
        label="Maximum containers per composite",
        min_value=2,
        max_value=2147483647,
        required=False,
        help_text="Required when compositing is allowed. A composite never answers a marked line.",
    )
    instructions = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}))
    rationale = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Why the plan is representative. A sampling scheme is a configured choice "
        "reviewed by quality, not a legal requirement.",
    )
    reason = reason_field()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        mark_required_when(self, "parameter", "basis", *PARAMETER_BASES)
        self.fields.update(effective_fields())

    groups = [
        ("Containers to sample", ["basis", "parameter", "validated_procedure"]),
        ("Composites", ["composite_allowed", "max_composite"]),
        ("Amount", ["minimum_quantity", "quantity_unit"]),
        ("Procedure", ["instructions", "rationale"]),
        ("Effective period", ["effective_from", "effective_until"]),
        ("Change control", ["reason"]),
    ]

    def clean_minimum_quantity(self):
        value = self.cleaned_data["minimum_quantity"]
        if value <= 0:
            raise forms.ValidationError("Enter an amount greater than zero.")
        return value


class PlanForm(PlanRevisionForm):
    code = forms.SlugField(max_length=60)
    title = forms.CharField(max_length=200)
    material = forms.ModelChoiceField(
        queryset=Material.objects.all(), widget=RemoteSelect("materials")
    )
    stage = forms.ChoiceField(choices=Stage.choices)
    groups = [("Plan", ["code", "title", "material", "stage"]), *PlanRevisionForm.groups]

    def clean_code(self):
        code = self.cleaned_data["code"]
        if SamplingPlan.objects.filter(code=code).exists():
            raise forms.ValidationError("This plan code already exists.")
        return code

    def clean(self):
        data = super().clean()
        if (
            data.get("material")
            and data.get("stage")
            and SamplingPlan.objects.filter(material=data["material"], stage=data["stage"]).exists()
        ):
            raise forms.ValidationError(
                "A sampling plan already exists for this material and stage. Create a new "
                "version of it instead."
            )
        return data


class AssignForm(GroupedForm):
    material = forms.ModelChoiceField(
        queryset=Material.objects.all(),
        widget=RemoteSelect("materials"),
        help_text="The controlled material this lot is.",
    )
    stage = forms.ChoiceField(choices=Stage.choices)
    scopes = forms.CharField(
        max_length=64 * MAX_SCOPES,
        initial="general",
        help_text="Every scope this lot falls under, separated by commas: general, and the "
        "named market or customer overlays, for example general, eu-market. The "
        "specification of each scope applies in full.",
    )
    reason = reason_field("Reason")
    groups = [("Applicability", ["material", "stage", "scopes"]), ("Change control", ["reason"])]

    def clean_scopes(self):
        names = [name for name in self.cleaned_data["scopes"].replace(",", " ").split() if name]
        try:
            return clean_scopes(names)
        except forms.ValidationError as exc:
            raise forms.ValidationError(exc.messages) from exc


class ObservationForm(GroupedForm):
    sampled_at = forms.DateTimeField(
        label=f"Sampled at ({TZ})", widget=LocalDateTimeInput(), initial=timezone.now
    )
    location = forms.CharField(max_length=160, help_text="Where the sample was taken.")
    containers_total = forms.IntegerField(label="Containers in lot", min_value=1)
    containers_sampled = forms.IntegerField(min_value=1)
    container_ids = forms.CharField(
        label="Container identifiers",
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Identifiers of the containers sampled, e.g. C1, C4, C8.",
    )
    quantity = forms.DecimalField(
        label="Total amount collected", max_digits=14, decimal_places=4, min_value=0
    )
    quantity_unit = forms.ChoiceField(label="Amount unit", choices=QUANTITY_UNITS)
    deviation = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Required when fewer containers or less material than the plan were sampled.",
    )
    reason = reason_field("Reason")

    def clean_quantity(self):
        value = self.cleaned_data["quantity"]
        if value <= 0:
            raise forms.ValidationError("Enter an amount greater than zero.")
        return value

    groups = [
        ("Sampling", ["sampled_at", "location"]),
        ("Containers", ["containers_total", "containers_sampled", "container_ids"]),
        ("Amount", ["quantity", "quantity_unit"]),
        ("Deviation and reason", ["deviation", "reason"]),
    ]


class SamplingForm(ObservationForm):
    reference = forms.CharField(label="Sample reference", max_length=80)
    purpose = forms.ChoiceField(
        choices=[
            (purpose, purpose.label)
            for purpose in (SamplingPurpose.ROUTINE, SamplingPurpose.RESAMPLE)
        ],
        initial=SamplingPurpose.ROUTINE,
        required=False,
        help_text="A resample is new material collected for an investigation.",
    )
    resample_of = forms.ModelChoiceField(
        label="Original sample",
        queryset=None,
        required=False,
        help_text="Resamples only: the sampled original this resample replaces.",
    )
    groups = [("Sample", ["reference", "purpose", "resample_of"]), *ObservationForm.groups]

    def __init__(
        self, *args, lot=None, individuals=None, separate=False, assignment=None, **kwargs
    ):
        super().__init__(*args, **kwargs)
        if assignment is not None:
            self.fields["expected_assignment"] = forms.IntegerField(
                widget=forms.HiddenInput, initial=assignment.pk
            )
        if separate:
            sampled = []
            self.fields["purpose"].choices = [(SamplingPurpose.LOT, SamplingPurpose.LOT.label)]
            self.initial["purpose"] = SamplingPurpose.LOT
            self.fields[
                "purpose"
            ].help_text = "This sample never counts as an individual container."
            self.fields["resample_of"].widget = forms.HiddenInput()
        elif individuals is not None:
            sampled = list(individuals)
            self.fields["purpose"].choices = [
                (SamplingPurpose.RESAMPLE, "Resample for an investigation")
            ]
            self.initial["purpose"] = SamplingPurpose.RESAMPLE
            self.fields["resample_of"].required = True
            self.fields["container_ids"].help_text = "Enter the original container identifier."
        else:
            sampled = SamplingRecord.objects.filter(lot=lot).values("sample_id")
        self.fields["resample_of"].queryset = Sample.objects.filter(
            lot=lot, pk__in=sampled
        ).order_by("reference")

    def clean_purpose(self):
        return self.cleaned_data.get("purpose") or SamplingPurpose.ROUTINE

    def clean_reference(self):
        reference = self.cleaned_data["reference"]
        if Sample.objects.filter(reference=reference).exists():
            raise forms.ValidationError("This sample reference already exists.")
        return reference


class CorrectionForm(ObservationForm):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["reason"].label = "Reason for correction"


class ReplacementForm(SignatureIdentityForm):
    """Signature on the replacement of a lot's requirements, as previewed (``basis``)."""

    reason = forms.CharField(
        label="Reason for the replacement",
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Why this lot is tested against the versions now in force, for example the "
        "change record that requires it.",
    )
    pin = forms.CharField(
        label="Signature PIN",
        widget=forms.PasswordInput(
            attrs={"autocomplete": "off", "inputmode": "numeric"}, render_value=False
        ),
    )
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    basis = forms.CharField(max_length=64, widget=forms.HiddenInput)
    field_order = ["reason", "signature_username", "pin", "expected_revision", "basis"]


CODE = re.compile(r"[-a-zA-Z0-9_]{1,80}")


def chosen_scopes(data):
    """{test code: scope} from the fields ``choice-<test code>`` of a submitted page: which
    statement applies where the specifications state a test differently. Only names that
    could be a test code and a scope are read; the services decide whether they are."""
    prefix = "choice-"
    return {
        key[len(prefix) :]: value
        for key, value in data.items()
        if key.startswith(prefix) and CODE.fullmatch(key[len(prefix) :]) and CODE.fullmatch(value)
    }


class DecisionForm(SignatureIdentityForm):
    """Signature on the decision of a lot's conflicting requirements, as previewed
    (``basis``). The choices themselves are the ``choice-<test code>`` fields of the page."""

    reason = forms.CharField(
        label="Reason for the decision",
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Why the chosen requirements apply to this lot, for example that a result "
        "meeting them also meets the others, or the record that says another specification "
        "does not bind this lot.",
    )
    pin = forms.CharField(
        label="Signature PIN",
        widget=forms.PasswordInput(
            attrs={"autocomplete": "off", "inputmode": "numeric"}, render_value=False
        ),
    )
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    basis = forms.CharField(max_length=64, widget=forms.HiddenInput)
    field_order = ["reason", "signature_username", "pin", "expected_revision", "basis"]


class InspectionForm(DecisionForm):
    whole_lot = forms.BooleanField(
        label="I confirm the receipt covers the whole inspection lot",
        help_text="Stop if this is a partial shipment or the item count is uncertain.",
    )
    evidence = forms.CharField(
        label="Site record supporting the selection",
        max_length=240,
        help_text="Identify the review of the series, prior outcomes and any change of severity.",
    )
    reason = forms.CharField(
        label="Reason for the inspection selection",
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Explain the selection for each test under its approved procedure.",
    )

    def __init__(self, *args, preview, **kwargs):
        super().__init__(*args, **kwargs)
        self.keys = [item.key for item in preview.requests]
        for item in preview.requests:
            self.fields[item.key] = forms.ChoiceField(
                label=f"Inspection for {item.line['code']} ({item.revision.specification.scope})",
                choices=[("", "Choose severity"), *((k, k.capitalize()) for k in item.choices)],
                help_text=f"Use {item.line['stages']['procedure']} for this lot.",
            )
        self.order_fields([*self.keys, "whole_lot", "evidence"])

    def clean(self):
        data = super().clean()
        if hasattr(self.data, "getlist"):
            for name in self.keys:
                if len(self.data.getlist(name)) > 1:
                    self.add_error(name, "Choose exactly one severity.")
        return data

    def choices(self):
        return {name: self.cleaned_data[name] for name in self.keys}


class DeviationForm(SignatureIdentityForm):
    decision = forms.ChoiceField(
        choices=[("accept", "Accept the deviation"), ("reject", "Reject the deviation")],
        widget=forms.RadioSelect,
    )
    reason = forms.CharField(
        label="Assessment",
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Why the sample is or is not still representative.",
    )
    pin = forms.CharField(
        label="Signature PIN",
        widget=forms.PasswordInput(
            attrs={"autocomplete": "off", "inputmode": "numeric"}, render_value=False
        ),
    )
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    field_order = ["decision", "reason", "signature_username", "pin", "expected_revision"]


# Receipt, storage and disposal of lot samples ------------------------------------------------

CHECK_CHOICES = [("yes", "Yes"), ("no", "No")]


def check_field(label, help_text=""):
    """A check on receipt, answered explicitly: an unanswered check is an error, never a No."""
    return forms.TypedChoiceField(
        label=label,
        choices=CHECK_CHOICES,
        coerce=lambda value: value == "yes",
        widget=forms.RadioSelect,
        help_text=help_text,
    )


class ReceiptForm(GroupedForm):
    received_at = forms.DateTimeField(
        label=f"Received at ({TZ})", widget=LocalDateTimeInput(), initial=timezone.now
    )
    quantity = forms.DecimalField(
        label="Quantity received", max_digits=14, decimal_places=4, min_value=0
    )
    identity_ok = check_field(
        "The label matches the sampling record",
        "The lot number, sample reference and containers on the label are the ones recorded.",
    )
    container_ok = check_field("The container is intact and closed")
    quantity_ok = check_field("There is enough for the tests")
    condition = forms.ChoiceField(
        label="Storage condition in transport",
        choices=TransportCondition.choices,
        widget=forms.RadioSelect,
        help_text="Whether the condition stated for the material, such as 2–8 °C or protected "
        "from light, was kept on the way to the laboratory.",
    )
    temperature = forms.DecimalField(
        label="Temperature on receipt",
        max_digits=6,
        decimal_places=2,
        required=False,
        widget=forms.NumberInput(attrs={"unit": "°C"}),
        help_text="Where the laboratory measures it, for example for a refrigerated sample.",
    )
    observations = forms.CharField(
        required=False,
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Required when a check did not find what was expected: what was found.",
    )
    location = location_field(
        "Stored in", help_text="Where the sample is put, from the storage location register."
    )
    groups = [
        ("Receipt", ["received_at", "quantity"]),
        ("Checks on receipt", ["identity_ok", "container_ok", "quantity_ok", "condition"]),
        ("Findings", ["temperature", "observations"]),
        ("Storage", ["location"]),
    ]

    def __init__(self, *args, unit="", **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["quantity"].widget = forms.NumberInput(attrs={"unit": unit})

    def clean_quantity(self):
        value = self.cleaned_data["quantity"]
        if value <= 0:
            raise forms.ValidationError("Enter the quantity received, more than zero.")
        return value

    def clean(self):
        data = super().clean()
        found = [
            data.get("identity_ok") is False,
            data.get("container_ok") is False,
            data.get("quantity_ok") is False,
            data.get("condition") == TransportCondition.NOT_KEPT,
        ]
        if any(found) and not (data.get("observations") or "").strip():
            self.add_error("observations", "Describe what the checks on receipt found.")
        return data


class ReceiptAssessmentForm(SignatureIdentityForm):
    decision = forms.ChoiceField(
        choices=[
            ("accept", "Accept the sample for testing with the deviation"),
            ("reject", "Reject the sample"),
        ],
        widget=forms.RadioSelect,
    )
    reason = forms.CharField(
        label="Assessment",
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Why the sample is or is not still suitable for its tests.",
    )
    pin = forms.CharField(
        label="Signature PIN",
        widget=forms.PasswordInput(
            attrs={"autocomplete": "off", "inputmode": "numeric"}, render_value=False
        ),
    )
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    field_order = ["decision", "reason", "signature_username", "pin", "expected_revision"]


class MoveSampleForm(forms.Form):
    to_location = location_field("Move to")
    reason = reason_field("Reason for the move")

    def __init__(self, *args, current=None, **kwargs):
        super().__init__(*args, **kwargs)
        if current is not None:
            self.fields["to_location"].queryset = self.fields["to_location"].queryset.exclude(
                pk=current.pk
            )


class DisposeSampleForm(forms.Form):
    method = forms.CharField(
        max_length=200,
        label="How it was disposed of",
        help_text="For example: discarded as chemical waste, or used up in testing.",
    )
    reason = reason_field("Reason")


class AliquotForm(GroupedForm):
    quantity = forms.DecimalField(
        label="Quantity taken",
        max_digits=14,
        decimal_places=4,
        min_value=0,
        widget=forms.TextInput(attrs={"inputmode": "decimal"}),
    )
    quantity_unit = forms.ChoiceField(label="Unit", choices=())
    taken_at = forms.DateTimeField(
        label=f"Taken at ({TZ})", widget=LocalDateTimeInput(), initial=timezone.now
    )
    purpose = forms.CharField(
        label="What it is for",
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="For example the tests it is taken for, or a laboratory it is sent to.",
    )
    container = forms.CharField(
        required=False,
        max_length=200,
        help_text="Optional: the container it was put in, for example a sterile 100 mL bottle.",
    )
    location = location_field(
        "Stored in", help_text="Where the aliquot is put, from the storage location register."
    )
    groups = [
        ("Aliquot", ["quantity", "quantity_unit", "taken_at"]),
        ("Use", ["purpose", "container"]),
        ("Storage", ["location"]),
    ]

    def __init__(self, *args, units=(), unit="", **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["quantity_unit"].choices = list(units)
        self.fields["quantity_unit"].initial = unit

    def clean_quantity(self):
        value = self.cleaned_data["quantity"]
        if value <= 0:
            raise forms.ValidationError("Enter the quantity taken, more than zero.")
        return value


class MoveAliquotForm(MoveSampleForm):
    pass


class AliquotReasonForm(forms.Form):
    reason = reason_field("Reason")


class DisposeAliquotForm(forms.Form):
    method = forms.CharField(
        max_length=200,
        label="How it was disposed of",
        help_text="For example: discarded as chemical waste, or autoclaved and discarded.",
    )
    reason = reason_field("Reason")


class SamplePreparationForm(forms.Form):
    expected_revision = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    prepared_at = forms.DateTimeField(
        label=f"Prepared at ({TZ})", widget=LocalDateTimeInput(), initial=timezone.now
    )
    procedure = forms.CharField(
        label="Procedure reference",
        max_length=160,
        help_text="Document identifier of the procedure used.",
    )
    procedure_version = forms.CharField(label="Procedure version", max_length=60)
    work = forms.CharField(
        label="Work performed", max_length=2000, widget=forms.Textarea(attrs={"rows": 3})
    )
    reason = reason_field("Reason")

    def clean_prepared_at(self):
        # The shared control displays minutes. Keep any finer precision on file when
        # correcting another detail, so an unchanged form cannot create a new version.
        value = self.cleaned_data["prepared_at"]
        previous = self.initial.get("prepared_at")
        if previous and value == previous.replace(second=0, microsecond=0):
            return previous
        return value


class WithdrawPreparationForm(forms.Form):
    expected_revision = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    reason = reason_field("Reason")


class ContainerForm(GroupedForm):
    """One event, with a labelled sample per line and no estimated sample count."""

    expected_assignment = forms.IntegerField(widget=forms.HiddenInput)
    sampled_at = forms.DateTimeField(
        label=f"Sampled at ({TZ})", widget=LocalDateTimeInput(), initial=timezone.now
    )
    location = forms.CharField(max_length=160, help_text="Where the samples were taken.")
    containers_total = forms.IntegerField(
        label="Containers in lot", min_value=1, max_value=2147483647
    )
    containers = forms.CharField(
        label="Individual container samples", widget=forms.Textarea(attrs={"rows": 6})
    )
    lot_samples = forms.CharField(
        label="Separate lot sample",
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
    )
    composites = forms.CharField(
        label="Composite samples",
        required=False,
        widget=forms.Textarea(attrs={"rows": 3}),
    )
    deviation = forms.CharField(
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Explain any shortfall. Acceptance leaves the required count unchanged.",
    )
    reason = reason_field("Reason")

    def __init__(self, *args, assignment, previous=None, **kwargs):
        from catalog.units import plain

        from .containers import Kind, sources

        super().__init__(*args, **kwargs)
        self.initial["expected_assignment"] = assignment.pk
        plan = assignment.payload["sampling_plan"]
        amount = f"amount in {plan['quantity_unit']}"
        self.fields["containers"].help_text = (
            "One line per container. Enter container ID | sample reference | "
            f"{amount} | storage at collection."
        )
        self.fields[
            "lot_samples"
        ].help_text = (
            f"For unmarked tests, enter sample reference | {amount} | storage at collection."
        )
        self.fields["composites"].help_text = (
            f"One line per blend. Enter sample reference | {amount} | storage at collection | "
            "individual sample references separated by commas. "
            f"Maximum {plan.get('max_composite')} per blend."
        )
        names = ["containers"]
        if any(
            line["required"] and not line.get("per_container")
            for line in assignment.payload["tests"]
        ):
            names.append("lot_samples")
        if plan.get("max_composite"):
            names.append("composites")
        if previous:
            self.initial.update(
                sampled_at=previous.sampled_at,
                location=previous.location,
                containers_total=previous.containers_total,
                deviation=previous.deviation,
            )
            self.fields["sampled_at"].disabled = True
            self.fields["reason"].label = "Reason for correction"
            lines = {Kind.CONTAINER: [], Kind.LOT: [], Kind.COMPOSITE: []}
            for item in sources(previous):
                values = [item.reference, plain(item.quantity), item.storage]
                if item.identifier:
                    values.insert(0, item.identifier)
                if item.members:
                    values.append(", ".join(item.members))
                lines[item.kind].append(" | ".join(values))
            self.initial.update(
                containers="\n".join(lines[Kind.CONTAINER]),
                lot_samples="\n".join(lines[Kind.LOT]),
                composites="\n".join(lines[Kind.COMPOSITE]),
            )
            if lines[Kind.LOT] and "lot_samples" not in names:
                names.append("lot_samples")
        for name in ("lot_samples", "composites"):
            if name not in names:
                del self.fields[name]
        self.groups = [
            ("Sampling", ["sampled_at", "location", "containers_total"]),
            ("Samples", names),
            ("Deviation and reason", ["deviation", "reason"]),
        ]

    def clean(self):
        from .containers import Item

        data = super().clean()
        items = []
        amount = forms.DecimalField(max_digits=14, decimal_places=4)
        for key, width in [("containers", 4), ("lot_samples", 3), ("composites", 4)]:
            for number, text in enumerate(data.pop(key, "").splitlines(), 1):
                if not text.strip():
                    continue
                cells = [value.strip() for value in text.split("|")]
                if len(cells) != width or not all(cells):
                    self.add_error(key, f"Line {number} needs {width} values separated by |.")
                    continue
                identifier = cells.pop(0) if key == "containers" else ""
                members = (
                    tuple(s.strip() for s in cells.pop().split(",")) if key == "composites" else ()
                )
                try:
                    quantity = amount.clean(cells[1])
                except forms.ValidationError:
                    self.add_error(
                        key, f"Check the amount on line {number}. Use up to four decimal places."
                    )
                    continue
                items.append(Item(cells[0], quantity, cells[2], identifier, members))
        data["items"] = items
        return data
