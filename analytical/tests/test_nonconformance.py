"""The nonconformance of an out-of-specification investigation: recorded or corrected from the
record, at the escalation or at the conclusion, kept by the signed conclusion, required for a
confirmed result, and guarded in the database (synthetic data only)."""

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from analytical import services
from analytical.models import Investigation
from core.models import AuditEvent, ElectronicSignature, PINCredential
from nonconformances import services as nonconformances
from nonconformances.models import Nonconformance
from nonconformances.services import Reference

from .conftest import PIN, fresh, record, review, submit

pytestmark = pytest.mark.django_db(transaction=True)

NC = Reference("Synthetic QMS", "NC-SYN-0001", "https://qms.example.invalid/nc/1")


def investigate(people, assigned):
    """An open Phase I investigation of a failing, reviewed identity result."""
    _, _, tests = assigned
    test = record(people, tests["identity"], "1.30")
    _, investigation = submit(people, test)
    review(people, test)
    services.add_entry(
        actor=people["analyst"],
        investigation=investigation,
        kind="assessment",
        text="No laboratory error found",
    )
    return fresh(investigation)


def note(people, investigation, entered=NC, who="reviewer", reason=""):
    investigation = fresh(investigation)
    return services.record_nonconformance(
        actor=people[who],
        investigation=investigation,
        expected_revision=investigation.revision,
        entered=entered,
        reason=reason,
    )


def conclude(people, investigation, outcome="confirmed", who="quality2", **values):
    investigation = fresh(investigation)
    return services.conclude(
        actor=people[who],
        pin=PIN,
        investigation=investigation,
        expected_revision=investigation.revision,
        outcome=outcome,
        assignable_cause="",
        reason="Independent quality conclusion",
        **values,
    )


def events(row, action):
    return AuditEvent.objects.filter(
        object_type="nonconformances.nonconformance", object_id=str(row.pk), action=action
    )


# The reference -------------------------------------------------------------------------------


def test_a_reference_names_a_system_and_a_number_and_an_optional_web_link():
    assert nonconformances.reference() is None
    assert nonconformances.reference(" ", "", "") is None
    assert nonconformances.reference(" QMS ", " NC-1 ") == Reference("QMS", "NC-1", "")
    # The forms offer the system last used: a system alone is no reference.
    assert nonconformances.reference("QMS", " ", "") is None
    refused = {
        ("QMS", "", "https://qms.example.invalid/nc/1"): nonconformances.NUMBER,
        ("", "NC-1", ""): nonconformances.SYSTEM,
        ("QMS", "NC-1", "javascript:alert(1)"): nonconformances.LINK,
        ("QMS", "NC-1", "ftp://qms.example.invalid/1"): nonconformances.LINK,
        ("QMS", "NC-1", "qms.example.invalid/nc/1"): nonconformances.LINK,
        ("QMS", "NC\n1", ""): nonconformances.NUMBER,
        ("Q\tMS", "NC-1", ""): nonconformances.SYSTEM,
        ("Q" * 81, "NC-1", ""): nonconformances.SYSTEM,
        ("QMS", "N" * 61, ""): nonconformances.NUMBER,
        ("QMS", "NC-1", "https://qms.example.invalid/" + "x" * 480): nonconformances.LINK,
        ("QMS", "NC\u202e1", ""): nonconformances.NUMBER,  # reads backwards
        ("QMS", "NC\u20281", ""): nonconformances.NUMBER,  # a line separator
        ("Q\u200bMS", "NC-1", ""): nonconformances.SYSTEM,  # invisible
        ("QMS", "NC-1", "https://user:pw@qms.example.invalid/nc/1"): nonconformances.LINK,
    }
    for entered, field in refused.items():
        with pytest.raises(ValidationError) as caught:
            nonconformances.reference(*entered)
        assert field in caught.value.message_dict, entered


# Recorded from the record ----------------------------------------------------------------------


def test_a_reviewer_records_the_nonconformance_and_corrects_it_with_a_reason(people, assigned):
    investigation = investigate(people, assigned)
    before = investigation.revision
    row = note(people, investigation)
    assert (row.system, row.number, row.link, row.step) == (
        "Synthetic QMS",
        "NC-SYN-0001",
        "https://qms.example.invalid/nc/1",
        "record",
    )
    assert row.recorded_by == people["reviewer"] and row.revision == 1
    assert fresh(investigation).revision == before + 1  # a conclusion page opened before is stale
    (event,) = events(row, "nonconformance.recorded")
    assert event.actor == people["reviewer"]
    assert event.after["subject"] == investigation.label and event.after["number"] == "NC-SYN-0001"

    with pytest.raises(ValidationError, match="why the reference is corrected"):
        note(people, investigation, Reference("Synthetic QMS", "NC-SYN-0002"), who="quality")
    with pytest.raises(ValidationError, match="nothing changed"):
        note(people, investigation, NC, who="quality", reason="Typo")
    corrected = note(
        people,
        investigation,
        Reference("Synthetic QMS", "NC-SYN-0002"),
        who="quality",
        reason="The number was mistyped",
    )
    assert corrected.pk == row.pk and corrected.number == "NC-SYN-0002" and corrected.link == ""
    assert (corrected.corrected_by, corrected.revision) == (people["quality"], 2)
    assert corrected.recorded_by == people["reviewer"]  # who first recorded it stays
    (change,) = events(row, "nonconformance.corrected")
    assert change.before["number"] == "NC-SYN-0001" and change.after["number"] == "NC-SYN-0002"
    assert change.reason == "The number was mistyped"
    assert Nonconformance.objects.filter(investigation=investigation).count() == 1


def test_only_a_reviewer_or_quality_records_it_while_open_and_current(people, assigned):
    investigation = investigate(people, assigned)
    for who in ("analyst", "auditor"):
        with pytest.raises(PermissionDenied):
            note(people, investigation, who=who)
    with pytest.raises(ValidationError, match="Record changed"):
        services.record_nonconformance(
            actor=people["reviewer"],
            investigation=investigation,
            expected_revision=investigation.revision - 1,
            entered=NC,
        )
    assert not Nonconformance.objects.exists()
    conclude(people, investigation, no_nonconformance_reason="Synthetic: handled in the batch")
    with pytest.raises(ValidationError, match="closed"):
        note(people, investigation)
    assert not Nonconformance.objects.exists()


def test_the_escalation_records_the_nonconformance_raised_with_it(people, assigned):
    investigation = investigate(people, assigned)
    escalated = services.escalate(
        actor=people["reviewer"],
        investigation=investigation,
        expected_revision=investigation.revision,
        reason="Full-scale investigation",
        nonconformance=NC,
    )
    assert escalated.phase == "full"
    row = nonconformances.current(escalated)
    assert (row.step, row.recorded_by) == ("escalation", people["reviewer"])
    assert events(row, "nonconformance.recorded").get().reason == (
        "Nonconformance recorded at the escalation."
    )


def test_a_second_nonconformance_is_refused_at_the_escalation(people, assigned):
    investigation = investigate(people, assigned)
    note(people, investigation)
    investigation = fresh(investigation)
    with pytest.raises(ValidationError, match="already recorded"):
        services.escalate(
            actor=people["reviewer"],
            investigation=investigation,
            expected_revision=investigation.revision,
            reason="Full-scale investigation",
            nonconformance=Reference("Synthetic QMS", "NC-SYN-0009"),
        )
    assert fresh(investigation).phase == "laboratory"  # nothing of the escalation was kept
    assert nonconformances.current(investigation).number == "NC-SYN-0001"


# Kept by the conclusion ------------------------------------------------------------------------


def test_a_confirmed_result_is_not_concluded_without_a_nonconformance_or_a_reason(people, assigned):
    investigation = investigate(people, assigned)
    with pytest.raises(ValidationError, match="concluded with its nonconformance"):
        conclude(people, investigation)
    with pytest.raises(ValidationError, match="concluded with its nonconformance"):
        conclude(people, investigation, no_nonconformance_reason="   ")
    assert fresh(investigation).is_open
    assert not ElectronicSignature.objects.filter(object_type="analytical.investigation").exists()
    # The PIN was right: a refused conclusion is not a failed signature attempt.
    assert PINCredential.objects.get(user=people["quality2"]).failures == 0


def test_the_conclusion_keeps_the_nonconformance_recorded_before(people, assigned, make_lot):
    investigation = investigate(people, assigned)
    row = note(people, investigation)
    closed = conclude(people, investigation)
    assert closed.nonconformance == nonconformances.content(fresh(row))
    assert closed.nonconformance["kind"] == "reference"
    signature = ElectronicSignature.objects.get(
        object_type="analytical.investigation", object_id=str(closed.pk), meaning="concluded"
    )
    assert signature.content["nonconformance"]["number"] == "NC-SYN-0001"
    with pytest.raises(ValidationError, match="not both"):
        other = investigate_again(people, make_lot)
        note(people, other)
        conclude(people, other, no_nonconformance_reason="Not needed")


def investigate_again(people, make_lot):
    """A failing identity result of another lot, with its own open investigation."""
    _, sample = make_lot(number="SYN-LOT-2", tests=("identity",))
    (test,), _ = services.assign_tests(actor=people["analyst"], sample=sample, reason="Tests")
    record(people, test, "1.30")
    _, investigation = submit(people, test)
    review(people, test)
    services.add_entry(
        actor=people["analyst"], investigation=investigation, kind="assessment", text="Checked"
    )
    return fresh(investigation)


def test_the_conclusion_records_a_nonconformance_entered_with_it(people, assigned):
    investigation = investigate(people, assigned)
    closed = conclude(people, investigation, nonconformance=NC)
    row = nonconformances.current(closed)
    assert (row.step, row.recorded_by) == ("conclusion", people["quality2"])
    assert closed.nonconformance["number"] == "NC-SYN-0001"
    assert closed.nonconformance["link"] == "https://qms.example.invalid/nc/1"
    assert events(row, "nonconformance.recorded").count() == 1


def test_the_conclusion_keeps_the_reason_none_is_needed(people, assigned):
    investigation = investigate(people, assigned)
    with pytest.raises(ValidationError, match="not both"):
        conclude(people, investigation, nonconformance=NC, no_nonconformance_reason="Not needed")
    closed = conclude(
        people, investigation, no_nonconformance_reason="Synthetic: covered by NC-SYN-0000"
    )
    assert closed.nonconformance == {
        "kind": "not_needed",
        "reason": "Synthetic: covered by NC-SYN-0000",
    }
    assert not Nonconformance.objects.exists()


def test_a_nonconformance_entered_at_the_conclusion_is_refused_beside_a_recorded_one(
    people, assigned
):
    investigation = investigate(people, assigned)
    note(people, investigation)
    with pytest.raises(ValidationError, match="already recorded"):
        conclude(people, investigation, nonconformance=Reference("Other QMS", "NC-9"))
    assert fresh(investigation).is_open


def test_an_invalidated_result_needs_no_nonconformance(people, assigned):
    investigation = investigate(people, assigned)
    services.authorize_retest(
        actor=people["quality"],
        pin=PIN,
        investigation=investigation,
        expected_revision=fresh(investigation).revision,
        kind="retest",
        reason="One retest of the same sample",
    )
    child = fresh(investigation).tests.get()
    record(people, child, "1.01", who="analyst2")
    submit(people, child, who="analyst2")
    review(people, child)
    investigation = fresh(investigation)
    closed = services.conclude(
        actor=people["quality2"],
        pin=PIN,
        investigation=investigation,
        expected_revision=investigation.revision,
        outcome="invalidated",
        assignable_cause="Dilution error documented",
        reason="Independent quality conclusion",
    )
    assert closed.outcome == "invalidated" and closed.nonconformance == {}


# Database guards -------------------------------------------------------------------------------


def raw(sql, params, match):
    with pytest.raises(DatabaseError, match=match):
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(sql, params)


INSERT = (
    "INSERT INTO nonconformances_nonconformance (investigation_id, assessment_id, system, "
    "number, link, step, recorded_by_id, recorded_at, revision) VALUES (%s, %s, %s, %s, %s, "
    "'record', %s, now(), %s)"
)


def test_the_database_keeps_the_reference_and_what_the_conclusion_kept(people, assigned, make_lot):
    from impact import services as impact

    investigation = investigate(people, assigned)
    other = investigate_again(people, make_lot)
    reviewer = people["reviewer"].pk
    row = note(people, investigation)
    raw("DELETE FROM nonconformances_nonconformance WHERE id = %s", [row.pk], "never removed")
    raw(
        "UPDATE nonconformances_nonconformance SET investigation_id = %s, revision = 2, "
        "corrected_at = now(), corrected_by_id = recorded_by_id WHERE id = %s",
        [other.pk, row.pk],
        "belongs to is immutable",
    )
    raw(
        "UPDATE nonconformances_nonconformance SET step = 'conclusion', revision = 2, "
        "corrected_at = now(), corrected_by_id = recorded_by_id WHERE id = %s",
        [row.pk],
        "belongs to is immutable",
    )
    raw(
        "UPDATE nonconformances_nonconformance SET number = 'NC-X', corrected_at = now(), "
        "corrected_by_id = recorded_by_id WHERE id = %s",
        [row.pk],
        "advances its revision",
    )
    raw(INSERT, [investigation.pk, None, "QMS", "NC-2", "", reviewer, 1], "investigation_id_key")
    raw(INSERT, [other.pk, None, "QMS", "NC-3", "", reviewer, 2], "recorded at revision 1")
    raw(INSERT, [None, None, "QMS", "NC-4", "", reviewer, 1], "no longer open")
    raw(INSERT, [other.pk, None, " ", "NC-5", "", reviewer, 1], "nonconformances_named")
    raw(
        INSERT,
        [other.pk, None, "QMS", "NC-6", "javascript:alert(1)", reviewer, 1],
        "nonconformances_web_link",
    )
    assessment = impact.start(
        actor=people["quality"],
        cause="other",
        title="Synthetic mislabelled diluent",
        description="Synthetic: found at the weekly check.",
        found_on=timezone.localdate(),
        period_from=timezone.localdate(),
        period_until=timezone.localdate(),
    )
    raw(
        INSERT,
        [other.pk, assessment.pk, "QMS", "NC-7", "", reviewer, 1],
        "nonconformances_one_subject",
    )
    # What a conclusion keeps: nothing while open, a reference with its number or a reason, and
    # never nothing for a confirmed result.
    raw(
        "UPDATE analytical_investigation SET nonconformance = %s, revision = revision + 1 "
        "WHERE id = %s",
        ['{"kind": "not_needed", "reason": "x"}', other.pk],
        "analytical_investigation_nonconformance_kept",
    )
    close = (
        "UPDATE analytical_investigation SET phase = 'closed', outcome = 'confirmed', "
        "closed_at = now(), conclusion = 'x', nonconformance = %s, revision = revision + 1 "
        "WHERE id = %s"
    )
    raw(close, ["{}", other.pk], "concluded with a nonconformance or the reason")
    for kept in (
        '{"reason": "x"}',
        '{"kind": "not_needed", "reason": " "}',
        '{"kind": "reference", "number": ""}',
        '{"kind": "request"}',
    ):
        raw(close, [kept, other.pk], "a reference with its number or a reason")
    closed = conclude(people, investigation)
    # Once the investigation is closed its reference never changes, and none is added.
    raw(
        "UPDATE nonconformances_nonconformance SET number = 'NC-X', revision = 2, "
        "corrected_at = now(), corrected_by_id = recorded_by_id WHERE id = %s",
        [row.pk],
        "no longer open",
    )
    raw(
        "UPDATE analytical_investigation SET nonconformance = '{}' WHERE id = %s",
        [closed.pk],
        "immutable",
    )
    concluded = conclude(people, other, no_nonconformance_reason="Synthetic: not needed")
    raw(INSERT, [concluded.pk, None, "QMS", "NC-8", "", reviewer, 1], "no longer open")
    assert Investigation.objects.get(pk=closed.pk).nonconformance["number"] == "NC-SYN-0001"
    assert nonconformances.current(closed).number == "NC-SYN-0001"


# The services check what any caller gives them, and a page opened before a change is stale ----


def test_the_services_check_a_reference_from_any_caller(people, assigned):
    investigation = investigate(people, assigned)
    for entered in (
        Reference("QMS", "NC-1", "javascript:alert(1)"),
        Reference("QMS", "", ""),
        Reference("QMS", "NC\u202e1", ""),
        "NC-1",
    ):
        with pytest.raises(ValidationError):
            note(people, investigation, entered)
        with pytest.raises(ValidationError):
            services.escalate(
                actor=people["reviewer"],
                investigation=fresh(investigation),
                expected_revision=fresh(investigation).revision,
                reason="Full-scale investigation",
                nonconformance=entered,
            )
        with pytest.raises(ValidationError):
            conclude(people, investigation, nonconformance=entered)
    assert not Nonconformance.objects.exists()
    assert fresh(investigation).phase == "laboratory"


def test_a_conclusion_or_escalation_opened_before_a_change_is_stale(people, assigned):
    investigation = investigate(people, assigned)
    shown = investigation.revision
    note(people, investigation)
    with pytest.raises(ValidationError, match="Record changed"):
        services.conclude(
            actor=people["quality2"],
            pin=PIN,
            investigation=fresh(investigation),
            expected_revision=shown,
            outcome="confirmed",
            assignable_cause="",
            reason="Opened before the reference was recorded",
        )
    with pytest.raises(ValidationError, match="Record changed"):
        services.escalate(
            actor=people["reviewer"],
            investigation=fresh(investigation),
            expected_revision=shown,
            reason="Opened before the reference was recorded",
        )
    shown = fresh(investigation).revision
    note(
        people,
        investigation,
        Reference("Synthetic QMS", "NC-SYN-0002"),
        who="quality",
        reason="Mistyped",
    )
    with pytest.raises(ValidationError, match="Record changed"):
        services.conclude(
            actor=people["quality2"],
            pin=PIN,
            investigation=fresh(investigation),
            expected_revision=shown,
            outcome="confirmed",
            assignable_cause="",
            reason="Opened before the correction",
        )
    assert fresh(investigation).is_open
    assert not ElectronicSignature.objects.filter(object_type="analytical.investigation").exists()
    assert nonconformances.current(investigation).number == "NC-SYN-0002"
