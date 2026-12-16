"""Storage locations, and the custody, visual examination and disposal of reserve samples."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Q
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone

from catalog.units import plain
from core.services import require_role
from laboratory.ui import (
    access,
    action,
    calendar_day,
    cell,
    day,
    form_page,
    label_action,
    list_page,
    make_filter,
    paginate,
    person,
    record_page,
    refused,
    run_form,
    section,
    sign_page,
    status,
    when,
)
from quality.models import Sample
from sampling import aliquots as lot_aliquots
from sampling import receipts as lot_samples

from . import excursion_views, gates, reserves, services
from .forms import (
    DisposeReserveForm,
    ExaminationForm,
    ExaminationPlanForm,
    LocationForm,
    MoveReserveForm,
    RetireLocationForm,
    WithdrawForm,
)
from .models import ReserveSample, StorageLocation
from .views import can, crumbs

LOCATION_STATUS = [("in_use", "In use"), ("retired", "Retired")]


def lot_samples_held(locations):
    """(location id, number of lot samples not disposed of held there) for these locations."""
    return (
        lot_samples.with_handling(Sample.objects.all())
        .exclude(handling=lot_samples.State.DISPOSED)
        .filter(location_now_id__in=[location.pk for location in locations])
        .order_by()
        .values("location_now_id")
        .annotate(count=Count("pk"))
        .values_list("location_now_id", "count")
    )


def _location_state(location):
    if location.state == StorageLocation.State.IN_USE:
        return status("In use", "success")
    return status("Retired", "neutral")


def _location_crumbs(*pairs):
    return crumbs(("Storage locations", reverse("stability:location_list")), *pairs)


@login_required
def location_list(request):
    access(request.user)
    form, data = make_filter(request, LOCATION_STATUS)
    queryset = StorageLocation.objects.select_related("equipment")
    if data.get("q"):
        q = data["q"]
        queryset = queryset.filter(
            Q(code__icontains=q) | Q(name__icontains=q) | Q(condition__icontains=q)
        )
    if data.get("status"):
        queryset = queryset.filter(state=data["status"])
    page, sort, descending = paginate(
        request, queryset, {"code": ["code"], "name": ["name"]}, "code"
    )
    held = dict(
        reserves.with_custody(ReserveSample.objects.filter(state=ReserveSample.State.RETAINED))
        .filter(current_location_id__in=[location.pk for location in page])
        .order_by()
        .values("current_location_id")
        .annotate(count=Count("pk"))
        .values_list("current_location_id", "count")
    )
    lot_samples = dict(lot_samples_held(page))
    rows = [
        [
            cell(
                location.code,
                reverse("stability:location_detail", args=[location.pk]),
                sub=location.name,
                identifier=True,
            ),
            location.condition,
            location.equipment.asset_id if location.equipment_id else "",
            cell(held.get(location.pk, 0), numeric=True),
            cell(lot_samples.get(location.pk, 0), numeric=True),
            _location_state(location),
        ]
        for location in page
    ]
    return list_page(
        request,
        title="Storage locations",
        intro="The places where reserve samples and lot samples are kept, each with the storage "
        "condition it keeps. A sample is put in one and moved between them; its custody records "
        "show where it has been.",
        noun="storage locations",
        columns=[
            ("Location", "code", False),
            ("Storage condition", None, False),
            ("Equipment", None, False, "low"),
            ("Reserve samples", None, True),
            ("Lot samples", None, True, "low"),
            ("Status", None, False),
        ],
        rows=rows,
        page=page,
        sort=sort,
        descending=descending,
        filter_form=form,
        new={"label": "storage location", "href": reverse("stability:location_new")}
        if can(request.user, *services.AUTHORS)
        else None,
        empty_body="Record the rooms, cabinets, refrigerators and freezers where samples are "
        "kept, with the condition each keeps.",
    )


@login_required
def location_new(request):
    require_role(request.user, *services.AUTHORS)
    form = LocationForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        location, _ = run_form(
            request,
            form,
            lambda: services.record_location(actor=request.user, **form.cleaned_data),
        )
        if location:
            messages.success(request, f"Storage location {location.code} recorded.")
            return redirect("stability:location_detail", pk=location.pk)
    return form_page(
        request,
        form,
        title="New storage location",
        crumbs=_location_crumbs(("New storage location", None)),
        submit="Record storage location",
        cancel_url=reverse("stability:location_list"),
        intro="A location cannot be changed once recorded. Name the condition it keeps as the "
        "product labelling states it, so a reserve sample is placed where its condition is kept.",
    )


@login_required
def location_detail(request, pk):
    access(request.user)
    location = get_object_or_404(
        StorageLocation.objects.select_related("equipment", "created_by"), pk=pk
    )
    held = list(reserves.held_at(location).select_related("lot").order_by("identifier"))
    samples = list(lot_samples.held_at(location).select_related("lot").order_by("reference"))
    aliquots = list(
        lot_aliquots.held_at(location)
        .select_related("sample", "sample__lot")
        .order_by("identifier")
    )
    retire = None
    if location.state == StorageLocation.State.IN_USE and can(
        request.user, *services.LOCATION_RETIRERS
    ):
        retire = (
            action(
                "Retire",
                reverse("stability:location_retire", args=[location.pk]),
                danger=True,
                more=True,
            )
            if not held and not samples and not aliquots
            else refused(
                "Move its reserve samples elsewhere before retiring it."
                if held
                else "Move its lot samples elsewhere, or record their disposal, before retiring it."
                if samples
                else "Move its aliquots elsewhere, or record how they ended, before retiring it."
            )
        )
    return record_page(
        request,
        identifier=location.code,
        title=location.name,
        crumbs=_location_crumbs((location.code, None)),
        state=_location_state(location),
        meta=[("Revision", location.revision)],
        facts=[
            ("Storage condition", location.condition),
            (
                "Equipment",
                cell(
                    location.equipment.asset_id,
                    reverse("laboratory:equipment_detail", args=[location.equipment_id]),
                    sub=location.equipment.description,
                    identifier=True,
                )
                if location.equipment_id
                else "",
            ),
            ("Reserve samples held", len(held)),
            ("Lot samples held", len(samples)),
            ("Aliquots held", len(aliquots)),
            ("Recorded by", person(location.created_by)),
            ("Recorded", when(location.created_at)),
            ("Retired", when(location.retired_at)),
        ],
        actions=[
            retire,
            label_action("location", location.pk),
            excursion_views.record_action(location)
            if can(request.user, *services.EXCURSION_RECORDERS)
            else None,
        ],
        sections=[
            section(
                "Reserve samples held here",
                [
                    ("Reserve", False),
                    ("Lot", False),
                    ("Left", True),
                    ("Retained", False),
                ],
                [
                    [
                        cell(
                            r.identifier,
                            reverse("stability:reserve_detail", args=[r.pk]),
                            identifier=True,
                        ),
                        cell(
                            r.lot.number,
                            reverse("quality:lot_detail", args=[r.lot_id]),
                            identifier=True,
                        ),
                        cell(f"{plain(r.left)} {r.quantity_unit}", numeric=True),
                        calendar_day(r.retained_on),
                    ]
                    for r in held
                ],
                "No retained reserve sample is held here.",
            ),
            section(
                "Lot samples held here",
                [
                    ("Sample", False),
                    ("Lot", False),
                    ("Status", False),
                    ("Received", False, "low"),
                ],
                [
                    [
                        cell(
                            sample.reference,
                            reverse("sampling:sample_detail", args=[sample.pk]),
                            identifier=True,
                        ),
                        cell(
                            sample.lot.number,
                            reverse("quality:lot_detail", args=[sample.lot_id]),
                            identifier=True,
                        ),
                        status(*lot_samples.State.LABELS[sample.handling]),
                        when(sample.received_at),
                    ]
                    for sample in samples
                ],
                "No lot sample is held here.",
            ),
            section(
                "Aliquots held here",
                [
                    ("Aliquot", False),
                    ("Lot", False),
                    ("Quantity", True),
                    ("Taken", False, "low"),
                ],
                [
                    [
                        cell(
                            aliquot.identifier,
                            reverse("sampling:aliquot_detail", args=[aliquot.pk]),
                            sub=aliquot.purpose,
                            identifier=True,
                        ),
                        cell(
                            aliquot.sample.lot.number,
                            reverse("quality:lot_detail", args=[aliquot.sample.lot_id]),
                            identifier=True,
                        ),
                        cell(aliquot.amount, numeric=True),
                        when(aliquot.taken_at),
                    ]
                    for aliquot in aliquots
                ],
                "No aliquot of a lot sample is held here.",
            ),
            excursion_views.location_section(location),
        ],
        related=[location],
    )


@login_required
def location_retire(request, pk):
    require_role(request.user, *services.LOCATION_RETIRERS)
    location = get_object_or_404(StorageLocation, pk=pk)
    detail = reverse("stability:location_detail", args=[location.pk])
    form = RetireLocationForm(
        request.POST or None, initial={"expected_revision": location.revision}
    )
    if request.method == "POST" and form.is_valid():
        done, _ = run_form(
            request,
            form,
            lambda: services.retire_location(
                actor=request.user,
                location=location,
                expected_revision=form.cleaned_data["expected_revision"],
                reason=form.cleaned_data["reason"],
            ),
        )
        if done:
            messages.success(request, f"Storage location {location.code} retired.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title="Retire",
        crumbs=_location_crumbs((location.code, detail), ("Retire", None)),
        submit="Retire location",
        cancel_url=detail,
        intro="Nothing is placed in or moved to a retired location. Its record and the custody "
        "records that name it stay. A location that holds a retained reserve sample, a lot "
        "sample not disposed of or an aliquot still stored is not retired.",
        record=location,
    )


# --- Custody, examination and disposal -------------------------------------------------------


def _reserve(pk):
    return get_object_or_404(ReserveSample.objects.select_related("lot", "location"), pk=pk)


def _reserve_crumbs(reserve, current):
    return crumbs(
        ("Reserve samples", reverse("stability:reserve_list")),
        (reserve.identifier, reverse("stability:reserve_detail", args=[reserve.pk])),
        (current, None),
    )


@login_required
def reserve_move(request, pk):
    require_role(request.user, *services.AUTHORS)
    reserve = _reserve(pk)
    detail = reverse("stability:reserve_detail", args=[reserve.pk])
    here = reserves.current_location(reserve)
    form = MoveReserveForm(request.POST or None, current=here)
    if request.method == "POST" and form.is_valid():
        step, _ = run_form(
            request,
            form,
            lambda: services.move_reserve(actor=request.user, reserve=reserve, **form.cleaned_data),
        )
        if step:
            messages.success(request, f"Moved to {step.to_location.code}.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title="Move",
        crumbs=_reserve_crumbs(reserve, "Move"),
        submit="Record move",
        cancel_url=detail,
        intro=f"Now in {reserves.place(reserve)}. Record the move once the reserve sample is in "
        "its new location; it is kept in its custody.",
        record=reserve,
    )


@login_required
def reserve_withdraw(request, pk):
    require_role(request.user, *services.AUTHORS)
    reserve = _reserve(pk)
    detail = reverse("stability:reserve_detail", args=[reserve.pk])
    left = reserves.remaining(reserve)
    form = WithdrawForm(request.POST or None, unit=reserve.quantity_unit)
    if request.method == "POST" and form.is_valid():
        step, _ = run_form(
            request,
            form,
            lambda: services.withdraw_from_reserve(
                actor=request.user, reserve=reserve, **form.cleaned_data
            ),
        )
        if step:
            messages.success(
                request,
                f"Withdrawal recorded: {plain(step.remaining)} {reserve.quantity_unit} left.",
            )
            return redirect(detail)
    minimum = reserve.minimum_multiple * reserve.test_quantity
    return form_page(
        request,
        form,
        title="Withdraw",
        crumbs=_reserve_crumbs(reserve, "Withdraw"),
        submit="Record withdrawal",
        cancel_url=detail,
        intro=f"{plain(left)} {reserve.quantity_unit} is left; the minimum to keep is "
        f"{plain(minimum)} {reserve.quantity_unit}. A withdrawal takes at most what is left and "
        "is kept in the reserve's custody with what is left after it.",
        record=reserve,
    )


@login_required
def reserve_examine(request, pk):
    require_role(request.user, *services.AUTHORS)
    reserve = _reserve(pk)
    detail = reverse("stability:reserve_detail", args=[reserve.pk])
    form = ExaminationForm(request.POST or None, initial={"examined_on": timezone.localdate()})
    if request.method == "POST" and form.is_valid():
        examination, _ = run_form(
            request,
            form,
            lambda: services.examine_reserve(
                actor=request.user, reserve=reserve, **form.cleaned_data
            ),
        )
        if examination:
            if examination.hold_id:
                messages.warning(
                    request,
                    f"Evidence of deterioration recorded; {examination.hold.identifier} placed "
                    "for its investigation.",
                )
            else:
                messages.success(request, "Visual examination recorded.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title="Record examination",
        crumbs=_reserve_crumbs(reserve, "Record examination"),
        submit="Record examination",
        cancel_url=detail,
        intro="Examine the reserve sample for evidence of deterioration without opening what "
        "would affect its integrity. Evidence of deterioration places an investigation hold on "
        "it. A year it is not examined is recorded with the reason.",
        record=reserve,
    )


@login_required
def reserve_plan(request, pk):
    require_role(request.user, *services.EXAMINATION_PLANNERS)
    reserve = _reserve(pk)
    detail = reverse("stability:reserve_detail", args=[reserve.pk])
    form = ExaminationPlanForm(
        request.POST or None,
        initial={
            "expected_revision": reserve.revision,
            "examination": reserve.examination,
            "examination_basis": reserve.examination_basis,
        },
    )
    if request.method == "POST" and form.is_valid():
        done, _ = run_form(
            request,
            form,
            lambda: services.change_examination(
                actor=request.user, reserve=reserve, **form.cleaned_data
            ),
        )
        if done:
            messages.success(request, "Examination plan changed.")
            return redirect(detail)
    return form_page(
        request,
        form,
        title="Change examination plan",
        crumbs=_reserve_crumbs(reserve, "Change examination plan"),
        submit="Change plan",
        cancel_url=detail,
        intro="Whether this reserve sample is examined visually every year, as the laboratory's "
        "selection of lots changes. Its examinations so far stay as recorded; the next one is "
        "due twelve months after the latest, or after the day it was retained.",
        record=reserve,
    )


@login_required
def reserve_dispose(request, pk):
    require_role(request.user, "quality")
    reserve = _reserve(pk)
    detail = reverse("stability:reserve_detail", args=[reserve.pk])
    denial = ""
    if not reserve.retained:
        denial = services.DISPOSED.format(identifier=reserve.identifier)
    elif blockers := gates.disposal_blockers(reserve.lot, reserve=reserve):
        denial = "This reserve sample cannot be disposed of yet: " + " ".join(blockers)
    else:
        denial = services.disposal_denial(request.user, reserve)
    form = DisposeReserveForm(request.POST or None, initial={"expected_revision": reserve.revision})
    left = reserves.remaining(reserve)
    return sign_page(
        request,
        form,
        title="Dispose of",
        identifier=reserve.identifier,
        meaning="disposed",
        meaning_text="You sign that this reserve sample was disposed of. Every retention "
        "obligation that applies to it has run through and no hold on it or on its lot is "
        "active; they are frozen with your signature.",
        button="Sign disposal",
        facts=[
            ("Lot", reserve.lot.number),
            ("Location", reserves.place(reserve)),
            ("Left", f"{plain(left)} {reserve.quantity_unit}"),
            ("Retained on", day(reserve.retained_on)),
        ],
        revision=reserve.revision,
        cancel_url=detail,
        run=lambda d: services.dispose_reserve(
            actor=request.user,
            pin=d["pin"],
            reserve=reserve,
            expected_revision=d["expected_revision"],
            method=d["method"],
            reference=d["reference"],
            reason=d["reason"],
        ),
        success="Disposal signed.",
        success_url=detail,
        denial=denial,
        crumbs=_reserve_crumbs(reserve, "Dispose of"),
    )
