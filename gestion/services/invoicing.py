from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction
from django.utils import timezone
from gestion.models import (
    Customer,
    Delivery,
    DeliveryPartner,
    DeliveryStatus,
    Invoice,
    InvoiceItem,
    InvoiceSequence,
    InvoiceStatus,
    Product,
    StockMovement,
    StockMovementType,
)
from gestion.services.audit import log_audit
from gestion.services.exceptions import BusinessRuleError, InsufficientStockError, InvalidStateError
from gestion.services.transport import calculate_commission

TWO_PLACES = Decimal("0.01")


def next_invoice_number(year: int | None = None) -> str:
    """Concurrency-safe gapless sequential invoice number: FAC-2027-00001."""
    if year is None:
        year = timezone.localtime(timezone.now()).year
    seq, _ = InvoiceSequence.objects.select_for_update().get_or_create(
        year=year, defaults={"last_number": 0}
    )
    seq.last_number += 1
    seq.save(update_fields=["last_number"])
    return f"FAC-{year}-{seq.last_number:05d}"


@transaction.atomic
def create_invoice(
    customer_id,
    items_data: list[dict],
    actor,
    delivery_data: dict | None = None,
    ip_address: str | None = None,
) -> Invoice:
    """
    Step 1 (Poste Facturation):
    - Verifies stock availability in real time without decrementing stock.
    - Generates sequential invoice number FAC-YYYY-00001 with status PENDING.
    - Optionally attaches Delivery with exact Decimal commission snapshot.
    """
    if not items_data:
        raise BusinessRuleError("Une facture doit contenir au moins un article.")

    customer = Customer.objects.get(pk=customer_id, is_active=True)

    # Aggregate requested qty per product to validate real-time stock accurately
    requested_by_product: dict = {}
    for row in items_data:
        pid = row["product_id"]
        qty = Decimal(str(row["quantity"]))
        if qty <= Decimal("0.000"):
            raise BusinessRuleError("La quantité doit être strictement supérieure à 0.")
        requested_by_product[pid] = requested_by_product.get(pid, Decimal("0.000")) + qty

    products = {
        str(p.id): p
        for p in Product.objects.filter(id__in=list(requested_by_product.keys()), is_active=True)
    }

    for pid, total_qty in requested_by_product.items():
        prod = products.get(str(pid))
        if not prod:
            raise BusinessRuleError(f"Article introuvable ou inactif ({pid}).")
        if prod.stock_qty < total_qty:
            raise InsufficientStockError(
                f"Stock insuffisant pour {prod.name} : demandé {total_qty} {prod.unit}, disponible {prod.stock_qty} {prod.unit}.",
                details={"product_id": str(prod.id), "available": str(prod.stock_qty), "requested": str(total_qty)},
            )

    subtotal_goods = Decimal("0.00")
    line_specs = []
    for row in items_data:
        prod = products[str(row["product_id"])]
        qty = Decimal(str(row["quantity"])).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
        line_total = (qty * prod.unit_price).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        subtotal_goods += line_total
        line_specs.append((prod, qty, line_total))

    delivery_fee = Decimal("0.00")
    partner = None
    if delivery_data and delivery_data.get("enabled"):
        delivery_fee = Decimal(str(delivery_data.get("fee", "0"))).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        if delivery_fee <= Decimal("0.00"):
            raise BusinessRuleError("Les frais de livraison doivent être supérieurs à 0 FCFA.")
        if not delivery_data.get("delivery_address", "").strip():
            raise BusinessRuleError("L'adresse de livraison est obligatoire.")
        if not delivery_data.get("site_contact", "").strip():
            raise BusinessRuleError("Le contact sur chantier est obligatoire.")
        partner_id = delivery_data.get("partner_id")
        partner = (
            DeliveryPartner.objects.get(pk=partner_id, is_active=True)
            if partner_id
            else DeliveryPartner.objects.filter(is_active=True).first()
        )
        if not partner:
            raise BusinessRuleError("Aucun partenaire transport actif n'est configuré.")

    total_amount = (subtotal_goods + delivery_fee).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    inv_number = next_invoice_number()

    invoice = Invoice.objects.create(
        invoice_number=inv_number,
        customer=customer,
        created_by=actor,
        status=InvoiceStatus.PENDING,
        subtotal_goods=subtotal_goods,
        delivery_fee=delivery_fee,
        total_amount=total_amount,
        paid_amount=Decimal("0.00"),
        balance_due=total_amount,
    )

    for prod, qty, line_total in line_specs:
        InvoiceItem.objects.create(
            invoice=invoice,
            product=prod,
            product_name_snapshot=prod.name,
            product_sku_snapshot=prod.sku,
            unit_snapshot=prod.unit,
            quantity=qty,
            unit_price_snapshot=prod.unit_price,
            line_total=line_total,
        )

    if partner is not None:
        partner_comm, company_net = calculate_commission(delivery_fee, partner.default_commission_rate)
        Delivery.objects.create(
            invoice=invoice,
            partner=partner,
            delivery_address=delivery_data["delivery_address"].strip(),
            site_contact=delivery_data["site_contact"].strip(),
            scheduled_date=delivery_data.get("scheduled_date") or timezone.localdate(),
            status=DeliveryStatus.PENDING,
            fee_billed_to_client=delivery_fee,
            partner_rate_snapshot=partner.default_commission_rate,
            partner_commission_amount=partner_comm,
            company_net_amount=company_net,
        )

    log_audit(
        user=actor,
        action="INVOICE_CREATED",
        entity_type="Invoice",
        entity_id=invoice.id,
        new_values={
            "invoice_number": invoice.invoice_number,
            "customer": customer.full_name,
            "subtotal_goods": subtotal_goods,
            "delivery_fee": delivery_fee,
            "total_amount": total_amount,
            "has_delivery": partner is not None,
        },
        ip_address=ip_address,
    )
    return invoice


@transaction.atomic
def cancel_invoice(invoice_id, reason: str, actor, ip_address: str | None = None) -> Invoice:
    """
    Cancels a PENDING invoice (no stock movement).
    Validated invoices cannot be cancelled via standard cancellation — they require Chef privileged override / credit note.
    """
    reason_clean = (reason or "").strip()
    if len(reason_clean) < 5:
        raise BusinessRuleError("Un motif d'annulation (au moins 5 caractères) est obligatoire.")

    invoice = Invoice.objects.select_for_update().get(pk=invoice_id)
    if invoice.status != InvoiceStatus.PENDING:
        raise InvalidStateError(
            "Seule une facture en attente de paiement peut être annulée directement. "
            "Pour une facture déjà validée, passez par une écriture d'avoir ou l'intervention du Chef d'entreprise."
        )

    old_status = invoice.status
    invoice.status = InvoiceStatus.CANCELLED
    invoice.balance_due = Decimal("0.00")
    invoice.cancel_reason = reason_clean
    invoice.cancelled_by = actor
    invoice.cancelled_at = timezone.now()
    invoice.save(update_fields=["status", "balance_due", "cancel_reason", "cancelled_by", "cancelled_at"])

    log_audit(
        user=actor,
        action="INVOICE_CANCELLED",
        entity_type="Invoice",
        entity_id=invoice.id,
        old_values={"status": old_status},
        new_values={"status": InvoiceStatus.CANCELLED, "reason": reason_clean},
        ip_address=ip_address,
    )
    return invoice
