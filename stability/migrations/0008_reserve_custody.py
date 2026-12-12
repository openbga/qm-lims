"""Storage locations, the custody, examination and disposal of reserve samples.

A reserve sample keeps what was retained: only a retained reserve changes, and then only its
revision (advanced by each custody record or examination), its examination plan and, once, its
disposal; it is placed only in a location in use. A storage
location changes only when it is retired, never while it holds a retained reserve sample (its
latest move, or where it was placed). Custody records and examinations are append-only and are
added only to a retained reserve; a move goes to a location in use, and a withdrawal states the
quantity left, which must be what was retained less every withdrawal. The guards read the
reserve and the location under a share lock, as the services lock them.
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

GUARD = """
CREATE OR REPLACE FUNCTION stability_guard_reserve() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Reserve sample records cannot be deleted';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF NEW.state <> 'retained' OR NEW.revision <> 1 THEN
      RAISE EXCEPTION 'A reserve sample is recorded as retained at revision 1';
    END IF;
    IF NEW.location_id IS NOT NULL AND (
      SELECT state FROM stability_storagelocation WHERE id = NEW.location_id FOR SHARE
    ) <> 'in_use' THEN
      RAISE EXCEPTION 'A reserve sample is placed only in a storage location in use';
    END IF;
    RETURN NEW;
  END IF;
  IF OLD.state <> 'retained' OR NEW.state NOT IN ('retained', 'disposed')
     OR NEW.revision <= OLD.revision
     OR (NEW.state = 'disposed' AND (NEW.examination, NEW.examination_basis)
           IS DISTINCT FROM (OLD.examination, OLD.examination_basis))
     OR (to_jsonb(OLD) - 'state' - 'revision' - 'disposed_at' - 'disposal_method'
           - 'disposal_reference' - 'disposal_basis' - 'examination' - 'examination_basis')
        IS DISTINCT FROM
        (to_jsonb(NEW) - 'state' - 'revision' - 'disposed_at' - 'disposal_method'
           - 'disposal_reference' - 'disposal_basis' - 'examination' - 'examination_basis') THEN
    RAISE EXCEPTION 'What a reserve sample retained is fixed; a disposed reserve never changes';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER reserve_insert_guard BEFORE INSERT ON stability_reservesample
FOR EACH ROW EXECUTE FUNCTION stability_guard_reserve();

CREATE FUNCTION stability_guard_storage_location() RETURNS trigger AS $$
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Storage locations cannot be deleted';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF NEW.state <> 'in_use' OR NEW.revision <> 1 THEN
      RAISE EXCEPTION 'A storage location is recorded in use at revision 1';
    END IF;
    RETURN NEW;
  END IF;
  IF OLD.state <> 'in_use' OR NEW.state <> 'retired' OR NEW.revision <= OLD.revision
     OR (to_jsonb(OLD) - 'state' - 'revision' - 'retired_at')
        IS DISTINCT FROM (to_jsonb(NEW) - 'state' - 'revision' - 'retired_at') THEN
    RAISE EXCEPTION 'A storage location is fixed once recorded; only its retirement changes it';
  END IF;
  IF EXISTS (
    SELECT 1 FROM stability_reservesample r
    WHERE r.state = 'retained'
      AND COALESCE(
        (SELECT c.to_location_id FROM stability_reservecustody c
          WHERE c.reserve_id = r.id AND c.kind = 'moved' ORDER BY c.id DESC LIMIT 1),
        r.location_id) = OLD.id
  ) THEN
    RAISE EXCEPTION 'A storage location that holds a retained reserve sample is not retired';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER storage_location_guard BEFORE INSERT OR UPDATE OR DELETE
ON stability_storagelocation
FOR EACH ROW EXECUTE FUNCTION stability_guard_storage_location();

CREATE FUNCTION stability_guard_reserve_child() RETURNS trigger AS $$
DECLARE
  reserve_state text;
  retained numeric;
  withdrawn numeric;
BEGIN
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'Custody records and examinations of reserve samples are append-only';
  END IF;
  SELECT state, quantity INTO reserve_state, retained
    FROM stability_reservesample WHERE id = NEW.reserve_id FOR SHARE;
  IF reserve_state <> 'retained' THEN
    RAISE EXCEPTION 'Nothing more is recorded on a reserve sample that was disposed of';
  END IF;
  IF TG_TABLE_NAME = 'stability_reservecustody' THEN
    IF NEW.kind = 'moved' AND (
      SELECT state FROM stability_storagelocation WHERE id = NEW.to_location_id FOR SHARE
    ) <> 'in_use' THEN
      RAISE EXCEPTION 'A reserve sample is moved only to a storage location in use';
    END IF;
    IF NEW.kind = 'withdrawn' THEN
      SELECT COALESCE(SUM(quantity), 0) INTO withdrawn FROM stability_reservecustody
        WHERE reserve_id = NEW.reserve_id AND kind = 'withdrawn';
      IF NEW.remaining <> retained - withdrawn - NEW.quantity THEN
        RAISE EXCEPTION 'A withdrawal states the quantity left after every withdrawal';
      END IF;
    END IF;
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER reserve_custody_guard BEFORE INSERT OR UPDATE OR DELETE
ON stability_reservecustody
FOR EACH ROW EXECUTE FUNCTION stability_guard_reserve_child();
CREATE TRIGGER reserve_examination_guard BEFORE INSERT OR UPDATE OR DELETE
ON stability_reserveexamination
FOR EACH ROW EXECUTE FUNCTION stability_guard_reserve_child();
"""

GUARD_REVERSE = """
DROP TRIGGER reserve_examination_guard ON stability_reserveexamination;
DROP TRIGGER reserve_custody_guard ON stability_reservecustody;
DROP FUNCTION stability_guard_reserve_child();
DROP TRIGGER storage_location_guard ON stability_storagelocation;
DROP FUNCTION stability_guard_storage_location();
DROP TRIGGER reserve_insert_guard ON stability_reservesample;
CREATE OR REPLACE FUNCTION stability_guard_reserve() RETURNS trigger AS $$
BEGIN
  RAISE EXCEPTION 'Reserve sample records are immutable';
END;
$$ LANGUAGE plpgsql;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("laboratory", "0013_growth_reference_medium"),
        ("quality", "0014_reassessment"),
        ("stability", "0007_shelf_life_guards"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name="reservesample",
            name="disposal_basis",
            field=models.JSONField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="reservesample",
            name="disposal_method",
            field=models.CharField(blank=True, max_length=200),
        ),
        migrations.AddField(
            model_name="reservesample",
            name="disposal_reference",
            field=models.CharField(blank=True, max_length=200),
        ),
        migrations.AddField(
            model_name="reservesample",
            name="disposed_at",
            field=models.DateTimeField(blank=True, null=True),
        ),
        migrations.AddField(
            model_name="reservesample",
            name="examination",
            field=models.CharField(
                choices=[("yearly", "Every year"), ("none", "Not examined yearly")],
                default="yearly",
                help_text="Every year for the lots the laboratory selects (21 CFR 211.170(b) for drug products), unless the examination would affect the sample's integrity.",
                max_length=8,
                verbose_name="Visual examination",
            ),
        ),
        migrations.AddField(
            model_name="reservesample",
            name="examination_basis",
            field=models.CharField(
                blank=True,
                help_text="For example: not selected under the laboratory's procedure, or the examination would affect the sample's integrity.",
                max_length=200,
                verbose_name="Why it is not examined yearly",
            ),
        ),
        migrations.AddField(
            model_name="reservesample",
            name="revision",
            field=models.PositiveIntegerField(default=1),
        ),
        migrations.AddField(
            model_name="reservesample",
            name="state",
            field=models.CharField(
                choices=[("retained", "Retained"), ("disposed", "Disposed of")],
                default="retained",
                max_length=12,
            ),
        ),
        migrations.AlterField(
            model_name="reservesample",
            name="storage_location",
            field=models.CharField(blank=True, max_length=120),
        ),
        migrations.CreateModel(
            name="ReserveExamination",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("examined_on", models.DateField()),
                (
                    "finding",
                    models.CharField(
                        choices=[
                            ("no_deterioration", "No evidence of deterioration"),
                            ("deterioration", "Evidence of deterioration"),
                            ("not_examined", "Not examined"),
                        ],
                        max_length=20,
                    ),
                ),
                (
                    "observations",
                    models.TextField(
                        blank=True,
                        help_text="What was seen; required for evidence of deterioration, and the reason when it was not examined.",
                    ),
                ),
                ("recorded_at", models.DateTimeField(auto_now_add=True)),
                (
                    "hold",
                    models.OneToOneField(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="examination",
                        to="stability.hold",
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
                    "reserve",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="examinations",
                        to="stability.reservesample",
                    ),
                ),
            ],
            options={
                "verbose_name": "visual examination",
                "ordering": ["reserve_id", "-examined_on", "-pk"],
            },
        ),
        migrations.CreateModel(
            name="StorageLocation",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("code", models.CharField(max_length=40, unique=True)),
                ("name", models.CharField(max_length=160)),
                (
                    "condition",
                    models.CharField(
                        help_text="The storage condition the location keeps, for example 15–25 °C, 2–8 °C or −20 °C, protected from light.",
                        max_length=120,
                    ),
                ),
                (
                    "state",
                    models.CharField(
                        choices=[("in_use", "In use"), ("retired", "Retired")],
                        default="in_use",
                        max_length=12,
                    ),
                ),
                ("retired_at", models.DateTimeField(blank=True, null=True)),
                ("revision", models.PositiveIntegerField(default=1)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "created_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "equipment",
                    models.ForeignKey(
                        blank=True,
                        help_text="The refrigerator, freezer or chamber that keeps the condition, when it is in the equipment register.",
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="laboratory.equipment",
                    ),
                ),
            ],
            options={
                "ordering": ["code"],
            },
        ),
        migrations.CreateModel(
            name="ReserveCustody",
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
                        choices=[("moved", "Moved"), ("withdrawn", "Withdrawn")], max_length=12
                    ),
                ),
                (
                    "quantity",
                    models.DecimalField(blank=True, decimal_places=4, max_digits=14, null=True),
                ),
                (
                    "remaining",
                    models.DecimalField(blank=True, decimal_places=4, max_digits=14, null=True),
                ),
                (
                    "purpose",
                    models.CharField(
                        blank=True,
                        choices=[
                            ("investigation", "An investigation"),
                            ("complaint", "A complaint"),
                            ("authority", "A request of an authority"),
                            ("other", "Another purpose, stated in the reason"),
                        ],
                        max_length=16,
                    ),
                ),
                (
                    "reference",
                    models.CharField(
                        blank=True,
                        help_text="Investigation, complaint or request ID.",
                        max_length=200,
                    ),
                ),
                ("reason", models.TextField()),
                ("recorded_at", models.DateTimeField(auto_now_add=True)),
                (
                    "recorded_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "reserve",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="custody",
                        to="stability.reservesample",
                    ),
                ),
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
                "verbose_name": "custody record",
                "ordering": ["reserve_id", "pk"],
            },
        ),
        migrations.AddField(
            model_name="reservesample",
            name="location",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to="stability.storagelocation",
            ),
        ),
        migrations.AddConstraint(
            model_name="reservesample",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(
                        ("disposal_basis__isnull", True),
                        ("disposal_method", ""),
                        ("disposal_reference", ""),
                        ("disposed_at__isnull", True),
                        ("state", "retained"),
                    ),
                    models.Q(
                        ("disposal_basis__isnull", False),
                        ("disposed_at__isnull", False),
                        ("state", "disposed"),
                        models.Q(("disposal_method", ""), _negated=True),
                    ),
                    _connector="OR",
                ),
                name="reserve_disposal_complete",
            ),
        ),
        migrations.AddConstraint(
            model_name="reservesample",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("examination", "yearly"),
                    models.Q(("examination_basis", ""), _negated=True),
                    _connector="OR",
                ),
                name="reserve_examination_basis",
            ),
        ),
        migrations.AddConstraint(
            model_name="reservesample",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("location__isnull", False),
                    models.Q(("storage_location", ""), _negated=True),
                    _connector="OR",
                ),
                name="reserve_location_named",
            ),
        ),
        migrations.AddConstraint(
            model_name="reserveexamination",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("finding", "no_deterioration"), ("hold__isnull", True)),
                    models.Q(
                        ("finding", "deterioration"),
                        ("hold__isnull", False),
                        models.Q(("observations", ""), _negated=True),
                    ),
                    models.Q(
                        ("finding", "not_examined"),
                        ("hold__isnull", True),
                        models.Q(("observations", ""), _negated=True),
                    ),
                    _connector="OR",
                ),
                name="reserve_examination_finding",
            ),
        ),
        migrations.AddConstraint(
            model_name="storagelocation",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("retired_at__isnull", True), ("state", "in_use")),
                    models.Q(("retired_at__isnull", False), ("state", "retired")),
                    _connector="OR",
                ),
                name="storage_location_retired_time",
            ),
        ),
        migrations.AddConstraint(
            model_name="reservecustody",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(
                        ("kind", "moved"),
                        ("purpose", ""),
                        ("quantity__isnull", True),
                        ("remaining__isnull", True),
                        ("to_location__isnull", False),
                    ),
                    models.Q(
                        ("kind", "withdrawn"),
                        ("quantity__gt", 0),
                        ("remaining__gte", 0),
                        ("to_location__isnull", True),
                        models.Q(("purpose", ""), _negated=True),
                    ),
                    _connector="OR",
                ),
                name="reserve_custody_kind",
            ),
        ),
        migrations.RunSQL(GUARD, GUARD_REVERSE),
    ]
