"""Uniformity of dosage units by mass variation (an acceptance table of the acceptance value on
masses, oq.stage-table/5) on PostgreSQL: the units are recorded as masses and judged with the
assay result A that counts for the same sample, frozen at submission and cleared on return; no A,
an open investigation of the assay or more than one result holds the units; a review or a gate
does not count a result whose A no longer counts; replacing the requirements supersedes it with
its assay; requirements without the assay line are held; capsules are weighed gross less shell;
the evidence, the certificate statement and the test's pages."""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import connection
from django.urls import reverse

from analytical import gates, mass_variation, replacement, services
from analytical.contracts import parse_requirement, resolve
from analytical.fixtures import requirement_payload
from analytical.models import AnalyticalTest, Investigation
from core.models import AuditEvent

from .conftest import fresh, login, record, review, submit

pytestmark = pytest.mark.django_db(transaction=True)

LABEL = "% of label claim"
# Five tablets of 196.0 mg and five of 204.0 mg (W̄ 200): with A = 99.0 their contents are
# 97.02 and 100.98, s = 2.087, and the acceptance value 2.4 s = 5.0.
TABLETS = ("196.0",) * 5 + ("204.0",) * 5
# A spread whose acceptance value with A = 98.0 is 20.5 for ten units (above L1) and 9.8 for
# thirty once twenty more of 250.0 mg are weighed.
SPREAD = ("295.0", "205.0") + ("250.0",) * 8


@pytest.fixture
def mass(people, make_lot):
    lot, sample = make_lot("SYN-MV-1", tests=("assay_lc", "mass_variation"))
    created, holds = services.assign_tests(
        actor=people["analyst"], sample=sample, reason="Required tests"
    )
    assert holds == []
    return lot, {t.test_code: t for t in created}


def assayed(people, test, *values):
    """The assay recorded, submitted and reviewed: its result is A."""
    record(people, test, *values)
    submit(people, test)
    review(people, test)
    return fresh(test)


def frozen_record(assay, value="99.0"):
    return {
        "test": assay.pk,
        "label": assay.label,
        "test_code": "assay_lc",
        "value": value,
        "unit": LABEL,
    }


def invalidate_behind_the_guard(test):
    """Make a reviewed assay stop counting, as no service of this product does on its own."""
    with connection.cursor() as cursor:
        cursor.execute(
            "ALTER TABLE analytical_analyticaltest DISABLE TRIGGER analytical_test_guard"
        )
        try:
            AnalyticalTest.objects.filter(pk=test.pk).update(state="invalidated")
        finally:
            cursor.execute(
                "ALTER TABLE analytical_analyticaltest ENABLE TRIGGER analytical_test_guard"
            )


def test_the_payload_records_masses_and_names_its_assay_line():
    spec = parse_requirement(requirement_payload("mass_variation"))
    assert spec.is_mass_variation and spec.assay_code == "assay_lc"
    assert (spec.unit, spec.reading_unit, spec.units_text) == (
        LABEL,
        "mg",
        "10, up to 30 in stages",
    )
    assert spec.with_assay(Decimal("99.0")).assay == Decimal("99.0")
    plain = parse_requirement(requirement_payload("assay_lc"))
    assert plain.with_assay(Decimal("99.0")) is plain and plain.reading_unit == LABEL
    with pytest.raises(ValidationError, match="is not known yet"):
        spec.evaluate([Decimal(v) for v in TABLETS])


def test_the_units_wait_for_a_reviewed_assay_result(client, people, mass):
    _, tests = mass
    test = record(people, tests["mass_variation"], *TABLETS)
    assert test.units_due() == 10 and test.judged_spec.assay is None
    with pytest.raises(ValidationError, match="No reviewed conforming assay_lc result counts"):
        submit(people, test)
    login(client, people["analyst"])
    page = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "No reviewed conforming assay_lc result counts for sample SYN-MV-1-S1 yet" in page
    assert "Mass (mg)" in page and "None counts yet" in page
    # Submitted but not yet reviewed, the assay result does not count either.
    record(people, tests["assay_lc"], "99.0", "99.0")
    submit(people, tests["assay_lc"])
    with pytest.raises(ValidationError, match="No reviewed conforming assay_lc result counts"):
        submit(people, test)
    assert fresh(test).state == "open" and fresh(test).assay_result == {}


def test_the_units_are_judged_with_the_assay_result_frozen_at_submission(people, mass):
    lot, tests = mass
    assay = assayed(people, tests["assay_lc"], "99.0", "99.0")
    test = record(people, tests["mass_variation"], *TABLETS)
    assert test.judged_spec.assay == Decimal("99.0") and test.units_due() == 10
    submitted, investigation = submit(people, test)
    assert investigation is None
    assert (submitted.reportable_value, submitted.reportable_text, submitted.conforms) == (
        Decimal("5.0"),
        "5.0",
        True,
    )
    assert submitted.mean_value == Decimal("99.0")  # the mean of the estimated contents is A
    assert submitted.assay_result == frozen_record(assay)
    event = AuditEvent.objects.filter(action="test.submitted", object_id=str(test.pk)).get()
    assert event.after["assay_result"] == frozen_record(assay)
    assert submitted.stage_record() == {
        "reached": 1,
        "of": 2,
        "units": 10,
        "quantity": "acceptance_value",
        "assay": frozen_record(assay),
        "mass_unit": "mg",
    }
    review(people, test)
    blockers, *_ = gates.lot_status(lot)
    assert not [b for b in blockers if "mass_variation" in b or "assay result A" in b]
    (result,) = [
        r for r in gates.lot_evidence(lot)["results"] if r["test_code"] == "mass_variation"
    ]
    assert result["stage"]["assay"]["value"] == "99.0" and result["reportable"] == "5.0"
    assert [r["value"] for r in result["replicates"]] == list(TABLETS)


def test_twenty_more_units_are_weighed_when_ten_exceed_l1(people, mass):
    _, tests = mass
    assayed(people, tests["assay_lc"], "98.0", "98.0")
    test = record(people, tests["mass_variation"], *SPREAD)
    assert test.units_due() == 30
    with pytest.raises(ValidationError, match="Stage 1 of the acceptance table is not met"):
        submit(people, test)
    test = record(people, test, *(("250.0",) * 20))
    submitted, investigation = submit(people, test)
    assert investigation is None and submitted.conforms is True
    assert submitted.reportable_value == Decimal("9.8")
    assert submitted.stage_record()["reached"] == 2


def test_a_unit_outside_the_l2_bounds_opens_an_investigation(people, mass):
    _, tests = mass
    assayed(people, tests["assay_lc"], "100.0", "100.0")
    test = record(people, tests["mass_variation"], "360.0", *(("250.0",) * 29))
    submitted, investigation = submit(people, test)
    assert submitted.conforms is False and investigation is not None
    assert "stage 2 of the acceptance table not met" in investigation.trigger
    assert "no unit below 0.75 M or above 1.25 M" in investigation.trigger


def test_a_return_clears_the_frozen_assay_result(people, mass):
    _, tests = mass
    assay = assayed(people, tests["assay_lc"], "99.0", "99.0")
    test = record(people, tests["mass_variation"], *TABLETS)
    submit(people, test)
    test = fresh(test)
    services.return_test(
        actor=people["reviewer"], test=test, expected_revision=test.revision, reason="Check"
    )
    returned = fresh(test)
    assert (returned.state, returned.assay_result, returned.reportable_value) == ("open", {}, None)
    event = AuditEvent.objects.filter(action="test.returned", object_id=str(test.pk)).get()
    assert event.before["assay_result"] == frozen_record(assay)
    resubmitted, _ = submit(people, returned)
    assert resubmitted.assay_result == frozen_record(assay)


def test_an_assay_under_investigation_holds_the_units(people, mass):
    lot, tests = mass
    record(people, tests["assay_lc"], "90.0", "90.0")
    _, investigation = submit(people, tests["assay_lc"])
    assert investigation is not None
    review(people, tests["assay_lc"])
    test = record(people, tests["mass_variation"], *TABLETS)
    with pytest.raises(ValidationError, match=f"assay_lc {investigation.label} is open on it"):
        submit(people, test)


def test_more_than_one_assay_result_is_not_one_a(people, mass, monkeypatch):
    _, tests = mass
    assay = assayed(people, tests["assay_lc"], "99.0", "99.0")
    test = record(people, tests["mass_variation"], *TABLETS)
    monkeypatch.setattr(mass_variation, "_counting", lambda found: ([assay, assay], ""))
    source, refusal = mass_variation.assay_source(test)
    assert source is None
    assert f"More than one assay_lc result counts for sample SYN-MV-1-S1: {assay.label}" in refusal


def test_a_conforming_result_whose_assay_no_longer_counts_is_not_reviewed(people, mass):
    _, tests = mass
    assay = assayed(people, tests["assay_lc"], "99.0", "99.0")
    test = record(people, tests["mass_variation"], *TABLETS)
    submit(people, test)
    invalidate_behind_the_guard(assay)
    with pytest.raises(ValidationError, match="which no longer counts"):
        review(people, test)
    refusal = services.review_state_refusal(people["reviewer"], fresh(test))
    assert refusal.startswith(
        f"This result was judged with the assay result A of {assay.label} assay_lc 99.0 "
        f"{LABEL}, which no longer counts: The assay result A of sample SYN-MV-1-S1"
    ) or refusal.startswith(
        f"This result was judged with the assay result A of {assay.label} assay_lc 99.0 "
        f"{LABEL}, which no longer counts: No reviewed conforming assay_lc result"
    )
    assert refusal.endswith("Return it for correction, so that its units are judged again.")
    assert fresh(test).state == "submitted"


def test_the_gate_does_not_count_a_result_whose_assay_no_longer_counts(people, mass):
    lot, tests = mass
    assay = assayed(people, tests["assay_lc"], "99.0", "99.0")
    test = record(people, tests["mass_variation"], *TABLETS)
    submit(people, test)
    review(people, test)
    invalidate_behind_the_guard(assay)
    blockers, *_ = gates.lot_status(lot)
    assert (
        f"{test.label} mass_variation was judged with the assay result A of {assay.label} "
        f"assay_lc 99.0 {LABEL}, which no longer counts."
    ) in blockers


def test_replacing_the_assay_requirement_supersedes_the_result_judged_with_it(people, mass):
    lot, tests = mass
    assayed(people, tests["assay_lc"], "99.0", "99.0")
    test = record(people, tests["mass_variation"], *TABLETS)
    changed = requirement_payload("assay_lc") | {"upper_limit": "106.0"}
    requirements = {"assay_lc": changed, "mass_variation": requirement_payload("mass_variation")}
    # Before submission no assay result is frozen: the test carries over and takes the new one.
    rows = {row["test_code"]: row for row in replacement.effects(lot, requirements)}
    assert rows["assay_lc"]["why"] == replacement.CHANGED
    assert rows["mass_variation"]["effect"] == replacement.CARRIED
    submit(people, test)
    rows = {row["test_code"]: row for row in replacement.effects(lot, requirements)}
    assert (rows["mass_variation"]["effect"], rows["mass_variation"]["why"]) == (
        replacement.SUPERSEDED,
        replacement.ASSAY,
    )
    unchanged = requirements | {"assay_lc": requirement_payload("assay_lc")}
    rows = {row["test_code"]: row for row in replacement.effects(lot, unchanged)}
    assert rows["mass_variation"]["effect"] == replacement.CARRIED
    held = replacement.held({"mass_variation": requirement_payload("mass_variation")})
    assert held == [
        "Requirement for mass_variation is held: its assay result A comes from assay_lc, which "
        "is not among the requirements."
    ]


def test_requirements_without_the_assay_line_are_held(people, make_lot):
    lot, sample = make_lot("SYN-MV-2", tests=("assay_lc", "mass_variation_orphan"))
    required, holds = resolve(lot)
    assert set(required) == {"assay_lc"}
    assert holds == [
        "Requirement for mass_variation_orphan is held: its assay result A comes from "
        "assay_other, which is not among the requirements."
    ]
    _, held = services.assign_tests(actor=people["analyst"], sample=sample, reason="Required")
    assert held == holds


def test_capsules_are_weighed_gross_less_shell_in_mg(people, make_lot):
    _, sample = make_lot("SYN-MV-3", tests=("assay_lc", "mass_variation_capsule"))
    created, _ = services.assign_tests(actor=people["analyst"], sample=sample, reason="Required")
    test = next(t for t in created if t.test_code == "mass_variation_capsule")
    observation = services.record_observation(
        actor=people["analyst"],
        test=test,
        raw_reference="NB-MV-3 p1",
        inputs={"gross": "252.34", "shell": "48.12"},
    )
    assert (observation.value, observation.unit) == (Decimal("204.2"), "mg")
    with pytest.raises(ValidationError, match="mass of a unit must be greater than zero"):
        services.record_observation(
            actor=people["analyst"],
            test=test,
            raw_reference="NB-MV-3 p1",
            inputs={"gross": "48.12", "shell": "48.12"},
        )


def test_a_mass_is_greater_than_zero_and_never_less_than_a_value(people, mass):
    _, tests = mass
    test = tests["mass_variation"]
    with pytest.raises(ValidationError, match="mass of a unit must be greater than zero"):
        record(people, test, "0")
    with pytest.raises(ValidationError, match="cannot be reported as less than a value"):
        services.record_observation(
            actor=people["analyst"],
            test=test,
            raw_reference="NB-1 p1",
            value=Decimal("250.0"),
            qualifier="<",
        )
    observation = services.record_observation(
        actor=people["analyst"], test=test, raw_reference="NB-1 p1", value=Decimal("250.0")
    )
    assert observation.unit == "mg"


def test_a_customer_statement_judges_the_units_with_the_frozen_assay_result(people, mass):
    from reporting import conformity

    _, tests = mass
    assayed(people, tests["assay_lc"], "99.0", "99.0")
    test = record(people, tests["mass_variation"], *TABLETS)
    submit(people, test)
    review(people, test)
    test = fresh(test)
    readings = [o.reading for o in test.current_observations()]
    judged = conformity._judge_test(
        test, readings, {"unit": LABEL}, {"required": True}, {}, None, applied=True
    )
    assert (judged["result"], judged["outcome"]) == (f"5.0 {LABEL}", conformity.CONFORMS)


def test_the_pages_show_a_and_the_content_of_each_unit(client, people, mass):
    _, tests = mass
    assay = assayed(people, tests["assay_lc"], "99.0", "99.0")
    test = record(people, tests["mass_variation"], *TABLETS)
    login(client, people["analyst"])
    url = reverse("analytical:test_detail", args=[test.pk])
    page = client.get(url).content.decode()
    assert "Assay result A" in page and reverse("analytical:test_detail", args=[assay.pk]) in page
    assert "The reviewed conforming assay_lc result that counts for the same material now" in page
    assert f"Content 97.0 {LABEL}" in page and f"Content 101.0 {LABEL}" in page
    assert "mean mass W̄ 200.00 mg, assay result A 99.0" in page
    assert "each unit weighed in mg and its content estimated as w × A / W̄" in page
    submit(people, test)
    page = client.get(url).content.decode()
    assert "Frozen with the result when it was submitted." in page
    assert "The mean of the estimated contents, which is A." in page
    login(client, people["reviewer"])
    review_page = client.get(reverse("analytical:test_review", args=[test.pk]))
    assert review_page.status_code == 200
    assert f"{assay.label} assay_lc 99.0 {LABEL}" in review_page.content.decode()


def test_the_observation_page_asks_for_the_mass_of_the_unit(client, people, mass):
    _, tests = mass
    login(client, people["analyst"])
    page = client.get(reverse("analytical:observation_new", args=[tests["mass_variation"].pk]))
    text = page.content.decode()
    assert "Mass of the unit" in text and "Reported as less than this value" not in text
    assert "For a capsule, the net mass of its contents" in text


def test_units_beyond_the_first_stage_wait_for_the_assay_result(client, people, mass):
    _, tests = mass
    test = record(people, tests["mass_variation"], *TABLETS)
    with pytest.raises(ValidationError, match="The 10 units of stage 1 are recorded"):
        record(people, test, "250.0")
    login(client, people["analyst"])
    page = client.get(reverse("analytical:observation_new", args=[test.pk]), follow=True)
    assert "The 10 units of stage 1 are recorded" in page.content.decode()
    assayed(people, tests["assay_lc"], "98.0", "98.0")
    assert fresh(test).units_due() == 10  # stage 1 met: more units only for another reason
    record(people, test, "250.0")  # judged by stage 2, as after any met stage
    assert fresh(test).units_due() == 30


def test_an_assay_resting_on_a_held_lot_does_not_count(people, mass, monkeypatch):
    from analytical import lots

    _, tests = mass
    assayed(people, tests["assay_lc"], "99.0", "99.0")
    test = record(people, tests["mass_variation"], *TABLETS)
    monkeypatch.setattr(
        lots, "gate_blockers", lambda found, *args: ["Lot RG-1 was rejected since."]
    )
    with pytest.raises(ValidationError, match="cannot be used yet: Lot RG-1 was rejected since"):
        submit(people, test)


def test_a_failed_assay_leaves_the_mass_variation_of_a_pull_or_reassessment_unjudged(people, mass):
    """outcomes.results, as a pull's acceptance and a reassessment's conclusion read it: no
    assay result A can count after a confirmed failure, so the mass variation neither blocks
    nor decides."""
    from analytical import outcomes

    _, tests = mass
    record(people, tests["assay_lc"], "90.0", "90.0")
    _, investigation = submit(people, tests["assay_lc"])
    review(people, tests["assay_lc"])
    record(people, tests["mass_variation"], *TABLETS)
    investigation.phase = Investigation.Phase.CLOSED
    investigation.outcome = Investigation.Outcome.CONFIRMED  # not saved: the read only
    found = [fresh(tests["assay_lc"]), fresh(tests["mass_variation"])]
    blockers, rows, overall = outcomes.results(
        ["assay_lc", "mass_variation"], found, [investigation]
    )
    assert overall == outcomes.FAILS and blockers == []
    weighed = rows[1]
    assert weighed["outcome"] == "" and weighed["not_judged"] == (
        "mass_variation is not judged: its assay result A comes from assay_lc, which failed."
    )
    assert outcomes.frozen_rows(rows)[1]["not_judged"] == weighed["not_judged"]
    assert "not_judged" not in outcomes.frozen_rows(rows)[0]


def test_a_test_closed_before_submission_is_not_judged_with_todays_assay(client, people, mass):
    _, tests = mass
    assayed(people, tests["assay_lc"], "99.0", "99.0")
    test = record(people, tests["mass_variation"], *TABLETS)
    AnalyticalTest.objects.filter(pk=test.pk).update(state="superseded")
    closed = fresh(test)
    assert closed.judged_spec.assay is None and closed.units_due() == 10
    login(client, people["analyst"])
    page = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "The test was closed before it was submitted" in page
    assert "Content 97.0" not in page
