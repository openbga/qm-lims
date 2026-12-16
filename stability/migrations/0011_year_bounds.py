from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):
    dependencies = [
        ("catalog", "0018_specification_test_guard_band"),
        ("quality", "0014_reassessment"),
        ("stability", "0010_ongoing_stability"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="noproduction",
            name="stability_no_production_stated",
        ),
        migrations.RemoveConstraint(
            model_name="productionfacts",
            name="stability_production_stated",
        ),
        migrations.AddConstraint(
            model_name="noproduction",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("year__gte", 1),
                    ("year__lte", 9999),
                    models.Q(("reason__regex", "^\\s*$"), _negated=True),
                    models.Q(("packaging__regex", "^\\s*$"), _negated=True),
                ),
                name="stability_no_production_stated",
            ),
        ),
        migrations.AddConstraint(
            model_name="productionfacts",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("year__gte", 1),
                    ("year__lte", 9999),
                    models.Q(
                        ("manufactured_on__isnull", True),
                        ("manufactured_on__year", models.F("year")),
                        _connector="OR",
                    ),
                    models.Q(("packaging", []), _negated=True),
                    models.Q(("basis__regex", "^\\s*$"), _negated=True),
                    models.Q(("reason__regex", "^\\s*$"), _negated=True),
                ),
                name="stability_production_stated",
            ),
        ),
    ]
