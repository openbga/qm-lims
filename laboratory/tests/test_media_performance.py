"""Performance tests of culture media beyond the harmonised growth-promotion criteria: the
productivity ratio and the selectivity factor against a reference medium, judged at the minimum
the laboratory's procedure states, growth and inhibition scored 0 to 2, and specificity; the
reference medium a check names, its refusals and the database guards (synthetic data only)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import DatabaseError, IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from core.models import AuditEvent
from laboratory import growth, services
from laboratory.eligibility import growth_refusal
from laboratory.models import GrowthPromotionCheck, ReagentLot

from .helpers import make_medium, make_reagent, record_growth_check, release_lot

REFERENCE = object()  # stands for the reference medium a check names


def fresh(obj):
    return type(obj).objects.get(pk=obj.pk)


def productivity(colonies, reference_colonies, minimum="0.5", **extra):
    return {
        "property": "productivity",
        "organism": "Salmonella Typhimurium",
        "strain": "ATCC 14028",
        "incubation": "37 °C, 24 h",
        "inoculum": "100",
        "colonies": colonies,
        "reference_colonies": reference_colonies,
        "minimum": minimum,
        **extra,
    }


def selectivity(reference, medium, minimum="2", lowest=None, **extra):
    return {
        "property": "selectivity",
        "organism": "Enterococcus faecalis",
        "strain": "ATCC 29212",
        "incubation": "37 °C, 24 h",
        "inoculum": "100000",
        "reference_dilution": reference,
        "medium_dilution": medium,
        "lowest_dilution": lowest,
        "minimum": minimum,
        **extra,
    }


def scored(kind, observation, inoculum="10000", organism="Escherichia coli"):
    return {
        "property": kind,
        "organism": organism,
        "strain": "ATCC 25922",
        "incubation": "37 °C, 24 h",
        "inoculum": inoculum,
        "observation": observation,
    }


# --- Productivity ratio (no database) ---------------------------------------------------------


@pytest.mark.parametrize(
    ("colonies", "reference", "minimum", "ratio", "passed"),
    [
        ([85, 90], [100, 104], "0.7", "0.86", True),  # 175 / 204
        ([50], [100], "0.5", "0.5", True),  # exactly the minimum passes
        ([49], [100], "0.5", "0.49", False),
        ([99], [200], "0.5", "0.5", True),  # 0.495 rounds half up to 0.50, as shown
        ([989], [2000], "0.5", "0.49", False),  # 0.4945 rounds to 0.49
        ([140], [100], "0.7", "1.4", True),  # above 1: the minimum is the only criterion
        ([0, 0], [100, 98], "0.1", "0", False),
    ],
)
def test_the_productivity_ratio_is_rounded_to_two_places_and_judged_at_the_minimum(
    colonies, reference, minimum, ratio, passed
):
    result = growth.evaluate(productivity(colonies, reference, minimum), 1, None, REFERENCE)
    assert result["ratio"] == ratio and result["passed"] is passed
    assert result["minimum"] == growth.plain(Decimal(minimum))
    assert result["colonies"] == colonies and result["reference_colonies"] == reference


def test_a_productivity_ratio_needs_the_reference_medium_and_as_many_plates():
    row = productivity([85, 90], [100, 104])
    with pytest.raises(ValidationError, match="name the reference medium"):
        growth.evaluate(row, 1)
    with pytest.raises(ValidationError, match="as many plates of the reference medium"):
        growth.evaluate(productivity([85, 90], [100]), 1, None, REFERENCE)
    with pytest.raises(ValidationError, match="plate of the reference medium, from 1 to 4"):
        growth.evaluate(productivity([85], []), 1, None, REFERENCE)
    with pytest.raises(ValidationError, match="plate of the medium, from 1 to 4"):
        growth.evaluate(productivity([], [100]), 1, None, REFERENCE)
    with pytest.raises(ValidationError, match="no colonies, so no ratio"):
        growth.evaluate(productivity([5], [0]), 1, None, REFERENCE)


@pytest.mark.parametrize(
    ("minimum", "message"),
    [
        ("", "give the minimum ratio"),
        (None, "give the minimum ratio"),
        ("0", "above zero and not more than 2"),
        ("-0.5", "above zero"),
        ("2.01", "not more than 2"),
        ("0.705", "at most 2 decimal places"),
        ("abc", "is a number"),
        ("NaN", "above zero"),
    ],
)
def test_the_minimum_ratio_is_stated_by_the_procedure(minimum, message):
    with pytest.raises(ValidationError, match=message):
        growth.evaluate(productivity([85], [100], minimum), 1, None, REFERENCE)


def test_the_text_of_a_productivity_ratio():
    result = growth.evaluate(productivity([85, 90], [100, 104], "0.70"), 1, None, REFERENCE)
    assert growth.result_text(result) == (
        "Ratio 0.86: 175 colonies on the medium (plates 85, 90), 204 on the reference medium "
        "(plates 100, 104); minimum 0.7"
    )


# --- Selectivity factor (no database) ---------------------------------------------------------


@pytest.mark.parametrize(
    ("reference", "medium", "lowest", "minimum", "factor", "at_least", "passed"),
    [
        ("4", "2", None, "2", "2", False, True),
        ("4", "3", None, "2", "1", False, False),
        ("5", "1", None, "2", "4", False, True),
        ("2", "3", None, "1", "-1", False, False),  # grew further on the selective medium
        ("6", "0", None, "6", "6", False, True),
        # No growth on the medium from 10^-1: growth, if any, at 10^0 or less diluted.
        ("4", "none", "1", "2", "4", True, True),
        ("1", "none", "1", "2", "1", True, False),  # tested too diluted to show 2
        ("4", "none", "0", "5", "5", True, True),
        ("3", "none", "2", "1.5", "2", True, True),
    ],
)
def test_the_selectivity_factor_is_the_difference_of_the_powers_of_ten(
    reference, medium, lowest, minimum, factor, at_least, passed
):
    result = growth.evaluate(selectivity(reference, medium, minimum, lowest), 1, None, REFERENCE)
    assert result["factor"] == factor and result["at_least"] is at_least
    assert result["passed"] is passed
    assert result["medium_dilution"] == (None if medium == "none" else int(medium))
    assert result["lowest_dilution"] == (int(lowest) if lowest else None)


def test_a_selectivity_factor_takes_its_dilutions_and_minimum():
    def refused(row, message, reference=REFERENCE):
        with pytest.raises(ValidationError, match=message):
            growth.evaluate(row, 3, None, reference)

    refused(selectivity("4", "2"), "Result 3: name the reference medium", reference=None)
    refused(selectivity("", "2"), "highest dilution with growth on the reference medium")
    refused(selectivity("4", ""), "comparable growth on the medium, or that none grew")
    refused(selectivity("11", "2"), "power of ten from 0 to 10")
    refused(selectivity("4", "-1"), "power of ten from 0 to 10")
    refused(selectivity("4", "x"), "power of ten from 0 to 10")
    refused(selectivity("4", "none"), "the lowest dilution tested on the medium")
    # Not tested where the reference medium grew: no factor at all, not a failure.
    refused(selectivity("4", "none", lowest="5"), "not tested at the dilutions that grew")
    refused(selectivity("4", "2", lowest="1"), "only when no dilution grew")
    refused(selectivity("4", "2", minimum=""), "give the minimum factor")
    refused(selectivity("4", "2", minimum="2.25"), "at most 1 decimal place")
    refused(selectivity("4", "2", minimum="10.5"), "not more than 10")
    refused({**selectivity("4", "2"), "inoculum": "99"}, "at least 100 CFU")


def test_the_text_of_a_selectivity_factor():
    grown = growth.evaluate(selectivity("4", "2"), 1, None, REFERENCE)
    assert growth.result_text(grown) == (
        "Factor 2: growth on the reference medium to 10⁻⁴, growth on the medium to 10⁻²; minimum 2"
    )
    none = growth.evaluate(selectivity("5", "none", "2", "0"), 1, None, REFERENCE)
    assert growth.result_text(none) == (
        "Factor at least 6: growth on the reference medium to 10⁻⁵, no growth on the medium "
        "from 10⁰; minimum 2"
    )


# --- Scores and specificity (no database) -----------------------------------------------------


@pytest.mark.parametrize(
    ("kind", "observation", "passed"),
    [
        ("scored_growth", "score_2", True),
        ("scored_growth", "score_1", False),
        ("scored_growth", "score_0", False),
        ("scored_inhibition", "score_0", True),
        ("scored_inhibition", "score_1", True),  # partly inhibited
        ("scored_inhibition", "score_2", False),
        ("specificity", "not_typical", True),
        ("specificity", "typical", False),
    ],
)
def test_a_score_or_specificity_passes_on_what_its_property_asks(kind, observation, passed):
    result = growth.evaluate(scored(kind, observation), 1)
    assert result["passed"] is passed
    assert growth.result_text(result) == growth.OBSERVATION_LABELS[observation]


def test_each_new_property_takes_its_own_findings_and_inoculum():
    with pytest.raises(ValidationError, match="record what was observed"):
        growth.evaluate(scored("scored_growth", "growth"), 1)
    with pytest.raises(ValidationError, match="record what was observed"):
        growth.evaluate(scored("specificity", "score_0"), 1)
    with pytest.raises(ValidationError, match="takes no observation"):
        growth.evaluate(productivity([5], [5], observation="score_2"), 1, None, REFERENCE)
    with pytest.raises(ValidationError, match="takes no colonies on the medium"):
        growth.evaluate({**selectivity("4", "2"), "colonies": [5]}, 1, None, REFERENCE)
    with pytest.raises(ValidationError, match="Growth scored 0 to 2 .2 passes.. takes no minimum"):
        growth.evaluate({**scored("scored_growth", "score_2"), "minimum": "2"}, 1)
    with pytest.raises(ValidationError, match="counted. takes no minimum"):
        growth.evaluate(
            {
                "property": "counted",
                "organism": "Bacillus subtilis",
                "strain": "ATCC 6633",
                "incubation": "30–35 °C, 3 days",
                "inoculum": "50",
                "colonies": [50],
                "minimum": "0.5",
            },
            1,
        )
    with pytest.raises(ValidationError, match="takes no dilution on the reference medium"):
        growth.evaluate({**productivity([5], [5]), "reference_dilution": "3"}, 1, None, REFERENCE)
    # A non-target organism is challenged with at least 100 CFU; productivity and scored growth
    # take the inoculum the procedure sets.
    for kind, observation in (("scored_inhibition", "score_0"), ("specificity", "not_typical")):
        with pytest.raises(ValidationError, match="at least 100 CFU"):
            growth.evaluate(scored(kind, observation, inoculum="50"), 1)
    assert growth.evaluate(scored("scored_growth", "score_2", inoculum="5000"), 1)["passed"]
    assert growth.evaluate({**productivity([85], [100]), "inoculum": "250"}, 1, None, REFERENCE)[
        "passed"
    ]
    assert growth.evaluate(scored("scored_growth", "score_2", inoculum="2"), 1)["passed"]


def test_a_check_mixes_pharmacopoeial_and_reference_medium_results():
    rows = [
        productivity([85], [100]),
        selectivity("4", "2"),
        scored("scored_inhibition", "score_1"),
        scored("specificity", "not_typical", organism="Proteus mirabilis"),
    ]
    results, passed = growth.evaluate_all(rows, None, REFERENCE)
    assert passed and len(results) == 4
    _, passed = growth.evaluate_all([*rows[:3], scored("specificity", "typical")], None, REFERENCE)
    assert passed is False
    with pytest.raises(ValidationError, match="Result 1: name the reference medium"):
        growth.evaluate_all(rows)


def test_colonies_are_ascii_digits_only():
    assert growth.colonies_from_text("100, 104") == [100, 104]
    for typed in ("1_000", "١٢", "+5", "-1", "1e2"):
        with pytest.raises(ValidationError, match="whole numbers"):
            growth.colonies_from_text(typed)


def test_dilutions_are_written_as_powers_of_ten():
    assert growth.power_of_ten(0) == "10⁰" and growth.power_of_ten(10) == "10⁻¹⁰"
    assert growth.DILUTIONS[0] == ("0", "10⁰ (undiluted)")
    assert growth.DILUTIONS[-1] == ("10", "10⁻¹⁰")


# --- Checks naming a reference medium ---------------------------------------------------------

on_db = pytest.mark.django_db(transaction=True)

ISO_RESULTS = [
    productivity([85, 90], [100, 104], "0.70"),
    selectivity("5", "2", "2"),
    scored("scored_inhibition", "score_0"),
]


@on_db
def test_a_check_records_its_reference_medium_and_results(people):
    reference = make_medium(people, "TSA-REF", release=True, name="Synthetic tryptone soya agar")
    lot = make_medium(people, "XLD-1", name="Synthetic XLD agar")
    check = record_growth_check(people, lot, ISO_RESULTS, reference_medium=reference)
    check = fresh(check)
    assert check.passed and check.reference_medium_id == reference.pk
    assert [r["property"] for r in check.results] == [
        "productivity",
        "selectivity",
        "scored_inhibition",
    ]
    assert check.results[0]["ratio"] == "0.86" and check.results[1]["factor"] == "3"
    event = AuditEvent.objects.get(
        action="reagent.growth_check_recorded",
        object_type="laboratory.growthpromotioncheck",
        object_id=str(check.pk),
    )
    assert event.after["reference_medium"] == reference.pk
    # It counts for the release like any passing check.
    assert growth_refusal(fresh(lot)) == ""
    released = release_lot(people, fresh(lot))
    assert released.state == ReagentLot.State.RELEASED


@on_db
def test_a_failing_ratio_holds_the_medium(people):
    reference = make_medium(people, "TSA-REF", release=True)
    lot = make_medium(people, "XLD-1", name="Synthetic XLD agar")
    check = record_growth_check(
        people, lot, [productivity([40], [100], "0.5")], reference_medium=reference
    )
    assert check.passed is False
    assert "failed" in growth_refusal(fresh(lot))


@on_db
def test_the_reference_medium_is_another_culture_medium_in_use(people):
    reference = make_medium(people, "TSA-REF", release=True)
    lot = make_medium(people, "XLD-1", name="Synthetic XLD agar")
    buffer = make_reagent(people, "BUF-1")
    waiting = make_medium(people, "TSA-WAIT")
    used_up = make_medium(people, "TSA-USED", release=True)
    services.use_up_reagent(
        actor=people["analyst"],
        reagent=used_up,
        expected_revision=fresh(used_up).revision,
        reason="Synthetic: last plates used",
    )
    for candidate, message in (
        (None, "name the reference medium"),
        (lot, "another lot"),
        (buffer, "is not a culture medium"),
        (waiting, "is a released lot"),
    ):
        with pytest.raises(ValidationError, match=message):
            record_growth_check(people, lot, ISO_RESULTS, reference_medium=candidate)
    # Received after the day read: it was not inoculated alongside.
    early = make_medium(
        people,
        "XLD-2",
        name="Synthetic XLD agar",
        received_on=timezone.localdate() - timedelta(days=20),
    )
    with pytest.raises(ValidationError, match="was not inoculated alongside"):
        record_growth_check(
            people,
            early,
            ISO_RESULTS,
            reference_medium=reference,
            read_on=timezone.localdate() - timedelta(days=10),
        )
    assert not GrowthPromotionCheck.objects.filter(lot__in=[lot, early]).exists()
    # Its last plates may have gone into this check: used up on the day read, it is named.
    check = record_growth_check(people, lot, ISO_RESULTS, reference_medium=used_up)
    assert check.passed and check.reference_medium_id == used_up.pk
    # A check of the pharmacopoeial properties needs no reference medium.
    other = make_medium(people, "XLD-3", name="Synthetic XLD agar")
    assert record_growth_check(people, other).reference_medium is None


@on_db
def test_a_reference_medium_out_of_use_on_the_day_read_is_refused(people):
    lot = make_medium(people, "XLD-1")
    reference = fresh(make_medium(people, "TSA-REF", release=True))
    reference.last_use_on = timezone.localdate() - timedelta(days=1)
    assert "it was not in use on the day read" in services.reference_medium_refusal(
        lot, reference, timezone.localdate()
    )
    assert services.reference_medium_refusal(lot, reference, reference.last_use_on) == ""
    # Recorded used up before the day read: it was not in use then; on that day or later, it was.
    reference = fresh(reference)
    yesterday = timezone.localdate() - timedelta(days=1)
    reference.used_up_at = timezone.now() - timedelta(days=1)
    assert f"was recorded used up on {yesterday.isoformat()}" in (
        services.reference_medium_refusal(lot, reference, timezone.localdate())
    )
    assert services.reference_medium_refusal(lot, reference, yesterday) == ""


@on_db
def test_the_database_guards_the_reference_medium(people):
    reference = make_medium(people, "TSA-REF", release=True)
    buffer = make_reagent(people, "BUF-1")
    lot = make_medium(people, "XLD-1", name="Synthetic XLD agar")
    check = record_growth_check(people, lot, ISO_RESULTS, reference_medium=reference)
    other = make_medium(people, "TSA-2", release=True)
    evaluated, _ = growth.evaluate_all(ISO_RESULTS, None, REFERENCE)
    base = {
        "read_on": timezone.localdate(),
        "procedure": "SOP-SYN-ISO v1",
        "results": evaluated,
        "passed": True,
        "recorded_by": people["analyst"],
    }
    changes = [
        # A ratio or a factor names a reference medium, which is a culture medium, not the lot.
        lambda: GrowthPromotionCheck.objects.create(lot=lot, **base),
        lambda: GrowthPromotionCheck.objects.create(lot=lot, reference_medium=buffer, **base),
        lambda: GrowthPromotionCheck.objects.create(lot=lot, reference_medium=lot, **base),
        # What a check records never changes, its reference medium included.
        lambda: GrowthPromotionCheck.objects.filter(pk=check.pk).update(reference_medium=other),
        lambda: GrowthPromotionCheck.objects.filter(pk=check.pk).update(reference_medium=None),
    ]
    for change in changes:
        with pytest.raises((DatabaseError, IntegrityError)), transaction.atomic():
            change()
    assert fresh(check).reference_medium_id == reference.pk
    # The pharmacopoeial properties alone need none.
    plain = {**base, "results": [{**evaluated[2]}]}
    assert GrowthPromotionCheck.objects.create(lot=lot, **plain).reference_medium is None


# --- Pages ------------------------------------------------------------------------------------


def _post_rows(rows):
    data = {
        "results-TOTAL_FORMS": str(max(2, len(rows))),
        "results-INITIAL_FORMS": "0",
        "results-MIN_NUM_FORMS": "0",
        "results-MAX_NUM_FORMS": "8",
    }
    for n, row in enumerate(rows):
        for key, value in row.items():
            data[f"results-{n}-{key}"] = value
    return data


FORM_ROWS = [
    {
        "property": "productivity",
        "organism": "Salmonella Typhimurium",
        "strain": "ATCC 14028",
        "incubation": "37 °C, 24 h",
        "inoculum": "100",
        "colonies": "85, 90",
        "reference_colonies": "100, 104",
        "minimum": "0.70",
    },
    {
        "property": "selectivity",
        "organism": "Enterococcus faecalis",
        "strain": "ATCC 29212",
        "incubation": "37 °C, 24 h",
        "inoculum": "100000",
        "reference_dilution": "5",
        "medium_dilution": "none",
        "lowest_dilution": "1",
        "minimum": "2",
    },
]


@on_db
def test_an_analyst_records_a_ratio_and_a_factor_from_the_page(client, people):
    reference = make_medium(people, "TSA-REF", release=True, name="Synthetic tryptone soya agar")
    lot = make_medium(people, "XLD-1", name="Synthetic XLD agar")
    record = reverse("laboratory:reagent_growth_check", args=[lot.pk])
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    client.force_login(people["analyst"])
    form = client.get(record).content.decode()
    for words in (
        "Reference medium",
        "Colonies on each plate of the reference medium",
        "Highest dilution with growth on the reference medium",
        "Lowest dilution tested on this medium",
        "Minimum your procedure states",
        "Productivity ratio against the reference medium",
        "No growth at any dilution",
        "10⁻⁴",
        'data-vr-lookup="/lookups/reference-media/"',
    ):
        assert words in form, words
    values = {
        "read_on": timezone.localdate().isoformat(),
        "procedure": "SOP-MIC-031 v2",
        "compared_with": "",
        "reference_medium": "",
        "note": "",
        "expected_revision": fresh(lot).revision,
        **_post_rows(FORM_ROWS),
    }
    refused = client.post(record, values)
    assert refused.status_code == 422
    assert "Result 1: name the reference medium" in refused.content.decode()
    values["reference_medium"] = str(reference.pk)
    response = client.post(record, values)
    assert response.status_code == 302 and response.url == detail
    check = GrowthPromotionCheck.objects.get(lot=lot)
    assert check.passed and check.reference_medium == reference
    assert check.results[1]["factor"] == "5" and check.results[1]["at_least"] is True
    page = client.get(detail).content.decode()
    assert "Reference medium" in page and "TSA-REF" in page
    assert "Ratio 0.86: 175 colonies on the medium" in page
    assert "Factor at least 5: growth on the reference medium to 10⁻⁵" in page
    # The set-aside page shows the reference medium among the facts.
    client.force_login(people["quality"])
    aside = client.get(reverse("laboratory:growth_check_set_aside", args=[check.pk]))
    assert "TSA-REF · Synthetic tryptone soya agar" in aside.content.decode()


@on_db
def test_a_new_check_starts_with_the_minimums_of_the_latest_check(client, people):
    reference = make_medium(people, "TSA-REF", release=True)
    earlier = make_medium(people, "XLD-1", name="Synthetic XLD agar")
    record_growth_check(people, earlier, ISO_RESULTS, reference_medium=reference)
    lot = make_medium(people, "XLD-2", name="Synthetic XLD agar")
    client.force_login(people["analyst"])
    form = client.get(reverse("laboratory:reagent_growth_check", args=[lot.pk])).content.decode()
    assert 'name="results-0-minimum" value="0.7"' in form
    assert 'name="results-1-minimum" value="2"' in form
    assert (
        "organisms, strains, incubation, minimums and maximums come from the latest check" in form
    )


@on_db
def test_rows_left_as_they_came_from_the_latest_check_are_not_recorded(client, people):
    reference = make_medium(people, "TSA-REF", release=True)
    earlier = make_medium(people, "XLD-1", name="Synthetic XLD agar")
    previous = record_growth_check(people, earlier, ISO_RESULTS, reference_medium=reference)
    lot = make_medium(people, "XLD-2", name="Synthetic XLD agar")
    record = reverse("laboratory:reagent_growth_check", args=[lot.pk])
    client.force_login(people["analyst"])
    form = client.get(record).content.decode()
    # The rows as the page renders them, the minimums included; only the third is filled in.
    started = [
        {
            "property": result["property"],
            "organism": result["organism"],
            "strain": result["strain"],
            "incubation": result["incubation"],
            **({"minimum": result["minimum"]} if result.get("minimum") else {}),
        }
        for result in previous.results
    ]
    assert f'name="results-0-minimum" value="{started[0]["minimum"]}"' in form
    started[2] |= {"inoculum": "10000", "observation": "score_0"}
    values = {
        "read_on": timezone.localdate().isoformat(),
        "procedure": previous.procedure,
        "compared_with": "",
        "reference_medium": "",
        "note": "",
        "expected_revision": fresh(lot).revision,
        "prefilled_from": str(previous.pk),
        **_post_rows(started),
        "results-TOTAL_FORMS": "4",
    }
    response = client.post(record, values)
    assert response.status_code == 302, response.content.decode()[:3000]
    check = GrowthPromotionCheck.objects.get(lot=lot)
    assert [r["property"] for r in check.results] == ["scored_inhibition"]
    assert check.reference_medium is None and check.passed


@on_db
def test_the_reference_media_lookup_offers_released_culture_media(client, people):
    reference = make_medium(people, "TSA-REF", release=True)
    used_up = make_medium(people, "TSA-USED", release=True)
    services.use_up_reagent(
        actor=people["analyst"],
        reagent=used_up,
        expected_revision=fresh(used_up).revision,
        reason="Synthetic: last plates used",
    )
    make_medium(people, "TSA-WAIT")
    make_reagent(people, "BUF-1")
    client.force_login(people["analyst"])
    response = client.get(reverse("core:lookup", args=["reference-media"]))
    assert [r["text"] for r in response.json()["results"]] == [
        f"TSA-REF · {reference.name}",
        f"TSA-USED · {used_up.name} (used up)",
    ]
