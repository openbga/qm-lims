"""A quality-system deadline belongs to one event across current lot and result references."""

import json
from datetime import timedelta

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, transaction
from django.urls import reverse
from django.utils import timezone

from accounts import services as accounts
from core.audit import snapshot
from core.models import AuditEvent, ElectronicSignature
from laboratory.tests.helpers import run_interleaved
from planning.tests.test_quality_dashboard import QUALITY, queue_counts
from quality import events
from quality.models import Lot, QualityEventDeadline
from tests.receipts import on_site_receipt
from tests.test_integrated_journey import integrated  # noqa: F401
from tests.test_lot_receipt import approved_rules, receive, staff
from tests.test_lot_record_export import export, released, section, unpack  # noqa: F401
from tests.test_quality_event_links import put, url

pytestmark = pytest.mark.django_db(transaction=True)
DUE = reverse("quality:events_due")
LABEL = "Deviations and corrective actions due"


@pytest.fixture
def people(django_user_model):
    return staff(django_user_model)


@pytest.fixture
def lot(people):
    return receive(people, approved_rules(people), on_site_receipt())


@pytest.fixture
def other(people, lot):
    return receive(people, lot.rules, on_site_receipt(), number="SYN-SECOND-LOT")


def reference(actor, subject, **changes):
    values = {
        "kind": "deviation",
        "number": "SYN-D-038",
        "system": "Synthetic register",
        "reason": "Synthetic deviation naming this material",
        "link": "",
        **changes,
    }
    return put(actor, subject, **values)


def record(actor, link, prior=None, **changes):
    values = {
        "expected_deadline": prior.pk if prior else 0,
        "due_on": timezone.localdate(),
        "reason": "Date supplied in the synthetic register",
        **changes,
    }
    return events.record_deadline(actor=actor, link_id=link.pk, **values)


def trail():
    return AuditEvent.objects.filter(object_type="quality.qualityeventdeadline")


def assert_due(client, *entries):
    dashboard = client.get(QUALITY)
    assert queue_counts(dashboard)[LABEL] == len(entries)
    assert DUE in dashboard.content.decode()
    page = client.get(DUE).context["page_obj"]
    assert page.paginator.count == len(entries)
    assert list(page) == list(entries)


def test_event_once_across_lots_through_today_and_no_dates_guessed(client, people, lot, other):
    actor = people["quality"]
    client.force_login(actor)
    today = timezone.localdate()
    link = reference(actor, lot)
    same = reference(actor, other, system=link.system.upper(), number=link.number.lower())
    # The same number issued by another system is independent.
    corrective = reference(actor, lot, system="Other synthetic register", kind="corrective")
    assert_due(client)
    first = record(actor, same, external_revision="B")
    assert set(first.links.all()) == {link, same}
    assert events.panel(lot)["current"][0].deadline == first
    assert_due(client, first)
    past = record(actor, corrective, due_on=today - timedelta(days=1))
    assert_due(client, past, first)
    later = record(people["receiver"], link, first, due_on=today + timedelta(days=1))
    assert_due(client, past)
    assert events.panel(other)["current"][0].deadline == later
    assert list(events.due_events(later.due_on)) == [past, later]
    assert first.external_revision == "B" and link.external_revision == "A"
    first.refresh_from_db()
    assert first.due_on == today and later.replaces == first


def test_cleared_reminder_is_an_attributed_version_and_rejects_stale_forms(people, lot):
    actor = people["quality"]
    link = reference(actor, lot)
    before = Lot.objects.values().get(pk=lot.pk)
    initial = record(actor, link, external_revision=" B ")
    revised = record(actor, link, initial, external_revision="C")
    cleared = record(
        people["receiver"], link, revised, due_on=None, clear=True, reason="Resolved externally"
    )
    assert not events.due_events(timezone.localdate()).exists()
    assert events.panel(lot)["deadlines"] == [initial, revised, cleared]
    for old in (None, initial, revised):
        with pytest.raises(ValidationError, match="due date changed"):
            record(actor, link, old)
    with pytest.raises(ValidationError, match="existing due date"):
        record(actor, link, cleared, clear=True, due_on=None)
    restored = record(actor, link, cleared)
    assert restored.replaces == cleared and cleared.replaces == revised
    one, two, three, four = trail()
    assert one.before == {} and one.after["external_revision"] == "B"
    assert [event.after for event in (one, two, three, four)] == [
        snapshot(entry) for entry in (initial, revised, cleared, restored)
    ]
    # A later lot may inherit the new entry. Only the previous ID travels with it.
    assert [event.before for event in (two, three, four)] == [
        {"id": prior.pk} for prior in (initial, revised, cleared)
    ]
    assert three.after["due_on"] is None and three.actor == people["receiver"]
    assert (
        three.reason == "Resolved externally" and three.action == "quality_event.deadline_cleared"
    )
    assert "links" not in one.after
    assert Lot.objects.values().get(pk=lot.pk) == before


def test_link_revisions_share_only_while_the_same_event_remains_linked(people, lot, other):
    actor = people["quality"]
    link = reference(actor, lot)
    initial = record(actor, link)
    shared = reference(actor, other)
    corrected = reference(actor, lot, replaces=link.pk, external_revision="B")
    assert set(initial.links.all()) == {link, shared, corrected}
    with pytest.raises(ValidationError, match="already been corrected"):
        record(actor, link, initial)
    switched = reference(actor, lot, replaces=corrected.pk, number="SYN-D-039")
    assert not switched.deadlines.exists()
    assert events.due_events(timezone.localdate()).get().current_link == shared.pk
    reference(actor, other, replaces=shared.pk, withdraw=True)
    assert not events.due_events(timezone.localdate()).exists()
    with pytest.raises(ValidationError, match="already been corrected"):
        record(actor, shared, initial)
    new = reference(actor, lot)
    assert not new.deadlines.exists()
    with pytest.raises(DatabaseError), transaction.atomic():
        initial.links.add(new)
    assert not events.due_events(timezone.localdate()).exists()
    reentered = record(actor, new)
    assert not reentered.replaces_id
    assert events.panel(other)["deadlines"] == [initial]
    assert events.panel(lot)["deadlines"] == [initial, reentered]
    # A correction away of the last reference has the same effect.
    changed_type = reference(actor, lot, replaces=new.pk, kind="corrective")
    assert (
        not changed_type.deadlines.exists() and not events.due_events(timezone.localdate()).exists()
    )


def test_last_link_correction_preserves_a_date_only_for_the_same_identity(people, lot):
    actor = people["quality"]
    first = reference(actor, lot)
    original = record(actor, first)
    same = reference(
        actor, lot, replaces=first.pk, system=first.system.upper(), number=first.number.lower()
    )
    assert same.deadlines.get() == original
    assert events.due_events(timezone.localdate()).get().current_link == same.pk
    changed = reference(actor, lot, replaces=same.pk, system="Separate synthetic register")
    assert not changed.deadlines.exists()
    assert not events.due_events(timezone.localdate()).exists()
    assert events.panel(lot)["deadlines"] == [original]


def test_unsupported_types_never_offer_due_dates_even_with_a_conflict(client, people, lot, other):
    actor = people["quality"]
    client.force_login(actor)
    complaint = reference(actor, lot, kind="complaint")
    reference(actor, other, kind="preventive")
    body = client.get(url("lot_detail", lot)).content.decode()
    assert url("event_deadline", complaint) not in body
    assert "event types disagree" not in body
    assert "No date recorded" not in body


def test_inconsistent_types_require_link_correction_before_showing_or_changing_dates(
    client, people, lot, other
):
    actor = people["quality"]
    client.force_login(actor)
    link = reference(actor, lot)
    initial = record(actor, link)
    conflict = reference(actor, other, kind="corrective")
    assert_due(client)
    body = client.get(url("lot_detail", lot)).content.decode()
    assert "event types disagree" in body and url("event_deadline", link) not in body
    for target, prior in ((link, initial), (conflict, None)):
        with pytest.raises(ValidationError, match="disagree"):
            record(actor, target, prior)
    fixed = reference(actor, other, replaces=conflict.pk)
    assert fixed.deadlines.get() == initial
    assert_due(client, initial)


def test_only_stated_valid_date_changes_on_deviations_and_corrective_actions(people, lot):
    actor = people["quality"]
    for kind in ("complaint", "preventive", "change"):
        wrong = reference(actor, lot, kind=kind, number=kind)
        with pytest.raises(ValidationError, match="Only deviations"):
            record(actor, wrong)
    link = reference(actor, lot)
    for change in (
        {"due_on": None},
        {"due_on": timezone.now()},
        {"external_revision": "A\nB"},
        {"external_revision": "A" * 61},
        {"reason": " "},
        {"clear": True, "due_on": None},
    ):
        with pytest.raises(ValidationError):
            record(actor, link, **change)
    first = record(actor, link)
    with pytest.raises(ValidationError, match="unchanged"):
        record(actor, link, first)
    with pytest.raises(ValidationError, match="without entering"):
        record(actor, link, first, clear=True)
    assert trail().count() == 1


def test_database_preserves_dates_and_the_exact_links_they_cover(people, lot):
    actor = people["quality"]
    link = reference(actor, lot)
    other = reference(actor, lot, number="SYN-D-OTHER")
    first = record(actor, link)
    for operation in (
        lambda: QualityEventDeadline.objects.filter(pk=first.pk).update(reason="Edited"),
        lambda: first.links.remove(link),
        lambda: first.links.add(other),
        lambda: QualityEventDeadline.objects.create(
            system=link.system,
            number=other.number,
            kind=link.kind,
            due_on=first.due_on,
            reason="Different event",
            recorded_by=actor,
            replaces=first,
        ),
        lambda: QualityEventDeadline.objects.filter(pk=first.pk).delete(),
    ):
        with pytest.raises(DatabaseError), transaction.atomic():
            operation()
    assert first.links.get() == link
    first.refresh_from_db()
    assert first.reason != "Edited" and not first.replaces_id


def test_failed_audit_rolls_back_the_entire_date_change(people, lot, monkeypatch):
    actor = people["quality"]
    link = reference(actor, lot)
    initial = record(actor, link)

    def refuse(**kwargs):
        raise RuntimeError("Audit unavailable")

    monkeypatch.setattr(events, "record_event", refuse)
    with pytest.raises(RuntimeError, match="Audit unavailable"):
        record(actor, link, initial, external_revision="B")
    assert QualityEventDeadline.objects.get() == initial and link.deadlines.get() == initial
    assert trail().count() == 1


def test_concurrent_updates_from_different_lots_cannot_fork_the_date(
    people, lot, other, monkeypatch
):
    actor, second = people["quality"], people["receiver"]
    link, shared = reference(actor, lot), reference(actor, other)
    current = None
    for revision in ("A", "B"):
        outcome = run_interleaved(
            monkeypatch,
            events,
            "record_event",
            lambda prior=current, rev=revision: record(actor, link, prior, external_revision=rev),
            lambda prior=current: record(second, shared, prior, external_revision="C"),
        )
        assert isinstance(outcome["first"], QualityEventDeadline)
        assert isinstance(outcome["second"], ValidationError)
        assert events.STALE_DATE in outcome["second"].messages
        current = outcome["first"]
        assert events.due_events(timezone.localdate()).get() == current
    assert trail().count() == 2


def test_last_withdrawal_and_simultaneous_creation_on_another_lot(people, lot, other, monkeypatch):
    actor, second = people["quality"], people["receiver"]
    link = reference(actor, lot)
    initial = record(actor, link)
    result = run_interleaved(
        monkeypatch,
        events,
        "record_event",
        lambda: reference(actor, lot, replaces=link.pk, withdraw=True),
        lambda: reference(second, other),
    )
    assert result["first"].withdrawn and not result["second"].deadlines.exists()
    assert initial.links.get() == link and not events.due_events(timezone.localdate()).exists()


def test_quality_revocation_while_recording_a_due_date(people, lot, monkeypatch):
    actor = people["receiver"]
    link = reference(actor, lot)
    result = run_interleaved(
        monkeypatch,
        accounts,
        "record_event",
        lambda: accounts.assign_roles(
            actor=people["admin"], user=actor, roles=["analyst"], reason="Synthetic reassignment"
        ),
        lambda: record(actor, link),
    )
    assert result["first"] == actor and isinstance(result["second"], PermissionDenied)
    assert not trail().exists()


def test_each_export_has_only_the_dates_that_applied_to_its_own_links(released):  # noqa: F811
    lot, test, other = released["lot"], released["test"], released["other"]
    actor = released["people"]["approver"]
    signatures = list(ElectronicSignature.objects.order_by("pk").values())
    test_before = type(test).objects.values().get(pk=test.pk)
    link = reference(actor, lot)
    result = reference(actor, test)
    original = record(actor, result, external_revision="A", reason="First lot only")
    shared = record(actor, link, original, external_revision="B")
    sibling = reference(actor, other)
    assert events.panel(lot)["deadlines"] == [original, shared]
    assert events.panel(test)["deadlines"] == [original, shared]
    assert events.panel(other)["deadlines"] == [shared]
    reference(actor, lot, replaces=link.pk, withdraw=True)
    reference(actor, test, replaces=result.pk, withdraw=True)
    latest = record(actor, sibling, shared, external_revision="C", reason="Second lot only")
    assert events.due_events(timezone.localdate()).get() == latest
    assert list(ElectronicSignature.objects.order_by("pk").values()) == signatures
    assert type(test).objects.values().get(pk=test.pk) == test_before
    for subject, expected in ((lot, [original, shared]), (other, [shared, latest])):
        _, _, files = unpack(export({**released, "lot": subject}))
        package = json.loads(files["record.json"])
        assert package["types"]["quality.qualityeventlink"]["fields"]
        assert package["types"]["quality.qualityeventdeadline"]["fields"]
        rows = section(package, "quality_event_deadlines")["records"]
        assert [row["id"] for row in rows] == [row.pk for row in expected]
        assert all("links" not in row["fields"] for row in rows)
        assert {
            row["fields"]["object_id"]
            for row in package["audit_trail"]
            if row["fields"]["object_type"] == "quality.qualityeventdeadline"
        } == {str(row.pk) for row in expected}
        evidence = files["record.json"].decode()
        if subject == lot:
            assert "First lot only" in evidence and "Second lot only" not in evidence
        else:
            assert "Second lot only" in evidence and "First lot only" not in evidence


def test_quality_only_actions_and_due_list(client, people, lot, django_user_model):
    actor = people["quality"]
    link = reference(actor, lot)
    initial = record(actor, link)
    actions = [url("event_deadline", link), url("event_deadline_clear", link)]
    for route in [DUE, *actions]:
        assert client.get(route).status_code == 302
    for name in ("admin", "analyst", "reviewer", "auditor"):
        user = people[name]
        client.force_login(user)
        with pytest.raises(PermissionDenied):
            record(user, link, initial, clear=True, due_on=None)
        assert client.get(DUE).status_code == 403
        body = client.get(url("lot_detail", lot)).content.decode()
        assert "Quality event due date history" in body
        for route in actions:
            assert route not in body
            assert client.get(route).status_code == 403
            assert (
                client.post(
                    route, {"reason": "Remove", "expected_deadline": initial.pk}
                ).status_code
                == 403
            )
    admin = django_user_model.objects.create_user("test_superuser", is_superuser=True)
    client.force_login(admin)
    for route in [DUE, *actions]:
        assert client.get(route).status_code == 403
    client.force_login(actor)
    assert client.post(DUE).status_code == 405
    for route in actions:
        assert client.delete(route).status_code == 405
    actor.is_active = False
    actor.save(update_fields=["is_active"])
    with pytest.raises(PermissionDenied):
        record(actor, link, initial, external_revision="B")
    assert trail().count() == 1


def test_forms_reject_stale_links_and_dates_and_require_reason(client, people, lot):
    actor = people["quality"]
    client.force_login(actor)
    link = reference(actor, lot)
    page = url("lot_detail", lot)
    change = url("event_deadline", link)
    clear = url("event_deadline_clear", link)
    assert client.get(clear).url == page
    assert client.get(change).context["form"].initial["expected_deadline"] == 0
    data = {"due_on": timezone.localdate(), "reason": "Externally supplied", "expected_deadline": 0}
    for field in data:
        response = client.post(change, {**data, field: ""})
        assert response.status_code == 422 and field in response.context["form"].errors
    assert client.post(change, data).url == page
    first = QualityEventDeadline.objects.get()
    assert client.get(clear).context["form"].initial["expected_deadline"] == first.pk
    assert client.post(clear, {"expected_deadline": first.pk}).status_code == 422
    second = record(actor, link, first, external_revision="B")
    for action in (clear, change):
        stale = client.post(action, {**data, "expected_deadline": first.pk})
        assert stale.status_code == 422
        assert events.STALE_DATE in stale.context["form"].non_field_errors()
    reference(actor, lot, replaces=link.pk, withdraw=True)
    for action in (clear, change):
        assert client.get(action).url == page
        response = client.post(action, {**data, "expected_deadline": second.pk})
        assert response.status_code == 422
        assert events.STALE in response.context["form"].non_field_errors()
    complaint = reference(actor, lot, kind="complaint")
    assert client.get(url("event_deadline", complaint)).url == page
    assert client.post(url("event_deadline", complaint), data).status_code == 422
    assert trail().count() == 2


def test_dashboard_and_paginated_list_agree_with_tied_dates(client, people, lot):
    actor = people["quality"]
    client.force_login(actor)
    entries = [
        record(actor, reference(actor, lot, number=f"SYN-D-{number:03}")) for number in range(27)
    ]
    assert queue_counts(client.get(QUALITY))[LABEL] == 27
    for ordering, expected in (("due", entries), ("-event", entries[::-1]), ("unknown", entries)):
        pages = [
            client.get(DUE, {"page": number, "sort": ordering}).context["page_obj"]
            for number in (1, 2)
        ]
        assert len(pages[0]) == 25 and len(pages[1]) == 2
        assert pages[0].paginator.count == 27
        assert [*pages[0], *pages[1]] == expected


@pytest.mark.parametrize(
    ("style", "pattern"), [("day-month-year", "j M Y"), ("month-day-year", "M j, Y")]
)
def test_current_event_dates_follow_the_list_but_evidence_keeps_iso(
    client,
    released,  # noqa: F811
    settings,
    style,
    pattern,
):
    from django.utils import dateformat

    settings.DISPLAY_DATE_FORMAT = style
    actor = released["people"]["approver"]
    lot, test = released["lot"], released["test"]
    today = timezone.localdate()
    earlier = today - timedelta(days=1)
    link = reference(actor, test)
    deadline = record(actor, link, due_on=earlier, external_revision="SYN-1")
    calendar = (
        f'<time datetime="{earlier.isoformat()}">{dateformat.format(earlier, pattern)}</time>'
    )
    client.force_login(actor)
    listing = client.get(DUE)
    assert list(listing.context["page_obj"]) == [deadline]
    assert calendar in listing.content.decode()
    assert f"on or before {dateformat.format(today, pattern)}" in listing.content.decode()
    for route in (url("lot_detail", lot), reverse("analytical:test_detail", args=[test.pk])):
        body = client.get(route).content.decode()
        assert calendar in body.split('id="quality-events-heading"', 1)[1].split("</section>", 1)[0]
        assert f"due {earlier.isoformat()}" in body
    form = client.get(url("event_deadline", link))
    assert f'value="{earlier.isoformat()}"' in form.content.decode()
    assert trail().get().after["due_on"] == earlier.isoformat()
    _, _, files = unpack(export(released))
    (entry,) = section(json.loads(files["record.json"]), "quality_event_deadlines")["records"]
    assert entry["fields"]["due_on"] == earlier.isoformat()
