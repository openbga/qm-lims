"""The quantity of the material pulled that each test of a stability pull used: counted against
what is left of the pull across its tests, withdrawn when recorded in error, kept by the
database as recorded, and shown on the test, its review and the pull (synthetic data only)."""

import json
import re
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.urls import reverse
from django.utils import timezone

from analytical import sample_use
from analytical.forms import SampleUseForm
from analytical.gates import data_author_ids
from analytical.models import AnalyticalTest, SampleUse, SampleUseWithdrawal
from core.models import AuditEvent
from laboratory.tests.helpers import PASSWORD, run_interleaved
from quality.models import Sample
from reporting import lot_record
from stability import services
from stability.models import Pull, Study
from tests.test_lot_record_export import unpack

from .helpers import accept, assign, observe, pulled, review, specified_study, submit

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def pull_in_testing(people):
    """A pull of 5 g with its two tests (assay, water) assigned and open."""
    study, _ = specified_study(people, codes=("assay", "water"))
    pull = pulled(people, study)
    tests = sorted(assign(people, pull), key=lambda t: t.test_code)
    return {"study": study, "pull": pull, "tests": tests}


def use(people, test, actor="analyst", **changes):
    fields = {
        "actor": people[actor],
        "test": test,
        "source": sample_use.MATERIAL,
        "quantity": Decimal("250"),
        "quantity_unit": "mg",
        "used_at": timezone.now(),
        "note": "Weighed for the assay preparation (synthetic)",
    }
    fields.update(changes)
    return sample_use.record_use(**fields)


def fresh(obj):
    return type(obj).objects.get(pk=obj.pk)


def left(pull):
    return sample_use.held(pull=fresh(pull)).left


def test_a_test_of_a_pull_records_what_it_used_of_the_material_pulled(people, pull_in_testing):
    pull, (assay, water) = pull_in_testing["pull"], pull_in_testing["tests"]
    revision = fresh(pull).revision
    first = use(people, assay)
    assert first.sample is None and first.aliquot is None
    assert first.taken_from == pull.label and first.amount == "250 mg"
    # What is left is the quantity pulled less what every test of the pull used, exactly.
    assert left(pull) == Decimal("4.75")
    use(people, water, quantity=Decimal("1.5"), quantity_unit="g")
    assert left(pull) == Decimal("3.25")
    assert sample_use.summary(sample_use.of_test(assay)) == f"250 mg of {pull.label}"
    assert [u.test_id for u in sample_use.of_subject(pull=pull)] == [assay.pk, water.pk]
    # Each use advances the test's and the pull's revisions, so an acceptance opened earlier
    # goes stale, and is audited on the test.
    assert fresh(assay).revision == assay.revision + 1
    assert fresh(pull).revision == revision + 2
    event = AuditEvent.objects.get(action="sample_use.recorded", object_id=str(water.pk))
    assert event.after["taken_from"] == pull.label and event.after["sample"] is None
    assert (event.after["left"], event.after["left_unit"]) == ("3.25", "g")
    # Whoever recorded it generated the test's data: they do not accept the pull.
    assert people["analyst"].pk in data_author_ids(assay)
    assert people["analyst"].pk in services.pull_author_ids(fresh(pull))


def test_a_pull_use_is_refused_when_it_cannot_be_true(people, pull_in_testing):
    pull, assay = pull_in_testing["pull"], pull_in_testing["tests"][0]
    refused = [
        (
            {"quantity": Decimal("5.1"), "quantity_unit": "g"},
            re.escape(f"Only 5 g is left of {pull.label}"),
        ),
        ({"quantity_unit": "mL"}, "is counted in g: give the quantity in mg, g or kg"),
        ({"quantity": Decimal("0")}, "more than zero"),
        ({"quantity": Decimal("0.00001")}, "at most 4 decimals"),
        ({"source": "sample"}, "Choose the stability pull"),
        ({"used_at": timezone.now() + timedelta(hours=1)}, "cannot be in the future"),
        (
            {"used_at": timezone.now() - timedelta(days=1)},
            f"before the pull date, {pull.pulled_on.isoformat()}",
        ),
    ]
    for changes, message in refused:
        with pytest.raises(ValidationError, match=message):
            use(people, assay, **changes)
    with pytest.raises(PermissionDenied):
        use(people, assay, actor="reviewer")
    assert not SampleUse.objects.exists()
    assert left(pull) == Decimal("5")


def test_a_pull_in_a_unit_not_counted_takes_any_unit_and_deducts_nothing(people):
    study, _ = specified_study(people)
    pull = study.pulls.get(timepoint__interval_days=100)
    pull = services.record_pull(
        actor=people["analyst"],
        pull=pull,
        pulled_on=pull.due_date,
        quantity=Decimal("30"),
        quantity_unit="tablets",
        storage_location="Synthetic shelf",
        reason="Synthetic pull",
    )
    (test,) = assign(people, pull)
    use(people, test, quantity=Decimal("10"), quantity_unit="units")
    use(people, test, quantity=Decimal("300"), quantity_unit="mg")
    found = sample_use.held(pull=fresh(pull))
    assert found.left is None and found.unit == "" and found.refusal is None
    assert found.label.endswith("30 tablets, nothing deducted")
    assert len(found.units()) == 7  # every stock unit


def test_a_pull_use_recorded_in_error_is_withdrawn_and_counts_as_left_again(
    people, pull_in_testing
):
    pull, assay = pull_in_testing["pull"], pull_in_testing["tests"][0]
    recorded = use(people, assay, quantity=Decimal("4"), quantity_unit="g")
    assert left(pull) == Decimal("1")
    revision = fresh(pull).revision
    with pytest.raises(ValidationError, match="A reason is required"):
        sample_use.withdraw_use(actor=people["analyst2"], use=recorded, reason=" ")
    withdrawal = sample_use.withdraw_use(
        actor=people["analyst2"], use=recorded, reason="Typed 4 g for 0.4 g"
    )
    assert withdrawal.use == recorded and left(pull) == Decimal("5")
    assert fresh(pull).revision == revision + 1
    assert people["analyst2"].pk in data_author_ids(assay)
    with pytest.raises(ValidationError, match="already withdrawn"):
        sample_use.withdraw_use(actor=people["analyst2"], use=fresh(recorded), reason="Again")
    event = AuditEvent.objects.get(action="sample_use.withdrawn", object_id=str(assay.pk))
    assert (event.after["left"], event.reason) == ("5", "Typed 4 g for 0.4 g")


def test_nothing_is_recorded_once_the_pull_is_accepted(people, pull_in_testing):
    pull, (assay, water) = pull_in_testing["pull"], pull_in_testing["tests"]
    recorded = use(people, assay)
    for test in (assay, water):
        observe(people, test, "100.2")
        submit(people, test)
        review(people, test)
    # Whoever recorded a use is an author of the pull's data, whatever roles they hold.
    people["analyst"].groups.add(people["reviewer"].groups.get())
    with pytest.raises(PermissionDenied):
        accept(people, pull, reviewer="analyst")
    accept(people, pull)
    with pytest.raises(ValidationError, match="This pull is accepted"):
        use(people, fresh(assay))
    with pytest.raises(ValidationError, match="This pull is accepted"):
        sample_use.withdraw_use(actor=people["analyst"], use=recorded, reason="Late")
    assert sample_use.record_refusal(fresh(water)).startswith(f"T-{water.pk} is reviewed")


def test_the_database_keeps_pull_uses_as_recorded(people, pull_in_testing):
    """The database refuses, on its own, a use of a pull's test naming a lot sample, and a use or
    a withdrawal once the pull takes no more testing."""
    pull, assay = pull_in_testing["pull"], pull_in_testing["tests"][0]
    recorded = use(people, assay)
    row = {
        "test": assay,
        "quantity": Decimal("1"),
        "quantity_unit": "g",
        "used_at": timezone.now(),
        "recorded_by": people["analyst"],
    }
    lot_sample = Sample.objects.create(
        lot=pull_in_testing["study"].lot,
        reference="SYN-STB-S-1",
        collected_at=timezone.now(),
        created_by=people["analyst"],
    )
    with pytest.raises(DatabaseError, match="uses what it belongs to"), transaction.atomic():
        SampleUse.objects.create(**row, sample=lot_sample)
    with pytest.raises(DatabaseError, match="append-only"), transaction.atomic():
        SampleUse.objects.filter(pk=recorded.pk).update(quantity=Decimal("2"))
    with transaction.atomic():
        Pull.objects.filter(pk=pull.pk).update(state="missed", missed_reason="Synthetic")
    with pytest.raises(DatabaseError, match="while the pull is pulled"), transaction.atomic():
        SampleUse.objects.create(**row)
    with pytest.raises(DatabaseError, match="while its test is open"), transaction.atomic():
        SampleUseWithdrawal.objects.create(
            use=recorded, reason="Typed", withdrawn_by=people["analyst"]
        )


def test_nothing_is_recorded_once_the_study_is_closed(people, pull_in_testing):
    """The service and, on its own, the database refuse a use or a withdrawal on a test of a
    pull whose study was closed."""
    study, assay = pull_in_testing["study"], pull_in_testing["tests"][0]
    recorded = use(people, assay)
    with transaction.atomic():
        Study.objects.filter(pk=study.pk).update(state="completed", closed_at=timezone.now())
    message = f"Study {study.identifier} is closed"
    with pytest.raises(ValidationError, match=message):
        use(people, fresh(assay))
    with pytest.raises(ValidationError, match=message):
        sample_use.withdraw_use(actor=people["analyst"], use=recorded, reason="Late")
    row = {
        "test": assay,
        "quantity": Decimal("1"),
        "quantity_unit": "g",
        "used_at": timezone.now(),
        "recorded_by": people["analyst"],
    }
    with pytest.raises(DatabaseError, match="in an active study"), transaction.atomic():
        SampleUse.objects.create(**row)
    with pytest.raises(DatabaseError, match="while its test is open"), transaction.atomic():
        SampleUseWithdrawal.objects.create(
            use=recorded, reason="Typed", withdrawn_by=people["analyst"]
        )


def test_a_pull_counted_in_micrograms_takes_portions_in_mass(people):
    study, _ = specified_study(people)
    pull = study.pulls.get(timepoint__interval_days=100)
    pull = services.record_pull(
        actor=people["analyst"],
        pull=pull,
        pulled_on=pull.due_date,
        quantity=Decimal("500"),
        quantity_unit="mcg",
        storage_location="Synthetic shelf",
        reason="Synthetic pull",
    )
    (test,) = assign(people, pull)
    found = sample_use.held(pull=fresh(pull))
    assert (found.unit, found.left, found.left_text) == ("µg", Decimal("500"), "500 µg")
    assert [unit for unit, _ in found.units()] == ["mg", "g", "kg"]
    form = SampleUseForm(sources=sample_use.sources(test))
    assert form.fields["quantity_unit"].initial == "g"  # µg is not a stock unit to choose
    use(people, test, quantity=Decimal("0.2"), quantity_unit="mg")
    assert sample_use.held(pull=fresh(pull)).left == Decimal("300")
    with pytest.raises(ValidationError, match=re.escape(f"Only 300 µg is left of {pull.label}")):
        use(people, test, quantity=Decimal("0.4"), quantity_unit="mg")


class WithoutMaterial:
    """A source of stability pulls that does not describe the material pulled."""

    def __init__(self):
        from config.integrations import StabilityPulls

        self.source = StabilityPulls()

    def requirements(self, pull):
        return self.source.requirements(pull)

    def refusal(self, pull):
        return self.source.refusal(pull)

    def lock(self, pull_ids, refuse=True):
        return self.source.lock(pull_ids, refuse=refuse)


def test_a_source_that_describes_no_material_records_no_quantity(people, pull_in_testing, settings):
    settings.ANALYTICAL_STABILITY_PULLS = f"{__name__}.WithoutMaterial"
    assay = pull_in_testing["tests"][0]
    message = "Sample quantities are not configured in this deployment."
    assert sample_use.record_refusal(assay) == message
    assert sample_use.sources(assay) == [] and sample_use.held(pull=pull_in_testing["pull"]) is None
    with pytest.raises(ValidationError, match=message):
        use(people, assay)


def test_two_tests_of_a_pull_using_it_at_once_never_take_more_than_is_left(
    people, pull_in_testing, monkeypatch
):
    assay, water = pull_in_testing["tests"]
    # The first holds the pull while it reads what is left; the second queues on the pull and
    # finds only what the first left.
    outcome = run_interleaved(
        monkeypatch,
        sample_use,
        "_held",
        lambda: use(people, assay, quantity=Decimal("3"), quantity_unit="g"),
        lambda: use(people, water, actor="analyst2", quantity=Decimal("3"), quantity_unit="g"),
    )
    assert isinstance(outcome["first"], SampleUse), outcome
    assert isinstance(outcome["second"], ValidationError), outcome
    assert "Only 2 g is left" in " ".join(outcome["second"].messages)
    assert SampleUse.objects.count() == 1


def test_the_test_its_review_and_the_pull_show_what_was_used(client, people, pull_in_testing):
    pull, assay = pull_in_testing["pull"], pull_in_testing["tests"][0]
    client.login(username="analyst", password=PASSWORD)
    detail = reverse("analytical:test_detail", args=[assay.pk])
    new = reverse("analytical:sample_use_new", args=[assay.pk])
    page = client.get(detail).content.decode()
    assert "Sample used" in page and new in page
    form = client.get(new).content.decode()
    assert f"Stability pull {pull.label}" in form and "5 g left" in form
    response = client.post(
        new,
        {
            "source": sample_use.MATERIAL,
            "quantity": "1.25",
            "quantity_unit": "g",
            "used_at": timezone.localtime().strftime("%Y-%m-%dT%H:%M"),
            "note": "Assay preparation (synthetic)",
        },
    )
    assert response.status_code == 302 and response.url == detail
    recorded = SampleUse.objects.get()
    assert (recorded.quantity, recorded.quantity_unit, recorded.sample_id) == (
        Decimal("1.25"),
        "g",
        None,
    )
    page = client.get(detail).content.decode()
    assert reverse("analytical:sample_use_withdraw", args=[recorded.pk]) in page
    pull_page = client.get(reverse("stability:pull_detail", args=[pull.pk])).content.decode()
    assert "Left after tests" in pull_page and "3.75 g" in pull_page
    assert "Used by tests" in pull_page and f"T-{assay.pk}" in pull_page
    observe(people, assay, "100.2")
    submit(people, assay)
    client.login(username="reviewer", password=PASSWORD)
    review_page = client.get(reverse("analytical:test_review", args=[assay.pk])).content.decode()
    assert f"1.25 g of {pull.label}" in review_page
    assert AnalyticalTest.objects.get(pk=assay.pk).state == "submitted"
    # The study lot's record export carries the uses of its pulls' tests.
    package = lot_record.export_lot_record(
        actor=people["quality"],
        lot_pk=pull_in_testing["study"].lot_id,
        purpose="Synthetic record check",
    )
    record = json.loads(unpack(package)[2]["record.json"])
    sections = {s["key"]: s for s in record["sections"]}
    assert [r["fields"]["quantity"] for r in sections["sample_uses"]["records"]] == ["1.2500"]
