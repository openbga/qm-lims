"""Stability reports and protocol summaries: what a report freezes when written, the independent
signature, withdrawal, the summary review interval and the database guards (synthetic data only,
PostgreSQL)."""

from datetime import timedelta
from types import SimpleNamespace

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError, connection, transaction
from django.utils import timezone

from core.models import AuditEvent, ElectronicSignature, PINCredential
from stability import reports, services
from stability.models import StabilityReport, StabilityReportStudy, Study, SummarySchedule

from .helpers import (
    PIN,
    accept,
    approved_protocol,
    assign,
    lot_of,
    pulled,
    reviewed,
    specified_study,
    started_study,
)

pytestmark = pytest.mark.django_db(transaction=True)
KIND = StabilityReport.Kind
STATE = StabilityReport.State


def write(people, *, kind=KIND.INTERIM, actor="quality", study=None, protocol=None, **values):
    return services.write_report(
        actor=people[actor],
        kind=kind,
        study=study,
        protocol=protocol,
        conclusion=values.get(
            "conclusion", "The results remain within their criteria at the stored conditions."
        ),
        reason=values.get("reason", "Synthetic interim report"),
    )


def sign(people, report, *, actor="quality2", pin=PIN, expected_revision=None):
    report.refresh_from_db()
    return services.sign_report(
        actor=people[actor],
        pin=pin,
        report=report,
        expected_revision=expected_revision or report.revision,
        reason="Report checked against the record",
    )


def pulled_and_tested(people, study, interval, value="100.2"):
    """Pull, test, review and accept one time point; returns the test."""
    pull = pulled(people, study, interval)
    (test,) = assign(people, pull)
    reviewed(people, test, value)
    accept(people, pull)
    return test


def test_an_interim_report_freezes_the_reviewed_results_and_what_is_still_pending(people):
    study, _ = specified_study(people)
    first = pulled_and_tested(people, study, 30)
    pull = pulled(people, study, 100)
    assign(people, pull)  # assigned, not yet reviewed

    report = write(people, study=study)

    assert report.state == STATE.AWAITING and report.revision == 1
    assert report.protocol == study.protocol and report.protocol_code == study.protocol.code
    assert report.previous is None
    assert report.content_hash == reports.digest(report.content)
    (block,) = report.content["studies"]
    assert block["study"] == study.identifier and block["lot"] == study.lot.number
    assert block["protocol"]["version"] == study.protocol.version
    assert block["container_closure"] == study.container_closure
    (result,) = block["results"]
    assert result["timepoint"] == first.pull.timepoint.label
    assert result["criterion"] == first.spec.acceptance
    assert result["outcome"] == "conforms"
    assert result["values"] == [{"test": first.pk, "reported": "100.2 %", "conforms": True}]
    pending = {
        (item["interval_days"] if "interval_days" in item else None, item["reason"])
        for item in block["pending"]
    }
    assert {reason for _, reason in pending} == {"Not yet reviewed", "Not pulled yet"}
    assert list(
        StabilityReportStudy.objects.filter(report=report).values_list("study", flat=True)
    ) == [study.pk]
    event = AuditEvent.objects.get(action="stability_report.written", object_id=str(report.pk))
    assert event.actor == people["quality"] and event.reason == "Synthetic interim report"


def test_a_second_quality_person_signs_and_a_result_reviewed_later_leaves_it_unchanged(people):
    study, _ = specified_study(people)
    pulled_and_tested(people, study, 30)
    report = write(people, study=study)

    with pytest.raises(PermissionDenied):
        sign(people, report, actor="quality")
    assert services.report_denial(people["quality"], report)
    signed = sign(people, report)
    assert signed.state == STATE.SIGNED and signed.signed_at is not None
    signature = ElectronicSignature.objects.get(
        object_type="stability.stabilityreport", object_id=str(report.pk)
    )
    assert signature.signer == people["quality2"] and signature.meaning == "approved"

    frozen, digest = signed.content, signed.content_hash
    pulled_and_tested(people, study, 100, "99.8")
    signed.refresh_from_db()
    assert signed.content == frozen and signed.content_hash == digest
    assert len(signed.content["studies"][0]["results"]) == 1

    later = write(people, study=study, reason="Next interim report")
    assert later.previous == signed
    assert len(later.content["studies"][0]["results"]) == 2


def test_nobody_who_produced_data_of_a_reported_result_signs_it(people):
    from stability.report_views import reports_to_sign

    study, _ = specified_study(people)
    pulled_and_tested(people, study, 30)  # analyst2 records and submits the result
    report = write(people, study=study)
    people["analyst2"].groups.add(Group.objects.get_or_create(name="quality")[0])

    assert services.report_denial(people["analyst2"], report) == services.REPORT_DATA_AUTHOR
    assert report not in reports_to_sign(people["analyst2"])
    with pytest.raises(PermissionDenied, match="produced data"):
        sign(people, report, actor="analyst2")
    report.refresh_from_db()
    assert report.state == STATE.AWAITING
    # Reviewing the result (reviewer2) or accepting the pull (reviewer) is not authorship.
    for name in ("reviewer", "reviewer2"):
        people[name].groups.add(Group.objects.get_or_create(name="quality")[0])
        assert services.report_denial(people[name], report) == ""
        assert report in reports_to_sign(people[name])
    assert sign(people, report, actor="reviewer").state == STATE.SIGNED


def test_data_of_a_failure_with_no_reviewed_value_counts_too(people, monkeypatch):
    from stability.report_views import reports_to_sign

    study, _ = specified_study(people)
    test = pulled_and_tested(people, study, 30)
    report = write(people, study=study)
    # A failure confirmed without a reviewed result is frozen with no values: the tests of its
    # time point and test code are still the report's data.
    content = report.content
    for result in content["studies"][0]["results"]:
        result["values"] = []
    monkeypatch.setattr(report, "content", content)
    people["analyst2"].groups.add(Group.objects.get_or_create(name="quality")[0])
    assert people["analyst2"].pk in services.report_data_authors(report)
    assert (test.pull_id, test.test_code) in services.report_result_keys(report)[0]
    assert services.report_denial(people["analyst2"], report) == services.REPORT_DATA_AUTHOR
    assert report.pk not in reports_to_sign(people["analyst2"]).values_list("pk", flat=True)


def test_an_author_holding_another_role_still_cannot_sign(people):
    study, _ = specified_study(people)
    report = write(people, study=study)
    people["quality"].groups.add(Group.objects.get_or_create(name="reviewer")[0])
    with pytest.raises(PermissionDenied, match="You wrote this report"):
        sign(people, report, actor="quality")
    report.refresh_from_db()
    assert report.state == STATE.AWAITING


def test_a_wrong_pin_counts_even_when_the_signer_is_refused(people):
    study, _ = specified_study(people)
    report = write(people, study=study)
    with pytest.raises((PermissionDenied, ValidationError)):
        sign(people, report, actor="quality", pin="000000")
    assert PINCredential.objects.get(user=people["quality"]).failures == 1
    with pytest.raises((PermissionDenied, ValidationError)):
        sign(people, report, actor="quality2", pin="000000")
    assert PINCredential.objects.get(user=people["quality2"]).failures == 1
    report.refresh_from_db()
    assert report.state == STATE.AWAITING


def test_withdrawing_needs_quality_and_the_current_revision(people):
    study, _ = specified_study(people)
    report = write(people, study=study)
    for name in ("analyst", "reviewer", "auditor", "admin"):
        with pytest.raises(PermissionDenied):
            services.withdraw_report(
                actor=people[name], report=report, expected_revision=1, reason="Wrong study"
            )
    with pytest.raises(ValidationError, match="changed since you opened it"):
        services.withdraw_report(
            actor=people["quality2"], report=report, expected_revision=2, reason="Wrong study"
        )
    report.refresh_from_db()
    assert report.state == STATE.AWAITING and report.revision == 1
    assert not AuditEvent.objects.filter(action="stability_report.withdrawn").exists()


def test_writing_and_signing_need_the_quality_role(people):
    study, _ = specified_study(people)
    for name in ("analyst", "reviewer", "auditor", "admin"):
        with pytest.raises(PermissionDenied):
            write(people, study=study, actor=name)
    report = write(people, study=study)
    for name in ("analyst", "reviewer"):
        with pytest.raises(PermissionDenied):
            sign(people, report, actor=name)
    report.refresh_from_db()
    assert report.state == STATE.AWAITING


def test_a_wrong_pin_is_recorded_and_a_stale_revision_is_refused(people):
    study, _ = specified_study(people)
    report = write(people, study=study)
    with pytest.raises((PermissionDenied, ValidationError)):
        sign(people, report, pin="000000")
    assert AuditEvent.objects.filter(action="signature.denied", actor=people["quality2"]).exists()
    with pytest.raises(ValidationError):
        sign(people, report, expected_revision=report.revision + 1)
    report.refresh_from_db()
    assert report.state == STATE.AWAITING and report.revision == 1
    assert not ElectronicSignature.objects.filter(
        object_type="stability.stabilityreport", object_id=str(report.pk)
    ).exists()


def test_one_report_awaits_signature_per_study_and_withdrawing_frees_it(people):
    study, _ = specified_study(people)
    report = write(people, study=study)
    with pytest.raises(ValidationError, match="awaits signature"):
        write(people, study=study, actor="quality2")
    with pytest.raises(ValidationError, match="A reason is required"):
        services.withdraw_report(
            actor=people["quality2"], report=report, expected_revision=1, reason=" "
        )
    withdrawn = services.withdraw_report(
        actor=people["quality2"], report=report, expected_revision=1, reason="Wrong study"
    )
    assert withdrawn.state == STATE.WITHDRAWN and withdrawn.revision == 2
    assert AuditEvent.objects.filter(action="stability_report.withdrawn").exists()
    with pytest.raises(ValidationError):
        sign(people, withdrawn)
    with pytest.raises(ValidationError):
        services.withdraw_report(
            actor=people["quality"], report=withdrawn, expected_revision=2, reason="Again"
        )
    assert write(people, study=study, actor="quality2").previous is None


def test_a_final_report_is_of_a_closed_study_and_says_how_it_closed(people):
    study, _ = specified_study(people)
    pulled_and_tested(people, study, 30)
    with pytest.raises(ValidationError, match="closed study"):
        write(people, study=study, kind=KIND.FINAL)
    study.refresh_from_db()
    services.close_study(
        actor=people["quality"],
        pin=PIN,
        study=study,
        expected_revision=study.revision,
        outcome=Study.State.TERMINATED,
        reason="Product discontinued (synthetic)",
    )
    study.refresh_from_db()
    with pytest.raises(ValidationError, match="final report"):
        write(people, study=study, kind=KIND.INTERIM)
    report = write(people, study=study, kind=KIND.FINAL, actor="quality2")
    block = report.content["studies"][0]
    assert block["state"] == "terminated"
    assert block["closing_reason"] == "Product discontinued (synthetic)"


def test_a_failing_result_is_reported_with_its_investigation(people):
    study, _ = specified_study(people)
    pull = pulled(people, study, 30)
    (test,) = assign(people, pull)
    _, investigation = reviewed(people, test, "90.0")
    assert investigation is not None

    report = write(people, study=study)
    block = report.content["studies"][0]
    (item,) = block["investigations"]
    assert item["label"] == investigation.label and item["test"] == test.pk
    # Reviewed but not decided while the investigation is open: the value is reported, with no
    # outcome, and the time point stays pending under the investigation.
    (result,) = block["results"]
    assert result["outcome"] == "" and result["values"][0]["reported"] == "90.0 %"
    assert result["values"][0]["conforms"] is False
    assert result["note"] == f"Under investigation: {investigation.label}"
    pending = [item for item in block["pending"] if item["test_code"] == "assay"]
    assert pending[0]["reason"] == f"Under investigation: {investigation.label}"


def test_a_reviewed_pull_not_yet_accepted_is_pending_acceptance(people):
    study, _ = specified_study(people)
    pull = pulled(people, study, 30)
    (test,) = assign(people, pull)
    reviewed(people, test, "100.1")
    block = write(people, study=study).content["studies"][0]
    assert [r["outcome"] for r in block["results"]] == ["conforms"]
    reasons = [item["reason"] for item in block["pending"] if item["timepoint"] == "30 days"]
    assert reasons == ["Awaiting acceptance"]


def test_a_summary_holds_every_study_of_the_protocol_and_follows_the_previous_one(people):
    study, config = specified_study(people)
    second = started_study(
        people,
        protocol=study.protocol,
        lot=lot_of(people, config["material"], "SYN-STB-LOT-2"),
        identifier="STB-T-002",
    )
    with pytest.raises(ValidationError, match="approved protocol"):
        write(people, kind=KIND.SUMMARY)
    # A summary written from an earlier version is of the version in force.
    current = approved_protocol(
        people,
        code=study.protocol.code,
        specification=config["specification"],
        test_codes=("assay",),
    )
    assert current.version == 2
    summary = write(people, kind=KIND.SUMMARY, protocol=study.protocol)
    assert summary.protocol == current and summary.content["protocol"]["version"] == 2
    assert summary.study is None and summary.protocol_code == study.protocol.code
    assert [block["study"] for block in summary.content["studies"]] == [
        study.identifier,
        second.identifier,
    ]
    assert set(summary.study_links.values_list("study", flat=True)) == {study.pk, second.pk}
    with pytest.raises(ValidationError, match="awaits signature"):
        write(people, kind=KIND.SUMMARY, protocol=study.protocol, actor="quality2")
    sign(people, summary)
    assert write(people, kind=KIND.SUMMARY, protocol=study.protocol).previous == summary


def test_no_summary_is_due_until_quality_sets_an_interval(people):
    from planning.reminders import reminders

    study, _ = specified_study(people)
    protocol = study.protocol
    today = timezone.localdate()
    assert reports.summary_due(protocol.code) is None
    assert not [r for r in reminders(today, 90) if r.kind == "stability_summary"]

    for name in ("analyst", "reviewer", "auditor", "admin"):
        with pytest.raises(PermissionDenied):
            services.set_summary_interval(
                actor=people[name], protocol=protocol, interval_months=12, reason="Yearly"
            )
    services.set_summary_interval(
        actor=people["quality"], protocol=protocol, interval_months=12, reason="Yearly review"
    )
    assert AuditEvent.objects.filter(action="stability_summary.interval_set").exists()
    with pytest.raises(ValidationError, match="already"):
        services.set_summary_interval(
            actor=people["quality"], protocol=protocol, interval_months=12, reason="Again"
        )
    assert reports.summary_due(protocol.code) == today
    (due,) = [r for r in reminders(today, 0) if r.kind == "stability_summary"]
    assert due.on == today and protocol.code in due.label

    summary = write(people, kind=KIND.SUMMARY, protocol=protocol)
    (due,) = [r for r in reminders(today, 0) if r.kind == "stability_summary"]
    # Still due until signed: the status keeps how due it is and names the summary.
    assert due.status == f"Due today · {summary.identifier} awaits signature"
    assert due.tone != "neutral"
    sign(people, summary)
    summary.refresh_from_db()
    expected = reports.summary_due(protocol.code)
    assert expected > today + timedelta(days=360)
    assert not [r for r in reminders(today, 90) if r.kind == "stability_summary"]

    services.set_summary_interval(
        actor=people["quality2"], protocol=protocol, interval_months=None, reason="Stop reviews"
    )
    assert reports.summary_due(protocol.code) is None


def test_changing_the_interval_does_not_put_off_the_first_summary(people):
    study, _ = specified_study(people)
    code = study.protocol.code
    started = timezone.now() - timedelta(days=40)
    with connection.cursor() as cursor:  # an interval set 40 days ago (inserts are allowed)
        cursor.execute(
            "INSERT INTO stability_summaryschedule "
            "(protocol_code, interval_months, reason, set_by_id, set_at) "
            "VALUES (%s, 12, 'Yearly', %s, %s)",
            [code, people["quality"].pk, started],
        )
    services.set_summary_interval(
        actor=people["quality"], protocol=study.protocol, interval_months=6, reason="Half-yearly"
    )
    assert reports.summary_due(code) == timezone.localdate(started)
    services.set_summary_interval(
        actor=people["quality"], protocol=study.protocol, interval_months=None, reason="Stop"
    )
    services.set_summary_interval(
        actor=people["quality"], protocol=study.protocol, interval_months=6, reason="Restart"
    )
    assert reports.summary_due(code) == timezone.localdate()
    # A summary signed long before the restart does not make the restarted review overdue.
    old = SimpleNamespace(signed_at=timezone.now() - timedelta(days=3 * 365))
    assert reports.summary_due(code, latest=old) == timezone.localdate()


def test_only_quality_people_see_reports_to_sign(people):
    from stability.report_views import reports_to_sign

    study, _ = specified_study(people)
    report = write(people, study=study)
    assert list(reports_to_sign(people["quality2"])) == [report]
    for name in ("quality", "analyst", "reviewer", "auditor", "admin"):
        assert not reports_to_sign(people[name]).exists()


def test_the_database_keeps_reports_their_studies_and_intervals(people):
    study, config = specified_study(people)
    report = write(people, study=study)
    with pytest.raises(DatabaseError, match="fixed"), transaction.atomic():
        StabilityReport.objects.filter(pk=report.pk).update(
            conclusion="Changed silently", revision=2
        )
    with pytest.raises(DatabaseError, match="never deleted"), transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute("DELETE FROM stability_stabilityreport WHERE id = %s", [report.pk])
    with pytest.raises(DatabaseError, match="never change"), transaction.atomic():
        StabilityReportStudy.objects.filter(report=report).delete()
    other = started_study(
        people,
        protocol=study.protocol,
        lot=lot_of(people, config["material"], "SYN-STB-LOT-9"),
        identifier="STB-T-OTHER",
    )
    with pytest.raises(DatabaseError, match="its content holds"), transaction.atomic():
        StabilityReportStudy.objects.create(report=report, study=other)
    with pytest.raises(IntegrityError), transaction.atomic():
        StabilityReport.objects.filter(pk=report.pk).update(state="signed", revision=2)
    sign(people, report)
    with pytest.raises(DatabaseError, match="never changes"), transaction.atomic():
        StabilityReport.objects.filter(pk=report.pk).update(revision=5)
    with pytest.raises(DatabaseError, match="never change"), transaction.atomic():
        StabilityReportStudy.objects.create(report=report, study=study)
    schedule = services.set_summary_interval(
        actor=people["quality"], protocol=study.protocol, interval_months=6, reason="Half-yearly"
    )
    with pytest.raises(DatabaseError, match="never changed"), transaction.atomic():
        SummarySchedule.objects.filter(pk=schedule.pk).update(interval_months=24)


def test_a_time_point_accepted_on_external_evidence_is_reported(people):
    from stability.report_views import content_sections

    study, _ = specified_study(people)
    pull = pulled(people, study, 30)
    services.attach_pull_evidence(
        actor=people["analyst2"],
        pull=pull,
        external_sample_ref="EXT-SYN-1",
        evidence_ref="EXT-SYN-REPORT-1",
        reason="Tested by the contract laboratory",
    )
    accept(people, pull)
    report = write(people, study=study)
    block = report.content["studies"][0]
    (item,) = [r for r in block["results"] if r["timepoint"] == "30 days"]
    assert item["note"] == "Accepted on external evidence: EXT-SYN-1"
    assert not [p for p in block["pending"] if p["timepoint"] == "30 days"]
    rendered = str(content_sections(report.content, linked=False))
    assert "Accepted on external evidence: EXT-SYN-1" in rendered


def test_a_failure_confirmed_without_a_reviewed_result_is_reported_as_failing():
    # An investigation confirmed the failure before any result of the lineage was reviewed.
    spec = SimpleNamespace(name="Assay", acceptance="95.0 to 105.0 %")
    test = SimpleNamespace(pk=1, spec=spec, state="submitted")
    pull = SimpleNamespace(
        pk=1,
        timepoint=SimpleNamespace(
            condition=SimpleNamespace(label="Long-term"), label="30 days", interval_days=30
        ),
    )
    row = {"test_code": "assay", "outcome": "fails", "tests": [], "lineage": [test]}
    item = reports._result(pull, row)
    assert item["outcome"] == "fails" and item["values"] == []
    assert item["criterion"] == "95.0 to 105.0 %"
    assert item["note"] == "Out of specification confirmed by its investigation; no reviewed result"


def test_a_summary_of_more_studies_than_it_holds_is_refused(people, monkeypatch):
    study, config = specified_study(people)
    started_study(
        people,
        protocol=study.protocol,
        lot=lot_of(people, config["material"], "SYN-STB-LOT-2"),
        identifier="STB-T-002",
    )
    monkeypatch.setattr(reports, "MAX_STUDIES", 1)
    with pytest.raises(ValidationError, match="at most 1 studies"):
        write(people, kind=KIND.SUMMARY, protocol=study.protocol)
    assert not StabilityReport.objects.exists()
    monkeypatch.setattr(reports, "MAX_STUDIES", 2)
    summary = write(people, kind=KIND.SUMMARY, protocol=study.protocol)
    assert [block["study"] for block in summary.content["studies"]] == ["STB-T-001", "STB-T-002"]


def test_a_withdrawn_draft_is_no_version_to_summarize(people):
    from .helpers import draft_protocol

    draft = draft_protocol(people, code="SYN-STAB-NEVER")
    draft = services.withdraw_protocol(
        actor=people["analyst"],
        protocol=draft,
        expected_revision=draft.revision,
        reason="Will not be approved",
    )
    assert draft.state == "withdrawn"
    assert reports.summary_protocol(draft.code) is None
    assert services.report_refusal(KIND.SUMMARY, protocol=draft) == "Choose an approved protocol."
    with pytest.raises(ValidationError, match="approved protocol"):
        services.set_summary_interval(
            actor=people["quality"], protocol=draft, interval_months=12, reason="Synthetic"
        )
    assert not SummarySchedule.objects.filter(protocol_code=draft.code).exists()
    from stability.report_views import protocol_actions

    assert protocol_actions(people["quality"], draft) == []


def test_a_summary_holds_trend_alerts_and_concluded_shelf_life_evaluations(people):
    from stability import shelf_life
    from stability.models import ShelfLifeEvaluation
    from trending import services as trending
    from trending.tests.studies import INTERVALS, history, new_study, result, ruled

    studies, config = history(people)
    evaluation = services.draft_shelf_life(
        actor=people["quality"],
        study=studies[0],
        condition="Long-term",
        test_code="assay",
        direction=ShelfLifeEvaluation.Direction.DECREASES,
        purpose="Synthetic data for a proposed shelf life",
        reason="Synthetic evaluation",
    )
    evaluation.refresh_from_db()
    concluded = services.conclude_shelf_life(
        actor=people["quality2"],
        pin=PIN,
        evaluation=evaluation,
        expected_revision=evaluation.revision,
        data_hash=shelf_life.data_digest(evaluation, shelf_life.of(evaluation)),
        reason="Independent statistical review",
        outcome=ShelfLifeEvaluation.Outcome.SUPPORTED,
        shelf_life_months=12,
        conclusion="The pooled data support the shelf life recorded.",
    )
    chart = ruled(people, studies[0], confidence=95)
    outlier = new_study(people, studies[0].protocol, config, 4)
    tests = [
        result(people, outlier, interval, text)
        for interval, text in zip(INTERVALS, ("100.2", "99.6", "98.9", "95.5"), strict=True)
    ]
    alert = trending.open_evaluation(
        actor=people["quality"], chart=chart, tests=[tests[3].pk], reason="Assay fell at 9 months"
    )

    summary = write(people, kind=KIND.SUMMARY, protocol=studies[0].protocol)

    blocks = {block["id"]: block for block in summary.content["studies"]}
    assert set(blocks) == {study.pk for study in studies} | {outlier.pk}
    for study in studies:
        (held,) = blocks[study.pk]["shelf_life"]
        assert held["identifier"] == concluded.identifier and held["months"] == 12
    assert blocks[outlier.pk]["shelf_life"] == []
    (found,) = blocks[outlier.pk]["trend_alerts"]
    assert found["test"] == tests[3].pk and found["chart"] == chart.identifier
    assert found["evaluation"] == alert.identifier
    assert found["rules"] == ["prediction", "time_point", "change", "projection"]
    assert all(not blocks[study.pk]["trend_alerts"] for study in studies)
    assert summary.content_hash == reports.digest(summary.content)
