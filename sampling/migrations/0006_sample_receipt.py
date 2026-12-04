"""The receipt of lot samples in the laboratory, and where they are kept until disposed of.

A receipt is fixed once recorded: it is inserted at revision 1, accepted with every check as
expected or awaiting assessment otherwise, in a storage location in use; its only change is the
signed assessment of a pending receipt (status, who decided, when, and a higher revision). Custody
records are append-only and are added only to a received sample not disposed of (a disposal needs
no receipt), a move going to a location in use. A storage location that holds a lot sample not
disposed of is not retired. The guards read the rows they compare under a share lock, as the
services lock them. When a receipt may be recorded (before the sample's first tests, its lot in
quarantine) and when a sample may be disposed of are checked by the services under the lot
lock, not here.
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

GUARD = """
CREATE FUNCTION sampling_guard_receipt() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Sample receipts cannot be deleted';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF NEW.revision <> 1 OR NEW.status NOT IN ('accepted', 'pending')
       OR NEW.decided_by_id IS NOT NULL THEN
      RAISE EXCEPTION 'A sample receipt is recorded at revision 1, accepted or awaiting assessment';
    END IF;
    IF (SELECT state FROM stability_storagelocation WHERE id = NEW.location_id FOR SHARE)
       <> 'in_use' THEN
      RAISE EXCEPTION 'A sample is put only in a storage location in use';
    END IF;
    RETURN NEW;
  END IF;
  IF OLD.status <> 'pending' OR NEW.status NOT IN ('accepted', 'rejected')
     OR NEW.revision <= OLD.revision
     OR (to_jsonb(OLD) - 'status' - 'revision' - 'decided_by_id' - 'decided_at')
        IS DISTINCT FROM
        (to_jsonb(NEW) - 'status' - 'revision' - 'decided_by_id' - 'decided_at') THEN
    RAISE EXCEPTION 'A sample receipt is fixed once recorded; only its assessment decides it';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER sample_receipt_guard BEFORE INSERT OR UPDATE OR DELETE ON sampling_samplereceipt
FOR EACH ROW EXECUTE FUNCTION sampling_guard_receipt();

CREATE FUNCTION sampling_guard_custody() RETURNS trigger AS $$
BEGIN
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'Custody records of lot samples are append-only';
  END IF;
  PERFORM 1 FROM quality_sample WHERE id = NEW.sample_id FOR SHARE;
  IF EXISTS (
    SELECT 1 FROM sampling_samplecustody WHERE sample_id = NEW.sample_id AND kind = 'disposed'
  ) THEN
    RAISE EXCEPTION 'Nothing more is recorded on a lot sample that was disposed of';
  END IF;
  IF NEW.kind = 'moved' THEN
    IF NOT EXISTS (SELECT 1 FROM sampling_samplereceipt WHERE sample_id = NEW.sample_id) THEN
      RAISE EXCEPTION 'A lot sample is moved only once its receipt is recorded';
    END IF;
    IF (SELECT state FROM stability_storagelocation WHERE id = NEW.to_location_id FOR SHARE)
       <> 'in_use' THEN
      RAISE EXCEPTION 'A lot sample is moved only to a storage location in use';
    END IF;
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER sample_custody_guard BEFORE INSERT OR UPDATE OR DELETE ON sampling_samplecustody
FOR EACH ROW EXECUTE FUNCTION sampling_guard_custody();

CREATE FUNCTION sampling_guard_location_retired() RETURNS trigger AS $$
BEGIN
  IF OLD.state = 'in_use' AND NEW.state = 'retired' AND EXISTS (
    SELECT 1 FROM sampling_samplereceipt r
    WHERE NOT EXISTS (
        SELECT 1 FROM sampling_samplecustody d
        WHERE d.sample_id = r.sample_id AND d.kind = 'disposed')
      AND COALESCE(
        (SELECT c.to_location_id FROM sampling_samplecustody c
          WHERE c.sample_id = r.sample_id AND c.kind = 'moved' ORDER BY c.id DESC LIMIT 1),
        r.location_id) = OLD.id
  ) THEN
    RAISE EXCEPTION 'A storage location that holds a lot sample is not retired';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER storage_location_lot_samples_guard BEFORE UPDATE ON stability_storagelocation
FOR EACH ROW EXECUTE FUNCTION sampling_guard_location_retired();
"""

GUARD_REVERSE = """
DROP TRIGGER storage_location_lot_samples_guard ON stability_storagelocation;
DROP FUNCTION sampling_guard_location_retired();
DROP TRIGGER sample_custody_guard ON sampling_samplecustody;
DROP FUNCTION sampling_guard_custody();
DROP TRIGGER sample_receipt_guard ON sampling_samplereceipt;
DROP FUNCTION sampling_guard_receipt();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("quality", "0014_reassessment"),
        ("sampling", "0005_scopes_and_conflict_decisions"),
        ("stability", "0008_reserve_custody"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="SampleCustody",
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
                        choices=[("moved", "Moved"), ("disposed", "Disposed of")], max_length=10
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
                    "sample",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="custody",
                        to="quality.sample",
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
            ],
            options={
                "verbose_name": "sample custody record",
                "verbose_name_plural": "sample custody records",
                "ordering": ["recorded_at", "id"],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(
                            models.Q(
                                ("kind", "moved"), ("to_location__isnull", False), ("method", "")
                            ),
                            models.Q(
                                ("kind", "disposed"),
                                ("to_location__isnull", True),
                                models.Q(("method", ""), _negated=True),
                            ),
                            _connector="OR",
                        ),
                        name="sample_custody_kind_fields",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(("reason", ""), _negated=True),
                        name="sample_custody_reason",
                    ),
                    models.UniqueConstraint(
                        condition=models.Q(("kind", "disposed")),
                        fields=("sample",),
                        name="sample_disposed_once",
                    ),
                ],
            },
        ),
        migrations.CreateModel(
            name="SampleReceipt",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("received_at", models.DateTimeField()),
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
                (
                    "identity_ok",
                    models.BooleanField(verbose_name="The label matches the sampling record"),
                ),
                (
                    "container_ok",
                    models.BooleanField(verbose_name="The container is intact and closed"),
                ),
                ("quantity_ok", models.BooleanField(verbose_name="There is enough for the tests")),
                (
                    "condition",
                    models.CharField(
                        choices=[
                            ("kept", "Kept"),
                            ("not_kept", "Not kept"),
                            ("not_stated", "No condition stated"),
                        ],
                        max_length=12,
                        verbose_name="Storage condition in transport",
                    ),
                ),
                (
                    "temperature",
                    models.DecimalField(
                        blank=True,
                        decimal_places=2,
                        max_digits=6,
                        null=True,
                        verbose_name="Temperature on receipt",
                    ),
                ),
                ("observations", models.TextField(blank=True)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("accepted", "Accepted"),
                            ("pending", "Awaiting quality assessment"),
                            ("rejected", "Rejected"),
                        ],
                        max_length=10,
                    ),
                ),
                ("revision", models.PositiveIntegerField(default=1)),
                ("decided_at", models.DateTimeField(blank=True, null=True)),
                ("recorded_at", models.DateTimeField(auto_now_add=True)),
                (
                    "decided_by",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "location",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="stability.storagelocation",
                    ),
                ),
                (
                    "received_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "sample",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="receipt",
                        to="quality.sample",
                    ),
                ),
            ],
            options={
                "verbose_name": "sample receipt",
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(("quantity__gt", 0)),
                        name="sample_receipt_quantity_positive",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            models.Q(
                                ("container_ok", True),
                                ("identity_ok", True),
                                ("quantity_ok", True),
                                models.Q(("condition", "not_kept"), _negated=True),
                                ("decided_at__isnull", True),
                                ("decided_by__isnull", True),
                                ("status", "accepted"),
                            ),
                            models.Q(
                                models.Q(
                                    ("container_ok", True),
                                    ("identity_ok", True),
                                    ("quantity_ok", True),
                                    models.Q(("condition", "not_kept"), _negated=True),
                                    _negated=True,
                                ),
                                models.Q(("observations", ""), _negated=True),
                                models.Q(
                                    models.Q(
                                        ("decided_at__isnull", True),
                                        ("decided_by__isnull", True),
                                        ("status", "pending"),
                                    ),
                                    models.Q(
                                        ("decided_at__isnull", False),
                                        ("decided_by__isnull", False),
                                        ("status__in", ["accepted", "rejected"]),
                                    ),
                                    _connector="OR",
                                ),
                            ),
                            _connector="OR",
                        ),
                        name="sample_receipt_checks_decide",
                    ),
                ],
            },
        ),
        migrations.RunSQL(GUARD, GUARD_REVERSE),
    ]
