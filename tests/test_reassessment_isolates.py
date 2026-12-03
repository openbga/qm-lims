"""Isolates of a reassessment's tests: recorded, identified and reviewed while it is open, waited
for by its conclusion and its withdrawal, frozen with the conclusion, kept from whoever recorded
them as its concluder, and guarded by the database, on PostgreSQL (synthetic data only)."""

from datetime import timedelta

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from analytical import isolates
from core.models import AuditEvent
from quality import reassessment
from quality.models import Reassessment
from tests.test_integrated_journey import PIN
from tests.test_reassessment import (
    NOT_SUITABLE,
    SUITABLE,
    begin,
    conclude,
    fresh,
    released_world,
    submit_all,
    today,
)
from tests.test_result_types_journey import review

pytestmark = pytest.mark.django_db(transaction=True)

SPECIES = {
    "level": "species",
    "genus": "Staphylococcus",
    "species": "epidermidis",
    "gram": "positive",
    "form": "cocci",
    "method": "maldi",
    "system": "Synthetic mass spectrometer, library v1",
    "confidence": "2.10",
    "contract_laboratory": None,
    "report_reference": "",
    "note": "",
}


@pytest.fixture
def world(django_user_model):
    return released_world(django_user_model)


@pytest.fixture
def tested(world):
    """An open reassessment whose tests are all reviewed and conform, with a count of 40 CFU/g."""
    item = begin(world)
    submitted = submit_all(world, item, tamc="40")
    for test, investigation in submitted.values():
        assert investigation is None
        review(world, test)
    return fresh(item), {code: fresh(test) for code, (test, _) in submitted.items()}


def pick(world, test, who="analyst"):
    return isolates.record_isolate(
        actor=world["people"][who], test=fresh(test), colony="Synthetic: white glossy colony"
    )


def identify(world, isolate, who="analyst", **values):
    isolate = fresh(isolate)
    return isolates.record_identification(
        actor=world["people"][who],
        isolate=isolate,
        expected_revision=isolate.revision,
        **{**SPECIES, "identified_on": today(), **values},
    )


def sign(world, identification, who="reviewer"):
    identification = fresh(identification)
    return isolates.review_identification(
        actor=world["people"][who],
        pin=PIN,
        identification=identification,
        expected_revision=identification.revision,
        reason="Synthetic identification review",
    )


def guarded(sql, params=(), match=None):
    with pytest.raises(DatabaseError, match=match):
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(sql, params)


def test_the_conclusion_waits_for_reviewed_identifications_and_freezes_them(world, tested):
    item, tests = tested
    revision = item.revision
    isolate = pick(world, tests["tamc"])
    assert fresh(item).revision == revision + 1  # a conclusion page opened before is stale
    event = AuditEvent.objects.get(action="lot_isolate.recorded", object_id=str(isolate.pk))
    assert event.after["test"]["reassessment"] == {
        "id": item.pk,
        "label": item.label,
        "lot": world["lot"].number,
        "sample": item.sample_reference,
        "sampled_on": item.sampled_on.isoformat(),
    }
    found = reassessment.review(fresh(item))
    assert any(isolate.identifier in b and "awaits identification" in b for b in found.blockers)
    assert any(f"of {item.label}" in b for b in found.blockers)
    assert any(isolate.identifier in r for r in found.in_progress)
    with pytest.raises(ValidationError, match="awaits identification"):
        conclude(world, item, SUITABLE, today() + timedelta(days=180))
    with pytest.raises(ValidationError, match="awaits identification"):
        conclude(world, item, NOT_SUITABLE)
    # Not before the day the reassessment's sample was taken.
    with pytest.raises(ValidationError, match="before"):
        identify(world, isolate, identified_on=item.sampled_on - timedelta(days=1))
    identification = identify(world, isolate)
    with pytest.raises(ValidationError, match="awaits independent review"):
        conclude(world, item, SUITABLE, today() + timedelta(days=180))
    opened = fresh(item).revision
    sign(world, identification)
    with pytest.raises(ValidationError, match="Record changed"):
        reassessment.conclude(
            actor=world["people"]["author"],
            pin=PIN,
            reassessment=fresh(item),
            expected_revision=opened,
            outcome=SUITABLE,
            retest_on=today() + timedelta(days=180),
            reason="Stale page",
        )
    concluded = conclude(world, item, SUITABLE, today() + timedelta(days=180))
    assert concluded.state == Reassessment.State.CONCLUDED
    (frozen,) = concluded.result_evidence["isolates"]
    assert frozen["identifier"] == isolate.identifier and frozen["reviewed"] is True
    assert frozen["test"]["reassessment"]["label"] == item.label
    assert frozen["identification"]["genus"] == "Staphylococcus"
    with pytest.raises(ValidationError, match="concluded"):
        pick(world, tests["tamc"])
    with pytest.raises(ValidationError, match="concluded"):
        identify(world, isolate, reason="Synthetic: sequenced", species="hominis")


def test_a_conclusion_without_isolates_keeps_the_shape_of_its_evidence(world, tested):
    item, _ = tested
    concluded = conclude(world, item, SUITABLE, today() + timedelta(days=180))
    assert "isolates" not in concluded.result_evidence


def test_a_pending_isolate_keeps_the_reassessment_from_being_withdrawn(world, tested):
    item, tests = tested
    isolate = pick(world, tests["salmonella"])
    assert reassessment.review(fresh(item)).withdraw_refusal.startswith("Testing is in progress")
    with pytest.raises(ValidationError, match=isolate.identifier):
        reassessment.withdraw(
            actor=world["people"]["author"],
            pin=PIN,
            reassessment=fresh(item),
            expected_revision=fresh(item).revision,
            reason="Synthetic: started in error",
        )


def test_whoever_recorded_an_isolate_does_not_conclude(world, tested):
    item, tests = tested
    approver = world["people"]["approver"]
    approver.groups.add(Group.objects.get(name="analyst"))
    isolate = pick(world, tests["tamc"], who="approver")
    assert approver.pk in reassessment.author_ids(fresh(item))
    sign(world, identify(world, isolate))
    with pytest.raises(PermissionDenied, match="recorded an isolate"):
        conclude(world, item, SUITABLE, today() + timedelta(days=180), who="approver")
    assert conclude(world, item, SUITABLE, today() + timedelta(days=180)).outcome == SUITABLE


def test_the_database_guards_the_isolates_of_a_reassessment(world, tested):
    item, tests = tested
    isolate = pick(world, tests["tamc"])
    guarded(
        "UPDATE quality_reassessment SET state = 'withdrawn', decided_at = now() WHERE id = %s",
        [item.pk],
        "concluded or withdrawn only once the isolates",
    )
    sign(world, identify(world, isolate))
    conclude(world, item, SUITABLE, today() + timedelta(days=180))
    guarded(
        "INSERT INTO analytical_isolate (test_id, colony, recorded_by_id, recorded_at, revision) "
        "VALUES (%s, 'x', %s, now(), 1)",
        [tests["tamc"].pk, world["people"]["analyst"].pk],
        "change only while it is open",
    )


def test_an_isolate_of_a_reassessment_test_is_found_on_its_sampling_day(world, tested):
    from trending import flora

    item, tests = tested
    isolate = pick(world, tests["tamc"])
    sign(world, identify(world, isolate))
    start, end = today() - timedelta(days=30), today()
    summary = flora.summarize(flora.Filters(), start, end)
    (row,) = [r for r in summary.rows if r.organism.name == "Staphylococcus epidermidis"]
    assert row.lots == 1 and row.materials == {world["lot"].material}
    assert timezone.localtime(row.last).date() == item.sampled_on
    found = flora.found_of(row.organism, flora.Filters(material=world["lot"].material), start, end)
    assert [pk for _, _, pk in found] == [isolate.pk]


# Pages ----------------------------------------------------------------------------------------


def test_the_pages_name_the_reassessment_and_wait_for_its_isolates(client, world, tested):
    import html

    from django.urls import reverse
    from django.utils.html import strip_tags

    def text(response):
        assert response.status_code == 200
        return " ".join(html.unescape(strip_tags(response.content.decode())).split())

    item, tests = tested
    people = world["people"]
    client.force_login(people["analyst"])
    test_page = text(client.get(reverse("analytical:test_detail", args=[tests["tamc"].pk])))
    assert "Record isolate" in test_page
    assert "The reassessment is not concluded until every isolate" in test_page
    response = client.post(
        reverse("analytical:isolate_new", args=[tests["tamc"].pk]),
        {"colony": "Synthetic: white glossy colony"},
    )
    assert response.status_code == 302
    isolate = isolates.isolates_of(test__reassessment_id=item.pk)[0]
    record = text(client.get(response.url))
    assert f"Isolate {isolate.identifier} · {item.label}" in record
    assert f"Sample {item.sample_reference}" in record and "Sampled" in record
    assert "The reassessment is not concluded until then." in record
    detail = text(client.get(reverse("quality:reassessment_detail", args=[item.pk])))
    assert isolate.identifier in detail and "awaits identification" in detail
    listed = text(client.get(reverse("analytical:isolate_list") + "?tested_for=reassessment"))
    assert isolate.identifier in listed and world["lot"].number in listed
    found = text(client.get(reverse("analytical:isolate_list") + f"?q={item.label}"))
    assert isolate.identifier in found
    sign(world, identify(world, isolate))
    client.force_login(people["author"])
    page = text(client.get(reverse("quality:reassessment_conclude", args=[item.pk])))
    assert f"{isolate.identifier} Staphylococcus epidermidis" in page
    conclude(world, item, SUITABLE, today() + timedelta(days=180))
    record = text(client.get(reverse("analytical:isolate_detail", args=[isolate.pk])))
    assert "Reassessment concluded" in record and f"{item.label} was concluded" in record
