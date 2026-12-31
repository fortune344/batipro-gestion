from datetime import date
from decimal import Decimal
import pytest
from django.db import IntegrityError
from django.utils import timezone
from gestion.models import Delivery, DeliveryStatus, PaymentMethod, RoleCode
from gestion.services.cashier import pay_invoice
from gestion.services.dashboard import get_direction_dashboard_data
from gestion.services.invoicing import create_invoice
from gestion.services.transport import calculate_commission, get_partner_balance_due, record_partner_settlement, update_delivery_status


def test_commission_decimal_round_half_up():
    pc, cn = calculate_commission(Decimal("25000.00"), Decimal("0.7000"))
    assert pc == Decimal("17500.00")
    assert cn == Decimal("7500.00")
    assert pc + cn == Decimal("25000.00")

    # Half-up rounding test: 100.05 * 0.5 = 50.025 -> 50.03 partner, 50.02 company
    pc2, cn2 = calculate_commission(Decimal("100.05"), Decimal("0.5000"))
    assert pc2 == Decimal("50.03")
    assert cn2 == Decimal("50.02")
    assert pc2 + cn2 == Decimal("100.05")


@pytest.mark.django_db
def test_delivery_lifecycle_settlement_and_isolated_revenue(users, catalog):
    today = timezone.localdate()
    inv = create_invoice(
        catalog["c_std"].id,
        [{"product_id": catalog["p1"].id, "quantity": Decimal("10")}],  # 50,000 goods
        users[RoleCode.FACTURIER],
        delivery_data={
            "enabled": True,
            "partner_id": catalog["partner"].id,
            "delivery_address": "Chantier Agoè",
            "site_contact": "+228 90 99 88 77",
            "scheduled_date": today,
            "fee": Decimal("25000.00"),
        },
    )
    assert inv.total_amount == Decimal("75000.00")
    # Before payment, partner balance due is 0
    assert get_partner_balance_due(catalog["partner"]) == Decimal("0.00")

    pay_invoice(inv.id, PaymentMethod.CASH, Decimal("75000.00"), users[RoleCode.CAISSIER])
    # After payment, partner is owed 17,500; company own CA is 50,000 + 7,500 = 57,500 (NOT 75,000!)
    assert get_partner_balance_due(catalog["partner"]) == Decimal("17500.00")
    dash = get_direction_dashboard_data()
    assert dash["ca_day"] == Decimal("57500.00")

    # Rate change later does NOT affect snapshot
    catalog["partner"].default_commission_rate = Decimal("0.6000")
    catalog["partner"].save(update_fields=["default_commission_rate"])
    d = Delivery.objects.get(invoice=inv)
    assert d.partner_rate_snapshot == Decimal("0.7000")

    # Status progression
    d = update_delivery_status(d.id, DeliveryStatus.IN_TRANSIT, users[RoleCode.FACTURIER])
    assert d.status == DeliveryStatus.IN_TRANSIT
    d = update_delivery_status(d.id, DeliveryStatus.DELIVERED, users[RoleCode.ADMIN])
    assert d.status == DeliveryStatus.DELIVERED and d.delivered_at is not None

    # Partner settlement zeroes out balance due
    st = record_partner_settlement(catalog["partner"].id, today, today, "BANK_TRANSFER", "REV-01", users[RoleCode.ADMIN])
    assert st.total_amount_paid == Decimal("17500.00")
    assert get_partner_balance_due(catalog["partner"]) == Decimal("0.00")
