"""The forms of an isolate's identification and of its review, shared by the isolates of
monitoring samples and of a lot's tests (``laboratory.organisms``)."""

from django import forms

from catalog.forms import GroupedForm, _text, reason_field
from core.forms import mark_required_when
from core.lookups import RemoteSelect

from .forms import SigningForm, date_field
from .organisms import IDENTIFICATION_FIELDS, Form, Gram, IdentificationRecord, Level, Method


def _help(name):
    return IdentificationRecord._meta.get_field(name).help_text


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
            (Level.SPECIES, "The species"),
            (Level.GENUS, "The genus only"),
            (Level.CHARACTERISED, "Gram stain and cell form only"),
            (Level.NONE, "Not identified"),
        ],
        widget=forms.RadioSelect,
        help_text="Species or genus when the method named the organism; Gram stain and cell form "
        "only when that is all that was done; not identified when no result could be had.",
    )
    genus = forms.CharField(
        max_length=80,
        required=False,
        help_text="Required when identified to species or genus. " + _help("genus"),
    )
    species = forms.CharField(
        max_length=80,
        required=False,
        help_text="Required when identified to species. " + _help("species"),
    )
    gram = forms.ChoiceField(label="Gram stain", choices=Gram.choices, required=False)
    form = forms.ChoiceField(
        label="Cell form",
        choices=Form.choices,
        required=False,
        help_text="Required when only the Gram stain and cell form were recorded.",
    )
    method = forms.ChoiceField(
        choices=Method.choices,
        required=False,
        help_text="Required unless the isolate was not identified.",
    )
    system = forms.CharField(
        label="System and library",
        max_length=160,
        required=False,
        help_text=_help("system"),
    )
    confidence = forms.CharField(
        label="Score or match",
        max_length=80,
        required=False,
        help_text=_help("confidence"),
    )
    identified_on = date_field(label="Identified on", help_text=_help("identified_on"))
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
        help_text=_help("report_reference"),
    )
    note = _text(
        "Note",
        required=False,
        help_text="Required when Not identified is selected. " + _help("note"),
    )

    def __init__(self, *args, replacing=False, **kwargs):
        super().__init__(*args, **kwargs)
        from laboratory.models import ContractLaboratory

        self.fields["contract_laboratory"].queryset = ContractLaboratory.objects.all()
        mark_required_when(self, "genus", "level", Level.SPECIES, Level.GENUS)
        mark_required_when(self, "species", "level", Level.SPECIES)
        mark_required_when(self, "form", "level", Level.CHARACTERISED)
        mark_required_when(self, "method", "level", Level.SPECIES, Level.GENUS, Level.CHARACTERISED)
        mark_required_when(self, "note", "level", Level.NONE)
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
        return {name: self.cleaned_data.get(name) for name in IDENTIFICATION_FIELDS}


class IdentificationReviewForm(SigningForm):
    """The identification the page showed: signing is refused if a later one replaced it."""

    identification = forms.IntegerField(widget=forms.HiddenInput)
