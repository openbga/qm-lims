"""The pages of prepared solutions: the preparation with its rows of lots used, the lot page's
lots used and standardizations, and the standardization page (synthetic data only)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.urls import reverse
from django.utils import timezone

from laboratory import services
from laboratory.models import ReagentLot

from .helpers import make_reagent, make_solution

pytestmark = pytest.mark.django_db(transaction=True)


def today():
    return timezone.localdate()


def rows(*lots, total=None):
    """The components formset's fields for ``lots``: ``[(lot, quantity, unit)]``."""
    data = {
        "components-TOTAL_FORMS": str(total or max(len(lots), 1)),
        "components-INITIAL_FORMS": "0",
        "components-MIN_NUM_FORMS": "1",
        "components-MAX_NUM_FORMS": "10",
    }
    for index, (lot, quantity, unit) in enumerate(lots):
        data |= {
            f"components-{index}-lot": str(lot.pk),
            f"components-{index}-quantity": quantity,
            f"components-{index}-unit": unit,
        }
    return data


def solution_fields(**changes):
    return {
        "identifier": "MP-WEB",
        "name": "Synthetic mobile phase A",
        "lot_number": "B-WEB-1",
        "storage_condition": "15–25 °C",
        "received_on": today().isoformat(),
        "period_days": "30",
        "expiry_date": "",
        "preparation_note": "Mixed and degassed",
        "reason": "Synthetic preparation",
    } | changes


def test_the_preparation_page_lists_the_lots_used_in_rows(client, people):
    client.force_login(people["analyst"])
    html = client.get(reverse("laboratory:reagent_prepare")).content.decode()
    assert 'name="components-TOTAL_FORMS" value="2"' in html
    assert '<template id="components-empty">' in html and 'id="components-rows"' in html
    assert 'data-formset-add="components"' in html and "Add a lot" in html
    assert f'data-vr-lookup="{reverse("core:lookup", args=["preparation-sources"])}"' in html
    assert "Lot used 1" in html and "Lot used 2" in html and "Lot used __num__" in html
    listing = client.get(reverse("laboratory:reagent_list")).content.decode()
    assert reverse("laboratory:reagent_prepare") in listing and "New prepared solution" in listing


def test_a_reviewer_does_not_open_the_preparation_or_standardization_pages(client, people):
    lot = make_solution(
        people, "VS-403", parent=make_reagent(people, "RG-403"), volumetric=True, release=False
    )
    client.force_login(people["reviewer"])
    assert client.get(reverse("laboratory:reagent_prepare")).status_code == 403
    assert client.get(reverse("laboratory:reagent_standardize", args=[lot.pk])).status_code == 403
    html = client.get(reverse("laboratory:reagent_detail", args=[lot.pk])).content.decode()
    assert "Record standardization" not in html


def test_a_solution_is_recorded_from_its_rows_and_errors_keep_the_entries(client, people):
    buffer = make_reagent(people, "RG-BUF", expiry_days=60)
    solvent = make_reagent(people, "RG-ACN", expiry_days=20)
    client.force_login(people["analyst"])
    url = reverse("laboratory:reagent_prepare")
    two = rows((buffer, "500", "mL"), (solvent, "500", "mL"))
    # The same lot twice is refused before anything is recorded.
    twice = client.post(url, solution_fields() | rows((buffer, "5", "mL"), (buffer, "5", "mL")))
    assert twice.status_code == 422
    assert "List each lot once" in twice.content.decode()
    # No lot at all.
    none = client.post(url, solution_fields() | rows(total=2))
    assert none.status_code == 422 and "List at least one lot used." in none.content.decode()
    # A later day than the earliest allowed keeps the entries and says why.
    late = client.post(
        url, solution_fields(expiry_date=(today() + timedelta(days=25)).isoformat()) | two
    )
    html = late.content.decode()
    assert late.status_code == 422
    assert "last day of use of lot RG-ACN" in html and 'value="Synthetic mobile phase A"' in html
    assert not ReagentLot.objects.filter(identifier="MP-WEB").exists()
    # Any filled row counts: the first left blank, the second filled.
    second = rows((buffer, "5", "mL"), total=2)
    second = {k.replace("components-0-", "components-1-"): v for k, v in second.items()}
    alone = client.post(url, solution_fields(identifier="MP-ROW2") | second)
    assert alone.status_code == 302, alone.content.decode()[:500]
    assert ReagentLot.objects.get(identifier="MP-ROW2").components.get().source == buffer
    # A blank extra row is ignored.
    done = client.post(
        url, solution_fields(volumetric="on") | two | {"components-TOTAL_FORMS": "3"}
    )
    assert done.status_code == 302
    solution = ReagentLot.objects.get(identifier="MP-WEB")
    assert done.url == reverse("laboratory:reagent_detail", args=[solution.pk])
    assert solution.volumetric and solution.last_use_on == solvent.last_use_on
    assert [c.source_id for c in solution.components.all()] == [buffer.pk, solvent.pk]


def test_the_lot_page_shows_the_lots_used_and_what_set_the_last_day(client, people):
    stock = make_reagent(people, "RS-STK", kind="reference_standard", expiry_days=10)
    solution = make_solution(
        people,
        "WS-PAGE",
        components=[{"lot": stock, "quantity": Decimal("25.0"), "unit": "mg"}],
        name="Synthetic working standard",
    )
    client.force_login(people["analyst"])
    html = client.get(reverse("laboratory:reagent_detail", args=[solution.pk])).content.decode()
    assert "Lots used" in html and "25 mg" in html and "RS-STK" in html
    assert "(last day of use of RS-STK)" in html
    assert "Batch number" in html and "Period from preparation" in html
    assert "Supplier lot" not in html and "Standardizations" not in html
    source = client.get(reverse("laboratory:reagent_detail", args=[stock.pk])).content.decode()
    assert "Preparations from this lot" in source and "WS-PAGE" in source
    earlier = make_solution(
        people,
        "WS-EARLY",
        components=[{"lot": stock, "quantity": Decimal("1"), "unit": "mg"}],
        expiry_days=3,
    )
    html = client.get(reverse("laboratory:reagent_detail", args=[earlier.pk])).content.decode()
    assert "set earlier than the calculated" in html


def test_a_volumetric_solution_waits_for_its_standardization_on_its_page(client, people):
    titrant = make_solution(
        people, "VS-PAGE", parent=make_reagent(people, "RG-VS"), volumetric=True
    )
    client.force_login(people["analyst"])
    page = reverse("laboratory:reagent_detail", args=[titrant.pk])
    html = client.get(page).content.decode()
    assert "Not standardized" in html and "no standardization recorded" in html
    assert "Record standardization" in html
    url = reverse("laboratory:reagent_standardize", args=[titrant.pk])
    form = client.get(url).content.decode()
    assert "None is recorded yet" in form
    values = {
        "standardized_on": today().isoformat(),
        "factor": "0.9987",
        "note": "Against synthetic primary standard",
        "expected_revision": str(titrant.revision),
    }
    assert client.post(url, values | {"factor": "0"}).status_code == 422
    assert client.post(url, values).status_code == 302
    stale = client.post(url, values)
    assert stale.status_code == 422 and "changed since" in stale.content.decode()
    html = client.get(page).content.decode()
    assert "0.9987, standardized on" in html and "no standardization recorded" not in html
    plain = make_solution(people, "MP-PLAIN", parent=make_reagent(people, "RG-PL"))
    refused = client.post(
        reverse("laboratory:reagent_standardize", args=[plain.pk]),
        values | {"expected_revision": str(plain.revision)},
    )
    assert refused.status_code == 422 and "Only a volumetric solution" in refused.content.decode()
    assert services.bench_choices()["reagents"]
