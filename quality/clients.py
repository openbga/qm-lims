"""The organization shares client identities. Its lots stay in the receiving lab."""

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import transaction
from django.db.models import Q
from django.shortcuts import redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_http_methods

from catalog.web import run
from core.audit import record_event
from core.grids import Column, paginate
from core.services import require_role
from workspaces.models import Client

from .views import LOTS, access, action_page


class ClientForm(forms.Form):
    code = forms.SlugField(max_length=48)
    name = forms.CharField(max_length=160)
    reason = forms.CharField(max_length=2000, widget=forms.Textarea(attrs={"rows": 2}))


@transaction.atomic
def register_client(*, actor, code, name, reason):
    require_role(actor, "quality")
    if not reason.strip():
        raise forms.ValidationError("Give a reason for adding the client.")
    client = Client(code=code.strip(), name=name.strip())
    client.full_clean()
    client.save()
    record_event(
        actor=actor, obj=client, action="client.registered", reason=reason, after=client.identity()
    )
    return client


@login_required
@require_GET
def clients(request):
    access(request.user)
    query = request.GET.get("q", "").strip()
    records = Client.objects.all()
    if query:
        records = records.filter(Q(code__icontains=query) | Q(name__icontains=query))
    return render(
        request,
        "quality/clients.html",
        {
            "page_title": "Clients",
            "page": paginate(request, records),
            "query": query,
            "columns": (Column("code", "Client code", locked=True), Column("name", "Name")),
            "can_add": request.user.groups.filter(name="quality").exists(),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
def client_new(request):
    require_role(request.user, "quality")
    form = ClientForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        if run(form, lambda: register_client(actor=request.user, **form.cleaned_data)):
            messages.success(request, "Client added for all laboratories.")
            return redirect("quality:clients")
    return action_page(
        request,
        form,
        title="New client",
        submit="Add client",
        intro="All labs share this client. The code and name are permanent.",
        crumbs=[
            (LOTS, reverse("quality:lot_list")),
            ("Clients", reverse("quality:clients")),
            ("New client", None),
        ],
        cancel_url=reverse("quality:clients"),
    )
