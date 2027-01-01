import re
import json
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from django.conf import settings
from django.contrib import messages
from django.contrib.auth import login as auth_login, logout as auth_logout
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import F, Q, Sum
from django.http import HttpResponse, JsonResponse
from django.urls import reverse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_POST

from gestion.models import (
    AlertLog,
    AuditLog,
    BankStatus,
    CashSession,
    CashSessionStatus,
    Category,
    CompanySettings,
    Customer,
    CustomerType,
    Delivery,
    DeliveryPartner,
    DeliveryStatus,
    Invoice,
    InvoiceStatus,
    PartnerSettlement,
    Payment,
    PaymentMethod,
    Product,
    Role,
    RoleCode,
    StockMovement,
    User,
)
from gestion.permissions import role_required
from gestion.services.alerts import process_pending_alert_jobs
from gestion.services.audit import get_client_ip, log_audit
from gestion.services.cashier import (
    close_cash_session,
    confirm_bank_transfer,
    get_open_session,
    open_cash_session,
    pay_invoice,
    settle_customer_credit,
)
from gestion.services.dashboard import get_direction_dashboard_data
from gestion.services.exceptions import BusinessRuleError
from gestion.services.inventory import record_inventory_adjustment, record_supplier_entry
from gestion.services.invoicing import cancel_invoice, create_invoice
from gestion.services.override import execute_direct_override
from gestion.services.pdfs import (
    build_cash_closing_pdf,
    build_customer_statement_pdf,
    build_delivery_note_pdf,
    build_invoice_pdf,
    build_receipt_and_exit_slip_pdf,
    build_transport_commissions_pdf,
    export_commissions_xlsx,
)
from gestion.services.transport import get_partner_balance_due, record_partner_settlement, update_delivery_status


def _home_url_for_role(role_code: str) -> str:
    return {
        RoleCode.FACTURIER: "facturation",
        RoleCode.CAISSIER: "caisse",
        RoleCode.GESTIONNAIRE_STOCK: "stocks",
        RoleCode.ADMIN: "dashboard",
        RoleCode.CHEF_ENTREPRISE: "dashboard",
    }.get(role_code, "facturation")


def error_403_view(request, exception=None):
    return render(request, "gestion/403.html", {"detail": str(exception or "Accès refusé.")}, status=403)


def error_404_view(request, exception=None):
    return render(request, "gestion/404.html", status=404)


def login_view(request):
    if request.user.is_authenticated:
        return redirect(_home_url_for_role(request.user.role_code))

    error = None
    if request.method == "POST":
        username = (request.POST.get("username") or "").strip().lower()
        password = request.POST.get("password") or ""
        user = User.objects.select_related("role").filter(username=username).first()

        if not user or not user.is_active:
            error = "Identifiants invalides ou compte désactivé."
        elif user.is_locked():
            error = "Compte temporairement verrouillé après 5 tentatives échouées. Réessayez dans quelques minutes."
        elif not user.check_password(password):
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= settings.MAX_FAILED_LOGIN_ATTEMPTS:
                user.locked_until = timezone.now() + timedelta(minutes=settings.LOCKOUT_DURATION_MINUTES)
                error = "Compte verrouillé pour 15 minutes suite à 5 échecs consécutifs."
            else:
                remaining = settings.MAX_FAILED_LOGIN_ATTEMPTS - user.failed_login_attempts
                error = f"Mot de passe incorrect ({remaining} tentative(s) restante(s) avant verrouillage)."
            user.save(update_fields=["failed_login_attempts", "locked_until"])
        else:
            user.failed_login_attempts = 0
            user.locked_until = None
            user.save(update_fields=["failed_login_attempts", "locked_until"])
            auth_login(request, user)
            log_audit(user, "WEB_LOGIN_SUCCESS", "User", user.id, ip_address=get_client_ip(request))
            next_url = request.POST.get("next") or request.GET.get("next")
            if next_url and next_url.startswith("/"):
                return redirect(next_url)
            return redirect(_home_url_for_role(user.role_code))

    return render(request, "gestion/login.html", {"error": error, "next": request.GET.get("next", "")})


@require_POST
def logout_view(request):
    if request.user.is_authenticated:
        log_audit(request.user, "WEB_LOGOUT", "User", request.user.id, ip_address=get_client_ip(request))
    auth_logout(request)
    return redirect("login")


@login_required
def home_redirect_view(request):
    return redirect(_home_url_for_role(request.user.role_code))


# ---------------------------------------------------------------------------
# 1. TABLEAU DE BORD DIRECTION
# ---------------------------------------------------------------------------
@role_required(RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)
def dashboard_view(request):
    from django.db.models import Sum
    from gestion.services.dashboard import _sum_revenue

    data = get_direction_dashboard_data()
    now_local = timezone.localtime(timezone.now())
    since_30d = now_local.replace(hour=0, minute=0, second=0, microsecond=0) - timedelta(days=30)
    validated_statuses = [InvoiceStatus.PAID, InvoiceStatus.PARTIAL]
    val_30d = Invoice.objects.filter(status__in=validated_statuses, validated_at__gte=since_30d)
    ca_30d = _sum_revenue(val_30d)

    invoices_emitted_30d = Invoice.objects.filter(created_at__gte=since_30d).exclude(status=InvoiceStatus.CANCELLED).count()
    invoices_paid_30d = Invoice.objects.filter(created_at__gte=since_30d, status=InvoiceStatus.PAID).count()
    invoices_partial_30d = Invoice.objects.filter(created_at__gte=since_30d, status=InvoiceStatus.PARTIAL).count()

    pay_30d = Payment.objects.filter(paid_at__gte=since_30d)
    zero = Decimal("0.00")
    treasury_30d = {
        "CASH": pay_30d.filter(method=PaymentMethod.CASH).aggregate(t=Sum("amount"))["t"] or zero,
        "MOBILE_MONEY": pay_30d.filter(method=PaymentMethod.MOBILE_MONEY).aggregate(t=Sum("amount"))["t"] or zero,
        "BANK_TRANSFER_CONFIRMED": pay_30d.filter(
            method=PaymentMethod.BANK_TRANSFER, bank_status=BankStatus.CONFIRMED
        ).aggregate(t=Sum("amount"))["t"] or zero,
        "BANK_TRANSFER_PENDING": pay_30d.filter(
            method=PaymentMethod.BANK_TRANSFER, bank_status=BankStatus.PENDING
        ).aggregate(t=Sum("amount"))["t"] or zero,
    }
    treasury_total_30d = (
        treasury_30d["CASH"] + treasury_30d["MOBILE_MONEY"] + treasury_30d["BANK_TRANSFER_CONFIRMED"]
    )

    requested_period = request.GET.get("period", "auto")
    if requested_period == "month":
        active_period = "month"
    elif requested_period == "30d":
        active_period = "30d"
    else:
        active_period = "30d" if (data["ca_month"] == zero and ca_30d > zero) else "month"

    if active_period == "30d":
        active_ca = ca_30d
        active_emitted = invoices_emitted_30d
        active_paid = invoices_paid_30d
        active_partial = invoices_partial_30d
        active_treasury = treasury_30d
        active_treasury_total = treasury_total_30d
        period_label = "30 derniers jours"
    else:
        active_ca = data["ca_month"]
        active_emitted = data["invoices_emitted_month"]
        active_paid = data["invoices_paid_month"]
        active_partial = data["invoices_partial_month"]
        active_treasury = data["treasury_by_method"]
        active_treasury_total = data["treasury_total_month"]
        period_label = "Mois en cours"

    def _share(part):
        if active_treasury_total <= zero:
            return 0
        return int(round((part / active_treasury_total) * 100))

    data.update({
        "active_period": active_period,
        "period_label": period_label,
        "active_ca": active_ca,
        "active_emitted": active_emitted,
        "active_paid": active_paid,
        "active_partial": active_partial,
        "active_treasury": active_treasury,
        "active_treasury_total": active_treasury_total,
        "treasury_has_data": active_treasury_total > zero,
        "treasury_shares": {
            "CASH": _share(active_treasury["CASH"]),
            "MOBILE_MONEY": _share(active_treasury["MOBILE_MONEY"]),
            "BANK": _share(active_treasury["BANK_TRANSFER_CONFIRMED"]),
        },
        "chart_days_json": json.dumps(data["chart_days"]),
        "treasury_json": json.dumps({
            "cash": str(active_treasury["CASH"]),
            "momo": str(active_treasury["MOBILE_MONEY"]),
            "bank": str(active_treasury["BANK_TRANSFER_CONFIRMED"]),
        }),
    })

    # Données enrichies pour graphiques SVG Latérite (période précédente en fantôme, nb factures, moyenne, sparklines, %)
    from django.db.models import Count
    from django.db.models.functions import TruncDate

    today_start = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    today_date = today_start.date()
    start_28d = today_start - timedelta(days=27)

    daily_rows = (
        Invoice.objects.filter(status__in=validated_statuses, validated_at__gte=start_28d)
        .annotate(day=TruncDate("validated_at"))
        .values("day")
        .annotate(total=Sum("subtotal_goods"), cnt=Count("id"))
    )
    day_map = {r["day"]: {"total": float(r["total"] or 0), "cnt": int(r["cnt"] or 0)} for r in daily_rows}

    FR_M = {1:"janv.",2:"févr.",3:"mars",4:"avr.",5:"mai",6:"juin",7:"juil.",8:"août",9:"sept.",10:"oct.",11:"nov.",12:"déc."}
    sales_series = []
    for i in range(13, -1, -1):
        d = today_date - timedelta(days=i)
        prev_d = d - timedelta(days=14)
        cur = day_map.get(d, {"total": 0.0, "cnt": 0})
        prv = day_map.get(prev_d, {"total": 0.0, "cnt": 0})
        sales_series.append({
            "iso": d.isoformat(),
            "label": d.strftime("%d/%m"),
            "full_date": f"{d.day} {FR_M[d.month]} {d.year}",
            "amount": cur["total"],
            "count": cur["cnt"],
            "prev_amount": prv["total"],
            "prev_count": prv["cnt"],
            "prev_date": f"{prev_d.day} {FR_M[prev_d.month]}",
        })

    avg_daily = round(sum(x["amount"] for x in sales_series) / len(sales_series), 2) if sales_series else 0.0

    # Variations réelles par rapport à la période précédente (masquées si période précédente = 0)
    if active_period == "30d":
        prev_start = since_30d - timedelta(days=30)
        prev_ca = _sum_revenue(Invoice.objects.filter(status__in=validated_statuses, validated_at__gte=prev_start, validated_at__lt=since_30d))
    else:
        month_start = today_start.replace(day=1)
        prev_month_end = month_start
        prev_month_start = (month_start - timedelta(days=1)).replace(day=1)
        prev_ca = _sum_revenue(Invoice.objects.filter(status__in=validated_statuses, validated_at__gte=prev_month_start, validated_at__lt=prev_month_end))

    ca_delta_pct = None
    if prev_ca > zero:
        ca_delta_pct = round(float((active_ca - prev_ca) / prev_ca * 100), 1)

    since_7d = today_start - timedelta(days=6)
    prev_7d_start = since_7d - timedelta(days=7)
    ca_7d_cur = _sum_revenue(Invoice.objects.filter(status__in=validated_statuses, validated_at__gte=since_7d))
    ca_7d_prev = _sum_revenue(Invoice.objects.filter(status__in=validated_statuses, validated_at__gte=prev_7d_start, validated_at__lt=since_7d))
    activity_7d_delta_pct = None
    if ca_7d_prev > zero:
        activity_7d_delta_pct = round(float((ca_7d_cur - ca_7d_prev) / ca_7d_prev * 100), 1)

    data.update({
        "sales_series_json": json.dumps({"days": sales_series, "avg": avg_daily}),
        "ca_sparkline_json": json.dumps([x["amount"] for x in sales_series]),
        "activity_7d_sparkline_json": json.dumps([x["amount"] for x in sales_series[-7:]]),
        "ca_delta_pct": ca_delta_pct,
        "activity_7d_delta_pct": activity_7d_delta_pct,
    })
    return render(request, "gestion/dashboard.html", data)


# ---------------------------------------------------------------------------
# 2. POSTE FACTURATION (ÉTAPE 1)
# ---------------------------------------------------------------------------
@role_required(RoleCode.FACTURIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)
def facturation_view(request):
    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create_customer":
            full_name = (request.POST.get("full_name") or "").strip()
            if not full_name:
                messages.error(request, "Le nom du client est obligatoire.")
            else:
                cust = Customer.objects.create(
                    type=CustomerType.STANDARD,
                    full_name=full_name,
                    phone=(request.POST.get("phone") or "").strip(),
                    address=(request.POST.get("address") or "").strip(),
                )
                log_audit(request.user, "CUSTOMER_CREATED", "Customer", cust.id, new_values={"full_name": cust.full_name}, ip_address=get_client_ip(request))
                messages.success(request, f"Client standard « {cust.full_name} » créé.")
            return redirect("facturation")

        if action == "create_invoice":
            customer_id = request.POST.get("customer_id")
            product_ids = request.POST.getlist("product_id[]")
            quantities = request.POST.getlist("quantity[]")
            items_data = []
            for pid, q in zip(product_ids, quantities):
                if pid and q:
                    items_data.append({"product_id": pid, "quantity": q})

            delivery_data = None
            if request.POST.get("enable_delivery") == "on":
                sched = request.POST.get("scheduled_date") or str(timezone.localdate())
                delivery_data = {
                    "enabled": True,
                    "partner_id": request.POST.get("partner_id") or None,
                    "delivery_address": request.POST.get("delivery_address", ""),
                    "site_contact": request.POST.get("site_contact", ""),
                    "scheduled_date": date.fromisoformat(sched),
                    "fee": request.POST.get("delivery_fee", "0"),
                }
            try:
                inv = create_invoice(
                    customer_id=customer_id,
                    items_data=items_data,
                    actor=request.user,
                    delivery_data=delivery_data,
                    ip_address=get_client_ip(request),
                )
                messages.success(
                    request,
                    f"Facture {inv.invoice_number} générée (statut : En attente de paiement). Remettez-la au client pour passage en caisse.",
                )
                return redirect("facturation")
            except (BusinessRuleError, ValueError, InvalidOperation) as exc:
                messages.error(request, getattr(exc, "message", str(exc)))

        elif action == "cancel_invoice":
            inv_id = request.POST.get("invoice_id")
            reason = request.POST.get("reason", "")
            try:
                inv = cancel_invoice(inv_id, reason, request.user, ip_address=get_client_ip(request))
                messages.success(request, f"Facture {inv.invoice_number} annulée et tracée dans le journal d'audit.")
            except BusinessRuleError as exc:
                messages.error(request, exc.message)
            return redirect("facturation")

    customers = Customer.objects.filter(is_active=True).order_by("type", "full_name")
    products = Product.objects.select_related("category").filter(is_active=True).order_by("name")
    partners = DeliveryPartner.objects.filter(is_active=True)
    recent_invoices = Invoice.objects.select_related("customer", "created_by", "delivery__partner").prefetch_related("items").order_by("-created_at", "-invoice_number")[:25]

    products_json = json.dumps([
        {
            "id": str(p.id),
            "sku": p.sku,
            "name": p.name,
            "unit": p.unit,
            "price": str(p.unit_price),
            "stock": str(p.stock_qty),
            "low": p.is_low_stock,
        }
        for p in products
    ])
    return render(request, "gestion/facturation.html", {
        "customers": customers,
        "products": products,
        "products_json": products_json,
        "partners": partners,
        "recent_invoices": recent_invoices,
        "today_iso": timezone.localdate().isoformat(),
    })


@role_required(RoleCode.FACTURIER, RoleCode.CAISSIER, RoleCode.GESTIONNAIRE_STOCK, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)
def product_search_partial(request):
    q = (request.GET.get("q") or "").strip()
    qs = Product.objects.select_related("category").filter(is_active=True)
    if q:
        qs = qs.filter(Q(name__icontains=q) | Q(sku__icontains=q) | Q(category__name__icontains=q))
    return render(request, "gestion/partials/product_search_results.html", {"products": qs[:20], "q": q})


# ---------------------------------------------------------------------------
# 3. POSTE CAISSE & CLÔTURES (ÉTAPE 2)
# ---------------------------------------------------------------------------
@role_required(RoleCode.CAISSIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)
def caisse_view(request):
    can_operate = request.user.role_code in (RoleCode.CAISSIER, RoleCode.CHEF_ENTREPRISE)
    open_session = get_open_session(request.user) if can_operate else None

    if request.method == "POST":
        if not can_operate:
            raise PermissionDenied("L'Administrateur dispose uniquement d'un accès en lecture/consultation sur la caisse.")
        action = request.POST.get("action")
        if action == "open_session":
            try:
                sess = open_cash_session(request.user, Decimal(request.POST.get("opening_float", "0")), ip_address=get_client_ip(request))
                messages.success(request, f"Session de caisse ouverte avec un fond de {sess.opening_float} FCFA.")
            except (BusinessRuleError, InvalidOperation) as exc:
                messages.error(request, getattr(exc, "message", str(exc)))
            return redirect("caisse")

        if action == "close_session":
            try:
                sess = close_cash_session(
                    request.POST.get("session_id"),
                    Decimal(request.POST.get("counted_cash", "0")),
                    request.user,
                    request.POST.get("notes", ""),
                    ip_address=get_client_ip(request),
                )
                messages.success(request, f"Caisse clôturée — Écart constaté : {sess.variance} FCFA.")
            except (BusinessRuleError, InvalidOperation) as exc:
                messages.error(request, getattr(exc, "message", str(exc)))
            return redirect("caisse")

        if action == "confirm_bank":
            try:
                pay = confirm_bank_transfer(request.POST.get("payment_id"), request.user, ip_address=get_client_ip(request))
                messages.success(request, f"Virement {pay.transaction_ref} confirmé sur le compte bancaire.")
            except BusinessRuleError as exc:
                messages.error(request, exc.message)
            return redirect("caisse")

    q = (request.GET.get("q") or "").strip()
    pending_qs = Invoice.objects.select_related("customer", "created_by", "delivery").prefetch_related("items").filter(status=InvoiceStatus.PENDING)
    if q:
        pending_qs = pending_qs.filter(Q(invoice_number__icontains=q) | Q(customer__full_name__icontains=q))

    recent_validated = Invoice.objects.select_related("customer", "delivery").filter(
        status__in=[InvoiceStatus.PAID, InvoiceStatus.PARTIAL]
    ).order_by("-validated_at")[:20]

    pending_bank_transfers = Payment.objects.select_related("invoice", "invoice__customer").filter(
        method=PaymentMethod.BANK_TRANSFER, bank_status=BankStatus.PENDING
    )

    sessions_qs = CashSession.objects.select_related("cashier")
    if request.user.role_code == RoleCode.CAISSIER:
        sessions_qs = sessions_qs.filter(cashier=request.user)

    return render(request, "gestion/caisse.html", {
        "can_operate": can_operate,
        "open_session": open_session,
        "pending_invoices": pending_qs[:40],
        "recent_validated": recent_validated,
        "pending_bank_transfers": pending_bank_transfers,
        "sessions": sessions_qs[:15],
        "q": q,
    })


@role_required(RoleCode.CAISSIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)
def caisse_invoice_detail_view(request, pk):
    invoice = get_object_or_404(
        Invoice.objects.select_related("customer", "created_by", "delivery__partner").prefetch_related("items", "payments"),
        pk=pk,
    )
    can_operate = request.user.role_code in (RoleCode.CAISSIER, RoleCode.CHEF_ENTREPRISE)
    open_session = get_open_session(request.user) if can_operate else None
    error_banner = None

    if request.method == "POST":
        if not can_operate:
            raise PermissionDenied("Consultation seule pour ce profil.")
        method = request.POST.get("method", "CASH")
        allow_credit = request.POST.get("allow_credit") == "on" or method == "CREDIT"
        def _clean_num(val):
            return re.sub(r"[\s\u00a0\u202f]+", "", str(val or "")).replace(",", ".")

        raw_amount = _clean_num(request.POST.get("amount_paid", ""))
        if method == "CREDIT" and not raw_amount:
            raw_amount = "0"
        elif not raw_amount:
            raw_amount = str(invoice.total_amount)
        raw_tendered = _clean_num(request.POST.get("cash_tendered") or request.POST.get("cash_received") or "")

        try:
            inv, pay = pay_invoice(
                invoice_id=invoice.id,
                method=method,
                amount_paid=Decimal(raw_amount),
                cashier=request.user,
                cash_tendered=raw_tendered or None,
                operator_name=request.POST.get("operator_name", ""),
                transaction_ref=request.POST.get("transaction_ref", ""),
                allow_credit=allow_credit,
                ip_address=get_client_ip(request),
            )
            messages.success(
                request,
                f"Facture {inv.invoice_number} validée ({inv.display_status}). Stock décrémenté et reçu disponible.",
            )
            return redirect(f"{reverse('caisse_invoice_detail', kwargs={'pk': inv.id})}?just_paid=1")
        except (BusinessRuleError, InvalidOperation) as exc:
            error_banner = getattr(exc, "message", str(exc))

    last_payment = invoice.payments.order_by("-paid_at").first()
    just_paid = request.GET.get("just_paid") == "1" and invoice.status in (InvoiceStatus.PAID, InvoiceStatus.PARTIAL)
    next_pending_invoice = (
        Invoice.objects.filter(status=InvoiceStatus.PENDING)
        .exclude(pk=invoice.pk)
        .order_by("created_at")
        .first()
    )

    return render(request, "gestion/caisse_pay.html", {
        "invoice": invoice,
        "can_operate": can_operate,
        "open_session": open_session,
        "error_banner": error_banner,
        "just_paid": just_paid,
        "last_payment": last_payment,
        "next_pending_invoice": next_pending_invoice,
    })


# ---------------------------------------------------------------------------
# 4. CLIENTS & CRÉDITS
# ---------------------------------------------------------------------------
@role_required(RoleCode.FACTURIER, RoleCode.CAISSIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)
def clients_view(request):
    can_manage_credit = request.user.role_code in (RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)
    can_settle = request.user.role_code in (RoleCode.CAISSIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "create_customer":
            ctype = request.POST.get("type", CustomerType.STANDARD)
            if ctype == CustomerType.GROS_CLIENT and not can_manage_credit:
                raise PermissionDenied("Seuls l'Administrateur et le Chef d'entreprise peuvent habiliter un Gros Client à crédit.")
            credit_allowed = can_manage_credit and request.POST.get("credit_allowed") == "on" and ctype == CustomerType.GROS_CLIENT
            limit_val = Decimal(request.POST.get("credit_limit") or "0") if credit_allowed else Decimal("0.00")
            cust = Customer.objects.create(
                type=ctype,
                full_name=request.POST.get("full_name", "").strip(),
                phone=request.POST.get("phone", "").strip(),
                address=request.POST.get("address", "").strip(),
                manager_name=request.POST.get("manager_name", "").strip(),
                id_document_ref=request.POST.get("id_document_ref", "").strip(),
                credit_allowed=credit_allowed,
                credit_limit=limit_val,
            )
            log_audit(request.user, "CUSTOMER_CREATED", "Customer", cust.id, new_values={"full_name": cust.full_name, "type": cust.type, "credit_limit": limit_val}, ip_address=get_client_ip(request))
            messages.success(request, f"Fiche client « {cust.full_name} » enregistrée.")
            return redirect("clients")

        if action == "update_credit":
            if not can_manage_credit:
                raise PermissionDenied("Modification des plafonds de crédit non autorisée.")
            cust = get_object_or_404(Customer, pk=request.POST.get("customer_id"))
            old = {"credit_allowed": cust.credit_allowed, "credit_limit": cust.credit_limit}
            identity = {}
            labels = {"full_name": "Nom", "phone": "Téléphone", "address": "Adresse", "manager_name": "Contact"}
            for field in labels:
                if field in request.POST:
                    value = request.POST.get(field, "").strip()
                    max_len = Customer._meta.get_field(field).max_length
                    if (field == "full_name" and not value) or len(value) > max_len:
                        messages.error(request, f"Vérifiez le champ « {labels[field]} » : {max_len} caractères maximum, et le nom du client est obligatoire.")
                        return redirect("clients")
                    if value != getattr(cust, field):
                        identity[field] = value
            new_type = CustomerType.GROS_CLIENT if request.POST.get("type") == CustomerType.GROS_CLIENT else CustomerType.STANDARD
            credit_changed = (
                cust.type != new_type
                or cust.credit_allowed != (request.POST.get("credit_allowed") == "on" and new_type == CustomerType.GROS_CLIENT)
                or cust.credit_limit != Decimal(request.POST.get("credit_limit") or "0")
            )
            cust.type = new_type
            cust.credit_allowed = request.POST.get("credit_allowed") == "on" and cust.type == CustomerType.GROS_CLIENT
            cust.credit_limit = Decimal(request.POST.get("credit_limit") or "0")
            old_identity = {field: getattr(cust, field) for field in identity}
            for field, value in identity.items():
                setattr(cust, field, value)
            from django.db import transaction
            with transaction.atomic():
                cust.save(update_fields=["type", "credit_allowed", "credit_limit", *identity.keys()])
                if identity:
                    log_audit(request.user, "CUSTOMER_UPDATED", "Customer", cust.id, old_values=old_identity, new_values=identity, ip_address=get_client_ip(request))
                if credit_changed or "full_name" not in request.POST:
                    log_audit(request.user, "CUSTOMER_CREDIT_LIMIT_UPDATED", "Customer", cust.id, old_values=old, new_values={"credit_allowed": cust.credit_allowed, "credit_limit": cust.credit_limit}, ip_address=get_client_ip(request))
            if "full_name" in request.POST:
                messages.success(request, f"Fiche client « {cust.full_name} » mise à jour.")
            else:
                messages.success(request, f"Plafond de crédit mis à jour pour {cust.full_name}.")
            return redirect("clients")

        if action == "settle_credit":
            if not can_settle:
                raise PermissionDenied("Règlement de crédit non autorisé pour ce profil.")
            try:
                inv, pay = settle_customer_credit(
                    customer_id=request.POST.get("customer_id"),
                    invoice_id=request.POST.get("invoice_id"),
                    method=request.POST.get("method", "CASH"),
                    amount=Decimal(request.POST.get("amount", "0")),
                    actor=request.user,
                    operator_name=request.POST.get("operator_name", ""),
                    transaction_ref=request.POST.get("transaction_ref", ""),
                    ip_address=get_client_ip(request),
                )
                messages.success(request, f"Règlement enregistré sur {inv.invoice_number} — Nouveau reste dû : {inv.balance_due} FCFA.")
            except (BusinessRuleError, InvalidOperation) as exc:
                messages.error(request, getattr(exc, "message", str(exc)))
            return redirect("clients")

    q = (request.GET.get("q") or "").strip()
    customers_qs = Customer.objects.filter(is_active=True).prefetch_related("invoices")
    if q:
        customers_qs = customers_qs.filter(Q(full_name__icontains=q) | Q(phone__icontains=q))
    open_credit_invoices = Invoice.objects.select_related("customer").filter(status=InvoiceStatus.PARTIAL, balance_due__gt=0)

    return render(request, "gestion/clients.html", {
        "customers": customers_qs,
        "open_credit_invoices": open_credit_invoices,
        "can_manage_credit": can_manage_credit,
        "can_settle": can_settle,
        "q": q,
    })


# ---------------------------------------------------------------------------
# 5. STOCKS, INVENTAIRES & ALERTES E-MAIL
# ---------------------------------------------------------------------------
@role_required(RoleCode.FACTURIER, RoleCode.CAISSIER, RoleCode.GESTIONNAIRE_STOCK, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)
def stocks_view(request):
    can_write_stock = request.user.role_code in (RoleCode.GESTIONNAIRE_STOCK, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)
    can_manage_catalog = request.user.role_code in (RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)

    if request.method == "POST":
        action = request.POST.get("action")
        if action in ("supplier_entry", "inventory_adjust", "run_alerts") and not can_write_stock:
            raise PermissionDenied("Consultation seule sur les stocks pour votre profil.")

        if action == "supplier_entry":
            try:
                mv = record_supplier_entry(
                    product_id=request.POST.get("product_id"),
                    quantity=Decimal(request.POST.get("quantity", "0")),
                    supplier_name=request.POST.get("supplier_name", ""),
                    reference_id=request.POST.get("reference_id", ""),
                    actor=request.user,
                    reason=request.POST.get("reason", ""),
                    ip_address=get_client_ip(request),
                )
                messages.success(request, f"Entrée stock +{mv.qty_delta} sur {mv.product.name} (nouveau stock : {mv.qty_after}).")
            except (BusinessRuleError, InvalidOperation) as exc:
                messages.error(request, getattr(exc, "message", str(exc)))
            return redirect("stocks")

        if action == "inventory_adjust":
            try:
                mv = record_inventory_adjustment(
                    product_id=request.POST.get("product_id"),
                    counted_qty=Decimal(request.POST.get("counted_qty", "0")),
                    reason=request.POST.get("reason", ""),
                    actor=request.user,
                    reference_id=request.POST.get("reference_id", "INV-PHYSIQUE"),
                    ip_address=get_client_ip(request),
                )
                messages.success(request, f"Inventaire enregistré sur {mv.product.name} (écart : {mv.qty_delta}).")
            except (BusinessRuleError, InvalidOperation) as exc:
                messages.error(request, getattr(exc, "message", str(exc)))
            return redirect("stocks")

        if action == "run_alerts":
            stats = process_pending_alert_jobs()
            messages.info(request, f"Worker alertes exécuté : {stats['processed']} traité(s), {stats['sent']} e-mail(s) envoyé(s).")
            return redirect("stocks")

    q = (request.GET.get("q") or "").strip()
    products_qs = Product.objects.select_related("category").filter(is_active=True)
    if q:
        products_qs = products_qs.filter(Q(name__icontains=q) | Q(sku__icontains=q) | Q(category__name__icontains=q))

    products = list(products_qs)
    low_stock = [p for p in products if p.is_low_stock]
    stock_value = sum((p.stock_value for p in products), Decimal("0.00"))
    movements = StockMovement.objects.select_related("product", "created_by")[:40] if can_write_stock else []
    alert_logs = AlertLog.objects.select_related("product")[:25] if can_write_stock else []

    return render(request, "gestion/stocks.html", {
        "products": products,
        "all_products": list(Product.objects.select_related("category").filter(is_active=True).order_by("name")),
        "low_stock_count": len(low_stock),
        "stock_value": stock_value,
        "movements": movements,
        "alert_logs": alert_logs,
        "can_write_stock": can_write_stock,
        "can_manage_catalog": can_manage_catalog,
        "q": q,
    })


# ---------------------------------------------------------------------------
# 6. LIVRAISONS & PARTENARIAT TRANSPORT
# ---------------------------------------------------------------------------
@role_required(RoleCode.FACTURIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)
def livraisons_view(request):
    can_settle_partner = request.user.role_code in (RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "update_status":
            try:
                d = update_delivery_status(request.POST.get("delivery_id"), request.POST.get("status"), request.user, ip_address=get_client_ip(request))
                messages.success(request, f"Livraison {d.invoice.invoice_number} passée à « {d.get_status_display()} ».")
            except BusinessRuleError as exc:
                messages.error(request, exc.message)
            return redirect("livraisons")

        if action == "record_settlement":
            if not can_settle_partner:
                raise PermissionDenied("Enregistrement des reversements réservé à l'Administrateur et au Chef d'entreprise.")
            try:
                st = record_partner_settlement(
                    partner_id=request.POST.get("partner_id"),
                    period_start=date.fromisoformat(request.POST.get("period_start")),
                    period_end=date.fromisoformat(request.POST.get("period_end")),
                    payment_method=request.POST.get("payment_method", "BANK_TRANSFER"),
                    payment_ref=request.POST.get("payment_ref", ""),
                    actor=request.user,
                    ip_address=get_client_ip(request),
                )
                messages.success(request, f"Reversement de {st.total_amount_paid} FCFA enregistré pour {st.partner.name}.")
            except (BusinessRuleError, ValueError) as exc:
                messages.error(request, getattr(exc, "message", str(exc)))
            return redirect("livraisons")

    deliveries = Delivery.objects.select_related("invoice", "invoice__customer", "partner", "settlement").all()[:60]
    partners = list(DeliveryPartner.objects.filter(is_active=True))
    partner_summaries = [
        {"partner": p, "balance_due": get_partner_balance_due(p)} for p in partners
    ]
    settlements = PartnerSettlement.objects.select_related("partner", "recorded_by")[:15]
    today = timezone.localdate()
    return render(request, "gestion/livraisons.html", {
        "deliveries": deliveries,
        "partner_summaries": partner_summaries,
        "settlements": settlements,
        "can_settle_partner": can_settle_partner,
        "month_start_iso": today.replace(day=1).isoformat(),
        "today_iso": today.isoformat(),
    })


# ---------------------------------------------------------------------------
# 7. JOURNAL D'AUDIT & INTERVENTION DIRECTE BDD (CHEF EXCLUSIF)
# ---------------------------------------------------------------------------
@role_required(RoleCode.CHEF_ENTREPRISE)
def audit_logs_view(request):
    qs = AuditLog.objects.select_related("user")
    action_q = (request.GET.get("action") or "").strip()
    role_q = (request.GET.get("role") or "").strip()
    if action_q:
        qs = qs.filter(Q(action__icontains=action_q) | Q(entity_type__icontains=action_q) | Q(entity_id__icontains=action_q))
    if role_q:
        qs = qs.filter(user_role=role_q)
    return render(request, "gestion/audit.html", {
        "logs": qs[:150],
        "action_q": action_q,
        "role_q": role_q,
        "roles": RoleCode.choices,
    })


@role_required(RoleCode.CHEF_ENTREPRISE)
def system_override_view(request):
    if request.method == "POST":
        target_type = request.POST.get("target_type")
        operation = request.POST.get("operation")
        payload = {}
        if operation == "CREDIT_NOTE_CANCEL":
            payload["restock"] = request.POST.get("restock") == "on"
        elif operation == "ADJUST_BALANCE":
            payload["new_balance"] = request.POST.get("new_balance", "0")

        try:
            res = execute_direct_override(
                actor=request.user,
                confirm_password=request.POST.get("confirm_password", ""),
                target_type=target_type,
                target_id=request.POST.get("target_id"),
                operation=operation,
                reason=request.POST.get("reason", ""),
                payload=payload,
                ip_address=get_client_ip(request),
            )
            messages.success(request, f"Intervention directe Chef exécutée et tracée : {res}")
            return redirect("system_override")
        except (BusinessRuleError, InvalidOperation) as exc:
            messages.error(request, getattr(exc, "message", str(exc)))

    validated_invoices = Invoice.objects.select_related("customer").filter(status__in=[InvoiceStatus.PAID, InvoiceStatus.PARTIAL])[:40]
    credit_customers = Customer.objects.filter(type=CustomerType.GROS_CLIENT, is_active=True)
    return render(request, "gestion/override.html", {
        "validated_invoices": validated_invoices,
        "credit_customers": credit_customers,
    })


# ---------------------------------------------------------------------------
# 8. ADMINISTRATION & PARAMÈTRES (ADMIN & CHEF)
# ---------------------------------------------------------------------------
@role_required(RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)
def parametres_view(request):
    company = CompanySettings.get_solo()
    is_chef = request.user.role_code == RoleCode.CHEF_ENTREPRISE

    if request.method == "POST":
        action = request.POST.get("action")
        if action == "update_company":
            company.company_name = request.POST.get("company_name", company.company_name).strip()
            company.tagline = request.POST.get("tagline", company.tagline).strip()
            company.address = request.POST.get("address", company.address).strip()
            company.phone = request.POST.get("phone", company.phone).strip()
            company.email = request.POST.get("email", company.email).strip()
            company.nif = request.POST.get("nif", company.nif).strip()
            company.rccm = request.POST.get("rccm", company.rccm).strip()
            company.pdf_footer = request.POST.get("pdf_footer", company.pdf_footer).strip()
            company.alert_cooldown_hours = max(1, int(request.POST.get("alert_cooldown_hours", "12")))
            company.save()
            log_audit(request.user, "COMPANY_SETTINGS_UPDATED", "CompanySettings", company.pk, new_values={"company_name": company.company_name, "cooldown": company.alert_cooldown_hours}, ip_address=get_client_ip(request))
            messages.success(request, "Paramètres de l'entreprise enregistrés.")
            return redirect("parametres")

        if action == "create_product":
            try:
                cat = get_object_or_404(Category, pk=request.POST.get("category_id"))
                prod = Product.objects.create(
                    sku=request.POST.get("sku", "").strip().upper(),
                    name=request.POST.get("name", "").strip(),
                    category=cat,
                    unit=request.POST.get("unit", "Unité").strip(),
                    unit_price=Decimal(request.POST.get("unit_price", "0")),
                    stock_qty=Decimal(request.POST.get("stock_qty", "0")),
                    alert_threshold=Decimal(request.POST.get("alert_threshold", "10")),
                )
                log_audit(request.user, "PRODUCT_CREATED", "Product", prod.id, new_values={"sku": prod.sku, "unit_price": prod.unit_price}, ip_address=get_client_ip(request))
                messages.success(request, f"Article {prod.sku} — {prod.name} ajouté au catalogue.")
            except Exception as exc:
                messages.error(request, f"Impossible de créer l'article : {exc}")
            return redirect("parametres")

        if action == "update_product":
            prod = get_object_or_404(Product, pk=request.POST.get("product_id"))
            old = {"unit_price": prod.unit_price, "alert_threshold": prod.alert_threshold}
            prod.unit_price = Decimal(request.POST.get("unit_price", str(prod.unit_price)))
            prod.alert_threshold = Decimal(request.POST.get("alert_threshold", str(prod.alert_threshold)))
            prod.save(update_fields=["unit_price", "alert_threshold"])
            log_audit(request.user, "PRODUCT_UPDATED", "Product", prod.id, old_values=old, new_values={"unit_price": prod.unit_price, "alert_threshold": prod.alert_threshold}, ip_address=get_client_ip(request))
            messages.success(request, f"Tarif/seuil mis à jour pour {prod.sku}.")
            return redirect("parametres")

        if action == "create_user":
            role_code = request.POST.get("role_code")
            if role_code == RoleCode.CHEF_ENTREPRISE and not is_chef:
                raise PermissionDenied("Seul le Chef d'entreprise peut créer un compte Chef d'entreprise.")
            try:
                role = Role.objects.get(code=role_code)
                u = User.objects.create_user(
                    username=request.POST.get("username", "").strip().lower(),
                    full_name=request.POST.get("full_name", "").strip(),
                    email=request.POST.get("email", "").strip() or None,
                    role=role,
                    password=request.POST.get("password", ""),
                )
                log_audit(request.user, "USER_CREATED", "User", u.id, new_values={"username": u.username, "role": role.code}, ip_address=get_client_ip(request))
                messages.success(request, f"Compte {u.username} ({role.label}) créé.")
            except Exception as exc:
                messages.error(request, f"Erreur création utilisateur : {exc}")
            return redirect("parametres")

        if action == "toggle_user":
            target = get_object_or_404(User, pk=request.POST.get("user_id"))
            if target.role_code == RoleCode.CHEF_ENTREPRISE and not is_chef:
                raise PermissionDenied("L'Administrateur ne peut pas modifier un compte Chef d'entreprise.")
            if target.id == request.user.id:
                messages.error(request, "Vous ne pouvez pas désactiver votre propre compte.")
                return redirect("parametres")
            target.is_active = not target.is_active
            target.save(update_fields=["is_active"])
            log_audit(request.user, "USER_STATUS_TOGGLED", "User", target.id, new_values={"is_active": target.is_active}, ip_address=get_client_ip(request))
            messages.success(request, f"Statut du compte {target.username} mis à jour.")
            return redirect("parametres")

    return render(request, "gestion/parametres.html", {
        "company": company,
        "categories": Category.objects.all(),
        "products": Product.objects.select_related("category").all(),
        "users": User.objects.select_related("role").all(),
        "roles": Role.objects.all() if is_chef else Role.objects.exclude(code=RoleCode.CHEF_ENTREPRISE),
        "is_chef": is_chef,
    })


# ---------------------------------------------------------------------------
# 9. DOCUMENTS PDF (6) & EXPORT EXCEL
# ---------------------------------------------------------------------------
@role_required(RoleCode.FACTURIER, RoleCode.CAISSIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)
def pdf_invoice_view(request, pk):
    inv = get_object_or_404(Invoice.objects.select_related("customer", "created_by").prefetch_related("items"), pk=pk)
    fmt = request.GET.get("format", "A4")
    resp = HttpResponse(build_invoice_pdf(inv, page_format=fmt), content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="{inv.invoice_number}-{fmt}.pdf"'
    return resp


@role_required(RoleCode.CAISSIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)
def pdf_receipt_view(request, pk):
    inv = get_object_or_404(Invoice.objects.select_related("customer").prefetch_related("items", "payments"), pk=pk)
    resp = HttpResponse(build_receipt_and_exit_slip_pdf(inv), content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="RECU-{inv.invoice_number}.pdf"'
    return resp


@role_required(RoleCode.FACTURIER, RoleCode.CAISSIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)
def pdf_delivery_note_view(request, pk):
    delivery = get_object_or_404(Delivery.objects.select_related("invoice", "invoice__customer", "partner").prefetch_related("invoice__items"), pk=pk)
    resp = HttpResponse(build_delivery_note_pdf(delivery), content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="BL-{delivery.invoice.invoice_number}.pdf"'
    return resp


@role_required(RoleCode.CAISSIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)
def pdf_customer_statement_view(request, pk):
    customer = get_object_or_404(Customer, pk=pk)
    resp = HttpResponse(build_customer_statement_pdf(customer), content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="RELEVE-{customer.full_name[:20]}.pdf"'
    return resp


@role_required(RoleCode.CAISSIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)
def pdf_cash_closing_view(request, pk):
    session = get_object_or_404(CashSession.objects.select_related("cashier"), pk=pk)
    if request.user.role_code == RoleCode.CAISSIER and session.cashier_id != request.user.id:
        raise PermissionDenied("Vous ne pouvez consulter que vos propres clôtures de caisse.")
    resp = HttpResponse(build_cash_closing_pdf(session), content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="CLOTURE-{session.id}.pdf"'
    return resp


@role_required(RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)
def transport_commissions_export_view(request, partner_id):
    partner = get_object_or_404(DeliveryPartner, pk=partner_id)
    today = timezone.localdate()
    p_start = date.fromisoformat(request.GET.get("start") or today.replace(day=1).isoformat())
    p_end = date.fromisoformat(request.GET.get("end") or today.isoformat())
    deliveries = list(
        Delivery.objects.select_related("invoice", "invoice__customer", "partner")
        .filter(
            partner=partner,
            invoice__status__in=[InvoiceStatus.PAID, InvoiceStatus.PARTIAL],
            scheduled_date__gte=p_start,
            scheduled_date__lte=p_end,
        )
        .order_by("scheduled_date")
    )
    if request.GET.get("format") == "xlsx":
        data = export_commissions_xlsx(partner, deliveries, p_start, p_end)
        resp = HttpResponse(data, content_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
        resp["Content-Disposition"] = f'attachment; filename="commissions-{partner.name[:15]}-{p_start}.xlsx"'
        return resp
    data = build_transport_commissions_pdf(partner, deliveries, p_start, p_end)
    resp = HttpResponse(data, content_type="application/pdf")
    resp["Content-Disposition"] = f'inline; filename="commissions-{partner.name[:15]}-{p_start}.pdf"'
    return resp


# ---------------------------------------------------------------------------
# RECHERCHE GLOBALE (PALETTE CTRL+K) — FILTRÉE PAR RBAC
# ---------------------------------------------------------------------------
@login_required
def global_search_view(request):
    from django.db.models import Q

    q = (request.GET.get("q") or "").strip()
    role = request.user.role_code

    nav_defs = [
        ("Tableau de bord", "Synthèse direction & KPI", reverse("dashboard"), {RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE}),
        ("Facturation", "Créer une facture client", reverse("facturation"), {RoleCode.FACTURIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE}),
        ("Caisse & Clôtures", "Encaissements et sessions tiroir", reverse("caisse"), {RoleCode.CAISSIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE}),
        ("Clients & Crédits", "Portefeuille, plafonds et relevés", reverse("clients"), {RoleCode.FACTURIER, RoleCode.CAISSIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE}),
        ("Stocks & Dépôt", "Inventaire, entrées et seuils", reverse("stocks"), {RoleCode.FACTURIER, RoleCode.CAISSIER, RoleCode.GESTIONNAIRE_STOCK, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE}),
        ("Livraisons & Transport", "Courses partenaires et marges", reverse("livraisons"), {RoleCode.FACTURIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE}),
        ("Paramètres & Catalogue", "Société, articles et comptes", reverse("parametres"), {RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE}),
        ("Journal d'audit", "Traçabilité des opérations", reverse("audit_logs"), {RoleCode.CHEF_ENTREPRISE}),
        ("Corrections direction", "Override et ajustements contrôlés", reverse("system_override"), {RoleCode.CHEF_ENTREPRISE}),
    ]

    ql = q.lower()
    nav_results = [
        {"title": t, "subtitle": sub, "url": u, "badge": "Navigation"}
        for (t, sub, u, roles) in nav_defs
        if role in roles and (not ql or ql in t.lower() or ql in sub.lower())
    ][:6]

    invoices_res = []
    if role in {RoleCode.FACTURIER, RoleCode.CAISSIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE}:
        inv_qs = Invoice.objects.select_related("customer").order_by("-created_at")
        if q:
            inv_qs = inv_qs.filter(Q(invoice_number__icontains=q) | Q(customer__full_name__icontains=q))
        can_caisse = role in {RoleCode.CAISSIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE}
        for inv in inv_qs[:5]:
            url = reverse("caisse_invoice_detail", kwargs={"pk": inv.id}) if can_caisse else f"{reverse('facturation')}?q={inv.invoice_number}"
            invoices_res.append({
                "title": inv.invoice_number,
                "subtitle": inv.customer.full_name,
                "meta": f"{int(inv.total_amount):,} FCFA".replace(",", " "),
                "badge": inv.display_status,
                "url": url,
            })

    clients_res = []
    if role in {RoleCode.FACTURIER, RoleCode.CAISSIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE}:
        c_qs = Customer.objects.order_by("full_name")
        if q:
            c_qs = c_qs.filter(Q(full_name__icontains=q) | Q(phone__icontains=q))
        for c in c_qs[:5]:
            clients_res.append({
                "title": c.full_name,
                "subtitle": ("Entreprise" if c.type == CustomerType.GROS_CLIENT else "Client comptoir") + (f" · {c.phone}" if c.phone else ""),
                "meta": f"Encours {int(c.current_balance):,} FCFA".replace(",", " ") if c.current_balance > 0 else "Solde net",
                "url": f"{reverse('clients')}?q={c.full_name}",
            })

    products_res = []
    p_qs = Product.objects.filter(is_active=True).order_by("name")
    if q:
        p_qs = p_qs.filter(Q(name__icontains=q) | Q(sku__icontains=q))
    for p in p_qs[:5]:
        products_res.append({
            "title": p.name,
            "subtitle": f"{p.sku} · {int(p.unit_price):,} FCFA / {p.unit}".replace(",", " "),
            "meta": f"{float(p.stock_qty):g} {p.unit}",
            "low": p.stock_qty <= p.alert_threshold,
            "url": f"{reverse('stocks')}?q={p.sku}",
        })

    return JsonResponse({
        "query": q,
        "nav": nav_results,
        "invoices": invoices_res,
        "clients": clients_res,
        "products": products_res,
    })


# ---------------------------------------------------------------------------
# PWA : MANIFEST, SERVICE WORKER ET PAGE HORS LIGNE
# ---------------------------------------------------------------------------
def pwa_manifest_view(request):
    from django.templatetags.static import static

    manifest = {
        "name": "BâtiPro Négoce — Gestion de dépôt",
        "short_name": "BâtiPro",
        "description": "Gestion de dépôt, facturation, caisse, stocks et crédits chantier pour BâtiPro Négoce.",
        "lang": "fr",
        "start_url": "/",
        "scope": "/",
        "display": "standalone",
        "orientation": "any",
        "background_color": "#F3ECE1",
        "theme_color": "#16233E",
        "icons": [
            {"src": static("img/icons/icon-192.png"), "sizes": "192x192", "type": "image/png", "purpose": "any"},
            {"src": static("img/icons/icon-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "any"},
            {"src": static("img/icons/icon-maskable-512.png"), "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
        ],
    }
    resp = HttpResponse(json.dumps(manifest, ensure_ascii=False), content_type="application/manifest+json; charset=utf-8")
    resp["Cache-Control"] = "public, max-age=3600"
    return resp


def pwa_sw_view(request):
    from django.templatetags.static import static

    precache = [
        static("css/app.css"),
        static("js/htmx.min.js"),
        static("js/laterite-ui.js"),
        static("js/laterite-charts.js"),
        static("img/logo-batipro.svg"),
        static("img/favicon.svg"),
        "/offline/",
    ]
    sw_js = f"""const CACHE_NAME = 'batipro-laterite-v2';
const PRECACHE_URLS = {json.dumps(precache)};

self.addEventListener('install', (event) => {{
  event.waitUntil(
    caches.open(CACHE_NAME)
      .then((cache) => cache.addAll(PRECACHE_URLS))
      .then(() => self.skipWaiting())
  );
}});

self.addEventListener('activate', (event) => {{
  event.waitUntil(
    caches.keys().then((keys) =>
      Promise.all(keys.filter((k) => k !== CACHE_NAME).map((k) => caches.delete(k)))
    ).then(() => self.clients.claim())
  );
}});

self.addEventListener('fetch', (event) => {{
  const req = event.request;
  // Ne jamais intercepter ni mettre en file les POST/PUT/DELETE (intégrité financière)
  if (req.method !== 'GET') return;

  const url = new URL(req.url);
  if (url.origin !== self.location.origin) return;

  // Ressources statiques : cache-first avec rafraîchissement en arrière-plan
  if (url.pathname.startsWith('/static/')) {{
    event.respondWith(
      caches.match(req).then((cached) => {{
        const net = fetch(req).then((res) => {{
          if (res && res.ok) {{
            const clone = res.clone();
            caches.open(CACHE_NAME).then((c) => c.put(req, clone));
          }}
          return res;
        }}).catch(() => cached);
        return cached || net;
      }})
    );
    return;
  }}

  // Navigations HTML : réseau d'abord, repli sur /offline/ si réseau coupé
  if (req.mode === 'navigate') {{
    event.respondWith(
      fetch(req).catch(() => caches.match('/offline/'))
    );
  }}
}});
"""
    resp = HttpResponse(sw_js, content_type="application/javascript; charset=utf-8")
    resp["Cache-Control"] = "no-cache"
    resp["Service-Worker-Allowed"] = "/"
    return resp


def offline_view(request):
    return render(request, "gestion/offline.html", status=200)
