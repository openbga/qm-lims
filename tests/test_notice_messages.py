"""Reviewable staff notices keep user text, reason codes and access decisions separate."""

import ast

import pytest
from django.contrib.messages import constants
from django.contrib.messages.storage.base import Message
from django.template.loader import render_to_string
from django.utils import translation
from django.utils.translation import templatize, trans_real

from reporting.forms import NotificationForm
from reporting.models import RecipientNotification
from scripts.shell_messages import DOCUMENT_SOURCES, NOTICE_SOURCES, ROOT, SOURCES

DENIED = "You do not have permission for that action. Nothing was changed."
FAILED = "The server could not complete the request ({status}). Your input was kept; try again."
OFFLINE = "The server could not be reached. Check the connection and try again."
WITHDRAWN = (
    "%(certificate)s withdrawn; every issued version is kept. "
    "Record the notification of each listed recipient."
)
WAITING = (
    "A listed recipient is waiting for a notice. Tell each listed recipient that the certificate "
    "is withdrawn and record the notification, or sign that a recipient cannot be notified."
)
NONE_LISTED = (
    "No recipient is listed. Add each recipient the certificate was sent to, or sign why no one "
    "outside the laboratory needs a notice."
)
RECORDED = "Notification of %(recipient)s recorded."


@pytest.fixture
def notice_catalog(monkeypatch):
    """Synthetic entries in memory only. Exercise reordered placeholders and English fallback."""
    catalog = trans_real.DjangoTranslation("fr")
    for context, key, value in [
        ("Staff notice", "Done", "TEST DONE"),
        ("Staff notice", "Error", "TEST ERROR"),
        ("Staff notice", "Note", "TEST INFO"),
        ("Staff notice", "Dismiss", 'TEST "CLOSE"'),
        ("Staff request failure", DENIED, "TEST DENIED"),
        ("Staff request failure", FAILED, '{status} TEST "RETRY" & <keep>'),
        ("Staff request failure", OFFLINE, "TEST OFFLINE"),
        ("Certificate contact", WITHDRAWN, "TEST WITHDRAWN %(certificate)s"),
        ("Certificate contact", WAITING, "TEST TELL"),
        ("Certificate contact", NONE_LISTED, "TEST LIST"),
        ("Certificate contact", RECORDED, "TEST RECORDED %(recipient)s"),
        ("Certificate contact", "Record notification", "TEST CONTACT"),
        ("Certificate contact", "Recipient notified", "TEST RECIPIENT"),
        ("Certificate contact", "Note", "TEST CONTACT NOTE"),
        ("Contact method", "Letter", "TEST LETTER"),
        ("Contact method", "Other", "TEST OTHER"),
    ]:
        catalog._catalog[f"{context}\x04{key}"] = value
    monkeypatch.setitem(trans_real._translations, "fr", catalog)


def test_notice_extraction_includes_complete_messages_without_evidence():
    assert set(NOTICE_SOURCES).isdisjoint((*SOURCES, *DOCUMENT_SOURCES))
    assert {"reporting/models.py", "reporting/services.py"}.isdisjoint(NOTICE_SOURCES)
    messages = set()
    templates = []
    for name in NOTICE_SOURCES:
        source = (ROOT / name).read_text()
        if name.endswith(".html"):
            templates.append(templatize(source))
            continue
        for call in ast.walk(ast.parse(source)):
            if (
                isinstance(call, ast.Call)
                and isinstance(call.func, ast.Name)
                and call.func.id in {"pgettext", "pgettext_lazy"}
            ):
                messages.add(tuple(ast.literal_eval(arg) for arg in call.args))
    assert {("Certificate contact", text) for text in (WITHDRAWN, RECORDED)} <= messages
    assert {("Contact method", name) for name in RecipientNotification.Means.labels} <= messages
    for label in ("Supplier reconfirmation", "Yearly stability enrolment"):
        assert ("Planning reminder kind", label) in messages
        assert ("Reminder filter", label) in messages
    assert (
        "Planning reminder",
        "%(material)s · compare %(tests)s with the certificate",
    ) in messages
    assert (
        "Planning reminder",
        "%(material)s · %(total)s of %(required)s lots. %(note)s",
    ) in messages
    rendered = "\n".join(templates)
    for text in (WAITING, NONE_LISTED):
        assert f"pgettext(u'Certificate contact', u{text!r})" in rendered
    for text in (DENIED, FAILED, OFFLINE):
        assert f"pgettext(u'Staff request failure', u{text!r})" in rendered
    assert "pgettext(u'Staff notice', u'Dismiss')" in rendered


@pytest.mark.parametrize(
    ("level", "label", "role", "tone"),
    [
        (constants.INFO, "TEST INFO", "status", "info"),
        (constants.DEBUG, "TEST INFO", "status", "neutral"),
        (constants.SUCCESS, "TEST DONE", "status", "success"),
        (constants.WARNING, "Warning", "alert", "warning"),
        (constants.ERROR, "TEST ERROR", "alert", "danger"),
    ],
)
def test_translated_flash_keeps_severity_and_escapes_body(notice_catalog, level, label, role, tone):
    with translation.override("fr"):
        notice = render_to_string(
            "includes/messages.html", {"messages": [Message(level, "Note 50% & <example>")]}
        )
    assert f'role="{role}"' in notice and f'data-tone="{tone}"' in notice
    assert f"{label}</span>" in notice
    assert 'aria-label="TEST &quot;CLOSE&quot;"' in notice
    assert "Note 50% &amp; &lt;example&gt;" in notice


def test_contact_choices_preserve_model_codes_and_english_audit_labels(notice_catalog):
    form = NotificationForm()
    choices = form.fields["means"].choices
    assert choices[1:] == RecipientNotification.Means.choices
    with translation.override("fr"):
        assert [code for code, _ in choices[1:]] == RecipientNotification.Means.values
        assert dict(choices)["letter"] == "TEST LETTER"
        assert RecipientNotification.Means.LETTER.label == "Letter"
        assert form.fields["note"].label == "TEST CONTACT NOTE"
        assert form.fields["notified_on"].label == "Date notified"
    assert choices[1:] == RecipientNotification.Means.choices
