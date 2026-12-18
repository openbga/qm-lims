"""Reference behaviour for the read-only assistant study in docs/assistant-access.md.

Exercise the actual staff page. The role check alone cannot substitute for the request checks.
No assistant connection, access token or authorization server is involved.
"""

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied
from django.urls import reverse

from accounts.services import ROLES, assign_roles
from core.audit import snapshot
from core.models import AuditEvent, ElectronicSignature
from quality import views
from tests.test_integrated_journey import integrated as integrated  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def reader(user_model, role):
    user = user_model.objects.create_user("synthetic_reader")
    user.groups.add(Group.objects.get_or_create(name=role)[0])
    return user


def detail(lot):
    return reverse("quality:lot_detail", args=[lot.pk])


@pytest.mark.parametrize("role", sorted(ROLES))
def test_the_staff_lot_read_exposes_the_proposed_facts_without_signing(
    client, django_user_model, integrated, role
):
    actor = reader(django_user_model, role)
    lot = integrated["lot"]
    client.force_login(actor)
    before = snapshot(lot)
    signatures = ElectronicSignature.objects.count()
    events = AuditEvent.objects.filter(object_type=lot._meta.label_lower, object_id=str(lot.pk))
    count = events.count()

    views.access(actor)
    response = client.get(detail(lot))
    assert response.status_code == 200
    record = response.context["lot"]
    assert (record.number, record.state, detail(record)) == (lot.number, "quarantine", detail(lot))
    assert record.number in response.content.decode()
    assert record.get_state_display() in response.content.decode()
    lot.refresh_from_db()
    assert snapshot(lot) == before
    assert ElectronicSignature.objects.count() == signatures
    assert events.count() == count


def test_removing_the_only_role_ends_access_to_an_already_read_lot(
    client, django_user_model, integrated
):
    admin = reader(django_user_model, "admin")
    actor = django_user_model.objects.create_user("synthetic_auditor")
    actor = assign_roles(actor=admin, user=actor, roles=["auditor"], reason="Synthetic review")
    lot = integrated["lot"]
    client.force_login(actor)
    assert client.get(detail(lot)).status_code == 200

    actor = assign_roles(actor=admin, user=actor, roles=[], reason="End synthetic review")
    with pytest.raises(PermissionDenied):
        views.access(actor)
    assert client.get(detail(lot)).status_code == 302
    client.force_login(actor)
    response = client.get(detail(lot))
    assert response.status_code == 403
    assert lot.number not in response.content.decode()


@pytest.mark.parametrize(
    ("required", "destination"),
    [("password", "accounts:password_change"), ("second_factor", "accounts:two_factor")],
)
def test_a_role_does_not_suffice_when_sign_in_is_incomplete(
    client, django_user_model, integrated, settings, required, destination
):
    actor = reader(django_user_model, "reviewer")
    if required == "password":
        actor.password_change_required = True
        actor.save(update_fields=["password_change_required"])
    else:
        settings.MFA_REQUIRED_ROLES = {"reviewer"}
    lot = integrated["lot"]
    client.force_login(actor)
    views.access(actor)
    response = client.get(detail(lot))
    assert response.status_code == 302 and response.url == reverse(destination)
    assert lot.number not in response.content.decode()


def test_inactive_account_or_anonymous_request_cannot_read_lot_details(
    client, django_user_model, integrated
):
    actor = reader(django_user_model, "analyst")
    lot = integrated["lot"]
    assert client.get(detail(lot)).status_code == 302
    client.force_login(actor)
    actor.is_active = False
    actor.save(update_fields=["is_active"])
    with pytest.raises(PermissionDenied):
        views.access(actor)
    response = client.get(detail(lot))
    assert response.status_code == 302
    assert lot.number not in response.content.decode()
