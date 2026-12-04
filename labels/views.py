"""The Scan page, and a record's label as a PDF.

Both only read. Whoever may read the laboratory's records (analyst, reviewer, quality, admin,
auditor) scans and prints labels; nothing is recorded when they do.
"""

import re

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ImproperlyConfigured
from django.http import Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils.http import content_disposition_header
from django.views.decorators.http import require_http_methods

from core.lookups import LAB_READ_ROLES
from core.services import require_role
from reporting.render import RenderError

from . import kinds
from . import render as label_render
from .forms import ScanForm


@login_required
@require_http_methods(["GET"])
def scan(request):
    """Open the record an identifier names: at once when there is one, a list when several
    records of different kinds share it, and a notice when there is none."""
    require_role(request.user, *LAB_READ_ROLES)
    form = ScanForm(request.GET if "code" in request.GET else None)
    code, matches = "", None
    if form.is_bound and form.is_valid():
        code = form.cleaned_data["code"]
        matches = kinds.find(code)
        if len(matches) == 1:
            return redirect(matches[0].url)
        form = ScanForm()  # an empty field, so that the next scan is not appended to this one
    return render(
        request,
        "labels/scan.html",
        {
            "page_title": "Scan",
            "form": form,
            "code": code,
            "matches": matches,
            "kinds": [kind.title for kind in kinds.KINDS],
        },
        status=422 if form.errors else 200,
    )


@login_required
@require_http_methods(["GET"])
def label(request, kind, pk):
    """The record's label, one page the size of the label stock, shown by the browser to print."""
    require_role(request.user, *LAB_READ_ROLES)
    entry = kinds.LABELS.get(kind)
    if entry is None:
        raise Http404("No label of that kind.")
    record = get_object_or_404(entry.queryset(), pk=pk)
    content = entry.label(record)
    try:
        data = label_render.pdf(content)
    except (RenderError, label_render.LabelTooSmall, ImproperlyConfigured) as exc:
        messages.error(request, f"The label could not be printed. {exc}")
        return redirect(entry.record_url(record))
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", content.identifier).strip("-") or "label"
    response = HttpResponse(data, content_type="application/pdf")
    response["Content-Disposition"] = content_disposition_header(False, f"label-{name}.pdf")
    response["Cache-Control"] = "no-store, private"
    return response
