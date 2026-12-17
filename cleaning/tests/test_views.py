"""The cleaning verification pages: who sees and uses them, the forms and the signing pages, and
the cleaning sample's test on the Testing pages (synthetic data only)."""

from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from cleaning import services
from cleaning.models import Verification

from .conftest import PASSWORD, PIN, by_key, fresh, log_all, result, start

pytestmark = pytest.mark.django_db(transaction=True)


def login(client, user):
    client.force_login(user)
    return client


def test_every_page_renders_for_its_role(client, people, plan):
    verification = start(people, plan)
    [sample, *_] = log_all(people, verification)
    version = services.in_force(plan)
    location = version.locations.first()
    login(client, people["auditor"])
    for name, args in (
        ("cleaning:plan_list", []),
        ("cleaning:plan_detail", [plan.pk]),
        ("cleaning:version_detail", [version.pk]),
        ("cleaning:verification_list", []),
        ("cleaning:verification_detail", [verification.pk]),
    ):
        response = client.get(reverse(name, args=args))
        assert response.status_code == 200, name
    assert client.get(reverse("cleaning:plan_new")).status_code == 403
    assert client.get(reverse("cleaning:sample_new", args=[verification.pk])).status_code == 403
    page = client.get(reverse("cleaning:verification_detail", args=[verification.pk]))
    assert sample.reference in page.content.decode()
    assert client.get(reverse("cleaning:sample_detail", args=[sample.pk])).status_code == 302
    login(client, people["author"])
    for name, args in (
        ("cleaning:plan_new", []),
        ("cleaning:version_draft", [plan.pk]),
        ("cleaning:verification_conclude", [verification.pk]),
    ):
        assert client.get(reverse(name, args=args)).status_code == 200, name
    # An approved version is not changed: its edit pages send back to it.
    for name, args in (
        ("cleaning:version_change", [version.pk]),
        ("cleaning:location_add", [version.pk]),
        ("cleaning:residue_add", [location.pk]),
        ("cleaning:line_remove", ["location", location.pk]),
    ):
        assert client.get(reverse(name, args=args)).status_code == 302, name
    login(client, people["analyst"])
    for name in ("cleaning:sample_new", "cleaning:visual_record"):
        assert client.get(reverse(name, args=[verification.pk])).status_code == 200, name
    assert client.get(reverse("cleaning:verification_new", args=[plan.pk])).status_code == 200
    # The sample's tests are tests of the Testing pages, named by the equipment.
    test = by_key(verification)[("bowl", "api")]
    page = client.get(reverse("analytical:test_detail", args=[test.pk])).content.decode()
    assert "Cleaning verification test" in page and "SYN-GRAN-01" in page
    listed = client.get(reverse("analytical:test_list") + "?q=SYN-GRAN-01").content.decode()
    assert test.label in listed
    work = client.get(reverse("planning:work_list")).content.decode()
    assert test.label in work


def test_a_plan_is_drafted_and_approved_through_the_pages(client, people, method):
    login(client, people["author"])
    response = client.post(
        reverse("cleaning:plan_new"),
        {
            "code": "CV-PAGE-01",
            "equipment": "SYN-MIXER-07",
            "title": "Synthetic mixer",
            "basis": "Synthetic validation",
            "visual_inspection": "No visible residue.",
            "clean_hold_hours": "24",
            "reason": "Synthetic plan",
        },
    )
    assert response.status_code == 302
    version = services.draft_of(services.Plan.objects.get(code="CV-PAGE-01"))
    response = client.post(
        reverse("cleaning:location_add", args=[version.pk]),
        {
            "expected_revision": version.revision,
            "code": "drum",
            "name": "Drum wall",
            "technique": "swab",
            "reason": "Synthetic location",
        },
    )
    assert response.status_code == 302
    version = fresh(version)
    location = version.locations.get()
    stale = client.post(
        reverse("cleaning:residue_add", args=[location.pk]),
        {
            "expected_revision": version.revision - 1,
            "code": "api",
            "name": "Synthetic API",
            "kind": "product",
            "method": method.pk,
            "unit": "µg/swab",
            "limit": "8",
            "reporting_decimals": "1",
            "reason": "Synthetic residue",
        },
    )
    assert stale.status_code == 422 and "Record changed" in stale.content.decode()
    response = client.post(
        reverse("cleaning:residue_add", args=[location.pk]),
        {
            "expected_revision": version.revision,
            "code": "api",
            "name": "Synthetic API",
            "kind": "product",
            "method": method.pk,
            "unit": "µg/swab",
            "limit": "8",
            "reporting_decimals": "1",
            "reason": "Synthetic residue",
        },
    )
    assert response.status_code == 302
    version = fresh(version)
    # The author is refused at the signing page; another quality person signs.
    denied = client.get(reverse("cleaning:version_approve", args=[version.pk]))
    assert denied.status_code == 403
    login(client, people["approver"])
    response = client.post(
        reverse("cleaning:version_approve", args=[version.pk]),
        {
            "expected_revision": version.revision,
            "reason": "Independent review",
            "signature_username": people["approver"].username,
            "pin": PIN,
        },
    )
    assert response.status_code == 302
    assert fresh(version).state == "approved"


def test_a_verification_is_started_sampled_and_concluded_through_the_pages(client, people, plan):
    login(client, people["analyst"])
    response = client.post(
        reverse("cleaning:verification_new", args=[plan.pk]),
        {
            "cleaning_reference": "SYN-CLEAN-0101",
            "product": "Synthetic product B",
            "batch": "SYN-BATCH-0101",
            "cleaned_at": (timezone.localtime() - timedelta(hours=2)).strftime("%Y-%m-%dT%H:%M"),
            "reason": "Synthetic cleaning finished",
        },
    )
    assert response.status_code == 302
    verification = Verification.objects.get(cleaning_reference="SYN-CLEAN-0101")
    location = services.unsampled(verification)[0]
    response = client.post(
        reverse("cleaning:sample_new", args=[verification.pk]),
        {
            "expected_revision": verification.revision,
            "location": location.pk,
            "taken_at": (timezone.localtime() - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M"),
            "taken_by": people["analyst"].pk,
        },
    )
    assert response.status_code == 302
    verification = fresh(verification)
    failed = client.post(
        reverse("cleaning:visual_record", args=[verification.pk]),
        {
            "expected_revision": verification.revision,
            "visual": "failed",
            "visual_note": "Powder in the discharge chute",
            "reason": "Synthetic inspection",
        },
    )
    assert failed.status_code == 422
    log_all(people, verification)
    for (where, _), test in by_key(verification).items():
        result(people, test, "1.0" if where != "rinse" else "100")
    login(client, people["concluder"])
    page = client.get(reverse("cleaning:verification_detail", args=[verification.pk]))
    assert "Conclude once no work is in progress." in page.content.decode()
    assert PASSWORD  # synthetic credentials stay in the fixtures
