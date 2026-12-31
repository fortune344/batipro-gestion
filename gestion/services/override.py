from decimal import Decimal
from django.db import connection, transaction
from django.utils import timezone
from gestion.models import (
    Customer,
    Invoice,
    InvoiceStatus,
    Product,
    RoleCode,
    StockMovement,
    StockMovementType,
)
from gestion.services.audit import log_audit
from gestion.services.exceptions import BusinessRuleError


@transaction.atomic
def execute_direct_override(
    actor,
    confirm_password: str,
    target_type: str,
    target_id: str,
    operation: str,
    reason: str,
    payload: dict | None = None,
    ip_address: str | None = None,
) -> dict:
    """
    CDCT §3.1 & §4.2:
    Exclusive to CHEF_ENTREPRISE with mandatory password re-verification,
    PostgreSQL SET LOCAL app.privileged = 'CHEF_ENTREPRISE', and forced AuditLog.
    """
    if not actor or actor.role_code != RoleCode.CHEF_ENTREPRISE:
        raise BusinessRuleError("Intervention directe réservée exclusivement au Chef d'entreprise.", http_status=403)
    if not confirm_password or not actor.check_password(confirm_password):
        raise BusinessRuleError("Mot de passe de confirmation invalide (double confirmation requise).", http_status=403)
    reason_clean = (reason or "").strip()
    if len(reason_clean) < 10:
        raise BusinessRuleError("Le motif de l'intervention directe doit contenir au moins 10 caractères.")

    payload = payload or {}

    if connection.vendor == "postgresql":
        with connection.cursor() as cursor:
            cursor.execute("SET LOCAL app.privileged = %s", ["CHEF_ENTREPRISE"])

    result = {}
    if target_type == "Invoice" and operation == "CREDIT_NOTE_CANCEL":
        invoice = Invoice.objects.select_for_update().select_related("customer").get(pk=target_id)
        old_vals = {
            "status": invoice.status,
            "balance_due": invoice.balance_due,
            "paid_amount": invoice.paid_amount,
        }
        # Restock items if invoice was validated (PAID or PARTIAL)
        restock = bool(payload.get("restock", True))
        if invoice.status in (InvoiceStatus.PAID, InvoiceStatus.PARTIAL) and restock:
            for item in invoice.items.select_related("product").all():
                prod = Product.objects.select_for_update().get(pk=item.product_id)
                before = prod.stock_qty
                after = (before + item.quantity).quantize(Decimal("0.001"))
                prod.stock_qty = after
                if after > prod.alert_threshold:
                    prod.alert_armed = True
                prod.save(update_fields=["stock_qty", "alert_armed"])
                StockMovement.objects.create(
                    product=prod,
                    type=StockMovementType.RETURN,
                    qty_delta=item.quantity,
                    qty_before=before,
                    qty_after=after,
                    reference_id=f"AVOIR-{invoice.invoice_number}",
                    reason=f"Avoir / Annulation privilégiée Chef : {reason_clean}",
                    created_by=actor,
                )
        if invoice.balance_due > Decimal("0.00"):
            cust = Customer.objects.select_for_update().get(pk=invoice.customer_id)
            cust.current_balance = max(Decimal("0.00"), cust.current_balance - invoice.balance_due)
            cust.save(update_fields=["current_balance"])

        invoice.status = InvoiceStatus.CANCELLED
        invoice.balance_due = Decimal("0.00")
        invoice.cancel_reason = f"[AVOIR CHEF] {reason_clean}"
        invoice.cancelled_by = actor
        invoice.cancelled_at = timezone.now()
        invoice.save(update_fields=["status", "balance_due", "cancel_reason", "cancelled_by", "cancelled_at"])
        result = {"invoice_number": invoice.invoice_number, "new_status": invoice.status, "restocked": restock}

        log_audit(
            user=actor,
            action="CHEF_DIRECT_OVERRIDE_INVOICE_AVOIR",
            entity_type="Invoice",
            entity_id=invoice.id,
            old_values=old_vals,
            new_values={"status": invoice.status, "reason": reason_clean, "restocked": restock},
            ip_address=ip_address,
        )

    elif target_type == "Customer" and operation == "ADJUST_BALANCE":
        new_bal = Decimal(str(payload.get("new_balance", "0"))).quantize(Decimal("0.01"))
        if new_bal < Decimal("0.00"):
            raise BusinessRuleError("Le solde client ne peut pas être négatif.")
        cust = Customer.objects.select_for_update().get(pk=target_id)
        old_bal = cust.current_balance
        cust.current_balance = new_bal
        cust.save(update_fields=["current_balance"])
        result = {"customer": cust.full_name, "old_balance": str(old_bal), "new_balance": str(new_bal)}
        log_audit(
            user=actor,
            action="CHEF_DIRECT_OVERRIDE_CUSTOMER_BALANCE",
            entity_type="Customer",
            entity_id=cust.id,
            old_values={"current_balance": old_bal},
            new_values={"current_balance": new_bal, "reason": reason_clean},
            ip_address=ip_address,
        )
    else:
        raise BusinessRuleError("Opération d'intervention directe non reconnue.")

    return result
