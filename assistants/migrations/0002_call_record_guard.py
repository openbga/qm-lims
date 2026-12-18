from django.db import migrations

# The record of calls is append-only, like the audit trail (core.0002 defines oq_immutable).
SQL = (
    "CREATE TRIGGER history_immutable BEFORE UPDATE OR DELETE ON assistants_assistantcall "
    "FOR EACH ROW EXECUTE FUNCTION oq_immutable();"
)
REVERSE = "DROP TRIGGER history_immutable ON assistants_assistantcall;"


class Migration(migrations.Migration):
    dependencies = [("assistants", "0001_initial"), ("core", "0002_history_guards")]
    operations = [migrations.RunSQL(SQL, REVERSE)]
