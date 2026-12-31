import io
from decimal import Decimal
import pytest
from django.utils import timezone
from openpyxl import load_workbook
from gestion.models import Delivery, PaymentMethod, RoleCode
from gestion.services.cashier import close_cash_session, open_cash_session, pay_invoice
from gestion.services.invoicing import create_invoice
from gestion.services.pdfs import (
    build_cash_closing_pdf,
    build_customer_statement_pdf,
    build_delivery_note_pdf,
    build_invoice_pdf,
    build_receipt_and_exit_slip_pdf,
    build_transport_commissions_pdf,
    export_commissions_xlsx,
)


@pytest.mark.django_db
def test_all_6_pdfs_and_excel_export(users, catalog):
    today = timezone.localdate()
    sess = open_cash_session(users[RoleCode.CAISSIER], Decimal("50000.00"))
    inv = create_invoice(
        catalog["c_gros"].id,
        [{"product_id": catalog["p1"].id, "quantity": Decimal("10")}],
        users[RoleCode.FACTURIER],
        delivery_data={
            "enabled": True,
            "partner_id": catalog["partner"].id,
            "delivery_address": "Boulevard circulaire, Lomé",
            "site_contact": "+228 90 12 34 56",
            "scheduled_date": today,
            "fee": Decimal("25000.00"),
        },
    )
    inv, pay = pay_invoice(inv.id, PaymentMethod.CASH, Decimal("50000.00"), users[RoleCode.CAISSIER], allow_credit=True)
    sess = close_cash_session(sess.id, Decimal("100000.00"), users[RoleCode.CAISSIER])
    delivery = Delivery.objects.get(invoice=inv)

    for pdf_bytes in [
        build_invoice_pdf(inv, "A4"),
        build_invoice_pdf(inv, "A5"),
        build_receipt_and_exit_slip_pdf(inv, pay),
        build_delivery_note_pdf(delivery),
        build_customer_statement_pdf(catalog["c_gros"]),
        build_cash_closing_pdf(sess),
        build_transport_commissions_pdf(catalog["partner"], [delivery], today, today),
    ]:
        assert pdf_bytes.startswith(b"%PDF-")
        assert len(pdf_bytes) > 1500

    xlsx_bytes = export_commissions_xlsx(catalog["partner"], [delivery], today, today)
    wb = load_workbook(io.BytesIO(xlsx_bytes))
    ws = wb.active
    assert ws.title == "Commissions Transport"
    assert ws.max_row >= 6
