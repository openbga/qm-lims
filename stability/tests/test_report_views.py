"""Stability report pages: the role boundaries, writing from a study or a protocol, the record
page of the frozen content, the independent signature, withdrawal, the printed copy, the summary
review interval and the study's, protocol's, Reminders' and quality dashboard's side (synthetic
data only)."""

import pytest
from django.urls import reverse
from django.utils import timezone

from core.display import display_day
from core.models import AuditEvent
from stability import reports
from stability.models import StabilityReport

from .helpers import PIN, accept, assign, pulled, reviewed, specified_study

pytestmark = pytest.mark.django_db(transaction=True)
CONCLUSION = "Synthetic: the results remain within their criteria at the stored conditions."


def written(client, people, *, study=None, protocol=None, actor="quality"):
    client.force_login(people[actor])
    query = f"study={study.pk}" if study else f"protocol={protocol.pk}"
    response = client.post(
        f"{reverse('stability:report_new')}?{query}",
        {
            "conclusion": CONCLUSION,
            "reason": "Synthetic report",
            "kind": "interim" if study else "summary",
        },
    )
    report = StabilityReport.objects.latest("pk")
    assert response.status_code == 302
    assert response["Location"] == reverse("stability:report_detail", args=[report.pk])
    return report


def study_with_result(people):
    study, _ = specified_study(people)
    pull = pulled(people, study, 30)
    (test,) = assign(people, pull)
    reviewed(people, test, "100.4")
    accept(people, pull)
    return study, test


def test_only_quality_writes_and_the_study_page_leads_to_it(client, people):
    study, _ = study_with_result(people)
    new = f"{reverse('stability:report_new')}?study={study.pk}"
    page = reverse("stability:study_detail", args=[study.pk])
    for role in ("analyst", "reviewer", "auditor", "admin"):
        client.force_login(people[role])
        assert client.get(new).status_code == 403
        assert client.post(new, {"conclusion": "x", "reason": "x"}).status_code == 403
        assert new not in client.get(page).content.decode()
    client.force_login(people["quality"])
    assert new in client.get(page).content.decode()
    form = client.get(new)
    assert form.status_code == 200 and "Interim report" in form.content.decode()
    # Without a study or protocol the list says where reports are written.
    assert client.get(reverse("stability:report_new")).status_code == 302
    assert StabilityReport.objects.count() == 0


def test_the_record_page_shows_what_was_frozen_and_the_author_cannot_sign(client, people):
    study, test = study_with_result(people)
    report = written(client, people, study=study)
    detail = reverse("stability:report_detail", args=[report.pk])
    body = client.get(detail).content.decode()
    assert "Awaiting signature" in body and CONCLUSION in body
    assert "Results · Long-term" in body and "100.4 %" in body
    assert "Not yet tested or reviewed" in body and "Not pulled yet" in body
    assert "You wrote this report" in body  # the Sign action is refused to its author
    sign = reverse("stability:report_sign", args=[report.pk])
    assert client.get(sign).status_code == 403
    # The study page lists the report.
    assert (
        report.identifier
        in client.get(reverse("stability:study_detail", args=[study.pk])).content.decode()
    )
    # Every staff reader sees it; nobody else changes it.
    client.force_login(people["analyst"])
    assert client.get(detail).status_code == 200
    assert client.get(sign).status_code == 403


def test_a_second_quality_person_signs_with_a_pin(client, people):
    study, _ = study_with_result(people)
    report = written(client, people, study=study)
    sign = reverse("stability:report_sign", args=[report.pk])
    client.force_login(people["quality2"])
    data = {
        "expected_revision": 1,
        "signature_username": people["quality2"].username,
        "reason": "Checked against the record",
        "pin": "wrong-pin",
    }
    assert client.post(sign, data).status_code in (403, 422)
    report.refresh_from_db()
    assert report.state == "awaiting"
    response = client.post(sign, {**data, "pin": PIN})
    assert response.status_code == 302
    report.refresh_from_db()
    assert report.state == "signed"
    body = client.get(reverse("stability:report_detail", args=[report.pk])).content.decode()
    assert "Signed" in body and reverse("stability:report_sign", args=[report.pk]) not in body


def test_withdraw_and_the_list_filters(client, people):
    study, _ = study_with_result(people)
    report = written(client, people, study=study)
    listing = reverse("stability:report_list")
    client.force_login(people["quality2"])
    assert report.identifier in client.get(f"{listing}?status=mine").content.decode()
    client.force_login(people["quality"])
    assert report.identifier not in client.get(f"{listing}?status=mine").content.decode()
    withdraw = reverse("stability:report_withdraw", args=[report.pk])
    stale = client.post(withdraw, {"expected_revision": 5, "reason": "Wrong"})
    assert stale.status_code == 422
    response = client.post(withdraw, {"expected_revision": 1, "reason": "Wrong study"})
    assert response.status_code == 302
    report.refresh_from_db()
    assert report.state == "withdrawn"
    assert report.identifier in client.get(f"{listing}?status=withdrawn").content.decode()
    assert report.identifier not in client.get(f"{listing}?status=awaiting").content.decode()
    # A withdrawn report takes no second withdrawal.
    assert client.post(withdraw, {"expected_revision": 2, "reason": "Again"}).status_code == 302


def test_the_printed_copy_is_a_pdf_and_printing_is_recorded(client, people):
    study, _ = study_with_result(people)
    report = written(client, people, study=study)
    client.force_login(people["auditor"])
    response = client.get(reverse("stability:report_pdf", args=[report.pk]))
    assert response.status_code == 200 and response["Content-Type"] == "application/pdf"
    assert response.content.startswith(b"%PDF-")
    assert AuditEvent.objects.filter(
        action="stability_report.printed", actor=people["auditor"], object_id=str(report.pk)
    ).exists()


def test_a_summary_review_interval_puts_the_protocol_in_reminders(client, people):
    study, _ = study_with_result(people)
    protocol = study.protocol
    page = reverse("stability:protocol_detail", args=[protocol.pk])
    interval = reverse("stability:summary_interval", args=[protocol.pk])
    client.force_login(people["analyst"])
    assert client.get(interval).status_code == 403
    client.force_login(people["quality"])
    body = client.get(page).content.decode()
    assert "No review interval set" in body and interval in body
    response = client.post(interval, {"interval_months": 12, "reason": "Yearly review"})
    assert response.status_code == 302
    assert "Every 12 months" in client.get(page).content.decode()
    reminders = client.get(
        reverse("planning:reminders"), {"kind": "stability_summary", "within": 0}
    ).content.decode()
    assert f"Summary of {protocol.code}" in reminders and "Due today" in reminders
    dashboard = client.get(reverse("quality:quality_dashboard")).content.decode()
    assert "Stability summaries due for review" in dashboard

    summary = written(client, people, protocol=protocol)
    assert summary.kind == "summary" and summary.study is None
    assert summary.identifier in client.get(page).content.decode()
    client.force_login(people["quality2"])
    dashboard = client.get(reverse("quality:quality_dashboard")).content.decode()
    assert "Stability reports" in dashboard
    client.post(
        reverse("stability:report_sign", args=[summary.pk]),
        {
            "expected_revision": 1,
            "signature_username": people["quality2"].username,
            "reason": "Checked",
            "pin": PIN,
        },
    )
    summary.refresh_from_db()
    assert summary.state == "signed"
    due = reports.summary_due(protocol.code)
    assert due > timezone.localdate()
    body = client.get(page).content.decode()
    assert f"Next due {display_day(due)}" in body


def test_a_study_closed_after_the_page_opened_refuses_the_interim_report(client, people):
    from stability import services

    study, _ = study_with_result(people)
    new = f"{reverse('stability:report_new')}?study={study.pk}"
    client.force_login(people["quality"])
    assert 'value="interim"' in client.get(new).content.decode()
    study.refresh_from_db()
    services.close_study(
        actor=people["quality"],
        pin=PIN,
        study=study,
        expected_revision=study.revision,
        outcome="terminated",
        reason="Synthetic termination",
    )
    response = client.post(new, {"conclusion": CONCLUSION, "reason": "x", "kind": "interim"})
    assert response.status_code == 422
    assert "The study is closed: write its final report." in response.content.decode()
    assert not StabilityReport.objects.exists()


def test_the_page_says_why_a_report_is_refused_before_it_is_written(client, people):
    study, _ = study_with_result(people)
    report = written(client, people, study=study)
    new = f"{reverse('stability:report_new')}?study={study.pk}"
    response = client.get(new)
    assert response.status_code == 200
    assert f"{report.identifier} awaits signature" in response.content.decode()
    response = client.post(new, {"conclusion": CONCLUSION, "reason": "x", "kind": "interim"})
    assert response.status_code == 422
    assert StabilityReport.objects.count() == 1


def test_a_draft_version_page_offers_the_summary_of_the_version_in_force(client, people):
    from .helpers import draft_protocol

    study, _ = study_with_result(people)
    draft = draft_protocol(
        people,
        code=study.protocol.code,
        specification=study.protocol.specification,
        test_codes=("assay",),
    )
    assert draft.state == "draft"
    client.force_login(people["quality"])
    new = f"{reverse('stability:report_new')}?protocol={draft.pk}"
    body = client.get(new).content.decode()
    assert "Choose an approved protocol." not in body
    report = written(client, people, protocol=draft)
    assert report.protocol == study.protocol and report.kind == "summary"


def test_printing_needs_a_reader_role(people):
    from django.contrib.auth import get_user_model
    from django.core.exceptions import PermissionDenied

    from stability import services

    study, _ = study_with_result(people)
    report = services.write_report(
        actor=people["quality"],
        kind="interim",
        study=study,
        conclusion=CONCLUSION,
        reason="Synthetic report",
    )
    outsider = get_user_model().objects.create_user("syn-no-role", password="unused-synthetic")
    with pytest.raises(PermissionDenied):
        services.record_report_print(actor=outsider, report=report)
    assert not AuditEvent.objects.filter(action="stability_report.printed").exists()
