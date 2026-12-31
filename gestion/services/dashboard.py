from datetime import timedelta
from decimal import Decimal
from django.db.models import Count, F, Q, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone
from gestion.models import (
    BankStatus,
    CashSession,
    Customer,
    CustomerType,
    Delivery,
    DeliveryPartner,
    DeliveryStatus,
    Invoice,
    InvoiceItem,
    InvoiceStatus,
    Payment,
    PaymentMethod,
    Product,
)

ZERO = Decimal("0.00")


def _sum_revenue(qs) -> Decimal:
    """
    Company own revenue (CDCF §3.3 & §4.2):
    subtotal_goods + company_net_amount from deliveries (excludes third-party partner commission!).
    """
    goods = qs.aggregate(t=Sum("subtotal_goods"))["t"] or ZERO
    net_transport = (
        Delivery.objects.filter(invoice__in=qs).aggregate(t=Sum("company_net_amount"))["t"] or ZERO
    )
    return (goods + net_transport).quantize(Decimal("0.01"))


def get_direction_dashboard_data() -> dict:
    now = timezone.localtime(timezone.now())
    today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
    week_start = today_start - timedelta(days=now.weekday())
    month_start = today_start.replace(day=1)

    validated_statuses = [InvoiceStatus.PAID, InvoiceStatus.PARTIAL]
    val_qs = Invoice.objects.filter(status__in=validated_statuses)

    ca_day = _sum_revenue(val_qs.filter(validated_at__gte=today_start))
    ca_week = _sum_revenue(val_qs.filter(validated_at__gte=week_start))
    ca_month = _sum_revenue(val_qs.filter(validated_at__gte=month_start))

    invoices_emitted_month = Invoice.objects.filter(created_at__gte=month_start).exclude(status=InvoiceStatus.CANCELLED).count()
    invoices_paid_month = Invoice.objects.filter(created_at__gte=month_start, status=InvoiceStatus.PAID).count()
    invoices_partial_month = Invoice.objects.filter(created_at__gte=month_start, status=InvoiceStatus.PARTIAL).count()
    invoices_pending_now = Invoice.objects.filter(status=InvoiceStatus.PENDING).count()

    # Top 6 articles sold (last 30 days)
    since_30d = today_start - timedelta(days=30)
    top_products = list(
        InvoiceItem.objects.filter(
            invoice__status__in=validated_statuses,
            invoice__validated_at__gte=since_30d,
        )
        .values("product_sku_snapshot", "product_name_snapshot", "unit_snapshot")
        .annotate(total_qty=Sum("quantity"), total_rev=Sum("line_total"))
        .order_by("-total_rev")[:6]
    )

    # Treasury breakdown by channel (month & all-time)
    pay_month = Payment.objects.filter(paid_at__gte=month_start)
    treasury_by_method = {
        "CASH": pay_month.filter(method=PaymentMethod.CASH).aggregate(t=Sum("amount"))["t"] or ZERO,
        "MOBILE_MONEY": pay_month.filter(method=PaymentMethod.MOBILE_MONEY).aggregate(t=Sum("amount"))["t"] or ZERO,
        "BANK_TRANSFER_CONFIRMED": pay_month.filter(
            method=PaymentMethod.BANK_TRANSFER, bank_status=BankStatus.CONFIRMED
        ).aggregate(t=Sum("amount"))["t"] or ZERO,
        "BANK_TRANSFER_PENDING": pay_month.filter(
            method=PaymentMethod.BANK_TRANSFER, bank_status=BankStatus.PENDING
        ).aggregate(t=Sum("amount"))["t"] or ZERO,
    }
    treasury_total_month = (
        treasury_by_method["CASH"]
        + treasury_by_method["MOBILE_MONEY"]
        + treasury_by_method["BANK_TRANSFER_CONFIRMED"]
    )

    recent_closings = list(
        CashSession.objects.select_related("cashier").order_by("-opened_at")[:6]
    )

    # Credit & receivables
    credit_customers = list(
        Customer.objects.filter(type=CustomerType.GROS_CLIENT, credit_allowed=True, is_active=True).order_by("-current_balance")
    )
    total_receivables = sum((c.current_balance for c in credit_customers), ZERO)
    near_limit_customers = [
        c for c in credit_customers
        if c.credit_limit > ZERO and (c.current_balance / c.credit_limit) >= Decimal("0.70")
    ]
    recent_recoveries = list(
        Payment.objects.select_related("invoice", "invoice__customer", "cashier")
        .filter(invoice__is_credit_settled=True)
        .order_by("-paid_at")[:5]
    )

    # Transport partnership summary
    valid_deliveries = Delivery.objects.filter(invoice__status__in=validated_statuses)
    deliveries_count = valid_deliveries.count()
    deliveries_done = valid_deliveries.filter(status=DeliveryStatus.DELIVERED).count()
    transport_agg = valid_deliveries.aggregate(
        total_billed=Sum("fee_billed_to_client"),
        total_partner=Sum("partner_commission_amount"),
        total_company=Sum("company_net_amount"),
    )
    partner_due_now = (
        valid_deliveries.filter(settlement__isnull=True).aggregate(t=Sum("partner_commission_amount"))["t"] or ZERO
    )

    # Inventory status
    active_products = list(Product.objects.select_related("category").filter(is_active=True))
    low_stock_products = [p for p in active_products if p.stock_qty <= p.alert_threshold]
    out_of_stock_count = sum(1 for p in active_products if p.stock_qty <= Decimal("0.000"))
    stock_total_value = sum((p.stock_value for p in active_products), ZERO)

    # 14-day daily sales chart series
    start_14d = today_start - timedelta(days=13)
    daily_raw = (
        val_qs.filter(validated_at__gte=start_14d)
        .annotate(day=TruncDate("validated_at"))
        .values("day")
        .annotate(goods=Sum("subtotal_goods"))
        .order_by("day")
    )
    daily_map = {row["day"]: row["goods"] or ZERO for row in daily_raw}
    chart_days = []
    for i in range(14):
        d = (start_14d + timedelta(days=i)).date()
        chart_days.append({"label": d.strftime("%d/%m"), "value": str(daily_map.get(d, ZERO))})

    return {
        "ca_day": ca_day,
        "ca_week": ca_week,
        "ca_month": ca_month,
        "invoices_emitted_month": invoices_emitted_month,
        "invoices_paid_month": invoices_paid_month,
        "invoices_partial_month": invoices_partial_month,
        "invoices_pending_now": invoices_pending_now,
        "top_products": top_products,
        "treasury_by_method": treasury_by_method,
        "treasury_total_month": treasury_total_month,
        "recent_closings": recent_closings,
        "total_receivables": total_receivables,
        "near_limit_customers": near_limit_customers,
        "credit_customers": credit_customers,
        "recent_recoveries": recent_recoveries,
        "deliveries_count": deliveries_count,
        "deliveries_done": deliveries_done,
        "transport_billed": transport_agg["total_billed"] or ZERO,
        "transport_partner_total": transport_agg["total_partner"] or ZERO,
        "transport_company_net": transport_agg["total_company"] or ZERO,
        "partner_due_now": partner_due_now,
        "low_stock_products": low_stock_products,
        "out_of_stock_count": out_of_stock_count,
        "stock_total_value": stock_total_value,
        "chart_days": chart_days,
    }
