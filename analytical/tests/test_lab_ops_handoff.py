"""PostgreSQL handoff tests against a local double of the Lab Ops inbound API."""

import json
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import StringIO
from threading import Event, Thread
from uuid import UUID

import pytest
import requests
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.db import close_old_connections, connections
from django.utils import timezone

from core.models import AuditEvent, ElectronicSignature
from nonconformances import handoff
from nonconformances.models import LabOpsRequest

from .conftest import fresh, login
from .test_nonconformance import conclude, investigate
from .test_nonconformance_views import FIELDS, urls

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("plain_static")]
LAB = "https://lab.example.invalid"
QM = "https://qm.example.invalid"
TOKEN = "synthetic-token-echo-sentinel"
RECEIPT = {"number": "NC-000123", "status": "open", "url": LAB + "/quality/nonconformances/123/"}


class Double:
    enabled = True
    status = 201
    hold = False
    timeout = False

    def __init__(self):
        self.requests = []
        self.receipts = {}
        self.entered = Event()
        self.release = Event()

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
        return 201, RECEIPT


@pytest.fixture
def lab(settings, monkeypatch):
    settings.LAB_OPS_BASE_URL = LAB
    settings.LAB_OPS_QM_BASE_URL = QM
    settings.LAB_OPS_TOKEN = TOKEN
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
            assert self.path == "/api/v1/capabilities/"
            assert self.headers["Authorization"] == f"Bearer {TOKEN}"
            self.reply(200, {"modules": {"nonconformance": double.enabled}, "scopes": ["nc.open"]})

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
        with pytest.raises(RuntimeError, match="Synthetic commit failure"):
            handoff.deliver_waiting()
    assert not fresh(item).number
    assert call_command("deliver_lab_ops_requests", stdout=StringIO()) is None
    receipt = fresh(item)
    assert receipt.number == RECEIPT["number"] and receipt.link == RECEIPT["url"]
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
    endpoint = urls(investigation)["investigation_nonconformance"] + "?lab_ops=request"
    request_data = {"expected_revision": investigation.revision, "severity": "critical"}
    login(client, people["analyst"])
    assert client.post(endpoint, request_data).status_code == 403
    login(client, people["reviewer"])
    form = client.get(endpoint).content.decode()
    assert 'name="pin"' not in form and 'name="severity"' in form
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
    assert fresh(item).cancelled_at and handoff.deliver_waiting() == 0
    assert not lab.requests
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
    from django.db import DatabaseError, transaction

    from nonconformances import lab_ops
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
    from django.db import DatabaseError, transaction

    investigation, item = queued
    fake = item.frozen() | {"request": item.pk + 1}
    with pytest.raises(DatabaseError, match="A kept nonconformance"), transaction.atomic():
        type(investigation).objects.filter(pk=investigation.pk).update(
            phase="closed", outcome="confirmed", closed_at=timezone.now(), nonconformance=fake
        )
    assert fresh(investigation).is_open
