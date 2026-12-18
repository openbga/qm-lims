"""The "Awaiting my review" choices of the sample and isolate lists, and the queues behind them:
only the records the signed-in reviewer may sign by the review services' own independence
rules, so that the reviewer's dashboard counts and the list rows agree. Synthetic data."""

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse
from django.utils import timezone

from laboratory.organisms import review_refusal
from monitoring import isolates, services
from monitoring.isolate_views import isolates_to_review
from monitoring.models import Identification, Isolate, Reading, Sample
from monitoring.views import samples_to_review

from .conftest import PIN, log, make_point, read, review

pytestmark = pytest.mark.django_db(transaction=True)

LINES = [{}, {"code": "viable-settle", "name": "Settle plates", "unit": "CFU/plate"}]


@pytest.fixture
def plain_static(settings):
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


def logged(people, point, *, actor="analyst", taken_by="analyst"):
    return services.log_sample(
        actor=people[actor],
        point=point,
        taken_at=timezone.now(),
        taken_by=people[taken_by],
        occupancy="in_operation",
        note="Synthetic sample",
    )


def corrected(people, reading, who):
    reading.sample.refresh_from_db()
    return services.correct_reading(
        actor=people[who],
        reading=reading,
        expected_revision=reading.sample.revision,
        qualifier="",
        value="2",
        reason="Synthetic transcription error",
    )


def reading_of(sample, code):
    return Reading.objects.get(sample=sample, line__code=code, replaced_by__isnull=True)


def may_review_sample(user, sample):
    return services.review_denial(user, sample) == ""


@pytest.fixture
def samples(people):
    """The samples of a reviewer who is also an analyst ("analyst_reviewer"): one for each way
    of having produced its data, one they may review, and one not awaiting review each way."""
    point, _ = make_point(people, lines=LINES)
    me = "analyst_reviewer"
    found = {}
    found["taken"] = logged(people, point, taken_by=me)
    read(people, found["taken"], {"viable-air": ("", "1")})
    found["logged"] = logged(people, point, actor=me)
    read(people, found["logged"], {"viable-air": ("", "1")})
    found["readings"] = logged(people, point)
    read(people, found["readings"], {"viable-air": ("", "1")}, who=me)
    found["added"] = logged(people, point)
    read(people, found["added"], {"viable-air": ("", "1")})
    read(people, found["added"], {"viable-settle": ("", "1")}, who=me)
    # A reading they recorded that someone else corrected since still counts.
    found["superseded"] = logged(people, point)
    read(people, found["superseded"], {"viable-air": ("", "1")})
    read(people, found["superseded"], {"viable-settle": ("", "1")}, who=me)
    corrected(people, reading_of(found["superseded"], "viable-settle"), "analyst2")
    found["corrected"] = logged(people, point)
    read(people, found["corrected"], {"viable-air": ("", "1")})
    corrected(people, reading_of(found["corrected"], "viable-air"), me)
    found["mine"] = logged(people, point)
    read(people, found["mine"], {"viable-air": ("", "1")})
    corrected(people, reading_of(found["mine"], "viable-air"), "analyst2")
    found["unread"] = logged(people, point)
    found["reviewed"] = logged(people, point)
    read(people, found["reviewed"], {"viable-air": ("", "1")})
    review(people, found["reviewed"])
    for sample in found.values():
        sample.refresh_from_db()
    return found


def test_the_sample_queue_holds_only_what_the_reviewer_may_review(people, samples):
    me = people["analyst_reviewer"]
    queue = samples_to_review(me)
    assert set(queue) == {samples["mine"]}
    assert queue.get().waiting_since == samples["mine"].readings_at
    awaiting = Sample.objects.filter(state=Sample.State.AWAITING_REVIEW)
    assert awaiting.count() == 7
    for reviewer in (me, people["reviewer"]):
        allowed = set(samples_to_review(reviewer))
        for sample in awaiting:
            assert (sample in allowed) == may_review_sample(reviewer, sample), sample
    # A reviewer who did none of the work may review every sample awaiting review.
    assert set(samples_to_review(people["reviewer"])) == set(awaiting)
    # Narrowing a given queryset keeps its rows only.
    narrowed = Sample.objects.exclude(pk=samples["mine"].pk)
    assert not samples_to_review(people["reviewer"], narrowed).filter(pk=samples["mine"].pk)


def test_no_sample_is_queued_without_the_reviewer_role_or_an_active_account(people, samples):
    for name in ("analyst", "author", "admin", "auditor"):
        assert not samples_to_review(people[name]).exists(), name
    reviewer = people["reviewer"]
    reviewer.is_active = False
    reviewer.save(update_fields=["is_active"])
    assert not samples_to_review(reviewer).exists()


def test_the_sample_list_shows_the_reviewer_queue(client, people, samples, plain_static):
    url = reverse("monitoring:sample_list")
    client.force_login(people["analyst_reviewer"])
    response = client.get(url, {"status": "mine"})
    assert response.status_code == 200
    page = response.context["page_obj"]
    assert page.paginator.count == 1
    assert list(page.object_list) == [samples["mine"]]
    choices = [label for _, label in response.context["filter_form"].fields["status"].choices]
    assert choices[choices.index("Awaiting review") + 1] == "Awaiting my review"
    # It sorts and searches like the other choices.
    for query in ({"sort": "point"}, {"sort": "-taken"}, {"q": samples["mine"].identifier}):
        found = client.get(url, {"status": "mine", **query}).context["page_obj"]
        assert list(found.object_list) == [samples["mine"]], query
    assert (
        not client.get(url, {"status": "mine", "q": "nothing-like-this"})
        .context["page_obj"]
        .paginator.count
    )
    # The existing awaiting choice is unchanged.
    awaiting = client.get(url, {"status": "awaiting_review"}).context["page_obj"]
    assert awaiting.paginator.count == 7
    client.force_login(people["reviewer"])
    assert client.get(url, {"status": "mine"}).context["page_obj"].paginator.count == 7
    client.force_login(people["auditor"])
    response = client.get(url, {"status": "mine"})
    assert response.status_code == 200 and response.context["page_obj"].paginator.count == 0


# Isolates -------------------------------------------------------------------------------------


IDENTIFICATION = {
    "level": "species",
    "genus": "micrococcus",
    "species": "luteus",
    "gram": "positive",
    "form": "cocci",
    "method": "maldi",
    "system": "Synthetic library v1",
    "confidence": "2.05",
    "report_reference": "",
    "note": "",
    "contract_laboratory": None,
}


def identified(people, isolate, who, species="luteus"):
    isolate.refresh_from_db()
    current = Identification.objects.filter(isolate=isolate, replaced_by__isnull=True).exists()
    return isolates.record_identification(
        actor=people[who],
        isolate=isolate,
        expected_revision=isolate.revision,
        reason="Synthetic: identified again" if current else "",
        **{**IDENTIFICATION, "species": species, "identified_on": timezone.localdate()},
    )


def may_review_isolate(user, isolate):
    current = Identification.objects.select_related("isolate").get(
        isolate=isolate, replaced_by__isnull=True
    )
    replaced = Identification.objects.filter(replaces=current).exists()
    try:
        review_refusal(user, current, replaced)
    except ValidationError, PermissionDenied:
        return False
    return True


@pytest.fixture
def picked(people):
    """Isolates of a sample showing growth, for a reviewer who is also an analyst
    ("analyst_reviewer"): one for each way of having recorded it or its current identification,
    one they may review, and one not awaiting review each way."""
    point, _ = make_point(people)
    sample = log(people, point)
    read(people, sample, {"viable-air": ("", "14")})
    review(people, sample)
    line = Reading.objects.get(sample=sample).line
    me = "analyst_reviewer"

    def isolate(who="analyst"):
        return isolates.record_isolate(
            actor=people[who], sample=sample, line=line, colony="Synthetic: small white colony"
        )

    found = {}
    found["isolate"] = isolate(me)
    identified(people, found["isolate"], "analyst")
    found["identification"] = isolate()
    identified(people, found["identification"], me)
    found["replacement"] = isolate()
    identified(people, found["replacement"], "analyst2")
    identified(people, found["replacement"], me, species="lylae")
    # An identification they recorded that a later one replaced does not count.
    found["mine"] = isolate()
    identified(people, found["mine"], me)
    found["mine_current"] = identified(people, found["mine"], "analyst2", species="lylae")
    found["plain"] = isolate()
    found["plain_current"] = identified(people, found["plain"], "analyst2")
    found["unidentified"] = isolate()
    found["reviewed"] = isolate()
    signed = identified(people, found["reviewed"], "analyst2")
    isolates.review_identification(
        actor=people["reviewer"],
        pin=PIN,
        identification=signed,
        expected_revision=signed.revision,
        reason="Synthetic review",
    )
    return found


def test_the_isolate_queue_holds_only_what_the_reviewer_may_review(people, picked):
    me = people["analyst_reviewer"]
    queue = isolates_to_review(me)
    assert set(queue) == {picked["mine"], picked["plain"]}
    since = {isolate.pk: isolate.waiting_since for isolate in queue}
    assert since == {
        picked["mine"].pk: picked["mine_current"].recorded_at,
        picked["plain"].pk: picked["plain_current"].recorded_at,
    }
    awaiting = Isolate.objects.filter(
        identifications__replaced_by__isnull=True,
        identifications__state=Identification.State.AWAITING_REVIEW,
    )
    assert awaiting.count() == 5
    for reviewer in (me, people["reviewer"], people["analyst2"]):
        allowed = set(isolates_to_review(reviewer))
        for isolate in awaiting:
            if reviewer == people["analyst2"]:
                assert isolate not in allowed  # no reviewer role
            else:
                assert (isolate in allowed) == may_review_isolate(reviewer, isolate), isolate
    assert set(isolates_to_review(people["reviewer"])) == set(awaiting)


def test_no_isolate_is_queued_without_the_reviewer_role_or_an_active_account(people, picked):
    for name in ("analyst", "analyst2", "author", "admin", "auditor"):
        assert not isolates_to_review(people[name]).exists(), name
    reviewer = people["reviewer"]
    reviewer.is_active = False
    reviewer.save(update_fields=["is_active"])
    assert not isolates_to_review(reviewer).exists()


def test_the_isolate_list_shows_the_reviewer_queue(client, people, picked, plain_static):
    url = reverse("monitoring:isolate_list")
    client.force_login(people["analyst_reviewer"])
    response = client.get(url, {"status": "mine"})
    assert response.status_code == 200
    page = response.context["page_obj"]
    assert page.paginator.count == 2
    assert set(page.object_list) == {picked["mine"], picked["plain"]}
    choices = [label for _, label in response.context["filter_form"].fields["status"].choices]
    assert choices[choices.index("Awaiting review") + 1] == "Awaiting my review"
    for query in (
        {"sort": "organism"},
        {"sort": "-point"},
        {"q": "lylae"},
        {"level": "species", "form": "cocci"},
    ):
        found = client.get(url, {"status": "mine", **query}).context["page_obj"]
        expected = {picked["mine"]} if "q" in query else {picked["mine"], picked["plain"]}
        assert set(found.object_list) == expected, query
    awaiting = client.get(url, {"status": "awaiting_review"}).context["page_obj"]
    assert awaiting.paginator.count == 5
    client.force_login(people["reviewer"])
    assert client.get(url, {"status": "mine"}).context["page_obj"].paginator.count == 5
    client.force_login(people["auditor"])
    response = client.get(url, {"status": "mine"})
    assert response.status_code == 200 and response.context["page_obj"].paginator.count == 0
