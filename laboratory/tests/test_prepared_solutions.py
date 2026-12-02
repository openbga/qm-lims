"""Solutions prepared from several lots, with the quantity taken of each, the earliest-day rule
and the volumetric solution's standardization (synthetic data only)."""

from datetime import datetime, time, timedelta
from decimal import Decimal

import pytest
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from core.models import AuditEvent
from core.services import set_pin
from laboratory import services, suitability
from laboratory.eligibility import (
    preparations,
    reagent_eligibility,
    reagent_fitness,
    reagent_lineage,
)
from laboratory.models import PreparationComponent, ReagentLot, Standardization

from .helpers import (
    PASSWORD,
    PIN,
    make_reagent,
    make_solution,
    qualify_analyst,
    reject_used,
    release_lot,
    run_interleaved,
)

pytestmark = pytest.mark.django_db(transaction=True)


def today():
    return timezone.localdate()


def start_of(day):
    return timezone.make_aware(datetime.combine(day, time(0, 0)))


def fresh(lot):
    return ReagentLot.objects.get(pk=lot.pk)


def taken(lot, quantity="10", unit="mL"):
    return {"lot": lot, "quantity": Decimal(quantity), "unit": unit}


def prepare(people, identifier, components, who="analyst", **values):
    defaults = {
        "identifier": identifier,
        "name": "Synthetic mobile phase",
        "lot_number": f"B-{identifier}",
        "received_on": today(),
        "period_days": 30,
        "storage_condition": "15–25 °C",
        "reason": "Synthetic preparation",
    }
    return services.prepare_solution(
        actor=people[who], components=components, **(defaults | values)
    )


def use(people, *lots, activity="HPLC-ASSAY"):
    return services.authorize_use(
        actor=people["analyst"],
        context_type="quality.sample",
        context_id=7,
        activity=activity,
        reagents=list(lots),
        reason="Synthetic assay",
    )


def standardize(people, lot, day=None, factor="1.0023", who="analyst"):
    return services.record_standardization(
        actor=people[who],
        reagent=lot,
        standardized_on=day or today(),
        factor=Decimal(factor),
        note="Against synthetic primary standard PS-1, three titrations",
        expected_revision=fresh(lot).revision,
    )


@pytest.fixture
def lots(people):
    return {
        "buffer": make_reagent(people, "RG-BUF", expiry_days=60),
        "solvent": make_reagent(people, "RG-ACN", name="Synthetic acetonitrile", expiry_days=20),
        "standard": make_reagent(
            people, "RS-CAF", kind="reference_standard", name="Caffeine RS", expiry_days=90
        ),
    }


# --- Preparation -----------------------------------------------------------------------------


def test_a_solution_lists_each_lot_with_the_quantity_taken_and_lasts_to_the_earliest(people, lots):
    solution = prepare(
        people,
        "MP-1",
        [taken(lots["buffer"], "500", "mL"), taken(lots["solvent"], "500.0", "mL")],
        period_days=30,
        preparation_note="Mixed 1:1 and degassed",
    )
    # The solvent's last day (20 days) comes before the period's last day (29 days on).
    assert solution.kind == ReagentLot.Kind.PREPARED and solution.state == "received"
    assert solution.last_use_on == solution.expiry_date == today() + timedelta(days=20)
    rows = list(solution.components.order_by("position"))
    assert [(r.source_id, r.quantity, r.unit, r.position) for r in rows] == [
        (lots["buffer"].pk, Decimal("500"), "mL", 1),
        (lots["solvent"].pk, Decimal("500.0"), "mL", 2),
    ]
    assert [r.source_last_use_on for r in rows] == [
        lots["buffer"].last_use_on,
        lots["solvent"].last_use_on,
    ]
    event = AuditEvent.objects.get(action="reagent.prepared")
    assert event.after["calculated_last_use_on"] == solution.last_use_on.isoformat()
    assert [c["identifier"] for c in event.after["components"]] == ["RG-BUF", "RG-ACN"]
    assert event.after["components"][0]["quantity"] == "500"
    assert event.reason == "Synthetic preparation"
    assert reagent_lineage(fresh(solution)) == [fresh(lots["buffer"]), fresh(lots["solvent"])]


def test_its_own_period_ends_first_and_an_earlier_day_can_be_set_never_a_later(people, lots):
    short = prepare(people, "MP-SHORT", [taken(lots["buffer"])], period_days=7)
    # The preparation day counts as the first of the seven.
    assert short.last_use_on == today() + timedelta(days=6)
    earlier = prepare(
        people,
        "MP-EARLY",
        [taken(lots["buffer"])],
        period_days=7,
        expiry_date=today() + timedelta(days=3),
    )
    assert earlier.last_use_on == today() + timedelta(days=3)
    with pytest.raises(ValidationError, match="cannot outlive .* at most .*7-day period"):
        prepare(
            people,
            "MP-LATE",
            [taken(lots["buffer"])],
            period_days=7,
            expiry_date=today() + timedelta(days=7),
        )
    with pytest.raises(ValidationError, match="last day of use of lot RG-ACN"):
        prepare(
            people,
            "MP-PAST-ACN",
            [taken(lots["buffer"]), taken(lots["solvent"])],
            period_days=60,
            expiry_date=today() + timedelta(days=21),
        )
    with pytest.raises(ValidationError, match="before the preparation day"):
        prepare(
            people,
            "MP-BEFORE",
            [taken(lots["buffer"])],
            expiry_date=today() - timedelta(days=1),
        )
    for period in (None, 0, 3651):
        with pytest.raises(ValidationError, match="period from preparation"):
            prepare(people, f"MP-P{period}", [taken(lots["buffer"])], period_days=period)
    assert not ReagentLot.objects.filter(identifier__in=["MP-LATE", "MP-PAST-ACN"]).exists()


def test_the_lots_used_are_listed_once_each_with_a_quantity_and_a_unit(people, lots):
    buffer = lots["buffer"]
    with pytest.raises(ValidationError, match="List the lots"):
        prepare(people, "MP-NONE", [])
    with pytest.raises(ValidationError, match="each lot once"):
        prepare(people, "MP-TWICE", [taken(buffer), taken(buffer, "5")])
    with pytest.raises(ValidationError, match="above zero"):
        prepare(people, "MP-ZERO", [taken(buffer, "0")])
    with pytest.raises(ValidationError, match="unit"):
        prepare(people, "MP-UNIT", [taken(buffer, "5", " ")])
    many = [make_reagent(people, f"RG-M{n}") for n in range(11)]
    with pytest.raises(ValidationError, match="at most 10"):
        prepare(people, "MP-MANY", [taken(lot) for lot in many])
    with pytest.raises(ValidationError, match="no supplier and no in-use period"):
        prepare(people, "MP-IU", [taken(buffer)], in_use_days=5)
    with pytest.raises(ValidationError, match="storage condition"):
        prepare(people, "MP-STORE", [taken(buffer)], storage_condition=" ")
    with pytest.raises(ValidationError, match="future"):
        prepare(people, "MP-FUT", [taken(buffer)], received_on=today() + timedelta(days=1))
    assert not PreparationComponent.objects.exists()


def test_an_analyst_or_quality_prepares_and_a_reviewer_does_not(people, lots):
    with pytest.raises(PermissionDenied):
        prepare(people, "MP-REV", [taken(lots["buffer"])], who="reviewer")
    assert (
        prepare(people, "MP-QA", [taken(lots["buffer"])], who="quality").recorded_by
        == (people["quality"])
    )
    # Purchased lots are received; a prepared solution has its own service.
    with pytest.raises(ValidationError, match="lots it was prepared from"):
        services.receive_reagent(
            actor=people["analyst"],
            reason="x",
            kind=ReagentLot.Kind.PREPARED,
            identifier="X",
            name="X",
            lot_number="X",
            received_on=today(),
            expiry_date=today(),
            storage_condition="Cool",
        )


def released_back_then(people, lot, day, monkeypatch, hour=9):
    """Release ``lot`` as if signed at ``hour`` o'clock on ``day``."""
    moment = start_of(day) + timedelta(hours=hour)
    with monkeypatch.context() as patch:
        patch.setattr(timezone, "now", lambda: moment)
        patch.setattr(timezone, "localdate", lambda *args, **kwargs: day)
        return release_lot(people, lot)


def test_every_lot_is_fit_for_use_on_the_day_of_preparation(people, lots, monkeypatch):
    waiting = make_reagent(people, "RG-WAIT", release=False)
    with pytest.raises(ValidationError, match="RG-WAIT was not fit .*not been released"):
        prepare(people, "MP-W", [taken(lots["buffer"]), taken(waiting)])
    unopened = make_reagent(people, "RG-IU", in_use_days=10)
    with pytest.raises(ValidationError, match="RG-IU .*had not been opened"):
        prepare(people, "MP-IU", [taken(unopened)])
    expired = make_reagent(
        people, "RG-OLD", received_on=today() - timedelta(days=30), expiry_days=-1, release=False
    )
    released_back_then(people, expired, today() - timedelta(days=10), monkeypatch)
    # Prepared on its last day it was fit; the day after, it was not.
    assert prepare(
        people, "MP-LAST", [taken(expired)], received_on=today() - timedelta(days=1)
    ).last_use_on == today() - timedelta(days=1)
    with pytest.raises(ValidationError, match="RG-OLD .*last day of use was"):
        prepare(people, "MP-OLD", [taken(expired)])
    used_up = make_reagent(people, "RG-EMPTY")
    services.use_up_reagent(
        actor=people["analyst"],
        reagent=used_up,
        expected_revision=fresh(used_up).revision,
        reason="Bottle empty",
    )
    with pytest.raises(ValidationError, match="RG-EMPTY is recorded as used up"):
        prepare(people, "MP-EMPTY", [taken(used_up)])
    rejected = make_reagent(people, "RG-BAD")
    services.reject_reagent(actor=people["analyst"], reagent=rejected, reason="Cloudy")
    with pytest.raises(ValidationError, match="RG-BAD was rejected"):
        prepare(people, "MP-BAD", [taken(rejected)])
    # Every refusal is listed together, and nothing is stored.
    with pytest.raises(ValidationError) as refused:
        prepare(people, "MP-ALL", [taken(unopened), taken(rejected)])
    assert len(refused.value.messages) == 2
    assert list(
        ReagentLot.objects.filter(identifier__startswith="MP-").values_list("identifier", flat=True)
    ) == ["MP-LAST"]


def test_a_solution_prepared_from_a_solution_follows_both_generations(people, lots):
    stock = make_solution(people, "STK-1", components=[taken(lots["standard"], "25.0", "mg")])
    working = make_solution(
        people, "WS-1", components=[taken(stock, "1", "mL"), taken(lots["solvent"], "9", "mL")]
    )
    assert [lot.identifier for lot in reagent_lineage(fresh(working))] == [
        "STK-1",
        "RG-ACN",
        "RS-CAF",
    ]
    assert preparations(lots["standard"].pk) == {lots["standard"].pk, stock.pk, working.pk}
    assert preparations(lots["solvent"].pk) == {lots["solvent"].pk, working.pk}
    # The working solution answers the line of the standard it was prepared from.
    keys = suitability._chain_keys(working.pk, suitability._parents())
    assert ("reference_standard", "caffeine rs") in keys
    assert ("reagent", "synthetic acetonitrile") in keys


# --- Lots found defective and release ------------------------------------------------------


def test_a_rejected_lot_blocks_the_solution_and_holds_its_results(people, lots):
    qualify_analyst(people, people["analyst"])
    solution = make_solution(
        people, "MP-HOLD", components=[taken(lots["buffer"]), taken(lots["solvent"])]
    )
    use(people, solution)
    moment = timezone.now()
    assert reagent_fitness(fresh(solution), moment) == ([], [])
    # The solvent was used only through the solution: quality rejects it with a signature.
    with pytest.raises(ValidationError, match="A quality person rejects it"):
        services.reject_reagent(actor=people["analyst"], reagent=lots["solvent"], reason="x")
    reject_used(people, lots["solvent"])
    reasons, rejected = reagent_fitness(fresh(solution), moment)
    assert reasons == [] and [lot.identifier for lot in rejected] == ["RG-ACN"]
    finding = reagent_eligibility(fresh(solution))
    assert not finding.ok and "Source lot RG-ACN was rejected." in finding.reasons
    with pytest.raises(services.UseBlocked):
        use(people, solution)


def test_a_solution_is_released_only_while_every_lot_it_used_is_released(people, lots):
    solution = make_solution(
        people, "MP-REL", components=[taken(lots["buffer"]), taken(lots["standard"])], release=False
    )
    reject_used(people, lots["standard"])
    with pytest.raises(ValidationError, match="Every lot the solution was prepared from"):
        release_lot(people, solution)
    assert fresh(solution).state == "received"


def test_a_preparation_waiting_on_a_lot_is_refused_once_it_is_rejected(people, lots, monkeypatch):
    standard = lots["standard"]
    outcome = run_interleaved(
        monkeypatch,
        services,
        "record_event",
        lambda: services.reject_reagent(
            actor=people["reviewer"], reagent=standard, reason="Synthetic: degraded"
        ),
        lambda: prepare(people, "MP-RACE", [taken(lots["buffer"]), taken(standard)]),
    )
    assert isinstance(outcome["first"], ReagentLot), outcome
    assert isinstance(outcome["second"], ValidationError), outcome
    assert "RS-CAF was rejected" in str(outcome["second"])
    assert not ReagentLot.objects.filter(identifier="MP-RACE").exists()


# --- Volumetric solutions ------------------------------------------------------------------


def test_a_volumetric_solution_is_used_only_once_it_is_standardized(people, lots):
    qualify_analyst(people, people["analyst"])
    titrant = make_solution(
        people,
        "VS-HCL",
        components=[taken(lots["buffer"], "8.3", "mL")],
        volumetric=True,
        name="0.1 M hydrochloric acid",
    )
    finding = reagent_eligibility(fresh(titrant))
    assert not finding.ok and "no standardization recorded" in finding.reasons[0]
    with pytest.raises(services.UseBlocked, match="no standardization recorded"):
        use(people, titrant)
    before = timezone.now()
    first = standardize(people, titrant, factor="1.0023")
    assert fresh(titrant).revision == titrant.revision + 1
    event = AuditEvent.objects.get(action="reagent.standardized")
    assert event.after["factor"] == "1.0023" and event.after["standardization"] == first.pk
    [used] = use(people, titrant)
    assert used.eligibility["factor"] == "1.0023"
    assert used.eligibility["standardized_on"] == today().isoformat()
    # Checked again at approval for the moment it was used; not fit before the standardization.
    assert reagent_fitness(fresh(titrant), timezone.now()) == ([], [])
    reasons, _ = reagent_fitness(fresh(titrant), before)
    assert reasons == ["It was a volumetric solution with no standardization recorded."]
    standardize(people, titrant, factor="0.9987", who="quality")
    [later] = use(people, titrant)
    assert later.eligibility["factor"] == "0.9987"
    assert used.eligibility["factor"] == "1.0023"


def test_a_standardization_is_dated_in_order_within_the_solutions_life(people, monkeypatch):
    salt = make_reagent(people, "RG-NAOH", received_on=today() - timedelta(days=20), release=False)
    released_back_then(people, salt, today() - timedelta(days=10), monkeypatch)
    titrant = make_solution(
        people,
        "VS-NAOH",
        components=[taken(salt, "4", "g")],
        volumetric=True,
        received_on=today() - timedelta(days=3),
        release=False,
    )
    lots = {"buffer": salt}
    plain = make_solution(people, "MP-PLAIN", components=[taken(lots["buffer"])])
    with pytest.raises(ValidationError, match="Only a volumetric solution"):
        standardize(people, plain)
    with pytest.raises(ValidationError, match="future"):
        standardize(people, titrant, today() + timedelta(days=1))
    with pytest.raises(ValidationError, match="it was not standardized before"):
        standardize(people, titrant, today() - timedelta(days=4))
    with pytest.raises(ValidationError, match="above zero"):
        standardize(people, titrant, factor="0")
    with pytest.raises(PermissionDenied):
        standardize(people, titrant, who="reviewer")
    with pytest.raises(ValidationError, match="changed since"):
        services.record_standardization(
            actor=people["analyst"],
            reagent=titrant,
            standardized_on=today(),
            factor=Decimal("1"),
            note="x",
            expected_revision=fresh(titrant).revision - 1 if fresh(titrant).revision > 1 else 99,
        )
    # Standardized before its release, as many laboratories do.
    standardize(people, titrant, today() - timedelta(days=2))
    with pytest.raises(ValidationError, match="recorded in order"):
        standardize(people, titrant, today() - timedelta(days=3))
    standardize(people, titrant, today())
    assert Standardization.objects.filter(lot=titrant).count() == 2
    services.reject_reagent(actor=people["analyst"], reagent=titrant, reason="Precipitate")
    with pytest.raises(ValidationError, match="rejected or used-up"):
        standardize(people, titrant)


def test_a_volumetric_lot_is_listed_in_a_preparation_only_once_standardized(people, lots):
    titrant = make_solution(people, "VS-STOCK", components=[taken(lots["buffer"])], volumetric=True)
    with pytest.raises(ValidationError, match="VS-STOCK .*no standardization recorded"):
        prepare(people, "VS-DIL", [taken(titrant, "10", "mL")])
    standardize(people, titrant, factor="1.0023")
    diluted = prepare(people, "VS-DIL", [taken(titrant, "10", "mL")], volumetric=True)
    assert diluted.volumetric
    # The dilution keeps the factor it relied on, whatever later standardizations find.
    component = diluted.components.get()
    assert component.source_factor == Decimal("1.0023")
    assert component.source_standardized_on == today()
    event = AuditEvent.objects.get(action="reagent.prepared", object_id=str(diluted.pk))
    assert event.after["components"][0]["factor"] == "1.002300"
    assert (
        "factor"
        not in AuditEvent.objects.get(action="reagent.prepared", object_id=str(titrant.pk)).after[
            "components"
        ][0]
    )


def test_a_standardization_is_not_dated_before_the_solutions_last_use(people, monkeypatch):
    salt = make_reagent(people, "RG-KHP", received_on=today() - timedelta(days=20), release=False)
    released_back_then(people, salt, today() - timedelta(days=10), monkeypatch)
    titrant = make_solution(
        people,
        "VS-LAST",
        components=[taken(salt, "4", "g")],
        volumetric=True,
        received_on=today() - timedelta(days=3),
        release=False,
    )
    then = today() - timedelta(days=3)
    moment = start_of(then) + timedelta(hours=15)
    with monkeypatch.context() as patch:
        patch.setattr(timezone, "now", lambda: moment)
        patch.setattr(timezone, "localdate", lambda *args, **kwargs: then)
        standardize(people, titrant, then)
    released_back_then(people, fresh(titrant), then, monkeypatch, hour=16)
    prepare(
        people, "VS-DILUTED", [taken(titrant, "10", "mL")], received_on=today() - timedelta(days=1)
    )
    with pytest.raises(ValidationError, match="last used on .* not dated before its last use"):
        standardize(people, titrant, today() - timedelta(days=2))
    assert standardize(people, titrant, today() - timedelta(days=1)).factor == Decimal("1.0023")


def test_whoever_standardized_a_solution_does_not_release_it(people, lots, django_user_model):
    both = django_user_model.objects.create_user("syn-both", password=PASSWORD)
    both.groups.add(*[Group.objects.get_or_create(name=r)[0] for r in ("analyst", "reviewer")])
    set_pin(actor=both, pin=PIN, password=PASSWORD)
    people = {**people, "both": both}
    titrant = make_solution(
        people, "VS-SELF", components=[taken(lots["buffer"])], volumetric=True, release=False
    )
    standardize(people, titrant, who="both")
    with pytest.raises(PermissionDenied, match="standardization of this solution"):
        services.release_reagent(
            actor=both,
            pin=PIN,
            reagent=titrant,
            expected_revision=fresh(titrant).revision,
            reason="Self-check",
        )
    # A release page opened before a standardization is stale once it is recorded.
    opened = fresh(titrant).revision
    standardize(people, titrant, who="analyst")
    with pytest.raises(ValidationError, match="Record changed"):
        services.release_reagent(
            actor=people["reviewer"],
            pin=PIN,
            reagent=titrant,
            expected_revision=opened,
            reason="Checked",
        )
    assert release_lot(people, fresh(titrant)).state == "released"


def test_quantities_keep_the_stored_precision(people, lots):
    with pytest.raises(ValidationError, match="at most 10 digits .* 6 after"):
        prepare(people, "MP-FINE", [taken(lots["buffer"], "1.0000005")])
    with pytest.raises(ValidationError, match="at most 10 digits"):
        prepare(people, "MP-HUGE", [taken(lots["buffer"], "12345678901")])
    assert not ReagentLot.objects.filter(identifier__in=["MP-FINE", "MP-HUGE"]).exists()


def test_only_a_prepared_solution_is_volumetric_or_has_a_period(people):
    lot = make_reagent(people, "RG-VOL")
    for change in ({"volumetric": True}, {"period_days": 30}):
        with pytest.raises(DatabaseError), transaction.atomic():
            ReagentLot.objects.filter(pk=lot.pk).update(revision=5, **change)


# --- Records kept as made ------------------------------------------------------------------


def test_the_lots_used_and_the_standardizations_cannot_be_changed(people, lots):
    titrant = make_solution(people, "VS-KEEP", components=[taken(lots["buffer"])], volumetric=True)
    standardize(people, titrant)
    component = PreparationComponent.objects.get(solution=titrant)
    for change in (
        lambda: PreparationComponent.objects.filter(pk=component.pk).update(unit="L"),
        lambda: PreparationComponent.objects.filter(pk=component.pk).delete(),
        # A lot is added only while the solution is recorded, not once it is released.
        lambda: PreparationComponent.objects.create(
            solution=titrant, source=lots["solvent"], position=2, quantity=1, unit="mL"
        ),
        lambda: Standardization.objects.filter(lot=titrant).update(factor=Decimal("2")),
        lambda: Standardization.objects.filter(lot=titrant).delete(),
        lambda: Standardization.objects.create(
            lot=lots["buffer"],
            standardized_on=today(),
            factor=Decimal("1"),
            note="x",
            recorded_by=people["analyst"],
        ),
    ):
        with pytest.raises(DatabaseError), transaction.atomic():
            change()
    assert fresh(titrant).components.get().unit == "mL"


def test_a_solution_recorded_by_the_previous_release_gets_its_component(people, lots):
    """While a deployment migrates, the previous release records a solution with its single
    source lot (``parent_id``); the trigger of migration 0009 lists that lot for it."""
    source = lots["standard"]
    with connection.cursor() as cursor:
        cursor.execute(
            """
            INSERT INTO laboratory_reagentlot (
              identifier, kind, name, supplier, lot_number, received_on, expiry_date,
              purity_unit, parent_id, preparation_note, certificate_ref, certificate_url,
              recorded_by_id, recorded_at, state, revision
            ) VALUES (
              'WS-OLD', 'prepared_solution', 'Synthetic working standard', '', 'B-OLD', %s, %s,
              '', %s, '', '', '', %s, now(), 'received', 1
            ) RETURNING id
            """,
            [today(), today() + timedelta(days=5), source.pk, people["analyst"].pk],
        )
        (solution_id,) = cursor.fetchone()
    component = PreparationComponent.objects.get(solution_id=solution_id)
    assert component.source_id == source.pk and component.position == 1
    assert component.quantity is None and component.unit == ""
    old = ReagentLot.objects.get(pk=solution_id)
    assert not old.volumetric and old.period_days is None and old.storage_condition == ""
    assert [lot.pk for lot in reagent_lineage(old)] == [source.pk]
    assert preparations(source.pk) == {source.pk, solution_id}


def test_the_last_day_is_counted_for_the_day_of_preparation_at_its_end(people, monkeypatch):
    """A preparation dated earlier is checked for the end of its day: a lot released later
    that day counts, one released the next day does not."""
    lot = make_reagent(people, "RG-PM", received_on=today() - timedelta(days=5), release=False)
    released_back_then(people, lot, today() - timedelta(days=2), monkeypatch, hour=15)
    with pytest.raises(ValidationError, match="not been released"):
        prepare(people, "MP-D3", [taken(lot)], received_on=today() - timedelta(days=3))
    assert prepare(people, "MP-D2", [taken(lot)], received_on=today() - timedelta(days=2))
    when = services.preparation_moment(today() - timedelta(days=2))
    assert timezone.localdate(when) == today() - timedelta(days=2)
    assert when > start_of(today() - timedelta(days=2)) + timedelta(hours=23, minutes=59)
    assert services.preparation_moment(today()) <= timezone.now()
