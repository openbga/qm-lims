from django.core.management import call_command
from django.core.management.base import BaseCommand

from workspaces.models import Laboratory
from workspaces.schemas import migrate_lab, schema_changes


class Command(BaseCommand):
    help = "Migrate all laboratories and resume interrupted provisioning."

    @schema_changes()
    def handle(self, **options):
        call_command(
            "migrate", interactive=False, stdout=self.stdout, verbosity=options["verbosity"]
        )
        for lab in Laboratory.objects.filter(primary=False):
            self.stdout.write(f"Migrating {lab.code}")
            migrate_lab(lab)
