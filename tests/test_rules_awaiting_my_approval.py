"""The "Awaiting my approval" queue of rule set versions: the person rule of the rule approval
(the author, holding several roles or not), the quality role, what no longer waits,
``waiting_since``, and the rule set page's Status filter that shows exactly the queue's rows.
Synthetic data, PostgreSQL."""

from datetime import timedelta

import pytest
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.urls import reverse
from django.utils import timezone

from core.models import AuditEvent, RuleSet
from core.services import save_rule
from core.views import rules_to_approve
from tests.test_core import approve
from tests.test_core import people as people  # noqa: F401
from tests.test_core import rule as rule  # noqa: F401

pytestmark = pytest.mark.django_db(transaction=True)


def draft(author, code):
    return save_rule(
        actor=author,
        code=code,
        segment="chemical",
        policy={
            "required_tests": ["identity"],
            "review_meaning": "reviewed",
            "disposition_meaning": "approved",
        },
        effective_from=timezone.now() - timedelta(hours=1),
        effective_until=timezone.now() + timedelta(days=365),
        reason="Synthetic draft",
    )


def test_rule_queue_applies_the_author_rule_and_the_quality_role(people, rule):
    author, other = people
    for role in ("analyst", "reviewer"):  # several roles never lift the author rule
        author.groups.add(Group.objects.get_or_create(name=role)[0])
    assert not rules_to_approve(author).exists()
    mine = rules_to_approve(other).get()
    created = AuditEvent.objects.get(action="rule.created", object_id=str(rule.pk))
    assert mine.pk == rule.pk and mine.waiting_since == created.occurred_at
    other.groups.set([Group.objects.get_or_create(name="reviewer")[0]])
    assert not rules_to_approve(other).exists()


def test_approved_rule_no_longer_waits_and_a_version_without_event_waits_from_its_start(
    people, rule
):
    author, other = people
    approve(rule, other)
    assert not rules_to_approve(other).exists()
    legacy = RuleSet.objects.create(
        code="synthetic-legacy",
        segment="chemical",
        policy=rule.policy,
        author=author,
        effective_from=timezone.now() - timedelta(days=2),
    )
    assert rules_to_approve(other).get().waiting_since == legacy.effective_from


def test_rule_page_filtered_awaiting_my_approval_shows_exactly_the_queue(client, people, rule):
    author, other = people
    own = draft(other, "synthetic-own")
    approved = draft(author, "synthetic-approved")
    approve(approved, other)
    url = reverse("core:rules")
    for user in people:
        client.force_login(user)
        shown = client.get(url, {"status": "mine"}).context["revisions"]
        assert [r.pk for r in shown] == list(rules_to_approve(user).values_list("pk", flat=True))
    client.force_login(other)
    assert [r.pk for r in client.get(url, {"status": "mine"}).context["revisions"]] == [rule.pk]
    assert {r.pk for r in client.get(url, {"status": "draft"}).context["revisions"]} == {
        rule.pk,
        own.pk,
    }
    assert [r.pk for r in client.get(url, {"status": "approved"}).context["revisions"]] == [
        approved.pk
    ]
    assert len(client.get(url, {"status": "unknown"}).context["revisions"]) == 3
    page = client.get(url).content.decode()
    assert "Awaiting my approval" in page
    reviewer = get_user_model().objects.create_user(username="reviewer-only")
    reviewer.groups.add(Group.objects.get_or_create(name="reviewer")[0])
    client.force_login(reviewer)
    empty = client.get(url, {"status": "mine"}).content.decode()
    assert "No rule revisions match these filters" in empty
