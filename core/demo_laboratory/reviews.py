"""A periodic review in progress with an open finding."""

from validation import services
from validation.models import PeriodicReview

from .context import LAST_FINDING

PERIOD_DAYS = 30
FINDING_DUE_DAYS = 14


def seed_reviews(ctx):
    """Open an access review of the last 30 days, performed by the auditor.

    An access review is performed by someone who took no part in the changes to other people's
    accounts: the auditor changed none. The review stays open (the product's states are open,
    concluded and cancelled), with one open finding that falls due in two weeks; a conclusion
    would need the finding closed or accepted as an open action by a signature, so it is left
    for the demonstration's visitor.
    """
    auditor = ctx.people["auditor"]
    review = services.open_review(
        actor=auditor,
        kind=PeriodicReview.Kind.ACCESS,
        period_start=ctx.day(-PERIOD_DAYS),
        period_end=ctx.day(-1),
        procedure_ref=ctx.number("SOP-ACCESS-REVIEW r1"),
    )
    finding = services.record_finding(
        actor=auditor,
        review=review,
        description=(
            "Synthetic finding: the demonstration accounts share one published sign-in "
            "secret, which is accepted only because the data is synthetic."
        ),
        action="Issue individual credentials before any non-synthetic use.",
        quality_reference=LAST_FINDING,
        due_on=ctx.day(FINDING_DUE_DAYS),
        expected_revision=review.revision,
    )
    review.refresh_from_db()
    ctx.write(f"Review: {review.label}, in progress, with open finding {finding.number}.")
    return {"review": review, "finding": finding}
