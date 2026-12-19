"""Receive a lot from a local goods receipt or production order."""

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.management.base import CommandError

from quality import erp
from workspaces.commands import LaboratoryCommand


class Command(LaboratoryCommand):
    help = "Receive one new lot into quarantine from a local oq.erp-lot/1 JSON file."

    def add_arguments(self, parser):
        parser.add_argument("--operator", required=True, help="Your active analyst username.")
        parser.add_argument("--reason", required=True, help="Why the lot is received.")
        parser.add_argument("--input", required=True, help="Local UTF-8 JSON receipt file.")

    def handle(self, *args, **options):
        try:
            actor = erp.operator_of(options["operator"], "analyst")
            lot = erp.import_lot(
                actor=actor, content=erp.read_file(options["input"]), reason=options["reason"]
            )
        except OSError as exc:
            raise CommandError("Could not read the local receipt file.") from exc
        except PermissionDenied as exc:
            raise CommandError(str(exc)) from exc
        except ValidationError as exc:
            raise CommandError(" ".join(exc.messages)) from exc
        self.stdout.write(self.style.SUCCESS(f"Lot {lot.number} received in quarantine."))
