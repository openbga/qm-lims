"""Monitoring pages: what each role reads and is offered, the forms and signing pages through the
web, refusals by role, and the reminders. Synthetic data."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from core.models import ElectronicSignature
from monitoring import isolates, services
from monitoring.models import Investigation, LimitLine, Limits, Point, Reading, Sample

from .conftest import PIN, log, make_point, read, review

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def plain_static(settings):
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


@pytest.fixture
def monitored(people, plain_static):
    """A point with approved limits, a reviewed sample beyond the action limit, and an open
    investigation of it."""
    point, limits = make_point(people)
    sample = log(people, point)
    read(people, sample, {"viable-air": ("", "14")})
    review(people, sample)
    reading = Reading.objects.get(sample=sample)
    investigation = services.open_investigation(
        actor=people["quality3"], readings=[reading.pk], reason="Synthetic excursion"
    )
    return {
        "people": people,
        "point": point,
        "limits": limits,
        "sample": sample,
        "reading": reading,
        "investigation": investigation,
    }


def login(client, user):
    client.force_login(user)
    return client


READ_PAGES = [
    ("monitoring:point_list", None),
    ("monitoring:point_detail", "point"),
    ("monitoring:limits_detail", "limits"),
    ("monitoring:sample_list", None),
    ("monitoring:sample_detail", "sample"),
    ("monitoring:excursion_list", None),
    ("monitoring:investigation_list", None),
    ("monitoring:investigation_detail", "investigation"),
]


@pytest.mark.parametrize("role", ["analyst", "reviewer", "author", "admin", "auditor"])
def test_every_laboratory_role_reads_the_monitoring_pages(client, monitored, role):
    login(client, monitored["people"][role])
    for name, key in READ_PAGES:
        args = [monitored[key].pk] if key else []
        response = client.get(reverse(name, args=args))
        assert response.status_code == 200, name
    listed = client.get(reverse("monitoring:point_list"))
    assert monitored["point"].code in listed.text
    assert ("New monitoring point" in listed.text) == (role == "author")
    excursions = client.get(reverse("monitoring:excursion_list"))
    assert "Beyond the action limit" in excursions.text
    assert monitored["investigation"].identifier in excursions.text


def test_a_person_without_a_laboratory_role_reads_nothing(client, monitored, django_user_model):
    nobody = django_user_model.objects.create_user("synthetic_em_nobody", password="x-Synthetic-1")
    login(client, nobody)
    for name, key in READ_PAGES:
        args = [monitored[key].pk] if key else []
        assert client.get(reverse(name, args=args)).status_code == 403, name


@pytest.mark.parametrize(
    ("name", "key", "allowed"),
    [
        ("monitoring:point_new", None, "author"),
        ("monitoring:point_retire", "point", "author"),
        ("monitoring:limits_new", "point", "author"),
        ("monitoring:sample_new", None, "analyst"),
        ("monitoring:investigation_new", None, "author"),
        ("monitoring:investigation_findings", "investigation", "author"),
        ("monitoring:investigation_excursions", "investigation", "author"),
    ],
)
def test_forms_are_refused_to_other_roles(client, monitored, name, key, allowed):
    args = [monitored[key].pk] if key else []
    for role in ("analyst", "reviewer", "author", "admin", "auditor"):
        login(client, monitored["people"][role])
        response = client.get(reverse(name, args=args))
        if role == allowed:
            assert response.status_code in (200, 302), (name, role)
        else:
            assert response.status_code == 403, (name, role)


def test_quality_creates_a_point_and_drafts_and_approves_its_limits(client, people, plain_static):
    login(client, people["author"])
    response = client.post(
        reverse("monitoring:point_new"),
        {
            "code": "SYN-WFI-01",
            "name": "Synthetic WFI outlet",
            "area": "Synthetic WFI loop",
            "kind": "water",
            "description": "",
            "reason": "Synthetic monitoring plan",
        },
    )
    point = Point.objects.get(code="SYN-WFI-01")
    assert response.status_code == 302 and response.url == reverse(
        "monitoring:point_detail", args=[point.pk]
    )
    response = client.post(
        reverse("monitoring:limits_new", args=[point.pk]),
        {"classification": "", "rationale": "Synthetic limits", "reason": "Synthetic"},
    )
    limits = Limits.objects.get(point=point)
    assert response.status_code == 302
    line_url = reverse("monitoring:line_new", args=[limits.pk])
    response = client.post(
        line_url,
        {
            "expected_revision": limits.revision,
            "code": "toc",
            "name": "Total organic carbon",
            "unit": "ppb",
            "result_type": "numeric",
            "direction": "max",
            "alert": "400",
            "action": "300",
            "occupancy": "any",
            "reason": "Synthetic",
        },
    )
    assert response.status_code == 422
    assert "The alert level is below the action limit." in response.text
    response = client.post(
        line_url,
        {
            "expected_revision": limits.revision,
            "code": "toc",
            "name": "Total organic carbon",
            "unit": "ppb",
            "result_type": "numeric",
            "direction": "max",
            "alert": "300",
            "action": "500",
            "occupancy": "any",
            "reason": "Synthetic",
        },
    )
    assert response.status_code == 302
    limits.refresh_from_db()
    # The drafter sees why they cannot approve; the approval page refuses them.
    page = client.get(reverse("monitoring:limits_detail", args=[limits.pk]))
    assert services.INDEPENDENT_APPROVAL in page.text
    assert client.get(reverse("monitoring:limits_approve", args=[limits.pk])).status_code == 403
    login(client, people["approver"])
    response = client.post(
        reverse("monitoring:limits_approve", args=[limits.pk]),
        {
            "expected_revision": limits.revision,
            "reason": "Synthetic review of the limits",
            "pin": PIN,
            "signature_username": people["approver"].username,
        },
    )
    assert response.status_code == 302
    limits.refresh_from_db()
    assert limits.state == Limits.State.APPROVED


def test_a_draft_parameter_is_removed_with_a_reason(client, people, plain_static):
    point, limits = make_point(people, approved=False)
    line = LimitLine.objects.get(limits=limits)
    limits.refresh_from_db()
    login(client, people["author"])
    url = reverse("monitoring:line_remove", args=[limits.pk, line.pk])
    assert client.get(url).status_code == 200
    response = client.post(url, {"expected_revision": limits.revision, "reason": "Synthetic"})
    assert response.status_code == 302
    assert not LimitLine.objects.filter(limits=limits).exists()


def test_an_analyst_logs_a_sample_and_records_its_readings(client, people, plain_static):
    point, limits = make_point(people)
    login(client, people["analyst"])
    form = client.get(reverse("monitoring:sample_new") + f"?point={point.pk}")
    assert form.status_code == 200
    # The form takes whole minutes: the next one, so the version approved now is in force.
    taken = (timezone.localtime() + timedelta(minutes=1)).strftime("%Y-%m-%dT%H:%M")
    response = client.post(
        reverse("monitoring:sample_new"),
        {
            "point": point.pk,
            "taken_at": taken,
            "taken_by": people["analyst"].pk,
            "occupancy": "in_operation",
            "note": "Synthetic",
        },
    )
    sample = Sample.objects.get(point=point)
    assert response.status_code == 302
    page = client.get(reverse("monitoring:sample_detail", args=[sample.pk]))
    assert "Record readings" in page.text
    line = LimitLine.objects.get(limits=limits)
    url = reverse("monitoring:readings_record", args=[sample.pk])
    assert f"value_{line.pk}" in client.get(url).text
    response = client.post(
        url,
        {
            "expected_revision": sample.revision,
            f"qualifier_{line.pk}": "",
            f"value_{line.pk}": "7",
            "no_reading": "",
        },
    )
    assert response.status_code == 302
    page = client.get(reverse("monitoring:sample_detail", args=[sample.pk]))
    assert "Beyond the alert level" in page.text
    reading = Reading.objects.get(sample=sample)
    sample.refresh_from_db()
    response = client.post(
        reverse("monitoring:reading_correct", args=[sample.pk, reading.pk]),
        {
            "expected_revision": sample.revision,
            "qualifier": "",
            "value": "2",
            "reason": "Synthetic: misread colony count",
        },
    )
    assert response.status_code == 302
    page = client.get(reverse("monitoring:sample_detail", args=[sample.pk]))
    assert "Corrected" in page.text and "Within the limits" in page.text
    # The analyst who recorded it is not offered the review; a reviewer signs it.
    assert client.get(reverse("monitoring:sample_review", args=[sample.pk])).status_code == 403
    login(client, people["reviewer"])
    page = client.get(reverse("monitoring:sample_detail", args=[sample.pk]))
    assert "Review sample" in page.text
    sample.refresh_from_db()
    response = client.post(
        reverse("monitoring:sample_review", args=[sample.pk]),
        {
            "expected_revision": sample.revision,
            "reason": "Synthetic review",
            "pin": PIN,
            "signature_username": people["reviewer"].username,
        },
    )
    assert response.status_code == 302
    sample.refresh_from_db()
    assert sample.state == Sample.State.REVIEWED
    assert ElectronicSignature.objects.filter(
        object_type="monitoring.sample", object_id=str(sample.pk), meaning="reviewed"
    ).exists()


def test_readings_refuse_a_count_that_is_not_whole(client, people, plain_static):
    point, limits = make_point(people)
    sample = log(people, point)
    line = LimitLine.objects.get(limits=limits)
    login(client, people["analyst"])
    response = client.post(
        reverse("monitoring:readings_record", args=[sample.pk]),
        {"expected_revision": sample.revision, f"value_{line.pk}": "2.5"},
    )
    assert response.status_code == 422
    assert "A count is a whole number, 0 or more." in response.text
    assert not Reading.objects.exists()


def test_quality_investigates_and_another_concludes(client, monitored):
    people = monitored["people"]
    investigation = monitored["investigation"]
    detail = reverse("monitoring:investigation_detail", args=[investigation.pk])
    login(client, people["author"])
    response = client.post(
        reverse("monitoring:investigation_findings", args=[investigation.pk]),
        {
            "expected_revision": investigation.revision,
            "laboratory_check": "Synthetic: no sampling error found.",
            "identification": "Synthetic: Bacillus sp.",
            "cause": "Synthetic: an unplanned intervention.",
            "effect": "Synthetic: no lot exposed in the period.",
            "actions": "Synthetic: operators retrained.",
            "quality_reference": "SYN-DEV-2",
            "impact_assessment": "",
            "reason": "Synthetic findings",
        },
    )
    assert response.status_code == 302
    page = client.get(detail)
    assert services.INDEPENDENT_CONCLUSION in page.text
    login(client, people["approver"])
    page = client.get(detail)
    assert "Conclude investigation" in page.text
    investigation.refresh_from_db()
    response = client.post(
        reverse("monitoring:investigation_conclude", args=[investigation.pk]),
        {
            "expected_revision": investigation.revision,
            "reason": "Synthetic conclusion",
            "pin": PIN,
            "signature_username": people["approver"].username,
            "outcome": "confirmed",
            "conclusion": "Synthetic: confirmed and corrected.",
            "isolates": isolates.seen(services.covered_samples(investigation)),
        },
    )
    assert response.status_code == 302
    investigation.refresh_from_db()
    assert investigation.state == Investigation.State.CONCLUDED
    assert "Confirmed" in client.get(detail).text


def test_an_investigation_is_opened_from_the_point(client, people, plain_static):
    point, _ = make_point(people)
    sample = log(people, point)
    read(people, sample, {"viable-air": ("", "11")})
    login(client, people["author"])
    page = client.get(reverse("monitoring:point_detail", args=[point.pk]))
    assert "Excursions not investigated" in page.text and "Investigate excursions" in page.text
    url = reverse("monitoring:investigation_new") + f"?point={point.pk}"
    reading = Reading.objects.get(sample=sample)
    form = client.get(url)
    assert form.status_code == 200 and "checked" in form.text
    response = client.post(url, {"excursions": [reading.pk], "reason": "Synthetic"})
    assert response.status_code == 302
    assert Investigation.objects.get().covered.get().reading == reading


def test_reminders_list_excursions_not_investigated(client, people, plain_static):
    point, _ = make_point(people)
    sample = log(people, point)
    read(people, sample, {"viable-air": ("", "8")})
    login(client, people["analyst"])
    page = client.get(reverse("planning:reminders") + "?kind=monitoring")
    assert page.status_code == 200
    assert sample.identifier in page.text and "Not investigated" in page.text
    reading = Reading.objects.get(sample=sample)
    services.open_investigation(actor=people["author"], readings=[reading.pk], reason="Synthetic")
    page = client.get(reverse("planning:reminders") + "?kind=monitoring")
    assert sample.identifier not in page.text


def test_a_retired_point_offers_no_sample(client, people, plain_static):
    point, _ = make_point(people)
    login(client, people["author"])
    response = client.post(
        reverse("monitoring:point_retire", args=[point.pk]),
        {"expected_revision": point.revision, "reason": "Synthetic: room closed"},
    )
    assert response.status_code == 302
    login(client, people["analyst"])
    page = client.get(reverse("monitoring:point_detail", args=[point.pk]))
    assert "Retired" in page.text and "Log sample" not in page.text


def test_sample_filters(client, monitored):
    login(client, monitored["people"]["auditor"])
    url = reverse("monitoring:sample_list")
    assert monitored["sample"].identifier in client.get(url + "?level=action").text
    assert monitored["sample"].identifier not in client.get(url + "?level=alert").text
    assert monitored["sample"].identifier in client.get(url + "?status=reviewed").text
    assert (
        monitored["sample"].identifier
        in client.get(url + f"?q={monitored['sample'].identifier}").text
    )
    points = reverse("monitoring:point_list")
    assert monitored["point"].code not in client.get(points + "?status=excursions").text
    excursions = reverse("monitoring:excursion_list")
    assert monitored["sample"].identifier in client.get(excursions + "?status=investigating").text
    assert monitored["sample"].identifier not in client.get(excursions + "?status=open").text


def test_a_qualifier_needs_its_value(client, people, plain_static):
    point, limits = make_point(people)
    sample = log(people, point)
    line = LimitLine.objects.get(limits=limits)
    login(client, people["analyst"])
    response = client.post(
        reverse("monitoring:readings_record", args=[sample.pk]),
        {"expected_revision": sample.revision, f"qualifier_{line.pk}": "<"},
    )
    assert response.status_code == 422
    assert "Enter the value it is reported against." in response.text


def test_searching_investigations_by_point_keeps_their_counts(client, people, plain_static):
    first, _ = make_point(people)
    second, _ = make_point(people, code="SYN-B-09")
    readings = []
    for point in (first, second):
        sample = log(people, point)
        read(people, sample, {"viable-air": ("", "12")})
        readings.append(Reading.objects.get(sample=sample).pk)
    services.open_investigation(actor=people["author"], readings=readings, reason="Synthetic")
    login(client, people["auditor"])
    page = client.get(reverse("monitoring:investigation_list") + "?q=SYN-B-09")
    assert "and 1 more" in page.text
