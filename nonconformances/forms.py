"""The nonconformance fields that the escalation, the start of an assessment and both conclusions
offer, and the page that records or corrects the reference from the record."""

from django import forms
from django.core.exceptions import ValidationError

from . import services
from .services import LINK, NONE_NEEDED, NUMBER, SYSTEM

LABELS = {
    SYSTEM: "Quality system",
    NUMBER: "Nonconformance number",
    LINK: "Link",
}
HELP = {
    SYSTEM: "The system that holds the nonconformance, for example OpenBGA Lab Ops or the "
    "site's quality system.",
    NUMBER: "Its number there, for example NC-000123.",
    LINK: "Its address there, if it has one (https://...).",
}


def _fields(required):
    return {
        SYSTEM: forms.CharField(
            label=LABELS[SYSTEM], max_length=80, required=required, help_text=HELP[SYSTEM]
        ),
        NUMBER: forms.CharField(
            label=LABELS[NUMBER], max_length=60, required=required, help_text=HELP[NUMBER]
        ),
        LINK: forms.CharField(
            label=LABELS[LINK],
            max_length=500,
            required=False,
            help_text=HELP[LINK],
            widget=forms.URLInput,
        ),
    }


def offer(form, *, required=False, not_needed=False, last_system=""):
    """Add the nonconformance fields to ``form`` (before its signature fields, when it has any):
    the system, number and link, and with ``not_needed`` the reason none is needed. The form's
    clean must call ``clean_offered``."""
    added = _fields(required)
    if not_needed:
        added[NONE_NEEDED] = forms.CharField(
            label="Reason no nonconformance is needed",
            max_length=2000,
            required=False,
            widget=forms.Textarea(attrs={"rows": 2}),
        )
    if last_system:
        added[SYSTEM].initial = last_system
    form.fields.update(added)
    signature = [name for name in ("signature_username", "pin") if name in form.fields]
    order = [name for name in form.fields if name not in signature and name != "expected_revision"]
    form.order_fields([*order, *signature, "expected_revision"])
    form.offers_nonconformance = True


def clean_offered(form, data):
    """Turn the offered fields into ``data["nonconformance"]`` (a Reference or None) and, where
    offered, ``data["no_nonconformance_reason"]``; errors go on their fields."""
    if not getattr(form, "offers_nonconformance", False):
        data["nonconformance"] = None
        return data
    try:
        data["nonconformance"] = services.reference(
            data.pop(SYSTEM, ""), data.pop(NUMBER, ""), data.pop(LINK, "")
        )
    except ValidationError as exc:
        for field, messages in exc.message_dict.items():
            form.add_error(field, messages)
        data["nonconformance"] = None
        return data
    if data.get(SEVERITY) and data["nonconformance"]:
        from .handoff import EXCLUSIVE

        form.add_error(SEVERITY, EXCLUSIVE)
    if NONE_NEEDED in form.fields:
        data[NONE_NEEDED] = (data.get(NONE_NEEDED) or "").strip()
        if data["nonconformance"] is not None and data[NONE_NEEDED]:
            form.add_error(NONE_NEEDED, services.BOTH)
    return data


def require_one(form, data, message):
    """A conclusion that needs a nonconformance: one entered, or the reason none is needed."""
    if not getattr(form, "offers_nonconformance", False) or form.errors:
        return
    if data.get("nonconformance") is None and not data.get(NONE_NEEDED):
        form.add_error(NUMBER, message)


def last_system():
    """The system of the latest reference recorded: most laboratories use one."""
    from .models import Nonconformance

    return (
        Nonconformance.objects.order_by("-recorded_at", "-pk")
        .values_list("system", flat=True)
        .first()
        or ""
    )


class ReferenceForm(forms.Form):
    """Record the nonconformance from the record, or correct the one recorded."""

    expected_revision = forms.IntegerField(widget=forms.HiddenInput)

    def __init__(self, *args, correcting=False, initial_system="", **kwargs):
        super().__init__(*args, **kwargs)
        self.correcting = correcting
        offer(self, required=True, last_system=initial_system)
        if correcting:
            self.fields["reason"] = forms.CharField(
                label="Reason for the correction",
                max_length=2000,
                widget=forms.Textarea(attrs={"rows": 2}),
            )
            self.order_fields([SYSTEM, NUMBER, LINK, "reason", "expected_revision"])

    def clean(self):
        return clean_offered(self, super().clean())


SEVERITY = "lab_ops_severity"


def severity_field(*, required=False):
    from .lab_ops import SEVERITIES

    return forms.ChoiceField(
        label="Proposed severity for Lab Ops",
        required=required,
        choices=[("", "Choose severity" if required else "Do not request"), *SEVERITIES],
        help_text="Lab Ops staff review the proposed severity.",
    )


def offer_handoff(form):
    form.fields[SEVERITY] = severity_field()
    form.fields[SEVERITY].help_text = (
        "Choose a severity to request a nonconformance in OpenBGA Lab Ops. "
        "Leave the manual number and link empty. Lab Ops staff review the proposed severity."
    )


def request_link(form, url):
    from django.utils.html import format_html

    if NUMBER in form.fields:
        field = form.fields[NUMBER]
        field.help_text = format_html(
            '{} <a href="{}">{}</a>', field.help_text, url, "Request Lab Ops nonconformance"
        )


def request_step(value):
    """Where the request page was opened from: the conclusion page says so in its link, and
    anything else is the record."""
    return value if value in services.FROM_RECORD else services.STEP.RECORD.value


class RequestForm(forms.Form):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    # Posted back hidden: the record states where the request was made.
    step = forms.ChoiceField(
        widget=forms.HiddenInput,
        choices=[(step.value, step.label) for step in services.FROM_RECORD],
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["severity"] = severity_field(required=True)


class CancelRequestForm(forms.Form):
    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    reason = forms.CharField(
        label="Reason for cancellation", max_length=2000, widget=forms.Textarea(attrs={"rows": 2})
    )
