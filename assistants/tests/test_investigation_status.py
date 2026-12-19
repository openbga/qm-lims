"""The status the investigation look-up gives, against the staff pages' own template
(analytical/_investigation_status.html), branch by branch on unsaved records: no database."""

from itertools import product

import pytest
from django.template.loader import render_to_string
from django.utils.html import strip_tags

from analytical.models import AnalyticalTest, Investigation
from assistants import lookups
from quality.models import Reassessment

OPEN = [
    *product(("laboratory", "full"), ("lot", "pull", "cleaning_sample"), [""]),
    *product(("laboratory", "full"), ["reassessment"], ("", "complaint")),
]
CLOSED = [
    *product(("confirmed", "invalidated"), ("lot", "pull", "reassessment", "cleaning_sample")),
]


def investigation(phase, outcome, subject, event=""):
    test = AnalyticalTest(pk=2)
    if subject == "lot":
        test.lot_id = 3
    elif subject == "reassessment":
        test.reassessment = Reassessment(pk=4, event=event)
    else:
        setattr(test, f"{subject}_id", 5)
    return Investigation(pk=1, phase=phase, outcome=outcome, lot_id=test.lot_id, test=test)


def shown_status(inv):
    """The status the staff list and record show for ``inv``, in words."""
    rendered = render_to_string(
        "analytical/_investigation_status.html", {"inv": inv, "plain": True}
    )
    return " ".join(strip_tags(rendered).split())


@pytest.mark.parametrize(("phase", "subject", "event"), OPEN)
def test_an_open_investigation_has_the_status_the_staff_pages_show(phase, subject, event):
    inv = investigation(phase, "", subject, event)
    status = lookups.investigation_status(inv)
    assert status == shown_status(inv)
    assert status.startswith(("Phase I open · ", "Phase II open · ")) and status.endswith(" held")


def test_the_open_statuses_are_ten_different_ones():
    statuses = {lookups.investigation_status(investigation(p, "", s, e)) for p, s, e in OPEN}
    assert len(statuses) == len(OPEN) == 10


@pytest.mark.parametrize(("outcome", "subject"), CLOSED)
def test_a_concluded_investigation_is_closed_without_its_outcome(outcome, subject):
    inv = investigation("closed", outcome, subject)
    assert lookups.investigation_status(inv) == lookups.INVESTIGATION_CLOSED == "Closed"
    shown = shown_status(inv)
    assert shown in ("Closed · OOS confirmed", "Closed · original invalidated")
    assert shown.startswith(f"{lookups.INVESTIGATION_CLOSED} · ")


def test_the_identifier_length_fits_every_canonical_record_number():
    longest = lookups.INVESTIGATION_PREFIX + "9" * 18
    assert len(longest) == lookups.INVESTIGATION_IDENTIFIER_LENGTH
    assert Investigation(pk=int("9" * 18)).label == longest
