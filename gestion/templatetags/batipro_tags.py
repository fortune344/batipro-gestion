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
    "full_name": "Nom", "phone": "Téléphone", "address": "Adresse", "manager_name": "Contact", "type": "Catégorie", "credit_limit": "Plafond", "credit_allowed": "Crédit autorisé",
    "invoices": "Factures", "customer": "Client", "old_balance": "Ancien encours", "new_balance": "Nouvel encours",
    "status": "Statut", "amount": "Montant", "invoice_number": "Facture", "reason": "Motif", "unit_price": "Prix",
    "alert_threshold": "Seuil", "quantity": "Quantité", "role": "Rôle", "is_active": "Actif", "username": "Identifiant",
    "restock": "Remise en stock", "balance_due": "Reste dû", "paid_amount": "Réglé", "method": "Mode",
}


@register.filter
def audit_action(code):
    code = str(code or "")
    return AUDIT_ACTION_LABELS.get(code, code.replace("_", " ").capitalize())


@register.filter
def audit_role(code):
    code = str(code or "")
    return AUDIT_ROLE_LABELS.get(code, code.replace("_", " ").capitalize() if code else "—")


@register.filter
def audit_entity(code):
    code = str(code or "")
    return AUDIT_ENTITY_LABELS.get(code, code or "—")


def _fmt_detail_value(v):
    if isinstance(v, bool):
        return "Oui" if v else "Non"
    if v is None or v == "":
        return "—"
    if isinstance(v, dict):
        return ", ".join(f"{AUDIT_KEY_LABELS.get(k, k)} : {_fmt_detail_value(x)}" for k, x in v.items())
    if isinstance(v, (list, tuple)):
        return ", ".join(_fmt_detail_value(x) for x in v)
    return str(v)


@register.filter
def audit_details(values):
    """Rend un dictionnaire d'audit lisible : {'invoices': 10} -> 'Factures : 10'."""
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
                return values
    if isinstance(values, dict):
        return " · ".join(f"{AUDIT_KEY_LABELS.get(k, str(k).replace('_', ' ').capitalize())} : {_fmt_detail_value(v)}" for k, v in values.items()) or "—"
    return _fmt_detail_value(values)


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
