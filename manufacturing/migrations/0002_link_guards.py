"""Keep each manufacturing reference and its corrections, including withdrawn links."""

from django.db import migrations

SQL = """
CREATE TRIGGER manufacturing_batch_immutable BEFORE UPDATE OR DELETE ON manufacturing_batch
FOR EACH ROW EXECUTE FUNCTION oq_immutable();
CREATE TRIGGER manufacturing_link_immutable BEFORE UPDATE OR DELETE ON manufacturing_link
FOR EACH ROW EXECUTE FUNCTION oq_immutable();

CREATE FUNCTION manufacturing_guard_link() RETURNS trigger AS $$
DECLARE
    prior manufacturing_link%ROWTYPE;
BEGIN
    -- Serialize changes to the two sides of this batch, including direct inserts.
    PERFORM id FROM manufacturing_batch WHERE id = NEW.batch_id FOR UPDATE;
    IF NEW.revision <> (
        SELECT coalesce(max(revision), 0) + 1 FROM manufacturing_link
        WHERE batch_id = NEW.batch_id
    ) THEN
        RAISE EXCEPTION 'A manufacturing link must advance the batch revision';
    END IF;

    IF NEW.replaces_id IS NULL THEN
        IF NEW.lot_id IS NOT NULL AND (
            SELECT state FROM quality_lot WHERE id = NEW.lot_id FOR SHARE
        ) = 'cancelled' THEN
            RAISE EXCEPTION 'A cancelled lot cannot be linked to a manufacturing batch';
        END IF;
        IF EXISTS (
            SELECT 1 FROM manufacturing_link l
            WHERE l.batch_id = NEW.batch_id AND NOT l.withdrawn
            AND l.lot_id IS NOT DISTINCT FROM NEW.lot_id AND l.shipment = NEW.shipment
            AND NOT EXISTS (SELECT 1 FROM manufacturing_link n WHERE n.replaces_id = l.id)
        ) THEN
            RAISE EXCEPTION 'This manufacturing link already exists';
        END IF;
    ELSE
        SELECT * INTO prior FROM manufacturing_link WHERE id = NEW.replaces_id;
        IF NOT FOUND OR prior.withdrawn OR prior.batch_id <> NEW.batch_id
            OR prior.lot_id IS DISTINCT FROM NEW.lot_id OR prior.shipment <> NEW.shipment THEN
            RAISE EXCEPTION 'A change must name the original manufacturing link';
        END IF;
        -- OneToOneField also prevents two replacements of the same row.
        IF NEW.withdrawn <> (prior.document = NEW.document AND prior.version = NEW.version) THEN
            RAISE EXCEPTION 'Only a withdrawal must repeat the prior source reference';
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER manufacturing_link_guard BEFORE INSERT ON manufacturing_link
FOR EACH ROW EXECUTE FUNCTION manufacturing_guard_link();
"""

REVERSE = """
DROP TRIGGER manufacturing_link_guard ON manufacturing_link;
DROP FUNCTION manufacturing_guard_link();
DROP TRIGGER manufacturing_link_immutable ON manufacturing_link;
DROP TRIGGER manufacturing_batch_immutable ON manufacturing_batch;
"""


class Migration(migrations.Migration):
    dependencies = [("core", "0002_history_guards"), ("manufacturing", "0001_initial")]
    operations = [migrations.RunSQL(SQL, REVERSE)]
