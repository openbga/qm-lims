"""The demonstration laboratory's cleaning verification: the roadmap acceptance journey, made
through the services by the demonstration accounts (synthetic data only)."""

import pytest

from analytical.models import Investigation
from cleaning import services
from cleaning.models import Verification
from core.demo_laboratory.cleaning import EQUIPMENT, seed_cleaning
from core.models import ElectronicSignature
from tests.demo_laboratory_support import seeded_context

pytestmark = pytest.mark.django_db(transaction=True)


def test_a_failed_verification_is_investigated_and_cleaning_again_passes(settings, monkeypatch):
    ctx = seeded_context(settings, monkeypatch)
    plan = seed_cleaning(ctx)
    assert plan.equipment == EQUIPMENT
    version = services.in_force(plan)
    techniques = [loc["technique"] for loc in version.content["locations"]]
    assert sorted(techniques) == ["rinse", "swab", "swab"]
    approval = ElectronicSignature.objects.get(
        object_type="cleaning.version", object_id=str(version.pk), meaning="approved"
    )
    assert approval.signer == ctx.people["quality"]
    assert version.drafted_by == ctx.people["config_author"]

    first, second = Verification.objects.filter(version__plan=plan).order_by("cleaned_at")
    assert first.outcome == Verification.Outcome.NOT_MET and first.followed_by == second
    assert second.outcome == Verification.Outcome.MET and second.follows == first
    analyst = ctx.people["analyst"]
    assert {s.taken_by for s in first.samples.all()} == {analyst}
    (investigation,) = Investigation.objects.filter(test__cleaning_sample__verification=first)
    assert investigation.outcome == Investigation.Outcome.CONFIRMED
    assert not Investigation.objects.filter(test__cleaning_sample__verification=second).exists()
    for verification in (first, second):
        concluded = ElectronicSignature.objects.get(
            object_type="cleaning.verification",
            object_id=str(verification.pk),
            meaning="concluded",
        )
        assert concluded.signer == ctx.people["quality"]
        assert concluded.signer_id not in services.author_ids(verification)
