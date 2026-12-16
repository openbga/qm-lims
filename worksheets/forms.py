from django import forms
from django.utils import timezone

from analytical.contracts import bench
from analytical.forms import ReadingForm, bench_fields
from catalog.forms import GroupedForm, reason_field
from catalog.models import MethodRevision
from core.lookups import RemoteSelect
from core.services import applies_at
from quality.models import Sample

from . import readings, services
from .models import (
    CITATION_FIELDS,
    COPY_FIELDS,
    PLAN_FIELDS,
    REFERENCE_FIELDS,
    Checklist,
    Entry,
    Worksheet,
)


class PlanFilterForm(forms.Form):
    q = forms.CharField(label="Search", required=False, max_length=120)
    start = forms.DateField(
        label="From",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    end = forms.DateField(
        label="To",
        required=False,
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
    )
    status = forms.ChoiceField(required=False, choices=[("", "All"), *Worksheet.State.choices])

    def clean(self):
        data = super().clean()
        if data.get("start") and data.get("end") and data["start"] > data["end"]:
            self.add_error("end", "Choose an end date on or after the start date.")
        return data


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
    allow_reading = forms.BooleanField(
        label="Allow one manual reading in Testing after worksheet review",
        required=False,
        widget=forms.CheckboxInput(attrs={"class": "form-check-input"}),
        help_text="Only for a direct numeric manufacturing test on non-biological material. "
        "The analyst must open the worksheet from that test and use no equipment or stock "
        "on the preparatory steps. Testing still requires its own result review.",
    )
    reason = reason_field("Reason for this version")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["method"].queryset = (
            MethodRevision.objects.filter(applies_at(timezone.now()))
            .select_related("method")
            .order_by("method__code")
        )

    def clean_allow_reading(self):
        # A malformed or repeated checkbox must never opt a checklist in.
        if "allow_reading" in self.data and (
            self.data["allow_reading"] not in ("on", "True", "False", True, False, "")
            or (hasattr(self.data, "getlist") and len(self.data.getlist("allow_reading")) != 1)
        ):
            raise forms.ValidationError("Choose whether to allow a reading.")
        return self.cleaned_data["allow_reading"]


class WorksheetReadingForm(ReadingForm):
    """The ordinary Testing form restricted to a number typed for one reviewed sheet."""

    worksheet_token = forms.CharField(max_length=64, widget=forms.HiddenInput)

    def __init__(self, *args, sheet, source, **kwargs):
        super().__init__(*args, **kwargs)
        self.sheet = sheet
        self.initial["worksheet_token"] = readings.token(sheet, source)
        self.fields.pop("reading_value", None)
        self.fields.pop("less_than")
        self.fields["value"].help_text = (
            "Enter the exact number by hand, up to 8 decimal places. "
            "For a result below a reporting limit, use the ordinary test form. Never enter zero "
            "in place of a nondetect."
        )

    def clean(self):
        data = super().clean()
        if any(
            key.startswith(("reading_", "input_"))
            or key in {"readings", "inputs", "outcome", "observed_text", "qualifier", "less_than"}
            for key in self.data
        ):
            raise forms.ValidationError(readings.MANUAL)
        if hasattr(self.data, "getlist") and any(
            len(self.data.getlist(name)) > 1
            for name in ("value", "raw_reference", "worksheet_token")
        ):
            raise forms.ValidationError(readings.MANUAL)
        data["worksheet"] = readings.Reference(self.sheet.pk, data.pop("worksheet_token", ""))
        return data


def bind_source(form, source):
    """Carry the evidence the actor saw. Only the server builds the actual citation."""
    if source:
        form.fields["source_token"] = forms.CharField(
            initial=source.token, max_length=64, widget=forms.HiddenInput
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

    def __init__(self, *args, source=None, checklist=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fixed = {}
        if source:
            self.fixed = {"test": source.test, "sample": source.test.sample, "checklist": checklist}
            for name, obj in self.fixed.items():
                self.fields[name] = forms.IntegerField(initial=obj.pk, widget=forms.HiddenInput)
            bind_source(self, source)
        else:
            self.fields["checklist"].queryset = services.available().order_by(
                "method__method__code"
            )

    def clean(self):
        data = super().clean()
        if not self.fixed and ("test" in self.data or "source_token" in self.data):
            raise forms.ValidationError("Open a linked worksheet from its test in Testing.")
        for name, obj in self.fixed.items():
            if data.get(name) != obj.pk or (
                hasattr(self.data, "getlist") and len(self.data.getlist(name)) != 1
            ):
                raise forms.ValidationError("Check the linked test, sample and checklist again.")
            data[name] = obj
        return data


class EntryForm(GroupedForm):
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
        self.guided = bool(sheet.checklist_id)
        if not self.guided:
            self.fields["planned_date"] = forms.DateField(
                label="Planned date",
                required=False,
                input_formats=["%Y-%m-%d"],
                widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
                help_text="This date does not change the time of the entry or schedule a test.",
            )
            for name, label, help_text in (
                (
                    "plan_reference",
                    "Plan reference",
                    "Give both the date and reference, or leave both blank.",
                ),
                (
                    "structure_record_id",
                    "Structure record ID",
                    "Use one ID per entry. The site holds the original record.",
                ),
                (
                    "archive_record_id",
                    "Archive record ID",
                    "Use this if the record is in the archive.",
                ),
                ("record_revision", "Record revision", "Required with either record ID."),
                (
                    "source_register",
                    "Source register",
                    "Name the register that holds the cited revision.",
                ),
                ("structure_format", "Structure format", "Name the format if you copy notation."),
                (
                    "structure_text",
                    "Structure notation",
                    "Copy one line from the cited structure record. We save it as text.",
                ),
                (
                    "record_sha256",
                    "Site SHA-256",
                    "Enter 64 hexadecimal characters. Your site keeps and checks the file.",
                ),
            ):
                self.fields[name] = forms.CharField(
                    label=label,
                    help_text=help_text,
                    max_length=Entry._meta.get_field(name).max_length,
                    required=False,
                    strip=False,
                )
            self.fields["structure_text"].widget = forms.Textarea(
                attrs={"rows": 3, "maxlength": Entry._meta.get_field("structure_text").max_length}
            )
            for key in COPY_FIELDS:
                self.fields[key].widget.attrs.update(spellcheck="false", autocapitalize="none")
            copy_fields = COPY_FIELDS
            if prior and (prior.structure_text or prior.record_sha256):
                self.fields["retain_copy"] = forms.BooleanField(
                    label="Keep the same notation or checksum for the new reference",
                    required=False,
                    help_text="Check the details against the new record or format first.",
                )
                copy_fields += ("retain_copy",)
            self.groups = [
                ("Entry", ("note", "deviation", "deviation_reason")),
                ("Plan (optional)", PLAN_FIELDS),
                ("Existing record (optional)", CITATION_FIELDS),
                ("Details from the cited copy (optional)", copy_fields),
            ]
            if prior:
                references = {key: getattr(prior, key) for key in REFERENCE_FIELDS}
                self.initial.update(references)
                if self.is_bound:
                    # Older forms did not send these fields. Keep them on a
                    # retry too, without undoing any explicit edits or clears.
                    self.data = self.data.copy()
                    for key, value in references.items():
                        if value and key not in self.data:
                            self.data[key] = str(value)
                self.groups.append(("Correction", ("correction_reason",)))
        if prior:
            self.fields["correction_reason"] = reason_field("Reason for correction")
        elif sheet.checklist_id:
            method = sheet.checklist.method
            choices = bench().choices(
                method_code=method.method.code, method_revision=method.version
            )
            self.fields.update(bench_fields(choices, method))

    def clean(self):
        data = super().clean()
        for key in self.data.keys() & {*REFERENCE_FIELDS, "retain_copy"}:
            if self.guided:
                raise forms.ValidationError(
                    "Only free-form entries can include plans or record references."
                )
            if hasattr(self.data, "getlist") and len(self.data.getlist(key)) != 1:
                raise forms.ValidationError("Give one value per reference field.")
            if key == "retain_copy" and (key not in self.fields or self.data[key] != "on"):
                raise forms.ValidationError("Choose whether to keep the previous details.")
        return data
