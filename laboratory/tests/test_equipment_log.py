"""Equipment log, attached evidence and verification after work."""

import hashlib
from datetime import datetime, timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import DatabaseError, connection, transaction
from django.db.migrations.loader import MigrationLoader
from django.utils import timezone

from analytical.contracts import WorkRefused
from core.models import AuditEvent
from laboratory import equipment_work as work
from laboratory import services
from laboratory.eligibility import (
    equipment_eligibility,
    equipment_filter,
    equipment_queryset,
    equipment_status,
)
from laboratory.models import Equipment, EquipmentWork, ResourceUse, ServiceReport
from tests import test_calculation_bench_journey as bench

from .helpers import PIN, accept_new_calibration, make_equipment
from .test_instrument_checks import READ, approve, draft, record

pytestmark = pytest.mark.django_db(transaction=True)


def repair(people, item, **changes):
    item.refresh_from_db()
    values = dict(
        actor=people["analyst"],
        equipment=item,
        expected_revision=item.revision,
        kind="repair",
        performed_at=timezone.now(),
        description="Replaced display",
        provider="Synthetic Service",
        requires_check=True,
    )
    return work.record_work(**(values | changes))


def upload(data=b"synthetic report"):
    return SimpleUploadedFile("service.html", data, content_type="text/html")


def identity(people, item, **changes):
    values = dict(
        actor=people["quality"],
        equipment=item,
        expected_revision=item.revision,
        manufacturer="Synthetic Instruments",
        model="B100",
        serial_number="SN-012",
        reason="Checked nameplate",
    )
    return work.change_identity(**(values | changes))


def test_identity_requires_quality_a_reason_and_a_current_revision(people):
    item = make_equipment(people)
    for who in ("admin", "analyst", "reviewer"):
        with pytest.raises(PermissionDenied):
            identity(people, item, actor=people[who])
    with pytest.raises(ValidationError):
        identity(people, item, reason="   ")
    with pytest.raises(ValidationError):
        identity(people, item, manufacturer="", model="", serial_number="")
    changed = identity(people, item)
    assert changed.revision == item.revision + 1
    event = AuditEvent.objects.get(action="equipment.identity_changed")
    assert event.actor == people["quality"] and event.reason == "Checked nameplate"
    assert event.before["serial_number"] == "" and event.after["serial_number"] == "SN-012"
    with pytest.raises(ValidationError, match="changed"):
        identity(people, item)
    with pytest.raises(DatabaseError), transaction.atomic():
        Equipment.objects.filter(pk=item.pk).update(
            model="unaudited", revision=changed.revision + 1
        )
    with pytest.raises(DatabaseError), transaction.atomic():
        Equipment.objects.filter(pk=item.pk).update(asset_id="other")
    cleared = identity(people, changed, model="", serial_number="", manufacturer="")
    assert cleared.serial_number == ""


def test_a_database_clock_ahead_of_the_application_refuses_no_valid_change(people, monkeypatch):
    """The database server's clock is not the application's. With the application an hour
    behind, a report stored with its work and an audited identity change are still accepted."""
    item = make_equipment(people)
    real = timezone.now
    monkeypatch.setattr(timezone, "now", lambda: real() - timedelta(hours=1))
    entry = repair(people, item, report=upload())
    item.refresh_from_db()
    changed = identity(people, item)
    monkeypatch.undo()
    assert changed.serial_number == "SN-012"
    # The report's time is the database's, not the application's hour-old one.
    assert entry.report.uploaded_at > timezone.now() - timedelta(minutes=5)
    event = AuditEvent.objects.get(action="equipment.identity_changed")
    assert event.occurred_at < timezone.now() - timedelta(minutes=55)


def test_a_report_stored_earlier_cannot_support_new_work(people):
    item = make_equipment(people)
    content = b"synthetic report"
    stored = ServiceReport.objects.create(
        filename="service.html",
        content=content,
        size=len(content),
        sha256=hashlib.sha256(content).hexdigest(),
        uploaded_by=people["analyst"],
    )
    assert isinstance(stored.uploaded_at, datetime)  # read back from the database
    with pytest.raises(DatabaseError, match="stored with the work"), transaction.atomic():
        EquipmentWork.objects.create(
            equipment=item,
            kind="repair",
            performed_at=timezone.now(),
            recorded_by=people["analyst"],
            description="Test",
            provider="External",
            requires_check=False,
            report=stored,
        )
    assert not EquipmentWork.objects.exists()


def test_the_audit_entry_of_an_earlier_identity_change_does_not_cover_a_later_one(people):
    item = make_equipment(people)
    changed = identity(people, item)
    cleared = identity(people, changed, manufacturer="", model="", serial_number="")
    # The same identity as the first change, at a later revision: its entry names another one.
    with pytest.raises(DatabaseError, match="reasoned audit entry"), transaction.atomic():
        Equipment.objects.filter(pk=item.pk).update(
            manufacturer="Synthetic Instruments",
            model="B100",
            serial_number="SN-012",
            revision=cleared.revision + 1,
        )
    # Nor can the revision be set back so that the first entry fits again.
    with pytest.raises(DatabaseError, match="never goes back"), transaction.atomic():
        Equipment.objects.filter(pk=item.pk).update(revision=item.revision)
    cleared.refresh_from_db()
    assert cleared.serial_number == "" and cleared.revision == item.revision + 2


def test_previous_version_can_register_equipment_during_deployment(people):
    apps = (
        MigrationLoader(connection).project_state([("laboratory", "0019_instrument_checks")]).apps
    )
    previous = apps.get_model("laboratory", "Equipment")
    registered = previous.objects.create(
        asset_id="SYN-OVERLAP",
        description="Synthetic check balance",
        category="balance",
        created_by_id=people["analyst"].pk,
    )
    item = Equipment.objects.get(pk=registered.pk)
    assert item.manufacturer == item.model == item.serial_number == ""


def test_a_real_result_needs_a_later_pass_and_keeps_its_evidence(people, django_user_model):
    data = bench.build_world(django_user_model)
    test = bench.assign_water(data)
    item = data["equipment"]
    plan = approve(people, draft(people, item, blocks_use=False))
    initial = record(people, plan)
    entry = repair(people, item, performed_at=initial.checked_at, report=upload())
    assert item.state == "in_service"
    assert not equipment_eligibility(item).ok  # Equal times are insufficient.
    assert equipment_filter(equipment_queryset(), "check_required").get() == item
    assert equipment_status(equipment_queryset().get(pk=item.pk))[0] == "Check after repair"
    for key in ("ready", "due_soon"):
        assert not equipment_filter(equipment_queryset(), key).filter(pk=item.pk).exists()
    correction = record(
        people, plan, corrects=initial, expected_latest=initial.pk, reason="Transcription"
    )
    assert correction.checked_at == initial.checked_at
    with pytest.raises(WorkRefused, match="After this repair"):
        bench.record(data, test, bench.REPLICATES[0])
    assert not ResourceUse.objects.filter(equipment=item).exists()
    passing = record(people, plan, expected_latest=correction.pk)
    observation = bench.record(data, test, bench.REPLICATES[0])
    expected = {"work": entry.pk, "check": passing.pk, "calibration": None}
    assert observation.eligibility["equipment"][0]["equipment_work"] == expected
    assert ResourceUse.objects.get(equipment=item).eligibility["equipment_work"] == expected


@pytest.mark.parametrize("precision", ["second", "minute"])
@pytest.mark.parametrize("zone", ["UTC", "Asia/Kolkata", "America/Toronto"])
def test_an_earlier_pass_in_the_same_displayed_interval_cannot_clear_new_work(
    people, precision, zone
):
    item = make_equipment(people)
    plan = approve(people, draft(people, item, blocks_use=False))
    earlier = record(people, plan)
    moment = earlier.checked_at.replace(microsecond=0)
    if precision == "minute":
        moment = moment.replace(second=0)
    repair(people, item, performed_at=moment)
    with timezone.override(zone):
        assert not equipment_eligibility(item).ok
        query = equipment_filter(equipment_queryset(), "check_required")
        assert equipment_status(query.get(pk=item.pk))[0] == "Check after repair"
    later = record(people, plan, expected_latest=earlier.pk)
    with timezone.override(zone):
        finding = equipment_eligibility(item)
        assert finding.ok and finding.evidence["equipment_work"]["check"] == later.pk
        assert equipment_filter(equipment_queryset(), "ready").get() == item


def test_authorization_uses_the_role_after_acquiring_the_account_lock(people, monkeypatch):
    item = make_equipment(people)
    item.refresh_from_db()

    def lock_after_change(actor):
        services.lock_account(actor)
        actor.groups.clear()

    monkeypatch.setattr(work, "lock_account", lock_after_change)
    with pytest.raises(PermissionDenied):
        repair(people, item)
    with pytest.raises(PermissionDenied):
        identity(people, item)
    assert not EquipmentWork.objects.exists()
    assert not AuditEvent.objects.filter(action="equipment.identity_changed").exists()


def test_only_a_later_accepted_passing_calibration_clears_the_work_hold(people):
    item = make_equipment(people)
    old = accept_new_calibration(people, item, accept=False)
    entry = repair(people, item, kind="maintenance")
    services.accept_calibration(
        actor=people["reviewer"],
        calibration=old,
        pin=PIN,
        expected_revision=old.revision,
        reason="Before maintenance",
    )
    assert not equipment_eligibility(item).ok
    new = accept_new_calibration(people, item, performed_hours_ago=0, accept=False)
    assert not equipment_eligibility(item).ok
    services.accept_calibration(
        actor=people["reviewer"],
        calibration=new,
        pin=PIN,
        expected_revision=new.revision,
        reason="Checked after maintenance",
    )
    finding = equipment_eligibility(item)
    assert finding.ok and finding.evidence["equipment_work"] == {
        "work": entry.pk,
        "check": None,
        "calibration": new.pk,
    }
    assert equipment_filter(equipment_queryset(), "ready").get() == item


def test_work_evidence_and_corrections_are_append_only(people):
    item = make_equipment(people)
    first = repair(people, item, report=upload())
    second = repair(people, item, corrects=first, correction_reason="Corrected the time")
    assert first.report_id == second.report_id
    third = repair(
        people,
        item,
        corrects=second,
        correction_reason="Report revision",
        report=upload(b"new file"),
    )
    assert third.report_id != first.report_id and ServiceReport.objects.count() == 2
    assert bytes(first.report.content) == b"synthetic report"
    with pytest.raises(ValidationError):
        repair(people, item, corrects=first, correction_reason="Already corrected")
    with pytest.raises(ValidationError):
        repair(people, item, corrects=third)
    with pytest.raises(ValidationError):
        repair(people, item, corrects=third, correction_reason="Date", requires_check=False)
    with pytest.raises(ValidationError):
        repair(people, make_equipment(people, "BAL-2"), corrects=third, correction_reason="Other")
    with pytest.raises(DatabaseError), transaction.atomic():
        EquipmentWork.objects.filter(pk=third.pk).update(requires_check=False)
    with pytest.raises(DatabaseError), transaction.atomic():
        EquipmentWork.objects.filter(pk=third.pk).delete()
    with pytest.raises(DatabaseError), transaction.atomic():
        ServiceReport.objects.filter(pk=third.report_id).update(content=b"wrong")
    with pytest.raises(DatabaseError), transaction.atomic():
        EquipmentWork.objects.create(
            equipment=item,
            kind="repair",
            performed_at=timezone.now(),
            recorded_by=people["quality"],
            description="Test",
            provider="External",
            corrects=third,
            correction_reason="No",
            requires_check=False,
            report=third.report,
        )
    assert not equipment_eligibility(item).ok


def test_work_does_not_override_a_failure_or_an_existing_hold(people):
    item = make_equipment(people)
    plan = approve(people, draft(people, item))
    failed = record(people, plan, readings=[READ | {"value": "101"}])
    assert not failed.passed
    repair(people, item, requires_check=False, provider="", performed_by=people["analyst"])
    item.refresh_from_db()
    assert item.state == "out_of_service" and not equipment_eligibility(item).ok
    item = make_equipment(people, "BAL-2")
    repair(people, item)
    repair(people, item, requires_check=False, kind="maintenance")
    assert not equipment_eligibility(item).ok


def test_work_validation_and_uploads_are_atomic(people, settings):
    item = make_equipment(people)
    for who in ("admin", "auditor", "reviewer"):
        with pytest.raises(PermissionDenied):
            repair(people, item, actor=people[who], report=upload())
    now = timezone.now()
    for changes in [
        dict(performed_at=None),
        dict(performed_at=now + timedelta(hours=1)),
        dict(performed_at=now.replace(tzinfo=None)),
        dict(provider=" "),
        dict(performed_by=people["analyst"]),
        dict(kind="unknown"),
        dict(description=" "),
        dict(expected_revision=0),
        dict(requires_check=None),
        dict(report=upload(b"")),
    ]:
        with pytest.raises(ValidationError):
            repair(people, item, **({"report": upload()} | changes))
    settings.RAW_DATA_MAX_BYTES = 4
    with pytest.raises(ValidationError, match="larger"):
        repair(people, item, report=upload())
    assert not ServiceReport.objects.exists() and not EquipmentWork.objects.exists()


def test_log_paging_filters_service_changes_and_all_equipment_index(people, client):
    from django.urls import reverse

    from laboratory.equipment_log import entries

    from .helpers import qualify_analyst

    item = make_equipment(people)
    other = make_equipment(people, "BAL-002")
    plan = approve(people, draft(people, item))
    original = record(people, plan)
    correction = record(
        people, plan, corrects=original, expected_latest=original.pk, reason="Reference"
    )
    entry = repair(people, item, requires_check=False)
    for i in range(24):
        repair(people, item, kind="maintenance", requires_check=False, description=f"Cleaned {i}")
    services.take_out_of_service(actor=people["analyst"], equipment=item, reason="Inspection")
    item.refresh_from_db()
    item = services.return_to_service(
        actor=people["quality"],
        equipment=item,
        pin=PIN,
        expected_revision=item.revision,
        impact_assessment="No use during inspection",
    )
    qualify_analyst(people, people["analyst"])
    use = services.authorize_use(
        actor=people["analyst"],
        equipment=[item],
        reason="Used",
        context_type="quality.sample",
        context_id="1",
        activity="HPLC-ASSAY",
    )[0]
    index = list(entries(None).iterator(chunk_size=4))
    mine = list(entries(item.pk))
    assert index == [*mine, *entries(other.pk)]
    assert [r["at"] for r in mine] == sorted((r["at"] for r in mine), reverse=True)
    assert {r["record_id"] for r in entries(item.pk, "check")} == {
        str(original.pk),
        str(correction.pk),
    }
    assert list(entries(item.pk, "use")) == [
        {"asset_pk": item.pk, "at": use.used_at, "kind": "use", "record_id": str(use.pk)}
    ]
    assert [r["kind"] for r in mine[:3]] == ["use", "service", "service"]
    client.force_login(people["analyst"])
    url = reverse("laboratory:equipment_detail", args=[item.pk])
    first = client.get(url)
    assert "Returned to service" in first.text and "Out of service" in first.text
    assert 'class="vr-recorded-text">No use during inspection\nFailed instrument' in first.text
    assert len(first.context["log_page"]) == 25
    second = client.get(url, {"page": 2})
    assert len(second.context["log_page"]) == len(mine) - 25
    repairs = client.get(url, {"kind": "repair", "per_page": "50"})
    assert repairs.status_code == 200
    page = repairs.context["log_page"]
    assert page.paginator.per_page == 50 and page.paginator.count == 1
    assert page[0]["record_id"] == str(entry.pk)
    assert client.get(url, {"kind": "unknown"}).context["log_filter"].errors


def test_form_roles_corrections_and_opaque_report(people, client, django_user_model):
    from django.urls import reverse

    item = make_equipment(people)
    root = reverse("laboratory:equipment_detail", args=[item.pk])
    new = reverse("laboratory:equipment_work_new", args=[item.pk])
    edit = reverse("laboratory:equipment_identity", args=[item.pk])
    data = {
        "expected_revision": item.revision,
        "performed_at": (timezone.localtime() - timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:47"),
        "kind": "repair",
        "description": "Changed the display",
        "provider": "Synthetic Repair",
        "requires_check": "on",
    }
    for who in ("admin", "reviewer", "auditor"):
        client.force_login(people[who])
        assert client.get(new).status_code == client.post(new, data).status_code == 403
        assert client.get(edit).status_code == client.post(edit, {}).status_code == 403
    client.force_login(people["analyst"])
    assert client.get(edit).status_code == 403
    assert client.get(new).context["form"]["performed_at"].field.widget.attrs["step"] == "1"
    assert client.post(new, data | {"report": upload()}).url == root
    first = EquipmentWork.objects.get()
    assert first.performed_at.second == 47
    download = reverse("laboratory:service_report_download", args=[first.report_id])
    detail = reverse("laboratory:equipment_work_detail", args=[first.pk])
    correct = reverse("laboratory:equipment_work_correct", args=[first.pk])
    assert detail in client.get(root).text
    page = client.get(detail)
    assert download in page.text and correct in page.text
    received = client.get(download)
    assert received.content == b"synthetic report"
    assert received["Content-Type"] == "application/octet-stream"
    assert received["Content-Disposition"].startswith("attachment;")
    assert (
        "no-store" in received["Cache-Control"] and received["X-Content-Type-Options"] == "nosniff"
    )
    client.force_login(people["auditor"])
    assert client.get(download).status_code == 200 and client.get(correct).status_code == 403
    client.force_login(django_user_model.objects.create_user("outsider"))
    assert client.get(detail).status_code == 403 and client.get(download).status_code == 403
    client.force_login(people["quality"])
    item.refresh_from_db()
    form = client.get(correct).context["form"]
    assert form["requires_check"].field.disabled
    assert data["performed_at"] in str(form["performed_at"])
    data.update(
        expected_revision=item.revision,
        correction_reason="Checked service date",
        performed_at=(timezone.localtime() - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M"),
    )
    del data["requires_check"]
    assert client.post(correct, data).url == root
    latest = EquipmentWork.objects.get(corrects=first)
    assert latest.requires_check and latest.report_id == first.report_id
    last = reverse("laboratory:equipment_work_detail", args=[latest.pk])
    assert last in client.get(detail).text
    assert detail in client.get(last).text
    assert client.post(correct, data).url == last
    item.refresh_from_db()
    response = client.post(
        edit,
        {
            "manufacturer": "Synthetic",
            "model": "A",
            "serial_number": "S1234",
            "reason": "Matched identity plate",
            "expected_revision": item.revision,
        },
    )
    assert response.url == root
    assert "Matched identity plate" in client.get(root).text


def test_can_retain_but_not_assign_an_inactive_performer(people, client):
    from django.urls import reverse

    item = make_equipment(people)
    performer = people["analyst2"]
    entry = repair(people, item, provider="", performed_by=performer)
    performer.is_active = False
    performer.save(update_fields=["is_active"])
    with pytest.raises(ValidationError, match="active staff"):
        repair(people, item, provider="", performed_by=performer)
    client.force_login(people["analyst"])
    url = reverse("laboratory:equipment_work_correct", args=[entry.pk])
    item.refresh_from_db()
    shown = client.get(url).context["form"]
    assert performer in shown.fields["performed_by"].queryset
    response = client.post(
        url,
        {
            "expected_revision": item.revision,
            "kind": "repair",
            "description": "Corrected work description",
            "performed_at": timezone.localtime(entry.performed_at).strftime("%Y-%m-%dT%H:%M:%S"),
            "performed_by": performer.pk,
            "correction_reason": "Correct spelling",
        },
    )
    assert response.status_code == 302
    amended = EquipmentWork.objects.get(corrects=entry)
    assert amended.performed_by == performer
    assert amended.performed_at == entry.performed_at


def test_concurrent_work_blocks_use_and_rejects_stale_corrections(people, monkeypatch):
    from .helpers import qualify_analyst, run_interleaved

    item = make_equipment(people)
    other = people["analyst2"]
    qualify_analyst(people, other)
    result = run_interleaved(
        monkeypatch,
        work,
        "_bump",
        lambda: repair(people, item),
        lambda: services.authorize_use(
            actor=other,
            context_type="quality.sample",
            context_id="2",
            activity="HPLC-ASSAY",
            equipment=[item],
            reason="Concurrent use",
        ),
    )
    assert isinstance(result["second"], services.UseBlocked)
    assert not ResourceUse.objects.filter(equipment=item).exists()
    prior = result["first"]
    item.refresh_from_db()
    revision = item.revision
    outcome = run_interleaved(
        monkeypatch,
        work,
        "_bump",
        lambda: repair(people, item, corrects=prior, correction_reason="Time"),
        lambda: repair(
            people,
            item,
            actor=other,
            expected_revision=revision,
            corrects=prior,
            correction_reason="Other",
        ),
    )
    assert isinstance(outcome["second"], ValidationError)
    assert EquipmentWork.objects.filter(corrects=prior).count() == 1


def test_work_demo_with_a_real_sample(settings, monkeypatch):
    from core.demo_laboratory.instrument_checks import seed_instrument_checks
    from laboratory.equipment_log import entries
    from tests.demo_laboratory_support import seeded_context

    from .helpers import make_lot, make_sample

    ctx = seeded_context(settings, monkeypatch, approve=False)
    sample = make_sample(ctx.people, lot=make_lot(ctx.people, number=ctx.number("LOT-0003")))
    first, second = seed_instrument_checks(ctx)
    assert first.manufacturer and first.model and first.serial_number
    assert {row["kind"] for row in entries(first.pk)} == {
        "calibration",
        "check",
        "maintenance",
        "repair",
        "service",
        "use",
    }
    use = first.uses.get()
    assert use.context_id == str(sample.pk)
    assert use.eligibility["equipment_work"]["check"]
    assert second.state == "in_service" and not equipment_eligibility(second).ok


def test_waiting_to_submit_a_device_reading_does_not_turn_it_into_a_later_pass(people, client):
    from django.urls import reverse

    from laboratory import instrument_checks
    from tests.test_instrument_readings import SERIAL, connect, encoded, sics

    item = make_equipment(people)
    connection = connect(people["quality"], item)
    item = identity(people, item)
    client.force_login(people["analyst"])
    shown = client.get(reverse("laboratory:equipment_detail", args=[item.pk]))
    assert "SN-012" in shown.text and SERIAL in shown.text and SERIAL != item.serial_number
    assert item.connection.serial_number == SERIAL

    plan = approve(people, draft(people, item, blocks_use=False))
    reading = instrument_checks.take_reading(
        actor=people["analyst"],
        plan=plan,
        position=1,
        connection_id=connection.pk,
        response=encoded(sics("S S   100.010 g")),
    )
    work_done = repair(people, item)
    early = record(people, plan, readings=[READ | {"capture": reading.pk}])
    assert early.checked_at < work_done.performed_at < early.recorded_at
    assert not equipment_eligibility(item).ok
    late = record(people, plan, expected_latest=early.pk)
    assert equipment_eligibility(item).ok
    corrected = repair(people, item, corrects=work_done, correction_reason="Actual repair time")
    assert late.checked_at < corrected.performed_at
    assert not equipment_eligibility(item).ok
    assert equipment_filter(equipment_queryset(), "check_required").get() == item


def test_report_shares_the_certificate_quota_without_charging_twice_on_correction(people, settings):
    from core.uploads import stored_bytes
    from laboratory.reagent_files import attach_certificate

    from .helpers import make_reagent

    item = make_equipment(people)
    lot = make_reagent(people)
    settings.RAW_DATA_TOTAL_MAX_BYTES = 8
    attach_certificate(
        actor=people["analyst"],
        reagent=lot,
        expected_revision=lot.revision,
        upload=upload(b"coa"),
        description="Synthetic certificate",
    )
    assert stored_bytes() == 3
    with pytest.raises(ValidationError, match="storage limit"):
        repair(people, item, report=upload(b"123456"))
    assert not ServiceReport.objects.exists() and not EquipmentWork.objects.exists()
    first = repair(people, item, report=upload(b"12345"))
    assert stored_bytes() == 8
    changed = repair(people, item, corrects=first, correction_reason="Time confirmed")
    assert changed.report_id == first.report_id and stored_bytes() == 8
    with pytest.raises(ValidationError, match="storage limit"):
        repair(people, item, corrects=changed, correction_reason="Updated", report=upload(b"A"))
    assert not EquipmentWork.objects.filter(corrects=changed).exists()


def test_oversized_upload_cannot_be_mistaken_for_an_empty_optional_file(people, client, settings):
    from django.urls import reverse

    item = make_equipment(people)
    settings.RAW_DATA_MAX_BYTES = 4
    client.force_login(people["analyst"])
    response = client.post(
        reverse("laboratory:equipment_work_new", args=[item.pk]),
        {
            "expected_revision": item.revision,
            "performed_at": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
            "kind": "repair",
            "description": "Replaced display",
            "provider": "Synthetic",
            "report": upload(b"12345"),
        },
    )
    assert response.status_code == 422 and "larger than the limit" in response.text
    assert not EquipmentWork.objects.exists() and not ServiceReport.objects.exists()


def test_calibration_after_work_does_not_replace_a_required_periodic_check(people, client):
    from django.urls import reverse

    item = make_equipment(people)
    plan = approve(people, draft(people, item))
    repair(people, item)
    client.force_login(people["analyst"])
    page = client.get(reverse("laboratory:equipment_detail", args=[item.pk]))
    assert "scheduled instrument check is also due" in page.text
    accept_new_calibration(people, item, performed_hours_ago=0)
    finding = equipment_eligibility(item)
    assert not finding.ok and len(finding.reasons) == 1
    assert "Missing required instrument check" in finding.reasons[0]
    record(people, plan)
    assert equipment_eligibility(item).ok
