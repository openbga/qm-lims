"""Charts of release and of stability results side by side, on PostgreSQL: read together in
their order, the release forms offering release rules only, and the database guard keeping each
kind's alerts to tests of its own kind. Synthetic data."""

from decimal import Decimal

import pytest
from django.core.exceptions import ValidationError
from django.db import DatabaseError, transaction
from django.utils import timezone

from quality.services import disposition_notices
from trending import services
from trending.forms import LimitsForm
from trending.models import EvaluationAlert
from trending.series import all_series

from .conftest import BASELINE, reviewed_lot
from .studies import INTERVALS, history, new_study, result, ruled
from .test_services import approved, chart_of, computed

pytestmark = pytest.mark.django_db(transaction=True)


@pytest.fixture
def both(trend, people):
    """A release chart of the assay with an open alert, and a stability chart of the long-term
    assay with an open alert."""
    for value in BASELINE:
        reviewed_lot(trend, value)
    release = chart_of(trend)
    approved(trend, computed(trend, release))
    lot_alert = reviewed_lot(trend, "103.0")
    studies, config = history(people)
    stability = ruled(people, studies[0], confidence=95)
    study = new_study(people, studies[0].protocol, config, 4)
    tests = [
        result(people, study, interval, value)
        for interval, value in zip(INTERVALS, ("100.2", "99.6", "98.9", "95.5"), strict=True)
    ]
    return {
        "trend": trend,
        "people": people,
        "release": release,
        "stability": stability,
        "lot_alert": lot_alert,
        "pull_alert": tests[3],
    }


def test_charts_of_both_kinds_are_read_together_in_their_order(both):
    release, stability = both["release"], both["stability"]
    found = all_series([stability, release])
    assert [series.chart for series in found] == [stability, release]
    assert [p.test.pk for p in found[0].open_alerts] == [both["pull_alert"].pk]
    assert [p.test.pk for p in found[1].open_alerts] == [both["lot_alert"].pk]
    assert {s.chart.pk for s in all_series()} == {release.pk, stability.pk}
    # The disposition notice of a lot names release charts only.
    notices = disposition_notices(both["lot_alert"].lot)
    assert any(release.identifier in notice for notice in notices)
    assert not any(stability.identifier in notice for notice in notices)


def test_the_release_limits_form_offers_release_rules_only():
    form = LimitsForm()
    assert [value for value, _ in form.fields["basis"].choices] == ["computed", "entered"]
    assert [value for value, _ in form.fields["rules"].choices] == [
        "beyond",
        "run",
        "trend",
        "two_of_three",
        "four_of_five",
    ]


def test_a_release_chart_refuses_stability_rules(both):
    trend = both["trend"]
    with pytest.raises(ValidationError, match="Unknown rules"):
        computed(trend, both["release"], rules=["beyond", "prediction"])


def test_each_kind_of_alert_names_a_test_of_its_own_kind(both):
    people = both["people"]
    stability_evaluation = services.open_evaluation(
        actor=people["quality"],
        chart=both["stability"],
        tests=[both["pull_alert"].pk],
        reason="Evaluate",
    )
    release_evaluation = services.open_evaluation(
        actor=both["trend"]["people"]["author"],
        chart=both["release"],
        tests=[both["lot_alert"].pk],
        reason="Evaluate",
    )
    details = stability_evaluation.alerts.get().details
    common = {
        "value": Decimal("100"),
        "reviewed_at": timezone.now(),
        "rules": ["beyond"],
        "added_by": people["quality"],
    }
    other_lot_test = reviewed_lot(both["trend"], "100.0")
    # A lot test on a chart of stability results, even with study details: refused.
    with transaction.atomic(), pytest.raises(DatabaseError, match="approved limits version"):
        EvaluationAlert.objects.create(
            evaluation=stability_evaluation,
            limits=both["stability"].versions.get(),
            test=other_lot_test,
            details=details,
            **common,
        )
    # A release alert that carries study details: refused.
    with transaction.atomic(), pytest.raises(DatabaseError, match="approved limits version"):
        EvaluationAlert.objects.create(
            evaluation=release_evaluation,
            limits=both["release"].versions.get(),
            test=other_lot_test,
            details=details,
            **common,
        )
    # The same release alert without details is accepted, as before.
    EvaluationAlert.objects.create(
        evaluation=release_evaluation,
        limits=both["release"].versions.get(),
        test=other_lot_test,
        details={},
        **common,
    )
