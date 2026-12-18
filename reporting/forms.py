from django import forms
from django.core.exceptions import ValidationError
from django.utils.translation import pgettext_lazy

from core.forms import SignatureIdentityForm, mark_required_when
from core.lookups import RemoteSelect
from quality.models import Lot

from .models import RecipientNotification, Report
from .services import recipient_names


class LotPickForm(forms.Form):
    lot = forms.ModelChoiceField(
        queryset=Lot.objects.none(),
        label="Released lot",
        widget=RemoteSelect("released-lots"),
        empty_label="Select a lot",
        help_text="Only lots with a signed QC disposition are listed.",
    )

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["lot"].queryset = Lot.objects.filter(state="released").order_by("number")
        self.fields["lot"].widget.attrs["class"] = "form-select"


class SignReportForm(SignatureIdentityForm):
    """Common signing fields; the PIN is never repopulated."""

    evidence_hash = forms.CharField(widget=forms.HiddenInput, max_length=64)
    reason = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 2}), max_length=2000, label="Reason"
    )
    remarks = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 2}),
        max_length=1000,
        required=False,
        label="Remarks on the certificate",
        help_text="Printed on the certificate. Optional.",
    )
    pin = forms.CharField(
        label="Signature PIN",
        widget=forms.PasswordInput(
            attrs={"autocomplete": "off", "inputmode": "numeric", "pattern": "[0-9]*"}
        ),
        help_text="Re-enter your signature PIN for every signing.",
    )


class ScopeForm(forms.Form):
    """What a certificate is issued for: all of the lot's requirements or the specification of
    one scope of the lot (a customer or a market). Read from the address; nothing is issued."""

    scope = forms.ChoiceField(
        label="Certificate for",
        required=False,
        widget=forms.RadioSelect,
        help_text="A certificate for a scope reports the tests its specification states, with "
        "its limits, and is issued only when every result meets them.",
    )

    def __init__(self, *args, scopes=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["scope"].choices = [("", "All of the lot's requirements")] + [
            (
                name,
                f"{name}: " + ", ".join(f"{s['code']} version {s['version']}" for s in specs),
            )
            for name, specs in (scopes or {}).items()
        ]


class IssueForm(SignReportForm):
    scope = forms.CharField(widget=forms.HiddenInput, required=False, max_length=60)
    recipient = forms.CharField(
        max_length=160,
        required=False,
        label="Issued to",
        help_text="Customer or consignee named on the certificate. Leave blank for a general one.",
    )
    field_order = [
        "recipient",
        "remarks",
        "reason",
        "evidence_hash",
        "scope",
        "signature_username",
        "pin",
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["reason"].label = "Reason for issuing"


class AmendForm(SignReportForm):
    expected_version = forms.IntegerField(widget=forms.HiddenInput, min_value=1)
    field_order = [
        "reason",
        "remarks",
        "evidence_hash",
        "expected_version",
        "signature_username",
        "pin",
    ]

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["reason"].label = "Reason for amendment"
        self.fields[
            "reason"
        ].help_text = "Printed on the amended certificate and kept in the audit trail."


class WithdrawForm(SignatureIdentityForm):
    """Sign a certificate's withdrawal; the PIN is never repopulated."""

    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    reference = forms.CharField(
        label="Reference",
        max_length=200,
        required=False,
        help_text=Report._meta.get_field("withdrawal_reference").help_text + " Optional.",
    )
    recipients = forms.CharField(
        label="Recipients to notify",
        widget=forms.Textarea(attrs={"rows": 3}),
        required=False,
        max_length=4000,
        help_text="Each person or company the certificate was sent to, one per line, starting "
        "with its named recipient. The certificate awaits notification until each has a notice "
        "or a signed statement that it cannot be notified.",
    )
    no_recipient_reason = forms.CharField(
        label="Why no recipient needs a notice",
        widget=forms.Textarea(attrs={"rows": 2}),
        required=False,
        max_length=2000,
        help_text="Only when the certificate was sent to no one outside the laboratory: leave "
        "the recipients empty and say why.",
    )
    reason = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3}),
        max_length=2000,
        label="Reason for withdrawal",
        help_text="Why the certificate is no longer valid. Kept with your signature and shown on "
        "the certificate record.",
    )
    pin = forms.CharField(
        label="Signature PIN",
        widget=forms.PasswordInput(
            attrs={"autocomplete": "off", "inputmode": "numeric", "pattern": "[0-9]*"}
        ),
        help_text="Re-enter your signature PIN for every signing.",
    )

    def clean(self):
        cleaned = super().clean()
        try:
            names = recipient_names((cleaned.get("recipients") or "").splitlines())
        except ValidationError as error:
            self.add_error(None, error)
            return cleaned
        cleaned["recipient_names"] = names
        reason = (cleaned.get("no_recipient_reason") or "").strip()
        if names and reason:
            self.add_error(
                "no_recipient_reason",
                "Leave this empty when you list recipients, or remove the recipients.",
            )
        elif not names and not reason:
            self.add_error(
                "recipients",
                "List each recipient the certificate was sent to, or say below why no one "
                "outside the laboratory needs a notice.",
            )
        return cleaned


class AddRecipientForm(forms.Form):
    """List a recipient of a withdrawn certificate found after the withdrawal."""

    name = forms.CharField(
        label="Recipient",
        max_length=160,
        help_text="The person or company the certificate was also sent to.",
    )
    reason = forms.CharField(
        label="Reason for adding",
        widget=forms.Textarea(attrs={"rows": 2}),
        max_length=2000,
        help_text="How the recipient was found after the withdrawal, for example a distribution "
        "record. Kept with the recipient and in the audit trail.",
    )


class StatementForm(SignatureIdentityForm):
    """Sign a statement about a withdrawn certificate's recipients; the PIN is never
    repopulated."""

    expected_revision = forms.IntegerField(widget=forms.HiddenInput)
    reason = forms.CharField(widget=forms.Textarea(attrs={"rows": 3}), max_length=2000)
    pin = forms.CharField(
        label="Signature PIN",
        widget=forms.PasswordInput(
            attrs={"autocomplete": "off", "inputmode": "numeric", "pattern": "[0-9]*"}
        ),
        help_text="Re-enter your signature PIN for every signing.",
    )

    def __init__(self, *args, label, help_text, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["reason"].label = label
        self.fields["reason"].help_text = help_text


class NotificationForm(forms.Form):
    """Record that a recipient was told that the certificate is withdrawn."""

    recipient = forms.ChoiceField(
        label=pgettext_lazy("Certificate contact", "Recipient notified"),
        help_text=pgettext_lazy(
            "Certificate contact",
            "The listed recipient told that the certificate is withdrawn. Add a recipient on the "
            "certificate record if it is missing.",
        ),
    )
    notified_on = forms.DateField(
        label=pgettext_lazy("Certificate contact", "Date notified"),
        widget=forms.DateInput(attrs={"type": "date"}, format="%Y-%m-%d"),
        help_text=pgettext_lazy(
            "Certificate contact", "Not before the withdrawal and not in the future."
        ),
    )
    means = forms.ChoiceField(
        label=pgettext_lazy("Certificate contact", "Means"),
        # The model's original English labels are also used in the immutable audit reason.
        choices=[
            ("", pgettext_lazy("Certificate contact", "Select how")),
            (RecipientNotification.Means.EMAIL, pgettext_lazy("Contact method", "Email")),
            (RecipientNotification.Means.LETTER, pgettext_lazy("Contact method", "Letter")),
            (RecipientNotification.Means.TELEPHONE, pgettext_lazy("Contact method", "Telephone")),
            (RecipientNotification.Means.IN_PERSON, pgettext_lazy("Contact method", "In person")),
            (RecipientNotification.Means.OTHER, pgettext_lazy("Contact method", "Other")),
        ],
    )
    evidence_ref = forms.CharField(
        label=pgettext_lazy("Certificate contact", "Evidence reference"),
        max_length=200,
        help_text=pgettext_lazy(
            "Certificate contact",
            "Where the notice and any acknowledgement are kept, for example a document "
            "number or the location in your controlled records.",
        ),
    )
    note = forms.CharField(
        label=pgettext_lazy("Certificate contact", "Note"),
        required=False,
        max_length=2000,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text=pgettext_lazy("Certificate contact", "Required when the means is Other."),
    )

    def __init__(self, *args, recipients=(), **kwargs):
        super().__init__(*args, **kwargs)
        # Listed recipients, those still waiting first; the service rechecks the list.
        self.fields["recipient"].choices = [
            ("", pgettext_lazy("Certificate contact", "Select the recipient"))
        ] + [(name, name) for name in recipients]
        mark_required_when(self, "note", "means", RecipientNotification.Means.OTHER)


class LotRecordForm(forms.Form):
    purpose = forms.CharField(
        widget=forms.Textarea(attrs={"rows": 3}),
        max_length=500,
        label="Purpose of the export",
        help_text=(
            "For example an inspection request, an annual product review or a customer "
            "complaint. It is printed in the record and kept with the export in the audit trail."
        ),
    )


class CheckForm(forms.Form):
    """A certificate to check: its file, or the SHA-256 of its file (reporting/checks.py)."""

    file = forms.FileField(
        label="Certificate file",
        required=False,
        help_text=(
            "The PDF of the certificate, or the certificate data file attached to it, exactly as "
            "received. The file is not kept: only its SHA-256 is calculated."
        ),
    )
    sha256 = forms.CharField(
        label="Or its SHA-256",
        required=False,
        max_length=200,
        help_text="The 64 characters (0-9 and a-f) a checksum tool shows for the file.",
    )

    def __init__(self, *args, refused_file="", **kwargs):
        from analytical.rawdata import max_bytes
        from core.uploads import size_text

        super().__init__(*args, **kwargs)
        # Why the file that was sent did not arrive (it was stopped while it arrived).
        self.refused_file = refused_file
        # static/js/app.js refuses a larger file in the browser, so it is never sent.
        self.fields["file"].widget.attrs.update(
            {
                "accept": ".pdf,.json",
                "data-vr-max-bytes": max_bytes(),
                "data-vr-max-label": size_text(max_bytes()),
            }
        )
        self.fields["sha256"].widget.attrs.update(
            {"autocomplete": "off", "spellcheck": "false", "class": "form-control vr-id"}
        )

    def clean(self):
        from .checks import digest_of, parse_digest

        cleaned = super().clean()
        upload, text = cleaned.get("file"), (cleaned.get("sha256") or "").strip()
        if self.refused_file:
            self.add_error("file", self.refused_file)
        if self.errors:
            return cleaned
        if upload and text:
            raise forms.ValidationError("Give the file or its SHA-256, not both.")
        if not upload and not text:
            raise forms.ValidationError("Choose the certificate file, or enter its SHA-256.")
        if text:
            digest = parse_digest(text)
            if digest is None:
                self.add_error("sha256", "A SHA-256 is 64 characters, 0-9 and a-f.")
                return cleaned
        else:
            digest = digest_of(upload)
        cleaned["digest"] = digest
        return cleaned


class IssuerForm(forms.Form):
    expected_version = forms.IntegerField(min_value=0, widget=forms.HiddenInput)
    name = forms.CharField(label="Laboratory name", max_length=160)
    address = forms.CharField(max_length=400, widget=forms.Textarea(attrs={"rows": 3}))
    telephone = forms.CharField(label="Telephone number", max_length=60)
    reason = forms.CharField(max_length=2000, widget=forms.Textarea(attrs={"rows": 2}))
