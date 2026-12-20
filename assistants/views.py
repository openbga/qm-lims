"""Assistant access: the server's addresses (MCP, OAuth, metadata) and the staff pages.

While access is off every server address answers 404 before reading anything else, as if the
server were not there. The staff pages stay available so that an administrator can switch it on.
"""

import logging
from functools import wraps

from authlib.oauth2.rfc6749.errors import OAuth2Error
from django import forms
from django.conf import settings
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.contrib.auth.views import redirect_to_login
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.db.models import Q
from django.http import Http404, HttpResponse, HttpResponseNotAllowed, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.debug import sensitive_post_parameters, sensitive_variables
from django.views.decorators.http import require_GET, require_http_methods

from accounts.context_processors import ROLE_LABELS
from core.grids import Column, paginate
from core.models import AuditEvent, PINCredential
from core.services import AUDIT_READ_ROLES, require_role

from . import lookups, mcp, services
from .forms import AssistantAccessForm, EndConnectionForm, clients_text
from .models import AssistantCall, AssistantConnection, AssistantToken
from .oauth import Server, origin, resource_url

logger = logging.getLogger(__name__)


def served(view):
    """A server address: not found while assistant access is off."""

    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not services.is_enabled():
            raise Http404("No assistant server.")
        return view(request, *args, **kwargs)

    return wrapper


def metadata_url(request):
    return origin(request) + reverse("assistants:protected_resource")


def _json(body):
    response = JsonResponse(body)
    response["Cache-Control"] = "no-store"
    return response


@served
@require_GET
def protected_resource(request):
    """RFC 9728 protected resource metadata of the MCP server."""
    return _json(
        {
            "resource": resource_url(request),
            "authorization_servers": [origin(request)],
            "scopes_supported": [services.SCOPE],
            "bearer_methods_supported": ["header"],
            "resource_name": "OpenBGA QM LIMS",
        }
    )


@served
@require_GET
def server_metadata(request):
    """RFC 8414 authorization server metadata."""
    return _json(Server(request).metadata())


@served
@require_http_methods(["GET", "POST"])
def authorize(request):
    """The person approves or declines a listed assistant after signing in as usual."""
    if not request.user.is_authenticated:
        return redirect_to_login(request.get_full_path())
    access = services.current_access()
    server = Server(request, access)
    try:
        grant = server.get_consent_grant(request, end_user=request.user)
    except OAuth2Error as error:
        if error.redirect_uri:
            response = server.handle_error_response(server.create_oauth2_request(request), error)
            return server.issuer_parameter.add(server, response)
        return render(
            request,
            "assistants/authorize_error.html",
            {"page_title": "Assistant connection not possible", "error": error.description},
            status=400,
        )
    client = grant.client
    refused = services.refusal(
        request.user,
        client.client_id,
        access=access,
        factors=request.session.get("sign_in_factors", ["password"]),
    )
    if refused:
        services.record_call(
            user=request.user,
            client_id=client.client_id,
            client_name=client.name,
            operation="authorize",
            refused=refused,
        )
        return render(
            request,
            "assistants/authorize_refused.html",
            {
                "page_title": "Assistant connection not allowed",
                "assistant": client.name,
                "refusal": refused,
                "reason": services.REFUSALS[refused],
            },
            status=403,
        )
    if request.method == "POST":
        decision = request.POST.get("decision")
        if decision not in ("approve", "decline"):
            return HttpResponse(status=400)
        # Approving opens the connection with its audit event (oauth.CodeGrant); declining
        # sends the assistant back with access_denied and records nothing.
        user = request.user if decision == "approve" else None
        try:
            return server.create_authorization_response(request, grant_user=user, grant=grant)
        except IntegrityError:
            # Approved at the same moment in another window: that approval stands.
            return render(
                request,
                "assistants/authorize_error.html",
                {
                    "page_title": "Assistant connection not possible",
                    "error": "this assistant was approved in another window at the same moment.",
                },
                status=409,
            )
    response = render(
        request,
        "assistants/authorize.html",
        {
            "page_title": "Connect an assistant",
            "assistant": client.name,
            "client_id": client.client_id,
            "redirect_uri": grant.redirect_uri,
            "roles": sorted(services.roles_of(request.user)),
            "role_labels": ROLE_LABELS,
            "lookup_names": _lookup_names(access.lookups),
            # Only the classes a look-up switched on returns fields of.
            "class_names": _class_names(lookups.classes_in_use(access.lookups, access.classes)),
        },
    )
    # Approving posts here and is redirected to the assistant: the browser checks that redirect
    # against form-action, so allow the one validated redirect address's origin on this page.
    response["Content-Security-Policy"] = settings.CONTENT_SECURITY_POLICY.replace(
        "form-action 'self'", f"form-action 'self' {services.origin_of(grant.redirect_uri)}"
    )
    return response


@csrf_exempt
@served
@require_http_methods(["POST"])
@sensitive_post_parameters("code", "code_verifier", "refresh_token")
@sensitive_variables()
def token(request):
    """RFC 6749 token endpoint for the authorization code and refresh token grants."""
    with transaction.atomic():
        response = Server(request).create_token_response(request)
    response["Cache-Control"] = "no-store"
    response["Pragma"] = "no-cache"
    return response


def challenge(request, error="", description=""):
    """401 with the RFC 6750 / RFC 9728 challenge that points the client at the metadata."""
    params = [f'resource_metadata="{metadata_url(request)}"', f'scope="{services.SCOPE}"']
    if error:
        params.append(f'error="{error}"')
    if description:
        params.append(f'error_description="{description}"')
    response = HttpResponse(status=401)
    response["WWW-Authenticate"] = "Bearer " + ", ".join(params)
    response["Cache-Control"] = "no-store"
    return response


def allowed_origins(request):
    return {origin(request), *settings.CSRF_TRUSTED_ORIGINS}


@csrf_exempt
@served
@sensitive_variables()
def mcp_endpoint(request):
    """The MCP endpoint (Streamable HTTP, POST only, one JSON-RPC message per request)."""
    if request.method != "POST":
        return HttpResponseNotAllowed(["POST"])
    foreign = request.headers.get("Origin", None) not in (None, *allowed_origins(request))
    scheme, _, value = request.headers.get("Authorization", "").partition(" ")
    value = value.strip()
    token = None
    if scheme.lower() == "bearer" and value:
        token = (
            AssistantToken.objects.select_related("connection", "connection__user")
            .filter(digest=services.digest(value), kind=AssistantToken.ACCESS)
            .first()
        )
    if foreign:
        # Another web page must not drive the server (DNS rebinding, cross-site requests).
        if token is not None:
            services.record_call(
                user=token.connection.user,
                client_id=token.connection.client_id,
                connection=token.connection,
                operation="mcp",
                refused="origin_refused",
            )
        return JsonResponse(
            {"jsonrpc": "2.0", "error": {"code": mcp.INVALID_REQUEST, "message": "Origin refused"}},
            status=403,
        )
    if token is None:
        return challenge(request, "invalid_token", "Unknown token") if value else challenge(request)
    connection = token.connection
    user = connection.user
    if token.revoked_at is not None or token.is_expired():
        refused = "connection_ended" if connection.ended_at else "token_expired"
        services.record_call(
            user=user,
            client_id=connection.client_id,
            connection=connection,
            operation="mcp",
            refused=refused,
        )
        return challenge(request, "invalid_token", services.REFUSALS[refused])
    access = services.current_access()
    refused = services.refusal(user, connection.client_id, access=access, connection=connection)
    if refused:
        services.record_call(
            user=user,
            client_id=connection.client_id,
            connection=connection,
            operation="mcp",
            refused=refused,
        )
        return challenge(request, "invalid_token", services.REFUSALS[refused])
    operation, message = "mcp", {}
    try:
        message = mcp.parse(request)
        operation = mcp.operation_of(message)
        if "id" not in message:
            response = mcp.accepted()
        else:
            call = lookups.Call(
                connection,
                frozenset(services.roles_of(user)),
                origin(request),
                frozenset(access.classes),
            )
            response = mcp.answer(message, lookups.offered(access.lookups, call))
    except mcp.Refused as refusal:
        services.record_call(
            user=user,
            client_id=connection.client_id,
            connection=connection,
            operation=operation,
            refused=refusal.refusal,
        )
        return refusal.response()
    except Exception:
        # Every call reaches the record, even one that fails; the log has no arguments.
        logger.exception("Assistant call %s failed", operation)
        services.record_call(
            user=user,
            client_id=connection.client_id,
            connection=connection,
            operation=operation,
            refused="server_error",
        )
        return mcp.Refused(
            500, mcp.INTERNAL_ERROR, "Internal error", "server_error", request_id=message.get("id")
        ).response()
    services.record_call(
        user=user, client_id=connection.client_id, connection=connection, operation=operation
    )
    return response


# Staff pages


def _unavailable(user):
    if not PINCredential.objects.filter(user=user).exists():
        return "Enroll your signature PIN before changing assistant access."
    return ""


def _role_names(roles):
    return ", ".join(str(ROLE_LABELS[r]) for r in roles) or "None"


def _lookup_names(groups):
    return [lookups.GROUPS[g] for g in groups if g in lookups.GROUPS]


def _class_names(classes):
    return [lookups.CLASSES[c] for c in classes if c in lookups.CLASSES]


@login_required
@require_GET
def access(request):
    require_role(request.user, "admin")
    current = services.current_access()
    history = paginate(
        request,
        AuditEvent.objects.filter(object_type=current._meta.label_lower, object_id="1")
        .select_related("actor", "electronicsignature")
        .order_by("-occurred_at", "-id"),
        default=20,
        prefix="history",
    )
    connections = paginate(
        request,
        AssistantConnection.objects.filter(ended_at=None)
        .select_related("user")
        .order_by("-approved_at", "-pk"),
        prefix="connections",
    )
    return render(
        request,
        "assistants/access.html",
        {
            "page_title": "Assistant access",
            "access": current,
            "role_names": _role_names(current.roles),
            "lookup_names": _lookup_names(current.lookups),
            "class_names": _class_names(current.classes),
            "connections": connections,
            "history": history,
            "mcp_url": resource_url(request),
            "unavailable": _unavailable(request.user),
        },
    )


@login_required
@require_http_methods(["GET", "POST"])
@sensitive_post_parameters("pin")
@sensitive_variables()
def access_change(request):
    require_role(request.user, "admin")
    current = services.current_access()
    form = AssistantAccessForm(
        request.POST if request.method == "POST" else None,
        initial={
            "enabled": current.enabled,
            "roles": current.roles,
            "second_factor_required": current.second_factor_required,
            "lookups": current.lookups,
            "classes": current.classes,
            "assistants": clients_text(current.clients),
            "revision": current.revision,
        },
    )
    if request.method == "POST" and form.is_valid():
        data = form.cleaned_data
        try:
            services.change_access(
                actor=request.user,
                pin=data["pin"],
                expected_revision=data["revision"],
                enabled=data["enabled"],
                roles=data["roles"],
                clients=data["assistants"],
                second_factor_required=data["second_factor_required"],
                lookups=data["lookups"],
                classes=data["classes"],
                reason=data["reason"],
            )
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Assistant access saved.")
            return redirect("assistants:access")
    return render(
        request,
        "assistants/access_change.html",
        {
            "page_title": "Change assistant access",
            "access": current,
            "meaning": services.MEANING,
            "form": form,
            "unavailable": _unavailable(request.user),
        },
        status=422 if request.method == "POST" else 200,
    )


@login_required
@require_http_methods(["GET", "POST"])
def connection_end(request, pk):
    connection = get_object_or_404(AssistantConnection.objects.select_related("user"), pk=pk)
    own = connection.user_id == request.user.pk
    if not own:
        require_role(request.user, "admin")
    elif not request.user.is_active:
        raise PermissionDenied("Active account required.")
    back = reverse("accounts:access") if own else reverse("assistants:access")
    form = EndConnectionForm(request.POST if request.method == "POST" else None)
    if request.method == "POST" and form.is_valid():
        try:
            services.end_connection(
                actor=request.user, connection_id=pk, reason=form.cleaned_data["reason"]
            )
        except ValidationError as exc:
            form.add_error(None, exc)
        else:
            messages.success(request, "Assistant connection ended.")
            return redirect(back)
    return render(
        request,
        "assistants/connection_end.html",
        {
            "page_title": "End assistant connection",
            "connection": connection,
            "own": own,
            "form": form,
            "cancel_url": back,
        },
        status=422 if request.method == "POST" else 200,
    )


CALL_COLUMNS = (
    Column("time", "Time", locked=True),
    Column("person", "Person"),
    Column("assistant", "Assistant"),
    Column("operation", "Call"),
    Column("outcome", "Outcome"),
)


class CallFilters(forms.Form):
    q = forms.CharField(required=False, max_length=150, label="Person or assistant")
    outcome = forms.ChoiceField(
        required=False,
        choices=[("", "Any outcome"), *AssistantCall.OUTCOMES],
        widget=forms.Select(attrs={"class": "form-select"}),
    )


@login_required
@require_GET
def calls(request):
    require_role(request.user, *AUDIT_READ_ROLES)
    filters = CallFilters(request.GET)
    filters.fields["q"].widget.attrs["class"] = "form-control"
    rows = AssistantCall.objects.select_related("user").order_by("-occurred_at", "-id")
    valid = filters.is_valid()
    if valid:
        data = filters.cleaned_data
        if data["q"]:
            rows = rows.filter(
                Q(user__username__icontains=data["q"])
                | Q(user__first_name__icontains=data["q"])
                | Q(user__last_name__icontains=data["q"])
                | Q(client_name__icontains=data["q"])
                | Q(client_id__icontains=data["q"])
            )
        if data["outcome"]:
            rows = rows.filter(outcome=data["outcome"])
    else:
        rows = rows.none()
    return render(
        request,
        "assistants/calls.html",
        {
            "page_title": "Assistant calls",
            "columns": CALL_COLUMNS,
            "filters": filters,
            "inline_filters": [filters["q"], filters["outcome"]],
            "page": paginate(request, rows),
            "filtered": any(request.GET.get(k) for k in filters.fields),
            "refusals": services.REFUSALS,
        },
        status=200 if valid else 422,
    )
