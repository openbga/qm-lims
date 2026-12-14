"""Status polling and the shared follow-up list, against the handoff's loopback double."""

from concurrent.futures import ThreadPoolExecutor
from html import unescape
from io import StringIO

import pytest
from django.core.exceptions import PermissionDenied
from django.core.management import call_command
from django.db import IntegrityError, close_old_connections, connection, connections, transaction
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags

from core.models import AuditEvent, ElectronicSignature
from impact import services as impact
from laboratory.ui import when
from nonconformances import followup, handoff
from nonconformances.models import LabOpsState, LabOpsStatus
from planning.tests.test_analyst_dashboard import user_with
from planning.tests.test_quality_dashboard import queue_counts

from .conftest import PIN, fresh, login
from .test_lab_ops_handoff import LAB, OTHER, RECEIPT, TOKEN
from .test_lab_ops_handoff import lab as lab
from .test_lab_ops_handoff import queued as queued
from .test_nonconformance import conclude
from .test_nonconformance_views import urls

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("plain_static")]
DASHBOARD = reverse("quality:quality_dashboard")
LIST = reverse("impact:lab_ops_open")
NUMBER = RECEIPT["number"]


def text(response):
    """Keep adjacent fact labels, values and sub-lines separate."""
    return " ".join(unescape(strip_tags(response.content.decode().replace("<", " <"))).split())


def events():
    return AuditEvent.objects.filter(action="nonconformance.lab_ops_status")


def check_queue(client, count):
    with CaptureQueriesContext(connection) as dashboard_queries:
        dashboard = client.get(DASHBOARD)
    assert queue_counts(dashboard)[followup.TITLE] == count
    assert f'href="{LIST}"' in dashboard.content.decode()
    with CaptureQueriesContext(connection) as list_queries:
        page = client.get(LIST)
    assert page.status_code == 200
    assert page.context["page_obj"].paginator.count == len(page.context["rows"]) == count
    return len(dashboard_queries), len(list_queries)


def test_polling_and_closure_do_not_touch_the_investigation_or_signature(
    queued, lab, client, people
):
    investigation, item = queued
    url = urls(investigation)["investigation_detail"]
    assert followup.refresh() == (0, 0)
    assert "Lab Ops status" not in text(client.get(url))
    assert handoff.deliver_waiting() == 1
    assert "Awaiting first check" in text(client.get(url))
    assert lab.reads == []
    before = fresh(investigation).revision
    lab.answer("open")
    output = StringIO()
    call_command("refresh_lab_ops_statuses", stdout=output)
    assert output.getvalue() == "Lab Ops status checks succeeded: 1. Failed: 0.\n"
    assert fresh(investigation).revision == before
    assert not followup.open_records(people["quality"]).exists()
    closed = conclude(people, investigation)
    assert closed.nonconformance == fresh(item).frozen()
    signature = ElectronicSignature.objects.get(
        object_type="analytical.investigation", object_id=str(investigation.pk)
    )
    login(client, people["quality"])
    for state in LabOpsState:
        if state != LabOpsState.OPEN:
            lab.answer(state)
            assert followup.refresh() == (1, 0)
        reading = LabOpsStatus.objects.get()
        assert reading.status == state and reading.checked_at == reading.attempted_at
        body = text(client.get(url))
        assert f"Lab Ops status {state.label} Checked {when(reading.checked_at)}" in body
        assert "CAPA-SYN-1" not in body
        check_queue(client, int(state != LabOpsState.CLOSED))
    assert lab.reads == [NUMBER] * len(LabOpsState)
    assert fresh(closed).revision == closed.revision
    assert fresh(closed).nonconformance == closed.nonconformance
    assert fresh(signature).content == signature.content
    assert fresh(signature).content_hash == signature.content_hash
    assert "checked_at" not in str(signature.content)
    assert [event.after["status"] for event in events()] == LabOpsState.values
    assert all(event.object_type == "nonconformances.labopsstatus" for event in events())
    assert all(event.actor.username == handoff.ACCOUNT for event in events())


def test_outage_and_bad_replies_keep_the_last_success(queued, lab, client, people, caplog):
    investigation, item = queued
    url = urls(investigation)["investigation_detail"]
    closed = conclude(people, investigation)
    assert handoff.deliver_waiting() == 1
    login(client, people["quality"])
    lab.answers[NUMBER] = (403, {})
    assert followup.refresh() == (0, 1)
    assert "No successful check yet" in text(client.get(url))
    check_queue(client, 0)
    lab.answer("corrective_action")
    assert followup.refresh() == (1, 0)
    assert followup.refresh() == (1, 0)
    checked = LabOpsStatus.objects.get().checked_at
    lab.timeout = True
    assert followup.refresh() == (0, 1)
    lab.release.set()
    lab.timeout = False
    for reply in (
        (401, {}),
        (404, {}),
        (429, {}),
        (503, {}),
        (200, OTHER),
        (200, {**RECEIPT, "status": "unknown"}),
        (200, {**RECEIPT, "status": ["closed"]}),
        (200, {"status": "closed"}),
        (200, {"number": NUMBER}),
        (200, ["closed"]),
    ):
        lab.answers[NUMBER] = reply
        assert followup.refresh() == (0, 1)
        reading = LabOpsStatus.objects.get()
        assert reading.failed and reading.status == "corrective_action"
        assert reading.checked_at == checked
    for page in (url, LIST):
        shown = text(client.get(page))
        assert "Corrective action" in shown and when(checked) in shown
        assert "Latest check failed" in shown
    check_queue(client, 1)
    lab.answer("corrective_action")
    assert followup.refresh() == (1, 0)
    assert "Latest check failed" not in text(client.get(url))
    assert [event.after["check_failed"] for event in events()] == [True, False, True, False]
    assert fresh(closed).nonconformance == item.frozen()
    for output in (caplog.text, str(list(events().values()))):
        assert TOKEN not in output and "CAPA-SYN-1" not in output and item.body not in output


def assessment_request(people):
    today = timezone.localdate()
    return impact.start(
        actor=people["quality"],
        cause="other",
        title="Synthetic follow-up",
        description="Synthetic check.",
        found_on=today,
        period_from=today,
        period_until=today,
        lab_ops_severity="minor",
    )


def test_both_kinds_share_a_bounded_queue_and_only_follow_up_roles_see_it(
    queued, lab, people, client, django_user_model
):
    investigation, _ = queued
    conclude(people, investigation)
    assert handoff.deliver_waiting() == 1
    lab.answer("verification")
    assert followup.refresh() == (1, 0)
    login(client, people["quality"])
    check_queue(client, 1)  # warm template and page-documentation caches
    few = check_queue(client, 1)
    assessment = assessment_request(people)
    lab.receipt = OTHER
    assert handoff.deliver_waiting() == 1
    detail = reverse("impact:detail", args=[assessment.pk])
    assert "Awaiting first check" in text(client.get(detail))
    lab.answer("investigating", OTHER)
    assert followup.refresh() == (2, 0)
    reading = LabOpsStatus.objects.get(request__assessment=assessment)
    body = text(client.get(detail))
    assert f"Lab Ops status Investigating Checked {when(reading.checked_at)}" in body
    check_queue(client, 1)
    assessment = fresh(assessment)
    closed = impact.conclude(
        actor=people["quality2"],
        pin=PIN,
        assessment=assessment,
        expected_revision=assessment.revision,
        reason="Independent synthetic conclusion",
    )
    assert closed.evidence["nonconformance"] == handoff.current(assessment).frozen()
    assert check_queue(client, 2) == few
    for role in ("reviewer", "quality"):
        login(client, people[role])
        for overview in ("impact:list", "analytical:investigation_list"):
            assert LIST in client.get(reverse(overview)).content.decode()
        body = client.get(LIST).content.decode()
        for link in (
            detail,
            urls(investigation)["investigation_detail"],
            RECEIPT["url"],
            OTHER["url"],
        ):
            assert f'href="{link}"' in body
        assert "CAPA-SYN-1" not in body
        for query in ({"q": assessment.label.lower()}, {"q": "124"}, {"status": "investigating"}):
            selected = text(client.get(LIST, query))
            assert assessment.label in selected and investigation.label not in selected
        assert client.get(LIST, {"status": "closed"}).context["filter_form"].errors
        assert (
            client.get(LIST, {"sort": "-concluded"}).context["rows"][0][0]["text"]
            == assessment.label
        )
    people["admin"] = user_with(django_user_model, "synthetic-admin", "admin")
    for role in ("analyst", "auditor", "admin"):
        login(client, people[role])
        assert client.get(LIST).status_code == 403
        with pytest.raises(PermissionDenied):
            followup.open_records(people[role])
        for overview in ("impact:list", "analytical:investigation_list"):
            assert LIST not in client.get(reverse(overview)).content.decode()
    login(client, people["quality"])
    lab.answer("closed", OTHER)
    assert followup.refresh() == (2, 0)
    check_queue(client, 1)
    assert assessment.label not in text(client.get(LIST))
    assert fresh(closed).evidence == closed.evidence
    assert fresh(closed).revision == closed.revision


def test_absent_or_changed_connection_keeps_receipts_and_does_not_poll(
    queued, lab, people, settings, client
):
    investigation, _ = queued
    conclude(people, investigation)
    assert handoff.deliver_waiting() == 1
    lab.answer("verification")
    assert followup.refresh() == (1, 0)
    login(client, people["quality"])
    url = urls(investigation)["investigation_detail"]
    settings.LAB_OPS_BASE_URL = "https://other.example.invalid"
    assert followup.refresh() == (0, 0)
    assert "Lab Ops status" not in text(client.get(url))
    check_queue(client, 0)
    settings.LAB_OPS_BASE_URL = LAB
    settings.LAB_OPS_TOKEN = ""
    assert followup.refresh() == (0, 0)
    assert client.get(LIST).status_code == 404
    assert followup.TITLE not in queue_counts(client.get(DASHBOARD))
    assert "Lab Ops status" not in text(client.get(url)) and NUMBER in text(client.get(url))
    assert lab.reads == [NUMBER]
    for overview in ("impact:list", "analytical:investigation_list"):
        assert LIST not in client.get(reverse(overview)).content.decode()


def test_failed_checks_cannot_starve_later_receipts_and_failed_audits_roll_back(
    queued, lab, people, monkeypatch
):
    assert handoff.deliver_waiting() == 1
    assessment_request(people)
    lab.receipt = OTHER
    assert handoff.deliver_waiting() == 1
    lab.answers[NUMBER] = (403, {})
    lab.answer("open", OTHER)
    assert followup.refresh(limit=1) == (0, 1)
    assert followup.refresh(limit=1) == (1, 0)
    assert lab.reads == [NUMBER, OTHER["number"]]
    lab.answer("closed")
    with monkeypatch.context() as patch:

        def reject(**kwargs):
            raise RuntimeError("Synthetic audit failure")

        patch.setattr(followup, "record_event", reject)
        with pytest.raises(RuntimeError, match="Synthetic audit failure"):
            followup.refresh(limit=1)
    old = LabOpsStatus.objects.get(request__number=NUMBER)
    assert not old.status and not old.checked_at
    with pytest.raises(IntegrityError), transaction.atomic():
        LabOpsStatus.objects.filter(pk=old.pk).update(status="closed")
    with pytest.raises(IntegrityError), transaction.atomic():
        LabOpsStatus.objects.filter(pk=old.pk).update(status="invalid", checked_at=old.attempted_at)


def test_overlapping_workers_skip_in_flight_status_checks(queued, lab):
    assert handoff.deliver_waiting() == 1
    lab.answer("open")
    lab.entered.clear()
    lab.hold = True

    def worker():
        close_old_connections()
        try:
            return followup.refresh()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(worker)
        try:
            assert lab.entered.wait(3)
            assert pool.submit(worker).result(timeout=3) == (0, 0)
        finally:
            lab.release.set()
        assert first.result(timeout=3) == (1, 0)
    assert lab.reads == [NUMBER]


def test_withdrawn_assessment_with_a_receipt_keeps_its_status_off_the_queue(people, client, lab):
    assessment = assessment_request(people)
    assert handoff.deliver_waiting() == 1
    lab.answer("investigating")
    assert followup.refresh() == (1, 0)
    assessment = fresh(assessment)
    withdrawn = impact.withdraw(
        actor=people["quality2"],
        pin=PIN,
        assessment=assessment,
        expected_revision=assessment.revision,
        reason="Started in error",
    )
    login(client, people["quality"])
    body = text(client.get(reverse("impact:detail", args=[withdrawn.pk])))
    assert "Lab Ops status Investigating" in body and NUMBER in body
    check_queue(client, 0)


def test_command_rotates_over_a_bounded_batch_of_delivered_receipts(people, lab):
    for number in range(6):
        assessment_request(people)
        lab.receipt = {
            "number": f"NC-{number:06d}",
            "status": "open",
            "url": f"{LAB}/quality/nonconformances/{number}/",
        }
        assert handoff.deliver_waiting() == 1
        lab.answer("open", lab.receipt)
    call_command("refresh_lab_ops_statuses", stdout=StringIO())
    assert lab.reads == [f"NC-{n:06d}" for n in range(5)]
    call_command("refresh_lab_ops_statuses", stdout=StringIO())
    assert lab.reads[5] == "NC-000005"
    assert LabOpsStatus.objects.count() == 6
    assert events().count() == 6  # Repeat reads of the same status add no events.
