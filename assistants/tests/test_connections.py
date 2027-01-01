"""Assistant access, first increment: signed settings, connecting, per-call checks, record of calls.

The acceptance checks of the roadmap card (website/roadmap.html#assistant-access) with synthetic
accounts and Django's test client in place of an assistant.
"""

import json
import secrets
from datetime import timedelta
from urllib.parse import parse_qs, urlsplit

import pytest
from authlib.oauth2.rfc7636 import create_s256_code_challenge
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import DatabaseError, IntegrityError, transaction
from django.test import Client
from django.urls import reverse
from django.utils import timezone
from django_otp.plugins.otp_totp.models import TOTPDevice

from accounts.services import assign_roles
from assistants import lookups, mcp
from assistants.models import (
    AssistantCall,
    AssistantConnection,
    AssistantGrantCode,
    AssistantToken,
)
from assistants.services import change_access, current_access, end_connection
from core.models import AuditEvent, ElectronicSignature, PINCredential
from core.services import set_pin

pytestmark = pytest.mark.django_db(transaction=True)
PASSWORD = "Synthetic-assistant-pass-731!"
PIN = "48261937"
CLIENT_ID = "synthetic-assistant"
REDIRECT = "http://127.0.0.1:8765/callback"
RESOURCE = "https://testserver/assistant/mcp"
MCP = "/assistant/mcp"
CLIENT = {"client_id": CLIENT_ID, "name": "Synthetic assistant", "redirect_uris": [REDIRECT]}
SERVER_ADDRESSES = [
    "/assistant/mcp",
    "/assistant/authorize",
    "/assistant/token",
    "/.well-known/oauth-protected-resource",
    "/.well-known/oauth-protected-resource/assistant/mcp",
    "/.well-known/oauth-authorization-server",
]


@pytest.fixture
def client():
    """Requests over HTTPS behind the platform's proxy, as a deployment serves them (OAuth
    refuses plain HTTP; settings.SECURE_PROXY_SSL_HEADER)."""
    return Client(HTTP_X_FORWARDED_PROTO="https", HTTP_HOST="testserver")


@pytest.fixture
def users():
    result = {}
    for name, roles in [
        ("admin", ["admin"]),
        ("quality", ["quality"]),
        ("analyst", ["analyst"]),
        ("auditor", ["auditor"]),
        ("reviewer", ["reviewer"]),
    ]:
        user = get_user_model().objects.create_user(
            username=f"synthetic_{name}", password=PASSWORD, first_name="Test", last_name=name
        )
        user.groups.set([Group.objects.get_or_create(name=role)[0] for role in roles])
        result[name] = user
    set_pin(actor=result["admin"], pin=PIN, password=PASSWORD)
    return result


def sign(admin, **values):
    current = current_access()
    settings = {
        "enabled": current.enabled,
        "roles": current.roles,
        "clients": current.clients,
        "second_factor_required": current.second_factor_required,
        "lookups": current.lookups,
        "classes": current.classes,
    }
    settings.update(values)
    return change_access(
        actor=admin,
        pin=PIN,
        expected_revision=current.revision,
        reason="Synthetic assistant pilot",
        **settings,
    )


@pytest.fixture
def enabled(users):
    return sign(users["admin"], enabled=True, roles=["quality"], clients=[CLIENT])


def with_second_factor(client, user, factors=("password", "totp")):
    TOTPDevice.objects.get_or_create(user=user, name="Synthetic app", defaults={"confirmed": True})
    client.force_login(user)
    session = client.session
    session["sign_in_factors"] = list(factors)
    session.save()


def authorize_params(verifier, **changes):
    params = {
        "response_type": "code",
        "client_id": CLIENT_ID,
        "redirect_uri": REDIRECT,
        "code_challenge": create_s256_code_challenge(verifier),
        "code_challenge_method": "S256",
        "resource": RESOURCE,
        "state": "synthetic-state",
        "scope": "read",
    }
    params.update(changes)
    return {k: v for k, v in params.items() if v is not None}


def approve(client, verifier):
    url = reverse("assistants:authorize")
    params = authorize_params(verifier)
    page = client.get(url, params)
    assert page.status_code == 200, page.content
    full = page.request["PATH_INFO"] + "?" + page.request["QUERY_STRING"]
    response = client.post(full, {"decision": "approve"})
    assert response.status_code == 302
    location = urlsplit(response["Location"])
    assert f"{location.scheme}://{location.netloc}{location.path}" == REDIRECT
    return parse_qs(location.query)


def exchange(client, code, verifier, **changes):
    data = {
        "grant_type": "authorization_code",
        "client_id": CLIENT_ID,
        "code": code,
        "redirect_uri": REDIRECT,
        "code_verifier": verifier,
        "resource": RESOURCE,
    }
    data.update(changes)
    return client.post(reverse("assistants:token"), {k: v for k, v in data.items() if v})


def connect(client, user):
    """A synthetic person approves the synthetic assistant and it receives its tokens."""
    with_second_factor(client, user)
    verifier = secrets.token_urlsafe(48)
    query = approve(client, verifier)
    client.logout()
    response = exchange(client, query["code"][0], verifier)
    assert response.status_code == 200, response.content
    return response.json()


def refresh(client, refresh_token, **changes):
    data = {"grant_type": "refresh_token", "client_id": CLIENT_ID, "refresh_token": refresh_token}
    data.update(changes)
    return client.post(reverse("assistants:token"), data)


def call(client, token, method, params=None, *, request_id=1, headers=None, version=None):
    version = version or mcp.PROTOCOL_VERSION
    params = dict(params or {})
    params["_meta"] = {
        mcp.META_VERSION: version,
        "io.modelcontextprotocol/clientInfo": {"name": "synthetic-client", "version": "1"},
        "io.modelcontextprotocol/clientCapabilities": {},
    }
    body = {"jsonrpc": "2.0", "method": method, "params": params}
    if request_id is not None:
        body["id"] = request_id
    sent = {
        "HTTP_AUTHORIZATION": f"Bearer {token}",
        "HTTP_ACCEPT": "application/json, text/event-stream",
        "HTTP_MCP_PROTOCOL_VERSION": version,
        "HTTP_MCP_METHOD": method,
    }
    if method == "tools/call":
        sent["HTTP_MCP_NAME"] = params.get("name", "")
    sent.update(headers or {})
    return client.post(MCP, json.dumps(body), content_type="application/json", **sent)


def who_am_i(client, token):
    return call(client, token, "tools/call", {"name": "who_am_i", "arguments": {}})


# Access off


def test_every_server_address_is_not_found_while_access_is_off(client, users):
    with_second_factor(client, users["quality"])
    for address in SERVER_ADDRESSES:
        assert client.get(address).status_code == 404, address
        assert client.post(address).status_code == 404, address
    assert not current_access().enabled
    assert AssistantCall.objects.count() == 0


def test_the_settings_start_off_and_empty_and_only_an_administrator_sees_them(client, users):
    access = current_access()
    assert (access.enabled, access.roles, access.clients, access.second_factor_required) == (
        False,
        [],
        [],
        True,
    )
    for name in ("quality", "analyst", "auditor", "reviewer"):
        client.force_login(users[name])
        assert client.get(reverse("assistants:access")).status_code == 403
        assert client.get(reverse("assistants:access_change")).status_code == 403
    client.force_login(users["admin"])
    page = client.get(reverse("assistants:access"))
    assert page.status_code == 200
    assert "No assistant is allowed" in page.content.decode()


# Signed settings


def test_an_administrator_signs_the_settings_and_every_version_is_kept(client, users):
    sign(users["admin"], enabled=True, roles=["quality"], clients=[CLIENT])
    sign(users["admin"], second_factor_required=False)
    events = AuditEvent.objects.filter(
        object_type="assistants.assistantaccess", action="signed.assistant_access_authorized"
    ).order_by("occurred_at")
    assert [e.after["revision"] for e in events] == [2, 3]
    assert events[0].before["enabled"] is False and events[0].after["clients"] == [CLIENT]
    signatures = ElectronicSignature.objects.filter(object_type="assistants.assistantaccess")
    assert [s.content["second_factor_required"] for s in signatures.order_by("revision")] == [
        True,
        False,
    ]
    client.force_login(users["admin"])
    page = client.get(reverse("assistants:access")).content.decode()
    assert "Synthetic assistant" in page and "https://testserver/assistant/mcp" in page


def test_settings_refuse_other_roles_a_wrong_pin_stale_revisions_and_bad_lists(users):
    with pytest.raises(PermissionDenied):
        change_access(
            actor=users["quality"],
            pin=PIN,
            expected_revision=1,
            enabled=True,
            roles=[],
            clients=[],
            second_factor_required=True,
            lookups=[],
            classes=[],
            reason="Not an administrator",
        )
    with pytest.raises(ValidationError):
        change_access(
            actor=users["admin"],
            pin="00000000",
            expected_revision=1,
            enabled=True,
            roles=[],
            clients=[],
            second_factor_required=True,
            lookups=[],
            classes=[],
            reason="Wrong PIN",
        )
    assert PINCredential.objects.get(user=users["admin"]).failures == 1
    sign(users["admin"], enabled=True)
    with pytest.raises(ValidationError, match="Record changed"):
        change_access(
            actor=users["admin"],
            pin=PIN,
            expected_revision=1,
            enabled=False,
            roles=[],
            clients=[],
            second_factor_required=True,
            lookups=[],
            classes=[],
            reason="Stale",
        )
    with pytest.raises(ValidationError, match="already have these values"):
        sign(users["admin"])
    for bad in (
        [{"client_id": "a b", "name": "Spaces", "redirect_uris": [REDIRECT]}],
        [{"client_id": "x", "name": "Plain HTTP", "redirect_uris": ["http://example.com/cb"]}],
        [{"client_id": "x", "name": "Fragment", "redirect_uris": ["https://example.com/#a"]}],
        [CLIENT, CLIENT],
    ):
        with pytest.raises(ValidationError):
            sign(users["admin"], clients=bad)
    with pytest.raises(ValidationError):
        sign(users["admin"], roles=["superuser"])
    assert current_access().revision == 2


def test_the_change_page_signs_with_username_and_pin(client, users):
    client.force_login(users["admin"])
    response = client.post(
        reverse("assistants:access_change"),
        {
            "enabled": "on",
            "roles": ["quality", "auditor"],
            "second_factor_required": "on",
            "assistants": f"{CLIENT_ID} | Synthetic assistant | {REDIRECT}",
            "revision": 1,
            "reason": "Synthetic pilot",
            "signature_username": users["admin"].username,
            "pin": PIN,
        },
    )
    assert response.status_code == 302
    access = current_access()
    assert access.enabled and access.roles == ["auditor", "quality"]
    assert access.clients == [CLIENT]
    bad = client.post(
        reverse("assistants:access_change"),
        {
            "assistants": "only-an-id",
            "revision": 2,
            "reason": "x",
            "signature_username": users["admin"].username,
            "pin": PIN,
        },
    )
    assert bad.status_code == 422
    assert "separated by |" in bad.content.decode()


# Connecting


def test_a_quality_person_connects_and_the_answer_names_only_whom_it_acts_for(
    client, users, enabled
):
    tokens = connect(client, users["quality"])
    assert tokens["token_type"].lower() == "bearer"
    assert tokens["expires_in"] == 900 and tokens["refresh_token"]
    connection = AssistantConnection.objects.get()
    assert (connection.user, connection.client_id, connection.ended_at) == (
        users["quality"],
        CLIENT_ID,
        None,
    )
    approved = AuditEvent.objects.get(action="assistant.connection_approved")
    assert approved.actor == users["quality"] and approved.object_id == str(connection.pk)

    discover = call(client, tokens["access_token"], "server/discover").json()["result"]
    assert discover["supportedVersions"] == [mcp.PROTOCOL_VERSION]
    listed = call(client, tokens["access_token"], "tools/list").json()["result"]["tools"]
    assert [tool["name"] for tool in listed] == ["who_am_i"]
    answer = who_am_i(client, tokens["access_token"]).json()["result"]
    assert answer["structuredContent"] == {
        "username": "synthetic_quality",
        "name": "Test quality",
        "roles": ["quality"],
        "assistant": "Synthetic assistant",
    }
    assert json.loads(answer["content"][0]["text"]) == answer["structuredContent"]


def test_the_approval_page_redirects_with_the_issuer_and_a_decline_opens_nothing(
    client, users, enabled
):
    with_second_factor(client, users["quality"])
    verifier = secrets.token_urlsafe(48)
    url = reverse("assistants:authorize")
    page = client.get(url, authorize_params(verifier))
    body = page.content.decode()
    assert "Synthetic assistant" in body and "cannot change or sign anything" in body
    # The browser may follow the approval's redirect to the assistant, and only there.
    assert "form-action 'self' http://127.0.0.1:8765;" in page["Content-Security-Policy"]
    full = page.request["PATH_INFO"] + "?" + page.request["QUERY_STRING"]
    approved = client.post(full, {"decision": "approve"})
    query = parse_qs(urlsplit(approved["Location"]).query)
    assert query["iss"] == ["https://testserver"] and query["state"] == ["synthetic-state"]
    declined = client.post(full, {"decision": "decline"})
    assert parse_qs(urlsplit(declined["Location"]).query)["error"] == ["access_denied"]
    assert AssistantConnection.objects.count() == 1


def test_signing_in_is_required_before_approving(client, users, enabled):
    response = client.get(reverse("assistants:authorize"), authorize_params("v" * 50))
    assert response.status_code == 302
    assert response["Location"].startswith(reverse("login"))


@pytest.mark.parametrize(
    ("name", "factors", "refusal"),
    [
        ("analyst", ("password", "totp"), "role_not_allowed"),
        ("quality", ("password",), "second_factor_not_used"),
        ("quality", ("identity_provider",), "second_factor_not_used"),
    ],
)
def test_a_person_the_settings_do_not_allow_is_refused(
    client, users, enabled, name, factors, refusal
):
    with_second_factor(client, users[name], factors)
    response = client.get(reverse("assistants:authorize"), authorize_params("v" * 50))
    assert response.status_code == 403
    recorded = AssistantCall.objects.get()
    assert (recorded.user, recorded.outcome, recorded.refusal) == (users[name], "refused", refusal)
    assert AssistantConnection.objects.count() == 0


def test_a_person_without_a_second_factor_and_a_shared_account_are_refused(client, users, enabled):
    client.force_login(users["quality"])
    response = client.get(reverse("assistants:authorize"), authorize_params("v" * 50))
    assert response.status_code == 403
    assert AssistantCall.objects.get().refusal == "second_factor_missing"
    get_user_model().objects.filter(pk=users["quality"].pk).update(credentials_locked=True)
    with_second_factor(client, users["quality"])
    client.get(reverse("assistants:authorize"), authorize_params("v" * 50))
    assert AssistantCall.objects.order_by("-id").first().refusal == "shared_account"


def test_an_unlisted_assistant_or_address_is_refused_without_a_redirect(client, users, enabled):
    with_second_factor(client, users["quality"])
    url = reverse("assistants:authorize")
    for changes in ({"client_id": "unlisted"}, {"redirect_uri": "http://127.0.0.1:1/other"}):
        response = client.get(url, authorize_params("v" * 50, **changes))
        assert response.status_code == 400
        assert "Location" not in response
    assert AssistantConnection.objects.count() == 0


@pytest.mark.parametrize(
    ("changes", "error"),
    [
        ({"code_challenge": None, "code_challenge_method": None}, "invalid_request"),
        ({"code_challenge_method": "plain"}, "invalid_request"),
        ({"resource": None}, "invalid_target"),
        ({"resource": "https://elsewhere.example/mcp"}, "invalid_target"),
        ({"response_type": "token"}, "unsupported_response_type"),
    ],
)
def test_an_incompatible_request_goes_back_with_an_error(client, users, enabled, changes, error):
    with_second_factor(client, users["quality"])
    params = authorize_params("v" * 50, **changes)
    response = client.get(reverse("assistants:authorize"), params)
    assert response.status_code == 302
    assert parse_qs(urlsplit(response["Location"]).query)["error"] == [error]
    assert AssistantConnection.objects.count() == 0


# Tokens


def test_the_code_works_once_with_its_verifier_and_resource(client, users, enabled):
    with_second_factor(client, users["quality"])
    verifier = secrets.token_urlsafe(48)
    code = approve(client, verifier)["code"][0]
    client.logout()
    assert exchange(client, code, "w" * 50).status_code == 400
    assert (
        exchange(client, code, verifier, resource="https://elsewhere.example/mcp").json()["error"]
        == "invalid_target"
    )
    assert exchange(client, code, verifier, resource=None).status_code == 400
    first = exchange(client, code, verifier)
    assert first.status_code == 200
    assert first["Cache-Control"] == "no-store"
    second = exchange(client, code, verifier)
    assert second.json()["error"] == "invalid_grant"
    connection = AssistantConnection.objects.get()
    assert connection.ended_at is not None and connection.ended_by is None
    assert connection.end_reason.startswith("Ended automatically")
    revoked = AuditEvent.objects.get(action="assistant.connection_revoked")
    assert revoked.object_id == str(connection.pk)
    assert not AuditEvent.objects.filter(action="assistant.connection_ended").exists()
    assert who_am_i(client, first.json()["access_token"]).status_code == 401
    assert AssistantCall.objects.filter(refusal="token_reused").exists()
    # The wrong verifier, the wrong resource and the missing resource were each recorded.
    assert AssistantCall.objects.filter(operation="token", refusal="token_refused").count() == 3


def test_refresh_tokens_rotate_and_a_reused_one_ends_the_connection(client, users, enabled):
    tokens = connect(client, users["quality"])
    token_url = reverse("assistants:token")
    refresh = {"grant_type": "refresh_token", "client_id": CLIENT_ID}
    renewed = client.post(token_url, {**refresh, "refresh_token": tokens["refresh_token"]})
    assert renewed.status_code == 200, renewed.content
    renewed = renewed.json()
    assert renewed["refresh_token"] != tokens["refresh_token"]
    assert who_am_i(client, renewed["access_token"]).status_code == 200
    reused = client.post(token_url, {**refresh, "refresh_token": tokens["refresh_token"]})
    assert reused.json()["error"] == "invalid_grant"
    assert AssistantConnection.objects.get().ended_at is not None
    assert who_am_i(client, renewed["access_token"]).status_code == 401


def test_tokens_are_stored_only_as_digests(client, users, enabled):
    tokens = connect(client, users["quality"])
    stored = list(AssistantToken.objects.values_list("digest", flat=True))
    assert tokens["access_token"] not in stored and tokens["refresh_token"] not in stored
    assert len(stored) == 2 and all(len(value) == 64 for value in stored)


def test_an_expired_access_token_is_refused(client, users, enabled):
    tokens = connect(client, users["quality"])
    AssistantToken.objects.filter(kind="access").update(expires_at=timezone.now())
    response = who_am_i(client, tokens["access_token"])
    assert response.status_code == 401
    assert 'error="invalid_token"' in response["WWW-Authenticate"]
    assert AssistantCall.objects.filter(refusal="token_expired").exists()


# The MCP endpoint


def test_a_call_without_a_token_points_the_client_at_the_metadata(client, users, enabled):
    response = client.post(MCP, "{}", content_type="application/json")
    assert response.status_code == 401
    challenge = response["WWW-Authenticate"]
    assert challenge.startswith("Bearer ")
    assert (
        'resource_metadata="https://testserver/.well-known/oauth-protected-resource/assistant/mcp"'
        in challenge
    )
    resource = client.get("/.well-known/oauth-protected-resource/assistant/mcp").json()
    assert resource["resource"] == RESOURCE
    assert resource["authorization_servers"] == ["https://testserver"]
    server = client.get("/.well-known/oauth-authorization-server").json()
    assert server["issuer"] == "https://testserver"
    assert server["code_challenge_methods_supported"] == ["S256"]
    assert server["token_endpoint_auth_methods_supported"] == ["none"]
    assert "registration_endpoint" not in server
    assert (
        client.post(
            MCP, "{}", content_type="application/json", HTTP_AUTHORIZATION="Bearer unknown"
        ).status_code
        == 401
    )
    assert AssistantCall.objects.count() == 0


def test_an_incompatible_client_is_refused_and_recorded(client, users, enabled):
    token = connect(client, users["quality"])["access_token"]
    legacy = call(
        client, token, "initialize", {"protocolVersion": "2025-06-18"}, version="2025-06-18"
    )
    assert legacy.status_code == 400
    error = legacy.json()["error"]
    assert error["code"] == -32022 and error["data"]["supported"] == [mcp.PROTOCOL_VERSION]
    old = call(client, token, "tools/list", version="2025-11-25")
    assert old.status_code == 400 and old.json()["error"]["code"] == -32022
    mismatch = call(client, token, "tools/list", headers={"HTTP_MCP_METHOD": "tools/call"})
    assert mismatch.status_code == 400 and mismatch.json()["error"]["code"] == -32020
    name = call(
        client, token, "tools/call", {"name": "who_am_i"}, headers={"HTTP_MCP_NAME": "other"}
    )
    assert name.json()["error"]["code"] == -32020
    encoded = call(
        client,
        token,
        "tools/call",
        {"name": "who_am_i"},
        headers={"HTTP_MCP_NAME": "=?base64?d2hvX2FtX2k=?="},
    )
    assert encoded.status_code == 200
    unknown = call(client, token, "resources/list")
    assert unknown.status_code == 404 and unknown.json()["error"]["code"] == -32601
    tool = call(client, token, "tools/call", {"name": "sign_disposition"})
    assert tool.json()["error"]["code"] == -32602
    assert client.get(MCP, HTTP_AUTHORIZATION=f"Bearer {token}").status_code == 405
    foreign = call(client, token, "tools/list", headers={"HTTP_ORIGIN": "https://evil.example"})
    assert foreign.status_code == 403
    assert call(client, token, "notifications/x", request_id=None).status_code == 202
    refusals = set(
        AssistantCall.objects.filter(outcome="refused").values_list("refusal", flat=True)
    )
    assert refusals == {
        "unsupported_version",
        "invalid_request",
        "unknown_method",
        "origin_refused",
    }


# Each call is checked as the person stands now


def stop_by_role_removal(users):
    assign_roles(actor=users["admin"], user=users["quality"], roles=[], reason="Synthetic end")


def stop_by_deactivation(users):
    get_user_model().objects.filter(pk=users["quality"].pk).update(is_active=False)


def stop_by_new_password(users):
    get_user_model().objects.filter(pk=users["quality"].pk).update(password_change_required=True)


def stop_by_owner(users):
    end_connection(actor=users["quality"], connection_id=AssistantConnection.objects.get().pk)


def stop_by_administrator(users):
    end_connection(
        actor=users["admin"],
        connection_id=AssistantConnection.objects.get().pk,
        reason="Synthetic withdrawal",
    )


def stop_by_role_setting(users):
    sign(users["admin"], roles=["auditor"])


def stop_by_second_factor(users):
    TOTPDevice.objects.filter(user=users["quality"]).delete()


@pytest.mark.parametrize(
    ("stop", "refusal"),
    [
        (stop_by_role_removal, "account_changed"),
        (stop_by_deactivation, "account_inactive"),
        (stop_by_new_password, "password_change_required"),
        (stop_by_owner, "connection_ended"),
        (stop_by_administrator, "connection_ended"),
        (stop_by_role_setting, "role_not_allowed"),
        (stop_by_second_factor, "second_factor_missing"),
    ],
)
def test_a_change_stops_the_next_call(client, users, enabled, stop, refusal):
    tokens = connect(client, users["quality"])
    token = tokens["access_token"]
    assert who_am_i(client, token).status_code == 200
    stop(users)
    response = who_am_i(client, token)
    assert response.status_code == 401
    assert AssistantCall.objects.order_by("-id").first().refusal == refusal
    # The refresh token, the longer-lived credential, is refused too.
    renewed = refresh(client, tokens["refresh_token"])
    assert renewed.status_code == 400 and renewed.json()["error"] == "invalid_grant"
    last = AssistantCall.objects.order_by("-id").first()
    assert (last.operation, last.refusal) == ("token.refresh", refusal)


def test_switching_access_off_ends_every_connection(client, users, enabled):
    token = connect(client, users["quality"])["access_token"]
    sign(users["admin"], enabled=False)
    assert who_am_i(client, token).status_code == 404
    connection = AssistantConnection.objects.get()
    assert connection.ended_by == users["admin"]
    assert connection.end_reason.startswith("Assistant access switched off")
    assert AuditEvent.objects.filter(action="assistant.connection_ended").count() == 1
    sign(users["admin"], enabled=True)
    assert who_am_i(client, token).status_code == 401


def test_removing_an_assistant_from_the_list_ends_its_connections(client, users, enabled):
    token = connect(client, users["quality"])["access_token"]
    other = {"client_id": "other", "name": "Other", "redirect_uris": [REDIRECT]}
    sign(users["admin"], clients=[other])
    assert AssistantConnection.objects.get().ended_at is not None
    assert who_am_i(client, token).status_code == 401


def test_an_administrator_needs_a_reason_and_others_cannot_end_a_connection(client, users, enabled):
    connect(client, users["quality"])
    connection = AssistantConnection.objects.get()
    with pytest.raises(PermissionDenied):
        end_connection(actor=users["auditor"], connection_id=connection.pk, reason="Not mine")
    with pytest.raises(ValidationError):
        end_connection(actor=users["admin"], connection_id=connection.pk, reason=" ")
    client.force_login(users["auditor"])
    assert client.get(reverse("assistants:connection_end", args=[connection.pk])).status_code == 403
    client.force_login(users["admin"])
    refused = client.post(reverse("assistants:connection_end", args=[connection.pk]), {})
    assert refused.status_code == 422
    ended = client.post(
        reverse("assistants:connection_end", args=[connection.pk]), {"reason": "Synthetic"}
    )
    assert ended.status_code == 302
    event = AuditEvent.objects.get(action="assistant.connection_ended")
    assert (event.actor, event.reason) == (users["admin"], "Synthetic")
    with pytest.raises(ValidationError, match="already ended"):
        end_connection(actor=users["admin"], connection_id=connection.pk, reason="Again")


def test_the_person_sees_and_ends_their_connection_under_account_access(client, users, enabled):
    connect(client, users["quality"])
    connection = AssistantConnection.objects.get()
    client.force_login(users["quality"])
    page = client.get(reverse("accounts:access")).content.decode()
    end_url = reverse("assistants:connection_end", args=[connection.pk])
    assert "Synthetic assistant" in page and end_url in page
    response = client.post(end_url, {})
    assert response.status_code == 302 and response["Location"] == reverse("accounts:access")
    connection.refresh_from_db()
    assert connection.ended_by == users["quality"]


# Record of calls


def test_every_call_is_recorded_without_its_content(client, users, enabled):
    tokens = connect(client, users["quality"])
    who_am_i(client, tokens["access_token"])
    rows = list(AssistantCall.objects.order_by("id"))
    assert [(r.operation, r.outcome) for r in rows] == [
        ("token", "answered"),
        ("tools/call who_am_i", "answered"),
    ]
    assert all(r.user == users["quality"] and r.client_id == CLIENT_ID for r in rows)
    text = json.dumps(list(AssistantCall.objects.values()), default=str)
    for secret in (tokens["access_token"], tokens["refresh_token"], "synthetic_quality"):
        assert secret not in text


def test_the_record_of_calls_is_append_only(client, users, enabled):
    connect(client, users["quality"])
    row = AssistantCall.objects.get()
    with pytest.raises(DatabaseError), transaction.atomic():
        AssistantCall.objects.filter(pk=row.pk).update(outcome="refused")
    with pytest.raises(DatabaseError), transaction.atomic():
        AssistantCall.objects.filter(pk=row.pk).delete()


@pytest.mark.parametrize(
    ("name", "status"),
    [("admin", 200), ("quality", 200), ("auditor", 200), ("analyst", 403), ("reviewer", 403)],
)
def test_admin_quality_and_auditor_read_the_record_of_calls(client, users, enabled, name, status):
    connect(client, users["quality"])
    client.force_login(users[name])
    response = client.get(reverse("assistants:calls"))
    assert response.status_code == status
    if status == 200:
        page = response.content.decode()
        assert "Synthetic assistant" in page and "Answered" in page
        filtered = client.get(reverse("assistants:calls"), {"outcome": "refused"})
        assert "No calls match these filters" in filtered.content.decode()


# Nothing an assistant reaches signs or changes a record


def test_no_look_up_can_reach_a_service_that_signs_or_changes_a_record(client, users, enabled):
    """Every tool, with every look-up group on; each look-up is checked further in
    test_lookups.py, test_method_evidence_lookups.py, test_sample_lookups.py,
    test_aliquot_lookups.py,
    test_sampling_plan_lookups.py, test_preparation_lookups.py, test_test_lookups.py,
    test_investigation_lookups.py, test_specification_method_lookups.py,
    test_certificate_lookups.py, test_stability_lookups.py, test_equipment_reagent_lookups.py,
    test_supplier_lookups.py, test_impact_assessment_lookups.py,
    test_nonconformance_lookups.py, test_monitoring_lookups.py,
    test_monitoring_point_lookups.py, test_trend_lookups.py and test_training_lookups.py."""
    sign(users["admin"], lookups=list(lookups.GROUPS))
    token = connect(client, users["quality"])["access_token"]
    signatures = ElectronicSignature.objects.count()
    events = AuditEvent.objects.count()
    arguments = {
        "who_am_i": {},
        "find_lot": {"number": "SYN-LOT-NONE"},
        "find_sample": {"reference": "SYN-SMP-NONE"},
        "find_aliquot": {"identifier": "SYN-SMP-NONE-A1"},
        "find_sampling_plan": {"code": "syn-plan-none"},
        "find_preparation": {"identifier": "PREP-999999"},
        "find_test": {"identifier": "T-999999"},
        "find_investigation": {"identifier": "INV-999999"},
        "find_specification": {"code": "syn-spec-none"},
        "find_method": {"code": "syn-method-none"},
        "find_method_evidence": {"identifier": "MEV-999999"},
        "find_certificate": {"number": "CoA-SYN-NONE-1"},
        "find_stability_study": {"identifier": "STB-SYN-NONE"},
        "find_equipment": {"asset_id": "EQ-SYN-NONE"},
        "find_reagent_lot": {"identifier": "RG-SYN-NONE"},
        "find_supplier": {"code": "syn-supplier-none"},
        "find_impact_assessment": {"identifier": "IA-999999"},
        "find_nonconformance": {"number": "NC-SYN-NONE"},
        "find_monitoring_sample": {"identifier": "MS-999999"},
        "find_excursion_investigation": {"identifier": "EI-999999"},
        "find_monitoring_point": {"code": "SYN-POINT-NONE"},
        "find_trend_chart": {"identifier": "TC-999999"},
        "find_trend_evaluation": {"identifier": "OOT-999999"},
        "find_training_record": {"identifier": "TRN-999999"},
        "find_qualification": {"identifier": "QUAL-999999"},
    }
    assert set(arguments) == set(lookups.TOOLS), "give each new tool valid arguments here"
    for name, tool in lookups.TOOLS.items():
        response = call(client, token, "tools/call", {"name": name, "arguments": arguments[name]})
        assert response.status_code == 200
        assert "result" in response.json(), response.json()
        assert tool.definition["annotations"]["readOnlyHint"] is True
    for method in ("server/discover", "tools/list"):
        assert call(client, token, method).status_code == 200
    assert ElectronicSignature.objects.count() == signatures
    assert AuditEvent.objects.count() == events
    # The protocol module imports no service that signs, audits or saves a record.
    source = open(mcp.__file__).read()
    for forbidden in (
        "sign_transition",
        "record_event",
        "verify_pin",
        ".save(",
        "objects.",
        "core.services",
        "quality.",
        "analytical.",
    ):
        assert forbidden not in source, forbidden


def test_the_connection_lifetimes_are_short(client, users, enabled):
    connect(client, users["quality"])
    access = AssistantToken.objects.get(kind="access")
    assert access.expires_at - access.issued_at == timedelta(minutes=15)
    refresh_token = AssistantToken.objects.get(kind="refresh")
    assert refresh_token.expires_at - refresh_token.issued_at == timedelta(hours=8)
    code = AssistantGrantCode.objects.get()
    assert (
        timedelta(0)
        < code.expires_at - AssistantConnection.objects.get().approved_at
        <= (timedelta(minutes=2, seconds=5))
    )


def test_more_token_refusals_are_recorded_against_the_connection(client, users, enabled):
    tokens = connect(client, users["quality"])
    other = refresh(client, tokens["refresh_token"], client_id="other")
    assert other.status_code in (400, 401)
    elsewhere = refresh(client, tokens["refresh_token"], resource="https://elsewhere.example/mcp")
    assert elsewhere.json()["error"] == "invalid_target"
    assert (
        AssistantCall.objects.filter(operation="token.refresh", refusal="token_refused").count()
        == 1
    )
    assert refresh(client, tokens["refresh_token"], resource=RESOURCE).status_code == 200


def test_an_expired_code_and_an_account_change_before_the_exchange_are_refused(
    client, users, enabled
):
    with_second_factor(client, users["quality"])
    verifier = secrets.token_urlsafe(48)
    code = approve(client, verifier)["code"][0]
    AssistantGrantCode.objects.update(expires_at=timezone.now())
    assert exchange(client, code, verifier).json()["error"] == "invalid_grant"
    assert AssistantCall.objects.get().refusal == "token_expired"

    code = approve(client, verifier)["code"][0]
    get_user_model().objects.filter(pk=users["quality"].pk).update(session_epoch=99)
    assert exchange(client, code, verifier).json()["error"] == "invalid_grant"
    assert AssistantCall.objects.order_by("-id").first().refusal == "account_changed"


def test_a_new_approval_replaces_the_open_connection_to_the_same_assistant(client, users, enabled):
    with_second_factor(client, users["quality"])
    approve(client, secrets.token_urlsafe(48))
    approve(client, secrets.token_urlsafe(48))
    first, second = AssistantConnection.objects.order_by("pk")
    assert first.ended_by == users["quality"] and second.ended_at is None
    assert first.end_reason == "Replaced by a new approval of the same assistant."


def test_a_listed_loopback_address_accepts_any_port(client, users, enabled):
    with_second_factor(client, users["quality"])
    url = reverse("assistants:authorize")
    moved = client.get(
        url, authorize_params("v" * 50, redirect_uri="http://127.0.0.1:50123/callback")
    )
    assert moved.status_code == 200
    for other in ("http://127.0.0.1:50123/elsewhere", "http://localhost:8765/callback"):
        assert client.get(url, authorize_params("v" * 50, redirect_uri=other)).status_code == 400


def test_refreshing_never_extends_a_connection_beyond_thirty_days(client, users, enabled):
    tokens = connect(client, users["quality"])
    AssistantConnection.objects.update(approved_at=timezone.now() - timedelta(days=30, hours=-1))
    renewed = refresh(client, tokens["refresh_token"]).json()
    latest = AssistantToken.objects.filter(kind="refresh", revoked_at=None).get()
    assert latest.expires_at <= AssistantConnection.objects.get().approved_at + timedelta(days=30)
    assert renewed["refresh_token"]


def test_a_foreign_web_origin_is_refused_and_recorded(client, users, enabled):
    token = connect(client, users["quality"])["access_token"]
    foreign = {"HTTP_ORIGIN": "https://evil.example"}
    assert call(client, token, "tools/list", headers=foreign).status_code == 403
    assert AssistantCall.objects.order_by("-id").first().refusal == "origin_refused"
    no_token = client.post(MCP, "{}", content_type="application/json", **foreign)
    assert no_token.status_code == 403
    own = {"HTTP_ORIGIN": "https://testserver"}
    assert call(client, token, "tools/list", headers=own).status_code == 200


def test_the_protocol_module_reads_and_writes_nothing():
    """What a tool can reach: mcp.py holds no model, service or database access at all."""
    import types

    reached = {
        getattr(value, "__module__", None) or getattr(value, "__name__", "")
        for value in vars(mcp).values()
        if isinstance(value, (types.ModuleType, types.FunctionType, type))
    }
    reached = {name.split(".")[0] for name in reached if name}
    assert reached <= {
        "assistants",
        "base64",
        "binascii",
        "json",
        "importlib",
        "django",
        "builtins",
    }
    assert {
        name
        for name, value in vars(mcp).items()
        if getattr(value, "__module__", "").startswith("django")
    } <= {"HttpResponse", "JsonResponse"}
    assert all(
        getattr(value, "__module__", "assistants.mcp") == "assistants.mcp"
        for name, value in vars(mcp).items()
        if getattr(value, "__module__", "").startswith("assistants")
    )


def test_another_listed_assistant_cannot_use_a_refresh_token_or_be_recorded_against_it(
    client, users, enabled
):
    second = {"client_id": "second", "name": "Second", "redirect_uris": [REDIRECT]}
    sign(users["admin"], clients=[CLIENT, second])
    tokens = connect(client, users["quality"])
    before = AssistantCall.objects.count()
    stolen = refresh(client, tokens["refresh_token"], client_id="second")
    assert stolen.json()["error"] == "invalid_grant"
    assert AssistantCall.objects.count() == before
    assert refresh(client, tokens["refresh_token"]).status_code == 200


def test_one_open_connection_per_person_and_assistant(users, enabled):
    from assistants.services import approve as open_connection

    with transaction.atomic():
        open_connection(
            user=users["quality"],
            client=CLIENT,
            scope="read",
            account_epoch=1,
            lookups=[],
            classes=[],
        )
    with pytest.raises(IntegrityError), transaction.atomic():
        AssistantConnection.objects.create(
            user=users["quality"],
            client_id=CLIENT_ID,
            client_name="Copy",
            scope="read",
            account_epoch=1,
        )


def test_a_connection_past_thirty_days_is_shown_as_expired(client, users, enabled):
    connect(client, users["quality"])
    AssistantConnection.objects.update(approved_at=timezone.now() - timedelta(days=31))
    client.force_login(users["quality"])
    assert "Expired: approve again" in client.get(reverse("accounts:access")).content.decode()
    client.force_login(users["admin"])
    assert "Expired: approve again" in client.get(reverse("assistants:access")).content.decode()


def test_redirect_addresses_admit_only_a_host_and_a_port():
    from assistants.services import redirect_matches, redirect_problem

    listed = "http://127.0.0.1:8765/callback"
    for bad in (
        "https://a.example;script-src-elem*/cb",
        "https://a.example cb/x",
        "https://a.example\n/cb",
        "https://user@a.example/cb",
        "https://a.example:/cb",
    ):
        assert redirect_problem(bad), bad
    assert redirect_problem("https://assistant.example:8443/cb") == ""
    assert redirect_problem("http://[::1]:9/cb") == ""
    for bad in (
        "http://127.0.0.1:80\n/callback",
        "http://127.0.0.1:/callback",
        "http://127.0.0.1/callback",
        "http://127.0.0.1:99999/callback",
    ):
        assert not redirect_matches(listed, bad), bad
    assert redirect_matches(listed, "http://127.0.0.1:50123/callback")
