from decimal import Decimal
import pytest
from gestion.models import RoleCode, StockMovementType
from gestion.services.exceptions import BusinessRuleError, InsufficientStockError
from gestion.services.inventory import record_inventory_adjustment, record_supplier_entry


@pytest.mark.django_db
def test_supplier_entry_and_rearm_alert(users, catalog):
    p = catalog["p1"]
    p.stock_qty = Decimal("5.000")
    p.alert_armed = False
    p.save(update_fields=["stock_qty", "alert_armed"])

    mv = record_supplier_entry(p.id, Decimal("20.000"), "CIMTOGO", "BL-2027-44", users[RoleCode.GESTIONNAIRE_STOCK])
    assert mv.type == StockMovementType.IN_SUPPLIER
    p.refresh_from_db()
    assert p.stock_qty == Decimal("25.000")
    assert p.alert_armed is True


@pytest.mark.django_db
def test_inventory_adjustment_requires_reason_and_blocks_negative(users, catalog):
    p = catalog["p1"]
    with pytest.raises(BusinessRuleError):
        record_inventory_adjustment(p.id, Decimal("45.000"), "abc", users[RoleCode.GESTIONNAIRE_STOCK])
    with pytest.raises(InsufficientStockError):
        record_inventory_adjustment(p.id, Decimal("-1.000"), "Erreur saisie", users[RoleCode.GESTIONNAIRE_STOCK])

    mv = record_inventory_adjustment(p.id, Decimal("47.000"), "3 sacs endommagés au déchargement", users[RoleCode.GESTIONNAIRE_STOCK])
    assert mv.qty_delta == Decimal("-3.000")
    p.refresh_from_db()
    assert p.stock_qty == Decimal("47.000")
