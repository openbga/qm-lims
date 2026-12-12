"""The demonstration laboratory's periodic review in progress with an open finding."""

import pytest
from django.core.exceptions import PermissionDenied

from core.demo_laboratory.reviews import seed_reviews
from tests.demo_laboratory_support import seeded_context
from validation import services
from validation.models import PeriodicReview, ReviewFinding

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def seeded(settings, monkeypatch):
    ctx = seeded_context(settings, monkeypatch)
    return ctx, seed_reviews(ctx)


def test_the_review_is_open_with_an_open_finding(seeded):
    ctx, made = seeded
    review = made["review"]
    review.refresh_from_db()
    assert review.state == PeriodicReview.State.OPEN
    assert review.reviewer == ctx.people["auditor"]
    assert review.period_end < ctx.today
    finding = ReviewFinding.objects.get(review=review)
    assert finding.state == ReviewFinding.State.OPEN
    assert finding.due_on >= ctx.today
    assert finding.recorded_by == ctx.people["auditor"]


def test_only_the_reviewer_who_opened_the_review_records_findings(seeded):
    ctx, made = seeded
    # The quality person did not open this review, so only its reviewer records findings.
    with pytest.raises(PermissionDenied):
        services.record_finding(
            actor=ctx.people["quality"],
            review=made["review"],
            description="Not allowed",
            action="None",
            quality_reference="",
            due_on=None,
            expected_revision=made["review"].revision,
        )
