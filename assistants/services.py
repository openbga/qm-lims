"""Assistant access rules: the signed settings, who may connect, ending connections and the record.

Every call is checked as the person stands at that moment (``refusal``), never as they stood at
approval. Nothing here signs or changes a laboratory record: the only writes are to this app's
own tables and the audit events of its settings and connections.
"""

import hashlib
import re
from datetime import timedelta
from urllib.parse import urlsplit

from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone
from django.views.decorators.debug import sensitive_variables

from accounts import two_factor
from accounts.administration import reason_required
from accounts.services import ROLES
from core.audit import record_event
from core.services import require_role, sign_transition

from .models import (
    CONNECTION_DAYS,
    AssistantAccess,
    AssistantCall,
    AssistantConnection,
    AssistantToken,
)

MEANING = "assistant_access_authorized"
SCOPE = "read"
CLIENT_LIMIT = 20
REDIRECT_LIMIT = 5
CLIENT_ID = re.compile(r"[\x21-\x7e]{1,255}")
LOOPBACK = {"127.0.0.1", "[::1]", "localhost"}

# Why a connection or a call was refused, as the record of calls and the pages name it.
REFUSALS = {
    "access_off": "Assistant access is off",
    "assistant_not_listed": "Assistant not listed",
    "role_not_allowed": "No role allowed to connect",
    "account_inactive": "Account deactivated",
    "account_changed": "Account security changed since approval",
    "shared_account": "Shared demonstration account",
    "password_change_required": "New password required",
    "second_factor_missing": "No second factor set up",
    "second_factor_not_used": "Signed in without a second factor",
    "connection_ended": "Connection ended",
    "token_expired": "Token expired",
    "token_reused": "Used code or refresh token presented again",
    "token_refused": "Token request refused",
    "invalid_request": "Malformed request",
    "unsupported_version": "Unsupported protocol version",
    "unknown_method": "Unknown method or tool",
    "origin_refused": "Request from another web address",
    "server_error": "Server error",
}


def digest(value):
    """SHA-256 of a random token, code or verifier: enough for values of 250 random bits."""
    return hashlib.sha256(value.encode()).hexdigest()


def current_access():
    return AssistantAccess.objects.filter(pk=1).first() or AssistantAccess(pk=1)


def is_enabled():
    return AssistantAccess.objects.filter(pk=1, enabled=True).exists()


def roles_of(user):
    return set(user.groups.filter(name__in=ROLES).values_list("name", flat=True))


def second_factor_used(factors):
    """Whether the browser sign-in proved more than a password (accounts.views sets the list).

    A password and a code, a security key or a recovery code, or a passkey that verified its
    holder. A sign-in through the organization's identity provider does not tell what it proved.
    """
    return len(factors) >= 2 or "passkey" in factors


def refusal(user, client_id, *, access=None, connection=None, factors=None):
    """The reason the person may not use this assistant now, or "" when nothing stops them.

    ``factors`` is what the browser sign-in proved, checked only when the person approves.
    """
    access = access or current_access()
    if not access.enabled:
        return "access_off"
    if access.client(client_id) is None:
        return "assistant_not_listed"
    if connection is not None and connection.ended_at is not None:
        return "connection_ended"
    user = get_user_model().objects.get(pk=user.pk)
    if not user.is_active:
        return "account_inactive"
    if connection is not None and user.session_epoch != connection.account_epoch:
        return "account_changed"
    if user.credentials_locked:
        return "shared_account"
    if not roles_of(user) & set(access.roles):
        return "role_not_allowed"
    if user.password_change_required:
        return "password_change_required"
    if (
        two_factor.missing(user)
        or two_factor.stopped(user)
        or (access.second_factor_required and not two_factor.enabled(user))
    ):
        return "second_factor_missing"
    if factors is not None and access.second_factor_required and not second_factor_used(factors):
        return "second_factor_not_used"
    return ""


def record_call(*, user, client_id, operation, refused="", connection=None, client_name=""):
    """Append one call or refusal to the record. Never the content of a request or an answer."""
    AssistantCall.objects.create(
        user=user,
        client_id=client_id[:255],
        client_name=(client_name or (connection.client_name if connection else ""))[:80],
        connection=connection,
        operation=operation[:80],
        outcome=AssistantCall.REFUSED if refused else AssistantCall.ANSWERED,
        refusal=refused,
    )
    if connection is not None and not refused:
        AssistantConnection.objects.filter(pk=connection.pk).update(last_call_at=timezone.now())


# A host name of DNS labels, an IPv4 address or a bracketed IPv6 address, then an optional port.
NETLOC = re.compile(
    r"(?:[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}[A-Za-z0-9])?(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]{0,61}"
    r"[A-Za-z0-9])?)*|\[[0-9A-Fa-f:.]+\])(?::[0-9]{1,5})?"
)
VISIBLE = re.compile(r"[\x21-\x7e]+")


def _address(uri):
    """The parts of an address whose text is visible ASCII and whose authority is exactly a
    host and an optional port, or None. Nothing else may reach a header or the page's policy."""
    if not isinstance(uri, str) or not VISIBLE.fullmatch(uri):
        return None
    try:
        parts = urlsplit(uri)
        parts.port  # noqa: B018 - raises on a malformed port
    except ValueError:
        return None
    if not NETLOC.fullmatch(parts.netloc):
        return None
    return parts


def origin_of(uri):
    """scheme://host[:port] of a checked address, for a content security policy source."""
    parts = _address(uri)
    host = parts.hostname if ":" not in parts.hostname else f"[{parts.hostname}]"
    return f"{parts.scheme}://{host}" + (f":{parts.port}" if parts.port is not None else "")


def redirect_problem(uri):
    """Why a redirect address cannot be listed, or "". HTTPS, or HTTP to this computer only."""
    if isinstance(uri, str) and "#" in uri:
        return "must not contain a fragment"
    parts = _address(uri)
    if parts is None:
        return "needs a host name and an optional port only, in visible characters"
    if parts.scheme == "https":
        return ""
    if parts.scheme == "http" and (parts.hostname or "") in {h.strip("[]") for h in LOOPBACK}:
        return ""
    return "must use https, or http to 127.0.0.1, [::1] or localhost"


def redirect_matches(listed, requested):
    """Exact match, except that a listed loopback address accepts any port (RFC 8252 section
    7.3): a native assistant listens on whichever port its computer gives it."""
    if requested == listed:
        return True
    a, b = _address(listed), _address(requested)
    if a is None or b is None or b.port is None:
        return False
    return (
        a.scheme == b.scheme == "http"
        and (a.hostname or "") in {h.strip("[]") for h in LOOPBACK}
        and a.hostname == b.hostname
        and (a.path, a.query, a.fragment) == (b.path, b.query, b.fragment)
    )


def validate_clients(clients):
    """Each listed assistant: a unique client ID, a name and its exact redirect addresses."""
    if not isinstance(clients, list) or len(clients) > CLIENT_LIMIT:
        raise ValidationError(f"List at most {CLIENT_LIMIT} assistants.")
    seen = set()
    for entry in clients:
        if not isinstance(entry, dict) or set(entry) != {"client_id", "name", "redirect_uris"}:
            raise ValidationError(
                "Each assistant needs a client ID, a name and redirect addresses."
            )
        client_id, name, uris = entry["client_id"], entry["name"], entry["redirect_uris"]
        if not isinstance(client_id, str) or not CLIENT_ID.fullmatch(client_id):
            raise ValidationError("A client ID is 1 to 255 visible characters without spaces.")
        if client_id in seen:
            raise ValidationError(f"The client ID {client_id} is listed twice.")
        seen.add(client_id)
        if not isinstance(name, str) or not name.strip() or len(name) > 80:
            raise ValidationError(f"Name the assistant {client_id} in at most 80 characters.")
        if (
            not isinstance(uris, list)
            or not 1 <= len(uris) <= REDIRECT_LIMIT
            or len(set(uris)) != len(uris)
        ):
            raise ValidationError(
                f"Give the assistant {client_id} 1 to {REDIRECT_LIMIT} different redirect "
                "addresses."
            )
        for uri in uris:
            problem = redirect_problem(uri) if isinstance(uri, str) else "is not text"
            if problem:
                raise ValidationError(f"The redirect address {uri} {problem}.")


def lock_connection(pk):
    """Lock a connection row alone (its user is read separately), before any of its codes or
    tokens: every path that ends a connection or uses its credentials locks in this order."""
    connection = AssistantConnection.objects.select_for_update(of=("self",)).get(pk=pk)
    connection.user = get_user_model().objects.get(pk=connection.user_id)
    return connection


def _end(connection, *, actor, reason, now):
    """End a locked connection and revoke its tokens. ``actor`` None: ended automatically,
    recorded as ``assistant.connection_revoked`` on the person's account like an expired
    session, with no one named as having ended it."""
    connection.ended_at = now
    connection.ended_by = actor
    connection.end_reason = reason
    connection.save(update_fields=["ended_at", "ended_by", "end_reason"])
    AssistantToken.objects.filter(connection=connection, revoked_at=None).update(revoked_at=now)
    record_event(
        actor=actor or connection.user,
        action="assistant.connection_ended" if actor else "assistant.connection_revoked",
        obj=connection,
        before={"ended_at": None},
        after={
            "ended_at": now.isoformat(),
            "user": connection.user_id,
            "client_id": connection.client_id,
        },
        reason=reason,
    )


def revoke(connection, reason):
    """End a locked connection automatically, for example when a used credential returns."""
    _end(connection, actor=None, reason="Ended automatically: " + reason, now=timezone.now())


@sensitive_variables("pin")
def change_access(
    *,
    actor,
    pin,
    expected_revision,
    enabled,
    roles,
    clients,
    second_factor_required,
    lookups,
    classes,
    reason,
):
    """Sign new settings. Switching access off ends every connection; removing an assistant
    from the list ends that assistant's connections. Switching a look-up group off removes its
    tools from the next call, and switching a class of fields off removes its fields."""
    from .lookups import CLASSES, GROUPS

    require_role(actor, "admin")
    reason_required(reason)
    roles = sorted(set(roles))
    if not set(roles) <= ROLES:
        raise ValidationError("Choose laboratory roles only.")
    lookups = sorted(set(lookups))
    if not set(lookups) <= set(GROUPS):
        raise ValidationError("Choose listed look-up groups only.")
    classes = sorted(set(classes))
    if not set(classes) <= set(CLASSES):
        raise ValidationError("Choose listed classes of fields only.")
    validate_clients(clients)

    def prepare():
        AssistantAccess.objects.get_or_create(pk=1)

    def apply(locked):
        values = (enabled, roles, clients, second_factor_required, lookups, classes)
        if values == (
            locked.enabled,
            locked.roles,
            locked.clients,
            locked.second_factor_required,
            locked.lookups,
            locked.classes,
        ):
            raise ValidationError("The assistant access settings already have these values.")
        locked.enabled = enabled
        locked.roles = roles
        locked.clients = clients
        locked.second_factor_required = second_factor_required
        locked.lookups = lookups
        locked.classes = classes
        listed = {c["client_id"] for c in clients}
        ending = AssistantConnection.objects.select_for_update().filter(ended_at=None)
        if enabled:
            ending = ending.exclude(client_id__in=listed)
        now = locked._signing_timestamp
        for connection in ending.order_by("pk"):
            _end(
                connection,
                actor=actor,
                reason="Assistant access switched off: " + reason
                if not enabled
                else "Assistant removed from the list: " + reason,
                now=now,
            )

    return sign_transition(
        actor=actor,
        pin=pin,
        obj=AssistantAccess(pk=1),
        expected_revision=expected_revision,
        meaning=MEANING,
        reason=reason,
        permission="admin",
        apply=apply,
        prepare=prepare,
    )


def end_connection(*, actor, connection_id, reason=""):
    """The person ends their own connection; an administrator ends anyone's, with a reason."""
    connection = AssistantConnection.objects.filter(pk=connection_id).first()
    if connection is None:
        raise PermissionDenied("Connection not found.")
    own = connection.user_id == actor.pk
    if own:
        if not get_user_model().objects.filter(pk=actor.pk, is_active=True).exists():
            raise PermissionDenied("Active account required.")
        reason = reason.strip() or "Ended by the person it acts for."
    else:
        require_role(actor, "admin")
    reason_required(reason)
    with transaction.atomic():
        connection = AssistantConnection.objects.select_for_update().get(pk=connection_id)
        if connection.ended_at is not None:
            raise ValidationError("This connection has already ended.")
        _end(connection, actor=actor, reason=reason, now=timezone.now())
    return connection


def approve(*, user, client, scope, account_epoch, lookups, classes):
    """The person approved the assistant on the approval page: open the connection. A new
    approval replaces the person's open connection to the same assistant, so a repeated or
    abandoned approval never leaves a second one open."""
    now = timezone.now()
    earlier = AssistantConnection.objects.select_for_update(of=("self",)).filter(
        user=user, client_id=client["client_id"], ended_at=None
    )
    for previous in earlier.order_by("pk"):
        previous.user = user
        _end(
            previous,
            actor=user,
            reason="Replaced by a new approval of the same assistant.",
            now=now,
        )
    connection = AssistantConnection.objects.create(
        user=user,
        client_id=client["client_id"],
        client_name=client["name"],
        scope=scope,
        account_epoch=account_epoch,
    )
    record_event(
        actor=user,
        action="assistant.connection_approved",
        obj=connection,
        after={
            "client_id": connection.client_id,
            "client_name": connection.client_name,
            "scope": scope,
            # The look-ups and classes of fields allowed when the person approved; later
            # settings may change them.
            "lookups": lookups,
            "classes": classes,
        },
        reason="Approved by the person it acts for.",
    )
    return connection


def store_tokens(connection, token, now=None):
    """Keep the digests of the tokens just issued for a connection."""
    now = now or timezone.now()
    rows = [
        AssistantToken(
            connection=connection,
            kind=AssistantToken.ACCESS,
            digest=digest(token["access_token"]),
            scope=token.get("scope", SCOPE),
            issued_at=now,
            expires_at=now + timedelta(seconds=token["expires_in"]),
        )
    ]
    if token.get("refresh_token"):
        rows.append(
            AssistantToken(
                connection=connection,
                kind=AssistantToken.REFRESH,
                digest=digest(token["refresh_token"]),
                scope=token.get("scope", SCOPE),
                issued_at=now,
                expires_at=min(
                    now + timedelta(seconds=REFRESH_SECONDS),
                    connection.approved_at + timedelta(days=CONNECTION_DAYS),
                ),
            )
        )
    AssistantToken.objects.bulk_create(rows)


ACCESS_SECONDS = 15 * 60
REFRESH_SECONDS = 8 * 60 * 60
CODE_SECONDS = 2 * 60
