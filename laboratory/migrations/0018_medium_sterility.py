"""The sterility of a culture medium and its ecometric growth index, as results of its checks.

The results of a check are stored as they were evaluated (``laboratory.growth``), so the new
kinds of result take no column. A result of sterility names no test organism, and a check of
sterility alone does not show the medium's growth promotion, so the guard of a medium's release
(replacing the function of 0012; the trigger is kept) asks for a passing check in force with a
result other than sterility, beside no failed check in force, as before.

Reversing it fails once a check records sterility or an ecometric index: the previous release
does not know them.
"""

from django.db import migrations

RELEASE_GUARD = """
CREATE OR REPLACE FUNCTION laboratory_guard_medium_release() RETURNS trigger AS $$
BEGIN
  IF NOT NEW.culture_medium OR NEW.state <> 'released' THEN
    RETURN NEW;
  END IF;
  IF TG_OP = 'INSERT' THEN
    RAISE EXCEPTION 'A culture medium is recorded awaiting release';
  END IF;
  IF OLD.state <> 'released' AND (
    NOT EXISTS (
      SELECT 1 FROM laboratory_growthpromotioncheck AS checked
      WHERE checked.lot_id = NEW.id AND checked.state = 'recorded' AND checked.passed
        AND EXISTS (
          SELECT 1 FROM jsonb_array_elements(checked.results) AS result
          WHERE result->>'property' <> 'sterility'
        )
    )
    OR EXISTS (
      SELECT 1 FROM laboratory_growthpromotioncheck
      WHERE lot_id = NEW.id AND state = 'recorded' AND NOT passed
    )
  ) THEN
    RAISE EXCEPTION 'A culture medium is released on a passing growth-promotion check';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

PREVIOUS = """
CREATE OR REPLACE FUNCTION laboratory_guard_medium_release() RETURNS trigger AS $$
BEGIN
  IF NOT NEW.culture_medium OR NEW.state <> 'released' THEN
    RETURN NEW;
  END IF;
  IF TG_OP = 'INSERT' THEN
    RAISE EXCEPTION 'A culture medium is recorded awaiting release';
  END IF;
  IF OLD.state <> 'released' AND (
    NOT EXISTS (
      SELECT 1 FROM laboratory_growthpromotioncheck
      WHERE lot_id = NEW.id AND state = 'recorded' AND passed
    )
    OR EXISTS (
      SELECT 1 FROM laboratory_growthpromotioncheck
      WHERE lot_id = NEW.id AND state = 'recorded' AND NOT passed
    )
  ) THEN
    RAISE EXCEPTION 'A culture medium is released on a passing growth-promotion check';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

REFUSE_REVERSE = """
DO $$
BEGIN
  IF EXISTS (
    SELECT 1 FROM laboratory_growthpromotioncheck AS checked,
      jsonb_array_elements(checked.results) AS result
    WHERE result->>'property' IN ('sterility', 'ecometric_growth', 'ecometric_inhibition')
  ) THEN
    RAISE EXCEPTION 'Checks record sterility or an ecometric index: this migration is not reversed';
  END IF;
END;
$$;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("laboratory", "0017_growth_in_use"),
    ]

    operations = [
        migrations.RunSQL(RELEASE_GUARD, PREVIOUS),
        # Reversed first: refuses before anything is undone.
        migrations.RunSQL(migrations.RunSQL.noop, REFUSE_REVERSE),
    ]
