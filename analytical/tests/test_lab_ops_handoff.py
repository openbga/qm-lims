"""PostgreSQL handoff tests against a local double of the Lab Ops inbound API."""

import json
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
from threading import Event, Thread
from uuid import UUID

import pytest
import requests
from django.contrib.auth.models import Permission
from django.core.cache import cache
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import CommandError, call_command
from django.db import DatabaseError, close_old_connections, connection, connections, transaction
from django.utils import timezone

from analytical import services
from core.models import AuditEvent, ElectronicSignature
from nonconformances import handoff, lab_ops
from nonconformances import services as nonconformances
from nonconformances.models import LabOpsRequest

from .conftest import fresh, login
from .test_nonconformance import conclude, investigate
from .test_nonconformance_views import FIELDS, urls

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("plain_static")]
LAB = "https://lab.example.invalid"
QM = "https://qm.example.invalid"
TOKEN = "synthetic-token-echo-sentinel"
RECEIPT = {"number": "NC-000123", "status": "open", "url": LAB + "/quality/nonconformances/123/"}
OTHER = {"number": "NC-000124", "status": "open", "url": LAB + "/quality/nonconformances/124/"}


class Double:
    enabled = True
    status = 201
    hold = False
    timeout = False

    def __init__(self):
        self.capability_calls = 0
        self.requests = []
        self.receipts = {}
        self.receipt = RECEIPT
        self.reads = []
        self.answers = {}

        self.entered = Event()
        self.release = Event()

    def answer(self, status, receipt=RECEIPT):
        self.answers[receipt["number"]] = (
            200,
            {**receipt, "status": status, "capas": [{"number": "CAPA-SYN-1", "status": "open"}]},
        )

    def post(self, key, body):
        self.requests.append((key, body))
        saved = self.receipts.get(key)
        if self.status != 201:
            return self.status, {
                "error": {
                    401: "invalid_token",
                    403: "forbidden",
                    404: "not_found",
                    409: "conflict",
                    429: "rate_limited",
                    500: "server_error",
                }[self.status]
            }
        if saved and saved != body:
            return 409, {"error": "conflict"}
        self.receipts[key] = body
        self.entered.set()
        if self.hold or self.timeout:
            self.release.wait(4)
        return 201, self.receipt


@pytest.fixture
def lab(settings, monkeypatch):
    settings.LAB_OPS_BASE_URL = LAB
    settings.LAB_OPS_QM_BASE_URL = QM
    settings.LAB_OPS_TOKEN = TOKEN
    cache.clear()  # the capability answer of an earlier test
    double = Double()

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def reply(self, status, value):
            data = json.dumps(value).encode()
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            assert self.headers["Authorization"] == f"Bearer {TOKEN}"
            if not self.path.startswith("/api/v1/nonconformances/"):
                assert self.path == "/api/v1/capabilities/"
                double.capability_calls += 1
                self.reply(
                    200, {"modules": {"nonconformance": double.enabled}, "scopes": ["nc.open"]}
                )
                return
            number = self.path.split("/")[-2]
            assert self.path == f"/api/v1/nonconformances/{number}/"
            assert "Idempotency-Key" not in self.headers and "Content-Length" not in self.headers
            double.reads.append(number)
            double.entered.set()
            if double.hold or double.timeout:
                double.release.wait(4)
            try:
                self.reply(*double.answers[number])
            except BrokenPipeError, ConnectionResetError:
                pass

        def do_POST(self):
            assert self.path == "/api/v1/nonconformances/"
            assert self.headers["Authorization"] == f"Bearer {TOKEN}"
            assert self.headers["Content-Type"] == "application/json"
            key = self.headers["Idempotency-Key"]
            assert str(UUID(key, version=4)) == key
            body = self.rfile.read(int(self.headers["Content-Length"]))
            try:
                self.reply(*double.post(key, body))
            except BrokenPipeError, ConnectionResetError:
                pass

    # Exercise real HTTP framing and the documented API. Redirect only the test transport
    # to loopback after verifying the production client chose the configured HTTPS origin.
    original = requests.Session.request
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()

        def local(session, method, url, **kwargs):
            assert url.startswith(LAB + "/")
            assert kwargs["allow_redirects"] is False
            assert session.trust_env is False
            if double.timeout:
                kwargs["timeout"] = 0.15
            return original(
                session,
                method,
                url.replace(LAB, f"http://127.0.0.1:{server.server_port}", 1),
                **kwargs,
            )

        monkeypatch.setattr(requests.Session, "request", local)
        try:
            yield double
        finally:
            double.release.set()
            server.shutdown()
            thread.join()


@pytest.fixture
def queued(client, people, assigned, lab):
    investigation = investigate(people, assigned)
    pages = urls(investigation)
    login(client, people["reviewer"])
    form = client.get(pages["escalate"])
    assert "Proposed severity for Lab Ops" in form.content.decode()
    response = client.post(
        pages["escalate"],
        {
            "reason": "Synthetic escalation",
            "lab_ops_severity": "major",
            "expected_revision": investigation.revision,
        },
    )
    assert response.status_code == 302
    item = LabOpsRequest.objects.get(investigation=investigation)
    assert not lab.requests and item.requested_by == people["reviewer"]
    assert item.step == "escalation" and not item.number
    payload = json.loads(item.body)
    assert payload["severity"] == "major" and payload["source"] == "internal"
    assert payload["reference"] == {
        "record_type": "other",
        "identifier": investigation.label,
        "url": QM + pages["investigation_detail"],
    }
    for expected in ("Phase II", "Result: 1.30", "Limits:", "Synthetic powder", "Trigger:"):
        assert expected in payload["description"]
    assert payload["raised_by"] == people["reviewer"].get_full_name()
    assert "Synthetic escalation" not in item.body and TOKEN not in item.body
    assert not ElectronicSignature.objects.filter(
        object_type="analytical.investigation", object_id=str(investigation.pk)
    ).exists()
    return fresh(investigation), item


def test_201_and_replay_after_local_rollback(queued, lab, client, people, monkeypatch):
    investigation, item = queued
    original = handoff.record_event
    with monkeypatch.context() as patch:

        def reject(**kwargs):
            if kwargs["action"] == "nonconformance.lab_ops_delivery":
                raise RuntimeError("Synthetic commit failure")
            original(**kwargs)

        patch.setattr(handoff, "record_event", reject)
        # Lab Ops created the nonconformance, but recording it here failed and rolled back.
        assert handoff.deliver_run() == (0, 1)
    postponed = fresh(item)
    assert not postponed.number and postponed.failure == handoff.INTERRUPTED
    assert postponed.attempts == 1 and postponed.next_attempt_at > timezone.now()
    assert handoff.deliver_waiting() == 0 and len(lab.requests) == 1
    LabOpsRequest.objects.filter(pk=item.pk).update(next_attempt_at=timezone.now())
    assert call_command("deliver_lab_ops_requests", stdout=StringIO()) is None
    receipt = fresh(item)
    assert receipt.number == RECEIPT["number"] and receipt.link == RECEIPT["url"]
    assert receipt.delivered_at and receipt.attempts == 2
    assert lab.requests == [(str(item.key), item.body.encode())] * 2
    assert len(lab.receipts) == 1 and handoff.deliver_waiting() == 0
    event = AuditEvent.objects.get(action="nonconformance.lab_ops_delivery")
    assert event.actor.username == handoff.ACCOUNT
    assert not event.actor.is_active and not event.actor.has_usable_password()
    assert not event.actor.groups.exists()
    with pytest.raises(PermissionDenied):
        handoff.cancel(
            actor=event.actor,
            subject=investigation,
            expected_revision=investigation.revision,
            reason="Synthetic",
        )
    login(client, people["quality"])
    pages = urls(investigation)
    body = client.get(pages["investigation_detail"]).content.decode()
    assert receipt.link in body and receipt.number in body and TOKEN not in body
    response = client.post(
        pages["investigation_nonconformance"],
        {"expected_revision": fresh(investigation).revision, "reason": "Synthetic"},
    )
    assert response.status_code == 422
    assert "A delivered Lab Ops request cannot be cancelled." in response.content.decode()


@pytest.mark.parametrize("status", [401, 403, 404, 409, 429, 500, "timeout"])
def test_delivery_failures_are_safe_and_retryable_except_conflict(
    queued, lab, status, client, people, caplog
):
    investigation, item = queued
    if status == "timeout":
        lab.timeout = True
    else:
        lab.status = status
    assert handoff.deliver_waiting() == 1
    waiting = fresh(item)
    assert not waiting.number and waiting.failure
    assert handoff.deliver_waiting() == 0
    login(client, people["quality"])
    body = client.get(urls(investigation)["investigation_detail"]).content.decode()
    assert waiting.failure in body
    for exposed in (body, caplog.text, str(list(AuditEvent.objects.values()))):
        assert TOKEN not in exposed
    if status == 409:
        assert "delivery stopped" in body and waiting.next_attempt_at is None
        assert len(lab.requests) == 1
        return
    assert "Waiting for Lab Ops" in body and waiting.next_attempt_at > timezone.now()
    if status != "timeout":
        assert str(status) in waiting.failure
    lab.status, lab.timeout = 201, False
    lab.release.set()
    LabOpsRequest.objects.filter(pk=item.pk).update(next_attempt_at=timezone.now())
    assert handoff.deliver_waiting() == 1
    assert fresh(item).number == RECEIPT["number"]
    assert lab.requests[0] == lab.requests[1]
    assert len(lab.receipts) == 1 and handoff.deliver_waiting() == 0


def test_two_workers_never_send_the_same_request_together(queued, lab):
    lab.hold = True

    def worker():
        close_old_connections()
        try:
            return handoff.deliver_waiting()
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as workers:
        first = workers.submit(worker)
        try:
            assert lab.entered.wait(3)
            assert workers.submit(worker).result(timeout=3) == 0
        finally:
            lab.release.set()
        assert first.result(timeout=3) == 1
    assert len(lab.requests) == 1


def test_conclusion_request_is_unsigned_attributed_atomic_and_revision_checked(
    client, people, assigned, lab, monkeypatch
):
    investigation = investigate(people, assigned)
    pages = urls(investigation)
    endpoint = pages["investigation_nonconformance"] + "?lab_ops=request&amp;step=conclusion"
    login(client, people["quality2"])
    assert endpoint in client.get(pages["conclude"]).content.decode()
    endpoint = endpoint.replace("&amp;", "&")
    request_data = {
        "expected_revision": investigation.revision,
        "severity": "critical",
        "step": "conclusion",
    }
    login(client, people["analyst"])
    assert client.post(endpoint, request_data).status_code == 403
    login(client, people["reviewer"])
    form = client.get(endpoint).content.decode()
    assert 'name="pin"' not in form and 'name="severity"' in form
    assert 'name="step" value="conclusion"' in form
    assert client.post(endpoint, {**request_data, "expected_revision": 1}).status_code == 422
    assert not LabOpsRequest.objects.exists()

    with monkeypatch.context() as patch:

        def reject(**kwargs):
            raise RuntimeError("Synthetic audit failure")

        patch.setattr(handoff, "record_event", reject)
        with pytest.raises(RuntimeError, match="Synthetic audit failure"):
            client.post(endpoint, request_data)
    assert not LabOpsRequest.objects.exists()
    assert fresh(investigation).revision == investigation.revision

    assert client.post(endpoint, request_data).status_code == 302
    item = LabOpsRequest.objects.get()
    event = AuditEvent.objects.get(action="nonconformance.lab_ops_requested")
    assert event.actor == item.requested_by == people["reviewer"]
    assert event.after["request"] == item.pk and event.after["proposed_severity"] == "critical"
    assert fresh(investigation).revision == investigation.revision + 1
    assert item.step == "conclusion" and not lab.requests
    assert "Requested: At the conclusion" in json.loads(item.body)["description"]


def test_a_request_from_the_record_page_says_so(client, people, assigned, lab):
    """The seeded case of the issue: a reviewer asks from a Phase I record, not at its
    conclusion."""
    investigation = investigate(people, assigned)
    pages = urls(investigation)
    endpoint = pages["investigation_nonconformance"] + "?lab_ops=request"
    login(client, people["reviewer"])
    assert endpoint in client.get(pages["investigation_nonconformance"]).content.decode()
    assert 'name="step" value="record"' in client.get(endpoint).content.decode()
    # A step this page does not save, and a missing one, are refused.
    data = {"expected_revision": investigation.revision, "severity": "minor"}
    assert client.post(endpoint, {**data, "step": "escalation"}).status_code == 422
    assert client.post(endpoint, data).status_code == 422
    with pytest.raises(ValidationError, match="from the record or its conclusion"):
        handoff.request_from_record(
            actor=people["reviewer"], subject=investigation, **data, step="start"
        )
    assert not LabOpsRequest.objects.exists()
    assert client.post(endpoint, {**data, "step": "record"}).status_code == 302
    item = LabOpsRequest.objects.get()
    assert item.step == "record" and item.get_step_display() == "From the record"
    description = json.loads(item.body)["description"]
    assert "Requested: From the record" in description and "Phase: Phase I" in description
    assert "conclusion" not in description.lower()


def test_later_delivery_leaves_the_signed_waiting_request_frozen(queued, lab, people):
    investigation, item = queued
    closed = conclude(people, investigation)
    assert closed.nonconformance == item.frozen()
    assert closed.nonconformance["kind"] == "lab_ops_request"
    assert handoff.deliver_waiting() == 1
    assert fresh(item).number == RECEIPT["number"]
    assert fresh(closed).nonconformance == closed.nonconformance
    assert fresh(closed).revision == closed.revision


def test_quality_cancels_waiting_request_then_manual_reference_is_required(
    queued, lab, client, people
):
    investigation, item = queued
    pages = urls(investigation)
    cancel = {"expected_revision": investigation.revision, "reason": "Use existing record"}
    assert client.post(pages["investigation_nonconformance"], cancel).status_code == 403
    login(client, people["quality2"])
    assert (
        client.post(
            pages["investigation_nonconformance"],
            cancel
            | {
                "expected_revision": investigation.revision - 1,
            },
        ).status_code
        == 422
    )
    assert client.post(pages["investigation_nonconformance"], cancel).status_code == 302
    cancelled = fresh(item)
    assert cancelled.cancelled_at and handoff.deliver_waiting() == 0
    assert cancelled.cancelled_by == people["quality2"]
    assert cancelled.cancellation_reason == "Use existing record"
    assert not lab.requests
    # The record says what happened to the request until a reference is entered by hand.
    body = client.get(pages["investigation_detail"]).content.decode()
    panel = body[body.index('id="nonconformance-heading"') : body.index('id="lineage-heading"')]
    assert "Lab Ops request" in panel and "Cancelled" in panel
    assert "Use existing record" in panel and people["quality2"].get_full_name() in panel
    assert "No nonconformance is recorded" in panel and "Record nonconformance" in panel
    with pytest.raises(ValidationError, match="concluded with its nonconformance"):
        conclude(people, investigation)
    assert (
        client.post(
            pages["investigation_nonconformance"],
            {
                **FIELDS,
                "expected_revision": fresh(investigation).revision,
            },
        ).status_code
        == 302
    )
    body = client.get(pages["investigation_detail"]).content.decode()
    panel = body[body.index('id="nonconformance-heading"') : body.index('id="lineage-heading"')]
    assert FIELDS["nonconformance_number"] in panel and "Use existing record" not in panel
    assert (
        conclude(people, investigation).nonconformance["number"] == FIELDS["nonconformance_number"]
    )


def test_module_off_and_unconfigured_offer_only_manual(client, assigned, people, lab, settings):
    investigation = investigate(people, assigned)
    pages = urls(investigation)
    login(client, people["quality"])
    for configured in (True, False):
        lab.enabled = False
        if not configured:
            settings.LAB_OPS_BASE_URL = ""
        page = client.get(pages["escalate"]).content.decode()
        assert "nonconformance_number" in page and "lab_ops_severity" not in page
        assert (
            client.post(
                pages["escalate"],
                {
                    "reason": "Synthetic",
                    "lab_ops_severity": "minor",
                    "expected_revision": investigation.revision,
                },
            ).status_code
            == 422
        )
    assert not LabOpsRequest.objects.exists()


def test_only_summary_data_leaves_qm_and_the_saved_request_cannot_be_rewritten(queued):
    from nonconformances.models import Nonconformance

    investigation, item = queued
    investigation.trigger = "Out-of-limit values 91001.203, 91001.204 in QC-failed batch B-1"
    body = lab_ops.body_for(
        investigation, item.requested_by, Nonconformance.Step.CONCLUSION, "major"
    )
    assert "Readings outside limits in a QC-failed batch" in body
    assert "91001.203" not in body and "91001.204" not in body
    with (
        pytest.raises(DatabaseError, match="saved Lab Ops request is immutable"),
        transaction.atomic(),
    ):
        LabOpsRequest.objects.filter(pk=item.pk).update(body=body)
    assert fresh(item).body == item.body


def test_database_rejects_a_forged_waiting_request_in_a_conclusion(queued):
    investigation, item = queued
    fake = item.frozen() | {"request": item.pk + 1}
    with pytest.raises(DatabaseError, match="A kept nonconformance"), transaction.atomic():
        type(investigation).objects.filter(pk=investigation.pk).update(
            phase="closed", outcome="confirmed", closed_at=timezone.now(), nonconformance=fake
        )
    assert fresh(investigation).is_open


# A stopped request -------------------------------------------------------------------------


def close(investigation, kept):
    """What the conclusion writes, straight to the database."""
    with transaction.atomic():
        type(investigation).objects.filter(pk=investigation.pk).update(
            phase="closed", outcome="confirmed", closed_at=timezone.now(), nonconformance=kept
        )


def test_a_stopped_request_does_not_count_at_conclusion(queued, lab, client, people):
    investigation, item = queued
    lab.status = 409
    assert handoff.deliver_waiting() == 1
    stopped = fresh(item)
    assert stopped.stopped and not stopped.waiting and stopped.active
    for values in ({}, {"no_nonconformance_reason": "Synthetic: none is needed"}):
        with pytest.raises(ValidationError, match="Lab Ops delivery stopped"):
            conclude(people, investigation, **values)
    # Nor where no nonconformance is required (an invalidated result): the closed record
    # could never lose the request.
    with pytest.raises(ValidationError, match="Lab Ops delivery stopped"), transaction.atomic():
        nonconformances.settle(actor=people["quality2"], subject=investigation, required="")
    assert fresh(investigation).is_open
    assert not ElectronicSignature.objects.filter(
        object_type="analytical.investigation", object_id=str(investigation.pk)
    ).exists()
    pages = urls(investigation)
    login(client, people["quality2"])
    response = client.get(pages["conclude"], follow=True)
    assert response.redirect_chain[-1][0] == pages["investigation_detail"]
    assert nonconformances.STOPPED in response.content.decode()
    # The way out: quality cancels the request and enters a reference by hand.
    cancel = {"expected_revision": fresh(investigation).revision, "reason": "Delivery stopped"}
    assert client.post(pages["investigation_nonconformance"], cancel).status_code == 302
    manual = {**FIELDS, "expected_revision": fresh(investigation).revision}
    assert client.post(pages["investigation_nonconformance"], manual).status_code == 302
    closed = conclude(people, investigation)
    assert closed.nonconformance["number"] == FIELDS["nonconformance_number"]


def test_database_rejects_a_stopped_request_in_a_conclusion(queued, lab):
    investigation, item = queued
    lab.status = 409
    assert handoff.deliver_waiting() == 1
    stopped = fresh(item)
    assert stopped.stopped
    with pytest.raises(DatabaseError, match="A kept nonconformance"):
        close(investigation, stopped.frozen())
    assert fresh(investigation).is_open


def test_database_accepts_a_waiting_request_in_a_conclusion(queued):
    """The control of the two refusals above: the same write with a waiting request."""
    investigation, item = queued
    assert item.waiting
    close(investigation, item.frozen())
    assert not fresh(investigation).is_open


def test_the_conclusion_guards_still_name_lab_ops_requests():
    """Migration nonconformances.0004 rebuilds the guards of two other apps. A later migration
    there that redefines either function from its own text would drop the clause."""
    with connection.cursor() as cursor:
        for name in ("analytical_guard_investigation", "impact_guard_assessment"):
            cursor.execute("SELECT pg_get_functiondef(%s::regproc)", [name])
            (text,) = cursor.fetchone()
            assert "nonconformances_labopsrequest" in text, name
            assert "request.next_attempt_at IS NOT NULL" in text, name
            assert "request.cancelled_at IS NULL" in text, name


# Capability checks --------------------------------------------------------------------------


def test_pages_reuse_the_capability_answer_and_saving_asks_again(client, people, assigned, lab):
    investigation = investigate(people, assigned)
    pages = urls(investigation)
    login(client, people["quality2"])
    for name in ("escalate", "conclude", "investigation_nonconformance", "escalate"):
        assert client.get(pages[name]).status_code == 200
    assert "lab_ops_severity" in client.get(pages["escalate"]).content.decode()
    assert lab.capability_calls == 1
    # The module is switched off in Lab Ops. Pages offer the request for up to a minute more,
    # but saving one asks Lab Ops again and is refused.
    lab.enabled = False
    assert "lab_ops_severity" in client.get(pages["escalate"]).content.decode()
    assert lab.capability_calls == 1
    data = {"expected_revision": investigation.revision, "severity": "minor", "step": "record"}
    endpoint = pages["investigation_nonconformance"] + "?lab_ops=request"
    assert client.post(endpoint, data).status_code == 422
    assert lab.capability_calls == 2 and not LabOpsRequest.objects.exists()
    # The refusal is the answer pages now use, and the next minute's answer is asked for again.
    assert "lab_ops_severity" not in client.get(pages["escalate"]).content.decode()
    assert lab.capability_calls == 2
    lab.enabled = True
    cache.delete(lab_ops._capability_key(LAB))  # as after CAPABILITY_SECONDS
    assert "lab_ops_severity" in client.get(pages["escalate"]).content.decode()
    assert lab.capability_calls == 3 and lab_ops.CAPABILITY_SECONDS == 60
    assert TOKEN not in lab_ops._capability_key(LAB)


# Retries -----------------------------------------------------------------------------------


def test_retries_wait_longer_after_each_failure(queued, lab):
    investigation, item = queued
    assert [handoff.retry_delay(n).total_seconds() / 60 for n in (1, 2, 3, 6, 7, 8, 500)] == [
        1,
        2,
        4,
        32,
        60,
        60,
        60,
    ]
    lab.status = 401
    waits = []
    for attempt in (1, 2, 3):
        before = timezone.now()
        assert handoff.deliver_waiting() == 1
        waiting = fresh(item)
        assert waiting.attempts == attempt and waiting.waiting
        waits.append(round((waiting.next_attempt_at - before).total_seconds() / 60))
        assert handoff.deliver_waiting() == 0  # not due
        LabOpsRequest.objects.filter(pk=item.pk).update(next_attempt_at=timezone.now())
    assert waits == [1, 2, 4] and len(lab.requests) == 3
    LabOpsRequest.objects.filter(pk=item.pk).update(attempts=40)
    assert handoff.deliver_waiting() == 1
    capped = fresh(item)
    assert capped.next_attempt_at - timezone.now() <= handoff.RETRY_CAP
    assert capped.next_attempt_at - timezone.now() > handoff.RETRY_CAP / 2
    with pytest.raises(DatabaseError, match="never uncounted"), transaction.atomic():
        LabOpsRequest.objects.filter(pk=item.pk).update(attempts=1)
    lab.status = 201
    LabOpsRequest.objects.filter(pk=item.pk).update(next_attempt_at=timezone.now())
    assert handoff.deliver_waiting() == 1
    assert fresh(item).number == RECEIPT["number"] and len(lab.receipts) == 1


def test_one_failing_attempt_does_not_hold_the_run(queued, lab, people, make_lot, caplog):
    investigation, first = queued
    lot, sample = make_lot("SYN-LOT-2")
    created, _ = services.assign_tests(actor=people["analyst"], sample=sample, reason="Tests")
    other = investigate(people, (lot, sample, {t.test_code: t for t in created}))
    second = handoff.request_from_record(
        actor=people["reviewer"],
        subject=other,
        expected_revision=other.revision,
        severity="minor",
    )
    assert first.next_attempt_at < second.next_attempt_at  # the failing one sorts first
    original = handoff.record_event

    def reject(**kwargs):
        if kwargs["obj"].pk == investigation.pk:
            raise RuntimeError(f"Synthetic audit failure {TOKEN}")
        original(**kwargs)

    for run in (1, 2):  # every run, not only the first
        with pytest.MonkeyPatch.context() as patch:
            patch.setattr(handoff, "record_event", reject)
            if run == 1:
                assert handoff.deliver_run() == (1, 1)
            else:
                LabOpsRequest.objects.filter(pk=first.pk).update(next_attempt_at=timezone.now())
                with pytest.raises(CommandError, match="1 Lab Ops delivery attempt"):
                    call_command("deliver_lab_ops_requests", stdout=StringIO())
        held = fresh(first)
        assert not held.number and held.attempts == run and held.failure == handoff.INTERRUPTED
        assert held.next_attempt_at > timezone.now()
        assert fresh(second).number == RECEIPT["number"]
    assert f"request {first.pk} could not be recorded (RuntimeError)" in caplog.text
    assert TOKEN not in caplog.text
    assert not AuditEvent.objects.filter(
        action="nonconformance.lab_ops_delivery", object_id=str(investigation.pk)
    ).exists()
    LabOpsRequest.objects.filter(pk=first.pk).update(next_attempt_at=timezone.now())
    assert handoff.deliver_run() == (1, 0)
    assert fresh(first).number == RECEIPT["number"]
    # Lab Ops saw the first request three times under one key and the second once.
    keys = [key for key, _ in lab.requests]
    assert keys.count(str(first.key)) == 3 and keys.count(str(second.key)) == 1


# The reserved account ----------------------------------------------------------------------


@pytest.mark.parametrize("change", ["is_staff", "permission", "is_active", "group"])
def test_delivery_refuses_a_reserved_account_that_gained_access(queued, lab, people, change):
    _, item = queued
    lab.status = 500
    assert handoff.deliver_waiting() == 1  # creates the account
    account = type(people["quality"]).objects.get(username=handoff.ACCOUNT)
    assert not (account.is_staff or account.is_active or account.is_superuser)
    if change == "permission":
        account.user_permissions.add(Permission.objects.first())
    elif change == "group":
        account.groups.add(people["quality"].groups.first())
    else:
        setattr(account, change, True)
        account.save(update_fields=[change])
    LabOpsRequest.objects.filter(pk=item.pk).update(next_attempt_at=timezone.now())
    lab.status = 201
    with pytest.raises(ValidationError, match="not a system account"):
        handoff.deliver_waiting()
    with pytest.raises(CommandError, match="not a system account"):
        call_command("deliver_lab_ops_requests", stdout=StringIO())
    assert len(lab.requests) == 1 and not fresh(item).number
