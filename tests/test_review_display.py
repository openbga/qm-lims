"""Read-only date and count formats across supplier records and product review."""

import hashlib
import io
import json
import zipfile
from datetime import date
from urllib.parse import urlencode

import pytest
from django.test import override_settings
from django.urls import reverse
from django.utils import dateformat, timezone

from core.models import AuditEvent
from quality import certificates, reliance
from tests.test_lot_record_export import export, section, unpack
from tests.test_supplier_certificates import certify, correct, stated
from tests.test_supplier_reliance import (
    accept,
    build_reliance_world,
    propose,
    qualify,
)
from trending import review
from trending.tests.conftest import make_trend, reviewed_lot

pytestmark = pytest.mark.django_db(transaction=True)


def test_supplier_issue_day_matches_on_both_pages_but_evidence_keeps_iso(client, django_user_model):
    world = build_reliance_world(django_user_model)
    qualify(world)
    dated = date(2024, 2, 29)
    result = [stated("assay", "99.60", method="SYN-1234", limits="98.0 - 102.0 %")]
    original = certify(world, result, issued_on=date(2024, 2, 28))
    current = correct(world, original, result, issued_on=dated)
    lot = reverse("quality:lot_detail", args=[world["lot"].pk])
    record = reverse("quality:certificate_detail", args=[current.pk])
    client.force_login(world["people"]["analyst2"])
    with override_settings(DISPLAY_DATE_FORMAT="iso"):
        for url in (lot, record):
            assert b'<time datetime="2024-02-29">2024-02-29</time>' in client.get(url).content

    with override_settings(
        DISPLAY_DATE_FORMAT="month-day-year", DISPLAY_NUMBER_FORMAT="grouped-comma"
    ):
        entry = client.get(reverse("quality:certificate_correct", args=[current.pk]))
        assert b'value="2024-02-29"' in entry.content
        old = reverse("quality:certificate_detail", args=[original.pk])
        detail = client.get(old, follow=True)
        assert detail.redirect_chain == [(record, 302)]
        assert detail.context["history"][-1]["changes"] == [
            ("Date of the certificate", "2024-02-28", "2024-02-29")
        ]
        assert AuditEvent.objects.get(action="supplier_certificate.corrected").after == (
            certificates.certificate_content(current)
        )
        proposal = propose(world, current)
        client.force_login(world["people"]["reviewer"])
        sign = client.get(reverse("quality:acceptance_accept", args=[proposal.pk]))
        assert b"COA-SYN-0001 dated 2024-02-29" in sign.content
        signed = accept(world, proposal)
        for response in (detail, client.get(lot), client.get(record)):
            assert b'<time datetime="2024-02-29">Feb 29, 2024</time>' in response.content
        assert b"99.60" in detail.content
        evidence = reliance.acceptance_signature(signed).content["evidence"]
        assert (
            evidence == proposal.evidence and evidence["certificate"]["issued_on"] == "2024-02-29"
        )
        _, _, members = unpack(export(world))
        exported = json.loads(members["record.json"])
        rows = section(exported, "supplier_certificates")["records"]
        assert {row["fields"]["issued_on"] for row in rows} == {"2024-02-28", "2024-02-29"}
        assert all(check["outcome"] == "intact" for check in exported["checks"])


@pytest.mark.parametrize(
    ("dates", "pattern", "numbers", "separator"),
    [
        ("iso", "Y-m-d", "plain", ""),
        ("day-month-year", "j M Y", "grouped-point", ","),
        ("month-day-year", "M j, Y", "grouped-comma", "."),
    ],
)
def test_review_and_export_show_the_same_period_and_counts(
    client, django_user_model, monkeypatch, settings, dates, pattern, numbers, separator
):
    trend = make_trend(django_user_model)
    reviewed_lot(trend, "100.1")
    actor, material = trend["people"]["auditor"], trend["material"]
    start, end = review.default_period(timezone.localdate())
    data = review.summarize(actor, material, start, end)
    # Exercise four-digit aggregates on real review rows without signing thousands of lots.
    data.table("lots").rows *= 1234
    data.lot_states = {"Quarantine": 1234}
    data.by_test[0].update(results=2345, less_than=1023, not_conforming=1002)
    original_csv = data.table("by_test").csv()
    monkeypatch.setattr(review, "summarize", lambda *args: data)

    settings.DISPLAY_DATE_FORMAT, settings.DISPLAY_NUMBER_FORMAT = dates, numbers
    client.force_login(actor)
    query = {"material": material.pk, "start": start.isoformat(), "end": end.isoformat()}
    export_url = reverse("trending:product_review_export") + "?" + urlencode(query)
    page = client.get(reverse("trending:product_review"), query)
    assert page.context["export_url"] == export_url
    html = page.content.decode()
    for day in (start, end):
        assert f'value="{day}"' in html
    confirmation = client.get(export_url)
    assert confirmation.context["back_url"].endswith("?" + urlencode(query))
    refused = client.post(export_url, {"purpose": ""})
    assert refused.status_code == 422
    for response in (page, confirmation, refused):
        body = response.content.decode()
        for day in (start, end):
            assert f'<time datetime="{day}">{dateformat.format(day, pattern)}</time>' in body
        assert body.count(f">1{separator}234<") == (3 if response is page else 2)
    assert f">2{separator}345<" in html and f">1{separator}023 less than a value" in html
    assert f">1{separator}002</span>" in html and 'data-tone="danger"' in html
    assert ">100.10<" in html and ">100.1000<" in html and "90 to 110 %" in html
    assert data.table("by_test").csv() == original_csv
    assert not AuditEvent.objects.filter(action=review.EXPORT_ACTION).exists()


@override_settings(DISPLAY_DATE_FORMAT="day-month-year", DISPLAY_NUMBER_FORMAT="grouped-comma")
def test_download_and_audit_keep_the_canonical_period_counts_and_values(client, django_user_model):
    trend = make_trend(django_user_model)
    reviewed_lot(trend, "100.1")
    actor, material = trend["people"]["author"], trend["material"]
    start, end = review.default_period(timezone.localdate())
    with override_settings(DISPLAY_DATE_FORMAT="iso", DISPLAY_NUMBER_FORMAT="plain"):
        data = review.summarize(actor, material, start, end)
        expected = {table.filename: table.csv().encode() for table in data.tables.values()}
    client.force_login(actor)
    query = {"material": material.pk, "start": start.isoformat(), "end": end.isoformat()}
    page = client.get(reverse("trending:product_review"), query)
    response = client.post(page.context["export_url"], {"purpose": "Synthetic display check"})
    package = b"".join(response.streaming_content)
    folder = f"{material.code}-review-{start}-{end}"
    assert f"{folder}.zip" in response["Content-Disposition"]
    with zipfile.ZipFile(io.BytesIO(package)) as archive:
        for name, original in expected.items():
            assert archive.read(f"{folder}/{name}") == original
        manifest = json.loads(archive.read(f"{folder}/manifest.json"))
    event = AuditEvent.objects.get(action=review.EXPORT_ACTION).after
    for key in ("start", "end"):
        assert event[key] == manifest["export"]["period"][key] == query[key]
    assert event["rows"] == {key: table.count for key, table in data.tables.items()}
    assert event["package_sha256"] == hashlib.sha256(package).hexdigest()
