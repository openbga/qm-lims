"""Tests of liquid media, diluents and transport media (ISO 11133:2014 clauses 8.3, 8.4, 9.2 and
9.3.2) in a growth-promotion check, and checks of a culture medium in use after its release: who
records and sets them aside, what a failed one stops, the database guards and the pages
(synthetic data only)."""

from datetime import timedelta
from decimal import Decimal

import pytest
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from core.models import AuditEvent, ElectronicSignature
from laboratory import growth, services
from laboratory.eligibility import (
    failed_in_use_check,
    reagent_eligibility,
    reagent_filter,
    reagent_status,
)
from laboratory.models import GrowthPromotionCheck, ReagentLot

from .helpers import PIN, make_medium, record_growth_check, reject_used, release_lot

pytestmark = pytest.mark.django_db(transaction=True)


def fresh(obj):
    return type(obj).objects.get(pk=obj.pk)


def liquid_growth(colonies=(25,), minimum="10", observation="", inoculum="50", **extra):
    return {
        "property": "liquid_growth",
        "organism": "Salmonella Typhimurium",
        "strain": "WDCM 00031",
        "incubation": "41.5 °C, 24 h",
        "inoculum": inoculum,
        "colonies": list(colonies),
        "observation": observation,
        "minimum": minimum,
        **extra,
    }


def liquid_inhibition(colonies=(3,), fewer_than=10, observation="", inoculum="50000", **extra):
    return {
        "property": "liquid_inhibition",
        "organism": "Escherichia coli",
        "strain": "WDCM 00013",
        "incubation": "41.5 °C, 24 h",
        "inoculum": inoculum,
        "colonies": list(colonies),
        "observation": observation,
        "fewer_than": fewer_than,
        **extra,
    }


def turbidity(observation="turbidity_2", inoculum="40"):
    return {
        "property": "turbidity",
        "organism": "Escherichia coli",
        "strain": "WDCM 00013",
        "incubation": "37 °C, 18 h",
        "inoculum": inoculum,
        "observation": observation,
    }


def survival(initial=(100,), held=(88,), inoculum="10000", **extra):
    return {
        "property": "survival",
        "organism": "Escherichia coli",
        "strain": "WDCM 00013",
        "incubation": "Held 45 min at 20–25 °C; plates 30 °C, 72 h",
        "inoculum": inoculum,
        "initial_colonies": list(initial),
        "colonies": list(held),
        **extra,
    }


def evaluated(row):
    return growth.evaluate(row, 1)


def refused(row, match):
    with pytest.raises(ValidationError, match=match):
        evaluated(row)


# --- Each result, judged ------------------------------------------------------------------------


@pytest.mark.django_db(transaction=False)
def test_a_subcultured_liquid_medium_shows_at_least_the_colonies_stated():
    passed = evaluated(liquid_growth((10,)))
    assert passed["passed"] and passed["minimum"] == "10" and passed["colonies"] == [10]
    assert growth.result_text(passed) == "10 colonies on the subculture; at least 10 pass"
    assert not evaluated(liquid_growth((9,)))["passed"]
    confluent = evaluated(liquid_growth((), observation="confluent"))
    assert confluent["passed"] and confluent["colonies"] == []
    assert growth.result_text(confluent).startswith("Confluent growth on the subculture")
    mixed = evaluated(liquid_growth(mixed_with=" E. coli WDCM 00013, 2 000 CFU "))
    assert mixed["mixed_with"] == "E. coli WDCM 00013, 2 000 CFU"
    assert growth.result_text(mixed).endswith("in the same tube: E. coli WDCM 00013, 2 000 CFU")
    refused(liquid_growth((12, 14)), "the one subculture plate")
    refused(liquid_growth(()), "the one subculture plate")
    refused(liquid_growth((12,), observation="confluent"), "not both")
    refused(liquid_growth((12,), observation="growth"), "or confluent growth")
    refused(liquid_growth(minimum=""), "the least colonies your procedure states")
    refused(liquid_growth(minimum="10.5"), "whole number")
    refused(liquid_growth(minimum="0"), "from 1 to 1,000")
    refused(liquid_growth(minimum="1001"), "from 1 to 1,000")
    refused(liquid_growth(inoculum="150"), "not more than 100 CFU")
    refused(liquid_growth(mixed_with="x" * 201), "at most 200 characters")
    refused(liquid_growth(fewer_than=10), "takes no colonies it passes below")


@pytest.mark.django_db(transaction=False)
def test_a_subcultured_liquid_medium_inhibits_below_the_colonies_stated():
    passed = evaluated(liquid_inhibition((9,)))
    assert passed["passed"] and passed["fewer_than"] == "10"
    assert growth.result_text(passed) == "9 colonies on the subculture; fewer than 10 pass"
    assert not evaluated(liquid_inhibition((10,)))["passed"]
    assert evaluated(liquid_inhibition((0,), fewer_than=1))["passed"]  # total inhibition
    assert not evaluated(liquid_inhibition((1,), fewer_than=1))["passed"]
    assert not evaluated(liquid_inhibition((), observation="confluent"))["passed"]
    # At least 10 000 CFU of a non-target organism (ISO 11133 8.3.2 as amended in 2018).
    refused(liquid_inhibition(inoculum="9999.9"), "at least 10 000 CFU")
    assert evaluated(liquid_inhibition(inoculum="10000"))["passed"]
    refused(liquid_inhibition(fewer_than=None), "the colonies it passes below")
    refused(liquid_inhibition(minimum="10"), "takes no minimum")


@pytest.mark.django_db(transaction=False)
def test_turbidity_passes_on_a_score_of_2():
    assert evaluated(turbidity())["passed"]
    assert growth.result_text(evaluated(turbidity())) == "Turbidity 2, good"
    assert not evaluated(turbidity("turbidity_1"))["passed"]
    assert not evaluated(turbidity("turbidity_0"))["passed"]
    refused(turbidity("score_2"), "record what was observed")
    # The inoculum of a confirmation medium (a loopful of a dense culture) is not bounded.
    assert evaluated(turbidity(inoculum="2000"))["passed"]


@pytest.mark.django_db(transaction=False)
def test_survival_in_a_diluent_is_within_30_percent_of_the_start_exactly():
    for held, passed, change in [
        (130, True, "+30"),
        (131, False, "+31"),
        (70, True, "-30"),
        (69, False, "-31"),
        (100, True, "0"),
    ]:
        result = evaluated(survival((100,), (held,)))
        assert result["passed"] is passed, held
        assert growth.survival_change(result) == change
    # Totals of as many plates: 260 at the start, 182 after (70 %, the edge, passes).
    two = evaluated(survival((128, 132), (90, 92)))
    assert two["passed"] and two["initial_colonies"] == [128, 132]
    assert growth.result_text(two) == (
        "182 colonies after holding (plates 90, 92) against 260 at the start (plates 128, 132): "
        "-30 %; within ±30 % passes"
    )
    # 30.04 % shows as +30 % yet fails: the judgement is exact.
    edge = evaluated(survival((2500,), (3251,)))
    assert not edge["passed"] and growth.survival_change(edge) == "+30"
    refused(survival((100,), (90, 91)), "as many plates after holding")
    refused(survival((0,), (0,)), "the test is not valid")
    refused(survival((), (90,)), "at the start")
    refused(survival(minimum="1"), "takes no minimum")
    with pytest.raises(ValidationError, match="takes no colonies at the start"):
        growth.evaluate({**liquid_growth(), "initial_colonies": [5]}, 1)


# --- Checks of a medium in use ------------------------------------------------------------------


def in_use_check(people, lot, results=None, *, who="analyst", **overrides):
    return record_growth_check(
        people,
        lot,
        [survival()] if results is None else results,
        who=who,
        purpose=GrowthPromotionCheck.Purpose.IN_USE,
        **overrides,
    )


def use_up(people, lot):
    lot = fresh(lot)
    return services.use_up_reagent(
        actor=people["analyst"], reagent=lot, expected_revision=lot.revision, reason="Finished"
    )


def set_aside(people, check, *, who="quality2", pin=PIN, reason="Inoculum out of range"):
    check = fresh(check)
    return services.set_aside_growth_check(
        actor=people[who],
        pin=pin,
        check=check,
        expected_revision=check.revision,
        lot_revision=fresh(check.lot).revision,
        reason=reason,
    )


@pytest.fixture
def diluent(people):
    """A released diluent, recorded as a culture medium and released on a passing check of
    its survival."""
    lot = make_medium(people, "DIL-001", name="Synthetic peptone salt diluent")
    record_growth_check(people, lot, [survival()])
    return release_lot(people, fresh(lot))


def test_a_check_of_a_medium_in_use_is_recorded_after_its_release(people, diluent):
    before = diluent.revision
    check = in_use_check(people, diluent)
    assert check.purpose == "in_use" and check.passed and check.of_medium_in_use
    assert fresh(diluent).revision == before + 1
    event = AuditEvent.objects.get(action="reagent.growth_check_recorded", object_id=str(check.pk))
    assert event.after["purpose"] == "in_use"
    assert event.reason == f"Check of the medium in use read on {check.read_on.isoformat()}."
    finding = reagent_eligibility(fresh(diluent))
    assert finding.ok and finding.evidence["in_use_check"] == check.pk
    # The check the lot was released on stays the one each use keeps.
    released_on = GrowthPromotionCheck.objects.get(lot=diluent, purpose="release")
    assert finding.evidence["growth_promotion"] == released_on.pk


def test_a_failed_check_in_use_stops_the_lot_until_set_aside(people, diluent):
    in_use_check(people, diluent)
    failed = in_use_check(people, diluent, [survival(held=(60,))], who="analyst2")
    later = in_use_check(people, diluent)
    lot = fresh(diluent)
    assert not failed.passed and failed_in_use_check(lot) == failed
    finding = reagent_eligibility(lot)
    assert not finding.ok
    assert f"A check of the medium in use, read on {failed.read_on.isoformat()}, failed." in (
        finding.reasons
    )
    # A later check that passed does not undo it.
    assert later.passed and failed_in_use_check(lot) == failed
    today = timezone.localdate()
    assert reagent_status(lot, today) == ("Failed in use", "danger")
    lots = ReagentLot.objects.all()
    assert list(reagent_filter(lots, "in_use_failed", today)) == [lot]
    assert lot not in reagent_filter(lots, "released", today)
    # Not offered, and refused, as an approved lot compared with or a reference medium.
    other = make_medium(people, "DIL-002", name="Synthetic peptone salt diluent")
    assert lot not in services.comparison_lots(other)
    assert lot not in services.reference_media()
    refusal = services.compared_with_refusal(other, lot, today)
    assert "failed a check of it in use" in refusal
    assert "failed a check of it in use" in services.reference_medium_refusal(other, lot, today)
    # Quality sets it aside with a signature: the lot is used again.
    set_aside(people, failed)
    assert fresh(failed).state == "set_aside"
    assert reagent_eligibility(fresh(diluent)).ok
    assert reagent_status(fresh(diluent), today) != ("Failed in use", "danger")
    signature = ElectronicSignature.objects.get(
        object_type="laboratory.growthpromotioncheck", object_id=str(failed.pk)
    )
    assert signature.meaning == "set_aside" and signature.signer == people["quality2"]
    event = AuditEvent.objects.get(action="reagent.growth_check_set_aside")
    assert event.after["purpose"] == "in_use" and event.after["check"] == failed.pk


def test_who_records_and_sets_aside_a_check_in_use(people, diluent):
    with pytest.raises(PermissionDenied):
        in_use_check(people, diluent, who="reviewer")
    failed = in_use_check(people, diluent, [turbidity("turbidity_1")], who="quality")
    # Not by whoever recorded it, whatever roles they hold; not by a reviewer.
    with pytest.raises(PermissionDenied, match="You recorded this check"):
        set_aside(people, failed, who="quality")
    with pytest.raises(PermissionDenied):
        set_aside(people, failed, who="reviewer")
    # A wrong PIN signs nothing.
    with pytest.raises(ValidationError):
        set_aside(people, failed, pin="00000000")
    assert fresh(failed).state == "recorded"
    # A stale lot revision is refused.
    lot_revision = fresh(diluent).revision
    in_use_check(people, diluent)
    with pytest.raises(ValidationError, match="changed since you opened"):
        services.set_aside_growth_check(
            actor=people["quality2"],
            pin=PIN,
            check=fresh(failed),
            expected_revision=fresh(failed).revision,
            lot_revision=lot_revision,
            reason="Late",
        )
    assert fresh(failed).state == "recorded"


def test_a_check_in_use_is_refused_outside_the_lots_use(people, diluent):
    today = timezone.localdate()
    # Not before the lot is released, nor for release once it is.
    waiting = make_medium(people, "MED-WAIT")
    with pytest.raises(ValidationError, match="while the lot is released"):
        in_use_check(people, waiting)
    with pytest.raises(ValidationError, match="while the lot awaits release"):
        record_growth_check(people, diluent, [survival()])
    # Not read before the day of release, nor in the future.
    with pytest.raises(ValidationError, match="read from that day"):
        in_use_check(people, diluent, read_on=today - timedelta(days=1))
    with pytest.raises(ValidationError, match="in the future"):
        in_use_check(people, diluent, read_on=today + timedelta(days=1))
    # A stale lot revision is refused.
    with pytest.raises(ValidationError, match="changed since you opened"):
        in_use_check(people, diluent, expected_revision=diluent.revision - 1)
    # Not once it is used up or rejected.
    use_up(people, fresh(diluent))
    with pytest.raises(ValidationError, match="while the lot is released"):
        in_use_check(people, diluent)
    other = make_medium(people, "MED-REJ", release=True)
    reject_used(people, other)
    with pytest.raises(ValidationError, match="while the lot is released"):
        in_use_check(people, other)
    assert not GrowthPromotionCheck.objects.filter(purpose="in_use").exists()


def test_a_check_in_use_is_set_aside_only_while_the_lot_is_released(people, diluent):
    failed = in_use_check(people, diluent, [survival(held=(10,))])
    reject_used(people, diluent)
    with pytest.raises(ValidationError, match="while the lot is released"):
        set_aside(people, failed)
    assert fresh(failed).state == "recorded"
    # A check for release is not set aside once the lot is released.
    released_on = GrowthPromotionCheck.objects.get(lot=diluent, purpose="release")
    with pytest.raises(ValidationError, match="while the lot awaits release"):
        set_aside(people, released_on)


def test_the_database_guards_checks_in_use(people, diluent):
    check = in_use_check(people, diluent)
    waiting = make_medium(people, "MED-WAIT")
    base = {
        "read_on": timezone.localdate(),
        "procedure": "SOP",
        "results": [{"passed": True}],
        "passed": True,
        "recorded_by": people["analyst"],
    }
    used_up = make_medium(people, "MED-USED", release=True)
    use_up(people, used_up)
    for change in [
        # In use only for a released culture medium not used up.
        lambda: GrowthPromotionCheck.objects.create(lot=waiting, purpose="in_use", **base),
        lambda: GrowthPromotionCheck.objects.create(lot=used_up, purpose="in_use", **base),
        # For release only while it awaits release; no other purpose.
        lambda: GrowthPromotionCheck.objects.create(lot=diluent, purpose="release", **base),
        lambda: GrowthPromotionCheck.objects.create(lot=waiting, purpose="other", **base),
        # What it was recorded for never changes.
        lambda: GrowthPromotionCheck.objects.filter(pk=check.pk).update(
            purpose="release", revision=check.revision + 1
        ),
    ]:
        with pytest.raises((DatabaseError, IntegrityError)), transaction.atomic():
            change()
    reject_used(people, diluent)
    with pytest.raises(DatabaseError, match="set aside while its lot is released"):
        with transaction.atomic():
            GrowthPromotionCheck.objects.filter(pk=check.pk).update(
                state="set_aside",
                set_aside_by=people["quality"],
                set_aside_at=timezone.now(),
                set_aside_reason="Late",
                revision=check.revision + 1,
            )
    assert fresh(check).state == "recorded" and fresh(check).purpose == "in_use"


# --- Pages --------------------------------------------------------------------------------------


def rows(*results):
    data = {
        "results-TOTAL_FORMS": str(max(2, len(results))),
        "results-INITIAL_FORMS": "0",
        "results-MIN_NUM_FORMS": "0",
        "results-MAX_NUM_FORMS": "8",
    }
    for n, row in enumerate(results):
        for key, value in row.items():
            data[f"results-{n}-{key}"] = value
    return data


def form_values(lot, *results):
    return {
        "read_on": timezone.localdate().isoformat(),
        "procedure": "SOP-MIC-020 v1",
        "compared_with": "",
        "note": "",
        "expected_revision": fresh(lot).revision,
        **rows(*results),
    }


SURVIVAL_ROW = {
    "property": "survival",
    "organism": "Escherichia coli",
    "strain": "WDCM 00013",
    "incubation": "Held 45 min at 20–25 °C",
    "inoculum": "10000",
    "initial_colonies": "96, 104",
    "colonies": "60, 62",
}
BROTH_ROWS = [
    {
        "property": "liquid_growth",
        "organism": "Salmonella Typhimurium",
        "strain": "WDCM 00031",
        "incubation": "41.5 °C, 24 h",
        "inoculum": "60",
        "observation": "confluent",
        "minimum": "10",
        "mixed_with": "E. coli WDCM 00013, 2 000 CFU",
    },
    {
        "property": "liquid_inhibition",
        "organism": "Enterococcus faecalis",
        "strain": "WDCM 00009",
        "incubation": "41.5 °C, 24 h",
        "inoculum": "20000",
        "colonies": "40",
        "fewer_than": "100",
    },
]


def test_an_analyst_records_liquid_results_through_the_page(client, people):
    broth = make_medium(people, "MED-RVS", name="Synthetic selective enrichment broth")
    client.force_login(people["analyst"])
    url = reverse("laboratory:reagent_growth_check", args=[broth.pk])
    page = client.get(url).content.decode()
    assert "Growth in a liquid medium, subcultured" in page and "Passes with fewer colonies" in page
    response = client.post(url, form_values(broth, *BROTH_ROWS))
    assert response.status_code == 302, response.content.decode()[:2000]
    check = GrowthPromotionCheck.objects.get(lot=broth)
    assert check.purpose == "release" and check.passed
    assert [r["property"] for r in check.results] == ["liquid_growth", "liquid_inhibition"]
    assert check.results[0]["mixed_with"] == "E. coli WDCM 00013, 2 000 CFU"
    detail = client.get(reverse("laboratory:reagent_detail", args=[broth.pk])).content.decode()
    assert "40 colonies on the subculture; fewer than 100 pass" in detail
    assert "For release" in detail
    # A new check of the same medium starts with the limits of this one.
    other = make_medium(people, "MED-RVS-2", name="Synthetic selective enrichment broth")
    page = client.get(reverse("laboratory:reagent_growth_check", args=[other.pk]))
    form = page.context["formset"].forms
    assert form[1].initial["fewer_than"] == 100
    assert form[0].initial["mixed_with"] == "E. coli WDCM 00013, 2 000 CFU"


def test_a_check_in_use_from_the_lot_page(client, people, diluent):
    detail = reverse("laboratory:reagent_detail", args=[diluent.pk])
    url = reverse("laboratory:reagent_growth_check", args=[diluent.pk])
    client.force_login(people["analyst"])
    page = client.get(detail).content.decode()
    assert "Record check of medium in use" in page and f'href="{url}"' in page
    form = client.get(url)
    assert form.status_code == 200
    content = form.content.decode()
    assert f"Record check of {diluent.identifier} in use" in content
    # The rows start from the check the lot was released on.
    assert form.context["formset"].forms[0].initial["property"] == "survival"
    response = client.post(url, form_values(diluent, SURVIVAL_ROW), follow=True)
    content = response.content.decode()
    assert "Check of the medium in use recorded: it failed." in content
    check = GrowthPromotionCheck.objects.get(lot=diluent, purpose="in_use")
    assert not check.passed
    assert "Failed in use" in content and "it is not used" in content
    assert "Medium in use" in content, content
    assert "-39 %" in content
    assert reverse("laboratory:reagent_stock_use", args=[diluent.pk]) not in content
    # The list filters it.
    listed = client.get(reverse("laboratory:reagent_list"), {"status": "in_use_failed"})
    assert diluent.identifier in listed.content.decode()
    assert "Failed in use" in listed.content.decode()
    # A quality person who did not record it sets it aside from the lot's page.
    client.force_login(people["quality"])
    page = client.get(detail).content.decode()
    set_aside_url = reverse("laboratory:growth_check_set_aside", args=[check.pk])
    assert f'href="{set_aside_url}"' in page
    sign = client.get(set_aside_url).content.decode()
    assert "Medium in use" in sign and "counts for the lot&#x27;s use" in sign
    response = client.post(
        set_aside_url,
        {
            "signature_username": "quality",
            "expected_revision": check.revision,
            "lot_revision": fresh(diluent).revision,
            "pin": PIN,
            "reason": "The diluent was held 3 h, not 45 min",
        },
    )
    assert response.status_code == 302
    assert fresh(check).state == "set_aside"
    assert reagent_eligibility(fresh(diluent)).ok


def test_the_page_refuses_roles_and_lots_out_of_use(client, people, diluent):
    url = reverse("laboratory:reagent_growth_check", args=[diluent.pk])
    for who in ("reviewer", "auditor"):
        client.force_login(people[who])
        assert client.get(url).status_code == 403
    client.force_login(people["reviewer"])
    page = client.get(reverse("laboratory:reagent_detail", args=[diluent.pk])).content.decode()
    assert "Record check of medium in use" not in page
    use_up(people, fresh(diluent))
    client.force_login(people["analyst"])
    response = client.get(url, follow=True)
    assert "while the lot is released" in response.content.decode()
    page = client.get(reverse("laboratory:reagent_detail", args=[diluent.pk])).content.decode()
    assert "Record check of medium in use" not in page


def test_the_set_aside_page_refuses_its_recorder(client, people, diluent):
    check = in_use_check(people, diluent, [survival(held=(10,))], who="quality")
    url = reverse("laboratory:growth_check_set_aside", args=[check.pk])
    client.force_login(people["quality"])
    page = client.get(reverse("laboratory:reagent_detail", args=[diluent.pk])).content.decode()
    assert url not in page
    refused_page = client.get(url)
    assert refused_page.status_code == 403
    assert "You recorded this check" in refused_page.content.decode()
    assert Decimal(check.results[0]["inoculum"]) == Decimal("10000")


def test_a_medium_that_failed_in_use_is_used_by_no_path(people):
    """Stock use, preparation, the stock of its item, its label and the overview."""
    from labels import kinds
    from laboratory import stock_items
    from laboratory.eligibility import reagent_fitness
    from laboratory.forms import preparation_sources

    from .helpers import make_solution

    item = stock_items.add_stock_item(
        actor=people["analyst"],
        code="SI-PSD",
        name="Synthetic peptone salt diluent",
        kind="reagent",
        unit="mL",
        reorder_level=Decimal("100"),
        catalogue_number="",
        note="",
        reason="Synthetic stock item",
    )
    lot = make_medium(
        people,
        "DIL-STK",
        name="Synthetic peptone salt diluent",
        item=item,
        stock_quantity=Decimal("900"),
        stock_unit="mL",
    )
    record_growth_check(people, lot, [survival()])
    lot = release_lot(people, fresh(lot))
    held = stock_items.item_stock([item])[item.pk]
    assert held.released == Decimal("900") and not stock_items.to_reorder(item, held)
    failed = in_use_check(people, lot, [survival(held=(50,))])
    with pytest.raises(ValidationError, match="not fit for use now"):
        services.record_stock_use(
            actor=people["analyst"],
            reagent=fresh(lot),
            quantity=Decimal("9"),
            unit="mL",
            note="Dilution of synthetic sample S-1",
        )
    assert fresh(lot) not in preparation_sources()
    with pytest.raises(ValidationError, match="had failed"):
        make_solution(people, "PREP-DIL", parent=fresh(lot), release=False)
    reasons, rejected = reagent_fitness(fresh(lot), timezone.now())
    assert f"A check of it in use, read on {failed.read_on.isoformat()}, had failed." in reasons
    # A use recorded before the check is judged fit: the check came later.
    earlier = failed.recorded_at - timedelta(microseconds=1)
    assert fresh(lot).released_at < earlier
    assert not reagent_fitness(fresh(lot), earlier)[0]
    held = stock_items.item_stock([item])[item.pk]
    assert held.released == 0 and held.failed_in_use == 1 and held.left_out == 1
    assert held.standing[lot.pk] == stock_items.FAILED_IN_USE
    assert stock_items.left_out_text(held) == "1 failed a check in use"
    assert stock_items.to_reorder(item, held)
    assert dict(kinds.reagent_label(fresh(lot)).lines)["Status"] == "Failed in use"
