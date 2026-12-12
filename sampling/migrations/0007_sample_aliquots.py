"""Aliquots of lot samples: portions of a received sample put in containers of their own.

An aliquot is fixed once recorded. It is taken only from a sample whose receipt is accepted and
that was not disposed of, into a storage location in use, and its identifier is the sample's
reference and "-A" with its number. Custody records are append-only: moves go to a location in
use, and an aliquot ends once (used up, disposed of, or withdrawn as recorded in error, the last
only before any move); nothing is recorded on it afterwards. A storage location that holds an
aliquot not ended is not retired. How much is left of the sample, and when an aliquot may be
disposed of, are checked by the services under the lot and sample locks, not here.
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

GUARD = """
CREATE FUNCTION sampling_guard_aliquot() RETURNS trigger AS $$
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
CREATE TRIGGER sample_aliquot_guard BEFORE INSERT OR UPDATE OR DELETE ON sampling_samplealiquot
FOR EACH ROW EXECUTE FUNCTION sampling_guard_aliquot();

CREATE FUNCTION sampling_guard_aliquot_custody() RETURNS trigger AS $$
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
CREATE TRIGGER aliquot_custody_guard BEFORE INSERT OR UPDATE OR DELETE ON sampling_aliquotcustody
FOR EACH ROW EXECUTE FUNCTION sampling_guard_aliquot_custody();

CREATE FUNCTION sampling_guard_location_aliquots() RETURNS trigger AS $$
BEGIN
  IF OLD.state = 'in_use' AND NEW.state = 'retired' AND EXISTS (
    SELECT 1 FROM sampling_samplealiquot a
    WHERE NOT EXISTS (
        SELECT 1 FROM sampling_aliquotcustody e
        WHERE e.aliquot_id = a.id AND e.kind <> 'moved')
      AND COALESCE(
        (SELECT c.to_location_id FROM sampling_aliquotcustody c
          WHERE c.aliquot_id = a.id AND c.kind = 'moved' ORDER BY c.id DESC LIMIT 1),
        a.location_id) = OLD.id
  ) THEN
    RAISE EXCEPTION 'A storage location that holds an aliquot is not retired';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER storage_location_aliquots_guard BEFORE UPDATE ON stability_storagelocation
FOR EACH ROW EXECUTE FUNCTION sampling_guard_location_aliquots();
"""

GUARD_REVERSE = """
DROP TRIGGER storage_location_aliquots_guard ON stability_storagelocation;
DROP FUNCTION sampling_guard_location_aliquots();
DROP TRIGGER aliquot_custody_guard ON sampling_aliquotcustody;
DROP FUNCTION sampling_guard_aliquot_custody();
DROP TRIGGER sample_aliquot_guard ON sampling_samplealiquot;
DROP FUNCTION sampling_guard_aliquot();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("quality", "0014_reassessment"),
        ("sampling", "0006_sample_receipt"),
        ("stability", "0009_storage_excursion"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="SampleAliquot",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("number", models.PositiveIntegerField()),
                ("identifier", models.CharField(max_length=90, unique=True)),
                ("quantity", models.DecimalField(decimal_places=4, max_digits=14)),
                (
                    "quantity_unit",
                    models.CharField(
                        choices=[
                            ("mg", "mg"),
                            ("g", "g"),
                            ("kg", "kg"),
                            ("mL", "mL"),
                            ("L", "L"),
                            ("units", "units (items)"),
                        ],
                        max_length=8,
                    ),
                ),
                ("purpose", models.TextField(help_text="What the aliquot is for.")),
                ("container", models.CharField(blank=True, max_length=200)),
                ("taken_at", models.DateTimeField()),
                ("recorded_at", models.DateTimeField(auto_now_add=True)),
                (
                    "location",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="stability.storagelocation",
                    ),
                ),
                (
                    "sample",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="aliquots",
                        to="quality.sample",
                    ),
                ),
                (
                    "taken_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "verbose_name": "sample aliquot",
                "verbose_name_plural": "sample aliquots",
                "ordering": ["sample_id", "number"],
            },
        ),
        migrations.CreateModel(
            name="AliquotCustody",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                (
                    "kind",
                    models.CharField(
                        choices=[
                            ("moved", "Moved"),
                            ("used_up", "Used up"),
                            ("disposed", "Disposed of"),
                            ("withdrawn", "Withdrawn as recorded in error"),
                        ],
                        max_length=10,
                    ),
                ),
                ("method", models.CharField(blank=True, max_length=200)),
                ("reason", models.TextField()),
                ("recorded_at", models.DateTimeField(auto_now_add=True)),
                (
                    "from_location",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="stability.storagelocation",
                    ),
                ),
                (
                    "recorded_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "to_location",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="stability.storagelocation",
                    ),
                ),
                (
                    "aliquot",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="custody",
                        to="sampling.samplealiquot",
                    ),
                ),
            ],
            options={
                "verbose_name": "aliquot custody record",
                "verbose_name_plural": "aliquot custody records",
                "ordering": ["recorded_at", "id"],
            },
        ),
        migrations.AddConstraint(
            model_name="samplealiquot",
            constraint=models.UniqueConstraint(
                fields=("sample", "number"), name="sample_aliquot_number"
            ),
        ),
        migrations.AddConstraint(
            model_name="samplealiquot",
            constraint=models.CheckConstraint(
                condition=models.Q(("number__gte", 1)), name="sample_aliquot_number_from_1"
            ),
        ),
        migrations.AddConstraint(
            model_name="samplealiquot",
            constraint=models.CheckConstraint(
                condition=models.Q(("quantity__gt", 0)), name="sample_aliquot_quantity"
            ),
        ),
        migrations.AddConstraint(
            model_name="samplealiquot",
            constraint=models.CheckConstraint(
                condition=models.Q(("purpose", ""), _negated=True), name="sample_aliquot_purpose"
            ),
        ),
        migrations.AddConstraint(
            model_name="aliquotcustody",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("kind", "moved"), ("to_location__isnull", False), ("method", "")),
                    models.Q(
                        ("kind", "disposed"),
                        ("to_location__isnull", True),
                        models.Q(("method", ""), _negated=True),
                    ),
                    models.Q(
                        ("kind__in", ["used_up", "withdrawn"]),
                        ("to_location__isnull", True),
                        ("method", ""),
                    ),
                    _connector="OR",
                ),
                name="aliquot_custody_kind_fields",
            ),
        ),
        migrations.AddConstraint(
            model_name="aliquotcustody",
            constraint=models.CheckConstraint(
                condition=models.Q(("reason", ""), _negated=True), name="aliquot_custody_reason"
            ),
        ),
        migrations.AddConstraint(
            model_name="aliquotcustody",
            constraint=models.UniqueConstraint(
                condition=models.Q(("kind", "moved"), _negated=True),
                fields=("aliquot",),
                name="aliquot_ended_once",
            ),
        ),
        migrations.RunSQL(GUARD, GUARD_REVERSE),
    ]
