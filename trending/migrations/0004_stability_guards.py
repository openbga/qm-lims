"""The guard of the alerts an evaluation covers, for charts of stability results.

An alert of a chart of release results names a test of a lot and keeps no study details, as
before. An alert of a chart of stability results names a test of a pull of a study of the chart's
protocol code and container closure, with the study, time point and findings it was raised with.
Either way the test has the chart's test code, the version is an approved one of the evaluation's
chart, the evaluation is open (read under a share lock) and the row is never changed or removed.
"""

from django.db import migrations

ALERT_GUARD = """
CREATE OR REPLACE FUNCTION trending_guard_evaluation_alert() RETURNS trigger AS $$
DECLARE
  parent_state text;
  parent_chart bigint;
BEGIN
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'An alert of an evaluation is never changed or removed';
  END IF;
  SELECT state, chart_id INTO parent_state, parent_chart FROM trending_evaluation
    WHERE id = NEW.evaluation_id FOR SHARE;
  IF parent_state IS DISTINCT FROM 'open' THEN
    RAISE EXCEPTION 'Alerts are added only while the evaluation is open';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM trending_limits l
      JOIN trending_chart c ON c.id = l.chart_id
      JOIN analytical_analyticaltest t ON t.id = NEW.test_id
      LEFT JOIN stability_pull p ON p.id = t.pull_id
      LEFT JOIN stability_study s ON s.id = p.study_id
      LEFT JOIN stability_protocol r ON r.id = s.protocol_id
    WHERE l.id = NEW.limits_id AND l.chart_id = parent_chart AND l.state = 'approved'
      AND t.test_code = c.test_code
      AND (
        (c.kind = 'release' AND t.lot_id IS NOT NULL AND NEW.details = '{}'::jsonb)
        OR (c.kind = 'stability' AND r.code = c.protocol_code
            AND s.container_closure = c.container_closure
            AND NEW.details ? 'study' AND NEW.details ? 'findings')
      )
  ) THEN
    RAISE EXCEPTION 'An alert names a test of its chart (of a lot, or of a pull of the chart''s studies with their details) and an approved limits version of its evaluation''s chart';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""

RELEASE_ONLY = """
CREATE OR REPLACE FUNCTION trending_guard_evaluation_alert() RETURNS trigger AS $$
DECLARE
  parent_state text;
  parent_chart bigint;
BEGIN
  IF TG_OP <> 'INSERT' THEN
    RAISE EXCEPTION 'An alert of an evaluation is never changed or removed';
  END IF;
  SELECT state, chart_id INTO parent_state, parent_chart FROM trending_evaluation
    WHERE id = NEW.evaluation_id FOR SHARE;
  IF parent_state IS DISTINCT FROM 'open' THEN
    RAISE EXCEPTION 'Alerts are added only while the evaluation is open';
  END IF;
  IF NOT EXISTS (
    SELECT 1 FROM trending_limits l
      JOIN trending_chart c ON c.id = l.chart_id
      JOIN analytical_analyticaltest t ON t.id = NEW.test_id
    WHERE l.id = NEW.limits_id AND l.chart_id = parent_chart AND l.state = 'approved'
      AND t.lot_id IS NOT NULL AND t.test_code = c.test_code
  ) THEN
    RAISE EXCEPTION 'An alert names a test of a lot and an approved limits version of its evaluation''s chart';
  END IF;
  RETURN NEW;
END;
$$ LANGUAGE plpgsql;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("trending", "0003_stability_charts"),
        ("stability", "0007_shelf_life_guards"),
    ]

    operations = [migrations.RunSQL(ALERT_GUARD, RELEASE_ONLY)]
