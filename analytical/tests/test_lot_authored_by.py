"""The SQL form of a lot's analytical authors (gates.lot_authored_by, read by the quality
dashboard's lots awaiting a decision) names the same people as gates.lot_author_ids, which the
disposition reads: the data of its tests, the openers and authors of entries of its
investigations, and the recorders of isolates and their identifications (synthetic data)."""

import pytest
from django.contrib.auth import get_user_model

from analytical import gates, services
from quality.models import Lot

from .conftest import record, review, submit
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
