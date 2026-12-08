"""The quantity used by the tests of stability pulls and reassessments (``analytical.sample_use``).

A test of a pull or of a reassessment takes its portion from what it belongs to (the material
pulled, the sample taken for the reassessment), so its uses name no lot sample: the sample
becomes optional, and an aliquot is still named only with its sample. The insert guard of 0021
now also accepts a use of an open test of a pull that was pulled, in an active study, or of an
open reassessment, naming no sample or aliquot; the withdrawal guard accepts a withdrawal while
that test is open and its pull or reassessment still takes testing. A test of a lot is guarded as
before. What is left is checked by the services under the subject's lock, not here.

Reversing it restores the guards of 0021 and makes the sample required again, which fails (and
changes nothing) once a test of a pull or a reassessment has recorded a use: uses are append-only.
"""

import django.db.models.deletion
from django.db import migrations, models

GUARD = """
CREATE OR REPLACE FUNCTION analytical_guard_sample_use() RETURNS trigger AS $$
DECLARE
  tested record;
BEGIN
  SELECT t.lot_id, t.sample_id, t.pull_id, t.reassessment_id, t.state,
         l.state AS lot_state, p.state AS pull_state, s.state AS study_state,
         r.state AS reassessment_state
    INTO tested
    FROM analytical_analyticaltest t
    LEFT JOIN quality_lot l ON l.id = t.lot_id
    LEFT JOIN stability_pull p ON p.id = t.pull_id
    LEFT JOIN stability_study s ON s.id = p.study_id
    LEFT JOIN quality_reassessment r ON r.id = t.reassessment_id
   WHERE t.id = NEW.test_id;
  IF tested.lot_id IS NULL THEN
    IF NEW.sample_id IS NOT NULL OR NEW.aliquot_id IS NOT NULL THEN
      RAISE EXCEPTION
        'A test of a stability pull or a reassessment uses what it belongs to, not a lot sample';
    END IF;
    IF tested.state <> 'open' THEN
      RAISE EXCEPTION 'A quantity of sample used is recorded on an open test';
    END IF;
    IF tested.pull_id IS NOT NULL
       AND (tested.pull_state <> 'pulled' OR tested.study_state <> 'active') THEN
      RAISE EXCEPTION
        'A quantity used is recorded while the pull is pulled, not accepted, in an active study';
    END IF;
    IF tested.reassessment_id IS NOT NULL AND tested.reassessment_state <> 'open' THEN
      RAISE EXCEPTION 'A quantity used is recorded while the reassessment is open';
    END IF;
    RETURN NEW;
  END IF;
  IF tested.sample_id IS DISTINCT FROM NEW.sample_id THEN
    RAISE EXCEPTION 'A quantity of sample used names the sample of a test of a lot';
  END IF;
  IF tested.state <> 'open' OR tested.lot_state <> 'quarantine' THEN
    RAISE EXCEPTION 'A quantity of sample used is recorded on an open test of a lot in quarantine';
  END IF;
  IF EXISTS (
    SELECT 1 FROM sampling_samplecustody WHERE sample_id = NEW.sample_id AND kind = 'disposed'
  ) THEN
    RAISE EXCEPTION 'Nothing is used from a lot sample that was disposed of';
  END IF;
  IF EXISTS (
    SELECT 1 FROM sampling_samplereceipt
     WHERE sample_id = NEW.sample_id AND status <> 'accepted'
  ) THEN
    RAISE EXCEPTION 'Nothing is used from a lot sample whose receipt is not accepted';
  END IF;
  IF NEW.aliquot_id IS NOT NULL THEN
    IF (SELECT sample_id FROM sampling_samplealiquot WHERE id = NEW.aliquot_id FOR SHARE)
       IS DISTINCT FROM NEW.sample_id THEN
      RAISE EXCEPTION 'A portion is taken from an aliquot of the test''s own sample';
    END IF;
    IF EXISTS (
      SELECT 1 FROM sampling_aliquotcustody
       WHERE aliquot_id = NEW.aliquot_id AND kind IN ('disposed', 'withdrawn')
    ) THEN
      RAISE EXCEPTION 'Nothing is used from an aliquot disposed of or withdrawn';
    END IF;
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION analytical_guard_sample_use_withdrawal() RETURNS trigger AS $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM analytical_sampleuse u
      JOIN analytical_analyticaltest t ON t.id = u.test_id
      LEFT JOIN quality_lot l ON l.id = t.lot_id
      LEFT JOIN stability_pull p ON p.id = t.pull_id
      LEFT JOIN stability_study s ON s.id = p.study_id
      LEFT JOIN quality_reassessment r ON r.id = t.reassessment_id
     WHERE u.id = NEW.use_id AND t.state = 'open'
       AND (l.state = 'quarantine'
            OR (p.state = 'pulled' AND s.state = 'active')
            OR r.state = 'open')
  ) THEN
    RAISE EXCEPTION
      'A quantity of sample used is withdrawn only while its test is open and what it belongs to takes testing';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

# The functions as 0021 created them.
REVERSE = """
CREATE OR REPLACE FUNCTION analytical_guard_sample_use() RETURNS trigger AS $$
DECLARE
  tested record;
BEGIN
  SELECT t.lot_id, t.sample_id, t.state, l.state AS lot_state INTO tested
    FROM analytical_analyticaltest t LEFT JOIN quality_lot l ON l.id = t.lot_id
   WHERE t.id = NEW.test_id;
  IF tested.lot_id IS NULL OR tested.sample_id IS DISTINCT FROM NEW.sample_id THEN
    RAISE EXCEPTION 'A quantity of sample used names the sample of a test of a lot';
  END IF;
  IF tested.state <> 'open' OR tested.lot_state <> 'quarantine' THEN
    RAISE EXCEPTION 'A quantity of sample used is recorded on an open test of a lot in quarantine';
  END IF;
  IF EXISTS (
    SELECT 1 FROM sampling_samplecustody WHERE sample_id = NEW.sample_id AND kind = 'disposed'
  ) THEN
    RAISE EXCEPTION 'Nothing is used from a lot sample that was disposed of';
  END IF;
  IF EXISTS (
    SELECT 1 FROM sampling_samplereceipt
     WHERE sample_id = NEW.sample_id AND status <> 'accepted'
  ) THEN
    RAISE EXCEPTION 'Nothing is used from a lot sample whose receipt is not accepted';
  END IF;
  IF NEW.aliquot_id IS NOT NULL THEN
    IF (SELECT sample_id FROM sampling_samplealiquot WHERE id = NEW.aliquot_id FOR SHARE)
       IS DISTINCT FROM NEW.sample_id THEN
      RAISE EXCEPTION 'A portion is taken from an aliquot of the test''s own sample';
    END IF;
    IF EXISTS (
      SELECT 1 FROM sampling_aliquotcustody
       WHERE aliquot_id = NEW.aliquot_id AND kind IN ('disposed', 'withdrawn')
    ) THEN
      RAISE EXCEPTION 'Nothing is used from an aliquot disposed of or withdrawn';
    END IF;
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE OR REPLACE FUNCTION analytical_guard_sample_use_withdrawal() RETURNS trigger AS $$
BEGIN
  IF NOT EXISTS (
    SELECT 1 FROM analytical_sampleuse u
      JOIN analytical_analyticaltest t ON t.id = u.test_id
      JOIN quality_lot l ON l.id = t.lot_id
     WHERE u.id = NEW.use_id AND t.state = 'open' AND l.state = 'quarantine'
  ) THEN
    RAISE EXCEPTION
      'A quantity of sample used is withdrawn only while its test is open and its lot in quarantine';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("analytical", "0021_sample_uses"),
        ("quality", "0014_reassessment"),
        ("stability", "0009_storage_excursion"),
    ]

    operations = [
        migrations.AlterField(
            model_name="sampleuse",
            name="sample",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="quality.sample",
            ),
        ),
        migrations.AddConstraint(
            model_name="sampleuse",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("aliquot__isnull", True), ("sample__isnull", False), _connector="OR"
                ),
                name="analytical_sample_use_aliquot_sample",
            ),
        ),
        migrations.RunSQL(GUARD, REVERSE),
    ]
