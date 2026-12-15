"""Exact decisions over synthetic sample units in a single analytical test."""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from analytical import fixtures, gates, services
from analytical.contracts import SCHEMA_V9, Reading, parse_requirement
from core import sample_units

from .conftest import record, review, submit


def requirement(code="tamc", **values):
    data = fixtures.requirement_payload(code)
    plan = dict(schema=sample_units.SCHEMA, n=5, c=2, m="10", M="20", outcomes=3)
    if code == "pathogen":
        plan.update(m=None, M=None, c=0, outcomes=2)
    plan.update(values)
    data.update(
        schema=SCHEMA_V9,
        result_schema=data["schema"],
        unit_plan=plan,
        replicates=1,
        replicate_limits=True,
        reporting_decimals=None,
        upper_limit=plan["M"] or plan["m"],
    )
    return data


@pytest.mark.parametrize(
    ("values", "outcomes", "expected"),
    [
        (["0", "1", "9", "10", "10"], 3, "Satisfactory"),
        (["0", "10", "10", "11", "20"], 3, "Acceptable"),
        (["0", "10", "10", "11", "20"], 2, "Satisfactory"),
        (["0", "10", "11", "11", "20"], 3, "Unsatisfactory"),
        (["0", "10", "10", "10", "21"], 2, "Unsatisfactory"),
    ],
)
def test_exact_count_boundaries(values, outcomes, expected):
    spec = parse_requirement(requirement(outcomes=outcomes))
    assert spec.evaluate([Decimal(n) for n in values]) == (
        None,
        None,
        expected,
        expected != "Unsatisfactory",
    )
    with pytest.raises(ValidationError):
        spec.evaluate([Decimal("10")] * 4)


def test_one_limit_censored_and_exact_mpn():
    spec = parse_requirement(requirement(M=None, c=0, outcomes=2))
    assert spec.evaluate([Reading(value=Decimal("10"), qualifier="<")] * 5)[3]
    assert not spec.evaluate([Reading(value=Decimal("11"), qualifier="<")] * 5)[3]
    mpn = parse_requirement(requirement("mpn_coliform", m="1.12345678", M="1.12345679"))
    assert (
        mpn.evaluate([Decimal("1.12345678")] * 3 + [Decimal("1.12345679")] * 2)[2] == "Acceptable"
    )
    assert not mpn.evaluate([Decimal("1.12345678")] * 4 + [Decimal("1.12345680")])[3]
    assert parse_requirement(requirement("plate_tamc", n=15)).most_units == 15


def test_detection_counts_positives_without_averaging():
    absent = Reading(outcome="absent")
    present = Reading(outcome="present")
    for c in [0, 1]:
        spec = parse_requirement(requirement("pathogen", c=c))
        assert spec.evaluate([absent] * 4 + [present])[3] is bool(c)
        assert spec.cannot_conform([present, present])
        assert spec.fails_alone(present) is (c == 0)


@pytest.mark.parametrize(
    "changes",
    [
        {"outcomes": 1},
        {"c": True},
        {"n": 0},
        {"n": 1},
        {"M": None},
        {"m": "-1"},
        {"M": "9"},
        {"M": "NaN"},
        {"m": 1.1},
        {"m": "1.1"},
        {"outcomes": 2, "M": None},
    ],
)
def test_invalid_plans_are_refused(changes):
    with pytest.raises(ValidationError):
        parse_requirement(requirement(**changes))


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("last,verdict", [("10", "Acceptable"), ("11", "Unsatisfactory")])
def test_review_and_investigation_are_for_the_whole_set(
    people, make_lot, monkeypatch, last, verdict
):
    data = requirement()
    monkeypatch.setattr(fixtures, "requirement_payload", lambda code: data)
    lot, sample = make_lot(tests=("tamc",))
    (test,), holds = services.assign_tests(
        actor=people["analyst"], sample=sample, reason="Synthetic"
    )
    assert not holds
    for value in ("10", "20", "11", "9"):
        test = record(people, test, value)
    with pytest.raises(ValidationError):
        submit(people, test)
    test = record(people, test, last)
    submitted, investigation = submit(people, test)
    assert submitted.reportable_with_unit == verdict
    if verdict == "Unsatisfactory":
        assert investigation and gates.lot_blockers(lot)
    else:
        assert investigation is None
        review(people, submitted)
        assert not gates.lot_blockers(lot)
        result = gates.lot_evidence(lot)["results"][0]
        assert result["reportable"] == verdict
        assert result["unit_plan"] == data["unit_plan"]
        assert [obs["replicate"] for obs in result["replicates"]] == list(range(1, 6))
        from reporting.certificate_data import _laboratory_result

        exported = _laboratory_result(result)
        assert exported["unit_plan"] == result["unit_plan"]
        assert exported["replicates"] == ["10", "20", "11", "9", "10"]


def test_printed_comparison_is_specific_to_the_records_on_the_certificate():
    from reporting.conformity import DECISION_RULE, decision_text, result_heading

    planned = {"result": {"unit_plan": requirement()["unit_plan"]}}
    other = {"result": {}}
    assert decision_text([other]) == DECISION_RULE
    assert "without averaging" in decision_text([planned, other])
    assert result_heading([planned]) == "Sample units"
    assert result_heading([planned, other]) == "Replicates or sample units"
    assert result_heading([other]) == "Replicates"


def test_plan_cannot_be_replaced_by_one_supplier_value():
    from quality.certificates import stated_result

    spec = parse_requirement(requirement())
    with pytest.raises(ValidationError, match="supplier result"):
        stated_result(spec, value=Decimal(2), qualifier="", outcome="", stated_text="")


def test_a_scope_can_compare_the_same_units_but_never_mix_plans_and_averages():
    from reporting.conformity import _stage_mismatch

    plan = requirement()
    assert not _stage_mismatch(requirement(outcomes=2), plan)
    assert _stage_mismatch(requirement(n=6), plan)
    assert _stage_mismatch({}, plan)
    assert _stage_mismatch(plan, {})


@pytest.mark.django_db(transaction=True)
@pytest.mark.parametrize("code", ["plate_tamc", "mpn_coliform"])
def test_one_set_per_unit_and_no_set_outside_the_plan(people, make_lot, monkeypatch, code):
    from django.db import DatabaseError, transaction

    from analytical import plates

    from .conftest import start
    from .test_mpn_counts import start_tubes

    data = requirement(code, n=2)
    monkeypatch.setattr(fixtures, "requirement_payload", lambda unused: data)
    _, sample = make_lot(tests=(code,))
    (test,), blocked = services.assign_tests(
        actor=people["analyst"], sample=sample, reason="Synthetic units"
    )
    assert not blocked
    create = start_tubes if code == "mpn_coliform" else start
    first = create(people, test)
    with pytest.raises(ValidationError, match="Record changed"):
        create(people, test, expected_revision=test.revision)
    second = create(people, test)
    assert (first.replicate, second.replicate) == (1, 2)
    assert plates.start_refusal(test)
    second.pk = None
    second.replicate = 3
    with pytest.raises(DatabaseError, match="sample units"), transaction.atomic():
        second.save(force_insert=True)


@pytest.mark.django_db(transaction=True)
def test_more_than_ten_sets_need_the_frozen_plan(people, make_lot, monkeypatch, tamc):
    from django.db import DatabaseError, transaction

    from .conftest import start

    ordinary = start(people, tamc)
    ordinary.pk = None
    ordinary.replicate = 11
    with pytest.raises(DatabaseError, match="ordinary replicate"), transaction.atomic():
        ordinary.save(force_insert=True)
    data = requirement("plate_tamc", n=11)
    monkeypatch.setattr(fixtures, "requirement_payload", lambda unused: data)
    _, sample = make_lot(tests=("plate_tamc",))
    (test,), _ = services.assign_tests(actor=people["analyst"], sample=sample, reason="Synthetic")
    ordinary.test = test
    ordinary.save(force_insert=True)
    assert test.plate_sets.filter(replicate=11).exists()


def test_negative_sample_unit_cannot_pass_as_an_mpn():
    from .test_contract_results import number

    spec = parse_requirement(requirement("mpn_coliform"))
    with pytest.raises(ValidationError, match="zero or more"):
        spec.evaluate([Decimal(-1)] * 5)
    with pytest.raises(ValidationError, match="Unit 1"):
        services._contract_readings(spec, [number("-1")] * 5)


def test_contract_form_never_offers_more_units_than_can_be_corrected(settings):
    from analytical.forms import ContractResultForm

    spec = parse_requirement(requirement("pathogen"))
    settings.DATA_UPLOAD_MAX_NUMBER_FIELDS = 17
    assert not ContractResultForm.size_refusal(spec)
    form = ContractResultForm(spec=spec, laboratories=[], correcting=True)
    assert len(form.fields) + 1 == 17
    assert form.fields["outcome_1"].label == "Unit 1 reported result"
    settings.DATA_UPLOAD_MAX_NUMBER_FIELDS = 16
    assert "too many units" in ContractResultForm.size_refusal(spec)


@pytest.mark.django_db(transaction=True)
def test_stale_unit_form_cannot_store_a_second_reading_under_the_next_number(
    people, make_lot, monkeypatch, client
):
    from django.urls import reverse

    from .conftest import login

    data = requirement()
    monkeypatch.setattr(fixtures, "requirement_payload", lambda unused: data)
    _, sample = make_lot(tests=("tamc",))
    (test,), _ = services.assign_tests(actor=people["analyst"], sample=sample, reason="Synthetic")
    login(client, people["analyst"])
    url = reverse("analytical:observation_new", args=[test.pk])
    page = client.get(url)
    assert 'name="expected_revision"' in page.text
    payload = {"value": "4", "raw_reference": "SYN-1", "expected_revision": test.revision}
    assert client.post(url, payload).status_code == 302
    refused = client.post(url, payload, follow=True)
    assert services.STALE in refused.text
    with pytest.raises(ValidationError, match="Record changed"):
        services.record_observation(
            actor=people["analyst"], test=test, value=Decimal(4), raw_reference="SYN-1"
        )
    assert test.current_observations().count() == 1


@pytest.mark.django_db(transaction=True)
def test_only_distinct_units_with_current_corrections_can_be_signed(people, make_lot, monkeypatch):
    import copy

    from django.db import DatabaseError, transaction

    _, ordinary_sample = make_lot(number="SYN-OTHER", tests=("tamc",))
    (ordinary,), _ = services.assign_tests(
        actor=people["analyst"], sample=ordinary_sample, reason="Synthetic"
    )
    data = requirement(n=2)
    monkeypatch.setattr(fixtures, "requirement_payload", lambda unused: data)
    _, sample = make_lot(tests=("tamc",))
    (test,), _ = services.assign_tests(actor=people["analyst"], sample=sample, reason="Synthetic")
    test = record(people, test, "21")
    first = test.current_observations().get()
    for slot, parent, why in (
        (1, None, "linked correction"),
        (2, first, "same sample unit"),
        (3, None, "approved sample unit"),
    ):
        duplicate = copy.copy(first)
        duplicate.pk = None
        duplicate.replicate = slot
        duplicate.supersedes = parent
        with pytest.raises(DatabaseError, match=why), transaction.atomic():
            duplicate.save(force_insert=True)
    correction = services.correct_observation(
        actor=people["analyst"],
        observation=first,
        raw_reference="SYN-CORRECT",
        value=Decimal("10"),
        reason="Correct a transcription",
    )
    test.refresh_from_db()
    test = record(people, test, "12")
    assert services._unit_refusal(test.spec, [first, correction])
    assert not services._unit_refusal(test.spec, test.current_observations())
    submitted, incident = submit(people, test)
    assert incident is None and submitted.reportable_display == "Acceptable"
    review(people, submitted)
    assert test.observations.count() == 3
    child = copy.copy(correction)
    child.pk = None
    child.test = ordinary
    child.supersedes = correction
    with pytest.raises(DatabaseError, match="same sample unit and test"), transaction.atomic():
        child.save(force_insert=True)
    assert [obs.pk for obs in test.current_observations()][0] == correction.pk
