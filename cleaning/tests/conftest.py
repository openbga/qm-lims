"""Synthetic people, an approved method and an approved cleaning plan for a synthetic granulator,
made through the production services only."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.utils import timezone

from analytical import services as analytical
from analytical.models import AnalyticalTest
from catalog import services as catalog
from cleaning import services
from cleaning.models import Verification
from core.services import set_pin
from laboratory import services as laboratory

PIN = "61842937"
PASSWORD = "Synthetic-cleaning-login-2026!"
ROLES = {
    "author": ["quality"],
    "approver": ["quality"],
    "concluder": ["quality"],
    "analyst": ["analyst"],
    "analyst2": ["analyst"],
    "quality_analyst": ["quality", "analyst"],
    "reviewer": ["reviewer"],
    "quality_reviewer": ["quality", "reviewer"],
    "auditor": ["auditor"],
}
EQUIPMENT = "SYN-GRAN-01"


def make_people(django_user_model):
    people = {}
    for name, roles in ROLES.items():
        person = django_user_model.objects.create_user(
            username=f"synthetic_cv_{name}",
            password=PASSWORD,
            first_name="Synthetic",
            last_name=name.title(),
        )
        person.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in roles])
        if name != "auditor":
            set_pin(actor=person, pin=PIN, password=PASSWORD)
        people[name] = person
    return people


def make_method(people, code="syn-cv-hplc", days=365):
    start = timezone.now() - timedelta(days=1)
    _, revision = catalog.create_method(
        actor=people["author"],
        code=code,
        title=f"Synthetic {code}",
        technique="HPLC-UV",
        document_ref=f"SOP-SYN-{code} rev 1",
        suitability_kind="validation",
        suitability_ref=f"VAL-SYN-{code}",
        requires_batch=False,
        effective_from=start,
        effective_until=start + timedelta(days=days),
        reason="Synthetic cleaning method",
    )
    revision.refresh_from_db()
    approved = catalog.approve_revision(
        actor=people["approver"],
        pin=PIN,
        revision=revision,
        expected_revision=revision.revision,
        reason="Independent synthetic method review",
    )
    # Every analyst holds a current qualification for the method: the bench checks it.
    for name in ("analyst", "analyst2", "quality_analyst"):
        qualification = laboratory.record_qualification(
            actor=people["author"],
            user=people[name],
            activity=code,
            evidence_ref=f"QUAL-SYN-{code} rev 1",
            valid_from=start.date(),
            valid_until=(start + timedelta(days=days)).date(),
            reason="Synthetic training evidence",
        )
        laboratory.approve_qualification(
            actor=people["approver"],
            pin=PIN,
            qualification=qualification,
            expected_revision=qualification.revision,
            reason="Independent training evidence review",
        )
    return approved


def fresh(obj):
    return type(obj).objects.get(pk=obj.pk)


def add_location(people, version, code, technique="swab", who="author"):
    version = fresh(version)
    return services.add_location(
        actor=people[who],
        version=version,
        expected_revision=version.revision,
        reason="Synthetic location",
        code=code,
        name=f"Synthetic {code}",
        technique=technique,
    )


def add_residue(people, location, method, code="api", limit="10.0", unit="µg/swab", **values):
    version = fresh(location.version)
    return services.add_residue(
        actor=people[values.pop("who", "author")],
        location=location,
        expected_revision=version.revision,
        reason="Synthetic residue",
        code=code,
        name=values.pop("name", f"Synthetic {code}"),
        kind=values.pop("kind", "product"),
        method=method,
        unit=unit,
        limit=Decimal(limit),
        reporting_decimals=values.pop("reporting_decimals", 1),
    )


def approve(people, version, who="approver"):
    version = fresh(version)
    return services.approve_version(
        actor=people[who],
        pin=PIN,
        version=version,
        expected_revision=version.revision,
        reason="Independent synthetic plan review",
    )


def make_plan(people, method, code="CV-GRAN-01", hold=None):
    """The acceptance plan: two swab locations and a final rinse, approved."""
    plan = services.create_plan(
        actor=people["author"],
        code=code,
        equipment=EQUIPMENT,
        title="Synthetic granulator cleaning verification",
        basis="Synthetic cleaning validation CVP-SYN-01 rev 1",
        visual_inspection="No visible residue on product-contact surfaces.",
        clean_hold_hours=hold,
        reason="Synthetic plan",
    )
    version = services.draft_of(plan)
    for code_, technique in (("bowl", "swab"), ("impeller", "swab"), ("rinse", "rinse")):
        location = add_location(people, version, code_, technique)
        if technique == "rinse":
            add_residue(people, location, method, code="toc", limit="500", unit="ppb", kind="toc")
        else:
            add_residue(people, location, method)
    approve(people, version)
    return plan


@pytest.fixture
def people(django_user_model):
    return make_people(django_user_model)


@pytest.fixture
def method(people):
    return make_method(people)


@pytest.fixture
def plan(people, method):
    return make_plan(people, method)


def start(people, plan, who="analyst", follows=None, cleaned_hours_ago=3):
    return services.start_verification(
        actor=people[who],
        plan=plan,
        cleaning_reference="SYN-CLEAN-0001",
        product="Synthetic product A",
        batch="SYN-BATCH-0001",
        cleaned_at=timezone.now() - timedelta(hours=cleaned_hours_ago),
        reason="Synthetic cleaning finished",
        follows=follows,
    )


def log_all(people, verification, who="analyst", taken_hours_ago=2):
    samples = []
    for location in services.unsampled(verification):
        verification = fresh(verification)
        samples.append(
            services.log_sample(
                actor=people[who],
                verification=verification,
                expected_revision=verification.revision,
                location=location,
                taken_at=timezone.now() - timedelta(hours=taken_hours_ago),
                taken_by=people[who],
            )
        )
    return samples


def by_key(verification):
    return {
        (t.cleaning_sample.location.code, t.test_code): t
        for t in AnalyticalTest.objects.filter(
            cleaning_sample__verification=verification
        ).select_related("cleaning_sample__location")
    }


def result(people, test, value, who="analyst", qualifier=""):
    extra = {"value": Decimal(value)}
    if qualifier:
        extra["qualifier"] = qualifier
    analytical.record_observation(
        actor=people[who],
        test=fresh(test),
        raw_reference="RAW-SYN-CV rev 1",
        reason="Synthetic original observation",
        **extra,
    )
    test = fresh(test)
    return analytical.submit_test(
        actor=people[who],
        test=test,
        expected_revision=test.revision,
        reason="Submit synthetic result",
    )


def review(people, test, who="reviewer"):
    test = fresh(test)
    return analytical.review_test(
        actor=people[who],
        pin=PIN,
        test=test,
        expected_revision=test.revision,
        reason="Independent original-data review",
    )


def visual(people, verification, outcome="passed", who="analyst", **values):
    verification = fresh(verification)
    return services.record_visual(
        actor=people[who],
        verification=verification,
        expected_revision=verification.revision,
        visual=outcome,
        note=values.get("note", ""),
        reference=values.get("reference", ""),
        reason="Synthetic visual inspection",
    )


def conclude(people, verification, outcome, who="concluder", pin=PIN):
    verification = fresh(verification)
    return services.conclude(
        actor=people[who],
        pin=pin,
        verification=verification,
        expected_revision=verification.revision,
        outcome=outcome,
        conclusion="Synthetic conclusion",
        reason="Independent synthetic conclusion",
    )


MET, NOT_MET = Verification.Outcome.MET, Verification.Outcome.NOT_MET
