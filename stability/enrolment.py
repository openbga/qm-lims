"""Approved yearly lot counts and attributed facts for ongoing stability.

Material comes from the current assignment, or from a unique catalog match to the lot as
received when it was never assigned. Neither manufacture nor packaging is inferred from receipt.
The facts name their material so a new assignment cannot silently transfer them to another one.
"""

from django.core.exceptions import ValidationError
from django.db import transaction
from django.db.models import BigIntegerField, Count, Exists, Max, Min, OuterRef, Q, Subquery, Value
from django.db.models.functions import Coalesce
from django.utils import timezone

from catalog.models import Material
from core.audit import record_event, snapshot
from core.display import display_day
from core.services import require_role
from laboratory.services import lock_account
from quality.models import Lot, LotState
from sampling.models import LotAssignment

from .models import NoProduction, ProductionFacts, Protocol

APPROVED = (Protocol.State.APPROVED, Protocol.State.SUPERSEDED)
INELIGIBLE = (LotState.CANCELLED, LotState.REJECTED)


def packaging_key(name):
    return " ".join(name.split()).casefold()


def packaging_types(material_id):
    """One list for production, including types since retired from current protocols."""
    rules = (
        Protocol.objects.filter(material_id=material_id, state__in=APPROVED)
        .order_by("-approved_at", "-pk")
        .values_list("annual_batches", flat=True)
    )
    names = {}
    for rule in rules:
        for line in rule:
            names.setdefault(packaging_key(line["type"]), line["type"])
    return sorted(names.values(), key=packaging_key)


def validate_packaging(names):
    if not isinstance(names, list) or not names:
        raise ValidationError("Name at least one primary packaging type.")
    seen = set()
    for name in names:
        if (
            not isinstance(name, str)
            or not name
            or len(name) > 120
            or name != " ".join(name.split())
        ):
            raise ValidationError("Use a packaging name of 1 to 120 characters on one line.")
        key = packaging_key(name)
        if key in seen:
            raise ValidationError("List each primary packaging type only once.")
        seen.add(key)


def validate_rule(protocol):
    lines = protocol.annual_batches
    if not protocol.material_id:
        if lines != []:
            raise ValidationError("Choose the catalog material for the yearly counts.")
        return
    if protocol.specification_id and protocol.specification.material_id != protocol.material_id:
        raise ValidationError("Choose the same material as the acceptance specification.")
    if not isinstance(lines, list) or not lines:
        raise ValidationError("State the yearly lot count for each primary packaging type.")
    for line in lines:
        if (
            not isinstance(line, dict)
            or set(line) != {"type", "batches"}
            or type(line["batches"]) is not int
            or line["batches"] < 1
        ):
            raise ValidationError("Each packaging type needs a positive whole number of lots.")
    validate_packaging([line["type"] for line in lines])


def lots_with_material():
    """Use the same assignment precedence as product review. Refuse ambiguous names."""
    assigned = (
        LotAssignment.objects.filter(lot=OuterRef("pk"))
        .order_by("-assigned_at", "-id")
        .values("material_id")[:1]
    )
    unique = (
        Material.objects.filter(
            Q(name__iexact=OuterRef("material")) | Q(code__iexact=OuterRef("material"))
        )
        .order_by()
        .values(group=Value(1))
        .annotate(n=Count("pk"), match=Min("pk"))
        .filter(n=1)
        .values("match")
    )
    return Lot.objects.annotate(
        programme_material=Coalesce(
            Subquery(assigned), Subquery(unique), output_field=BigIntegerField()
        ),
        programme_assigned=Exists(assigned),
    )


def on_lot(lot):
    """Current material's approved programmes and the complete, attributed facts history."""
    protocol = (
        Protocol.objects.filter(
            material_id=Subquery(
                lots_with_material().filter(pk=lot.pk).values("programme_material")
            ),
            state__in=APPROVED,
        )
        .select_related("material")
        .order_by("-approved_at", "-pk")
        .first()
    )
    history = list(
        ProductionFacts.objects.filter(lot=lot).select_related("recorded_by", "material")
    )
    for item in history:
        item.history_title = "Production facts " + ("corrected" if item.corrects_id else "recorded")
        item.history_detail = " · ".join(
            [
                str(item.material),
                display_day(item.manufactured),
                ", ".join(item.packaging),
                item.basis,
            ]
        )
    current = history[0] if history else None
    return {
        "protocol": protocol,
        "current": current,
        "history": history,
        "mismatch": bool(current and (not protocol or current.material_id != protocol.material_id)),
    }


def check_study(protocol, lot, packaging, additional_reason):
    if not protocol.material_id:
        if packaging or additional_reason:
            raise ValidationError("This protocol does not have an ongoing stability programme.")
        return
    if packaging not in [row["type"] for row in protocol.annual_batches]:
        raise ValidationError({"packaging": "Choose a packaging type approved for this protocol."})
    if not lots_with_material().filter(pk=lot.pk, programme_material=protocol.material_id).exists():
        raise ValidationError(
            "The lot must be of this protocol's material. Check its requirements assignment."
        )


def _quality_record(actor, protocol, reason):
    require_role(actor, "quality")
    if not reason or not reason.strip():
        raise ValidationError("A reason is required.")
    lock_account(actor)
    # The account could have changed while this action waited for the lock.
    require_role(actor, "quality")
    protocol = Protocol.objects.select_for_update().get(pk=protocol.pk)
    if protocol.state not in APPROVED or not protocol.material_id:
        raise ValidationError("Choose an approved ongoing stability protocol.")
    # A programme and other programmes for the same material share the production record.
    # Serialize the no-production check with every change to that record.
    Material.objects.select_for_update(no_key=True).get(pk=protocol.material_id)
    return protocol


@transaction.atomic
def record_production(
    *,
    actor,
    protocol,
    lot,
    expected_id,
    expected_revision,
    year=None,
    manufactured_on=None,
    packaging,
    basis,
    reason,
):
    """An original record or a correction of the current one. Never write the lot itself."""
    protocol = _quality_record(actor, protocol, reason)
    locked = Lot.objects.select_for_update().get(pk=lot.pk)
    if locked.revision != expected_revision:
        raise ValidationError("The lot changed. Reload and check its current state.")
    if not lots_with_material().filter(pk=lot.pk, programme_material=protocol.material_id).exists():
        raise ValidationError("Choose an eligible lot of this protocol's material.")
    current = ProductionFacts.objects.filter(lot=locked, correction__isnull=True).first()
    if (current.pk if current else None) != expected_id:
        raise ValidationError("The production facts changed. Reload and check the latest record.")
    today = timezone.localdate()
    if manufactured_on:
        if manufactured_on > today or (year is not None and year != manufactured_on.year):
            raise ValidationError(
                "Give a manufacture date through today that agrees with the year."
            )
        year = manufactured_on.year
    if type(year) is not int or not 1 <= year <= today.year:
        raise ValidationError("Give the year of manufacture or the date, through today.")
    validate_packaging(packaging)
    if set(packaging) - set(packaging_types(protocol.material_id)):
        raise ValidationError("Choose approved packaging types for the material.")
    if not basis or not basis.strip():
        raise ValidationError("Give the basis for these production facts.")
    facts = ProductionFacts(
        lot=locked,
        material_id=protocol.material_id,
        year=year,
        manufactured_on=manufactured_on,
        packaging=packaging,
        basis=basis.strip(),
        reason=reason.strip(),
        recorded_by=actor,
        corrects=current,
    )
    if current and (
        current.material_id == facts.material_id
        and current.manufactured_on == manufactured_on
        and current.year == year
        and set(map(packaging_key, current.packaging)) == set(map(packaging_key, packaging))
        and current.basis == facts.basis
    ):
        raise ValidationError("The correction changes none of the production facts.")
    facts.full_clean()
    facts.save()
    record_event(
        actor=actor,
        obj=facts,
        action="stability.production_corrected" if current else "stability.production_recorded",
        before=snapshot(current) if current else None,
        after=snapshot(facts),
        reason=facts.reason,
    )
    return facts


def confirmations(material_ids):
    """Only a later production record for the same packaging and year retires a statement."""
    statements = {
        (row.protocol.code, row.protocol.material_id, row.year, packaging_key(row.packaging)): row
        for row in NoProduction.objects.filter(protocol__material_id__in=material_ids)
        .select_related("protocol", "recorded_by")
        .order_by("pk")
    }
    if not statements:
        return {}
    cutoff = min(s.observed_through for s in statements.values())
    latest = {}
    for pk, material, year, names in (
        ProductionFacts.objects.filter(material_id__in=material_ids, pk__gt=cutoff)
        .order_by("pk")
        .values_list("pk", "material_id", "year", "packaging")
    ):
        for name in names:
            latest[material, year, packaging_key(name)] = pk
    return {
        key: statement
        for key, statement in statements.items()
        if latest.get(key[1:], 0) <= statement.observed_through
    }


@transaction.atomic
def confirm_none(*, actor, protocol, year, packaging, reason):
    from .programme import annual_versions

    protocol = _quality_record(actor, protocol, reason)
    current = annual_versions(timezone.localdate(), code=protocol.code).get((protocol.code, year))
    if not current or current.pk != protocol.pk:
        raise ValidationError("Reload the programme to check the version for this year.")
    if packaging not in [rule["type"] for rule in current.annual_batches]:
        raise ValidationError("Choose a packaging type on this version.")
    material = protocol.material_id
    key = packaging_key(packaging)
    history = ProductionFacts.objects.filter(material_id=material, year=year)
    for names in history.filter(correction__isnull=True).values_list("packaging", flat=True):
        if key in map(packaging_key, names):
            raise ValidationError("Production is recorded for this material, packaging and year.")
    if (protocol.code, material, year, key) in confirmations([material]):
        raise ValidationError("No production is already confirmed for this line.")
    statement = NoProduction(
        protocol=protocol,
        year=year,
        packaging=packaging,
        recorded_by=actor,
        reason=reason.strip(),
        observed_through=history.aggregate(last=Max("pk"))["last"] or 0,
    )
    statement.full_clean()
    statement.save()
    record_event(
        actor=actor,
        obj=statement,
        action="stability.no_production_confirmed",
        after=snapshot(statement),
        reason=statement.reason,
    )
    return statement
