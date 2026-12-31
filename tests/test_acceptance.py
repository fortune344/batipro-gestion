"""
Les 5 scénarios officiels de recette client (CDCF §8) :
(1) Cycle complet Facturation -> Caisse -> Décrémentation stock
(2) Blocage automatique d'une vente à crédit dépassant le plafond
(3) Réception effective d'un e-mail d'alerte au Chef et au Gestionnaire de stock uniquement
(4) Calcul exact de la commission partenaire transport sur une facture livrée
(5) Vérification du blocage de toute modification directe BDD par l'Administrateur
"""
from decimal import Decimal
import pytest
from django.core import mail
from django.db import DatabaseError, connection, transaction
from django.utils import timezone
from rest_framework.test import APIClient
from gestion.models import Delivery, InvoiceStatus, PaymentMethod, RoleCode
from gestion.services.cashier import pay_invoice
from gestion.services.exceptions import CreditLimitExceededError
from gestion.services.invoicing import create_invoice


@pytest.mark.django_db(transaction=True)
def test_cdcf_section_8_all_5_acceptance_scenarios(users, catalog, settings):
    settings.EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    mail.outbox.clear()
    today = timezone.localdate()

    # SCÉNARIO 1 + 3 + 4 : Facturation avec livraison (25 000 FCFA, taux 70%)
    # Stock p2 = 20, seuil = 5. Vente de 16 -> stock tombe à 4 (<= 5) -> déclenche alerte e-mail!
    inv = create_invoice(
        catalog["c_std"].id,
        [{"product_id": catalog["p2"].id, "quantity": Decimal("16")}],  # 16 * 7500 = 120 000
        users[RoleCode.FACTURIER],
        delivery_data={
            "enabled": True,
            "partner_id": catalog["partner"].id,
            "delivery_address": "Chantier Tokoin",
            "site_contact": "+228 90 44 55 66",
            "scheduled_date": today,
            "fee": Decimal("25000.00"),
        },
    )
    assert inv.status == InvoiceStatus.PENDING
    assert inv.total_amount == Decimal("145000.00")
    catalog["p2"].refresh_from_db()
    assert catalog["p2"].stock_qty == Decimal("20.000")  # Pas encore décrémenté

    # Validation en caisse
    inv, _ = pay_invoice(inv.id, PaymentMethod.CASH, Decimal("145000.00"), users[RoleCode.CAISSIER])
    assert inv.status == InvoiceStatus.PAID
    catalog["p2"].refresh_from_db()
    assert catalog["p2"].stock_qty == Decimal("4.000")  # Décrémenté immédiatement

    # SCÉNARIO 3 : Alerte e-mail reçue UNIQUEMENT par Chef et Gestionnaire de stock
    assert len(mail.outbox) == 2
    recipients = {m.to[0] for m in mail.outbox}
    assert recipients == {users[RoleCode.CHEF_ENTREPRISE].email, users[RoleCode.GESTIONNAIRE_STOCK].email}

    # SCÉNARIO 4 : Commission partenaire exacte (70% de 25 000 = 17 500 / net = 7 500)
    d = Delivery.objects.get(invoice=inv)
    assert d.partner_commission_amount == Decimal("17500.00")
    assert d.company_net_amount == Decimal("7500.00")

    # SCÉNARIO 2 : Blocage automatique crédit dépassant plafond
    gros = catalog["c_gros"]
    gros.credit_limit = Decimal("50000.00")
    gros.save(update_fields=["credit_limit"])
    inv_cr = create_invoice(gros.id, [{"product_id": catalog["p1"].id, "quantity": Decimal("12")}], users[RoleCode.FACTURIER])  # 60 000
    with pytest.raises(CreditLimitExceededError):
        pay_invoice(inv_cr.id, "CREDIT", Decimal("0.00"), users[RoleCode.CAISSIER], allow_credit=True)

    # SCÉNARIO 5 : Blocage modification directe BDD par l'Administrateur (API 403 + Trigger SQL)
    admin_api = APIClient()
    admin_api.force_authenticate(user=users[RoleCode.ADMIN])
    assert admin_api.post("/api/v1/system/direct-override", {}, format="json").status_code == 403
    assert admin_api.get("/api/v1/audit-logs").status_code == 403
    with pytest.raises(DatabaseError):
        with transaction.atomic():
            with connection.cursor() as cur:
                cur.execute("DELETE FROM invoices WHERE id = %s", [str(inv.id)])
