from django import forms
from django.utils import timezone

from analytical.contracts import bench
from analytical.forms import bench_fields
from catalog.forms import reason_field
from catalog.models import MethodRevision
from core.lookups import RemoteSelect
from core.services import applies_at
from quality.models import Sample

from . import services
from .models import Checklist


class ChecklistForm(forms.Form):
    method = forms.ModelChoiceField(
        label="Method version",
        queryset=MethodRevision.objects.none(),
        help_text="Choose the approved version currently in force.",
    )
    steps = forms.CharField(
        label="Steps in order",
        max_length=20200,  # 100 labels and their CRLF line endings on submission
        widget=forms.Textarea(attrs={"rows": 6}),
        help_text="One label per line, up to 100 steps of 200 characters each. Blank "
        "lines are ignored.",
    )
    reason = reason_field("Reason for this version")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["method"].queryset = (
            MethodRevision.objects.filter(applies_at(timezone.now()))
            .select_related("method")
            .order_by("method__code")
        )


class WorksheetForm(forms.Form):
    title = forms.CharField(label="Title", max_length=160)
    checklist = forms.ModelChoiceField(
        label="Worksheet format",
        required=False,
        empty_label="Free-form notes",
        queryset=Checklist.objects.none(),
        help_text="Choose a current checklist for guided work. The method version "
        "and format stay fixed.",
    )
    sample = forms.ModelChoiceField(
        label="Lot sample",
        queryset=Sample.objects.all(),
        required=False,
        widget=RemoteSelect("worksheet-samples"),
        help_text="Find a sample by its reference or lot number. The lot record and "
        "its export will include this worksheet.",
    )
    reason = reason_field("Reason for opening")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["checklist"].queryset = services.available().order_by("method__method__code")


class EntryForm(forms.Form):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    number = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    note = forms.CharField(label="Note", max_length=4000, widget=forms.Textarea(attrs={"rows": 4}))
    deviation = forms.CharField(
        label="Deviation",
        max_length=1000,
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Describe any departure from the expected work.",
    )
    deviation_reason = forms.CharField(
        label="Reason for deviation",
        max_length=1000,
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Required with a deviation. Otherwise leave both fields blank.",
    )

    def __init__(self, *args, sheet, prior, **kwargs):
        super().__init__(*args, **kwargs)
        if prior:
            self.fields["correction_reason"] = reason_field("Reason for correction")
        elif sheet.checklist_id:
            method = sheet.checklist.method
            choices = bench().choices(
                method_code=method.method.code, method_revision=method.version
            )
            self.fields.update(bench_fields(choices, method))
