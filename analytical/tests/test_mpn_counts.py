"""Tests whose result is a most probable number: tubes into the incubator, the positive tubes read
within the incubation window, the MPN calculated with its limits and rarity, tubes all positive
kept as not countable, corrections, submission, review and their pages (analytical.plates with a
plate count of rule mpn). Synthetic data only."""

from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from analytical import plates, services
from analytical.models import Observation
from core.models import AuditEvent

from .conftest import INCUBATOR, MEDIUM, PIN, TUBES, fresh, login, read, review, start, submit

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("plain_static")]


def fresh_mpn(people, make_lot, upper):
    """A test of SYN-MPN whose upper limit is ``upper`` MPN/g."""
    from analytical import fixtures

    spec = {**fixtures.SPECIFICATIONS_V5["mpn_coliform"], "upper_limit": upper}
    code = f"mpn_coliform_{upper}"
    fixtures.SPECIFICATIONS_V5[code] = {**spec, "test_code": code}
    try:
        _, sample = make_lot(number=f"SYN-MICRO-MPN-{upper}", tests=(code,))
        (test,), _ = services.assign_tests(
            actor=people["analyst"], sample=sample, reason="Required tests"
        )
    finally:
        del fixtures.SPECIFICATIONS_V5[code]
    return test


def start_tubes(people, test, **changes):
    return start(people, test, **{"dilutions": TUBES, "temperature": Decimal("35.0"), **changes})


def read_tubes(people, tube_set, positives, **changes):
    return read(people, tube_set, positives, **{"temperature": Decimal("35.5"), **changes})


def page(client, user, test):
    response = login(client, user).get(reverse("analytical:test_detail", args=[test.pk]))
    assert response.status_code == 200
    return response.content.decode()


def test_tubes_go_in_and_are_read_into_the_most_probable_number(people, mpn, later):
    tube_set = start_tubes(people, mpn)
    assert tube_set.dilutions == TUBES
    assert (
        AuditEvent.objects.get(action="plates.started").reason == "Tubes went into the incubator."
    )
    later.hours = 47
    observation = read_tubes(people, tube_set, [3, 1, 0], who="analyst2")
    assert (observation.value, observation.value_text, observation.qualifier) == (
        Decimal(43),
        "43",
        "",
    )
    assert observation.unit == "MPN/g"
    assert observation.inputs[1] == {"factor": "100", "volume": "1", "tubes": 3, "positive": 1}
    calculation = observation.calculation
    assert (calculation["rule"], calculation["mpn"], calculation["limits"]) == (
        "mpn",
        "42.7288…",
        ["9.8", "190"],
    )
    assert (calculation["rarity"], calculation["category"]) == ("1.0", 1)
    assert calculation["plate_count"]["rule"] == "mpn"
    tube_set = fresh(tube_set)
    assert (tube_set.outcome, tube_set.counts) == ("read", [3, 1, 0])
    assert tube_set.counted_dilutions[0]["positive"] == 3
    assert observation.reagents_used == ["SYN-RS-001"]
    event = AuditEvent.objects.get(action="plates.read")
    assert (event.after["counts"], event.after["value"]) == ([3, 1, 0], "43")
    assert event.reason == "Tubes read."
    test, investigation = submit(people, mpn)
    assert (test.state, test.reportable_text, test.conforms, investigation) == (
        "submitted",
        "43",
        True,
        None,
    )
    assert review(people, mpn).state == "reviewed"


def test_an_mpn_above_the_limit_opens_an_investigation(people, mpn, later):
    tube_set = start_tubes(people, mpn)
    later.hours = 48
    read_tubes(people, tube_set, [3, 3, 0])
    test, investigation = submit(people, mpn)
    assert (test.reportable_text, test.conforms) == ("240", False)
    assert investigation is not None


def test_no_positive_tube_is_reported_as_less_than(people, mpn, later):
    tube_set = start_tubes(people, mpn)
    later.hours = 48
    observation = read_tubes(people, tube_set, [0, 0, 0])
    assert (observation.value_text, observation.qualifier, observation.value) == (
        "<3.0",
        "<",
        Decimal("3.0"),
    )
    test, _ = submit(people, mpn)
    assert (test.reportable_text, test.conforms) == ("<3.0", True)


def test_a_rare_outcome_is_recorded_with_its_category(people, mpn, later):
    tube_set = start_tubes(people, mpn)
    later.hours = 48
    observation = read_tubes(people, tube_set, [1, 1, 1])
    assert (observation.value_text, observation.calculation["category"]) == ("11", 3)
    assert "expected extremely rarely" in plates.calculation_text(observation, "MPN/g")


def test_tubes_all_positive_are_kept_only_as_not_countable(people, mpn, later):
    tube_set = start_tubes(people, mpn)
    later.hours = 48
    with pytest.raises(ValidationError, match="more than 1100 per g or mL") as refused:
        read_tubes(people, tube_set, [3, 3, 3])
    assert "keep the tubes as not countable" in str(refused.value)
    assert fresh(tube_set).is_open
    plate_set = read_tubes(
        people, tube_set, [3, 3, 3], not_countable=True, reason="All tubes gas positive"
    )
    assert (plate_set.outcome, plate_set.counts) == ("not_countable", [3, 3, 3])
    assert not Observation.objects.filter(test=mpn).exists()
    test = fresh(mpn)
    # More than 1100 MPN/g reaches the upper limit of 100: the test cannot be shown to conform.
    assert services.outside_limits(test) == [
        "tubes of replicate 1: every tube positive, more than 1100 MPN/g, not countable"
    ]
    assert services.not_completed_follow_up(test) == services.OPENS_INVESTIGATION


def test_a_countable_reading_cannot_be_kept_as_not_countable(people, mpn, later):
    tube_set = start_tubes(people, mpn)
    later.hours = 48
    with pytest.raises(ValidationError, match="These tubes give a count"):
        read_tubes(people, tube_set, [3, 2, 0], not_countable=True, reason="x")


def test_tubes_follow_the_method_the_window_and_the_incubator(people, mpn, later):
    with pytest.raises(ValidationError, match="inoculates at least 3 tubes"):
        start_tubes(people, mpn, dilutions=[{"factor": "10", "volume": "1", "tubes": 2}])
    with pytest.raises(ValidationError, match="number of tubes"):
        start_tubes(people, mpn, dilutions=[{"factor": "10", "volume": "1", "plates": 3}])
    with pytest.raises(ValidationError, match="33.9 °C as the tubes went in"):
        start_tubes(people, mpn, temperature=Decimal("33.9"))
    with pytest.raises(PermissionDenied):
        start_tubes(people, mpn, who="reviewer")
    tube_set = start_tubes(people, mpn)
    later.hours = 45
    with pytest.raises(ValidationError, match="These tubes are read from .* after 46 hours"):
        read_tubes(people, tube_set, [3, 1, 0])
    later.hours = 47
    with pytest.raises(ValidationError, match="0 to 3 tubes are positive"):
        read_tubes(people, tube_set, [4, 1, 0])
    with pytest.raises(ValidationError, match="36.5 °C when the tubes were read"):
        read_tubes(people, tube_set, [3, 1, 0], temperature=Decimal("36.5"))
    later.hours = 51
    with pytest.raises(ValidationError, match="reading window of these tubes closed"):
        read_tubes(people, tube_set, [3, 1, 0])
    plates.set_aside(actor=people["analyst"], plate_set=tube_set, reason="Tubes broken")
    with pytest.raises(ValidationError, match="These tubes were already read"):
        read_tubes(people, tube_set, [3, 1, 0])
    with pytest.raises(ValidationError, match="Tubes are recorded for every replicate"):
        start_tubes(people, mpn)
    assert services.outside_limits(fresh(mpn)) == [
        "tubes of replicate 1: set aside unread once they could be read, not shown to meet the "
        "limits"
    ]


def test_an_mpn_test_takes_no_typed_result(people, mpn):
    with pytest.raises(ValidationError, match="most probable number: record the tubes"):
        services.record_observation(
            actor=people["analyst"], test=mpn, value=Decimal(10), raw_reference="NB"
        )


def test_the_positive_tubes_are_corrected_and_rechecked(people, mpn, later):
    tube_set = start_tubes(people, mpn)
    later.hours = 47
    original = read_tubes(people, tube_set, [3, 1, 0])
    correction = plates.correct_counts(
        actor=people["analyst"],
        observation=original,
        counts=[3, 2, 0],
        raw_reference="MB-WS-9 reread",
        reason="Tube 2 of 1 in 100 was positive",
    )
    assert (correction.value_text, correction.supersedes_id) == ("93", original.pk)
    assert fresh(tube_set).counts == [3, 1, 0]
    assert fresh(original).value_text == "43"
    with pytest.raises(ValidationError, match="keeps a count"):
        plates.correct_counts(
            actor=people["analyst"],
            observation=correction,
            counts=[3, 3, 3],
            raw_reference="x",
            reason="All positive",
        )
    forged = Observation(
        **{
            f.attname: getattr(correction, f.attname)
            for f in Observation._meta.concrete_fields
            if f.attname != "id"
        }
    )
    forged.value, forged.value_text = Decimal(9), "9"
    with pytest.raises(ValidationError, match="no longer agrees"):
        plates.recheck(fresh(mpn), [forged], "A count no longer agrees with its tubes")
    test, _ = submit(people, mpn)
    assert test.reportable_text == "93"
    test = review(people, mpn, who="reviewer")
    assert test.state == "reviewed"


def test_whoever_read_the_tubes_does_not_review(people, mpn, later):
    tube_set = start_tubes(people, mpn, who="multi")
    later.hours = 47
    read_tubes(people, tube_set, [2, 0, 0], who="analyst2")
    submit(people, mpn, who="analyst2")
    with pytest.raises(ValidationError, match="your own test"):
        review(people, mpn, who="multi")
    assert review(people, mpn, who="reviewer").state == "reviewed"


def test_not_completed_names_tubes_still_in_the_incubator(people, mpn):
    tube_set = start_tubes(people, mpn)
    test = fresh(mpn)
    assert services.not_completed_refusal(people["quality2"], test).startswith(
        "Tubes of replicate 1 are still in the incubator"
    )
    plates.set_aside(actor=people["analyst"], plate_set=tube_set, reason="Incubator failed")
    test = fresh(mpn)
    services.record_not_completed(
        actor=people["quality2"],
        pin=PIN,
        test=test,
        expected_revision=test.revision,
        cause="equipment",
        reason="Synthetic: the incubator failed",
        repeat="same",
    )
    assert fresh(mpn).not_completed_record["follow_up"] == services.REPEATED


# Pages -----------------------------------------------------------------------------------------


def test_the_test_page_offers_tubes(client, people, mpn):
    body = page(client, people["analyst"], mpn)
    assert "Tubes into the incubator" in body
    assert "No tubes yet" in body
    assert "Most probable number" in body
    assert "at least 3 tubes at each dilution" in body
    assert reverse("analytical:observation_new", args=[mpn.pk]) not in body
    response = client.get(reverse("analytical:observation_new", args=[mpn.pk]), follow=True)
    assert "most probable number: record the tubes" in response.content.decode()


def test_tubes_go_in_are_read_and_corrected_through_the_pages(client, people, mpn, later):
    login(client, people["analyst"])
    url = reverse("analytical:plates_new", args=[mpn.pk])
    body = client.get(url).content.decode()
    assert "Tubes of replicate 1 into the incubator" in body
    assert "Volume in each tube (mL)" in body
    assert "Record tubes in the incubator" in body
    data = {"incubator_id": str(INCUBATOR), "temperature": "35.0", "reagent_ids": [str(MEDIUM)]}
    for row, factor in enumerate(("10", "100", "1000"), start=1):
        data.update({f"factor_{row}": factor, f"volume_{row}": "1", f"plates_{row}": "3"})
    response = client.post(url, data)
    assert response.status_code == 302
    tube_set = mpn.plate_sets.get()
    assert tube_set.dilutions == TUBES

    later.hours = 47
    url = reverse("analytical:plates_read", args=[tube_set.pk])
    body = client.get(url).content.decode()
    assert "Read the tubes of replicate 1" in body
    assert "Dilution 1 in 100 · 1 mL in each of 3 tubes" in body
    assert "Positive tubes" in body
    reading = {"temperature": "35.5", "raw_reference": "MB-WS-7"}
    response = client.post(
        url, {**reading, "positive_1": "3", "positive_2": "3", "positive_3": "3"}
    )
    assert response.status_code == 422
    assert "Keep the tubes as not countable" in response.content.decode()
    response = client.post(
        url, {**reading, "positive_1": "1", "positive_2": "1", "positive_3": "1"}, follow=True
    )
    body = response.content.decode()
    assert "Tubes read: replicate 1 is 11 MPN/g." in body
    assert "rarity category 3" in body
    observation = Observation.objects.get(plate_set=tube_set)
    body = page(client, people["analyst"], mpn)
    assert "Read from tubes:" in body
    assert "1 in 10, 1 mL × 3 tubes: 1 positive" in body
    assert "Approximate 95 % confidence limits" in body
    assert "Correct positive tubes" in body

    url = reverse("analytical:plates_correct", args=[observation.pk])
    body = client.get(url).content.decode()
    assert "Correct the positive tubes of replicate 1" in body
    assert 'name="positive_1" value="1"' in body
    response = client.post(
        url,
        {
            "positive_1": "3",
            "positive_2": "1",
            "positive_3": "0",
            "raw_reference": "MB-WS-7 reread",
            "reason": "Gas was read in the wrong row",
        },
    )
    assert response.status_code == 302
    assert Observation.objects.get(supersedes=observation).value_text == "43"


def test_tubes_are_set_aside_through_the_page(client, people, mpn):
    tube_set = start_tubes(people, mpn)
    login(client, people["analyst"])
    url = reverse("analytical:plates_set_aside", args=[tube_set.pk])
    body = client.get(url).content.decode()
    assert "Set aside the tubes of replicate 1" in body
    assert "For example tubes dropped or contaminated" in body
    response = client.post(url, {"reason": "Tubes broken in the incubator"})
    assert response.status_code == 302
    assert fresh(tube_set).outcome == "set_aside"


def test_tubes_all_positive_below_the_limit_lead_to_a_repeat(people, make_lot, later, settings):
    """A bound below the upper limit does not show a failure: the test is repeated."""
    tube_set = start_tubes(people, fresh_mpn(people, make_lot, "5000"))
    later.hours = 48
    read_tubes(people, tube_set, [3, 3, 3], not_countable=True, reason="All tubes positive")
    test = fresh(tube_set.test)
    assert services.outside_limits(test) == []
    assert services.not_completed_follow_up(test) == services.REPEATED


def test_a_forged_rarity_or_limit_is_refused_at_submission(people, mpn, later):
    tube_set = start_tubes(people, mpn)
    later.hours = 47
    observation = read_tubes(people, tube_set, [3, 1, 0])
    for key, value in (("limits", ["1", "1000"]), ("rarity", "0.5"), ("category", 2)):
        forged = Observation(
            **{
                f.attname: getattr(observation, f.attname)
                for f in Observation._meta.concrete_fields
                if f.attname != "id"
            }
        )
        forged.calculation = {**observation.calculation, key: value}
        with pytest.raises(ValidationError, match="no longer agrees"):
            plates.recheck(fresh(mpn), [forged], "A count no longer agrees with its tubes")
