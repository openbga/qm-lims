"""External quality event references belong to one lot or one submitted result."""

import json

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.urls import reverse

from accounts import services as accounts
from analytical import services as analytical
from core.models import AuditEvent, ElectronicSignature
from laboratory.tests.helpers import run_interleaved
from quality import events
from quality.models import Lot, QualityEventKind, QualityEventLink
from tests.receipts import on_site_receipt
from tests.test_integrated_journey import assign_and_sample, integrated, observed_test  # noqa: F401
from tests.test_lot_receipt import approved_rules, receive, staff
from tests.test_lot_record_export import export, released, section, unpack  # noqa: F401
from tests.test_stability_testing import assayed, pull_of, shelf_life_of, study_of

pytestmark = pytest.mark.django_db(transaction=True)
REFERENCE = {
    "kind": "complaint",
    "system": "Synthetic quality system",
    "number": "SYN-C-084",
    "external_revision": "A",
    "link": "https://quality.example.invalid/records/SYN-C-084",
    "reason": "Synthetic complaint naming this record",
}


@pytest.fixture
def people(django_user_model):
    return staff(django_user_model)


@pytest.fixture
def lot(people):
    return receive(people, approved_rules(people), on_site_receipt())


def put(actor, subject, **changes):
    values = {**REFERENCE, "expected_revision": subject.revision, **changes}
    return events.record_link(actor=actor, subject=subject, **values)


def trail():
    return AuditEvent.objects.filter(object_type="quality.qualityeventlink").order_by("occurred_at")


def url(name, target):
    return reverse(f"quality:{name}", args=[target.pk])


def found(client, query):
    response = client.get(reverse("quality:lot_list"), {"q": query})
    assert response.status_code == 200
    return [row.pk for row in response.context["page_obj"]]


def test_quality_links_all_event_types_corrects_and_withdraws_with_history(people, lot):
    actor = people["quality"]
    entries = [
        put(actor, lot, kind=kind, number=f"SYN-E-{i}", link="", external_revision="")
        for i, kind in enumerate(QualityEventKind.values)
    ]
    original = entries[0]
    corrected = put(people["receiver"], lot, replaces=original.pk, reason="Correct event number")
    withdrawn = events.record_link(
        actor=actor,
        subject=lot,
        expected_revision=lot.revision,
        replaces=corrected.pk,
        withdraw=True,
        reason="Linked the wrong lot",
    )
    assert events.panel(lot) == {
        "current": entries[1:],
        "history": [*entries, corrected, withdrawn],
    }
    assert withdrawn.withdrawn and withdrawn.number == corrected.number
    assert original.number != corrected.number and corrected.replaces == original
    first, *_, second, third = trail()
    assert first.before == {} and first.after["lot"] == lot.pk
    assert second.actor == people["receiver"] and second.reason == "Correct event number"
    assert second.before == first.after and second.after["replaces"] == original.pk
    assert third.before == second.after and third.after["withdrawn"]
    assert [e.action for e in (first, second, third)] == [
        "quality_event.link_recorded",
        "quality_event.link_corrected",
        "quality_event.link_withdrawn",
    ]
    assert Lot.objects.get(pk=lot.pk).revision == lot.revision


def test_stale_replayed_wrong_subject_and_duplicate_links_are_refused(people, lot):
    actor = people["quality"]
    other = receive(people, lot.rules, on_site_receipt(), number="SYN-OTHER")
    first = put(actor, lot)
    with pytest.raises(ValidationError, match="record changed"):
        put(actor, lot, expected_revision=lot.revision + 1)
    with pytest.raises(ValidationError, match="already linked"):
        put(
            actor,
            lot,
            number=first.number.lower(),
            system=first.system.upper(),
            external_revision="B",
        )
    with pytest.raises(ValidationError, match="changes nothing"):
        put(actor, lot, replaces=first.pk)
    with pytest.raises(ValidationError, match="already been"):
        put(actor, other, replaces=first.pk, number="SYN-NEW")
    second = put(actor, lot, number="SYN-OTHER-EVENT")
    with pytest.raises(ValidationError, match="already linked"):
        put(actor, lot, replaces=second.pk)
    withdrawal = put(actor, lot, replaces=first.pk, withdraw=True)
    for prior in (first, withdrawal):
        with pytest.raises(ValidationError, match="already been"):
            put(actor, lot, replaces=prior.pk, number="SYN-NEW")
    assert trail().count() == 3
    assert events.panel(lot)["current"] == [second]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("kind", "custom"),
        ("system", "  "),
        ("number", ""),
        ("reason", "  "),
        ("number", "Q\u202e100"),
        ("external_revision", "a\nb"),
        ("system", "x" * 81),
        ("link", "file:///not-a-web-address"),
        ("link", "https://user@quality.example.invalid/1"),
        ("link", "https://quality.example.invalid/\n"),
        ("link", "https://quality.example.invalid/one\\two"),
    ],
)
def test_the_service_validates_the_reference(people, lot, field, value):
    with pytest.raises(ValidationError) as error:
        put(people["quality"], lot, **{field: value})
    assert field in error.value.message_dict
    assert not QualityEventLink.objects.exists() and not trail().exists()


def test_link_and_audit_rollback_together(people, lot, monkeypatch):
    def refuse(**kwargs):
        raise RuntimeError("Synthetic audit failure")

    monkeypatch.setattr(events, "record_event", refuse)
    with pytest.raises(RuntimeError, match="audit failure"):
        put(people["quality"], lot)
    assert not QualityEventLink.objects.exists()


def test_database_refuses_edits_retargeting_and_resurrected_links(people, lot):
    actor = people["quality"]
    first = put(actor, lot)
    other = receive(people, lot.rules, on_site_receipt(), number="SYN-OTHER")
    original = QualityEventLink.objects.filter(pk=first.pk)
    with pytest.raises(DatabaseError), transaction.atomic():
        original.update(link="https://quality.example.invalid/other")
    with pytest.raises(DatabaseError), transaction.atomic():
        original.delete()

    def insert(**extra):
        fields = {**REFERENCE, "lot": lot, "recorded_by": actor, "subject_revision": lot.revision}
        with pytest.raises(DatabaseError), transaction.atomic():
            QualityEventLink.objects.create(**(fields | extra))

    insert(lot=other, replaces=first)
    insert(subject_revision=lot.revision + 1)
    insert(replaces=first, withdrawn=True, number="SYN-ALTERNATE")
    withdrawn = put(actor, lot, withdraw=True, replaces=first.pk)
    insert(replaces=withdrawn)
    assert list(QualityEventLink.objects.all()) == [first, withdrawn]


def test_quality_role_is_rechecked_after_a_concurrent_revocation(people, lot, monkeypatch):
    actor = people["receiver"]
    outcome = run_interleaved(
        monkeypatch,
        accounts,
        "record_event",
        lambda: accounts.assign_roles(
            actor=people["admin"],
            user=actor,
            roles=["analyst"],
            reason="Synthetic reassignment",
        ),
        lambda: put(actor, lot),
    )
    assert outcome["first"] == actor
    assert isinstance(outcome["second"], PermissionDenied)
    assert not QualityEventLink.objects.exists() and not trail().exists()


def test_concurrent_duplicate_and_correction_are_rechecked_under_the_subject_lock(
    people, lot, monkeypatch
):
    actor, other = people["quality"], people["receiver"]
    additions = run_interleaved(
        monkeypatch, events, "record_event", lambda: put(actor, lot), lambda: put(other, lot)
    )
    first = additions["first"]
    assert isinstance(first, QualityEventLink)
    assert isinstance(additions["second"], ValidationError)
    assert events.DUPLICATE in additions["second"].messages
    replacements = run_interleaved(
        monkeypatch,
        events,
        "record_event",
        lambda: put(actor, lot, replaces=first.pk, external_revision="B"),
        lambda: put(other, lot, replaces=first.pk, withdraw=True),
    )
    assert isinstance(replacements["second"], ValidationError)
    assert events.STALE in replacements["second"].messages
    assert events.panel(lot)["current"] == [replacements["first"]]
    assert trail().count() == 2


def test_link_stays_with_original_submission_after_return(client, integrated):  # noqa: F811
    people = integrated["people"]
    actor = people["author"]
    test, _ = observed_test(integrated, assign_and_sample(integrated), "100.25")
    first = put(actor, test)
    assert first.result == test.reportable_with_unit and first.evaluated_at == test.evaluated_at
    opened = analytical.return_test(
        actor=people["reviewer"],
        test=test,
        expected_revision=test.revision,
        reason="Check source record",
    )
    with pytest.raises(ValidationError, match="record changed"):
        put(actor, test)
    with pytest.raises(ValidationError, match="no submitted result"):
        put(actor, opened)
    client.force_login(actor)
    assert client.get(url("test_event_new", opened)).url == reverse(
        "analytical:test_detail", args=[opened.pk]
    )
    corrected = put(actor, opened, replaces=first.pk, external_revision="B")
    assert corrected.subject_revision == first.subject_revision
    assert corrected.result == first.result and corrected.evaluated_at == first.evaluated_at
    resubmitted, _ = analytical.submit_test(
        actor=people["analyst"],
        test=opened,
        expected_revision=opened.revision,
        reason="Rechecked original reading",
    )
    second = put(actor, resubmitted)
    assert second.evaluated_at != corrected.evaluated_at
    assert events.panel(resubmitted)["current"] == [corrected, second]


def test_signed_result_and_lot_keep_original_evidence_and_export_new_history(client, released):  # noqa: F811
    lot, test = released["lot"], released["test"]
    actor = released["people"]["approver"]
    signature_values = list(ElectronicSignature.objects.order_by("pk").values())
    lot_values = Lot.objects.values().get(pk=lot.pk)
    test_values = type(test).objects.values().get(pk=test.pk)
    cert = released["report"].versions.get(number=1)
    original_pdf = bytes(cert.pdf)
    first = put(actor, test)
    corrected = put(actor, test, replaces=first.pk, number="SYN-C-085", link="")
    direct = put(actor, lot, kind="change", number="SYN-CH-02", link="")
    put(actor, released["other"], number="UNRELATED-EVENT")
    assert list(ElectronicSignature.objects.order_by("pk").values()) == signature_values
    assert Lot.objects.values().get(pk=lot.pk) == lot_values
    assert type(test).objects.values().get(pk=test.pk) == test_values
    cert.refresh_from_db()
    assert bytes(cert.pdf) == original_pdf
    assert events.panel(lot)["current"] == [corrected, direct]
    assert events.panel(test)["current"] == [corrected]

    client.force_login(released["people"]["auditor"])
    assert found(client, "syn-c-085") == [lot.pk]
    assert found(client, "UNRELATED-EVENT") == [released["other"].pk]
    assert found(client, "SYN-C-084") == []
    body = client.get(url("lot_detail", lot)).content.decode()
    assert reverse("analytical:test_detail", args=[test.pk]) in body
    assert "Quality event link history" in body
    assert "Correct quality event link" not in body

    _, _, files = unpack(export(released))
    record = json.loads(files["record.json"])
    fields = record["types"]["quality.qualityeventlink"]["fields"]
    kind = next(field for field in fields if field["name"] == "kind")
    assert kind["choices"]["corrective"] == "Corrective action"
    assert "quality.qualityeventdeadline" not in record["types"]
    rows = section(record, "quality_events")["records"]
    assert [row["id"] for row in rows] == [first.pk, corrected.pk, direct.pk]
    assert rows[1]["fields"]["replaces"] == first.pk
    assert rows[1]["fields"]["test"] == test.pk
    assert "UNRELATED-EVENT" not in files["record.json"].decode()
    assert {
        row["fields"]["object_id"]
        for row in record["audit_trail"]
        if row["fields"]["object_type"] == "quality.qualityeventlink"
    } == {str(first.pk), str(corrected.pk), str(direct.pk)}


def test_pull_link_reaches_source_lot_search_and_export(client, released):  # noqa: F811
    lot = released["lot"]
    study = study_of(released, lot, shelf_life_of(released))
    test, _ = assayed(released, pull_of(released, study, 1), "90.10")
    assert test.lot_id is None
    client.force_login(released["people"]["author"])
    page = url("test_event_new", test)
    record = reverse("analytical:test_detail", args=[test.pk])
    assert page in client.get(record).content.decode()
    assert lot.number in client.get(page).content.decode()
    response = client.post(page, {**REFERENCE, "expected_revision": test.revision})
    assert response.url == record
    link = QualityEventLink.objects.get()
    assert events.panel(lot)["current"] == [link]
    assert found(client, "syn-c-084") == [lot.pk]
    _, _, files = unpack(export(released))
    rows = section(json.loads(files["record.json"]), "quality_events")["records"]
    assert [row["fields"]["test"] for row in rows] == [test.pk]


def test_reassessment_link_is_found_on_the_material_lot(client, django_user_model):
    from tests.test_reassessment import begin, released_world, submit_all

    data = released_world(django_user_model)
    actor = data["people"]["author"]
    test, _ = submit_all(data, begin(data))["impurity"]
    assert test.lot_id is None
    link = put(actor, test)
    client.force_login(actor)
    assert events.panel(data["lot"])["current"] == [link]
    assert found(client, "syn-c-084") == [data["lot"].pk]


def test_roles_and_methods_are_checked_on_every_link_action(client, people, lot, django_user_model):
    first = put(people["quality"], lot)
    routes = [
        url("lot_event_new", lot),
        url("test_event_new", lot),
        url("event_correct", first),
        url("event_withdraw", first),
    ]
    for route in routes:
        assert client.get(route).status_code == 302
    for role in ("analyst", "reviewer", "admin", "auditor"):
        user = people[role]
        client.force_login(user)
        with pytest.raises(PermissionDenied):
            put(user, lot, number="SYN-OTHER")
        for route in routes:
            assert client.get(route).status_code == 403
            assert (
                client.post(route, {"expected_revision": lot.revision, **REFERENCE}).status_code
                == 403
            )
        body = client.get(url("lot_detail", lot)).content.decode()
        assert first.number in body and all(route not in body for route in routes)
    nobody = django_user_model.objects.create_user("synthetic_no_role", is_superuser=True)
    client.force_login(nobody)
    assert client.get(url("lot_detail", lot)).status_code == 403
    for route in routes:
        assert client.get(route).status_code == 403
    client.force_login(people["quality"])
    for route in routes:
        assert client.delete(route).status_code == 405
    people["quality"].is_active = False
    people["quality"].save(update_fields=["is_active"])
    with pytest.raises(PermissionDenied):
        put(people["quality"], lot)
    assert QualityEventLink.objects.count() == 1


def test_link_forms_show_errors_keep_history_and_find_only_current_numbers(client, people, lot):
    client.force_login(people["quality"])
    create = url("lot_event_new", lot)
    lot_url = url("lot_detail", lot)
    assert create in client.get(lot_url).content.decode()
    data = {**REFERENCE, "expected_revision": lot.revision}
    invalid = client.post(create, data | {"link": "https://user@quality.example.invalid"})
    assert invalid.status_code == 422 and "link" in invalid.context["form"].errors
    assert data["number"] in invalid.content.decode()
    assert client.post(create, data | {"expected_revision": lot.revision + 1}).status_code == 422
    assert client.post(create, data).url == lot_url
    first = QualityEventLink.objects.get()
    body = client.get(lot_url).content.decode()
    assert f'class="vr-id-link" href="{first.link}" rel="noopener noreferrer"' in body
    correction = url("event_correct", first)
    assert correction in body
    submitted = client.get(correction).context["form"]
    assert submitted["number"].value() == first.number and not submitted["reason"].value()
    changed = data | {"number": "SYN-C-099", "link": "", "reason": "Synthetic number corrected"}
    assert client.post(correction, changed).url == lot_url
    assert client.get(correction).url == lot_url
    for route in (correction, url("event_withdraw", first)):
        assert client.post(route, changed).status_code == 422
    current = QualityEventLink.objects.get(replaces=first)
    assert found(client, "syn-c-099") == [lot.pk] and found(client, "syn-c-084") == []
    withdraw = url("event_withdraw", current)
    assert withdraw in client.get(lot_url).content.decode()
    assert client.post(withdraw, {"expected_revision": lot.revision}).status_code == 422
    assert (
        client.post(withdraw, {"expected_revision": lot.revision, "reason": "Wrong lot"}).url
        == lot_url
    )
    assert not found(client, "syn-c-099")
    body = client.get(lot_url).content.decode()
    assert "No quality events linked" in body and "Wrong lot" in body and "SYN-C-084" in body
    assert f'href="{first.link}"' not in body
    assert f"replaces link {first.pk}" in body
    assert f"replaces link {current.pk}" in body
    assert withdraw not in body


def test_unlinked_lot_keeps_the_export_schema_free_of_event_choices(released):  # noqa: F811
    _, _, files = unpack(export(released))
    record = json.loads(files["record.json"])
    assert section(record, "quality_events") is None
    assert section(record, "quality_event_deadlines") is None
    assert "quality.qualityeventlink" not in record["types"]
    assert "quality.qualityeventdeadline" not in record["types"]
    assert "quality.lot" in record["types"]
