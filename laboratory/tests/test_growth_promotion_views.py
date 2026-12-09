"""Pages of a culture medium's growth-promotion checks: entry of a culture medium, the record
page's sections, notice and actions, recording a check with its results, the signed set-aside,
the release page and the list filter (synthetic data only)."""

import re
from datetime import timedelta

import pytest
from django.urls import reverse
from django.utils import timezone

from laboratory import services
from laboratory.models import GrowthPromotionCheck, ReagentLot

from .helpers import (
    PASSING_RESULTS,
    PIN,
    make_medium,
    make_reagent,
    record_growth_check,
    synthetic_supplier,
)
from .test_growth_promotion import FAILING

pytestmark = pytest.mark.django_db(transaction=True)


def fresh(obj):
    return type(obj).objects.get(pk=obj.pk)


def result_rows(rows, total=None):
    """POST data of the results formset: ``rows`` are dicts of field values."""
    total = total if total is not None else max(2, len(rows))
    data = {
        "results-TOTAL_FORMS": str(total),
        "results-INITIAL_FORMS": "0",
        "results-MIN_NUM_FORMS": "0",
        "results-MAX_NUM_FORMS": "8",
    }
    for n, row in enumerate(rows):
        for key, value in row.items():
            data[f"results-{n}-{key}"] = value
    return data


def check_values(lot, rows, **overrides):
    return {
        "read_on": timezone.localdate().isoformat(),
        "procedure": "SOP-MIC-012 v4",
        "compared_with": "",
        "note": "",
        "expected_revision": fresh(lot).revision,
        **result_rows(rows),
        **overrides,
    }


AGAR = {
    "property": "counted",
    "organism": "Staphylococcus aureus",
    "strain": "ATCC 6538",
    "incubation": "30–35 °C, 3 days",
    "inoculum": "52",
    "colonies": "44, 46",
}
BROTH = {
    "property": "growth",
    "organism": "Pseudomonas aeruginosa",
    "strain": "ATCC 9027",
    "incubation": "30–35 °C, 3 days",
    "inoculum": "40",
    "observation": "growth",
}


def test_a_culture_medium_is_marked_when_it_is_received(client, people):
    client.force_login(people["analyst"])
    new = reverse("laboratory:reagent_new")
    assert "Culture medium" in client.get(new).content.decode()
    values = {
        "identifier": "MED-NEW",
        "kind": "reagent",
        "culture_medium": "on",
        "name": "Synthetic tryptic soy agar plates",
        "registered_supplier": synthetic_supplier(people).pk,
        "lot_number": "PL-1",
        "received_on": timezone.localdate().isoformat(),
        "expiry_date": (timezone.localdate() + timedelta(days=60)).isoformat(),
        "storage_condition": "2–8 °C",
        "reason": "Received",
    }
    refused = client.post(new, {**values, "kind": "reference_standard"})
    assert refused.status_code == 422
    assert "A reference standard is not a culture medium." in refused.content.decode()
    response = client.post(new, values)
    lot = ReagentLot.objects.get(identifier="MED-NEW")
    assert response.status_code == 302 and lot.culture_medium
    page = client.get(reverse("laboratory:reagent_detail", args=[lot.pk])).content.decode()
    assert "Reagent, culture medium" in page
    assert "Growth-promotion checks" in page and "No growth-promotion check is recorded." in page
    assert "Culture medium with no growth-promotion check" in page


def test_the_check_is_the_next_step_of_a_medium_awaiting_release(client, people):
    lot = make_medium(people)
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    record = reverse("laboratory:reagent_growth_check", args=[lot.pk])
    release = reverse("laboratory:reagent_release", args=[lot.pk])
    client.force_login(people["quality"])
    page = client.get(detail).content.decode()
    assert f'<a class="btn btn-primary" href="{record}">Record growth-promotion check</a>' in page
    client.force_login(people["reviewer"])
    page = client.get(detail).content.decode()
    # Release is not offered, and its page refuses before any PIN.
    assert release not in page and record not in page
    refused = client.get(release)
    assert refused.status_code == 403
    assert "Culture medium with no growth-promotion check" in refused.content.decode()
    assert 'name="pin"' not in refused.content.decode()


def test_an_analyst_records_a_check_with_its_results(client, people):
    lot = make_medium(people)
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    record = reverse("laboratory:reagent_growth_check", args=[lot.pk])
    client.force_login(people["analyst"])
    form = client.get(record).content.decode()
    assert "Result 1" in form and "Colonies on each plate" in form and "Add a result" in form
    refused = client.post(record, check_values(lot, [{**AGAR, "inoculum": "150"}]))
    assert refused.status_code == 422
    assert "not more than 100 CFU" in refused.content.decode()
    empty = client.post(record, check_values(lot, []))
    assert empty.status_code == 422 and "Record at least one result." in empty.content.decode()
    response = client.post(record, check_values(lot, [AGAR, BROTH]))
    assert response.status_code == 302 and response.url == detail
    check = GrowthPromotionCheck.objects.get()
    assert check.passed and [r["organism"] for r in check.results] == [
        "Staphylococcus aureus",
        "Pseudomonas aeruginosa",
    ]
    page = client.get(detail).content.decode()
    assert "Growth-promotion results" in page and "SOP-MIC-012 v4" in page
    assert "45 CFU (plates 44, 46), 87 % of the inoculum (52 CFU)" in page
    assert "Clearly visible growth" in page
    assert "A growth-promotion check of this culture medium passed" in page
    # Whoever recorded the check does not release the lot.
    assert reverse("laboratory:reagent_release", args=[lot.pk]) not in page


def test_a_new_check_starts_from_the_latest_check_of_the_same_medium(client, people):
    earlier = make_medium(people, "MED-OLD", name="Synthetic SDA plates")
    record_growth_check(people, earlier)
    lot = make_medium(people, "MED-NEW", name="synthetic sda plates")
    record = reverse("laboratory:reagent_growth_check", args=[lot.pk])
    client.force_login(people["analyst2"])
    form = client.get(record).content.decode()
    assert "from the latest check of MED-OLD" in form
    assert 'value="SOP-SYN-GP v2"' in form and 'value="ATCC 10231"' in form
    # Rows left as they came are not recorded; the one filled in is.
    rows = [
        {**prefilled, "inoculum": "50", "colonies": "48"} if n == 0 else prefilled
        for n, prefilled in enumerate(
            {
                "property": r["property"],
                "organism": r["organism"],
                "strain": r["strain"],
                "incubation": r["incubation"],
            }
            for r in GrowthPromotionCheck.objects.get(lot=earlier).results
        )
    ]
    source = GrowthPromotionCheck.objects.get(lot=earlier).pk
    response = client.post(
        record, check_values(lot, rows, procedure="SOP-SYN-GP v2", prefilled_from=source)
    )
    assert response.status_code == 302
    check = GrowthPromotionCheck.objects.get(lot=lot)
    assert [r["strain"] for r in check.results] == ["ATCC 6538"]


def test_the_rows_match_the_check_they_came_from_when_a_newer_one_is_recorded(client, people):
    earlier = make_medium(people, "MED-OLD")
    source = record_growth_check(people, earlier)
    lot = make_medium(people, "MED-NEW")
    record = reverse("laboratory:reagent_growth_check", args=[lot.pk])
    client.force_login(people["analyst2"])
    form = client.get(record).content.decode()
    assert f'name="prefilled_from" value="{source.pk}"' in form
    # Meanwhile another lot of the medium is checked with other organisms.
    later = make_medium(people, "MED-MID")
    record_growth_check(people, later, [{**PASSING_RESULTS[0], "strain": "NCTC 10788"}])
    rows = [
        {**prefilled, "inoculum": "50", "colonies": "48"} if n == 0 else prefilled
        for n, prefilled in enumerate(
            {k: r[k] for k in ("property", "organism", "strain", "incubation")}
            for r in source.results
        )
    ]
    response = client.post(
        record, check_values(lot, rows, procedure="SOP-SYN-GP v2", prefilled_from=source.pk)
    )
    assert response.status_code == 302, response.content.decode()[:2000]
    assert [r["strain"] for r in GrowthPromotionCheck.objects.get(lot=lot).results] == ["ATCC 6538"]


def test_the_approved_lot_is_chosen_among_lots_of_the_same_medium_in_use(client, people):
    lot = make_medium(people)
    same = make_medium(people, "MED-SAME", release=True)
    other = make_medium(people, "MED-OTHER", release=True, name="Synthetic MacConkey agar")
    client.force_login(people["analyst2"])
    record = reverse("laboratory:reagent_growth_check", args=[lot.pk])
    form = client.get(record).content.decode()
    assert re.search(rf'<option value="{same.pk}"\s*>MED-SAME', form)
    assert "MED-OTHER" not in form
    refused = client.post(record, check_values(lot, [AGAR], compared_with=str(other.pk)))
    assert refused.status_code == 422
    assert not GrowthPromotionCheck.objects.filter(lot=lot).exists()
    response = client.post(
        record,
        check_values(
            lot, [{**AGAR, "inoculum": "80", "reference": "60"}], compared_with=str(same.pk)
        ),
    )
    assert response.status_code == 302
    page = client.get(reverse("laboratory:reagent_detail", args=[lot.pk])).content.decode()
    assert "MED-SAME" in page and "of the approved lot&#x27;s count (60 CFU)" in page


def test_only_analysts_and_quality_record_a_check_of_a_medium_awaiting_release(client, people):
    lot = make_medium(people)
    record = reverse("laboratory:reagent_growth_check", args=[lot.pk])
    for who in ("reviewer", "auditor"):
        client.force_login(people[who])
        assert client.get(record).status_code == 403
        assert client.post(record, check_values(lot, [AGAR])).status_code == 403
    client.force_login(people["analyst"])
    plain = make_reagent(people, "RG-PLAIN", release=False)
    response = client.get(reverse("laboratory:reagent_growth_check", args=[plain.pk]))
    assert response.status_code == 302
    # A rejected medium is checked neither for release nor in use.
    rejected = make_medium(people, "MED-REJ")
    services.reject_reagent(actor=people["analyst"], reagent=rejected, reason="Synthetic")
    rejected = ReagentLot.objects.get(pk=rejected.pk)
    response = client.post(
        reverse("laboratory:reagent_growth_check", args=[rejected.pk]),
        check_values(rejected, [AGAR]),
        follow=True,
    )
    assert "This lot is rejected: it is not checked." in response.content.decode()
    assert not GrowthPromotionCheck.objects.filter(lot=rejected).exists()


def test_a_failed_check_is_set_aside_by_quality_with_a_signature(client, people):
    lot = make_medium(people)
    failed = record_growth_check(people, lot, FAILING)
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    set_aside = reverse("laboratory:growth_check_set_aside", args=[failed.pk])
    client.force_login(people["quality"])
    page = client.get(detail).content.decode()
    assert "Failed" in page and f"read on {failed.read_on.isoformat()}, failed" in page
    assert f'href="{set_aside}">Set aside check read {failed.read_on.isoformat()}</a>' in page
    form = client.get(set_aside).content.decode()
    assert "Sign and set aside" in form and "Bacillus subtilis ATCC 6633" in form
    response = client.post(
        set_aside,
        {
            "signature_username": "quality",
            "expected_revision": failed.revision,
            "lot_revision": fresh(lot).revision,
            "pin": PIN,
            "reason": "The inoculum was found to hold 260 CFU",
        },
    )
    assert response.status_code == 302
    assert fresh(failed).state == GrowthPromotionCheck.State.SET_ASIDE
    page = client.get(detail).content.decode()
    assert "Set aside" in page and "The inoculum was found to hold 260 CFU" in page
    assert set_aside not in page


def test_the_recorder_and_other_roles_never_set_a_check_aside(client, people):
    lot = make_medium(people)
    check = record_growth_check(people, lot, FAILING, who="quality")
    set_aside = reverse("laboratory:growth_check_set_aside", args=[check.pk])
    client.force_login(people["quality"])
    page = client.get(reverse("laboratory:reagent_detail", args=[lot.pk])).content.decode()
    assert set_aside not in page
    refused = client.get(set_aside)
    assert refused.status_code == 403 and "You recorded this check" in refused.content.decode()
    for who in ("analyst", "reviewer"):
        client.force_login(people[who])
        assert client.get(set_aside).status_code == 403


def test_the_release_page_shows_the_passing_check_and_those_set_aside(client, people):
    lot = make_medium(people)
    failed = record_growth_check(people, lot, FAILING)
    services.set_aside_growth_check(
        actor=people["quality"],
        pin=PIN,
        check=failed,
        expected_revision=failed.revision,
        lot_revision=fresh(lot).revision,
        reason="Inoculum counted at 260 CFU",
    )
    record_growth_check(people, lot)
    client.force_login(people["reviewer"])
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    release = reverse("laboratory:reagent_release", args=[lot.pk])
    assert release in client.get(detail).content.decode()
    page = client.get(release).content.decode()
    assert "Growth promotion" in page and "SOP-SYN-GP v2" in page
    assert "and the growth-promotion check" in page
    assert "Checks set aside" in page and "Inoculum counted at 260 CFU" in page
    response = client.post(
        release,
        {
            "signature_username": "reviewer",
            "expected_revision": fresh(lot).revision,
            "pin": PIN,
            "reason": "Certificate, dates and growth promotion reviewed",
        },
    )
    assert response.status_code == 302 and fresh(lot).state == ReagentLot.State.RELEASED
    page = client.get(detail).content.decode()
    assert reverse("laboratory:reagent_growth_check", args=[lot.pk]) not in page


def test_the_list_filters_media_awaiting_a_passing_check(client, people):
    make_medium(people, "MED-WAIT")
    make_medium(people, "MED-DONE", release=True)
    client.force_login(people["auditor"])
    page = client.get(reverse("laboratory:reagent_list"), {"status": "growth"}).content.decode()
    assert "MED-WAIT" in page and "MED-DONE" not in page
    assert "Culture medium awaiting a passing growth-promotion check" in page
