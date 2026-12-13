"""Read and sign a change to the laboratory's inactivity threshold."""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.core.paginator import Paginator
from django.shortcuts import redirect, render
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_GET, require_http_methods

from core.models import AuditEvent, PINCredential
from core.services import require_role

from .forms import InactivityThresholdForm
from .inactivity import MEANING, change_threshold, current_threshold


def _unavailable(user):
    if not PINCredential.objects.filter(user=user).exists():
        return "Enroll your signature PIN before changing the inactivity threshold."
    return ""


@login_required
@require_GET
def threshold(request):
    require_role(request.user, "admin")
    current = current_threshold()
    history = Paginator(
        AuditEvent.objects.filter(object_type=current._meta.label_lower, object_id=str(current.pk))
        .select_related("actor", "electronicsignature")
        .order_by("-occurred_at", "-id"),
        20,
    ).get_page(request.GET.get("page"))
    return render(
        request,
        "accounts/inactivity_threshold.html",
        {
            "page_title": "Inactivity threshold",
            "threshold": current,
            "history": history,
            "unavailable": _unavailable(request.user),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters("pin")
@sensitive_variables()
def threshold_change(request):
    require_role(request.user, "admin")
    current = current_threshold()
    form = InactivityThresholdForm(
        request.POST if request.method == "POST" else None,
        initial={"days": current.days, "revision": current.revision},
    )
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            change_threshold(
                actor=request.user,
                pin=data["pin"],
                expected_revision=data["revision"],
                days=data["days"],
                reason=data["reason"],
            )
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Inactivity threshold saved.")
            return redirect("accounts:inactivity_threshold")
    return render(
        request,
        "accounts/inactivity_threshold_change.html",
        {
            "page_title": "Change inactivity threshold",
            "threshold": current,
            "meaning": MEANING,
            "form": form,
            "unavailable": _unavailable(request.user),
        },
        status=422 if request.method == "POST" else 200,
    )
