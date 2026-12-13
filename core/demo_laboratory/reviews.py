"""An administrator's rehearsal and a periodic review in progress with an open finding."""

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile

from validation import services
from validation.models import PeriodicReview, Rehearsal

from .context import LAST_FINDING

PERIOD_DAYS = 30
FINDING_DUE_DAYS = 14


def _seed_rehearsal(ctx, administrator):
    rehearsal = services.record_rehearsal(
        actor=administrator,
        kind=Rehearsal.Kind.RECOVERY,
        title=ctx.number("Backup recovery rehearsal"),
        performed_on=ctx.day(-1),
        release=services.running_release() or ctx.number("DEMO-RELEASE"),
        environment="Isolated synthetic demonstration database",
        procedure_ref=ctx.number("SOP-RECOVERY r1"),
        acceptance_criteria="Restore the synthetic database and reconcile its record counts.",
        outcome=Rehearsal.Outcome.MET,
        observations="Synthetic exercise record: the restore check and record counts matched.",
        reason=ctx.reason("Record a rehearsal for independent quality acceptance."),
    )
    services.attach_rehearsal_file(
        actor=administrator,
        rehearsal=rehearsal,
        upload=SimpleUploadedFile(
            "synthetic-recovery-notes.txt",
            b"Synthetic exercise evidence: restore checked and record counts reconciled.\n",
            content_type="text/plain",
        ),
        description="Synthetic recovery exercise notes",
    )
    ctx.write(f"Rehearsal: {rehearsal.label}, awaiting quality acceptance.")


def seed_reviews(ctx):
    """Open an access review of the last 30 days, performed by the auditor.

    An access review is performed by someone who took no part in the changes to other people's
    accounts: the auditor changed none. The review stays open (the product's states are open,
    concluded and cancelled), with one open finding that falls due in two weeks; a conclusion
    would need the finding closed or accepted as an open action by a signature, so it is left
    for the demonstration's visitor.
    """
    # The seed command keeps the administrator out of the worker context and supplies no
    # private PIN. Recording the rehearsal requires the administrator's identity only.
    administrator = get_user_model().objects.get(username="demo_admin")
    _seed_rehearsal(ctx, administrator)
    # These synthetic people have already worked in the lab. Seed a prior sign-in for each
    # fixture account without touching a real sign-in timestamp or emitting sign-in events.
    get_user_model().objects.filter(
        pk__in=[administrator.pk, *(user.pk for user in ctx.people.values())],
        last_login__isnull=True,
    ).update(last_login=ctx.at(days=-1))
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
