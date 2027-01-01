import hmac
from datetime import timedelta
from django.conf import settings
from django.http import HttpResponse
from django.shortcuts import get_object_or_404
from django.utils import timezone
from rest_framework import status
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import RefreshToken

from gestion.models import (
    AuditLog,
    CashSession,
    CashSessionStatus,
    Customer,
    Delivery,
    Invoice,
    RoleCode,
    StockMovement,
    User,
)
from gestion.permissions import make_role_permission
from gestion.serializers import (
    AuditLogSerializer,
    CashSessionSerializer,
    CloseCashSessionSerializer,
    CreateInvoiceSerializer,
    CreditSettlementInputSerializer,
    DeliverySerializer,
    DeliveryStatusInputSerializer,
    DirectOverrideSerializer,
    InventoryAdjustInputSerializer,
    InvoiceSerializer,
    LoginSerializer,
    OpenCashSessionSerializer,
    PartnerSettlementInputSerializer,
    PartnerSettlementSerializer,
    PayInvoiceSerializer,
    StockEntryInputSerializer,
    StockMovementSerializer,
)
from gestion.services.alerts import process_pending_alert_jobs
from gestion.services.audit import get_client_ip, log_audit
from gestion.services.cashier import (
    close_cash_session,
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
from gestion.services.pdfs import build_invoice_pdf
from gestion.services.transport import record_partner_settlement, update_delivery_status


def _err(exc: BusinessRuleError) -> Response:
    return Response(
        {"code": exc.code, "detail": exc.message, "details": exc.details},
        status=exc.http_status,
    )


class AuthLoginAPIView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        ser = LoginSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        username = ser.validated_data["username"].strip().lower()
        password = ser.validated_data["password"]

        user = User.objects.select_related("role").filter(username=username).first()
        if not user or not user.is_active:
            return Response({"detail": "Identifiants invalides ou compte désactivé."}, status=status.HTTP_401_UNAUTHORIZED)

        if user.is_locked():
            return Response(
                {"code": "ACCOUNT_LOCKED", "detail": "Compte temporairement verrouillé suite à 5 tentatives échouées."},
                status=status.HTTP_423_LOCKED,
            )

        if not user.check_password(password):
            user.failed_login_attempts += 1
            if user.failed_login_attempts >= settings.MAX_FAILED_LOGIN_ATTEMPTS:
                user.locked_until = timezone.now() + timedelta(minutes=settings.LOCKOUT_DURATION_MINUTES)
            user.save(update_fields=["failed_login_attempts", "locked_until"])
            return Response({"detail": "Identifiants invalides."}, status=status.HTTP_401_UNAUTHORIZED)

        user.failed_login_attempts = 0
        user.locked_until = None
        user.save(update_fields=["failed_login_attempts", "locked_until"])

        refresh = RefreshToken.for_user(user)
        refresh["role"] = user.role_code
        log_audit(user, "API_LOGIN_SUCCESS", "User", user.id, ip_address=get_client_ip(request))

        resp = Response({
            "access": str(refresh.access_token),
            "user": {
                "id": str(user.id),
                "username": user.username,
                "full_name": user.full_name,
                "role": user.role_code,
            },
        })
        resp.set_cookie(
            "refresh_token",
            str(refresh),
            httponly=True,
            secure=not settings.DEBUG,
            samesite="Strict",
            max_age=7 * 24 * 3600,
        )
        return resp


class AuthRefreshAPIView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        token_str = request.COOKIES.get("refresh_token") or request.data.get("refresh")
        if not token_str:
            return Response({"detail": "Refresh token manquant."}, status=status.HTTP_401_UNAUTHORIZED)
        try:
            old_refresh = RefreshToken(token_str)
            user = User.objects.select_related("role").get(pk=old_refresh["user_id"])
            if not user.is_active:
                old_refresh.blacklist()
                return Response({"detail": "Compte désactivé."}, status=status.HTTP_401_UNAUTHORIZED)
            old_refresh.blacklist()
            new_refresh = RefreshToken.for_user(user)
            new_refresh["role"] = user.role_code
            resp = Response({"access": str(new_refresh.access_token)})
            resp.set_cookie(
                "refresh_token",
                str(new_refresh),
                httponly=True,
                secure=not settings.DEBUG,
                samesite="Strict",
                max_age=7 * 24 * 3600,
            )
            return resp
        except (TokenError, User.DoesNotExist):
            return Response({"detail": "Refresh token invalide ou révoqué."}, status=status.HTTP_401_UNAUTHORIZED)


class AuthLogoutAPIView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        token_str = request.COOKIES.get("refresh_token") or request.data.get("refresh")
        if token_str:
            try:
                RefreshToken(token_str).blacklist()
            except TokenError:
                pass
        resp = Response({"detail": "Déconnecté."})
        resp.delete_cookie("refresh_token")
        return resp


class InvoiceListCreateAPIView(APIView):
    def get_permissions(self):
        if self.request.method == "POST":
            return [IsAuthenticated(), make_role_permission(RoleCode.FACTURIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)()]
        return [IsAuthenticated(), make_role_permission(RoleCode.FACTURIER, RoleCode.CAISSIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)()]

    def get(self, request):
        qs = Invoice.objects.select_related("customer", "created_by", "delivery__partner").prefetch_related("items")
        st = request.query_params.get("status")
        if st:
            qs = qs.filter(status=st)
        return Response(InvoiceSerializer(qs[:100], many=True).data)

    def post(self, request):
        ser = CreateInvoiceSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            inv = create_invoice(
                customer_id=ser.validated_data["customer_id"],
                items_data=ser.validated_data["items"],
                actor=request.user,
                delivery_data=ser.validated_data.get("delivery"),
                ip_address=get_client_ip(request),
            )
        except BusinessRuleError as exc:
            return _err(exc)
        return Response(InvoiceSerializer(inv).data, status=status.HTTP_201_CREATED)


class InvoicePdfAPIView(APIView):
    permission_classes = [IsAuthenticated, make_role_permission(RoleCode.FACTURIER, RoleCode.CAISSIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)]

    def get(self, request, pk):
        inv = get_object_or_404(Invoice.objects.select_related("customer", "created_by").prefetch_related("items"), pk=pk)
        fmt = request.query_params.get("format", "A4")
        pdf_bytes = build_invoice_pdf(inv, page_format=fmt)
        resp = HttpResponse(pdf_bytes, content_type="application/pdf")
        resp["Content-Disposition"] = f'inline; filename="{inv.invoice_number}.pdf"'
        return resp


class InvoiceCancelAPIView(APIView):
    permission_classes = [IsAuthenticated, make_role_permission(RoleCode.FACTURIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)]

    def post(self, request, pk):
        try:
            inv = cancel_invoice(pk, request.data.get("reason", ""), request.user, ip_address=get_client_ip(request))
        except BusinessRuleError as exc:
            return _err(exc)
        return Response(InvoiceSerializer(inv).data)


class CashSessionOpenAPIView(APIView):
    permission_classes = [IsAuthenticated, make_role_permission(RoleCode.CAISSIER, RoleCode.CHEF_ENTREPRISE)]

    def post(self, request):
        ser = OpenCashSessionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            sess = open_cash_session(request.user, ser.validated_data["opening_float"], ip_address=get_client_ip(request))
        except BusinessRuleError as exc:
            return _err(exc)
        return Response(CashSessionSerializer(sess).data, status=status.HTTP_201_CREATED)


class CashSessionCloseAPIView(APIView):
    permission_classes = [IsAuthenticated, make_role_permission(RoleCode.CAISSIER, RoleCode.CHEF_ENTREPRISE)]

    def post(self, request):
        ser = CloseCashSessionSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        sess_id = ser.validated_data.get("session_id")
        if not sess_id:
            s = get_open_session(request.user)
            if not s:
                return Response({"detail": "Aucune session de caisse ouverte."}, status=status.HTTP_400_BAD_REQUEST)
            sess_id = s.id
        try:
            sess = close_cash_session(sess_id, ser.validated_data["counted_cash"], request.user, ser.validated_data.get("notes", ""), ip_address=get_client_ip(request))
        except BusinessRuleError as exc:
            return _err(exc)
        return Response(CashSessionSerializer(sess).data)


class InvoicePayAPIView(APIView):
    permission_classes = [IsAuthenticated, make_role_permission(RoleCode.CAISSIER, RoleCode.CHEF_ENTREPRISE)]

    def post(self, request, pk):
        ser = PayInvoiceSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        try:
            inv, payment = pay_invoice(
                invoice_id=pk,
                method=d["method"],
                amount_paid=d["amount_paid"],
                cashier=request.user,
                cash_tendered=d.get("cash_tendered"),
                operator_name=d.get("operator_name", ""),
                transaction_ref=d.get("transaction_ref", ""),
                allow_credit=d.get("allow_credit", False) or d["method"] == "CREDIT",
                ip_address=get_client_ip(request),
            )
        except BusinessRuleError as exc:
            return _err(exc)
        return Response({
            "invoice": InvoiceSerializer(inv).data,
            "payment_id": str(payment.id) if payment else None,
            "change_given": str(payment.change_given) if payment else "0.00",
        })


class CustomerStatementAPIView(APIView):
    permission_classes = [IsAuthenticated, make_role_permission(RoleCode.CAISSIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)]

    def get(self, request, pk):
        customer = get_object_or_404(Customer, pk=pk)
        invs = customer.invoices.exclude(status="CANCELLED").order_by("-created_at")
        return Response({
            "customer_id": str(customer.id),
            "full_name": customer.full_name,
            "type": customer.type,
            "credit_allowed": customer.credit_allowed,
            "credit_limit": str(customer.credit_limit),
            "current_balance": str(customer.current_balance),
            "available_credit": str(customer.available_credit),
            "invoices": InvoiceSerializer(invs, many=True).data,
        })


class CustomerSettlementAPIView(APIView):
    permission_classes = [IsAuthenticated, make_role_permission(RoleCode.CAISSIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)]

    def post(self, request, pk):
        ser = CreditSettlementInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        try:
            inv, pay = settle_customer_credit(
                customer_id=pk,
                invoice_id=d["invoice_id"],
                method=d["method"],
                amount=d["amount"],
                actor=request.user,
                operator_name=d.get("operator_name", ""),
                transaction_ref=d.get("transaction_ref", ""),
                ip_address=get_client_ip(request),
            )
        except BusinessRuleError as exc:
            return _err(exc)
        return Response({"invoice": InvoiceSerializer(inv).data, "payment_id": str(pay.id)}, status=status.HTTP_201_CREATED)


class StockEntryAPIView(APIView):
    permission_classes = [IsAuthenticated, make_role_permission(RoleCode.GESTIONNAIRE_STOCK, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)]

    def post(self, request):
        ser = StockEntryInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        try:
            mv = record_supplier_entry(
                product_id=d["product_id"],
                quantity=d["quantity"],
                supplier_name=d["supplier_name"],
                reference_id=d["reference_id"],
                actor=request.user,
                reason=d.get("reason", ""),
                ip_address=get_client_ip(request),
            )
        except BusinessRuleError as exc:
            return _err(exc)
        return Response(StockMovementSerializer(mv).data, status=status.HTTP_201_CREATED)


class StockInventoryAdjustAPIView(APIView):
    permission_classes = [IsAuthenticated, make_role_permission(RoleCode.GESTIONNAIRE_STOCK, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)]

    def post(self, request):
        ser = InventoryAdjustInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        try:
            mv = record_inventory_adjustment(
                product_id=d["product_id"],
                counted_qty=d["counted_qty"],
                reason=d["reason"],
                actor=request.user,
                reference_id=d.get("reference_id", "INV-PHYSIQUE"),
                ip_address=get_client_ip(request),
            )
        except BusinessRuleError as exc:
            return _err(exc)
        return Response(StockMovementSerializer(mv).data, status=status.HTTP_201_CREATED)


class StockMovementsListAPIView(APIView):
    permission_classes = [IsAuthenticated, make_role_permission(RoleCode.GESTIONNAIRE_STOCK, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)]

    def get(self, request):
        qs = StockMovement.objects.select_related("product", "created_by")[:150]
        return Response(StockMovementSerializer(qs, many=True).data)


class DeliveriesListAPIView(APIView):
    permission_classes = [IsAuthenticated, make_role_permission(RoleCode.FACTURIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)]

    def get(self, request):
        qs = Delivery.objects.select_related("invoice", "invoice__customer", "partner")[:150]
        return Response(DeliverySerializer(qs, many=True).data)


class DeliveryStatusUpdateAPIView(APIView):
    permission_classes = [IsAuthenticated, make_role_permission(RoleCode.FACTURIER, RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)]

    def patch(self, request, pk):
        ser = DeliveryStatusInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        try:
            d = update_delivery_status(pk, ser.validated_data["status"], request.user, ip_address=get_client_ip(request))
        except BusinessRuleError as exc:
            return _err(exc)
        return Response(DeliverySerializer(d).data)


class PartnerSettlementAPIView(APIView):
    permission_classes = [IsAuthenticated, make_role_permission(RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)]

    def post(self, request):
        ser = PartnerSettlementInputSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        try:
            st = record_partner_settlement(
                partner_id=d["partner_id"],
                period_start=d["period_start"],
                period_end=d["period_end"],
                payment_method=d["payment_method"],
                payment_ref=d.get("payment_ref", ""),
                actor=request.user,
                ip_address=get_client_ip(request),
            )
        except BusinessRuleError as exc:
            return _err(exc)
        return Response(PartnerSettlementSerializer(st).data, status=status.HTTP_201_CREATED)


class ReportsDashboardAPIView(APIView):
    permission_classes = [IsAuthenticated, make_role_permission(RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)]

    def get(self, request):
        data = get_direction_dashboard_data()
        return Response({
            "ca_day": str(data["ca_day"]),
            "ca_week": str(data["ca_week"]),
            "ca_month": str(data["ca_month"]),
            "invoices_emitted_month": data["invoices_emitted_month"],
            "invoices_paid_month": data["invoices_paid_month"],
            "invoices_pending_now": data["invoices_pending_now"],
            "total_receivables": str(data["total_receivables"]),
            "partner_due_now": str(data["partner_due_now"]),
            "transport_company_net": str(data["transport_company_net"]),
            "stock_total_value": str(data["stock_total_value"]),
            "low_stock_count": len(data["low_stock_products"]),
            "out_of_stock_count": data["out_of_stock_count"],
        })


class ReportsTreasuryAPIView(APIView):
    permission_classes = [IsAuthenticated, make_role_permission(RoleCode.ADMIN, RoleCode.CHEF_ENTREPRISE)]

    def get(self, request):
        data = get_direction_dashboard_data()
        return Response({
            "treasury_by_method": {k: str(v) for k, v in data["treasury_by_method"].items()},
            "treasury_total_month": str(data["treasury_total_month"]),
            "partner_funds_isolated_due": str(data["partner_due_now"]),
            "total_receivables": str(data["total_receivables"]),
        })


class SystemDirectOverrideAPIView(APIView):
    permission_classes = [IsAuthenticated, make_role_permission(RoleCode.CHEF_ENTREPRISE)]

    def post(self, request):
        ser = DirectOverrideSerializer(data=request.data)
        ser.is_valid(raise_exception=True)
        d = ser.validated_data
        try:
            res = execute_direct_override(
                actor=request.user,
                confirm_password=d["confirm_password"],
                target_type=d["target_type"],
                target_id=str(d["target_id"]),
                operation=d["operation"],
                reason=d["reason"],
                payload=d.get("payload", {}),
                ip_address=get_client_ip(request),
            )
        except BusinessRuleError as exc:
            return _err(exc)
        return Response({"status": "OVERRIDE_APPLIED", "result": res})


class AuditLogsAPIView(APIView):
    permission_classes = [IsAuthenticated, make_role_permission(RoleCode.CHEF_ENTREPRISE)]

    def get(self, request):
        qs = AuditLog.objects.select_related("user")
        action = request.query_params.get("action")
        if action:
            qs = qs.filter(action__icontains=action)
        return Response(AuditLogSerializer(qs[:200], many=True).data)


class InternalProcessAlertsAPIView(APIView):
    # This endpoint authenticates exclusively with CRON_SECRET, not with user JWTs.
    authentication_classes = []
    permission_classes = [AllowAny]

    def _check_secret(self, request):
        auth = request.headers.get("Authorization", "")
        if auth.startswith("Bearer "):
            secret = auth[len("Bearer "):].strip()
        else:
            secret = request.query_params.get("secret", "")
        expected = settings.CRON_SECRET or ""
        return bool(secret and expected) and hmac.compare_digest(secret.encode(), expected.encode())

    def get(self, request):
        if not self._check_secret(request):
            return Response({"detail": "Non autorisé."}, status=status.HTTP_403_FORBIDDEN)
        return Response(process_pending_alert_jobs())

    def post(self, request):
        if not self._check_secret(request):
            return Response({"detail": "Non autorisé."}, status=status.HTTP_403_FORBIDDEN)
        return Response(process_pending_alert_jobs())
