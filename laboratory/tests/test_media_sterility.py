"""Tests of the sterility of an uninoculated culture medium and of the ecometric growth index in
a check of the medium: how each result is judged, that a check of sterility alone does not release
a medium (in the services, the list and the database), that a failed sterility check of a medium
in use stops its use, and the pages (synthetic data only)."""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django.urls import reverse
from django.utils import timezone

from laboratory import growth
from laboratory.eligibility import (
    failed_in_use_check,
    growth_refusal,
    reagent_eligibility,
    reagent_filter,
)
from laboratory.models import GrowthPromotionCheck, ReagentLot

from .helpers import PASSING_RESULTS, make_medium, record_growth_check, release_lot

pytestmark = pytest.mark.django_db(transaction=True)


def fresh(obj):
    return type(obj).objects.get(pk=obj.pk)


def sterility(units="10", grown="0", maximum="0", incubation="30–35 °C, 3 days", **extra):
    return {
        "property": "sterility",
        "incubation": incubation,
        "units": units,
        "units_grown": grown,
        "maximum": maximum,
        **extra,
    }


def ecometric(index="4", limit="3.5", kind="ecometric_growth", inoculum="1000", **extra):
    return {
        "property": kind,
        "organism": "Escherichia coli" if kind == "ecometric_growth" else "Bacillus cereus",
        "strain": "WDCM 00013" if kind == "ecometric_growth" else "WDCM 00001",
        "incubation": "37 °C, 24 h",
        "inoculum": inoculum,
        "index": index,
        ("minimum" if kind == "ecometric_growth" else "maximum"): limit,
        **extra,
    }


def evaluated(row):
    return growth.evaluate(row, 1)


def refused(row, match):
    with pytest.raises(ValidationError, match=match):
        evaluated(row)


# --- Each result, judged ------------------------------------------------------------------------


@pytest.mark.django_db(transaction=False)
def test_sterility_passes_with_no_more_units_grown_than_allowed():
    clean = evaluated(sterility())
    assert clean["passed"] and clean["units"] == 10 and clean["units_grown"] == 0
    assert clean["organism"] == "" and clean["strain"] == "" and clean["inoculum"] is None
    assert growth.result_text(clean) == "0 of 10 units with growth; passes with none"
    assert growth.subject(clean) == "Uninoculated medium"
    assert not evaluated(sterility(grown="1"))["passed"]
    allowed = evaluated(sterility(units="100", grown="1", maximum="1"))
    assert allowed["passed"] and allowed["maximum"] == "1"
    assert growth.result_text(allowed) == "1 of 100 units with growth; passes with 1 or fewer"
    assert not evaluated(sterility(units="100", grown="2", maximum="1"))["passed"]
    assert growth.result_text(evaluated(sterility(units="1"))).startswith("0 of 1 unit with")


@pytest.mark.django_db(transaction=False)
def test_sterility_names_no_organism_and_states_its_units_and_allowance():
    refused(sterility(organism="Staphylococcus aureus"), "names no organism, strain or inoculum")
    refused(sterility(strain="ATCC 6538"), "names no organism, strain or inoculum")
    refused(sterility(inoculum="50"), "names no organism, strain or inoculum")
    refused(sterility(incubation=""), "state the incubation")
    refused(sterility(units=""), "give the units incubated")
    refused(sterility(units="0"), "from 1 to 10,000")
    refused(sterility(units="2.5"), "whole number")
    refused(sterility(grown=""), "give the units with growth")
    refused(sterility(grown="11"), "no more units show growth than were incubated")
    refused(sterility(maximum=""), "the most units with growth your procedure allows")
    # Allowing every unit to grow would pass any result.
    refused(sterility(maximum="10"), "fewer than the units incubated")
    refused(sterility(colonies=[3]), "takes no colonies on the medium")
    refused(sterility(index="2"), "takes no growth index")


@pytest.mark.django_db(transaction=False)
def test_the_ecometric_index_passes_at_the_minimum_or_maximum_stated():
    target = evaluated(ecometric("3.5", "3.5"))
    assert target["passed"] and target["index"] == "3.5" and target["minimum"] == "3.5"
    assert growth.result_text(target) == "Absolute growth index 3.5; at least 3.5 passes"
    assert not evaluated(ecometric("3", "3.5"))["passed"]
    background = evaluated(ecometric("2", "2", kind="ecometric_inhibition"))
    assert background["passed"] and background["maximum"] == "2"
    assert growth.result_text(background) == "Absolute growth index 2; at most 2 passes"
    assert not evaluated(ecometric("2.5", "2", kind="ecometric_inhibition"))["passed"]
    # Exact decimals: 4.0 is 4, judged without rounding.
    assert evaluated(ecometric("4.0", "4"))["passed"]
    assert not evaluated(ecometric("3.9", "4"))["passed"]


@pytest.mark.django_db(transaction=False)
def test_the_ecometric_index_and_its_limits_are_bounded():
    refused(ecometric(""), "give the absolute growth index")
    refused(ecometric("5.5"), "from 0 to 5")
    refused(ecometric("-1"), "from 0 to 5")
    refused(ecometric("3.25"), "at most one decimal place")
    refused(ecometric("x"), "is a number")
    refused(ecometric(limit=""), "the least index your procedure states")
    refused(ecometric(limit="0"), "from 0.1 to 5")
    refused(ecometric(kind="ecometric_inhibition", limit="5"), "below 5")
    refused(ecometric(kind="ecometric_inhibition", limit=""), "the highest index")
    # A non-target organism is challenged with at least 100 CFU.
    refused(ecometric(kind="ecometric_inhibition", inoculum="50"), "at least 100 CFU")
    refused(ecometric(maximum="2"), "takes no maximum")
    refused(ecometric(kind="ecometric_inhibition", minimum="2"), "takes no minimum")
    refused(ecometric(organism=""), "name the test organism")


@pytest.mark.django_db(transaction=False)
def test_the_boundaries_of_an_index_and_of_the_units_pass():
    assert evaluated(ecometric("5", "5"))["passed"]
    assert evaluated(ecometric("0", "4.9", kind="ecometric_inhibition"))["passed"]
    assert not evaluated(ecometric("5", "4.9", kind="ecometric_inhibition"))["passed"]
    assert not evaluated(ecometric("0", "0.1"))["passed"]
    most = evaluated(sterility(units="10000", grown="9999", maximum="9999"))
    assert most["passed"] and most["units"] == 10_000
    refused(sterility(units="10001"), "from 1 to 10,000")


@pytest.mark.django_db(transaction=False)
def test_sterility_is_checked_once_for_each_incubation():
    results, passed = growth.evaluate_all(
        [sterility(), sterility(incubation="20–25 °C, 5 days"), *PASSING_RESULTS]
    )
    assert passed and [r["property"] for r in results][:2] == ["sterility", "sterility"]
    assert growth.tests_growth(results)
    assert not growth.tests_growth(results[:2])
    with pytest.raises(ValidationError, match="once for each incubation"):
        growth.evaluate_all([sterility(), sterility(units="20")])
    _, passed = growth.evaluate_all([sterility(grown="1"), *PASSING_RESULTS])
    assert not passed


# --- Release, use and the database --------------------------------------------------------------


def test_sterility_alone_does_not_release_a_medium(people):
    lot = make_medium(people)
    sterile = record_growth_check(people, lot, [sterility()])
    assert sterile.passed
    assert growth_refusal(fresh(lot)).startswith("Culture medium checked for sterility only")
    with pytest.raises(ValidationError, match="checked for sterility only"):
        release_lot(people, fresh(lot))
    assert fresh(lot).state == ReagentLot.State.RECEIVED
    # It still waits on the list of media awaiting a passing check.
    assert lot in reagent_filter(ReagentLot.objects.all(), "growth")
    promoted = record_growth_check(people, lot, who="analyst2")
    assert lot not in reagent_filter(ReagentLot.objects.all(), "growth")
    released = release_lot(people, fresh(lot))
    assert released.state == ReagentLot.State.RELEASED
    # The medium was released on its growth promotion, recorded before the later sterility.
    assert reagent_eligibility(released).evidence["growth_promotion"] == promoted.pk


def test_a_later_check_of_sterility_alone_is_not_the_check_a_medium_was_released_on(client, people):
    lot = make_medium(people)
    promoted = record_growth_check(people, lot)
    record_growth_check(people, lot, [sterility()], who="analyst2")
    # The release page shows both checks, the later one as sterility only.
    client.force_login(people["reviewer"])
    page = client.get(reverse("laboratory:reagent_release", args=[lot.pk])).content.decode()
    assert "sterility only" in page
    released = release_lot(people, fresh(lot))
    assert reagent_eligibility(released).evidence["growth_promotion"] == promoted.pk
    # A new lot of the same medium starts from the organisms, not from the sterility alone.
    other = make_medium(people, "MED-002")
    client.force_login(people["analyst"])
    url = reverse("laboratory:reagent_growth_check", args=[other.pk])
    forms = client.get(url).context["formset"].forms
    assert forms[0].initial["organism"] == "Staphylococcus aureus"
    # Once its growth promotion passed, a passing sterility check says the lot may be released.
    record_growth_check(people, other, who="analyst2")
    response = client.post(url, form_values(other, sterility()), follow=True)
    assert "may release the lot" in response.content.decode()


def test_a_reviewer_is_offered_no_release_on_sterility_alone(client, people):
    lot = make_medium(people)
    record_growth_check(people, lot, [sterility()])
    client.force_login(people["reviewer"])
    detail = client.get(reverse("laboratory:reagent_detail", args=[lot.pk])).content.decode()
    assert "Culture medium checked for sterility only" in detail
    assert reverse("laboratory:reagent_release", args=[lot.pk]) not in detail
    response = client.get(reverse("laboratory:reagent_release", args=[lot.pk]))
    assert response.status_code == 403
    assert "Culture medium checked for sterility only" in response.content.decode()


def test_a_failed_sterility_check_stops_the_release(people):
    lot = make_medium(people)
    record_growth_check(people, lot)
    failed = record_growth_check(people, lot, [sterility(grown="2")], who="analyst2")
    assert not failed.passed
    with pytest.raises(ValidationError, match=f"read on {failed.read_on.isoformat()}, failed"):
        release_lot(people, fresh(lot))
    assert lot in reagent_filter(ReagentLot.objects.all(), "growth")


def test_a_check_with_sterility_and_growth_releases_the_medium(people):
    lot = make_medium(people)
    check = record_growth_check(people, lot, [sterility(), ecometric(), *PASSING_RESULTS[:1]])
    assert check.passed and growth.tests_growth(check.results)
    released = release_lot(people, fresh(lot))
    assert reagent_eligibility(released).evidence["growth_promotion"] == check.pk


def test_a_failed_sterility_check_of_a_medium_in_use_stops_its_use(people):
    lot = make_medium(people, release=True)
    failed = record_growth_check(
        people,
        lot,
        [sterility(units="20", grown="1", incubation="20–25 °C, 14 days")],
        purpose=GrowthPromotionCheck.Purpose.IN_USE,
    )
    assert failed_in_use_check(fresh(lot)) == failed
    finding = reagent_eligibility(fresh(lot))
    assert not finding.ok
    assert any("in use, read on" in reason for reason in finding.reasons)
    assert lot in reagent_filter(ReagentLot.objects.all(), "in_use_failed")


def test_the_database_releases_a_medium_only_on_a_check_of_its_growth(people):
    lot = make_medium(people)
    record_growth_check(people, lot, [sterility()])
    release = {"state": "released", "released_at": timezone.now(), "revision": fresh(lot).revision}
    release["revision"] += 1
    with pytest.raises(DatabaseError, match="passing growth-promotion check"):
        with transaction.atomic():
            ReagentLot.objects.filter(pk=lot.pk).update(**release)
    record_growth_check(people, lot, [ecometric()], who="analyst2")
    release["revision"] = fresh(lot).revision + 1
    ReagentLot.objects.filter(pk=lot.pk).update(**release)
    assert fresh(lot).state == ReagentLot.State.RELEASED


# --- Pages --------------------------------------------------------------------------------------


def rows(*results):
    data = {
        "results-TOTAL_FORMS": str(max(2, len(results))),
        "results-INITIAL_FORMS": "0",
        "results-MIN_NUM_FORMS": "0",
        "results-MAX_NUM_FORMS": "8",
    }
    for n, row in enumerate(results):
        for key, value in row.items():
            data[f"results-{n}-{key}"] = value
    return data


def form_values(lot, *results):
    return {
        "read_on": timezone.localdate().isoformat(),
        "procedure": "SOP-MIC-031 v1",
        "compared_with": "",
        "note": "",
        "expected_revision": fresh(lot).revision,
        **rows(*results),
    }


def test_an_analyst_records_sterility_and_an_ecometric_index_through_the_page(client, people):
    lot = make_medium(people, "MED-VRBG", name="Synthetic violet red bile glucose agar")
    client.force_login(people["analyst"])
    url = reverse("laboratory:reagent_growth_check", args=[lot.pk])
    page = client.get(url).content.decode()
    assert "Sterility of the uninoculated medium" in page and "Absolute growth index" in page
    response = client.post(
        url,
        form_values(
            lot,
            sterility(units="12"),
            ecometric("4.5", "4"),
            ecometric("1.5", "2", kind="ecometric_inhibition"),
        ),
    )
    assert response.status_code == 302, response.content.decode()[:2000]
    check = GrowthPromotionCheck.objects.get(lot=lot)
    assert check.passed
    assert "may release the lot" in client.get(response.url).content.decode()
    assert [r["property"] for r in check.results] == [
        "sterility",
        "ecometric_growth",
        "ecometric_inhibition",
    ]
    detail = client.get(reverse("laboratory:reagent_detail", args=[lot.pk])).content.decode()
    assert "Uninoculated medium" in detail
    assert "0 of 12 units with growth; passes with none" in detail
    assert "Absolute growth index 4.5; at least 4 passes" in detail
    assert "None CFU" not in detail
    # A new check of the same medium starts with the limits of this one.
    other = make_medium(people, "MED-VRBG-2", name="Synthetic violet red bile glucose agar")
    forms = (
        client.get(reverse("laboratory:reagent_growth_check", args=[other.pk]))
        .context["formset"]
        .forms
    )
    assert forms[0].initial["maximum"] == Decimal("0") and "units" not in forms[0].initial
    assert forms[1].initial["minimum"] == Decimal("4")
    assert forms[2].initial["maximum"] == Decimal("2")


def test_a_check_of_sterility_alone_says_it_does_not_release_the_lot(client, people):
    lot = make_medium(people, "MED-TSA", name="Synthetic tryptone soya agar")
    client.force_login(people["analyst"])
    url = reverse("laboratory:reagent_growth_check", args=[lot.pk])
    response = client.post(url, form_values(lot, sterility()), follow=True)
    text = response.content.decode()
    assert "It checks sterility only: the lot is released once a check of its growth" in text
    assert "Culture medium checked for sterility only" in text


def test_the_page_says_what_a_sterility_row_is_missing(client, people):
    lot = make_medium(people, "MED-PCA", name="Synthetic plate count agar")
    client.force_login(people["analyst"])
    url = reverse("laboratory:reagent_growth_check", args=[lot.pk])
    response = client.post(url, form_values(lot, sterility(organism="Escherichia coli")))
    assert response.status_code == 422
    assert "names no organism, strain or inoculum" in response.content.decode()
    response = client.post(url, form_values(lot, {**ecometric(), "organism": ""}))
    assert response.status_code == 422
    assert "name the test organism" in response.content.decode()
    assert not GrowthPromotionCheck.objects.filter(lot=lot).exists()


def test_the_set_aside_page_names_the_uninoculated_medium(client, people):
    lot = make_medium(people)
    check = record_growth_check(people, lot, [sterility(grown="3")])
    client.force_login(people["quality"])
    page = client.get(reverse("laboratory:growth_check_set_aside", args=[check.pk]))
    assert page.status_code == 200
    text = page.content.decode()
    assert "Uninoculated medium, sterility of the uninoculated medium" in text
    assert "3 of 10 units with growth; passes with none (failed)" in text
