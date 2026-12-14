"""Pages of the isolates of a lot's tests: the Record isolate action and section of a test's
page, the lot's testing page, the list and its filters, the isolate record, recording an
identification and signing its review through the web, and what each role is offered and
refused. Synthetic data."""

import pytest
from django.urls import reverse
from django.utils import timezone

from analytical import isolates, services
from analytical.models import Isolate, IsolateIdentification

from .conftest import PIN, fresh, login

pytestmark = pytest.mark.django_db(transaction=True)

CODES = ("tamc", "pathogen", "appearance")
IDENTIFICATION = {
    "level": "species",
    "genus": "escherichia",
    "species": "coli",
    "gram": "negative",
    "form": "rods",
    "method": "biochemical",
    "system": "Synthetic biochemical panel v2",
    "confidence": "99.1 %",
    "report_reference": "",
    "note": "",
}


@pytest.fixture
def micro(people, make_lot, plain_static):
    lot, sample = make_lot("SYN-ISO-WEB", tests=CODES)
    created, holds = services.assign_tests(
        actor=people["analyst"], sample=sample, reason="Required tests"
    )
    assert holds == []
    return lot, {t.test_code: t for t in created}


def picked(people, test, who="analyst"):
    return isolates.record_isolate(
        actor=people[who], test=fresh(test), colony="Synthetic: pink colony on selective agar"
    )


def identified(people, isolate, who="analyst2"):
    isolate.refresh_from_db()
    return isolates.record_identification(
        actor=people[who],
        isolate=isolate,
        expected_revision=isolate.revision,
        contract_laboratory=None,
        **{**IDENTIFICATION, "identified_on": timezone.localdate()},
    )


def test_an_analyst_records_an_isolate_from_a_presence_test(client, people, micro):
    lot, tests = micro
    pathogen = tests["pathogen"]
    login(client, people["analyst"])
    detail = reverse("analytical:test_detail", args=[pathogen.pk])
    page = client.get(detail)
    assert page.status_code == 200
    assert "Record isolate" in page.text and "No isolate recorded" in page.text
    new = reverse("analytical:isolate_new", args=[pathogen.pk])
    form = client.get(new)
    assert form.status_code == 200 and "Synthetic pathogen screen" in form.text
    assert client.post(new, {"colony": "  "}).status_code == 422
    response = client.post(new, {"colony": "Synthetic: pink colony on selective agar"})
    isolate = Isolate.objects.get(test=pathogen)
    assert response.status_code == 302 and response.url == reverse(
        "analytical:isolate_detail", args=[isolate.pk]
    )
    record = client.get(response.url)
    assert record.status_code == 200
    assert isolate.identifier in record.text and "Awaiting identification" in record.text
    assert "Record identification" in record.text
    page = client.get(detail)
    assert isolate.identifier in page.text
    testing = client.get(reverse("analytical:lot_testing", args=[lot.pk]))
    assert isolate.identifier in testing.text and "awaits identification" in testing.text


def test_the_action_is_offered_only_where_an_isolate_would_be_accepted(client, people, micro):
    _, tests = micro
    login(client, people["analyst"])
    for code in ("tamc", "appearance"):  # a count with no colonies yet; not microbiological
        page = client.get(reverse("analytical:test_detail", args=[tests[code].pk]))
        assert "Record isolate" not in page.text
        response = client.get(reverse("analytical:isolate_new", args=[tests[code].pk]))
        assert response.status_code == 302
    appearance = client.get(reverse("analytical:test_detail", args=[tests["appearance"].pk]))
    assert 'id="isolates-heading"' not in appearance.text
    login(client, people["reviewer"])
    page = client.get(reverse("analytical:test_detail", args=[tests["pathogen"].pk]))
    assert "Record isolate" not in page.text
    assert (
        client.get(reverse("analytical:isolate_new", args=[tests["pathogen"].pk])).status_code
        == 403
    )


def test_identification_is_recorded_and_reviewed_through_the_web(client, people, micro):
    _, tests = micro
    isolate = picked(people, tests["pathogen"])
    login(client, people["analyst2"])
    record = reverse("analytical:identification_record", args=[isolate.pk])
    assert client.get(record).status_code == 200
    response = client.post(
        record,
        {
            **IDENTIFICATION,
            "identified_on": timezone.localdate().isoformat(),
            "contract_laboratory": "",
            "expected_revision": isolate.revision,
        },
    )
    assert response.status_code == 302
    identification = IsolateIdentification.objects.get(isolate=isolate)
    assert identification.organism == "Escherichia coli"
    detail = reverse("analytical:isolate_detail", args=[isolate.pk])
    review = reverse("analytical:identification_review", args=[isolate.pk])
    # The recorder of the identification is refused the review.
    login(client, people["reviewer"])
    page = client.get(detail)
    assert "Review identification" in page.text
    login(client, people["multi"])
    assert client.get(review).status_code == 200  # recorded neither
    signing = {
        "expected_revision": identification.revision,
        "identification": identification.pk,
        "reason": "Synthetic identification review",
        "pin": PIN,
        "signature_username": "reviewer",
    }
    login(client, people["reviewer"])
    response = client.post(review, signing)
    assert response.status_code == 302, response.text
    assert fresh(identification).state == "reviewed"
    page = client.get(detail)
    assert "Identified" in page.text and "Escherichia coli" in page.text


def test_the_recorders_are_refused_the_review(client, people, micro):
    _, tests = micro
    isolate = picked(people, tests["pathogen"])
    identification = identified(people, isolate)
    review = reverse("analytical:identification_review", args=[isolate.pk])
    for who in ("analyst", "analyst2"):
        login(client, people[who])
        assert client.get(review).status_code == 403
    # A page opened before a later identification replaced the one it showed signs nothing.
    login(client, people["reviewer"])
    shown = identification.pk
    later = isolates.record_identification(
        actor=people["analyst2"],
        isolate=fresh(isolate),
        expected_revision=fresh(isolate).revision,
        reason="Synthetic: contract laboratory report",
        contract_laboratory=None,
        **{**IDENTIFICATION, "genus": "Escherichia", "species": "fergusonii"},
        identified_on=timezone.localdate(),
    )
    response = client.post(
        review,
        {
            "expected_revision": 1,
            "identification": shown,
            "reason": "Synthetic",
            "pin": PIN,
            "signature_username": "reviewer",
        },
    )
    assert response.status_code == 422 and "later identification replaces" in response.text
    assert fresh(later).state == "awaiting_review"


@pytest.mark.parametrize(
    ("level", "values"),
    [
        ("species", {"genus": "Escherichia", "species": "coli", "method": "biochemical"}),
        ("genus", {"genus": "Escherichia", "method": "biochemical"}),
        ("characterised", {"form": "rods", "method": "microscopy"}),
        ("none", {"note": "Synthetic: isolate was lost"}),
    ],
)
def test_identification_requirements_in_server_rendered_forms(client, people, micro, level, values):
    _, tests = micro
    isolate = picked(people, tests["pathogen"])
    login(client, people["analyst2"])
    url = reverse("analytical:identification_record", args=[isolate.pk])

    def assert_required(response, required_fields):
        form = response.context["form"]
        for name in ("genus", "species", "form", "method", "note"):
            required = name in required_fields
            marker = "" if required else " hidden"
            assert f'<span class="vr-req" aria-hidden="true"{marker}>*</span>' in str(
                form[name].as_field_group()
            )
            assert ('aria-required="true"' in str(form[name])) == required

    assert_required(client.get(url), ())
    post = {
        "expected_revision": isolate.revision,
        "level": level,
        "identified_on": timezone.localdate().isoformat(),
    }
    refused = client.post(url, post)
    assert refused.status_code == 422
    assert set(refused.context["form"].errors) == values.keys()
    assert_required(refused, values)

    assert client.post(url, {**post, **values}).status_code == 302
    replacing = client.get(url)
    assert replacing.status_code == 200 and "Replace identification" in replacing.text
    assert replacing.context["form"]["level"].value() == level
    assert_required(replacing, values)


def test_the_list_filters_isolates(client, people, micro):
    _, tests = micro
    first = picked(people, tests["pathogen"])
    second = picked(people, tests["pathogen"])
    isolates.review_identification(
        actor=people["reviewer"],
        pin=PIN,
        identification=identified(people, first),
        expected_revision=1,
        reason="Synthetic",
    )
    login(client, people["auditor"])
    url = reverse("analytical:isolate_list")
    page = client.get(url)
    assert page.status_code == 200
    assert first.identifier in page.text and second.identifier in page.text
    assert ">Isolates<" in page.text  # the Testing tab
    identified_only = client.get(url, {"status": "identified"})
    assert first.identifier in identified_only.text
    assert second.identifier not in identified_only.text
    waiting = client.get(url, {"status": "awaiting_identification"})
    assert second.identifier in waiting.text and first.identifier not in waiting.text
    by_name = client.get(url, {"q": "Escherichia coli"})
    assert first.identifier in by_name.text and second.identifier not in by_name.text
    by_number = client.get(url, {"q": second.identifier})
    assert second.identifier in by_number.text
    assert client.get(reverse("analytical:isolate_detail", args=[first.pk])).status_code == 200
    assert (
        client.get(reverse("analytical:isolate_new", args=[tests["pathogen"].pk])).status_code
        == 403
    )
    tests_page = client.get(reverse("analytical:test_list"))
    assert reverse("analytical:isolate_list") in tests_page.text


def test_a_reviewer_who_recorded_the_identification_is_refused_through_the_web(
    client, people, micro
):
    _, tests = micro
    isolate = picked(people, tests["pathogen"])
    identified(people, isolate, who="multi")  # analyst, reviewer and quality
    login(client, people["multi"])
    detail = client.get(reverse("analytical:isolate_detail", args=[isolate.pk]))
    assert "another reviewer reviews it" in detail.text  # the refusal, in place of the action
    assert reverse("analytical:identification_review", args=[isolate.pk]) not in detail.text
    review = client.get(reverse("analytical:identification_review", args=[isolate.pk]))
    assert review.status_code == 403
    assert "another reviewer reviews it" in review.text
