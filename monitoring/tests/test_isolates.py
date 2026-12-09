"""Isolates of monitoring samples and their identifications: the services, their refusals, the
investigation's conclusion and the database guards, on PostgreSQL."""

from datetime import timedelta
from decimal import Decimal
from itertools import count

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from core.models import AuditEvent, ElectronicSignature
from monitoring import isolates, services
from monitoring.models import Identification, Isolate, Reading

from .conftest import PIN, approve, log, make_point, read, review

pytestmark = pytest.mark.django_db(transaction=True)

SPECIES = {
    "level": "species",
    "genus": "Staphylococcus",
    "species": "epidermidis",
    "gram": "positive",
    "form": "cocci",
    "method": "maldi",
    "system": "Synthetic mass spectrometer, library v1",
    "confidence": "2.21",
    "contract_laboratory": None,
    "report_reference": "",
    "note": "",
}
LINES = [
    {},
    {
        "code": "tymc",
        "name": "Yeasts and moulds",
        "unit": "CFU/plate",
        "alert": None,
        "action": Decimal("1"),
    },
    {
        "code": "particles",
        "name": "Particles 0.5 µm",
        "unit": "particles/m³",
        "alert": None,
        "action": Decimal("3520"),
    },
]


def guarded(sql, params=(), match=None):
    with pytest.raises(DatabaseError, match=match):
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(sql, params)


CODES = count(1)


def grown(people, values=None):
    point, _ = make_point(people, code=f"SYN-ISO-{next(CODES)}", lines=LINES)
    sample = log(people, point)
    read(
        people,
        sample,
        values or {"viable-air": ("", "12"), "tymc": ("<", "1"), "particles": ("", "100")},
    )
    sample.refresh_from_db()
    return sample


def line_of(sample, code):
    return Reading.objects.get(sample=sample, line__code=code, replaced_by__isnull=True).line


def pick(people, sample, code="viable-air", who="analyst"):
    return isolates.record_isolate(
        actor=people[who],
        sample=sample,
        line=line_of(sample, code),
        colony="Synthetic: small white convex colony",
    )


def identify(people, isolate, who="analyst2", reason="", **values):
    isolate.refresh_from_db()
    return isolates.record_identification(
        actor=people[who],
        isolate=isolate,
        expected_revision=isolate.revision,
        reason=reason,
        **{**SPECIES, "identified_on": timezone.localdate(), **values},
    )


def sign(people, identification, who="reviewer"):
    identification.refresh_from_db()
    return isolates.review_identification(
        actor=people[who],
        pin=PIN,
        identification=identification,
        expected_revision=identification.revision,
        reason="Synthetic identification review",
    )


# Isolates -------------------------------------------------------------------------------------


def test_an_analyst_picks_an_isolate_from_a_count_that_shows_growth(people):
    sample = grown(people)
    assert [r.line.code for r in isolates.growth_readings(sample)] == ["viable-air"]
    with pytest.raises(PermissionDenied):
        pick(people, sample, who="reviewer")
    for code in ("tymc", "particles"):  # no growth; not a count in CFU
        with pytest.raises(ValidationError) as refused:
            pick(people, sample, code=code)
        assert "line" in refused.value.message_dict
    with pytest.raises(ValidationError):
        isolates.record_isolate(
            actor=people["analyst"], sample=sample, line=line_of(sample, "viable-air"), colony=" "
        )
    isolate = pick(people, sample)
    assert isolate.identifier == f"IS-{isolate.pk}"
    assert isolate.revision == 1
    event = AuditEvent.objects.get(object_type="monitoring.isolate", object_id=str(isolate.pk))
    assert event.action == "monitoring_isolate.recorded"
    assert event.actor == people["analyst"]
    assert event.after["reading"]["value"] == "12"
    assert isolates.current_identification(isolate) is None


def test_an_isolate_needs_readings_and_counts_more_than_a_value_as_growth(people):
    point, _ = make_point(people, code="SYN-WAIT", lines=LINES)
    waiting = log(people, point)
    with pytest.raises(ValidationError):
        isolates.record_isolate(
            actor=people["analyst"],
            sample=waiting,
            line=point.versions.get().lines.get(code="viable-air"),
            colony="Synthetic",
        )
    sample = grown(people, {"viable-air": (">", "300")})
    assert pick(people, sample).line.code == "viable-air"
    zero = grown(people, {"viable-air": ("", "0")})
    with pytest.raises(ValidationError):
        pick(people, zero)


def test_a_count_an_isolate_was_taken_from_is_not_corrected_to_no_growth(people):
    sample = grown(people)
    isolate = pick(people, sample)
    reading = Reading.objects.get(sample=sample, line__code="viable-air")
    for qualifier, value in (("", "0"), ("<", "1")):
        sample.refresh_from_db()
        with pytest.raises(ValidationError, match=isolate.identifier):
            services.correct_reading(
                actor=people["analyst2"],
                reading=reading,
                expected_revision=sample.revision,
                qualifier=qualifier,
                value=Decimal(value),
                reason="Synthetic recount",
            )
    sample.refresh_from_db()
    corrected = services.correct_reading(
        actor=people["analyst2"],
        reading=reading,
        expected_revision=sample.revision,
        qualifier="",
        value=Decimal("3"),
        reason="Synthetic recount",
    )
    assert corrected.value == Decimal("3")


# Identifications ------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "values, field",
    [
        ({"genus": ""}, "genus"),
        ({"species": ""}, "species"),
        ({"level": "genus"}, "species"),
        ({"level": "characterised", "species": "", "genus": ""}, None),
        ({"level": "characterised", "species": "", "genus": "", "form": ""}, "form"),
        ({"level": "none", "species": "", "genus": ""}, "note"),
        ({"method": ""}, "method"),
        ({"genus": "Staph1"}, "genus"),
        # Days from the day the test runs, not the day it was collected: a run that crosses
        # midnight would otherwise identify "tomorrow" today.
        ({"identified_on": timedelta(days=1)}, "identified_on"),
        ({"identified_on": timedelta(days=-3)}, "identified_on"),
        ({"level": "kingdom"}, "level"),
    ],
)
def test_each_level_needs_what_it_names_and_nothing_else(people, values, field):
    values = {
        key: timezone.localdate() + value if isinstance(value, timedelta) else value
        for key, value in values.items()
    }
    isolate = pick(people, grown(people))
    if field is None:
        assert identify(people, isolate, **values).organism == "Gram-positive cocci"
        return
    with pytest.raises(ValidationError) as refused:
        identify(people, isolate, **values)
    assert field in refused.value.message_dict


def test_names_are_tidied_and_the_organism_is_worded_by_level(people):
    isolate = pick(people, grown(people))
    first = identify(people, isolate, genus="  staphylococcus ", species="EPIDERMIDIS")
    assert (first.genus, first.species) == ("Staphylococcus", "epidermidis")
    assert first.organism == "Staphylococcus epidermidis"
    assert first.reason == ""
    assert first.state == Identification.State.AWAITING_REVIEW
    other = pick(people, grown(people))
    assert identify(people, other, level="genus", species="").organism == "Staphylococcus sp."
    mould = pick(people, grown(people))
    found = identify(
        people,
        mould,
        level="none",
        genus="",
        species="",
        method="",
        note="Synthetic: no growth on subculture",
    )
    assert found.organism == "Not identified"


def test_a_later_identification_replaces_the_current_one_with_a_reason(people):
    isolate = pick(people, grown(people))
    first = identify(
        people, isolate, level="characterised", genus="", species="", method="microscopy"
    )
    with pytest.raises(ValidationError) as refused:
        identify(people, isolate)
    assert "reason" in refused.value.message_dict
    with pytest.raises(ValidationError, match="Record changed"):
        isolates.record_identification(
            actor=people["analyst2"],
            isolate=isolate,
            expected_revision=1,
            reason="Synthetic",
            **{**SPECIES, "identified_on": timezone.localdate()},
        )
    second = identify(people, isolate, reason="Synthetic: identified by mass spectrometry")
    assert second.replaces == first
    assert isolates.current_identification(isolate) == second
    first.refresh_from_db()
    assert first.state == Identification.State.AWAITING_REVIEW  # kept as it was
    with pytest.raises(ValidationError, match="Nothing was changed"):
        identify(people, isolate, reason="Synthetic: again")
    # The replaced one is never reviewed; the current one is.
    with pytest.raises(ValidationError, match="replaces this one"):
        sign(people, first)
    sign(people, second)
    event = AuditEvent.objects.get(
        object_type="monitoring.isolate",
        object_id=str(isolate.pk),
        action="monitoring_isolate.identification_recorded",
        reason="Synthetic: identified by mass spectrometry",
    )
    assert event.before["identification"]["organism"] == "Gram-positive cocci"
    assert event.after["identification"]["organism"] == "Staphylococcus epidermidis"
    assert event.reason == "Synthetic: identified by mass spectrometry"
    # After review, a further identification still replaces it and is reviewed in its turn.
    third = identify(
        people, isolate, species="hominis", reason="Synthetic: sequencing", method="sequencing"
    )
    assert third.replaces == second
    second.refresh_from_db()
    assert second.state == Identification.State.REVIEWED


def test_the_review_is_independent_signed_and_freezes_the_identification(people):
    sample = grown(people)
    isolate = pick(people, sample, who="analyst_reviewer")
    identification = identify(people, isolate, who="analyst")
    assert (
        isolates.review_denial(people["analyst_reviewer"], isolate, identification)
        == isolates.INDEPENDENT_IDENTIFICATION_REVIEW
    )
    with pytest.raises(PermissionDenied):
        sign(people, identification, who="analyst_reviewer")  # recorded the isolate
    with pytest.raises(PermissionDenied):
        sign(people, identification, who="approver")  # quality is not a reviewer
    other = pick(people, sample)
    own = identify(people, other, who="analyst_reviewer")
    with pytest.raises(PermissionDenied):
        sign(people, own, who="analyst_reviewer")  # recorded the identification
    with pytest.raises(ValidationError):
        isolates.review_identification(
            actor=people["reviewer"],
            pin="00000000",
            identification=identification,
            expected_revision=identification.revision,
            reason="Synthetic",
        )
    # The refused attempt is kept though nothing was signed.
    assert AuditEvent.objects.filter(action="signature.denied", actor=people["reviewer"]).exists()
    with pytest.raises(ValidationError, match="Record changed"):
        isolates.review_identification(
            actor=people["reviewer"],
            pin=PIN,
            identification=identification,
            expected_revision=identification.revision + 1,
            reason="Synthetic",
        )
    reviewed = sign(people, identification)
    assert reviewed.state == Identification.State.REVIEWED
    assert reviewed.content["schema"] == "oq.isolate-identification/1"
    assert reviewed.content["isolate"]["identifier"] == isolate.identifier
    assert reviewed.content["reading"]["value"] == "12"
    assert reviewed.content["identification"]["organism"] == "Staphylococcus epidermidis"
    signature = ElectronicSignature.objects.get(
        object_type="monitoring.identification", object_id=str(reviewed.pk)
    )
    assert (signature.meaning, signature.signer) == ("reviewed", people["reviewer"])
    assert signature.revision == reviewed.revision
    with pytest.raises(ValidationError, match="already reviewed"):
        sign(people, reviewed, who="analyst_reviewer")


# Investigations -------------------------------------------------------------------------------


def test_the_conclusion_waits_for_reviewed_identifications_and_freezes_them(people):
    sample = grown(people)
    reading = Reading.objects.get(sample=sample, line__code="viable-air")
    investigation = services.open_investigation(
        actor=people["quality3"], readings=[reading.pk], reason="Synthetic excursion"
    )
    investigation = services.record_findings(
        actor=people["quality3"],
        investigation=investigation,
        expected_revision=investigation.revision,
        reason="Synthetic findings",
        laboratory_check="Synthetic: checked.",
        identification="Synthetic: skin flora.",
        cause="Synthetic: intervention.",
        effect="Synthetic: none.",
        actions="Synthetic: retraining.",
        quality_reference="",
        impact_assessment=None,
    )
    review(people, sample)
    assert services.conclusion_problems(investigation) == []
    isolate = pick(people, sample)
    expected = f"Record and review the identification of the isolates first: {isolate.identifier}."
    assert services.conclusion_problems(investigation) == [expected]
    identification = identify(people, isolate, who="quality_analyst")
    assert services.conclusion_problems(investigation) == [expected]
    sign(people, identification)
    assert services.conclusion_problems(investigation) == []
    # Whoever recorded an isolate or an identification of a covered sample does not conclude.
    assert people["quality_analyst"].pk in services.conclusion_authors(investigation)
    investigation.refresh_from_db()
    with pytest.raises(PermissionDenied):
        services.conclude_investigation(
            actor=people["quality_analyst"],
            pin=PIN,
            investigation=investigation,
            expected_revision=investigation.revision,
            reason="Synthetic",
            outcome="confirmed",
            conclusion="Synthetic",
        )
    concluded = services.conclude_investigation(
        actor=people["approver"],
        pin=PIN,
        investigation=investigation,
        expected_revision=investigation.revision,
        reason="Synthetic conclusion",
        outcome="confirmed",
        conclusion="Synthetic: skin flora from an intervention.",
    )
    assert concluded.content["schema"] == "oq.excursion-investigation/3"
    [frozen] = concluded.content["isolates"]
    assert frozen["identifier"] == isolate.identifier
    assert frozen["identification"]["organism"] == "Staphylococcus epidermidis"
    identification.refresh_from_db()
    assert frozen["identification_hash"] == identification.content_hash


# Database guards ------------------------------------------------------------------------------


def test_the_guards_refuse_what_the_services_never_do(people):
    sample = grown(people)
    isolate = pick(people, sample)
    identification = identify(people, isolate)
    analyst = people["analyst"].pk
    # Isolates: never deleted or changed; only from a count in CFU that shows growth.
    guarded("DELETE FROM monitoring_isolate WHERE id = %s", [isolate.pk], "never deleted")
    changed = "only its revision advances"
    guarded(
        "UPDATE monitoring_isolate SET colony = 'x', revision = 9 WHERE id = %s",
        [isolate.pk],
        changed,
    )
    guarded("UPDATE monitoring_isolate SET revision = 1 WHERE id = %s", [isolate.pk], changed)
    for code in ("tymc", "particles"):
        guarded(
            "INSERT INTO monitoring_isolate (sample_id, line_id, colony, recorded_by_id, "
            "recorded_at, revision) VALUES (%s, %s, 'x', %s, now(), 1)",
            [sample.pk, line_of(sample, code).pk, analyst],
            "isolate is taken from a count",
        )
    point, _ = make_point(people, code="SYN-B-02", lines=LINES)
    waiting = log(people, point)
    guarded(
        "INSERT INTO monitoring_isolate (sample_id, line_id, colony, recorded_by_id, "
        "recorded_at, revision) VALUES (%s, %s, 'x', %s, now(), 1)",
        [waiting.pk, point.versions.get().lines.get(code="viable-air").pk, analyst],
        "sample with readings",
    )
    # Identifications: never deleted; changed only once, by the review.
    guarded(
        "DELETE FROM monitoring_identification WHERE id = %s", [identification.pk], "never deleted"
    )
    guarded(
        "UPDATE monitoring_identification SET genus = 'Bacillus' WHERE id = %s",
        [identification.pk],
        "changes only once",
    )
    guarded(
        "INSERT INTO monitoring_identification (isolate_id, level, genus, species, gram, form, "
        "method, system, confidence, identified_on, report_reference, note, reason, "
        "recorded_by_id, recorded_at, state, content_hash, revision) VALUES (%s, 'genus', "
        "'Bacillus', '', '', '', 'maldi', '', '', now(), '', '', 'x', %s, now(), 'reviewed', "
        "'x', 1)",
        [isolate.pk, analyst],
        "starts awaiting review",
    )
    other = pick(people, sample)
    guarded(
        "INSERT INTO monitoring_identification (isolate_id, level, genus, species, gram, form, "
        "method, system, confidence, identified_on, report_reference, note, reason, "
        "recorded_by_id, recorded_at, state, content_hash, revision, replaces_id) VALUES (%s, "
        "'genus', 'Bacillus', '', '', '', 'maldi', '', '', now(), '', '', 'x', %s, now(), "
        "'awaiting_review', '', 1, %s)",
        [other.pk, analyst, identification.pk],
        "same isolate",
    )
    reviewed = sign(people, identification)
    guarded(
        "UPDATE monitoring_identification SET state = 'reviewed', revision = revision + 1 "
        "WHERE id = %s",
        [reviewed.pk],
        "changes only once",
    )
    # A correction of the count to no growth.
    reading = Reading.objects.get(sample=sample, line__code="viable-air")
    point2, _ = make_point(people, code="SYN-B-03", lines=LINES)
    fresh = log(people, point2)
    read(people, fresh, {"viable-air": ("", "4")})
    fresh_reading = Reading.objects.get(sample=fresh, line__code="viable-air")
    isolates.record_isolate(
        actor=people["analyst"], sample=fresh, line=fresh_reading.line, colony="Synthetic"
    )
    guarded(
        "INSERT INTO monitoring_reading (sample_id, line_id, qualifier, value, level, reason, "
        "recorded_by_id, recorded_at, replaces_id) VALUES (%s, %s, '', 0, '', 'x', %s, now(), %s)",
        [fresh.pk, fresh_reading.line_id, analyst, fresh_reading.pk],
        "not corrected to no growth",
    )
    assert Isolate.objects.filter(sample=sample).count() == 2
    assert reading.sample_id == sample.pk


def test_a_replaced_identification_is_not_reviewed_by_the_database(people):
    isolate = pick(people, grown(people))
    first = identify(people, isolate)
    identify(people, isolate, species="hominis", reason="Synthetic: re-identified")
    guarded(
        "UPDATE monitoring_identification SET state = 'reviewed', reviewed_at = now(), "
        "content = '{}', content_hash = 'x', revision = revision + 1 WHERE id = %s",
        [first.pk],
        "replaced identification is not reviewed",
    )


def test_the_database_refuses_concluding_while_an_isolate_awaits_its_review(people):
    sample = grown(people)
    reading = Reading.objects.get(sample=sample, line__code="viable-air")
    investigation = services.open_investigation(
        actor=people["quality3"], readings=[reading.pk], reason="Synthetic excursion"
    )
    isolate = pick(people, sample)
    identify(people, isolate)
    conclude = (
        "UPDATE monitoring_investigation SET state = 'concluded', outcome = 'confirmed', "
        "conclusion = 'x', concluded_at = now(), content = '{}', content_hash = 'x', "
        "revision = revision + 1 WHERE id = %s"
    )
    with pytest.raises(DatabaseError, match="isolates of its samples"):
        with transaction.atomic(), connection.cursor() as cursor:
            cursor.execute(conclude, [investigation.pk])


def test_an_isolate_of_a_sample_only_a_trend_alert_counted_holds_the_conclusion(people):
    point, limits = make_point(people, code="SYN-ISO-DRIFT", approved=False)
    limits.refresh_from_db()
    services.set_trend_rules(
        actor=people["author"],
        limits=limits,
        expected_revision=limits.revision,
        reason="Synthetic trend rules",
        trend_rules=["drift"],
        drift_count=5,
    )
    approve(limits, people["approver"])
    samples = []
    for value in ("0", "1", "2", "3", "4"):
        sample = log(people, point)
        read(people, sample, {"viable-air": ("", value)})
        samples.append(sample)
    last = Reading.objects.get(sample=samples[-1])
    investigation = services.open_investigation(
        actor=people["quality3"], readings=[], alerts=[last.pk], reason="Synthetic drift"
    )
    counted = samples[2]  # neither an excursion nor the alert's reading: counted by the rule
    counted.refresh_from_db()
    isolate = pick(people, counted)
    assert counted.pk in [s.pk for s in services.covered_samples(investigation)]
    assert services.conclusion_problems(investigation)[-1] == (
        f"Record and review the identification of the isolates first: {isolate.identifier}."
    )
    guarded(
        "UPDATE monitoring_investigation SET state = 'concluded', outcome = 'confirmed', "
        "conclusion = 'x', concluded_at = now(), content = '{}', content_hash = 'x', "
        "revision = revision + 1 WHERE id = %s",
        [investigation.pk],
        "isolates of its samples",
    )
