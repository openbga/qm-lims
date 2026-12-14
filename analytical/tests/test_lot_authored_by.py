"""The SQL form of a lot's analytical authors (gates.lot_authored_by, read by the quality
dashboard's lots awaiting a decision) names the same people as gates.lot_author_ids, which the
disposition reads: the data of its tests, the openers and authors of entries of its
investigations, and the recorders of isolates and their identifications (synthetic data)."""

from decimal import Decimal

import pytest
from django.contrib.auth import get_user_model

from analytical import gates, services
from core.services import set_pin
from quality.models import Lot
from sampling import services as sampling

from .conftest import PASSWORD, PIN, record, review, submit
from .test_isolate_review_filter import CODES, identify, pick

pytestmark = pytest.mark.django_db(transaction=True)


def assert_agree():
    lots = list(Lot.objects.all())
    assert lots
    for user in get_user_model().objects.all():
        found = set(Lot.objects.filter(gates.lot_authored_by(user.pk)).values_list("pk", flat=True))
        expected = {lot.pk for lot in lots if user.pk in gates.lot_author_ids(lot)}
        assert found == expected, user.get_username()


def test_the_sql_authors_of_a_lot_are_the_disposition_s(people, make_lot, plain_static):
    # An out-of-specification result opens an investigation; another person adds an entry.
    _, sample = make_lot("SYN-AUTH-OOS", tests=("assay", "identity"))
    created, holds = services.assign_tests(
        actor=people["analyst"], sample=sample, reason="Required tests"
    )
    assert holds == []
    tests = {test.test_code: test for test in created}
    failing = record(people, tests["identity"], "1.30")
    _, investigation = submit(people, failing)
    review(people, failing)
    services.add_entry(
        actor=people["quality2"],
        investigation=investigation,
        kind="assessment",
        text="Synthetic: no laboratory error found",
    )
    # An isolate picked by one analyst and identified by another person.
    _, micro = make_lot("SYN-AUTH-ISO", tests=CODES)
    created, holds = services.assign_tests(
        actor=people["analyst"], sample=micro, reason="Required tests"
    )
    assert holds == []
    pathogen = next(test for test in created if test.test_code == "pathogen")
    identify(people, pick(people, pathogen, who="analyst2"), who="multi")
    make_lot("SYN-AUTH-NONE")  # a lot nobody tested yet
    assert people["quality2"].pk in gates.lot_author_ids(investigation.lot)
    assert people["multi"].pk in gates.lot_author_ids(pathogen.lot)
    assert_agree()


# Each person is an author of their lot through this one source alone (issue #150).
ANALYTICAL_SOURCES = {
    "observer": "analyst",  # recorded an observation of a test of the lot, submitted nothing
    "opener": "analyst",  # opened an investigation of the lot, recorded no data of its test
    "entry": "analyst",  # wrote an investigative entry
    "isolate": "analyst",  # recorded an isolate picked from a test of the lot
    "identifier": "analyst",  # recorded the identification of that isolate
    "foundation": "analyst",  # recorded a foundation result of the lot's sample
}

# Each person's only part in the investigation is one entry the authorship leaves out.
NOT_AUTHORS = {
    "escalator": "reviewer",  # escalated the investigation (an escalation entry)
    "planner": "quality",  # signed a retest authorization (a plan entry)
}


def test_each_analytical_authorship_source_alone_makes_an_author(
    people, make_lot, django_user_model, settings
):
    """One person per source, an author through that source and nothing else, so leaving any
    source out of gates.lot_authored_by, or the foundation results out of
    quality.services.disposition_authored_by, leaves its person out and fails here. Whoever only
    escalated the investigation, and whoever only authorized a retest of it (its plan entry), is
    no author: two people, so counting either kind of entry fails here on its own."""
    from django.contrib.auth.models import Group

    from analytical.models import Investigation
    from quality import services as quality

    for key, role in {**ANALYTICAL_SOURCES, **NOT_AUTHORS}.items():
        user = django_user_model.objects.create_user(f"src_{key}", password=PASSWORD)
        # Each also holds quality, so they would otherwise decide the lot.
        user.groups.add(*(Group.objects.get_or_create(name=r)[0] for r in (role, "quality")))
        people[key] = user
    set_pin(actor=people["planner"], pin=PIN, password=PASSWORD)

    def assigned(number, tests=("assay", "identity")):
        _, sample = make_lot(number, tests=tests)
        created, holds = services.assign_tests(
            actor=people["analyst"], sample=sample, reason="Required tests"
        )
        assert holds == []
        return {test.test_code: test for test in created}

    lots = {}
    # An observation, never submitted.
    observed = assigned("SYN-SRC-OBS")["identity"]
    record(people, observed, "1.30", who="observer")
    lots["observer"] = observed.lot
    # An out-of-specification result the analyst submits opens an investigation; another person
    # writes an entry, a quality person signs a retest authorization (a plan entry) and a
    # reviewer escalates it.
    failing = record(people, assigned("SYN-SRC-OOS")["identity"], "1.30")
    _, investigation = submit(people, failing)
    review(people, failing)
    services.add_entry(
        actor=people["entry"],
        investigation=investigation,
        kind="assessment",
        text="Synthetic: no laboratory error found",
    )
    investigation.refresh_from_db()
    services.authorize_retest(
        actor=people["planner"],
        pin=PIN,
        investigation=investigation,
        expected_revision=investigation.revision,
        kind="retest",
        reason="Synthetic: one retest of the same sample",
    )
    investigation.refresh_from_db()
    assert [entry.author for entry in investigation.entries.filter(kind="plan")] == [
        people["planner"]
    ]
    services.escalate(
        actor=people["escalator"],
        investigation=investigation,
        expected_revision=investigation.revision,
        reason="Synthetic: the laboratory phase found no cause",
    )
    lots["entry"] = failing.lot
    # Every service opens an investigation as the person who submitted or decided the test, so
    # an investigation opened by someone else is written directly.
    untouched = assigned("SYN-SRC-OPEN")["assay"]
    Investigation.objects.create(
        lot_id=untouched.lot_id,
        test=untouched,
        trigger="Synthetic: opened on a supervisor's request",
        opened_by=people["opener"],
    )
    lots["opener"] = untouched.lot
    # An isolate picked by one person and identified by another.
    pathogen = assigned("SYN-SRC-ISO", tests=CODES)["pathogen"]
    identify(people, pick(people, pathogen, who="isolate"), who="identifier")
    lots["isolate"] = lots["identifier"] = pathogen.lot
    # A foundation result, recorded where native testing is not configured for the lot.
    settings.DEBUG = True
    foundation, sample = make_lot("SYN-SRC-FOUND")
    quality.record_result(
        actor=people["foundation"],
        sample=sample,
        reason="Synthetic foundation result",
        test_code="assay",
        value=Decimal("99.50"),
        unit="%",
        lower_limit=Decimal("98"),
        upper_limit=Decimal("102"),
    )
    settings.DEBUG = False
    lots["foundation"] = foundation

    def authored(user, predicate):
        return set(Lot.objects.filter(predicate(user.pk)).values_list("pk", flat=True))

    for key in ANALYTICAL_SOURCES:
        user, lot = people[key], lots[key]
        assert authored(user, quality.disposition_authored_by) == {lot.pk}, key
        assert user.pk in quality.disposition_authors(lot), key
        analytical = {lot.pk} if key != "foundation" else set()
        assert authored(user, gates.lot_authored_by) == analytical, key
        assert (user.pk in gates.lot_author_ids(lot)) is bool(analytical), key
        assert authored(user, sampling.lot_authored_by) == set(), key
    for key in NOT_AUTHORS:
        user = people[key]
        assert authored(user, quality.disposition_authored_by) == set(), key
        assert authored(user, gates.lot_authored_by) == set(), key
        assert all(user.pk not in quality.disposition_authors(lot) for lot in Lot.objects.all()), (
            key
        )
        assert all(user.pk not in gates.lot_author_ids(lot) for lot in Lot.objects.all()), key
    assert_agree()
