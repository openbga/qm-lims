"""Synthetic demonstration fixtures, created through the application's public services.

For development (DEBUG) and for a deployment that declares itself a demonstration with
ALLOW_DEMO_RESET=true. Never for a database where a laboratory keeps its records.
"""

import os
import shlex
from getpass import getpass

from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.hashers import check_password
from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management import call_command
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.db.models import Q
from django.views.decorators.debug import sensitive_variables

from accounts.administration import lock_credentials
from accounts.announcements import ROLE as ANNOUNCEMENT_ROLE
from accounts.announcements import change_announcement, current_announcement
from accounts.models import LoginAnnouncement
from accounts.services import ROLES, provision_account
from core.management.commands.seed_rules import SEED_REASON
from core.models import AuditEvent, PINCredential, RuleSet
from core.services import set_pin
from quality.models import Lot
from suppliers.models import Supplier
from suppliers.services import create_supplier

MARKER = "Synthetic seed_demo account; development only."
DEMO_ROLES = {role: role for role in ROLES} | {"config_author": "quality"}
# Synthetic suppliers for the register, so a demonstration lot can name where it came from.
SUPPLIERS = (
    ("sup-syn-001", "Synthetic Ingredients Supply", "Sampletown, Exampleland"),
    ("sup-syn-002", "Example Packaging Works", "Testville, Exampleland"),
)
SUPPLIER_REASON = "Synthetic demonstration supplier; not a qualified supplier."
SEGMENTS = ("pharma", "supplement", "food", "chemical", "device")
ANNOUNCEMENT_TITLE = "Demonstration accounts"
ANNOUNCEMENT_REASON = "Synthetic demo accounts published by seed_demo --publish-accounts."
LOCK_REASON = (
    "Published in the sign-in announcement by seed_demo --publish-accounts; anyone can sign in "
    "to this account."
)
# What each published account is for, in the order of the work.
PUBLISHED_USES = {
    "demo_analyst": "Receive lots and samples, record observations and batch QC",
    "demo_reviewer": "Review records and results",
    "demo_quality": "Approve configuration and make QC disposition decisions",
    "demo_config_author": "Draft configuration for `demo_quality` to approve",
    "demo_auditor": "Read records and the audit history",
}


def demo_deployment():
    """Whether this deployment declares itself a demonstration that may be seeded and reset.

    ALLOW_DEMO_RESET=true belongs on a demonstration's reset job only, never where a laboratory
    keeps its records.
    """
    return os.environ.get("ALLOW_DEMO_RESET", "").lower() == "true"


def reset_note():
    """The announcement's last sentence, for a deployment with a scheduled reset_demo."""
    return " ".join(os.environ.get("DEMO_RESET_NOTE", "").split())


def _secret(name, prompt):
    return os.environ.get(name) or getpass(prompt)


def _pin(name, prompt):
    value = _secret(name, prompt)
    if not value.isascii() or not value.isdigit() or not 8 <= len(value) <= 32:
        raise CommandError(f"{name} must contain 8–32 ASCII digits.")
    return value


def _announcement_text(accounts, password, pin, note=""):
    order = list(PUBLISHED_USES)
    accounts = sorted(
        accounts, key=lambda row: (order.index(row[0]) if row[0] in order else len(order), row[0])
    )
    rows = "\n".join(
        f"| `{username}` | {roles} | {PUBLISHED_USES.get(username, '—')} |"
        for username, roles in accounts
    )
    return (
        "Public demonstration with synthetic data. Sign in as:\n\n"
        f"| Username | Role | Use it to |\n|---|---|---|\n{rows}\n\n"
        f"Password for each\n\n```\n{password}\n```\n\n"
        f"Signature PIN for each, asked when signing a record\n\n```\n{pin}\n```\n\n"
        "A record cannot be reviewed or approved by the account that created it; "
        "use another account for that step.\n\n"
        "Do not enter real data. Anyone can use these accounts." + (f" {note}" if note else "")
    )


def check_publishable(password, pin, note):
    """Refuse, before anything is written, what the announcement cannot show."""
    # The announcement shows the password on a line of its own inside a code fence.
    if (
        password != password.strip()
        or "\n" in password
        or "\r" in password
        or password.startswith("```")
    ):
        raise CommandError("DEMO_PASSWORD cannot be shown exactly in the announcement.")
    rows = [(username, "Reviewer") for username in PUBLISHED_USES]
    if len(_announcement_text(rows, password, pin, note)) > LoginAnnouncement.BODY_LIMIT:
        raise CommandError("The announcement would be too long. Shorten DEMO_RESET_NOTE.")


class Command(BaseCommand):
    help = (
        "Seed synthetic demo accounts and draft presets (DEBUG, or a demonstration deployment "
        "with ALLOW_DEMO_RESET=true); never reset credentials."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--actor", required=True, help="Existing account administrator username"
        )
        parser.add_argument(
            "--journey",
            action="store_true",
            help="Approve the seeded configuration and seed the demonstration laboratory: "
            "synthetic lots, tests, stability, monitoring and laboratory records at every step",
        )
        parser.add_argument(
            "--publish-accounts",
            action="store_true",
            help="Show the demo accounts that cannot change the sign-in announcement, with "
            "their password and signature PIN, in that announcement",
        )

    def handle(self, *args, **options):
        if not settings.DEBUG and not demo_deployment():
            raise CommandError(
                "seed_demo is available only with DEBUG=true, or on a demonstration deployment "
                "that sets ALLOW_DEMO_RESET=true."
            )
        from workspaces.models import Laboratory

        if Laboratory.objects.exists():
            raise CommandError("Use a separate demonstration database without registered labs.")
        users = get_user_model()
        try:
            actor = users.objects.get(username=options["actor"], is_active=True)
        except users.DoesNotExist as exc:
            raise CommandError("An existing active account administrator is required.") from exc
        has_admin_role = actor.groups.filter(name="admin").exists()
        if not actor.is_superuser and not has_admin_role:
            raise CommandError("The actor must be an account administrator.")
        if not has_admin_role:
            bootstrap = shlex.join(
                [
                    "python",
                    "manage.py",
                    "assign_roles",
                    actor.username,
                    "admin",
                    "--actor",
                    actor.username,
                    "--reason",
                    "Bootstrap account administration",
                ]
            )
            self.stderr.write(
                self.style.WARNING(
                    "The seed actor has no admin laboratory role. Superuser status permits "
                    "this command but grants no laboratory role; seeding does not assign one "
                    f"to the actor. For initial bootstrap, run: {bootstrap}\n"
                    "assign_roles replaces the complete role set; include every intended role."
                )
            )
        existing = {}
        # Preflight the entire namespace before creating anything. An audit marker, rather than
        # a username prefix alone, establishes that this command created an account.
        for role in sorted(DEMO_ROLES):
            username = f"demo_{role}"
            user = users.objects.filter(username=username).first()
            if user:
                if not AuditEvent.objects.filter(
                    object_type="accounts.user",
                    object_id=str(user.pk),
                    action="account.created",
                    reason=MARKER,
                ).exists():
                    raise CommandError(f"Refusing non-demo account collision: {username}.")
                existing[role] = user
        known_authors = {
            user.pk for key, user in existing.items() if key in {"admin", "config_author"}
        }
        for rule in RuleSet.objects.filter(code__in=SEGMENTS):
            seeded = AuditEvent.objects.filter(
                object_type="core.ruleset",
                object_id=str(rule.pk),
                action="rule.created",
                actor_id=rule.author_id,
                reason=SEED_REASON,
            ).exists()
            if rule.author_id not in known_authors or not seeded:
                raise CommandError(f"Refusing non-demo rule-set collision: {rule.code}.")
        for supplier in Supplier.objects.filter(code__in=[code for code, _, _ in SUPPLIERS]):
            seeded = AuditEvent.objects.filter(
                object_type="suppliers.supplier",
                object_id=str(supplier.pk),
                action="supplier.created",
                actor_id=supplier.created_by_id,
                reason=SUPPLIER_REASON,
            ).exists()
            if supplier.created_by_id not in known_authors or not seeded:
                raise CommandError(f"Refusing non-demo supplier collision: {supplier.code}.")
        from core.demo_laboratory import FIRST_LOT

        analyst = existing.get("analyst")
        lot = Lot.objects.filter(number=FIRST_LOT).first()
        if lot and (analyst is None or lot.created_by_id != analyst.pk):
            raise CommandError("Refusing non-demo lot collision.")
        publish = options["publish_accounts"]
        if publish and current_announcement().body:
            # An administrator's text is never replaced, and no credential is asked for.
            self.stdout.write("The sign-in announcement already has text; it was left unchanged.")
            publish = False
        password = pin = None
        if publish or len(existing) != len(DEMO_ROLES):
            password = _secret("DEMO_PASSWORD", "Synthetic demo login password: ")
            pin = _pin("DEMO_PIN", "Synthetic demo signature PIN: ")
        # demo_admin shares the demo credentials unless its own are supplied. Publishing requires
        # its own: published credentials must not open an account that can change the announcement.
        admin_password = os.environ.get("DEMO_ADMIN_PASSWORD") or password
        admin_pin = os.environ.get("DEMO_ADMIN_PIN") or pin
        if publish:
            if "admin" not in existing:
                admin_password = _secret(
                    "DEMO_ADMIN_PASSWORD", "Synthetic demo administrator login password: "
                )
            admin_pin = _pin("DEMO_ADMIN_PIN", "Synthetic demo administrator signature PIN: ")
            if admin_pin == pin or ("admin" not in existing and admin_password == password):
                raise CommandError(
                    "demo_admin needs a password and PIN different from the published accounts."
                )
            check_publishable(password, pin, reset_note())
        try:
            with transaction.atomic():
                for role in sorted(DEMO_ROLES):
                    if role not in existing:
                        secret, code = (
                            (admin_password, admin_pin) if role == "admin" else (password, pin)
                        )
                        user = provision_account(
                            actor=actor,
                            username=f"demo_{role}",
                            password=secret,
                            first_name="Synthetic",
                            last_name=role.title(),
                            roles=[DEMO_ROLES[role]],
                            reason=MARKER,
                        )
                        set_pin(actor=user, pin=code, password=secret)
                        existing[role] = user
                call_command(
                    "seed_rules", actor=existing["config_author"].username, stdout=self.stdout
                )
                # Catalog authoring is scientific quality authority, not account administration.
                # This command creates drafts only; their author cannot independently approve them.
                call_command(
                    "seed_qc_profiles", actor=existing["config_author"].username, stdout=self.stdout
                )
                # The register names suppliers; it does not qualify them.
                for code, name, location in SUPPLIERS:
                    if not Supplier.objects.filter(code=code).exists():
                        create_supplier(
                            actor=existing["config_author"],
                            code=code,
                            name=name,
                            location=location,
                            reason=SUPPLIER_REASON,
                        )
            # Published accounts are locked first: a laboratory step that fails never leaves
            # accounts whose credentials are public open to a change of password or PIN.
            if publish:
                self.publish_accounts(existing, password, pin, admin_pin)
            if options["journey"]:
                self.seed_journey(existing, pin)
        except (PermissionDenied, ValidationError, ValueError) as exc:
            # Domain validation messages never include supplied credentials.
            raise CommandError(" ".join(getattr(exc, "messages", [str(exc)]))) from exc
        self.stdout.write(
            self.style.SUCCESS(
                "Synthetic demo ready. Existing credentials and records were preserved. "
                "Accounts: " + ", ".join(f"demo_{role}" for role in sorted(DEMO_ROLES))
            )
        )

    def publish_accounts(self, people, password, pin, admin_pin):
        """Announce the demo accounts that cannot change the announcement, signed by demo_admin.

        Nothing is published unless every listed account accepts the credentials shown and no
        administrator (the admin role, which changes the announcement, or a superuser, who can
        take that role) accepts either of them. The listed accounts can no longer change their
        own password or PIN.
        """
        users = get_user_model()
        managers = list(
            users.objects.filter(is_active=True)
            .filter(Q(groups__name=ANNOUNCEMENT_ROLE) | Q(is_superuser=True))
            .distinct()
        )
        listed = list(
            users.objects.filter(pk__in=[user.pk for user in people.values()], is_active=True)
            .exclude(pk__in=[user.pk for user in managers])
            .order_by("username")
        )
        if not listed:
            raise CommandError("Every demo account is an administrator; none can be published.")

        def accepts(user):
            credential = PINCredential.objects.filter(user=user).first()
            return (
                check_password(password, user.password),
                credential is not None and check_password(pin, credential.encoded),
            )

        for user in listed:
            if accepts(user) != (True, True):
                raise CommandError(
                    f"{user.username} does not accept the password and PIN to publish. "
                    "Nothing was published."
                )
        for user in managers:
            if any(accepts(user)):
                raise CommandError(
                    f"{user.username} is an administrator and accepts a credential that "
                    "would be published. Give it a different password and PIN, then run "
                    "again. Nothing was published."
                )
        accounts = [
            (
                user.username,
                ", ".join(name.title() for name in sorted(g.name for g in user.groups.all()))
                or "No role",
            )
            for user in listed
        ]
        # Anyone can sign in to the listed accounts, so none may change its password or PIN.
        lock_credentials(actor=people["admin"], users=listed, reason=LOCK_REASON)
        change_announcement(
            actor=people["admin"],
            pin=admin_pin,
            expected_revision=current_announcement().revision,
            title=ANNOUNCEMENT_TITLE,
            body=_announcement_text(accounts, password, pin, reset_note()),
            published=True,
            reason=ANNOUNCEMENT_REASON,
        )
        self.stdout.write(
            "Sign-in announcement published for: " + ", ".join(username for username, _ in accounts)
        )

    @sensitive_variables()
    def seed_journey(self, people, pin):
        """Approve the seeded configuration and seed the demonstration laboratory, once.

        Each step signs and commits on its own (a PIN is verified outside any transaction), so
        this runs after the accounts and drafts are committed.
        """
        from core.demo_laboratory import Context, seed_laboratory, seeded

        if seeded(people["analyst"]):
            self.stdout.write("The demonstration laboratory is already seeded; left unchanged.")
            return
        signers = [people[key] for key in ("analyst", "reviewer", "quality", "config_author")]
        if PINCredential.objects.filter(user__in=signers).count() != len(signers):
            raise CommandError("Enroll the demo accounts' signature PINs first.")
        pin = pin or _pin("DEMO_PIN", "Existing demo signature PIN: ")
        # demo_admin signs nothing here, so its private PIN is not passed on.
        workers = {key: user for key, user in people.items() if key != "admin"}
        try:
            seed_laboratory(
                Context(people=workers, pins=dict.fromkeys(workers, pin), write=self.stdout.write)
            )
        except PermissionDenied, ValidationError, ValueError:
            raise
        except Exception as exc:
            # Services raise fixed messages; no credential is part of them.
            raise CommandError(
                f"The demonstration laboratory stopped part way: {type(exc).__name__}: {exc}"
            ) from exc
        self.stdout.write(
            "Synthetic demonstration laboratory seeded: work waits at every step for the "
            "demo accounts."
        )
