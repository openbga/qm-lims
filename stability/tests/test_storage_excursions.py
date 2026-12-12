"""Storage excursions of a stability chamber, and the pages of storage excursions (synthetic)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse
from django.utils import timezone

from core.models import ElectronicSignature
from laboratory.tests.helpers import make_equipment
from stability import excursions, services
from stability.models import StorageExcursion

from .helpers import PIN, accept, make_lot, started_study
from .test_reserve_custody import make_location, make_reserve
from .test_services import pull_for, record

pytestmark = pytest.mark.django_db(transaction=True)


def chamber_location(people, chamber):
    return services.record_location(
        actor=people["analyst"],
        code=chamber.asset_id,
        name="Synthetic stability chamber",
        condition="25 °C ± 2 °C / 60 % RH ± 5 % RH",
        equipment=chamber,
        reason="Synthetic register",
    )


def excursion_at(people, location, actor="analyst", **values):
    fields = {
        "actor": people[actor],
        "location": location,
        "started_at": timezone.now() - timedelta(hours=5),
        "ended_at": timezone.now() - timedelta(hours=1),
        "parameter": "temperature",
        "extreme": Decimal("31.2"),
        "description": "Compressor fault (synthetic).",
        "monitoring_system": "Synthetic chamber monitoring",
        "monitoring_reference": "CH-ALARM-7",
    }
    fields.update(values)
    return services.record_excursion(**fields)


def page(client, name, *args, query="", code=200):
    response = client.get(reverse(name, args=args) + query)
    assert response.status_code == code, (name, response.status_code)
    return response.content.decode()


def test_a_chamber_excursion_finds_its_studies_and_holds_back_their_pulls(people):
    study = started_study(people, days_ago=200)
    chamber = make_equipment(people, "CH-SYN-25")
    location = chamber_location(people, chamber)
    # Pulled long ago without a chamber: the material left the chamber then.
    gone = pull_for(study, 30)
    record(people, gone, pulled_on=gone.due_date)
    # Pulled long ago and held in the chamber until it is accepted: still there.
    held = pull_for(study, 100)
    record(people, held, chamber=chamber, pulled_on=held.due_date)
    services.attach_pull_evidence(
        actor=people["analyst"],
        pull=held,
        external_sample_ref="EXT-SYN-1",
        evidence_ref="EXT-REPORT-1",
        reason="Synthetic external evidence",
    )
    excursion = excursion_at(people, location)
    found = excursions.held(excursion)
    ((study_found, pulls),) = found.studies
    assert study_found == study
    # The pull held in the chamber and the one still to be pulled.
    assert [p.timepoint.interval_days for p in pulls] == [100, 180]
    assert excursions.for_pull(held) == [excursion]
    with pytest.raises(ValidationError, match=f"{excursion.identifier} at CH-SYN-25 awaits"):
        accept(people, held)
    services.conclude_excursion(
        actor=people["quality"],
        pin=PIN,
        excursion=excursion,
        expected_revision=excursion.revision,
        outcome=StorageExcursion.Outcome.NO_EFFECT,
        reason="Within the tolerance the study allows (synthetic).",
        held=found.token(),
    )
    excursion.refresh_from_db()
    assert excursion.evidence["studies"][0]["study"] == study.identifier
    assert len(excursion.evidence["studies"][0]["pulls"]) == 2
    assert excursions.for_pull(held) == [excursion] and excursions.for_pull(gone) == []
    assert accept(people, held).state == "accepted"
    # Accepted before the next one began: no longer affected by it.
    later = excursion_at(people, location, started_at=timezone.now(), ended_at=None)
    assert [p.timepoint.interval_days for p in excursions.held_pulls(later)] == [180]
    held.refresh_from_db()
    assert excursions.for_pull(held) == [excursion]


def test_a_location_without_equipment_finds_no_study(people):
    location = make_location(people)
    excursion = excursion_at(people, location)
    assert excursions.stored_studies(excursion) == []


def test_only_laboratory_roles_record_and_only_quality_reviews(people):
    location = make_location(people)
    with pytest.raises(PermissionDenied):
        excursion_at(people, location, actor="auditor")
    excursion = excursion_at(people, location, actor="reviewer")
    for who in ("analyst", "reviewer2"):
        with pytest.raises(PermissionDenied):
            services.conclude_excursion(
                actor=people[who],
                pin=PIN,
                excursion=excursion,
                expected_revision=excursion.revision,
                outcome="no_effect",
                reason="Synthetic",
            )


def test_the_pages_record_end_review_and_show_an_excursion(client, people):
    lot = make_lot(people)
    location = make_location(people, "FRIDGE-9", "2–8 °C")
    # Retained the day before: a reserve is placed from the start of the day it was retained, so
    # one retained today would not be held by an excursion that ended just before midnight.
    reserve = make_reserve(
        people, lot, location, retained_on=timezone.localdate() - timedelta(days=1)
    )
    client.force_login(people["analyst"])
    listed = page(client, "stability:excursion_list")
    assert "No storage excursions" in listed or "Record a time" in listed
    new_url = reverse("stability:excursion_new")
    assert new_url in listed
    form = page(client, "stability:excursion_new", query=f"?location={location.pk}")
    assert f'value="{location.pk}" selected' in form
    started = timezone.localtime(timezone.now() - timedelta(hours=2))
    refused = client.post(
        new_url,
        {
            "location": location.pk,
            "started_at": started.strftime("%Y-%m-%dT%H:%M"),
            "parameter": "temperature",
            "description": "Door left open (synthetic).",
            "monitoring_system": "Synthetic logger",
            "monitoring_reference": "LOG-1",
        },
    )
    assert refused.status_code == 422 and "Enter the most extreme reading" in (
        refused.content.decode()
    )
    created = client.post(
        new_url,
        {
            "location": location.pk,
            "started_at": started.strftime("%Y-%m-%dT%H:%M"),
            "parameter": "temperature",
            "extreme": "12.5",
            "description": "Door left open (synthetic).",
            "monitoring_system": "Synthetic logger",
            "monitoring_reference": "LOG-1",
        },
    )
    assert created.status_code == 302
    excursion = StorageExcursion.objects.get()
    detail = page(client, "stability:excursion_detail", excursion.pk)
    assert "Still going on" in detail and "12.5 °C" in detail and "LOG-1" in detail
    assert reserve.identifier in detail and "Awaiting review" in detail
    end_url = reverse("stability:excursion_end", args=[excursion.pk])
    assert end_url in detail
    assert reverse("stability:excursion_conclude", args=[excursion.pk]) not in detail
    # The location, the reserve and the list show it.
    assert excursion.identifier in page(client, "stability:location_detail", location.pk)
    assert excursion.identifier in page(client, "stability:reserve_detail", reserve.pk)
    assert excursion.identifier in page(client, "stability:excursion_list", query="?q=FRIDGE")
    assert excursion.identifier not in page(
        client, "stability:excursion_list", query="?status=concluded"
    )
    ended = timezone.localtime(timezone.now() - timedelta(minutes=5))
    done = client.post(
        end_url,
        {
            "expected_revision": excursion.revision,
            "ended_at": ended.strftime("%Y-%m-%dT%H:%M"),
            "reason": "Back within 2–8 °C on the logger (synthetic).",
        },
    )
    assert done.status_code == 302
    excursion.refresh_from_db()
    assert excursion.ended_at is not None and excursion.end_recorded_by == people["analyst"]
    # Quality reviews it; the analyst who recorded it cannot open the review.
    assert client.get(reverse("stability:excursion_conclude", args=[excursion.pk])).status_code == (
        403
    )
    client.force_login(people["quality"])
    detail = page(client, "stability:excursion_detail", excursion.pk)
    conclude_url = reverse("stability:excursion_conclude", args=[excursion.pk])
    assert conclude_url in detail
    assert reverse("impact:new") + f"?excursion={excursion.pk}" in detail
    sign = page(client, "stability:excursion_conclude", excursion.pk)
    assert 'name="pin"' in sign and "1 reserve sample(s)" in sign
    token = excursions.held(excursion).token()
    assert f'value="{token}"' in sign
    signed = client.post(
        conclude_url,
        {
            "expected_revision": excursion.revision,
            "held": token,
            "outcome": "no_effect",
            "reason": "12.5 °C for under two hours; the label allows it (synthetic).",
            "signature_username": "quality",
            "pin": PIN,
        },
    )
    assert signed.status_code == 302, signed.content.decode()[:2000]
    assert ElectronicSignature.objects.filter(meaning="excursion_reviewed").count() == 1
    detail = page(client, "stability:excursion_detail", excursion.pk)
    assert "No effect" in detail and "As frozen with the conclusion." in detail
    assert reserve.identifier in detail and conclude_url not in detail


def test_the_impact_assessment_starts_from_the_excursion(client, people):
    location = make_location(people, "FRIDGE-9", "2–8 °C")
    make_reserve(people, make_lot(people), location)
    excursion = excursion_at(people, location)
    client.force_login(people["quality"])
    start = page(client, "impact:new", query=f"?excursion={excursion.pk}")
    assert excursion.identifier in start and "FRIDGE-9 outside 2–8 °C" in start
    assert page(client, "stability:excursion_withdraw", excursion.pk)
    withdrawn = client.post(
        reverse("stability:excursion_withdraw", args=[excursion.pk]),
        {
            "expected_revision": excursion.revision,
            "reason": "Recorded at the wrong location (synthetic).",
            "signature_username": "quality",
            "pin": PIN,
        },
    )
    assert withdrawn.status_code == 302
    detail = page(client, "stability:excursion_detail", excursion.pk)
    assert "Withdrawn: recorded in error" in detail
    assert page(client, "stability:excursion_conclude", excursion.pk, code=403)


def test_readers_see_excursions_but_cannot_record_or_review(client, people):
    location = make_location(people)
    excursion = excursion_at(people, location)
    client.force_login(people["auditor"])
    assert excursion.identifier in page(client, "stability:excursion_list")
    detail = page(client, "stability:excursion_detail", excursion.pk)
    assert reverse("stability:excursion_end", args=[excursion.pk]) not in detail
    for name, args in (
        ("stability:excursion_new", ()),
        ("stability:excursion_end", (excursion.pk,)),
        ("stability:excursion_conclude", (excursion.pk,)),
        ("stability:excursion_withdraw", (excursion.pk,)),
    ):
        assert client.get(reverse(name, args=args)).status_code == 403, name


def test_frozen_times_are_shown_in_the_laboratory_time_zone(client, people, settings):
    settings.TIME_ZONE = "Europe/Berlin"
    location = make_location(people, "FRIDGE-9", "2–8 °C")
    # Retained the day before (in Berlin): the excursion ends an hour ago, before today began
    # there in the first hour of a Berlin day.
    yesterday = timezone.localdate() - timedelta(days=1)
    reserve = make_reserve(people, make_lot(people), location, retained_on=yesterday)
    excursion = excursion_at(people, location)
    services.conclude_excursion(
        actor=people["quality"],
        pin=PIN,
        excursion=excursion,
        expected_revision=excursion.revision,
        outcome=StorageExcursion.Outcome.NO_EFFECT,
        reason="Synthetic",
        held=excursions.held(excursion).token(),
    )
    client.force_login(people["auditor"])
    detail = page(client, "stability:excursion_detail", excursion.pk)
    assert reserve.identifier in detail
    assert f"Since {reserve.retained_on.isoformat()} 00:00 CET" in detail
    # A location kept by no chamber lists no stability studies.
    assert "Stability studies stored in the chamber" not in detail
