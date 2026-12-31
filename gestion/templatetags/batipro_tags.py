from decimal import Decimal
from django import template

register = template.Library()


@register.filter
def fcfa(value):
    try:
        val = Decimal(str(value or "0"))
        rounded = int(val.quantize(Decimal("1")))
        return f"{rounded:,} FCFA".replace(",", " ")
    except Exception:
        return "0 FCFA"


@register.filter
def qty(value):
    try:
        val = Decimal(str(value or "0"))
        if val == val.to_integral():
            return f"{int(val):,}".replace(",", " ")
        return f"{val.normalize():f}".replace(".", ",")
    except Exception:
        return "0"


@register.filter
def pct(value):
    try:
        val = Decimal(str(value or "0")) * Decimal("100")
        return f"{val.quantize(Decimal('0.1'))} %"
    except Exception:
        return "0 %"
