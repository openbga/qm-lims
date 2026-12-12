"""Checks of a culture medium in use.

- ``GrowthPromotionCheck.purpose``: ``release`` on every existing check, and by default in the
  database, so the previous release, which does not know the column, records checks for release
  while a deployment migrates; ``in_use`` for a check of a released medium after storage or
  handling. Like every column a check records, it never changes (the guard compares every
  column but the set-aside ones).

Guard (replacing the function of 0012; the trigger is kept):

- a check for release is inserted for a culture medium awaiting release, as before; a check of
  the medium in use for a released culture medium not recorded used up; no other purpose;
- a check is set aside while its lot is in the state it was recorded in: awaiting release for a
  check for release, released for a check of the medium in use.

The rest is unchanged: inserted in force at its first revision (its lot read under a share lock),
with at least one result, passed exactly when every result passed; what it records never
changes; set aside once, advancing its revision; never deleted.

Reversing it fails once a check of a medium in use exists: dropping the column would turn it
into a check for release.
"""

from django.db import migrations, models

GUARD = """
CREATE OR REPLACE FUNCTION laboratory_guard_growth_check() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Growth-promotion checks cannot be deleted';
  END IF;
  -- The lot's state is read under a share lock, so a release, a rejection or a use recorded up
  -- (each locks the lot to update it) waits for this check, and this check for them.
  PERFORM 1 FROM laboratory_reagentlot WHERE id = NEW.lot_id FOR SHARE;
  IF TG_OP = 'INSERT' THEN
    IF NEW.state <> 'recorded' OR NEW.revision <> 1 THEN
      RAISE EXCEPTION 'A growth-promotion check is recorded in force';
    END IF;
    IF NEW.purpose = 'release' THEN
      IF NOT EXISTS (
        SELECT 1 FROM laboratory_reagentlot
        WHERE id = NEW.lot_id AND culture_medium AND state = 'received'
      ) THEN
        RAISE EXCEPTION 'A growth-promotion check is recorded for a culture medium awaiting release';
      END IF;
    ELSIF NEW.purpose = 'in_use' THEN
      IF NOT EXISTS (
        SELECT 1 FROM laboratory_reagentlot
        WHERE id = NEW.lot_id AND culture_medium AND state = 'released' AND used_up_at IS NULL
      ) THEN
        RAISE EXCEPTION 'A check of a medium in use is recorded for a released culture medium not used up';
      END IF;
    ELSE
      RAISE EXCEPTION 'A growth-promotion check is for release or of the medium in use';
    END IF;
    IF jsonb_typeof(NEW.results) IS DISTINCT FROM 'array'
       OR jsonb_array_length(NEW.results) = 0
       OR NEW.passed IS DISTINCT FROM NOT EXISTS (
         SELECT 1 FROM jsonb_array_elements(NEW.results) AS result
         WHERE jsonb_typeof(result -> 'passed') IS DISTINCT FROM 'boolean'
            OR NOT (result ->> 'passed')::boolean
       ) THEN
      RAISE EXCEPTION 'A growth-promotion check passes when every result passes';
    END IF;
    RETURN NEW;
  END IF;
  IF (to_jsonb(OLD) - 'state' - 'revision' - 'set_aside_by_id' - 'set_aside_at'
        - 'set_aside_reason')
     IS DISTINCT FROM
     (to_jsonb(NEW) - 'state' - 'revision' - 'set_aside_by_id' - 'set_aside_at'
        - 'set_aside_reason') THEN
    RAISE EXCEPTION 'What a growth-promotion check records is immutable';
  END IF;
  IF NEW.revision <= OLD.revision THEN
    RAISE EXCEPTION 'A change to a growth-promotion check advances its revision';
  END IF;
  IF OLD.state <> 'recorded' OR NEW.state <> 'set_aside' THEN
    RAISE EXCEPTION 'A growth-promotion check is set aside once';
  END IF;
  IF NEW.purpose = 'in_use' THEN
    IF NOT EXISTS (
      SELECT 1 FROM laboratory_reagentlot WHERE id = NEW.lot_id AND state = 'released'
    ) THEN
      RAISE EXCEPTION 'A check of a medium in use is set aside while its lot is released';
    END IF;
  ELSIF NOT EXISTS (
    SELECT 1 FROM laboratory_reagentlot WHERE id = NEW.lot_id AND state = 'received'
  ) THEN
    RAISE EXCEPTION 'A growth-promotion check is set aside while its lot awaits release';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

# The function as migration 0012 created it.
PREVIOUS = """
CREATE OR REPLACE FUNCTION laboratory_guard_growth_check() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Growth-promotion checks cannot be deleted';
  END IF;
  -- The lot's state is read under a share lock, so a release (which locks the lot to update
  -- it) waits for this check, and this check for a release under way.
  PERFORM 1 FROM laboratory_reagentlot WHERE id = NEW.lot_id FOR SHARE;
  IF TG_OP = 'INSERT' THEN
    IF NEW.state <> 'recorded' OR NEW.revision <> 1 THEN
      RAISE EXCEPTION 'A growth-promotion check is recorded in force';
    END IF;
    IF NOT EXISTS (
      SELECT 1 FROM laboratory_reagentlot
      WHERE id = NEW.lot_id AND culture_medium AND state = 'received'
    ) THEN
      RAISE EXCEPTION 'A growth-promotion check is recorded for a culture medium awaiting release';
    END IF;
    IF jsonb_typeof(NEW.results) IS DISTINCT FROM 'array'
       OR jsonb_array_length(NEW.results) = 0
       OR NEW.passed IS DISTINCT FROM NOT EXISTS (
         SELECT 1 FROM jsonb_array_elements(NEW.results) AS result
         WHERE jsonb_typeof(result -> 'passed') IS DISTINCT FROM 'boolean'
            OR NOT (result ->> 'passed')::boolean
       ) THEN
      RAISE EXCEPTION 'A growth-promotion check passes when every result passes';
    END IF;
    RETURN NEW;
  END IF;
  IF (to_jsonb(OLD) - 'state' - 'revision' - 'set_aside_by_id' - 'set_aside_at'
        - 'set_aside_reason')
     IS DISTINCT FROM
     (to_jsonb(NEW) - 'state' - 'revision' - 'set_aside_by_id' - 'set_aside_at'
        - 'set_aside_reason') THEN
    RAISE EXCEPTION 'What a growth-promotion check records is immutable';
  END IF;
  IF NEW.revision <= OLD.revision THEN
    RAISE EXCEPTION 'A change to a growth-promotion check advances its revision';
  END IF;
  IF OLD.state <> 'recorded' OR NEW.state <> 'set_aside' THEN
    RAISE EXCEPTION 'A growth-promotion check is set aside once';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM laboratory_reagentlot WHERE id = NEW.lot_id AND state = 'received'
  ) THEN
    RAISE EXCEPTION 'A growth-promotion check is set aside while its lot awaits release';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

REFUSE_REVERSE = """
DO $$
BEGIN
  IF EXISTS (SELECT 1 FROM laboratory_growthpromotioncheck WHERE purpose = 'in_use') THEN
    RAISE EXCEPTION 'Checks of a medium in use exist: this migration is not reversed';
  END IF;
END;
$$;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("laboratory", "0016_consumable_lots"),
    ]

    operations = [
        migrations.AddField(
            model_name="growthpromotioncheck",
            name="purpose",
            field=models.CharField(
                choices=[("release", "For release"), ("in_use", "Medium in use")],
                db_default="release",
                default="release",
                help_text="For the lot's release, or a check of the medium in use after storage "
                "or handling.",
                max_length=12,
            ),
        ),
        migrations.RunSQL(GUARD, PREVIOUS),
        # Reversed first: refuses before anything is undone.
        migrations.RunSQL(migrations.RunSQL.noop, REFUSE_REVERSE),
    ]
