"""Write a gettext template for the staff shell to stdout without touching source files."""

import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

# Only the reviewed shell sources. Keep data, installed packages, test strings, uploads and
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


def main():
    with tempfile.TemporaryDirectory() as directory:
        stage = Path(directory)
        for name in SOURCES:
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
