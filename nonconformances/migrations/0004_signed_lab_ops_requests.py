"""Allow conclusions to freeze an active, waiting request of the same record."""

from importlib import import_module

from django.db import migrations

INVESTIGATION = import_module("analytical.migrations.0015_investigation_nonconformance").FORWARD
ASSESSMENT = import_module("impact.migrations.0003_assessment_nonconformance").FORWARD


def allow_waiting_request(sql, *, evidence, owner):
    marker = "    RAISE EXCEPTION 'A kept nonconformance"
    before, after = sql.split(marker)
    ending = ")) THEN\n"
    assert before.endswith(ending)
    waiting = f"""
       OR (
         COALESCE(({evidence}) ->> 'kind', '') = 'lab_ops_request'
         AND EXISTS (
           SELECT 1 FROM nonconformances_labopsrequest AS request
            WHERE request.{owner}_id = NEW.id AND request.cancelled_at IS NULL
              AND request.number = '' AND to_jsonb(request.id) = ({evidence}) -> 'request'
         )
       )) THEN
"""
    return before.removesuffix(ending) + ")" + waiting + marker + after


class Migration(migrations.Migration):
    dependencies = [("nonconformances", "0003_labopsrequest")]
    operations = [
        migrations.RunSQL(
            allow_waiting_request(
                INVESTIGATION, evidence="NEW.nonconformance", owner="investigation"
            ),
            INVESTIGATION,
        ),
        migrations.RunSQL(
            allow_waiting_request(
                ASSESSMENT, evidence="NEW.evidence -> 'nonconformance'", owner="assessment"
            ),
            ASSESSMENT,
        ),
    ]
