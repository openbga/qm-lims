from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import connection, transaction
from django.db.migrations.recorder import MigrationRecorder

from accounts.administration import account_lock, reason_required
from core.audit import record_event
from workspaces.models import Laboratory, Site
from workspaces.schemas import migrate_lab, schema_changes, search_path


class Command(BaseCommand):
    help = (
        "Register the original lab (--primary) or prepare an empty additional lab. Grants no roles."
    )

    def add_arguments(self, parser):
        for field in ("site", "site-name", "code", "name", "actor", "reason"):
            parser.add_argument("--" + field, required=True)
        parser.add_argument("--primary", action="store_true")

    @schema_changes()
    def handle(self, **options):
        try:
            lab = self.register(options)
        except ValidationError as error:
            raise CommandError(" ".join(error.messages)) from error
        if not lab.primary:
            migrate_lab(lab)
        self.stdout.write(f"Ready: {lab} {lab.url}")

    @transaction.atomic
    def register(self, options):
        account_lock()
        reason_required(options["reason"])
        actor = (
            get_user_model()
            .objects.select_for_update(of=("self",))
            .filter(username=options["actor"], is_active=True, groups__name="admin")
            .first()
        )
        if not actor:
            raise CommandError("Name an active account administrator.")
        primary = options["primary"]
        if primary == Laboratory.objects.filter(primary=True).exists():
            raise CommandError(
                "Register the original laboratory first, exactly once, with --primary."
            )
        site = Site.objects.filter(code=options["site"]).first()
        if site is None:
            site = Site(code=options["site"], name=options["site_name"].strip())
            site.full_clean()
            site.save()
        elif site.name != options["site_name"].strip():
            raise CommandError("Site code and name do not match.")
        lab = Laboratory(
            site=site,
            code=options["code"],
            name=options["name"].strip(),
            primary=primary,
            ready=primary,
        )
        lab.full_clean()
        lab.save()
        if not primary:
            # Persist the directory entry and its own empty schema together. Never adopt
            # an orphaned schema or create an empty replacement for a lost laboratory.
            with connection.cursor() as cursor:
                cursor.execute("SELECT to_regnamespace(%s)", [lab.schema])
                if cursor.fetchone()[0]:
                    raise CommandError("Unexpected existing laboratory schema. Check the restore.")
                cursor.execute(f"CREATE SCHEMA {lab.schema}")
            with search_path(lab.schema):
                MigrationRecorder(connection).ensure_schema()
        record_event(
            actor=actor,
            obj=lab,
            action="laboratory.registered",
            reason=options["reason"],
            after={**lab.identity(), "primary": primary},
        )
        return lab
