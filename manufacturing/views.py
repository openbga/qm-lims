"""Read the two sides of each manufacturing batch. Only quality can change its links."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count, Exists, Max, OuterRef, Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_http_methods

from accounts.services import ROLES
from catalog.web import can, form_status, run, sorted_by
from core.grids import Column, paginate
from core.services import require_role

from . import forms, services
from .models import Batch, Link

COLUMNS = (
    Column("number", "Batch", asc="number", desc="-number", locked=True),
    Column("system", "Source system", asc="system", desc="-system"),
    Column("materials", "Material lots", css="text-end"),
    Column("shipments", "Shipments", css="text-end"),
    Column(
        "changed", "Last change", asc="changed", desc="-changed", first="desc", priority="medium"
    ),
)
SORTS = {
    "number": ("number", "system"),
    "-number": ("-number", "system"),
    "system": ("system", "number"),
    "-system": ("-system", "number"),
    "changed": ("changed", "pk"),
    "-changed": ("-changed", "-pk"),
}


def _batches(filters, query):
    valid = filters.is_valid()
    data = filters.cleaned_data
    batches = Batch.objects.all() if valid else Batch.objects.none()
    # Both sides must name this exact batch. They are different rows even when both filters
    # are given. Filter by existence so that the counts still show every current link.
    links = services.current().filter(batch=OuterRef("pk"))
    if system := data.get("system"):
        batches = batches.filter(system=system)
    if lot := data.get("lot"):
        batches = batches.filter(Exists(links.filter(lot__number=lot)))
    if shipment := data.get("shipment"):
        batches = batches.filter(Exists(links.filter(shipment=shipment)))
    if valid and query:
        batches = batches.filter(
            Q(system__icontains=query)
            | Q(number__icontains=query)
            | Exists(links.filter(Q(lot__number__icontains=query) | Q(shipment__icontains=query)))
        )
    active = Q(links__replaced_by__isnull=True, links__withdrawn=False)
    return batches.annotate(
        materials=Count("links", filter=active & Q(links__lot__isnull=False)),
        shipments=Count("links", filter=active & Q(links__lot__isnull=True)),
        changed=Max("links__recorded_at"),
    )


@login_required
@require_http_methods(["GET", "HEAD"])
def batch_list(request):
    require_role(request.user, *ROLES)
    filters = forms.TraceFilter(request.GET)
    query = request.GET.get("q", "").strip()
    batches, sort = sorted_by(request, _batches(filters, query), SORTS, "-changed")
    return render(
        request,
        "manufacturing/list.html",
        {
            "page_title": "Manufacturing batches",
            "page_obj": paginate(request, batches),
            "filters": [filters["lot"], filters["shipment"], filters["system"]],
            "query": query,
            "filtered": bool(query or any(filters.cleaned_data.values()) or filters.errors),
            "invalid": bool(filters.errors),
            "columns": COLUMNS,
            "sort": sort,
            "can_record": can(request.user, "quality"),
        },
    )


def _batch(pk):
    return get_object_or_404(Batch.objects.annotate(revision=Max("links__revision")), pk=pk)


@login_required
@require_http_methods(["GET", "HEAD"])
def detail(request, pk):
    require_role(request.user, *ROLES)
    batch = _batch(pk)
    # A change may commit while the page is loading. Keep all three lists at the same revision.
    history = batch.links.filter(revision__lte=batch.revision).select_related("lot", "recorded_by")
    active = history.filter(
        Q(replaced_by__isnull=True) | Q(replaced_by__revision__gt=batch.revision),
        withdrawn=False,
    )
    materials = active.filter(lot__isnull=False).order_by("lot__number")
    shipments = active.filter(lot__isnull=True).order_by("shipment")
    can_record = can(request.user, "quality")
    references = (
        Column("document", "Source document", priority="medium"),
        Column("recorded", "Recorded", priority="low"),
    )
    if can_record:
        references += (Column("actions", "Actions", locked=True),)
    return render(
        request,
        "manufacturing/detail.html",
        {
            "page_title": batch.number,
            "batch": batch,
            "materials": paginate(request, materials, prefix="lots"),
            "material_columns": (
                Column("lot", "Material lot", locked=True),
                Column("status", "QC status"),
                *references,
            ),
            "shipments": paginate(request, shipments, prefix="shipments"),
            "shipment_columns": (Column("shipment", "Shipment", locked=True), *references),
            "history": paginate(request, history, prefix="changes"),
            "can_record": can_record,
        },
    )


def _page(request, form, title, *, batch=None, link=None, withdraw=False):
    url = (
        reverse("manufacturing:detail", args=[batch.pk]) if batch else reverse("manufacturing:list")
    )
    return render(
        request,
        "manufacturing/form.html",
        {
            "page_title": title,
            "batch": batch,
            "link": link,
            "withdraw": withdraw,
            "form": form,
            "cancel_url": url,
        },
        status=form_status(request, form),
    )


@login_required
@require_http_methods(["GET", "POST"])
def batch_new(request):
    require_role(request.user, "quality")
    form = forms.BatchForm(request.POST if request.method == "POST" else None)
    if form.is_valid():
        batch = run(form, lambda: services.record_batch(actor=request.user, **form.cleaned_data))
        if batch:
            messages.success(request, "Manufacturing batch and material lot recorded.")
            return redirect("manufacturing:detail", pk=batch.pk)
    return _page(request, form, "New manufacturing batch")


@login_required
@require_http_methods(["GET", "POST"])
def add(request, pk, *, shipment):
    require_role(request.user, "quality")
    batch = _batch(pk)
    form_class = forms.ShipmentForm if shipment else forms.MaterialForm
    form = form_class(
        request.POST if request.method == "POST" else None,
        initial={"expected_revision": batch.revision},
    )
    if form.is_valid() and run(
        form, lambda: services.record_link(actor=request.user, batch=batch, **form.cleaned_data)
    ):
        messages.success(request, "Shipment recorded." if shipment else "Material use recorded.")
        return redirect("manufacturing:detail", pk=batch.pk)
    title = "Record shipment" if shipment else "Record material use"
    return _page(request, form, title, batch=batch)


@login_required
@require_http_methods(["GET", "POST"])
def revise(request, pk, *, withdraw):
    require_role(request.user, "quality")
    link = get_object_or_404(Link.objects.select_related("lot"), pk=pk)
    batch = _batch(link.batch_id)
    if request.method == "GET" and not services.current().filter(pk=pk).exists():
        messages.error(request, services.STALE)
        return redirect("manufacturing:detail", pk=batch.pk)
    form_class = forms.WithdrawForm if withdraw else forms.EvidenceForm
    form = form_class(
        request.POST if request.method == "POST" else None,
        initial={
            "expected_revision": batch.revision,
            "document": link.document,
            "version": link.version,
        },
    )
    if form.is_valid() and run(
        form,
        lambda: services.revise_link(
            actor=request.user, link=link, withdraw=withdraw, **form.cleaned_data
        ),
    ):
        messages.success(request, "Link withdrawn." if withdraw else "Reference corrected.")
        return redirect("manufacturing:detail", pk=batch.pk)
    title = "Withdraw link" if withdraw else "Correct reference"
    return _page(request, form, title, batch=batch, link=link, withdraw=withdraw)
