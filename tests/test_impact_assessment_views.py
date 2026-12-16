"""Impact assessments through their pages: the list and its filter, starting one from the record
that failed, the record page with its sections and actions, adding and deciding records,
placing a hold, the conclusion and withdrawal signing pages, the lot record's panel and the
dashboard queue (synthetic data only)."""

import html
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone
from django.utils.html import strip_tags

from impact.models import Assessment, Item
from quality import dashboard
from tests.test_impact_assessment import begin, decide_all, fresh, released, reviewed_world, used
from tests.test_integrated_journey import PIN

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def world(django_user_model):
    world = reviewed_world(django_user_model)
    used(world, world["tests"]["impurity"], world["balance"])
    return world


def today():
    return timezone.localdate()


def text(response):
    return " ".join(html.unescape(strip_tags(response.content.decode())).split())


def signed(user, **values):
    return {
        "signature_username": user.username,
        "reason": "Synthetic signature",
        "pin": PIN,
        **values,
    }


def test_quality_starts_an_assessment_from_the_equipment_page(client, world):
    people, balance = world["people"], world["balance"]
    equipment = reverse("laboratory:equipment_detail", args=[balance.pk])
    start = reverse("impact:new") + f"?equipment={balance.pk}"
    client.force_login(people["reviewer"])
    assert start not in client.get(equipment).content.decode().replace("&amp;", "&")
    assert client.get(reverse("impact:new")).status_code == 403
    client.force_login(people["author"])
    assert start in client.get(equipment).content.decode().replace("&amp;", "&")
    page = client.get(start)
    assert page.status_code == 200
    assert f'value="{balance.pk}" selected' in page.content.decode()
    response = client.post(
        reverse("impact:new"),
        {
            "cause": "equipment",
            "equipment": balance.pk,
            "title": "Balance out of tolerance",
            "description": "Synthetic weekly check failed",
            "found_on": today().isoformat(),
            "period_from": (today() - timedelta(days=3)).isoformat(),
            "period_until": today().isoformat(),
            "quality_reference": "DEV-SYN-7",
        },
    )
    assessment = Assessment.objects.get()
    assert response.status_code == 302
    assert response["Location"] == reverse("impact:detail", args=[assessment.pk])
    assert assessment.items.count() == 2  # the test and its lot
    # A refused start keeps the values and says why, beside the field.
    response = client.post(
        reverse("impact:new"),
        {
            "cause": "supplier",
            "title": "Supplier problem",
            "description": "Synthetic",
            "found_on": today().isoformat(),
            "period_from": today().isoformat(),
            "period_until": today().isoformat(),
        },
    )
    assert response.status_code == 422
    assert "Choose the record that failed." in text(response)


@pytest.mark.usefixtures("approved_issuer")
def test_the_record_page_shows_each_kind_and_the_next_step(client, world):
    world = released(world)
    people = world["people"]
    assessment = begin(world)
    detail = reverse("impact:detail", args=[assessment.pk])
    client.force_login(people["auditor"] if "auditor" in people else people["reviewer"])
    body = text(client.get(detail))
    assert "Tests" in body and "Lots" in body and "Certificates" in body
    assert "Record decision" not in body and "Conclude" not in body
    assert "3 record(s) have no decision yet." in body
    client.force_login(people["author"])
    body = text(client.get(detail))
    assert "Record decision" in body and "Place hold" in body and "Add record" in body
    assert "another quality person concludes it" in body
    item = assessment.items.get(kind=Item.Kind.TEST)
    decide = reverse("impact:decide", args=[item.pk])
    response = client.post(
        decide,
        {
            "expected_revision": item.revision,
            "decision": "affected",
            "rationale": "Synthetic: weighed on the failed balance",
            "follow_up": "",
        },
    )
    assert response.status_code == 422 and "Say what is done about it." in text(response)
    response = client.post(
        decide,
        {
            "expected_revision": item.revision,
            "decision": "affected",
            "rationale": "Synthetic: weighed on the failed balance",
            "follow_up": "Retest under an investigation",
            "follow_up_reference": "INV-SYN-1",
        },
    )
    assert response.status_code == 302
    assert fresh(item).decision == "affected"
    lot_item = assessment.items.get(kind=Item.Kind.LOT)
    response = client.post(
        reverse("impact:hold", args=[lot_item.pk]),
        {"expected_revision": lot_item.revision, "reason": "Synthetic: hold until assessed"},
    )
    assert response.status_code == 302
    hold = fresh(lot_item).hold
    body = text(client.get(detail))
    assert hold.identifier in body
    # The lot record names the assessment, the decision on the lot and the hold.
    lot_page = text(client.get(reverse("quality:lot_detail", args=[world["lot"].pk])))
    assert assessment.label in lot_page and hold.identifier in lot_page
    # The approver, who did none of it, concludes once every record is decided.
    decide_all(world, assessment)
    client.force_login(people["approver"])
    conclude = reverse("impact:conclude", args=[assessment.pk])
    assert f'href="{conclude}"' in client.get(detail).content.decode()
    page = client.get(conclude)
    assert page.status_code == 200 and "Sign and conclude" in text(page)
    response = client.post(
        conclude, signed(people["approver"], expected_revision=fresh(assessment).revision)
    )
    assert response.status_code == 302
    assert fresh(assessment).state == Assessment.State.CONCLUDED
    body = text(client.get(detail))
    assert "Concluded" in body and "Record decision" not in body


def test_the_conclusion_page_refuses_its_authors_before_any_pin(client, world):
    people = world["people"]
    assessment = begin(world)
    decide_all(world, assessment)
    client.force_login(people["author"])
    response = client.get(reverse("impact:conclude", args=[assessment.pk]))
    assert response.status_code == 403
    assert "Another quality person concludes it." in text(response)
    assert 'name="pin"' not in response.content.decode()


@pytest.mark.usefixtures("approved_issuer")
def test_records_are_added_and_found_again_through_their_pages(client, world):
    world = released(world)
    people = world["people"]
    assessment = begin(world, cause="other", equipment=None)
    client.force_login(people["author"])
    add = reverse("impact:add", args=[assessment.pk])
    response = client.post(
        add,
        {
            "expected_revision": assessment.revision,
            "kind": "lot",
            "identifier": "SYN-NOT-A-LOT",
            "reason": "Synthetic",
        },
    )
    assert response.status_code == 422 and "No lot is called SYN-NOT-A-LOT." in text(response)
    response = client.post(
        add,
        {
            "expected_revision": assessment.revision,
            "kind": "lot",
            "identifier": world["lot"].number,
            "reason": "Synthetic: the diluent was used for it",
        },
    )
    assert response.status_code == 302
    detail = text(client.get(reverse("impact:detail", args=[assessment.pk])))
    assert "New records found" in detail and "Find affected records" in detail
    find = reverse("impact:find", args=[assessment.pk])
    page = text(client.get(find))
    assert "Issued for lot" in page and "Add 1 record(s)" in page
    response = client.post(find, {"expected_revision": fresh(assessment).revision})
    assert response.status_code == 302
    assert fresh(assessment).items.filter(kind="certificate").count() == 1


def test_the_list_filters_and_the_dashboard_counts_open_assessments(client, world):
    people = world["people"]
    open_one = begin(world, title="Open synthetic problem")
    closed = begin(world, cause="other", equipment=None, title="Closed synthetic problem")
    from tests.test_impact_assessment import conclude

    conclude(world, closed)
    client.force_login(people["reviewer"])
    listing = text(client.get(reverse("impact:list")))
    assert open_one.label in listing and closed.label in listing
    filtered = text(client.get(reverse("impact:list") + "?status=open"))
    assert open_one.label in filtered and closed.label not in filtered
    searched = text(client.get(reverse("impact:list") + f"?q={closed.label}"))
    assert closed.label in searched and open_one.label not in searched
    (gate,) = [q for q in dashboard.gates() if q.label == "Impact assessments open"]
    assert gate.count == 1 and gate.url.endswith("?status=open")


def test_withdrawal_page_waits_for_the_hold(client, world):
    people = world["people"]
    assessment = begin(world)
    lot_item = assessment.items.get(kind=Item.Kind.LOT)
    client.force_login(people["author"])
    client.post(
        reverse("impact:hold", args=[lot_item.pk]),
        {"expected_revision": lot_item.revision, "reason": "Synthetic hold"},
    )
    response = client.get(reverse("impact:withdraw", args=[assessment.pk]))
    assert response.status_code == 403 and "is active" in text(response)


@pytest.fixture
def lab_ops_connection(settings, monkeypatch):
    from tests.lab_ops import connect

    return connect(settings, monkeypatch)


def test_start_assessment_with_lab_ops_request(client, world, lab_ops_connection):
    import json

    from nonconformances import handoff

    people = world["people"]
    client.force_login(people["author"])
    start = reverse("impact:new")
    assert "Proposed severity for Lab Ops" in text(client.get(start))
    values = {
        "cause": "equipment",
        "equipment": world["balance"].pk,
        "title": "Synthetic calibration failure",
        "description": "Internal notes stay in QM LIMS",
        "found_on": today(),
        "period_from": today(),
        "period_until": today(),
        "lab_ops_severity": "minor",
    }
    assert (
        client.post(
            start,
            {
                **values,
                "nonconformance_system": "Manual",
                "nonconformance_number": "MANUAL-1",
            },
        ).status_code
        == 422
    )
    assert not Assessment.objects.exists()

    response = client.post(start, values)
    assert response.status_code == 302
    assessment = Assessment.objects.get()
    item = handoff.current(assessment)
    assert item.step == "start" and item.requested_by == people["author"]
    assert not lab_ops_connection.posts
    payload = json.loads(item.body)
    assert payload["title"] == assessment.title
    assert "SYN-BAL-07" in payload["description"]
    assert f"Period of concern: {today()}" in payload["description"]
    assert "Internal notes" not in item.body
    assert payload["reference"]["url"] == "https://qm.example.invalid" + response["Location"]
    detail = client.get(response["Location"])
    assert "Waiting for Lab Ops" in text(detail) and "Cancel Lab Ops request" in text(detail)
    assert handoff.deliver_waiting() == 1
    assert "NC-000125" in text(client.get(response["Location"]))


def test_affected_assessment_concludes_with_a_waiting_lab_ops_request(
    client, world, lab_ops_connection
):
    from nonconformances import handoff

    assessment = begin(world)
    decide_all(world, assessment, decision=Item.Decision.AFFECTED)
    assessment = fresh(assessment)
    url = reverse("impact:conclude", args=[assessment.pk])
    request_url = reverse("impact:nonconformance", args=[assessment.pk]) + "?lab_ops=request"
    request_data = {
        "expected_revision": assessment.revision,
        "severity": "major",
        "step": "conclusion",
    }
    client.force_login(world["people"]["reviewer"])
    assert client.post(request_url, request_data).status_code == 403

    quality = world["people"]["approver"]
    client.force_login(quality)
    response = client.get(url)
    assert "Request Lab Ops nonconformance" in text(response)
    # The conclusion page's link says where the request is made.
    request_url += "&step=conclusion"
    assert request_url.replace("&", "&amp;") in response.content.decode()
    assert 'name="step" value="conclusion"' in client.get(request_url).content.decode()
    assert client.post(request_url, request_data).status_code == 302
    item = handoff.current(assessment)
    assert item.step == "conclusion" and item.requested_by == quality
    assert "Waiting for Lab Ops" in text(client.get(url))
    assert "nonconformance_number" not in client.get(url).content.decode()
    assert (
        client.post(url, signed(quality, expected_revision=assessment.revision)).status_code == 422
    )
    assert (
        client.post(url, signed(quality, expected_revision=fresh(assessment).revision)).status_code
        == 302
    )
    frozen = fresh(assessment).evidence
    assert frozen["nonconformance"]["kind"] == "lab_ops_request"
    assert handoff.deliver_waiting() == 1
    assert fresh(assessment).evidence == frozen
    detail = client.get(reverse("impact:detail", args=[assessment.pk]))
    assert "NC-000125" in text(detail)
    assert "The signed conclusion kept the waiting request" in text(detail)


def test_a_request_from_the_assessment_record_says_so(client, world, lab_ops_connection):
    import json

    from nonconformances import handoff

    assessment = begin(world)
    client.force_login(world["people"]["author"])
    record_page = reverse("impact:nonconformance", args=[assessment.pk])
    request_url = record_page + "?lab_ops=request"
    assert request_url in client.get(record_page).content.decode()
    assert 'name="step" value="record"' in client.get(request_url).content.decode()
    data = {"expected_revision": assessment.revision, "severity": "minor"}
    assert client.post(request_url, {**data, "step": "start"}).status_code == 422
    assert handoff.current(assessment) is None
    assert client.post(request_url, {**data, "step": "record"}).status_code == 302
    item = handoff.current(assessment)
    assert item.step == "record"
    assert "Trigger: From the record" in json.loads(item.body)["description"]


def test_a_stopped_lab_ops_request_does_not_count_for_an_affected_assessment(
    client, world, lab_ops_connection
):
    import json

    from django.core.exceptions import ValidationError
    from django.db import DatabaseError, connection, transaction

    from nonconformances import handoff
    from nonconformances import services as nonconformances
    from tests.test_impact_assessment import conclude

    assessment = begin(world, lab_ops_severity="major")
    decide_all(world, assessment, decision=Item.Decision.AFFECTED)
    item = handoff.current(assessment)
    assert item.waiting
    lab_ops_connection.status = 400  # for example a link-back host Lab Ops does not accept
    assert handoff.deliver_waiting() == 1
    item = handoff.current(assessment)
    assert item.stopped and "(400)" in item.failure
    assert handoff.deliver_waiting() == 0 and len(lab_ops_connection.posts) == 1

    with pytest.raises(ValidationError, match="Lab Ops delivery stopped"):
        conclude(world, assessment)
    quality = world["people"]["approver"]
    client.force_login(quality)
    url = reverse("impact:conclude", args=[assessment.pk])
    assert nonconformances.STOPPED in text(client.get(url))
    response = client.post(url, signed(quality, expected_revision=fresh(assessment).revision))
    assert response.status_code == 403 and fresh(assessment).state == "open"

    # The database refuses the same conclusion written directly.
    evidence = {
        "schema": "oq.impact-assessment/1",
        "affected": 1,
        "nonconformance": item.frozen(),
    }
    assert evidence["nonconformance"]["kind"] == "lab_ops_request"
    write = (
        "UPDATE impact_assessment SET state = 'concluded', decided_at = now(), "
        "decision_reason = 'Synthetic', evidence = %s::jsonb WHERE id = %s"
    )
    with pytest.raises(DatabaseError, match="A kept nonconformance"), transaction.atomic():
        with connection.cursor() as cursor:
            cursor.execute(write, [json.dumps(evidence), assessment.pk])
    assert fresh(assessment).state == "open"

    # Quality cancels it; the record says so until a reference is entered by hand.
    record_page = reverse("impact:nonconformance", args=[assessment.pk])
    cancel = {"expected_revision": fresh(assessment).revision, "reason": "Synthetic: host refused"}
    assert client.post(record_page, cancel).status_code == 302
    cancelled = handoff.current(assessment)
    assert cancelled.cancelled_by == quality and cancelled.state == "cancelled"
    detail = text(client.get(reverse("impact:detail", args=[assessment.pk])))
    assert "Lab Ops request cancelled" in detail and "Synthetic: host refused" in detail
    assert f"Cancelled by {quality.get_full_name()}" in detail
    assert "Record nonconformance" in detail
    with pytest.raises(ValidationError, match="concluded with its nonconformance"):
        conclude(world, assessment)
    manual = {
        "expected_revision": fresh(assessment).revision,
        "nonconformance_system": "Synthetic QMS",
        "nonconformance_number": "NC-SYN-0500",
    }
    assert client.post(record_page, manual).status_code == 302
    detail = text(client.get(reverse("impact:detail", args=[assessment.pk])))
    assert "NC-SYN-0500" in detail and "Lab Ops request cancelled" not in detail
    done = conclude(world, assessment)
    assert done.evidence["nonconformance"]["number"] == "NC-SYN-0500"


def test_withdrawal_requires_cancelling_the_saved_request(client, world, lab_ops_connection):
    from core.models import AuditEvent, ElectronicSignature
    from nonconformances import handoff

    quality = world["people"]["author"]
    client.force_login(quality)
    assessment = begin(world)
    detail = reverse("impact:detail", args=[assessment.pk])
    withdraw = reverse("impact:withdraw", args=[assessment.pk])
    cancel = reverse("impact:nonconformance", args=[assessment.pk])
    assert client.get(withdraw).status_code == 200
    item = handoff.request_from_record(
        actor=quality, subject=assessment, expected_revision=assessment.revision, severity="minor"
    )
    current = fresh(assessment)
    body = client.get(detail).content.decode()
    assert f'href="{withdraw}"' not in body and "Cancel Lab Ops request" in body
    for response in (
        client.get(withdraw),
        client.post(withdraw, signed(quality, expected_revision=current.revision)),
    ):
        assert response.status_code == 403
        assert "Cancel the Lab Ops request" in text(response)
        assert 'name="pin"' not in response.content.decode()

    assert fresh(assessment).state == Assessment.State.OPEN
    assert fresh(item).cancelled_at is None
    reason = "Synthetic assessment started in error"
    client.force_login(world["people"]["reviewer"])
    cancellation = {"expected_revision": current.revision, "reason": reason}
    assert client.post(cancel, cancellation).status_code == 403
    client.force_login(quality)
    assert client.post(cancel, cancellation).status_code == 302
    assert fresh(item).cancelled_at and handoff.deliver_waiting() == 0
    event = AuditEvent.objects.get(action="nonconformance.lab_ops_cancelled")
    assert event.actor == quality and event.reason == reason
    assert f'href="{withdraw}"' in client.get(detail).content.decode()

    # A page opened before the request and its cancellation is still out of date.
    stale = client.post(withdraw, signed(quality, expected_revision=assessment.revision))
    assert stale.status_code == 422 and "Record changed" in text(stale)
    signatures = ElectronicSignature.objects.filter(
        object_type="impact.assessment", object_id=str(assessment.pk), meaning="withdrawn"
    )
    assert not signatures.exists()
    revision = fresh(assessment).revision
    assert client.post(withdraw, signed(quality, expected_revision=revision)).status_code == 302
    assert fresh(assessment).state == Assessment.State.WITHDRAWN
    assert signatures.get().revision == revision + 1
    assert not lab_ops_connection.posts


def test_withdrawal_rechecks_the_request_and_keeps_a_delivered_receipt(world, lab_ops_connection):
    from django.core.exceptions import ValidationError

    from core.models import AuditEvent
    from impact import services
    from nonconformances import handoff

    assessment = begin(world, lab_ops_severity="minor")
    item = handoff.current(assessment)

    def withdraw(revision):
        return services.withdraw(
            actor=world["people"]["approver"],
            pin=PIN,
            assessment=assessment,
            expected_revision=revision,
            reason="Synthetic assessment opened in error",
        )

    with pytest.raises(ValidationError, match="Cancel the Lab Ops request"):
        withdraw(assessment.revision)
    assert fresh(assessment).revision == assessment.revision
    assert not AuditEvent.objects.filter(action="signed.withdrawn").exists()
    assert handoff.deliver_waiting() == 1
    with pytest.raises(ValidationError, match="Record changed"):
        withdraw(assessment.revision)
    withdrawn = withdraw(fresh(assessment).revision)
    assert withdrawn.state == Assessment.State.WITHDRAWN
    assert fresh(item).number == "NC-000125"
    assert handoff.deliver_waiting() == 0 and len(lab_ops_connection.posts) == 1


def test_worker_stops_a_request_left_on_a_withdrawn_assessment(
    world, lab_ops_connection, monkeypatch
):
    from core.models import AuditEvent, ElectronicSignature
    from impact import services
    from nonconformances import handoff

    assessment = begin(world, lab_ops_severity="minor")
    item = handoff.current(assessment)
    # Simulate a withdrawal signed by an older web process before the worker picked it up.
    with monkeypatch.context() as old_web:
        old_web.setattr(services, "withdrawal_refusal", lambda assessment: "")
        withdrawn = services.withdraw(
            actor=world["people"]["approver"],
            pin=PIN,
            assessment=assessment,
            expected_revision=assessment.revision,
            reason="Synthetic withdrawal",
        )
    signature = ElectronicSignature.objects.get(
        object_type="impact.assessment", object_id=str(assessment.pk), meaning="withdrawn"
    )
    assert handoff.deliver_waiting() == 1
    assert not lab_ops_connection.posts
    stopped = fresh(item)
    assert stopped.next_attempt_at is None and not stopped.number and not stopped.cancelled_at
    assert "withdrawn" in stopped.failure and stopped.attempts == 0
    assert handoff.deliver_waiting() == 0
    assert fresh(withdrawn).revision == withdrawn.revision
    assert fresh(signature).content == signature.content
    event = AuditEvent.objects.get(action="nonconformance.lab_ops_delivery")
    assert event.after == {"request": item.pk, "outcome": "stopped"}
