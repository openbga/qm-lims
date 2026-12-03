"""The most probable number as a method version's plate count: set on a draft, approved, required
of numeric test lines in MPN/g or MPN/mL, frozen into the test requirement, and its page."""

import re
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.urls import reverse

from analytical.contracts import parse_requirement
from catalog import services
from catalog.models import MethodRevision
from core.models import AuditEvent

from .factories import approve, count_line, material, method_revision, numeric_line, specification

pytestmark = pytest.mark.django_db(transaction=True)

MPN = {
    "medium": "Synthetic lauryl sulfate tryptose broth",
    "plates": 3,
    "rule": "mpn",
    "temperature_low": Decimal("34"),
    "temperature_high": Decimal("36"),
    "min_hours": 46,
    "max_hours": 50,
}


def set_mpn(actor, revision, **changes):
    return services.set_plate_count(
        actor=actor, revision=revision, reason="Most probable number", **{**MPN, **changes}
    )


def test_an_mpn_is_set_audited_approved_and_frozen(people):
    revision = method_revision(people["author"], code="coliform-mpn")
    with pytest.raises(PermissionDenied):
        set_mpn(people["analyst"], revision)
    # Fields of the rules on plates are not saved with a most probable number.
    locked = set_mpn(people["author"], revision, count_limit=250, count_low=15, count_high=300)
    assert locked.plate_count == {
        "schema": "oq.plate-count/2",
        "rule": "mpn",
        "medium": "Synthetic lauryl sulfate tryptose broth",
        "plates": 3,
        "temperature_low": "34",
        "temperature_high": "36",
        "min_hours": 46,
        "max_hours": 50,
    }
    event = AuditEvent.objects.get(action="method_revision.plate_count_set")
    assert event.after == locked.plate_count and event.reason == "Most probable number"
    approved = approve(locked, people["approver"])
    assert approved.approved_content["plate_count"] == locked.plate_count

    mat = material(people["author"])
    _, spec_revision = specification(people["author"], mat)
    numeric_line(
        people["author"],
        spec_revision,
        approved.method,
        code="coliforms",
        low=None,
        high="100",
        unit="MPN/g",
    )
    approve(spec_revision, people["approver"])
    (line,) = services.resolve_requirements(material=mat, stage="incoming")["tests"]
    payload = services.test_requirement(line, "catalog:x@v1")
    assert payload["schema"] == "oq.test-requirement/5"
    spec = parse_requirement(payload)
    assert (spec.plate_count.mpn, spec.plate_count.plates, spec.unit) == (True, 3, "MPN/g")
    with pytest.raises(ValidationError, match="most probable number must be numeric"):
        parse_requirement({**payload, "result_type": "count"})
    with pytest.raises(ValidationError, match="most probable number must be numeric"):
        parse_requirement({**payload, "unit": "CFU/g"})


@pytest.mark.parametrize(
    ("unit", "result_type"),
    [("CFU/g", "numeric"), ("MPN/g", "count"), ("%", "numeric")],
)
def test_the_lines_of_an_mpn_are_numeric_in_mpn(people, unit, result_type):
    mpn = approve(
        set_mpn(people["author"], method_revision(people["author"], "mpn")), people["approver"]
    )
    mat = material(people["author"])
    _, revision = specification(people["author"], mat)
    line = count_line if result_type == "count" else numeric_line
    line(people["author"], revision, mpn.method, code="coliforms", low=None, high="100", unit=unit)
    with pytest.raises(ValidationError, match="numeric in MPN/g or MPN/mL"):
        approve(revision, people["approver"])


def test_a_line_in_mpn_per_ml_is_approved(people):
    mpn = approve(
        set_mpn(people["author"], method_revision(people["author"], "mpn")), people["approver"]
    )
    mat = material(people["author"])
    _, revision = specification(people["author"], mat)
    numeric_line(
        people["author"],
        revision,
        mpn.method,
        code="coliforms",
        low=None,
        high="10",
        unit="MPN/mL",
    )
    assert not approve(revision, people["approver"]).is_draft


def test_invalid_mpn_counts_are_refused(people):
    revision = method_revision(people["author"], code="mpn")
    with pytest.raises(ValidationError, match="Tubes at each dilution"):
        set_mpn(people["author"], revision, plates=11)
    with pytest.raises(ValidationError, match="Choose how the count is calculated"):
        set_mpn(people["author"], revision, rule="poisson")
    assert MethodRevision.objects.get(pk=revision.pk).plate_count is None


def test_the_page_sets_and_shows_the_most_probable_number(client, people):
    revision = method_revision(people["author"], code="web-mpn")
    client.force_login(people["author"])
    setter = reverse("catalog:plate_count_set", args=[revision.pk])
    page = client.get(setter).content.decode()
    assert "Plates or tubes at each dilution" in page
    assert "Most probable number: tubes at serial dilutions" in page
    body = {
        "medium": "Synthetic lauryl sulfate tryptose broth",
        "plates": "3",
        "rule": "mpn",
        "count_limit": "250",  # left from the harmonised rule: not saved
        "temperature_low": "34",
        "temperature_high": "36",
        "min_hours": "46",
        "max_hours": "50",
        "reason": "Coliforms by most probable number",
    }
    response = client.post(setter, body)
    assert response.status_code == 302
    saved = MethodRevision.objects.get(pk=revision.pk).plate_count
    assert saved["rule"] == "mpn" and "count_limit" not in saved
    detail = client.get(reverse("catalog:method", args=[revision.method_id])).content.decode()
    assert "At least 3 at each dilution, each read as positive or negative" in detail
    assert "read 46 to 50 hours after the tubes go in" in detail
    assert "Most probable number: the concentration that makes the positive tubes" in detail
    assert "rarity index" in detail
    reopened = client.get(setter).content.decode()
    assert re.search(r'value="mpn"[^>]*checked', reopened)
