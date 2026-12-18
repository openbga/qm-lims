"""Write a gettext template for staff controls, notices or document headings to stdout."""

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Only the reviewed sources. Keep data, installed packages, test strings, uploads and
# operational files outside the search. Django creates temporary Python files beside templates.
SOURCES = (
    "accounts/context_processors.py",
    "core/navigation.py",
    "pagedocs/templates/pagedocs/button.html",
    "pagedocs/templates/pagedocs/panel.html",
    "templates/includes/app_footer.html",
    "templates/includes/breadcrumbs.html",
    "templates/includes/section_tabs.html",
    "templates/includes/theme_menu.html",
    "templates/layouts/document.html",
    "whatsnew/templates/whatsnew/button.html",
)
DOCUMENT_SOURCES = (
    "reporting/templates/reporting/_certificate.html",
    "reporting/templates/reporting/pdf/lot_record.html",
)
NOTICE_SOURCES = (
    "core/templatetags/ui.py",
    "planning/forms.py",
    "planning/reminders.py",
    "planning/templates/planning/reminders.html",
    "reporting/forms.py",
    "reporting/templates/reporting/notify.html",
    "reporting/templates/reporting/report_detail.html",
    "reporting/views.py",
    "templates/includes/notice.html",
    "templates/includes/request_error.html",
)
GROUPS = {"shell": SOURCES, "documents": DOCUMENT_SOURCES, "notices": NOTICE_SOURCES}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--group",
        choices=GROUPS,
        default="shell",
        help="Staff shell (default), on-screen notices or review-only document headings.",
    )
    group = parser.parse_args(argv).group
    with tempfile.TemporaryDirectory() as directory:
        stage = Path(directory)
        for name in GROUPS[group]:
            target = stage / name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(ROOT / name, target)
        (stage / "locale").mkdir()
        # Run Django's extractor without loading the application settings or opening a database.
        subprocess.run(
            [sys.executable, "-m", "django", "makemessages", "-l", "en", "--keep-pot", "--no-wrap"],
            cwd=stage,
            env={"PATH": os.environ.get("PATH", os.defpath)},
            stdout=sys.stderr,
            check=True,
        )
        sys.stdout.buffer.write((stage / "locale/django.pot").read_bytes())


if __name__ == "__main__":
    main()
