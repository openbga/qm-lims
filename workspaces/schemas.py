from contextlib import contextmanager
from contextvars import ContextVar

from django.apps import apps
from django.core.management.base import CommandError
from django.db import connection, transaction
from django.db.migrations.executor import MigrationExecutor
from django.db.migrations.recorder import MigrationRecorder

from .models import Laboratory

migrating_lab = ContextVar("migrating_lab", default=False)
SHARED_APPS = {"accounts", "auth", "contenttypes", "admin", "otp_totp", "sessions", "workspaces"}


def shared(app, model):
    return app in SHARED_APPS or (app, model) == ("core", "pincredential")


class LabMigrationRouter:
    def allow_migrate(self, db, app_label, model_name=None, **hints):
        if migrating_lab.get() and shared(app_label, model_name):
            return False
        return None


active_lab = ContextVar("active_lab", default=None)


def current_laboratory():
    """The verified request/job scope, or the registered lab at the original URLs."""
    return active_lab.get() or (
        Laboratory.objects.filter(primary=True, ready=True).select_related("site").first()
    )


@contextmanager
def schema_changes():
    """One operator at a time, including migrations that must run outside atomic()."""
    with connection.cursor() as cursor:
        cursor.execute("SELECT current_schema()")
        if cursor.fetchone()[0] != "public":
            raise CommandError("Run on the original database with public as the current schema.")
        cursor.execute("SELECT pg_try_advisory_lock(hashtext('qm-lims:lab-migrations'))")
        if not cursor.fetchone()[0]:
            raise CommandError("A laboratory schema change is already running.")
    try:
        yield
    finally:
        with connection.cursor() as cursor:
            cursor.execute("SELECT pg_advisory_unlock(hashtext('qm-lims:lab-migrations'))")


@contextmanager
def search_path(path):
    """Never silently reconnect to the default lab partway through a request."""
    with connection.cursor() as cursor:
        cursor.execute("SHOW search_path")
        previous = cursor.fetchone()[0]
        cursor.execute("SELECT set_config('search_path', %s, false)", [path])
    original = connection.connection

    def same_connection(execute, sql, params, many, context):
        if connection.connection is not original:
            raise RuntimeError("Laboratory connection changed. Retry the request.")
        return execute(sql, params, many, context)

    try:
        with connection.execute_wrapper(same_connection):
            yield
    finally:
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT set_config('search_path', %s, false)", [previous])
        except Exception:
            connection.close()
            raise


@contextmanager
def workspace(lab):
    """Additional labs never search public, even if a table is missing."""
    if lab.primary or not lab.ready or active_lab.get() is not None:
        raise ValueError("Expected a ready additional laboratory.")
    with search_path(f"{lab.schema}, oq_directory"):
        with connection.cursor() as cursor:
            cursor.execute("SELECT current_schema()")
            if cursor.fetchone()[0] != lab.schema:
                raise RuntimeError("Laboratory schema unavailable.")
        token = active_lab.set(lab)
        try:
            yield
        finally:
            active_lab.reset(token)


def _directory_views(cursor):
    # Keep public (the original lab) out of the runtime path. Only these shared tables
    # are reachable through the additional labs' unqualified ORM queries.
    cursor.execute("CREATE SCHEMA IF NOT EXISTS oq_directory")
    for model in apps.get_models(include_auto_created=True):
        meta = model._meta
        if not shared(meta.app_label, meta.model_name) or meta.db_table == "accounts_user_groups":
            continue
        if meta.managed and not meta.proxy:
            table = connection.ops.quote_name(meta.db_table)
            cursor.execute(
                f"CREATE OR REPLACE VIEW oq_directory.{table} AS SELECT * FROM public.{table}"
            )


def migrate_lab(lab):
    """Operator-only. Run the release's real migrations with independent migration history."""
    if lab.primary or connection.in_atomic_block:
        raise CommandError("Migrate an additional lab outside a transaction.")
    # The migration recorder is created atomically with the registration. Never
    # synthesize a fresh history for a lab missing from a partial database restore.
    with search_path(lab.schema):
        recorder = MigrationRecorder(connection)
        if not recorder.has_table() or (lab.ready and not recorder.applied_migrations()):
            raise CommandError(
                f"Missing migration history for {lab.code}. Check the database restore."
            )
    Laboratory.objects.filter(pk=lab.pk).update(ready=False)
    # Only DDL runs with public on the path, to target shared FK constraints at real
    # tables. The migration router leaves their ownership with the primary migration.
    with search_path(f"{lab.schema}, public"):
        token = migrating_lab.set(True)
        try:
            executor = MigrationExecutor(connection)
            executor.loader.check_consistent_history(connection)
            executor.migrate(executor.loader.graph.leaf_nodes())
        finally:
            migrating_lab.reset(token)
    with transaction.atomic(), connection.cursor() as cursor:
        _directory_views(cursor)
        # All existing user.groups and groups__name checks, including service and
        # candidate queries, see exactly this lab's roles. No writable membership view.
        cursor.execute(f"""CREATE OR REPLACE VIEW {lab.schema}.accounts_user_groups AS
            SELECT a.id, a.user_id, a.group_id FROM public.workspaces_assignment a
            JOIN public.auth_group g ON g.id = a.group_id
            WHERE a.lab_id = {int(lab.pk)}
              AND g.name IN ('analyst','quality','reviewer','auditor')""")
        cursor.execute(
            """SELECT relname FROM pg_class WHERE relnamespace = %s::regnamespace
                       AND relkind IN ('r', 'p')""",
            [lab.schema],
        )
        local = {row[0] for row in cursor.fetchall()}
        expected = {
            m._meta.db_table
            for m in apps.get_models(include_auto_created=True)
            if m._meta.managed
            and not m._meta.proxy
            and not shared(m._meta.app_label, m._meta.model_name)
        }
        if expected - local:
            raise CommandError(f"Missing laboratory tables: {sorted(expected - local)}")
        cursor.execute(
            """SELECT conname FROM pg_constraint c
            JOIN pg_class target ON target.oid = c.confrelid
            WHERE c.contype = 'f' AND c.connamespace = %s::regnamespace
              AND target.relnamespace <> %s::regnamespace AND target.relname = ANY(%s)""",
            [lab.schema, lab.schema, sorted(expected)],
        )
        if cursor.fetchall():
            raise CommandError("A scientific foreign key crosses laboratories.")
        Laboratory.objects.filter(pk=lab.pk).update(ready=True)
        lab.ready = True
