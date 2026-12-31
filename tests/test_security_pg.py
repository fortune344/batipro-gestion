from decimal import Decimal
import psycopg
import pytest
from django.core.management import call_command
from django.db import DatabaseError, connection, transaction
from gestion.models import AuditLog, InvoiceStatus, PaymentMethod, RoleCode
from gestion.services.audit import log_audit
from gestion.services.cashier import pay_invoice
from gestion.services.exceptions import BusinessRuleError
from gestion.services.invoicing import create_invoice
from gestion.services.override import execute_direct_override


@pytest.mark.django_db
def test_pg_triggers_block_update_delete_on_audit_and_validated_invoices(users, catalog):
    assert connection.vendor == "postgresql"
    log = log_audit(users[RoleCode.FACTURIER], "TEST_EVENT", "Test", "1")

    # 1. audit_logs UPDATE & DELETE must be blocked by SQL trigger
    with pytest.raises(DatabaseError):
        with transaction.atomic():
            with connection.cursor() as cur:
                cur.execute("DELETE FROM audit_logs WHERE id = %s", [log.id])

    with pytest.raises(DatabaseError):
        with transaction.atomic():
            with connection.cursor() as cur:
                cur.execute("UPDATE audit_logs SET action = 'TAMPERED' WHERE id = %s", [log.id])

    # 2. Validated invoice UPDATE & DELETE must be blocked by SQL trigger
    inv = create_invoice(catalog["c_std"].id, [{"product_id": catalog["p1"].id, "quantity": Decimal("2")}], users[RoleCode.FACTURIER])
    pay_invoice(inv.id, PaymentMethod.CASH, Decimal("10000.00"), users[RoleCode.CAISSIER])

    with pytest.raises(DatabaseError):
        with transaction.atomic():
            with connection.cursor() as cur:
                cur.execute("UPDATE invoices SET total_amount = 1.00 WHERE id = %s", [str(inv.id)])

    with pytest.raises(DatabaseError):
        with transaction.atomic():
            with connection.cursor() as cur:
                cur.execute("DELETE FROM invoices WHERE id = %s", [str(inv.id)])


@pytest.mark.django_db(transaction=True)
def test_pg_app_service_user_privileges_block_delete_and_ddl(users, catalog):
    assert connection.vendor == "postgresql"
    call_command("setup_pg_roles")
    db_name = connection.settings_dict["NAME"]

    # Connect as app_service_user directly to test PostgreSQL Level 2 security
    with psycopg.connect(
        dbname=db_name,
        user="app_service_user",
        password="app_service_dev_pass",
        host="localhost",
        port=5432,
        autocommit=True,
    ) as conn:
        with conn.cursor() as cur:
            # SELECT works
            cur.execute("SELECT COUNT(*) FROM invoices")
            assert cur.fetchone()[0] >= 0

            # DELETE on invoices MUST fail with InsufficientPrivilege
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                cur.execute("DELETE FROM invoices")

            # DELETE on audit_logs MUST fail
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                cur.execute("DELETE FROM audit_logs")

            # DDL (CREATE TABLE) MUST fail
            with pytest.raises(psycopg.errors.InsufficientPrivilege):
                cur.execute("CREATE TABLE hacker_table (id int)")


@pytest.mark.django_db
def test_chef_direct_override_requires_password_and_logs_audit(users, catalog):
    inv = create_invoice(catalog["c_std"].id, [{"product_id": catalog["p1"].id, "quantity": Decimal("5")}], users[RoleCode.FACTURIER])
    pay_invoice(inv.id, PaymentMethod.CASH, Decimal("25000.00"), users[RoleCode.CAISSIER])
    catalog["p1"].refresh_from_db()
    assert catalog["p1"].stock_qty == Decimal("45.000")

    # Wrong password blocked
    with pytest.raises(BusinessRuleError):
        execute_direct_override(
            actor=users[RoleCode.CHEF_ENTREPRISE],
            confirm_password="WrongPassword",
            target_type="Invoice",
            target_id=str(inv.id),
            operation="CREDIT_NOTE_CANCEL",
            reason="Retour complet client après contrôle qualité",
        )

    # Admin blocked
    with pytest.raises(BusinessRuleError):
        execute_direct_override(
            actor=users[RoleCode.ADMIN],
            confirm_password=users[RoleCode.ADMIN]._plain_password,
            target_type="Invoice",
            target_id=str(inv.id),
            operation="CREDIT_NOTE_CANCEL",
            reason="Tentative admin non autorisée",
        )

    # Valid Chef override succeeds via SET LOCAL app.privileged = 'CHEF_ENTREPRISE', restocks, and writes AuditLog
    res = execute_direct_override(
        actor=users[RoleCode.CHEF_ENTREPRISE],
        confirm_password=users[RoleCode.CHEF_ENTREPRISE]._plain_password,
        target_type="Invoice",
        target_id=str(inv.id),
        operation="CREDIT_NOTE_CANCEL",
        reason="Retour complet client autorisé par la Direction",
        payload={"restock": True},
    )
    assert res["new_status"] == InvoiceStatus.CANCELLED
    inv.refresh_from_db()
    assert inv.status == InvoiceStatus.CANCELLED
    catalog["p1"].refresh_from_db()
    assert catalog["p1"].stock_qty == Decimal("50.000")
    assert AuditLog.objects.filter(action="CHEF_DIRECT_OVERRIDE_INVOICE_AVOIR", entity_id=str(inv.id)).exists()
