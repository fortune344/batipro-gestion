from django.db import migrations


PG_TRIGGERS_SQL = """
-- 1. Immutability trigger for audit_logs (strictly append-only)
CREATE OR REPLACE FUNCTION fn_protect_audit_logs() RETURNS trigger AS $$
BEGIN
    RAISE EXCEPTION 'audit_logs est strictement immuable (append-only) : % interdit.', TG_OP;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_audit_logs_immutable ON audit_logs;
CREATE TRIGGER trg_audit_logs_immutable
BEFORE UPDATE OR DELETE ON audit_logs
FOR EACH ROW EXECUTE FUNCTION fn_protect_audit_logs();

-- 2. Immutability trigger for stock_movements (strictly append-only)
CREATE OR REPLACE FUNCTION fn_protect_stock_movements() RETURNS trigger AS $$
BEGIN
    IF current_setting('app.privileged', true) = 'CHEF_ENTREPRISE' THEN
        RETURN COALESCE(NEW, OLD);
    END IF;
    RAISE EXCEPTION 'stock_movements est append-only : % interdit hors contexte privilégié Chef.', TG_OP;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_stock_movements_immutable ON stock_movements;
CREATE TRIGGER trg_stock_movements_immutable
BEFORE UPDATE OR DELETE ON stock_movements
FOR EACH ROW EXECUTE FUNCTION fn_protect_stock_movements();

-- 3. Immutability trigger for validated invoices (status != 'PENDING')
CREATE OR REPLACE FUNCTION fn_protect_validated_invoices() RETURNS trigger AS $$
BEGIN
    IF current_setting('app.privileged', true) = 'CHEF_ENTREPRISE' THEN
        RETURN COALESCE(NEW, OLD);
    END IF;

    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Suppression de facture interdite (conservation légale des pièces).';
    END IF;

    -- Allow normal transition from PENDING -> PAID / PARTIAL / CANCELLED
    IF OLD.status = 'PENDING' THEN
        RETURN NEW;
    END IF;

    -- Allow ONLY credit settlement progression on PARTIAL invoices (paid_amount, balance_due, status, is_credit_settled)
    IF OLD.status = 'PARTIAL'
       AND NEW.invoice_number = OLD.invoice_number
       AND NEW.customer_id = OLD.customer_id
       AND NEW.subtotal_goods = OLD.subtotal_goods
       AND NEW.delivery_fee = OLD.delivery_fee
       AND NEW.total_amount = OLD.total_amount
       AND NEW.created_at = OLD.created_at
       AND NEW.validated_at = OLD.validated_at
       AND NEW.status IN ('PARTIAL', 'PAID')
       AND NEW.paid_amount >= OLD.paid_amount
       AND NEW.balance_due <= OLD.balance_due
    THEN
        RETURN NEW;
    END IF;

    RAISE EXCEPTION 'Facture validée (%) immuable : modification directe interdite hors contexte Chef.', OLD.invoice_number;
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_invoices_immutable ON invoices;
CREATE TRIGGER trg_invoices_immutable
BEFORE UPDATE OR DELETE ON invoices
FOR EACH ROW EXECUTE FUNCTION fn_protect_validated_invoices();

-- 4. Immutability trigger for invoice_items once parent invoice is not PENDING
CREATE OR REPLACE FUNCTION fn_protect_invoice_items() RETURNS trigger AS $$
DECLARE
    inv_status text;
BEGIN
    IF current_setting('app.privileged', true) = 'CHEF_ENTREPRISE' THEN
        RETURN COALESCE(NEW, OLD);
    END IF;
    SELECT status INTO inv_status FROM invoices WHERE id = COALESCE(OLD.invoice_id, NEW.invoice_id);
    IF inv_status IS DISTINCT FROM 'PENDING' THEN
        RAISE EXCEPTION 'Lignes d une facture validée immuables (% interdit).', TG_OP;
    END IF;
    RETURN COALESCE(NEW, OLD);
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_invoice_items_immutable ON invoice_items;
CREATE TRIGGER trg_invoice_items_immutable
BEFORE UPDATE OR DELETE ON invoice_items
FOR EACH ROW EXECUTE FUNCTION fn_protect_invoice_items();

-- 5. Immutability trigger for payments (no DELETE; UPDATE only for bank_status PENDING -> CONFIRMED)
CREATE OR REPLACE FUNCTION fn_protect_payments() RETURNS trigger AS $$
BEGIN
    IF current_setting('app.privileged', true) = 'CHEF_ENTREPRISE' THEN
        RETURN COALESCE(NEW, OLD);
    END IF;
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Suppression d un règlement interdite.';
    END IF;
    IF OLD.bank_status = 'PENDING' AND NEW.bank_status = 'CONFIRMED'
       AND NEW.amount = OLD.amount AND NEW.invoice_id = OLD.invoice_id AND NEW.method = OLD.method
    THEN
        RETURN NEW;
    END IF;
    RAISE EXCEPTION 'Modification directe d un règlement interdite.';
END;
$$ LANGUAGE plpgsql;

DROP TRIGGER IF EXISTS trg_payments_immutable ON payments;
CREATE TRIGGER trg_payments_immutable
BEFORE UPDATE OR DELETE ON payments
FOR EACH ROW EXECUTE FUNCTION fn_protect_payments();
"""

DROP_TRIGGERS_SQL = """
DROP TRIGGER IF EXISTS trg_audit_logs_immutable ON audit_logs;
DROP FUNCTION IF EXISTS fn_protect_audit_logs();
DROP TRIGGER IF EXISTS trg_stock_movements_immutable ON stock_movements;
DROP FUNCTION IF EXISTS fn_protect_stock_movements();
DROP TRIGGER IF EXISTS trg_invoices_immutable ON invoices;
DROP FUNCTION IF EXISTS fn_protect_validated_invoices();
DROP TRIGGER IF EXISTS trg_invoice_items_immutable ON invoice_items;
DROP FUNCTION IF EXISTS fn_protect_invoice_items();
DROP TRIGGER IF EXISTS trg_payments_immutable ON payments;
DROP FUNCTION IF EXISTS fn_protect_payments();
"""


def apply_pg_triggers(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        with schema_editor.connection.cursor() as cursor:
            cursor.execute(PG_TRIGGERS_SQL)


def revert_pg_triggers(apps, schema_editor):
    if schema_editor.connection.vendor == "postgresql":
        with schema_editor.connection.cursor() as cursor:
            cursor.execute(DROP_TRIGGERS_SQL)


class Migration(migrations.Migration):
    dependencies = [
        ("gestion", "0001_initial"),
    ]

    operations = [
        migrations.RunPython(apply_pg_triggers, revert_pg_triggers),
    ]
