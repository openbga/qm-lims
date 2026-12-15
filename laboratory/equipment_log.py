"""A single time-ordered index for the equipment record and laboratory archive."""

from django.db.models import BigIntegerField, CharField, F, Value
from django.db.models.functions import Cast

from core.models import AuditEvent

from .models import Calibration, EquipmentWork, InstrumentCheck, ResourceUse

KINDS = (
    ("calibration", "Calibration"),
    ("check", "Instrument check"),
    *EquipmentWork.Kind.choices,
    ("service", "Service change"),
    ("use", "Use"),
)


def entries(equipment_id=None, kind=""):
    """Page in SQL or iterate for the archive. The source key is text to retain audit UUIDs.

    Times describe when the work happened. Corrections retain their own record IDs.
    Service changes include failures that took equipment out of service automatically.
    """
    sources = []

    def add(queryset, category, asset, moment):
        if kind and category and category != kind:
            return
        if equipment_id is not None:
            field = "object_id" if category == "service" else asset
            queryset = queryset.filter(**{field: equipment_id})
        if category == "service":
            asset_pk = Cast("object_id", BigIntegerField())
        else:
            asset_pk = F(asset)
        if category:
            queryset = queryset.annotate(kind=Value(category, output_field=CharField()))
        elif kind:
            queryset = queryset.filter(kind=kind)
        sources.append(
            queryset.order_by()
            .annotate(asset_pk=asset_pk, at=F(moment), record_id=Cast("pk", CharField()))
            .values("asset_pk", "at", "kind", "record_id")
        )

    add(Calibration.objects.all(), "calibration", "equipment_id", "performed_at")
    add(InstrumentCheck.objects.all(), "check", "plan__equipment_id", "checked_at")
    if not kind or kind in EquipmentWork.Kind.values:
        add(EquipmentWork.objects.all(), "", "equipment_id", "performed_at")
    add(
        AuditEvent.objects.filter(
            object_type="laboratory.equipment",
            action__in=("equipment.out_of_service", "signed.approved"),
        ),
        "service",
        "object_id",
        "occurred_at",
    )
    add(ResourceUse.objects.filter(equipment_id__isnull=False), "use", "equipment_id", "used_at")
    if not sources:
        raise ValueError("Unknown equipment log entry type.")
    return (
        sources[0].union(*sources[1:], all=True).order_by("asset_pk", "-at", "kind", "-record_id")
    )
