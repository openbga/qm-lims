"""The reference medium of a growth-promotion check.

- ``GrowthPromotionCheck.reference_medium``: the culture medium inoculated alongside that a
  productivity ratio or a selectivity factor is calculated against; empty on every existing
  check, and on any check the previous release records while a deployment migrates (it knows
  neither the column nor those results). What a check records never changes: the guard of 0012
  compares every column but the set-aside ones, so it covers this one too.

Guard (insert): a check whose results hold a productivity ratio or a selectivity factor names a
reference medium, and a reference medium is a culture medium.
"""

import django.db.models.deletion
from django.db import migrations, models

SQL = """
CREATE FUNCTION laboratory_guard_growth_reference() RETURNS trigger AS $$
BEGIN
  IF NEW.reference_medium_id IS NULL AND EXISTS (
    SELECT 1 FROM jsonb_array_elements(NEW.results) AS result
    WHERE result ->> 'property' IN ('productivity', 'selectivity')
  ) THEN
    RAISE EXCEPTION 'A productivity ratio or a selectivity factor is calculated against a reference medium';
  END IF;
  IF NEW.reference_medium_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM laboratory_reagentlot WHERE id = NEW.reference_medium_id AND culture_medium
  ) THEN
    RAISE EXCEPTION 'A reference medium is a culture medium';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER growth_check_reference
BEFORE INSERT ON laboratory_growthpromotioncheck
FOR EACH ROW EXECUTE FUNCTION laboratory_guard_growth_reference();
"""

REVERSE = """
DROP TRIGGER growth_check_reference ON laboratory_growthpromotioncheck;
DROP FUNCTION laboratory_guard_growth_reference();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("laboratory", "0012_growth_promotion"),
    ]

    operations = [
        migrations.AddField(
            model_name="growthpromotioncheck",
            name="reference_medium",
            field=models.ForeignKey(
                blank=True,
                help_text="The culture medium inoculated alongside that a productivity ratio or a "
                "selectivity factor is calculated against.",
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="laboratory.reagentlot",
            ),
        ),
        migrations.AddConstraint(
            model_name="growthpromotioncheck",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("reference_medium__isnull", True),
                    models.Q(("reference_medium", models.F("lot")), _negated=True),
                    _connector="OR",
                ),
                name="growth_check_reference_another_lot",
            ),
        ),
        migrations.RunSQL(SQL, REVERSE),
    ]
