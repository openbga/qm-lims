"""The SQL form of data authorship (gates.authored_by) agrees with the Python rule it mirrors
(gates.data_author_ids) for every kind of authorship it counts, and the reviewer's queue
(views.reviewable_by, views.awaiting_review_mine, the test list's "to_review" and "review_mine"
choices) follows the rule of the review itself, qualification included. Synthetic data only."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from django.utils import timezone

from analytical import fixtures, holding, plates, rawdata, sample_use, services
from analytical.gates import authored_by, data_author_ids
from analytical.models import AnalyticalTest
from analytical.views import awaiting_review_mine, reviewable_by
from config.integrations import LaboratoryReviewers
from core.services import set_pin
from laboratory import services as laboratory

from .conftest import PASSWORD, PIN, fresh, login, record, review, start, submit

pytestmark = [pytest.mark.django_db(transaction=True), pytest.mark.usefixtures("plain_static")]

DAY = {"hours": 24, "condition": "2-8 °C"}
ASKED = "SYN-IR"  # the method code of the identity test, which asks for qualified reviewers

# Each person generated exactly one kind of the data of a test (see ``world``).
KINDS = {
    "observer": "an observation recorded",
    "submitter": "the test submitted",
    "qc_recorder": "a QC result of the test's batch recorded",
    "uploader": "a raw data file uploaded",
    "plates_in": "plates put in the incubator",
    "plates_out": "plates set aside",
    "starter": "the start of testing recorded",
    "user": "the sample used recorded",
    "withdrawer": "the sample use withdrawn",
}


@pytest.fixture(autouse=True)
def holding_source(settings):
    settings.ANALYTICAL_HOLDING_TIMES = "analytical.fixtures.SyntheticHoldingTimes"
    fixtures.SyntheticHoldingTimes.TIMES = {(ASKED, 1): DAY}
    yield
    fixtures.SyntheticHoldingTimes.TIMES = {}


def member(django_user_model, name, *roles):
    user = django_user_model.objects.create_user(
        name, password=PASSWORD, first_name="Test", last_name=name.capitalize()
    )
    for role in roles:
        user.groups.add(Group.objects.get_or_create(name=role)[0])
    set_pin(actor=user, pin=PIN, password=PASSWORD)
    return user


@pytest.fixture
def crew(people, django_user_model):
    """The shared people, each generator of one kind of data (analyst and reviewer), the
    recorder of the plain observations and an inactive reviewer."""
    found = dict(people)
    for name in (*KINDS, "recorder"):
        found[name] = member(django_user_model, name, "analyst", "reviewer")
    found["inactive"] = member(django_user_model, "inactive", "reviewer")
    found["inactive"].is_active = False
    found["inactive"].save()
    return found


def one_test(crew, make_lot, number, code):
    _, sample = make_lot(number, tests=(code,))
    (test,), holds = services.assign_tests(
        actor=crew["analyst"], sample=sample, reason="Required tests"
    )
    assert holds == []
    return test


VALUES = {"assay": ("100", "100"), "water": ("0.20",), "identity": ("1.00",)}


def results(crew, test, who="recorder", submitter=None):
    record(crew, test, *VALUES[test.test_code], who=who)
    return submit(crew, test, who=submitter or who)


@pytest.fixture
def world(crew, make_lot):
    """One test for each kind of authorship, a reviewed test, a plain submitted test and an
    untouched one."""
    tests = {}
    # 1 and 2: an observation recorded by one person, the test submitted by another.
    tests["observation"] = one_test(crew, make_lot, "SYN-AU-OBS", "water")
    results(crew, tests["observation"], who="observer", submitter="submitter")
    # 3: a QC result of the test's batch (the test itself holds no other data of the person).
    tests["qc"] = one_test(crew, make_lot, "SYN-AU-QC", "assay")
    batch = services.create_batch(
        actor=crew["analyst2"], number="SYN-AU-B1", method_code="SYN-HPLC", reason="Run"
    )
    for code, value in (("blank", "0.01"), ("control", "100.0")):
        services.record_qc(
            actor=crew["qc_recorder"],
            batch=batch,
            check_code=code,
            value=Decimal(value),
            raw_reference=f"RUN-1 {code}",
        )
    services.assign_to_batch(actor=crew["analyst"], test=tests["qc"], batch=batch, reason="Run")
    results(crew, tests["qc"])
    # 4: a raw data file.
    tests["raw"] = one_test(crew, make_lot, "SYN-AU-RAW", "water")
    rawdata.attach_raw_file(
        actor=crew["uploader"],
        test=tests["raw"],
        upload=SimpleUploadedFile("run1.csv", b"a,b\n1,2\n", content_type="text/csv"),
        description="Instrument export",
    )
    results(crew, tests["raw"])
    # 5 and 6: plates put in by one person and set aside by another (no observation).
    tests["plates"] = one_test(crew, make_lot, "SYN-AU-PLATE", "plate_tamc")
    plate_set = start(crew, tests["plates"], who="plates_in")
    plates.set_aside(actor=crew["plates_out"], plate_set=plate_set, reason="Plates dropped")
    # 7: the start of testing recorded.
    tests["start"] = one_test(crew, make_lot, "SYN-AU-START", "identity")
    test = fresh(tests["start"])
    holding.record_start(actor=crew["starter"], test=test, expected_revision=test.revision)
    results(crew, tests["start"])
    # 8 and 9: the quantity of sample used recorded by one person and withdrawn by another,
    # and a second use that stays.
    tests["use"] = one_test(crew, make_lot, "SYN-AU-USE", "water")
    for who, keep in (("user", True), ("withdrawer", False)):
        used = sample_use.record_use(
            actor=crew["user"],
            test=fresh(tests["use"]),
            source="sample",
            quantity=Decimal("1"),
            quantity_unit="units",
            used_at=timezone.now(),
        )
        if not keep:
            sample_use.withdraw_use(actor=crew[who], use=used, reason="Counted twice")
    results(crew, tests["use"])
    # A plain test, submitted by its recorder, and one reviewed by a reviewer who generated
    # nothing: assigning and reviewing are not authorship.
    tests["plain"] = one_test(crew, make_lot, "SYN-AU-PLAIN", "water")
    results(crew, tests["plain"])
    tests["reviewed"] = one_test(crew, make_lot, "SYN-AU-REVIEWED", "water")
    results(crew, tests["reviewed"])
    review(crew, tests["reviewed"], who="reviewer2")
    tests["untouched"] = one_test(crew, make_lot, "SYN-AU-NONE", "water")
    return {key: fresh(test) for key, test in tests.items()}


def authored(person):
    return set(AnalyticalTest.objects.filter(authored_by(person.pk)).values_list("pk", flat=True))


def test_the_sql_filter_agrees_with_the_python_rule_for_every_person(
    django_user_model, crew, world
):
    people = list(django_user_model.objects.all())
    assert len(people) >= len(crew) - 1
    for test in AnalyticalTest.objects.all():
        for person in people:
            found = AnalyticalTest.objects.filter(pk=test.pk).filter(authored_by(person.pk))
            assert found.exists() == (person.pk in data_author_ids(test)), (test, person)


def test_every_kind_of_authorship_makes_its_person_the_author_of_exactly_its_test(crew, world):
    by_kind = {
        "observer": {"observation"},
        "submitter": {"observation"},
        "qc_recorder": {"qc"},
        "uploader": {"raw"},
        "plates_in": {"plates"},
        "plates_out": {"plates"},
        "starter": {"start"},
        "user": {"use"},
        "withdrawer": {"use"},
    }
    assert set(by_kind) == set(KINDS)
    for name, expected in by_kind.items():
        assert authored(crew[name]) == {world[key].pk for key in expected}, KINDS[name]
        for key in expected:
            assert crew[name].pk in data_author_ids(world[key])


def test_assigning_or_reviewing_a_test_is_not_authorship(crew, world):
    # The analyst assigned every test and a reviewer reviewed one: authors of none.
    for name in ("analyst", "reviewer2", "reviewer", "quality", "multi", "inactive"):
        assert authored(crew[name]) == set(), name
        for test in world.values():
            assert crew[name].pk not in data_author_ids(test)
    assert AnalyticalTest.objects.get(pk=world["reviewed"].pk).state == "reviewed"
    assert authored(crew["recorder"]) >= {
        world[key].pk for key in ("qc", "raw", "start", "use", "plain", "reviewed")
    }
    assert world["untouched"].pk not in authored(crew["recorder"])


def eligible(user, test):
    return (
        user.is_active
        and user.groups.filter(name=services.REVIEWER).exists()
        and user.pk not in data_author_ids(test)
        and services.reviewer_refusal(user, test) is None
    )


def check_queues(users):
    submitted = list(AnalyticalTest.objects.filter(state=AnalyticalTest.State.SUBMITTED))
    assert submitted
    for user in users:
        found = set(reviewable_by(user))
        mine = set(awaiting_review_mine(user))
        for test in submitted:
            assert (test in found) == eligible(user, test), (user, test)
            assert (test in mine) == (user.pk in data_author_ids(test)), (user, test)
        assert found <= set(submitted) and mine <= set(submitted)
    return submitted


def test_reviewable_and_mine_follow_the_rule_of_the_review(django_user_model, crew, world):
    users = list(django_user_model.objects.all())
    submitted = check_queues(users)
    assert world["reviewed"] not in submitted and world["untouched"] not in submitted
    # A reviewer who generated nothing gets every submitted test; an author gets all but theirs.
    assert set(reviewable_by(crew["reviewer"])) == set(submitted)
    assert set(reviewable_by(crew["observer"])) == set(submitted) - {world["observation"]}
    assert set(reviewable_by(crew["recorder"])) == {world["observation"]}
    # Without the reviewer role, or an active account, nothing awaits the person.
    for name in ("analyst", "analyst2", "quality", "auditor", "inactive"):
        assert not reviewable_by(crew[name]).exists(), name
    assert set(awaiting_review_mine(crew["submitter"])) == {world["observation"]}
    assert not awaiting_review_mine(crew["reviewer"]).exists()
    # A reviewer who is not active is not offered the tests either.
    assert not reviewable_by(crew["inactive"]).exists()


def test_a_reviewer_not_qualified_for_an_asking_method_gets_the_other_tests(
    monkeypatch, django_user_model, crew, world
):
    monkeypatch.setattr(
        LaboratoryReviewers,
        "asks",
        lambda self, *, method_code, method_revision: method_code == ASKED,
    )
    today = timezone.localdate()
    qualification = laboratory.record_qualification(
        actor=crew["quality2"],
        user=crew["reviewer2"],
        activity=ASKED,
        work="review",
        evidence_ref="SYN-EV-REVIEW",
        valid_from=today - timedelta(days=30),
        valid_until=today + timedelta(days=100),
        reason="Synthetic evidence",
    )
    laboratory.approve_qualification(
        actor=crew["quality"],
        pin=PIN,
        qualification=qualification,
        expected_revision=qualification.revision,
        reason="Synthetic approval",
    )
    asking = world["start"]
    others = set(AnalyticalTest.objects.filter(state="submitted")) - {asking}
    assert asking.state == "submitted" and others
    assert services.reviewer_refusal(crew["reviewer"], asking)
    assert services.reviewer_refusal(crew["reviewer2"], asking) is None
    unqualified = set(reviewable_by(crew["reviewer"]))
    qualified = set(reviewable_by(crew["reviewer2"]))
    assert asking not in unqualified and unqualified == others
    assert qualified == others | {asking}
    # The author of the asking test is excluded though qualified.
    check_queues(django_user_model.objects.all())
    # A test that is awaiting the person's review is still theirs to see as authored.
    assert asking in set(awaiting_review_mine(crew["starter"]))


def rows(client, user, state):
    login(client, user)
    response = client.get(reverse("analytical:test_list"), {"state": state})
    assert response.status_code == 200
    page = response.context["page_obj"]
    return page.paginator.count, {row.pk for row in page.object_list}


def test_the_test_list_shows_what_the_queue_functions_return(client, crew, world):
    for name in ("reviewer", "observer", "recorder", "submitter", "multi"):
        user = crew[name]
        assert rows(client, user, "to_review") == (
            reviewable_by(user).count(),
            {t.pk for t in reviewable_by(user)},
        ), name
        assert rows(client, user, "review_mine") == (
            awaiting_review_mine(user).count(),
            {t.pk for t in awaiting_review_mine(user)},
        ), name
    assert rows(client, crew["reviewer"], "to_review")[0] == 6
    assert rows(client, crew["submitter"], "review_mine")[0] == 1


def test_a_refused_method_version_is_left_out_by_its_code_and_its_revision(monkeypatch):
    """The reviewer check answers per method version: the filter of a refused version names
    both its code and its revision, so a later version of the same method is not left out with
    it."""
    from analytical import views

    class Refusing:
        def check(self, *, actor, method_code, method_revision):
            return None, "No approved, current qualification to review this method."

    monkeypatch.setattr(views, "reviewers", Refusing)
    versions = [("SYN-IR", 1), ("SYN-IR", 2)]

    class Versions:
        def order_by(self):
            return self

        def values_list(self, *fields):
            assert fields == ("requirement__method__code", "requirement__method__revision")
            return self

        def distinct(self):
            return versions

    barred = str(views._unqualified(None, Versions()))
    for code, revision in versions:
        assert f"('requirement__method__code', '{code}')" in barred
        assert f"('requirement__method__revision', {revision})" in barred
