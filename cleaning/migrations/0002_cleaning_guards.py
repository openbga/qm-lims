"""The database guards of cleaning verification plans, versions, verifications and samples.

A plan never changes and is never deleted. A version is never deleted and starts as a draft at
revision 1; while it is a draft its basis, visual inspection and clean hold time change with a
new revision and its locations and residues are added or removed (each adding or removing one
advances it too); approval sets only its state, approval time and frozen content, with a new
revision; once approved only ``superseded_at`` is set, once. A location or a residue is never
changed, and is added or removed only while its version is a draft.

A verification is never deleted and starts open at revision 1 under an approved version; what was
recorded when it started never changes, the visual inspection is recorded once, every change
advances its revision, and once concluded it never changes. A sample is never changed or deleted,
and is added only to an open verification, at a location of its plan version. The guards read
the parent rows under a share lock, as the services lock them.
"""

from django.db import migrations

GUARD = """
CREATE FUNCTION cleaning_guard_plan() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'A cleaning verification plan never changes and is never deleted';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER cleaning_plan_guard
  BEFORE UPDATE OR DELETE ON cleaning_plan
  FOR EACH ROW EXECUTE FUNCTION cleaning_guard_plan();

CREATE FUNCTION cleaning_guard_version() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'A cleaning plan version is never deleted';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF NEW.state <> 'draft' OR NEW.revision <> 1 THEN
      RAISE EXCEPTION 'A cleaning plan version starts as a draft at revision 1';
    END IF;
    RETURN NEW;
  END IF;
  IF NEW.plan_id <> OLD.plan_id OR NEW.version <> OLD.version
     OR NEW.drafted_by_id <> OLD.drafted_by_id OR NEW.drafted_at <> OLD.drafted_at THEN
    RAISE EXCEPTION 'A cleaning plan version keeps its plan, number and author';
  END IF;
  IF OLD.state = 'draft' AND NEW.state = 'draft' THEN
    IF NEW.revision <= OLD.revision THEN
      RAISE EXCEPTION 'A change of a draft advances its revision';
    END IF;
    RETURN NEW;
  END IF;
  IF OLD.state = 'draft' AND NEW.state = 'approved' THEN
    IF NEW.revision <= OLD.revision
       OR (to_jsonb(OLD) - 'state' - 'approved_at' - 'content' - 'content_hash' - 'revision')
          <> (to_jsonb(NEW) - 'state' - 'approved_at' - 'content' - 'content_hash' - 'revision')
    THEN
      RAISE EXCEPTION 'Approving a cleaning plan version changes only its state and frozen content';
    END IF;
    RETURN NEW;
  END IF;
  IF OLD.state = 'approved' AND OLD.superseded_at IS NULL AND NEW.superseded_at IS NOT NULL
     AND (to_jsonb(OLD) - 'superseded_at') = (to_jsonb(NEW) - 'superseded_at') THEN
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'An approved cleaning plan version does not change';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER cleaning_version_guard
  BEFORE INSERT OR UPDATE OR DELETE ON cleaning_version
  FOR EACH ROW EXECUTE FUNCTION cleaning_guard_version();

CREATE FUNCTION cleaning_guard_location() RETURNS trigger AS $$
DECLARE
  version_state text;
BEGIN
  IF TG_OP = 'UPDATE' THEN
    RAISE EXCEPTION 'A sampling location does not change';
  END IF;
  SELECT state INTO version_state FROM cleaning_version
    WHERE id = CASE WHEN TG_OP = 'DELETE' THEN OLD.version_id ELSE NEW.version_id END FOR SHARE;
  IF version_state <> 'draft' THEN
    RAISE EXCEPTION 'A sampling location is added or removed only while its version is a draft';
  END IF;
  IF TG_OP = 'DELETE' THEN
    RETURN OLD;
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER cleaning_location_guard
  BEFORE INSERT OR UPDATE OR DELETE ON cleaning_location
  FOR EACH ROW EXECUTE FUNCTION cleaning_guard_location();

CREATE FUNCTION cleaning_guard_residue() RETURNS trigger AS $$
DECLARE
  version_state text;
BEGIN
  IF TG_OP = 'UPDATE' THEN
    RAISE EXCEPTION 'A residue limit does not change';
  END IF;
  SELECT v.state INTO version_state
    FROM cleaning_location l JOIN cleaning_version v ON v.id = l.version_id
    WHERE l.id = CASE WHEN TG_OP = 'DELETE' THEN OLD.location_id ELSE NEW.location_id END
    FOR SHARE OF v;
  IF version_state IS DISTINCT FROM 'draft' THEN
    RAISE EXCEPTION 'A residue limit is added or removed only while its version is a draft';
  END IF;
  IF TG_OP = 'DELETE' THEN
    RETURN OLD;
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER cleaning_residue_guard
  BEFORE INSERT OR UPDATE OR DELETE ON cleaning_residue
  FOR EACH ROW EXECUTE FUNCTION cleaning_guard_residue();

CREATE FUNCTION cleaning_guard_verification() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'A cleaning verification is never deleted';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF NEW.state <> 'open' OR NEW.revision <> 1 OR NEW.visual <> '' THEN
      RAISE EXCEPTION 'A cleaning verification starts open at revision 1';
    END IF;
    IF (SELECT state FROM cleaning_version WHERE id = NEW.version_id FOR SHARE) <> 'approved' THEN
      RAISE EXCEPTION 'A cleaning verification is started under an approved plan version';
    END IF;
    RETURN NEW;
  END IF;
  IF OLD.state <> 'open' THEN
    RAISE EXCEPTION 'A concluded cleaning verification does not change';
  END IF;
  IF NEW.revision <= OLD.revision THEN
    RAISE EXCEPTION 'A change of a cleaning verification advances its revision';
  END IF;
  IF NEW.version_id <> OLD.version_id OR NEW.follows_id IS DISTINCT FROM OLD.follows_id
     OR NEW.cleaning_reference <> OLD.cleaning_reference OR NEW.product <> OLD.product
     OR NEW.batch <> OLD.batch OR NEW.cleaned_at <> OLD.cleaned_at
     OR NEW.started_by_id <> OLD.started_by_id OR NEW.started_at <> OLD.started_at THEN
    RAISE EXCEPTION 'What was recorded when a cleaning verification started does not change';
  END IF;
  IF OLD.visual <> ''
     AND (NEW.visual <> OLD.visual OR NEW.visual_note <> OLD.visual_note
          OR NEW.visual_reference <> OLD.visual_reference
          OR NEW.visual_by_id IS DISTINCT FROM OLD.visual_by_id
          OR NEW.visual_at IS DISTINCT FROM OLD.visual_at) THEN
    RAISE EXCEPTION 'The visual inspection of a cleaning verification is recorded once';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER cleaning_verification_guard
  BEFORE INSERT OR UPDATE OR DELETE ON cleaning_verification
  FOR EACH ROW EXECUTE FUNCTION cleaning_guard_verification();

CREATE FUNCTION cleaning_guard_sample() RETURNS trigger AS $$
DECLARE
  verification record;
BEGIN
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'A cleaning sample is never changed or deleted';
  END IF;
  SELECT state, version_id INTO verification FROM cleaning_verification
    WHERE id = NEW.verification_id FOR SHARE;
  IF verification.state <> 'open' THEN
    RAISE EXCEPTION 'A cleaning sample is logged only on an open verification';
  END IF;
  IF (SELECT version_id FROM cleaning_location WHERE id = NEW.location_id)
     <> verification.version_id THEN
    RAISE EXCEPTION 'A cleaning sample is taken at a location of its verification''s plan version';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER cleaning_sample_guard
  BEFORE INSERT OR UPDATE OR DELETE ON cleaning_sample
  FOR EACH ROW EXECUTE FUNCTION cleaning_guard_sample();
"""

REVERSE = """
DROP TRIGGER cleaning_sample_guard ON cleaning_sample;
DROP FUNCTION cleaning_guard_sample();
DROP TRIGGER cleaning_verification_guard ON cleaning_verification;
DROP FUNCTION cleaning_guard_verification();
DROP TRIGGER cleaning_residue_guard ON cleaning_residue;
DROP FUNCTION cleaning_guard_residue();
DROP TRIGGER cleaning_location_guard ON cleaning_location;
DROP FUNCTION cleaning_guard_location();
DROP TRIGGER cleaning_version_guard ON cleaning_version;
DROP FUNCTION cleaning_guard_version();
DROP TRIGGER cleaning_plan_guard ON cleaning_plan;
DROP FUNCTION cleaning_guard_plan();
"""


class Migration(migrations.Migration):
    dependencies = [("cleaning", "0001_initial")]

    operations = [migrations.RunSQL(GUARD, REVERSE)]
