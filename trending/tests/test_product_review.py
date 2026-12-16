"""Data for the periodic product review of a material: what it reads from the record, the
statistics by test, the package and its audit event, and who may see and export it."""

import csv
import hashlib
import io
import json
import zipfile
from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from catalog import services as catalog
from core.models import AuditEvent
from quality import services as quality
from quality.models import Lot
from trending import review
from trending.tests.conftest import PIN, reviewed_lot
from trending.tests.test_services import approved, chart_of, computed

pytestmark = pytest.mark.django_db(transaction=True)

URL = reverse("trending:product_review")
EXPORT = reverse("trending:product_review_export")


def period():
    return review.default_period(timezone.localdate())


def read(trend, start=None, end=None):
    default_start, default_end = period()
    return review.summarize(
        trend["people"]["auditor"], trend["material"], start or default_start, end or default_end
    )


def rows(data, key):
    return data.table(key).rows


def released(trend, test):
    lot = test.lot
    lot.refresh_from_db()
    quality.dispose_lot(
        actor=trend["people"]["approver"],
        pin=PIN,
        lot=lot,
        expected_revision=lot.revision,
        reason="Synthetic independent disposition",
    )
    lot.refresh_from_db()
    return lot


def login(client, trend, name):
    client.force_login(trend["people"][name])
    return client


def query(trend, **extra):
    start, end = period()
    return {
        "material": trend["material"].pk,
        "start": start.isoformat(),
        "end": end.isoformat(),
        **extra,
    }


# Reading -------------------------------------------------------------------------------------


def test_the_review_lists_the_lots_their_results_and_the_statistics_by_test(trend):
    tests = [reviewed_lot(trend, value) for value in ("100.1", "99.8", "100.3")]
    lot = released(trend, tests[0])
    data = read(trend)

    lots = rows(data, "lots")
    assert [row["lot"] for row in lots] == [t.lot.number for t in tests]
    first = lots[0]
    assert first["status"] == "Released" and first["decision"] == "Released"
    assert first["decided_by"] == "Synthetic Approver" and first["decided_at"]
    assert first["stage"] == "Incoming material" and first["source"]
    assert (first["tests"], first["reviewed"], first["oos"]) == (1, 1, 0)
    assert data.lot_states == {"Released": 1, "Quarantine": 2}
    assert lot.state == "released"

    results = rows(data, "results")
    assert [r["result"] for r in results] == ["100.10", "99.80", "100.30"]
    assert results[0]["reviewed_by"] == "Synthetic Reviewer"
    assert results[0]["analyst"] == "Synthetic Analyst"
    assert results[0]["acceptance"] == "90 to 110 %"
    assert results[0]["conforms"] == "Yes" and results[0]["specification"]

    (stats,) = data.by_test
    assert stats["test_code"] == "assay" and stats["stage"] == "Incoming material"
    assert (stats["results"], stats["conforming"], stats["not_conforming"]) == (3, 3, 0)
    assert (stats["minimum"], stats["maximum"]) == ("99.80", "100.30")
    # Mean and sample standard deviation, exact, rounded half-up to 2 + 2 decimals.
    assert stats["mean"] == "100.0667"
    assert stats["sd"] == "0.2517"
    assert stats["lots"] == 3


def test_statistics_are_exact_and_need_two_values_for_a_deviation():
    assert review.summarize_values([], 2) == ("", "", "", "")
    assert review.summarize_values([Decimal("5.5")], 1) == ("5.5", "5.5", "5.500", "")
    minimum, maximum, mean, sd = review.summarize_values(
        [Decimal("0.1"), Decimal("0.2"), Decimal("0.3")], None
    )
    assert (minimum, maximum, mean, sd) == ("0.1", "0.3", "0.200000", "0.100000")


def received_on(lot_ids, moment):
    """Move the lots' receipt back in time, past the guard that keeps a lot's identity."""
    from django.db import connection

    with connection.cursor() as cursor:
        cursor.execute("ALTER TABLE quality_lot DISABLE TRIGGER USER")
        try:
            Lot.objects.filter(pk__in=lot_ids).update(created_at=moment)
        finally:
            cursor.execute("ALTER TABLE quality_lot ENABLE TRIGGER USER")


def test_a_lot_counts_by_its_receipt_or_its_decision_in_the_period(trend):
    old, recent = reviewed_lot(trend, "100.0"), reviewed_lot(trend, "100.2")
    long_ago = timezone.now() - timedelta(days=800)
    received_on([old.lot_id, recent.lot_id], long_ago)
    assert rows(read(trend), "lots") == []
    released(trend, recent)  # decided today: in the review again
    assert [row["lot"] for row in rows(read(trend), "lots")] == [recent.lot.number]
    # A period that holds the receipt day finds both.
    start = timezone.localdate(long_ago)
    found = rows(read(trend, start, start + timedelta(days=1)), "lots")
    assert {row["lot"] for row in found} == {old.lot.number, recent.lot.number}


def test_a_lot_of_another_material_is_not_in_the_review(trend):
    reviewed_lot(trend, "100.0")
    other = catalog.create_material(
        actor=trend["people"]["author"],
        code="syn-other",
        name="Synthetic other substance",
        kind="raw_material",
        reason="Synthetic master data",
    )
    assert review.summarize(trend["people"]["auditor"], other, *period()).empty
    assert len(rows(read(trend), "lots")) == 1


def test_a_lot_never_assigned_is_matched_by_the_material_it_was_received_as(trend):
    from tests.receipts import on_site_receipt

    quality.receive_lot(
        actor=trend["people"]["receiver"],
        number="SYN-UNASSIGNED-1",
        material="SYN-TREND-API",  # the material's code, in another case
        rules=trend["rules"],
        reason="Synthetic receipt",
        receipt=on_site_receipt(),
    )
    quality.receive_lot(
        actor=trend["people"]["receiver"],
        number="SYN-UNASSIGNED-2",
        material="Something else",
        rules=trend["rules"],
        reason="Synthetic receipt",
        receipt=on_site_receipt(),
    )
    found = rows(read(trend), "lots")
    assert [row["lot"] for row in found] == ["SYN-UNASSIGNED-1"]
    assert found[0]["stage"] == "" and found[0]["tests"] == 0


def test_changes_list_the_versions_approved_in_the_period(trend):
    changes = rows(read(trend), "changes")
    documents = {(row["document"], row["code"], row["version"]) for row in changes}
    assert documents == {
        ("Specification", "syn-trend-spec", 1),
        ("Method", "syn-trend-assay", 1),
        ("Sampling plan", "syn-trend-plan", 1),
    }
    assert all(row["approved_by"] == "Synthetic Approver" for row in changes)
    # Before the approvals and the start of the versions, nothing changed.
    start = timezone.localdate() - timedelta(days=400)
    assert rows(read(trend, start, start + timedelta(days=30)), "changes") == []


@pytest.fixture
def charted(trend):
    from trending.tests.conftest import BASELINE

    for value in BASELINE:
        reviewed_lot(trend, value)
    chart = chart_of(trend)
    limits = approved(trend, computed(trend, chart))
    return {**trend, "chart": chart, "limits": limits}


def test_out_of_trend_alerts_reviewed_in_the_period_are_listed(charted):
    outside = reviewed_lot(charted, "103.0")
    alerts = rows(read(charted), "alerts")
    assert len(alerts) == 1
    (alert,) = alerts
    assert alert["chart"] == charted["chart"].identifier
    assert alert["record"] == outside.lot.number and alert["test"] == outside.label
    assert alert["result"] == "103.00" and alert["rules"]
    assert alert["evaluation"] == "" and alert["version"] == charted["limits"].identifier
    tomorrow = timezone.localdate() + timedelta(days=1)
    assert rows(read(charted, tomorrow, tomorrow), "alerts") == []


def test_stability_results_of_the_material_reviewed_in_the_period(people):
    from trending.tests.studies import history

    studies, config = history(people)
    data = review.summarize(people["auditor"], config["material"], *period())
    found = rows(data, "stability")
    assert found and {row["study"] for row in found} == {s.identifier for s in studies}
    assert all(row["reviewed_at"] for row in found)
    assert {row["condition"] for row in found} >= {"Long-term"}
    # Results reviewed outside the period are not listed.
    tomorrow = timezone.localdate() + timedelta(days=1)
    later = review.summarize(people["auditor"], config["material"], tomorrow, tomorrow)
    assert rows(later, "stability") == []


def test_signed_stability_reports_of_the_material_are_listed(people):
    from laboratory.tests.helpers import PIN as STAFF_PIN
    from stability import services as stability
    from trending.tests.studies import history

    studies, config = history(people)
    report = stability.write_report(
        actor=people["quality"],
        kind="interim",
        study=studies[0],
        conclusion="Synthetic: within criteria so far.",
        reason="Synthetic interim report",
    )
    data = review.summarize(people["auditor"], config["material"], *period())
    assert rows(data, "stability_reports") == []  # awaiting signature
    stability.sign_report(
        actor=people["quality2"],
        pin=STAFF_PIN,
        report=report,
        expected_revision=report.revision,
        reason="Checked against the record",
    )
    data = review.summarize(people["auditor"], config["material"], *period())
    (row,) = rows(data, "stability_reports")
    assert row["report"] == report.identifier and row["studies"] == studies[0].identifier
    assert row["conclusion"] == "Synthetic: within criteria so far."


def test_a_summary_written_on_a_version_without_the_material_is_listed(people):
    # The version in force names no material; the studies the summary holds do.
    from laboratory.tests.helpers import PIN as STAFF_PIN
    from stability import services as stability
    from stability.tests.helpers import approved_protocol
    from trending.tests.studies import history

    studies, config = history(people)
    current = approved_protocol(people, code=studies[0].protocol.code)
    assert current.specification is None and current.material is None
    summary = stability.write_report(
        actor=people["quality"],
        kind="summary",
        protocol=current,
        conclusion="Synthetic: every study within criteria.",
        reason="Synthetic summary",
    )
    assert summary.protocol == current
    stability.sign_report(
        actor=people["quality2"],
        pin=STAFF_PIN,
        report=summary,
        expected_revision=summary.revision,
        reason="Checked against the record",
    )
    data = review.summarize(people["auditor"], config["material"], *period())
    assert [row["report"] for row in rows(data, "stability_reports")] == [summary.identifier]


def test_a_rejected_lot_shows_its_grounds_and_reason(trend):
    from quality import rejection

    test = reviewed_lot(trend, "100.1")
    lot = Lot.objects.get(pk=test.lot_id)
    preview = rejection.rejection_preview(lot)
    rejection.reject_lot(
        actor=trend["people"]["approver"],
        pin=PIN,
        lot=lot,
        expected_revision=lot.revision,
        grounds="other",
        reason="Synthetic container damage",
        basis=preview.basis,
        reference="NCR-SYN-1",
    )
    (row,) = rows(read(trend), "lots")
    assert (row["status"], row["decision"]) == ("Rejected", "Rejected")
    assert row["grounds"] == "Another reason, stated below"
    assert row["decision_reason"] == "Synthetic container damage"
    assert row["reference"] == "NCR-SYN-1"


def test_the_period_runs_from_the_first_local_midnight_to_the_last(trend):
    inside, outside = reviewed_lot(trend, "100.0"), reviewed_lot(trend, "100.2")
    day = timezone.localdate() - timedelta(days=40)
    since, until = review.period_bounds(day, day)
    received_on([inside.lot_id], until - timedelta(microseconds=1))
    received_on([outside.lot_id], until)
    assert [row["lot"] for row in rows(read(trend, day, day), "lots")] == [inside.lot.number]
    received_on([outside.lot_id], since - timedelta(microseconds=1))
    assert [row["lot"] for row in rows(read(trend, day, day), "lots")] == [inside.lot.number]


def test_statistics_count_less_than_and_qualitative_results_without_averaging():
    from types import SimpleNamespace

    def result(text, value, conforms=True, kind="numeric", unit="CFU/g"):
        return (
            "Finished product",
            SimpleNamespace(
                test_code="micro" if kind == "numeric" else "identity",
                requirement={"result_type": kind, "unit": unit, "name": "Count"},
                conforms=conforms,
                lot_id=1,
                reportable_display=text,
                reportable_value=value,
            ),
            None,
        )

    rows_ = review.statistics(
        [
            result("<10", None),
            result("12; <10", None),
            result("40", Decimal("40")),
            result("Conforms", None, kind="qualitative", unit=""),
            result("Does not conform", None, conforms=False, kind="qualitative", unit=""),
        ]
    )
    counts, qualitative = sorted(rows_, key=lambda row: row["result_type"])
    assert (counts["results"], counts["less_than"], counts["values"]) == (3, 2, 1)
    assert (counts["minimum"], counts["mean"], counts["sd"]) == ("40", "40.000000", "")
    assert (qualitative["results"], qualitative["conforming"]) == (2, 1)
    assert (qualitative["not_conforming"], qualitative["values"]) == (1, 0)


def test_the_review_is_read_by_its_roles_only(trend):
    from django.core.exceptions import PermissionDenied

    start, end = period()
    for name in ("analyst", "reviewer"):
        with pytest.raises(PermissionDenied):
            review.summarize(trend["people"][name], trend["material"], start, end)


def test_a_year_from_29_february_ends_on_28_february():
    from datetime import date

    assert review.year_from(date(2028, 2, 29)) == date(2029, 2, 28)
    assert review.year_from(date(2026, 3, 1)) == date(2027, 2, 28)
    assert review.default_period(date(2028, 2, 29)) == (date(2027, 3, 1), date(2028, 2, 29))


# The package ---------------------------------------------------------------------------------


def unpack(package):
    archive = zipfile.ZipFile(io.BytesIO(package.file.read()))
    names = archive.namelist()
    folder = names[0].split("/")[0]
    return {name.split("/", 1)[1]: archive.read(name) for name in names}, folder


def test_the_package_holds_one_csv_per_table_a_readme_and_checksums(trend):
    reviewed_lot(trend, "100.1")
    start, end = period()
    package = review.export_review(
        actor=trend["people"]["auditor"],
        material_pk=trend["material"].pk,
        start=start,
        end=end,
        purpose="Annual product review 2026",
    )
    files, folder = unpack(package)
    assert folder == f"syn-trend-api-review-{start.isoformat()}-{end.isoformat()}"
    assert package.filename == f"{folder}.zip"
    expected = {table.filename for table in read(trend).tables.values()}
    assert expected <= set(files)
    assert {"README.txt", "manifest.json", "SHA256SUMS"} <= set(files)
    for line in files["SHA256SUMS"].decode().splitlines():
        digest, name = line.split("  ")
        assert hashlib.sha256(files[name]).hexdigest() == digest
    lots = files["lots.csv"]
    assert lots.startswith(b"\xef\xbb\xbf")  # a byte order mark for spreadsheets
    table = list(csv.reader(io.StringIO(lots.decode("utf-8-sig"))))
    assert table[0][0] == "Lot" and len(table) == 2
    manifest = json.loads(files["manifest.json"])
    assert manifest["schema"] == review.SCHEMA
    assert manifest["export"]["purpose"] == "Annual product review 2026"
    assert manifest["export"]["material"]["code"] == "syn-trend-api"
    assert {t["file"]: t["rows"] for t in manifest["tables"]}["lots.csv"] == 1
    readme = files["README.txt"].decode()
    assert "Complaints" in readme and "not the review" in readme
    assert "Application: OpenBGA QM LIMS " in readme and "{" not in readme

    event = AuditEvent.objects.get(action=review.EXPORT_ACTION)
    assert event.actor == trend["people"]["auditor"]
    assert event.object_type == "catalog.material"
    assert event.object_id == str(trend["material"].pk)
    assert event.reason == "Annual product review 2026"
    assert event.after["package_sha256"] == package.sha256
    assert event.after["rows"]["lots"] == 1
    assert (event.after["start"], event.after["end"]) == (start.isoformat(), end.isoformat())


def test_cells_a_spreadsheet_would_run_are_plain_text_and_numbers_stay_numbers():
    table = review.Table("t", "t.csv", "T", "", [("a", "A"), ("b", "B"), ("c", "C")])
    table.rows = [{"a": "=HYPERLINK(1)", "b": "-0.5", "c": Decimal("-2.25")}]
    text = table.csv()
    assert text.startswith("\ufeff")
    assert list(csv.reader(io.StringIO(text[1:])))[1] == ["'=HYPERLINK(1)", "-0.5", "-2.25"]


def test_an_export_without_a_purpose_or_with_a_long_period_is_refused(trend):
    start, end = period()
    with pytest.raises(review.ExportError):
        review.export_review(
            actor=trend["people"]["quality3"],
            material_pk=trend["material"].pk,
            start=start,
            end=end,
            purpose="  ",
        )
    with pytest.raises(review.ExportError):
        review.export_review(
            actor=trend["people"]["quality3"],
            material_pk=trend["material"].pk,
            start=end - timedelta(days=review.MAX_PERIOD_DAYS),
            end=end,
            purpose="Too long",
        )
    assert not AuditEvent.objects.filter(action=review.EXPORT_ACTION).exists()


@pytest.mark.parametrize("role", ["analyst", "reviewer"])
def test_only_quality_auditors_and_administrators_export(trend, role):
    from django.core.exceptions import PermissionDenied

    start, end = period()
    with pytest.raises(PermissionDenied):
        review.export_review(
            actor=trend["people"][role],
            material_pk=trend["material"].pk,
            start=start,
            end=end,
            purpose="Not allowed",
        )
    assert not AuditEvent.objects.filter(action=review.EXPORT_ACTION).exists()


# Pages ---------------------------------------------------------------------------------------


@pytest.mark.parametrize("role", ["author", "auditor", "admin"])
def test_quality_auditors_and_administrators_see_the_review(client, trend, role):
    reviewed_lot(trend, "100.1")
    login(client, trend, role)
    response = client.get(URL, query(trend))
    assert response.status_code == 200
    body = response.content.decode()
    assert "Results by test" in body and "lots.csv" in body
    assert reverse("trending:product_review_export") in body
    assert "Kept in the quality system" in body


@pytest.mark.parametrize("role", ["analyst", "reviewer"])
def test_other_roles_are_refused_and_do_not_see_the_tab(client, trend, role):
    login(client, trend, role)
    assert client.get(URL, query(trend)).status_code == 403
    assert client.get(EXPORT, query(trend)).status_code == 403
    assert (
        client.post(
            EXPORT + "?" + "&".join(f"{k}={v}" for k, v in query(trend).items()), {"purpose": "x"}
        ).status_code
        == 403
    )
    page = client.get(reverse("trending:chart_list"))
    assert page.status_code == 200 and URL not in page.content.decode()


def test_the_tab_shows_for_quality(client, trend):
    login(client, trend, "author")
    assert URL in client.get(reverse("trending:chart_list")).content.decode()
    assert URL in client.get(reverse("trending:evaluation_list")).content.decode()


def test_the_page_asks_for_a_material_and_checks_the_period(client, trend):
    login(client, trend, "author")
    body = client.get(URL).content.decode()
    assert "Choose a material" in body
    start, end = period()
    assert start.isoformat() in body and end.isoformat() in body
    too_long = query(trend, start=(timezone.localdate() - timedelta(days=2000)).isoformat())
    body = client.get(URL, too_long).content.decode()
    assert "The data cannot be shown" in body and "at most 1,096 days" in body
    backwards = query(trend, start="2026-06-01", end="2026-05-01")
    assert "The period ends before it starts" in client.get(URL, backwards).content.decode()


@pytest.mark.parametrize("role", ["auditor", "admin"])
def test_the_export_page_downloads_the_package_and_records_it(client, trend, role):
    reviewed_lot(trend, "100.1")
    login(client, trend, role)
    params = query(trend)
    address = EXPORT + "?" + "&".join(f"{k}={v}" for k, v in params.items())
    page = client.get(address)
    assert page.status_code == 200 and "Download the data" in page.content.decode()
    refused = client.post(address, {"purpose": ""})
    assert refused.status_code == 422
    assert not AuditEvent.objects.filter(action=review.EXPORT_ACTION).exists()
    response = client.post(address, {"purpose": "Annual product review 2026"})
    assert response.status_code == 200
    assert response["Content-Type"] == "application/zip"
    assert "syn-trend-api-review-" in response["Content-Disposition"]
    data = b"".join(response.streaming_content)
    event = AuditEvent.objects.get(action=review.EXPORT_ACTION)
    assert event.after["package_sha256"] == hashlib.sha256(data).hexdigest()


def test_an_empty_review_offers_no_export(client, trend):
    login(client, trend, "author")
    body = client.get(URL, query(trend)).content.decode()
    assert "Nothing was recorded for this material in the period" not in body  # versions exist
    tomorrow = (timezone.localdate() + timedelta(days=1)).isoformat()
    body = client.get(URL, query(trend, start=tomorrow, end=tomorrow)).content.decode()
    assert "Nothing was recorded for this material in the period" in body
    assert EXPORT not in body


def test_the_export_page_without_a_material_returns_to_the_review(client, trend):
    login(client, trend, "author")
    response = client.get(EXPORT)
    assert response.status_code == 302 and response["Location"].startswith(URL)


def test_investigations_and_impact_assessments_list_their_nonconformance(trend):
    from analytical import services as analytical
    from impact import services as impact
    from nonconformances.services import Reference

    failing = reviewed_lot(trend, "50.0")  # out of specification: an investigation opens
    investigation = failing.triggered_investigation
    analytical.record_nonconformance(
        actor=trend["people"]["reviewer"],
        investigation=investigation,
        expected_revision=investigation.revision,
        entered=Reference("Synthetic QMS", "NC-SYN-0200", "https://qms.example.invalid/nc/200"),
    )
    assessment = impact.start(
        actor=trend["people"]["author"],
        cause="other",
        title="Synthetic mislabelled diluent",
        description="Synthetic: found at the weekly check.",
        found_on=timezone.localdate(),
        period_from=timezone.localdate(),
        period_until=timezone.localdate(),
        nonconformance=Reference("Synthetic QMS", "NC-SYN-0201"),
    )
    impact.add_record(
        actor=trend["people"]["author"],
        assessment=assessment,
        expected_revision=assessment.revision,
        kind="lot",
        identifier=failing.lot.number,
        reason="Synthetic: the diluent was used for this lot",
    )
    data = read(trend)
    (row,) = rows(data, "investigations")
    assert (row["nonconformance"], row["nonconformance_link"], row["no_nonconformance"]) == (
        "Synthetic QMS · NC-SYN-0200",
        "https://qms.example.invalid/nc/200",
        "",
    )
    (row,) = rows(data, "impact")
    assert row["nonconformance"] == "Synthetic QMS · NC-SYN-0201"
    assert "nonconformance" in data.table("impact").csv().splitlines()[0].lower()


def test_investigations_and_impact_assessments_list_their_lab_ops_nonconformance(
    trend, settings, monkeypatch
):
    """A nonconformance requested in Lab Ops has no reference entered by hand: the review reads
    the request, and what the signed conclusion kept of it."""
    from analytical import services as analytical
    from impact import services as impact
    from nonconformances import handoff
    from tests.lab_ops import SYSTEM, connect

    lab = connect(settings, monkeypatch)
    people = trend["people"]
    failing = reviewed_lot(trend, "50.0")  # out of specification: an investigation opens
    investigation = failing.triggered_investigation

    def listed(key):
        (row,) = rows(read(trend), key)
        return row["nonconformance"], row["nonconformance_link"], row["no_nonconformance"]

    assert listed("investigations") == ("", "", "")
    handoff.request_from_record(
        actor=people["reviewer"],
        subject=investigation,
        expected_revision=investigation.revision,
        severity="major",
    )
    assert listed("investigations") == (f"{SYSTEM} · waiting for delivery", "", "")

    # Delivered while the investigation is open, then kept by its signed conclusion.
    assert handoff.deliver_waiting() == 1
    delivered = (f"{SYSTEM} · NC-000125", lab.link("NC-000125"), "")
    assert listed("investigations") == delivered
    analytical.add_entry(
        actor=people["analyst"],
        investigation=investigation,
        kind="assessment",
        text="Synthetic: no laboratory error found",
    )
    investigation.refresh_from_db()
    closed = analytical.conclude(
        actor=people["approver"],
        pin=PIN,
        investigation=investigation,
        expected_revision=investigation.revision,
        outcome="confirmed",
        assignable_cause="",
        reason="Synthetic independent conclusion",
    )
    assert closed.nonconformance["kind"] == "reference"
    assert listed("investigations") == delivered

    # An assessment concluded while its request waits: the number arrives after the signature.
    assessment = impact.start(
        actor=people["author"],
        cause="other",
        title="Synthetic mislabelled diluent",
        description="Synthetic: found at the weekly check.",
        found_on=timezone.localdate(),
        period_from=timezone.localdate(),
        period_until=timezone.localdate(),
        lab_ops_severity="minor",
    )
    impact.add_record(
        actor=people["author"],
        assessment=assessment,
        expected_revision=assessment.revision,
        kind="lot",
        identifier=failing.lot.number,
        reason="Synthetic: the diluent was used for this lot",
    )
    assert listed("impact") == (f"{SYSTEM} · waiting for delivery", "", "")
    item = assessment.items.get()
    impact.decide(
        actor=people["author"],
        item=item,
        expected_revision=item.revision,
        decision="affected",
        rationale="Synthetic: the diluent was out of date",
        follow_up="Synthetic: retest under the nonconformance",
    )
    assessment.refresh_from_db()
    concluded = impact.conclude(
        actor=people["approver"],
        pin=PIN,
        assessment=assessment,
        expected_revision=assessment.revision,
        reason="Synthetic independent conclusion",
    )
    assert concluded.evidence["nonconformance"]["kind"] == "lab_ops_request"
    assert listed("impact") == (
        f"{SYSTEM} · waiting for delivery · kept by the signed conclusion",
        "",
        "",
    )
    assert handoff.deliver_waiting() == 1
    assert listed("impact") == (
        f"{SYSTEM} · NC-000126 · delivered after the signed conclusion",
        lab.link("NC-000126"),
        "",
    )
    assert listed("investigations") == delivered


@pytest.mark.parametrize(
    ("state", "kept", "text"),
    [
        ("stopped", {}, "delivery stopped"),
        (
            "stopped",
            {"kind": "lab_ops_request"},
            "delivery stopped · kept by the signed conclusion",
        ),
        ("cancelled", {}, "request cancelled"),
        ("cancelled", {"kind": "not_needed", "reason": "Synthetic"}, None),
    ],
)
def test_a_lab_ops_request_that_stopped_or_was_cancelled_is_stated_as_such(state, kept, text):
    from nonconformances.models import LabOpsRequest
    from nonconformances.services import stated

    item = LabOpsRequest(
        next_attempt_at=None, cancelled_at=timezone.now() if state == "cancelled" else None
    )
    assert item.state == state
    expected = {"text": f"OpenBGA Lab Ops · {text}" if text else "", "link": ""}
    assert stated(None, item, kept) == expected
    assert stated(None, None, kept) == {"text": "", "link": ""}
