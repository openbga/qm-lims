from django import forms
from django.core.exceptions import ValidationError

from accounts.forms import ROLE_CHOICES
from core.forms import SignForm

from .lookups import CLASSES, GROUPS
from .services import validate_clients

CHECKBOX = forms.CheckboxInput(attrs={"class": "form-check-input"})


def clients_text(clients):
    """The listed assistants as the change form shows them, one per line."""
    return "\n".join(
        " | ".join([c["client_id"], c["name"], " ".join(c["redirect_uris"])]) for c in clients
    )


def parse_clients(text):
    clients = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        parts = [part.strip() for part in line.split("|")]
        if len(parts) != 3 or not all(parts):
            raise ValidationError(
                f"Line {number}: write the client ID, the name and the redirect addresses, "
                "separated by |."
            )
        client_id, name, uris = parts
        clients.append({"client_id": client_id, "name": name, "redirect_uris": uris.split()})
    validate_clients(clients)
    return clients


class AssistantAccessForm(SignForm):
    enabled = forms.BooleanField(
        label="Allow assistant connections",
        required=False,
        widget=CHECKBOX,
        help_text="When unchecked, the assistant server answers as not found and every open "
        "connection ends.",
    )
    roles = forms.MultipleChoiceField(
        label="Roles allowed to connect",
        choices=ROLE_CHOICES,
        required=False,
        widget=forms.CheckboxSelectMultiple,
    )
    second_factor_required = forms.BooleanField(
        label="Require a second factor to connect",
        required=False,
        widget=CHECKBOX,
        help_text="The person must have a second factor set up and have used it, or a passkey, "
        "to sign in before approving an assistant.",
    )
    lookups = forms.MultipleChoiceField(
        label="Look-ups allowed",
        choices=list(GROUPS.items()),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text="What a connected assistant may look up, always as the person and only what "
        "their pages show. With none, it can only ask whom it acts for.",
    )
    classes = forms.MultipleChoiceField(
        label="Classes of fields allowed",
        choices=list(CLASSES.items()),
        required=False,
        widget=forms.CheckboxSelectMultiple,
        help_text="Record facts, such as identifiers and states, come with each look-up. The "
        "fields of a class are returned only while it is checked, still only as the person's "
        "pages show them. Whoever runs the assistant holds what is sent to it.",
    )
    assistants = forms.CharField(
        label="Assistants allowed",
        required=False,
        max_length=20000,
        widget=forms.Textarea(attrs={"rows": 4, "spellcheck": "false"}),
        help_text="One assistant per line: client ID | name | redirect addresses separated by "
        "spaces. Addresses use https, or http to 127.0.0.1, [::1] or localhost, and must match "
        "exactly, except that an http loopback address accepts any port.",
    )
    reason = forms.CharField(max_length=2000, widget=forms.Textarea(attrs={"rows": 2}))

    def clean_assistants(self):
        return parse_clients(self.cleaned_data["assistants"])


class EndConnectionForm(forms.Form):
    reason = forms.CharField(
        max_length=2000,
        required=False,
        widget=forms.Textarea(attrs={"rows": 2}),
        help_text="Required when you end another person's connection.",
    )
