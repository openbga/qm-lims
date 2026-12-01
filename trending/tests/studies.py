"""Synthetic stability studies for trend charts of stability results, through the production
services only (the builders of ``stability.tests.helpers``): three studies of a slowly falling
assay as history, a chart of their long-term results and its rules."""

from decimal import Decimal

from stability.tests.helpers import (
    FALLING,
    PIN,
    assign,
    lot_of,
    pulled,
    reviewed,
    started_study,
    studies_with_results,
)
from trending import services

INTERVALS = (0, 91, 183, 274)  # days: 0, 3.0, 6.0 and 9.0 months
RULES = ["prediction", "time_point", "change", "projection"]


def history(people, series=FALLING):
    """(studies, config): one study per entry of ``series``, every result reviewed."""
    return studies_with_results(people, series, intervals=INTERVALS)


def chart_of(people, study, *, actor="quality", condition="Long-term", test_code="assay"):
    return services.create_stability_chart(
        actor=people[actor],
        study=study,
        condition=condition,
        test_code=test_code,
        reason="Follow the stability assay",
    )


def settings(**extra):
    return {
        "rules": RULES,
        "confidence": 99,
        "min_times": 3,
        "min_studies": 3,
        "change_amount": Decimal("2"),
        "change_percent": False,
        "shelf_life_months": 12,
        "rationale": "Synthetic stability trend procedure",
        **extra,
    }


def drafted(people, chart, *, actor="quality", **extra):
    return services.draft_limits(
        actor=people[actor], chart=chart, reason="First rules", **settings(**extra)
    )


def approved(people, limits, *, actor="quality2"):
    limits.refresh_from_db()
    return services.approve_limits(
        actor=people[actor],
        pin=PIN,
        limits=limits,
        expected_revision=limits.revision,
        reason="Independent review of the rules",
    )


def ruled(people, study, **extra):
    """A chart of ``study``'s long-term assay with approved rules."""
    chart = chart_of(people, study)
    approved(people, drafted(people, chart, **extra))
    return chart


def new_study(people, protocol, config, number):
    return started_study(
        people,
        protocol=protocol,
        lot=lot_of(people, config["material"], f"SYN-TREND-LOT-{number}"),
        identifier=f"STB-TREND-{number}",
        days_ago=max(INTERVALS) + 3,
    )


def result(people, study, interval, value):
    """Pull, test and review the study's assay at ``interval``; returns the reviewed test."""
    pull = pulled(people, study, interval)
    (test,) = assign(people, pull)
    test, _ = reviewed(people, test, value)
    return test
