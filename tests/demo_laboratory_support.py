"""Shared set-up for the tests of the demonstration laboratory (core/demo_laboratory)."""

from datetime import UTC
from io import StringIO

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.utils import timezone

from core.demo_laboratory.configuration import approve_configuration
from core.demo_laboratory.context import Context
from core.management.commands.seed_demo import DEMO_ROLES

PASSWORD = "Synthetic-seed-password-2026!"
PIN = "84621357"


def about_noon(settings):
    """A deployment time zone in which it is about noon now, so that a test never sees the seed's
    day end between seeding and checking."""
    offset = 12 - timezone.now().astimezone(UTC).hour  # -11 to 12 hours east of UTC
    settings.TIME_ZONE = f"Etc/GMT{-offset:+d}" if offset else "Etc/GMT"


def seeded_context(settings, monkeypatch, *, approve=True):
    """Seed the demo accounts and drafts as seed_demo does, then (by default) approve the
    configuration. Needs a test marked django_db(transaction=True): signing commits."""
    settings.DEBUG = True
    about_noon(settings)
    monkeypatch.setenv("DEMO_PASSWORD", PASSWORD)
    monkeypatch.setenv("DEMO_PIN", PIN)
    users = get_user_model()
    users.objects.create_user("bootstrap", is_superuser=True)
    call_command("seed_demo", actor="bootstrap", stdout=StringIO(), stderr=StringIO())
    people = {
        key: users.objects.get(username=f"demo_{key}") for key in DEMO_ROLES if key != "admin"
    }
    lines = []
    ctx = Context(people=people, pins=dict.fromkeys(people, PIN), write=lines.append)
    if approve:
        approve_configuration(ctx)
    return ctx
