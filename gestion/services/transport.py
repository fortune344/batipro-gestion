from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from gestion.models import (
    Delivery,
    DeliveryPartner,
    DeliveryStatus,
    InvoiceStatus,
    PartnerSettlement,
)
from gestion.services.audit import log_audit
from gestion.services.exceptions import BusinessRuleError, InvalidStateError


TWO_PLACES = Decimal("0.01")


def calculate_commission(delivery_fee: Decimal, rate: Decimal) -> tuple[Decimal, Decimal]:
    """
    CDCT §3.2 exact Decimal formulas:
    partner_commission_amount = ROUND(delivery_fee * R, 2) with ROUND_HALF_UP
    company_net_amount = delivery_fee - partner_commission_amount
    """
    fee = Decimal(str(delivery_fee)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    r = Decimal(str(rate))
    if fee < Decimal("0.00"):
        raise BusinessRuleError("Les frais de livraison ne peuvent pas être négatifs.")
    if r < Decimal("0.0000") or r > Decimal("1.0000"):
        raise BusinessRuleError("Le taux de commission doit être compris entre 0 et 1.")
    partner_commission = (fee * r).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    company_net = (fee - partner_commission).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    return partner_commission, company_net


def get_partner_balance_due(partner: DeliveryPartner) -> Decimal:
    """CDCT §3.2: sum of partner_commission_amount for PAID/PARTIAL invoices with settlement_id IS NULL."""
    agg = Delivery.objects.filter(
        partner=partner,
        settlement__isnull=True,
        invoice__status__in=[InvoiceStatus.PAID, InvoiceStatus.PARTIAL],
    ).aggregate(total=Sum("partner_commission_amount"))
    return agg["total"] or Decimal("0.00")


@transaction.atomic
def update_delivery_status(delivery_id, new_status: str, actor, ip_address: str | None = None) -> Delivery:
    delivery = Delivery.objects.select_for_update().select_related("invoice").get(pk=delivery_id)
    if new_status not in DeliveryStatus.values:
        raise BusinessRuleError("Statut de livraison invalide.")
    if delivery.invoice.status == InvoiceStatus.CANCELLED:
        raise InvalidStateError("Impossible de modifier la livraison d'une facture annulée.")
    old_status = delivery.status
    delivery.status = new_status
    if new_status == DeliveryStatus.DELIVERED and not delivery.delivered_at:
        delivery.delivered_at = timezone.now()
    delivery.save(update_fields=["status", "delivered_at"])
    log_audit(
        user=actor,
        action="DELIVERY_STATUS_UPDATED",
        entity_type="Delivery",
        entity_id=delivery.id,
        old_values={"status": old_status},
        new_values={"status": new_status, "invoice_number": delivery.invoice.invoice_number},
        ip_address=ip_address,
    )
    return delivery


@transaction.atomic
def record_partner_settlement(
    partner_id,
    period_start,
    period_end,
    payment_method: str,
    payment_ref: str,
    actor,
    delivery_ids: list | None = None,
    ip_address: str | None = None,
) -> PartnerSettlement:
    partner = DeliveryPartner.objects.select_for_update().get(pk=partner_id)
    qs = Delivery.objects.select_for_update().filter(
        partner=partner,
        settlement__isnull=True,
        invoice__status__in=[InvoiceStatus.PAID, InvoiceStatus.PARTIAL],
    )
    if delivery_ids:
        qs = qs.filter(id__in=delivery_ids)
    else:
        qs = qs.filter(scheduled_date__gte=period_start, scheduled_date__lte=period_end)

    deliveries = list(qs)
    if not deliveries:
        raise BusinessRuleError("Aucune livraison validée en attente de reversement sur cette période.")

    total_paid = sum((d.partner_commission_amount for d in deliveries), Decimal("0.00")).quantize(TWO_PLACES)
    settlement = PartnerSettlement.objects.create(
        partner=partner,
        period_start=period_start,
        period_end=period_end,
        total_amount_paid=total_paid,
        payment_method=payment_method,
        payment_ref=payment_ref.strip(),
        recorded_by=actor,
    )
    for d in deliveries:
        d.settlement = settlement
        d.save(update_fields=["settlement"])

    log_audit(
        user=actor,
        action="PARTNER_SETTLEMENT_RECORDED",
        entity_type="PartnerSettlement",
        entity_id=settlement.id,
        new_values={
            "partner": partner.name,
            "total_amount_paid": total_paid,
            "deliveries_count": len(deliveries),
            "payment_method": payment_method,
            "payment_ref": payment_ref,
        },
        ip_address=ip_address,
    )
    return settlement
