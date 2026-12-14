from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from nonconformances.handoff import deliver_waiting


class Command(BaseCommand):
    help = "Deliver due OpenBGA Lab Ops nonconformance requests."

    def handle(self, *args, **options):
        try:
            count = deliver_waiting()
        except ValidationError as exc:
            raise CommandError(exc.messages[0]) from None
        self.stdout.write(f"Processed {count} Lab Ops delivery attempt(s).")
