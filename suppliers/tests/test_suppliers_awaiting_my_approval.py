"""The supplier list's Status filter: "Qualification awaiting approval" holds every supplier with
a qualification waiting for its signature, and "Awaiting my approval" only those the signed-in
quality person may approve, whatever other roles they hold (synthetic data only)."""

from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied
from django.urls import reverse
from django.utils import timezone

from catalog.tests.factories import PIN, material
from suppliers import qualification as qualifying
from suppliers.models import SupplierQualification
from suppliers.services import create_supplier
from suppliers.views import suppliers_to_approve

pytestmark = pytest.mark.django_db(transaction=True)


def supplier(people, code):
    return create_supplier(
        actor=people["author"],
        code=code,
        name="Synthetic Ingredients Supply",
        location="Synthetic Town, Nowhere",
        reason="Synthetic supplier",
    )


def evidence(actor, source, item):
    """Recorded evidence awaiting approval. Made directly: the scope check against the
    material's approved specifications is not what this list filters on."""
    today = timezone.localdate()
    return SupplierQualification.objects.create(
        supplier=source,
        material=item,
        test_codes=["assay"],
        basis="Three synthetic lots tested in full and compared with the certificates",
        evidence_ref="SQR-SYN-001 rev 1",
        valid_from=today - timedelta(days=30),
        valid_until=today + timedelta(days=300),
        recorded_by=actor,
    )


def sign(actor, record):
    return qualifying.approve_qualification(
        actor=actor, pin=PIN, qualification=record, expected_revision=record.revision, reason="OK"
    )


def shown(client, user, status):
    client.force_login(user)
    response = client.get(reverse("suppliers:list"), {"status": status})
    assert response.status_code == 200
    page = response.context["page_obj"]
    return page.paginator.count, {row.pk for row in page.object_list}


def test_awaiting_my_approval_holds_the_suppliers_i_may_approve(client, people):
    dual = people["dual"]  # quality, analyst and reviewer
    author = people["author"]
    item = material(author)
    waiting = supplier(people, "sup-syn-wait")
    first = evidence(author, waiting, item)
    evidence(author, waiting, item)
    mixed = supplier(people, "sup-syn-mixed")
    evidence(dual, mixed, item)
    later = evidence(author, mixed, item)
    own = supplier(people, "sup-syn-own")
    own_record = evidence(dual, own, item)
    signed = supplier(people, "sup-syn-signed")
    sign(people["approver"], evidence(author, signed, item))
    revoked = supplier(people, "sup-syn-revoked")
    gone = sign(people["approver"], evidence(author, revoked, item))
    qualifying.revoke_qualification(
        actor=author, pin=PIN, qualification=gone, expected_revision=gone.revision, reason="End"
    )
    supplier(people, "sup-syn-none")

    found = suppliers_to_approve(dual)
    assert {row.code for row in found} == {"sup-syn-wait", "sup-syn-mixed"}
    # The earliest of those the person may approve; their own earlier one is not theirs.
    assert {row.code: row.waiting_since for row in found} == {
        "sup-syn-wait": first.recorded_at,
        "sup-syn-mixed": later.recorded_at,
    }
    assert shown(client, dual, "mine") == (found.count(), {row.pk for row in found})
    assert {row.code for row in suppliers_to_approve(author)} == {"sup-syn-mixed", "sup-syn-own"}
    assert shown(client, dual, "waiting") == (3, {waiting.pk, mixed.pk, own.pk})

    # Readers without the quality role see the list but have nothing of their own to approve.
    for name in ("analyst", "reviewer"):
        assert not suppliers_to_approve(people[name]).exists()
    assert shown(client, people["analyst"], "mine") == (0, set())
    assert shown(client, people["analyst"], "waiting")[0] == 3
    # An unknown status lists every supplier.
    assert shown(client, people["analyst"], "unknown")[0] == 6
    author.is_active = False
    author.save(update_fields=["is_active"])
    assert not suppliers_to_approve(author).exists()

    with pytest.raises(PermissionDenied, match="evidence you recorded"):
        sign(dual, own_record)


def test_status_filter_is_rendered_with_its_choices(client, people):
    client.force_login(people["analyst"])
    body = client.get(reverse("suppliers:list"), {"status": "mine"}).content.decode()
    for label in ("All statuses", "Qualification awaiting approval", "Awaiting my approval"):
        assert label in body
    assert "Clear all" in body
