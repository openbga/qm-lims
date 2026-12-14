from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from nonconformances.followup import refresh


class Command(BaseCommand):
    help = "Check the status of up to five delivered OpenBGA Lab Ops nonconformances."

    def handle(self, *args, **options):
        try:
            checked, failed = refresh()
        except ValidationError as exc:
            raise CommandError(exc.messages[0]) from None
        self.stdout.write(f"Lab Ops status checks succeeded: {checked}. Failed: {failed}.")
