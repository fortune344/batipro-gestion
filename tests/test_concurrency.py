from concurrent.futures import ThreadPoolExecutor
from decimal import Decimal
import pytest
from django.db import connections
from gestion.models import InvoiceStatus, PaymentMethod, RoleCode
from gestion.services.cashier import pay_invoice
from gestion.services.exceptions import CreditLimitExceededError, InsufficientStockError
from gestion.services.invoicing import create_invoice


@pytest.mark.django_db(transaction=True)
def test_concurrent_cashier_payments_never_produce_negative_stock(users, catalog):
    # Set product stock to 10 bags; create 2 PENDING invoices of 8 bags each
    p = catalog["p1"]
    p.stock_qty = Decimal("10.000")
    p.save(update_fields=["stock_qty"])

    inv1 = create_invoice(catalog["c_std"].id, [{"product_id": p.id, "quantity": Decimal("8")}], users[RoleCode.FACTURIER])
    inv2 = create_invoice(catalog["c_std"].id, [{"product_id": p.id, "quantity": Decimal("8")}], users[RoleCode.FACTURIER])

    def _pay(inv_id):
        connections.close_all()
        try:
            pay_invoice(inv_id, PaymentMethod.CASH, Decimal("40000.00"), users[RoleCode.CAISSIER])
            return "OK"
        except InsufficientStockError:
            return "INSUFFICIENT_STOCK"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(_pay, [inv1.id, inv2.id]))

    assert sorted(results) == ["INSUFFICIENT_STOCK", "OK"]
    p.refresh_from_db()
    assert p.stock_qty == Decimal("2.000")  # Never negative!


@pytest.mark.django_db(transaction=True)
def test_concurrent_credit_sales_never_exceed_credit_limit(users, catalog):
    gros = catalog["c_gros"]
    gros.credit_limit = Decimal("100000.00")
    gros.current_balance = Decimal("0.00")
    gros.save(update_fields=["credit_limit", "current_balance"])

    # Two PENDING invoices of 70,000 FCFA each (14 bags x 5000) -> only ONE can pass!
    inv1 = create_invoice(gros.id, [{"product_id": catalog["p1"].id, "quantity": Decimal("14")}], users[RoleCode.FACTURIER])
    inv2 = create_invoice(gros.id, [{"product_id": catalog["p1"].id, "quantity": Decimal("14")}], users[RoleCode.FACTURIER])

    def _pay_credit(inv_id):
        connections.close_all()
        try:
            pay_invoice(inv_id, "CREDIT", Decimal("0.00"), users[RoleCode.CAISSIER], allow_credit=True)
            return "OK"
        except CreditLimitExceededError:
            return "CREDIT_LIMIT_EXCEEDED"
        finally:
            connections.close_all()

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(_pay_credit, [inv1.id, inv2.id]))

    assert sorted(results) == ["CREDIT_LIMIT_EXCEEDED", "OK"]
    gros.refresh_from_db()
    assert gros.current_balance == Decimal("70000.00")
    assert gros.current_balance <= gros.credit_limit
