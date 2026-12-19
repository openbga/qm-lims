"""Write and check a standalone archive of lots or laboratory records."""

from django.core.management.base import CommandError

from quality.models import LotState
from reporting import archive, archive_check, laboratory_archive
from workspaces.commands import LaboratoryCommand


class Command(LaboratoryCommand):
    help = (
        "Export the record of every selected lot (all lots unless --lot or --state is given) "
        "into a new folder with an index, checksums and a check that runs without the system, "
        "then check the folder. Use --laboratory to archive equipment logs, training, "
        "monitoring and validation records. Each export is audited."
    )

    def add_arguments(self, parser):
        parser.add_argument("--output", required=True, help="New folder for the archive.")
        parser.add_argument(
            "--operator",
            required=True,
            help="Account that exports the records (quality, auditor or admin role).",
        )
        parser.add_argument(
            "--laboratory",
            action="store_true",
            help="Archive laboratory records independently of lots. Excludes --lot and --state.",
        )
        parser.add_argument(
            "--equipment-uses",
            action="store_true",
            help="With --laboratory, add the work, user and eligibility evidence behind each use.",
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
        laboratory = options["laboratory"]
        if options["equipment_uses"] and not laboratory:
            raise CommandError("Use --equipment-uses only with --laboratory.")
        if laboratory and (options["lots"] or options["states"]):
            raise CommandError("Use --laboratory without --lot or --state.")
        try:
            common = {
                "output": options["output"],
                "operator": archive.operator_of(
                    options["operator"],
                    records="laboratory records" if laboratory else "lot records",
                ),
                "purpose": options["purpose"],
            }
            if laboratory:
                index = laboratory_archive.write_archive(
                    **common, equipment_uses=options["equipment_uses"]
                )
                selected = f"{index['records']} laboratory records"
                if options["equipment_uses"]:
                    selected += " including equipment uses"
            else:
                index = archive.write_archive(
                    **common,
                    numbers=options["lots"],
                    states=options["states"],
                    progress=self.progress,
                )
                selected = f"{len(index['packages'])} lot records"
        except archive.ArchiveError as error:
            raise CommandError(str(error)) from error
        report = archive_check.build_report(options["output"])
        for line in archive_check.summary_lines(report):
            self.stdout.write(line)
        written = f"Archive {index['archive']['id']}: {selected} in {options['output']}."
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
