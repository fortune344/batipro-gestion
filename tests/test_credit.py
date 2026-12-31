from decimal import Decimal
import pytest
from rest_framework.test import APIClient
from gestion.models import InvoiceStatus, PaymentMethod, RoleCode
from gestion.services.cashier import pay_invoice, settle_customer_credit
from gestion.services.exceptions import CreditLimitExceededError
from gestion.services.invoicing import create_invoice


@pytest.mark.django_db
def test_standard_customer_cannot_buy_on_credit(users, catalog):
    inv = create_invoice(catalog["c_std"].id, [{"product_id": catalog["p1"].id, "quantity": Decimal("4")}], users[RoleCode.FACTURIER])
    with pytest.raises(CreditLimitExceededError):
        pay_invoice(inv.id, PaymentMethod.CASH, Decimal("5000.00"), users[RoleCode.CAISSIER], allow_credit=True)


@pytest.mark.django_db
def test_gros_client_credit_limit_enforcement_and_api_422(users, catalog):
    # Limit is 500,000 FCFA. Set current_balance to 450,000 FCFA
    gros = catalog["c_gros"]
    gros.current_balance = Decimal("450000.00")
    gros.save(update_fields=["current_balance"])

    # Create invoice of 100,000 FCFA (20 bags x 5000)
    inv = create_invoice(gros.id, [{"product_id": catalog["p1"].id, "quantity": Decimal("20")}], users[RoleCode.FACTURIER])

    # Paying 20,000 leaves 80,000 -> 450k + 80k = 530k > 500k -> MUST ROLLBACK with HTTP 422 CREDIT_LIMIT_EXCEEDED
    client = APIClient()
    client.force_authenticate(user=users[RoleCode.CAISSIER])
    resp = client.post(
        f"/api/v1/invoices/{inv.id}/pay",
        {"method": "CASH", "amount_paid": "20000.00", "allow_credit": True},
        format="json",
    )
    assert resp.status_code == 422
    assert resp.json()["code"] == "CREDIT_LIMIT_EXCEEDED"
    inv.refresh_from_db()
    catalog["p1"].refresh_from_db()
    assert inv.status == InvoiceStatus.PENDING
    assert catalog["p1"].stock_qty == Decimal("50.000")

    # Paying 50,000 leaves 50,000 -> 450k + 50k = 500k <= 500k -> ALLOWED!
    inv, _ = pay_invoice(inv.id, PaymentMethod.CASH, Decimal("50000.00"), users[RoleCode.CAISSIER], allow_credit=True)
    assert inv.status == InvoiceStatus.PARTIAL
    assert inv.balance_due == Decimal("50000.00")
    gros.refresh_from_db()
    assert gros.current_balance == Decimal("500000.00")

    # Partial settlement 20k then 30k -> Soldée (après crédit)
    inv, _ = settle_customer_credit(gros.id, inv.id, PaymentMethod.CASH, Decimal("20000.00"), users[RoleCode.CAISSIER])
    assert inv.status == InvoiceStatus.PARTIAL
    assert inv.balance_due == Decimal("30000.00")
    inv, _ = settle_customer_credit(gros.id, inv.id, PaymentMethod.CASH, Decimal("30000.00"), users[RoleCode.CAISSIER])
    assert inv.status == InvoiceStatus.PAID
    assert inv.is_credit_settled is True
    assert inv.display_status == "Soldée (après crédit)"
    gros.refresh_from_db()
    assert gros.current_balance == Decimal("450000.00")
