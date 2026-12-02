"""An assessment that found a record affected keeps its nonconformance.

The conclusion freezes, in its evidence, the nonconformance recorded for the assessment or the
reason none is needed (``nonconformance``, present only when there is one, so the evidence of
other assessments keeps its shape). The guard of 0002 is kept as it was, with one rule more: an
assessment concluded with a record decided affected keeps one.
"""

import importlib

from django.db import migrations

PREVIOUS = (
    importlib.import_module("impact.migrations.0002_impact_guards")
    .SQL.split("CREATE TRIGGER impact_assessment_guard")[0]
    .replace(
        "CREATE FUNCTION impact_guard_assessment()",
        "CREATE OR REPLACE FUNCTION impact_guard_assessment()",
    )
)
WITHDRAWN = "  IF NEW.state = 'withdrawn' AND NEW.evidence <> '{}'::jsonb THEN"
KEPT = """  IF NEW.state = 'concluded' AND COALESCE((NEW.evidence ->> 'affected')::integer, 0) > 0
     AND NOT (NEW.evidence ? 'nonconformance') THEN
    RAISE EXCEPTION 'An assessment that found a record affected keeps its nonconformance';
  END IF;
"""
assert PREVIOUS.count(WITHDRAWN) == 1 and PREVIOUS.count("CREATE OR REPLACE FUNCTION") == 1
FORWARD = PREVIOUS.replace(WITHDRAWN, KEPT + WITHDRAWN)


class Migration(migrations.Migration):
    dependencies = [("impact", "0002_impact_guards")]
    operations = [migrations.RunSQL(FORWARD, PREVIOUS)]
