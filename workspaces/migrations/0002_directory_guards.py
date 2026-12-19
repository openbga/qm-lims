from django.db import migrations


class Migration(migrations.Migration):
    dependencies = [("workspaces", "0001_initial"), ("core", "0002_history_guards")]
    operations = [
        migrations.RunSQL(
            """
        CREATE TRIGGER immutable_client BEFORE UPDATE OR DELETE ON workspaces_client
        FOR EACH ROW EXECUTE FUNCTION oq_immutable();
        CREATE TRIGGER immutable_site BEFORE UPDATE OR DELETE ON workspaces_site
        FOR EACH ROW EXECUTE FUNCTION oq_immutable();
        CREATE TRIGGER immutable_lab BEFORE UPDATE OF id, site_id, code, name, "primary" OR DELETE ON workspaces_laboratory
        FOR EACH ROW EXECUTE FUNCTION oq_immutable();
    """,
            """
        DROP TRIGGER immutable_lab ON workspaces_laboratory;
        DROP TRIGGER immutable_site ON workspaces_site;
        DROP TRIGGER immutable_client ON workspaces_client;
    """,
        )
    ]
