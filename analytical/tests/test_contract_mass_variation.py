"""A contract report of masses must agree with the reviewed assay of the same material."""

from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
from threading import Event

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import connections, transaction
from django.urls import reverse
from django.utils import timezone

from accounts.services import assign_roles
from analytical import fixtures, gates, mass_variation, services
from analytical.contracts import WorkRefused
from analytical.models import Observation
from config.integrations import LaboratoryBench
from core.models import AuditEvent

from . import test_replacement as replacement
from .conftest import fresh, login, record, review, submit
from .test_contract_staged import KEPT, REPORT, assigned, report, returned
from .test_mass_variation import LABEL, SPREAD, TABLETS, assayed, frozen_record

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def ready(people, make_lot):
    tests = assigned(people, make_lot, "SYN-CLR-MV", "assay_lc", "mass_variation")
    assay = assayed(people, tests["assay_lc"], "99.0", "99.0")
    return tests["mass_variation"], assay


def stated(people, ready, *masses, **changes):
    test, assay = ready
    arguments = {"reported_assay": Decimal("99.00"), "expected_assay_id": assay.pk, **changes}
    return report(people, test, *masses, **arguments)


@pytest.mark.parametrize("correct", [False, True], ids=["entry", "correction"])
def test_report_rechecks_analyst_access_after_waiting_for_the_account(
    people, ready, django_user_model, monkeypatch, correct
):
    test, _ = ready
    original = stated(people, ready, *TABLETS) if correct else []
    changes = (
        {"reported_assay": Decimal("99.0"), "reason": "Check printed precision"} if correct else {}
    )
    before = (fresh(test).revision, fresh(test.lot).revision)
    admin = django_user_model.objects.create_user("access-admin", is_superuser=True)
    at_lock = Event()

    def lock_actor(self, actor):
        at_lock.set()
        LaboratoryBench().lock_actor(actor)

    def save():
        try:
            return stated(people, ready, *TABLETS, who="multi", **changes)
        finally:
            connections.close_all()

    fixtures.BENCH_LOG.clear()
    monkeypatch.setattr(fixtures.SyntheticBench, "lock_actor", lock_actor)
    with ThreadPoolExecutor(max_workers=1) as workers:
        with transaction.atomic():
            # The first role check still sees the old membership until this change commits.
            assign_roles(
                actor=admin,
                user=people["multi"],
                roles={"reviewer", "quality"},
                reason="Change duties",
            )
            pending = workers.submit(save)
            assert at_lock.wait(10)
        with pytest.raises(PermissionDenied, match="role"):
            pending.result(timeout=10)

    assert not any(action == "authorize_contract" for action, _ in fixtures.BENCH_LOG)
    assert (fresh(test).revision, fresh(test.lot).revision) == before
    assert list(test.observations.order_by("replicate")) == original
    assert not AuditEvent.objects.filter(
        actor=people["multi"], action__startswith="contract_result."
    ).exists()


def test_each_mass_names_the_report_and_assay_through_review_and_disposition(people, ready):
    test, assay = ready
    assert services.contract_refusal(test) is None
    observations = stated(people, ready, *TABLETS, who="multi")
    expected = {"result": frozen_record(assay), "reported": "99.00"}
    assert [o.value_text for o in observations] == list(TABLETS)
    assert all(o.unit == "mg" and o.contract["assay"] == expected for o in observations)
    event = AuditEvent.objects.get(action="contract_result.recorded", object_id=str(test.pk))
    assert event.after["unit"] == "mg" and event.after["contract"]["assay"] == expected
    assert not fresh(test).assay_result  # submission alone freezes the test's judgment
    submitted, investigation = submit(people, test)
    assert investigation is None and submitted.conforms
    assert submitted.reportable_text == "5.0" and submitted.assay_result == expected["result"]
    with pytest.raises(ValidationError, match="cannot review your own test"):
        review(people, test, who="multi")
    review(people, test)
    result = next(
        r for r in gates.lot_evidence(test.lot)["results"] if r["test_code"] == test.test_code
    )
    assert result["stage"]["assay"] == expected["result"]
    assert result["stage"]["mass_unit"] == "mg"
    assert result["contract_laboratory"]["report_number"] == REPORT
    assert result["reportable"] == "5.0"


def test_an_ordinary_report_cannot_claim_assay_evidence(people, make_lot):
    test = assigned(people, make_lot, "SYN-CLR-PLAIN", "assay_lc")["assay_lc"]
    with pytest.raises(ValidationError, match="Only a report of mass variation"):
        report(
            people, test, "99.0", "99.0", reported_assay=Decimal("99.0"), expected_assay_id=test.pk
        )
    assert not test.observations.exists()
    ordinary = report(people, test, "99.0", "99.0")
    assert all("assay" not in observation.contract for observation in ordinary)


def test_a_report_waits_for_the_named_assay_to_count_for_the_same_sample(people, make_lot, ready):
    other = assigned(people, make_lot, "SYN-CLR-OTHER", "assay_lc", "mass_variation")
    test = other["mass_variation"]
    record(people, other["assay_lc"], "99.0", "99.0")
    submit(people, other["assay_lc"])
    with pytest.raises(ValidationError, match="Mass variation is judged here"):
        stated(people, (test, ready[1]), *TABLETS)
    review(people, other["assay_lc"])
    # The same value on another sample is not a substitute, even under the same method.
    with pytest.raises(ValidationError, match="changed"):
        stated(people, (test, ready[1]), *TABLETS)
    assert not Observation.objects.filter(test=test).exists()


@pytest.mark.parametrize(
    "value", [None, Decimal("99.01"), Decimal("NaN"), Decimal("99.000000000"), 99.0]
)
def test_missing_inexact_or_different_assay_never_reaches_the_bench(people, ready, value):
    test, _ = ready
    before = (test.revision, fresh(test.lot).revision)
    fixtures.BENCH_LOG.clear()
    with pytest.raises(ValidationError, match="assay"):
        stated(people, ready, *TABLETS, reported_assay=value)
    assert not any(action == "authorize_contract" for action, _ in fixtures.BENCH_LOG)
    assert (fresh(test).revision, fresh(test.lot).revision) == before
    assert not Observation.objects.filter(test=test).exists()


def test_only_approved_reports_with_a_complete_stage_can_be_recorded(people, ready):
    test, _ = ready
    with pytest.raises(PermissionDenied):
        stated(people, ready, *TABLETS, who="reviewer")
    with pytest.raises(WorkRefused):
        stated(people, ready, *TABLETS, laboratory_id=2)
    with pytest.raises(ValidationError, match="changed"):
        stated(people, ready, *TABLETS, expected_revision=test.revision - 1)
    with pytest.raises(ValidationError, match="Unit 1: The mass of a unit must be greater"):
        stated(people, ready, "0", *TABLETS[1:])
    with pytest.raises(ValidationError, match="Stage 1 .* is met"):
        stated(people, ready, *TABLETS, *(["200.0"] * 20))
    with pytest.raises(ValidationError, match="Stage 1 .* is not met"):
        stated(people, ready, *SPREAD)
    assert not Observation.objects.filter(test=test).exists()
    stated(people, ready, *SPREAD, *(["250.0"] * 20))
    submitted, investigation = submit(people, test)
    assert submitted.conforms and not investigation and submitted.stage_record()["reached"] == 2


def test_a_failing_last_stage_opens_an_investigation(people, ready):
    test, _ = ready
    stated(people, ready, "360.0", *(["250.0"] * 29))
    submitted, investigation = submit(people, test)
    assert not submitted.conforms and investigation.test_id == test.pk
    assert "stage 2 of the acceptance table not met" in investigation.trigger


def test_a_return_and_correction_keep_the_first_report_and_its_assay(people, ready):
    test, assay = ready
    first = stated(people, ready, *TABLETS)
    submit(people, test)
    returned(people, test)
    assert not fresh(test).assay_result
    with pytest.raises(ValidationError, match="changes nothing"):
        stated(people, ready, *TABLETS, reason="No change")
    with pytest.raises(ValidationError, match="assay"):
        stated(people, ready, *TABLETS, reported_assay=Decimal("99.1"), reason="Another result")
    corrected = stated(
        people, ready, *TABLETS, reported_assay=Decimal("99.0"), reason="Check printed precision"
    )
    assert all(new.supersedes == old for new, old in zip(corrected, first, strict=True))
    assert fresh(first[0]).contract["assay"]["reported"] == "99.00"
    assert fresh(corrected[0]).contract["assay"]["reported"] == "99.0"
    event = AuditEvent.objects.get(action="contract_result.corrected")
    assert event.before["assay"]["reported"] == "99.00"
    assert event.after["assay"] == {"result": frozen_record(assay), "reported": "99.0"}
    assert submit(people, test)[0].assay_result == frozen_record(assay)


def test_another_counting_assay_cannot_silently_replace_the_one_checked_at_entry(
    client, people, ready, monkeypatch, settings
):
    test, assay = ready
    original = stated(people, ready, *TABLETS)
    # Replace only the assay requirement, then review its repeat at the very same value.
    monkeypatch.setattr(replacement, "CHANGES", {})
    requirements = replacement.requirements(test.lot, settings, assay_lc={"upper_limit": "106.0"})
    replacement.supersede(people, test.lot, requirements)
    assert fresh(assay).state == "superseded" and fresh(test).state == "open"
    assert services.contract_refusal(fresh(test)) == services.MASS_VARIATION_CONTRACT
    created, holds = services.assign_tests(
        actor=people["analyst"], sample=test.sample, reason="Repeat the revised assay"
    )
    assert not holds and len(created) == 1 and created[0].parent_id == assay.pk
    changed = assayed(people, created[0], "99.0", "99.0")
    with pytest.raises(ValidationError, match="assay .* changed"):
        submit(people, test)
    assert fresh(test).judged_spec.assay is None
    assert fresh(test).state == "open"
    login(client, people["analyst"])
    page = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "Correct contract laboratory result" in page
    assert "No current match for this report" in page
    assert "Submit for review" not in page and "Content 97.0" not in page
    correction = client.get(reverse("analytical:contract_result", args=[test.pk])).context["form"]
    assert correction["expected_assay_id"].value() == changed.pk
    assert correction["reported_assay"].value() is None
    with pytest.raises(ValidationError, match="assay result changed"):
        stated(people, ready, *TABLETS, reason="Old form")
    # The correction binds another assay, so recheck the approval even on the same report.
    approved = fixtures.CONTRACT_LABORATORIES[1]
    monkeypatch.setitem(
        fixtures.CONTRACT_LABORATORIES,
        1,
        ("SYN-CL-01", "Synthetic Contract Analytics", "Synthetic City", "revoked"),
    )
    with pytest.raises(WorkRefused):
        stated(people, (test, changed), *TABLETS, reason="Confirm the replacement assay")
    assert fresh(test).contract_source()["assay"]["result"] == frozen_record(assay)
    monkeypatch.setitem(fixtures.CONTRACT_LABORATORIES, 1, approved)
    corrected = stated(people, (test, changed), *TABLETS, reason="Confirm the replacement assay")
    assert corrected[0].contract["use"] != original[0].contract["use"]
    assert corrected[0].supersedes.contract["assay"]["result"] == frozen_record(assay)
    assert submit(people, test)[0].assay_result == frozen_record(changed)


def test_a_hold_on_the_assay_blocks_a_conforming_review_and_reentry(people, ready, monkeypatch):
    test, assay = ready
    stated(people, ready, *TABLETS)
    submit(people, test)
    monkeypatch.setattr(
        mass_variation.reagent_lots,
        "gate_blockers",
        lambda found, *args: ["Held assay."] if assay in found else [],
    )
    with pytest.raises(ValidationError, match="which no longer counts"):
        review(people, test)
    assert fresh(test).state == "submitted"
    returned(people, test)
    with pytest.raises(ValidationError, match="Mass variation is judged here"):
        stated(people, ready, *TABLETS, reason="Cannot correct until resolved")
    with pytest.raises(ValidationError, match="Held assay"):
        submit(people, test)
    assert fresh(test).contract_source()["assay"]["result"] == frozen_record(assay)


def test_capsules_take_reported_net_masses_without_repeating_the_method_calculation(
    people, make_lot, client
):
    tests = assigned(people, make_lot, "SYN-CLR-CAP", "assay_lc", "mass_variation_capsule")
    test = tests["mass_variation_capsule"]
    assay = assayed(people, tests["assay_lc"], "99.0", "99.0")
    assert test.spec.calculation
    values = stated(people, (test, assay), *TABLETS)
    assert all(not o.inputs and not o.calculation and o.unit == "mg" for o in values)
    assert submit(people, test)[0].reportable_text == "5.0"
    login(client, people["reviewer"])
    page = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "Mass (mg)" in page and "Calculated mass" not in page


def test_the_form_distinguishes_masses_from_the_assay_and_keeps_the_report_on_error(
    client, people, ready
):
    test, assay = ready
    url = reverse("analytical:contract_result", args=[test.pk])
    login(client, people["analyst"])
    form = client.get(url).context["form"]
    assert form.initial["expected_assay_id"] == assay.pk
    assert form.fields["reported_assay"].widget.attrs["unit"] == LABEL
    assert form.fields["value_1"].widget.attrs["unit"] == "mg"
    assert form["reported_assay"].value() is None
    data = {
        "expected_revision": test.revision,
        "expected_assay_id": assay.pk,
        "laboratory_id": "1",
        "report_number": REPORT,
        "report_date": timezone.localdate().isoformat(),
        "raw_reference": KEPT,
        **{f"value_{n}": v for n, v in enumerate(TABLETS, start=1)},
    }
    missing = client.post(url, data)
    assert missing.status_code == 422 and "reported_assay" in missing.context["form"].errors
    mismatch = client.post(url, {**data, "reported_assay": "99.01"})
    assert mismatch.status_code == 422 and "reported_assay" in mismatch.context["form"].errors
    assert mismatch.context["form"]["value_10"].value() == "204.0"
    assert not Observation.objects.filter(test=test).exists()
    assert client.post(url, {**data, "reported_assay": "99.00"}).status_code == 302
    correction = client.get(url).context["form"]
    assert correction["reported_assay"].value() == "99.00"
    assert correction["value_10"].value() == "204.0"
    submit(people, test)
    login(client, people["reviewer"])
    page = client.get(reverse("analytical:test_review", args=[test.pk])).content.decode()
    assert f"{assay.label} assay_lc 99.0 {LABEL}" in page and f"99.00 {LABEL}" in page
