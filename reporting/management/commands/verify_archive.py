"""Check a lot or laboratory archive (see reporting.archive_check). Reads only the folder."""

from django.core.management.base import BaseCommand, CommandError

from reporting import archive_check


class Command(BaseCommand):
    help = (
        "Check a lot or laboratory archive written by archive_records: completeness, checksums and "
        "the readability of records; with --earlier, that everything an earlier archive "
        "held is still there unchanged. Reads only the folders, never the database. The same "
        "check is in every archive as verify_archive.py."
    )
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("archive", help="The archive folder (holding archive.json).")
        parser.add_argument("--earlier", help="An earlier archive whose records must be kept.")
        parser.add_argument("--report", help="New file for the report (JSON) to keep.")

    def handle(self, *args, **options):
        path = options["report"]
        if path:
            problem = archive_check.report_problem(path, options["archive"], options["earlier"])
            if problem:
                raise CommandError(problem)
        report = archive_check.build_report(options["archive"], options["earlier"])
        for line in archive_check.summary_lines(report):
            self.stdout.write(line)
        if path:
            digest = archive_check.write_report(path, report)
            self.stdout.write(f"Report {path}: SHA-256 {digest}.")
        if report["result"] == archive_check.FAILED:
            raise CommandError("The archive check failed: do not rely on this archive yet.")
        if report["result"] == archive_check.REVIEW:
            raise CommandError(archive_check.verdict(report), returncode=2)
        self.stdout.write(self.style.SUCCESS(archive_check.verdict(report)))
