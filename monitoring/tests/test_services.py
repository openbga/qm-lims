"""Monitoring points, limits, samples, readings and excursion investigations: the services, their
refusals and the database guards, on PostgreSQL."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from core.models import AuditEvent, ElectronicSignature
from monitoring import services
from monitoring.levels import level_of, meets
from monitoring.models import Covered, Investigation, LimitLine, Limits, Point, Reading, Sample

from .conftest import PIN, add_line, approve, log, make_point, read, review

pytestmark = pytest.mark.django_db(transaction=True)


def guarded(sql, params=()):
    with pytest.raises(DatabaseError):
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(sql, params)


def open_investigation(people, readings):
    return services.open_investigation(
        actor=people["quality3"], readings=[r.pk for r in readings], reason="Synthetic excursion"
    )


def findings(people, investigation, who="quality3", **values):
    investigation.refresh_from_db()
    data = {
        "laboratory_check": "Synthetic: sampling and incubation records checked, no error.",
        "identification": "Synthetic: Gram-positive cocci.",
        "cause": "Synthetic: door left open during an intervention.",
        "effect": "Synthetic: no lot exposed.",
        "actions": "Synthetic: retraining of the operators.",
        "quality_reference": "SYN-DEV-1",
        "impact_assessment": None,
        **values,
    }
    return services.record_findings(
        actor=people[who],
        investigation=investigation,
        expected_revision=investigation.revision,
        reason="Synthetic findings",
        **data,
    )


def conclude(people, investigation, who="approver", outcome="confirmed"):
    investigation.refresh_from_db()
    return services.conclude_investigation(
        actor=people[who],
        pin=PIN,
        investigation=investigation,
        expected_revision=investigation.revision,
        reason="Synthetic conclusion",
        outcome=outcome,
        conclusion="Synthetic: the excursion was real and is corrected.",
    )


# Judgement -----------------------------------------------------------------------------------


class Line:
    def __init__(self, direction="max", alert=None, action="10"):
        self.direction = direction
        self.alert = Decimal(alert) if alert is not None else None
        self.action = Decimal(action)


@pytest.mark.parametrize(
    ("qualifier", "value", "level"),
    [
        ("", "4", ""),
        ("", "5", ""),  # on the alert level: within it
        ("", "6", "alert"),
        ("", "10", "alert"),  # on the action limit: within it
        ("", "11", "action"),
        ("<", "5", ""),  # below 5: shown within both
        ("<", "8", "alert"),  # below 8 does not show it is within the alert level
        ("<", "12", "action"),
        (">", "1", "action"),  # more than 1 never shows it is within a limit
        (">", "300", "action"),
    ],
)
def test_a_reading_is_judged_against_not_more_than_limits(qualifier, value, level):
    assert level_of(Line(alert="5"), qualifier, Decimal(value)) == level


@pytest.mark.parametrize(
    ("qualifier", "value", "level"),
    [
        ("", "0.95", ""),
        ("", "0.92", "alert"),
        ("", "0.90", "alert"),
        ("", "0.89", "action"),
        (">", "0.95", ""),
        ("<", "0.99", "action"),
    ],
)
def test_a_reading_is_judged_against_not_less_than_limits(qualifier, value, level):
    line = Line(direction="min", alert="0.93", action="0.90")
    assert level_of(line, qualifier, Decimal(value)) == level


def test_meets_is_exact():
    assert meets("max", Decimal("0.1"), "", Decimal("0.10000000"))
    assert not meets("max", Decimal("0.1"), "", Decimal("0.10000001"))


# Points and limits ---------------------------------------------------------------------------


def test_quality_creates_a_point_and_others_cannot(people):
    for who in ("analyst", "reviewer", "admin", "auditor"):
        with pytest.raises(PermissionDenied):
            services.create_point(
                actor=people[who],
                reason="x",
                code="SYN-X",
                name="x",
                area="x",
                kind="surface",
            )
    point = services.create_point(
        actor=people["author"],
        reason="Synthetic plan",
        code="SYN-S-01",
        name="Synthetic bench surface",
        area="Synthetic room",
        kind="surface",
    )
    assert AuditEvent.objects.filter(action="monitoring_point.created", object_id=str(point.pk))
    with pytest.raises(ValidationError):
        services.create_point(
            actor=people["author"],
            reason="Synthetic plan",
            code="syn-s-01",
            name="Duplicate",
            area="Synthetic room",
            kind="surface",
        )


def test_limits_are_approved_by_another_quality_person(people):
    point, limits = make_point(people, approved=False)
    with pytest.raises(PermissionDenied):
        approve(limits, people["author"])
    assert services.approval_denial(people["author"], limits) == services.INDEPENDENT_APPROVAL
    # Whoever adds a parameter is a drafter too.
    add_line(
        limits, people["approver"], code="viable-surface", unit="CFU/plate", alert=None, action="5"
    )
    with pytest.raises(PermissionDenied):
        approve(limits, people["approver"])
    with pytest.raises(PermissionDenied):
        approve(limits, people["reviewer"])
    approved = approve(limits, people["quality3"])
    assert approved.state == Limits.State.APPROVED
    assert approved.content["schema"] == "oq.monitoring-limits/1"
    assert [line["code"] for line in approved.content["lines"]] == [
        "viable-air",
        "viable-surface",
    ]
    assert ElectronicSignature.objects.filter(
        object_type="monitoring.limits", object_id=str(limits.pk), meaning="approved"
    ).exists()
    assert services.current_limits(point) == approved


def test_a_wrong_pin_or_a_stale_revision_refuses_approval(people):
    _, limits = make_point(people, approved=False)
    limits.refresh_from_db()
    with pytest.raises(ValidationError):
        services.approve_limits(
            actor=people["approver"],
            pin="00000000",
            limits=limits,
            expected_revision=limits.revision,
            reason="Synthetic",
        )
    with pytest.raises(ValidationError):
        services.approve_limits(
            actor=people["approver"],
            pin=PIN,
            limits=limits,
            expected_revision=limits.revision - 1,
            reason="Synthetic",
        )
    assert AuditEvent.objects.filter(action="signature.denied", actor=people["approver"]).exists()
    limits.refresh_from_db()
    assert limits.state == Limits.State.DRAFT


@pytest.mark.parametrize(
    ("values", "field"),
    [
        ({"alert": "10", "action": "10"}, "alert"),
        ({"alert": "12", "action": "10"}, "alert"),
        ({"direction": "min", "alert": "0.8", "action": "0.9", "result_type": "numeric"}, "alert"),
        ({"alert": "2.5", "action": "10"}, "alert"),
        ({"alert": None, "action": "-1"}, "action"),
    ],
)
def test_a_parameter_needs_consistent_levels(people, values, field):
    _, limits = make_point(people, approved=False)
    values = {
        k: (Decimal(v) if isinstance(v, str) and k in ("alert", "action") else v)
        for k, v in values.items()
    }
    with pytest.raises(ValidationError) as caught:
        add_line(limits, people["author"], code="other", **values)
    assert field in caught.value.message_dict


def test_a_parameter_applies_at_any_time_or_separately_at_rest_and_in_operation(people):
    _, limits = make_point(people, approved=False, lines=[{"occupancy": "at_rest"}])
    add_line(limits, people["author"], occupancy="in_operation", alert=None, action="20")
    with pytest.raises(ValidationError) as caught:
        add_line(limits, people["author"], occupancy="any")
    assert "occupancy" in caught.value.message_dict
    with pytest.raises(ValidationError) as caught:
        add_line(limits, people["author"], occupancy="at_rest")
    assert "occupancy" in caught.value.message_dict


def test_a_version_needs_a_parameter_and_a_draft_keeps_one_at_a_time(people):
    point, limits = make_point(people, approved=False, lines=[])
    assert services.version_problems(limits) == ["Add at least one parameter."]
    with pytest.raises(ValidationError):
        approve(limits, people["approver"])
    with pytest.raises(ValidationError):
        services.draft_limits(
            actor=people["author"], point=point, reason="x", rationale="Synthetic"
        )


def test_approving_a_new_version_supersedes_the_one_in_force(people):
    point, first = make_point(people)
    draft = services.draft_limits(
        actor=people["quality3"],
        point=point,
        reason="Synthetic review of the limits",
        classification="Grade B",
        rationale="Synthetic tightened limits",
    )
    # The draft starts with the parameters of the version in force.
    assert list(draft.lines.values_list("code", flat=True)) == ["viable-air"]
    line = draft.lines.get()
    draft.refresh_from_db()
    services.remove_line(
        actor=people["quality3"], line=line, expected_revision=draft.revision, reason="Tighten"
    )
    add_line(draft, people["quality3"], alert=Decimal("3"), action=Decimal("8"))
    second = approve(draft, people["author"])
    first.refresh_from_db()
    assert first.superseded_at == second.approved_at
    assert services.current_limits(point) == second
    assert services.in_force(point, first.approved_at) == first


def test_a_retired_point_takes_no_sample_and_no_limits(people):
    point, limits = make_point(people)
    with pytest.raises(PermissionDenied):
        services.retire_point(
            actor=people["analyst"], point=point, expected_revision=point.revision, reason="x"
        )
    services.retire_point(
        actor=people["author"],
        point=point,
        expected_revision=point.revision,
        reason="Synthetic: the room was rebuilt",
    )
    with pytest.raises(ValidationError):
        log(people, point)
    with pytest.raises(ValidationError):
        services.draft_limits(actor=people["author"], point=point, reason="x", rationale="x")
    assert point not in services.sampled_points()


# Samples and readings ------------------------------------------------------------------------


def test_a_sample_is_judged_by_the_version_in_force_when_it_was_taken(people):
    point, first = make_point(people)
    taken = timezone.now()
    draft = services.draft_limits(
        actor=people["quality3"], point=point, reason="Synthetic", rationale="Synthetic v2"
    )
    second = approve(draft, people["author"])
    earlier = log(people, point, taken_at=taken)
    later = log(people, point, taken_at=timezone.now())
    assert earlier.limits == first
    assert later.limits == second


def test_logging_refuses_what_cannot_be_judged(people):
    point, _ = make_point(people)
    unapproved, _ = make_point(people, code="SYN-B-02", approved=False)
    with pytest.raises(PermissionDenied):
        log(people, point, who="reviewer")
    with pytest.raises(ValidationError) as caught:
        log(people, unapproved)
    assert "taken_at" in caught.value.message_dict
    with pytest.raises(ValidationError) as caught:
        log(people, point, taken_at=timezone.now() + timedelta(hours=1))
    assert "taken_at" in caught.value.message_dict
    with pytest.raises(ValidationError) as caught:
        log(people, point, taken_at=timezone.now() - timedelta(days=3))
    assert "taken_at" in caught.value.message_dict  # before any version was approved
    with pytest.raises(ValidationError) as caught:
        services.log_sample(
            actor=people["analyst"],
            point=point,
            taken_at=timezone.now(),
            taken_by=people["reviewer"],
            occupancy="in_operation",
        )
    assert "taken_by" in caught.value.message_dict


def test_only_the_parameters_for_the_occupancy_apply(people):
    point, _ = make_point(
        people,
        kind="particles",
        lines=[
            {
                "code": "particles-05",
                "name": "Particles ≥ 0.5 µm",
                "unit": "particles/m³",
                "alert": None,
                "action": "3520",
                "occupancy": "at_rest",
            },
            {
                "code": "particles-05",
                "name": "Particles ≥ 0.5 µm",
                "unit": "particles/m³",
                "alert": None,
                "action": "352000",
                "occupancy": "in_operation",
            },
        ],
    )
    with pytest.raises(ValidationError) as caught:
        log(people, point, occupancy="not_applicable")
    assert "occupancy" in caught.value.message_dict
    at_rest = log(people, point, occupancy="at_rest")
    read(people, at_rest, {"particles-05": ("", "4000")})
    in_operation = log(people, point, occupancy="in_operation")
    read(people, in_operation, {"particles-05": ("", "4000")})
    assert Reading.objects.get(sample=at_rest).level == "action"
    assert Reading.objects.get(sample=in_operation).level == ""


def test_readings_are_judged_when_recorded_and_can_be_added_until_review(people):
    point, _ = make_point(
        people,
        kind="water",
        lines=[
            {
                "code": "toc",
                "name": "Total organic carbon",
                "unit": "ppb",
                "result_type": "numeric",
                "alert": "300",
                "action": "500",
            },
            {
                "code": "bioburden",
                "name": "Total aerobic count",
                "unit": "CFU/100 mL",
                "alert": "5",
                "action": "10",
            },
        ],
    )
    sample = log(people, point, occupancy="not_applicable")
    read(people, sample, {"toc": ("", "350.5")})
    sample.refresh_from_db()
    assert sample.state == Sample.State.AWAITING_REVIEW
    assert Reading.objects.get(sample=sample).level == "alert"
    with pytest.raises(ValidationError):
        read(people, sample, {"toc": ("", "100")})  # already read: correct it instead
    with pytest.raises(ValidationError):
        read(people, sample, {"bioburden": ("", "2.5")})  # a count is whole
    read(people, sample, {"bioburden": (">", "300")}, who="analyst2")
    assert Reading.objects.get(sample=sample, line__code="bioburden").level == "action"
    assert {e.pk for e in services.open_excursions()} == set(
        Reading.objects.filter(sample=sample).values_list("pk", flat=True)
    )
    sample.refresh_from_db()
    assert sample.readings_by == people["analyst"]


def test_no_reading_is_recorded_with_its_reason_and_reviewed(people):
    point, _ = make_point(people)
    sample = log(people, point)
    with pytest.raises(ValidationError):
        services.record_readings(
            actor=people["analyst"], sample=sample, expected_revision=sample.revision, values={}
        )
    services.record_readings(
        actor=people["analyst"],
        sample=sample,
        expected_revision=sample.revision,
        no_reading="Synthetic: the plate was dropped",
    )
    sample.refresh_from_db()
    assert sample.state == Sample.State.AWAITING_REVIEW
    assert sample.no_reading.startswith("Synthetic")
    with pytest.raises(ValidationError):
        read(people, sample, {"viable-air": ("", "1")})
    review(people, sample)


def test_a_correction_keeps_the_original_and_is_judged_again(people):
    point, _ = make_point(people)
    sample = log(people, point)
    read(people, sample, {"viable-air": ("", "12")})
    original = Reading.objects.get(sample=sample)
    assert original.level == "action"
    sample.refresh_from_db()
    with pytest.raises(PermissionDenied):
        services.correct_reading(
            actor=people["reviewer"],
            reading=original,
            expected_revision=sample.revision,
            qualifier="",
            value=Decimal("2"),
            reason="x",
        )
    with pytest.raises(ValidationError):
        services.correct_reading(
            actor=people["analyst2"],
            reading=original,
            expected_revision=sample.revision,
            qualifier="",
            value=Decimal("12"),
            reason="Synthetic",
        )
    correction = services.correct_reading(
        actor=people["analyst2"],
        reading=original,
        expected_revision=sample.revision,
        qualifier="",
        value=Decimal("2"),
        reason="Synthetic: 2 colonies, the 1 was read as 12",
    )
    assert correction.replaces == original and correction.level == ""
    assert list(services.current_readings(sample)) == [correction]
    assert not services.open_excursions().exists()
    assert Reading.objects.filter(sample=sample).count() == 2
    sample.refresh_from_db()
    with pytest.raises(ValidationError):  # the stale page of the original
        services.correct_reading(
            actor=people["analyst2"],
            reading=original,
            expected_revision=sample.revision,
            qualifier="",
            value=Decimal("3"),
            reason="Synthetic",
        )
    # Whoever corrected a reading is a data author.
    assert services.review_denial(people["analyst_reviewer"], sample) == ""
    assert people["analyst2"].pk in services.data_authors([sample])


def test_the_review_is_independent_and_freezes_the_sample(people):
    point, _ = make_point(people)
    sample = services.log_sample(
        actor=people["analyst"],
        point=point,
        taken_at=timezone.now(),
        taken_by=people["analyst_reviewer"],
        occupancy="in_operation",
    )
    read(people, sample, {"viable-air": ("", "7")})
    sample.refresh_from_db()
    assert services.review_denial(people["analyst_reviewer"], sample) == services.INDEPENDENT_REVIEW
    with pytest.raises(PermissionDenied):
        review(people, sample, who="analyst_reviewer")
    with pytest.raises(PermissionDenied):
        review(people, sample, who="approver")  # quality is not a reviewer
    reviewed = review(people, sample)
    assert reviewed.state == Sample.State.REVIEWED
    assert reviewed.content["schema"] == "oq.monitoring-sample/1"
    assert reviewed.content["readings"][0]["level"] == "alert"
    with pytest.raises(ValidationError):
        read(people, sample, {"viable-air": ("", "1")})
    with pytest.raises(ValidationError):
        services.correct_reading(
            actor=people["analyst2"],
            reading=Reading.objects.get(sample=sample),
            expected_revision=reviewed.revision,
            qualifier="",
            value=Decimal("1"),
            reason="x",
        )


# Investigations ------------------------------------------------------------------------------


def excursion(people, point, value="12"):
    sample = log(people, point)
    read(people, sample, {"viable-air": ("", value)})
    return Reading.objects.get(sample=sample)


def test_an_investigation_covers_open_excursions_once(people):
    point, _ = make_point(people)
    first = excursion(people, point)
    within = excursion(people, point, value="1")
    with pytest.raises(PermissionDenied):
        services.open_investigation(actor=people["analyst"], readings=[first.pk], reason="x")
    with pytest.raises(ValidationError):
        open_investigation(people, [within])
    investigation = open_investigation(people, [first])
    assert Covered.objects.filter(investigation=investigation).count() == 1
    with pytest.raises(ValidationError):
        open_investigation(people, [first])
    # A covered reading is no longer corrected: the investigation records what was found.
    sample = first.sample
    sample.refresh_from_db()
    with pytest.raises(ValidationError):
        services.correct_reading(
            actor=people["analyst2"],
            reading=first,
            expected_revision=sample.revision,
            qualifier="",
            value=Decimal("1"),
            reason="x",
        )
    second = excursion(people, point, value="7")
    investigation.refresh_from_db()
    services.add_excursions(
        actor=people["quality3"],
        investigation=investigation,
        readings=[second.pk],
        expected_revision=investigation.revision,
        reason="Synthetic: same shift",
    )
    assert not services.open_excursions().exists()


def test_the_conclusion_needs_findings_reviewed_samples_and_independence(people):
    point, _ = make_point(people)
    reading = excursion(people, point)
    investigation = open_investigation(people, [reading])
    problems = services.conclusion_problems(investigation)
    assert len(problems) == 4  # three findings, the review
    findings(people, investigation)
    investigation.refresh_from_db()
    assert services.conclusion_problems(investigation) == [
        f"Review the samples first: {reading.sample.identifier}."
    ]
    with pytest.raises(ValidationError):
        conclude(people, investigation)
    review(people, reading.sample)
    # Whoever recorded findings, or data of a covered sample, does not conclude it.
    with pytest.raises(PermissionDenied):
        conclude(people, investigation, who="quality3")
    with pytest.raises(PermissionDenied):
        conclude(people, investigation, who="analyst")
    investigation.refresh_from_db()
    findings(people, investigation, who="quality3", actions="")
    with pytest.raises(ValidationError):  # a confirmed excursion needs its actions
        conclude(people, investigation)
    concluded = conclude(people, investigation, outcome="not_confirmed")
    assert concluded.state == Investigation.State.CONCLUDED
    assert concluded.content["schema"] == "oq.excursion-investigation/1"
    assert concluded.content["excursions"][0]["level"] == "action"
    with pytest.raises(ValidationError):
        findings(people, concluded, who="quality3", cause="Changed")


def test_a_named_impact_assessment_is_concluded_first(people):
    from impact import services as impact

    point, _ = make_point(people)
    reading = excursion(people, point)
    review(people, reading.sample)
    investigation = open_investigation(people, [reading])
    assessment = impact.start(
        actor=people["quality3"],
        cause="other",
        title="Synthetic grade B excursion",
        description="Synthetic: lots filled in the room during the shift",
        found_on=timezone.localdate(),
        period_from=timezone.localdate() - timedelta(days=1),
        period_until=timezone.localdate(),
    )
    findings(people, investigation, impact_assessment=assessment)
    investigation.refresh_from_db()
    assert any("still open" in p for p in services.conclusion_problems(investigation))
    assessment.refresh_from_db()
    impact.conclude(
        actor=people["author"],
        pin=PIN,
        assessment=assessment,
        expected_revision=assessment.revision,
        reason="Synthetic conclusion",
    )
    concluded = conclude(people, investigation)
    assert concluded.content["impact_assessment"]["label"] == assessment.label


# Database guards -----------------------------------------------------------------------------


def test_the_database_keeps_approved_and_reviewed_records(people):
    point, limits = make_point(people)
    reading = excursion(people, point)
    sample = reading.sample
    review(people, sample)
    investigation = open_investigation(people, [reading])
    line = LimitLine.objects.get(limits=limits)
    guarded("DELETE FROM monitoring_point WHERE id = %s", [point.pk])
    guarded(
        "UPDATE monitoring_point SET name = 'x', revision = revision + 1 WHERE id = %s", [point.pk]
    )
    guarded("UPDATE monitoring_limits SET rationale = 'x' WHERE id = %s", [limits.pk])
    guarded("DELETE FROM monitoring_limitline WHERE id = %s", [line.pk])
    guarded("UPDATE monitoring_limitline SET action = 99 WHERE id = %s", [line.pk])
    guarded(
        "UPDATE monitoring_sample SET note = 'x', revision = revision + 1 WHERE id = %s",
        [sample.pk],
    )
    guarded("UPDATE monitoring_reading SET value = 1 WHERE id = %s", [reading.pk])
    guarded("DELETE FROM monitoring_reading WHERE id = %s", [reading.pk])
    guarded("DELETE FROM monitoring_covered WHERE investigation_id = %s", [investigation.pk])
    guarded("DELETE FROM monitoring_investigation WHERE id = %s", [investigation.pk])
    assert Point.objects.filter(pk=point.pk).exists()


def test_the_database_refuses_a_reading_of_another_version_or_after_review(people):
    point, limits = make_point(people)
    other, other_limits = make_point(people, code="SYN-B-03")
    sample = log(people, point)
    foreign = LimitLine.objects.get(limits=other_limits)
    guarded(
        "INSERT INTO monitoring_reading (sample_id, line_id, qualifier, value, level, reason, "
        "recorded_by_id, recorded_at) VALUES (%s, %s, '', 1, '', '', %s, now())",
        [sample.pk, foreign.pk, people["analyst"].pk],
    )
    read(people, sample, {"viable-air": ("", "1")})
    review(people, sample)
    own = LimitLine.objects.get(limits=limits)
    guarded(
        "INSERT INTO monitoring_reading (sample_id, line_id, qualifier, value, level, reason, "
        "recorded_by_id, recorded_at, replaces_id) VALUES (%s, %s, '', 2, '', 'x', %s, now(), %s)",
        [sample.pk, own.pk, people["analyst"].pk, Reading.objects.get(sample=sample).pk],
    )


# Independence across roles, stale pages and wrong PINs -----------------------------------------


def test_a_data_author_holding_quality_does_not_conclude(people):
    point, _ = make_point(people)
    sample = log(people, point, who="quality_analyst")
    read(people, sample, {"viable-air": ("", "12")}, who="analyst")
    review(people, sample)
    reading = Reading.objects.get(sample=sample)
    investigation = open_investigation(people, [reading])
    findings(people, investigation)
    investigation.refresh_from_db()
    assert services.conclusion_denial(people["quality_analyst"], investigation) == (
        services.INDEPENDENT_CONCLUSION
    )
    with pytest.raises(PermissionDenied):
        conclude(people, investigation, who="quality_analyst")
    conclude(people, investigation)


def test_a_reviewer_who_corrected_a_reading_does_not_review_it(people):
    point, _ = make_point(people)
    sample = log(people, point)
    read(people, sample, {"viable-air": ("", "3")})
    sample.refresh_from_db()
    services.correct_reading(
        actor=people["analyst_reviewer"],
        reading=Reading.objects.get(sample=sample),
        expected_revision=sample.revision,
        qualifier="",
        value=Decimal("4"),
        reason="Synthetic: recount",
    )
    sample.refresh_from_db()
    assert services.review_denial(people["analyst_reviewer"], sample) == services.INDEPENDENT_REVIEW
    with pytest.raises(PermissionDenied):
        review(people, sample, who="analyst_reviewer")


def test_whoever_removed_a_parameter_does_not_approve(people):
    _, limits = make_point(
        people, approved=False, lines=[{}, {"code": "viable-surface", "unit": "CFU/plate"}]
    )
    limits.refresh_from_db()
    services.remove_line(
        actor=people["approver"],
        line=limits.lines.get(code="viable-surface"),
        expected_revision=limits.revision,
        reason="Synthetic",
    )
    with pytest.raises(PermissionDenied):
        approve(limits, people["approver"])
    approve(limits, people["quality3"])


def stale(call, **kwargs):
    with pytest.raises(ValidationError) as caught:
        call(**kwargs)
    assert "Record changed" in " ".join(caught.value.messages)


def test_every_change_refuses_a_stale_page(people):
    point, limits = make_point(people, approved=False)
    limits.refresh_from_db()
    old = limits.revision - 1
    stale(
        services.change_limits,
        actor=people["author"],
        limits=limits,
        expected_revision=old,
        reason="x",
        rationale="Changed",
    )
    stale(
        services.add_line,
        actor=people["author"],
        limits=limits,
        expected_revision=old,
        reason="x",
        code="other",
        name="Other",
        unit="CFU/plate",
        result_type="count",
        direction="max",
        alert=None,
        action=Decimal("5"),
        occupancy="any",
    )
    stale(
        services.remove_line,
        actor=people["author"],
        line=limits.lines.get(),
        expected_revision=old,
        reason="x",
    )
    approve(limits, people["approver"])
    point.refresh_from_db()
    stale(
        services.retire_point,
        actor=people["author"],
        point=point,
        expected_revision=point.revision + 1,
        reason="x",
    )
    sample = log(people, point)
    line = limits.lines.get()
    stale(
        services.record_readings,
        actor=people["analyst"],
        sample=sample,
        expected_revision=sample.revision + 1,
        values={line.pk: ("", Decimal("12"))},
    )
    read(people, sample, {"viable-air": ("", "12")})
    sample.refresh_from_db()
    stale(
        services.review_sample,
        actor=people["reviewer"],
        pin=PIN,
        sample=sample,
        expected_revision=sample.revision - 1,
        reason="x",
    )
    with pytest.raises(ValidationError):  # a wrong PIN
        services.review_sample(
            actor=people["reviewer"],
            pin="11111111",
            sample=sample,
            expected_revision=sample.revision,
            reason="x",
        )
    review(people, sample)
    reading = Reading.objects.get(sample=sample)
    investigation = open_investigation(people, [reading])
    stale(
        services.record_findings,
        actor=people["quality3"],
        investigation=investigation,
        expected_revision=investigation.revision + 1,
        reason="x",
        cause="Changed",
    )
    other = excursion(people, point)
    stale(
        services.add_excursions,
        actor=people["quality3"],
        investigation=investigation,
        readings=[other.pk],
        expected_revision=investigation.revision + 1,
        reason="x",
    )
    findings(people, investigation)
    investigation.refresh_from_db()
    with pytest.raises(ValidationError):  # a wrong PIN
        services.conclude_investigation(
            actor=people["approver"],
            pin="11111111",
            investigation=investigation,
            expected_revision=investigation.revision,
            reason="x",
            outcome="confirmed",
            conclusion="x",
        )
    stale(
        services.conclude_investigation,
        actor=people["approver"],
        pin=PIN,
        investigation=investigation,
        expected_revision=investigation.revision - 1,
        reason="x",
        outcome="confirmed",
        conclusion="x",
    )
    concluded = conclude(people, investigation)
    with pytest.raises(ValidationError):  # concluded: it takes no further excursion
        services.add_excursions(
            actor=people["quality3"],
            investigation=concluded,
            readings=[other.pk],
            expected_revision=concluded.revision,
            reason="x",
        )


def test_a_withdrawn_impact_assessment_is_not_named(people):
    from impact import services as impact

    point, _ = make_point(people)
    investigation = open_investigation(people, [excursion(people, point)])
    assessment = impact.start(
        actor=people["quality3"],
        cause="other",
        title="Synthetic assessment started in error",
        description="Synthetic",
        found_on=timezone.localdate(),
        period_from=timezone.localdate(),
        period_until=timezone.localdate(),
    )
    impact.withdraw(
        actor=people["author"],
        pin=PIN,
        assessment=assessment,
        expected_revision=assessment.revision,
        reason="Synthetic: started in error",
    )
    assessment.refresh_from_db()
    with pytest.raises(ValidationError) as caught:
        findings(people, investigation, impact_assessment=assessment)
    assert "impact_assessment" in caught.value.message_dict


def test_a_sample_logged_ahead_of_the_clock_holds_back_a_new_version(people):
    point, first = make_point(people)
    ahead = log(people, point, taken_at=timezone.now() + timedelta(minutes=3))
    assert ahead.limits == first
    draft = services.draft_limits(
        actor=people["quality3"], point=point, reason="Synthetic", rationale="Synthetic v2"
    )
    with pytest.raises(ValidationError) as caught:
        approve(draft, people["author"])
    assert ahead.identifier in " ".join(caught.value.messages)


def test_values_are_read_exactly(people):
    point, limits = make_point(people)
    sample = log(people, point)
    line = limits.lines.get()
    for qualifier, value in (("", "abc"), ("", "NaN"), ("<", "0"), ("", "1.5")):
        sample.refresh_from_db()
        with pytest.raises(ValidationError):
            services.record_readings(
                actor=people["analyst"],
                sample=sample,
                expected_revision=sample.revision,
                values={line.pk: (qualifier, value)},
            )
    assert not Reading.objects.exists()


def test_point_codes_are_unique_whatever_their_case(people):
    make_point(people, code="SYN-CASE-01")
    guarded(
        "INSERT INTO monitoring_point (code, name, area, kind, description, created_by_id, "
        "created_at, retire_reason, revision) VALUES ('syn-case-01', 'x', 'x', 'surface', '', "
        "%s, now(), '', 1)",
        [people["author"].pk],
    )


def test_the_guards_refuse_what_the_services_never_do(people):
    point, first = make_point(people)
    within = excursion(people, point, value="1")
    reading = excursion(people, point)
    investigation = open_investigation(people, [reading])
    # A second supersession, and a line added to an approved version.
    draft = services.draft_limits(
        actor=people["quality3"], point=point, reason="Synthetic", rationale="Synthetic v2"
    )
    approve(draft, people["author"])
    guarded("UPDATE monitoring_limits SET superseded_at = now() WHERE id = %s", [first.pk])
    guarded(
        "INSERT INTO monitoring_limitline (limits_id, code, name, unit, result_type, direction, "
        "action, occupancy) VALUES (%s, 'extra', 'Extra', 'count', 'count', 'max', 1, 'any')",
        [first.pk],
    )
    # A sample going backwards, and one named under a version not in force when taken.
    sample = reading.sample
    guarded(
        "UPDATE monitoring_sample SET state = 'awaiting_readings', readings_by_id = NULL, "
        "readings_at = NULL, revision = revision + 1 WHERE id = %s",
        [sample.pk],
    )
    guarded(
        "INSERT INTO monitoring_sample (point_id, limits_id, taken_at, taken_by_id, occupancy, "
        "note, logged_by_id, logged_at, state, no_reading, content_hash, revision) VALUES "
        "(%s, %s, now(), %s, 'in_operation', '', %s, now(), 'awaiting_readings', '', '', 1)",
        [point.pk, first.pk, people["analyst"].pk, people["analyst"].pk],
    )
    # Covering a reading within its limits, a replaced one, or on a concluded investigation.
    guarded(
        "INSERT INTO monitoring_covered (investigation_id, reading_id, added_by_id, added_at) "
        "VALUES (%s, %s, %s, now())",
        [investigation.pk, within.pk, people["quality3"].pk],
    )
    # A correction of a covered reading.
    guarded(
        "INSERT INTO monitoring_reading (sample_id, line_id, qualifier, value, level, reason, "
        "recorded_by_id, recorded_at, replaces_id) VALUES (%s, %s, '', 1, '', 'x', %s, now(), %s)",
        [sample.pk, reading.line_id, people["analyst"].pk, reading.pk],
    )
    corrected = excursion(people, point)
    corrected.sample.refresh_from_db()
    services.correct_reading(
        actor=people["analyst2"],
        reading=corrected,
        expected_revision=corrected.sample.revision,
        qualifier="",
        value=Decimal("13"),
        reason="Synthetic",
    )
    guarded(
        "INSERT INTO monitoring_covered (investigation_id, reading_id, added_by_id, added_at) "
        "VALUES (%s, %s, %s, now())",
        [investigation.pk, corrected.pk, people["quality3"].pk],
    )
    review(people, sample)
    findings(people, investigation)
    concluded = conclude(people, investigation)
    guarded(
        "UPDATE monitoring_investigation SET cause = 'x', revision = revision + 1 WHERE id = %s",
        [concluded.pk],
    )
    other = excursion(people, point)
    guarded(
        "INSERT INTO monitoring_covered (investigation_id, reading_id, added_by_id, added_at) "
        "VALUES (%s, %s, %s, now())",
        [concluded.pk, other.pk, people["quality3"].pk],
    )
    # A reading on a sample with no reading, or of a line that does not apply to it.
    empty = log(people, point)
    services.record_readings(
        actor=people["analyst"],
        sample=empty,
        expected_revision=empty.revision,
        no_reading="Synthetic: plate lost",
    )
    current = services.current_limits(point).lines.get()
    guarded(
        "INSERT INTO monitoring_reading (sample_id, line_id, qualifier, value, level, reason, "
        "recorded_by_id, recorded_at) VALUES (%s, %s, '', 1, '', '', %s, now())",
        [empty.pk, current.pk, people["analyst"].pk],
    )
    # A retired point changes no more.
    point.refresh_from_db()
    services.retire_point(
        actor=people["author"], point=point, expected_revision=point.revision, reason="Synthetic"
    )
    guarded(
        "UPDATE monitoring_point SET retire_reason = 'x', revision = revision + 1 WHERE id = %s",
        [point.pk],
    )


def test_a_line_for_another_occupancy_is_refused_by_the_database(people):
    point, limits = make_point(
        people,
        lines=[
            {"occupancy": "at_rest"},
            {"occupancy": "in_operation", "alert": None, "action": "20"},
        ],
    )
    sample = log(people, point, occupancy="at_rest")
    in_operation = limits.lines.get(occupancy="in_operation")
    guarded(
        "INSERT INTO monitoring_reading (sample_id, line_id, qualifier, value, level, reason, "
        "recorded_by_id, recorded_at) VALUES (%s, %s, '', 1, '', '', %s, now())",
        [sample.pk, in_operation.pk, people["analyst"].pk],
    )
