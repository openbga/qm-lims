from django.contrib.postgres.operations import AddIndexConcurrently
from django.db import migrations, models


class Migration(migrations.Migration):
    atomic = False
    dependencies = [("core", "0009_signature_signed_index")]

    operations = [
        AddIndexConcurrently(
            model_name="auditevent",
            index=models.Index(
                fields=["action", "object_type", "object_id"],
                condition=models.Q(action__in=("demo.figures_day", "demo.review_days")),
                name="core_audit_scenario_idx",
            ),
        ),
    ]
