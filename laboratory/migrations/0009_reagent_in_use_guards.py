"""Guards of a lot in use and of its certificate files.

The lot's guard of 0002 allowed an update only with a change of state, so the opening and the
used-up record (which keep the state) are let through here, each once:

- identity and provenance stay immutable, as before; the columns that may change are the state,
  the release time, the opening, the used-up record and the revision; ``last_use_on`` is computed
  by the database and never compared (a BEFORE trigger does not see a generated column);
- the state moves only from awaiting release to released or rejected, or from released to
  rejected, as before; the release time is set once, with the release;
- the opening (day, person, time) is recorded once, on a lot neither rejected nor used up;
- the used-up record (time, person) is recorded once, on a released lot; a used-up lot can still
  be rejected;
- every change advances the revision.

Certificate files are append-only: never changed or deleted.
"""

from django.db import migrations

SQL = """
CREATE OR REPLACE FUNCTION laboratory_guard_reagent() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Reagent lot records cannot be deleted';
  END IF;
  IF (to_jsonb(OLD) - 'state' - 'revision' - 'released_at' - 'opened_on' - 'opened_by_id'
        - 'opened_at' - 'used_up_at' - 'used_up_by_id' - 'last_use_on')
     IS DISTINCT FROM
     (to_jsonb(NEW) - 'state' - 'revision' - 'released_at' - 'opened_on' - 'opened_by_id'
        - 'opened_at' - 'used_up_at' - 'used_up_by_id' - 'last_use_on') THEN
    RAISE EXCEPTION 'Reagent lot provenance is immutable';
  END IF;
  IF NEW.revision <= OLD.revision THEN
    RAISE EXCEPTION 'A change to a reagent lot advances its revision';
  END IF;
  IF NEW.state IS DISTINCT FROM OLD.state
     AND NOT ((OLD.state = 'received' AND NEW.state IN ('released', 'rejected'))
              OR (OLD.state = 'released' AND NEW.state = 'rejected')) THEN
    RAISE EXCEPTION 'Reagent lot provenance is immutable';
  END IF;
  IF NEW.released_at IS DISTINCT FROM OLD.released_at
     AND NOT (OLD.released_at IS NULL AND OLD.state = 'received' AND NEW.state = 'released') THEN
    RAISE EXCEPTION 'A reagent lot is released once';
  END IF;
  IF (NEW.opened_on, NEW.opened_by_id, NEW.opened_at)
     IS DISTINCT FROM (OLD.opened_on, OLD.opened_by_id, OLD.opened_at) THEN
    IF OLD.opened_on IS NOT NULL OR OLD.opened_by_id IS NOT NULL OR OLD.opened_at IS NOT NULL THEN
      RAISE EXCEPTION 'The opening of a reagent lot is recorded once';
    END IF;
    IF OLD.state = 'rejected' OR NEW.state = 'rejected' OR OLD.used_up_at IS NOT NULL THEN
      RAISE EXCEPTION 'A rejected or used-up reagent lot is not opened';
    END IF;
  END IF;
  IF (NEW.used_up_at, NEW.used_up_by_id) IS DISTINCT FROM (OLD.used_up_at, OLD.used_up_by_id) THEN
    IF OLD.used_up_at IS NOT NULL OR OLD.used_up_by_id IS NOT NULL THEN
      RAISE EXCEPTION 'A used-up reagent lot stays used up';
    END IF;
    IF OLD.state <> 'released' OR NEW.state <> 'released' THEN
      RAISE EXCEPTION 'Only a released reagent lot is recorded as used up';
    END IF;
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE FUNCTION laboratory_guard_reagent_certificate() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'Reagent certificate files are append-only';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER reagent_certificate_guard BEFORE UPDATE OR DELETE ON laboratory_reagentcertificate
FOR EACH ROW EXECUTE FUNCTION laboratory_guard_reagent_certificate();
"""

# The guard of 0002, as it was.
REVERSE = """
DROP TRIGGER reagent_certificate_guard ON laboratory_reagentcertificate;
DROP FUNCTION laboratory_guard_reagent_certificate();

CREATE OR REPLACE FUNCTION laboratory_guard_reagent() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Reagent lot records cannot be deleted';
  END IF;
  IF NOT ((OLD.state = 'received' AND NEW.state IN ('released', 'rejected'))
          OR (OLD.state = 'released' AND NEW.state = 'rejected'))
     OR (to_jsonb(OLD) - 'state' - 'revision' - 'released_at')
        IS DISTINCT FROM (to_jsonb(NEW) - 'state' - 'revision' - 'released_at') THEN
    RAISE EXCEPTION 'Reagent lot provenance is immutable';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("laboratory", "0008_reagent_in_use"),
    ]

    operations = [migrations.RunSQL(SQL, REVERSE)]
