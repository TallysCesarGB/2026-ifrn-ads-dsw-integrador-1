"""O próprio banco recusa UPDATE e DELETE na trilha.

Duas exceções: preencher o selo de um evento que ainda não tem (audit.chain)
e o descarte por prazo, que liga `cineclub.audit_purge` só na transação dele
(audit.retention).
"""

from django.db import migrations

FORWARD = """
CREATE FUNCTION audit_event_append_only() RETURNS trigger AS $$
BEGIN
    IF TG_OP = 'DELETE' THEN
        IF current_setting('cineclub.audit_purge', true) = 'on' THEN
            RETURN OLD;
        END IF;
    ELSIF OLD.sequence IS NULL
        AND to_jsonb(NEW) - ARRAY['sequence', 'previous_hash', 'hash']
          = to_jsonb(OLD) - ARRAY['sequence', 'previous_hash', 'hash'] THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'audit_auditevent aceita apenas inclusao (% recusado)', TG_OP
        USING ERRCODE = 'insufficient_privilege';
END;
$$ LANGUAGE plpgsql;

CREATE TRIGGER audit_event_append_only
BEFORE UPDATE OR DELETE ON audit_auditevent
FOR EACH ROW EXECUTE FUNCTION audit_event_append_only();
"""

REVERSE = """
DROP TRIGGER audit_event_append_only ON audit_auditevent;
DROP FUNCTION audit_event_append_only();
"""


class Migration(migrations.Migration):
    dependencies = [("audit", "0001_initial")]

    operations = [migrations.RunSQL(FORWARD, REVERSE)]
