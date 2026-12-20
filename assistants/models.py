"""AI assistant access (MCP): signed settings, connections, their tokens and the record of calls.

A connection is one person's approval of one listed assistant. The tokens issued for it are
random values of at least 250 bits, so only their SHA-256 is stored, as with recovery codes; the
values themselves are given once to the assistant and never kept. The record of calls is
append-only (migration 0002) and never holds the content of a request or of an answer.
"""

from datetime import timedelta

from django.conf import settings
from django.db import models
from django.utils import timezone


class AssistantAccess(models.Model):
    """The laboratory's assistant access settings: one row, changed with a signature.

    Every version is kept in the signed audit events of this row (core.services.sign_transition
    stores the values before and after and the signed content). ``clients`` lists the assistants
    an administrator allows, each {"client_id", "name", "redirect_uris"}; ``roles`` lists the
    laboratory roles whose members may connect one; ``lookups`` lists the look-up groups switched
    on (assistants.lookups.GROUPS) and ``classes`` the classes of fields beyond the record facts
    (assistants.lookups.CLASSES). All are empty at the start and access is off.
    """

    enabled = models.BooleanField(default=False)
    roles = models.JSONField(default=list, blank=True)
    clients = models.JSONField(default=list, blank=True)
    second_factor_required = models.BooleanField(default=True)
    lookups = models.JSONField(default=list, blank=True)
    classes = models.JSONField(default=list, blank=True)
    revision = models.PositiveIntegerField(default=1)

    class Meta:
        constraints = [
            models.CheckConstraint(condition=models.Q(id=1), name="single_assistant_access"),
        ]

    def __str__(self):
        return "Assistant access"

    def client(self, client_id):
        """The listed assistant with this client ID, or None."""
        return next((c for c in self.clients if c.get("client_id") == client_id), None)


# However often it refreshes, an assistant needs the person's approval again after this.
CONNECTION_DAYS = 30


class AssistantConnection(models.Model):
    """One person's approval of one listed assistant, until it is ended.

    ``account_epoch`` is the account's session generation at approval: a later security change to
    the account (a role, the password, the second factor, deactivation) stops the connection, as it
    ends the person's browser sessions.
    """

    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="assistant_connections"
    )
    client_id = models.CharField(max_length=255)
    client_name = models.CharField(max_length=80)
    scope = models.CharField(max_length=100)
    account_epoch = models.PositiveIntegerField()
    approved_at = models.DateTimeField(default=timezone.now)
    last_call_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)
    # Who ended it; empty for an automatic end (a used code or refresh token presented again).
    ended_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="+",
    )
    end_reason = models.TextField(blank=True)

    class Meta:
        indexes = [models.Index(fields=["user", "ended_at"])]
        constraints = [
            # One open connection per person and assistant; a new approval replaces it.
            models.UniqueConstraint(
                fields=["user", "client_id"],
                condition=models.Q(ended_at__isnull=True),
                name="assistant_connection_open_once",
            ),
            models.CheckConstraint(
                condition=models.Q(ended_by__isnull=True) | models.Q(ended_at__isnull=False),
                name="assistant_connection_ended_by_when_ended",
            ),
        ]

    def __str__(self):
        return f"{self.client_name} for {self.user}"

    @property
    def open(self):
        return self.ended_at is None

    @property
    def lapsed(self):
        """Past its 30 days: no refresh is issued any more; the person must approve again."""
        return self.approved_at + timedelta(days=CONNECTION_DAYS) <= timezone.now()


class AssistantGrantCode(models.Model):
    """A one-time authorization code for a connection just approved (RFC 6749 section 4.1).

    The code is bound to the assistant, the redirect address, the PKCE challenge and the resource
    it was approved for, and expires within minutes.
    """

    connection = models.ForeignKey(
        AssistantConnection, on_delete=models.PROTECT, related_name="codes"
    )
    digest = models.CharField(max_length=64, unique=True)
    redirect_uri = models.TextField()
    code_challenge = models.CharField(max_length=128)
    code_challenge_method = models.CharField(max_length=10)
    resource = models.TextField()
    scope = models.CharField(max_length=100)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)

    # authlib's AuthorizationCodeMixin
    def get_redirect_uri(self):
        return self.redirect_uri

    def get_scope(self):
        return self.scope


class AssistantToken(models.Model):
    """An access or refresh token issued for a connection; refresh tokens are used once."""

    ACCESS = "access"
    REFRESH = "refresh"
    KINDS = [(ACCESS, "Access"), (REFRESH, "Refresh")]

    connection = models.ForeignKey(
        AssistantConnection, on_delete=models.PROTECT, related_name="tokens"
    )
    kind = models.CharField(max_length=10, choices=KINDS)
    digest = models.CharField(max_length=64, unique=True)
    scope = models.CharField(max_length=100)
    issued_at = models.DateTimeField()
    expires_at = models.DateTimeField()
    revoked_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        indexes = [models.Index(fields=["connection", "revoked_at"])]

    # authlib's TokenMixin, used by the refresh grant
    def check_client(self, client):
        return self.connection.client_id == client.get_client_id()

    def get_scope(self):
        return self.scope

    def get_expires_in(self):
        return int((self.expires_at - self.issued_at).total_seconds())

    def is_expired(self):
        return self.expires_at <= timezone.now()

    def is_revoked(self):
        return self.revoked_at is not None


class AssistantCall(models.Model):
    """One call or refusal on the assistant server: who, which assistant, what and the outcome.

    Append-only. It never holds a token, the arguments of a call or what was answered.
    """

    ANSWERED = "answered"
    REFUSED = "refused"
    OUTCOMES = [(ANSWERED, "Answered"), (REFUSED, "Refused")]

    occurred_at = models.DateTimeField(default=timezone.now)
    user = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="assistant_calls"
    )
    client_id = models.CharField(max_length=255)
    client_name = models.CharField(max_length=80, blank=True)
    connection = models.ForeignKey(
        AssistantConnection,
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="calls",
    )
    operation = models.CharField(max_length=80)
    outcome = models.CharField(max_length=10, choices=OUTCOMES)
    refusal = models.CharField(max_length=40, blank=True)

    class Meta:
        ordering = ["-occurred_at", "-id"]
        indexes = [
            models.Index(fields=["occurred_at"], name="assistants_call_occurred_idx"),
            models.Index(fields=["user", "occurred_at"]),
        ]
