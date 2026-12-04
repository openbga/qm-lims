from django import forms

MAX_CODE = 100  # longer than any identifier the records hold


class ScanForm(forms.Form):
    code = forms.CharField(
        label="Identifier",
        max_length=MAX_CODE,
        error_messages={"required": "Scan a label, or type an identifier."},
        help_text="Scan the code on a label, or type a lot number, a sample reference or another "
        "identifier, then press Enter.",
        widget=forms.TextInput(
            attrs={"autofocus": True, "autocomplete": "off", "spellcheck": "false"}
        ),
    )
