"""Write an archive of lot records to keep outside the system (see reporting.archive)."""

from django.core.management.base import BaseCommand, CommandError

from quality.models import LotState
from reporting import archive, archive_check


class Command(BaseCommand):
    help = (
        "Export the record of every selected lot (all lots unless --lot or --state is given) "
        "into a new folder with an index, checksums and a check that runs without the system, "
        "then check the folder. Each export is recorded in the lot's audit trail."
    )

    def add_arguments(self, parser):
        parser.add_argument("--output", required=True, help="New folder for the archive.")
        parser.add_argument(
            "--operator",
            required=True,
            help="Username of the account that exports the records (quality or auditor role).",
        )
        parser.add_argument("--purpose", required=True, help="Why the records are archived.")
        parser.add_argument(
            "--lot", action="append", dest="lots", metavar="NUMBER", help="A lot to archive."
        )
        parser.add_argument(
            "--state",
            action="append",
            dest="states",
            choices=LotState.values,
            help="Archive the lots in this state.",
        )

    def handle(self, *args, **options):
        try:
            operator = archive.operator_of(options["operator"])
            index = archive.write_archive(
                output=options["output"],
                operator=operator,
                purpose=options["purpose"],
                numbers=options["lots"],
                states=options["states"],
                progress=self.progress,
            )
        except archive.ArchiveError as error:
            raise CommandError(str(error)) from error
        report = archive_check.build_report(options["output"])
        for line in archive_check.summary_lines(report):
            self.stdout.write(line)
        count = len(index["packages"])
        written = f"Archive {index['archive']['id']}: {count} lot records in {options['output']}."
        if report["result"] == archive_check.FAILED:
            raise CommandError(f"The archive in {options['output']} fails its check (above).")
        if report["result"] == archive_check.REVIEW:
            raise CommandError(
                f"{written} It is complete, but the findings marked REVIEW (above) need a "
                "person's review.",
                returncode=2,
            )
        self.stdout.write(self.style.SUCCESS(written))

    def progress(self, package):
        lot = package["lot"]
        warning = (
            f"; {package['checks_differ']} stored checksums or hashes differ"
            if package["checks_differ"]
            else ""
        )
        self.stdout.write(
            f"Lot {lot['number']}: {package['path']} ({package['size']} bytes{warning})"
        )
