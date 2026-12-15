"""An open duty holds new reliance. Decisions and their original counts stay on file."""

from django.db import migrations

SQL = """
CREATE FUNCTION suppliers_reconfirmation_guard() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Supplier comparisons cannot be deleted';
    ELSIF TG_OP = 'INSERT' THEN
        IF NEW.state <> 'due' OR NEW.trigger NOT IN ('lots','months','initial','recovery')
           OR jsonb_typeof(NEW.basis -> 'due_lot') IS DISTINCT FROM 'number'
           OR jsonb_typeof(NEW.basis -> 'due_number') IS DISTINCT FROM 'string'
           OR jsonb_typeof(NEW.basis -> 'due_recorded') IS DISTINCT FROM 'string'
           OR jsonb_typeof(NEW.basis -> 'due_receipt') IS DISTINCT FROM 'number'
           OR (NEW.trigger <> 'recovery'
               AND jsonb_typeof(NEW.basis -> 'counted') IS DISTINCT FROM 'object')
           OR (NEW.trigger = 'recovery'
               AND (jsonb_typeof(NEW.basis -> 'after_day') IS DISTINCT FROM 'string'
                 OR jsonb_typeof(NEW.basis -> 'after_lot') IS DISTINCT FROM 'number')) THEN
           RAISE EXCEPTION 'A comparison starts with its due lot and receipt basis';
        END IF;
    ELSIF OLD.state <> 'due' OR NEW.state = 'due'
      OR (OLD.id, OLD.qualification_id, OLD.trigger, OLD.due_on, OLD.basis, OLD.opened_at)
          IS DISTINCT FROM
         (NEW.id, NEW.qualification_id, NEW.trigger, NEW.due_on, NEW.basis, NEW.opened_at) THEN
        RAISE EXCEPTION 'The original supplier comparison and its count cannot change';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER suppliers_reconfirmation_history
BEFORE INSERT OR UPDATE OR DELETE ON suppliers_reconfirmation
FOR EACH ROW EXECUTE FUNCTION suppliers_reconfirmation_guard();

CREATE FUNCTION suppliers_reconfirmation_decision() RETURNS trigger AS $$
BEGIN
    IF NEW.state = 'superseded' THEN
        IF NEW.trigger = 'recovery' OR NOT EXISTS (
            SELECT 1 FROM core_auditevent
            WHERE object_type = 'suppliers.reconfirmation' AND object_id = NEW.id::text
            AND action = 'supplier_comparison.superseded' AND reason = NEW.reason
        ) THEN
            RAISE EXCEPTION 'Only a change of count can supersede a supplier comparison';
        END IF;
    ELSIF (NEW.trigger IN ('lots','months') AND NEW.lot_id <> (NEW.basis->>'due_lot')::bigint)
       OR (NEW.trigger = 'initial' AND NOT (NEW.basis->'counted' ? NEW.lot_id::text))
       OR (NEW.trigger = 'recovery'
           AND ((NEW.evidence->>'received_on')::date,
                (NEW.evidence->>'receipt_recorded')::timestamptz, (NEW.evidence->>'receipt')::bigint)
               <= ((NEW.basis->>'after_day')::date,
                   (NEW.basis->>'after_recorded')::timestamptz, (NEW.basis->>'after_receipt')::bigint))
       OR NOT EXISTS (
         SELECT 1 FROM core_electronicsignature s
         WHERE s.object_type = 'suppliers.reconfirmation' AND s.object_id = NEW.id::text
           AND s.revision = NEW.revision AND s.signer_id = NEW.signed_by_id
           AND s.signed_at = NEW.signed_at AND s.meaning = 'supplier_' || NEW.state
           AND s.content->'evidence' = NEW.evidence AND s.content->'basis' = NEW.basis
           AND s.content->>'state' = NEW.state AND s.content->>'reason' = NEW.reason
           AND s.content->>'lot' = NEW.lot_id::text
           AND s.content->>'qualification' = NEW.qualification_id::text
       )
       OR (NEW.state = 'not_confirmed' AND NOT EXISTS (
           SELECT 1 FROM suppliers_supplierqualification
           WHERE id = NEW.qualification_id AND state = 'revoked'
       )) THEN
        RAISE EXCEPTION 'A supplier comparison needs its signature and any revocation';
    END IF;
    RETURN NULL;
END;
$$ LANGUAGE plpgsql;
CREATE CONSTRAINT TRIGGER suppliers_reconfirmation_signed
AFTER UPDATE ON suppliers_reconfirmation DEFERRABLE INITIALLY DEFERRED
FOR EACH ROW EXECUTE FUNCTION suppliers_reconfirmation_decision();

-- This is additional to quality.0010. Do not change or invalidate existing acceptances.
CREATE FUNCTION suppliers_reconfirmation_reliance() RETURNS trigger AS $$
DECLARE
    supplier bigint;
    material bigint;
    receipt record;
BEGIN
    IF NEW.state NOT IN ('proposed', 'accepted') THEN
        RETURN NEW;
    END IF;
    SELECT supplier_id, material_id INTO supplier, material FROM suppliers_supplierqualification
    WHERE id = NEW.qualification_id;
    PERFORM 1 FROM suppliers_supplier WHERE id = supplier FOR NO KEY UPDATE;
    SELECT r.received_on, r.recorded_at, r.id INTO receipt FROM quality_lotreceipt r
    WHERE r.lot_id = NEW.lot_id AND NOT EXISTS (
        SELECT 1 FROM quality_lotreceipt correction WHERE correction.corrects_id = r.id
    );
    IF EXISTS (
        SELECT 1 FROM suppliers_reconfirmation c
        JOIN suppliers_supplierqualification q ON q.id = c.qualification_id
        WHERE c.active AND q.supplier_id = supplier
          AND (c.due_on, (c.basis->>'due_recorded')::timestamptz, (c.basis->>'due_receipt')::bigint)
              <= (receipt.received_on, receipt.recorded_at, receipt.id)
          AND q.material_id = material AND q.test_codes ? NEW.test_code
    ) THEN
        RAISE EXCEPTION 'A supplier comparison is due before relying on this result';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER suppliers_reconfirmation_hold
BEFORE INSERT OR UPDATE ON quality_supplierresultacceptance
FOR EACH ROW EXECUTE FUNCTION suppliers_reconfirmation_reliance();
"""

REVERSE = """
DROP TRIGGER suppliers_reconfirmation_hold ON quality_supplierresultacceptance;
DROP FUNCTION suppliers_reconfirmation_reliance();
DROP TRIGGER suppliers_reconfirmation_signed ON suppliers_reconfirmation;
DROP FUNCTION suppliers_reconfirmation_decision();
DROP TRIGGER suppliers_reconfirmation_history ON suppliers_reconfirmation;
DROP FUNCTION suppliers_reconfirmation_guard();
"""


class Migration(migrations.Migration):
    dependencies = [("suppliers", "0005_reconfirmation")]

    operations = [migrations.RunSQL(SQL, REVERSE)]
