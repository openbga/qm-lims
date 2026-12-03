"""The isolates of the tests of a stability pull or of a reassessment, in the database guards.

An isolate and its identifications now also change while the test's stability pull was pulled
and not yet accepted or missed in an active study, or while the test's reassessment is open, as
they do while the test's lot is in quarantine or rejected (migration 0017). A pull leaves pulled
(accepted or missed), its study closes and a reassessment is concluded or withdrawn only once
every isolate of their tests (for a pull linked to a sample of its lot, also of that sample's
tests) has a reviewed current identification, as a lot is released. The
guards read the parent rows under a share lock, as the services lock them.
"""

from django.db import migrations

# The guards of migration 0017, with the check of what the test belongs to named OPEN_CHECK.
ISOLATE_GUARD = """
CREATE OR REPLACE FUNCTION analytical_guard_isolate() RETURNS trigger AS $$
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
  PERFORM OPEN_CHECK(NEW.test_id);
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

CREATE OR REPLACE FUNCTION analytical_guard_isolate_identification() RETURNS trigger AS $$
DECLARE
  test bigint;
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'An identification is never deleted';
  END IF;
  SELECT i.test_id INTO test FROM analytical_isolate i WHERE i.id = NEW.isolate_id;
  PERFORM OPEN_CHECK(test);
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
"""

LOT_CHECK = """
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
"""

GUARD = (
    """
CREATE FUNCTION analytical_test_open_for_isolates(test bigint) RETURNS void AS $$
DECLARE
  lot bigint;
  pull bigint;
  reassessment bigint;
  subject_state text;
  study_state text;
BEGIN
  SELECT t.lot_id, t.pull_id, t.reassessment_id INTO lot, pull, reassessment
    FROM analytical_analyticaltest t WHERE t.id = test FOR SHARE;
  IF lot IS NOT NULL THEN
    SELECT l.state INTO subject_state FROM quality_lot l WHERE l.id = lot FOR SHARE;
    IF subject_state NOT IN ('quarantine', 'rejected') THEN
      RAISE EXCEPTION 'The isolates of a released lot do not change';
    END IF;
  ELSIF pull IS NOT NULL THEN
    SELECT p.state, s.state INTO subject_state, study_state
      FROM stability_pull p JOIN stability_study s ON s.id = p.study_id
      WHERE p.id = pull FOR SHARE OF p, s;
    IF subject_state <> 'pulled' OR study_state <> 'active' THEN
      RAISE EXCEPTION 'The isolates of a stability pull change only while it awaits acceptance in an active study';
    END IF;
  ELSIF reassessment IS NOT NULL THEN
    SELECT r.state INTO subject_state FROM quality_reassessment r
      WHERE r.id = reassessment FOR SHARE;
    IF subject_state <> 'open' THEN
      RAISE EXCEPTION 'The isolates of a reassessment change only while it is open';
    END IF;
  ELSE
    RAISE EXCEPTION 'An isolate is taken from a test of a lot, a stability pull or a reassessment';
  END IF;
END;
$$ LANGUAGE plpgsql;
"""
    + ISOLATE_GUARD.replace("OPEN_CHECK", "analytical_test_open_for_isolates")
    + """
DROP FUNCTION analytical_lot_open_for_isolates(bigint);

-- Whether one of the isolates of the tests selected has no reviewed current identification.
CREATE FUNCTION analytical_isolates_pending(tests bigint[]) RETURNS boolean AS $$
  SELECT EXISTS (
    SELECT 1 FROM analytical_isolate i
    WHERE i.test_id = ANY (tests)
      AND NOT EXISTS (
        SELECT 1 FROM analytical_isolateidentification d
        WHERE d.isolate_id = i.id AND d.state = 'reviewed'
          AND NOT EXISTS (
            SELECT 1 FROM analytical_isolateidentification x WHERE x.replaces_id = d.id
          )
      )
  );
$$ LANGUAGE sql STABLE;

CREATE FUNCTION analytical_guard_pull_isolates() RETURNS trigger AS $$
BEGIN
  IF OLD.state = 'pulled' AND NEW.state <> 'pulled' AND analytical_isolates_pending(
    ARRAY(
      SELECT t.id FROM analytical_analyticaltest t
      WHERE t.pull_id = NEW.id OR (NEW.sample_id IS NOT NULL AND t.sample_id = NEW.sample_id)
    )
  ) THEN
    RAISE EXCEPTION 'A pull is accepted or missed only once the isolates of its tests have a reviewed identification';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER analytical_pull_isolates_guard
  BEFORE UPDATE ON stability_pull
  FOR EACH ROW EXECUTE FUNCTION analytical_guard_pull_isolates();

CREATE FUNCTION analytical_guard_study_isolates() RETURNS trigger AS $$
BEGIN
  IF OLD.state = 'active' AND NEW.state <> 'active' AND analytical_isolates_pending(
    ARRAY(
      SELECT t.id FROM analytical_analyticaltest t JOIN stability_pull p ON p.id = t.pull_id
      WHERE p.study_id = NEW.id
    )
  ) THEN
    RAISE EXCEPTION 'A study closes only once the isolates of its pulls'' tests have a reviewed identification';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER analytical_study_isolates_guard
  BEFORE UPDATE ON stability_study
  FOR EACH ROW EXECUTE FUNCTION analytical_guard_study_isolates();

CREATE FUNCTION analytical_guard_reassessment_isolates() RETURNS trigger AS $$
BEGIN
  IF OLD.state = 'open' AND NEW.state <> 'open' AND analytical_isolates_pending(
    ARRAY(SELECT t.id FROM analytical_analyticaltest t WHERE t.reassessment_id = NEW.id)
  ) THEN
    RAISE EXCEPTION 'A reassessment is concluded or withdrawn only once the isolates of its tests have a reviewed identification';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER analytical_reassessment_isolates_guard
  BEFORE UPDATE ON quality_reassessment
  FOR EACH ROW EXECUTE FUNCTION analytical_guard_reassessment_isolates();
"""
)

GUARD_REVERSE = (
    """
DROP TRIGGER analytical_reassessment_isolates_guard ON quality_reassessment;
DROP FUNCTION analytical_guard_reassessment_isolates();
DROP TRIGGER analytical_study_isolates_guard ON stability_study;
DROP FUNCTION analytical_guard_study_isolates();
DROP TRIGGER analytical_pull_isolates_guard ON stability_pull;
DROP FUNCTION analytical_guard_pull_isolates();
DROP FUNCTION analytical_isolates_pending(bigint[]);
"""
    + LOT_CHECK
    + ISOLATE_GUARD.replace("OPEN_CHECK", "analytical_lot_open_for_isolates")
    + """
DROP FUNCTION analytical_test_open_for_isolates(bigint);
"""
)


class Migration(migrations.Migration):
    dependencies = [
        ("analytical", "0017_isolate_guards"),
        ("quality", "0014_reassessment"),
        ("stability", "0007_shelf_life_guards"),
    ]

    operations = [migrations.RunSQL(GUARD, GUARD_REVERSE)]
