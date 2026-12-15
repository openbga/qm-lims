"""A marked lot needs independent container tests plus its ordinary requirements."""

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from analytical import services as testing
from analytical.models import AnalyticalTest
from sampling.tests.container_cases import assign, collect, configure, item, receive, version

pytestmark = pytest.mark.django_db(transaction=True)


def test_assigns_only_missing_lines_for_each_container_and_one_ordinary_test(people):
    data = configure(people, mixed=True)
    lot = receive(data)
    first = collect(
        data, lot, "C1", "C2", total=3, extra=[item(lot, "LOT")], deviation="Remaining one follows"
    )
    tests, holds = assign(data, lot)
    assert not holds and len(tests) == 2
    assert {test.test_code for test in tests} == {"identity"}
    assert {test.sample_id for test in tests} == set(
        first.sources.filter(kind="container").values_list("sample_id", flat=True)
    )
    assert all(test.spec.per_container for test in tests)
    assert assign(data, lot) == ([], [])
    assert testing.assign_tests(
        actor=people["analyst"], sample=first.sample, reason="First sample"
    ) == ([], [])
    separate = first.sources.get(kind="lot")
    (finish,), holds = testing.assign_tests(
        actor=people["analyst"], sample=separate.sample, reason="Ordinary sample"
    )
    assert not holds and finish.test_code == "finish"
    new = collect(data, lot, "C3", total=3)
    (third,), holds = assign(data, lot)
    assert not holds and third.sample == new.sample and third.test_code == "identity"
    assert AnalyticalTest.objects.count() == 4


def test_second_specification_marks_a_different_line(people):
    data = configure(people)
    version(data, scope="overlay", code="drawing", name="Drawing")
    lot = receive(data, scopes=["general", "overlay"])
    collect(data, lot, "C1", "C2", total=2)
    tests, holds = assign(data, lot)
    assert not holds
    assert sorted(t.test_code for t in tests) == ["drawing", "drawing", "identity", "identity"]


def test_assignment_rechecks_role_revision_and_receipt(people, client):
    from sampling.tests.test_sample_receipt import deviating, place

    data = configure(people)
    lot = receive(data)
    record = collect(data, lot, "C1", "C2", total=2)
    page = reverse("analytical:lot_testing", args=[lot.pk])
    request = {"reason": "Assign", "assign": "containers", "expected_revision": lot.revision}
    for role in ["reviewer", "author", "auditor", "admin"]:
        client.force_login(people[role])
        assert client.post(page, request).status_code == 403
        with pytest.raises(PermissionDenied):
            assign(data, lot, actor=role)
    deviating(people, record.sample, place(people))
    with pytest.raises(ValidationError, match="changed"):
        assign(data, lot)
    lot.refresh_from_db()
    client.force_login(people["analyst"])
    res = client.post(page, {**request, "expected_revision": lot.revision}, follow=True)
    assert res.status_code == 200 and "awaits quality" in res.content.decode()
    assert AnalyticalTest.objects.get().sample == record.sources.get(identifier="C2").sample


@pytest.mark.parametrize("action", ["containers", "lot"])
def test_assignment_rechecks_the_analyst_after_waiting_for_the_account(people, action):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Event

    from django.db import connection, transaction

    from core.models import AuditEvent

    data = configure(people, mixed=True)
    lot = receive(data)
    record = collect(data, lot, "C1", "C2", total=2, extra=[item(lot, "LOT")])
    sample = record.sources.get(kind="lot").sample
    actor = people["analyst"]
    before = lot.revision, AuditEvent.objects.count()
    waiting = Event()

    def observe_lock(execute, sql, params, many, context):
        if "FOR NO KEY UPDATE" in sql and actor._meta.db_table in sql:
            waiting.set()
        return execute(sql, params, many, context)

    def attempt():
        try:
            with connection.execute_wrapper(observe_lock):
                if action == "containers":
                    return assign(data, lot)
                return testing.assign_tests(actor=actor, sample=sample, reason="Lot test")
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=1) as pool:
        # The initial role check sees the previous membership until this change commits.
        with transaction.atomic():
            type(actor).objects.select_for_update().get(pk=actor.pk)
            actor.groups.clear()
            result = pool.submit(attempt)
            assert waiting.wait(timeout=10)
        with pytest.raises(PermissionDenied, match="role"):
            result.result(timeout=10)

    lot.refresh_from_db()
    assert not AnalyticalTest.objects.filter(lot=lot).exists()
    assert (lot.revision, AuditEvent.objects.count()) == before


def test_two_simultaneous_assignments_create_only_one_test_per_sample(people):
    from concurrent.futures import ThreadPoolExecutor

    from django.db import connection

    data = configure(people)
    lot = receive(data)
    collect(data, lot, "C1", "C2", "C3", total=3)
    revision = lot.revision

    def attempt(actor):
        try:
            return len(assign(data, lot, actor=actor, expected_revision=revision)[0])
        except ValidationError as exc:
            assert "changed" in str(exc)
            return 0
        finally:
            connection.close()

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(attempt, ["analyst", "dual"])) == [0, 3]
    assert AnalyticalTest.objects.count() == 3


def test_a_later_lot_sample_may_answer_only_unmarked_tests(people, client):
    from django.utils import timezone

    from sampling import containers, services

    data = configure(people, mixed=True)
    lot = receive(data)
    collect(data, lot, "C1", "C2", total=2)
    client.force_login(people["analyst"])
    url = reverse("sampling:sampling_new", args=[lot.pk]) + "?lot_sample=1"
    form = client.get(url).content.decode()
    assert "Separate lot sample for unmarked tests" in form and "expected_assignment" in form
    assignment = services.current_assignment(lot)
    post = {
        "purpose": "lot",
        "reference": "SYN-LATE-ORDINARY",
        "containers_total": 2,
        "containers_sampled": 2,
        "container_ids": "C1, C2",
        "sampled_at": timezone.now().strftime("%Y-%m-%dT%H:%M"),
        "location": "Synthetic booth",
        "quantity": "2.5",
        "quantity_unit": "g",
        "expected_assignment": assignment.pk,
        "reason": "Ordinary lot evidence",
    }
    assert client.post(url, {**post, "expected_assignment": assignment.pk + 1}).status_code == 422
    assert client.post(url, post).status_code == 302
    extra = lot.samples.get(reference="SYN-LATE-ORDINARY")
    coverage = containers.coverage(lot)
    assert coverage.lot_samples == {extra.pk}
    assert list(coverage.individuals.values()) == ["C1", "C2"]
    (test,), _ = testing.assign_tests(
        actor=people["analyst"], sample=extra, reason="Original finish test"
    )
    assert test.test_code == "finish"
    assert lot.samples.count() == 3


def test_an_additional_lot_sample_is_never_an_individual(people):
    from sampling.tests.test_services import sample

    lot = receive(configure(people))
    with pytest.raises(ValidationError, match="unmarked test"):
        sample(people, {"lot": lot}, purpose="lot")
    assert not lot.samples.exists()


def test_pending_assignment_reports_the_hold_instead_of_missing_container_samples(people, client):
    from sampling import services

    data = configure(people)
    lot = receive(data)
    collect(data, lot, "C1", total=1)
    expected = lot.revision
    held = services.assign_requirements(
        actor=people["analyst"],
        lot=lot,
        material=data["material"],
        stage="incoming",
        scope="unavailable",
        reason="Recheck the market before assigning tests",
    )
    lot.refresh_from_db()
    assert held.status == "hold" and held.hold_reasons
    with pytest.raises(ValidationError, match="changed"):
        assign(data, lot, expected_revision=expected)
    before = lot.revision
    assert assign(data, lot) == ([], held.hold_reasons)
    client.force_login(people["analyst"])
    target = reverse("analytical:lot_testing", args=[lot.pk])
    result = client.post(
        target,
        {"expected_revision": before, "reason": "Check once more", "assign": "containers"},
        follow=True,
    )
    errors = [str(m) for m in result.context["messages"]]
    assert errors == [f"Held: {reason}" for reason in held.hold_reasons]
    assert b"Assign required tests" not in result.content
    assert b"Assign container tests" not in result.content
    lot.refresh_from_db()
    assert lot.revision == before and not AnalyticalTest.objects.filter(lot=lot).exists()


def test_testing_headings_keep_the_lot_sample_and_container_identifiers_separate(people, client):
    data = configure(people)
    lot = receive(data, number="SYN-Resin-and-filler-A-2026-12-14")
    container = "TrayB-" + "0123456789" * 3
    sample = collect(data, lot, container, total=1).sample
    client.force_login(people["reviewer"])
    response = client.get(reverse("analytical:lot_testing", args=[lot.pk]))
    assert response.status_code == 200
    html = response.content.decode()
    for identifier in (lot.number, sample.reference, container):
        assert f'<span class="vr-id text-wrap text-break">{identifier}</span>' in html
