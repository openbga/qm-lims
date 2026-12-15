"""Sampling pages: holds, assignment, sampling entry, corrections and role boundaries."""

import re
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from catalog.tests.factories import (
    approve,
    approved_rules,
    approved_specification,
    commit_first_on_save,
    material,
    window,
)
from core.models import AuditEvent
from quality.models import Lot, Sample
from quality.services import receive_lot
from sampling import services
from sampling.models import LotAssignment, SamplingPlan, SamplingPlanRevision, SamplingRecord
from sampling.views import deviation_to_assess
from tests.receipts import on_site_receipt

from .test_services import plan_revision

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def lot(people):
    return receive_lot(
        actor=people["analyst"],
        number="SYN-WEB-LOT",
        material="Synthetic syn-api-001",
        rules=approved_rules(people["author"]),
        reason="Synthetic receipt",
        receipt=on_site_receipt(),
    )


def sampling_data(**overrides):
    data = {
        "reference": "SYN-WEB-S1",
        "sampled_at": (timezone.now() - timedelta(minutes=10)).strftime("%Y-%m-%dT%H:%M"),
        "location": "Booth 2",
        "containers_total": "4",
        "containers_sampled": "3",
        "container_ids": "C1, C2, C4",
        "quantity": "75.5",
        "quantity_unit": "g",
        "deviation": "",
        "reason": "Routine sampling",
    }
    data.update(overrides)
    return data


@pytest.mark.parametrize("name", ["sampling:lots", "sampling:plans"])
@pytest.mark.parametrize("role", ["analyst", "reviewer", "auditor", "author"])
def test_lists_readable(client, people, lot, name, role):
    client.force_login(people[role])
    assert client.get(reverse(name)).status_code == 200


def test_unassigned_lot_shows_hold_and_no_sampling_action(client, people, lot):
    client.force_login(people["analyst"])
    body = client.get(reverse("sampling:lot", args=[lot.pk])).content.decode()
    assert "Applicability hold: no requirements assigned" in body
    assert reverse("sampling:sampling_new", args=[lot.pk]) not in body
    response = client.get(reverse("sampling:sampling_new", args=[lot.pk]))
    assert response.status_code == 302
    listing = client.get(reverse("sampling:lots"), {"status": "none"}).content.decode()
    assert "SYN-WEB-LOT" in listing


def test_assign_hold_then_ready_then_sample_and_correct(client, people, lot):
    mat = material(people["author"])
    client.force_login(people["analyst"])
    assign_url = reverse("sampling:assign", args=[lot.pk])
    form = client.get(assign_url)
    assert f'value="{mat.pk}" selected' in form.content.decode()
    held = client.post(
        assign_url, {"material": mat.pk, "stage": "incoming", "scopes": "general", "reason": "x"}
    )
    assert held.status_code == 302
    detail = client.get(reverse("sampling:lot", args=[lot.pk])).content.decode()
    assert "Applicability hold" in detail and "No specification exists" in detail

    approved_specification(people["author"], people["approver"], mat)
    approve(plan_revision(people["author"], mat), people["approver"])
    client.post(
        assign_url,
        {"material": mat.pk, "stage": "incoming", "scopes": "general", "reason": "Resolved"},
    )
    assert LotAssignment.objects.filter(lot=lot).count() == 2
    detail = client.get(reverse("sampling:lot", args=[lot.pk])).content.decode()
    assert "Required tests frozen" in detail and "Earlier requirement assignments" in detail

    new_url = reverse("sampling:sampling_new", args=[lot.pk])
    short = client.post(new_url, sampling_data(containers_sampled="1"))
    assert short.status_code == 422
    assert "Record a deviation" in short.content.decode()
    assert "C1, C2, C4" in short.content.decode()
    ok = client.post(new_url, sampling_data())
    assert ok.status_code == 302
    record = SamplingRecord.objects.get()
    assert record.containers_required == 3

    correct_url = reverse("sampling:sampling_correct", args=[record.pk])
    data = sampling_data(container_ids="C1, C3, C4", reason="Transcription error")
    data.pop("reference")
    assert client.post(correct_url, data).status_code == 302
    detail = client.get(reverse("sampling:lot", args=[lot.pk])).content.decode()
    assert "Corrected" in detail and f"Corrects record {record.pk}" in detail


@pytest.mark.parametrize("role", ["reviewer", "auditor", "admin"])
def test_sampling_actions_denied(client, people, lot, role):
    client.force_login(people[role])
    assert client.get(reverse("sampling:assign", args=[lot.pk])).status_code == 403
    assert client.get(reverse("sampling:sampling_new", args=[lot.pk])).status_code == 403
    assert client.get(reverse("sampling:plan_new")).status_code == 403


def test_plan_approval_web_blocks_author(client, people):
    mat = material(people["author"])
    revision = plan_revision(people["author"], mat)
    client.force_login(people["author"])
    assert client.get(reverse("sampling:plan_approve", args=[revision.pk])).status_code == 403
    body = client.get(reverse("sampling:plan", args=[revision.plan_id])).content.decode()
    assert "Another quality approver must sign this draft." in body


def test_ineligible_action_pages_redirect_on_get(client, people, lot):
    from quality.models import Lot

    Lot.objects.filter(pk=lot.pk).update(state="released")
    client.force_login(people["analyst"])
    response = client.get(reverse("sampling:assign", args=[lot.pk]))
    assert response.status_code == 302


def _plan_data(code, mat):
    start, end = window()
    return {
        "code": code,
        "title": "Synthetic race plan",
        "material": mat.pk,
        "stage": "incoming",
        "basis": "sqrt_plus_one",
        "parameter": "",
        "minimum_quantity": "50",
        "quantity_unit": "g",
        "instructions": "Sample from the top third.",
        "rationale": "Synthetic plan for testing only.",
        "effective_from": start.strftime("%Y-%m-%dT%H:%M"),
        "effective_until": end.strftime("%Y-%m-%dT%H:%M"),
        "reason": "New",
    }


def _ready_for_sampling(people, lot):
    mat = material(people["author"])
    approved_specification(people["author"], people["approver"], mat)
    approve(plan_revision(people["author"], mat), people["approver"])
    services.assign_requirements(
        actor=people["analyst"], lot=lot, material=mat, stage="incoming", reason="Ready"
    )


@pytest.mark.parametrize("version", [False, True], ids=["new-plan", "new-version"])
def test_parameter_required_marker_on_initial_render(client, people, version):
    author = people["author"]
    client.force_login(author)
    if version:
        existing = plan_revision(author, material(author))
        url = reverse("sampling:plan_version_new", args=[existing.plan_id])
    else:
        url = reverse("sampling:plan_new")
    response = client.get(url)
    assert response.status_code == 200
    assert_parameter_required(response, True)
    assert 'value="fixed" selected' in str(response.context["form"]["basis"])


@pytest.mark.parametrize(
    ("basis", "parameter", "error"),
    [
        ("fixed", "", "Enter a positive count or percentage."),
        ("percent", "", "Enter a positive count or percentage."),
        ("sqrt_plus_one", "1", "This basis takes no parameter."),
        ("all", "1", "This basis takes no parameter."),
    ],
)
def test_parameter_required_marker_after_refusal(client, people, basis, parameter, error):
    author = people["author"]
    client.force_login(author)
    data = _plan_data("syn-required-marker", material(author))
    response = client.post(
        reverse("sampling:plan_new"), data | dict(basis=basis, parameter=parameter)
    )
    assert response.status_code == 422
    assert response.context["form"].errors["parameter"] == [error]
    assert_parameter_required(response, basis in {"fixed", "percent"})


def assert_parameter_required(response, required):
    label = re.search(r'<label [^>]*for="id_parameter">Parameter(.*?)</label>', response.text)
    marker = '<span class="vr-req" aria-hidden="true">*</span>'
    assert label and (marker in label[1]) == required
    assert ('aria-required="true"' in str(response.context["form"]["parameter"])) == required


@pytest.mark.parametrize("kind", ["plan code", "plan applicability", "sample reference"])
def test_concurrent_duplicate_is_a_form_error(client, people, lot, monkeypatch, kind):
    """A plan or sample reference committed by another request after every check of this one
    has passed is caught by its constraint and shown as a conflict; nothing of this one is saved."""
    author, analyst = people["author"], people["analyst"]
    if kind == "sample reference":
        _ready_for_sampling(people, lot)
        other = receive_lot(
            actor=analyst,
            number="SYN-WEB-LOT-2",
            material="Synthetic syn-api-001",
            rules=lot.rules,
            reason="Synthetic receipt",
            receipt=on_site_receipt(),
        )
        user, model = analyst, Sample
        url, data = reverse("sampling:sampling_new", args=[lot.pk]), sampling_data()

        def competitor():
            Sample.objects.create(
                lot=other, reference="SYN-WEB-S1", collected_at=timezone.now(), created_by=analyst
            )
    else:
        mat, elsewhere = material(author), material(author, code="syn-api-002")
        user, model = author, SamplingPlan
        url, data = reverse("sampling:plan_new"), _plan_data("plan-race", mat)
        code, target = ("plan-race", elsewhere) if kind == "plan code" else ("plan-o", mat)

        def competitor():
            SamplingPlan.objects.create(
                code=code,
                title="Other request",
                material=target,
                stage="incoming",
                created_by=author,
            )

    commit_first_on_save(monkeypatch, model, competitor)
    before = AuditEvent.objects.count(), Lot.objects.get(pk=lot.pk).revision
    client.force_login(user)
    response = client.post(url, data)
    assert response.status_code == 422
    assert "Another request saved a conflicting record" in response.content.decode()
    assert model.objects.count() == 1
    assert (
        not SamplingRecord.objects.exists()
        and not SamplingPlanRevision.objects.filter(plan__code="plan-race").exists()
    )
    assert (AuditEvent.objects.count(), Lot.objects.get(pk=lot.pk).revision) == before


def test_unexpected_unique_violation_while_sampling_is_raised(client, people, lot, monkeypatch):
    """A unique violation outside the expected duplicates (a repeated audit event id) is an
    integrity fault: it is raised, not shown as a conflict, and the sampling rolls back."""
    from django.db import IntegrityError

    _ready_for_sampling(people, lot)
    real = services.record_event

    def record_event(**kwargs):
        event = real(**kwargs)
        AuditEvent.objects.create(
            id=event.id,
            actor=event.actor,
            action=event.action,
            object_type=event.object_type,
            object_id=event.object_id,
        )
        return event

    monkeypatch.setattr(services, "record_event", record_event)
    client.force_login(people["analyst"])
    with pytest.raises(IntegrityError, match="core_auditevent_pkey"):
        client.post(reverse("sampling:sampling_new", args=[lot.pk]), sampling_data())
    assert not Sample.objects.exists() and not SamplingRecord.objects.exists()


def test_lot_list_shows_the_lot_status_and_a_deviation_awaiting_assessment(client, people, lot):
    _ready_for_sampling(people, lot)
    client.force_login(people["analyst"])
    url = reverse("sampling:lots")

    def rows(**query):  # the table only: the Status filter's options name the status too
        html = client.get(url, query).content.decode()
        return re.sub(r"<select.*?</select>", "", html, flags=re.S)

    page = rows()
    assert "Quarantine" in page and "Awaiting quality assessment" not in page
    assert lot.number not in rows(status="deviation")
    recorded = client.post(
        reverse("sampling:sampling_new", args=[lot.pk]),
        sampling_data(deviation="Two containers damaged (synthetic)."),
    )
    assert recorded.status_code == 302
    assert "Awaiting quality assessment" in rows()
    # The dashboard's "Sampling deviations to assess" opens this filter.
    assert client.get(url, {"status": "deviation"}).context["page_obj"].paginator.count == 1
    # The quality dashboard's oldest deviation: when the record awaiting assessment was made.
    assert deviation_to_assess().get().waiting_since == SamplingRecord.objects.get().recorded_at


@pytest.mark.parametrize("assigned", [False, True])
def test_add_sample_remains_available_without_a_hold_or_inspection(client, people, lot, assigned):
    if assigned:
        author, approver = people["author"], people["approver"]
        mat = material(author)
        approved_specification(author, approver, mat)
        approve(plan_revision(author, mat), approver)
        assignment = services.assign_requirements(
            actor=people["analyst"],
            lot=lot,
            material=mat,
            stage="incoming",
            reason="Ordinary sampling plan",
        )
        assert assignment.status == "ready"
    client.force_login(people["analyst"])
    direct = reverse("quality:sample_new", args=[lot.pk])
    detail = reverse("quality:lot_detail", args=[lot.pk])
    assert f'href="{direct}"' in client.get(detail).content.decode()
    assert client.get(direct).status_code == 200
    response = client.post(
        direct,
        {
            "reference": "SYN-ORDINARY",
            "collected_at": timezone.now().strftime("%Y-%m-%dT%H:%M"),
            "reason": "Sample identity",
        },
    )
    assert response.status_code == 302 and response.url == detail
    assert lot.samples.get().reference == "SYN-ORDINARY"


def test_distinguish_repeated_hour_on_a_held_sampling_request(client, people, lot):
    from unittest.mock import patch

    from django.utils.html import strip_tags

    from tests.test_record_times import EARLY, LATE, ZONE

    mat = material(people["author"])
    client.force_login(people["analyst"])
    path = reverse("sampling:lot", args=[lot.pk])
    for stamp, offset in ((EARLY, "-04:00"), (LATE, "-05:00")):
        with patch.object(timezone, "now", return_value=stamp):
            assignment = services.assign_requirements(
                actor=people["analyst"],
                lot=lot,
                material=mat,
                stage="incoming",
                scope="general",
                reason="Synthetic repeated hour",
            )
        assert assignment.status == "hold" and assignment.assigned_at == stamp
        with timezone.override(ZONE):
            page = client.get(path)
        assert page.status_code == 200
        html = page.content.decode()
        assert f"01:30 UTC{offset} · {ZONE}" in strip_tags(html)
        facts = html.split(">Requested</dt>", 1)[1].split("</dl>", 1)[0]
        assert f"01:30 UTC{offset} · {ZONE}" in strip_tags(facts)
        assert f'datetime="2026-11-01T01:30:42.123456{offset}"' in facts
