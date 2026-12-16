"""A native write and a linked worksheet signature from the same account, in two tabs."""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError

from analytical import services as testing
from analytical.models import AnalyticalTest
from laboratory.tests.helpers import run_interleaved
from tests.test_integrated_journey import integrated as integrated  # noqa: F401
from worksheets import links, services
from worksheets.tests.test_links import (
    assign,
    checklist,
    new_version,
    open_sheet,
    record,
    signed,
    submit_native,
)
from worksheets.tests.test_services import sign, signatures

pytestmark = pytest.mark.django_db(transaction=True)


def race_signature(monkeypatch, native_write, sheet, action, actor):
    """Start the signature when the native writer holds the test and is about to audit."""
    preview = services.linked_source(sheet)
    assert not services.sign_refusal(actor, sheet, action, source=preview)
    revision = sheet.revision
    prior = list(signatures(sheet).values_list("pk", flat=True))
    race = run_interleaved(
        monkeypatch,
        testing,
        "record_event",
        native_write,
        lambda: sign(sheet, action, actor, source_token=preview.token),
        pause=0.75,
    )
    assert not isinstance(race["first"], Exception), race
    refusal = race["second"]
    assert isinstance(refusal, ValidationError) and links.STALE in refusal.messages, race
    sheet.refresh_from_db()
    assert sheet.revision == revision
    assert list(signatures(sheet).values_list("pk", flat=True)) == prior
    # A fresh preview allows signing against the evidence that actually committed.
    return signed(sheet, action, actor)


def test_submit_test_while_signing_its_worksheet(integrated, monkeypatch):
    actor = integrated["people"]["analyst"]
    test = assign(integrated)
    sheet = open_sheet(integrated, test, checklist(integrated))
    record(sheet)
    testing.record_observation(
        actor=actor,
        test=test,
        value=Decimal("100.20"),
        raw_reference="SYN-SOURCE",
        reason="Synthetic record",
    )
    test.refresh_from_db()

    def submit():
        return testing.submit_test(
            actor=actor, test=test, expected_revision=test.revision, reason="Synthetic submission"
        )

    submitted = race_signature(monkeypatch, submit, sheet, "submit", actor)
    test.refresh_from_db()
    source = submitted.submission["linked_test"]
    assert source["revision"] == test.revision
    assert source["state"] == test.state == AnalyticalTest.State.SUBMITTED


def test_assign_batch_while_cancelling_a_linked_worksheet(integrated, monkeypatch):
    actor = integrated["people"]["analyst"]
    new_version(integrated, checks=True)
    test = assign(integrated)
    sheet = open_sheet(integrated, test, checklist(integrated))
    batch = testing.create_batch(
        actor=actor,
        number="SYN-ORDER-1",
        method_code=test.spec.method.code,
        reason="Synthetic batch",
    )

    def assign_batch():
        return testing.assign_to_batch(
            actor=actor, test=test, batch=batch, reason="Synthetic assignment"
        )

    cancelled = race_signature(monkeypatch, assign_batch, sheet, "cancel", actor)
    test.refresh_from_db()
    assert cancelled.submission["linked_test"]["batch"]["id"] == test.batch_id == batch.pk


def test_return_test_while_reviewing_its_worksheet(integrated, monkeypatch):
    reviewer = integrated["people"]["reviewer"]
    test = assign(integrated)
    sheet = open_sheet(integrated, test, checklist(integrated))
    record(sheet)
    submitted, _ = submit_native(integrated, test)
    waiting = signed(sheet, "submit")

    def return_test():
        return testing.return_test(
            actor=reviewer,
            test=submitted,
            expected_revision=submitted.revision,
            reason="Synthetic correction",
        )

    reviewed = race_signature(monkeypatch, return_test, waiting, "review", reviewer)
    submitted.refresh_from_db()
    assert reviewed.submission["linked_test"]["state"] == AnalyticalTest.State.SUBMITTED
    current = reviewed.review_evidence["linked_test"]
    assert current["state"] == submitted.state == AnalyticalTest.State.OPEN
    assert current["revision"] == submitted.revision


@pytest.mark.parametrize("action", ["batch", "submit", "return"])
def test_writer_rechecks_current_role_after_waiting_for_the_account(
    integrated, monkeypatch, django_user_model, action
):
    from django.contrib.auth.models import Group
    from django.core.exceptions import PermissionDenied

    from accounts import services as accounts

    people = integrated["people"]
    actor = people["reviewer" if action == "return" else "analyst"]
    admin = django_user_model.objects.create_user(username="synthetic_admin")
    admin.groups.add(Group.objects.get_or_create(name="admin")[0])
    if action == "batch":
        new_version(integrated, checks=True)
    test = assign(integrated)
    sheet = open_sheet(integrated, test, checklist(integrated))
    if action == "batch":
        batch = testing.create_batch(
            actor=actor, number="SYN-CHANGE", method_code=test.spec.method.code, reason="New batch"
        )
    elif action == "submit":
        testing.record_observation(
            actor=actor, test=test, value=Decimal("100.20"), raw_reference="SYN-OBS", reason="Read"
        )
        test.refresh_from_db()
    else:
        test, _ = submit_native(integrated, test)

    def write():
        if action == "batch":
            return testing.assign_to_batch(actor=actor, test=test, batch=batch, reason="Assign")
        change = testing.submit_test if action == "submit" else testing.return_test
        return change(actor=actor, test=test, expected_revision=test.revision, reason="Check")

    preview = services.linked_source(sheet)
    race = run_interleaved(
        monkeypatch,
        accounts,
        "record_event",
        lambda: accounts.assign_roles(
            actor=admin, user=actor, roles=["auditor"], reason="Synthetic reassignment"
        ),
        write,
    )
    assert race["first"] == actor
    assert isinstance(race["second"], PermissionDenied), race
    assert services.linked_source(sheet).token == preview.token


def test_returned_work_keeps_the_original_test_submitter_independent(integrated):
    from django.contrib.auth.models import Group

    people = integrated["people"]
    original = people["receiver"]
    original.groups.add(Group.objects.get(name="reviewer"))
    test = assign(integrated)
    sheet = open_sheet(integrated, test, checklist(integrated))
    first = record(sheet)
    testing.record_observation(
        actor=people["analyst"],
        test=test,
        value=Decimal("100.20"),
        raw_reference="SYN-REF",
        reason="First record",
    )
    test.refresh_from_db()
    test, _ = testing.submit_test(
        actor=original, test=test, expected_revision=test.revision, reason="First submission"
    )
    submitted = signed(sheet, "submit")
    assert original.pk in submitted.submission["linked_test"]["authors"]
    test = testing.return_test(
        actor=people["reviewer"], test=test, expected_revision=test.revision, reason="Check note"
    )
    returned = signed(submitted, "return", people["reviewer"])
    record(
        returned,
        replaces=first.pk,
        note="Synthetic identifier confirmed",
        correction_reason="Synthetic correction",
    )
    test, _ = testing.submit_test(
        actor=people["analyst"], test=test, expected_revision=test.revision, reason="Resubmitted"
    )
    current = signed(returned, "submit")
    assert test.submitted_by_id != original.pk
    for action in ("review", "return"):
        assert services.sign_refusal(original, current, action) == links.AUTHOR
        with pytest.raises(ValidationError, match="Another reviewer is needed"):
            signed(current, action, original)
    reviewed = signed(current, "review", people["reviewer"])
    assert original.pk in reviewed.review_evidence["linked_test"]["authors"]
