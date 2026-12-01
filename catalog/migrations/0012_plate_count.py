"""An optional plate count on a method version (``core.plate_counts``).

``plate_count`` is changed on a draft like the calculation, the file import and the suitability,
so the revision guard leaves it out of its comparison too; an approved or withdrawn version stays
immutable. The function is otherwise the one of ``0009_method_evidence``, which the reverse
restores. Adding a nullable column does not fire the row triggers.
"""

import importlib

from django.db import migrations, models

PREVIOUS = importlib.import_module("catalog.migrations.0009_method_evidence")
DRAFT_COLUMNS = "\n        - 'suitability_kind' - 'suitability_ref' - 'evidence_id'"
assert PREVIOUS.REVISION_GUARD.count(DRAFT_COLUMNS) == 2
GUARD = PREVIOUS.REVISION_GUARD.replace(DRAFT_COLUMNS, DRAFT_COLUMNS + " - 'plate_count'")


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0011_proficiency"),
    ]

    operations = [
        migrations.AddField(
            model_name="methodrevision",
            name="plate_count",
            field=models.JSONField(blank=True, null=True),
        ),
        migrations.RunSQL(GUARD, PREVIOUS.REVISION_GUARD),
    ]
