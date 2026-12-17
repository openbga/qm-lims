from django import forms
from django.conf import settings

from core.forms import LocalDateTimeInput
from core.lookups import RemoteSelect, user_label
from laboratory.forms import SigningForm, reason_field

from . import services
from .models import UNITS, Location, Plan, Residue, Verification, Version

TZ = settings.TIME_ZONE


def _help(model, name):
    return model._meta.get_field(name).help_text


def _text(label, required=True, help_text="", rows=3):
    return forms.CharField(
        label=label,
        required=required,
        max_length=4000,
        widget=forms.Textarea(attrs={"rows": rows}),
        help_text=help_text,
    )


class RevisionForm(forms.Form):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    reason = reason_field(max_length=2000)


class VersionFields(forms.Form):
    basis = _text("Basis of the limits", help_text=_help(Version, "basis"))
    visual_inspection = _text("Visual inspection", help_text=_help(Version, "visual_inspection"))
    clean_hold_hours = forms.IntegerField(
        label="Clean hold time (hours)",
        required=False,
        min_value=1,
        max_value=8760,
        help_text=_help(Version, "clean_hold_hours"),
    )


class PlanForm(VersionFields):
    code = forms.CharField(
        label="Plan code",
        max_length=60,
        help_text=_help(Plan, "code") + " It cannot be changed later.",
    )
    equipment = forms.CharField(
        label="Production equipment", max_length=120, help_text=_help(Plan, "equipment")
    )
    title = forms.CharField(max_length=200, help_text="What the plan covers, in a few words.")
    reason = reason_field(max_length=2000)
    field_order = [
        "code",
        "equipment",
        "title",
        "basis",
        "visual_inspection",
        "clean_hold_hours",
        "reason",
    ]


class VersionForm(VersionFields, RevisionForm):
    pass


class LocationForm(RevisionForm):
    code = forms.SlugField(label="Location code", max_length=60, help_text=_help(Location, "code"))
    name = forms.CharField(label="Location", max_length=200)
    technique = forms.ChoiceField(choices=Location.Technique.choices, widget=forms.RadioSelect)
    field_order = ["code", "name", "technique", "reason"]


class MethodChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.method.code} v{obj.version} · {obj.method.title}"


class ResidueForm(RevisionForm):
    code = forms.SlugField(label="Test code", max_length=60, help_text=_help(Residue, "code"))
    name = forms.CharField(label="Residue", max_length=200)
    kind = forms.ChoiceField(choices=Residue.Kind.choices)
    method = MethodChoice(
        label="Method version",
        queryset=None,
        help_text="An approved method version in force. It is frozen on each test.",
    )
    unit = forms.ChoiceField(choices=UNITS)
    limit = forms.DecimalField(
        label="Acceptance limit",
        max_digits=20,
        decimal_places=8,
        min_value=0,
        help_text=_help(Residue, "limit"),
    )
    reporting_decimals = forms.IntegerField(
        label="Reporting decimals",
        required=False,
        min_value=0,
        max_value=6,
        help_text=_help(Residue, "reporting_decimals"),
    )
    field_order = [
        "code",
        "name",
        "kind",
        "method",
        "unit",
        "limit",
        "reporting_decimals",
        "reason",
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        ids = [revision.pk for revision in services.method_versions()]
        self.fields["method"].queryset = _methods(ids)


def _methods(ids):
    from catalog.models import MethodRevision

    return (
        MethodRevision.objects.filter(pk__in=ids)
        .select_related("method")
        .order_by("method__code", "-version")
    )


class VerificationChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.identifier} · {obj.cleaning_reference} · {obj.get_outcome_display()}"


class VerificationForm(forms.Form):
    cleaning_reference = forms.CharField(
        label="Cleaning record",
        max_length=120,
        help_text=_help(Verification, "cleaning_reference"),
    )
    product = forms.CharField(
        label="Product removed", max_length=200, help_text=_help(Verification, "product")
    )
    batch = forms.CharField(
        label="Batch removed", max_length=120, help_text=_help(Verification, "batch")
    )
    cleaned_at = forms.DateTimeField(
        label=f"Cleaning ended ({TZ})",
        widget=LocalDateTimeInput(),
        help_text=_help(Verification, "cleaned_at"),
    )
    follows = VerificationChoice(
        label="Cleaning again after",
        queryset=None,
        required=False,
        help_text="The verification of this plan concluded as not meeting it that this "
        "cleaning repeats. Leave empty for a routine cleaning.",
    )
    reason = reason_field(max_length=2000)

    def __init__(self, *args, plan, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["follows"].queryset = (
            Verification.objects.filter(
                version__plan=plan,
                state=Verification.State.CONCLUDED,
                outcome=Verification.Outcome.NOT_MET,
                followed_by__isnull=True,
            )
            .select_related("version__plan")
            .order_by("-cleaned_at", "-pk")
        )


class SamplerChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return user_label(obj)


class LocationChoice(forms.ModelChoiceField):
    def label_from_instance(self, obj):
        return f"{obj.code} · {obj.name} · {obj.get_technique_display()}"


class SampleForm(forms.Form):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    location = LocationChoice(queryset=None, help_text="A location of the plan not yet sampled.")
    taken_at = forms.DateTimeField(
        label=f"Taken ({TZ})",
        widget=LocalDateTimeInput(),
        help_text="When the swab or rinse sample was taken, after the cleaning ended.",
    )
    taken_by = SamplerChoice(
        label="Taken by",
        queryset=None,
        widget=RemoteSelect("analysts"),
        help_text="The analyst who took the sample.",
    )
    note = _text("Note", required=False, help_text="Anything a reviewer needs to know.")

    def __init__(self, *args, verification, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["location"].queryset = Location.objects.filter(
            pk__in=[loc.pk for loc in services.unsampled(verification)]
        ).order_by("code")
        self.fields["taken_by"].queryset = services.samplers()


class VisualForm(RevisionForm):
    visual = forms.ChoiceField(
        label="Visual inspection",
        choices=[
            (Verification.Visual.PASSED, "Passed"),
            (Verification.Visual.FAILED, "Failed"),
        ],
        widget=forms.RadioSelect,
    )
    visual_note = _text(
        "What was seen",
        required=False,
        help_text="Required when the inspection failed: what residue was seen and where.",
    )
    visual_reference = forms.CharField(
        label="Investigation reference",
        max_length=200,
        required=False,
        help_text=_help(Verification, "visual_reference") + " Required when it failed.",
    )
    field_order = ["visual", "visual_note", "visual_reference", "reason"]


class ConcludeForm(SigningForm):
    outcome = forms.ChoiceField(
        label="Outcome", choices=Verification.Outcome.choices, widget=forms.RadioSelect
    )
    conclusion = _text(
        "Conclusion",
        help_text="Whether the verification met the plan and why. It does not release the "
        "equipment: that decision stays in the site's systems.",
    )
    field_order = ["outcome", "conclusion"]
