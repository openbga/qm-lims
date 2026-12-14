from django import forms

from core.lookups import RemoteSelect
from quality.models import Lot, LotState


class TraceFilter(forms.Form):
    q = forms.CharField(required=False)
    lot = forms.CharField(label="Material lot", required=False, max_length=80)
    shipment = forms.CharField(label="Shipment number", required=False, max_length=120)
    system = forms.CharField(label="Source system", required=False, max_length=80)


class EvidenceForm(forms.Form):
    expected_revision = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    document = forms.CharField(
        label="Source document",
        max_length=160,
        help_text="The record in the source system that shows this link.",
    )
    version = forms.CharField(
        label="Document version",
        max_length=80,
        help_text="Give the revision or dated issue of the source document.",
    )
    reason = forms.CharField(label="Reason", widget=forms.Textarea(attrs={"rows": 2}))


class MaterialForm(EvidenceForm):
    lot = forms.ModelChoiceField(
        label="Material lot",
        queryset=Lot.objects.exclude(state=LotState.CANCELLED),
        widget=RemoteSelect("lots"),
        help_text="The lot named in the manufacturing record.",
    )
    field_order = ["lot", "document", "version", "reason"]


class BatchForm(MaterialForm):
    expected_revision = None
    system = forms.CharField(
        label="Source system",
        max_length=80,
        help_text="Use the same spelling and case for every batch in this system.",
    )
    number = forms.CharField(label="Batch number", max_length=120)
    field_order = ["system", "number", *MaterialForm.field_order]


class ShipmentForm(EvidenceForm):
    shipment = forms.CharField(
        label="Shipment number",
        max_length=120,
        help_text="The outgoing shipment identifier in this batch’s source system.",
    )
    field_order = ["shipment", "document", "version", "reason"]


class WithdrawForm(forms.Form):
    expected_revision = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    reason = forms.CharField(
        label="Reason",
        widget=forms.Textarea(attrs={"rows": 3}),
        help_text="Explain why this link is incorrect. Its history will remain on the batch.",
    )
