"""The database guards of stability reports and summary review intervals.

A report is never deleted and starts awaiting signature at revision 1. What it was written from
and holds (its kind, protocol, study, previous report, conclusion, frozen content and its hash,
author and writing time) never changes; while it awaits signature only its state, signing or
withdrawal time and revision change, and every change advances the revision. Once signed or
withdrawn it never changes. A study is linked to a report only while it awaits signature at its
first revision and only when the frozen content holds it, and a link is never changed or removed.
A summary review interval is never changed or deleted: a new one is set instead.
"""

from django.db import migrations

GUARD = """
CREATE FUNCTION stability_guard_report() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'A stability report is never deleted';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF NEW.state <> 'awaiting' OR NEW.revision <> 1 THEN
      RAISE EXCEPTION 'A stability report starts awaiting signature at revision 1';
    END IF;
    RETURN NEW;
  END IF;
  IF OLD.state <> 'awaiting' THEN
    RAISE EXCEPTION 'A signed or withdrawn stability report never changes';
  END IF;
  IF (to_jsonb(OLD) - 'state' - 'signed_at' - 'withdrawn_at' - 'revision')
     IS DISTINCT FROM
     (to_jsonb(NEW) - 'state' - 'signed_at' - 'withdrawn_at' - 'revision') THEN
    RAISE EXCEPTION 'What a stability report holds is fixed when it is written';
  END IF;
  IF NEW.revision <= OLD.revision THEN
    RAISE EXCEPTION 'A change of a stability report advances its revision';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER stability_report_guard
  BEFORE INSERT OR UPDATE OR DELETE ON stability_stabilityreport
  FOR EACH ROW EXECUTE FUNCTION stability_guard_report();

CREATE FUNCTION stability_guard_report_study() RETURNS trigger AS $$
DECLARE
  parent stability_stabilityreport%ROWTYPE;
BEGIN
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'The studies of a stability report are written with it and never change';
  END IF;
  SELECT * INTO parent FROM stability_stabilityreport WHERE id = NEW.report_id FOR SHARE;
  IF parent.state IS DISTINCT FROM 'awaiting' OR parent.revision <> 1 THEN
    RAISE EXCEPTION 'The studies of a stability report are written with it and never change';
  END IF;
  IF NOT (parent.content -> 'studies') @> jsonb_build_array(jsonb_build_object('id', NEW.study_id)) THEN
    RAISE EXCEPTION 'A stability report is linked only to the studies its content holds';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER stability_report_study_guard
  BEFORE INSERT OR UPDATE OR DELETE ON stability_stabilityreportstudy
  FOR EACH ROW EXECUTE FUNCTION stability_guard_report_study();

CREATE FUNCTION stability_guard_summary_schedule() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'A summary review interval is never changed or deleted; set a new one';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER stability_summary_schedule_guard
  BEFORE UPDATE OR DELETE ON stability_summaryschedule
  FOR EACH ROW EXECUTE FUNCTION stability_guard_summary_schedule();
"""
GUARD_REVERSE = """
DROP TRIGGER stability_summary_schedule_guard ON stability_summaryschedule;
DROP FUNCTION stability_guard_summary_schedule();
DROP TRIGGER stability_report_study_guard ON stability_stabilityreportstudy;
DROP FUNCTION stability_guard_report_study();
DROP TRIGGER stability_report_guard ON stability_stabilityreport;
DROP FUNCTION stability_guard_report();
"""


class Migration(migrations.Migration):
    dependencies = [("stability", "0012_stability_reports")]

    operations = [migrations.RunSQL(GUARD, GUARD_REVERSE)]
