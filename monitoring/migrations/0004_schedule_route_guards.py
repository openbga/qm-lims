"""The database guards of sampling schedules, missed samples, routes and their stops.

A schedule is never deleted, starts in use at revision 1 and changes once, when it ends (its end
fields only, with a new revision). A missed sample is never changed or deleted. A route is never
deleted and starts in use at revision 1; while in use, what it is stays fixed and every change
of its points advances its revision; once retired it never changes. Its stops are added,
reordered or removed only while it is in use, and a stop keeps its route and point. The guards
read the route under a share lock, as the services lock it.
"""

from django.db import migrations

GUARD = """
CREATE FUNCTION monitoring_guard_schedule() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'A sampling schedule is never deleted';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF NEW.revision <> 1 OR NEW.ended_at IS NOT NULL THEN
      RAISE EXCEPTION 'A sampling schedule starts in use at revision 1';
    END IF;
    RETURN NEW;
  END IF;
  IF OLD.ended_at IS NULL AND NEW.ended_at IS NOT NULL AND NEW.revision > OLD.revision
     AND (to_jsonb(OLD) - 'ended_at' - 'ended_by_id' - 'end_reason' - 'revision')
         = (to_jsonb(NEW) - 'ended_at' - 'ended_by_id' - 'end_reason' - 'revision') THEN
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'A sampling schedule changes only when it ends, once';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER monitoring_schedule_guard
  BEFORE INSERT OR UPDATE OR DELETE ON monitoring_schedule
  FOR EACH ROW EXECUTE FUNCTION monitoring_guard_schedule();

CREATE FUNCTION monitoring_guard_missed() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'A missed sample is never changed or deleted';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER monitoring_missed_guard
  BEFORE UPDATE OR DELETE ON monitoring_missed
  FOR EACH ROW EXECUTE FUNCTION monitoring_guard_missed();

CREATE FUNCTION monitoring_guard_route() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'A sampling route is never deleted';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF NEW.revision <> 1 OR NEW.retired_at IS NOT NULL THEN
      RAISE EXCEPTION 'A sampling route starts in use at revision 1';
    END IF;
    RETURN NEW;
  END IF;
  IF OLD.retired_at IS NULL AND NEW.revision > OLD.revision
     AND (to_jsonb(OLD) - 'retired_at' - 'retired_by_id' - 'retire_reason' - 'revision')
         = (to_jsonb(NEW) - 'retired_at' - 'retired_by_id' - 'retire_reason' - 'revision') THEN
    RETURN NEW;
  END IF;
  RAISE EXCEPTION 'A sampling route keeps what it is, and a retired route never changes';
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER monitoring_route_guard
  BEFORE INSERT OR UPDATE OR DELETE ON monitoring_route
  FOR EACH ROW EXECUTE FUNCTION monitoring_guard_route();

CREATE FUNCTION monitoring_guard_stop() RETURNS trigger AS $$
DECLARE
  retired timestamptz;
  found boolean;
BEGIN
  SELECT true, retired_at INTO found, retired FROM monitoring_route
    WHERE id = CASE WHEN TG_OP = 'DELETE' THEN OLD.route_id ELSE NEW.route_id END FOR SHARE;
  IF found IS NULL OR retired IS NOT NULL THEN
    RAISE EXCEPTION 'The points of a route change only while it is in use';
  END IF;
  IF TG_OP = 'DELETE' THEN
    RETURN OLD;
  END IF;
  IF TG_OP = 'UPDATE' AND (NEW.route_id <> OLD.route_id OR NEW.point_id <> OLD.point_id) THEN
    RAISE EXCEPTION 'A route stop keeps its route and point';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER monitoring_stop_guard
  BEFORE INSERT OR UPDATE OR DELETE ON monitoring_stop
  FOR EACH ROW EXECUTE FUNCTION monitoring_guard_stop();
"""
GUARD_REVERSE = """
DROP TRIGGER monitoring_stop_guard ON monitoring_stop;
DROP FUNCTION monitoring_guard_stop();
DROP TRIGGER monitoring_route_guard ON monitoring_route;
DROP FUNCTION monitoring_guard_route();
DROP TRIGGER monitoring_missed_guard ON monitoring_missed;
DROP FUNCTION monitoring_guard_missed();
DROP TRIGGER monitoring_schedule_guard ON monitoring_schedule;
DROP FUNCTION monitoring_guard_schedule();
"""


class Migration(migrations.Migration):
    dependencies = [("monitoring", "0003_schedules_routes")]

    operations = [migrations.RunSQL(GUARD, GUARD_REVERSE)]
