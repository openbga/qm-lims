"""Isolate pages: the list and its filters, the isolate record, recording an isolate and its
identification and signing the review through the web, what each role is offered and refused,
and the isolates shown on the sample and investigation pages. Synthetic data."""

import pytest
from django.urls import reverse
from django.utils import timezone

from monitoring import isolates, services
from monitoring.models import Identification, Isolate, Reading

from .conftest import PIN, log, make_point, read, review

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def plain_static(settings):
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


@pytest.fixture
def grown(people, plain_static):
    """A reviewed sample whose count is beyond the action limit, under investigation."""
    point, _ = make_point(people)
    sample = log(people, point)
    read(people, sample, {"viable-air": ("", "14")})
    review(people, sample)
    reading = Reading.objects.get(sample=sample)
    investigation = services.open_investigation(
        actor=people["quality3"], readings=[reading.pk], reason="Synthetic excursion"
    )
    return {"people": people, "sample": sample, "reading": reading, "investigation": investigation}


def login(client, user):
    client.force_login(user)
    return client


def picked(world, who="analyst"):
    return isolates.record_isolate(
        actor=world["people"][who],
        sample=world["sample"],
        line=world["reading"].line,
        colony="Synthetic: small white colony",
    )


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
}


def test_an_analyst_records_an_isolate_and_its_identification_and_a_reviewer_signs(client, grown):
    people, sample = grown["people"], grown["sample"]
    login(client, people["analyst"])
    page = client.get(reverse("monitoring:sample_detail", args=[sample.pk]))
    assert "Record isolate" in page.text and "Isolates" in page.text
    new = reverse("monitoring:isolate_new", args=[sample.pk])
    form = client.get(new)
    assert form.status_code == 200 and "Viable particles" in form.text
    refused = client.post(new, {"line": str(grown["reading"].line_id), "colony": ""})
    assert refused.status_code == 422
    response = client.post(
        new, {"line": str(grown["reading"].line_id), "colony": "Synthetic: yellow colony"}
    )
    isolate = Isolate.objects.get(sample=sample)
    assert response.status_code == 302
    assert response["Location"] == reverse("monitoring:isolate_detail", args=[isolate.pk])
    detail = client.get(response["Location"])
    assert "Awaiting identification" in detail.text and "Record identification" in detail.text
    # The identification, through its form; stale and invalid submissions are refused.
    login(client, people["analyst2"])
    identify = reverse("monitoring:identification_record", args=[isolate.pk])
    assert "Identified on" in client.get(identify).text
    today = timezone.localdate().isoformat()
    bad = client.post(
        identify,
        {**IDENTIFICATION, "species": "", "identified_on": today, "expected_revision": 1},
    )
    assert bad.status_code == 422 and "Enter the species." in bad.text
    stale = client.post(
        identify, {**IDENTIFICATION, "identified_on": today, "expected_revision": 9}
    )
    assert stale.status_code == 422 and "Record changed" in stale.text
    done = client.post(identify, {**IDENTIFICATION, "identified_on": today, "expected_revision": 1})
    assert done.status_code == 302
    identification = Identification.objects.get(isolate=isolate)
    assert identification.organism == "Micrococcus luteus"
    # Neither the recorder of the isolate nor of the identification is offered the review.
    review_url = reverse("monitoring:identification_review", args=[isolate.pk])
    for name in ("analyst", "analyst2"):
        login(client, people[name])
        assert client.get(review_url).status_code == 403
    login(client, people["analyst_reviewer"])
    page = client.get(reverse("monitoring:isolate_detail", args=[isolate.pk]))
    assert "Review identification" in page.text
    signed = client.post(
        review_url,
        {
            "expected_revision": identification.revision,
            "reason": "Synthetic review",
            "pin": PIN,
            "signature_username": people["analyst_reviewer"].username,
            "identification": identification.pk,
        },
    )
    assert signed.status_code == 302
    identification.refresh_from_db()
    assert identification.state == Identification.State.REVIEWED
    page = client.get(reverse("monitoring:isolate_detail", args=[isolate.pk]))
    assert "Identified" in page.text and "Micrococcus luteus" in page.text
    assert client.get(review_url).status_code == 403  # already reviewed


def test_replacing_an_identification_asks_why_and_keeps_the_earlier_one(client, grown):
    people = grown["people"]
    isolate = picked(grown)
    first = isolates.record_identification(
        actor=people["analyst"],
        isolate=isolate,
        expected_revision=1,
        **{
            **IDENTIFICATION,
            "level": "genus",
            "species": "",
            "contract_laboratory": None,
            "identified_on": timezone.localdate(),
        },
    )
    login(client, people["analyst2"])
    url = reverse("monitoring:identification_record", args=[isolate.pk])
    form = client.get(url)
    assert "Why it replaces the earlier identification" in form.text
    assert 'value="Micrococcus"' in form.text  # starts from the current identification
    data = {**IDENTIFICATION, "identified_on": timezone.localdate().isoformat()}
    missing = client.post(url, {**data, "expected_revision": 2})
    assert missing.status_code == 422
    done = client.post(
        url, {**data, "expected_revision": 2, "reason": "Synthetic: sent for sequencing"}
    )
    assert done.status_code == 302
    page = client.get(reverse("monitoring:isolate_detail", args=[isolate.pk]))
    assert "Replaced before review" in page.text
    assert "Replaces the earlier identification: Synthetic: sent for sequencing" in page.text
    assert Identification.objects.get(replaces=first).organism == "Micrococcus luteus"


def test_roles_and_refusals(client, grown):
    people, sample = grown["people"], grown["sample"]
    isolate = picked(grown)
    for role in ("reviewer", "author", "admin", "auditor"):
        login(client, people[role])
        assert client.get(reverse("monitoring:isolate_new", args=[sample.pk])).status_code == 403
        assert (
            client.get(reverse("monitoring:identification_record", args=[isolate.pk])).status_code
            == 403
        )
        detail = client.get(reverse("monitoring:isolate_detail", args=[isolate.pk]))
        assert detail.status_code == 200
        assert client.get(reverse("monitoring:isolate_list")).status_code == 200
    for role in ("analyst", "author", "admin", "auditor"):
        login(client, people[role])
        url = reverse("monitoring:identification_review", args=[isolate.pk])
        assert client.get(url).status_code == 403
    login(client, people["reviewer"])
    no_identification = client.get(reverse("monitoring:identification_review", args=[isolate.pk]))
    assert no_identification.status_code == 403
    assert "has no identification yet" in no_identification.text
    # A sample whose counts show no growth offers no isolate.
    point, _ = make_point(people, code="SYN-B-CLEAN")
    clean = log(people, point)
    read(people, clean, {"viable-air": ("", "0")})
    login(client, people["analyst"])
    assert (
        "Record isolate"
        not in client.get(reverse("monitoring:sample_detail", args=[clean.pk])).text
    )
    response = client.get(reverse("monitoring:isolate_new", args=[clean.pk]))
    assert response.status_code == 302


def test_the_list_filters_by_state_level_form_and_organism(client, grown):
    people = grown["people"]
    waiting = picked(grown)
    named = picked(grown)
    isolates.record_identification(
        actor=people["analyst"],
        isolate=named,
        expected_revision=1,
        **{**IDENTIFICATION, "contract_laboratory": None, "identified_on": timezone.localdate()},
    )
    login(client, people["auditor"])
    url = reverse("monitoring:isolate_list")
    everything = client.get(url)
    assert waiting.identifier in everything.text and named.identifier in everything.text
    for query, shown, hidden in (
        ({"status": "awaiting_identification"}, waiting, named),
        ({"status": "awaiting_review"}, named, waiting),
        ({"level": "species"}, named, waiting),
        ({"form": "cocci"}, named, waiting),
        ({"q": "micrococcus luteus"}, named, waiting),
        ({"q": waiting.identifier}, waiting, named),
        ({"taken": "90", "area": "Synthetic grade B room", "sort": "organism"}, named, None),
        ({"sort": "-organism"}, named, None),
        ({"sort": "-point"}, waiting, None),
    ):
        response = client.get(url, query)
        assert response.status_code == 200
        assert f">{shown.identifier}<" in response.text, query
        if hidden is not None:
            assert f">{hidden.identifier}<" not in response.text, query


def test_the_investigation_shows_its_isolates_and_waits_for_their_review(client, grown):
    people, investigation = grown["people"], grown["investigation"]
    isolate = picked(grown)
    login(client, people["author"])
    page = client.get(reverse("monitoring:investigation_detail", args=[investigation.pk]))
    assert isolate.identifier in page.text
    assert "Record and review the identification of the isolates first" in page.text
    conclude = client.get(reverse("monitoring:investigation_conclude", args=[investigation.pk]))
    assert conclude.status_code == 403
    assert f"identification of the isolates first: {isolate.identifier}." in conclude.text


def signing(person, revision, **extra):
    return {
        "expected_revision": revision,
        "reason": "Synthetic signature",
        "pin": PIN,
        "signature_username": person.username,
        **extra,
    }


def recorded(world, isolate, who="analyst", reason="", **values):
    isolate.refresh_from_db()
    return isolates.record_identification(
        actor=world["people"][who],
        isolate=isolate,
        expected_revision=isolate.revision,
        reason=reason,
        **{
            **IDENTIFICATION,
            "contract_laboratory": None,
            "identified_on": timezone.localdate(),
            **values,
        },
    )


def test_a_review_page_left_open_never_signs_a_later_identification(client, grown):
    people = grown["people"]
    isolate = picked(grown)
    first = recorded(grown, isolate)
    login(client, people["reviewer"])
    url = reverse("monitoring:identification_review", args=[isolate.pk])
    page = client.get(url)
    assert f'name="identification" value="{first.pk}"' in page.text
    second = recorded(
        grown, isolate, who="analyst2", species="lylae", reason="Synthetic: re-identified"
    )
    stale = client.post(url, signing(people["reviewer"], first.revision, identification=first.pk))
    assert stale.status_code == 422
    assert "A later identification replaces this one" in stale.text
    second.refresh_from_db()
    first.refresh_from_db()
    assert second.state == first.state == Identification.State.AWAITING_REVIEW
    done = client.post(url, signing(people["reviewer"], second.revision, identification=second.pk))
    assert done.status_code == 302
    second.refresh_from_db()
    assert second.state == Identification.State.REVIEWED


def test_the_conclusion_is_refused_when_the_isolates_changed_since_the_page_opened(client, grown):
    people, investigation = grown["people"], grown["investigation"]
    investigation = services.record_findings(
        actor=people["quality3"],
        investigation=investigation,
        expected_revision=investigation.revision,
        reason="Synthetic findings",
        laboratory_check="Synthetic: checked.",
        identification="Synthetic: see the isolates.",
        cause="Synthetic: intervention.",
        effect="Synthetic: none.",
        actions="Synthetic: retraining.",
        quality_reference="",
        impact_assessment=None,
    )
    isolate = picked(grown)
    first = recorded(grown, isolate)
    isolates.review_identification(
        actor=people["reviewer"],
        pin=PIN,
        identification=first,
        expected_revision=first.revision,
        reason="Synthetic review",
    )
    login(client, people["author"])
    url = reverse("monitoring:investigation_conclude", args=[investigation.pk])
    page = client.get(url)
    assert page.status_code == 200 and "Micrococcus luteus" in page.text
    shown = isolates.seen(services.covered_samples(investigation))
    second = recorded(
        grown, isolate, who="analyst2", species="lylae", reason="Synthetic: re-identified"
    )
    isolates.review_identification(
        actor=people["reviewer"],
        pin=PIN,
        identification=second,
        expected_revision=second.revision,
        reason="Synthetic review",
    )
    investigation.refresh_from_db()
    data = signing(
        people["author"],
        investigation.revision,
        outcome="confirmed",
        conclusion="Synthetic: confirmed.",
        isolates=shown,
    )
    refused = client.post(url, data)
    assert refused.status_code == 422
    assert "The isolates of the samples changed since the page was opened" in refused.text
    data["isolates"] = isolates.seen(services.covered_samples(investigation))
    assert client.post(url, data).status_code == 302
    # Afterwards the page shows what the conclusion froze, and marks what came later.
    third = recorded(
        grown, isolate, who="analyst", species="luteus", reason="Synthetic: back to luteus"
    )
    late = picked(grown)
    detail = client.get(reverse("monitoring:investigation_detail", args=[investigation.pk]))
    assert "Micrococcus lylae" in detail.text
    assert f"Identified again since: {third.organism}" in detail.text
    assert "Recorded after the conclusion" in detail.text and late.identifier in detail.text
