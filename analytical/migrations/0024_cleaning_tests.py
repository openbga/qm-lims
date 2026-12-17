"""Tests of a sample taken from production equipment after cleaning.

A test belongs to the testing of a lot, to a stability pull, to a reassessment or to a cleaning
sample, never to two. Like a pull's test, a cleaning sample's test names no lot. A linked test
(rerun, retest, repeat) stays with the subject of the test it follows. The test guard (0009)
treats every column it does not name as immutable, the new one included. The isolate guard
(0018) already refuses an isolate of a test of none of a lot, a pull or a reassessment; the
sample-use guard (0022) now refuses a quantity used on a cleaning sample's test.
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

SUBJECT = """
CREATE OR REPLACE FUNCTION analytical_test_subject() RETURNS trigger AS $$
DECLARE
  followed record;
BEGIN
  IF NEW.parent_id IS NOT NULL THEN
    SELECT lot_id, pull_id, reassessment_id, cleaning_sample_id INTO followed
    FROM analytical_analyticaltest WHERE id = NEW.parent_id;
    IF followed.lot_id IS DISTINCT FROM NEW.lot_id
       OR followed.pull_id IS DISTINCT FROM NEW.pull_id
       OR followed.reassessment_id IS DISTINCT FROM NEW.reassessment_id
       OR followed.cleaning_sample_id IS DISTINCT FROM NEW.cleaning_sample_id THEN
      RAISE EXCEPTION 'A linked test belongs to the lot, stability pull, reassessment or cleaning sample of the test it follows';
    END IF;
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""
# A cleaning sample is taken for its tests and has no quantity to deduct: the sample-use guard
# of 0022 refuses a use on its tests, as analytical.sample_use.record_refusal does.
SAMPLE_USE = """
CREATE OR REPLACE FUNCTION analytical_guard_sample_use() RETURNS trigger AS $$
DECLARE
  tested record;
BEGIN
  SELECT t.lot_id, t.sample_id, t.pull_id, t.reassessment_id, t.cleaning_sample_id, t.state,
         l.state AS lot_state, p.state AS pull_state, s.state AS study_state,
         r.state AS reassessment_state
    INTO tested
    FROM analytical_analyticaltest t
    LEFT JOIN quality_lot l ON l.id = t.lot_id
    LEFT JOIN stability_pull p ON p.id = t.pull_id
    LEFT JOIN stability_study s ON s.id = p.study_id
    LEFT JOIN quality_reassessment r ON r.id = t.reassessment_id
   WHERE t.id = NEW.test_id;
  IF tested.cleaning_sample_id IS NOT NULL THEN
    RAISE EXCEPTION 'A cleaning sample records no quantity used';
  END IF;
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
"""
# The guard as 0022 created it.
SAMPLE_USE_REVERSE = """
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
"""
# The function as 0010 created it.
REVERSE = """
CREATE OR REPLACE FUNCTION analytical_test_subject() RETURNS trigger AS $$
DECLARE
  followed record;
BEGIN
  IF NEW.parent_id IS NOT NULL THEN
    SELECT lot_id, pull_id, reassessment_id INTO followed
    FROM analytical_analyticaltest WHERE id = NEW.parent_id;
    IF followed.lot_id IS DISTINCT FROM NEW.lot_id
       OR followed.pull_id IS DISTINCT FROM NEW.pull_id
       OR followed.reassessment_id IS DISTINCT FROM NEW.reassessment_id THEN
      RAISE EXCEPTION 'A linked test belongs to the lot, stability pull or reassessment of the test it follows';
    END IF;
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("analytical", "0023_sample_units"),
        ("cleaning", "0001_initial"),
        ("quality", "0017_additional_testing"),
        ("stability", "0013_stability_report_guards"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.RemoveConstraint(
            model_name="analyticaltest",
            name="analytical_test_subject_of_three",
        ),
        migrations.AddField(
            model_name="analyticaltest",
            name="cleaning_sample",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="tests",
                to="cleaning.sample",
            ),
        ),
        migrations.AddConstraint(
            model_name="analyticaltest",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(
                        ("cleaning_sample__isnull", True),
                        ("lot__isnull", False),
                        ("pull__isnull", True),
                        ("reassessment__isnull", True),
                        ("sample__isnull", False),
                    ),
                    models.Q(
                        ("cleaning_sample__isnull", True),
                        ("lot__isnull", True),
                        ("pull__isnull", False),
                        ("reassessment__isnull", True),
                        ("sample__isnull", True),
                    ),
                    models.Q(
                        ("cleaning_sample__isnull", True),
                        ("lot__isnull", True),
                        ("pull__isnull", True),
                        ("reassessment__isnull", False),
                        ("sample__isnull", True),
                    ),
                    models.Q(
                        ("cleaning_sample__isnull", False),
                        ("lot__isnull", True),
                        ("pull__isnull", True),
                        ("reassessment__isnull", True),
                        ("sample__isnull", True),
                    ),
                    _connector="OR",
                ),
                name="analytical_test_subject_of_four",
            ),
        ),
        migrations.AddConstraint(
            model_name="analyticaltest",
            constraint=models.UniqueConstraint(
                condition=models.Q(("kind", "original")),
                fields=("cleaning_sample", "test_code"),
                name="analytical_one_original_cleaning_test",
            ),
        ),
        migrations.AddConstraint(
            model_name="analyticaltest",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("cleaning_sample__isnull", True),
                    ("kind__in", ["original", "retest", "rerun", "repeat"]),
                    _connector="OR",
                ),
                name="analytical_cleaning_test_kind",
            ),
        ),
        migrations.RunSQL(SUBJECT, REVERSE),
        migrations.RunSQL(SAMPLE_USE, SAMPLE_USE_REVERSE),
    ]
