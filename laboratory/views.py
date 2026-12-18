from datetime import timedelta

from django.apps import apps
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.db.models import CharField, Exists, F, Func, JSONField, OuterRef, Q
from django.db.models.fields.json import DataContains
from django.db.models.functions import Cast
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_http_methods

from core import device_formats
from core.display import display_day
from core.services import require_role
from core.uploads import size_text
from quality.models import Sample

from . import check_status, consumables, growth, services
from .eligibility import (
    DUE_SOON_DAYS,
    affected_uses,
    awaits_opening,
    awaits_standardization,
    equipment_filter,
    equipment_queryset,
    equipment_status,
    factor_text,
    failed_in_use_exists,
    first_use,
    growth_refusal,
    in_use,
    in_use_failure_refusal,
    preparations,
    reagent_eligibility,
    reagent_filter,
    reagent_status,
    standardization_at,
    with_stock,
    work_refusal,
)
from .forms import (
    CalibrationForm,
    ComponentFormSet,
    DeviceConnectionForm,
    EndConnectionForm,
    EquipmentForm,
    ImpactSigningForm,
    OpeningForm,
    PreparationForm,
    QualificationForm,
    ReagentForm,
    ReasonForm,
    SigningForm,
    StandardizationForm,
    TrainingForm,
    UsedUpForm,
    UseForm,
)
from .models import (
    Calibration,
    ConsumableLot,
    ContractApproval,
    Equipment,
    GrowthPromotionCheck,
    Qualification,
    ReagentCertificate,
    ReagentLot,
    Requalification,
    ResourceUse,
    Standardization,
    StockItem,
    StockItemKind,
    TrainingRecord,
)
from .services import ANY_SCIENTIFIC, UseBlocked
from .stock import quantity_text
from .stock_items import items_to_reorder
from .ui import (
    CANONICAL_ID,
    access,
    action,
    calendar_day,
    calendar_period,
    cell,
    critical,
    day,
    external_link,
    form_page,
    impact_columns,
    impact_row,
    impact_summary,
    label_action,
    list_page,
    make_filter,
    paginate,
    person,
    record_page,
    refused,
    roles_of,
    run_form,
    section,
    section_tabs,
    sign_page,
    status,
    when,
    work_cell,
    work_labels,
)

HOME = "Laboratory"
IMPACT_SHOWN = 50


def crumbs(*pairs):
    return [(HOME, reverse("laboratory:overview")), *pairs]


def can(user, *roles):
    return bool(roles_of(user) & set(roles))


def may_sign(user, role):
    """Whether ``user`` is an active account holding ``role`` (``require_role``'s test)."""
    return bool(user.is_authenticated and user.is_active and user.groups.filter(name=role).exists())


def with_mine(choices, after, label):
    """``choices`` with the signed-in person's own queue (value ``mine``, ``label``) right after
    the ``after`` choice, the list's existing awaiting choice."""
    found = []
    for value, text in choices:
        found.append((value, text))
        if value == after:
            found.append(("mine", label))
    return found


def _soon():
    today = timezone.localdate()
    return today, today + timedelta(days=DUE_SOON_DAYS)


def _tone(ok):
    return "success" if ok else "danger"


# --- Overview --------------------------------------------------------------------------------


@login_required
def overview(request):
    access(request.user)
    today, soon = _soon()
    equipment = equipment_queryset(today)
    queues = [
        (
            "Calibration overdue",
            equipment_filter(equipment, "overdue", today).count(),
            "danger",
            reverse("laboratory:equipment_list") + "?status=overdue",
        ),
        (
            "Calibration due within 30 days",
            equipment_filter(equipment, "due_soon", today).count(),
            "warning",
            reverse("laboratory:equipment_list") + "?status=due_soon",
        ),
        (
            "Equipment out of service",
            equipment.exclude(state="in_service").count(),
            "danger",
            reverse("laboratory:equipment_list") + "?status=out_of_service",
        ),
        (
            "Calibrations awaiting acceptance",
            Calibration.objects.filter(state="recorded").count(),
            "info",
            reverse("laboratory:calibration_list") + "?status=recorded",
        ),
        (
            "Reagent lots awaiting release",
            ReagentLot.objects.filter(state="received").count(),
            "info",
            reverse("laboratory:reagent_list") + "?status=received",
        ),
        (
            "Released lots expiring within 30 days",
            reagent_filter(ReagentLot.objects.all(), "expiring", today).count(),
            "warning",
            reverse("laboratory:reagent_list") + "?status=expiring",
        ),
        (
            "Released lots past their last day of use",
            reagent_filter(ReagentLot.objects.all(), "expired", today).count(),
            "danger",
            reverse("laboratory:reagent_list") + "?status=expired",
        ),
        (
            "Culture media that failed a check in use",
            reagent_filter(ReagentLot.objects.all(), "in_use_failed", today).count(),
            "danger",
            reverse("laboratory:reagent_list") + "?status=in_use_failed",
        ),
        (
            "Stock items to reorder",
            len(items_to_reorder(today)),
            "warning",
            reverse("laboratory:stock_item_list") + "?status=reorder",
        ),
        (
            "Consumable lots past their expiry date",
            consumables.lot_filter(ConsumableLot.objects.all(), "expired", today).count(),
            "danger",
            reverse("laboratory:consumable_list") + "?status=expired",
        ),
        (
            "Qualifications awaiting approval",
            Qualification.objects.filter(state="recorded").count(),
            "info",
            reverse("laboratory:qualification_list") + "?status=recorded",
        ),
        (
            "Training awaiting acknowledgement",
            TrainingRecord.objects.filter(state="recorded").count(),
            "info",
            reverse("laboratory:training_list") + "?status=recorded",
        ),
        (
            "Qualifications expiring within 30 days",
            Qualification.objects.filter(
                state="approved",
                valid_from__lte=today,
                valid_until__gte=today,
                valid_until__lte=soon,
            ).count(),
            "warning",
            reverse("laboratory:qualification_list") + "?status=expiring",
        ),
        # Counted as laboratories, because these queues open the list of laboratories.
        (
            "Contract laboratories with an approval awaiting signature",
            ContractApproval.objects.filter(state="recorded")
            .values("laboratory")
            .distinct()
            .count(),
            "info",
            reverse("laboratory:contract_laboratory_list") + "?status=waiting",
        ),
        (
            "Contract laboratories with an approval expiring within 30 days",
            ContractApproval.objects.filter(
                state="approved",
                valid_from__lte=today,
                valid_until__gte=today,
                valid_until__lte=soon,
            )
            .values("laboratory")
            .distinct()
            .count(),
            "warning",
            reverse("laboratory:contract_laboratory_list") + "?status=expiring",
        ),
    ]
    return render(
        request,
        "ops/overview.html",
        {
            "page_title": "Laboratory operations",
            "tabs": section_tabs(request),
            "intro": "Equipment fitness, reagent and standard provenance, analyst qualification "
            "and contract laboratory approvals: the gates for laboratory work.",
            "queues": [
                {"label": label, "count": count, "tone": tone if count else "neutral", "href": href}
                for label, count, tone, href in queues
            ],
        },
    )


# --- Equipment -------------------------------------------------------------------------------

EQUIPMENT_STATUS = [
    ("ready", "Ready"),
    ("due_soon", "Calibration due soon"),
    ("overdue", "Calibration overdue"),
    ("unfit", "Not calibrated or qualified"),
    ("check_required", "Check required"),
    ("out_of_service", "Out of service"),
]


@login_required
def equipment_list(request):
    access(request.user)
    form, data = make_filter(request, EQUIPMENT_STATUS)
    queryset = equipment_queryset()
    if data.get("q"):
        q = data["q"]
        queryset = queryset.filter(
            Q(asset_id__icontains=q) | Q(description__icontains=q) | Q(category__icontains=q)
        )
    if data.get("status"):
        queryset = equipment_filter(queryset, data["status"])
    page, sort, descending = paginate(
        request,
        queryset,
        {
            "asset": ["asset_id"],
            "category": ["category", "asset_id"],
            "due": ["last_due"],
            "state": ["state", "asset_id"],
        },
        "asset",
    )
    rows = []
    for item in page:
        label, tone, _ = equipment_status(item)
        rows.append(
            [
                cell(
                    item.asset_id,
                    reverse("laboratory:equipment_detail", args=[item.pk]),
                    sub=item.description,
                    identifier=True,
                ),
                item.category,
                item.location,
                calendar_day(item.last_due),
                status(label, tone),
            ]
        )
    return list_page(
        request,
        title="Equipment",
        intro="Fitness from calibration, qualification, required checks and service state.",
        noun="equipment",
        columns=[
            ("Asset", "asset", False),
            ("Category", "category", False),
            ("Location", None, False),
            ("Calibration due", "due", False),
            ("Fitness", "state", False),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        new={"label": "equipment", "href": reverse("laboratory:equipment_new")}
        if can(request.user, *services.RECORDERS)
        else None,
        empty_body="Register an instrument to track calibration, qualification and use.",
    )


@login_required
def equipment_new(request):
    require_role(request.user, *services.RECORDERS)
    form = EquipmentForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        item, _ = run_form(
            request,
            form,
            lambda: services.register_equipment(actor=request.user, **form.cleaned_data),
        )
        if item:
            messages.success(request, "Equipment registered.")
            return redirect("laboratory:equipment_detail", pk=item.pk)
    return form_page(
        request,
        form,
        title="New equipment",
        crumbs=crumbs(("Equipment", reverse("laboratory:equipment_list")), ("New equipment", None)),
        submit="Register equipment",
        cancel_url=reverse("laboratory:equipment_list"),
        intro="Registration does not make equipment fit for use; calibration and any "
        "required qualification must be independently accepted.",
    )


def _equipment_crumbs(item, current):
    return crumbs(
        ("Equipment", reverse("laboratory:equipment_list")),
        (item.asset_id, reverse("laboratory:equipment_detail", args=[item.pk])),
        (current, None),
    )


@login_required
def equipment_detail(request, pk):
    from .check_views import check_panels
    from .work_views import log_context

    access(request.user)
    item = get_object_or_404(equipment_queryset().select_related("status_changed_by"), pk=pk)
    label, tone, fitness = equipment_status(item)
    user = request.user
    current_check, check_actions, check_sections, check_records = check_panels(item, user)
    calibrations = list(item.calibrations.select_related("recorded_by"))
    qualifications = list(item.qualifications.select_related("recorded_by"))
    connections = list(item.connections.select_related("recorded_by", "ended_by"))
    connection = next((c for c in connections if c.ended_at is None), None)
    uses = list(item.uses.select_related("used_by")[:25])
    today = timezone.localdate()
    out_of_service = item.state != Equipment.State.IN_SERVICE
    calibration_rows = []
    for c in calibrations:
        offer = (
            c.state == Calibration.State.RECORDED
            and c.recorded_by_id != user.pk
            and can(user, "reviewer")
        )
        calibration_rows.append(
            [
                when(c.performed_at),
                calendar_day(c.due_date),
                status(c.get_outcome_display(), "success" if c.outcome == "pass" else "danger"),
                status(c.get_state_display(), "success" if c.state == "accepted" else "progress"),
                c.standard_ref,
                external_link(c.certificate_url, c.certificate_ref or c.certificate_url)
                if c.certificate_url
                else c.certificate_ref,
                person(c.recorded_by),
                cell("Accept", reverse("laboratory:calibration_accept", args=[c.pk]))
                if offer
                else "",
            ]
        )
    sections = [
        *check_sections,
        section(
            "Calibrations",
            [
                ("Performed", False),
                ("Due (inclusive)", False),
                ("Outcome", False),
                ("State", False),
                ("Standard", False),
                ("Certificate", False),
                ("Recorded by", False),
                ("Action", False),
            ],
            calibration_rows,
            "No calibration recorded. Equipment is not fit for use until a passing "
            "calibration is independently accepted.",
        ),
        section(
            "Qualification evidence",
            [
                ("Stage or use", False),
                ("State", False),
                ("Valid from", False),
                ("Valid until", False),
                ("Evidence", False),
            ],
            [
                [
                    cell(q.activity, reverse("laboratory:qualification_detail", args=[q.pk])),
                    status(*qualification_status(q, today)[:2]),
                    calendar_day(q.valid_from),
                    calendar_day(q.valid_until),
                    q.evidence_ref,
                ]
                for q in qualifications
            ],
            "No qualification evidence recorded."
            if item.requires_qualification
            else "Qualification is not required for this equipment.",
        ),
    ]
    sections.append(
        section(
            "Data connections",
            [
                ("Output format", False),
                ("Serial settings", False),
                ("Serial number", False),
                ("Verification record", False),
                ("Recorded", False),
                ("Ended", False),
            ],
            [
                [
                    c.format.label,
                    c.settings_text,
                    c.serial_number or "Not reported by this format",
                    c.verification_ref,
                    f"{when(c.recorded_at)} · {person(c.recorded_by)}",
                    f"{when(c.ended_at)} · {person(c.ended_by)}"
                    if c.ended_at
                    else status("Current", "success"),
                ]
                for c in connections
            ],
            "No data connection. Values read from this instrument are typed.",
            note="Results can take readings from this instrument through its current data "
            "connection, in Chrome or Edge on the analyst's computer. Each reading keeps what "
            "the device sent.",
        )
    )
    if out_of_service:
        impacted = list(affected_uses(item).select_related("used_by"))
        impacted_work = work_labels([(u.context_type, u.context_id) for u in impacted])
        sections.append(
            section(
                "Uses to assess after failure",
                impact_columns(),
                [impact_row(u, impacted_work) for u in impacted],
                "No recorded uses to assess.",
                note="Uses since the last passing check or accepted passing calibration before "
                "a failure. The return-to-service signature records this assessment.",
            )
        )
    recent_work = work_labels([(u.context_type, u.context_id) for u in uses])
    sections.append(
        section(
            "Recent uses",
            [
                ("Used", False),
                ("Work", False),
                ("Activity", False),
                ("Test", False),
                ("By", False),
            ],
            [
                [
                    when(u.used_at),
                    work_cell(u, recent_work),
                    u.activity,
                    u.test_code,
                    person(u.used_by),
                ]
                for u in uses
            ],
            "No use recorded.",
        )
    )
    checks_to_assess = check_status.failed_checks(item) if out_of_service else []
    own_failure = any(who == user.pk for _, _, who in checks_to_assess)
    actions = [
        *check_actions,
        action(
            "Record maintenance or repair", reverse("laboratory:equipment_work_new", args=[item.pk])
        )
        if can(user, *services.RECORDERS)
        else None,
        action("Edit identity", reverse("laboratory:equipment_identity", args=[item.pk]), more=True)
        if can(user, "quality")
        else None,
        action("Record calibration", reverse("laboratory:calibration_new", args=[item.pk]), True)
        if can(user, *services.RECORDERS)
        else None,
        action(
            "Take out of service",
            reverse("laboratory:equipment_out_of_service", args=[item.pk]),
            danger=True,
            more=True,
        )
        if not out_of_service and can(user, "analyst", "reviewer", "quality")
        else None,
        (
            # The person who removed it from service cannot return it (equipment_return).
            refused(RETURN_BY_REMOVER)
            if item.status_changed_by_id == user.pk
            else refused("You cannot assess your own failed instrument check.")
            if own_failure
            else action("Return to service", reverse("laboratory:equipment_return", args=[item.pk]))
        )
        if out_of_service and can(user, "quality")
        else None,
        action(
            "Record qualification",
            reverse("laboratory:equipment_qualification_new", args=[item.pk]),
        )
        if can(user, "analyst", "reviewer", "quality")
        else None,
        action(
            "Set data connection",
            reverse("laboratory:equipment_connection_new", args=[item.pk]),
            more=True,
        )
        if can(user, "quality")
        else None,
        action(
            "End data connection",
            reverse("laboratory:equipment_connection_end", args=[item.pk]),
            danger=True,
            more=True,
        )
        if connection is not None and can(user, "quality")
        else None,
        # The impact of a failure on work already done is assessed in its own record.
        action(
            "Assess impact",
            reverse("impact:new") + f"?equipment={item.pk}",
            more=True,
        )
        if can(user, "quality")
        else None,
        label_action("equipment", item.pk),
    ]
    check_notice = None
    if current_check and current_check.due_on <= today:
        check_notice = {
            "tone": "warning" if current_check.blocks_use else "info",
            "label": "Instrument check due",
            "text": "A passing check is required before use."
            if current_check.blocks_use
            else "The approved version allows use without this check.",
        }
    if item.pending_work:
        instruction = work_refusal(item.pending_work)
        if current_check and current_check.blocks_use and current_check.due_on <= today:
            instruction += " The scheduled instrument check is also due and required before use."
        check_notice = {
            "tone": "warning",
            "label": f"Check after {item.pending_work}",
            "text": instruction,
        }
    return record_page(
        request,
        identifier=item.asset_id,
        title=item.description,
        template="ops/equipment.html",
        extra=log_context(request, item),
        crumbs=crumbs(("Equipment", reverse("laboratory:equipment_list")), (item.asset_id, None)),
        state=status(label, tone),
        facts=[
            # The due date of the latest counted calibration, in the fitness pill's tone.
            (
                "Calibration due",
                critical(label, tone, calendar_day(item.last_due))
                if fitness in ("overdue", "due_soon")
                else calendar_day(item.last_due),
            ),
            (
                "Next instrument check",
                calendar_day(current_check.due_on) if current_check else "No approved check",
            ),
            ("Category", item.category),
            ("Location", item.location),
            ("Manufacturer", item.manufacturer),
            ("Model", item.model),
            ("Serial number", item.serial_number),
            ("Device serial number", connection.serial_number if connection else ""),
            *([("Before use", instruction)] if item.pending_work and out_of_service else []),
            ("Qualification required", "Yes" if item.requires_qualification else "No"),
            (
                "Data connection",
                f"{connection.format.label} · {connection.settings_text}" if connection else "None",
            ),
            ("Service state", status(item.get_state_display(), _tone(not out_of_service))),
            ("Last status change", when(item.status_changed_at)),
            ("Changed by", person(item.status_changed_by)),
            ("Revision", item.revision),
        ],
        actions=actions,
        sections=sections,
        related=[item, *calibrations, *qualifications, *check_records],
        notice={
            "tone": "danger",
            "label": "Out of service",
            "text": "This equipment cannot be used. Returning it requires an independently "
            "accepted passing calibration and a signed impact assessment.",
        }
        if out_of_service
        else check_notice,
    )


def qualification_status(q, today):
    """(label, tone, key). Approved is effective only inside valid_from..valid_until."""
    if q.state == Qualification.State.APPROVED:
        if q.valid_from > today:
            return f"Approved, starts {display_day(q.valid_from)}", "info", "scheduled"
        if q.valid_until < today:
            return "Expired", "danger", "expired"
        # Still effective (key "approved", as the filter "Approved and effective" finds it), and
        # found by "Expiring within 30 days": the label reagents and suppliers use.
        if (q.valid_until - today).days <= DUE_SOON_DAYS:
            return "Expiring soon", "warning", "approved"
        return "Approved", "success", "approved"
    tone = {"recorded": "progress", "revoked": "danger"}[q.state]
    return q.get_state_display(), tone, q.state


@login_required
def equipment_out_of_service(request, pk):
    require_role(request.user, "analyst", "reviewer", "quality")
    item = get_object_or_404(Equipment, pk=pk)
    form = ReasonForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        done, _ = run_form(
            request,
            form,
            lambda: services.take_out_of_service(
                actor=request.user, equipment=item, reason=form.cleaned_data["reason"]
            ),
        )
        if done:
            messages.success(request, "Equipment removed from service.")
            return redirect("laboratory:equipment_detail", pk=item.pk)
    return form_page(
        request,
        form,
        title=f"Take {item.asset_id} out of service",
        crumbs=_equipment_crumbs(item, "Take out of service"),
        submit="Take out of service",
        cancel_url=reverse("laboratory:equipment_detail", args=[item.pk]),
        intro="Use only when the equipment is unfit. Returning it needs a signed approval.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def equipment_connection_new(request, pk):
    """Record how readings are taken from the instrument; replaces its current connection."""
    require_role(request.user, "quality")
    item = get_object_or_404(Equipment, pk=pk)
    current = item.connections.filter(ended_at__isnull=True).first()
    initial = {"replacing": current.pk if current else None}
    if current:
        initial.update(
            {
                field: getattr(current, field)
                for field in DeviceConnectionForm.Meta.fields
                if field != "verification_ref"
            }
        )
    else:
        fmt = next(iter(device_formats.FORMATS.values()))
        initial.update(
            device_format=fmt.code,
            baud_rate=fmt.baud_rate,
            data_bits=fmt.data_bits,
            parity=fmt.parity,
            stop_bits=fmt.stop_bits,
            flow_control=fmt.flow_control,
        )
    form = DeviceConnectionForm(request.POST or None, initial=initial)
    if request.method == "POST" and form.is_valid():
        values = {k: v for k, v in form.cleaned_data.items() if k not in ("reason", "replacing")}
        done, _ = run_form(
            request,
            form,
            lambda: services.set_connection(
                actor=request.user,
                equipment=item,
                reason=form.cleaned_data["reason"],
                replacing=form.cleaned_data["replacing"],
                **values,
            ),
        )
        if done:
            messages.success(request, "Data connection set.")
            return redirect("laboratory:equipment_detail", pk=item.pk)
    return form_page(
        request,
        form,
        title=f"Set the data connection of {item.asset_id}",
        crumbs=_equipment_crumbs(item, "Set data connection"),
        submit="Set data connection",
        cancel_url=reverse("laboratory:equipment_detail", args=[item.pk]),
        intro=(
            f"This replaces the current connection ({current.format.label}, recorded "
            f"{when(current.recorded_at)}), which stays in the record with the readings taken "
            "through it. "
            if current
            else ""
        )
        + "Readings are taken in Chrome or Edge on the analyst's computer, through the serial "
        "port (USB or RS-232) the instrument is on. Check that readings arrive unchanged before "
        "results rely on them, and name where that check is recorded.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def equipment_connection_end(request, pk):
    """End the current data connection: values from the instrument are then typed."""
    require_role(request.user, "quality")
    item = get_object_or_404(Equipment, pk=pk)
    current = item.connections.filter(ended_at__isnull=True).first()
    back = reverse("laboratory:equipment_detail", args=[item.pk])
    if current is None:
        messages.warning(request, "This equipment has no data connection.")
        return redirect(back)
    form = EndConnectionForm(request.POST or None, initial={"connection": current.pk})
    if request.method == "POST" and form.is_valid():
        done, _ = run_form(
            request,
            form,
            lambda: services.end_connection(
                actor=request.user,
                equipment=item,
                reason=form.cleaned_data["reason"],
                connection_id=form.cleaned_data["connection"],
            ),
        )
        if done:
            messages.success(request, "Data connection ended.")
            return redirect(back)
    return form_page(
        request,
        form,
        title=f"End the data connection of {item.asset_id}",
        crumbs=_equipment_crumbs(item, "End data connection"),
        submit="End data connection",
        cancel_url=back,
        intro=f"{current.format.label}, {current.settings_text}, recorded "
        f"{when(current.recorded_at)}. No further reading is taken or recorded through it; "
        "readings taken already stay with their tests.",
    )


RETURN_BY_REMOVER = "The person who removed equipment from service cannot return it."


@login_required
def equipment_return(request, pk):
    require_role(request.user, "quality")
    item = get_object_or_404(equipment_queryset(), pk=pk)
    label, tone, _ = equipment_status(item)
    denial = ""
    if item.status_changed_by_id == request.user.pk:
        denial = RETURN_BY_REMOVER
    elif item.state != Equipment.State.OUT_OF_SERVICE:
        denial = "Equipment is already in service."
    checks = check_status.failed_checks(item)
    if not denial and any(who == request.user.pk for _, _, who in checks):
        denial = "You cannot assess your own failed instrument check."
    uses, failures = scope = services.impact_scope(item)
    shown = list(ResourceUse.objects.filter(pk__in=uses[:IMPACT_SHOWN]).order_by("used_at", "pk"))
    resolved = work_labels([(u.context_type, u.context_id) for u in shown])
    affected = [
        (f"Affected use {number}", impact_summary(u, resolved))
        for number, u in enumerate(shown, start=1)
    ]
    if len(uses) > len(shown):
        affected.append(("More uses", f"{len(uses) - len(shown)} more, listed on the record"))
    form = ImpactSigningForm(
        request.POST or None,
        initial={
            "expected_revision": item.revision,
            "assessed": ImpactSigningForm.scope_token(scope),
            "assessed_checks": "|".join(name for name, _, _ in checks),
        },
    )
    return sign_page(
        request,
        form,
        title=f"Return {item.asset_id} to service",
        identifier=item.asset_id,
        meaning="approved",
        meaning_text="You approve returning this equipment to service after assessing the "
        "impact on results since the last passing check or accepted passing calibration.",
        button="Sign and approve",
        facts=[
            ("Description", item.description),
            ("Current state", status(label, tone)),
            (
                "Impact scope",
                f"{len(failures)} failed calibration(s) and {len(uses)} use(s) to assess",
            ),
            *((name, when(at)) for name, at, _ in checks),
            *affected,
        ],
        revision=item.revision,
        cancel_url=reverse("laboratory:equipment_detail", args=[item.pk]),
        run=lambda d: services.return_to_service(
            actor=request.user,
            pin=d["pin"],
            equipment=item,
            expected_revision=d["expected_revision"],
            impact_assessment=d["reason"],
            assessed=d["assessed"],
            assessed_checks=d["assessed_checks"],
        ),
        success="Equipment returned to service.",
        success_url=reverse("laboratory:equipment_detail", args=[item.pk]),
        denial=denial,
        crumbs=_equipment_crumbs(item, "Return to service"),
    )


# --- Calibration -----------------------------------------------------------------------------


CALIBRATION_STATUS = with_mine(
    [("recorded", "Awaiting acceptance"), ("accepted", "Accepted"), ("fail", "Failed")],
    "recorded",
    "Awaiting my acceptance",
)


def calibrations_to_accept(user, queryset=None):
    """The calibrations of ``queryset`` (all by default) awaiting acceptance that ``user`` may
    accept, annotated with ``waiting_since`` (a datetime: ``Calibration.recorded_at``).

    The rule of ``services.accept_calibration`` (permission ``reviewer``): the calibration is
    recorded and not accepted, and "You cannot accept a calibration you recorded"
    (``recorded_by``). None for an inactive account or one without the reviewer role."""
    queryset = Calibration.objects.all() if queryset is None else queryset
    if not may_sign(user, "reviewer"):
        return queryset.none()
    return (
        queryset.filter(state=Calibration.State.RECORDED)
        .exclude(recorded_by=user.pk)
        .annotate(waiting_since=F("recorded_at"))
    )


@login_required
def calibration_list(request):
    access(request.user)
    form, data = make_filter(request, CALIBRATION_STATUS)
    queryset = Calibration.objects.select_related("equipment", "recorded_by")
    if data.get("q"):
        queryset = queryset.filter(equipment__asset_id__icontains=data["q"])
    if data.get("status") == "fail":
        queryset = queryset.filter(outcome="fail")
    elif data.get("status") == "mine":
        queryset = calibrations_to_accept(request.user, queryset)
    elif data.get("status"):
        queryset = queryset.filter(state=data["status"])
    page, sort, descending = paginate(
        request,
        queryset,
        {
            "performed": ["performed_at"],
            "equipment": ["equipment__asset_id"],
            "due": ["due_date"],
        },
        "-performed",
    )
    rows = [
        [
            cell(
                c.equipment.asset_id,
                reverse("laboratory:equipment_detail", args=[c.equipment_id]),
                identifier=True,
            ),
            when(c.performed_at),
            calendar_day(c.due_date),
            status(c.get_outcome_display(), "success" if c.outcome == "pass" else "danger"),
            status(c.get_state_display(), "success" if c.state == "accepted" else "progress"),
            person(c.recorded_by),
            cell("Accept", reverse("laboratory:calibration_accept", args=[c.pk]))
            if c.state == "recorded"
            and c.recorded_by_id != request.user.pk
            and can(request.user, "reviewer")
            else "",
        ]
        for c in page
    ]
    return list_page(
        request,
        title="Calibrations",
        intro="Every recorded calibration. Passing records count only after independent "
        "acceptance; failures block use as soon as they are recorded.",
        noun="calibrations",
        columns=[
            ("Equipment", "equipment", False),
            ("Performed", "performed", False),
            ("Due (inclusive)", "due", False),
            ("Outcome", None, False),
            ("State", None, False),
            ("Recorded by", None, False),
            ("Action", None, False),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        empty_body="Record a calibration from an equipment page.",
    )


@login_required
def calibration_new(request, pk):
    require_role(request.user, *services.RECORDERS)
    item = get_object_or_404(Equipment, pk=pk)
    form = CalibrationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        done, _ = run_form(
            request,
            form,
            lambda: services.record_calibration(
                actor=request.user, equipment=item, **form.cleaned_data
            ),
        )
        if done:
            if done.outcome == "fail":
                messages.warning(
                    request,
                    "Failed calibration recorded; equipment is out of service pending "
                    "impact assessment.",
                )
            else:
                messages.success(request, "Calibration recorded; independent acceptance needed.")
            return redirect("laboratory:equipment_detail", pk=item.pk)
    return form_page(
        request,
        form,
        title=f"Record calibration · {item.asset_id}",
        crumbs=_equipment_crumbs(item, "Record calibration"),
        submit="Record calibration",
        cancel_url=reverse("laboratory:equipment_detail", args=[item.pk]),
        intro="A failed calibration removes the equipment from service immediately.",
    )


@login_required
def calibration_accept(request, pk):
    require_role(request.user, "reviewer")
    cal = get_object_or_404(Calibration.objects.select_related("equipment"), pk=pk)
    denial = ""
    if cal.recorded_by_id == request.user.pk:
        denial = "You recorded this calibration, so you cannot accept it."
    elif cal.state != Calibration.State.RECORDED:
        denial = "This calibration has already been accepted."
    form = SigningForm(request.POST or None, initial={"expected_revision": cal.revision})
    return sign_page(
        request,
        form,
        title=f"Accept calibration · {cal.equipment.asset_id}",
        identifier=f"{cal.equipment.asset_id} calibration {cal.pk}",
        meaning="reviewed",
        meaning_text="You reviewed the calibration evidence and accept the outcome shown.",
        button="Sign and review",
        facts=[
            ("Performed", when(cal.performed_at)),
            ("Due (inclusive)", day(cal.due_date)),
            ("Outcome", status(cal.get_outcome_display(), _tone(cal.outcome == "pass"))),
            ("Reference standard", cal.standard_ref),
            ("Tolerance note", cal.tolerance_note),
            ("Recorded by", person(cal.recorded_by)),
        ],
        revision=cal.revision,
        cancel_url=reverse("laboratory:equipment_detail", args=[cal.equipment_id]),
        run=lambda d: services.accept_calibration(
            actor=request.user,
            pin=d["pin"],
            calibration=cal,
            expected_revision=d["expected_revision"],
            reason=d["reason"],
        ),
        success="Calibration accepted.",
        success_url=reverse("laboratory:equipment_detail", args=[cal.equipment_id]),
        denial=denial,
        crumbs=_equipment_crumbs(cal.equipment, "Accept calibration"),
    )


# --- Qualifications --------------------------------------------------------------------------

QUALIFICATION_STATUS = with_mine(
    [
        ("recorded", "Awaiting approval"),
        ("scheduled", "Approved, starts later"),
        ("approved", "Approved and effective"),
        ("expiring", "Expiring within 30 days"),
        ("expired", "Expired"),
        ("revoked", "Revoked"),
    ],
    "recorded",
    "Awaiting my approval, staff and equipment",
)


def qualifications_to_approve(user, queryset=None):
    """The qualifications of ``queryset`` (all by default) awaiting approval that ``user`` may
    approve, annotated with ``waiting_since`` (a datetime: ``Qualification.recorded_at``).

    The person rules of ``services.approve_qualification`` (permission ``quality``): the
    qualification is recorded and not approved, ``user`` is neither its recorder
    (``recorded_by``) nor the qualified person (``user``; empty for an instrument's), and did not
    record a training record it relies on (``training``; ``TRAINING_RECORDER_APPROVES``). Holding
    several roles never lifts them. An expired qualification, or one whose training the service
    refuses, refuses everyone and still counts. None for an inactive account or one without the
    quality role."""
    queryset = Qualification.objects.all() if queryset is None else queryset
    if not may_sign(user, "quality"):
        return queryset.none()
    relied_on = DataContains(
        OuterRef("training"), Func(F("pk"), function="to_jsonb", output_field=JSONField())
    )
    return (
        queryset.filter(state=Qualification.State.RECORDED)
        .exclude(recorded_by=user.pk)
        .exclude(user=user.pk)
        .exclude(Exists(TrainingRecord.objects.filter(relied_on, recorded_by=user.pk)))
        .annotate(waiting_since=F("recorded_at"))
    )


def qualified_for(q):
    """What a qualification is for, in words: an instrument's is always for its use."""
    return q.get_work_display() if q.user_id else "Intended use"


# The Person filter of the Training and Qualifications lists: the reader's own records.
MINE = [("me", "Mine")]


def filter_qualifications(data, user, today, soon):
    """The qualification list's rows for its filters (``data``: the form's cleaned data): the
    queryset the list pages and the dashboards count."""
    queryset = Qualification.objects.select_related("user", "equipment")
    if data.get("person") == "me":
        queryset = queryset.filter(user=user)
    if data.get("work"):
        queryset = queryset.filter(work=data["work"])
    if data.get("q"):
        q = data["q"]
        queryset = queryset.filter(
            Q(activity__icontains=q)
            | Q(user__username__icontains=q)
            | Q(equipment__asset_id__icontains=q)
        )
    match data.get("status"):
        case "recorded" | "revoked" as state:
            queryset = queryset.filter(state=state)
        case "mine":
            queryset = qualifications_to_approve(user, queryset)
        case "scheduled":
            queryset = queryset.filter(state="approved", valid_from__gt=today)
        case "approved":
            queryset = queryset.filter(
                state="approved", valid_from__lte=today, valid_until__gte=today
            )
        case "expiring":
            queryset = queryset.filter(
                state="approved",
                valid_from__lte=today,
                valid_until__gte=today,
                valid_until__lte=soon,
            )
        case "expired":
            queryset = queryset.filter(state="approved", valid_until__lt=today)
    return queryset


@login_required
def qualification_list(request):
    access(request.user)
    today, soon = _soon()
    form, data = make_filter(
        request,
        QUALIFICATION_STATUS,
        extra={
            "work": ("Qualified for", Qualification.Work.choices),
            "person": ("Person", MINE),
        },
    )
    queryset = filter_qualifications(data, request.user, today, soon)
    page, sort, descending = paginate(
        request,
        queryset,
        {"recorded": ["recorded_at"], "until": ["valid_until"], "activity": ["activity"]},
        "-recorded",
    )
    rows = []
    for q in page:
        label, tone, _ = qualification_status(q, today)
        rows.append(
            [
                cell(
                    q.activity,
                    reverse("laboratory:qualification_detail", args=[q.pk]),
                ),
                str(q.subject),
                "Person" if q.user_id else "Equipment",
                qualified_for(q),
                calendar_day(q.valid_from),
                calendar_day(q.valid_until),
                status(label, tone),
            ]
        )
    return list_page(
        request,
        title="Qualifications",
        intro="Approved qualification evidence by activity or method, for performing the "
        "work, reviewing its results, or the release decisions and certificates a rule set "
        "reserves. Group membership alone never qualifies anyone.",
        noun="qualifications",
        columns=[
            ("Activity", "activity", False),
            ("Subject", None, False),
            ("Type", None, False),
            ("Qualified for", None, False),
            ("Valid from", None, False),
            ("Valid until (inclusive)", "until", False),
            ("State", None, False),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        new={"label": "qualification", "href": reverse("laboratory:qualification_new")}
        if can(request.user, "analyst", "reviewer", "quality")
        else None,
        empty_body="Record controlled training evidence for an analyst and activity.",
    )


@login_required
def qualification_new(request, equipment_pk=None):
    require_role(request.user, "analyst", "reviewer", "quality")
    item = get_object_or_404(Equipment, pk=equipment_pk) if equipment_pk else None
    initial = {}
    if item is None and request.method == "GET" and request.GET.get("training", "").isdigit():
        # Opened from a training record: the person, the activity and that record.
        source = TrainingRecord.objects.filter(pk=request.GET["training"]).first()
        if source is not None and source.supports_qualification:
            initial = {"user": source.trainee, "activity": source.activity, "training": [source]}
    form = QualificationForm(request.POST or None, equipment=item, initial=initial)
    if request.method == "POST" and form.is_valid():
        values = dict(form.cleaned_data)
        done, _ = run_form(
            request,
            form,
            lambda: services.record_qualification(actor=request.user, equipment=item, **values),
        )
        if done:
            messages.success(request, "Qualification recorded; independent approval needed.")
            return redirect("laboratory:qualification_detail", pk=done.pk)
    base = [("Qualifications", reverse("laboratory:qualification_list"))]
    return form_page(
        request,
        form,
        title=f"Record qualification · {item.asset_id}" if item else "New qualification",
        crumbs=crumbs(*(base if not item else []), ("Record qualification", None))
        if not item
        else _equipment_crumbs(item, "Record qualification"),
        submit="Record qualification",
        cancel_url=reverse("laboratory:equipment_detail", args=[item.pk])
        if item
        else reverse("laboratory:qualification_list"),
        intro="Recording evidence does not qualify anyone. A different quality signer approves "
        "it; the person concerned can neither record nor approve their own.",
    )


@login_required
def qualification_detail(request, pk):
    access(request.user)
    q = get_object_or_404(Qualification.objects.select_related("user", "equipment"), pk=pk)
    today = timezone.localdate()
    state_label, state_tone, _ = qualification_status(q, today)
    user = request.user
    eligible_actor = user.pk not in (q.recorded_by_id, q.user_id) and not training_recorded_by(
        q, user
    )
    actions = [
        action("Approve", reverse("laboratory:qualification_approve", args=[q.pk]), True)
        if q.state == "recorded" and eligible_actor and can(user, "quality")
        else None,
        action(
            "Revoke",
            reverse("laboratory:qualification_revoke", args=[q.pk]),
            danger=True,
            more=True,
        )
        if q.state == "approved" and q.user_id != user.pk and can(user, "quality")
        else None,
    ]
    return record_page(
        request,
        identifier=f"QUAL-{q.pk}",
        title=q.activity,
        crumbs=crumbs(
            ("Qualifications", reverse("laboratory:qualification_list")), (f"QUAL-{q.pk}", None)
        ),
        state=status(state_label, state_tone),
        facts=[
            ("Subject", str(q.subject)),
            ("Type", "Person" if q.user_id else "Equipment"),
            ("Qualified for", qualified_for(q)),
            ("Valid from", calendar_day(q.valid_from)),
            ("Valid until (inclusive)", calendar_day(q.valid_until)),
            ("Evidence reference", q.evidence_ref),
            ("Evidence link", external_link(q.evidence_url)),
            ("Scope", q.scope_note),
            ("Recorded by", person(q.recorded_by)),
            ("Revision", q.revision),
        ],
        actions=actions,
        sections=[training_section(q)]
        + ([decisions_section(q)] if q.work in AUTHORIZING_WORK else [])
        if q.user_id
        else [],
        related=[q],
    )


AUTHORIZING_WORK = (Qualification.Work.RELEASE, Qualification.Work.CERTIFY)


def decisions_section(q):
    """The decisions signed in reliance on a qualification for authorizing them, as frozen
    with each signature: released lots, reassessments concluded suitable, certificate
    versions."""
    from quality.authority import relied_on

    return section(
        "Decisions relying on it",
        [("Decision", False), ("Record", False)],
        [
            [kind, cell(label, href, identifier=True, wrap=kind != "Release")]
            for kind, label, href in relied_on(q)
        ],
        "No decision has relied on this qualification yet.",
    )


def training_recorded_by(q, user):
    """Whether ``user`` recorded a training record the qualification relies on."""
    return TrainingRecord.objects.filter(pk__in=q.training or [], recorded_by=user).exists()


def training_section(q):
    """The training records a person's qualification relies on, as recorded with it."""
    records = TrainingRecord.objects.filter(pk__in=q.training or []).order_by("completed_on", "pk")
    return section(
        "Training relied on",
        [
            ("Training", False),
            ("Kind", False),
            ("Outcome", False),
            ("Completed on", False),
            ("Trainer or assessor", False, "low"),
        ],
        [
            [
                cell(
                    t.identifier,
                    reverse("laboratory:training_detail", args=[t.pk]),
                    sub=t.document_ref,
                    identifier=True,
                ),
                t.get_kind_display(),
                t.get_outcome_display(),
                calendar_day(t.completed_on),
                t.trainer,
            ]
            for t in records
        ],
        "This evidence cites no training record in the system; its evidence reference "
        "names the record relied on.",
    )


def _qualification_sign(request, pk, *, approve):
    require_role(request.user, "quality")
    q = get_object_or_404(Qualification.objects.select_related("user", "equipment"), pk=pk)
    denial = ""
    if approve and request.user.pk in (q.recorded_by_id, q.user_id):
        denial = "The recorder and the qualified person cannot approve this qualification."
    elif approve and training_recorded_by(q, request.user):
        denial = services.TRAINING_RECORDER_APPROVES
    elif not approve and q.user_id == request.user.pk:
        denial = "You cannot revoke your own qualification."
    elif q.state != ("recorded" if approve else "approved"):
        denial = f"This qualification is {q.get_state_display().lower()}."
    form = SigningForm(request.POST or None, initial={"expected_revision": q.revision})
    detail = reverse("laboratory:qualification_detail", args=[q.pk])
    service = services.approve_qualification if approve else services.revoke_qualification
    return sign_page(
        request,
        form,
        title=f"{'Approve' if approve else 'Revoke'} qualification",
        identifier=f"QUAL-{q.pk}",
        meaning="approved" if approve else "revoked",
        meaning_text=(
            "You approve this evidence as showing the subject is qualified for the activity "
            "between the stated dates."
            if approve
            else "You withdraw this qualification; work after the signature time is blocked."
        ),
        button="Sign and approve" if approve else "Sign and revoke",
        facts=[
            ("Subject", str(q.subject)),
            ("Activity", q.activity),
            ("Qualified for", qualified_for(q)),
            ("Valid", f"{day(q.valid_from)} to {day(q.valid_until)}"),
            ("Evidence", q.evidence_ref),
            (
                "Training relied on",
                ", ".join(f"TRN-{pk}" for pk in q.training) if q.training else "None cited",
            ),
        ],
        revision=q.revision,
        cancel_url=detail,
        run=lambda d: service(
            actor=request.user,
            pin=d["pin"],
            qualification=q,
            expected_revision=d["expected_revision"],
            reason=d["reason"],
        ),
        success="Qualification approved." if approve else "Qualification revoked.",
        success_url=detail,
        denial=denial,
        crumbs=crumbs(
            ("Qualifications", reverse("laboratory:qualification_list")),
            (f"QUAL-{q.pk}", detail),
            ("Approve" if approve else "Revoke", None),
        ),
    )


@login_required
def qualification_approve(request, pk):
    return _qualification_sign(request, pk, approve=True)


@login_required
def qualification_revoke(request, pk):
    return _qualification_sign(request, pk, approve=False)


# --- Training --------------------------------------------------------------------------------

TRAINING_STATUS = [
    ("recorded", "Awaiting acknowledgement"),
    ("acknowledged", "Acknowledged"),
]


def training_status(t):
    """(label, tone) of a training record's state."""
    if t.state == TrainingRecord.State.RECORDED:
        return t.get_state_display(), "progress"
    return t.get_state_display(), "success"


def training_outcome(t):
    """The outcome, as a warning when an assessment found the trainee not yet competent: no
    qualification can rely on that record."""
    if t.outcome == TrainingRecord.Outcome.NOT_YET_COMPETENT:
        return status(t.get_outcome_display(), "warning")
    return t.get_outcome_display()


def filter_training(data, user):
    """The training list's rows for its filters (``data``: the form's cleaned data): the
    queryset the list pages and the dashboards count."""
    queryset = TrainingRecord.objects.select_related("trainee")
    if data.get("person") == "me":
        queryset = queryset.filter(trainee=user)
    if data.get("q"):
        q = data["q"]
        queryset = queryset.filter(
            Q(activity__icontains=q)
            | Q(document_ref__icontains=q)
            | Q(trainer__icontains=q)
            | Q(trainee__username__icontains=q)
            | Q(trainee__first_name__icontains=q)
            | Q(trainee__last_name__icontains=q)
        )
    if data.get("status"):
        queryset = queryset.filter(state=data["status"])
    if data.get("kind"):
        queryset = queryset.filter(kind=data["kind"])
    if data.get("outcome"):
        queryset = queryset.filter(outcome=data["outcome"])
    return queryset


@login_required
def training_list(request):
    access(request.user)
    form, data = make_filter(
        request,
        TRAINING_STATUS,
        extra={
            "kind": ("Kind", TrainingRecord.Kind.choices),
            "outcome": ("Outcome", TrainingRecord.Outcome.choices),
            "person": ("Person", MINE),
        },
    )
    queryset = filter_training(data, request.user)
    page, sort, descending = paginate(
        request,
        queryset,
        {"completed": ["completed_on"], "activity": ["activity"]},
        "-completed",
    )
    rows = []
    for t in page:
        label, tone = training_status(t)
        rows.append(
            [
                cell(
                    t.identifier,
                    reverse("laboratory:training_detail", args=[t.pk]),
                    sub=t.document_ref,
                    identifier=True,
                ),
                person(t.trainee),
                t.activity,
                t.get_kind_display(),
                training_outcome(t),
                calendar_day(t.completed_on),
                status(label, tone),
            ]
        )
    return list_page(
        request,
        title="Training",
        intro="Training records of each person by method or activity. A record qualifies "
        "nobody: once the trainee acknowledges it, a qualification can rely on it.",
        noun="training records",
        columns=[
            ("Training", None, False),
            ("Trainee", None, False),
            ("Activity", "activity", False),
            ("Kind", None, False),
            ("Outcome", None, False),
            ("Completed on", "completed", False),
            ("State", None, False),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        more=("kind", "outcome"),
        new={"label": "training record", "href": reverse("laboratory:training_new")}
        if can(request.user, *ANY_SCIENTIFIC)
        else None,
        empty_body="Record a person's training in a method or activity.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def training_new(request):
    require_role(request.user, *ANY_SCIENTIFIC)
    form = TrainingForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        values = dict(form.cleaned_data)
        done, _ = run_form(
            request,
            form,
            lambda: services.record_training(actor=request.user, **values),
        )
        if done:
            messages.success(
                request, "Training recorded; the trainee acknowledges it with their signature."
            )
            return redirect("laboratory:training_detail", pk=done.pk)
    return form_page(
        request,
        form,
        title="New training record",
        crumbs=crumbs(("Training", reverse("laboratory:training_list")), ("Record training", None)),
        submit="Record training",
        cancel_url=reverse("laboratory:training_list"),
        intro="Record training someone else received. Recording it qualifies nobody: the "
        "trainee acknowledges it with their signature, and a qualification can then rely on it.",
    )


@login_required
def training_detail(request, pk):
    access(request.user)
    t = get_object_or_404(TrainingRecord.objects.select_related("trainee", "recorded_by"), pk=pk)
    user = request.user
    label, tone = training_status(t)
    actions = [
        action(
            "Record qualification",
            reverse("laboratory:qualification_new") + f"?training={t.pk}",
        )
        if t.supports_qualification and t.trainee_id != user.pk and can(user, *ANY_SCIENTIFIC)
        else None,
        action("Acknowledge", reverse("laboratory:training_acknowledge", args=[t.pk]), True)
        if t.state == TrainingRecord.State.RECORDED
        and t.trainee_id == user.pk
        and can(user, *ANY_SCIENTIFIC)
        else None,
    ]
    relying = (
        Qualification.objects.filter(training__contains=[t.pk])
        .select_related("user")
        .order_by("-recorded_at", "-pk")
    )
    today = timezone.localdate()
    return record_page(
        request,
        identifier=t.identifier,
        title=t.activity,
        crumbs=crumbs(("Training", reverse("laboratory:training_list")), (t.identifier, None)),
        state=status(label, tone),
        facts=[
            ("Trainee", person(t.trainee)),
            ("Activity", t.activity),
            ("Procedure or course", t.document_ref),
            ("Kind", t.get_kind_display()),
            ("Outcome", training_outcome(t)),
            ("Trainer or assessor", t.trainer),
            ("Completed on", calendar_day(t.completed_on)),
            ("Evidence reference", t.evidence_ref),
            ("Evidence link", external_link(t.evidence_url)),
            ("Note", t.note),
            ("Recorded by", person(t.recorded_by)),
            ("Acknowledged", when(t.acknowledged_at)),
        ],
        meta=[("Revision", t.revision)],
        actions=actions,
        sections=[
            section(
                "Qualifications relying on it",
                [
                    ("Qualification", False),
                    ("Qualified for", False),
                    ("Valid until (inclusive)", False),
                    ("State", False),
                ],
                [
                    [
                        cell(
                            f"QUAL-{q.pk}",
                            reverse("laboratory:qualification_detail", args=[q.pk]),
                            sub=q.activity,
                            identifier=True,
                        ),
                        qualified_for(q),
                        calendar_day(q.valid_until),
                        status(*qualification_status(q, today)[:2]),
                    ]
                    for q in relying
                ],
                "No qualification relies on this training record yet.",
            )
        ],
        related=[t],
    )


@login_required
@require_http_methods(["GET", "POST"])
def training_acknowledge(request, pk):
    require_role(request.user, *ANY_SCIENTIFIC)
    t = get_object_or_404(TrainingRecord.objects.select_related("trainee", "recorded_by"), pk=pk)
    denial = ""
    if t.trainee_id != request.user.pk:
        denial = "Only the trainee can acknowledge this training record."
    elif t.state != TrainingRecord.State.RECORDED:
        denial = "This training record is already acknowledged."
    form = SigningForm(request.POST or None, initial={"expected_revision": t.revision})
    detail = reverse("laboratory:training_detail", args=[t.pk])
    return sign_page(
        request,
        form,
        title="Acknowledge training",
        identifier=t.identifier,
        meaning="acknowledged",
        meaning_text="You confirm that you received this training and that the record of it "
        "is right.",
        button="Sign and acknowledge",
        facts=[
            ("Activity", t.activity),
            ("Procedure or course", t.document_ref),
            ("Kind", t.get_kind_display()),
            ("Outcome", t.get_outcome_display()),
            ("Trainer or assessor", t.trainer),
            ("Completed on", day(t.completed_on)),
            ("Recorded by", person(t.recorded_by)),
        ],
        revision=t.revision,
        cancel_url=detail,
        run=lambda d: services.acknowledge_training(
            actor=request.user,
            pin=d["pin"],
            training=t,
            expected_revision=d["expected_revision"],
            reason=d["reason"],
        ),
        success="Training acknowledged.",
        success_url=detail,
        denial=denial,
        crumbs=crumbs(
            ("Training", reverse("laboratory:training_list")),
            (t.identifier, detail),
            ("Acknowledge", None),
        ),
    )


# --- Reagents and standards ------------------------------------------------------------------

REAGENT_STATUS = [
    ("received", "Awaiting release"),
    ("mine", "Awaiting my release"),
    ("released", "Released for use"),
    ("expiring", "Expiring within 30 days"),
    ("expired", "Released but expired"),
    ("expired_stock", "Past last day of use, stock left"),
    ("used_up", "Used up"),
    ("rejected", "Rejected"),
    ("low_stock", "Low in stock (at or below its reminder level)"),
    ("requalification", "Requalification awaiting approval"),
    ("growth", "Culture medium awaiting a passing growth-promotion check"),
    ("in_use_failed", "Culture medium that failed a check of it in use"),
]


def reagents_to_release(user, queryset=None):
    """The reagent and standard lots of ``queryset`` (all by default) awaiting release that
    ``user`` may release, annotated with ``waiting_since`` (a datetime: ``ReagentLot.recorded_at``).

    The rule of ``services.release_reagent`` (permission ``reviewer``) and
    ``services.release_refusal``: the lot is received and not released, and ``user`` did not
    record it (``recorded_by``), record its opening (``opened_by``), attach one of its certificate
    files (``ReagentCertificate.uploaded_by``), record one of its standardizations
    (``Standardization.recorded_by``) or one of its growth-promotion checks
    (``GrowthPromotionCheck.recorded_by``), or set one of those checks aside
    (``GrowthPromotionCheck.set_aside_by``). A lot that has expired or still lacks a passing
    growth-promotion check refuses everyone and still counts. None for an inactive account or
    one without the reviewer role."""
    queryset = ReagentLot.objects.all() if queryset is None else queryset
    if not may_sign(user, "reviewer"):
        return queryset.none()
    lot = OuterRef("pk")
    return (
        queryset.filter(state=ReagentLot.State.RECEIVED)
        .exclude(Q(recorded_by=user.pk) | Q(opened_by=user.pk))
        .exclude(Exists(ReagentCertificate.objects.filter(lot=lot, uploaded_by=user.pk)))
        .exclude(Exists(Standardization.objects.filter(lot=lot, recorded_by=user.pk)))
        .exclude(
            Exists(
                GrowthPromotionCheck.objects.filter(
                    Q(recorded_by=user.pk) | Q(set_aside_by=user.pk), lot=lot
                )
            )
        )
        .annotate(waiting_since=F("recorded_at"))
    )


def reagents_past_use_with_stock(today, queryset=None):
    """The lots of ``queryset`` (all by default) released, not used up and past their last day
    of use on ``today`` whose latest stock entry leaves more than zero, annotated by
    ``with_stock`` (``stock_left``, ``stock_unit``). A culture medium that also failed a check
    in use counts here too: it keeps that status on its row, but its stock is still past its
    last day. A lot whose stock was never counted has no stock recorded and is left out."""
    queryset = ReagentLot.objects.all() if queryset is None else queryset
    return with_stock(in_use(queryset).filter(last_use_on__lt=today)).filter(stock_left__gt=0)


@login_required
@require_http_methods(["GET"])
def reagent_list(request):
    access(request.user)
    today = timezone.localdate()
    form, data = make_filter(request, REAGENT_STATUS)
    queryset = ReagentLot.objects.all()
    if data.get("q"):
        q = data["q"]
        queryset = queryset.filter(
            Q(identifier__icontains=q) | Q(name__icontains=q) | Q(lot_number__icontains=q)
        )
    if data.get("status") == "mine":
        queryset = with_stock(reagents_to_release(request.user, queryset))
    elif data.get("status") == "expired_stock":
        queryset = reagents_past_use_with_stock(today, queryset)
    else:
        queryset = with_stock(reagent_filter(queryset, data.get("status"), today))
    queryset = queryset.annotate(failed_in_use=failed_in_use_exists())
    page, sort, descending = paginate(
        request,
        queryset,
        {"identifier": ["identifier"], "name": ["name"], "expiry": ["last_use_on"]},
        "identifier",
    )
    rows = []
    for lot in page:
        label, tone = reagent_status(lot, today)
        rows.append(
            [
                cell(
                    lot.identifier,
                    reverse("laboratory:reagent_detail", args=[lot.pk]),
                    sub=lot.name,
                    identifier=True,
                ),
                lot.get_kind_display(),
                lot.lot_number,
                calendar_day(lot.last_use_on),
                _stock_cell(lot, lot.stock_left, lot.stock_unit),
                status(label, tone),
            ]
        )
    return list_page(
        request,
        title="Reagents and standards",
        intro="Reagent, reference-standard and prepared-solution lots with provenance, "
        "independent release, opening and in-use periods, the last day of use and what is left "
        "in stock.",
        noun="lots",
        columns=[
            ("Identifier", "identifier", False),
            ("Kind", None, False),
            ("Supplier lot", None, False),
            ("Last day of use", "expiry", False),
            ("In stock", None, True),
            ("State", None, False),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        new={"label": "reagent lot", "href": reverse("laboratory:reagent_new")}
        if can(request.user, *services.RECORDERS)
        else None,
        empty_body="Record a received reagent or standard lot, or a prepared solution.",
        # Version 2: "Expiry (last day of use)" became "Last day of use".
        extra={
            "also_new": [
                {"label": "prepared solution", "href": reverse("laboratory:reagent_prepare")}
            ]
            if can(request.user, *services.RECORDERS)
            else [],
            "grid_version": 2,
        },
    )


def _from_item(request, purchased):
    """Initial values of a new lot started from a stock item (``?item=``): the item, and its
    kind and name; a stock item of the other form's kind starts nothing. The stock unit is left
    to the person, as a unit given without a quantity is refused."""
    pk = request.GET.get("item", "")
    item = (
        StockItem.objects.exclude(kind=StockItemKind.CONSUMABLE).filter(pk=pk).first()
        if pk.isdigit()
        else None
    )
    if item is None or (item.kind != ReagentLot.Kind.PREPARED) != purchased:
        return {}
    return {"item": item.pk, "name": item.name} | ({"kind": item.kind} if purchased else {})


@login_required
def reagent_new(request):
    require_role(request.user, *services.RECORDERS)
    form = ReagentForm(request.POST or None, initial=_from_item(request, purchased=True))
    if request.method == "POST" and form.is_valid():
        lot, _ = run_form(
            request,
            form,
            lambda: services.receive_reagent(actor=request.user, **form.cleaned_data),
        )
        if lot:
            messages.success(request, "Lot recorded; independent release needed before use.")
            return redirect("laboratory:reagent_detail", pk=lot.pk)
    return form_page(
        request,
        form,
        title="New reagent lot",
        crumbs=crumbs(
            ("Reagents and standards", reverse("laboratory:reagent_list")),
            ("New reagent lot", None),
        ),
        submit="Record lot",
        cancel_url=reverse("laboratory:reagent_list"),
        intro="A lot cannot be used until a different reviewer signs its release. A reagent or "
        "reference standard names its supplier from the register; with an in-use period it is "
        "used only once its opening is recorded. A culture medium is released only once a "
        "growth-promotion check of it passed. A solution prepared in the laboratory is "
        "recorded with New prepared solution.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def reagent_prepare(request):
    require_role(request.user, *services.RECORDERS)
    data = request.POST or None
    form = PreparationForm(
        data,
        initial={"received_on": timezone.localdate(), **_from_item(request, purchased=False)},
    )
    formset = ComponentFormSet(data, prefix="components")
    if request.method == "POST" and form.is_valid() and formset.is_valid():
        values = {k: v for k, v in form.cleaned_data.items() if k != "reason"}
        lot, _ = run_form(
            request,
            form,
            lambda: services.prepare_solution(
                actor=request.user,
                reason=form.cleaned_data["reason"],
                components=formset.components(),
                **values,
            ),
        )
        if lot:
            messages.success(
                request,
                f"Solution recorded, last day of use {display_day(lot.last_use_on)}; independent "
                "release needed before use.",
            )
            return redirect("laboratory:reagent_detail", pk=lot.pk)
    return render(
        request,
        "ops/preparation_form.html",
        {
            "page_title": "New prepared solution",
            "form": form,
            "formset": formset,
            "crumbs": crumbs(
                ("Reagents and standards", reverse("laboratory:reagent_list")),
                ("New prepared solution", None),
            ),
            "submit": "Record solution",
            "cancel_url": reverse("laboratory:reagent_list"),
            "intro": "List each lot used with the quantity taken. Every lot must be released and "
            "fit for use on the day of preparation. The solution's last day of use is the "
            "earliest of the lots' last days of use and the end of its own period; you can set "
            "an earlier day, never a later one. It cannot be used until a different reviewer "
            "signs its release; a culture medium, only once a growth-promotion check of this "
            "batch passed.",
        },
        status=422
        if request.method == "POST" and (form.errors or formset.total_error_count())
        else 200,
    )


@login_required
@require_http_methods(["GET"])
def reagent_detail(request, pk):
    access(request.user)
    lot = get_object_or_404(
        ReagentLot.objects.select_related(
            "registered_supplier", "recorded_by", "opened_by", "used_up_by", "item"
        ),
        pk=pk,
    )
    today = timezone.localdate()
    label, tone = reagent_status(lot, today)
    user = request.user
    lot_uses = list(lot.uses.select_related("used_by")[:25])
    lot_work = work_labels([(u.context_type, u.context_id) for u in lot_uses])
    files = list(lot.certificates.select_related("uploaded_by").defer("content"))
    live = lot.state != ReagentLot.State.REJECTED and lot.used_up_at is None
    openable = live and lot.purchased and lot.opened_on is None
    first_used = first_use(lot)
    assessments = _lot_assessments(lot)
    # A rejected lot that was used is assessed: the results it was used for wait for it. A
    # withdrawn assessment decides nothing.
    assessed = any(a.state != "withdrawn" for a in assessments)
    to_assess = lot.state == "rejected" and first_used is not None and not assessed
    components = list(lot.components.select_related("source"))
    made_from_it = list(
        lot.in_preparations.select_related("solution").order_by("-solution__received_on", "-pk")
    )
    standardizations = list(lot.standardizations.select_related("recorded_by"))
    standardization = standardization_at(lot) if lot.volumetric else None
    requalifications = (
        list(lot.requalifications.select_related("recorded_by", "approved_by", "withdrawn_by"))
        if lot.purchased
        else []
    )
    pending = next((r for r in requalifications if r.state == Requalification.State.PROPOSED), None)
    growth_checks = (
        list(
            lot.growth_checks.select_related(
                "recorded_by", "set_aside_by", "compared_with", "reference_medium"
            )
        )
        if lot.culture_medium
        else []
    )
    in_force = [c for c in growth_checks if c.in_force and not c.of_medium_in_use]
    awaiting_growth = lot.state == "received" and bool(growth_refusal(lot, in_force))
    trends, trend_alerts = _medium_trends(lot)
    growth_recordable = (
        lot.culture_medium and lot.state == "received" and can(user, *services.RECORDERS)
    )
    # A released medium in use, after storage or handling, until it is recorded used up.
    in_use_recordable = (
        lot.culture_medium
        and lot.state == "released"
        and lot.used_up_at is None
        and can(user, *services.RECORDERS)
    )
    to_set_aside = _check_to_set_aside(lot, growth_checks, user)
    # The latest stock entries, newest first; positions run from 1 without a gap, so the latest
    # one's is the number of entries.
    entries = list(
        lot.stock_entries.select_related("recorded_by", "component__solution").order_by(
            "-position"
        )[:STOCK_ROWS]
    )
    latest = entries[0] if entries else None
    # A requalification the lot no longer allows (its new day has passed, say) is withdrawn,
    # never offered for a signature that would be refused.
    pending_refusal = (
        services.requalification_refusal(lot, pending.new_last_use_on) if pending else ""
    )
    approvable = (
        pending is not None
        and not pending_refusal
        and can(user, "quality")
        and pending.recorded_by_id != user.pk
    )
    requalifiable = (
        pending is None
        and lot.purchased
        and lot.state == "released"
        and lot.used_up_at is None
        and can(user, *services.RECORDERS)
    )
    actions = [
        action("Release for use", reverse("laboratory:reagent_release", args=[lot.pk]), True)
        if lot.state == "received"
        and can(user, "reviewer")
        and not services.release_refusal(lot, user)
        and not awaiting_growth
        else None,
        # A culture medium awaiting release with no passing check in force: the check is its
        # next step.
        action(
            "Record growth-promotion check",
            reverse("laboratory:reagent_growth_check", args=[lot.pk]),
            primary=awaiting_growth,
        )
        if growth_recordable
        else None,
        # A periodic check: under More, so the lot's own next steps stay in view.
        action(
            "Record check of medium in use",
            reverse("laboratory:reagent_growth_check", args=[lot.pk]),
            more=True,
        )
        if in_use_recordable
        else None,
        action(
            f"Set aside check read {day(to_set_aside.read_on)}",
            reverse("laboratory:growth_check_set_aside", args=[to_set_aside.pk]),
            more=to_set_aside.passed,
        )
        if to_set_aside is not None
        else None,
        action(
            "Trend chart of media performance",
            reverse("trending:media_chart_new"),
            more=True,
        )
        if lot.culture_medium and growth_checks and can(user, "quality")
        else None,
        # A requalification awaiting approval is the lot's next step for whoever may sign it.
        action(
            "Approve requalification",
            reverse("laboratory:requalification_approve", args=[pending.pk]),
            True,
        )
        if approvable
        else None,
        # An expired lot's next step, where the laboratory's procedure allows it.
        action(
            "Record requalification",
            reverse("laboratory:reagent_requalify", args=[lot.pk]),
            primary=label == "Expired",
            more=label != "Expired",
        )
        if requalifiable
        else None,
        action(
            "Withdraw requalification",
            reverse("laboratory:requalification_withdraw", args=[pending.pk]),
            more=True,
        )
        if pending is not None
        and can(user, *services.RECORDERS)
        and (pending.recorded_by_id == user.pk or can(user, "quality"))
        else None,
        action(
            "Record standardization",
            reverse("laboratory:reagent_standardize", args=[lot.pk]),
            # A released solution's next step when it cannot be used before it.
            primary=lot.state == "released" and standardization is None,
        )
        if live and lot.volumetric and can(user, *services.RECORDERS)
        else None,
        action(
            "Record opening",
            reverse("laboratory:reagent_open", args=[lot.pk]),
            # The lot's next step once released, when it cannot be used before it.
            primary=lot.state == "released"
            and bool(lot.in_use_days)
            and label != "Expired"
            and not approvable,
        )
        if openable and can(user, *services.RECORDERS)
        else None,
        # Offered only while the lot is fit for use now: the service refuses a use otherwise.
        action("Record use", reverse("laboratory:reagent_stock_use", args=[lot.pk]))
        if live
        and latest is not None
        and lot.state == "released"
        and can(user, *ANY_SCIENTIFIC)
        and not reagent_eligibility(lot).reasons
        else None,
        # A periodic or corrective step: under More, so the lot's own next steps stay in view.
        action(
            "Record stock count",
            reverse("laboratory:reagent_stock_count", args=[lot.pk]),
            more=True,
        )
        if live and can(user, *ANY_SCIENTIFIC)
        else None,
        action(
            "Change stock reminder",
            reverse("laboratory:reagent_stock_reminder", args=[lot.pk]),
            more=True,
        )
        if live and latest is not None and can(user, *services.RECORDERS)
        else None,
        action(
            "Change stock item" if lot.item_id else "Set stock item",
            reverse("laboratory:reagent_stock_item", args=[lot.pk]),
            more=True,
        )
        if live and can(user, *services.RECORDERS)
        else None,
        action("Attach certificate", reverse("laboratory:reagent_certificate_new", args=[lot.pk]))
        if live and can(user, *services.RECORDERS)
        else None,
        action("Record used up", reverse("laboratory:reagent_used_up", args=[lot.pk]))
        if live and lot.state == "released" and can(user, *ANY_SCIENTIFIC)
        else None,
        # A lot that was used is rejected by quality with a signature.
        action("Reject lot", reverse("laboratory:reagent_reject", args=[lot.pk]), danger=True)
        if lot.state != "rejected"
        and can(user, *(ANY_SCIENTIFIC if first_used is None else ("quality",)))
        else None,
        action(
            "Assess impact",
            reverse("impact:new") + f"?reagent_lot={lot.pk}",
            primary=to_assess,
            more=not to_assess,
        )
        if can(user, "quality")
        else None,
        label_action("reagent", lot.pk),
    ]
    purity = (
        f"{lot.assigned_purity.normalize():f} {lot.purity_unit}"
        if lot.assigned_purity is not None
        else ""
    )
    last_use = last_day_text(lot, date_text=display_day)
    if lot.kind == ReagentLot.Kind.PREPARED:
        last_use = f"{last_use} ({_preparation_limit(lot, components)})"
    return record_page(
        request,
        identifier=lot.identifier,
        title=lot.name,
        crumbs=crumbs(
            ("Reagents and standards", reverse("laboratory:reagent_list")), (lot.identifier, None)
        ),
        state=status(label, tone),
        # A fact with no label does not apply to this kind of lot.
        facts=[
            fact
            for fact in [
                # Last day of use first, in the status tone while the lot is expired or expiring
                # soon.
                (
                    "Last day of use",
                    critical(label, tone, last_use)
                    if label in ("Expired", "Expiring soon")
                    else last_use,
                ),
                (
                    "Kind",
                    lot.get_kind_display()
                    + (", volumetric" if lot.volumetric else "")
                    + (", culture medium" if lot.culture_medium else ""),
                ),
                (
                    "Factor" if lot.volumetric else "",
                    f"{factor_text(standardization)}, standardized on "
                    f"{day(standardization.standardized_on)}"
                    if standardization
                    else "Not standardized",
                ),
                (
                    "Supplier" if lot.purchased else "",
                    cell(
                        lot.registered_supplier.name,
                        reverse("suppliers:detail", args=[lot.registered_supplier_id]),
                    )
                    if lot.registered_supplier_id
                    else lot.supplier,
                ),
                ("Supplier lot" if lot.purchased else "Batch number", lot.lot_number),
                ("Received" if lot.purchased else "Prepared", calendar_day(lot.received_on)),
                ("Expiry date" if lot.purchased else "", calendar_day(lot.expiry_date)),
                (
                    "" if lot.purchased else "Period from preparation",
                    f"{lot.period_days} days" if lot.period_days else "",
                ),
                ("Storage condition", lot.storage_condition),
                (
                    "In stock" if live else "",
                    _stock_cell(lot, latest.balance, latest.unit) if latest else "Not counted",
                ),
                (
                    "Stock reminder" if live and lot.stock_reminder is not None else "",
                    quantity_text(lot.stock_reminder, latest.unit if latest else ""),
                ),
                (
                    "Stock item" if lot.item_id else "",
                    cell(
                        lot.item.code,
                        reverse("laboratory:stock_item_detail", args=[lot.item_id]),
                        sub=lot.item.name,
                        identifier=True,
                    )
                    if lot.item_id
                    else "",
                ),
                (
                    "In-use period after opening" if lot.purchased else "",
                    f"{lot.in_use_days} days" if lot.in_use_days else "",
                ),
                ("Opened" if lot.purchased else "", _opening_text(lot)),
                (
                    "Used up",
                    f"{when(lot.used_up_at)} by {person(lot.used_up_by)}" if lot.used_up_at else "",
                ),
                ("Assigned purity", purity),
                ("Preparation", lot.preparation_note),
                (
                    "Certificate",
                    external_link(lot.certificate_url, lot.certificate_ref or None)
                    if lot.certificate_url
                    else lot.certificate_ref,
                ),
                ("Recorded by", person(lot.recorded_by)),
                ("Released", when(lot.released_at)),
                ("Revision", lot.revision),
            ]
            if fact[0]
        ],
        actions=actions,
        sections=[
            section(
                "Certificate files",
                [
                    ("File", False),
                    ("What it is", False),
                    ("Size", True, "low"),
                    ("SHA-256", False, "low"),
                    ("Attached", False, "low"),
                ],
                [
                    [
                        cell(
                            f.filename,
                            reverse("laboratory:reagent_certificate_download", args=[f.pk]),
                        ),
                        f.description,
                        size_text(f.size),
                        f.sha256,
                        f"{when(f.uploaded_at)} by {person(f.uploaded_by)}",
                    ]
                    for f in files
                ],
                "No certificate file is attached. The certificate reference above, if any, "
                "names the document kept elsewhere.",
            ),
            *(
                [
                    section(
                        "Lots used",
                        [
                            ("Lot", False),
                            ("Quantity taken", False),
                            ("Last day of use at preparation", False, "low"),
                            ("Factor at preparation", False, "low"),
                        ],
                        [
                            [
                                cell(
                                    c.source.identifier,
                                    reverse("laboratory:reagent_detail", args=[c.source_id]),
                                    sub=c.source.name,
                                    identifier=True,
                                ),
                                _quantity(c),
                                day(c.source_last_use_on) if c.source_last_use_on else "",
                                f"{c.source_factor.normalize():f}, standardized on "
                                f"{day(c.source_standardized_on)}"
                                if c.source_factor is not None
                                else "",
                            ]
                            for c in components
                        ],
                        "No lot is recorded for this solution.",
                    )
                ]
                if lot.kind == ReagentLot.Kind.PREPARED
                else []
            ),
            *(
                [
                    section(
                        "Standardizations",
                        [
                            ("Standardized on", False),
                            ("Factor", False),
                            ("How", False, "low"),
                            ("Recorded", False, "low"),
                        ],
                        [
                            [
                                day(st.standardized_on),
                                factor_text(st),
                                st.note,
                                f"{when(st.recorded_at)} by {person(st.recorded_by)}",
                            ]
                            for st in standardizations
                        ],
                        "No standardization is recorded: the solution is not used until one is.",
                    )
                ]
                if lot.volumetric
                else []
            ),
            *(_growth_sections(growth_checks) if lot.culture_medium else []),
            *([trends] if trends is not None else []),
            *(
                [
                    section(
                        "Requalifications",
                        [
                            ("Tested on", False),
                            ("New last day of use", False),
                            ("Procedure", False),
                            ("Status", False),
                            ("Decided", False, "medium"),
                            ("Recorded", False, "low"),
                            ("Evidence", False, "low"),
                        ],
                        [
                            [
                                day(r.tested_on),
                                day(r.new_last_use_on),
                                r.procedure,
                                status(*REQUALIFICATION_STATUS[r.state]),
                                _requalification_decision(r),
                                f"{when(r.recorded_at)} by {person(r.recorded_by)}",
                                r.evidence,
                            ]
                            for r in requalifications
                        ],
                        "No requalification is recorded. Where the laboratory's procedure "
                        "allows it, a released lot is requalified: a quality person signs a "
                        "later last day of use on the evidence another person records.",
                    )
                ]
                if lot.purchased
                else []
            ),
            *(
                [
                    section(
                        "Stock",
                        [
                            ("Recorded", False),
                            ("Entry", False),
                            ("Change", True),
                            ("Left", True),
                            ("Why", False),
                            ("As given", False, "low"),
                            ("By", False, "low"),
                        ],
                        [
                            [
                                when(entry.recorded_at),
                                _entry_cell(entry),
                                _signed(entry.change, entry.unit),
                                quantity_text(entry.balance, entry.unit),
                                entry.note,
                                f"{entry.entered_quantity.normalize():f} {entry.entered_unit}"
                                if entry.entered_unit
                                else "",
                                person(entry.recorded_by),
                            ]
                            for entry in entries
                        ],
                        STOCK_NOT_COUNTED,
                        note=f"The latest {STOCK_ROWS} of {latest.position} entries, newest first."
                        if latest and latest.position > STOCK_ROWS
                        else "",
                    ),
                ]
                if live or entries
                else []
            ),
            section(
                "Preparations from this lot",
                [
                    ("Identifier", False),
                    ("Quantity taken", False),
                    ("Prepared", False, "low"),
                    ("State", False),
                ],
                [
                    [
                        cell(
                            c.solution.identifier,
                            reverse("laboratory:reagent_detail", args=[c.solution_id]),
                            sub=c.solution.name,
                            identifier=True,
                        ),
                        _quantity(c),
                        calendar_day(c.solution.received_on),
                        c.solution.get_state_display(),
                    ]
                    for c in made_from_it
                ],
                "No prepared solution lists this lot among the lots used.",
            ),
            section(
                "Uses",
                [("Used", False), ("Work", False), ("Activity", False), ("By", False)],
                [
                    [when(u.used_at), work_cell(u, lot_work), u.activity, person(u.used_by)]
                    for u in lot_uses
                ],
                "No use recorded.",
            ),
            section(
                "Impact assessments",
                [("Assessment", False), ("Period of concern", False), ("Status", False)],
                [
                    [
                        cell(
                            a.label,
                            reverse("impact:detail", args=[a.pk]),
                            sub=a.title,
                            identifier=True,
                        ),
                        calendar_period(a.period_from, a.period_until),
                        status(*_assessment_status(a)),
                    ]
                    for a in assessments
                ],
                "No impact assessment names this lot as its cause.",
            ),
        ],
        related=[lot, *requalifications, *growth_checks],
        notice=_trend_notice(
            _requalification_notice(
                _reagent_notice(lot, label, today, first_used, assessed, in_force),
                lot,
                pending,
                pending_refusal,
            ),
            trend_alerts,
        ),
    )


def _medium_trends(lot):
    """(section or None, alerts) of a culture medium's trend charts (trending.notices)."""
    if not lot.culture_medium:
        return None, []
    from trending.notices import medium_trends

    return medium_trends(lot)


def _trend_notice(notice, alerts):
    """The lot's notice, with the out-of-trend alerts of its checks said after it."""
    if not alerts:
        return notice
    from trending.notices import medium_alerts_text

    text = medium_alerts_text(alerts)
    if notice is None:
        return {"tone": "warning", "label": "Out-of-trend alerts", "text": text}
    return {**notice, "text": f"{notice['text']} {text}"}


# Stock entries shown on a lot's page, newest first.
STOCK_ROWS = 50
STOCK_NOT_COUNTED = (
    "The stock of this lot is not counted. Record a stock count to start counting it: from then "
    "on, uses, preparations from it and counts change what is left."
)


def _stock_cell(lot, left, unit):
    """What is left of a lot in use whose stock is counted: in the warning tone once it is at or
    below its reminder level. Empty for a lot not counted, rejected or used up."""
    if left is None or lot.state == ReagentLot.State.REJECTED or lot.used_up_at is not None:
        return ""
    text = quantity_text(left, unit)
    if lot.stock_reminder is not None and left <= lot.stock_reminder:
        return critical("Low in stock", "warning", text)
    return text


def _signed(change, unit):
    """A change to a stock: "+500 mL", "−12.5 mL", "0 mL"."""
    sign = "+" if change > 0 else "−" if change < 0 else ""
    return f"{sign}{quantity_text(abs(change), unit)}"


def _entry_cell(entry):
    """The entry's kind; a quantity taken links the solution prepared with it."""
    if entry.component_id is None:
        return entry.get_kind_display()
    solution = entry.component.solution
    return cell(
        entry.get_kind_display(),
        reverse("laboratory:reagent_detail", args=[solution.pk]),
        sub=solution.identifier,
    )


REQUALIFICATION_STATUS = {
    Requalification.State.PROPOSED: ("Awaiting approval", "progress"),
    Requalification.State.APPROVED: ("Approved", "success"),
    Requalification.State.WITHDRAWN: ("Withdrawn", "neutral"),
}


GROWTH_CHECK_STATUS = {
    True: ("Passed", "success"),
    False: ("Failed", "danger"),
}


def _check_to_set_aside(lot, checks, user):
    """The check in force a quality person may set aside from the lot's page: a check for
    release while the lot awaits release, a check of the medium in use while it is released;
    the latest failed one they did not record, otherwise the latest one they did not record.
    None when there is none."""
    purpose = {
        "received": GrowthPromotionCheck.Purpose.RELEASE,
        "released": GrowthPromotionCheck.Purpose.IN_USE,
    }.get(lot.state)
    if purpose is None or not can(user, "quality"):
        return None
    theirs = [
        c for c in checks if c.in_force and c.purpose == purpose and c.recorded_by_id != user.pk
    ]
    return next((c for c in theirs if not c.passed), None) or next(iter(theirs), None)


def _check_status(check):
    if not check.in_force:
        return status("Set aside", "neutral")
    return status(*GROWTH_CHECK_STATUS[check.passed])


def _check_decision(check):
    if check.in_force:
        return ""
    return (
        f"Set aside {when(check.set_aside_at)} by {person(check.set_aside_by)}: "
        f"{check.set_aside_reason}"
    )


def _growth_sections(checks):
    """The lot's growth-promotion checks, then their results, newest check first."""
    return [
        section(
            "Growth-promotion checks",
            [
                ("Read on", False),
                ("For", False),
                ("Procedure", False, "medium"),
                ("Outcome", False),
                ("Approved lot compared with", False, "low"),
                ("Reference medium", False, "low"),
                ("Recorded", False, "low"),
                ("Set aside", False, "low"),
                ("Note", False, "low"),
            ],
            [
                [
                    day(c.read_on),
                    c.get_purpose_display(),
                    c.procedure,
                    _check_status(c),
                    cell(
                        c.compared_with.identifier,
                        reverse("laboratory:reagent_detail", args=[c.compared_with_id]),
                        sub=c.compared_with.name,
                        identifier=True,
                    )
                    if c.compared_with_id
                    else "",
                    cell(
                        c.reference_medium.identifier,
                        reverse("laboratory:reagent_detail", args=[c.reference_medium_id]),
                        sub=c.reference_medium.name,
                        identifier=True,
                    )
                    if c.reference_medium_id
                    else "",
                    f"{when(c.recorded_at)} by {person(c.recorded_by)}",
                    _check_decision(c),
                    c.note,
                ]
                for c in checks
            ],
            "No growth-promotion check is recorded. The medium is released only once a check "
            "of it passed; once released, checks of it in use follow its storage and handling.",
        ),
        section(
            "Growth-promotion results",
            [
                ("Organism", False),
                ("Checks", False, "medium"),
                ("Inoculum", True, "low"),
                # What was found stays in view, wrapping, on a narrow page or beside the help.
                ("Found", False),
                ("Result", False),
                ("Check read on", False, "low"),
                ("Incubation", False, "low"),
            ],
            [
                [
                    cell(growth.subject(r))
                    if r["property"] in growth.UNINOCULATED
                    else cell(r["organism"], sub=r["strain"]),
                    growth.PROPERTY_LABELS[r["property"]],
                    cell(f"{r['inoculum']} CFU" if r["inoculum"] else "", numeric=True),
                    cell(growth.result_text(r), wrap=True),
                    status(*GROWTH_CHECK_STATUS[r["passed"]]),
                    f"{day(c.read_on)}" + ("" if c.in_force else " (set aside)"),
                    r["incubation"],
                ]
                for c in checks
                for r in c.results
            ],
            "No result is recorded.",
        ),
    ]


def last_day_text(lot, *, date_text=day):
    """The lot's last day of use now, with what set it when that is not its expiry date."""
    text = date_text(lot.last_use_on)
    match lot.last_use_set_by:
        case "in_use":
            return f"{text} (end of the in-use period)"
        case "requalified":
            return f"{text} (requalified on {date_text(timezone.localdate(lot.requalified_at))})"
    return text


def _requalification_decision(requalification):
    if requalification.state == Requalification.State.APPROVED:
        return (
            f"Approved {when(requalification.approved_at)} by "
            f"{person(requalification.approved_by)}; the last day of use was "
            f"{day(requalification.previous_last_use_on)}"
        )
    if requalification.state == Requalification.State.WITHDRAWN:
        return (
            f"Withdrawn {when(requalification.withdrawn_at)} by "
            f"{person(requalification.withdrawn_by)}: {requalification.withdrawal_reason}"
        )
    return ""


def _requalification_notice(notice, lot, pending, refusal=""):
    """The lot's notice, with a requalification awaiting approval said after it, or why it can
    no longer be approved."""
    if pending is None:
        return notice
    recorded = (
        f"A requalification to {display_day(pending.new_last_use_on)}, recorded by "
        + person(pending.recorded_by)
    )
    text = (
        f"{recorded}, cannot be approved: {refusal} Withdraw it."
        if refusal
        else f"{recorded}, awaits approval by a quality person who did not record it. Until "
        f"then the lot's last day of use stays {display_day(lot.last_use_on)}."
    )
    if notice is None:
        return {"tone": "info", "label": "Requalification awaiting approval", "text": text}
    return {**notice, "text": f"{notice['text']} {text}"}


def _quantity(component):
    if component.quantity is None:
        return "Not recorded"
    return f"{component.quantity.normalize():f} {component.unit}"


def _preparation_limit(lot, components):
    """What set a prepared solution's last day of use, in words."""
    if lot.period_days is None:
        return "set at preparation"
    own = lot.own_period_ends_on
    recorded = [c for c in components if c.source_last_use_on is not None]
    earliest = min(recorded, key=lambda c: (c.source_last_use_on, c.position), default=None)
    latest = own
    if earliest is not None and earliest.source_last_use_on < own:
        latest = earliest.source_last_use_on
    if lot.expiry_date < latest:
        return f"set earlier than the calculated {display_day(latest)}"
    if earliest is not None and earliest.source_last_use_on < own:
        return f"last day of use of {earliest.source.identifier}"
    return "end of its period from preparation"


def _lot_assessments(lot):
    """The impact assessments whose cause is the lot, newest first."""
    from impact.services import reagent_assessments

    return reagent_assessments(lot)


def _assessment_status(assessment):
    from impact.services import status_of

    return status_of(assessment)


def _opening_text(lot):
    if lot.opened_on is not None:
        return f"{display_day(lot.opened_on)}, recorded by {person(lot.opened_by)}"
    if not lot.purchased:
        return ""
    return "Not recorded"


def _reagent_notice(lot, label, today, first_used=None, assessed=False, growth_checks=None):
    """Why the lot cannot be used now, under the header: rejected or expired (danger), used up,
    awaiting release, its opening or its standardization (info), with the reasons
    reagent_eligibility gives
    when the lot is used. A rejected lot that was used says that its results wait for an impact
    assessment of it."""
    if lot.state == "rejected":
        text = "This lot cannot be used; prepared solutions from it are also blocked."
        if first_used is not None:
            text += (
                f" It was used from {day(first_used)}: each result recorded with it or with a "
                "solution prepared from it is held from review and approval until a concluded "
                "impact assessment of this lot decides whether it was affected."
            )
            if not assessed:
                text += " No assessment of this lot has been started."
        return {"tone": "danger", "label": "Rejected", "text": text}
    if label == "Failed in use":
        text = in_use_failure_refusal(lot)
        if first_used is not None:
            text += (
                f" It was used from {day(first_used)}: whether work done with it is affected "
                "is decided in an impact assessment once it is rejected."
            )
        return {"tone": "danger", "label": "Failed in use", "text": text}
    if label == "Used up":
        return {
            "tone": "info",
            "label": "Used up",
            "text": "This lot takes no further use and no solution is prepared from it; "
            "solutions already prepared from it keep their own dates.",
        }
    if label == "Awaiting release" and lot.culture_medium:
        refusal = growth_refusal(lot, growth_checks)
        # The other reasons the lot waits (an opening to record, say) follow the check's.
        others = [
            reason
            for reason in reagent_eligibility(lot).reasons
            if not reason.startswith(("Culture medium", "Lot has not been independently"))
        ]
        lead = refusal or (
            "A growth-promotion check of this culture medium passed: a reviewer who recorded "
            "neither the lot nor its checks, and set none aside, releases it."
        )
        return {
            "tone": "warning" if refusal.startswith("A growth") else "info",
            "label": "Growth promotion" if refusal else "Awaiting release",
            "text": " ".join([lead, *others]),
        }
    waiting = awaits_opening(lot, today) or awaits_standardization(lot)
    if label not in ("Expired", "Awaiting release") and not waiting:
        return None
    if label in ("Released", "Expiring soon"):
        label = "Not opened" if awaits_opening(lot, today) else "Not standardized"
    return {
        "tone": "danger" if label == "Expired" else "info",
        "label": label,
        "text": " ".join(reagent_eligibility(lot).reasons),
    }


@login_required
@require_http_methods(["GET", "POST"])
def reagent_open(request, pk):
    require_role(request.user, *services.RECORDERS)
    lot = get_object_or_404(ReagentLot, pk=pk)
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    form = OpeningForm(
        request.POST or None,
        initial={"opened_on": timezone.localdate(), "expected_revision": lot.revision},
    )
    if request.method == "POST" and form.is_valid():
        done, _ = run_form(
            request,
            form,
            lambda: services.open_reagent(
                actor=request.user,
                reagent=lot,
                opened_on=form.cleaned_data["opened_on"],
                expected_revision=form.cleaned_data["expected_revision"],
                note=form.cleaned_data["note"],
            ),
        )
        if done:
            messages.success(
                request, f"Opening recorded; last day of use {display_day(done.last_use_on)}."
            )
            return redirect(detail)
    # A requalification approved before the opening takes the place of the expiry date.
    limit = (
        f"its requalified last day of use ({lot.requalified_until.isoformat()})"
        if lot.requalified_until
        else f"its expiry date ({lot.expiry_date.isoformat()})"
    )
    period = (
        f"It has an in-use period of {lot.in_use_days} days: its last day of use becomes the "
        f"earlier of {limit} and the period's last day, the opening day counting as the first."
        if lot.in_use_days
        else f"It has no in-use period: its last day of use stays {limit}."
    )
    return form_page(
        request,
        form,
        title=f"Record opening of {lot.identifier}",
        crumbs=crumbs(
            ("Reagents and standards", reverse("laboratory:reagent_list")),
            (lot.identifier, detail),
            ("Record opening", None),
        ),
        submit="Record opening",
        cancel_url=detail,
        intro=f"Record the day {lot.identifier} ({lot.name}, lot {lot.lot_number}) was opened. "
        f"{period} The opening is recorded once and cannot be changed.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def reagent_standardize(request, pk):
    require_role(request.user, *services.RECORDERS)
    lot = get_object_or_404(ReagentLot, pk=pk)
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    form = StandardizationForm(
        request.POST or None,
        initial={"standardized_on": timezone.localdate(), "expected_revision": lot.revision},
    )
    if request.method == "POST" and form.is_valid():
        done, _ = run_form(
            request,
            form,
            lambda: services.record_standardization(
                actor=request.user, reagent=lot, **form.cleaned_data
            ),
        )
        if done:
            messages.success(request, f"Standardization recorded; factor {factor_text(done)}.")
            return redirect(detail)
    latest = standardization_at(lot)
    previous = (
        f" The latest standardization, on {latest.standardized_on.isoformat()}, gave the factor "
        f"{factor_text(latest)}."
        if latest
        else " None is recorded yet: the solution is not used until one is."
    )
    return form_page(
        request,
        form,
        title=f"Record standardization of {lot.identifier}",
        crumbs=crumbs(
            ("Reagents and standards", reverse("laboratory:reagent_list")),
            (lot.identifier, detail),
            ("Record standardization", None),
        ),
        submit="Record standardization",
        cancel_url=detail,
        intro=f"Record the factor found when {lot.identifier} ({lot.name}) was standardized."
        f"{previous} Each use of the solution keeps the factor that holds when it is used. A "
        "standardization cannot be changed once recorded.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def reagent_used_up(request, pk):
    require_role(request.user, *ANY_SCIENTIFIC)
    lot = get_object_or_404(ReagentLot, pk=pk)
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    form = UsedUpForm(request.POST or None, initial={"expected_revision": lot.revision})
    if request.method == "POST" and form.is_valid():
        done, _ = run_form(
            request,
            form,
            lambda: services.use_up_reagent(
                actor=request.user,
                reagent=lot,
                expected_revision=form.cleaned_data["expected_revision"],
                reason=form.cleaned_data["reason"],
            ),
        )
        if done:
            messages.success(request, "Lot recorded as used up.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Record {lot.identifier} used up",
        crumbs=crumbs(
            ("Reagents and standards", reverse("laboratory:reagent_list")),
            (lot.identifier, detail),
            ("Record used up", None),
        ),
        submit="Record used up",
        cancel_url=detail,
        intro="A used-up lot takes no further use and no solution is prepared from it. This "
        "cannot be undone; solutions already prepared from it keep their own dates.",
    )


@login_required
@require_http_methods(["GET", "POST"])
def reagent_release(request, pk):
    require_role(request.user, "reviewer")
    lot = get_object_or_404(ReagentLot.objects.select_related("registered_supplier"), pk=pk)
    denial = ""
    if lot.recorded_by_id == request.user.pk:
        denial = "You recorded this lot, so you cannot release it."
    elif refusal := services.release_refusal(lot, request.user):
        denial = refusal
    elif lot.state != ReagentLot.State.RECEIVED:
        denial = "This lot is not awaiting release."
    elif refusal := growth_refusal(lot):
        denial = refusal
    form = SigningForm(request.POST or None, initial={"expected_revision": lot.revision})
    checks = (
        list(lot.growth_checks.select_related("recorded_by", "set_aside_by"))
        if lot.culture_medium
        else []
    )
    passing = [c for c in checks if c.in_force and c.passed]
    set_aside = [c for c in checks if not c.in_force]
    trend_alerts = _medium_trends(lot)[1] if lot.state == ReagentLot.State.RECEIVED else []
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    return sign_page(
        request,
        form,
        title=f"Release {lot.identifier} for use",
        identifier=lot.identifier,
        meaning="reviewed",
        meaning_text="You reviewed the provenance, certificate, storage condition and dates"
        + (", and the growth-promotion check," if lot.culture_medium else "")
        + " and release this lot.",
        button="Sign and review",
        facts=[
            ("Name", lot.name),
            ("Supplier", lot.supplier_name),
            ("Supplier lot", lot.lot_number),
            ("Last day of use", day(lot.last_use_on)),
            ("Storage condition", lot.storage_condition),
            ("In-use period after opening", f"{lot.in_use_days} days" if lot.in_use_days else ""),
            ("Certificate", lot.certificate_ref),
            ("Certificate files", lot.certificates.count()),
            *(
                [
                    (
                        "Growth promotion",
                        "; ".join(
                            f"Passed, read on {day(c.read_on)}, recorded by "
                            f"{person(c.recorded_by)} ({c.procedure})"
                            + ("" if growth.tests_growth(c.results) else ", sterility only")
                            for c in passing
                        ),
                    )
                ]
                if lot.culture_medium
                else []
            ),
            *(
                [
                    (
                        "Checks set aside",
                        "; ".join(
                            f"{'Passed' if c.passed else 'Failed'}, read on {day(c.read_on)}, "
                            f"set aside by {person(c.set_aside_by)}: {c.set_aside_reason}"
                            for c in set_aside
                        ),
                    )
                ]
                if set_aside
                else []
            ),
            # Must be seen before signing; whether an alert holds the release is the laboratory's
            # decision, taken by the person who signs knowing it.
            *(
                [
                    (
                        "Trend alerts",
                        critical(
                            f"{len(trend_alerts)} not concluded",
                            "warning",
                            _trend_notice(None, trend_alerts)["text"],
                        ),
                    )
                ]
                if trend_alerts
                else []
            ),
            ("Recorded by", person(lot.recorded_by)),
        ],
        revision=lot.revision,
        cancel_url=detail,
        run=lambda d: services.release_reagent(
            actor=request.user,
            pin=d["pin"],
            reagent=lot,
            expected_revision=d["expected_revision"],
            reason=d["reason"],
        ),
        success="Lot released for use.",
        success_url=detail,
        denial=denial,
        crumbs=crumbs(
            ("Reagents and standards", reverse("laboratory:reagent_list")),
            (lot.identifier, detail),
            ("Release", None),
        ),
    )


@login_required
@require_http_methods(["GET", "POST"])
def reagent_reject(request, pk):
    """Reject a lot. One that was never used is rejected with a reason; one that was used,
    directly or through a solution prepared from it, by quality with a signature, after which
    the impact assessment of the work done with it is offered."""
    require_role(request.user, *ANY_SCIENTIFIC)
    lot = get_object_or_404(ReagentLot, pk=pk)
    detail = reverse("laboratory:reagent_detail", args=[lot.pk])
    page_crumbs = crumbs(
        ("Reagents and standards", reverse("laboratory:reagent_list")),
        (lot.identifier, detail),
        ("Reject", None),
    )
    first_used = first_use(lot)
    if first_used is not None:
        return _reject_used(request, lot, first_used, detail, page_crumbs)
    form = ReasonForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        done, _ = run_form(
            request,
            form,
            lambda: services.reject_reagent(
                actor=request.user, reagent=lot, reason=form.cleaned_data["reason"]
            ),
        )
        if done:
            messages.success(request, "Lot rejected.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title=f"Reject {lot.identifier}",
        crumbs=page_crumbs,
        submit="Reject lot",
        cancel_url=detail,
        intro="Rejection is permanent and blocks the lot and any solution prepared from it.",
    )


def _reject_used(request, lot, first_used, detail, page_crumbs):
    denial = ""
    if lot.state == ReagentLot.State.REJECTED:
        denial = "The lot is already rejected."
    elif not can(request.user, "quality"):
        denial = services.USED_REJECTION
    lineage = preparations(lot.pk)
    form = SigningForm(request.POST or None, initial={"expected_revision": lot.revision})
    return sign_page(
        request,
        form,
        title=f"Reject {lot.identifier}",
        identifier=lot.identifier,
        meaning="rejected",
        meaning_text="You reject this lot. Rejection is permanent: the lot and every solution "
        "prepared from it take no further use, and each result already recorded with them is "
        "held from review and approval until a concluded impact assessment of this lot decides "
        "whether it was affected. The assessment is offered next.",
        button="Sign and reject",
        facts=[
            ("Name", lot.name),
            ("Kind", lot.get_kind_display()),
            ("Supplier lot", lot.lot_number),
            ("First used", day(first_used)),
            ("Solutions prepared from it", len(lineage) - 1),
            (
                "Uses of the lot and of those solutions",
                ResourceUse.objects.filter(reagent_lot_id__in=lineage).count(),
            ),
            ("Released", when(lot.released_at)),
        ],
        revision=lot.revision,
        cancel_url=detail,
        run=lambda d: services.reject_used_reagent(
            actor=request.user,
            pin=d["pin"],
            reagent=lot,
            expected_revision=d["expected_revision"],
            reason=d["reason"],
        ),
        success=f"Lot rejected. Start the impact assessment of the work done with it since "
        f"{day(first_used)}.",
        success_url=reverse("impact:new") + f"?reagent_lot={lot.pk}",
        denial=denial,
        crumbs=page_crumbs,
    )


# --- Use -------------------------------------------------------------------------------------


@login_required
def use_list(request):
    access(request.user)
    form, data = make_filter(request)
    queryset = ResourceUse.objects.select_related("equipment", "reagent_lot", "used_by")
    if data.get("q"):
        q = data["q"]
        # Visible sample references are searchable for every context that displays one, using
        # subqueries over all matching records (no capped ID lists).
        by_sample = Sample.objects.filter(reference__icontains=q).annotate(
            key=Cast("pk", CharField())
        )
        match = (
            Q(context_type="quality.sample", context_id__in=by_sample.values("key"))
            | Q(context_id__icontains=q)
            | Q(activity__icontains=q)
            | Q(test_code__icontains=q)
            | Q(equipment__asset_id__icontains=q)
            | Q(reagent_lot__identifier__icontains=q)
        )
        if apps.is_installed("analytical"):
            tests = apps.get_model("analytical", "AnalyticalTest").objects
            by_test = tests.filter(
                Q(sample__reference__icontains=q)
                | Q(lot__number__icontains=q)
                | Q(pull__study__identifier__icontains=q)
                | Q(pull__study__lot__number__icontains=q)
                | Q(reassessment__lot__number__icontains=q)
                | Q(cleaning_sample__reference__icontains=q)
            ).annotate(key=Cast("pk", CharField()))
            match |= Q(
                context_type="analytical.analyticaltest", context_id__in=by_test.values("key")
            )
            batches = apps.get_model("analytical", "QCBatch").objects
            by_batch = batches.filter(number__icontains=q).annotate(key=Cast("pk", CharField()))
            match |= Q(context_type="analytical.qcbatch", context_id__in=by_batch.values("key"))
        if apps.is_installed("worksheets"):
            sheets = apps.get_model("worksheets", "Worksheet").objects
            matches = (
                Q(title__icontains=q)
                | Q(sample__reference__icontains=q)
                | Q(sample__lot__number__icontains=q)
            )
            if q.upper().startswith("WS-") and CANONICAL_ID.fullmatch(q[3:]):
                matches |= Q(pk=int(q[3:]))
            by_sheet = sheets.filter(matches).annotate(key=Cast("pk", CharField()))
            match |= Q(context_type="worksheets.worksheet", context_id__in=by_sheet.values("key"))
        by_lot = Sample.objects.filter(lot__number__icontains=q).annotate(
            key=Cast("pk", CharField())
        )
        match |= Q(context_type="quality.sample", context_id__in=by_lot.values("key"))
        queryset = queryset.filter(match)
    page, sort, descending = paginate(request, queryset, {"used": ["used_at"]}, "-used")
    work = work_labels([(u.context_type, u.context_id) for u in page])
    rows = []
    for u in page:
        if u.equipment_id:
            resource = cell(
                u.equipment.asset_id,
                reverse("laboratory:equipment_detail", args=[u.equipment_id]),
                identifier=True,
            )
        else:
            resource = cell(
                u.reagent_lot.identifier,
                reverse("laboratory:reagent_detail", args=[u.reagent_lot_id]),
                identifier=True,
            )
        rows.append(
            [
                when(u.used_at),
                resource,
                work_cell(u, work),
                u.activity,
                u.test_code,
                person(u.used_by),
            ]
        )
    return list_page(
        request,
        title="Resource use",
        intro="Append-only record of the eligible equipment and reagents used for work.",
        noun="uses",
        columns=[
            ("Used", "used", False),
            ("Resource", None, False),
            ("Work", None, False),
            ("Activity", None, False),
            ("Test", None, False),
            ("By", None, False),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        new={"label": "use", "href": reverse("laboratory:use_new")}
        if can(request.user, "analyst")
        else None,
        empty_body="Record the equipment and reagents used for a sample before testing.",
    )


@login_required
def use_new(request):
    require_role(request.user, "analyst")
    form = UseForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            done = services.authorize_use(
                actor=request.user,
                context_type="quality.sample",
                context_id=form.sample.pk,
                activity=data["activity"],
                test_code=data["test_code"],
                profile_ref=data["profile_ref"],
                equipment=list(data["equipment"]),
                reagents=list(data["reagents"]),
                reason=data["reason"],
            )
        except UseBlocked as exc:
            form.add_error(None, "Work is blocked: " + " ".join(exc.messages))
        except ValidationError as exc:
            form.add_error(None, "; ".join(exc.messages))
        else:
            messages.success(request, f"Recorded {len(done)} eligible resource use(s).")
            return redirect("laboratory:use_list")
    return form_page(
        request,
        form,
        title="New use",
        crumbs=crumbs(("Resource use", reverse("laboratory:use_list")), ("New use", None)),
        submit="Record use",
        cancel_url=reverse("laboratory:use_list"),
        intro="Every resource and your own qualification for the activity must be eligible now. "
        "Refusals are audited.",
    )
