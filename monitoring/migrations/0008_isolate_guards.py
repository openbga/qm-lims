"""The database guards of isolates and their identifications.

An isolate is never deleted and starts at revision 1, taken from a sample with readings (not one
recorded as having none) for a count parameter in CFU of the sample's limits version whose
current reading shows growth: more than its value, or equal to a value above 0. Afterwards only
its revision changes, upwards. An identification is never deleted; it starts awaiting review at
revision 1 with nothing frozen, either as the first identification of its isolate or replacing
another identification of the same isolate; it changes once, when reviewed (state, review time,
frozen content and a higher revision only), and never while another identification replaces it.
A correction of a count that reports no growth (less than a value, or 0) is refused once an
isolate was taken from that count, and an investigation is not concluded while an isolate of a
sample it covers (through an excursion, a trend alert or the samples an alert's rules counted)
has no reviewed current identification. The guards read the parent rows under a share lock, as
the services lock them.
"""

from django.db import migrations

GUARD = """
CREATE FUNCTION monitoring_guard_isolate() RETURNS trigger AS $$
DECLARE
  sample_state text;
  sample_limits bigint;
  sample_no_reading text;
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'An isolate is never deleted';
  END IF;
  IF TG_OP = 'UPDATE' THEN
    IF ROW(NEW.sample_id, NEW.line_id, NEW.colony, NEW.recorded_by_id, NEW.recorded_at)
       IS DISTINCT FROM ROW(OLD.sample_id, OLD.line_id, OLD.colony, OLD.recorded_by_id,
                            OLD.recorded_at)
       OR NEW.revision <= OLD.revision THEN
      RAISE EXCEPTION 'An isolate is never changed: only its revision advances';
    END IF;
    RETURN NEW;
  END IF;
  IF NEW.revision <> 1 THEN
    RAISE EXCEPTION 'An isolate starts at revision 1';
  END IF;
  SELECT state, limits_id, no_reading INTO sample_state, sample_limits, sample_no_reading
    FROM monitoring_sample WHERE id = NEW.sample_id FOR SHARE;
  IF sample_state NOT IN ('awaiting_review', 'reviewed') OR sample_no_reading <> '' THEN
    RAISE EXCEPTION 'An isolate is taken from a sample with readings';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM monitoring_limitline
    WHERE id = NEW.line_id AND limits_id = sample_limits AND result_type = 'count'
      AND unit LIKE 'CFU%'
  ) THEN
    RAISE EXCEPTION 'An isolate is taken from a count in CFU of its sample''s limits version';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM monitoring_reading r
    WHERE r.sample_id = NEW.sample_id AND r.line_id = NEW.line_id
      AND NOT EXISTS (SELECT 1 FROM monitoring_reading x WHERE x.replaces_id = r.id)
      AND (r.qualifier = '>' OR (r.qualifier = '' AND r.value > 0))
  ) THEN
    RAISE EXCEPTION 'An isolate is taken from a count that shows growth';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER monitoring_isolate_guard
  BEFORE INSERT OR UPDATE OR DELETE ON monitoring_isolate
  FOR EACH ROW EXECUTE FUNCTION monitoring_guard_isolate();

CREATE FUNCTION monitoring_guard_identification() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'An identification is never deleted';
  END IF;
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
    PERFORM 1 FROM monitoring_isolate WHERE id = NEW.isolate_id FOR SHARE;
    IF EXISTS (SELECT 1 FROM monitoring_identification WHERE replaces_id = OLD.id) THEN
      RAISE EXCEPTION 'A replaced identification is not reviewed';
    END IF;
    RETURN NEW;
  END IF;
  IF NEW.state <> 'awaiting_review' OR NEW.revision <> 1 OR NEW.reviewed_at IS NOT NULL
     OR NEW.content IS NOT NULL OR NEW.content_hash <> '' THEN
    RAISE EXCEPTION 'An identification starts awaiting review at revision 1';
  END IF;
  PERFORM 1 FROM monitoring_isolate WHERE id = NEW.isolate_id FOR SHARE;
  IF NEW.replaces_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM monitoring_identification
    WHERE id = NEW.replaces_id AND isolate_id = NEW.isolate_id
  ) THEN
    RAISE EXCEPTION 'An identification replaces another identification of the same isolate';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER monitoring_identification_guard
  BEFORE INSERT OR UPDATE OR DELETE ON monitoring_identification
  FOR EACH ROW EXECUTE FUNCTION monitoring_guard_identification();

CREATE FUNCTION monitoring_guard_reading_isolate() RETURNS trigger AS $$
BEGIN
  IF NEW.replaces_id IS NOT NULL
     AND (NEW.qualifier = '<' OR (NEW.qualifier = '' AND NEW.value = 0))
     AND EXISTS (
       SELECT 1 FROM monitoring_isolate
       WHERE sample_id = NEW.sample_id AND line_id = NEW.line_id
     ) THEN
    RAISE EXCEPTION 'A count an isolate was taken from is not corrected to no growth';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER monitoring_reading_isolate_guard
  BEFORE INSERT ON monitoring_reading
  FOR EACH ROW EXECUTE FUNCTION monitoring_guard_reading_isolate();

CREATE FUNCTION monitoring_guard_investigation_isolates() RETURNS trigger AS $$
BEGIN
  IF OLD.state = 'open' AND NEW.state = 'concluded' AND EXISTS (
    SELECT 1 FROM monitoring_isolate i
    WHERE i.sample_id IN (
        SELECT r.sample_id FROM monitoring_covered c
          JOIN monitoring_reading r ON r.id = c.reading_id
        WHERE c.investigation_id = NEW.id
      UNION
        SELECT r.sample_id FROM monitoring_coveredtrend t
          JOIN monitoring_reading r ON r.id = t.reading_id
        WHERE t.investigation_id = NEW.id
      UNION
        SELECT (counted.value)::bigint
        FROM monitoring_coveredtrend t,
             jsonb_array_elements(t.findings) finding,
             jsonb_array_elements_text(finding -> 'samples') counted
        WHERE t.investigation_id = NEW.id
    )
    AND NOT EXISTS (
      SELECT 1 FROM monitoring_identification d
      WHERE d.isolate_id = i.id AND d.state = 'reviewed'
        AND NOT EXISTS (SELECT 1 FROM monitoring_identification x WHERE x.replaces_id = d.id)
    )
  ) THEN
    RAISE EXCEPTION 'An investigation is concluded only once the isolates of its samples have a reviewed identification';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER monitoring_investigation_isolates_guard
  BEFORE UPDATE ON monitoring_investigation
  FOR EACH ROW EXECUTE FUNCTION monitoring_guard_investigation_isolates();
"""
GUARD_REVERSE = """
DROP TRIGGER monitoring_investigation_isolates_guard ON monitoring_investigation;
DROP FUNCTION monitoring_guard_investigation_isolates();
DROP TRIGGER monitoring_reading_isolate_guard ON monitoring_reading;
DROP FUNCTION monitoring_guard_reading_isolate();
DROP TRIGGER monitoring_identification_guard ON monitoring_identification;
DROP FUNCTION monitoring_guard_identification();
DROP TRIGGER monitoring_isolate_guard ON monitoring_isolate;
DROP FUNCTION monitoring_guard_isolate();
"""


class Migration(migrations.Migration):
    dependencies = [("monitoring", "0007_isolates")]

    operations = [migrations.RunSQL(GUARD, GUARD_REVERSE)]
