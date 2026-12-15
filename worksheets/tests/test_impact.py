"""Follow the worksheet that recorded a use, never a number or title in its notes."""

from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from analytical import services as testing
from core.models import AuditEvent, ElectronicSignature
from impact import scope, services
from impact.models import Item
from laboratory import services as laboratory
from laboratory.models import ResourceUse
from laboratory.tests.helpers import make_reagent
from tests.test_impact_assessment import begin, conclude, decide_all, kinds, released
from tests.test_integrated_journey import PIN
from tests.test_integrated_journey import integrated as integrated  # noqa: F401
from worksheets.models import Worksheet
from worksheets.tests.test_links import assign, checklist, open_sheet, record, signed, submit_native
from worksheets.tests.test_services import add, ready_equipment, sign, signatures, start

pytestmark = pytest.mark.django_db(transaction=True)

KIND = Item.Kind


@pytest.mark.usefixtures("approved_issuer")
def test_equipment_finds_the_worksheet_test_and_its_lot(integrated):
    data = integrated
    test = assign(data)
    sheet = open_sheet(data, test, checklist(data))
    data["balance"] = ready_equipment(data["people"])
    original = record(sheet, equipment_ids=[data["balance"].pk])
    correction = record(
        sheet, replaces=original.pk, note="Corrected reference", correction_reason="Transcription"
    )
    assert correction.eligibility == original.eligibility
    assert ResourceUse.objects.count() == 1
    reviewed = signed(signed(sheet, "submit"), "review", data["people"]["reviewer"])
    submitted, _ = submit_native(data, test)
    testing.review_test(
        actor=data["people"]["reviewer"],
        pin=PIN,
        test=submitted,
        expected_revision=submitted.revision,
        reason="Checked",
    )
    released(data)
    version = data["report"].versions.get(number=1)
    pdf = bytes(version.pdf)
    frozen = list(ElectronicSignature.objects.order_by("pk").values())
    assessment = begin(data)
    assert kinds(assessment) == sorted(
        [(KIND.TEST, test.pk), (KIND.LOT, test.lot_id), (KIND.CERTIFICATE, data["report"].pk)]
    )
    assert reviewed.identifier in assessment.items.get(kind=KIND.TEST).basis
    assert test.label in assessment.items.get(kind=KIND.LOT).basis
    assert not scope.missing(assessment)
    assert len(AuditEvent.objects.get(action="impact.records_found").after["records"]) == 3
    assert list(ElectronicSignature.objects.order_by("pk").values()) == frozen
    version.refresh_from_db()
    assert bytes(version.pdf) == pdf
    assert Worksheet.objects.get(pk=sheet.pk).submission == reviewed.submission


def test_use_search_finds_only_the_worksheet_that_recorded_the_use(integrated, client):
    data = integrated
    test = assign(data)
    sheet = start(data, checklist(data), sample=test.sample, title="Synthetic housing reference")
    equipment = ready_equipment(data["people"])
    add(sheet, 1, equipment_ids=[equipment.pk])
    other = start(data, sheet.checklist, title="Synthetic unlinked record")
    add(other, 1, equipment_ids=[equipment.pk])
    ResourceUse.objects.create(
        equipment=equipment,
        context_type="worksheets.worksheet",
        context_id=f"0{sheet.pk}",
        activity="Synthetic retained ID",
        used_by=sheet.created_by,
    )
    # A matching use on the oldest sheet must still be searchable past a page of names.
    Worksheet.objects.bulk_create(
        [
            Worksheet(title=sheet.title, sample=sheet.sample, created_by=sheet.created_by)
            for _ in range(101)
        ]
    )
    client.force_login(data["people"]["approver"])
    url = reverse("laboratory:use_list")
    link = reverse("worksheets:detail", args=[sheet.pk])
    assert link in client.get(url).content.decode()
    for query in (sheet.identifier.lower(), "HOUSING", test.sample.reference, test.lot.number):
        response = client.get(url, {"q": query})
        assert link in response.content.decode(), query
        assert response.context["page_obj"].paginator.count == 1
    for query in (f"WS-0{sheet.pk}", "WS-١", "WS-" + "9" * 40):
        assert not client.get(url, {"q": query}).context["page_obj"]
    body = client.get(url).content.decode()
    assert f"worksheets.worksheet 0{sheet.pk}" in body
    assert reverse("worksheets:detail", args=[other.pk]) in body


def test_reagent_on_a_sample_worksheet_finds_only_the_lot_and_excludes_its_user(integrated):
    data = integrated
    test = assign(data)
    item = checklist(data)
    sheet = start(data, item, sample=test.sample)
    reagent = make_reagent(data["people"], release=False)
    laboratory.release_reagent(
        actor=data["people"]["reviewer"],
        pin=PIN,
        reagent=reagent,
        expected_revision=reagent.revision,
        reason="Synthetic release",
    )
    original = add(sheet, 1, reagent_ids=[reagent.pk])
    sheet.refresh_from_db()
    sign(sheet, "cancel")
    assert original.eligibility["reagents"]
    assessment = begin(data, cause="reagent", reagent_lot=reagent, title="Synthetic reagent")
    assert kinds(assessment) == [(KIND.LOT, test.lot_id)]
    item = assessment.items.get()
    assert sheet.identifier in item.basis and test.sample.reference in item.basis
    assert scope.users_of_cause(assessment) == {sheet.created_by_id}
    decide_all(data, assessment)
    with pytest.raises(PermissionDenied):
        conclude(data, assessment, who="analyst")
    closed = conclude(data, assessment)
    assert signatures(closed).get().signer_id == data["people"]["approver"].pk
    assert sheet.created_by_id in closed.evidence["author_ids"]
    assert closed.evidence["records"][0]["basis"] == item.basis

    # A later use on the test is in the same period, but the signed assessment stays closed.
    linked = open_sheet(data, test, sheet.checklist)
    record(linked, reagent_ids=[reagent.pk])
    assert (KIND.TEST, test.pk) in scope.direct(closed)
    assert services.review(closed)[2] == []
    assert kinds(closed) == [(KIND.LOT, test.lot_id)]
    assert signatures(closed).get().content["evidence"] == closed.evidence


def test_only_an_explicit_worksheet_link_during_the_period_can_add_records(integrated, client):
    data = integrated
    test = assign(data)
    item = checklist(data)
    equipment = data["balance"] = ready_equipment(data["people"])
    linked = open_sheet(data, test, item)
    standalone = start(data, item, title=f"{test.label} {test.lot.number}")
    add(standalone, 1, equipment_ids=[equipment.pk], note=test.sample.reference)
    for context, key in [
        ("other.worksheet", str(linked.pk)),
        ("worksheets.worksheet", f"0{linked.pk}"),
        ("worksheets.worksheet", "+" + str(linked.pk)),
        ("worksheets.worksheet", "١٢"),
        ("worksheets.worksheet", "9" * 40),
        ("worksheets.worksheet", str(linked.pk + 1000)),
    ]:
        ResourceUse.objects.create(
            equipment=equipment,
            context_type=context,
            context_id=key,
            activity="Synthetic context",
            used_by=linked.created_by,
        )
    assessment = begin(data, period_from=timezone.localdate())
    assert not kinds(assessment)
    client.force_login(data["people"]["reviewer"])
    assert client.get(reverse("impact:find", args=[assessment.pk])).status_code == 403
    assert client.get(reverse("impact:new")).status_code == 403

    record(linked, equipment_ids=[equipment.pk])
    signed(linked, "cancel")
    yesterday = timezone.localdate() - timedelta(days=1)
    assert not kinds(begin(data, found_on=yesterday, period_from=yesterday, period_until=yesterday))
    with pytest.raises(ValidationError, match="find affected records again"):
        conclude(data, assessment)
    kwargs = {"assessment": assessment, "expected_revision": assessment.revision}
    with pytest.raises(PermissionDenied):
        services.find_records(actor=data["people"]["reviewer"], **kwargs)
    created = services.find_records(actor=data["people"]["approver"], **kwargs)
    assert len(created) == 2 and not scope.missing(assessment)
    assert kinds(assessment) == sorted([(KIND.TEST, test.pk), (KIND.LOT, test.lot_id)])
    assert linked.identifier in assessment.items.get(kind=KIND.TEST).basis
    assert all(not i.decision for i in created)


def test_repeated_uses_are_found_once_and_render_with_bounded_queries(integrated, client):
    data = integrated
    test = assign(data)
    item = checklist(data)
    equipment = data["balance"] = ready_equipment(data["people"])
    sheet = open_sheet(data, test, item)
    record(sheet, equipment_ids=[equipment.pk])
    assessment = begin(data)
    assert set(scope.direct(assessment)) == {(KIND.TEST, test.pk)}
    client.force_login(data["people"]["analyst"])
    url = reverse("laboratory:use_list")
    params = {"q": test.sample.reference}
    assert client.get(url, params).context["page_obj"].paginator.count == 1
    with CaptureQueriesContext(connection) as first:
        initial = scope.candidates(assessment)
        client.get(url, params)
    for _ in range(3):
        another = open_sheet(data, test, item)
        record(another, equipment_ids=[equipment.pk])
    with CaptureQueriesContext(connection) as repeated:
        assert scope.candidates(assessment) == initial
        assert client.get(url, params).context["page_obj"].paginator.count == 4
    assert len(repeated) == len(first)
