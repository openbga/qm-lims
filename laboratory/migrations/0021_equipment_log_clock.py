"""Keep the equipment log's guards on one clock.

Two guards of 0020 compared a time taken from the application's clock with the start of the
database transaction. The two clocks belong to different machines: when the database's ran a few
milliseconds ahead, a service report stored with its work, or the audit entry of an identity
change, looked older than the transaction and the database refused a valid change.

A service report now takes its time from the database, so the work guard compares the
database's clock with itself and still accepts a report only in the transaction that stores it.

The identity guard no longer compares times. The audit entry it requires already states the
identity and the revision before and after the change. The guard now also refuses a revision
that goes back, so a revision is used once and no entry of an earlier change can stand in for a
later one.
"""

import django.db.models.functions.datetime
from django.db import migrations, models

GUARD = r"""
CREATE OR REPLACE FUNCTION laboratory_guard_equipment() RETURNS trigger AS $$
DECLARE
  changeable text[] := ARRAY['state','revision','status_changed_by_id','status_changed_at',
                            'manufacturer','model','serial_number'];
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Equipment records cannot be deleted';
  END IF;
  IF to_jsonb(OLD) - changeable IS DISTINCT FROM to_jsonb(NEW) - changeable THEN
    RAISE EXCEPTION 'Equipment identity is immutable';
  END IF;%(once)s
  IF (NEW.manufacturer, NEW.model, NEW.serial_number) IS DISTINCT FROM
     (OLD.manufacturer, OLD.model, OLD.serial_number) THEN
    IF NEW.revision <> OLD.revision + 1
       OR (NEW.state, NEW.status_changed_at, NEW.status_changed_by_id) IS DISTINCT FROM
          (OLD.state, OLD.status_changed_at, OLD.status_changed_by_id)
       OR NOT EXISTS (
         SELECT FROM core_auditevent a
         WHERE a.object_type = 'laboratory.equipment' AND a.object_id = OLD.id::text
           AND a.action = 'equipment.identity_changed' AND a.reason !~ '^\s*$'%(timed)s
           AND a.before @> jsonb_build_object('manufacturer', OLD.manufacturer,
                 'model', OLD.model, 'serial_number', OLD.serial_number, 'revision', OLD.revision)
           AND a.after @> jsonb_build_object('manufacturer', NEW.manufacturer,
                 'model', NEW.model, 'serial_number', NEW.serial_number, 'revision', NEW.revision)
       ) THEN
      RAISE EXCEPTION 'A reasoned audit entry must accompany an equipment identity change';
    END IF;
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""
# A revision never goes back (an update that leaves the identity alone may keep it).
ONCE = """
  IF NEW.revision < OLD.revision THEN
    RAISE EXCEPTION 'An equipment revision never goes back';
  END IF;"""
# As 0020 wrote it, for the reverse.
TIMED = "\n           AND a.occurred_at >= transaction_timestamp()"
FORWARD = GUARD % {"once": ONCE, "timed": ""}
REVERSE = GUARD % {"once": "", "timed": TIMED}


class Migration(migrations.Migration):
    dependencies = [("laboratory", "0020_equipment_log")]

    operations = [
        migrations.AlterField(
            model_name="servicereport",
            name="uploaded_at",
            field=models.DateTimeField(
                db_default=django.db.models.functions.datetime.Now(), editable=False
            ),
        ),
        migrations.RunSQL(FORWARD, reverse_sql=REVERSE),
    ]
