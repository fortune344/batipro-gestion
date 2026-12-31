from decimal import Decimal
from rest_framework import serializers
from gestion.models import (
    AuditLog,
    CashSession,
    Customer,
    Delivery,
    DeliveryPartner,
    Invoice,
    InvoiceItem,
    PartnerSettlement,
    Payment,
    Product,
    StockMovement,
)


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField(max_length=64)
    password = serializers.CharField(write_only=True)


class InvoiceItemInputSerializer(serializers.Serializer):
    product_id = serializers.UUIDField()
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0.001"))


class DeliveryInputSerializer(serializers.Serializer):
    enabled = serializers.BooleanField(default=True)
    partner_id = serializers.UUIDField(required=False, allow_null=True)
    delivery_address = serializers.CharField(max_length=255)
    site_contact = serializers.CharField(max_length=120)
    scheduled_date = serializers.DateField(required=False)
    fee = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))


class CreateInvoiceSerializer(serializers.Serializer):
    customer_id = serializers.UUIDField()
    items = InvoiceItemInputSerializer(many=True, min_length=1)
    delivery = DeliveryInputSerializer(required=False, allow_null=True)


class InvoiceItemSerializer(serializers.ModelSerializer):
    class Meta:
        model = InvoiceItem
        fields = ["id", "product_id", "product_sku_snapshot", "product_name_snapshot", "unit_snapshot", "quantity", "unit_price_snapshot", "line_total"]


class DeliverySerializer(serializers.ModelSerializer):
    partner_name = serializers.CharField(source="partner.name", read_only=True)
    invoice_number = serializers.CharField(source="invoice.invoice_number", read_only=True)
    customer_name = serializers.CharField(source="invoice.customer.full_name", read_only=True)

    class Meta:
        model = Delivery
        fields = [
            "id", "invoice_id", "invoice_number", "customer_name", "partner_id", "partner_name",
            "delivery_address", "site_contact", "scheduled_date", "status",
            "fee_billed_to_client", "partner_rate_snapshot", "partner_commission_amount",
            "company_net_amount", "settlement_id", "created_at", "delivered_at",
        ]


class InvoiceSerializer(serializers.ModelSerializer):
    customer_name = serializers.CharField(source="customer.full_name", read_only=True)
    created_by_name = serializers.CharField(source="created_by.full_name", read_only=True)
    display_status = serializers.CharField(read_only=True)
    items = InvoiceItemSerializer(many=True, read_only=True)
    delivery = DeliverySerializer(read_only=True)

    class Meta:
        model = Invoice
        fields = [
            "id", "invoice_number", "customer_id", "customer_name", "created_by_name",
            "status", "display_status", "is_credit_settled",
            "subtotal_goods", "delivery_fee", "total_amount", "paid_amount", "balance_due",
            "created_at", "validated_at", "items", "delivery",
        ]


class PayInvoiceSerializer(serializers.Serializer):
    method = serializers.ChoiceField(choices=["CASH", "MOBILE_MONEY", "BANK_TRANSFER", "CREDIT"])
    amount_paid = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.00"))
    cash_tendered = serializers.DecimalField(max_digits=14, decimal_places=2, required=False, allow_null=True)
    operator_name = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")
    transaction_ref = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")
    allow_credit = serializers.BooleanField(default=False)


class OpenCashSessionSerializer(serializers.Serializer):
    opening_float = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.00"))


class CloseCashSessionSerializer(serializers.Serializer):
    session_id = serializers.UUIDField(required=False)
    counted_cash = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.00"))
    notes = serializers.CharField(required=False, allow_blank=True, default="")


class CashSessionSerializer(serializers.ModelSerializer):
    cashier_name = serializers.CharField(source="cashier.full_name", read_only=True)

    class Meta:
        model = CashSession
        fields = [
            "id", "cashier_id", "cashier_name", "opened_at", "closed_at",
            "opening_float", "expected_cash", "counted_cash", "variance", "notes", "status",
        ]


class CreditSettlementInputSerializer(serializers.Serializer):
    invoice_id = serializers.UUIDField()
    method = serializers.ChoiceField(choices=["CASH", "MOBILE_MONEY", "BANK_TRANSFER", "CREDIT_SETTLEMENT"])
    amount = serializers.DecimalField(max_digits=14, decimal_places=2, min_value=Decimal("0.01"))
    operator_name = serializers.CharField(max_length=60, required=False, allow_blank=True, default="")
    transaction_ref = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")


class StockEntryInputSerializer(serializers.Serializer):
    product_id = serializers.UUIDField()
    quantity = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0.001"))
    supplier_name = serializers.CharField(max_length=150)
    reference_id = serializers.CharField(max_length=100)
    reason = serializers.CharField(required=False, allow_blank=True, default="")


class InventoryAdjustInputSerializer(serializers.Serializer):
    product_id = serializers.UUIDField()
    counted_qty = serializers.DecimalField(max_digits=12, decimal_places=3, min_value=Decimal("0.000"))
    reason = serializers.CharField(min_length=5)
    reference_id = serializers.CharField(max_length=100, required=False, allow_blank=True, default="INV-PHYSIQUE")


class StockMovementSerializer(serializers.ModelSerializer):
    product_sku = serializers.CharField(source="product.sku", read_only=True)
    product_name = serializers.CharField(source="product.name", read_only=True)
    created_by_name = serializers.CharField(source="created_by.full_name", read_only=True)

    class Meta:
        model = StockMovement
        fields = [
            "id", "product_id", "product_sku", "product_name", "type",
            "qty_delta", "qty_before", "qty_after", "reference_id",
            "supplier_name", "reason", "created_by_name", "created_at",
        ]


class DeliveryStatusInputSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["PENDING", "IN_TRANSIT", "DELIVERED"])


class PartnerSettlementInputSerializer(serializers.Serializer):
    partner_id = serializers.UUIDField()
    period_start = serializers.DateField()
    period_end = serializers.DateField()
    payment_method = serializers.CharField(max_length=32, default="BANK_TRANSFER")
    payment_ref = serializers.CharField(max_length=120, required=False, allow_blank=True, default="")


class PartnerSettlementSerializer(serializers.ModelSerializer):
    partner_name = serializers.CharField(source="partner.name", read_only=True)

    class Meta:
        model = PartnerSettlement
        fields = ["id", "partner_id", "partner_name", "period_start", "period_end", "total_amount_paid", "payment_method", "payment_ref", "paid_at"]


class DirectOverrideSerializer(serializers.Serializer):
    confirm_password = serializers.CharField(write_only=True)
    target_type = serializers.ChoiceField(choices=["Invoice", "Customer"])
    target_id = serializers.UUIDField()
    operation = serializers.ChoiceField(choices=["CREDIT_NOTE_CANCEL", "ADJUST_BALANCE"])
    reason = serializers.CharField(min_length=10)
    payload = serializers.DictField(required=False, default=dict)


class AuditLogSerializer(serializers.ModelSerializer):
    username = serializers.CharField(source="user.username", read_only=True, default="SYSTEM")

    class Meta:
        model = AuditLog
        fields = ["id", "username", "user_role", "action", "entity_type", "entity_id", "old_values", "new_values", "ip_address", "created_at"]
