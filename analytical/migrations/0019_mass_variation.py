"""Mass variation: the assay result A a test's units were judged with, frozen on the test.

The submission of a test of mass variation freezes the assay result it was judged with
(``assay_result``) with its result, and the return of the test clears it with the result (the
services do both). The column holds anything only on a test that was evaluated; the guard lets
it change while the test is open or awaiting review, as it lets the result change, and keeps it
immutable once the test is reviewed, like the rest of it; the guard of 0013 is otherwise kept as
it was.
"""

import importlib

from django.db import migrations, models

PREVIOUS = importlib.import_module("analytical.migrations.0013_review_evidence").FORWARD
MUTABLE = "'submitted_by_id', 'review_evidence'];"
assert PREVIOUS.count(MUTABLE) == 1
FORWARD = PREVIOUS.replace(MUTABLE, "'submitted_by_id', 'review_evidence', 'assay_result'];")


class Migration(migrations.Migration):
    dependencies = [("analytical", "0018_pull_isolates")]

    operations = [
        migrations.AddField(
            model_name="analyticaltest",
            name="assay_result",
            field=models.JSONField(
                blank=True,
                default=dict,
                help_text="Mass variation: the assay result A the units were judged with, frozen "
                "at submission; empty otherwise",
            ),
        ),
        migrations.AddConstraint(
            model_name="analyticaltest",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("assay_result", {}), ("evaluated_at__isnull", False), _connector="OR"
                ),
                name="analytical_test_assay_result",
            ),
        ),
        migrations.RunSQL(FORWARD, PREVIOUS),
    ]
