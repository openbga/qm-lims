"""The database guards of the isolates of a lot's tests and their identifications.

An isolate is never deleted and starts at revision 1, taken from a test of a lot in quarantine or
rejected (a cancelled lot has no tests): a count in CFU with a current replicate that shows colonies (equal to a value above
0), or a test for the presence or absence of a microorganism (expected result absent or
present). Afterwards only its revision changes, upwards. An identification is never deleted; it
starts awaiting review at revision 1 with nothing frozen, either as the first identification of
its isolate or replacing another identification of the same isolate, while the isolate's lot is
in quarantine or rejected; it changes once, when reviewed (state, review time, frozen content and a higher
revision only), never while another identification replaces it and never once the lot is
released. A correction that leaves a count with an isolate without any current replicate showing
colonies is refused at commit, and a lot is not released while an isolate of its tests has no
reviewed current identification. The guards read the parent rows under a share lock, as the
services lock them.
"""

from django.db import migrations

GUARD = """
CREATE FUNCTION analytical_lot_open_for_isolates(test bigint) RETURNS void AS $$
DECLARE
  lot_state text;
BEGIN
  SELECT l.state INTO lot_state
    FROM analytical_analyticaltest t JOIN quality_lot l ON l.id = t.lot_id
    WHERE t.id = test FOR SHARE OF t, l;
  IF lot_state IS NULL THEN
    RAISE EXCEPTION 'An isolate is taken from a test of a lot';
  END IF;
  IF lot_state NOT IN ('quarantine', 'rejected') THEN
    RAISE EXCEPTION 'The isolates of a released lot do not change';
  END IF;
END;
$$ LANGUAGE plpgsql;

CREATE FUNCTION analytical_count_shows_growth(test bigint) RETURNS boolean AS $$
  SELECT EXISTS (
    SELECT 1 FROM analytical_observation o
    WHERE o.test_id = test
      AND NOT EXISTS (SELECT 1 FROM analytical_observation x WHERE x.supersedes_id = o.id)
      AND o.qualifier = '' AND o.value > 0
  );
$$ LANGUAGE sql STABLE;

CREATE FUNCTION analytical_guard_isolate() RETURNS trigger AS $$
DECLARE
  requirement jsonb;
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'An isolate is never deleted';
  END IF;
  IF TG_OP = 'UPDATE' THEN
    IF ROW(NEW.test_id, NEW.colony, NEW.recorded_by_id, NEW.recorded_at)
       IS DISTINCT FROM ROW(OLD.test_id, OLD.colony, OLD.recorded_by_id, OLD.recorded_at)
       OR NEW.revision <= OLD.revision THEN
      RAISE EXCEPTION 'An isolate is never changed: only its revision advances';
    END IF;
    RETURN NEW;
  END IF;
  IF NEW.revision <> 1 THEN
    RAISE EXCEPTION 'An isolate starts at revision 1';
  END IF;
  PERFORM analytical_lot_open_for_isolates(NEW.test_id);
  SELECT t.requirement INTO requirement FROM analytical_analyticaltest t WHERE t.id = NEW.test_id;
  IF requirement ->> 'result_type' = 'count' AND requirement ->> 'unit' LIKE 'CFU%' THEN
    IF NOT analytical_count_shows_growth(NEW.test_id) THEN
      RAISE EXCEPTION 'An isolate is taken from a count with a replicate that shows colonies';
    END IF;
  ELSIF NOT coalesce(requirement ->> 'result_type' = 'qualitative'
                     AND requirement ->> 'expected_result' IN ('absent', 'present'), false) THEN
    RAISE EXCEPTION 'An isolate is taken from a count in CFU or a test for the presence or absence of a microorganism';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER analytical_isolate_guard
  BEFORE INSERT OR UPDATE OR DELETE ON analytical_isolate
  FOR EACH ROW EXECUTE FUNCTION analytical_guard_isolate();

CREATE FUNCTION analytical_guard_isolate_identification() RETURNS trigger AS $$
DECLARE
  test bigint;
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'An identification is never deleted';
  END IF;
  SELECT i.test_id INTO test FROM analytical_isolate i WHERE i.id = NEW.isolate_id;
  PERFORM analytical_lot_open_for_isolates(test);
  PERFORM 1 FROM analytical_isolate WHERE id = NEW.isolate_id FOR SHARE;
  IF TG_OP = 'UPDATE' THEN
    IF OLD.state <> 'awaiting_review' OR NEW.state <> 'reviewed'
       OR NEW.revision <= OLD.revision
       OR ROW(NEW.isolate_id, NEW.level, NEW.genus, NEW.species, NEW.gram, NEW.form,
              NEW.method, NEW.system, NEW.confidence, NEW.identified_on,
              NEW.contract_laboratory_id, NEW.report_reference, NEW.note, NEW.replaces_id,
              NEW.reason, NEW.recorded_by_id, NEW.recorded_at)
          IS DISTINCT FROM
          ROW(OLD.isolate_id, OLD.level, OLD.genus, OLD.species, OLD.gram, OLD.form,
              OLD.method, OLD.system, OLD.confidence, OLD.identified_on,
              OLD.contract_laboratory_id, OLD.report_reference, OLD.note, OLD.replaces_id,
              OLD.reason, OLD.recorded_by_id, OLD.recorded_at) THEN
      RAISE EXCEPTION 'An identification changes only once, when it is reviewed';
    END IF;
    IF EXISTS (SELECT 1 FROM analytical_isolateidentification WHERE replaces_id = OLD.id) THEN
      RAISE EXCEPTION 'A replaced identification is not reviewed';
    END IF;
    RETURN NEW;
  END IF;
  IF NEW.state <> 'awaiting_review' OR NEW.revision <> 1 OR NEW.reviewed_at IS NOT NULL
     OR NEW.content IS NOT NULL OR NEW.content_hash <> '' THEN
    RAISE EXCEPTION 'An identification starts awaiting review at revision 1';
  END IF;
  IF NEW.replaces_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM analytical_isolateidentification
    WHERE id = NEW.replaces_id AND isolate_id = NEW.isolate_id
  ) THEN
    RAISE EXCEPTION 'An identification replaces another identification of the same isolate';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER analytical_isolate_identification_guard
  BEFORE INSERT OR UPDATE OR DELETE ON analytical_isolateidentification
  FOR EACH ROW EXECUTE FUNCTION analytical_guard_isolate_identification();

-- Checked at commit: a correction of a contract laboratory's result replaces every replicate
-- in turn, and only the last state of the count matters.
CREATE FUNCTION analytical_guard_observation_isolate() RETURNS trigger AS $$
DECLARE
  requirement jsonb;
BEGIN
  IF NEW.supersedes_id IS NULL
     OR NOT EXISTS (SELECT 1 FROM analytical_isolate WHERE test_id = NEW.test_id) THEN
    RETURN NULL;
  END IF;
  SELECT t.requirement INTO requirement FROM analytical_analyticaltest t WHERE t.id = NEW.test_id;
  IF requirement ->> 'result_type' = 'count' AND requirement ->> 'unit' LIKE 'CFU%'
     AND NOT analytical_count_shows_growth(NEW.test_id) THEN
    RAISE EXCEPTION 'A count an isolate was taken from is not corrected to no growth';
  END IF;
  RETURN NULL;
END;
$$ LANGUAGE plpgsql;
CREATE CONSTRAINT TRIGGER analytical_observation_isolate_guard
  AFTER INSERT ON analytical_observation
  DEFERRABLE INITIALLY DEFERRED
  FOR EACH ROW EXECUTE FUNCTION analytical_guard_observation_isolate();

CREATE FUNCTION analytical_guard_lot_isolates() RETURNS trigger AS $$
BEGIN
  IF OLD.state = 'quarantine' AND NEW.state = 'released' AND EXISTS (
    SELECT 1 FROM analytical_isolate i
      JOIN analytical_analyticaltest t ON t.id = i.test_id
    WHERE t.lot_id = NEW.id
      AND NOT EXISTS (
        SELECT 1 FROM analytical_isolateidentification d
        WHERE d.isolate_id = i.id AND d.state = 'reviewed'
          AND NOT EXISTS (
            SELECT 1 FROM analytical_isolateidentification x WHERE x.replaces_id = d.id
          )
      )
  ) THEN
    RAISE EXCEPTION 'A lot is released only once the isolates of its tests have a reviewed identification';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER analytical_lot_isolates_guard
  BEFORE UPDATE ON quality_lot
  FOR EACH ROW EXECUTE FUNCTION analytical_guard_lot_isolates();
"""
GUARD_REVERSE = """
DROP TRIGGER analytical_lot_isolates_guard ON quality_lot;
DROP FUNCTION analytical_guard_lot_isolates();
DROP TRIGGER analytical_observation_isolate_guard ON analytical_observation;
DROP FUNCTION analytical_guard_observation_isolate();
DROP TRIGGER analytical_isolate_identification_guard ON analytical_isolateidentification;
DROP FUNCTION analytical_guard_isolate_identification();
DROP TRIGGER analytical_isolate_guard ON analytical_isolate;
DROP FUNCTION analytical_guard_isolate();
DROP FUNCTION analytical_count_shows_growth(bigint);
DROP FUNCTION analytical_lot_open_for_isolates(bigint);
"""


class Migration(migrations.Migration):
    dependencies = [("analytical", "0016_isolates"), ("quality", "0014_reassessment")]

    operations = [migrations.RunSQL(GUARD, GUARD_REVERSE)]
