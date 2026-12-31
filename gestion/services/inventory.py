from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction
from gestion.models import Product, StockMovement, StockMovementType
from gestion.services.alerts import schedule_post_commit_alert
from gestion.services.audit import log_audit
from gestion.services.exceptions import BusinessRuleError, InsufficientStockError


@transaction.atomic
def record_supplier_entry(
    product_id,
    quantity: Decimal,
    supplier_name: str,
    reference_id: str,
    actor,
    reason: str = "",
    ip_address: str | None = None,
) -> StockMovement:
    qty = Decimal(str(quantity)).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    if qty <= Decimal("0.000"):
        raise BusinessRuleError("La quantité reçue doit être strictement positive.")
    if not (supplier_name or "").strip():
        raise BusinessRuleError("Le nom du fournisseur est obligatoire.")
    if not (reference_id or "").strip():
        raise BusinessRuleError("Le numéro de bon de livraison fournisseur est obligatoire.")

    product = Product.objects.select_for_update().get(pk=product_id)
    qty_before = product.stock_qty
    qty_after = (qty_before + qty).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    product.stock_qty = qty_after
    # Re-arm alert if stock rises strictly above threshold (CDCT §5.1)
    if qty_after > product.alert_threshold:
        product.alert_armed = True
    product.save(update_fields=["stock_qty", "alert_armed"])

    movement = StockMovement.objects.create(
        product=product,
        type=StockMovementType.IN_SUPPLIER,
        qty_delta=qty,
        qty_before=qty_before,
        qty_after=qty_after,
        reference_id=reference_id.strip(),
        supplier_name=supplier_name.strip(),
        reason=(reason or f"Réception fournisseur {supplier_name.strip()}").strip(),
        created_by=actor,
    )

    log_audit(
        user=actor,
        action="STOCK_SUPPLIER_ENTRY",
        entity_type="Product",
        entity_id=product.id,
        old_values={"stock_qty": qty_before},
        new_values={
            "sku": product.sku,
            "stock_qty": qty_after,
            "qty_added": qty,
            "supplier": supplier_name.strip(),
            "bl_ref": reference_id.strip(),
        },
        ip_address=ip_address,
    )
    return movement


@transaction.atomic
def record_inventory_adjustment(
    product_id,
    counted_qty: Decimal,
    reason: str,
    actor,
    reference_id: str = "INV-PHYSIQUE",
    ip_address: str | None = None,
) -> StockMovement:
    reason_clean = (reason or "").strip()
    if len(reason_clean) < 5:
        raise BusinessRuleError("Un motif explicite (minimum 5 caractères) est obligatoire pour tout ajustement d'inventaire.")

    counted = Decimal(str(counted_qty)).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    if counted < Decimal("0.000"):
        raise InsufficientStockError("La quantité comptée en inventaire ne peut pas être négative.")

    product = Product.objects.select_for_update().get(pk=product_id)
    qty_before = product.stock_qty
    delta = (counted - qty_before).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
    if delta == Decimal("0.000"):
        raise BusinessRuleError("Aucun écart détecté entre le stock théorique et le stock compté.")

    product.stock_qty = counted
    if counted > product.alert_threshold:
        product.alert_armed = True
    product.save(update_fields=["stock_qty", "alert_armed"])

    movement = StockMovement.objects.create(
        product=product,
        type=StockMovementType.ADJUSTMENT,
        qty_delta=delta,
        qty_before=qty_before,
        qty_after=counted,
        reference_id=(reference_id or "INV-PHYSIQUE").strip(),
        reason=reason_clean,
        created_by=actor,
    )

    if delta < Decimal("0.000") and counted <= product.alert_threshold:
        schedule_post_commit_alert(product.id, counted, product.alert_threshold)

    log_audit(
        user=actor,
        action="STOCK_INVENTORY_ADJUSTMENT",
        entity_type="Product",
        entity_id=product.id,
        old_values={"stock_qty": qty_before},
        new_values={"sku": product.sku, "stock_qty": counted, "qty_delta": delta, "reason": reason_clean},
        ip_address=ip_address,
    )
    return movement
