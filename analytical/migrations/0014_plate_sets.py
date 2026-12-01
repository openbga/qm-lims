"""Plates of a test counted on plates (``analytical.plates``).

A plate set is inserted incubating, is never deleted and ends once: from incubating to read, not
countable or set aside, changing only the columns that record the end. A replicate calculated
from plates names plates of its own test and replicate that were read. The observation's
calculation constraint is replaced so that such a replicate may be reported as less than a value
(no colony on any plate); dropping and adding a constraint and adding a nullable column do not
fire the row triggers. Reversing this migration fails once such a replicate exists, because the
constraint it restores refuses it.
"""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

GUARD = """
CREATE FUNCTION analytical_guard_plate_set() RETURNS trigger AS $$
DECLARE
  ends text[] := ARRAY['outcome', 'counts', 'temperature_out', 'ended_by_id', 'ended_at', 'note',
                       'raw_reference', 'end_evidence'];
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Plate sets cannot be deleted';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF NEW.outcome <> '' THEN
      RAISE EXCEPTION 'Plates are recorded as they go into the incubator';
    END IF;
    RETURN NEW;
  END IF;
  IF OLD.outcome <> '' OR NEW.outcome = ''
     OR (to_jsonb(OLD) - ends) IS DISTINCT FROM (to_jsonb(NEW) - ends) THEN
    RAISE EXCEPTION 'A plate set ends once; nothing else about it changes';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER analytical_plate_set_guard BEFORE INSERT OR UPDATE OR DELETE ON analytical_plateset
FOR EACH ROW EXECUTE FUNCTION analytical_guard_plate_set();

CREATE FUNCTION analytical_guard_plate_observation() RETURNS trigger AS $$
BEGIN
  IF NEW.plate_set_id IS NOT NULL AND NOT EXISTS (
    SELECT 1 FROM analytical_plateset p
    WHERE p.id = NEW.plate_set_id AND p.test_id = NEW.test_id
      AND p.replicate = NEW.replicate AND p.outcome = 'read'
  ) THEN
    RAISE EXCEPTION 'A count of plates is recorded from the plates read for its own replicate';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER analytical_plate_observation_guard BEFORE INSERT ON analytical_observation
FOR EACH ROW EXECUTE FUNCTION analytical_guard_plate_observation();
"""
GUARD_REVERSE = """
DROP TRIGGER analytical_plate_observation_guard ON analytical_observation;
DROP FUNCTION analytical_guard_plate_observation();
DROP TRIGGER analytical_plate_set_guard ON analytical_plateset;
DROP FUNCTION analytical_guard_plate_set();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("analytical", "0013_review_evidence"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="PlateSet",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("replicate", models.PositiveSmallIntegerField()),
                (
                    "dilutions",
                    models.JSONField(help_text="Dilutions as plated, least diluted first"),
                ),
                (
                    "incubator",
                    models.JSONField(help_text="The incubator, as the bench evidence names it"),
                ),
                (
                    "temperature_in",
                    models.DecimalField(
                        decimal_places=1,
                        help_text="Incubator temperature (°C) as the plates went in",
                        max_digits=5,
                    ),
                ),
                (
                    "eligibility",
                    models.JSONField(help_text="Bench evidence relied on when the plates went in"),
                ),
                ("started_at", models.DateTimeField()),
                (
                    "outcome",
                    models.CharField(
                        blank=True,
                        choices=[
                            ("", "Incubating"),
                            ("read", "Read"),
                            ("not_countable", "Not countable"),
                            ("set_aside", "Set aside"),
                        ],
                        default="",
                        max_length=16,
                    ),
                ),
                (
                    "counts",
                    models.JSONField(
                        blank=True,
                        default=list,
                        help_text="Colonies of each plate as first read, by dilution; empty unless read",
                    ),
                ),
                (
                    "temperature_out",
                    models.DecimalField(
                        blank=True,
                        decimal_places=1,
                        help_text="Incubator temperature (°C) when the plates were read",
                        max_digits=5,
                        null=True,
                    ),
                ),
                ("ended_at", models.DateTimeField(blank=True, null=True)),
                (
                    "note",
                    models.TextField(
                        blank=True, help_text="Why the plates were set aside or not counted"
                    ),
                ),
                (
                    "raw_reference",
                    models.CharField(
                        blank=True,
                        help_text="Where the original reading is kept; blank unless read or not countable",
                        max_length=200,
                    ),
                ),
                (
                    "end_evidence",
                    models.JSONField(
                        blank=True,
                        default=dict,
                        help_text="Bench evidence relied on when the plates were read, found not countable or set aside: the analyst's qualification",
                    ),
                ),
            ],
            options={
                "ordering": ["test_id", "replicate"],
            },
        ),
        migrations.RemoveConstraint(
            model_name="observation",
            name="analytical_observation_calculation",
        ),
        migrations.AddField(
            model_name="plateset",
            name="ended_by",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="+",
                to=settings.AUTH_USER_MODEL,
            ),
        ),
        migrations.AddField(
            model_name="plateset",
            name="started_by",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT, to=settings.AUTH_USER_MODEL
            ),
        ),
        migrations.AddField(
            model_name="plateset",
            name="test",
            field=models.ForeignKey(
                on_delete=django.db.models.deletion.PROTECT,
                related_name="plate_sets",
                to="analytical.analyticaltest",
            ),
        ),
        migrations.AddField(
            model_name="observation",
            name="plate_set",
            field=models.ForeignKey(
                blank=True,
                null=True,
                on_delete=django.db.models.deletion.PROTECT,
                related_name="observations",
                to="analytical.plateset",
            ),
        ),
        migrations.AddConstraint(
            model_name="observation",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(("inputs", []), ("calculation", {}), ("plate_set__isnull", True)),
                    models.Q(
                        models.Q(("inputs", []), _negated=True),
                        models.Q(("calculation", {}), _negated=True),
                        ("value__isnull", False),
                        ("qualifier", ""),
                        ("outcome", ""),
                        ("plate_set__isnull", True),
                    ),
                    models.Q(
                        models.Q(("inputs", []), _negated=True),
                        models.Q(("calculation", {}), _negated=True),
                        ("value__isnull", False),
                        ("qualifier__in", ["", "<"]),
                        ("outcome", ""),
                        ("plate_set__isnull", False),
                        ("source_file__isnull", True),
                    ),
                    _connector="OR",
                ),
                name="analytical_observation_calculated",
            ),
        ),
        migrations.AddConstraint(
            model_name="plateset",
            constraint=models.UniqueConstraint(
                fields=("test", "replicate"), name="analytical_plateset_one_per_replicate"
            ),
        ),
        migrations.AddConstraint(
            model_name="plateset",
            constraint=models.CheckConstraint(
                condition=models.Q(("replicate__gte", 1), ("replicate__lte", 10)),
                name="analytical_plateset_replicate",
            ),
        ),
        migrations.AddConstraint(
            model_name="plateset",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    models.Q(
                        ("outcome", ""),
                        ("counts", []),
                        ("temperature_out__isnull", True),
                        ("ended_by__isnull", True),
                        ("ended_at__isnull", True),
                        ("note", ""),
                        ("raw_reference", ""),
                        ("end_evidence", {}),
                    ),
                    models.Q(
                        ("outcome", "read"),
                        models.Q(("counts", []), _negated=True),
                        ("temperature_out__isnull", False),
                        ("ended_by__isnull", False),
                        ("ended_at__isnull", False),
                        models.Q(("raw_reference__regex", "^\\s*$"), _negated=True),
                        models.Q(("end_evidence", {}), _negated=True),
                    ),
                    models.Q(
                        ("outcome", "not_countable"),
                        models.Q(("counts", []), _negated=True),
                        ("temperature_out__isnull", False),
                        ("ended_by__isnull", False),
                        ("ended_at__isnull", False),
                        models.Q(("raw_reference__regex", "^\\s*$"), _negated=True),
                        models.Q(("note__regex", "^\\s*$"), _negated=True),
                        models.Q(("end_evidence", {}), _negated=True),
                    ),
                    models.Q(
                        ("outcome", "set_aside"),
                        ("counts", []),
                        ("raw_reference", ""),
                        ("ended_by__isnull", False),
                        ("ended_at__isnull", False),
                        models.Q(("note__regex", "^\\s*$"), _negated=True),
                        models.Q(("end_evidence", {}), _negated=True),
                    ),
                    _connector="OR",
                ),
                name="analytical_plateset_outcome",
            ),
        ),
        migrations.AddConstraint(
            model_name="plateset",
            constraint=models.CheckConstraint(
                condition=models.Q(
                    ("ended_at__isnull", True),
                    ("ended_at__gte", models.F("started_at")),
                    _connector="OR",
                ),
                name="analytical_plateset_ordered",
            ),
        ),
        migrations.RunSQL(GUARD, GUARD_REVERSE),
    ]
