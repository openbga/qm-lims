"""The pull list's "Awaiting my acceptance" filter: the pulls awaiting acceptance that the
signed-in reviewer may accept by the independence rule of stability.services.accept_pull."""

from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from quality.services import add_sample
from stability import services
from stability.models import Pull
from stability.views import _pull_filter, pulls_to_accept

from .helpers import (
    approved_protocol,
    assign,
    make_lot,
    observe,
    pulled,
    sample_with_result,
    specified_study,
    started_study,
    submit,
)

pytestmark = pytest.mark.django_db(transaction=True)


def recorded(people, study, actor="analyst"):
    pull = study.pulls.get(timepoint__interval_days=100)
    return services.record_pull(
        actor=people[actor],
        pull=pull,
        pulled_on=timezone.localdate(),
        quantity=Decimal("10"),
        quantity_unit="g",
        storage_location="Synthetic cabinet",
        reason="Synthetic pull",
    )


def linked(people, pull, actor, **evidence):
    pull.refresh_from_db()
    return services.attach_pull_evidence(
        actor=people[actor], pull=pull, reason="Synthetic evidence", **evidence
    )


def external(people, pull, actor, ref="EVID-1"):
    return linked(people, pull, actor, external_sample_ref="EXT-1", evidence_ref=ref)


def build_pulls(people):
    """{case: pull}: "analyst2" (who also holds the reviewer role) is each kind of author of one
    pull; "signable" is a pull "analyst2" may accept; "scheduled" does not await acceptance."""
    candidate = people["analyst2"]
    candidate.groups.add(people["reviewer"].groups.get())
    protocol = approved_protocol(people)
    studies = iter(range(1, 20))

    def study():
        number = next(studies)
        return started_study(
            people,
            protocol=protocol,
            lot=make_lot(people, f"SYN-RF-LOT-{number}"),
            identifier=f"STB-RF-{number}",
        )

    pulls = {"puller": recorded(people, study(), actor="analyst2")}
    pulls["evidence recorder"] = external(people, recorded(people, study()), "analyst2")
    earlier = recorded(people, study())
    external(people, earlier, "analyst2")
    # Re-linking overwrites the latest recorder; the audit trail keeps the earlier one.
    pulls["earlier evidence recorder"] = external(people, earlier, "analyst", ref="EVID-2")
    data_study = study()
    sample = sample_with_result(people, data_study, state="submitted", reference="STB-RF-S1")
    pulls["sample data author"] = linked(
        people, recorded(people, data_study), "analyst", sample_reference=sample.reference
    )
    creator_study = study()
    created = add_sample(
        actor=candidate,
        lot=creator_study.lot,
        reference="STB-RF-S2",
        collected_at=timezone.now(),
        reason="Synthetic sample",
    )
    pulls["sample creator"] = linked(
        people, recorded(people, creator_study), "analyst", sample_reference=created.reference
    )
    # A pull tested in the system: analyst2 records the data of the pull's own test.
    tested_study, _ = specified_study(people)
    tested = pulled(people, tested_study)
    (test,) = assign(people, tested)
    observe(people, test)
    submit(people, test)
    pulls["pull test data author"] = tested
    pulls["signable"] = external(people, recorded(people, study()), "analyst")
    pulls["scheduled"] = study().pulls.get(timepoint__interval_days=100)
    return {case: Pull.objects.get(pk=pull.pk) for case, pull in pulls.items()}


def test_awaiting_my_acceptance_mirrors_the_acceptance_rule(people, client):
    pulls = build_pulls(people)
    candidate = people["analyst2"]
    found = pulls_to_accept(candidate)
    # 1. Exactly the pulls the candidate authored nothing of.
    assert list(found.values_list("pk", flat=True)) == [pulls["signable"].pk]
    assert found.get().waiting_since == pulls["signable"].pulled_on
    # 2. For every pull awaiting acceptance, listed exactly when the service's rule allows it.
    awaiting = _pull_filter(Pull.objects.all(), "pulled", timezone.localdate())
    assert awaiting.count() == len(pulls) - 1
    for pull in awaiting:
        allowed = candidate.pk not in services.pull_author_ids(pull)
        assert (pull in found) == allowed, pull
    assert pulls["scheduled"] not in found
    # The same reviewer role on an author-free account sees every awaiting pull.
    assert set(pulls_to_accept(people["reviewer"])) == set(awaiting)
    # 3. The list page with the new status shows exactly those rows.
    client.force_login(candidate)
    response = client.get(reverse("stability:pull_list"), {"status": "mine"})
    assert response.status_code == 200
    assert response.context["page_obj"].paginator.count == 1
    assert "Awaiting my acceptance" in response.content.decode()
    # The search still applies within the status.
    for case, expected in (("signable", 1), ("puller", 0)):
        query = {"status": "mine", "q": pulls[case].study.identifier}
        response = client.get(reverse("stability:pull_list"), query)
        assert response.context["page_obj"].paginator.count == expected


def test_awaiting_my_acceptance_is_empty_without_the_reviewer_role(people, client):
    started = started_study(people, identifier="STB-RF-ROLE")
    external(people, recorded(people, started), "analyst")
    reviewer = people["reviewer2"]
    assert pulls_to_accept(reviewer).count() == 1
    # 4. An analyst, quality or an inactive reviewer gets no rows.
    for name in ("analyst2", "quality", "admin"):
        assert not pulls_to_accept(people[name]).exists()
    client.force_login(people["quality"])
    response = client.get(reverse("stability:pull_list"), {"status": "mine"})
    assert response.context["page_obj"].paginator.count == 0
    reviewer.is_active = False
    reviewer.save(update_fields=["is_active"])
    assert not pulls_to_accept(reviewer).exists()
