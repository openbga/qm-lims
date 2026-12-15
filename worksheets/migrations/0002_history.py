"""Preserve signed checklists and worksheets, and every version of an entry."""

from django.db import migrations

GUARDS = """
CREATE TRIGGER worksheet_no_delete BEFORE DELETE ON worksheets_worksheet
FOR EACH ROW EXECUTE FUNCTION oq_immutable();
CREATE TRIGGER checklist_no_delete BEFORE DELETE ON worksheets_checklist
FOR EACH ROW EXECUTE FUNCTION oq_immutable();
CREATE TRIGGER worksheet_entry_immutable BEFORE UPDATE OR DELETE ON worksheets_entry
FOR EACH ROW EXECUTE FUNCTION oq_immutable();

CREATE FUNCTION worksheet_checklist_guard() RETURNS trigger AS $$
BEGIN
    IF OLD.approved_at IS NOT NULL OR NEW.approved_at IS NULL
       OR (to_jsonb(NEW) - 'revision' - 'approved_at')
            IS DISTINCT FROM (to_jsonb(OLD) - 'revision' - 'approved_at') THEN
        RAISE EXCEPTION 'A checklist version can only be approved once, as written';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER checklist_approval BEFORE UPDATE ON worksheets_checklist
FOR EACH ROW EXECUTE FUNCTION worksheet_checklist_guard();

CREATE FUNCTION worksheet_entry_guard() RETURNS trigger AS $$
DECLARE
    sheet worksheets_worksheet%ROWTYPE;
    prior worksheets_entry%ROWTYPE;
    steps integer;
BEGIN
    SELECT * INTO sheet FROM worksheets_worksheet WHERE id = NEW.worksheet_id FOR UPDATE;
    IF NOT FOUND OR sheet.state NOT IN ('open', 'returned')
       OR NEW.recorded_by_id <> sheet.created_by_id
       OR NEW.worksheet_revision <> sheet.revision + 1 THEN
        RAISE EXCEPTION 'The worksheet is no longer open to this entry';
    END IF;
    IF NEW.replaces_id IS NOT NULL THEN
        SELECT * INTO prior FROM worksheets_entry WHERE id = NEW.replaces_id;
        IF NOT FOUND OR prior.worksheet_id <> sheet.id OR prior.number <> NEW.number
           OR prior.eligibility IS DISTINCT FROM NEW.eligibility THEN
            RAISE EXCEPTION 'A correction must preserve the step, worksheet and resources';
        END IF;
    ELSIF NEW.number <> 1 + (
        SELECT count(*) FROM worksheets_entry
        WHERE worksheet_id = sheet.id AND replaces_id IS NULL
    ) THEN
        RAISE EXCEPTION 'Record entries in order';
    END IF;
    IF sheet.checklist_id IS NOT NULL THEN
        SELECT jsonb_array_length(steps_list.steps) INTO steps
        FROM worksheets_checklist steps_list
        WHERE steps_list.id = sheet.checklist_id AND steps_list.approved_at IS NOT NULL;
        IF NOT FOUND OR NEW.number > steps OR NEW.eligibility = '{}'::jsonb THEN
            RAISE EXCEPTION 'A guided entry needs an approved step and eligibility evidence';
        END IF;
    ELSIF NEW.eligibility <> '{}'::jsonb THEN
        RAISE EXCEPTION 'Free-form notes cannot record resource use';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER worksheet_entry_insert BEFORE INSERT ON worksheets_entry
FOR EACH ROW EXECUTE FUNCTION worksheet_entry_guard();

CREATE FUNCTION worksheet_guard() RETURNS trigger AS $$
BEGIN
    IF OLD.state IN ('reviewed', 'cancelled') OR NEW.revision <> OLD.revision + 1
       OR (to_jsonb(NEW) - ARRAY['state','revision','submission','review_evidence'])
       IS DISTINCT FROM (to_jsonb(OLD) - ARRAY['state','revision','submission','review_evidence']) THEN
        RAISE EXCEPTION 'A worksheet keeps its identity and signed record';
    END IF;
    IF OLD.state = 'submitted' THEN
        IF NEW.state NOT IN ('reviewed', 'returned') OR NEW.submission <> OLD.submission THEN
            RAISE EXCEPTION 'Review must retain the signed submission';
        END IF;
    ELSIF NEW.state = OLD.state THEN
        IF NEW.submission <> OLD.submission OR NEW.review_evidence <> OLD.review_evidence
           OR NOT EXISTS (
             SELECT 1 FROM worksheets_entry
             WHERE worksheet_id = OLD.id AND worksheet_revision = NEW.revision
           ) THEN
            RAISE EXCEPTION 'An edit must add an entry and preserve prior submissions';
        END IF;
    ELSIF NEW.state NOT IN ('submitted', 'cancelled') THEN
        RAISE EXCEPTION 'A worksheet must be submitted before review';
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql;
CREATE TRIGGER worksheet_update BEFORE UPDATE ON worksheets_worksheet
FOR EACH ROW EXECUTE FUNCTION worksheet_guard();
"""

REVERSE = """
DROP TRIGGER worksheet_update ON worksheets_worksheet;
DROP FUNCTION worksheet_guard();
DROP TRIGGER worksheet_entry_insert ON worksheets_entry;
DROP FUNCTION worksheet_entry_guard();
DROP TRIGGER checklist_approval ON worksheets_checklist;
DROP FUNCTION worksheet_checklist_guard();
DROP TRIGGER worksheet_entry_immutable ON worksheets_entry;
DROP TRIGGER checklist_no_delete ON worksheets_checklist;
DROP TRIGGER worksheet_no_delete ON worksheets_worksheet;
"""


class Migration(migrations.Migration):
    dependencies = [
        ("core", "0002_history_guards"),
        ("worksheets", "0001_initial"),
    ]

    operations = [migrations.RunSQL(GUARDS, REVERSE)]
