"""The OAuth 2.1 authorization server for listed assistants, built on authlib's grants.

Only the authorization code grant with PKCE (S256) and the refresh token grant, for public clients
that an administrator listed: no self-registration, no client secrets, no implicit or password
grant. Every request names this application's own MCP address as its resource (RFC 8707), so a
token is good for that address only. The server is made for each request because it carries the
request's own addresses and the settings in force.
"""

from datetime import timedelta

from authlib.common.urls import add_params_to_uri
from authlib.integrations.django_oauth2 import AuthorizationServer
from authlib.oauth2.rfc6749 import ClientMixin, InvalidGrantError, InvalidRequestError, grants
from authlib.oauth2.rfc6749.errors import OAuth2Error
from authlib.oauth2.rfc7636 import CodeChallenge
from django.db import transaction
from django.urls import reverse
from django.utils import timezone

from . import services
from .models import AssistantConnection, AssistantGrantCode, AssistantToken


def origin(request):
    return f"{request.scheme}://{request.get_host()}"


def resource_url(request):
    """The canonical address of the MCP server (RFC 8707 resource, RFC 9728 resource)."""
    return origin(request) + reverse("assistants:mcp")


class InvalidTargetError(OAuth2Error):
    """RFC 8707 section 2: the resource is not this server."""

    error = "invalid_target"


class ListedClient(ClientMixin):
    """An assistant from the signed list: a public client with exact redirect addresses."""

    def __init__(self, entry):
        self.client_id = entry["client_id"]
        self.name = entry["name"]
        self.redirect_uris = list(entry["redirect_uris"])

    def get_client_id(self):
        return self.client_id

    def get_default_redirect_uri(self):
        return None  # The request must name one of the listed addresses.

    def get_allowed_scope(self, scope):
        return services.SCOPE

    def check_redirect_uri(self, redirect_uri):
        return any(services.redirect_matches(listed, redirect_uri) for listed in self.redirect_uris)

    def check_client_secret(self, client_secret):
        return False

    def check_endpoint_auth_method(self, method, endpoint):
        return method == "none"

    def check_response_type(self, response_type):
        return response_type == "code"

    def check_grant_type(self, grant_type):
        return grant_type in ("authorization_code", "refresh_token")


class ResourceIndicator:
    """Require S256 PKCE and this server's MCP address as the resource of every grant."""

    def __init__(self, resource):
        self.resource = resource

    def __call__(self, grant):
        if isinstance(grant, CodeGrant):
            grant.register_hook(
                "after_validate_authorization_request_payload", self.check_authorization
            )
            grant.register_hook("after_validate_token_request", self.check_code_exchange)

    def check_authorization(self, grant, result):
        data = grant.request.payload.data
        if not data.get("code_challenge") or data.get("code_challenge_method") != "S256":
            raise InvalidRequestError("A PKCE code challenge with the S256 method is required.")
        self.check(grant.request.payload.datalist, required=True)

    def check_code_exchange(self, grant, result):
        self.check(grant.request.payload.datalist, required=True)
        if grant.request.authorization_code.resource != self.resource:
            raise InvalidGrantError("The code was issued for another resource.")

    def check(self, datalist, *, required):
        values = datalist.get("resource", [])
        if not values and not required:
            return
        if values != [self.resource]:
            raise InvalidTargetError(f"The resource must be {self.resource}.")


class CodeGrant(grants.AuthorizationCodeGrant):
    TOKEN_ENDPOINT_AUTH_METHODS = ["none"]

    def save_authorization_code(self, code, request):
        user = request.user
        client = self.server.access.client(request.client.client_id)
        with transaction.atomic():
            connection = services.approve(
                user=user,
                client=client,
                scope=request.scope,
                account_epoch=user.session_epoch,
                lookups=self.server.access.lookups,
                classes=self.server.access.classes,
            )
            AssistantGrantCode.objects.create(
                connection=connection,
                digest=services.digest(code),
                redirect_uri=request.payload.redirect_uri,
                code_challenge=request.payload.data["code_challenge"],
                code_challenge_method=request.payload.data["code_challenge_method"],
                resource=request.payload.data["resource"],
                scope=request.scope,
                expires_at=timezone.now() + timedelta(seconds=services.CODE_SECONDS),
            )

    def query_authorization_code(self, code, client):
        found = (
            AssistantGrantCode.objects.filter(
                digest=services.digest(code), connection__client_id=client.client_id
            )
            .values_list("pk", "connection_id")
            .first()
        )
        if found is None:
            return None
        # The connection first, then its rows, in the order services.end_connection locks them.
        connection = services.lock_connection(found[1])
        self.server.pending = (connection, "token")
        item = AssistantGrantCode.objects.select_for_update().get(pk=found[0])
        item.connection = connection
        if item.used_at is not None:
            # RFC 6749 section 4.1.2: a code used twice revokes what it was exchanged for.
            self.server.refuse(connection, "token", "token_reused")
            if connection.ended_at is None:
                services.revoke(connection, "An authorization code was presented a second time.")
            return None
        if item.expires_at <= timezone.now():
            self.server.refuse(connection, "token", "token_expired")
            return None
        return item

    def delete_authorization_code(self, authorization_code):
        AssistantGrantCode.objects.filter(pk=authorization_code.pk).update(used_at=timezone.now())

    def authenticate_user(self, authorization_code):
        connection = authorization_code.connection
        refused = services.refusal(
            connection.user,
            connection.client_id,
            access=self.server.access,
            connection=connection,
        )
        if refused:
            self.server.refuse(connection, "token", refused)
            raise InvalidGrantError(services.REFUSALS[refused] + ".")
        return connection.user


class RefreshGrant(grants.RefreshTokenGrant):
    TOKEN_ENDPOINT_AUTH_METHODS = ["none"]
    INCLUDE_NEW_REFRESH_TOKEN = True

    def validate_token_request(self):
        super().validate_token_request()
        ResourceIndicator(self.server.resource).check(self.request.payload.datalist, required=False)

    def authenticate_refresh_token(self, refresh_token):
        found = (
            AssistantToken.objects.filter(
                digest=services.digest(refresh_token), kind=AssistantToken.REFRESH
            )
            .values_list("pk", "connection_id")
            .first()
        )
        if found is None:
            return None
        connection = services.lock_connection(found[1])
        if connection.client_id != self.request.client.client_id:
            return None  # Another assistant's token: refused without naming this connection.
        self.server.pending = (connection, "token.refresh")
        token = AssistantToken.objects.select_for_update().get(pk=found[0])
        token.connection = connection
        if token.revoked_at is not None:
            if connection.ended_at is None:
                # A refresh token is used once; a second use means it was copied.
                self.server.refuse(connection, "token.refresh", "token_reused")
                services.revoke(connection, "A refresh token was presented a second time.")
            else:
                self.server.refuse(connection, "token.refresh", "connection_ended")
            return None
        if token.is_expired():
            self.server.refuse(connection, "token.refresh", "token_expired")
            return None
        return token

    def authenticate_user(self, refresh_token):
        connection = refresh_token.connection
        refused = services.refusal(
            connection.user,
            connection.client_id,
            access=self.server.access,
            connection=connection,
        )
        if refused:
            self.server.refuse(connection, "token.refresh", refused)
            raise InvalidGrantError(services.REFUSALS[refused] + ".")
        return connection.user

    def revoke_old_credential(self, refresh_token):
        AssistantToken.objects.filter(pk=refresh_token.pk).update(revoked_at=timezone.now())


class Issuer:
    """RFC 9207: name this server in every authorization response, errors included."""

    def __init__(self, issuer):
        self.issuer = issuer

    def __call__(self, server):
        server.register_hook("after_create_authorization_response", self.add)

    def add(self, server, response):
        if response.has_header("Location"):
            response["Location"] = add_params_to_uri(response["Location"], {"iss": self.issuer})
        return response


class Server(AuthorizationServer):
    def __init__(self, request, access=None):
        super().__init__(client_model=None, token_model=None)
        self.issuer = origin(request)
        self.resource = resource_url(request)
        self.access = access or services.current_access()
        self.pending = None  # (connection, operation) once a token request names a connection
        self.recorded = False
        self.load_config(
            {
                "access_token_generator": True,
                "refresh_token_generator": True,
                "token_expires_in": {
                    "authorization_code": services.ACCESS_SECONDS,
                    "refresh_token": services.ACCESS_SECONDS,
                },
            }
        )
        resource = ResourceIndicator(self.resource)
        self.register_grant(CodeGrant, [CodeChallenge(required=True), resource])
        self.register_grant(RefreshGrant)
        self.issuer_parameter = Issuer(self.issuer)
        self.register_extension(self.issuer_parameter)

    def query_client(self, client_id):
        entry = self.access.client(client_id) if self.access.enabled else None
        return ListedClient(entry) if entry else None

    def save_token(self, token, request):
        if getattr(request, "authorization_code", None) is not None:
            connection, operation = request.authorization_code.connection, "token"
        else:
            connection, operation = request.refresh_token.connection, "token.refresh"
        connection = AssistantConnection.objects.get(pk=connection.pk)
        services.store_tokens(connection, token)
        services.record_call(
            user=connection.user,
            client_id=connection.client_id,
            connection=connection,
            operation=operation,
        )

    def handle_error_response(self, request, error):
        """Record a refused token request that names a connection, once, whatever the error
        (a wrong verifier, redirect address, resource, client or scope)."""
        if self.pending is not None and not self.recorded:
            connection, operation = self.pending
            self.refuse(connection, operation, "token_refused")
        return super().handle_error_response(request, error)

    def refuse(self, connection, operation, reason):
        self.recorded = True
        services.record_call(
            user=connection.user,
            client_id=connection.client_id,
            connection=connection,
            operation=operation,
            refused=reason,
        )

    def metadata(self):
        """RFC 8414 authorization server metadata."""
        base = self.issuer
        return {
            "issuer": base,
            "authorization_endpoint": base + reverse("assistants:authorize"),
            "token_endpoint": base + reverse("assistants:token"),
            "response_types_supported": ["code"],
            "response_modes_supported": ["query"],
            "grant_types_supported": ["authorization_code", "refresh_token"],
            "code_challenge_methods_supported": ["S256"],
            "token_endpoint_auth_methods_supported": ["none"],
            "scopes_supported": [services.SCOPE],
            "authorization_response_iss_parameter_supported": True,
            "client_id_metadata_document_supported": False,
        }
