"""The "Awaiting my approval" choice of the monitoring point list and the queue behind it: the
points with a draft version of limits the signed-in quality person may approve by the approval
service's own independence rule, so that the quality dashboard's count and the list rows agree.
Synthetic data."""

import pytest
from django.urls import reverse

from monitoring import services
from monitoring.models import Point
from monitoring.views import points_to_approve

from .conftest import add_line, approve, make_point

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def plain_static(settings):
    settings.STORAGES = {
        **settings.STORAGES,
        "staticfiles": {"BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"},
    }


def drafted(people, point, who="author"):
    return services.draft_limits(
        actor=people[who],
        point=point,
        reason="Synthetic limits change",
        classification="Grade B",
        rationale="Synthetic limits for tests",
    )


@pytest.fixture
def points(people):
    """A draft for each way of having drafted it, one with problems, one on a retired point,
    and an approved version with no draft."""
    found = {}
    # Drafted by a person who holds the quality and analyst roles.
    found["own"] = services.create_point(
        actor=people["author"],
        reason="Synthetic monitoring plan",
        code="SYN-Q-01",
        name="Synthetic air sampler position",
        area="Synthetic grade B room",
        kind="air_active",
        description="",
    )
    drafts = {"own": drafted(people, found["own"], "quality_analyst")}
    add_line(drafts["own"], people["quality_analyst"])
    # Drafted by the author, a line added by another quality person.
    found["edited"], drafts["edited"] = make_point(people, code="SYN-Q-02", approved=False)
    add_line(drafts["edited"], people["quality3"], code="viable-settle", name="Settle plates")
    # A draft with no lines (not ready to approve) still waits.
    found["empty"], drafts["empty"] = make_point(people, code="SYN-Q-03", lines=[], approved=False)
    # A retired point's draft still waits: the refusal applies to everyone.
    found["retired"], drafts["retired"] = make_point(people, code="SYN-Q-04", approved=False)
    point = found["retired"]
    point.refresh_from_db()
    services.retire_point(
        actor=people["author"],
        point=point,
        expected_revision=point.revision,
        reason="Synthetic retirement",
    )
    # Approved, nothing drafted.
    found["approved"], _ = make_point(people, code="SYN-Q-05")
    # A draft that follows an approved version waits like the first.
    found["next"], _ = make_point(people, code="SYN-Q-06")
    drafts["next"] = drafted(people, found["next"])
    for limits in drafts.values():
        limits.refresh_from_db()
    return found, drafts


def test_the_point_queue_holds_only_what_the_person_may_approve(people, points):
    found, drafts = points
    approver = points_to_approve(people["approver"])
    assert set(approver) == {found[name] for name in drafts}
    assert found["approved"] not in set(approver)
    since = {point.pk: point.waiting_since for point in approver}
    assert since == {found[name].pk: drafts[name].drafted_at for name in drafts}
    # The drafter holding several roles never sees their own draft.
    assert found["own"] not in set(points_to_approve(people["quality_analyst"]))
    # Whoever changed a draft is excluded like its drafter.
    assert set(points_to_approve(people["quality3"])) == {
        found[name] for name in drafts if name != "edited"
    }
    assert set(points_to_approve(people["author"])) == {found["own"]}
    for name in ("approver", "quality3", "author", "quality_analyst"):
        allowed = set(points_to_approve(people[name]))
        for key, limits in drafts.items():
            may = people[name].pk not in services.drafters(limits)
            assert (found[key] in allowed) == may, (name, key)
    # Narrowing a given queryset keeps its rows only.
    narrowed = Point.objects.exclude(pk=found["own"].pk)
    assert found["own"] not in set(points_to_approve(people["approver"], narrowed))


def test_approved_drafts_leave_the_queue(people, points):
    found, drafts = points
    approve(drafts["edited"], people["approver"])
    assert found["edited"] not in set(points_to_approve(people["approver"]))


def test_no_point_is_queued_without_the_quality_role_or_an_active_account(people, points):
    for name in ("analyst", "reviewer", "analyst_reviewer", "auditor", "admin"):
        assert not points_to_approve(people[name]).exists(), name
    approver = people["approver"]
    approver.is_active = False
    approver.save(update_fields=["is_active"])
    assert not points_to_approve(approver).exists()


def test_the_point_list_shows_the_approval_queue(client, people, points, plain_static):
    found, _ = points
    url = reverse("monitoring:point_list")
    client.force_login(people["quality3"])
    response = client.get(url, {"status": "mine"})
    assert response.status_code == 200
    page = response.context["page_obj"]
    assert page.paginator.count == points_to_approve(people["quality3"]).count() == 4
    assert set(page.object_list) == set(points_to_approve(people["quality3"]))
    choices = [label for _, label in response.context["filter_form"].fields["status"].choices]
    assert choices[choices.index("Version drafted") + 1] == "Awaiting my approval"
    # It combines with the list's search.
    narrowed = client.get(url, {"status": "mine", "q": "SYN-Q-03"}).context["page_obj"]
    assert list(narrowed.object_list) == [found["empty"]]
    client.force_login(people["analyst"])
    response = client.get(url, {"status": "mine"})
    assert response.status_code == 200 and response.context["page_obj"].paginator.count == 0
