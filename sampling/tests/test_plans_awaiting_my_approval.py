"""The "Awaiting my approval" queue of sampling plans: the person rules of the catalog approve
service (author, editor; holding several roles never lifts them), the quality role, what no
longer waits, ``waiting_since``, and the plan list filter that shows exactly the queue's rows.
Synthetic data, PostgreSQL."""

import pytest
from django.db import transaction
from django.urls import reverse

from catalog.tests.factories import approve, material, window
from core.audit import record_event
from sampling import services
from sampling.views import plans_to_approve

from .test_services import plan_revision

pytestmark = pytest.mark.django_db(transaction=True)


def pks(queryset):
    return set(queryset.values_list("pk", flat=True))


def test_plan_queue_applies_the_approval_person_rules(people):
    mat = material(people["author"])
    first = plan_revision(people["dual"], mat)
    start, end = window()
    later = services.new_plan_revision(
        actor=people["author"],
        plan=first.plan,
        basis="sqrt_plus_one",
        minimum_quantity="50",
        quantity_unit="g",
        instructions="Sample from the top third.",
        rationale="Synthetic second draft.",
        effective_from=start,
        effective_until=end,
        reason="Second draft",
    )
    # The first draft's author holds quality, analyst and reviewer: only the later draft waits.
    assert plans_to_approve(people["dual"]).get().waiting_since == later.created_at
    assert plans_to_approve(people["approver"]).get().waiting_since == first.created_at
    # The later draft's author may approve the first one only.
    assert plans_to_approve(people["author"]).get().waiting_since == first.created_at
    # Plan drafts have no edit service yet; any event other than a signature counts as an edit.
    with transaction.atomic():
        record_event(
            actor=people["approver"],
            action="sampling_plan_revision.edited",
            obj=first,
            reason="Synthetic edit",
        )
    assert plans_to_approve(people["approver"]).get().waiting_since == later.created_at
    approve(later, people["approver"])
    assert not plans_to_approve(people["approver"]).exists()  # edited the first, approved later
    for role in ("analyst", "reviewer", "admin", "auditor"):
        assert not plans_to_approve(people[role]).exists()


def test_approved_plan_versions_no_longer_wait(people):
    draft = plan_revision(people["author"], material(people["author"]))
    assert pks(plans_to_approve(people["approver"])) == {draft.plan_id}
    approve(draft, people["approver"])
    assert not plans_to_approve(people["dual"]).exists()


def test_plan_list_filtered_awaiting_my_approval_shows_exactly_the_queue(client, people):
    mat = material(people["author"])
    plan_revision(people["author"], mat)
    plan_revision(people["approver"], mat, stage="finished")
    url = reverse("sampling:plans")
    for who in ("approver", "dual", "analyst"):
        client.force_login(people[who])
        page = client.get(url, {"status": "mine"}).context["page_obj"]
        assert page.paginator.count == plans_to_approve(people[who]).count()
    client.force_login(people["approver"])
    assert client.get(url, {"status": "mine"}).context["page_obj"].paginator.count == 1
    assert client.get(url, {"status": "draft"}).context["page_obj"].paginator.count == 2
    assert (
        client.get(url, {"status": "mine", "q": "finished"}).context["page_obj"].paginator.count
        == 0
    )
    assert client.get(url, {"status": "unknown"}).context["page_obj"].paginator.count == 2
    assert "Awaiting my approval" in client.get(url).content.decode()
