from zoneinfo import ZoneInfo
from django.conf import settings
from django.db.models import F
from django.utils import timezone
from gestion.models import CompanySettings, Invoice, InvoiceStatus, Product

LOME_TZ = ZoneInfo("Africa/Lome")


def company_context(request):
    try:
        company = CompanySettings.get_solo()
        pending_count = Invoice.objects.filter(status=InvoiceStatus.PENDING).count()
        low_stock_count = Product.objects.filter(is_active=True, stock_qty__lte=F("alert_threshold")).count()
    except Exception:
        company = None
        pending_count = 0
        low_stock_count = 0
    return {
        "company": company,
        "pending_invoices_badge": pending_count,
        "low_stock_badge": low_stock_count,
        "now_lome": timezone.localtime(timezone.now(), LOME_TZ),
        "is_demo_sqlite": getattr(settings, "IS_DEMO_SQLITE_FALLBACK", False),
    }
