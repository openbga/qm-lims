"""The plate count of a method version: set on a draft, checked and frozen at approval, and
frozen into the test requirement as oq.test-requirement/5."""

from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.urls import reverse

from analytical.contracts import parse_requirement
from catalog import services
from catalog.models import MethodRevision
from core.models import AuditEvent

from .factories import approve, count_line, material, method_revision, specification
from .test_calculations import calculated
from .test_file_import import set_import

pytestmark = pytest.mark.django_db(transaction=True)

TAMC = {
    "medium": "Synthetic casein soya bean digest agar",
    "plates": 2,
    "count_limit": 250,
    "temperature_low": Decimal("30"),
    "temperature_high": Decimal("35"),
    "min_hours": 72,
    "max_hours": 120,
}


def set_count(actor, revision, **changes):
    return services.set_plate_count(
        actor=actor, revision=revision, reason="Harmonised plate count", **{**TAMC, **changes}
    )


def test_set_on_a_draft_is_audited_frozen_and_copied(people):
    revision = method_revision(people["author"], code="tamc")
    before = revision.revision
    locked = set_count(people["author"], revision)
    assert locked.revision == before + 1
    assert locked.plate_count == {
        "schema": "oq.plate-count/1",
        "medium": "Synthetic casein soya bean digest agar",
        "plates": 2,
        "count_limit": 250,
        "temperature_low": "30",
        "temperature_high": "35",
        "min_hours": 72,
        "max_hours": 120,
    }
    event = AuditEvent.objects.get(action="method_revision.plate_count_set")
    assert event.after == locked.plate_count and event.reason == "Harmonised plate count"
    approved = approve(locked, people["approver"])
    assert approved.approved_content["plate_count"] == locked.plate_count
    with pytest.raises(DatabaseError), transaction.atomic():
        MethodRevision.objects.filter(pk=approved.pk).update(plate_count=None)
    with pytest.raises(ValidationError, match="Only draft"):
        set_count(people["author"], approved)
    following = method_revision(people["author"], code="tamc", method=approved.method)
    assert following.plate_count == locked.plate_count
    # A version without a plate count keeps its content (and hash) as before.
    plain = method_revision(people["author"], code="plain")
    assert "plate_count" not in plain.content()


def test_only_quality_sets_or_clears(people):
    revision = method_revision(people["author"], code="tamc")
    for who in ("analyst", "reviewer", "admin", "auditor"):
        with pytest.raises(PermissionDenied):
            set_count(people[who], revision)
    set_count(people["author"], revision)
    with pytest.raises(PermissionDenied):
        services.clear_plate_count(actor=people["analyst"], revision=revision, reason="No")
    cleared = services.clear_plate_count(actor=people["author"], revision=revision, reason="No")
    assert cleared.plate_count is None
    assert AuditEvent.objects.filter(action="method_revision.plate_count_cleared").exists()
    with pytest.raises(ValidationError, match="no plate count"):
        services.clear_plate_count(actor=people["author"], revision=revision, reason="No")


@pytest.mark.parametrize(
    ("changes", "message"),
    [
        ({"plates": 0}, "Plates at each dilution"),
        ({"temperature_low": Decimal("36")}, "temperature range"),
        ({"max_hours": 24}, "latest reading cannot come before"),
        ({"medium": ""}, "Name the medium"),
    ],
)
def test_invalid_plate_counts_are_refused(people, changes, message):
    revision = method_revision(people["author"], code="tamc")
    with pytest.raises(ValidationError, match=message):
        set_count(people["author"], revision, **changes)
    assert MethodRevision.objects.get(pk=revision.pk).plate_count is None


def test_approval_refuses_a_calculation_or_a_file_import_beside_it(people):
    revision = set_count(people["author"], calculated(people["author"]))
    with pytest.raises(ValidationError, match="Plate count: .*no calculation"):
        approve(revision, people["approver"])
    with_file = set_import(
        people["author"],
        method_revision(people["author"], code="tamc-file"),
        columns={"value": "Count"},
    )
    with_file = set_count(people["author"], with_file)
    assert "no file import" in services.plate_count_problems(with_file)[0]


def test_the_lines_of_a_plate_count_are_counts_in_cfu(people):
    mat = material(people["author"])
    tamc = approve(
        set_count(people["author"], method_revision(people["author"], "tamc")), people["approver"]
    )
    _, revision = specification(people["author"], mat)
    count_line(people["author"], revision, tamc.method, unit="CFU/mL", high="100")
    approve(revision, people["approver"])
    other = material(people["author"], code="syn-api-002")
    _, wrong = specification(people["author"], other, code="spec-wrong")
    count_line(people["author"], wrong, tamc.method, unit="count")
    with pytest.raises(ValidationError, match="must be a count in CFU/g or CFU/mL"):
        approve(wrong, people["approver"])


def test_the_plate_count_is_frozen_into_the_test_requirement_as_v5(people):
    mat = material(people["author"])
    tamc = approve(
        set_count(people["author"], method_revision(people["author"], "tamc")), people["approver"]
    )
    _, revision = specification(people["author"], mat)
    count_line(people["author"], revision, tamc.method, high="2000")
    approve(revision, people["approver"])
    resolved = services.resolve_requirements(material=mat, stage="incoming")
    (line,) = resolved["tests"]
    payload = services.test_requirement(line, "catalog:x@v1")
    assert payload["schema"] == "oq.test-requirement/5"
    assert payload["method"]["plate_count"]["count_limit"] == 250
    assert payload["method"]["calculation"] is None
    spec = parse_requirement(payload)
    assert spec.plate_count.medium == "Synthetic casein soya bean digest agar"
    assert (spec.plate_count.min_hours, spec.plate_count.max_hours) == (72, 120)
    # A requirement counted on plates must be a count in CFU.
    with pytest.raises(ValidationError, match="counted on plates must be a count"):
        parse_requirement({**payload, "result_type": "numeric"})
    broken = {**payload, "method": {**payload["method"], "plate_count": {"schema": "x"}}}
    with pytest.raises(ValidationError, match="plate count is invalid"):
        parse_requirement(broken)


# Pages -----------------------------------------------------------------------------------------


def test_pages_set_show_and_clear_the_plate_count(client, people):
    revision = method_revision(people["author"], code="web-tamc")
    client.force_login(people["author"])
    detail_url = reverse("catalog:method", args=[revision.method_id])
    detail = client.get(detail_url).content.decode()
    assert "No plate count" in detail
    setter = reverse("catalog:plate_count_set", args=[revision.pk])
    assert setter in detail
    assert client.get(setter).status_code == 200
    body = {
        "medium": "Synthetic Sabouraud dextrose agar",
        "plates": "2",
        "count_limit": "50",
        "temperature_low": "20",
        "temperature_high": "25",
        "min_hours": "120",
        "max_hours": "168",
        "reason": "Yeasts and moulds",
    }
    response = client.post(setter, {**body, "max_hours": "100"})
    assert response.status_code == 422
    assert "latest reading cannot come before" in response.content.decode()
    assert client.post(setter, body).status_code == 302
    detail = client.get(detail_url).content.decode()
    assert "Synthetic Sabouraud dextrose agar" in detail
    assert "fewer than 50 colonies" in detail and "20 to 25 °C" in detail
    assert 'value="Synthetic Sabouraud dextrose agar"' in client.get(setter).content.decode()
    clear = reverse("catalog:plate_count_clear", args=[revision.pk])
    revision.refresh_from_db()
    response = client.post(clear, {"expected_revision": revision.revision, "reason": "Not micro"})
    assert response.status_code == 302
    assert MethodRevision.objects.get(pk=revision.pk).plate_count is None
    approved = approve(revision, people["approver"])
    assert client.get(reverse("catalog:plate_count_set", args=[approved.pk])).status_code == 302
    client.force_login(people["analyst"])
    assert client.get(setter).status_code == 403
