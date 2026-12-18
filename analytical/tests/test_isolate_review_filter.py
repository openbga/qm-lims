"""The reviewer's own queue on the list of isolates of a lot's tests: "Awaiting my review" holds
exactly the isolates whose current identification the signed-in reviewer may review by the rule
the signing service applies, and nobody without the reviewer role gets any (synthetic data)."""

import pytest
from django.urls import reverse
from django.utils import timezone

from analytical import isolates, services
from analytical.isolate_views import isolates_to_review
from analytical.models import Isolate, IsolateIdentification
from laboratory import organisms

from .conftest import PIN, fresh, login

pytestmark = pytest.mark.django_db(transaction=True)

CODES = ("tamc", "pathogen", "appearance")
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
GENUS = {"level": "genus", "species": ""}


@pytest.fixture
def pathogen(people, make_lot, plain_static):
    _, sample = make_lot("SYN-ISO-MINE", tests=CODES)
    created, holds = services.assign_tests(
        actor=people["analyst"], sample=sample, reason="Required tests"
    )
    assert holds == []
    return next(t for t in created if t.test_code == "pathogen")


def pick(people, test, who="analyst"):
    return isolates.record_isolate(
        actor=people[who], test=fresh(test), colony="Synthetic: large cream rough colony"
    )


def identify(people, isolate, who="analyst2", reason="", **values):
    isolate.refresh_from_db()
    return isolates.record_identification(
        actor=people[who],
        isolate=isolate,
        expected_revision=isolate.revision,
        reason=reason,
        **{**SPECIES, "identified_on": timezone.localdate(), **values},
    )


def current(isolate):
    return IsolateIdentification.objects.get(isolate=isolate, replaced_by__isnull=True)


def listed(client, user):
    login(client, user)
    response = client.get(reverse("analytical:isolate_list"), {"status": "mine"})
    assert response.status_code == 200
    page = response.context["page_obj"]
    return page.paginator.count, {row.pk for row in page.object_list}


def test_awaiting_my_review_holds_the_isolates_i_may_review(client, people, pathogen):
    signer = people["multi"]  # analyst, reviewer and quality
    own_isolate = pick(people, pathogen, who="multi")
    identify(people, own_isolate)
    own_identification = pick(people, pathogen)
    identify(people, own_identification, who="multi")
    free = pick(people, pathogen)
    identify(people, free)
    # Only the current identification counts: whoever recorded one it replaced may review.
    replaced_mine = pick(people, pathogen)
    identify(people, replaced_mine, who="multi", **GENUS)
    identify(people, replaced_mine, reason="Synthetic: the species was named")
    replaced_by_me = pick(people, pathogen)
    identify(people, replaced_by_me, **GENUS)
    identify(people, replaced_by_me, who="multi", reason="Synthetic: the species was named")
    reviewed = pick(people, pathogen)
    first = identify(people, reviewed)
    isolates.review_identification(
        actor=people["reviewer"],
        pin=PIN,
        identification=first,
        expected_revision=first.revision,
        reason="Synthetic identification review",
    )
    unidentified = pick(people, pathogen)

    found = isolates_to_review(signer)
    assert set(found) == {free, replaced_mine}
    assert {i.pk: i.waiting_since for i in found} == {
        free.pk: current(free).recorded_at,
        replaced_mine.pk: current(replaced_mine).recorded_at,
    }
    awaiting = [
        isolate
        for isolate in Isolate.objects.all()
        if IsolateIdentification.objects.filter(
            isolate=isolate,
            replaced_by__isnull=True,
            state=IsolateIdentification.State.AWAITING_REVIEW,
        ).exists()
    ]
    assert set(awaiting) == {own_isolate, own_identification, free, replaced_mine, replaced_by_me}
    for isolate in awaiting:
        may = organisms.review_denial(signer, isolate, current(isolate)) == ""
        assert (isolate in found) == may
    assert reviewed not in found and unidentified not in found
    assert listed(client, signer) == (2, {free.pk, replaced_mine.pk})
    # A reviewer who recorded none of them sees every isolate awaiting review.
    assert set(isolates_to_review(people["reviewer"])) == set(awaiting)

    # Without the reviewer role, or with an inactive account, nothing.
    assert not isolates_to_review(people["analyst"]).exists()
    assert listed(client, people["analyst"]) == (0, set())
    people["reviewer2"].is_active = False
    people["reviewer2"].save(update_fields=["is_active"])
    assert not isolates_to_review(people["reviewer2"]).exists()

    # The service agrees on an isolate listed.
    identification = current(free)
    isolates.review_identification(
        actor=signer,
        pin=PIN,
        identification=identification,
        expected_revision=identification.revision,
        reason="Synthetic identification review",
    )
    assert free not in isolates_to_review(signer)
