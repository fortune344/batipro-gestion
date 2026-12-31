from decimal import Decimal
import pytest
from gestion.models import BankStatus, InvoiceStatus, PaymentMethod, RoleCode, StockMovement
from gestion.services.cashier import close_cash_session, confirm_bank_transfer, open_cash_session, pay_invoice
from gestion.services.exceptions import BusinessRuleError, InsufficientStockError, InvalidStateError
from gestion.services.invoicing import cancel_invoice, create_invoice


@pytest.mark.django_db
def test_invoice_numbering_sequential_and_stock_not_decremented(users, catalog):
    inv1 = create_invoice(catalog["c_std"].id, [{"product_id": catalog["p1"].id, "quantity": Decimal("5")}], users[RoleCode.FACTURIER])
    inv2 = create_invoice(catalog["c_std"].id, [{"product_id": catalog["p1"].id, "quantity": Decimal("3")}], users[RoleCode.FACTURIER])
    assert inv1.status == InvoiceStatus.PENDING
    assert inv1.invoice_number.endswith("-00001")
    assert inv2.invoice_number.endswith("-00002")
    assert inv1.total_amount == Decimal("25000.00")
    catalog["p1"].refresh_from_db()
    assert catalog["p1"].stock_qty == Decimal("50.000")


@pytest.mark.django_db
def test_invoice_rejects_quantity_above_stock(users, catalog):
    with pytest.raises(InsufficientStockError):
        create_invoice(catalog["c_std"].id, [{"product_id": catalog["p1"].id, "quantity": Decimal("51")}], users[RoleCode.FACTURIER])


@pytest.mark.django_db
def test_payment_cash_mobile_bank_and_cash_session_closing(users, catalog):
    caissier = users[RoleCode.CAISSIER]
    sess = open_cash_session(caissier, Decimal("50000.00"))

    # 1. CASH with change calculation
    inv_cash = create_invoice(catalog["c_std"].id, [{"product_id": catalog["p1"].id, "quantity": Decimal("2")}], users[RoleCode.FACTURIER])
    inv_cash, pay_cash = pay_invoice(inv_cash.id, PaymentMethod.CASH, Decimal("10000.00"), caissier, cash_tendered=Decimal("15000.00"))
    assert inv_cash.status == InvoiceStatus.PAID
    assert pay_cash.change_given == Decimal("5000.00")
    catalog["p1"].refresh_from_db()
    assert catalog["p1"].stock_qty == Decimal("48.000")
    assert StockMovement.objects.filter(reference_id=inv_cash.invoice_number).count() == 1

    # 2. MOBILE_MONEY requires operator + transaction_ref
    inv_mm = create_invoice(catalog["c_std"].id, [{"product_id": catalog["p1"].id, "quantity": Decimal("1")}], users[RoleCode.FACTURIER])
    with pytest.raises(BusinessRuleError):
        pay_invoice(inv_mm.id, PaymentMethod.MOBILE_MONEY, Decimal("5000.00"), caissier, operator_name="", transaction_ref="")
    inv_mm, pay_mm = pay_invoice(inv_mm.id, PaymentMethod.MOBILE_MONEY, Decimal("5000.00"), caissier, operator_name="TMoney", transaction_ref="TM-999")
    assert inv_mm.status == InvoiceStatus.PAID
    assert pay_mm.operator_name == "TMoney"

    # 3. BANK_TRANSFER starts PENDING then CONFIRMED
    inv_bk = create_invoice(catalog["c_std"].id, [{"product_id": catalog["p1"].id, "quantity": Decimal("1")}], users[RoleCode.FACTURIER])
    inv_bk, pay_bk = pay_invoice(inv_bk.id, PaymentMethod.BANK_TRANSFER, Decimal("5000.00"), caissier, transaction_ref="VIR-ECO-01")
    assert pay_bk.bank_status == BankStatus.PENDING
    pay_bk = confirm_bank_transfer(pay_bk.id, caissier)
    assert pay_bk.bank_status == BankStatus.CONFIRMED

    # 4. Close cash session: opening 50000 + cash 10000 = 60000 expected; counted 59500 -> variance -500
    closed = close_cash_session(sess.id, Decimal("59500.00"), caissier, notes="Écart pièce 500")
    assert closed.expected_cash == Decimal("60000.00")
    assert closed.variance == Decimal("-500.00")


@pytest.mark.django_db
def test_cancel_pending_invoice_and_block_cancel_paid(users, catalog):
    inv = create_invoice(catalog["c_std"].id, [{"product_id": catalog["p1"].id, "quantity": Decimal("2")}], users[RoleCode.FACTURIER])
    cancelled = cancel_invoice(inv.id, "Client a changé d'avis", users[RoleCode.FACTURIER])
    assert cancelled.status == InvoiceStatus.CANCELLED

    inv2 = create_invoice(catalog["c_std"].id, [{"product_id": catalog["p1"].id, "quantity": Decimal("2")}], users[RoleCode.FACTURIER])
    pay_invoice(inv2.id, PaymentMethod.CASH, Decimal("10000.00"), users[RoleCode.CAISSIER])
    with pytest.raises(InvalidStateError):
        cancel_invoice(inv2.id, "Tentative annulation après paiement", users[RoleCode.ADMIN])
