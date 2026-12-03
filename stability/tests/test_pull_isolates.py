"""Isolates of a stability pull's tests: recorded, identified and reviewed while the pull awaits
acceptance, waited for by the acceptance, a missed pull and the study's closure, frozen with the
acceptance, and guarded by the database, on PostgreSQL (synthetic data only)."""

from contextlib import contextmanager
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from analytical import isolates
from analytical import services as analytical
from analytical.models import AnalyticalTest, Isolate
from core.models import AuditEvent, ElectronicSignature
from stability import evidence, services
from stability.models import Pull, Study

from .helpers import PIN, accept, assign, pulled, review, specified_study

pytestmark = pytest.mark.django_db(transaction=True)

LINES = {
    "tamc": {
        "result_type": "count",
        "unit": "CFU/g",
        "lower_limit": None,
        "upper_limit": Decimal("100"),
        "reporting_decimals": None,
    },
    "pathogen": {
        "result_type": "qualitative",
        "unit": "",
        "lower_limit": None,
        "upper_limit": None,
        "reporting_decimals": None,
        "expected_result": "absent",
        "expected_text": "Absent in 10 g",
    },
}
SPECIES = {
    "level": "species",
    "genus": "Bacillus",
    "species": "subtilis",
    "gram": "positive",
    "form": "spore_rods",
    "method": "maldi",
    "system": "Synthetic mass spectrometer, library v1",
    "confidence": "2.30",
    "contract_laboratory": None,
    "report_reference": "",
    "note": "",
}


@pytest.fixture
def pull(people):
    """A pull of a study whose time point tests a count in CFU and a test for the absence of a
    microorganism, with both tests assigned."""
    study, _ = specified_study(people, codes=("tamc", "pathogen"), lines=LINES)
    item = pulled(people, study)
    tests = {test.test_code: test for test in assign(people, item)}
    assert set(tests) == {"tamc", "pathogen"}
    item.tests_by_code = tests
    return item


def fresh(item):
    return type(item).objects.get(pk=item.pk)


def count(people, test, value):
    analytical.record_observation(
        actor=people["analyst2"], test=test, value=Decimal(value), raw_reference="NB-STB-M p1"
    )
    return fresh(test)


def absent(people, test):
    analytical.record_observation(
        actor=people["analyst2"],
        test=test,
        outcome="absent",
        observed_text="Synthetic: no characteristic colonies",
        raw_reference="NB-STB-M p2",
    )
    return fresh(test)


def submit_and_review(people, test):
    test = fresh(test)
    analytical.submit_test(
        actor=people["analyst2"], test=test, expected_revision=test.revision, reason="Complete"
    )
    return review(people, test)


def pick(people, test, who="analyst"):
    return isolates.record_isolate(
        actor=people[who], test=fresh(test), colony="Synthetic: small yellow colony, 1:10"
    )


def identify(people, isolate, who="analyst", **values):
    isolate = fresh(isolate)
    return isolates.record_identification(
        actor=people[who],
        isolate=isolate,
        expected_revision=isolate.revision,
        **{**SPECIES, "identified_on": timezone.localdate(), **values},
    )


def sign(people, identification, who="reviewer"):
    identification = fresh(identification)
    return isolates.review_identification(
        actor=people[who],
        pin=PIN,
        identification=identification,
        expected_revision=identification.revision,
        reason="Synthetic identification review",
    )


def completed(people, pull):
    """Both tests recorded, submitted and reviewed: a count of 12 CFU/g and absent."""
    tamc = count(people, pull.tests_by_code["tamc"], "12")
    absent(people, pull.tests_by_code["pathogen"])
    submit_and_review(people, tamc)
    submit_and_review(people, pull.tests_by_code["pathogen"])
    return tamc


@contextmanager
def unguarded(table, trigger):
    """The database guard ``trigger`` off, to put a record where the services never would."""
    with connection.cursor() as cursor:
        cursor.execute(f"ALTER TABLE {table} DISABLE TRIGGER {trigger}")
        try:
            yield
        finally:
            cursor.execute(f"ALTER TABLE {table} ENABLE TRIGGER {trigger}")


def guarded(sql, params=(), match=None):
    with pytest.raises(DatabaseError, match=match):
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(sql, params)


def test_an_isolate_of_a_pull_test_is_recorded_identified_and_reviewed(people, pull):
    tamc, pathogen = pull.tests_by_code["tamc"], pull.tests_by_code["pathogen"]
    assert isolates.takes_isolates(tamc) and isolates.takes_isolates(pathogen)
    assert "no replicate that shows colonies" in isolates.isolate_refusal(fresh(tamc))
    # A test for the absence of a microorganism takes isolates before its result.
    suspect = pick(people, pathogen)
    tamc = count(people, tamc, "12")
    revision = fresh(pull).revision
    isolate = pick(people, tamc)
    assert fresh(pull).revision == revision + 1  # an acceptance opened before is stale
    event = AuditEvent.objects.get(action="lot_isolate.recorded", object_id=str(isolate.pk))
    assert event.after["test"]["stability_pull"]["study"] == pull.study.identifier
    assert event.after["test"]["stability_pull"]["pulled_on"] == pull.pulled_on.isoformat()
    assert "lot" not in event.after["test"] and event.after["replicates"] == [
        {"replicate": 1, "value": "12"}
    ]
    # Not before the day the pull was pulled.
    with pytest.raises(ValidationError, match="before"):
        identify(people, isolate, identified_on=pull.pulled_on - timedelta(days=1))
    identification = identify(people, isolate)
    assert fresh(pull).revision == revision + 2
    # Whoever recorded the isolate or its identification never reviews it.
    assert isolates.review_denial(people["analyst"], fresh(isolate), identification)
    reviewed = sign(people, identification)
    assert reviewed.state == "reviewed" and fresh(pull).revision == revision + 3
    assert reviewed.content["isolate"]["test"]["stability_pull"]["id"] == pull.pk
    signature = ElectronicSignature.objects.get(
        object_type="analytical.isolateidentification", object_id=str(reviewed.pk)
    )
    assert signature.meaning == "reviewed" and signature.signer == people["reviewer"]
    assert {i.identifier for i in isolates.isolates_of(test__pull_id=pull.pk)} == {
        suspect.identifier,
        isolate.identifier,
    }


def test_the_acceptance_waits_for_reviewed_identifications_and_freezes_them(people, pull):
    tamc = completed(people, pull)
    isolate = pick(people, tamc)
    blockers, _, outcome = evidence.pull_results(fresh(pull))
    assert outcome == "" and any(f"{isolate.identifier} from" in b for b in blockers)
    assert any("awaits identification" in b for b in blockers)
    with pytest.raises(ValidationError, match="awaits identification"):
        accept(people, pull)
    identification = identify(people, isolate)
    with pytest.raises(ValidationError, match="awaits independent review"):
        accept(people, pull)
    # A page opened before the review is refused once it is signed.
    opened = fresh(pull).revision
    sign(people, identification)
    with pytest.raises(ValidationError, match="Record changed"):
        services.accept_pull(
            actor=people["reviewer"],
            pin=PIN,
            pull=fresh(pull),
            expected_revision=opened,
            reason="Stale page",
        )
    accepted = accept(people, pull)
    assert accepted.state == Pull.State.ACCEPTED and accepted.outcome == "conforms"
    (frozen,) = accepted.result_evidence["isolates"]
    assert frozen["identifier"] == isolate.identifier and frozen["reviewed"] is True
    assert frozen["identification"]["genus"] == "Bacillus"
    assert people["analyst"].pk in accepted.result_evidence["author_ids"]
    # Accepted: its isolates and identifications no longer change.
    with pytest.raises(ValidationError, match="accepted"):
        pick(people, tamc)
    with pytest.raises(ValidationError, match="accepted"):
        identify(people, isolate, reason="Synthetic: sequenced", species="cereus")


def test_a_pull_without_isolates_keeps_the_shape_of_its_evidence(people, pull):
    completed(people, pull)
    accepted = accept(people, pull)
    assert "isolates" not in accepted.result_evidence


def test_whoever_recorded_an_isolate_or_identification_does_not_accept(people, pull):
    tamc = completed(people, pull)
    people["reviewer2"].groups.add(*people["analyst"].groups.all())
    isolate = pick(people, tamc, who="reviewer2")
    assert people["reviewer2"].pk in services.pull_author_ids(fresh(pull))
    identification = identify(people, isolate)
    sign(people, identification)
    with pytest.raises(PermissionDenied, match="recorded an isolate"):
        accept(people, pull, reviewer="reviewer2")
    # The identification's recorder too.
    assert people["analyst"].pk in services.pull_author_ids(fresh(pull))
    assert accept(people, pull).state == Pull.State.ACCEPTED


def test_pending_isolates_keep_the_pull_open_and_the_study_from_closing(people, pull):
    tamc = completed(people, pull)
    isolate = pick(people, tamc)
    study = fresh(pull.study)
    assert any(isolate.identifier in r for r in evidence.testing_in_progress(study))
    with pytest.raises(ValidationError, match="awaits identification"):
        services.mark_pull_missed(actor=people["analyst"], pull=fresh(pull), reason="Synthetic")
    with pytest.raises(ValidationError, match="awaits identification"):
        services.close_study(
            actor=people["quality"],
            pin=PIN,
            study=study,
            expected_revision=study.revision,
            outcome=Study.State.TERMINATED,
            reason="Synthetic",
        )
    assert fresh(pull).state == Pull.State.PULLED and fresh(study).state == Study.State.ACTIVE


def test_a_closed_study_or_missed_pull_takes_no_isolate(people, pull):
    tamc = count(people, pull.tests_by_code["tamc"], "12")
    Pull.objects.filter(pk=pull.pk).update(state=Pull.State.MISSED, missed_reason="Synthetic")
    with pytest.raises(ValidationError, match="missed"):
        pick(people, tamc)
    assert not Isolate.objects.exists()


def test_the_database_guards_the_isolates_of_a_pull(people, pull):
    tamc = completed(people, pull)
    isolate = pick(people, tamc)
    guarded(
        "UPDATE stability_pull SET state = 'accepted' WHERE id = %s",
        [pull.pk],
        "accepted or missed only once the isolates",
    )
    guarded(
        "UPDATE stability_study SET state = 'terminated' WHERE id = %s",
        [pull.study_id],
        "study closes only once the isolates",
    )
    sign(people, identify(people, isolate))
    accept(people, pull)
    guarded(
        "INSERT INTO analytical_isolate (test_id, colony, recorded_by_id, recorded_at, revision) "
        "VALUES (%s, 'x', %s, now(), 1)",
        [tamc.pk, people["analyst"].pk],
        "awaits acceptance in an active study",
    )
    guarded(
        "INSERT INTO analytical_isolateidentification (isolate_id, level, genus, species, gram, "
        "form, method, system, confidence, identified_on, report_reference, note, reason, "
        "recorded_by_id, recorded_at, state, revision, content_hash) VALUES (%s, 'genus', "
        "'Bacillus', '', '', '', 'maldi', '', NULL, now()::date, '', '', 'x', %s, now(), "
        "'awaiting_review', 1, '')",
        [isolate.pk, people["analyst"].pk],
        "awaits acceptance in an active study",
    )


def test_study_results_read_the_isolates_of_every_pull_at_once(people, pull):
    tamc = completed(people, pull)
    isolate = pick(people, tamc)
    blockers, _, outcome = evidence.study_results([fresh(pull)])[pull.pk]
    assert outcome == "" and any(isolate.identifier in b for b in blockers)
    assert AnalyticalTest.objects.filter(pull=pull).count() == 2


# Pages ----------------------------------------------------------------------------------------


@pytest.fixture
def plain_static(settings):
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


def login(client, user):
    from analytical.tests.conftest import login as signed_in

    return signed_in(client, user)


def test_the_pages_name_the_pull_and_wait_for_its_isolates(client, people, pull, plain_static):
    from django.urls import reverse

    tamc = completed(people, pull)
    login(client, people["analyst"])
    test_page = client.get(reverse("analytical:test_detail", args=[tamc.pk]))
    assert test_page.status_code == 200 and "Record isolate" in test_page.text
    assert "The pull is not accepted until every isolate" in test_page.text
    new = reverse("analytical:isolate_new", args=[tamc.pk])
    form = client.get(new)
    label = f"{pull.study.identifier}-P{pull.pk}"
    assert form.status_code == 200 and label in form.text and "Stability pull" in form.text
    response = client.post(new, {"colony": "Synthetic: small yellow colony, 1:10"})
    isolate = Isolate.objects.get(test=tamc)
    assert response.status_code == 302
    record = client.get(response.url)
    assert record.status_code == 200 and f"Isolate {isolate.identifier} · {label}" in record.text
    assert "The pull is not accepted until then." in record.text
    assert reverse("stability:pull_detail", args=[pull.pk]) in record.text
    # The pull's page lists it; acceptance names it and waits.
    pull_page = client.get(reverse("stability:pull_detail", args=[pull.pk]))
    assert pull_page.status_code == 200 and isolate.identifier in pull_page.text
    assert "accepted only once every isolate has a reviewed identification" in pull_page.text
    assert "awaits identification" in pull_page.text
    listed = client.get(reverse("analytical:isolate_list") + "?tested_for=stability")
    assert listed.status_code == 200 and isolate.identifier in listed.text
    assert label in listed.text and pull.study.lot.number in listed.text
    assert (
        isolate.identifier
        not in client.get(reverse("analytical:isolate_list") + "?tested_for=lot").text
    )
    sign(people, identify(people, isolate))
    login(client, people["reviewer"])
    accept_page = client.get(reverse("stability:pull_accept", args=[pull.pk]))
    assert accept_page.status_code == 200
    assert f"{isolate.identifier} Bacillus subtilis" in accept_page.text
    accept(people, pull)
    record = client.get(reverse("analytical:isolate_detail", args=[isolate.pk]))
    assert "Pull accepted" in record.text and "Record identification" not in record.text
    # The flora counts it on the day the pull was pulled.
    flora = client.get(
        reverse("trending:flora_organism", args=["species:bacillus:subtilis"])
        + f"?start={pull.pulled_on.isoformat()}&end={timezone.localdate().isoformat()}"
    )
    assert flora.status_code == 200 and isolate.identifier in flora.text
    assert "Stability pull" in flora.text


def test_an_isolate_recorder_is_refused_acceptance_on_the_page(client, people, pull, plain_static):
    from django.urls import reverse

    tamc = completed(people, pull)
    people["reviewer2"].groups.add(*people["analyst"].groups.all())
    pick(people, tamc, who="reviewer2")
    login(client, people["reviewer2"])
    page = client.get(reverse("stability:pull_accept", args=[pull.pk]))
    assert "recorded an isolate for this pull" in page.text


def test_a_closed_study_refuses_every_change_to_its_isolates(people, pull):
    tamc = completed(people, pull)
    isolate = pick(people, tamc)
    identification = identify(people, isolate)
    # Closed by a direct write: the services and the guard refuse to close with one pending.
    with unguarded("stability_study", "analytical_study_isolates_guard"):
        Study.objects.filter(pk=pull.study_id).update(state=Study.State.TERMINATED)
    with pytest.raises(ValidationError, match="closed"):
        pick(people, tamc)
    with pytest.raises(ValidationError, match="closed"):
        identify(people, isolate, reason="Synthetic: sequenced", species="cereus")
    with pytest.raises(ValidationError, match="closed"):
        sign(people, identification)
    assert fresh(identification).state == "awaiting_review"


def test_an_accepted_pull_refuses_the_review_of_an_identification(people, pull):
    tamc = completed(people, pull)
    isolate = pick(people, tamc)
    first = identify(people, isolate)
    sign(people, first)
    replacement = identify(people, isolate, reason="Synthetic: sequenced", species="cereus")
    # The replacement awaits review: the pull waits too; accepted directly, it refuses review.
    with pytest.raises(ValidationError, match="awaits independent review"):
        accept(people, pull)
    with unguarded("stability_pull", "analytical_pull_isolates_guard"):
        Pull.objects.filter(pk=pull.pk).update(state=Pull.State.ACCEPTED)
    with pytest.raises(ValidationError, match="accepted"):
        sign(people, replacement)


def test_a_pull_linked_to_a_lot_sample_waits_for_that_sample_s_isolates(people):
    from django.contrib.auth.models import Group

    from analytical.models import AnalyticalTest
    from core.models import RuleSet
    from quality.services import add_sample
    from stability.tests.helpers import started_study

    rules = RuleSet.objects.create(
        code="syn-linked-pathogen",
        segment="chemical",
        author=people["quality"],
        status="approved",
        effective_from=timezone.now() - timedelta(days=1),
        effective_until=timezone.now() + timedelta(days=365),
        policy={
            "required_tests": ["pathogen"],
            "review_meaning": "reviewed",
            "disposition_meaning": "approved",
        },
    )
    from quality.services import receive_lot
    from tests.receipts import on_site_receipt

    lot = receive_lot(
        actor=people["analyst"],
        number="SYN-STB-LINKED",
        material="Synthetic powder",
        rules=rules,
        reason="Synthetic receipt",
        receipt=on_site_receipt(),
    )
    study = started_study(people, lot=lot, identifier="STB-LINKED")
    item = pulled(people, study)
    sample = add_sample(
        actor=people["analyst"],
        lot=lot,
        reference="STB-LINKED-S1",
        collected_at=timezone.now(),
        reason="Synthetic sample",
    )
    (test,), holds = analytical.assign_tests(
        actor=people["analyst"], sample=sample, reason="Required tests"
    )
    assert holds == [] and test.test_code == "pathogen"
    people["reviewer2"].groups.add(Group.objects.get(name="analyst"))
    isolate = pick(people, test, who="reviewer2")
    services.attach_pull_evidence(
        actor=people["analyst2"],
        pull=fresh(item),
        reason="Linked",
        sample_reference=sample.reference,
    )
    blockers, _ = evidence.sample_evidence(sample, ["pathogen"])
    assert any(f"{isolate.identifier} from" in b and "awaits identification" in b for b in blockers)
    assert people["reviewer2"].pk in services.pull_author_ids(fresh(item))
    guarded(
        "UPDATE stability_pull SET state = 'accepted' WHERE id = %s",
        [item.pk],
        "accepted or missed only once the isolates",
    )
    assert AnalyticalTest.objects.filter(pull=item).count() == 0


def test_the_isolate_list_filters_by_the_lot_state_and_finds_the_pull(
    client, people, pull, plain_static
):
    from django.urls import reverse

    from quality.models import Lot

    tamc = completed(people, pull)
    isolate = pick(people, tamc)
    Lot.objects.filter(pk=pull.study.lot_id).update(state="released")
    login(client, people["analyst"])
    listed = client.get(reverse("analytical:isolate_list") + "?lot_state=released")
    assert isolate.identifier in listed.text
    assert (
        isolate.identifier
        not in client.get(reverse("analytical:isolate_list") + "?lot_state=quarantine").text
    )
    label = f"{pull.study.identifier}-P{pull.pk}"
    assert isolate.identifier in client.get(reverse("analytical:isolate_list") + f"?q={label}").text
    blockers, _, _ = evidence.pull_results(fresh(pull))
    assert any(f"of pull {label}" in b for b in blockers)


def test_the_flora_finds_a_pull_isolate_on_its_local_day(people, pull, settings):
    from django.utils import timezone as tz

    from trending import flora

    tamc = completed(people, pull)
    sign(people, identify(people, pick(people, tamc)))
    day = pull.pulled_on
    # The pull's day is a local day: west of UTC its naive UTC midnight is the day before.
    settings.TIME_ZONE = "America/Los_Angeles"
    tz.deactivate()
    found = flora.summarize(flora.Filters(), day, day).rows
    assert [row.lots for row in found] == [1]
    for other in (day - timedelta(days=1), day + timedelta(days=1)):
        assert flora.summarize(flora.Filters(), other, other).rows == []
