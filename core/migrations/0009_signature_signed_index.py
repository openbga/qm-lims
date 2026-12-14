from django.contrib.postgres.operations import AddIndexConcurrently
from django.db import migrations, models


class Migration(migrations.Migration):
    atomic = False
    dependencies = [("core", "0008_audit_occurred_index")]

    operations = [
        AddIndexConcurrently(
            model_name="electronicsignature",
            index=models.Index(fields=["signed_at"], name="core_signature_signed_idx"),
        ),
    ]
