"""Pages of a test counted on plates: the test record's plates panel and actions, and the pages
that put plates into the incubator, read them, set them aside and correct their colonies."""

from decimal import Decimal

import pytest
from django.urls import reverse

from analytical import plates
from analytical.models import Observation, PlateSet

from .conftest import INCUBATOR, MEDIUM, fresh, login, read, start

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("plain_static")]


def page(client, user, test):
    response = login(client, user).get(reverse("analytical:test_detail", args=[test.pk]))
    assert response.status_code == 200
    return response.content.decode()


def test_the_test_page_offers_plates_to_an_analyst_only(client, people, tamc):
    body = page(client, people["analyst"], tamc)
    assert reverse("analytical:plates_new", args=[tamc.pk]) in body
    assert "Plates into the incubator" in body
    assert reverse("analytical:observation_new", args=[tamc.pk]) not in body
    assert "No plates yet" in body
    assert "Synthetic casein soya bean digest agar" in body
    body = page(client, people["reviewer"], tamc)
    assert reverse("analytical:plates_new", args=[tamc.pk]) not in body


def test_plates_go_into_the_incubator_through_the_page(client, people, tamc):
    login(client, people["analyst"])
    url = reverse("analytical:plates_new", args=[tamc.pk])
    response = client.get(url)
    body = response.content.decode()
    assert response.status_code == 200
    assert "Incubation: Synthetic casein soya bean digest agar" in body
    assert "Dilution 1 (least diluted)" in body
    response = client.post(
        url,
        {
            "incubator_id": str(INCUBATOR),
            "temperature": "31.0",
            "reagent_ids": [str(MEDIUM)],
            "factor_1": "10",
            "volume_1": "1",
            "plates_1": "2",
            "factor_2": "100",
            "volume_2": "",
            "plates_2": "2",
        },
    )
    assert response.status_code == 422
    assert "Give the factor, the volume and the plates of this dilution" in (
        response.content.decode()
    )
    response = client.post(
        url,
        {
            "incubator_id": str(INCUBATOR),
            "temperature": "31.0",
            "reagent_ids": [str(MEDIUM)],
            "factor_1": "10",
            "volume_1": "1",
            "plates_1": "2",
        },
    )
    assert response.status_code == 302
    plate_set = PlateSet.objects.get(test=tamc)
    assert plate_set.dilutions == [{"factor": "10", "volume": "1", "plates": 2}]
    body = page(client, people["analyst"], tamc)
    assert "Incubating" in body and "SYN-INC-01" in body
    assert reverse("analytical:plates_read", args=[plate_set.pk]) not in body
    assert reverse("analytical:plates_set_aside", args=[plate_set.pk]) in body
    # Every replicate has its plates: the action is no longer offered.
    assert reverse("analytical:plates_new", args=[tamc.pk]) not in body
    assert client.get(url).status_code == 302


def test_plates_are_read_through_the_page(client, people, tamc, later):
    plate_set = start(people, tamc)
    login(client, people["analyst2"])
    url = reverse("analytical:plates_read", args=[plate_set.pk])
    response = client.get(url)
    assert response.status_code == 302  # before the window opens
    later.hours = 80
    body = page(client, people["analyst2"], tamc)
    assert "Ready to read" in body and url in body
    response = client.get(url)
    body = response.content.decode()
    assert response.status_code == 200
    assert "Dilution 1 in 10 · 1 mL on each plate" in body
    data = {
        "count_1_1": "TNTC",
        "count_1_2": "TNTC",
        "count_2_1": "290",
        "count_2_2": "TNTC",
        "temperature": "32.0",
        "raw_reference": "MB-WS-2",
    }
    response = client.post(url, data)
    assert response.status_code == 422
    assert "No dilution can be counted" in response.content.decode()
    assert fresh(plate_set).is_open
    data.update({"count_1_1": "51", "count_1_2": "49", "count_2_1": "6", "count_2_2": "4"})
    response = client.post(url, data)
    assert response.status_code == 302
    observation = Observation.objects.get(plate_set=plate_set)
    assert observation.value_text == "500"
    body = page(client, people["analyst2"], tamc)
    assert "Dilution 1 in 10 used: mean of 2 plates 50 × 10 ÷ 1 mL = 500 CFU/g" in body
    assert reverse("analytical:plates_correct", args=[observation.pk]) in body
    assert reverse("analytical:observation_correct", args=[observation.pk]) not in body


def test_plates_not_countable_are_kept_through_the_page(client, people, tamc, later):
    plate_set = start(people, tamc)
    later.hours = 100
    login(client, people["analyst"])
    url = reverse("analytical:plates_read", args=[plate_set.pk])
    response = client.post(
        url,
        {
            "count_1_1": "TNTC",
            "count_1_2": "TNTC",
            "count_2_1": "TNTC",
            "count_2_2": "TNTC",
            "temperature": "32.0",
            "raw_reference": "MB-WS-3",
            "not_countable": "on",
            "reason": "Overgrown",
        },
    )
    assert response.status_code == 302
    assert fresh(plate_set).outcome == "not_countable"
    body = page(client, people["analyst"], tamc)
    assert "Not countable" in body and "Overgrown" in body


def test_plates_are_set_aside_through_the_page(client, people, tamc):
    plate_set = start(people, tamc)
    login(client, people["analyst"])
    url = reverse("analytical:plates_set_aside", args=[plate_set.pk])
    assert client.get(url).status_code == 200
    assert client.post(url, {"reason": ""}).status_code == 422
    assert client.post(url, {"reason": "Plates dropped"}).status_code == 302
    assert fresh(plate_set).outcome == "set_aside"
    body = page(client, people["analyst"], tamc)
    assert "Set aside" in body and "Plates dropped" in body
    assert client.get(url).status_code == 302


def test_colonies_are_corrected_through_the_page(client, people, tamc, later):
    plate_set = start(people, tamc)
    later.hours = 80
    original = read(people, plate_set, [[23, 26], [3, 1]])
    login(client, people["analyst"])
    url = reverse("analytical:plates_correct", args=[original.pk])
    response = client.get(url)
    body = response.content.decode()
    assert response.status_code == 200
    assert 'value="23"' in body and "1 in 10, 1 mL × 2 plates: 23, 26" in body
    response = client.post(
        url,
        {
            "count_1_1": "32",
            "count_1_2": "26",
            "count_2_1": "3",
            "count_2_2": "1",
            "raw_reference": "MB-WS-1 recount",
            "reason": "Plate 1 recounted",
        },
    )
    assert response.status_code == 302
    assert Observation.objects.get(supersedes=original).value_text == "290"
    assert client.get(url).status_code == 302


def test_reviewers_and_quality_get_no_plate_pages(client, people, tamc):
    plate_set = start(people, tamc)
    for who in ("reviewer", "quality"):
        login(client, people[who])
        for name, pk in [
            ("analytical:plates_new", tamc.pk),
            ("analytical:plates_read", plate_set.pk),
            ("analytical:plates_set_aside", plate_set.pk),
        ]:
            assert client.get(reverse(name, args=[pk])).status_code == 403


def test_the_page_states_what_the_plates_show(people, tamc, later):
    plate_set = start(people, tamc)
    summary = dict(plates.plate_summary(fresh(plate_set), fresh(tamc).spec.plate_count))
    assert summary["Dilutions plated"] == "1 in 10, 1 mL × 2 plates; 1 in 100, 1 mL × 2 plates"
    assert "SYN-INC-01 at 32.5 °C" in summary["Incubator"]
    assert plates.procedure_text(fresh(tamc).spec.plate_count).startswith(
        "Synthetic casein soya bean digest agar; at least 2 plates at each dilution"
    )
    assert Decimal(fresh(plate_set).temperature_in) == Decimal("32.5")


def test_typed_entry_pages_send_a_plate_test_back(client, people, tamc, later):
    login(client, people["analyst"])
    response = client.get(reverse("analytical:observation_new", args=[tamc.pk]), follow=True)
    assert response.redirect_chain[-1][0] == reverse("analytical:test_detail", args=[tamc.pk])
    assert "This result is counted on plates" in response.content.decode()
    plate_set = start(people, tamc)
    later.hours = 80
    observation = read(people, plate_set, [[23, 26], [3, 1]])
    response = client.get(reverse("analytical:observation_correct", args=[observation.pk]))
    assert response.status_code == 302
