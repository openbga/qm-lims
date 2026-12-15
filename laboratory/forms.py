from django import forms
from django.db.models import Q

from core import device_formats
from core.forms import SignatureIdentityForm
from core.lookups import LOOKUPS, RemoteSelect, RemoteSelectMultiple
from quality.models import Sample
from suppliers.models import Supplier

from . import growth, stock
from .eligibility import users_with_roles, with_stock
from .models import (
    COMPONENTS_MAX,
    IN_USE_DAYS_MAX,
    Calibration,
    DeviceConnection,
    Equipment,
    Qualification,
    ReagentLot,
    StockItem,
    StockItemKind,
    TrainingRecord,
)
from .stock_items import has_lots

DATE = forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d")
DATETIME_FORMAT = "%Y-%m-%dT%H:%M"


def datetime_field(**kwargs):
    return forms.DateTimeField(
        widget=forms.DateTimeInput(attrs={"type": "datetime-local"}, format=DATETIME_FORMAT),
        input_formats=[DATETIME_FORMAT, "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M"],
        help_text="Deployment time zone (UTC by default).",
        **kwargs,
    )


def date_field(**kwargs):
    return forms.DateField(widget=DATE, **kwargs)


def reason_field(label="Reason", **kwargs):
    return forms.CharField(label=label, widget=forms.Textarea(attrs={"rows": 3}), **kwargs)


class ReasonForm(forms.Form):
    reason = reason_field(max_length=2000)


class SigningForm(SignatureIdentityForm):
    """PIN entry is never repopulated; the revision is the one the signer reviewed.
    `signature_username` is verified against the authenticated account by
    core.session_control.signing_context (called from core.services.sign_transition) and is
    never passed to the domain services."""

    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    reason = reason_field("Reason for signing", max_length=2000)
    pin = forms.CharField(
        label="Signature PIN",
        widget=forms.PasswordInput(attrs={"autocomplete": "off", "inputmode": "numeric"}),
        help_text="Re-enter your PIN for every signature.",
    )


class ImpactSigningForm(SigningForm):
    reason = reason_field("Impact assessment", max_length=2000)
    # The affected uses and failed calibrations shown when the page opened ("1,2|3").
    assessed = forms.CharField(widget=forms.HiddenInput, required=False, strip=False)
    assessed_checks = forms.CharField(widget=forms.HiddenInput, required=False)

    def clean_assessed_checks(self):
        raw = self.cleaned_data["assessed_checks"]
        return raw.split("|") if raw else []

    @staticmethod
    def scope_token(scope):
        uses, failures = scope
        return ",".join(map(str, uses)) + "|" + ",".join(map(str, failures))

    def clean(self):
        data = super().clean()
        try:
            uses, failures = (
                [int(pk) for pk in part.split(",") if pk]
                for part in data.get("assessed", "").split("|")
            )
        except ValueError:
            # Shown as a page-level error: the hidden field has no visible error slot.
            self.add_error(None, "The assessed scope is missing or invalid. Reload and reassess.")
        else:
            data["assessed"] = (uses, failures)
        return data


class EquipmentForm(forms.ModelForm):
    reason = reason_field(max_length=2000)

    class Meta:
        model = Equipment
        fields = ["asset_id", "description", "category", "location", "requires_qualification"]


def _factory_settings():
    return "; ".join(
        f"{f.label}: {f.baud_rate} baud, {f.data_bits}{f.parity[0].upper()}{f.stop_bits}"
        for f in device_formats.FORMATS.values()
    )


class DeviceConnectionForm(forms.ModelForm):
    """How readings are taken from a balance or meter; ``replacing`` is the connection shown as
    current when the page opened."""

    replacing = forms.IntegerField(required=False, widget=forms.HiddenInput)
    reason = reason_field(max_length=2000)

    class Meta:
        model = DeviceConnection
        fields = [
            "device_format",
            "baud_rate",
            "data_bits",
            "parity",
            "stop_bits",
            "flow_control",
            "serial_number",
            "verification_ref",
        ]
        help_texts = {
            "device_format": "The format the instrument answers in. Set the instrument to "
            "answer requests only, without automatic or continuous output.",
            "baud_rate": "As set on the instrument. Factory settings: " + _factory_settings() + ".",
            "flow_control": "Software flow control (XON/XOFF) is not available: set the "
            "instrument's handshake to none or hardware.",
        }


class EndConnectionForm(forms.Form):
    """Ends the data connection shown when the page opened (``connection``)."""

    connection = forms.IntegerField(widget=forms.HiddenInput)
    reason = reason_field(max_length=2000)


class CalibrationForm(forms.ModelForm):
    performed_at = datetime_field()
    due_date = date_field()
    reason = reason_field(max_length=2000)

    class Meta:
        model = Calibration
        fields = [
            "performed_at",
            "due_date",
            "outcome",
            "standard_ref",
            "certificate_ref",
            "certificate_url",
            "tolerance_note",
        ]
        widgets = {"tolerance_note": forms.Textarea(attrs={"rows": 3})}


def training_label(record):
    trainee = record.trainee.get_username() if record.trainee_id else ""
    done = record.completed_on.isoformat() if record.completed_on else ""
    return (
        f"{record.identifier} · {trainee} · {record.activity} · {record.get_kind_display()}, {done}"
    )


def supporting_training():
    """Training records a qualification may rely on: acknowledged, and not an assessment that
    found the trainee not yet competent (the service checks the person and the activity)."""
    return (
        TrainingRecord.objects.filter(state=TrainingRecord.State.ACKNOWLEDGED)
        .exclude(outcome=TrainingRecord.Outcome.NOT_YET_COMPETENT)
        .select_related("trainee")
    )


class TrainingChoice(forms.ModelMultipleChoiceField):
    def label_from_instance(self, obj):
        return training_label(obj)


class TrainingForm(forms.Form):
    trainee = forms.ModelChoiceField(
        queryset=users_with_roles(), label="Trainee", widget=RemoteSelect("active-users")
    )
    activity = forms.CharField(
        max_length=120,
        help_text="Method or activity code, as the qualification it supports will name it.",
    )
    document_ref = forms.CharField(
        max_length=200,
        label="Procedure or course",
        help_text="The controlled procedure, method or course trained on, with its revision.",
    )
    kind = forms.ChoiceField(label="Kind of training", choices=TrainingRecord.Kind.choices)
    outcome = forms.ChoiceField(
        choices=TrainingRecord.Outcome.choices,
        help_text="Completed for training; competent or not yet competent for an assessment.",
    )
    trainer = forms.CharField(
        max_length=160,
        label="Trainer or assessor",
        help_text="Who gave the training or assessed it, or the provider of an outside course.",
    )
    completed_on = date_field(label="Completed on")
    evidence_ref = forms.CharField(
        max_length=200,
        required=False,
        label="Evidence reference",
        help_text="Where the signed training record, test or certificate is kept.",
    )
    evidence_url = forms.URLField(required=False, max_length=500, label="Evidence link")
    note = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}), required=False)
    reason = reason_field(max_length=2000)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["trainee"].queryset = users_with_roles()

    def clean_evidence_url(self):
        from .models import http_url

        url = self.cleaned_data["evidence_url"]
        if url:
            http_url(url)
        return url

    def clean(self):
        data = super().clean()
        kind, outcome = data.get("kind"), data.get("outcome")
        if kind and outcome:
            assessment = kind == TrainingRecord.Kind.ASSESSMENT
            if assessment and outcome == TrainingRecord.Outcome.COMPLETED:
                self.add_error(
                    "outcome", "An assessment finds the trainee competent or not yet competent."
                )
            elif not assessment and outcome != TrainingRecord.Outcome.COMPLETED:
                self.add_error(
                    "outcome", "Only an assessment of competence finds a trainee competent."
                )
        return data


class QualificationForm(forms.Form):
    """Analyst qualification when `equipment` is absent, instrument qualification otherwise."""

    user = forms.ModelChoiceField(
        queryset=users_with_roles(), label="Qualified person", widget=RemoteSelect("active-users")
    )
    activity = forms.CharField(
        max_length=120,
        help_text="Method or activity code this evidence qualifies. For release decisions or "
        "certificates, the activity a rule set names for them.",
    )
    work = forms.ChoiceField(
        label="Qualified for",
        choices=Qualification.Work.choices,
        initial=Qualification.Work.PERFORM,
        help_text="Performing the work; reviewing its results where a method version asks for "
        "qualified reviewers; or release decisions or issuing certificates where a rule set "
        "reserves them, for a person with the quality role. Each needs its own qualification.",
    )
    training = TrainingChoice(
        queryset=supporting_training(),
        required=False,
        label="Training records",
        widget=RemoteSelectMultiple("training-records"),
        help_text="The person's acknowledged training in this activity that the evidence "
        "relies on.",
    )
    scope_note = forms.CharField(widget=forms.Textarea(attrs={"rows": 2}), required=False)
    evidence_ref = forms.CharField(
        max_length=200, label="Evidence reference", help_text="Controlled record and revision."
    )
    evidence_url = forms.URLField(required=False, max_length=500, label="Evidence link")
    valid_from = date_field()
    valid_until = date_field(label="Valid until (inclusive)")
    reason = reason_field(max_length=2000)

    def __init__(self, *args, equipment=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.equipment = equipment
        self.fields["user"].queryset = users_with_roles()
        self.fields["training"].queryset = supporting_training()
        if equipment is not None:
            del self.fields["user"]
            del self.fields["work"]
            del self.fields["training"]
            self.fields["activity"].label = "Stage or intended use"
            self.fields["activity"].help_text = (
                "For example IQ, OQ, PQ or requalification. To qualify the instrument for one "
                "method, enter the method's code: a method version can ask for it. Any approved "
                "qualification counts as the instrument's qualification evidence."
            )

    def clean_evidence_url(self):
        from .models import http_url

        url = self.cleaned_data["evidence_url"]
        if url:
            http_url(url)
        return url

    def clean(self):
        data = super().clean()
        start, end = data.get("valid_from"), data.get("valid_until")
        if start and end and end < start:
            self.add_error("valid_until", "Valid until cannot precede valid from.")
        return data


DECIMAL = {"inputmode": "decimal"}


def stock_fields(verb):
    """The optional stock of a lot recorded: the quantity ``verb`` (received or prepared), its
    unit, and the level at which planning reminds the laboratory."""
    return {
        "stock_quantity": forms.DecimalField(
            label=f"Quantity {verb}",
            required=False,
            max_digits=16,
            decimal_places=6,
            min_value=0,
            widget=forms.TextInput(attrs=DECIMAL),
            help_text="Optional: what the lot holds in all, for example 2.5 L, or 4 units for "
            "four bottles. With it, the lot's stock is counted: uses, preparations and counts "
            "change what is left.",
        ),
        "stock_unit": forms.ChoiceField(
            label="Unit the stock is counted in",
            required=False,
            choices=[("", "Not counted"), *stock.STOCK_UNITS],
            help_text="A lot counted in units (containers or items) goes down only by uses and "
            "counts given in units, not by the amounts taken out of a container.",
        ),
        "stock_reminder": forms.DecimalField(
            label="Remind when this much is left",
            required=False,
            max_digits=22,
            decimal_places=9,
            min_value=0,
            widget=forms.TextInput(attrs=DECIMAL),
            help_text="Optional, in the same unit: planning lists the lot once this much or less "
            "is left.",
        ),
    }


def clean_stock(form, data):
    """The quantity and its unit come together; a reminder level needs them and is above zero."""
    quantity, unit = data.get("stock_quantity"), data.get("stock_unit")
    reminder = data.get("stock_reminder")
    if quantity is not None and quantity <= 0:
        form.add_error("stock_quantity", "The quantity is above zero.")
    elif (quantity is None) != (not unit):
        form.add_error("stock_unit", "Give the quantity and the unit together.")
    if reminder is not None and reminder <= 0:
        form.add_error("stock_reminder", "The reminder level is above zero.")
    elif reminder is not None and quantity is None:
        form.add_error("stock_reminder", "A reminder needs the quantity and its unit.")


def item_field():
    """The stock item a lot is a lot of, from the stock items (optional)."""
    return forms.ModelChoiceField(
        label="Stock item",
        queryset=StockItem.objects.exclude(kind=StockItemKind.CONSUMABLE),
        required=False,
        widget=RemoteSelect("stock-items"),
        help_text="Optional: what is left of the lot is then added up with the item's other "
        "lots, against its reorder level. The item is of the lot's kind.",
    )


def clean_item(form, data, kind):
    """A stock item of the lot's kind, added up in a unit of the same kind as the lot's stock."""
    item = data.get("item")
    refusal = stock.item_refusal(item, kind, data.get("stock_unit") or "") if kind else ""
    if refusal:
        form.add_error("item", refusal)


PURCHASED_KINDS = [
    (ReagentLot.Kind.REAGENT.value, ReagentLot.Kind.REAGENT.label),
    (ReagentLot.Kind.STANDARD.value, ReagentLot.Kind.STANDARD.label),
]


class ReagentForm(forms.ModelForm):
    """A reagent or reference standard lot received. A prepared solution has its own form
    (``PreparationForm``) with the lots it was prepared from."""

    kind = forms.ChoiceField(choices=PURCHASED_KINDS)
    registered_supplier = forms.ModelChoiceField(
        label="Supplier",
        queryset=Supplier.objects.all(),
        widget=RemoteSelect("suppliers"),
        help_text="From the supplier register. A quality user adds suppliers to the register.",
    )
    received_on = date_field(label="Received on")
    expiry_date = date_field(
        label="Expiry date",
        help_text="From the label. The last day of use is this day, or the in-use period's "
        "last day when that comes first.",
    )
    in_use_days = forms.IntegerField(
        label="In-use period after opening",
        required=False,
        min_value=1,
        max_value=IN_USE_DAYS_MAX,
        widget=forms.TextInput(attrs={"unit": "days", "inputmode": "numeric"}),
        help_text="Where your procedure sets one: the lot is then used only once its opening is "
        "recorded, and for this many days counting the opening day.",
    )
    culture_medium = forms.BooleanField(
        label="Culture medium",
        required=False,
        help_text="A microbiological medium, diluent or transport medium bought ready to use: "
        "it is released only once a growth-promotion check of it passed. Not for a reference "
        "standard.",
    )
    item = item_field()
    stock_quantity, stock_unit, stock_reminder = stock_fields("received").values()
    reason = reason_field(max_length=2000)
    field_order = [
        "identifier",
        "kind",
        "item",
        "culture_medium",
        "name",
        "registered_supplier",
        "lot_number",
        "received_on",
        "expiry_date",
        "storage_condition",
        "in_use_days",
        "stock_quantity",
        "stock_unit",
        "stock_reminder",
    ]

    class Meta:
        model = ReagentLot
        fields = [
            "identifier",
            "kind",
            "item",
            "culture_medium",
            "name",
            "registered_supplier",
            "lot_number",
            "received_on",
            "expiry_date",
            "storage_condition",
            "in_use_days",
            "assigned_purity",
            "purity_unit",
            "certificate_ref",
            "certificate_url",
        ]
        help_texts = {"storage_condition": "For example 2–8 °C, protected from light."}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["storage_condition"].required = True

    def clean(self):
        data = super().clean()
        purity, unit = data.get("assigned_purity"), data.get("purity_unit")
        if (purity is None) != (not unit):
            self.add_error("purity_unit", "Give the purity and its unit together.")
        if data.get("culture_medium") and data.get("kind") == ReagentLot.Kind.STANDARD:
            self.add_error("culture_medium", "A reference standard is not a culture medium.")
        clean_stock(self, data)
        clean_item(self, data, data.get("kind"))
        return data


def preparation_sources():
    """The lots a solution may be prepared from: released, not used up and not a culture medium
    that failed a check of it in use, with what is left of each (``with_stock``). Whether each
    was fit on the day of preparation is checked when the preparation is recorded."""
    from .eligibility import failed_in_use_exists

    return (
        with_stock(
            ReagentLot.objects.filter(state=ReagentLot.State.RELEASED, used_up_at__isnull=True)
        )
        .exclude(Q(culture_medium=True) & Q(failed_in_use_exists()))
        .order_by("identifier", "pk")
    )


class PreparationForm(forms.Form):
    """A solution prepared in the laboratory; the lots used are the rows of ``ComponentFormSet``."""

    identifier = forms.CharField(
        max_length=60, help_text="The laboratory's identifier, as on the solution's label."
    )
    item = item_field()
    name = forms.CharField(max_length=160, help_text="For example 0.1 M hydrochloric acid.")
    lot_number = forms.CharField(
        label="Batch number", max_length=80, help_text="As on the solution's label."
    )
    received_on = date_field(label="Prepared on")
    period_days = forms.IntegerField(
        label="Period from preparation",
        min_value=1,
        max_value=IN_USE_DAYS_MAX,
        widget=forms.TextInput(attrs={"unit": "days", "inputmode": "numeric"}),
        help_text="How long your procedure lets the solution be used, counting the preparation "
        "day.",
    )
    expiry_date = date_field(
        label="Earlier last day of use",
        required=False,
        help_text="Leave empty for the calculated day: the earliest last day of use of the lots "
        "used and the last day of the period. Only an earlier day can be set.",
    )
    storage_condition = forms.CharField(
        max_length=200, help_text="For example 2–8 °C, protected from light."
    )
    volumetric = forms.BooleanField(
        label="Volumetric solution",
        required=False,
        help_text="A solution of known concentration for titration: it is used only once its "
        "standardization, with its factor, is recorded.",
    )
    culture_medium = forms.BooleanField(
        label="Culture medium",
        required=False,
        help_text="A microbiological medium, diluent or transport medium prepared in the "
        "laboratory: it is released only once a growth-promotion check of this batch passed.",
    )
    preparation_note = forms.CharField(
        label="Preparation",
        required=False,
        max_length=4000,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Diluent, final volume and calculation.",
    )
    stock_quantity, stock_unit, stock_reminder = stock_fields("prepared").values()
    reason = reason_field(max_length=2000)

    def clean(self):
        data = super().clean()
        if data.get("culture_medium") and data.get("volumetric"):
            self.add_error("culture_medium", "A volumetric solution is not a culture medium.")
        clean_stock(self, data)
        clean_item(self, data, ReagentLot.Kind.PREPARED)
        return data

    def sections(self):
        """The fields in the page's sections: the solution, then its dates."""
        solution = (
            "identifier",
            "item",
            "name",
            "lot_number",
            "storage_condition",
            "volumetric",
            "culture_medium",
        )
        dates = ("received_on", "period_days", "expiry_date")
        quantity = ("stock_quantity", "stock_unit", "stock_reminder")
        rest = ("preparation_note", "reason")
        return [
            ("Solution", [self[name] for name in solution]),
            ("Dates", [self[name] for name in dates]),
            ("Stock", [self[name] for name in quantity]),
            ("Record", [self[name] for name in rest]),
        ]


class ComponentForm(forms.Form):
    """One lot used in a preparation, with the quantity taken."""

    lot = forms.ModelChoiceField(
        label="Lot used",
        queryset=ReagentLot.objects.none(),
        widget=RemoteSelect("preparation-sources"),
        help_text="A released lot, fit for use on the day of preparation.",
    )
    quantity = forms.DecimalField(
        label="Quantity taken",
        max_digits=16,
        decimal_places=6,
        min_value=0,
        widget=forms.TextInput(attrs={"inputmode": "decimal"}),
    )
    unit = forms.CharField(
        max_length=20,
        help_text="For example g, mL or µL. For a lot whose stock is counted, a unit of the same "
        "kind, mass or volume: the quantity is taken from what is left.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["lot"].queryset = preparation_sources()
        self.fields["lot"].label_from_instance = LOOKUPS["preparation-sources"].label

    def clean_quantity(self):
        quantity = self.cleaned_data["quantity"]
        if quantity is not None and quantity <= 0:
            raise forms.ValidationError("The quantity taken is above zero.")
        return quantity


class BaseComponentFormSet(forms.BaseFormSet):
    """Rows of lots used. Any filled row counts, the first or another; blank rows are left out."""

    default_error_messages = {
        "too_many_forms": f"A preparation lists at most {COMPONENTS_MAX} lots.",
    }

    def clean(self):
        if any(self.errors):
            return
        if not any(form.cleaned_data for form in self.forms):
            raise forms.ValidationError("List at least one lot used.")
        lots = [
            form.cleaned_data["lot"].pk
            for form in self.forms
            if form.cleaned_data and not form.cleaned_data.get("DELETE")
        ]
        if len(lots) != len(set(lots)):
            raise forms.ValidationError("List each lot once, with the whole quantity taken of it.")

    def components(self):
        return [
            {
                "lot": form.cleaned_data["lot"],
                "quantity": form.cleaned_data["quantity"],
                "unit": form.cleaned_data["unit"],
            }
            for form in self.forms
            if form.cleaned_data
        ]


ComponentFormSet = forms.formset_factory(
    ComponentForm,
    formset=BaseComponentFormSet,
    extra=2,
    max_num=COMPONENTS_MAX,
    validate_max=True,
)


class StandardizationForm(forms.Form):
    standardized_on = date_field(label="Standardized on")
    factor = forms.DecimalField(
        max_digits=12,
        decimal_places=6,
        widget=forms.TextInput(attrs={"inputmode": "decimal"}),
        help_text="Actual concentration divided by the nominal one, for example 1.0023.",
    )
    note = forms.CharField(
        label="How it was standardized",
        max_length=4000,
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Primary standard and its lot, amounts, titrant volumes and calculation, or "
        "the worksheet that holds them.",
    )
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)

    def clean_factor(self):
        factor = self.cleaned_data["factor"]
        if factor is not None and factor <= 0:
            raise forms.ValidationError("The factor is above zero.")
        return factor


class OpeningForm(forms.Form):
    opened_on = date_field(
        label="Opened on",
        help_text="The day the container was first opened. It counts as the first day of the "
        "in-use period.",
    )
    note = forms.CharField(
        label="Note",
        required=False,
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Optional, for example which container of the lot.",
    )
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)


class UsedUpForm(ReasonForm):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)


def unit_choices(stock_unit):
    """The units a quantity of a lot counted in ``stock_unit`` is given in; every stock unit
    while its stock is not counted."""
    if not stock_unit:
        return list(stock.STOCK_UNITS)
    labels = dict(stock.STOCK_UNITS)
    return [(unit, labels.get(unit, unit)) for unit in stock.units_like(stock_unit)]


class StockUseForm(forms.Form):
    quantity = forms.DecimalField(
        label="Quantity used",
        max_digits=16,
        decimal_places=6,
        min_value=0,
        widget=forms.TextInput(attrs=DECIMAL),
    )
    unit = forms.ChoiceField(choices=())
    note = forms.CharField(
        label="What it was used for",
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="For example the test, the batch of tests or the preparation it was used for.",
    )

    def __init__(self, *args, stock_unit="", **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["unit"].choices = unit_choices(stock_unit)
        self.fields["unit"].initial = stock_unit or None

    def clean_quantity(self):
        quantity = self.cleaned_data["quantity"]
        if quantity is not None and quantity <= 0:
            raise forms.ValidationError("The quantity used is above zero.")
        return quantity


class StockCountForm(forms.Form):
    quantity = forms.DecimalField(
        label="Quantity found",
        max_digits=16,
        decimal_places=6,
        min_value=0,
        widget=forms.TextInput(attrs=DECIMAL),
        help_text="Everything of this lot found in the laboratory, in all its containers.",
    )
    unit = forms.ChoiceField(choices=())
    note = forms.CharField(
        label="Why it was counted",
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="For example the monthly stock count, or a container found broken.",
    )
    expected_position = forms.IntegerField(widget=forms.HiddenInput)

    def __init__(self, *args, stock_unit="", **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["unit"].choices = unit_choices(stock_unit)
        self.fields["unit"].initial = stock_unit or None
        if not stock_unit:
            self.fields["unit"].label = "Unit the stock is counted in"
            self.fields["unit"].help_text = (
                "From this count on, the lot's stock is counted in this unit. A lot counted in "
                "units (containers or items) goes down only by uses and counts given in units."
            )


class StockReminderForm(forms.Form):
    level = forms.DecimalField(
        label="Remind when this much is left",
        required=False,
        max_digits=22,
        decimal_places=9,
        min_value=0,
        help_text="Planning lists the lot once this much or less is left. Leave empty for no "
        "reminder.",
    )
    reason = forms.CharField(
        label="Reason",
        required=False,
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 2}),
    )
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)

    def __init__(self, *args, stock_unit="", **kwargs):
        super().__init__(*args, **kwargs)
        # The number widget shows the unit beside the value (templates/django/forms/widgets).
        attrs = {"inputmode": "decimal", **({"unit": stock_unit} if stock_unit else {})}
        self.fields["level"].widget = forms.NumberInput(attrs=attrs)

    def clean_level(self):
        level = self.cleaned_data["level"]
        if level is not None and level <= 0:
            raise forms.ValidationError("The reminder level is above zero.")
        return level


class ConsumableLotForm(forms.Form):
    """A lot of a consumable received into stock."""

    item = forms.ModelChoiceField(
        label="Consumable",
        queryset=StockItem.objects.filter(kind=StockItemKind.CONSUMABLE),
        widget=RemoteSelect("consumable-items"),
        help_text="A stock item of the consumable kind. Add it under Stock items first.",
    )
    quantity = forms.DecimalField(
        label="Quantity received",
        max_digits=16,
        decimal_places=6,
        min_value=0,
        widget=forms.TextInput(attrs=DECIMAL),
        help_text="Everything received of this lot, for example 10 boxes of 100 vials as "
        "1000 units.",
    )
    unit = forms.ChoiceField(
        choices=[("", "Choose the unit"), *stock.STOCK_UNITS],
        help_text="Of the kind the consumable is added up in (mass, volume or units). The lot's "
        "stock is counted in this unit.",
    )
    received_on = date_field(label="Received on")
    expiry_date = date_field(
        label="Expiry date",
        required=False,
        help_text="From the packaging, when it has one. The lot is not used after it.",
    )
    lot_number = forms.CharField(
        label="Supplier lot",
        max_length=80,
        required=False,
        help_text="The lot number on the packaging, when it has one.",
    )
    supplier = forms.CharField(max_length=200, required=False)
    location = forms.CharField(
        label="Where it is kept",
        max_length=160,
        required=False,
        help_text="For example the store room, a cupboard or a shelf.",
    )
    note = forms.CharField(
        max_length=2000,
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="For example the order or delivery note number.",
    )

    def clean_quantity(self):
        quantity = self.cleaned_data["quantity"]
        if quantity is not None and quantity <= 0:
            raise forms.ValidationError("The quantity received is above zero.")
        return quantity


class ConsumableWriteOffForm(forms.Form):
    reason = reason_field(
        max_length=2000,
        help_text="For example past its expiry date, damaged packaging or a supplier recall.",
    )
    expected_position = forms.IntegerField(widget=forms.HiddenInput)


class StockItemForm(forms.Form):
    """A stock item added: its code and kind never change afterwards."""

    code = forms.CharField(
        max_length=60, help_text="The laboratory's code for it, for example RG-ACN-HPLC."
    )
    name = forms.CharField(max_length=160, help_text="For example acetonitrile, HPLC grade.")
    kind = forms.ChoiceField(
        choices=StockItemKind.choices,
        help_text="Its lots are of this kind: a prepared solution's lots are its preparations, "
        "and a consumable's lots are recorded from the item.",
    )
    unit = forms.ChoiceField(
        label="Unit the stock is added up in",
        choices=stock.STOCK_UNITS,
        help_text="Lots counted in another unit of the same kind (mass, volume or units) are "
        "converted exactly. It no longer changes once a lot names the item.",
    )
    reorder_level = forms.DecimalField(
        label="Reorder level",
        required=False,
        max_digits=22,
        decimal_places=9,
        min_value=0,
        widget=forms.TextInput(attrs=DECIMAL),
        help_text="Optional, in the item's unit: planning lists the item once this much or "
        "less is in stock across its lots.",
    )
    catalogue_number = forms.CharField(
        max_length=120, required=False, help_text="The supplier's catalogue or article number."
    )
    note = forms.CharField(
        max_length=2000,
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="For example the usual supplier or pack size.",
    )
    reason = reason_field(max_length=2000)

    def clean_reorder_level(self):
        level = self.cleaned_data["reorder_level"]
        if level is not None and level <= 0:
            raise forms.ValidationError("The reorder level is above zero.")
        return level


class StockItemEditForm(StockItemForm):
    """A stock item's name, unit (while no lot names it), reorder level, catalogue number and
    note."""

    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    field_order = [
        "name",
        "unit",
        "reorder_level",
        "catalogue_number",
        "note",
        "reason",
        "expected_revision",
    ]

    def __init__(self, *args, item, **kwargs):
        super().__init__(*args, **kwargs)
        del self.fields["code"]
        del self.fields["kind"]
        self.item = item
        self.fields["reason"].label = "Reason for the change"
        level = self.fields["reorder_level"]
        if has_lots(item):
            self.fields["unit"].disabled = True
            self.fields["unit"].help_text = "Lots name this stock item: its unit no longer changes."
            # The number widget shows the unit beside the value (templates/django/forms/widgets).
            level.widget = forms.NumberInput(attrs={"inputmode": "decimal", "unit": item.unit})
            level.help_text = (
                "In the item's unit: planning lists the item once this much or less is in stock "
                "across its lots. Leave empty for no reminder."
            )
        else:
            level.help_text = (
                "In the unit chosen above: planning lists the item once this much or less is in "
                "stock across its lots. Leave empty for no reminder."
            )

    def clean(self):
        data = super().clean()
        # A lot named the item after the page offered its unit: a disabled field would keep the
        # item's own and drop the unit chosen, so the change is refused instead.
        posted = self.data.get(self.add_prefix("unit"))
        if self.fields["unit"].disabled and posted and posted != self.item.unit:
            self.add_error(None, "Lots name this stock item: its unit no longer changes.")
        return data


class LotItemForm(forms.Form):
    """The stock item of a lot in use."""

    item = forms.ModelChoiceField(
        label="Stock item",
        queryset=StockItem.objects.exclude(kind=StockItemKind.CONSUMABLE),
        required=False,
        widget=RemoteSelect("stock-items"),
        help_text="Of the lot's kind. Leave empty for none: the lot is then added up with no item.",
    )
    reason = forms.CharField(
        label="Reason",
        required=False,
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Needed to change or remove the item the lot names.",
    )
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)


class RequalificationForm(forms.Form):
    tested_on = date_field(
        label="Tested on",
        help_text="The day the lot was tested or examined for its requalification.",
    )
    procedure = forms.CharField(
        max_length=200,
        help_text="The laboratory's procedure that allows the lot to be requalified, with its "
        "version.",
    )
    evidence = forms.CharField(
        max_length=4000,
        widget=forms.Textarea(attrs={"rows": 4}),
        help_text="What was tested or examined and the results against the procedure's "
        "acceptance criteria, or the record that holds them.",
    )
    new_last_use_on = date_field(
        label="New last day of use",
        help_text="Later than the lot's last day of use now, and not before today.",
    )
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)


class RequalificationSigningForm(SigningForm):
    """Approval of a requalification: the lot's revision the approver reviewed is checked too."""

    lot_revision = forms.IntegerField(widget=forms.HiddenInput)


class WithdrawalForm(ReasonForm):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)


class GrowthCheckForm(forms.Form):
    """A growth-promotion check of a culture medium; its results are the rows of
    ``GrowthResultFormSet``."""

    read_on = date_field(
        label="Read on", help_text="The day the inoculated media were read, after incubation."
    )
    procedure = forms.CharField(
        max_length=200,
        help_text="The laboratory's procedure for the check, with its version.",
    )
    compared_with = forms.ModelChoiceField(
        label="Approved lot compared with",
        required=False,
        queryset=ReagentLot.objects.none(),
        empty_label="None",
        help_text="A released lot of the same medium, in use, inoculated alongside when the "
        "results are compared with it. Required for a count on the approved lot.",
    )
    reference_medium = forms.ModelChoiceField(
        label="Reference medium",
        required=False,
        queryset=ReagentLot.objects.none(),
        widget=RemoteSelect("reference-media"),
        help_text="A released culture medium in use on the day read, inoculated alongside with "
        "the same organisms: a non-selective reference medium or an approved lot of this "
        "medium. Required for a productivity ratio or a selectivity factor.",
    )
    note = forms.CharField(
        required=False,
        max_length=4000,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Optional, for example the inoculum's lot or the worksheet that holds the "
        "plates.",
    )
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)

    # The check whose organisms, strains and incubation filled the rows in advance, so the
    # rows are compared with the same ones when the form comes back.
    prefilled_from = forms.IntegerField(required=False, widget=forms.HiddenInput)

    def __init__(self, *args, lot, **kwargs):
        from .services import comparison_lots, reference_media

        super().__init__(*args, **kwargs)
        self.fields["compared_with"].queryset = comparison_lots(lot)
        self.fields["compared_with"].label_from_instance = lambda item: (
            f"{item.identifier} · {item.name}, lot {item.lot_number}"
        )
        self.fields["reference_medium"].queryset = reference_media()
        self.fields["reference_medium"].label_from_instance = LOOKUPS["reference-media"].label


class GrowthResultForm(forms.Form):
    """One test organism on the medium for one property, and what was found. Each property
    takes only its own fields (``growth.FIELDS``); the others stay empty."""

    property = forms.ChoiceField(
        label="Checks",
        choices=[("", "Choose what it checks")] + growth.PROPERTIES,
        help_text="What the organism checks: the harmonised pharmacopoeial growth, inhibition "
        "and reactions; a ratio, factor, score, specificity or ecometric growth index your "
        "procedure states; a liquid medium subcultured or scored for turbidity; the survival of "
        "an organism in a diluent or transport medium; or, with no organism, the sterility of "
        "the uninoculated medium.",
    )
    # Required for every property but sterility: ``growth.evaluate`` says which is missing.
    organism = forms.CharField(
        max_length=120,
        required=False,
        help_text="For example Staphylococcus aureus. Empty for sterility.",
    )
    strain = forms.CharField(
        max_length=60,
        required=False,
        help_text="Culture collection number, for example ATCC 6538. Empty for sterility.",
    )
    incubation = forms.CharField(
        max_length=120,
        help_text="Temperature and time, for example 30–35 °C for 3 days. For a diluent or "
        "transport medium, how long it was held and at what temperature.",
    )
    # Digits and decimal places are checked by ``growth.evaluate``, with the result's number.
    inoculum = forms.DecimalField(
        required=False,
        widget=forms.TextInput(attrs={"inputmode": "decimal", "unit": "CFU"}),
        help_text="The calculated value of the inoculum: not more than 100 CFU for counted "
        "growth, growth in a liquid medium (subcultured or not) or reactions; at least 100 CFU "
        "for a non-target organism (inhibition, selectivity, specificity, an ecometric index), "
        "and at least 10 000 CFU in a liquid medium subcultured. Empty for sterility.",
    )
    colonies = forms.CharField(
        label="Colonies on each plate",
        required=False,
        max_length=60,
        help_text=f"Counted growth or a productivity ratio: the colonies on each plate of this "
        f"medium, separated by commas, up to {growth.PLATES_MAX} plates. A liquid medium "
        "subcultured: the colonies on the one subculture plate. Survival: the colonies on each "
        "plate after holding (t1).",
    )
    initial_colonies = forms.CharField(
        label="Colonies on each plate at the start (t0)",
        required=False,
        max_length=60,
        help_text="Survival in a diluent or transport medium only: the colonies on each plate "
        "spread at once, on as many plates as after holding.",
    )
    reference_colonies = forms.CharField(
        label="Colonies on each plate of the reference medium",
        required=False,
        max_length=60,
        help_text="A productivity ratio only: the colonies on as many plates of the reference "
        "medium, separated by commas.",
    )
    reference = forms.DecimalField(
        label="Count on the approved lot",
        required=False,
        widget=forms.TextInput(attrs={"inputmode": "decimal", "unit": "CFU"}),
        help_text="Counted growth with a freshly prepared inoculum: the mean count on the "
        "approved lot inoculated alongside. Leave empty to compare with the inoculum.",
    )
    reference_dilution = forms.ChoiceField(
        label="Highest dilution with growth on the reference medium",
        required=False,
        choices=[("", "Not for this result")] + growth.DILUTIONS,
        help_text="A selectivity factor only: the highest dilution of the non-target organism "
        "that grew on the reference medium, as your procedure counts it.",
    )
    medium_dilution = forms.ChoiceField(
        label="Highest dilution with comparable growth on this medium",
        required=False,
        choices=[
            ("", "Not for this result"),
            (growth.NO_DILUTION, "No growth at any dilution"),
            *growth.DILUTIONS,
        ],
        help_text="A selectivity factor only: the factor is the difference of the two powers "
        "of ten.",
    )
    lowest_dilution = forms.ChoiceField(
        label="Lowest dilution tested on this medium",
        required=False,
        choices=[("", "Not for this result")] + growth.DILUTIONS,
        help_text="Only when no dilution grew on this medium: the factor is then at least the "
        "reference medium's power of ten less this one, plus one.",
    )
    units = forms.IntegerField(
        label="Units incubated",
        required=False,
        min_value=1,
        max_value=growth.UNITS_MAX,
        help_text="Sterility only: the plates or tubes of the batch incubated without "
        "inoculation, as your procedure sets.",
    )
    units_grown = forms.IntegerField(
        label="Units with growth",
        required=False,
        min_value=0,
        max_value=growth.UNITS_MAX,
        help_text="Sterility only: how many of them showed growth, 0 for none.",
    )
    index = forms.DecimalField(
        label="Absolute growth index",
        required=False,
        widget=forms.TextInput(attrs={"inputmode": "decimal"}),
        help_text="An ecometric growth index only: from 0 to 5 as your procedure scores the "
        "streaks, for example 4 when the four quadrants grew and the centre did not, 3.5 when "
        "about half of the fourth quadrant grew.",
    )
    minimum = forms.DecimalField(
        label="Minimum your procedure states",
        required=False,
        widget=forms.TextInput(attrs={"inputmode": "decimal"}),
        help_text="A productivity ratio (at most two decimal places), a selectivity factor or "
        "an ecometric growth index (at most one), or the colonies a liquid medium subcultured "
        "shows for growth (a whole number): the result passes at or above it. A new check "
        "starts with the minimum of the latest check of this medium; check it against your "
        "procedure.",
    )
    maximum = forms.DecimalField(
        label="Maximum your procedure states",
        required=False,
        widget=forms.TextInput(attrs={"inputmode": "decimal"}),
        help_text="The ecometric growth index of a non-target organism (below 5, at most one "
        "decimal place), or the units with growth a sterility check allows (a whole number, "
        "fewer than the units incubated, 0 for no growth): the result passes at or below it.",
    )
    fewer_than = forms.IntegerField(
        label="Passes with fewer colonies than",
        required=False,
        min_value=1,
        max_value=growth.SUBCULTURE_LIMIT_MAX,
        help_text="A liquid medium subcultured for inhibition only: the result passes with fewer "
        "colonies of the non-target organism than this on the subculture plate (1 for total "
        "inhibition), as your procedure states.",
    )
    observation = forms.ChoiceField(
        label="Observed",
        required=False,
        choices=[("", "Not for this result")] + growth.OBSERVATIONS,
        help_text="Growth in a liquid medium or inhibition: growth or no growth. Indicative "
        "reactions: comparable to the approved lot or not. A score or turbidity: 0, 1 or 2. "
        "Specificity: whether the colonies are typical of the target. A liquid medium "
        "subcultured: confluent growth, in place of a count.",
    )
    mixed_with = forms.CharField(
        label="Organisms in the same tube",
        required=False,
        max_length=growth.MIXED_WITH_MAX,
        help_text="Growth in a liquid medium subcultured, when the tube also held non-target "
        "organisms: name them with their strains and inocula.",
    )

    def clean_colonies(self):
        return growth.colonies_from_text(self.cleaned_data["colonies"])

    def clean_reference_colonies(self):
        return growth.colonies_from_text(self.cleaned_data["reference_colonies"])

    def clean_initial_colonies(self):
        return growth.colonies_from_text(self.cleaned_data["initial_colonies"])


class BaseGrowthResultFormSet(forms.BaseFormSet):
    """Rows of results. A row may come filled with the organism, strain and incubation of the
    medium's latest check (``initial``); a row left as it came, or blank, is left out, and at
    least one is filled."""

    def initial_form_count(self):
        # Every row is optional, the rows filled in advance included.
        return 0

    default_error_messages = {
        "too_many_forms": f"A check has at most {growth.RESULTS_MAX} results.",
    }

    def clean(self):
        if any(self.errors):
            return
        if not any(form.cleaned_data for form in self.forms):
            raise forms.ValidationError("Record at least one result.")

    def results(self):
        return [
            {
                **form.cleaned_data,
                "inoculum": form.cleaned_data.get("inoculum"),
                "reference": form.cleaned_data.get("reference"),
            }
            for form in self.forms
            if form.cleaned_data
        ]


def growth_result_formset(data=None, initial=()):
    """The rows of results: those filled in advance and one blank row (two at least)."""
    rows = min(growth.RESULTS_MAX, max(2, len(initial) + 1))
    formset = forms.formset_factory(
        GrowthResultForm,
        formset=BaseGrowthResultFormSet,
        extra=rows,
        max_num=growth.RESULTS_MAX,
        validate_max=True,
    )
    return formset(data, initial=list(initial) or None, prefix="results")


class LotSigningForm(SigningForm):
    """A signature on a record of a lot: the lot's revision the signer reviewed is checked
    too."""

    lot_revision = forms.IntegerField(widget=forms.HiddenInput)


class UseForm(forms.Form):
    sample_reference = forms.CharField(
        max_length=80, help_text="Sample the work is performed on, exactly as recorded."
    )
    activity = forms.CharField(
        max_length=120, help_text="Method or activity code the analyst is qualified for."
    )
    test_code = forms.CharField(max_length=80, required=False)
    profile_ref = forms.CharField(
        max_length=120, required=False, label="Test profile revision", help_text="If known."
    )
    equipment = forms.ModelMultipleChoiceField(
        queryset=Equipment.objects.none(), required=False, widget=forms.CheckboxSelectMultiple
    )
    reagents = forms.ModelMultipleChoiceField(
        queryset=ReagentLot.objects.none(),
        required=False,
        label="Reagents and standards",
        widget=forms.CheckboxSelectMultiple,
    )
    reason = reason_field("Reason or work context", max_length=2000)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["equipment"].queryset = Equipment.objects.all()
        self.fields["reagents"].queryset = ReagentLot.objects.exclude(
            state=ReagentLot.State.REJECTED
        ).filter(used_up_at__isnull=True)

    def clean_sample_reference(self):
        reference = self.cleaned_data["sample_reference"].strip()
        sample = Sample.objects.filter(reference=reference).first()
        if sample is None:
            raise forms.ValidationError("No sample has this reference.")
        self.sample = sample
        return reference

    def clean(self):
        data = super().clean()
        if not data.get("equipment") and not data.get("reagents") and not self.errors:
            raise forms.ValidationError("Select at least one piece of equipment or reagent lot.")
        return data


class ContractLaboratoryForm(forms.Form):
    code = forms.SlugField(max_length=60, help_text="Short stable identifier, e.g. cl-syn-001.")
    name = forms.CharField(max_length=160)
    location = forms.CharField(
        max_length=160, help_text="Site that performs the testing: town and country."
    )
    reason = reason_field(max_length=2000)

    def clean_code(self):
        from .models import ContractLaboratory

        code = self.cleaned_data["code"]
        if ContractLaboratory.objects.filter(code=code).exists():
            raise forms.ValidationError("This contract laboratory code already exists.")
        return code


class ContractApprovalForm(forms.Form):
    method_code = forms.CharField(
        max_length=80,
        label="Method code",
        help_text="Code of the test method, exactly as in the method catalog. The approval "
        "applies to every version of that method.",
    )
    scope_note = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 2}),
        required=False,
        max_length=2000,
        label="Scope",
        help_text="Limits of the approval, for example the materials it covers. It is shown "
        "with every result that relies on the approval; the software does not check it.",
    )
    evidence_ref = forms.CharField(
        max_length=200,
        label="Evidence reference",
        help_text="Quality agreement, audit report or accreditation certificate, with its "
        "revision.",
    )
    evidence_url = forms.URLField(required=False, max_length=500, label="Evidence link")
    valid_from = date_field()
    valid_until = date_field(label="Valid until (inclusive)")
    reason = reason_field(max_length=2000)

    def clean_method_code(self):
        """A code the method catalog does not hold would approve nothing; refuse the typo."""
        from django.apps import apps

        code = self.cleaned_data["method_code"].strip()
        if not apps.is_installed("catalog"):
            return code
        method = apps.get_model("catalog", "Method").objects.filter(code__iexact=code).first()
        if method is None:
            raise forms.ValidationError(
                "The method catalog holds no method with this code. Enter the code as it "
                "appears under Specifications, Methods."
            )
        return method.code

    def clean_evidence_url(self):
        from .models import http_url

        url = self.cleaned_data["evidence_url"]
        if url:
            http_url(url)
        return url

    def clean(self):
        data = super().clean()
        start, end = data.get("valid_from"), data.get("valid_until")
        if start and end and end < start:
            self.add_error("valid_until", "Valid until cannot precede valid from.")
        return data
