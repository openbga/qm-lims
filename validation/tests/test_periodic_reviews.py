"""Periodic reviews of access, the audit trail and the system: who performs them, what each
gathers, independence, decisions and findings, the signed conclusion that freezes the evidence,
cancellation, the history kept in the database and the reminders."""

from datetime import timedelta

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from catalog.tests.factories import PIN, person
from core.models import AuditEvent, ElectronicSignature
from planning import reminders
from validation import reviews, services
from validation.models import AccessDecision, PeriodicReview, ReviewFinding

pytestmark = pytest.mark.django_db(transaction=True)

TODAY = timezone.localdate


class Tomorrow:
    """The services' clock a day on, so that a period ending today has ended and the events
    recorded by the test fall in it (timestamps keep the real clock)."""

    now = staticmethod(timezone.now)
    localtime = staticmethod(timezone.localtime)

    @staticmethod
    def localdate(value=None):
        return timezone.localdate(value) + timedelta(days=1)


@pytest.fixture(autouse=True)
def tomorrow(monkeypatch):
    monkeypatch.setattr(services, "timezone", Tomorrow)


def event(actor, action, object_type="analytical.observation", object_id="1", reason="Synthetic"):
    return AuditEvent.objects.create(
        actor=actor, action=action, object_type=object_type, object_id=object_id, reason=reason
    )


def open_review(actor, kind="audit_trail", **changes):
    data = {
        "actor": actor,
        "kind": kind,
        "period_start": TODAY() - timedelta(days=30),
        "period_end": TODAY(),
        "procedure_ref": "SOP-SYN-QA-021 rev 3",
        "sample_size": 5 if kind == "audit_trail" else 0,
    }
    data.update(changes)
    return services.open_review(**data)


def conclude(review, actor, **changes):
    review.refresh_from_db()
    data = {
        "actor": actor,
        "pin": PIN,
        "review": review,
        "expected_revision": review.revision,
        "reason": "Review performed under the procedure",
        "outcome": "no_findings",
        "summary": "Looked at every list; nothing calls for action.",
        "next_due": TODAY() + timedelta(days=90),
        "token": reviews.token(reviews.gather(review)),
        "quality_records": "None in the period." if review.kind == "system" else "",
    }
    data.update(changes)
    return services.conclude_review(**data)


def finding(review, actor, **changes):
    review.refresh_from_db()
    data = {
        "actor": actor,
        "review": review,
        "description": "Two corrections of one result give the same reason.",
        "action": "Ask the analyst's supervisor to check the corrections.",
        "quality_reference": "DEV-SYN-0042",
        "due_on": TODAY() + timedelta(days=14),
        "expected_revision": review.revision,
    }
    data.update(changes)
    return services.record_finding(**data)


def decide(review, actor, account, decision="confirmed", **changes):
    review.refresh_from_db()
    data = {
        "actor": actor,
        "review": review,
        "account": account,
        "decision": decision,
        "note": "Remove the reviewer role." if decision == "change" else "",
        "action": "Administrator removes the role." if decision == "change" else "",
        "expected_revision": review.revision,
    }
    data.update(changes)
    return services.record_decision(**data)


# --- Opening ---------------------------------------------------------------------------------


@pytest.mark.parametrize("role", ["author", "auditor"])
def test_quality_or_an_auditor_opens_a_review_and_becomes_its_reviewer(people, role):
    review = open_review(people[role], kind="system")
    assert review.state == "open" and review.reviewer == people[role]
    assert review.label == f"PR-{review.pk}" and review.sample == [] and review.sample_size == 0
    opened = AuditEvent.objects.get(action="periodic_review.opened")
    assert opened.actor == people[role] and opened.after["procedure_ref"] == "SOP-SYN-QA-021 rev 3"


@pytest.mark.parametrize("role", ["analyst", "reviewer", "admin"])
def test_other_roles_do_not_open_reviews(people, role):
    with pytest.raises(PermissionDenied):
        open_review(people[role])
    assert not PeriodicReview.objects.exists()


def test_a_review_covers_a_period_that_has_ended(people):
    with pytest.raises(ValidationError, match="has ended"):
        open_review(people["author"], period_end=TODAY() + timedelta(days=1))
    with pytest.raises(ValidationError, match="on or after"):
        open_review(people["author"], period_start=TODAY(), period_end=TODAY() - timedelta(days=1))
    with pytest.raises(ValidationError, match="at most"):
        open_review(people["author"], period_start=TODAY() - timedelta(days=1100))
    with pytest.raises(ValidationError, match="procedure"):
        open_review(people["author"], procedure_ref="  ")
    with pytest.raises(ValidationError, match="at random"):
        open_review(people["author"], sample_size=51)
    assert not PeriodicReview.objects.exists()


def test_one_review_of_each_kind_is_open_at_a_time(people):
    first = open_review(people["author"])
    with pytest.raises(ValidationError, match=f"{first.label}.*still open"):
        open_review(people["auditor"])
    open_review(people["auditor"], kind="access")  # another kind is fine


def test_the_random_sample_is_drawn_once_from_other_peoples_events(people):
    mine = [event(people["auditor"], "observation.recorded") for _ in range(40)]
    theirs = {
        str(pk)
        for pk in AuditEvent.objects.exclude(actor=people["auditor"]).values_list("pk", flat=True)
    }
    assert len(theirs) > 5  # the people's PIN enrolments, at least
    review = open_review(people["auditor"], sample_size=5)
    assert len(review.sample) == 5 and set(review.sample) <= theirs
    assert not set(review.sample) & {str(e.pk) for e in mine}
    review.refresh_from_db()
    assert len(review.sample) == 5 and review.sample_size == 5
    sampled = reviews.audit_evidence(review)["sample"]
    assert [entry["id"] for entry in sampled] == review.sample


# --- The audit trail's exceptions --------------------------------------------------------------


def test_each_event_is_listed_once_under_the_first_list_it_belongs_to(people):
    analyst, admin, author = people["analyst"], people["admin"], people["author"]
    expected = {
        "credentials": [
            event(analyst, "signature.denied", "accounts.user", str(analyst.pk)),
            event(analyst, "account.recovery_code_used", "accounts.user", str(analyst.pk)),
        ],
        "access": [
            event(admin, "account.roles_changed", "accounts.user", str(analyst.pk)),
            event(admin, "account.reset_two_factor", "accounts.user", str(author.pk)),
        ],
        "corrections": [
            event(analyst, "observation.corrected"),
            event(analyst, "lot.receipt_corrected", "quality.lot"),
        ],
        "set_aside": [event(analyst, "test.returned"), event(author, "signed.not_completed")],
        "withdrawn": [
            event(author, "signed.withdrawn", "reporting.report"),
            event(author, "signed.rejected", "quality.lot"),
            event(author, "participation.cancelled", "catalog.proficiencyparticipation"),
        ],
        "configuration": [
            event(author, "signed.approved", "catalog.methodrevision"),
            event(author, "rule.superseded", "core.ruleset"),
            event(author, "monitoring_point.retired", "monitoring.point"),
        ],
    }
    routine = [
        event(analyst, "account.password_changed", "accounts.user", str(analyst.pk)),  # own
        event(author, "signed.approved", "quality.lot"),  # a release is not configuration
        event(analyst, "observation.recorded"),
    ]
    review = open_review(people["auditor"])
    evidence = reviews.audit_evidence(review)
    found = {item["key"]: item["events"] for item in evidence["categories"]}
    for key, events in expected.items():
        assert found[key] == [str(e.pk) for e in events], key
    listed = {pk for ids in found.values() for pk in ids}
    assert not listed & {str(e.pk) for e in routine}
    # Every event of the period is counted, the people's PIN enrolments and the opening too.
    assert evidence["total"] == AuditEvent.objects.count()
    assert dict(map(tuple, evidence["actions"]))["signed.approved"] == 2


def test_the_reviewer_took_no_part_in_the_exceptions_it_lists(people):
    event(people["author"], "observation.corrected")
    with pytest.raises(PermissionDenied, match="acted in 1"):
        open_review(people["author"])
    # A refused signature is reported about a person, not something they did to a record.
    event(people["auditor"], "signature.denied", "accounts.user", str(people["auditor"].pk))
    review = open_review(people["auditor"])
    assert reviews.involvement(review, people["auditor"]) == 0
    assert reviews.involvement(review, people["author"]) == 1


def test_an_access_reviewer_made_no_change_to_other_peoples_accounts(people):
    dual = person("admin-quality", "admin", "quality")
    event(dual, "account.roles_changed", "accounts.user", str(people["analyst"].pk))
    with pytest.raises(PermissionDenied, match="other people's accounts"):
        open_review(dual, kind="access")
    # Changing one's own account is not administering access.
    event(people["author"], "account.password_changed", "accounts.user", str(people["author"].pk))
    assert open_review(people["author"], kind="access").reviewer == people["author"]


# --- Access ----------------------------------------------------------------------------------


def test_the_access_review_lists_every_account_with_what_to_look_at(people):
    dual = person("admin-analyst", "admin", "analyst")
    gone = person("former-analyst", "analyst")
    gone.is_active = False
    gone.save()
    root = person("root-like")
    root.is_superuser = True
    root.save()
    review = open_review(people["author"], kind="access")
    accounts = {a["username"]: a for a in reviews.access_evidence(review)["accounts"]}
    assert "Administrator with a laboratory role" in accounts["admin-analyst"]["flags"]
    assert accounts["root-like"]["flags"][:2] == ["Superuser", "No role"]
    assert accounts["analyst-a"]["flags"] == ["Never signed in"]
    assert accounts["former-analyst"]["active"] is False
    assert accounts["former-analyst"]["flags"] == []
    assert accounts["analyst-a"]["pin"] is True and accounts["analyst-a"]["second_factor"] is False
    assert dual.pk in {a["id"] for a in accounts.values()}


def test_access_decisions_are_the_reviewers_but_never_on_their_own_account(people):
    review = open_review(people["author"], kind="access")
    decide(review, people["author"], people["analyst"])
    with pytest.raises(PermissionDenied, match="your own access"):
        decide(review, people["author"], people["author"])
    with pytest.raises(PermissionDenied, match="Only the reviewer"):
        decide(review, people["auditor"], people["reviewer"])
    with pytest.raises(PermissionDenied):
        decide(review, people["analyst"], people["author"])
    # The reviewer's own account is decided by another quality person or auditor who changed
    # no one else's account in the period.
    event(people["approver"], "account.roles_changed", "accounts.user", str(people["analyst"].pk))
    with pytest.raises(PermissionDenied, match="took no part"):
        decide(review, people["approver"], people["author"])
    made = decide(review, people["auditor"], people["author"])
    assert made.recorded_by == people["auditor"] and made.roles == ["quality"]
    recorded = AuditEvent.objects.filter(action="periodic_review.decision_recorded")
    assert recorded.count() == 2 and recorded.last().after["username"] == "qa-author"


def test_a_change_needed_becomes_a_finding_of_the_review(people):
    review = open_review(people["author"], kind="access")
    with pytest.raises(ValidationError, match="what needs to change"):
        decide(review, people["author"], people["dual"], decision="change", note="")
    made = decide(review, people["author"], people["dual"], decision="change")
    assert made.finding.account == people["dual"] and made.finding.number == 1
    assert made.finding.description == "dual-role: Remove the reviewer role."
    assert made.finding.action == "Administrator removes the role."


def test_a_decision_is_out_of_date_once_the_account_changes(people):
    review = open_review(people["author"], kind="access")
    decide(review, people["author"], people["analyst"])
    people["analyst"].groups.add(Group.objects.get(name="reviewer"))
    entry = next(
        a for a in reviews.access_evidence(review)["accounts"] if a["username"] == "analyst-a"
    )
    assert entry["decision"]["current"] is False
    assert entry in reviews.undecided(reviews.access_evidence(review))


def test_an_access_review_is_concluded_once_every_active_account_is_decided(people):
    review = open_review(people["author"], kind="access")
    with pytest.raises(ValidationError, match="without a current decision"):
        conclude(review, people["author"])
    for key, user in people.items():
        decide(review, people["auditor"] if key == "author" else people["author"], user)
    concluded = conclude(review, people["author"])
    assert concluded.state == "concluded"
    frozen = concluded.evidence["access"]["accounts"]
    assert all(a["decision"]["current"] for a in frozen if a["active"])


# --- Findings ------------------------------------------------------------------------------------


def test_findings_are_the_reviewers_and_are_withdrawn_only_while_the_review_is_open(people):
    review = open_review(people["auditor"])
    with pytest.raises(PermissionDenied, match="Only the reviewer"):
        finding(review, people["author"])
    first = finding(review, people["auditor"])
    assert first.label == f"PR-{review.pk}/1" and first.state == "open"
    second = finding(review, people["auditor"], due_on=None, quality_reference="")
    assert second.number == 2
    with pytest.raises(ValidationError, match="due today or later"):
        finding(review, people["auditor"], due_on=TODAY())
    with pytest.raises(ValidationError):
        services.withdraw_finding(
            actor=people["auditor"], finding=second, expected_revision=1, reason=" "
        )
    withdrawn = services.withdraw_finding(
        actor=people["auditor"], finding=second, expected_revision=1, reason="Recorded twice"
    )
    assert withdrawn.state == "withdrawn" and withdrawn.withdrawn_at
    assert AuditEvent.objects.get(action="periodic_review.finding_withdrawn").reason == (
        "Recorded twice"
    )
    concluded = conclude(review, people["auditor"], outcome="findings")
    assert [f["state"] for f in concluded.evidence["findings"]] == ["open", "withdrawn"]
    first.refresh_from_db()
    with pytest.raises(PermissionDenied, match="concluded"):
        services.withdraw_finding(
            actor=people["auditor"], finding=first, expected_revision=1, reason="Too late"
        )


def test_a_finding_is_closed_with_a_signature_after_the_conclusion(people):
    review = open_review(people["auditor"])
    item = finding(review, people["auditor"])
    conclude(review, people["auditor"], outcome="findings")
    with pytest.raises(PermissionDenied):
        services.close_finding(
            actor=people["analyst"],
            pin=PIN,
            finding=item,
            expected_revision=1,
            reason="Done",
            closure="Checked",
        )
    with pytest.raises(ValidationError, match="what was done"):
        services.close_finding(
            actor=people["author"],
            pin=PIN,
            finding=item,
            expected_revision=1,
            reason="Done",
            closure=" ",
        )
    closed = services.close_finding(
        actor=people["author"],
        pin=PIN,
        finding=item,
        expected_revision=1,
        reason="Action complete",
        closure="Supervisor checked both corrections; DEV-SYN-0042 closed.",
    )
    assert closed.state == "closed" and closed.closed_at
    signature = ElectronicSignature.objects.get(meaning="closed")
    assert signature.signer == people["author"] and signature.content["closure"].startswith(
        "Supervisor"
    )
    review.refresh_from_db()
    assert services.review_status(review) == ("Concluded", "success")


# --- Conclusion ----------------------------------------------------------------------------------


def test_the_conclusion_freezes_the_evidence_with_its_checksum(people):
    event(people["analyst"], "observation.corrected", reason="Transcription error")
    review = open_review(people["auditor"], sample_size=1)
    concluded = conclude(review, people["auditor"])
    concluded.refresh_from_db()  # the checksum holds for the evidence as PostgreSQL returns it
    assert concluded.state == "concluded" and concluded.outcome == "no_findings"
    assert concluded.evidence["format"] == "oq.periodic-review/1"
    assert concluded.evidence_sha256 == reviews.checksum(concluded.evidence)
    corrections = next(
        c for c in concluded.evidence["audit_trail"]["categories"] if c["key"] == "corrections"
    )
    assert corrections["count"] == 1
    signature = ElectronicSignature.objects.get(meaning="concluded")
    # The signature binds the checksum; the evidence itself is not copied into it.
    assert signature.content["evidence_sha256"] == concluded.evidence_sha256
    assert "evidence" not in signature.content
    assert AuditEvent.objects.filter(action="signed.concluded", actor=people["auditor"]).exists()


def test_only_the_reviewer_concludes(people):
    review = open_review(people["auditor"])
    with pytest.raises(PermissionDenied, match="Only the reviewer"):
        conclude(review, people["author"])
    with pytest.raises(PermissionDenied):
        conclude(review, people["analyst"])


def test_the_reviewer_who_became_involved_cannot_conclude(people):
    review = open_review(people["auditor"], kind="access")
    event(people["auditor"], "account.roles_changed", "accounts.user", str(people["analyst"].pk))
    with pytest.raises(PermissionDenied, match="took no part"):
        conclude(review, people["auditor"])


def test_a_wrong_pin_is_refused_and_counted(people):
    review = open_review(people["auditor"])
    with pytest.raises(ValidationError):
        conclude(review, people["auditor"], pin="00000000")
    review.refresh_from_db()
    assert review.state == "open"
    assert AuditEvent.objects.filter(action="signature.denied", actor=people["auditor"]).exists()


def test_a_stale_revision_or_changed_evidence_is_refused(people):
    review = open_review(people["auditor"])
    token = reviews.token(reviews.gather(review))
    with pytest.raises(ValidationError, match="Record changed"):
        conclude(review, people["auditor"], expected_revision=review.revision + 1)
    finding(review, people["auditor"])
    with pytest.raises(ValidationError, match="evidence changed"):
        conclude(review, people["auditor"], token=token, outcome="findings")


def test_the_outcome_matches_the_findings(people):
    review = open_review(people["auditor"])
    with pytest.raises(ValidationError, match="Record the findings"):
        conclude(review, people["auditor"], outcome="findings")
    with pytest.raises(ValidationError, match="Only a system review"):
        conclude(review, people["auditor"], outcome="revalidation")
    finding(review, people["auditor"])
    with pytest.raises(ValidationError, match="1 finding"):
        conclude(review, people["auditor"])
    with pytest.raises(ValidationError, match="after today"):
        conclude(review, people["auditor"], outcome="findings", next_due=TODAY() + timedelta(1))
    with pytest.raises(ValidationError, match="Summarize"):
        conclude(review, people["auditor"], outcome="findings", summary=" ")
    assert conclude(review, people["auditor"], outcome="findings").outcome == "findings"


def test_a_system_review_lists_what_it_relies_on_and_the_records_considered(people):
    earlier = open_review(people["auditor"])
    item = finding(earlier, people["auditor"])
    conclude(earlier, people["auditor"], outcome="findings")
    event(people["author"], "signed.approved", "catalog.specificationrevision")
    review = open_review(people["author"], kind="system")
    evidence = reviews.system_evidence(review)
    assert evidence["acceptance"] is None and evidence["rehearsals"] == []
    assert evidence["approvals"] == [
        {
            "object_type": "catalog.specificationrevision",
            "label": "Specification revision",
            "count": 1,
        }
    ]
    assert [r["label"] for r in evidence["reviews"]] == [earlier.label]
    assert [f["id"] for f in evidence["open_findings"]] == [item.pk]
    with pytest.raises(ValidationError, match="List the incidents"):
        conclude(review, people["author"], quality_records=" ")
    finding(review, people["author"])
    concluded = conclude(
        review,
        people["author"],
        outcome="revalidation",
        quality_records="INC-SYN-7 (slow report generation), CC-SYN-12 (upgrade)",
    )
    assert services.review_status(concluded) == ("Concluded: re-validation needed", "danger")


# --- Cancellation ----------------------------------------------------------------------------


def test_an_open_review_is_cancelled_with_a_reason_once_its_findings_are_resolved(people):
    review = open_review(people["auditor"])
    item = finding(review, people["auditor"])
    with pytest.raises(PermissionDenied, match="open findings"):
        services.cancel_review(
            actor=people["auditor"], review=review, expected_revision=2, reason="Wrong period"
        )
    services.withdraw_finding(
        actor=people["auditor"], finding=item, expected_revision=1, reason="Wrong period"
    )
    review.refresh_from_db()
    with pytest.raises(PermissionDenied, match="reviewer or a quality person"):
        services.cancel_review(
            actor=person("auditor-b", "auditor"),
            review=review,
            expected_revision=review.revision,
            reason="Wrong period",
        )
    cancelled = services.cancel_review(
        actor=people["author"], review=review, expected_revision=review.revision, reason="Wrong"
    )
    assert cancelled.state == "cancelled" and cancelled.cancelled_at
    assert AuditEvent.objects.get(action="periodic_review.cancelled").actor == people["author"]
    with pytest.raises(ValidationError, match="cancelled"):
        services.cancel_review(
            actor=people["author"], review=review, expected_revision=cancelled.revision, reason="x"
        )
    assert open_review(people["auditor"]).state == "open"


# --- The database keeps what was recorded ----------------------------------------------------


def _sql(statement, params=()):
    with transaction.atomic(), connection.cursor() as cursor:
        cursor.execute(statement, params)


def test_the_database_keeps_a_concluded_review_and_its_findings(people):
    review = open_review(people["auditor"])
    item = finding(review, people["auditor"])
    concluded = conclude(review, people["auditor"], outcome="findings")
    for statement in (
        "UPDATE validation_periodicreview SET summary = 'Edited', revision = revision + 1 "
        "WHERE id = %s",
        "UPDATE validation_periodicreview SET state = 'open', revision = revision + 1 "
        "WHERE id = %s",
        "DELETE FROM validation_periodicreview WHERE id = %s",
    ):
        with pytest.raises(DatabaseError):
            _sql(statement, [concluded.pk])
    with pytest.raises(DatabaseError, match="while the review is open"):
        _sql(
            "INSERT INTO validation_reviewfinding (review_id, number, description, action, "
            "quality_reference, recorded_by_id, recorded_at, state, closure, revision) "
            "VALUES (%s, 9, 'x', 'y', '', %s, now(), 'open', '', 1)",
            [concluded.pk, people["auditor"].pk],
        )
    for statement in (
        "UPDATE validation_reviewfinding SET description = 'Edited', revision = revision + 1 "
        "WHERE id = %s",
        "DELETE FROM validation_reviewfinding WHERE id = %s",
        "UPDATE validation_reviewfinding SET state = 'withdrawn', withdrawn_at = now(), "
        "revision = revision + 1 WHERE id = %s",
    ):
        with pytest.raises(DatabaseError):
            _sql(statement, [item.pk])


def test_the_database_keeps_access_decisions_and_starts_reviews_open(people):
    review = open_review(people["author"], kind="access")
    made = decide(review, people["author"], people["analyst"])
    for statement in (
        "UPDATE validation_accessdecision SET decision = 'change' WHERE id = %s",
        "DELETE FROM validation_accessdecision WHERE id = %s",
    ):
        with pytest.raises(DatabaseError, match="append-only"):
            _sql(statement, [made.pk])
    with pytest.raises(DatabaseError, match="starts open"):
        _sql(
            "INSERT INTO validation_periodicreview (kind, period_start, period_end, "
            "procedure_ref, sample_size, sample, reviewer_id, opened_at, state, outcome, "
            "summary, quality_records, evidence_sha256, revision) VALUES ('system', "
            "current_date, current_date, 'SOP', 0, '[]', %s, now(), 'concluded', 'findings', "
            "'x', '', '', 1)",
            [people["author"].pk],
        )
    audit = open_review(people["auditor"])
    with pytest.raises(DatabaseError, match="open access review"):
        _sql(
            "INSERT INTO validation_accessdecision (review_id, account_id, decision, note, roles, "
            "active, recorded_by_id, recorded_at) VALUES (%s, %s, 'confirmed', '', '[]', true, "
            "%s, now())",
            [audit.pk, people["analyst"].pk, people["auditor"].pk],
        )


def test_a_decision_on_ones_own_account_is_refused_by_the_database(people):
    review = open_review(people["author"], kind="access")
    with pytest.raises(DatabaseError):
        _sql(
            "INSERT INTO validation_accessdecision (review_id, account_id, decision, note, roles, "
            "active, recorded_by_id, recorded_at) VALUES (%s, %s, 'confirmed', '', '[]', true, "
            "%s, now())",
            [review.pk, people["author"].pk, people["author"].pk],
        )
    assert not AccessDecision.objects.exists()


# --- Reminders -----------------------------------------------------------------------------------


def _due(today, user=None):
    return [r for r in reminders.reminders(today, 30, "periodic_review", user=user)]


@pytest.fixture
def reader(people):
    return people["author"]


def test_the_next_review_and_findings_fall_due_in_the_reminders(people, reader):
    review = open_review(people["auditor"])
    item = finding(review, people["auditor"], due_on=TODAY() + timedelta(days=10))
    conclude(review, people["auditor"], outcome="findings", next_due=TODAY() + timedelta(days=20))
    today = TODAY()
    found = {r.label: r for r in _due(today, reader)}
    assert found["Audit trail review"].status == "Due in 20 days"
    assert found[f"Finding {item.label}"].status == "Due in 10 days"
    later = {r.label: r for r in _due(today + timedelta(days=25), reader)}
    assert later["Audit trail review"].status == "Overdue by 5 days"
    assert later["Audit trail review"].tone == "danger"
    assert not _due(today - timedelta(days=60), reader)  # beyond the window
    # A review of the kind opened since is shown in progress.
    ongoing = open_review(people["auditor"])
    found = {r.label: r for r in _due(today, reader)}
    assert found["Audit trail review"].status == f"In progress: {ongoing.label}"
    # Closing the finding ends its reminder.
    services.close_finding(
        actor=people["author"],
        pin=PIN,
        finding=item,
        expected_revision=1,
        reason="Done",
        closure="Corrections checked.",
    )
    assert f"Finding {item.label}" not in {r.label for r in _due(today, reader)}


def test_periodic_review_reminders_are_shown_only_to_their_readers(people):
    review = open_review(people["auditor"])
    conclude(review, people["auditor"], next_due=TODAY() + timedelta(days=5))
    assert _due(TODAY(), people["author"]) and _due(TODAY(), people["admin"])
    assert not _due(TODAY(), people["analyst"]) and not _due(TODAY(), people["reviewer"])
    assert "periodic_review" not in reminders.shown_kinds(people["analyst"])
    assert not _due(TODAY())  # without a person, only the kinds everyone sees
    assert ReviewFinding.objects.count() == 0


# --- Independence and concurrency, after the independent review -----------------------------


def test_a_finding_about_ones_own_account_is_neither_withdrawn_nor_closed_by_its_subject(people):
    review = open_review(people["author"], kind="access")
    made = decide(review, people["auditor"], people["author"], decision="change")
    item = made.finding
    # The reviewer cannot make the finding about their own access disappear.
    with pytest.raises(PermissionDenied, match="your own account"):
        services.withdraw_finding(
            actor=people["author"], finding=item, expected_revision=1, reason="Not needed"
        )
    with pytest.raises(PermissionDenied, match="closed by someone else"):
        services.close_finding(
            actor=people["author"],
            pin=PIN,
            finding=item,
            expected_revision=1,
            reason="Done",
            closure="Role removed",
        )
    # Its recorder may withdraw it; the decision then no longer counts and is made again.
    services.withdraw_finding(
        actor=people["auditor"], finding=item, expected_revision=1, reason="Wrong account"
    )
    entry = next(
        a for a in reviews.access_evidence(review)["accounts"] if a["username"] == "qa-author"
    )
    assert entry["decision"]["current"] is False
    # Only the person who recorded a finding withdraws it.
    other = finding(review, people["author"])
    with pytest.raises(PermissionDenied, match="recorded a finding"):
        services.withdraw_finding(
            actor=people["auditor"], finding=other, expected_revision=1, reason="x"
        )


def test_access_changed_after_the_period_still_involves_the_reviewer(people, monkeypatch):
    dual = person("admin-auditor", "admin", "auditor")
    review = open_review(dual, kind="access", period_end=TODAY() - timedelta(days=1))
    # While the review is open, the reviewer grants a role, after the period ended.
    event(dual, "account.roles_changed", "accounts.user", str(people["analyst"].pk))
    with pytest.raises(PermissionDenied, match="since the period began"):
        decide(review, dual, people["analyst"])
    with pytest.raises(PermissionDenied, match="since the period began"):
        finding(review, dual)
    with pytest.raises(PermissionDenied, match="took no part"):
        conclude(review, dual)


def test_one_review_of_a_kind_is_open_even_when_two_people_open_one_at_once(people):
    first = open_review(people["author"], kind="system")
    duplicate = PeriodicReview(
        kind="system",
        period_start=first.period_start,
        period_end=first.period_end,
        procedure_ref="SOP-SYN",
        reviewer=people["auditor"],
    )
    with pytest.raises(Exception, match="periodic_review_one_open"), transaction.atomic():
        duplicate.save()


def test_stale_revisions_are_refused(people):
    review = open_review(people["author"], kind="access")
    with pytest.raises(ValidationError, match="changed"):
        decide(review, people["author"], people["analyst"], expected_revision=2)
    with pytest.raises(ValidationError, match="changed"):
        finding(review, people["author"], expected_revision=2)
    item = finding(review, people["author"])
    with pytest.raises(ValidationError, match="changed"):
        services.withdraw_finding(
            actor=people["author"], finding=item, expected_revision=2, reason="x"
        )
    services.withdraw_finding(
        actor=people["author"], finding=item, expected_revision=1, reason="Recorded in error"
    )
    with pytest.raises(ValidationError, match="changed"):
        services.cancel_review(
            actor=people["author"], review=review, expected_revision=1, reason="x"
        )
    with pytest.raises(ValidationError, match="changed"):
        services.close_finding(
            actor=people["auditor"],
            pin=PIN,
            finding=finding(review, people["author"]),
            expected_revision=2,
            reason="x",
            closure="Done",
        )


def test_a_quality_person_who_took_part_does_not_cancel_anothers_review(people):
    review = open_review(people["auditor"])
    event(people["approver"], "observation.corrected")
    with pytest.raises(PermissionDenied, match="acted in 1"):
        services.cancel_review(
            actor=people["approver"], review=review, expected_revision=1, reason="x"
        )


def test_a_decision_names_a_finding_of_its_own_review_and_account(people):
    access = open_review(people["author"], kind="access")
    made = decide(access, people["author"], people["dual"], decision="change")
    for account, finding_id in (
        (people["analyst"].pk, made.finding_id),  # another account's finding
    ):
        with pytest.raises(DatabaseError, match="same review and account"):
            _sql(
                "INSERT INTO validation_accessdecision (review_id, account_id, decision, note, "
                "roles, active, finding_id, recorded_by_id, recorded_at) VALUES (%s, %s, "
                "'change', 'x', '[]', true, %s, %s, now())",
                [access.pk, account, finding_id, people["author"].pk],
            )


def test_an_administrator_changing_credentials_of_others_is_an_access_change(people):
    event(people["admin"], "account.credentials_locked", "accounts.user", str(people["analyst"].pk))
    review = open_review(people["auditor"])
    found = {c["key"]: c["count"] for c in reviews.audit_evidence(review)["categories"]}
    assert found["access"] == 1 and found["credentials"] == 0
