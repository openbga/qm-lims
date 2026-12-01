from django.db import migrations

SQL = """
CREATE FUNCTION validation_guard_periodic_review() RETURNS trigger AS $$
DECLARE
  changed text[];
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Periodic reviews cannot be deleted';
  END IF;
  IF NEW.revision <> OLD.revision + 1 THEN
    RAISE EXCEPTION 'A periodic review advances its revision by one';
  END IF;
  IF OLD.state = 'open' AND NEW.state = 'open' THEN
    changed := ARRAY['revision'];  -- a decision or a finding recorded
  ELSIF OLD.state = 'open' AND NEW.state = 'concluded' THEN
    -- The signature freezes the evidence gathered for the period, with its checksum.
    IF jsonb_typeof(NEW.evidence) IS DISTINCT FROM 'object'
       OR NEW.evidence_sha256 !~ '^[0-9a-f]{64}$' THEN
      RAISE EXCEPTION 'A concluded periodic review holds its frozen evidence';
    END IF;
    changed := ARRAY['state', 'revision', 'outcome', 'summary', 'quality_records', 'next_due',
                     'concluded_at', 'evidence', 'evidence_sha256'];
  ELSIF OLD.state = 'open' AND NEW.state = 'cancelled' THEN
    changed := ARRAY['state', 'revision', 'cancelled_at'];
  ELSE
    RAISE EXCEPTION 'A periodic review is concluded or cancelled once and is then immutable';
  END IF;
  IF (to_jsonb(OLD) - changed) IS DISTINCT FROM (to_jsonb(NEW) - changed) THEN
    RAISE EXCEPTION 'What a periodic review recorded is never edited';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER validation_periodic_review_guard
BEFORE UPDATE OR DELETE ON validation_periodicreview
FOR EACH ROW EXECUTE FUNCTION validation_guard_periodic_review();

CREATE FUNCTION validation_guard_periodic_review_insert() RETURNS trigger AS $$
BEGIN
  IF NEW.state <> 'open' OR NEW.revision <> 1 OR NEW.outcome <> '' OR NEW.summary <> ''
     OR NEW.quality_records <> '' OR NEW.next_due IS NOT NULL OR NEW.concluded_at IS NOT NULL
     OR NEW.evidence IS NOT NULL OR NEW.evidence_sha256 <> ''
     OR NEW.cancelled_at IS NOT NULL THEN
    RAISE EXCEPTION 'A periodic review starts open';
  END IF;
  -- The sample is the ids of the events drawn, no more than the number asked for.
  IF jsonb_typeof(NEW.sample) IS DISTINCT FROM 'array'
     OR jsonb_array_length(NEW.sample) > NEW.sample_size
     OR EXISTS (SELECT 1 FROM jsonb_array_elements(NEW.sample) AS item
                 WHERE jsonb_typeof(item) <> 'string') THEN
    RAISE EXCEPTION 'A periodic review samples at most the number of events it asks for';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER validation_periodic_review_insert_guard
BEFORE INSERT ON validation_periodicreview
FOR EACH ROW EXECUTE FUNCTION validation_guard_periodic_review_insert();

CREATE FUNCTION validation_guard_review_finding() RETURNS trigger AS $$
DECLARE
  changed text[];
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Findings of a periodic review cannot be deleted';
  END IF;
  IF NEW.revision <> OLD.revision + 1 THEN
    RAISE EXCEPTION 'A finding advances its revision by one';
  END IF;
  IF OLD.state = 'open' AND NEW.state = 'closed' THEN
    changed := ARRAY['state', 'revision', 'closure', 'closed_at'];
  ELSIF OLD.state = 'open' AND NEW.state = 'withdrawn' THEN
    IF (SELECT state FROM validation_periodicreview WHERE id = NEW.review_id) <> 'open' THEN
      RAISE EXCEPTION 'A finding is withdrawn only while its review is open';
    END IF;
    changed := ARRAY['state', 'revision', 'withdrawn_at'];
  ELSE
    RAISE EXCEPTION 'A finding is closed or withdrawn once and is then immutable';
  END IF;
  IF (to_jsonb(OLD) - changed) IS DISTINCT FROM (to_jsonb(NEW) - changed) THEN
    RAISE EXCEPTION 'What a finding recorded is never edited';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER validation_review_finding_guard
BEFORE UPDATE OR DELETE ON validation_reviewfinding
FOR EACH ROW EXECUTE FUNCTION validation_guard_review_finding();

CREATE FUNCTION validation_guard_review_finding_insert() RETURNS trigger AS $$
BEGIN
  IF NEW.state <> 'open' OR NEW.revision <> 1 OR NEW.closure <> ''
     OR NEW.closed_at IS NOT NULL OR NEW.withdrawn_at IS NOT NULL THEN
    RAISE EXCEPTION 'A finding starts open';
  END IF;
  IF (SELECT state FROM validation_periodicreview WHERE id = NEW.review_id) <> 'open' THEN
    RAISE EXCEPTION 'Findings are recorded while the review is open';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER validation_review_finding_insert_guard
BEFORE INSERT ON validation_reviewfinding
FOR EACH ROW EXECUTE FUNCTION validation_guard_review_finding_insert();

CREATE FUNCTION validation_guard_access_decision() RETURNS trigger AS $$
DECLARE
  review record;
  finding record;
BEGIN
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'Access decisions are append-only';
  END IF;
  SELECT kind, state INTO review FROM validation_periodicreview WHERE id = NEW.review_id;
  IF review.kind <> 'access' OR review.state <> 'open' THEN
    RAISE EXCEPTION 'Access decisions are recorded on an open access review';
  END IF;
  IF jsonb_typeof(NEW.roles) IS DISTINCT FROM 'array' THEN
    RAISE EXCEPTION 'An access decision records the account''s roles';
  END IF;
  IF NEW.finding_id IS NOT NULL THEN
    SELECT review_id, account_id INTO finding FROM validation_reviewfinding
     WHERE id = NEW.finding_id;
    IF finding.review_id <> NEW.review_id
       OR finding.account_id IS DISTINCT FROM NEW.account_id THEN
      RAISE EXCEPTION 'A change needed is followed up by a finding of the same review and account';
    END IF;
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER validation_access_decision_guard
BEFORE INSERT OR UPDATE OR DELETE ON validation_accessdecision
FOR EACH ROW EXECUTE FUNCTION validation_guard_access_decision();
"""

REVERSE = """
DROP TRIGGER IF EXISTS validation_access_decision_guard ON validation_accessdecision;
DROP FUNCTION IF EXISTS validation_guard_access_decision();
DROP TRIGGER IF EXISTS validation_review_finding_insert_guard ON validation_reviewfinding;
DROP FUNCTION IF EXISTS validation_guard_review_finding_insert();
DROP TRIGGER IF EXISTS validation_review_finding_guard ON validation_reviewfinding;
DROP FUNCTION IF EXISTS validation_guard_review_finding();
DROP TRIGGER IF EXISTS validation_periodic_review_insert_guard ON validation_periodicreview;
DROP FUNCTION IF EXISTS validation_guard_periodic_review_insert();
DROP TRIGGER IF EXISTS validation_periodic_review_guard ON validation_periodicreview;
DROP FUNCTION IF EXISTS validation_guard_periodic_review();
"""


class Migration(migrations.Migration):
    dependencies = [("validation", "0003_periodic_reviews")]

    operations = [migrations.RunSQL(SQL, REVERSE)]
