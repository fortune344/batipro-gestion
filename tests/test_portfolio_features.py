from decimal import Decimal
import pytest
from django.urls import reverse
from gestion.models import RoleCode
from gestion.services.invoicing import create_invoice
from gestion.services.cashier import open_cash_session


@pytest.mark.django_db
def test_pos_accepts_formatted_spaced_amounts_and_renders_receipt_celebration(client, users, catalog):
    cashier = users[RoleCode.CAISSIER]
    facturier = users[RoleCode.FACTURIER]
    inv = create_invoice(
        customer_id=catalog["c_std"].id,
        items_data=[{"product_id": catalog["p1"].id, "quantity": Decimal("10")}],
        actor=facturier,
    )
    open_cash_session(cashier=cashier, opening_float=Decimal("10000"))

    client.force_login(cashier)
    url = reverse("caisse_invoice_detail", kwargs={"pk": inv.id})
    resp = client.post(
        url,
        {
            "method": "CASH",
            "amount_paid": "50\u202f000",
            "cash_tendered": "60 000",
        },
        follow=True,
    )
    assert resp.status_code == 200
    assert "just_paid=1" in resp.request["QUERY_STRING"]
    inv.refresh_from_db()
    assert inv.status == "PAID"
    pay = inv.payments.first()
    assert pay is not None
    assert pay.amount == Decimal("50000.00")
    assert pay.cash_tendered == Decimal("60000.00")
    assert pay.change_given == Decimal("10000.00")
    html = resp.content.decode("utf-8")
    assert "Encaissement confirmé" in html
    assert "Imprimer le reçu" in html
    assert "Facture suivante" in html


@pytest.mark.django_db
def test_global_search_rbac_strictly_enforced(client, users, catalog):
    facturier = users[RoleCode.FACTURIER]
    inv = create_invoice(
        customer_id=catalog["c_gros"].id,
        items_data=[{"product_id": catalog["p1"].id, "quantity": Decimal("2")}],
        actor=facturier,
    )
    url = reverse("global_search")

    # Unauthenticated -> redirect to login
    r_anon = client.get(url)
    assert r_anon.status_code == 302

    # GESTIONNAIRE_STOCK: products + /stocks/ nav only; zero clients, zero invoices, zero dashboard/audit
    client.force_login(users[RoleCode.GESTIONNAIRE_STOCK])
    r_stock = client.get(url, {"q": ""})
    assert r_stock.status_code == 200
    d_stock = r_stock.json()
    assert d_stock["clients"] == []
    assert d_stock["invoices"] == []
    assert len(d_stock["products"]) >= 1
    assert all(n["url"] == "/stocks/" for n in d_stock["nav"])

    # FACTURIER: sees invoices, clients, products, but never /caisse/ or /audit/ or /dashboard/
    client.force_login(facturier)
    r_fact = client.get(url, {"q": inv.invoice_number})
    assert r_fact.status_code == 200
    d_fact = r_fact.json()
    assert any(i["title"] == inv.invoice_number for i in d_fact["invoices"])
    assert all("/caisse/" not in i["url"] for i in d_fact["invoices"])
    r_fact_all = client.get(url)
    nav_urls = {n["url"] for n in r_fact_all.json()["nav"]}
    assert "/audit/" not in nav_urls
    assert "/caisse/" not in nav_urls
    assert "/dashboard/" not in nav_urls

    # CHEF_ENTREPRISE: full access
    client.force_login(users[RoleCode.CHEF_ENTREPRISE])
    r_chef = client.get(url, {"q": "Gros"})
    assert r_chef.status_code == 200
    d_chef = r_chef.json()
    assert any("Gros Client" in c["title"] for c in d_chef["clients"])


@pytest.mark.django_db
def test_pwa_manifest_service_worker_and_offline(client):
    rm = client.get(reverse("pwa_manifest"))
    assert rm.status_code == 200
    assert "application/manifest+json" in rm["Content-Type"]
    m = rm.json()
    assert m["theme_color"] == "#16233E"
    assert m["display"] == "standalone"
    assert len(m["icons"]) >= 3

    rsw = client.get(reverse("pwa_sw"))
    assert rsw.status_code == 200
    assert "javascript" in rsw["Content-Type"]
    assert "req.method !== 'GET'" in rsw.content.decode("utf-8")

    roff = client.get(reverse("offline"))
    assert roff.status_code == 200
    assert "Vous êtes hors ligne" in roff.content.decode("utf-8")
