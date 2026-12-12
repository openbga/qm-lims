"""Drop the single source-lot column of earlier releases and the trigger that turned it into a
component.

``laboratory.0009`` kept ``parent_id`` in the table (out of the model) so that the release
before it could still record a prepared solution while a deployment migrated, and listed that
solution's lot through a trigger. The release of 0009 and later neither read nor write the
column, so it goes now. An instance still running a release older than 0009 can no longer record
a lot: stop it before migrating (docs/operations.md).

Reversing adds the column back, empty, with the trigger: a solution's source lot is in its
components, and the guard of the lot keeps the column from being filled afterwards.
"""

from django.db import migrations

SQL = """
DROP TRIGGER reagent_component_from_parent ON laboratory_reagentlot;
DROP FUNCTION laboratory_component_from_parent();
ALTER TABLE laboratory_reagentlot DROP COLUMN parent_id;
"""

REVERSE = """
ALTER TABLE laboratory_reagentlot
  ADD COLUMN parent_id bigint NULL
  REFERENCES laboratory_reagentlot (id) DEFERRABLE INITIALLY DEFERRED;
CREATE INDEX laboratory_reagentlot_parent_id_idx ON laboratory_reagentlot (parent_id);

CREATE FUNCTION laboratory_component_from_parent() RETURNS trigger AS $$
BEGIN
  INSERT INTO laboratory_preparationcomponent (solution_id, source_id, position, unit)
  VALUES (NEW.id, NEW.parent_id, 1, '');
  RETURN NULL;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER reagent_component_from_parent AFTER INSERT ON laboratory_reagentlot
FOR EACH ROW WHEN (NEW.parent_id IS NOT NULL)
EXECUTE FUNCTION laboratory_component_from_parent();
"""


class Migration(migrations.Migration):
    dependencies = [("laboratory", "0010_reagent_requalification")]

    operations = [migrations.RunSQL(SQL, REVERSE)]
