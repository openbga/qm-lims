"""A storage excursion as the cause of an impact assessment."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("impact", "0003_assessment_nonconformance"),
        ("laboratory", "0013_growth_reference_medium"),
        ("stability", "0009_storage_excursion"),
        ("suppliers", "0004_qualification_guards"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="assessment",
            name="excursion",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="stability.storageexcursion",
                verbose_name="storage excursion",
            ),
        ),
        migrations.AlterField(
            model_name="assessment",
            name="cause",
            field=models.CharField(
                choices=[
                    ("equipment", "Equipment"),
                    ("reagent", "Reagent or standard lot"),
                    ("supplier", "Supplier"),
                    ("contract_laboratory", "Contract laboratory"),
                    ("storage_excursion", "Storage excursion"),
                    ("other", "Other"),
                ],
                max_length=24,
            ),
        ),
        migrations.AddConstraint(
            model_name="assessment",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("cause", "storage_excursion"), ("excursion__isnull", False)),
                    models.Q(
                        models.Q(("cause", "storage_excursion"), _negated=True),
                        ("excursion__isnull", True),
                    ),
                    _connector="OR",
                ),
                name="impact_excursion_cause",
            ),
        ),
    ]
