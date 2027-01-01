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
        return f"{rounded:,} FCFA".replace(",", " ")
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
