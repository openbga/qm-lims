"""Allow conclusions to freeze a waiting Lab Ops request of the same record.

Waiting means not cancelled, not delivered and with another delivery attempt due. A request
whose delivery stopped is not accepted: once the record closed, nothing could deliver, cancel or
replace it. A delivered request is kept as an ordinary reference, which the guards already
accept.

This migration rebuilds ``analytical_guard_investigation`` and ``impact_guard_assessment`` from
the text those apps' migrations define. A later migration that redefines either function must
start from the text built here, or it drops this clause
(``analytical/tests/test_lab_ops_handoff.py`` checks the live functions).
"""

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
              AND request.number = '' AND request.next_attempt_at IS NOT NULL
              AND to_jsonb(request.id) = ({evidence}) -> 'request'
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
