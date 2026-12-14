from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError

from nonconformances.handoff import deliver_run


class Command(BaseCommand):
    help = "Deliver due OpenBGA Lab Ops nonconformance requests."

    def handle(self, *args, **options):
        try:
            recorded, failed = deliver_run()
        except ValidationError as exc:
            raise CommandError(exc.messages[0]) from None
        self.stdout.write(f"Processed {recorded} Lab Ops delivery attempt(s).")
        if failed:
            # A non-zero exit, so the scheduler reports it; the other requests were attempted.
            raise CommandError(
                f"{failed} Lab Ops delivery attempt(s) could not be recorded and will be "
                "retried. See the application log for the request ids."
            )
