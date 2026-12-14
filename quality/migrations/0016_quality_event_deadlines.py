"""Preserve due date versions and the exact event links each version covered."""

import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models
from django.db.models.functions import Upper

GUARDS = """
CREATE TRIGGER quality_deadline_immutable BEFORE UPDATE OR DELETE ON quality_qualityeventdeadline
FOR EACH ROW EXECUTE FUNCTION oq_immutable();
CREATE TRIGGER quality_deadline_link_immutable BEFORE UPDATE OR DELETE ON quality_qualityeventdeadline_links
FOR EACH ROW EXECUTE FUNCTION oq_immutable();

CREATE FUNCTION quality_guard_deadline() RETURNS trigger AS $$
BEGIN
    IF NEW.replaces_id IS NOT NULL AND NOT EXISTS (
        SELECT 1 FROM quality_qualityeventdeadline d
        JOIN quality_qualityeventdeadline_links a ON a.qualityeventdeadline_id = d.id
        JOIN quality_qualityeventlink l ON l.id = a.qualityeventlink_id
        WHERE d.id = NEW.replaces_id
          AND (d.kind, upper(d.system), upper(d.number))
            = (NEW.kind, upper(NEW.system), upper(NEW.number))
          AND (d.due_on IS NOT NULL OR NEW.due_on IS NOT NULL)
          AND NOT EXISTS (SELECT 1 FROM quality_qualityeventlink WHERE replaces_id = l.id)
    ) THEN
        RAISE EXCEPTION 'Only a current deadline for the same linked event can be replaced';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER quality_deadline_insert BEFORE INSERT ON quality_qualityeventdeadline
FOR EACH ROW EXECUTE FUNCTION quality_guard_deadline();

CREATE FUNCTION quality_guard_deadline_link() RETURNS trigger AS $$
DECLARE
    link quality_qualityeventlink%ROWTYPE;
BEGIN
    SELECT * INTO link FROM quality_qualityeventlink
        WHERE id = NEW.qualityeventlink_id FOR NO KEY UPDATE;
    IF NOT FOUND OR link.withdrawn
       OR EXISTS (SELECT 1 FROM quality_qualityeventlink WHERE replaces_id = link.id)
       OR NOT EXISTS (
           SELECT 1 FROM quality_qualityeventdeadline d
           WHERE d.id = NEW.qualityeventdeadline_id
             AND (d.kind, upper(d.system), upper(d.number))
               = (link.kind, upper(link.system), upper(link.number))
             AND NOT EXISTS (SELECT 1 FROM quality_qualityeventdeadline WHERE replaces_id = d.id)
       ) THEN
        RAISE EXCEPTION 'The due date and active link must refer to the same event';
    END IF;
    IF EXISTS (
        SELECT 1 FROM quality_qualityeventdeadline_links a
        WHERE a.qualityeventlink_id = link.id
          AND NOT EXISTS (SELECT 1 FROM quality_qualityeventdeadline
                          WHERE replaces_id = a.qualityeventdeadline_id)
    ) THEN
        RAISE EXCEPTION 'This link already has a current deadline entry';
    END IF;
    -- A new date gets its first links, a current date can be shared, and a direct
    -- correction can carry the same date. A date with only retired links stays retired.
    IF EXISTS (SELECT 1 FROM quality_qualityeventdeadline_links
               WHERE qualityeventdeadline_id = NEW.qualityeventdeadline_id)
       AND NOT EXISTS (
           SELECT 1 FROM quality_qualityeventdeadline_links a
           WHERE a.qualityeventdeadline_id = NEW.qualityeventdeadline_id
             AND (a.qualityeventlink_id = link.replaces_id OR NOT EXISTS (
                 SELECT 1 FROM quality_qualityeventlink WHERE replaces_id = a.qualityeventlink_id
             ))
       ) THEN
        RAISE EXCEPTION 'A retired deadline cannot be shared again';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER quality_deadline_link_insert BEFORE INSERT ON quality_qualityeventdeadline_links
FOR EACH ROW EXECUTE FUNCTION quality_guard_deadline_link();
"""

REVERSE = """
DROP TRIGGER quality_deadline_link_insert ON quality_qualityeventdeadline_links;
DROP FUNCTION quality_guard_deadline_link();
DROP TRIGGER quality_deadline_insert ON quality_qualityeventdeadline;
DROP FUNCTION quality_guard_deadline();
DROP TRIGGER quality_deadline_link_immutable ON quality_qualityeventdeadline_links;
DROP TRIGGER quality_deadline_immutable ON quality_qualityeventdeadline;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("quality", "0015_quality_event_links"),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddIndex(
            model_name="qualityeventlink",
            index=models.Index(Upper("system"), Upper("number"), name="quality_event_identity_idx"),
        ),
        migrations.CreateModel(
            name="QualityEventDeadline",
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
                ("due_on", models.DateField(blank=True, null=True)),
                ("external_revision", models.CharField(blank=True, max_length=60)),
                ("reason", models.CharField(max_length=2000)),
                ("recorded_at", models.DateTimeField(auto_now_add=True)),
                (
                    "links",
                    models.ManyToManyField(
                        editable=False, related_name="deadlines", to="quality.qualityeventlink"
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
                        to="quality.qualityeventdeadline",
                    ),
                ),
            ],
            options={
                "ordering": ["pk"],
                "constraints": [
                    models.CheckConstraint(
                        condition=models.Q(
                            ("kind__in", ("deviation", "corrective")),
                            models.Q(("system__regex", "^\\s*$"), _negated=True),
                            models.Q(("number__regex", "^\\s*$"), _negated=True),
                            models.Q(("reason__regex", "^\\s*$"), _negated=True),
                        ),
                        name="quality_deadline_stated",
                    ),
                    models.CheckConstraint(
                        condition=models.Q(
                            ("due_on__isnull", False), ("replaces__isnull", False), _connector="OR"
                        ),
                        name="quality_deadline_clearance",
                    ),
                ],
            },
        ),
        migrations.RunSQL(GUARDS, REVERSE),
    ]
