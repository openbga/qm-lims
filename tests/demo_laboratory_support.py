"""Shared set-up for the tests of the demonstration laboratory (core/demo_laboratory)."""

from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command

from core.demo_laboratory.configuration import approve_configuration
from core.demo_laboratory.context import Context
from core.management.commands.seed_demo import DEMO_ROLES

PASSWORD = "Synthetic-seed-password-2026!"
PIN = "84621357"


def seeded_context(settings, monkeypatch, *, approve=True):
    """Seed the demo accounts and drafts as seed_demo does, then (by default) approve the
    configuration. Needs a test marked django_db(transaction=True): signing commits."""
    settings.DEBUG = True
    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)
    monkeypatch.setenv("DEMO_PIN", PIN)
    users = get_user_model()
    users.objects.create_user("bootstrap", is_superuser=True)
    call_command("seed_demo", actor="bootstrap", stdout=StringIO(), stderr=StringIO())
    people = {key: users.objects.get(username=f"demo_{key}") for key in DEMO_ROLES}
    lines = []
    ctx = Context(people=people, pins=dict.fromkeys(people, PIN), write=lines.append)
    if approve:
        approve_configuration(ctx)
    return ctx
