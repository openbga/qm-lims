"""Append-only links to external quality events on lots and analytical results."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models

GUARDS = """
CREATE TRIGGER quality_event_immutable BEFORE UPDATE OR DELETE ON quality_qualityeventlink
FOR EACH ROW EXECUTE FUNCTION oq_immutable();

CREATE FUNCTION quality_guard_event_link() RETURNS trigger AS $$
DECLARE
    prior quality_qualityeventlink%ROWTYPE;
BEGIN
    IF NEW.replaces_id IS NOT NULL THEN
        SELECT * INTO prior FROM quality_qualityeventlink WHERE id = NEW.replaces_id;
        IF NOT FOUND OR prior.withdrawn OR
           (prior.lot_id, prior.test_id, prior.subject_revision, prior.evaluated_at, prior.result)
           IS DISTINCT FROM
           (NEW.lot_id, NEW.test_id, NEW.subject_revision, NEW.evaluated_at, NEW.result) THEN
            RAISE EXCEPTION 'A replacement must name the same lot or result as the active link';
        END IF;
        IF NEW.withdrawn AND
           (prior.kind, prior.system, prior.number, prior.external_revision, prior.link)
           IS DISTINCT FROM (NEW.kind, NEW.system, NEW.number, NEW.external_revision, NEW.link) THEN
            RAISE EXCEPTION 'A withdrawal cannot change the external reference';
        END IF;
    ELSIF NEW.lot_id IS NOT NULL THEN
        PERFORM 1 FROM quality_lot
          WHERE id = NEW.lot_id AND revision = NEW.subject_revision FOR SHARE;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'The lot revision has changed';
        END IF;
    ELSE
        PERFORM 1 FROM analytical_analyticaltest
          WHERE id = NEW.test_id AND revision = NEW.subject_revision
            AND evaluated_at = NEW.evaluated_at FOR SHARE;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'The submitted result has changed';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER quality_event_insert BEFORE INSERT ON quality_qualityeventlink
FOR EACH ROW EXECUTE FUNCTION quality_guard_event_link();
"""
REVERSE = """
DROP TRIGGER quality_event_insert ON quality_qualityeventlink;
DROP FUNCTION quality_guard_event_link();
DROP TRIGGER quality_event_immutable ON quality_qualityeventlink;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("analytical", "0022_pull_sample_uses"),
        ("quality", "0014_reassessment"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.CreateModel(
            name="QualityEventLink",
            fields=[
                (
                    "id",
                    models.BigAutoField(
                        auto_created=True, primary_key=True, serialize=False, verbose_name="ID"
                    ),
                ),
                ("subject_revision", models.PositiveIntegerField()),
                ("evaluated_at", models.DateTimeField(blank=True, null=True)),
                ("result", models.TextField(blank=True)),
                (
                    "kind",
                    models.CharField(
                        choices=[
                            ("deviation", "Deviation"),
                            ("corrective", "Corrective action"),
                            ("preventive", "Preventive action"),
                            ("change", "Change"),
                            ("complaint", "Complaint"),
                        ],
                        max_length=12,
                    ),
                ),
                ("system", models.CharField(max_length=80)),
                ("number", models.CharField(max_length=60)),
                ("external_revision", models.CharField(blank=True, max_length=60)),
                ("link", models.URLField(blank=True, max_length=500)),
                ("withdrawn", models.BooleanField(default=False)),
                ("reason", models.CharField(max_length=2000)),
                ("recorded_at", models.DateTimeField(auto_now_add=True)),
                (
                    "lot",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="quality.lot",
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
                    "replaces",
                    models.OneToOneField(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="replaced_by",
                        to="quality.qualityeventlink",
                    ),
                ),
                (
                    "test",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.PROTECT,
                        related_name="+",
                        to="analytical.analyticaltest",
                    ),
                ),
            ],
            options={
                "ordering": ["pk"],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(
                            models.Q(
                                ("evaluated_at__isnull", True),
                                ("lot__isnull", False),
                                ("result", ""),
                                ("test__isnull", True),
                            ),
                            models.Q(
                                ("evaluated_at__isnull", False),
                                ("lot__isnull", True),
                                ("test__isnull", False),
                                models.Q(("result", ""), _negated=True),
                            ),
                            _connector="OR",
                        ),
                        name="quality_event_subject",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            (
                                "kind__in",
                                ["deviation", "corrective", "preventive", "change", "complaint"],
                            ),
                            ("subject_revision__gt", 0),
                            models.Q(("system__regex", "^\\s*$"), _negated=True),
                            models.Q(("number__regex", "^\\s*$"), _negated=True),
                            models.Q(("reason__regex", "^\\s*$"), _negated=True),
                        ),
                        name="quality_event_stated",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            ("link", ""), ("link__iregex", "^https?://"), _connector="OR"
                        ),
                        name="quality_event_web_link",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            ("withdrawn", False), ("replaces__isnull", False), _connector="OR"
                        ),
                        name="quality_event_withdrawal",
                    ),
                ],
            },
        ),
        migrations.RunSQL(GUARDS, REVERSE),
    ]
