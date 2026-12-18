"""Only fixed document headings are extracted. Review catalogs cannot change issued content."""

import hashlib

import pytest
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import translation
from django.utils.translation import templatize, trans_real

from reporting import lot_record
from reporting.tests.test_certificate_pdf import certificate, foundation_full, native_full
from reporting.tests.test_services import issue
from scripts import shell_messages

CERTIFICATE = "reporting/templates/reporting/_certificate.html"
LOT_RECORD = "reporting/templates/reporting/pdf/lot_record.html"
HEADINGS = {
    CERTIFICATE: (
        "Certificate heading",
        (
            "Certificate of analysis",
            "Material and lot",
            "Decision",
            "Applied rules, specification and methods",
            "Results",
            "Conformity with each specification",
            "Holds and corrections",
            "Remarks",
            "Electronic signatures",
        ),
    ),
    LOT_RECORD: (
        "Lot record heading",
        (
            "How to read this record",
            "Contents",
            "Configuration the records name",
            "Audit trail",
            "Audit trail reviews",
            "Files",
            "Checks",
        ),
    ),
}


def test_only_contextual_literal_headings_enter_the_document_catalog():
    assert set(shell_messages.DOCUMENT_SOURCES) == set(HEADINGS)
    assert set(shell_messages.SOURCES).isdisjoint(HEADINGS)
    for name, (context, labels) in HEADINGS.items():
        source = (shell_messages.ROOT / name).read_text()
        messages = templatize(source)
        assert messages.count("gettext(") == len(labels)
        for label in labels:
            assert f"pgettext(u{context!r}, u{label!r})" in messages
            assert f'{{% translate "{label}" noop context "{context}" %}}' in source


@pytest.fixture
def review_language(monkeypatch):
    """A populated catalog and a missing message, both under Django's real language override."""
    catalog = trans_real.DjangoTranslation("ar")
    for context, labels in HEADINGS.values():
        for label in labels:
            if label != "Checks":
                catalog._catalog[f"{context}\x04{label}"] = f"TEST {label}"
    monkeypatch.setitem(trans_real._translations, "ar", catalog)
    with translation.override("ar"):
        assert translation.pgettext("Certificate heading", "Results") == "TEST Results"
        assert translation.pgettext("Lot record heading", "Files") == "TEST Files"
        assert translation.pgettext("Lot record heading", "Checks") == "Checks"
    # Freeze the embedded font subsets' build timestamp for byte comparisons in this test only.
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "1767225600")
    return "ar"


@pytest.mark.parametrize("payload", [native_full, foundation_full])
def test_certificate_preview_detail_and_pdf_ignore_the_review_catalog(payload, review_language):
    snapshot = payload()
    preview = {key: value for key, value in snapshot.items() if key != "report"}

    def copies():
        return (
            render_to_string("reporting/_certificate.html", {"snapshot": preview}),
            render_to_string("reporting/_certificate.html", {"snapshot": snapshot}),
            render_to_string("reporting/pdf/certificate.html", {"snapshot": snapshot}),
            certificate(snapshot),
        )

    original = copies()
    assert "Certificate of analysis · preview" in original[0]
    assert snapshot["report"]["remarks"].splitlines()[0] in original[1]
    assert '<html lang="en">' in original[2]
    with translation.override(review_language):
        assert copies() == original


def test_printed_record_ignores_the_review_catalog(review_language):
    context = {
        "meta": {
            "id": "SYN-EXPORT-01",
            "lot": {"number": "SYN-LOT-01", "material": "Synthetic material"},
            "exported_at": "2026-11-12T12:00:00Z",
            "exported_by": {"name": "Synthetic Staff", "username": "synthetic"},
            "purpose": "Synthetic document review",
        },
        "exported": "2026-11-12 12:00:00 UTC",
        "referenced_parts": [{"title": "Synthetic configuration", "records": []}],
    }
    html = render_to_string("reporting/pdf/lot_record.html", context)
    assert "<h1>Record of lot SYN-LOT-01</h1>" in html
    assert "<h2>Configuration: Synthetic configuration</h2>" in html
    pdf = lot_record.render_record_pdf(context)
    with translation.override(review_language):
        assert render_to_string("reporting/pdf/lot_record.html", context) == html
        assert lot_record.render_record_pdf(context) == pdf


@pytest.mark.django_db(transaction=True)
def test_a_review_catalog_cannot_change_the_downloaded_version(
    people, lot, client, review_language, approved_issuer
):
    report = issue(people, lot)
    version = report.versions.get()
    client.force_login(people["auditor"])
    with translation.override(review_language):
        for route, original, digest in (
            ("reporting:pdf", version.pdf, version.pdf_sha256),
            ("reporting:data", version.data, version.data_sha256),
        ):
            response = client.get(reverse(route, args=[report.pk, version.number]))
            assert response.status_code == 200
            assert response.content == bytes(original)
            assert hashlib.sha256(response.content).hexdigest() == digest
