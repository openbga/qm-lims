"""Aliquots taken from an aliquot (``sampling.aliquots``).

An aliquot may now be taken from another aliquot of the same sample (``parent``): it is
numbered among the aliquots taken from that aliquot and identified by that aliquot's identifier
and "-A" with its number, so the identifier column is widened. The insert guard of 0007 now also
accepts an aliquot taken from an aliquot of its own sample that has not ended (used up, disposed
of or withdrawn); one taken from the sample itself is guarded as before. The custody guard
refuses to withdraw an aliquot as recorded in error while an aliquot taken from it stands, and
locks the aliquot against an aliquot being taken from it meanwhile (the insert guard reads the
aliquot it is taken from FOR SHARE). How much is left of the aliquot is checked by the services
under the lot and sample locks, not here.

Reversing it restores the guards of 0007 and the numbering per sample, which fails (and changes
nothing) once an aliquot was taken from an aliquot: aliquots are fixed once recorded.
"""

import django.db.models.deletion
from django.db import migrations, models

GUARD = """
CREATE OR REPLACE FUNCTION sampling_guard_aliquot() RETURNS trigger AS $$
DECLARE
  source record;
BEGIN
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'Aliquots of lot samples are fixed once recorded';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM sampling_samplereceipt
    WHERE sample_id = NEW.sample_id AND status = 'accepted' FOR SHARE
  ) THEN
    RAISE EXCEPTION 'An aliquot is taken only from a sample whose receipt is accepted';
  END IF;
  IF NEW.parent_id IS NULL THEN
    IF EXISTS (
      SELECT 1 FROM sampling_samplecustody WHERE sample_id = NEW.sample_id AND kind = 'disposed'
    ) THEN
      RAISE EXCEPTION 'No aliquot is taken from a lot sample that was disposed of';
    END IF;
    IF NEW.identifier IS DISTINCT FROM (
      SELECT reference || '-A' || NEW.number FROM quality_sample WHERE id = NEW.sample_id FOR SHARE
    ) THEN
      RAISE EXCEPTION 'An aliquot is identified by its sample and its number';
    END IF;
  ELSE
    SELECT sample_id, identifier INTO source
      FROM sampling_samplealiquot WHERE id = NEW.parent_id FOR SHARE;
    IF source.sample_id IS DISTINCT FROM NEW.sample_id THEN
      RAISE EXCEPTION 'An aliquot is taken from an aliquot of its own sample';
    END IF;
    IF EXISTS (
      SELECT 1 FROM sampling_aliquotcustody WHERE aliquot_id = NEW.parent_id AND kind <> 'moved'
    ) THEN
      RAISE EXCEPTION 'No aliquot is taken from an aliquot that ended';
    END IF;
    IF NEW.identifier IS DISTINCT FROM source.identifier || '-A' || NEW.number THEN
      RAISE EXCEPTION 'An aliquot is identified by the aliquot it was taken from and its number';
    END IF;
  END IF;
  IF (SELECT state FROM stability_storagelocation WHERE id = NEW.location_id FOR SHARE)
     <> 'in_use' THEN
    RAISE EXCEPTION 'An aliquot is put only in a storage location in use';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION sampling_guard_aliquot_custody() RETURNS trigger AS $$
BEGIN
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'Custody records of aliquots are append-only';
  END IF;
  PERFORM 1 FROM sampling_samplealiquot WHERE id = NEW.aliquot_id FOR NO KEY UPDATE;
  IF EXISTS (
    SELECT 1 FROM sampling_aliquotcustody WHERE aliquot_id = NEW.aliquot_id AND kind <> 'moved'
  ) THEN
    RAISE EXCEPTION 'Nothing more is recorded on an aliquot that ended';
  END IF;
  IF NEW.kind = 'moved' AND
     (SELECT state FROM stability_storagelocation WHERE id = NEW.to_location_id FOR SHARE)
     <> 'in_use' THEN
    RAISE EXCEPTION 'An aliquot is moved only to a storage location in use';
  END IF;
  IF NEW.kind = 'withdrawn' AND EXISTS (
    SELECT 1 FROM sampling_aliquotcustody WHERE aliquot_id = NEW.aliquot_id
  ) THEN
    RAISE EXCEPTION 'An aliquot that was moved is not withdrawn as recorded in error';
  END IF;
  IF NEW.kind = 'withdrawn' AND EXISTS (
    SELECT 1 FROM sampling_samplealiquot c
     WHERE c.parent_id = NEW.aliquot_id
       AND NOT EXISTS (
         SELECT 1 FROM sampling_aliquotcustody w WHERE w.aliquot_id = c.id AND w.kind = 'withdrawn'
       )
  ) THEN
    RAISE EXCEPTION 'An aliquot another aliquot was taken from is not withdrawn as recorded in error';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

# The functions as 0007 created them.
REVERSE = """
CREATE OR REPLACE FUNCTION sampling_guard_aliquot() RETURNS trigger AS $$
BEGIN
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'Aliquots of lot samples are fixed once recorded';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM sampling_samplereceipt
    WHERE sample_id = NEW.sample_id AND status = 'accepted' FOR SHARE
  ) THEN
    RAISE EXCEPTION 'An aliquot is taken only from a sample whose receipt is accepted';
  END IF;
  IF EXISTS (
    SELECT 1 FROM sampling_samplecustody WHERE sample_id = NEW.sample_id AND kind = 'disposed'
  ) THEN
    RAISE EXCEPTION 'No aliquot is taken from a lot sample that was disposed of';
  END IF;
  IF NEW.identifier IS DISTINCT FROM (
    SELECT reference || '-A' || NEW.number FROM quality_sample WHERE id = NEW.sample_id FOR SHARE
  ) THEN
    RAISE EXCEPTION 'An aliquot is identified by its sample and its number';
  END IF;
  IF (SELECT state FROM stability_storagelocation WHERE id = NEW.location_id FOR SHARE)
     <> 'in_use' THEN
    RAISE EXCEPTION 'An aliquot is put only in a storage location in use';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION sampling_guard_aliquot_custody() RETURNS trigger AS $$
BEGIN
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'Custody records of aliquots are append-only';
  END IF;
  PERFORM 1 FROM sampling_samplealiquot WHERE id = NEW.aliquot_id FOR SHARE;
  IF EXISTS (
    SELECT 1 FROM sampling_aliquotcustody WHERE aliquot_id = NEW.aliquot_id AND kind <> 'moved'
  ) THEN
    RAISE EXCEPTION 'Nothing more is recorded on an aliquot that ended';
  END IF;
  IF NEW.kind = 'moved' AND
     (SELECT state FROM stability_storagelocation WHERE id = NEW.to_location_id FOR SHARE)
     <> 'in_use' THEN
    RAISE EXCEPTION 'An aliquot is moved only to a storage location in use';
  END IF;
  IF NEW.kind = 'withdrawn' AND EXISTS (
    SELECT 1 FROM sampling_aliquotcustody WHERE aliquot_id = NEW.aliquot_id
  ) THEN
    RAISE EXCEPTION 'An aliquot that was moved is not withdrawn as recorded in error';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("sampling", "0007_sample_aliquots"),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="samplealiquot",
            name="sample_aliquot_number",
        ),
        migrations.AddField(
            model_name="samplealiquot",
            name="parent",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="aliquots",
                to="sampling.samplealiquot",
                verbose_name="taken from",
            ),
        ),
        migrations.AlterField(
            model_name="samplealiquot",
            name="identifier",
            field=models.CharField(max_length=120, unique=True),
        ),
        migrations.AddConstraint(
            model_name="samplealiquot",
            constraint=models.UniqueConstraint(
                condition=models.Q(("parent__isnull", True)),
                fields=("sample", "number"),
                name="sample_aliquot_number",
            ),
        ),
        migrations.AddConstraint(
            model_name="samplealiquot",
            constraint=models.UniqueConstraint(
                condition=models.Q(("parent__isnull", False)),
                fields=("parent", "number"),
                name="sample_aliquot_parent_number",
            ),
        ),
        migrations.RunSQL(GUARD, REVERSE),
    ]
