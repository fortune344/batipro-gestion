import re
from decimal import Decimal
from zoneinfo import ZoneInfo
from django import template
from django.utils import timezone

register = template.Library()

LOME_TZ = ZoneInfo("Africa/Lome")

FRENCH_MONTHS_SHORT = {
    1: "janv.",
    2: "févr.",
    3: "mars",
    4: "avr.",
    5: "mai",
    6: "juin",
    7: "juil.",
    8: "août",
    9: "sept.",
    10: "oct.",
    11: "nov.",
    12: "déc.",
}

SHORT_STATUS_LABELS = {
    "PENDING": "En attente",
    "PAID": "Payée",
    "PARTIAL": "Crédit partiel",
    "CANCELLED": "Annulée",
}


@register.filter
def fcfa(value):
    try:
        val = Decimal(str(value or "0"))
        rounded = int(val.quantize(Decimal("1")))
        return f"{rounded:,} FCFA".replace(",", " ")
    except Exception:
        return "0 FCFA"


@register.filter
def qty(value):
    try:
        val = Decimal(str(value or "0"))
        if val == val.to_integral():
            return f"{int(val):,}".replace(",", " ")
        return f"{val.normalize():f}".replace(".", ",")
    except Exception:
        return "0"


@register.filter
def pct(value):
    try:
        val = Decimal(str(value or "0")) * Decimal("100")
        return f"{val.quantize(Decimal('0.1'))} %".replace(".", ",")
    except Exception:
        return "0 %"


@register.filter
def date_lome(value, fmt="full"):
    """Format a datetime in Africa/Lome (UTC+0) with clean French typography."""
    if not value:
        return "—"
    try:
        dt = timezone.localtime(value, LOME_TZ) if timezone.is_aware(value) else value
        m = FRENCH_MONTHS_SHORT.get(dt.month, "")
        if fmt == "short":
            return f"{dt.day} {m}, {dt.strftime('%H:%M')}"
        if fmt == "date":
            return f"{dt.day} {m} {dt.year}"
        if fmt == "time":
            return dt.strftime("%H:%M")
        return f"{dt.day} {m} {dt.year}, {dt.strftime('%H:%M')}"
    except Exception:
        return str(value)


@register.filter
def short_status(status_code):
    return SHORT_STATUS_LABELS.get(str(status_code or ""), str(status_code or ""))


@register.filter
def initials(full_name):
    parts = [p for p in str(full_name or "").strip().split() if p]
    if not parts:
        return "BP"
    if len(parts) == 1:
        return parts[0][:2].upper()
    return (parts[0][0] + parts[1][0]).upper()


@register.filter
def clean_name(full_name):
    """Strip trailing parenthetical role tags like 'Koffi Mensah (Direction)' -> 'Koffi Mensah'."""
    import re
    return re.sub(r"\s*\([^)]*\)\s*$", "", str(full_name or "")).strip()


@register.filter
def client_name(full_name):
    """Nom client sans qualificatif entre parenthèses en fin de nom (« Client Comptoir (Passage) » -> « Client Comptoir »)."""
    import re
    return re.sub(r"\s*\((?:passage|comptoir|standard)\)\s*$", "", str(full_name or ""), flags=re.I).strip()


@register.filter
def tight_name(value):
    """Évite qu'un suffixe court (SA, SARL) ou une parenthèse de conditionnement se retrouve seul en fin de ligne."""
    import re
    from django.utils.safestring import mark_safe
    from django.utils.html import escape
    text = escape(str(value or ""))
    text = re.sub(r"\(([^()]*)\)", lambda m: "(" + m.group(1).replace(" ", "&nbsp;") + ")", text)
    text = re.sub(r" (SA|SARL|SAS|SUARL)\s*$", r"&nbsp;\1", text)
    return mark_safe(text)


AUDIT_ACTION_LABELS = {
    "WEB_LOGIN_SUCCESS": "Connexion réussie",
    "WEB_LOGOUT": "Déconnexion",
    "API_LOGIN_SUCCESS": "Connexion depuis l'application mobile",
    "DEMO_DATA_SEEDED": "Chargement des données de démonstration",
    "COMPANY_SETTINGS_UPDATED": "Paramètres de l'entreprise modifiés",
    "CUSTOMER_CREATED": "Fiche client créée",
    "CUSTOMER_CREDIT_LIMIT_UPDATED": "Plafond de crédit modifié",
    "CUSTOMER_UPDATED": "Coordonnées du client modifiées",
    "PRODUCT_CREATED": "Article ajouté au catalogue",
    "PRODUCT_UPDATED": "Article du catalogue modifié",
    "USER_CREATED": "Compte utilisateur créé",
    "USER_STATUS_TOGGLED": "Compte utilisateur activé ou désactivé",
    "CHEF_DIRECT_OVERRIDE_INVOICE_AVOIR": "Annulation d'une facture validée (avoir)",
    "CHEF_DIRECT_OVERRIDE_CUSTOMER_BALANCE": "Régularisation d'un encours client",
    "DELIVERY_STATUS_UPDATED": "Statut de livraison modifié",
    "PARTNER_SETTLEMENT_RECORDED": "Reversement transporteur enregistré",
    "CASH_SESSION_OPENED": "Caisse ouverte",
    "CASH_SESSION_CLOSED": "Caisse clôturée",
    "INVOICE_VALIDATED_IN_CAISSE": "Facture encaissée en caisse",
    "CREDIT_SETTLEMENT_RECORDED": "Règlement crédit enregistré",
    "BANK_TRANSFER_CONFIRMED": "Virement bancaire confirmé",
    "STOCK_SUPPLIER_ENTRY": "Entrée fournisseur enregistrée",
    "STOCK_INVENTORY_ADJUSTMENT": "Régularisation d'inventaire",
    "INVOICE_CREATED": "Facture émise",
    "INVOICE_CANCELLED": "Facture annulée",
}

AUDIT_ROLE_LABELS = {
    "FACTURIER": "Facturier",
    "CAISSIER": "Caissier",
    "GESTIONNAIRE_STOCK": "Gestionnaire de stock",
    "ADMIN": "Administrateur",
    "CHEF_ENTREPRISE": "Chef d'entreprise",
    "SYSTEM": "Système",
}

AUDIT_ENTITY_LABELS = {
    "User": "Utilisateur",
    "Customer": "Client",
    "Product": "Article",
    "Invoice": "Facture",
    "Payment": "Règlement",
    "CashSession": "Session de caisse",
    "Delivery": "Livraison",
    "PartnerSettlement": "Reversement",
    "CompanySettings": "Entreprise",
    "StockMovement": "Mouvement de stock",
    "System": "Système",
}

AUDIT_KEY_LABELS = {
    # Toutes les clés actuellement écrites par les services et les vues
    "invoices": "Factures",
    "opening_float": "Fond de caisse",
    "expected_cash": "Espèces attendues",
    "counted_cash": "Espèces comptées",
    "variance": "Écart",
    "invoice_number": "Facture",
    "status": "Statut",
    "method": "Mode de paiement",
    "payment_method": "Mode de paiement",
    "paid_amount": "Réglé",
    "balance_due": "Reste dû",
    "customer_balance": "Crédit du client",
    "settlement_amount": "Montant réglé",
    "new_balance_due": "Nouveau reste dû",
    "bank_status": "État du virement",
    "transaction_ref": "Référence du paiement",
    "sku": "Référence article",
    "stock_qty": "Stock",
    "qty_added": "Quantité ajoutée",
    "supplier": "Fournisseur",
    "bl_ref": "Bon de livraison",
    "qty_delta": "Variation du stock",
    "reason": "Motif",
    "customer": "Client",
    "subtotal_goods": "Montant des articles",
    "delivery_fee": "Frais de livraison",
    "total_amount": "Total",
    "has_delivery": "Livraison",
    "restocked": "Remise en stock",
    "restock": "Remise en stock",
    "current_balance": "Crédit du client",
    "partner": "Transporteur",
    "total_amount_paid": "Total reversé",
    "deliveries_count": "Nombre de livraisons",
    "payment_ref": "Référence du paiement",
    "full_name": "Nom",
    "type": "Catégorie",
    "credit_limit": "Plafond de crédit",
    "company_name": "Entreprise",
    "cooldown": "Délai entre alertes",
    "alert_cooldown_hours": "Délai entre alertes",
    "unit_price": "Prix unitaire",
    "alert_threshold": "Seuil d'alerte",
    "is_active": "Compte ou fiche actif",
    "username": "Identifiant",
    "role": "Rôle",
    "phone": "Téléphone",
    "address": "Adresse",
    "manager_name": "Contact",
    "credit_allowed": "Crédit autorisé",
    # Champs historiques possibles
    "old_balance": "Ancien crédit",
    "new_balance": "Nouveau crédit",
    "amount": "Montant",
    "quantity": "Quantité",
    "name": "Nom", "category": "Catégorie", "unit": "Unité",
    "description": "Description", "email": "Courriel", "tagline": "Activité",
    "nif": "Numéro fiscal", "rccm": "Registre du commerce",
    "logo_url": "Logo", "pdf_footer": "Pied de page", "currency_symbol": "Monnaie",
    "id": "Référence", "created_at": "Créé le", "updated_at": "Modifié le",
    "id_document_ref": "Pièce d'identité", "product": "Article",
    "product_id": "Article", "customer_id": "Client", "invoice_id": "Facture",
    "user": "Utilisateur", "user_id": "Utilisateur", "invoice": "Facture",
    "qty_before": "Stock avant", "qty_after": "Stock après",
    "reference_id": "Référence", "supplier_name": "Fournisseur",
    "created_by": "Créé par", "is_credit_settled": "Crédit soldé",
    "cancel_reason": "Motif d'annulation", "cancelled_by": "Annulé par",
    "cancelled_at": "Annulé le", "validated_at": "Validé le",
    "product_name_snapshot": "Article", "product_sku_snapshot": "Référence article",
    "unit_snapshot": "Unité", "unit_price_snapshot": "Prix unitaire",
    "line_total": "Total de la ligne", "cashier": "Caissier",
    "opened_at": "Ouverte le", "closed_at": "Clôturée le", "notes": "Observations",
    "cash_session": "Caisse", "cash_tendered": "Montant remis",
    "change_given": "Monnaie rendue", "operator_name": "Opérateur",
    "paid_at": "Payé le", "contact_phone": "Téléphone du contact",
    "default_commission_rate": "Part du transporteur",
    "period_start": "Début de période", "period_end": "Fin de période",
    "recorded_by": "Enregistré par", "delivery_address": "Adresse de livraison",
    "site_contact": "Contact sur le chantier", "scheduled_date": "Date prévue",
    "fee_billed_to_client": "Frais de livraison", "partner_rate_snapshot": "Part du transporteur",
    "partner_commission_amount": "Montant du transporteur",
    "company_net_amount": "Gain sur la livraison", "settlement": "Reversement",
    "delivered_at": "Livrée le", "role_code": "Rôle", "user_role": "Rôle",
    "label": "Libellé", "code": "Code",
}

AUDIT_VALUE_LABELS = {
    "CASH": "Espèces",
    "MOBILE_MONEY": "Mobile Money",
    "BANK_TRANSFER": "Virement bancaire",
    "BANK_TRANSFER_PENDING": "Virement en attente",
    "BANK_TRANSFER_CONFIRMED": "Virement confirmé",
    "CREDIT": "Crédit",
    "CREDIT_SETTLEMENT": "Règlement de crédit",
    "PENDING": "En attente",
    "PARTIAL": "Crédit partiel",
    "PAID": "Payée",
    "CANCELLED": "Annulée",
    "CANCELED": "Annulée",
    "OPEN": "Ouverte",
    "CLOSED": "Clôturée",
    "CONFIRMED": "Confirmé",
    "IN_TRANSIT": "En cours",
    "DELIVERED": "Livrée",
    "STANDARD": "Client comptoir",
    "GROS_CLIENT": "Entreprise",
    "IN_SUPPLIER": "Entrée fournisseur",
    "OUT_SALE": "Sortie vente",
    "ADJUSTMENT": "Ajustement d'inventaire",
    "RETURN": "Retour",
    "SENT": "Envoyé",
    "FAILED": "Échec",
    "PROCESSING": "En cours",
    "DONE": "Terminé",
    "TRUE": "Oui",
    "FALSE": "Non",
    "NONE": "—",
    "NULL": "—",
    **AUDIT_ROLE_LABELS,
}

AUDIT_MONEY_KEYS = {
    "opening_float", "expected_cash", "counted_cash", "variance", "paid_amount",
    "balance_due", "customer_balance", "settlement_amount", "new_balance_due",
    "subtotal_goods", "delivery_fee", "total_amount", "current_balance",
    "total_amount_paid", "credit_limit", "unit_price", "old_balance", "new_balance",
    "amount", "unit_price_snapshot", "line_total", "cash_tendered", "change_given",
    "fee_billed_to_client", "partner_commission_amount", "company_net_amount",
}
AUDIT_QTY_KEYS = {
    "stock_qty", "qty_added", "qty_delta", "quantity", "alert_threshold",
    "qty_before", "qty_after",
}
AUDIT_FREE_TEXT_KEYS = {
    "customer", "full_name", "name", "username", "phone", "address", "manager_name",
    "reason", "cancel_reason", "supplier", "supplier_name", "partner", "company_name",
    "notes", "description", "email", "tagline", "pdf_footer", "operator_name",
    "delivery_address", "site_contact", "product_name_snapshot", "label",
    "sku", "product_sku_snapshot", "invoice_number", "transaction_ref", "payment_ref",
    "bl_ref", "reference_id", "id_document_ref", "nif", "rccm",
}
AUDIT_UUID = re.compile(r"^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$")


def _audit_key(k):
    return re.sub(r"[\s-]+", "_", str(k).strip()).lower()


def _audit_label(k):
    key = _audit_key(k)
    if key == "is_active":
        return "Actif"
    return AUDIT_KEY_LABELS.get(key, "Autre information")


@register.filter
def audit_action(code):
    code = str(code or "")
    return AUDIT_ACTION_LABELS.get(code, "Autre opération" if code else "—")


@register.filter
def audit_role(code):
    code = str(code or "")
    return AUDIT_ROLE_LABELS.get(code, "Autre rôle" if code else "—")


@register.filter
def audit_entity(code):
    code = str(code or "")
    extra = {
        "TransportPartner": "Transporteur", "DeliveryPartner": "Transporteur",
        "Role": "Rôle", "Category": "Catégorie", "AlertLog": "Alerte",
        "AlertJob": "Alerte", "InvoiceItem": "Ligne de facture",
    }
    return AUDIT_ENTITY_LABELS.get(code) or extra.get(code) or ("Autre objet" if code else "—")


def _fmt_detail_value(v, key=""):
    key = _audit_key(key)
    if isinstance(v, bool):
        return "Oui" if v else "Non"
    if v is None or v == "":
        return "—"
    if isinstance(v, dict):
        return ", ".join(f"{_audit_label(k)} : {_fmt_detail_value(x, k)}" for k, x in v.items()) or "—"
    if isinstance(v, (list, tuple)):
        return ", ".join(_fmt_detail_value(x, key) for x in v) or "—"

    s = str(v)
    if AUDIT_UUID.match(s):
        return "Élément enregistré"
    if key in AUDIT_MONEY_KEYS:
        try:
            d = Decimal(s)
            if d.is_finite():
                return fcfa(d)
        except Exception:
            pass
    if key in AUDIT_QTY_KEYS:
        try:
            d = Decimal(s)
            if d.is_finite():
                return qty(d)
        except Exception:
            pass
    if key in ("cooldown", "alert_cooldown_hours"):
        try:
            return f"{qty(Decimal(s))} h"
        except Exception:
            pass
    if key in AUDIT_FREE_TEXT_KEYS:
        return s
    upper = s.strip().upper()
    if upper in AUDIT_VALUE_LABELS:
        return AUDIT_VALUE_LABELS[upper]
    if upper in AUDIT_ACTION_LABELS:
        return AUDIT_ACTION_LABELS[upper]
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s):
        from datetime import date
        try:
            d = date.fromisoformat(s)
            return f"{d.day} {FRENCH_MONTHS_SHORT[d.month]} {d.year}"
        except ValueError:
            pass
    if re.fullmatch(r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}.*", s):
        from datetime import datetime
        try:
            return date_lome(datetime.fromisoformat(s))
        except Exception:
            pass
    if re.fullmatch(r"[A-Za-z][A-Za-z0-9]*_[A-Za-z0-9_]+", s):
        return "Autre valeur"
    return s


@register.filter
def audit_details(values):
    """Rend les détails du journal lisibles, uniquement à l'affichage."""
    if not values:
        return "—"
    if isinstance(values, str):
        import json, ast
        try:
            values = json.loads(values)
        except Exception:
            try:
                values = ast.literal_eval(values)
            except Exception:
                return _fmt_detail_value(values)
    if isinstance(values, dict):
        return " · ".join(f"{_audit_label(k)} : {_fmt_detail_value(v, k)}" for k, v in values.items()) or "—"
    return _fmt_detail_value(values)


@register.filter
def customer_type_label(value):
    return {"STANDARD": "Client comptoir", "GROS_CLIENT": "Entreprise"}.get(str(value or ""), "Client")


@register.filter
def movement_reference(value):
    s = str(value or "")
    if s.startswith("BL-INIT"):
        return "Stock initial"
    return s


@register.filter
def role_label(code):
    return audit_role(code)


@register.filter
def material_srcset(photo_path):
    """Retourne un srcset WebP multi-tailles (400w, 800w, 1024w) pour une photo de matériau."""
    from django.templatetags.static import static
    p = str(photo_path or "")
    if not p.endswith(".webp"):
        return ""
    base = p[:-5]
    if base.endswith("depot"):
        return f"{static(base + '-800.webp')} 800w, {static(p)} 1280w"
    return f"{static(base + '-400.webp')} 400w, {static(base + '-800.webp')} 800w, {static(p)} 1024w"


@register.filter
def material_photo(name_or_sku):
    """Mappe un matériau ou SKU vers sa photo WebP locale (Direction Latérite)."""
    s = str(name_or_sku or "").lower()
    if any(k in s for k in ("fer", "acier", "ha ", "ha-", "fer-")):
        return "img/materials/fer-beton.webp"
    if any(k in s for k in ("tôle", "tole", "alu", "bac ", "tol-")):
        return "img/materials/tole-alu.webp"
    if any(k in s for k in ("sable", "gravier", "agr-", "granulat", "parpaing", "par-")):
        return "img/materials/sable-gravier.webp"
    return "img/materials/ciment.webp"


FRENCH_DAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"]
FRENCH_MONTHS_LONG = {
    1: "janvier", 2: "février", 3: "mars", 4: "avril", 5: "mai", 6: "juin",
    7: "juillet", 8: "août", 9: "septembre", 10: "octobre", 11: "novembre", 12: "décembre",
}


@register.simple_tag
def date_entete_fr():
    """Date du jour à Lomé, en toutes lettres : « Vendredi 1er janvier 2027 »."""
    dt = timezone.localtime(timezone.now(), LOME_TZ)
    day = "1er" if dt.day == 1 else str(dt.day)
    return f"{FRENCH_DAYS[dt.weekday()].capitalize()} {day} {FRENCH_MONTHS_LONG[dt.month]} {dt.year}"


MATERIAL_FAMILIES = [
    ("ciment", "Ciment", "img/materials/ciment.webp", ("cim", "ciment")),
    ("fer", "Fer à béton", "img/materials/fer-beton.webp", ("fer", "acier")),
    ("tole", "Tôle", "img/materials/tole-alu.webp", ("tol", "tôle", "tole", "bac ")),
    ("agregats", "Agrégats", "img/materials/sable-gravier.webp", ("agr", "sable", "gravier", "granulat")),
]


def _family_of(sku, name):
    sku_l = str(sku or "").lower()
    name_l = str(name or "").lower()
    for key, label, photo, keys in MATERIAL_FAMILIES:
        if any(sku_l.startswith(k) for k in keys if len(k) == 3 and k.isascii()) or any(k in name_l for k in keys):
            return key
    return None


@register.filter
def featured_families(top_products):
    """Une carte par famille de matières (ciment, fer, tôle, agrégats) avec sa meilleure vente."""
    rows = list(top_products or [])
    cards = []
    for key, label, photo, _keys in MATERIAL_FAMILIES:
        members = [r for r in rows if _family_of(r.get("product_sku_snapshot"), r.get("product_name_snapshot")) == key]
        if not members:
            continue
        best = max(members, key=lambda r: r.get("total_rev") or 0)
        cards.append({
            "family": label,
            "photo": photo,
            "name": best.get("product_name_snapshot"),
            "unit": best.get("unit_snapshot"),
            "total_qty": best.get("total_qty"),
            "total_rev": best.get("total_rev"),
            "variants": len(members),
        })
    cards.sort(key=lambda c: c["total_rev"] or 0, reverse=True)
    return cards
