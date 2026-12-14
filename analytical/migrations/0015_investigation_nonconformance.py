"""The nonconformance an investigation's signed conclusion keeps.

``nonconformance`` holds what the conclusion froze (the reference recorded, or the reason none
is needed) and is empty while the investigation is open (check constraint). The guard of 0002 is
kept as it was, with the column added to what a conclusion changes and two rules more: what is
kept is a reference with its number or a reason none is needed, and a confirmed result is
concluded only with one of them. The column has a database default, so an instance still
running the previous code inserts an investigation as before; a confirmed conclusion signed on
that instance during the deployment is refused (it names no nonconformance) and is signed again
once the new release serves.
"""

from django.db import migrations, models

PREVIOUS = """
CREATE OR REPLACE FUNCTION analytical_guard_investigation() RETURNS trigger AS $$
DECLARE
  mutable text[] := ARRAY['phase', 'outcome', 'assignable_cause', 'conclusion', 'closed_at',
                          'revision'];
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Investigations cannot be deleted';
  END IF;
  IF OLD.phase = 'closed' OR
     (to_jsonb(OLD) - mutable) IS DISTINCT FROM (to_jsonb(NEW) - mutable) THEN
    RAISE EXCEPTION 'Closed investigations and investigation identity are immutable';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""
# nonconformances.0004_signed_lab_ops_requests rebuilds this function from FORWARD and adds a
# clause that accepts a waiting Lab Ops request. A later migration that redefines the function
# starts from the text built there, not from FORWARD, or it drops that clause.
FORWARD = """
CREATE OR REPLACE FUNCTION analytical_guard_investigation() RETURNS trigger AS $$
DECLARE
  mutable text[] := ARRAY['phase', 'outcome', 'assignable_cause', 'conclusion', 'closed_at',
                          'revision', 'nonconformance'];
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Investigations cannot be deleted';
  END IF;
  IF OLD.phase = 'closed' OR
     (to_jsonb(OLD) - mutable) IS DISTINCT FROM (to_jsonb(NEW) - mutable) THEN
    RAISE EXCEPTION 'Closed investigations and investigation identity are immutable';
  END IF;
  IF NEW.nonconformance <> '{}'::jsonb AND NOT (
       (COALESCE(NEW.nonconformance ->> 'kind', '') = 'reference'
        AND btrim(COALESCE(NEW.nonconformance ->> 'number', '')) <> '')
       OR (COALESCE(NEW.nonconformance ->> 'kind', '') = 'not_needed'
           AND btrim(COALESCE(NEW.nonconformance ->> 'reason', '')) <> '')) THEN
    RAISE EXCEPTION 'A kept nonconformance is a reference with its number or a reason none is needed';
  END IF;
  IF NEW.phase = 'closed' AND NEW.outcome = 'confirmed' AND NEW.nonconformance = '{}'::jsonb THEN
    RAISE EXCEPTION 'A confirmed result is concluded with a nonconformance or the reason none is needed';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("analytical", "0014_plate_sets"),
    ]

    operations = [
        migrations.AddField(
            model_name="investigation",
            name="nonconformance",
            field=models.JSONField(blank=True, db_default={}, default=dict),
        ),
        migrations.AddConstraint(
            model_name="investigation",
            constraint=models.CheckConstraint(
                condition=models.Q(("phase", "closed"), ("nonconformance", {}), _connector="OR"),
                name="analytical_investigation_nonconformance_kept",
            ),
        ),
        migrations.RunSQL(FORWARD, PREVIOUS),
    ]
