"""Storage excursions: a time a storage location was outside the condition it keeps.

What was recorded is fixed: an excursion awaiting review changes only to record its end, once
(with who recorded it and when), and to be concluded or withdrawn, each advancing its revision;
a concluded excursion freezes the records it found and a withdrawn one freezes nothing; a closed
excursion never changes and none is deleted.
"""

import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

GUARD = """
CREATE FUNCTION stability_guard_storage_excursion() RETURNS trigger AS $$
DECLARE
  -- What changes while the excursion awaits review (its end, once) and on its way out.
  moving CONSTANT text[] := ARRAY['revision', 'ended_at', 'end_recorded_by_id',
                                  'end_recorded_at', 'state', 'outcome', 'decided_at',
                                  'decision_reason', 'evidence'];
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'Storage excursions cannot be deleted';
  END IF;
  IF TG_OP = 'INSERT' THEN
    IF NEW.state <> 'awaiting' OR NEW.revision <> 1 OR NEW.evidence <> '{}'::jsonb
       OR NEW.end_recorded_by_id IS NOT NULL THEN
      RAISE EXCEPTION 'A storage excursion is recorded awaiting review at revision 1';
    END IF;
    RETURN NEW;
  END IF;
  IF OLD.state <> 'awaiting' THEN
    RAISE EXCEPTION 'A concluded or withdrawn storage excursion is immutable';
  END IF;
  IF (to_jsonb(OLD) - moving) IS DISTINCT FROM (to_jsonb(NEW) - moving) THEN
    RAISE EXCEPTION 'What a storage excursion recorded is fixed';
  END IF;
  IF NEW.revision <= OLD.revision THEN
    RAISE EXCEPTION 'A storage excursion revision only moves forward';
  END IF;
  IF OLD.ended_at IS NOT NULL AND (NEW.ended_at, NEW.end_recorded_by_id, NEW.end_recorded_at)
       IS DISTINCT FROM (OLD.ended_at, OLD.end_recorded_by_id, OLD.end_recorded_at) THEN
    RAISE EXCEPTION 'The end of a storage excursion is recorded once';
  END IF;
  IF OLD.ended_at IS NULL AND NEW.ended_at IS NOT NULL AND NEW.end_recorded_by_id IS NULL THEN
    RAISE EXCEPTION 'The end of a storage excursion is recorded by someone';
  END IF;
  IF NEW.state = 'awaiting' AND NEW.evidence <> '{}'::jsonb THEN
    RAISE EXCEPTION 'A storage excursion awaiting review freezes nothing';
  END IF;
  IF NEW.state = 'concluded' AND (NEW.evidence ->> 'schema') IS DISTINCT FROM
       'stability.storage-excursion/1' THEN
    RAISE EXCEPTION 'A concluded storage excursion freezes the records it found';
  END IF;
  IF NEW.state = 'withdrawn' AND NEW.evidence <> '{}'::jsonb THEN
    RAISE EXCEPTION 'A withdrawn storage excursion freezes nothing';
  END IF;
  IF NEW.state <> 'awaiting' AND btrim(NEW.decision_reason) = '' THEN
    RAISE EXCEPTION 'A concluded or withdrawn storage excursion states its reason';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER storage_excursion_guard BEFORE INSERT OR UPDATE OR DELETE
ON stability_storageexcursion
FOR EACH ROW EXECUTE FUNCTION stability_guard_storage_excursion();
"""

GUARD_REVERSE = """
DROP TRIGGER IF EXISTS storage_excursion_guard ON stability_storageexcursion;
DROP FUNCTION IF EXISTS stability_guard_storage_excursion();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("stability", "0008_reserve_custody"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="StorageExcursion",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("started_at", models.DateTimeField(verbose_name="Began")),
                ("ended_at", models.DateTimeField(blank=True, null=True, verbose_name="Ended")),
                (
                    "parameter",
                    models.CharField(
                        choices=[
                            ("temperature", "Temperature"),
                            ("humidity", "Relative humidity"),
                            ("other", "Another condition"),
                        ],
                        max_length=12,
                        verbose_name="What went outside",
                    ),
                ),
                (
                    "extreme",
                    models.DecimalField(
                        blank=True,
                        decimal_places=3,
                        max_digits=9,
                        null=True,
                        verbose_name="Most extreme reading",
                    ),
                ),
                ("unit", models.CharField(blank=True, max_length=20)),
                ("description", models.TextField(verbose_name="What happened")),
                (
                    "monitoring_system",
                    models.CharField(
                        help_text="The monitoring system, data logger or sensor that shows the excursion.",
                        max_length=200,
                        verbose_name="Monitoring system",
                    ),
                ),
                (
                    "monitoring_reference",
                    models.CharField(
                        help_text="The alarm, report or export of the monitoring system that shows it.",
                        max_length=200,
                        verbose_name="Evidence reference",
                    ),
                ),
                (
                    "monitoring_url",
                    models.URLField(
                        blank=True,
                        max_length=500,
                        validators=[django.core.validators.URLValidator(schemes=["http", "https"])],
                    ),
                ),
                ("immediate_action", models.TextField(blank=True, verbose_name="Action taken")),
                ("recorded_at", models.DateTimeField(auto_now_add=True)),
                ("end_recorded_at", models.DateTimeField(blank=True, null=True)),
                (
                    "state",
                    models.CharField(
                        choices=[
                            ("awaiting", "Awaiting review"),
                            ("concluded", "Concluded"),
                            ("withdrawn", "Withdrawn"),
                        ],
                        default="awaiting",
                        max_length=12,
                    ),
                ),
                (
                    "outcome",
                    models.CharField(
                        blank=True,
                        choices=[
                            ("no_effect", "No effect on what was stored"),
                            ("assessed", "Effect assessed in an impact assessment"),
                        ],
                        max_length=12,
                    ),
                ),
                ("decided_at", models.DateTimeField(blank=True, null=True)),
                ("decision_reason", models.TextField(blank=True)),
                ("evidence", models.JSONField(blank=True, default=dict)),
                ("revision", models.PositiveIntegerField(default=1)),
                (
                    "end_recorded_by",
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
                        related_name="excursions",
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
            ],
            options={
                "verbose_name": "storage excursion",
                "ordering": ["-started_at", "-pk"],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(
                            ("ended_at__isnull", True),
                            ("ended_at__gt", models.F("started_at")),
                            _connector="OR",
                        ),
                        name="storage_excursion_ordered",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            ("parameter", "other"),
                            models.Q(
                                ("extreme__isnull", False), models.Q(("unit", ""), _negated=True)
                            ),
                            _connector="OR",
                        ),
                        name="storage_excursion_reading",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            ("extreme__isnull", True),
                            models.Q(("unit", ""), _negated=True),
                            _connector="OR",
                        ),
                        name="storage_excursion_unit",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            models.Q(
                                ("end_recorded_at__isnull", True), ("end_recorded_by__isnull", True)
                            ),
                            models.Q(
                                ("end_recorded_at__isnull", False),
                                ("end_recorded_by__isnull", False),
                                ("ended_at__isnull", False),
                            ),
                            _connector="OR",
                        ),
                        name="storage_excursion_end_recorded",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            models.Q(
                                ("decided_at__isnull", True), ("outcome", ""), ("state", "awaiting")
                            ),
                            models.Q(
                                ("decided_at__isnull", False),
                                ("ended_at__isnull", False),
                                ("outcome__in", ["no_effect", "assessed"]),
                                ("state", "concluded"),
                            ),
                            models.Q(
                                ("decided_at__isnull", False),
                                ("outcome", ""),
                                ("state", "withdrawn"),
                            ),
                            _connector="OR",
                        ),
                        name="storage_excursion_state",
                    ),
                ],
            },
        ),
        migrations.RunSQL(GUARD, GUARD_REVERSE),
    ]
