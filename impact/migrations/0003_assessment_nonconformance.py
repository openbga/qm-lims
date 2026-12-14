"""An assessment that found a record affected keeps its nonconformance.

The conclusion freezes, in its evidence, the nonconformance recorded for the assessment or the
reason none is needed (``nonconformance``, present only when there is one, so the evidence of
other assessments keeps its shape). The guard of 0002 is kept as it was, with two rules more:
what is kept is a reference with its number or a reason none is needed, and an assessment
concluded with a record decided affected keeps one. An assessment with a record affected that is
concluded on an instance still running the previous code during the deployment is refused, and
is signed again once the new release serves.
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
KEPT = """  IF NEW.state = 'concluded' AND (NEW.evidence ? 'nonconformance') AND NOT (
       (COALESCE(NEW.evidence #>> '{nonconformance,kind}', '') = 'reference'
        AND btrim(COALESCE(NEW.evidence #>> '{nonconformance,number}', '')) <> '')
       OR (COALESCE(NEW.evidence #>> '{nonconformance,kind}', '') = 'not_needed'
           AND btrim(COALESCE(NEW.evidence #>> '{nonconformance,reason}', '')) <> '')) THEN
    RAISE EXCEPTION 'A kept nonconformance is a reference with its number or a reason none is needed';
  END IF;
  IF NEW.state = 'concluded' AND COALESCE((NEW.evidence ->> 'affected')::integer, 0) > 0
     AND NOT (NEW.evidence ? 'nonconformance') THEN
    RAISE EXCEPTION 'An assessment that found a record affected keeps its nonconformance';
  END IF;
"""
assert PREVIOUS.count(WITHDRAWN) == 1 and PREVIOUS.count("CREATE OR REPLACE FUNCTION") == 1
# nonconformances.0004_signed_lab_ops_requests rebuilds this function from FORWARD and adds a
# clause that accepts a waiting Lab Ops request. A later migration that redefines the function
# starts from the text built there, not from FORWARD, or it drops that clause.
FORWARD = PREVIOUS.replace(WITHDRAWN, KEPT + WITHDRAWN)


class Migration(migrations.Migration):
    dependencies = [("impact", "0002_impact_guards")]
    operations = [migrations.RunSQL(FORWARD, PREVIOUS)]
