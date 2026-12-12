"""Guards of the nonconformance references.

A reference is never deleted. It is written only while its investigation or assessment is open:
the guard reads that row FOR SHARE, so a write waits for a conclusion in progress and is then
refused. It starts at revision 1 with no correction; afterwards only the system, number, link
and correction columns change, and each change advances the revision. Which investigation or
assessment it belongs to, the step and who recorded it and when never change.
"""

from django.db import migrations

SQL = """
CREATE FUNCTION nonconformances_guard() RETURNS trigger AS $$
DECLARE
  correctable CONSTANT text[] := ARRAY['system', 'number', 'link', 'corrected_by_id',
                                       'corrected_at', 'revision'];
  is_open boolean;
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'A nonconformance reference is never removed';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF NEW.revision <> 1 OR NEW.corrected_at IS NOT NULL OR NEW.corrected_by_id IS NOT NULL THEN
      RAISE EXCEPTION 'A nonconformance reference is recorded at revision 1';
    END IF;
  ELSE
    IF (to_jsonb(OLD) - correctable) IS DISTINCT FROM (to_jsonb(NEW) - correctable) THEN
      RAISE EXCEPTION 'What a nonconformance reference belongs to is immutable';
    END IF;
    IF NEW.revision <= OLD.revision THEN
      RAISE EXCEPTION 'A correction of a nonconformance reference advances its revision';
    END IF;
  END IF;
  IF NEW.investigation_id IS NOT NULL THEN
    SELECT phase <> 'closed' INTO is_open FROM analytical_investigation
     WHERE id = NEW.investigation_id FOR SHARE;
  ELSE
    SELECT state = 'open' INTO is_open FROM impact_assessment
     WHERE id = NEW.assessment_id FOR SHARE;
  END IF;
  IF is_open IS NOT TRUE THEN
    RAISE EXCEPTION 'The investigation or assessment of this nonconformance is no longer open';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER nonconformances_guard BEFORE INSERT OR UPDATE OR DELETE
ON nonconformances_nonconformance
FOR EACH ROW EXECUTE FUNCTION nonconformances_guard();
"""
REVERSE = """
DROP TRIGGER nonconformances_guard ON nonconformances_nonconformance;
DROP FUNCTION nonconformances_guard();
"""


class Migration(migrations.Migration):
    dependencies = [("nonconformances", "0001_initial")]
    operations = [migrations.RunSQL(SQL, REVERSE)]
