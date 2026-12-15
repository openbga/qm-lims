"""Instrument check lifecycles, entry gates, retained evidence and signed assessment."""

from datetime import datetime, time, timedelta

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.urls import reverse
from django.utils import timezone

from analytical.contracts import WorkRefused
from core.models import AuditEvent, ElectronicSignature, PINCredential
from laboratory import check_status, services
from laboratory import instrument_checks as checks
from laboratory.eligibility import (
    affected_uses,
    equipment_eligibility,
    equipment_filter,
    equipment_queryset,
    equipment_status,
)
from laboratory.models import CheckReading, InstrumentCheck, InstrumentCheckPlan, ResourceUse
from tests import test_calculation_bench_journey as bench
from tests.test_instrument_readings import connect, encoded, sics

from .helpers import PIN, make_equipment, qualify_analyst, run_interleaved

pytestmark = pytest.mark.django_db(transaction=True)
POINT = {"expected": "100.000", "tolerance": "0.010", "unit": "g", "reference": "Weight set"}
READ = {"reference": "SYN-WT-100", "value": "100.010"}


def draft(people, item, **changes):
    args = {
        "equipment": item,
        "actor": people["quality"],
        "points": [POINT],
        "interval_days": 1,
        "blocks_use": True,
        "reason": "Synthetic check",
        "expected_version": item.check_plans.count(),
    }
    return checks.draft_plan(**(args | changes))


def approve(people, plan, **changes):
    args = {
        "actor": people["quality2"],
        "plan": plan,
        "expected_revision": plan.revision,
        "pin": PIN,
        "reason": "Check reviewed",
    }
    return checks.approve_plan(**(args | changes))


def record(people, plan, **changes):
    args = {"actor": people["analyst"], "plan": plan, "readings": [READ], "expected_latest": None}
    return checks.record_check(**(args | changes))


def test_approval_is_independent_current_and_signed_with_every_point(people):
    item = make_equipment(people)
    with pytest.raises(PermissionDenied):
        draft(people, item, actor=people["admin"])
    for bad in ({"points": []}, {"points": [POINT | {"tolerance": "-1"}]}, {"interval_days": 0}):
        with pytest.raises(ValidationError):
            draft(people, item, **bad)
    plan = draft(people, item, points=[POINT, POINT | {"expected": "200.000"}])
    assert equipment_eligibility(item).ok
    author = people["quality"]
    author.groups.add(Group.objects.get(name="analyst"))
    with pytest.raises(PermissionDenied):
        approve(people, plan, actor=author)
    with pytest.raises(ValidationError):
        approve(people, plan, expected_revision=0)
    with pytest.raises(ValidationError):
        approve(people, plan, pin="00000000")
    assert PINCredential.objects.get(user=people["quality2"]).failures == 1
    assert not check_status.current_plans().exists()
    signed = approve(people, plan)
    sig = ElectronicSignature.objects.get(object_type="laboratory.instrumentcheckplan")
    assert sig.signer == people["quality2"] and sig.content["points"] == signed.points
    assert sig.revision == signed.revision == 2 and sig.audit_event.action == "signed.approved"
    with pytest.raises(ValidationError):
        record(people, signed)  # missing the second point
    entry = record(people, signed, readings=[READ, READ | {"value": "199.990"}])
    assert entry.passed and equipment_eligibility(item).ok
    with pytest.raises(ValidationError):
        draft(people, item, expected_version=0)
    pending = draft(people, item)
    next_plan = draft(people, item)
    with pytest.raises(ValidationError):
        approve(people, pending)
    assert check_status.current_plans().get() == signed
    approve(people, next_plan)
    assert not equipment_eligibility(item).ok
    with pytest.raises(ValidationError):
        record(people, signed, readings=[READ, READ], expected_latest=entry.pk)
    with pytest.raises(DatabaseError), transaction.atomic():
        InstrumentCheckPlan.objects.filter(pk=signed.pk).update(blocks_use=False)


def test_checks_gate_real_result_entry_and_keep_originals(people, django_user_model):
    data = bench.build_world(django_user_model)
    test = bench.assign_water(data)
    item = data["equipment"]
    plan = approve(people, draft(people, item))

    def enter(index):
        return bench.record(data, test, bench.REPLICATES[index])

    with pytest.raises(WorkRefused, match="Missing required instrument check"):
        enter(0)
    assert not ResourceUse.objects.filter(equipment=item).exists()
    assert equipment_filter(equipment_queryset(), "check_required").get() == item
    assert equipment_status(equipment_queryset().get(pk=item.pk))[0] == "Check required"
    with pytest.raises(PermissionDenied):
        record(people, plan, actor=people["quality"])
    entry = record(people, plan)
    assert equipment_filter(equipment_queryset(), "ready").filter(pk=item.pk).exists()
    observation = enter(0)
    assert observation.eligibility["equipment"][0]["instrument_check"]["entry"] == entry.pk
    with pytest.raises(ValidationError):
        record(people, plan)
    with pytest.raises(ValidationError):
        record(people, plan, expected_latest=entry.pk, corrects=entry)
    change = dict(corrects=entry, expected_latest=entry.pk, reason="Transcription")
    correction = record(people, plan, readings=[READ | {"value": "100.01000001"}], **change)
    assert not correction.passed and correction.checked_at == entry.checked_at
    entry.refresh_from_db()
    assert entry.passed and entry.correction == correction
    with pytest.raises(ValidationError):
        record(people, plan, **change)
    with pytest.raises(DatabaseError), transaction.atomic():
        InstrumentCheck.objects.filter(pk=entry.pk).update(passed=False)
    item.refresh_from_db()
    assert item.state == "out_of_service"
    with pytest.raises(WorkRefused, match="out of service"):
        enter(1)
    assert affected_uses(item).get().context_id == str(test.pk)
    assert AuditEvent.objects.get(action="instrument_check.corrected").reason == "Transcription"
    assert AuditEvent.objects.get(action="equipment.out_of_service").actor == people["analyst"]


@pytest.mark.parametrize("days, blocks", [(1, True), (3, True), (1, False)])
def test_interval_uses_local_calendar_and_corrections_do_not_renew(people, days, blocks):
    item = make_equipment(people)
    plan = approve(people, draft(people, item, interval_days=days, blocks_use=blocks))
    assert equipment_eligibility(item).ok is not blocks
    entry = record(people, plan)
    due = timezone.localdate(entry.checked_at) + timedelta(days=days)
    boundary = timezone.make_aware(datetime.combine(due, time.min))
    assert equipment_eligibility(item, boundary - timedelta(microseconds=1)).ok
    assert equipment_eligibility(item, boundary).ok is not blocks
    assert check_status.current_plans().get().due_on == due
    assert equipment_filter(equipment_queryset(due), "check_required", due).exists() == blocks


def test_impact_only_includes_work_since_last_pass_and_stays_until_signed(people):
    item = make_equipment(people)
    analyst = people["analyst"]
    qualify_analyst(people, analyst)

    def use(number):
        return services.authorize_use(
            actor=analyst,
            context_type="quality.sample",
            context_id=number,
            activity="HPLC-ASSAY",
            equipment=[item],
            reason="Synthetic use",
        )[0]

    use(1)
    plan = approve(people, draft(people, item, blocks_use=False))
    first = record(people, plan)
    used = use(2)
    failure = record(people, plan, expected_latest=first.pk, readings=[READ | {"value": "99.98"}])
    item.refresh_from_db()
    assert item.state == "out_of_service"
    assert list(affected_uses(item)) == [used]
    signed = {
        "equipment": item,
        "actor": people["quality2"],
        "pin": PIN,
        "expected_revision": item.revision,
        "assessed_checks": [str(failure)],
        "impact_assessment": "Reviewed affected work",
    }
    # A second analyst who also holds quality cannot assess their own failed
    # check, even though someone else took the instrument out of service.
    other = people["analyst2"]
    other.groups.add(Group.objects.get(name="quality"))
    second = record(
        people, plan, actor=other, expected_latest=failure.pk, readings=[READ | {"value": "99.98"}]
    )
    with pytest.raises(PermissionDenied, match="own failed instrument check"):
        services.return_to_service(**(signed | {"actor": other}))

    with pytest.raises(ValidationError, match="changed while you assessed"):
        services.return_to_service(**signed)
    record(people, plan, expected_latest=second.pk)
    item.refresh_from_db()
    assert item.state == "out_of_service" and list(affected_uses(item)) == [used]
    signed["assessed_checks"] = [str(second), str(failure)]
    restored = services.return_to_service(**signed)
    assert restored.state == "in_service" and not affected_uses(restored).exists()
    event = AuditEvent.objects.get(action="signed.approved", object_type="laboratory.equipment")
    assert str(second) in event.reason and str(failure) in event.reason


def test_device_reading_belongs_to_the_point_person_and_connection(people):
    item = make_equipment(people)
    connection = connect(people["quality"], item)
    plan = approve(people, draft(people, item))

    def take(text):
        return checks.take_reading(
            actor=people["analyst"],
            plan=plan,
            position=1,
            connection_id=connection.pk,
            response=encoded(sics(text)),
        )

    with pytest.raises(ValidationError):
        take("S S   100.010 mg")
    stale = take("S S   100.010 g")
    reading = take("S S   100.010 g")
    assert reading.passed and reading.response == sics("S S   100.010 g")
    raw = {
        "read_by": reading.read_by,
        "position": reading.position,
        "plan": plan,
        "unit": reading.unit,
        "value_text": reading.value_text,
        "passed": reading.passed,
        "response": reading.response,
        "request": reading.request,
        "connection": reading.connection,
    }
    for invalid in ({"passed": False}, {"unit": "mg"}, {"position": 0}, {"position": 2}):
        with pytest.raises(DatabaseError), transaction.atomic():
            CheckReading.objects.create(**(raw | invalid))
    rows = [READ | {"capture": reading.pk}]
    with pytest.raises(ValidationError):
        record(people, plan, readings=rows, actor=people["analyst2"])
    with pytest.raises(ValidationError):
        record(people, plan, readings=[rows[0] | {"value": "100.01"}])
    entry = record(people, plan, readings=rows)
    reading.refresh_from_db()
    assert reading.entry == entry and entry.checked_at == reading.read_at
    with pytest.raises(ValidationError, match="Read again"):
        record(people, plan, readings=[READ | {"capture": stale.pk}], expected_latest=entry.pk)
    with pytest.raises(ValidationError):
        record(people, plan, readings=rows, expected_latest=entry.pk)
    with pytest.raises(DatabaseError), transaction.atomic():
        CheckReading.objects.filter(pk=reading.pk).update(entry=None)
    unused = take("S S   100.011 g")
    item.refresh_from_db()
    assert item.state == "out_of_service" and unused.entry_id is None
    assert check_status.failed_checks(item)[0][0] == f"Device reading {unused.pk}"
    connect(people["quality"], item, replacing=connection.pk)
    with pytest.raises(ValidationError):
        record(
            people,
            plan,
            readings=[{"value": unused.value_text, "capture": unused.pk, "reference": "SYN-WT"}],
            expected_latest=entry.pk,
        )


def test_forms_keep_signed_points_and_explain_the_decision_before_the_pin(client, people):
    item = make_equipment(people)
    client.force_login(people["quality"])
    url = reverse("laboratory:check_plan_new", args=[item.pk])
    proposal = {
        "expected_version": 0,
        "interval_days": 1,
        "blocks_use": "on",
        "points-TOTAL_FORMS": 2,
        "points-INITIAL_FORMS": 0,
        "reason": "Synthetic daily check",
        **{f"points-0-{k}": v for k, v in POINT.items()},
    }
    assert client.post(url, proposal | {"points-0-tolerance": "-0.01"}).status_code == 422
    assert client.post(url, proposal).status_code == 302
    plan = item.check_plans.get()
    approve_url = reverse("laboratory:check_plan_approve", args=[plan.pk])
    assert (
        checks.OWN_PLAN
        in client.get(reverse("laboratory:equipment_detail", args=[item.pk])).content.decode()
    )
    denial = client.get(approve_url)
    assert denial.status_code == 403 and b'name="pin"' not in denial.content
    client.force_login(people["quality2"])
    assert "100.000 ± 0.010 g" in client.get(approve_url).content.decode()
    assert (
        client.post(
            approve_url,
            {
                "expected_revision": 1,
                "signature_username": "quality2",
                "pin": PIN,
                "reason": "Reviewed",
            },
        ).status_code
        == 302
    )

    client.force_login(people["analyst"])
    detail = reverse("laboratory:equipment_detail", args=[item.pk])
    assert "A passing check is required" in client.get(detail).content.decode()
    entry_url = reverse("laboratory:check_new", args=[plan.pk])
    body = {"reference_1": "SYN-A", "value_1": "100.010"}
    assert client.post(entry_url, body).status_code == 302
    entry = InstrumentCheck.objects.get()
    assert client.post(entry_url, body).status_code == 422
    change_url = reverse("laboratory:check_correct", args=[entry.pk])
    correction = body | {"expected_latest": entry.pk, "value_1": "100.01000001"}
    assert client.post(change_url, correction).status_code == 422
    assert client.post(change_url, correction | {"reason": "SYN correction"}).status_code == 302
    client.force_login(people["auditor"])
    html = client.get(detail).content.decode()
    assert "Out of service" in html and "100.01000001 g" in html
    assert "100.010 g" in html and "Corrects check" in html and "SYN correction" in html
    assert entry_url not in html and "New check version" not in html
    client.force_login(people["quality"])
    return_url = reverse("laboratory:equipment_return", args=[item.pk])
    item.refresh_from_db()
    form = client.get(return_url).context["form"]
    assert form["assessed_checks"].value() == str(entry.correction)
    post = {
        "expected_revision": item.revision,
        "signature_username": "quality",
        "pin": PIN,
        "assessed": form["assessed"].value(),
        "reason": "No uses",
    }
    assert client.post(return_url, post).status_code == 422
    assert (
        client.post(return_url, post | {"assessed_checks": str(entry.correction)}).status_code
        == 302
    )


def test_demo_balances_have_a_passing_check_and_a_signed_return_with_a_check_due(
    settings,
    monkeypatch,
    client,
    django_assert_num_queries,
):
    from core.demo_laboratory.instrument_checks import seed_instrument_checks
    from planning.reminders import reminders
    from tests.demo_laboratory_support import seeded_context

    ctx = seeded_context(settings, monkeypatch, approve=False)
    first, second = seed_instrument_checks(ctx)
    assert equipment_eligibility(first).ok
    assert second.state == "in_service" and not equipment_eligibility(second).ok
    assert check_status.last_return(second)
    client.force_login(ctx.people["analyst"])
    dashboard = client.get(reverse("quality:analyst_dashboard"))
    assert "Instrument checks due today or overdue" in dashboard.content.decode()
    response = client.get(
        reverse("planning:reminders"), {"kind": "instrument_check", "within": "0"}
    )
    assert not response.context["invalid"]
    [reminder] = response.context["page_obj"]
    assert reminder.href == reverse("laboratory:equipment_detail", args=[second.pk])
    assert reminder.status == "Due today"
    # The dashboard requests this one unrestricted kind. The two instruments,
    # approvals and due dates all come from one query, with no role lookup.
    with django_assert_num_queries(1):
        tomorrow = reminders(ctx.day(1), 0, "instrument_check", user=ctx.people["analyst"])
    assert tomorrow == reminders(ctx.day(1), 0, "instrument_check")
    assert {r.label.split(" · ")[0] for r in tomorrow} == {first.asset_id, second.asset_id}
    assert tomorrow[0].status == "Overdue by 1 day"


def test_failed_check_and_concurrent_use_serialize_on_the_instrument(people, monkeypatch):
    item = make_equipment(people)
    plan = approve(people, draft(people, item, blocks_use=False))
    other = people["analyst2"]
    qualify_analyst(people, other)

    results = run_interleaved(
        monkeypatch,
        checks,
        "_stop",
        lambda: record(people, plan, readings=[READ | {"value": "99.98"}]),
        lambda: services.authorize_use(
            actor=other,
            context_type="quality.sample",
            context_id="123",
            activity="HPLC-ASSAY",
            equipment=[item],
            reason="Synthetic concurrent use",
        ),
    )
    assert not results["first"].passed
    assert isinstance(results["second"], services.UseBlocked)
    assert "out of service" in str(results["second"])
    assert not ResourceUse.objects.filter(equipment=item).exists()
    assert AuditEvent.objects.filter(action="resource.use_blocked", actor=other).exists()


def test_database_requires_an_initial_draft_and_an_independently_signed_revision(people):
    from core.services import sign_transition

    item = make_equipment(people)
    author = people["quality"]
    values = dict(
        equipment=item,
        created_by=author,
        points=[POINT],
        version=1,
        interval_days=1,
        blocks_use=True,
    )
    for invalid in (
        {"approved_at": timezone.now()},
        {"revision": 2},
        {"version": 0},
        {"points": []},
        {"points": [POINT] * 21},
        {"points": [POINT | {"expected": "NaN"}]},
        {"points": [POINT | {"tolerance": "-0.01"}]},
        {"points": [POINT | {"reference": " "}]},
        {"points": [POINT | {"unit": ""}]},
        {"points": [{"reference": "SYN"}]},
    ):
        with pytest.raises(DatabaseError), transaction.atomic():
            InstrumentCheckPlan.objects.create(**(values | invalid))
    assert not item.check_plans.exists()

    plan = draft(people, item)
    # The service saves the plan before the signature. PostgreSQL checks both at commit.
    with pytest.raises(DatabaseError, match="independent signature"), transaction.atomic():
        InstrumentCheckPlan.objects.filter(pk=plan.pk).update(
            approved_at=timezone.now(), revision=2
        )
    with pytest.raises(DatabaseError, match="independent signature"):
        sign_transition(
            actor=author,
            pin=PIN,
            obj=plan,
            expected_revision=1,
            permission="quality",
            meaning="approved",
            reason="Synthetic self-signing attempt outside the check service",
            apply=lambda locked: setattr(locked, "approved_at", locked._signing_timestamp),
        )
    assert not check_status.current_plans().exists()
    assert not ElectronicSignature.objects.filter(
        object_type="laboratory.instrumentcheckplan"
    ).exists()
    assert not AuditEvent.objects.filter(
        object_type="laboratory.instrumentcheckplan", action="signed.approved"
    ).exists()
    assert equipment_eligibility(item).ok
    approve(people, plan)
    assert not equipment_eligibility(item).ok


def test_database_recomputes_each_limit_and_the_overall_check_without_rounding(people):
    item = make_equipment(people)
    plan = approve(people, draft(people, item, points=[POINT, POINT]))
    now = timezone.now()
    edge = READ | {"passed": True}
    outside = edge | {"value": "100.01000001", "passed": False}
    values = dict(
        plan=plan,
        checked_at=now,
        recorded_at=now,
        recorded_by=people["analyst"],
        readings=[edge, edge],
        passed=True,
    )
    for invalid in (
        {"checked_at": now + timedelta(days=1)},
        {"readings": [edge]},
        {"readings": [edge, outside]},  # overall pass, failing point
        {"readings": [edge, outside | {"passed": True}]},  # wrong point outcome
        {"passed": False},  # all points pass
        {"readings": [edge, edge | {"passed": False}], "passed": False},
        {"readings": [edge, READ]},
        {"readings": [edge, edge | {"reference": "  "}]},
        {"readings": [edge, {"value": "100", "passed": True}]},
        {"readings": [edge, edge | {"value": "NaN"}]},
        {"readings": [edge, edge | {"value": "100.000000001"}]},
        {"readings": [edge, edge | {"capture": 12345}]},
    ):
        with pytest.raises(DatabaseError), transaction.atomic():
            InstrumentCheck.objects.create(**(values | invalid))
    assert not plan.checks.exists() and not equipment_eligibility(item).ok
    # Both signed tolerance boundaries count, including eight decimal places.
    entry = record(people, plan, readings=[READ, READ | {"value": "99.99000000"}])
    assert entry.passed and equipment_eligibility(item).ok
