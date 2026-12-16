from dataclasses import replace
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction

from core.models import AuditEvent
from quality.models import Sample
from sampling import containers, receipts, services
from sampling.models import SampleSource, SamplingRecord
from sampling.tests.container_cases import assess, collect, configure, item, receive, rows
from sampling.tests.test_services import sample

pytestmark = pytest.mark.django_db(transaction=True)


def test_one_sample_per_container_with_independent_receipt_and_author_history(people):
    data = configure(people)
    lot = receive(data)
    record = collect(data, lot, "C1", "C2", "C3", total=3)
    sources = list(record.sources.select_related("sample"))
    assert record.containers_sampled == record.linked_samples == len(sources) == 3
    assert record.quantity == Decimal("7.5")
    assert record.sample_id == sources[0].sample_id
    assert Sample.objects.filter(lot=lot).count() == 3
    assert not services.lot_blockers(lot)
    assert set(services.current_records(lot)) == {s.sample_id for s in sources}
    for source in sources:
        assert source.sample.reference.endswith(source.identifier)
        assert source.quantity == Decimal("2.5")
        assert source.storage.endswith(source.identifier)
        assert receipts.current_record(source.sample) == record
        assert receipts.receipt_refusal(source.sample) is None
    assert AuditEvent.objects.filter(action="sample.collected").count() == 3
    event = AuditEvent.objects.get(action="sampling.recorded")
    assert event.after["sources"][2]["identifier"] == "C3"
    for queryset in [SamplingRecord.objects.filter(pk=record.pk), record.sources.all()]:
        with pytest.raises(DatabaseError), transaction.atomic():
            queryset.update(quantity=9)
        with pytest.raises(DatabaseError), transaction.atomic():
            queryset.delete()
    with pytest.raises(DatabaseError, match="fixed"), transaction.atomic():
        SampleSource.objects.create(
            record=record,
            sample=sources[0].sample,
            kind="container",
            identifier="late",
            quantity=1,
            storage="Shelf",
        )


def test_plain_text_does_not_create_individual_samples(people):
    data = configure(people)
    lot = receive(data)
    with pytest.raises(ValidationError, match="individual"):
        sample(people, {"lot": lot})
    assert not Sample.objects.filter(lot=lot).exists()


@pytest.mark.parametrize("who", ["author", "admin", "reviewer", "auditor"])
def test_sampling_needs_an_analyst(people, who):
    data = configure(people)
    lot = receive(data)
    with pytest.raises(PermissionDenied):
        collect(data, lot, "C1", total=1, actor=who)


def test_all_or_nothing_duplicate_labels_references_and_invalid_amounts(people):
    data = configure(people)
    lot = receive(data)
    a, b = rows(lot, ["C1", "C2"])
    for items in [
        [a, replace(b, identifier=" c1 ")],
        [a, replace(b, reference=a.reference)],
        [a, replace(b, quantity=Decimal("0.00012"))],
        [a, replace(b, quantity=Decimal("-1"))],
        [a, replace(b, quantity=1.0)],
        [a, replace(b, storage=" ")],
    ]:
        with pytest.raises(ValidationError):
            collect(data, lot, total=2, items=items)
        assert not Sample.objects.exists()
    collect(data, lot, "C1", "C2", total=2)
    with pytest.raises(ValidationError, match="already"):
        collect(data, lot, total=3, items=[item(lot, "again", identifier="c2")])
    with pytest.raises(ValidationError, match="changed"):
        collect(data, lot, "C3", total=3, expected_assignment=0)
    assert Sample.objects.count() == 2


def test_correction_is_linked_and_cannot_drop_samples(people):
    data = configure(people)
    lot = receive(data)
    first = collect(data, lot, "C1", "C9", total=2)
    a, b = rows(lot, ["C1", "C9"])
    args = {"corrects": first, "actor": "dual", "sampled_at": first.sampled_at, "total": 2}
    with pytest.raises(ValidationError):
        collect(data, lot, items=[a], **args)
    revised = collect(data, lot, items=[a, replace(b, identifier="C2")], **args)
    assert first.sources.get(sample__reference=b.reference).identifier == "C9"
    assert revised.sources.get(sample__reference=b.reference).identifier == "C2"
    assert services.record_author_ids(revised) == {people["analyst"].pk, people["dual"].pk}
    assert revised.corrects_id == first.pk
    assert set(services.current_records(lot).values()) == {revised}
    assert Sample.objects.count() == 2
    with pytest.raises(ValidationError, match="already corrected"):
        collect(data, lot, items=[a, b], **args)
    with pytest.raises(ValidationError):
        services.correct_sampling(
            actor=people["analyst"],
            record=revised,
            reason="Wrong path",
            sampled_at=revised.sampled_at,
            containers_total=1,
            containers_sampled=1,
            container_ids="C1",
            quantity=Decimal("20"),
            quantity_unit="g",
            location="Elsewhere",
        )


@pytest.mark.parametrize("procedure,expected", [("", 6), ("SYN-VALID-01", 3)])
def test_shortfall_counts_distinct_current_samples_against_the_largest_total(
    people, procedure, expected
):
    data = configure(people, basis="fixed", parameter=Decimal("3"), procedure=procedure)
    lot = receive(data)
    first = collect(data, lot, "C1", "C2", total=6, deviation="Limited access")
    assess(data, first)
    read = containers.coverage(lot)
    assert read.required == expected and read.shortfall == expected - 2
    assert any(f"{expected - 2} more" in blocker for blocker in services.lot_blockers(lot))
    extra = ["C3"] if procedure else ["C3", "C4", "C5", "C6"]
    collect(data, lot, *extra, total=5)
    read = containers.coverage(lot)
    assert (read.required, read.total, read.shortfall) == (expected, 6, 0)
    assert not services.lot_blockers(lot)


def test_web_checks_each_row_before_creating_samples_and_shows_the_full_event(people, client):
    from django.urls import reverse
    from django.utils import timezone

    from labels.kinds import sample_label

    data = configure(people, mixed=True, maximum=2)
    lot = receive(data)
    start = reverse("sampling:sampling_new", args=[lot.pk])
    client.force_login(people["analyst"])
    body = client.get(start).content.decode()
    assert "Individual container samples" in body and "Separate lot sample" in body
    assert "Composite samples" in body
    post = {
        "expected_assignment": services.current_assignment(lot).pk,
        "sampled_at": timezone.now().strftime("%Y-%m-%dT%H:%M"),
        "location": "Synthetic booth",
        "containers_total": 3,
        "containers": "C1 | SYN-11 | 2.5 | Shelf A\nC2 | SYN-12 | 3.25 | Shelf B",
        "composites": "SYN-13 | 1.2 | Shelf C | SYN-11, SYN-12",
        "deviation": "Third container to follow",
        "reason": "Two samples and a blend",
    }
    for bad in ["C1", "C1 | SYN-11 | XYZ | Shelf B", "C1 | SYN-11 | 1.25025 | Shelf B"]:
        response = client.post(start, {**post, "containers": bad})
        assert response.status_code == 422
    assert not Sample.objects.exists()
    response = client.post(start, post)
    assert response.status_code == 302
    event = SamplingRecord.objects.get()
    assert event.linked_samples == 3 and event.containers_sampled == 2
    assert event.quantity == Decimal("6.95")
    page = client.get(response.url).content.decode()
    assert "Sample 1 more container" in page
    assert "SYN-11, SYN-12" in page and "SYN-13" in page
    assert "Cannot answer a marked line" in page
    secondary = Sample.objects.get(reference="SYN-12")
    details = client.get(reverse("sampling:sample_detail", args=[secondary.pk])).content.decode()
    assert "3.25 g" in details and "Shelf B" in details and "C2" in details
    label = sample_label(secondary)
    assert dict(label.lines)["Container"] == "C2" and label.identifier == "SYN-12"
    correct = reverse("sampling:sampling_correct", args=[event.pk])
    assert "SYN-11 | 2.5" in client.get(correct).content.decode()
    assert client.post(correct, {**post, "location": "Synthetic booth B"}).status_code == 302
    event = SamplingRecord.objects.get(corrects=event)
    listing = client.get(reverse("sampling:lots"))
    (listed,) = listing.context["page_obj"].object_list
    assert listed.sampled == lot.samples.count() == 3
    client.force_login(people["approver"])
    assessment = client.get(reverse("sampling:deviation_assess", args=[event.pk])).content.decode()
    assert "SYN-12" in assessment and "SYN-13" in assessment
    assert "required container count unchanged" in assessment


def test_provenance_cannot_be_swapped_after_receipt(people):
    from sampling.tests.test_sample_receipt import place
    from sampling.tests.test_sample_receipt import receive as receipt

    data = configure(people)
    lot = receive(data)
    event = collect(data, lot, "C1", "C2", total=2)
    second = event.sources.get(identifier="C2").sample
    received = receipt(people, second, place(people), quantity=Decimal("2.5"))
    assert people["analyst"].pk in receipts.assessment_authors(received)
    a, b = rows(lot, ["C1", "C2"])
    with pytest.raises(ValidationError, match="received"):
        collect(
            data,
            lot,
            items=[a, replace(b, identifier="C3")],
            total=2,
            sampled_at=event.sampled_at,
            corrects=event,
        )
    assert containers.current_source(second).identifier == "C2"


def test_concurrent_collectors_cannot_record_one_container_twice(people):
    from concurrent.futures import ThreadPoolExecutor

    from django.db import connection

    data = configure(people)
    lot = receive(data)

    def attempt(actor):
        try:
            return collect(
                data, lot, items=[item(lot, actor, identifier="C1")], actor=actor, total=1
            )
        except ValidationError as exc:
            assert "already on a current record" in str(exc)
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(attempt, ["analyst", "dual"]))
    assert results.count(None) == 1
    assert Sample.objects.count() == 1
    assert SampleSource.objects.count() == 1


def test_an_unlinked_sample_cannot_be_added_to_a_marked_lot(people, client):
    from django.urls import reverse
    from django.utils import timezone

    from quality import services as quality

    data = configure(people)
    lot = receive(data)
    client.force_login(people["analyst"])
    direct = reverse("quality:sample_new", args=[lot.pk])
    sampling_path = reverse("sampling:sampling_new", args=[lot.pk])
    assert client.get(direct).url == sampling_path
    detail = client.get(reverse("quality:lot_detail", args=[lot.pk])).content.decode()
    assert sampling_path in detail and direct not in detail
    with pytest.raises(ValidationError, match="individual container samples"):
        quality.add_sample(
            actor=people["analyst"],
            lot=lot,
            reference="SYN-UNLINKED",
            collected_at=timezone.now(),
            reason="No provenance",
        )
    assert not lot.samples.exists()


def test_a_resample_freezes_its_original_source_before_testing_starts(people):
    data = configure(people)
    lot = receive(data)
    original = collect(data, lot, "C1", total=1)
    sample(
        people,
        {"lot": lot},
        purpose="resample",
        resample_of=original.sample,
        containers_total=1,
        containers_sampled=1,
        container_ids="C1",
    )
    (row,) = rows(lot, ["C1"])
    with pytest.raises(ValidationError, match="resampled"):
        collect(
            data,
            lot,
            items=[replace(row, identifier="C2")],
            total=1,
            sampled_at=original.sampled_at,
            corrects=original,
        )
    assert containers.coverage(lot).individuals == {original.sample_id: "C1"}


def test_a_hold_before_collection_cannot_create_an_unlinked_sample(people, client):
    from django.urls import reverse
    from django.utils import timezone

    data = configure(people)
    lot = receive(data)
    actor = people["analyst"]
    client.force_login(actor)
    direct = reverse("quality:sample_new", args=[lot.pk])
    sampling_path = reverse("sampling:sampling_new", args=[lot.pk])
    requirements = reverse("sampling:lot", args=[lot.pk])
    assert client.get(direct).url == sampling_path
    held = services.assign_requirements(
        actor=actor,
        lot=lot,
        material=data["material"],
        stage="incoming",
        scope="not-specified",
        reason="Awaiting scope",
    )
    assert held.status == "hold" and not held.payload
    lot.refresh_from_db()
    before = lot.revision, AuditEvent.objects.count()
    detail = client.get(reverse("quality:lot_detail", args=[lot.pk])).content.decode()
    assert "Applicability hold" in detail
    assert direct not in detail and sampling_path not in detail
    assert client.get(direct).url == requirements
    response = client.post(
        direct,
        {
            "reference": f"{lot.number}-C1",
            "collected_at": timezone.now().isoformat(),
            "reason": "Synthetic sample before resolution",
        },
    )
    assert response.url == requirements
    lot.refresh_from_db()
    assert (lot.revision, AuditEvent.objects.count()) == before
    assert not lot.samples.exists()
    current = services.assign_requirements(
        actor=actor, lot=lot, material=data["material"], stage="incoming", reason="Resolved scope"
    )
    assert current.status == "ready" and client.get(direct).url == sampling_path
    lot.refresh_from_db()
    event = collect(data, lot, "C1", total=1)
    assert event.sample.reference == f"{lot.number}-C1"
    assert containers.coverage(lot).individuals == {event.sample_id: "C1"}


def test_held_first_assignment_blocks_a_direct_sample_under_the_lot_lock(people):
    from django.utils import timezone

    from quality import services as quality

    data = configure(people)
    lot = receive(data, scopes=["not-specified"])
    assert services.current_assignment(lot).status == "hold"
    before = lot.revision, AuditEvent.objects.count()
    with pytest.raises(ValidationError, match="requirements"):
        quality.add_sample(
            actor=people["analyst"],
            lot=lot,
            reference="SYN-UNLINKED",
            collected_at=timezone.now(),
            reason="No collection plan yet",
        )
    lot.refresh_from_db()
    assert not lot.samples.exists()
    assert (lot.revision, AuditEvent.objects.count()) == before


def test_new_hold_keeps_individual_sampling_history_intact(people, client):
    from django.urls import reverse
    from django.utils import timezone

    from quality import services as quality

    data = configure(people)
    lot = receive(data)
    collect(data, lot, "C1", total=1)
    held = services.assign_requirements(
        actor=people["analyst"],
        lot=lot,
        material=data["material"],
        stage="incoming",
        scope="not-specified",
        reason="Additional scope under review",
    )
    assert held.status == "hold"
    client.force_login(people["analyst"])
    direct = reverse("quality:sample_new", args=[lot.pk])
    detail = client.get(reverse("quality:lot_detail", args=[lot.pk])).content.decode()
    assert direct not in detail
    response = client.post(direct, follow=True)
    assert response.redirect_chain[-1][0] == reverse("sampling:lot", args=[lot.pk])
    with pytest.raises(ValidationError, match="individual container samples"):
        quality.add_sample(
            actor=people["analyst"],
            lot=lot,
            reference="SYN-UNLINKED",
            collected_at=timezone.now(),
            reason="No provenance",
        )
    assert lot.samples.count() == 1


def test_receipt_custody_and_aliquots_stay_with_the_individual_sample(people):
    from django.utils import timezone

    from sampling import aliquots
    from sampling.tests.test_sample_receipt import place
    from sampling.tests.test_sample_receipt import receive as receipt

    data = configure(people)
    lot = receive(data)
    event = collect(data, lot, "C1", "C2", total=2)
    second = event.sources.get(identifier="C2").sample
    one = place(people, "SYN-01", "Synthetic booth")
    two = place(people, "SYN-02", "Synthetic store")
    for source in event.sources.select_related("sample"):
        receipt(people, source.sample, one, quantity=source.quantity)
    receipts.move_sample(
        actor=people["analyst"],
        sample=second,
        to_location=two,
        reason="Store the second sample separately",
    )
    assert receipts.current_location(event.sample) == one
    assert receipts.current_location(second) == two
    aliquot = aliquots.take_aliquot(
        actor=people["analyst"],
        sample=second,
        quantity=Decimal("0.25"),
        quantity_unit="g",
        taken_at=timezone.now(),
        purpose="Synthetic comparison",
        container="Small tub",
        location=two,
    )
    assert aliquot.sample == second
    assert aliquots.left(event.sample) == Decimal("2.5")
    assert aliquots.left(second) == Decimal("2.25")


def test_collection_shows_the_reduction_and_never_rounds_entered_counts(people, client):
    from django.urls import reverse

    data = configure(
        people, mixed=True, basis="percent", parameter=Decimal("12.5"), procedure="SYN-METHOD"
    )
    lot = receive(data)
    client.force_login(people["analyst"])
    text = client.get(reverse("sampling:sampling_new", args=[lot.pk])).content.decode()
    assert "12.5 %" in text and "SYN-METHOD" in text
    for invalid in (True, Decimal("1.5")):
        for key in ("containers_total", "containers_sampled"):
            with pytest.raises(ValidationError):
                sample(
                    people,
                    {"lot": lot},
                    purpose="lot",
                    **({"containers_total": 2, "containers_sampled": 1} | {key: invalid}),
                )
    assert not lot.samples.exists()


@pytest.mark.parametrize(
    "action", ["direct", "ordinary", "individual", "correction", "lot correction"]
)
def test_collection_rechecks_the_analyst_after_an_account_change(people, action):
    """The collector sees the old role, then waits at the account lock until removal commits."""
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from django.db import connection
    from django.utils import timezone

    from quality import services as quality
    from tests.receipts import on_site_receipt

    data = configure(people, mixed=action in {"ordinary", "lot correction"})
    lot = receive(data)
    actor = people["analyst"]
    if action == "correction":
        original = collect(data, lot, "C1", total=1)
    if action == "lot correction":
        original = sample(people, {"lot": lot}, purpose="lot", containers_total=4)
        lot.refresh_from_db()
    if action == "direct":
        lot = quality.receive_lot(
            actor=actor,
            number="SYN-PLAIN",
            receipt=on_site_receipt(),
            material=lot.material,
            rules=data["rules"],
            reason="Synthetic receipt",
        )
    before = (
        lot.revision,
        Sample.objects.count(),
        SamplingRecord.objects.count(),
        AuditEvent.objects.count(),
    )
    locking = Event()

    def waiting(execute, sql, params, many, context):
        if ("FOR NO KEY UPDATE" in sql and actor._meta.db_table in sql) or (
            "FOR UPDATE" in sql and lot._meta.db_table in sql
        ):
            locking.set()
        return execute(sql, params, many, context)

    def attempt():
        try:
            with connection.execute_wrapper(waiting):
                if action == "direct":
                    return quality.add_sample(
                        actor=actor,
                        lot=lot,
                        reference="SYN-PLAIN-SAMPLE",
                        collected_at=timezone.now(),
                        reason="Synthetic lot",
                    )
                if action == "ordinary":
                    return sample(people, {"lot": lot}, purpose="lot", containers_total=4)
                if action == "lot correction":
                    return services.correct_sampling(
                        actor=actor,
                        record=original,
                        sampled_at=original.sampled_at,
                        containers_total=original.containers_total,
                        containers_sampled=original.containers_sampled,
                        container_ids=original.container_ids,
                        quantity=original.quantity,
                        quantity_unit=original.quantity_unit,
                        location="Revised synthetic booth",
                        reason="Corrected the location",
                    )
                if action == "correction":
                    return collect(
                        data, lot, "C1", total=1, corrects=original, sampled_at=original.sampled_at
                    )
                return collect(data, lot, "C1", total=1)
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=1) as pool:
        with transaction.atomic():
            type(actor).objects.select_for_update().get(pk=actor.pk)
            actor.groups.clear()
            result = pool.submit(attempt)
            assert locking.wait(timeout=10)
        with pytest.raises(PermissionDenied):
            result.result(timeout=10)
    lot.refresh_from_db()
    assert before == (
        lot.revision,
        Sample.objects.count(),
        SamplingRecord.objects.count(),
        AuditEvent.objects.count(),
    )
