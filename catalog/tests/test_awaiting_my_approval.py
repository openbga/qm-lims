"""The "Awaiting my approval" queues of specifications, methods and method evidence: the person
rules of the approve services (author, editor, recorder; holding several roles never lifts them),
the quality role, what no longer waits, ``waiting_since``, and the list filter that shows exactly
the queue's rows. Synthetic data, PostgreSQL."""

import pytest
from django.urls import reverse

from catalog import evidence, services
from catalog.evidence_views import evidence_to_approve
from catalog.views import methods_to_approve, specifications_to_approve

from .factories import PIN, approve, material, method_revision, numeric_line, specification
from .test_method_evidence import characteristic, record

pytestmark = pytest.mark.django_db(transaction=True)

NOT_APPROVERS = ("analyst", "reviewer", "admin", "auditor")


def pks(queryset):
    return set(queryset.values_list("pk", flat=True))


@pytest.fixture
def method(people):
    """An approved method a specification line can use."""
    return approve(method_revision(people["author"]), people["approver"]).method


def mine_count(client, user, name):
    client.force_login(user)
    response = client.get(reverse(name), {"status": "mine"})
    assert response.status_code == 200
    return response.context["page_obj"].paginator.count


def test_specification_queue_applies_the_approval_person_rules(people, method):
    mat = material(people["author"])
    spec, first = specification(people["dual"], mat)
    later = services.new_specification_revision(
        actor=people["author"],
        specification=spec,
        basis="Synthetic second draft",
        effective_from=first.effective_from,
        effective_until=first.effective_until,
        reason="Second draft",
    )
    # The author of the first draft holds quality, analyst and reviewer: only the later draft
    # (by someone else) awaits them, so they wait since that one was created.
    dual = specifications_to_approve(people["dual"]).get()
    assert dual.pk == spec.pk and dual.waiting_since == later.created_at
    # Another quality person may approve both: they wait since the earliest draft.
    approver = specifications_to_approve(people["approver"]).get()
    assert approver.waiting_since == first.created_at
    # The author of the later draft edits the first one: neither draft is theirs to approve.
    numeric_line(people["author"], first, method)
    assert not specifications_to_approve(people["author"]).exists()
    for role in NOT_APPROVERS:
        assert not specifications_to_approve(people[role]).exists()
    people["approver"].is_active = False
    people["approver"].save(update_fields=["is_active"])
    assert not specifications_to_approve(people["approver"]).exists()


def test_approved_and_withdrawn_specification_versions_no_longer_wait(people, method):
    mat = material(people["author"])
    spec, draft = specification(people["author"], mat)
    numeric_line(people["author"], draft, method)
    assert pks(specifications_to_approve(people["approver"])) == {spec.pk}
    approve(draft, people["approver"])
    assert not specifications_to_approve(people["dual"]).exists()
    _, other = specification(people["author"], mat, code="spec-withdrawn", scope="export")
    services.withdraw_revision(
        actor=people["author"],
        revision=other,
        expected_revision=other.revision,
        reason="Not needed",
    )
    assert not specifications_to_approve(people["approver"]).exists()


def test_method_queue_excludes_whoever_set_the_suitability(people):
    draft = method_revision(people["author"])
    assert pks(methods_to_approve(people["approver"])) == {draft.method_id}
    assert methods_to_approve(people["approver"]).get().waiting_since == draft.created_at
    assert not methods_to_approve(people["author"]).exists()
    evidence.set_suitability(
        actor=people["approver"],
        revision=draft,
        reason="Report reference corrected",
        suitability_kind="fit_for_purpose",
        suitability_ref="VER-SYN-002",
    )
    assert not methods_to_approve(people["approver"]).exists()
    assert pks(methods_to_approve(people["dual"])) == {draft.method_id}
    approve(draft, people["dual"])
    assert not methods_to_approve(people["dual"]).exists()


def test_evidence_queue_excludes_the_recorder_and_whoever_changed_it(people):
    method = method_revision(people["author"]).method
    item = record(people["dual"], method)
    assert not evidence_to_approve(people["dual"]).exists()
    mine = evidence_to_approve(people["approver"]).get()
    assert mine.pk == item.pk and mine.waiting_since == item.recorded_at
    characteristic(people["author"], item)
    assert not evidence_to_approve(people["author"]).exists()
    for role in NOT_APPROVERS:
        assert not evidence_to_approve(people[role]).exists()
    item.refresh_from_db()
    evidence.approve_evidence(
        actor=people["approver"],
        pin=PIN,
        evidence=item,
        expected_revision=item.revision,
        reason="Report checked",
    )
    assert not evidence_to_approve(people["approver"]).exists()


def test_lists_filtered_awaiting_my_approval_show_exactly_the_queue(client, people, method):
    mat = material(people["author"])
    specification(people["author"], mat)
    specification(people["approver"], mat, code="spec-other", scope="export")
    method_revision(people["author"], code="gc-residual")
    method_revision(people["approver"], code="lc-ms")
    record(people["analyst"], method)
    record(people["approver"], method)
    queues = {
        "catalog:specifications": specifications_to_approve,
        "catalog:methods": methods_to_approve,
        "catalog:evidence_list": evidence_to_approve,
    }
    for name, queue in queues.items():
        for who in ("approver", "dual", "analyst"):
            user = people[who]
            assert mine_count(client, user, name) == queue(user).count(), (name, who)
        assert queue(people["approver"]).count() == 1
        assert queue(people["analyst"]).count() == 0


def test_status_filter_combines_and_ignores_unknown_values(client, people, method):
    mat = material(people["author"])
    other = material(people["author"], code="syn-exc-002")
    specification(people["author"], mat)
    specification(people["author"], other, code="spec-exc", stage="finished")
    client.force_login(people["approver"])
    url = reverse("catalog:specifications")

    def count(**query):
        return client.get(url, query).context["page_obj"].paginator.count

    assert count(status="mine") == 2
    assert count(status="mine", stage="finished") == 1
    assert count(status="mine", q="spec-exc") == 1
    assert count(status="draft") == 2
    assert count(status="nonsense") == 2
    body = client.get(url, {"status": "mine"}).content.decode()
    assert "Awaiting my approval" in body
    client.force_login(people["author"])
    assert count(status="mine") == 0
    methods = reverse("catalog:methods")
    assert client.get(methods, {"status": "draft"}).context["page_obj"].paginator.count == 0
