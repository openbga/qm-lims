"""The two comparisons in the synthetic released-lot demonstration."""

import pytest
from django.core.exceptions import PermissionDenied, ValidationError

from analytical import services as analytical
from core.demo_laboratory.additional_testing import seed_additional_testing
from core.demo_laboratory.lots import Lots
from quality import additional_testing as extra
from reporting import services as reporting
from tests.demo_laboratory_support import seeded_context
from tests.test_reassessment import fresh, lot_record
from trending import review


@pytest.mark.django_db(transaction=True)
def test_demo_complaint_and_return_keep_the_certified_lot_intact(
    settings, monkeypatch, approved_issuer
):
    ctx = seeded_context(settings, monkeypatch)
    lots = Lots(ctx)
    lots.qualify()
    lot, tests = lots.received_with_tests("0008")
    lots.recorded(tests, review=True)
    lot = lots.dispose(lot)
    version = lots.issue(lot).versions.get(number=1)
    withdrawal = seed_additional_testing(ctx, lot)
    before = lot_record(lot)
    original = reporting.read_pdf(actor=ctx.people["quality"], version=version)
    criteria = analytical.pull_criteria_hash(extra.release_requirements(lot))

    def open_testing(**details):
        return extra.start(
            actor=ctx.people["quality"],
            lot=lot,
            criteria=criteria,
            expected_revision=lot.revision,
            **details,
        )

    def sign(item, who, outcome, **details):
        return extra.conclude(
            actor=ctx.people[who],
            pin=ctx.pin(who),
            item=item,
            expected_revision=item.revision,
            reason=ctx.reason("results compared with release"),
            outcome=outcome,
            **details,
        )

    complaint = open_testing(
        event="complaint",
        event_number=ctx.number("COMPLAINT-216"),
        origin="reserve",
        withdrawal=withdrawal,
        selected_tests=["identity", "length"],
    )
    assert extra.linked_events(complaint).get().number == withdrawal.reference
    lots.recorded({t.test_code: t for t in complaint.tests.all()})
    for test in complaint.tests.all():
        with pytest.raises((PermissionDenied, ValidationError)):
            analytical.review_test(
                actor=ctx.people["analyst"],
                pin=ctx.pin("analyst"),
                test=test,
                expected_revision=test.revision,
                reason=ctx.reason("attempt to self-review"),
            )
        lots.review(test)
    complaint.refresh_from_db()
    with pytest.raises(PermissionDenied, match="Another quality person"):
        sign(complaint, "quality", "agree")
    sign(complaint, "config_author", "agree")

    returned = open_testing(
        event="return",
        event_number=ctx.number("RETURN-216"),
        origin="returned",
        sample_reference=ctx.number("RETURN-SAMPLE-216"),
        sampled_on=ctx.today,
        quantity="5",
        quantity_unit="units",
        containers="Synthetic sealed packs",
        storage="Synthetic returns room",
        selected_tests=["length"],
    )
    lots.recorded({"length": returned.tests.get()}, {"length": "10.02"}, review=True)
    returned.refresh_from_db()
    with pytest.raises(ValidationError, match="impact assessment"):
        sign(returned, "config_author", "differ")
    sign(
        returned,
        "config_author",
        "differ",
        no_assessment_reason=ctx.reason("small difference within the recorded limits"),
    )
    assert lot_record(lot) == before
    assert reporting.read_pdf(actor=ctx.people["quality"], version=fresh(version)) == original
    data = review.summarize(
        ctx.people["quality"], ctx.materials["syn-housing"], ctx.today, ctx.today
    )
    assert {row["record"]: row["outcome"] for row in data.table("additional_testing").rows} == {
        complaint.label: "Results agree",
        returned.label: "Results differ",
    }
