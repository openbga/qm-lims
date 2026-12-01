"""The database guards of monitoring points, limits versions, samples, readings and excursion
investigations.

A point is never deleted and changes once, when retired (its retirement fields only, with a new
revision). A limits version is never deleted and starts as a draft at revision 1; while it is a
draft its classification and basis change with each saved revision and its lines are added or
removed, approval sets only its state, approval time and frozen content, and once approved only
``superseded_at`` is set, once, and not earlier than five minutes before the transaction that
sets it. A line is never changed, and is added or removed only while its version is a draft.

A sample is never deleted, starts awaiting readings at revision 1 under an approved version of
its own point, taken no later than five minutes from the moment it is logged; what was logged is fixed, every change
advances its revision, it moves only forward (awaiting readings, awaiting review, reviewed) and
never changes once reviewed; the version it names was in force when it was taken. A reading is
never changed or removed; it is added only while its sample is not reviewed and has no "no
reading", for a line of the sample's version that applies to its occupancy, and a correction
replaces a reading of the same sample and line that no investigation covers. An investigation is never deleted,
starts open at revision 1 and never changes once concluded; while open, its opener is fixed and
every change advances its revision. A covered excursion is added only while its investigation is
open, for a current reading beyond a level or limit, and is never changed or removed. The guards
read the parent rows under a share lock, as the services lock them.
"""

from django.db import migrations

GUARD = """
CREATE FUNCTION monitoring_guard_point() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'A monitoring point is never deleted';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF NEW.revision <> 1 OR NEW.retired_at IS NOT NULL THEN
      RAISE EXCEPTION 'A monitoring point starts in use at revision 1';
    END IF;
    RETURN NEW;
  END IF;
  IF OLD.retired_at IS NULL AND NEW.retired_at IS NOT NULL AND NEW.revision > OLD.revision
     AND (to_jsonb(OLD) - 'retired_at' - 'retired_by_id' - 'retire_reason' - 'revision')
         = (to_jsonb(NEW) - 'retired_at' - 'retired_by_id' - 'retire_reason' - 'revision') THEN
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'A monitoring point changes only when it is retired, once';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER monitoring_point_guard
  BEFORE INSERT OR UPDATE OR DELETE ON monitoring_point
  FOR EACH ROW EXECUTE FUNCTION monitoring_guard_point();

CREATE FUNCTION monitoring_guard_limits() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'A limits version is never deleted';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF NEW.state <> 'draft' OR NEW.revision <> 1 THEN
      RAISE EXCEPTION 'A limits version starts as a draft at revision 1';
    END IF;
    RETURN NEW;
  END IF;
  IF NEW.point_id <> OLD.point_id OR NEW.version <> OLD.version
     OR NEW.drafted_by_id <> OLD.drafted_by_id OR NEW.drafted_at <> OLD.drafted_at THEN
    RAISE EXCEPTION 'The point, version and drafter of a limits version are fixed';
  END IF;
  IF OLD.state = 'draft' AND NEW.state = 'draft' AND NEW.revision > OLD.revision THEN
    RETURN NEW;
  END IF;
  IF OLD.state = 'draft' AND NEW.state = 'approved' AND NEW.revision > OLD.revision
     AND (to_jsonb(OLD) - 'state' - 'revision' - 'approved_at' - 'content' - 'content_hash')
         = (to_jsonb(NEW) - 'state' - 'revision' - 'approved_at' - 'content' - 'content_hash') THEN
    RETURN NEW;
  END IF;
  IF OLD.state = 'approved' AND OLD.superseded_at IS NULL
     AND NEW.superseded_at >= now() - interval '5 minutes'
     AND (to_jsonb(OLD) - 'superseded_at') = (to_jsonb(NEW) - 'superseded_at') THEN
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'An approved limits version keeps what was approved; a draft changes with a new revision';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER monitoring_limits_guard
  BEFORE INSERT OR UPDATE OR DELETE ON monitoring_limits
  FOR EACH ROW EXECUTE FUNCTION monitoring_guard_limits();

CREATE FUNCTION monitoring_guard_limitline() RETURNS trigger AS $$
DECLARE
  parent_state text;
BEGIN
  IF TG_OP = 'UPDATE' THEN
    RAISE EXCEPTION 'A limit line is never changed: remove it and add another';
  END IF;
  SELECT state INTO parent_state FROM monitoring_limits
    WHERE id = CASE WHEN TG_OP = 'DELETE' THEN OLD.limits_id ELSE NEW.limits_id END FOR SHARE;
  IF parent_state IS DISTINCT FROM 'draft' THEN
    RAISE EXCEPTION 'The lines of a limits version change only while it is a draft';
  END IF;
  IF TG_OP = 'DELETE' THEN
    RETURN OLD;
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER monitoring_limitline_guard
  BEFORE INSERT OR UPDATE OR DELETE ON monitoring_limitline
  FOR EACH ROW EXECUTE FUNCTION monitoring_guard_limitline();

CREATE FUNCTION monitoring_guard_sample() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'A monitoring sample is never deleted';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF NEW.state <> 'awaiting_readings' OR NEW.revision <> 1 THEN
      RAISE EXCEPTION 'A monitoring sample starts awaiting readings at revision 1';
    END IF;
    IF NEW.taken_at > clock_timestamp() + interval '5 minutes' THEN
      RAISE EXCEPTION 'A monitoring sample is logged once it has been taken';
    END IF;
    IF NOT EXISTS (
      SELECT 1 FROM monitoring_limits l
      WHERE l.id = NEW.limits_id AND l.point_id = NEW.point_id AND l.state = 'approved'
        AND l.approved_at <= NEW.taken_at
        AND (l.superseded_at IS NULL OR l.superseded_at > NEW.taken_at)
    ) THEN
      RAISE EXCEPTION 'A monitoring sample is judged by the limits of its point in force when it was taken';
    END IF;
    RETURN NEW;
  END IF;
  IF OLD.state = 'reviewed' THEN
    RAISE EXCEPTION 'A reviewed monitoring sample never changes';
  END IF;
  IF NEW.revision <= OLD.revision THEN
    RAISE EXCEPTION 'A change of a monitoring sample advances its revision';
  END IF;
  IF NEW.point_id <> OLD.point_id OR NEW.limits_id <> OLD.limits_id
     OR NEW.taken_at <> OLD.taken_at OR NEW.taken_by_id <> OLD.taken_by_id
     OR NEW.occupancy <> OLD.occupancy OR NEW.note <> OLD.note
     OR NEW.logged_by_id <> OLD.logged_by_id OR NEW.logged_at <> OLD.logged_at THEN
    RAISE EXCEPTION 'What was logged of a monitoring sample is fixed';
  END IF;
  IF OLD.state = 'awaiting_readings' AND NEW.state IN ('awaiting_readings', 'awaiting_review') THEN
    RETURN NEW;
  END IF;
  IF OLD.state = 'awaiting_review' AND NEW.state IN ('awaiting_review', 'reviewed')
     AND NEW.readings_by_id = OLD.readings_by_id AND NEW.readings_at = OLD.readings_at
     AND NEW.no_reading = OLD.no_reading THEN
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'A monitoring sample moves only forward, and keeps who recorded its readings';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER monitoring_sample_guard
  BEFORE INSERT OR UPDATE OR DELETE ON monitoring_sample
  FOR EACH ROW EXECUTE FUNCTION monitoring_guard_sample();

CREATE FUNCTION monitoring_guard_reading() RETURNS trigger AS $$
DECLARE
  sample_state text;
  sample_limits bigint;
  sample_occupancy text;
  sample_no_reading text;
BEGIN
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'A reading is never changed or removed: a correction adds a reading';
  END IF;
  SELECT state, limits_id, occupancy, no_reading
    INTO sample_state, sample_limits, sample_occupancy, sample_no_reading
    FROM monitoring_sample WHERE id = NEW.sample_id FOR SHARE;
  IF sample_state NOT IN ('awaiting_readings', 'awaiting_review') OR sample_no_reading <> '' THEN
    RAISE EXCEPTION 'A reading is added only until its sample is reviewed, and never to a sample with no reading';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM monitoring_limitline
    WHERE id = NEW.line_id AND limits_id = sample_limits
      AND occupancy IN ('any', sample_occupancy)
  ) THEN
    RAISE EXCEPTION 'A reading is of a line of its sample''s limits version that applies to it';
  END IF;
  IF NEW.replaces_id IS NOT NULL THEN
    IF NOT EXISTS (
      SELECT 1 FROM monitoring_reading r
      WHERE r.id = NEW.replaces_id AND r.sample_id = NEW.sample_id AND r.line_id = NEW.line_id
    ) THEN
      RAISE EXCEPTION 'A correction replaces a reading of the same sample and parameter';
    END IF;
    IF EXISTS (SELECT 1 FROM monitoring_covered WHERE reading_id = NEW.replaces_id) THEN
      RAISE EXCEPTION 'A reading an investigation covers is not corrected';
    END IF;
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER monitoring_reading_guard
  BEFORE INSERT OR UPDATE OR DELETE ON monitoring_reading
  FOR EACH ROW EXECUTE FUNCTION monitoring_guard_reading();

CREATE FUNCTION monitoring_guard_investigation() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'An excursion investigation is never deleted';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF NEW.state <> 'open' OR NEW.revision <> 1 THEN
      RAISE EXCEPTION 'An excursion investigation starts open at revision 1';
    END IF;
    RETURN NEW;
  END IF;
  IF OLD.state <> 'open' THEN
    RAISE EXCEPTION 'A concluded excursion investigation never changes';
  END IF;
  IF NEW.opened_by_id <> OLD.opened_by_id OR NEW.opened_at <> OLD.opened_at THEN
    RAISE EXCEPTION 'The opener of an investigation is fixed';
  END IF;
  IF NEW.revision <= OLD.revision THEN
    RAISE EXCEPTION 'A change of an investigation advances its revision';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER monitoring_investigation_guard
  BEFORE INSERT OR UPDATE OR DELETE ON monitoring_investigation
  FOR EACH ROW EXECUTE FUNCTION monitoring_guard_investigation();

CREATE FUNCTION monitoring_guard_covered() RETURNS trigger AS $$
DECLARE
  parent_state text;
BEGIN
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'A covered excursion is never changed or removed';
  END IF;
  SELECT state INTO parent_state FROM monitoring_investigation
    WHERE id = NEW.investigation_id FOR SHARE;
  IF parent_state IS DISTINCT FROM 'open' THEN
    RAISE EXCEPTION 'Excursions are added only while the investigation is open';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM monitoring_reading r WHERE r.id = NEW.reading_id AND r.level <> ''
  ) OR EXISTS (SELECT 1 FROM monitoring_reading r WHERE r.replaces_id = NEW.reading_id) THEN
    RAISE EXCEPTION 'An investigation covers a current reading beyond a level or limit';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER monitoring_covered_guard
  BEFORE INSERT OR UPDATE OR DELETE ON monitoring_covered
  FOR EACH ROW EXECUTE FUNCTION monitoring_guard_covered();
"""
GUARD_REVERSE = """
DROP TRIGGER monitoring_covered_guard ON monitoring_covered;
DROP FUNCTION monitoring_guard_covered();
DROP TRIGGER monitoring_investigation_guard ON monitoring_investigation;
DROP FUNCTION monitoring_guard_investigation();
DROP TRIGGER monitoring_reading_guard ON monitoring_reading;
DROP FUNCTION monitoring_guard_reading();
DROP TRIGGER monitoring_sample_guard ON monitoring_sample;
DROP FUNCTION monitoring_guard_sample();
DROP TRIGGER monitoring_limitline_guard ON monitoring_limitline;
DROP FUNCTION monitoring_guard_limitline();
DROP TRIGGER monitoring_limits_guard ON monitoring_limits;
DROP FUNCTION monitoring_guard_limits();
DROP TRIGGER monitoring_point_guard ON monitoring_point;
DROP FUNCTION monitoring_guard_point();
"""


class Migration(migrations.Migration):
    dependencies = [("monitoring", "0001_initial")]

    operations = [migrations.RunSQL(GUARD, GUARD_REVERSE)]
