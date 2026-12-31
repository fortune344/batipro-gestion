from decimal import Decimal
import pytest
from django.core.management import call_command
from gestion.models import (
    Category,
    CompanySettings,
    Customer,
    CustomerType,
    DeliveryPartner,
    Product,
    Role,
    RoleCode,
    User,
)


@pytest.fixture
def roles(db):
    res = {}
    for code, label in RoleCode.choices:
        r, _ = Role.objects.get_or_create(code=code, defaults={"label": label})
        res[code] = r
    return res


@pytest.fixture
def users(db, roles):
    CompanySettings.get_solo()
    specs = [
        (RoleCode.CHEF_ENTREPRISE, "chef_t", "Chef Test", "chef.test@batipro.tg", "ChefPass#2027!"),
        (RoleCode.ADMIN, "admin_t", "Admin Test", "admin.test@batipro.tg", "AdminPass#2027!"),
        (RoleCode.FACTURIER, "fact_t", "Facturier Test", "fact.test@batipro.tg", "FactPass#2027!"),
        (RoleCode.CAISSIER, "caiss_t", "Caissier Test", "caiss.test@batipro.tg", "CaissPass#2027!"),
        (RoleCode.GESTIONNAIRE_STOCK, "stock_t", "Stock Test", "stock.test@batipro.tg", "StockPass#2027!"),
    ]
    out = {}
    for code, uname, fname, email, pwd in specs:
        u = User.objects.create_user(username=uname, full_name=fname, email=email, role=roles[code], password=pwd)
        u._plain_password = pwd
        out[code] = u
    return out


@pytest.fixture
def catalog(db):
    cat = Category.objects.create(name="Ciments Test")
    p1 = Product.objects.create(
        sku="CIM-T1",
        name="Ciment 42.5 Sac 50kg",
        category=cat,
        unit="Sac",
        unit_price=Decimal("5000.00"),
        stock_qty=Decimal("50.000"),
        alert_threshold=Decimal("10.000"),
    )
    p2 = Product.objects.create(
        sku="FER-T2",
        name="Fer HA12 Barre 12m",
        category=cat,
        unit="Barre",
        unit_price=Decimal("7500.00"),
        stock_qty=Decimal("20.000"),
        alert_threshold=Decimal("5.000"),
    )
    partner = DeliveryPartner.objects.create(
        name="Partenaire Express",
        contact_phone="+228 90 00 11 22",
        default_commission_rate=Decimal("0.7000"),
    )
    c_std = Customer.objects.create(
        type=CustomerType.STANDARD,
        full_name="Client Standard Test",
        phone="+228 90 11 11 11",
    )
    c_gros = Customer.objects.create(
        type=CustomerType.GROS_CLIENT,
        full_name="Gros Client BTP SA",
        phone="+228 22 22 22 22",
        credit_allowed=True,
        credit_limit=Decimal("500000.00"),
        current_balance=Decimal("0.00"),
    )
    return {"cat": cat, "p1": p1, "p2": p2, "partner": partner, "c_std": c_std, "c_gros": c_gros}
