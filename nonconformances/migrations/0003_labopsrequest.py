"""Lab Ops nonconformance requests.

Reversing this migration drops the table and every saved request with it, including requests a
signed conclusion kept: do not migrate back past it once requests exist (docs/operations.md).
"""

import uuid

import django.db.models.deletion
import django.utils.timezone
from django.conf import settings
from django.db import migrations, models

# What delivery and cancellation write. Everything else (the subject, who asked, the key, the
# body and the address) is fixed when the request is saved.
GUARD = """
CREATE FUNCTION nonconformances_lab_ops_request_guard() RETURNS trigger AS $$
DECLARE
  mutable CONSTANT text[] := ARRAY['next_attempt_at', 'attempts', 'failure', 'number', 'link',
                                   'delivered_at', 'cancelled_at', 'cancelled_by_id',
                                   'cancellation_reason'];
BEGIN
  IF TG_OP = 'DELETE' THEN
    RAISE EXCEPTION 'A Lab Ops request is never removed';
  END IF;
  IF (to_jsonb(OLD) - mutable) IS DISTINCT FROM (to_jsonb(NEW) - mutable) THEN
    RAISE EXCEPTION 'The saved Lab Ops request is immutable';
  END IF;
  IF OLD.number <> '' OR OLD.cancelled_at IS NOT NULL THEN
    RAISE EXCEPTION 'A delivered or cancelled Lab Ops request is immutable';
  END IF;
  IF NEW.attempts < OLD.attempts THEN
    RAISE EXCEPTION 'Lab Ops delivery attempts are never uncounted';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER nonconformances_lab_ops_request_guard BEFORE UPDATE OR DELETE
ON nonconformances_labopsrequest FOR EACH ROW EXECUTE FUNCTION
nonconformances_lab_ops_request_guard();
"""
REVERSE = """
DROP TRIGGER nonconformances_lab_ops_request_guard ON nonconformances_labopsrequest;
DROP FUNCTION nonconformances_lab_ops_request_guard();
"""


class Migration(migrations.Migration):
    dependencies = [
        ("analytical", "0022_pull_sample_uses"),
        ("impact", "0004_storage_excursion_cause"),
        ("nonconformances", "0002_nonconformance_guards"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="LabOpsRequest",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("requested_at", models.DateTimeField(auto_now_add=True)),
                (
                    "step",
                    models.CharField(
                        choices=[
                            ("record", "From the record"),
                            ("escalation", "At the escalation"),
                            ("start", "At the start"),
                            ("conclusion", "At the conclusion"),
                        ],
                        help_text="Where it was requested.",
                        max_length=12,
                    ),
                ),
                ("endpoint", models.URLField(max_length=500, verbose_name="Lab Ops address")),
                (
                    "key",
                    models.UUIDField(
                        default=uuid.uuid4,
                        editable=False,
                        unique=True,
                        verbose_name="Idempotency key",
                    ),
                ),
                (
                    "body",
                    models.TextField(
                        help_text="The exact content sent on every attempt.",
                        verbose_name="Request sent",
                    ),
                ),
                (
                    "next_attempt_at",
                    models.DateTimeField(
                        db_index=True,
                        default=django.utils.timezone.now,
                        null=True,
                        verbose_name="Next delivery attempt",
                    ),
                ),
                (
                    "attempts",
                    models.PositiveIntegerField(default=0, verbose_name="Delivery attempts"),
                ),
                (
                    "failure",
                    models.CharField(
                        blank=True, max_length=200, verbose_name="Last delivery failure"
                    ),
                ),
                (
                    "number",
                    models.CharField(
                        blank=True, max_length=60, verbose_name="Nonconformance number"
                    ),
                ),
                ("link", models.URLField(blank=True, max_length=500, verbose_name="Link")),
                ("delivered_at", models.DateTimeField(null=True, verbose_name="Delivered")),
                ("cancelled_at", models.DateTimeField(null=True, verbose_name="Cancelled")),
                ("cancellation_reason", models.TextField(blank=True)),
                (
                    "assessment",
                    models.OneToOneField(
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="impact.assessment",
                        verbose_name="impact assessment",
                    ),
                ),
                (
                    "cancelled_by",
                    models.ForeignKey(
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
                (
                    "investigation",
                    models.OneToOneField(
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="analytical.investigation",
                    ),
                ),
                (
                    "requested_by",
                    models.ForeignKey(
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to=settings.AUTH_USER_MODEL,
                    ),
                ),
            ],
            options={
                "verbose_name": "Lab Ops nonconformance request",
                "ordering": ["id"],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(
                            models.Q(
                                ("assessment__isnull", True), ("investigation__isnull", False)
                            ),
                            models.Q(
                                ("assessment__isnull", False), ("investigation__isnull", True)
                            ),
                            _connector="OR",
                        ),
                        name="lab_ops_request_one_subject",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            models.Q(("delivered_at__isnull", True), ("link", ""), ("number", "")),
                            models.Q(
                                models.Q(("number", ""), _negated=True),
                                models.Q(("link", ""), _negated=True),
                                ("cancelled_at__isnull", True),
                                ("delivered_at__isnull", False),
                                ("failure", ""),
                                ("next_attempt_at__isnull", True),
                            ),
                            _connector="OR",
                        ),
                        name="lab_ops_request_delivery",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            models.Q(
                                ("cancellation_reason", ""),
                                ("cancelled_at__isnull", True),
                                ("cancelled_by__isnull", True),
                            ),
                            models.Q(
                                ("cancelled_at__isnull", False),
                                ("cancelled_by__isnull", False),
                                ("next_attempt_at__isnull", True),
                                models.Q(("cancellation_reason__regex", "^\\s*$"), _negated=True),
                            ),
                            _connector="OR",
                        ),
                        name="lab_ops_request_cancellation",
                    ),
                ],
            },
        ),
        migrations.RunSQL(GUARD, REVERSE),
    ]
