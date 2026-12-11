"""The "Awaiting my approval" choice of the protocol list and the queue behind it: the draft
protocols the signed-in quality person may approve by the author rule of
stability.services.approve_protocol, so that the quality dashboard's count and the list rows
agree. Synthetic data."""

import pytest
from django.contrib.auth.models import Group
from django.urls import reverse

from stability import services
from stability.models import Protocol
from stability.views import protocols_to_approve

from .helpers import approved_protocol, draft_protocol

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def plain_static(settings):
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


def created(actor, code):
    return services.create_protocol(
        actor=actor,
        code=code,
        title="Synthetic stability protocol",
        product="Synthetic powder",
        document_ref="DOC-SYN-1 r1",
        document_url="",
        test_profile_ref="PROFILE-SYN r1",
        specification=None,
        basis="Synthetic basis, not a regulatory default",
        reason="Synthetic draft",
    )


@pytest.fixture
def protocols(people, django_user_model):
    """A draft by a person holding the quality and analyst roles, a draft by an analyst, a draft
    with no conditions yet, an approved protocol and a withdrawn draft."""
    both = django_user_model.objects.create_user("synthetic_quality_analyst")
    both.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in ("quality", "analyst")])
    people = {**people, "both": both}
    found = {
        "own": created(both, "SYN-OWN"),
        "analyst": draft_protocol(people, "SYN-ANALYST"),
        "empty": created(people["quality2"], "SYN-EMPTY"),
        "approved": approved_protocol(people, "SYN-APPROVED"),
    }
    withdrawn = created(people["quality2"], "SYN-WITHDRAWN")
    found["withdrawn"] = services.withdraw_protocol(
        actor=people["quality2"],
        protocol=withdrawn,
        expected_revision=withdrawn.revision,
        reason="Synthetic: not to be approved",
    )
    return people, found


def test_the_protocol_queue_holds_only_what_the_person_may_approve(protocols):
    people, found = protocols
    queue = protocols_to_approve(people["quality"])
    assert set(queue) == {found["own"], found["analyst"], found["empty"]}
    since = {protocol.pk: protocol.waiting_since for protocol in queue}
    assert since == {found[name].pk: found[name].created_at for name in ("own", "analyst", "empty")}
    # The author holding several roles never sees their own draft.
    assert set(protocols_to_approve(people["both"])) == {found["analyst"], found["empty"]}
    assert set(protocols_to_approve(people["quality2"])) == {found["own"], found["analyst"]}
    narrowed = Protocol.objects.exclude(pk=found["own"].pk)
    assert found["own"] not in set(protocols_to_approve(people["quality"], narrowed))


def test_no_protocol_is_queued_without_the_quality_role_or_an_active_account(protocols):
    people, _ = protocols
    for name in ("analyst", "reviewer", "auditor", "admin"):
        assert not protocols_to_approve(people[name]).exists(), name
    quality = people["quality"]
    quality.is_active = False
    quality.save(update_fields=["is_active"])
    assert not protocols_to_approve(quality).exists()


def test_the_protocol_list_shows_the_approval_queue(client, protocols, plain_static):
    people, found = protocols
    url = reverse("stability:protocol_list")
    client.force_login(people["both"])
    response = client.get(url, {"status": "mine"})
    assert response.status_code == 200
    page = response.context["page_obj"]
    assert page.paginator.count == protocols_to_approve(people["both"]).count() == 2
    assert set(page.object_list) == {found["analyst"], found["empty"]}
    choices = [label for _, label in response.context["filter_form"].fields["status"].choices]
    assert choices[choices.index("Draft") + 1] == "Awaiting my approval"
    narrowed = client.get(url, {"status": "mine", "q": "SYN-EMPTY"}).context["page_obj"]
    assert list(narrowed.object_list) == [found["empty"]]
    client.force_login(people["analyst"])
    response = client.get(url, {"status": "mine"})
    assert response.status_code == 200 and response.context["page_obj"].paginator.count == 0
