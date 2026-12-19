"""Prepare a signed lot decision for a downstream system."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management.base import CommandError

from quality import erp
from workspaces.commands import LaboratoryCommand


class Command(LaboratoryCommand):
    help = "Write one verified signed release or rejection to a new local JSON file."

    def add_arguments(self, parser):
        parser.add_argument("--operator", required=True, help="Your active quality username.")
        parser.add_argument("--reason", required=True, help="Why this decision is exported.")
        parser.add_argument("--lot", required=True, help="Exact lot number.")
        parser.add_argument("--output", required=True, help="New local output file.")

    def handle(self, *args, **options):
        try:
            digest = erp.export_decision(
                actor=erp.operator_of(options["operator"], "quality"),
                number=options["lot"],
                reason=options["reason"],
                output=options["output"],
            )
        except OSError as exc:
            raise CommandError(
                "Could not publish a new local decision file. Check the destination."
            ) from exc
        except PermissionDenied as exc:
            raise CommandError(str(exc)) from exc
        except ValidationError as exc:
            raise CommandError(" ".join(exc.messages)) from exc
        self.stdout.write(self.style.SUCCESS(f"Decision exported. SHA-256 {digest}"))
