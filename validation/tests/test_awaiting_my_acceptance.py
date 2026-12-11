"""The "Awaiting my acceptance" choices of the intended-use and rehearsal lists and the queues
behind them: the records awaiting acceptance that the signed-in quality person may accept by the
person rules of validation.services (use_person_refusal, rehearsal_person_refusal), so that the
quality dashboard's counts and the list rows agree. Synthetic data."""

import pytest
from django.urls import reverse

from validation import services
from validation.models import Rehearsal, UseAcceptance
from validation.views import rehearsals_to_accept, uses_to_accept

from .test_rehearsals import accept as accept_rehearsal
from .test_rehearsals import attach, rehearse
from .test_use_acceptance import accept as accept_use
from .test_use_acceptance import record

pytestmark = pytest.mark.django_db(transaction=True)
OTHERS = ("analyst", "reviewer", "admin", "auditor")


@pytest.fixture
def plain_static(settings):
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


def choice_after(response, label):
    choices = [text for _, text in response.context["filter_form"].fields["status"].choices]
    return choices[choices.index(label) + 1]


# Intended use ---------------------------------------------------------------------------------


@pytest.fixture
def uses(people, configured):
    """A record by a person holding the quality, analyst and reviewer roles, one by the author,
    one withdrawn and one accepted."""
    found = {"dual": record(people, actor=people["dual"]), "author": record(people)}
    withdrawn = record(people)
    found["withdrawn"] = services.withdraw_use(
        actor=people["author"],
        acceptance=withdrawn,
        expected_revision=withdrawn.revision,
        reason="Synthetic: wrong owner",
    )
    found["accepted"] = accept_use(record(people), people["approver"])
    return found


def test_the_use_queue_holds_only_what_the_person_may_accept(people, uses):
    queue = uses_to_accept(people["approver"])
    assert set(queue) == {uses["dual"], uses["author"]}
    since = {item.pk: item.waiting_since for item in queue}
    assert since == {uses[name].pk: uses[name].recorded_at for name in ("dual", "author")}
    # The recorder holding several roles never sees their own record.
    assert set(uses_to_accept(people["dual"])) == {uses["author"]}
    assert set(uses_to_accept(people["author"])) == {uses["dual"]}
    for name in ("approver", "author", "dual"):
        allowed = set(uses_to_accept(people[name]))
        for item in UseAcceptance.objects.filter(state=UseAcceptance.State.RECORDED):
            may = services.use_person_refusal(people[name], item, accept=True) == ""
            assert (item in allowed) == may, (name, item)
    narrowed = UseAcceptance.objects.exclude(pk=uses["dual"].pk)
    assert set(uses_to_accept(people["approver"], narrowed)) == {uses["author"]}


def test_no_use_is_queued_without_the_quality_role_or_an_active_account(people, uses):
    for name in OTHERS:
        assert not uses_to_accept(people[name]).exists(), name
    approver = people["approver"]
    approver.is_active = False
    approver.save(update_fields=["is_active"])
    assert not uses_to_accept(approver).exists()


def test_the_use_list_shows_the_acceptance_queue(client, people, uses, plain_static):
    url = reverse("validation:use_list")
    client.force_login(people["dual"])
    response = client.get(url, {"status": "mine"})
    assert response.status_code == 200
    page = response.context["page_obj"]
    assert page.paginator.count == uses_to_accept(people["dual"]).count() == 1
    assert list(page.object_list) == [uses["author"]]
    assert choice_after(response, "Awaiting acceptance") == "Awaiting my acceptance"
    client.force_login(people["approver"])
    assert client.get(url, {"status": "mine"}).context["page_obj"].paginator.count == 2
    found = client.get(url, {"status": "mine", "q": "nothing-like-this"}).context["page_obj"]
    assert found.paginator.count == 0
    client.force_login(people["analyst"])
    response = client.get(url, {"status": "mine"})
    assert response.status_code == 200 and response.context["page_obj"].paginator.count == 0


# Rehearsals -----------------------------------------------------------------------------------


@pytest.fixture
def rehearsals(people):
    """A rehearsal recorded by a person holding several roles, one by the system administrator,
    one with no evidence yet, one withdrawn and one accepted."""
    found = {"dual": rehearse(people["dual"]), "admin": rehearse(people["admin"])}
    attach(people["dual"], found["dual"])
    attach(people["admin"], found["admin"])
    found["no_file"] = rehearse(people["author"], title="Synthetic downtime rehearsal")
    withdrawn = rehearse(people["author"])
    found["withdrawn"] = services.withdraw_rehearsal(
        actor=people["author"],
        rehearsal=withdrawn,
        expected_revision=withdrawn.revision,
        reason="Synthetic: recorded twice",
    )
    accepted = rehearse(people["author"])
    attach(people["author"], accepted)
    found["accepted"] = accept_rehearsal(accepted, people["approver"])
    for item in found.values():
        item.refresh_from_db()
    return found


def test_the_rehearsal_queue_holds_only_what_the_person_may_accept(people, rehearsals):
    waiting = ("dual", "admin", "no_file")
    queue = rehearsals_to_accept(people["approver"])
    # Missing evidence stops everyone's acceptance alike: the record still waits.
    assert set(queue) == {rehearsals[name] for name in waiting}
    since = {item.pk: item.waiting_since for item in queue}
    assert since == {rehearsals[name].pk: rehearsals[name].recorded_at for name in waiting}
    assert set(rehearsals_to_accept(people["dual"])) == {rehearsals["admin"], rehearsals["no_file"]}
    assert set(rehearsals_to_accept(people["author"])) == {rehearsals["dual"], rehearsals["admin"]}
    for name in ("approver", "author", "dual"):
        allowed = set(rehearsals_to_accept(people[name]))
        for item in Rehearsal.objects.filter(state=Rehearsal.State.RECORDED):
            may = services.rehearsal_person_refusal(people[name], item, accept=True) == ""
            assert (item in allowed) == may, (name, item)


def test_no_rehearsal_is_queued_without_the_quality_role_or_an_active_account(people, rehearsals):
    # The system administrator records rehearsals but does not accept them.
    for name in OTHERS:
        assert not rehearsals_to_accept(people[name]).exists(), name
    approver = people["approver"]
    approver.is_active = False
    approver.save(update_fields=["is_active"])
    assert not rehearsals_to_accept(approver).exists()


def test_the_rehearsal_list_shows_the_acceptance_queue(client, people, rehearsals, plain_static):
    url = reverse("validation:rehearsal_list")
    client.force_login(people["dual"])
    response = client.get(url, {"status": "mine"})
    assert response.status_code == 200
    page = response.context["page_obj"]
    assert page.paginator.count == rehearsals_to_accept(people["dual"]).count() == 2
    assert set(page.object_list) == {rehearsals["admin"], rehearsals["no_file"]}
    assert choice_after(response, "Awaiting acceptance") == "Awaiting my acceptance"
    found = client.get(url, {"status": "mine", "q": "downtime"}).context["page_obj"]
    assert list(found.object_list) == [rehearsals["no_file"]]
    client.force_login(people["admin"])
    response = client.get(url, {"status": "mine"})
    assert response.status_code == 200 and response.context["page_obj"].paginator.count == 0
