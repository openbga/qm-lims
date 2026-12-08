"""A contract laboratory's report of a test judged in stages, on PostgreSQL: every unit of each
stage the report reached recorded at once behind the laboratory's approval, judged by the same
acceptance table as units recorded here, the reports the table cannot judge refused, corrections
that keep every unit recorded, and the page that records it."""

import re
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse
from django.utils import timezone

from analytical import fixtures, gates, services
from analytical.contracts import WorkRefused
from analytical.models import AnalyticalTest, Investigation, Observation
from core.models import AuditEvent

from .conftest import fresh, login, review, submit

pytestmark = pytest.mark.django_db(transaction=True)

REPORT = "CLR-SYN-STAGED-1"
KEPT = "DMS-SYN-CLR-STAGED-1"
STAGE_1_MET = ("85", "90", "88", "91", "86", "87")
STAGE_1_NOT_MET = ("84", "90", "88", "91", "86", "87")
CU_MET = ("99", "100", "101", "98", "102", "100", "99", "101", "100", "100")
CU_SPREAD = ("85", "115", "90", "110", "88", "112", "100", "100", "95", "105")


def number(value):
    return {"value": Decimal(value), "qualifier": "", "outcome": "", "observed_text": ""}


def unit(outcome, wording="Disintegrated within 15 minutes"):
    return {"value": None, "qualifier": "", "outcome": outcome, "observed_text": wording}


def report(people, test, *values, who="analyst", readings=None, **changes):
    test = fresh(test)
    arguments = {
        "expected_revision": test.revision,
        "laboratory_id": 1,
        "report_number": REPORT,
        "report_date": timezone.localdate(),
        "raw_reference": KEPT,
        "readings": readings if readings is not None else [number(v) for v in values],
        **changes,
    }
    return services.record_contract_result(actor=people[who], test=test, **arguments)


def assigned(people, make_lot, number, *codes):
    _, sample = make_lot(number, tests=codes)
    created, holds = services.assign_tests(actor=people["analyst"], sample=sample, reason="Go")
    assert holds == []
    return {t.test_code: t for t in created}


def values(test):
    return [o.value_text for o in fresh(test).current_observations().order_by("replicate")]


def returned(people, test):
    test = fresh(test)
    return services.return_test(
        actor=people["reviewer"], test=test, expected_revision=test.revision, reason="Correct it"
    )


# Dissolution by the table of a quantity Q --------------------------------------------------------


def test_a_report_met_at_stage_1_is_the_test_s_result(people, make_lot):
    test = assigned(people, make_lot, "SYN-CS-Q1", "dissolution")["dissolution"]
    assert services.contract_refusal(test) is None
    observations = report(people, test, *STAGE_1_MET)
    assert [o.replicate for o in observations] == [1, 2, 3, 4, 5, 6]
    assert all(o.unit == "%" and o.contract["report"]["number"] == REPORT for o in observations)
    event = AuditEvent.objects.get(action="contract_result.recorded", object_id=str(test.pk))
    assert [r["value"] for r in event.after["replicates"]] == list(STAGE_1_MET)
    submitted, investigation = submit(people, test)
    assert investigation is None and submitted.conforms is True
    assert submitted.reportable_value == Decimal("88")
    assert submitted.stage_record() == {"reached": 1, "of": 3, "units": 6}
    review(people, test)
    results = gates.lot_evidence(test.lot)["results"]
    (result,) = [r for r in results if r["test_code"] == "dissolution"]
    assert result["stage"] == {"reached": 1, "of": 3, "units": 6}
    # A test reported by a contract laboratory takes no unit recorded here.
    assert services.contract_refusal(fresh(test)) == services.NOT_ACCEPTING


def test_a_single_time_point_takes_no_units_past_a_stage_met(people, make_lot):
    test = assigned(people, make_lot, "SYN-CS-Q1B", "dissolution")["dissolution"]
    assert services.stage_siblings(test) == []
    with pytest.raises(ValidationError, match="Stage 1 of the acceptance table is met with the"):
        report(people, test, *STAGE_1_MET, *(["80"] * 6))
    assert not Observation.objects.filter(test=test).exists()


def test_a_report_that_reached_stage_2_is_judged_there(people, make_lot):
    test = assigned(people, make_lot, "SYN-CS-Q2", "dissolution")["dissolution"]
    report(people, test, *STAGE_1_NOT_MET, "80", "82", "81", "79", "78", "80")
    submitted, investigation = submit(people, test)
    assert investigation is None and submitted.conforms is True
    assert submitted.stage_record() == {"reached": 2, "of": 3, "units": 12}


def test_the_last_stage_not_met_opens_an_investigation(people, make_lot):
    test = assigned(people, make_lot, "SYN-CS-Q3", "dissolution")["dissolution"]
    units = (*STAGE_1_NOT_MET, "60", "78", "80", "82", "81", "79")
    units += ("80", "81", "82", "83", "84", "85", "64", "63", "80", "80", "80", "80")
    report(people, test, *units)
    submitted, investigation = submit(people, test)
    assert submitted.conforms is False and investigation is not None
    assert "stage 3 of the acceptance table not met" in investigation.trigger


@pytest.mark.parametrize(
    ("units", "message"),
    [
        ((), "Enter every unit of each stage the report reached: 6, 12 or 24 units."),
        (STAGE_1_MET[:5], "6, 12 or 24 units"),
        ((*STAGE_1_MET, "90"), "6, 12 or 24 units"),
        ((*STAGE_1_MET,) * 5, "6, 12 or 24 units"),
        (
            STAGE_1_NOT_MET,
            "Stage 1 of the acceptance table is not met with 6 units: enter the units of stage 2, "
            "12 in all, the report states.",
        ),
    ],
)
def test_a_report_the_table_cannot_judge_is_refused(people, make_lot, units, message):
    test = assigned(people, make_lot, "SYN-CS-Q4", "dissolution")["dissolution"]
    before = (Observation.objects.count(), fresh(test).revision)
    with pytest.raises(ValidationError, match=message):
        report(people, test, *units)
    assert (Observation.objects.count(), fresh(test).revision) == before


def test_a_unit_is_refused_by_its_number(people, make_lot):
    test = assigned(people, make_lot, "SYN-CS-Q5", "dissolution")["dissolution"]
    readings = [number(v) for v in STAGE_1_MET]
    readings[3] = {**readings[3], "qualifier": "<"}
    with pytest.raises(ValidationError, match="Unit 4: A unit of a test judged in stages"):
        report(people, test, readings=readings)


def test_only_an_analyst_records_it_and_a_stale_page_is_refused(people, make_lot):
    test = assigned(people, make_lot, "SYN-CS-Q6", "dissolution")["dissolution"]
    with pytest.raises(PermissionDenied):
        report(people, test, *STAGE_1_MET, who="reviewer")
    with pytest.raises(ValidationError, match="changed"):
        report(people, test, *STAGE_1_MET, expected_revision=fresh(test).revision - 1)
    assert not Observation.objects.exists()


def test_units_recorded_here_and_a_report_never_mix(people, make_lot):
    test = assigned(people, make_lot, "SYN-CS-Q7", "dissolution")["dissolution"]
    services.record_observation(
        actor=people["analyst"], test=test, value=Decimal("85"), raw_reference="NB-1 p1"
    )
    assert services.contract_refusal(fresh(test)) == services.OWN_OBSERVATIONS
    with pytest.raises(ValidationError, match="never both"):
        report(people, test, *STAGE_1_MET)
    other = assigned(people, make_lot, "SYN-CS-Q8", "dissolution")["dissolution"]
    report(people, other, *STAGE_1_MET)
    with pytest.raises(ValidationError, match="correct the contract laboratory result instead"):
        services.record_observation(
            actor=people["analyst"], test=other, value=Decimal("85"), raw_reference="NB-1 p1"
        )


# Time points tested on the same dosage units --------------------------------------------------


def test_time_points_of_the_same_units_are_held_to_one_stage(people, make_lot):
    tests = assigned(people, make_lot, "SYN-CS-ER", "dissolution_er", "dissolution_er_8h")
    four, eight = tests["dissolution_er"], tests["dissolution_er_8h"]
    report(people, four, *(["30"] * 6))
    report(people, eight, "85", "85", "85", "85", "85", "70", *(["85"] * 6))
    # The 4-hour time point met stage 1, but the 8-hour one went on to stage 2 on the same units.
    with pytest.raises(ValidationError, match="correct the contract laboratory result of this"):
        submit(people, four)
    # The correction states the six units again and adds the six of stage 2.
    report(people, four, *(["30"] * 12), reason="Report states 12 units at 4 hours")
    assert values(four) == ["30"] * 12
    added = Observation.objects.filter(test=four, replicate__gt=6)
    assert added.count() == 6 and all(o.supersedes_id is None for o in added)
    assert Observation.objects.filter(test=four, correction__isnull=False).count() == 6
    for test in (four, eight):
        submitted, investigation = submit(people, test)
        assert investigation is None and submitted.stage_record()["units"] == 12


def test_a_time_point_under_review_is_returned_before_its_units_change(people, make_lot):
    tests = assigned(people, make_lot, "SYN-CS-ER3", "dissolution_er", "dissolution_er_8h")
    four, eight = tests["dissolution_er"], tests["dissolution_er_8h"]
    report(people, four, *(["30"] * 6))
    report(people, eight, *(["85"] * 6))
    submit(people, four)
    submit(people, eight)
    returned(people, eight)
    report(people, eight, *(["85"] * 5), "70", *(["85"] * 6), reason="Unit 6 misread")
    with pytest.raises(ValidationError, match=r"units up to 12 \(return it first\)"):
        review(people, four)


def test_a_correction_adding_units_is_checked_against_the_approval(people, make_lot, monkeypatch):
    tests = assigned(people, make_lot, "SYN-CS-ER4", "dissolution_er", "dissolution_er_8h")
    four = tests["dissolution_er"]
    report(people, four, *(["30"] * 6))
    monkeypatch.setitem(
        fixtures.CONTRACT_LABORATORIES,
        1,
        ("SYN-CL-01", "Synthetic Contract Analytics", "Synthetic City", "revoked"),
    )
    # A transcription error of the units accepted is still corrected on the evidence relied on.
    report(people, four, *(["30"] * 5), "31", reason="Unit 6 misread")
    before = Observation.objects.count()
    # Units of a later stage rely on the report for more: the approval is checked again.
    with pytest.raises(WorkRefused):
        report(people, four, *(["30"] * 12), reason="Report states 12 units")
    assert Observation.objects.count() == before


def test_a_time_point_with_fewer_units_says_to_correct_its_report(people, make_lot):
    tests = assigned(people, make_lot, "SYN-CS-ER2", "dissolution_er", "dissolution_er_8h")
    four, eight = tests["dissolution_er"], tests["dissolution_er_8h"]
    report(people, four, *(["30"] * 6))
    report(people, eight, *(["85"] * 12))
    with pytest.raises(ValidationError, match="correct its contract laboratory result to state"):
        submit(people, eight)


# Content uniformity: a table judged on its own -----------------------------------------------


def test_units_past_a_stage_met_are_refused_on_a_table_judged_on_its_own(people, make_lot):
    test = assigned(people, make_lot, "SYN-CS-CU", "content_uniformity")["content_uniformity"]
    with pytest.raises(ValidationError, match="Stage 1 of the acceptance table is met with the"):
        report(people, test, *CU_MET, *(["100"] * 20))
    report(people, test, *CU_SPREAD, *(["100"] * 20))
    submitted, _ = submit(people, test)
    assert submitted.conforms is True
    assert submitted.stage_record()["reached"] == 2


def test_a_correction_keeping_every_unit_is_judged_on_all_of_them(people, make_lot):
    test = assigned(people, make_lot, "SYN-CS-CU2", "content_uniformity")["content_uniformity"]
    report(people, test, *CU_SPREAD, *(["100"] * 20))
    # Units 1 to 10 corrected so that stage 1 alone would be met: the 30 units stay recorded.
    report(people, test, *CU_MET, *(["100"] * 20), reason="Transcription of units 1 to 10")
    assert values(test) == [*CU_MET, *(["100"] * 20)]
    submitted, _ = submit(people, test)
    assert submitted.stage_record()["reached"] == 2


def test_a_correction_never_removes_units(people, make_lot):
    test = assigned(people, make_lot, "SYN-CS-CU3", "content_uniformity")["content_uniformity"]
    report(people, test, *CU_SPREAD, *(["100"] * 20))
    before = (Observation.objects.count(), AuditEvent.objects.count())
    with pytest.raises(ValidationError, match="The result holds 30 units"):
        report(people, test, *CU_MET, reason="Report states 10 units")
    with pytest.raises(ValidationError, match="changes nothing"):
        report(people, test, *CU_SPREAD, *(["100"] * 20), reason="Again")
    with pytest.raises(ValidationError, match="reason"):
        report(people, test, *CU_SPREAD, *(["100"] * 20))
    assert (Observation.objects.count(), AuditEvent.objects.count()) == before


def test_mass_variation_is_not_recorded_from_a_report(people, make_lot):
    test = assigned(people, make_lot, "SYN-CS-MV", "assay_lc", "mass_variation")["mass_variation"]
    assert services.contract_refusal(test) == services.MASS_VARIATION_CONTRACT
    with pytest.raises(ValidationError, match="Mass variation is judged here"):
        report(people, test, *(["250"] * 10))
    assert not Observation.objects.filter(test=test).exists()


# Disintegration: units that conform ---------------------------------------------------------


def test_disintegration_units_are_recorded_with_their_wording(people, make_lot):
    test = assigned(people, make_lot, "SYN-CS-DT", "disintegration")["disintegration"]
    readings = [unit("conforms")] * 5 + [unit("does_not_conform", "Not disintegrated")]
    with pytest.raises(ValidationError, match="Stage 1 of the acceptance table is not met"):
        report(people, test, readings=readings)
    missing = [*readings, *([unit("conforms")] * 11), unit("conforms", " ")]
    with pytest.raises(ValidationError, match="Unit 18: Enter the wording"):
        report(people, test, readings=missing)
    report(people, test, readings=[*readings, *([unit("conforms")] * 12)])
    assert fresh(test).current_observations().last().observed_text == (
        "Disintegrated within 15 minutes"
    )
    submitted, _ = submit(people, test)
    assert submitted.conforms is True and submitted.stage_record()["units"] == 18


@pytest.mark.usefixtures("plain_static")
def test_a_later_disintegration_unit_starts_as_not_reported(client, people, make_lot):
    from analytical.forms import ContractResultForm

    test = assigned(people, make_lot, "SYN-CS-DT3", "disintegration")["disintegration"]
    login(client, people["analyst"])
    page = client.get(reverse("analytical:contract_result", args=[test.pk])).content.decode()
    # Units 7 to 18 of stage 2 each offer Not reported, chosen until the report says otherwise.
    assert page.count("Not reported") == 12
    assert len(re.findall(r'<input[^>]*name="outcome_7"[^>]*value=""[^>]*checked', page)) == 1
    spec = fresh(test).spec
    form = ContractResultForm(spec=spec, laboratories=[(1, "SYN-CL-01")])
    assert ("", "Not reported") not in form.fields["outcome_6"].choices
    assert form.fields["outcome_7"].choices[0] == ("", "Not reported")
    data = {
        "laboratory_id": "1",
        "report_number": REPORT,
        "report_date": timezone.localdate().isoformat(),
        "raw_reference": KEPT,
        "expected_revision": "1",
        **{f"outcome_{n}": "conforms" for n in range(1, 7)},
        **{f"observed_text_{n}": "Disintegrated" for n in range(1, 6)},
        "outcome_7": "",
    }
    form = ContractResultForm(data, spec=spec, laboratories=[(1, "SYN-CL-01")])
    assert not form.is_valid()
    # A required unit's empty wording says so once; unit 7, not reported, is left alone.
    assert form.errors["observed_text_6"] == ["This field is required."]
    assert "outcome_7" not in form.errors


def test_a_stage_that_decides_disintegration_takes_no_further_units(people, make_lot):
    test = assigned(people, make_lot, "SYN-CS-DT2", "disintegration")["disintegration"]
    failing = [unit("conforms")] * 3 + [unit("does_not_conform", "Intact")] * 3
    with pytest.raises(ValidationError, match="decided this test at stage 1 with the first 6"):
        report(people, test, readings=[*failing, *([unit("conforms")] * 12)])
    report(people, test, readings=failing)
    submitted, investigation = submit(people, test)
    assert submitted.conforms is False and investigation is not None


# Sampling by attributes ---------------------------------------------------------------------


def test_a_sampling_plan_takes_one_count_for_each_sample_inspected(people, make_lot):
    tests = assigned(people, make_lot, "SYN-CS-AQL", "inspection_major", "inspection_critical")
    major = tests["inspection_major"]
    with pytest.raises(ValidationError, match="Sample 1 of the sampling plan accepts"):
        report(people, major, "0", "1")
    with pytest.raises(ValidationError, match="neither accepts nor rejects: enter the count of"):
        report(people, major, "1")
    with pytest.raises(ValidationError, match="Sample 1 has 50 units: it cannot hold 60"):
        report(people, major, "60", "0")
    with pytest.raises(ValidationError, match="1 or 2 samples"):
        report(people, major, "1", "1", "1")
    report(people, major, "1", "2")
    submitted, investigation = submit(people, major)
    assert investigation is None and submitted.conforms is True
    critical = tests["inspection_critical"]
    with pytest.raises(ValidationError, match="each sample the report inspected: 1 sample"):
        report(people, critical, "0", "0")
    report(people, critical, "1")
    submitted, investigation = submit(people, critical)
    assert submitted.conforms is False and investigation is not None


# The page --------------------------------------------------------------------------------------


@pytest.mark.usefixtures("plain_static")
def test_the_page_records_the_units_of_the_stages_the_report_reached(client, people, make_lot):
    test = assigned(people, make_lot, "SYN-CS-PG", "dissolution")["dissolution"]
    login(client, people["analyst"])
    page = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "Record contract laboratory result" in page
    url = reverse("analytical:contract_result", args=[test.pk])
    form = client.get(url).content.decode()
    assert "Stage 1: units 1 to 6" in form and "Stage 3: units 13 to 24" in form
    assert "Every unit of each stage the report reached, 6, 12 or 24 units in all" in form
    data = {
        "expected_revision": fresh(test).revision,
        "laboratory_id": "1",
        "report_number": REPORT,
        "report_date": timezone.localdate().isoformat(),
        "raw_reference": KEPT,
        **{f"value_{n}": v for n, v in enumerate(STAGE_1_NOT_MET, start=1)},
        "value_8": "80",
    }
    gap = client.post(url, data)
    assert gap.status_code == 422
    assert "Enter unit 7, or leave every later unit blank" in gap.content.decode()
    assert not Observation.objects.filter(test=test).exists()
    data.update({"value_7": "82", "value_9": "81", "value_10": "79", "value_11": "78"})
    data["value_12"] = "80"
    done = client.post(url, data)
    assert done.status_code == 302
    assert values(test) == [*STAGE_1_NOT_MET, "82", "80", "81", "79", "78", "80"]
    page = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "Correct contract laboratory result" in page
    # A contract laboratory's result takes no further unit recorded here.
    assert reverse("analytical:observation_new", args=[test.pk]) not in page
    # A single time point: no other time point of the same units can need later units.
    assert "The report states no units of a later stage." in page
    # The report's evidence is shown once, under its first unit, not under each of the 12.
    assert page.count("Approval relied on:") == 1
    correction = client.get(url).content.decode()
    assert "The correction states the 12 units recorded and may add more." in correction
    assert "another time point" not in correction
    assert services.contract_units_text(fresh(test).spec, 24).endswith("the 24 units recorded.")


@pytest.mark.usefixtures("plain_static")
def test_the_pages_of_a_time_point_say_later_units_follow_the_others(client, people, make_lot):
    tests = assigned(people, make_lot, "SYN-CS-PG4", "dissolution_er", "dissolution_er_8h")
    four = tests["dissolution_er"]
    login(client, people["analyst"])
    url = reverse("analytical:contract_result", args=[four.pk])
    assert "or where another time point tested on the same units needs them." in (
        client.get(url).content.decode()
    )
    report(people, four, *(["30"] * 6))
    page = client.get(reverse("analytical:test_detail", args=[four.pk])).content.decode()
    assert "The contract laboratory result is corrected to state the units of stage 2" in page


@pytest.mark.usefixtures("plain_static")
def test_a_report_met_on_a_table_judged_on_its_own_takes_no_later_units(client, people, make_lot):
    test = assigned(people, make_lot, "SYN-CS-PG3", "content_uniformity")["content_uniformity"]
    report(people, test, *CU_MET)
    login(client, people["analyst"])
    page = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "Stage 1 of the acceptance table is met" in page
    assert "The report states no units of a later stage." in page
    assert "Record a unit of stage 2" not in page


@pytest.mark.usefixtures("plain_static")
def test_the_page_says_why_mass_variation_is_not_recorded_from_a_report(client, people, make_lot):
    test = assigned(people, make_lot, "SYN-CS-PG2", "assay_lc", "mass_variation")["mass_variation"]
    login(client, people["analyst"])
    page = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "Record contract laboratory result" not in page
    response = client.get(reverse("analytical:contract_result", args=[test.pk]), follow=True)
    assert "Mass variation is judged here" in response.content.decode()


def test_a_refused_report_is_audited_through_the_bench(people, make_lot):
    test = assigned(people, make_lot, "SYN-CS-AUD", "dissolution")["dissolution"]
    fixtures.BENCH_LOG.clear()
    with pytest.raises(ValidationError):
        report(people, test, *STAGE_1_MET, laboratory_id=2)
    (refusal,) = [d for call, d in fixtures.BENCH_LOG if call == "record_contract_refusal"]
    assert refusal["test_code"] == "dissolution" and refusal["context_id"] == test.pk
    assert fresh(test).state == AnalyticalTest.State.OPEN
    assert not Investigation.objects.exists()
