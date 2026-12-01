"""The database guards of trend alerts that investigations cover.

A covered trend alert is added only while its investigation is open, for a current reading (one
no correction replaced) of a sample whose limits version holds trend rules, with what each rule
broken found (its rule, text and samples), and is never changed or removed; the guard reads the
investigation under a share lock, as the services lock it. A reading an investigation covers as
a trend alert, like one it covers as an excursion, is not corrected, nor is a reading of the
same parameter of a sample the alert's rules counted. A limits version's trend rules are guarded
with the rest of the version (migration 0002): they change only while it is a draft.
"""

from django.db import migrations

READING_GUARD = """
CREATE OR REPLACE FUNCTION monitoring_guard_reading() RETURNS trigger AS $$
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
    IF EXISTS (SELECT 1 FROM monitoring_covered WHERE reading_id = NEW.replaces_id)
       OR EXISTS (SELECT 1 FROM monitoring_coveredtrend WHERE reading_id = NEW.replaces_id)
       OR EXISTS (
         SELECT 1 FROM monitoring_coveredtrend ct
           JOIN monitoring_reading cr ON cr.id = ct.reading_id
           JOIN monitoring_limitline cl ON cl.id = cr.line_id
         WHERE ct.findings @> jsonb_build_array(
                 jsonb_build_object('samples', jsonb_build_array(NEW.sample_id)))
           AND cl.code = (SELECT code FROM monitoring_limitline WHERE id = NEW.line_id)
       ) THEN
      RAISE EXCEPTION 'A reading an investigation covers is not corrected';
    END IF;
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

READING_GUARD_BEFORE = """
CREATE OR REPLACE FUNCTION monitoring_guard_reading() RETURNS trigger AS $$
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
"""

GUARD = (
    """
CREATE FUNCTION monitoring_guard_coveredtrend() RETURNS trigger AS $$
DECLARE
  parent_state text;
BEGIN
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'A covered trend alert is never changed or removed';
  END IF;
  SELECT state INTO parent_state FROM monitoring_investigation
    WHERE id = NEW.investigation_id FOR SHARE;
  IF parent_state IS DISTINCT FROM 'open' THEN
    RAISE EXCEPTION 'Trend alerts are added only while the investigation is open';
  END IF;
  IF NOT EXISTS (
       SELECT 1 FROM monitoring_reading r
         JOIN monitoring_sample s ON s.id = r.sample_id
         JOIN monitoring_limits l ON l.id = s.limits_id
       WHERE r.id = NEW.reading_id AND l.trend_rules <> '[]'::jsonb
     )
     OR EXISTS (SELECT 1 FROM monitoring_reading r WHERE r.replaces_id = NEW.reading_id) THEN
    RAISE EXCEPTION 'An investigation covers the trend alert of a current reading judged by trend rules';
  END IF;
  IF jsonb_typeof(NEW.findings) IS DISTINCT FROM 'array' THEN
    RAISE EXCEPTION 'A covered trend alert records what each rule broken found';
  END IF;
  IF jsonb_array_length(NEW.findings) = 0 OR EXISTS (
       SELECT 1 FROM jsonb_array_elements(NEW.findings) AS f(e)
       WHERE jsonb_typeof(f.e) IS DISTINCT FROM 'object'
          OR COALESCE(f.e ->> 'rule', '') <> ALL (
               ARRAY['in_a_row', 'frequent', 'repeated_action', 'drift'])
          OR jsonb_typeof(f.e -> 'text') IS DISTINCT FROM 'string'
          OR jsonb_typeof(f.e -> 'samples') IS DISTINCT FROM 'array'
     ) THEN
    RAISE EXCEPTION 'A covered trend alert records what each rule broken found';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER monitoring_coveredtrend_guard
  BEFORE INSERT OR UPDATE OR DELETE ON monitoring_coveredtrend
  FOR EACH ROW EXECUTE FUNCTION monitoring_guard_coveredtrend();
"""
    + READING_GUARD
)

GUARD_REVERSE = (
    """
DROP TRIGGER monitoring_coveredtrend_guard ON monitoring_coveredtrend;
DROP FUNCTION monitoring_guard_coveredtrend();
"""
    + READING_GUARD_BEFORE
)


class Migration(migrations.Migration):
    dependencies = [("monitoring", "0005_trend_rules")]

    operations = [migrations.RunSQL(GUARD, GUARD_REVERSE)]
