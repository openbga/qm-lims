"""A chart of media performance plots the checks for release only.

Guard (insert): an alert of media performance names a result of a growth-promotion check for
release, never one of a check of the medium in use (``laboratory`` 0017), which a chart does not
plot. The alert guard of 0005 checks the rest.
"""

from django.db import migrations

SQL = """
CREATE FUNCTION trending_guard_alert_release_check() RETURNS trigger AS $$
BEGIN
  IF NEW.growth_check_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM laboratory_growthpromotioncheck
    WHERE id = NEW.growth_check_id AND purpose = 'release'
  ) THEN
    RAISE EXCEPTION 'An alert of media performance names a result of a check for release';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER trending_alert_release_check
BEFORE INSERT ON trending_evaluationalert
FOR EACH ROW EXECUTE FUNCTION trending_guard_alert_release_check();
"""

REVERSE = """
DROP TRIGGER trending_alert_release_check ON trending_evaluationalert;
DROP FUNCTION trending_guard_alert_release_check();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("laboratory", "0017_growth_in_use"),
        ("trending", "0005_media_charts"),
    ]

    operations = [migrations.RunSQL(SQL, REVERSE)]
