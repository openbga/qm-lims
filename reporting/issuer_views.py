from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_GET, require_http_methods

from core.forms import SignForm
from core.grids import paginate
from core.models import ElectronicSignature
from core.services import require_role

from . import issuer, services
from .forms import IssuerForm
from .models import IssuingLaboratory


@login_required
@require_GET
def details(request):
    services.require_reader(request.user)
    quality = request.user.groups.filter(name="quality").exists()
    versions = IssuingLaboratory.objects.select_related("author")
    latest = versions.first()
    pending = latest if latest and not latest.approved_at else None
    history = paginate(request, versions)
    signatures = ElectronicSignature.objects.filter(
        object_type=IssuingLaboratory._meta.label_lower,
        meaning=issuer.MEANING,
        object_id__in=[str(row.pk) for row in history],
    )
    signed = {sig.object_id: sig for sig in signatures}
    for row in history:
        row.signature = signed.get(str(row.pk))
    return render(
        request,
        "reporting/issuer.html",
        {
            "page_title": "Issuing laboratory",
            "history": history,
            "current": issuer.current(),
            "pending": pending,
            "quality": quality,
            "can_approve": quality and pending and pending.author_id != request.user.pk,
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def new(request):
    require_role(request.user, "quality")
    latest = IssuingLaboratory.objects.first()
    initial = {"expected_version": latest.version if latest else 0}
    if latest:
        initial.update(name=latest.name, address=latest.address, telephone=latest.telephone)
    form = IssuerForm(request.POST if request.method == "POST" else None, initial=initial)
    if form.is_valid():
        try:
            item = issuer.draft(actor=request.user, **form.cleaned_data)
        except ValidationError as exc:
            form.add_error(None, " ".join(exc.messages))
        else:
            messages.success(request, f"{item} recorded for independent approval.")
            return redirect("reporting:issuer")
    return render(
        request,
        "reporting/issuer_form.html",
        {
            "page_title": "New laboratory details",
            "form": form,
        },
        status=422 if form.is_bound else 200,
    )


@login_required
@require_http_methods(["GET", "POST"])
def approve(request, pk):
    require_role(request.user, "quality")
    item = get_object_or_404(IssuingLaboratory, pk=pk)
    if problem := issuer.refusal(item, request.user):
        messages.warning(request, problem)
        return redirect("reporting:issuer")
    form = SignForm(
        request.POST if request.method == "POST" else None, initial={"revision": item.revision}
    )
    if form.is_valid():
        try:
            issuer.approve(
                actor=request.user,
                item=item,
                pin=form.cleaned_data["pin"],
                revision=form.cleaned_data["revision"],
                reason=form.cleaned_data["reason"],
            )
        except ValidationError as exc:
            form.add_error(None, " ".join(exc.messages))
        else:
            messages.success(request, f"{item} approved.")
            return redirect("reporting:issuer")
    return render(
        request,
        "reporting/issuer_form.html",
        {
            "page_title": "Approve laboratory details",
            "form": form,
            "item": item,
        },
        status=422 if form.is_bound else 200,
    )
