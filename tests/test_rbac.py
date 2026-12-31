import pytest
from django.test import Client
from rest_framework.test import APIClient
from gestion.models import RoleCode


@pytest.mark.django_db
@pytest.mark.parametrize("role,url,expected", [
    # Dashboard: ADMIN & CHEF only
    (RoleCode.FACTURIER, "/dashboard/", 403),
    (RoleCode.CAISSIER, "/dashboard/", 403),
    (RoleCode.GESTIONNAIRE_STOCK, "/dashboard/", 403),
    (RoleCode.ADMIN, "/dashboard/", 200),
    (RoleCode.CHEF_ENTREPRISE, "/dashboard/", 200),
    # Facturation: FACTURIER, ADMIN, CHEF
    (RoleCode.FACTURIER, "/facturation/", 200),
    (RoleCode.CAISSIER, "/facturation/", 403),
    (RoleCode.GESTIONNAIRE_STOCK, "/facturation/", 403),
    (RoleCode.ADMIN, "/facturation/", 200),
    (RoleCode.CHEF_ENTREPRISE, "/facturation/", 200),
    # Caisse: CAISSIER, ADMIN (read), CHEF
    (RoleCode.FACTURIER, "/caisse/", 403),
    (RoleCode.CAISSIER, "/caisse/", 200),
    (RoleCode.GESTIONNAIRE_STOCK, "/caisse/", 403),
    (RoleCode.ADMIN, "/caisse/", 200),
    (RoleCode.CHEF_ENTREPRISE, "/caisse/", 200),
    # Audit & Direct Override: CHEF_ENTREPRISE EXCLUSIVE (ADMIN MUST GET 403!)
    (RoleCode.FACTURIER, "/audit/", 403),
    (RoleCode.CAISSIER, "/audit/", 403),
    (RoleCode.GESTIONNAIRE_STOCK, "/audit/", 403),
    (RoleCode.ADMIN, "/audit/", 403),
    (RoleCode.CHEF_ENTREPRISE, "/audit/", 200),
    (RoleCode.ADMIN, "/system/override/", 403),
    (RoleCode.CHEF_ENTREPRISE, "/system/override/", 200),
    # Parametres: ADMIN & CHEF
    (RoleCode.FACTURIER, "/parametres/", 403),
    (RoleCode.CAISSIER, "/parametres/", 403),
    (RoleCode.GESTIONNAIRE_STOCK, "/parametres/", 403),
    (RoleCode.ADMIN, "/parametres/", 200),
    (RoleCode.CHEF_ENTREPRISE, "/parametres/", 200),
])
def test_web_rbac_matrix(users, role, url, expected):
    c = Client()
    c.force_login(users[role])
    resp = c.get(url)
    assert resp.status_code == expected


@pytest.mark.django_db
def test_api_rbac_strict_403(users, catalog):
    # ADMIN forbidden on audit-logs, direct-override, and caisse pay
    admin_api = APIClient()
    admin_api.force_authenticate(user=users[RoleCode.ADMIN])
    assert admin_api.get("/api/v1/audit-logs").status_code == 403
    assert admin_api.post("/api/v1/system/direct-override", {}, format="json").status_code == 403
    assert admin_api.post("/api/v1/cash-sessions/open", {"opening_float": "1000"}, format="json").status_code == 403

    # CAISSIER forbidden on creating invoices, stock entries, reports, audit
    caiss_api = APIClient()
    caiss_api.force_authenticate(user=users[RoleCode.CAISSIER])
    assert caiss_api.post("/api/v1/invoices", {}, format="json").status_code == 403
    assert caiss_api.post("/api/v1/stocks/entries", {}, format="json").status_code == 403
    assert caiss_api.get("/api/v1/reports/dashboard").status_code == 403
    assert caiss_api.get("/api/v1/audit-logs").status_code == 403

    # FACTURIER forbidden on caisse, stock entries, reports, audit
    fact_api = APIClient()
    fact_api.force_authenticate(user=users[RoleCode.FACTURIER])
    assert fact_api.post("/api/v1/cash-sessions/open", {"opening_float": "1000"}, format="json").status_code == 403
    assert fact_api.post("/api/v1/stocks/entries", {}, format="json").status_code == 403
    assert fact_api.get("/api/v1/reports/dashboard").status_code == 403

    # CHEF allowed on audit-logs and reports
    chef_api = APIClient()
    chef_api.force_authenticate(user=users[RoleCode.CHEF_ENTREPRISE])
    assert chef_api.get("/api/v1/audit-logs").status_code == 200
    assert chef_api.get("/api/v1/reports/dashboard").status_code == 200
