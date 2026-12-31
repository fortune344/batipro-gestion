import uuid
from decimal import Decimal
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.core.exceptions import ValidationError
from django.db import models
from django.db.models import Q, F
from django.utils import timezone


class RoleCode(models.TextChoices):
    FACTURIER = "FACTURIER", "Facturier"
    CAISSIER = "CAISSIER", "Caissier"
    GESTIONNAIRE_STOCK = "GESTIONNAIRE_STOCK", "Gestionnaire de stock"
    ADMIN = "ADMIN", "Administrateur"
    CHEF_ENTREPRISE = "CHEF_ENTREPRISE", "Chef d'entreprise"


class Role(models.Model):
    code = models.CharField(max_length=32, unique=True, choices=RoleCode.choices)
    label = models.CharField(max_length=80)

    class Meta:
        db_table = "roles"
        ordering = ["id"]

    def __str__(self):
        return self.label


class UserManager(BaseUserManager):
    def create_user(self, username, full_name, role, password=None, email=None, **extra_fields):
        if not username:
            raise ValueError("Le nom d'utilisateur est obligatoire.")
        if isinstance(role, str):
            role = Role.objects.get(code=role)
        email_clean = self.normalize_email(email) if email else None
        if role.code in (RoleCode.CHEF_ENTREPRISE, RoleCode.GESTIONNAIRE_STOCK) and not email_clean:
            raise ValueError("L'adresse e-mail est obligatoire pour le Chef d'entreprise et le Gestionnaire de stock.")
        user = self.model(
            username=username.strip().lower(),
            full_name=full_name.strip(),
            email=email_clean,
            role=role,
            **extra_fields,
        )
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, username, full_name="Chef Entreprise", email="chef@batipro-negoce.tg", password=None, **extra_fields):
        role, _ = Role.objects.get_or_create(
            code=RoleCode.CHEF_ENTREPRISE,
            defaults={"label": "Chef d'entreprise"},
        )
        extra_fields.setdefault("is_staff", True)
        extra_fields.setdefault("is_superuser", True)
        return self.create_user(username=username, full_name=full_name, role=role, email=email, password=password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    full_name = models.CharField(max_length=150)
    email = models.EmailField(unique=True, null=True, blank=True)
    username = models.CharField(max_length=64, unique=True, db_index=True)
    role = models.ForeignKey(Role, on_delete=models.PROTECT, db_column="role_id", related_name="users")
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    failed_login_attempts = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now)

    objects = UserManager()

    USERNAME_FIELD = "username"
    REQUIRED_FIELDS = ["full_name", "email"]

    class Meta:
        db_table = "users"
        ordering = ["full_name"]

    def __str__(self):
        return f"{self.full_name} ({self.role.code})"

    @property
    def role_code(self) -> str:
        return self.role.code

    def is_locked(self) -> bool:
        return bool(self.locked_until and self.locked_until > timezone.now())

    def clean(self):
        super().clean()
        if self.role_id and self.role.code in (RoleCode.CHEF_ENTREPRISE, RoleCode.GESTIONNAIRE_STOCK) and not self.email:
            raise ValidationError({"email": "L'e-mail est obligatoire pour les comptes Chef d'entreprise et Gestionnaire de stock."})


class CompanySettings(models.Model):
    company_name = models.CharField(max_length=150, default="BâtiPro Négoce SARL")
    tagline = models.CharField(max_length=200, default="Matériaux de construction & négoce — Lomé, Togo")
    address = models.CharField(max_length=255, default="Boulevard du 13 Janvier, Quartier Tokoin, Lomé, Togo")
    phone = models.CharField(max_length=60, default="+228 22 21 48 90 / +228 90 14 22 30")
    email = models.EmailField(default="contact@batipro-negoce.tg")
    nif = models.CharField(max_length=60, default="1001482930", verbose_name="NIF")
    rccm = models.CharField(max_length=80, default="TG-LFW-01-2024-B12-00412", verbose_name="RCCM")
    logo_url = models.URLField(blank=True, default="")
    pdf_footer = models.CharField(
        max_length=255,
        default="Merci de votre confiance — Marchandises contrôlées et enlevées au magasin ne sont ni reprises ni échangées.",
    )
    alert_cooldown_hours = models.PositiveSmallIntegerField(default=12)
    currency_symbol = models.CharField(max_length=16, default="FCFA")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "company_settings"

    @classmethod
    def get_solo(cls):
        obj, _ = cls.objects.get_or_create(pk=1)
        return obj


class Category(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=100, unique=True)
    description = models.CharField(max_length=255, blank=True, default="")
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "categories"
        ordering = ["name"]

    def __str__(self):
        return self.name


class CustomerType(models.TextChoices):
    STANDARD = "STANDARD", "Client comptoir / Standard"
    GROS_CLIENT = "GROS_CLIENT", "Gros client / Entreprise"


class Customer(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    type = models.CharField(max_length=20, choices=CustomerType.choices, default=CustomerType.STANDARD)
    full_name = models.CharField(max_length=160, db_index=True)
    phone = models.CharField(max_length=40, blank=True, default="")
    address = models.CharField(max_length=255, blank=True, default="")
    manager_name = models.CharField(max_length=120, blank=True, default="")
    id_document_ref = models.CharField(max_length=120, blank=True, default="")
    credit_allowed = models.BooleanField(default=False)
    credit_limit = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    current_balance = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "customers"
        ordering = ["full_name"]
        constraints = [
            models.CheckConstraint(condition=Q(credit_limit__gte=Decimal("0.00")), name="chk_customer_credit_limit_nonneg"),
            models.CheckConstraint(condition=Q(current_balance__gte=Decimal("0.00")), name="chk_customer_balance_nonneg"),
        ]

    def __str__(self):
        return self.full_name

    @property
    def available_credit(self) -> Decimal:
        if self.type != CustomerType.GROS_CLIENT or not self.credit_allowed:
            return Decimal("0.00")
        rem = self.credit_limit - self.current_balance
        return rem if rem > Decimal("0.00") else Decimal("0.00")

    @property
    def credit_usage_pct(self) -> Decimal:
        if self.credit_limit <= Decimal("0.00"):
            return Decimal("0.00")
        return ((self.current_balance / self.credit_limit) * Decimal("100")).quantize(Decimal("0.1"))


class Product(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    sku = models.CharField(max_length=40, unique=True, db_index=True)
    name = models.CharField(max_length=180, db_index=True)
    category = models.ForeignKey(Category, on_delete=models.PROTECT, db_column="category_id", related_name="products")
    unit = models.CharField(max_length=32, default="Unité")
    unit_price = models.DecimalField(max_digits=14, decimal_places=2)
    stock_qty = models.DecimalField(max_digits=12, decimal_places=3, default=Decimal("0.000"))
    alert_threshold = models.DecimalField(max_digits=12, decimal_places=3, default=Decimal("10.000"))
    last_alert_sent_at = models.DateTimeField(null=True, blank=True)
    alert_armed = models.BooleanField(default=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "products"
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(condition=Q(stock_qty__gte=Decimal("0.000")), name="chk_product_stock_nonneg"),
            models.CheckConstraint(condition=Q(alert_threshold__gte=Decimal("0.000")), name="chk_product_threshold_nonneg"),
            models.CheckConstraint(condition=Q(unit_price__gte=Decimal("0.00")), name="chk_product_price_nonneg"),
        ]

    def __str__(self):
        return f"{self.sku} — {self.name}"

    @property
    def is_low_stock(self) -> bool:
        return self.stock_qty <= self.alert_threshold

    @property
    def is_out_of_stock(self) -> bool:
        return self.stock_qty <= Decimal("0.000")

    @property
    def stock_value(self) -> Decimal:
        return (self.stock_qty * self.unit_price).quantize(Decimal("0.01"))


class StockMovementType(models.TextChoices):
    IN_SUPPLIER = "IN_SUPPLIER", "Entrée fournisseur"
    OUT_SALE = "OUT_SALE", "Sortie vente"
    ADJUSTMENT = "ADJUSTMENT", "Ajustement inventaire"
    RETURN = "RETURN", "Retour / Avoir"


class StockMovement(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    product = models.ForeignKey(Product, on_delete=models.PROTECT, db_column="product_id", related_name="movements")
    type = models.CharField(max_length=20, choices=StockMovementType.choices)
    qty_delta = models.DecimalField(max_digits=12, decimal_places=3)
    qty_before = models.DecimalField(max_digits=12, decimal_places=3)
    qty_after = models.DecimalField(max_digits=12, decimal_places=3)
    reference_id = models.CharField(max_length=100, blank=True, default="")
    supplier_name = models.CharField(max_length=150, blank=True, default="")
    reason = models.TextField(blank=True, default="")
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, db_column="created_by", related_name="stock_movements")
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        db_table = "stock_movements"
        ordering = ["-created_at"]


class InvoiceSequence(models.Model):
    year = models.PositiveSmallIntegerField(primary_key=True)
    last_number = models.PositiveIntegerField(default=0)

    class Meta:
        db_table = "invoice_sequences"


class InvoiceStatus(models.TextChoices):
    PENDING = "PENDING", "En attente de paiement"
    PARTIAL = "PARTIAL", "Crédit en cours / Partiellement payée"
    PAID = "PAID", "Payée"
    CANCELLED = "CANCELLED", "Annulée"


class Invoice(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice_number = models.CharField(max_length=32, unique=True, db_index=True)
    customer = models.ForeignKey(Customer, on_delete=models.PROTECT, db_column="customer_id", related_name="invoices")
    created_by = models.ForeignKey(User, on_delete=models.PROTECT, db_column="created_by", related_name="created_invoices")
    status = models.CharField(max_length=20, choices=InvoiceStatus.choices, default=InvoiceStatus.PENDING, db_index=True)
    is_credit_settled = models.BooleanField(default=False)
    subtotal_goods = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    delivery_fee = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    total_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    paid_amount = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    balance_due = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    cancel_reason = models.TextField(blank=True, default="")
    cancelled_by = models.ForeignKey(
        User, on_delete=models.PROTECT, null=True, blank=True, db_column="cancelled_by", related_name="cancelled_invoices"
    )
    cancelled_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)
    validated_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "invoices"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(condition=Q(subtotal_goods__gte=Decimal("0.00")), name="chk_inv_subtotal_nonneg"),
            models.CheckConstraint(condition=Q(delivery_fee__gte=Decimal("0.00")), name="chk_inv_delivery_nonneg"),
            models.CheckConstraint(condition=Q(total_amount__gte=Decimal("0.00")), name="chk_inv_total_nonneg"),
            models.CheckConstraint(condition=Q(paid_amount__gte=Decimal("0.00")), name="chk_inv_paid_nonneg"),
            models.CheckConstraint(condition=Q(balance_due__gte=Decimal("0.00")), name="chk_inv_balance_nonneg"),
        ]

    def __str__(self):
        return self.invoice_number

    @property
    def display_status(self) -> str:
        if self.status == InvoiceStatus.PAID and self.is_credit_settled:
            return "Soldée (après crédit)"
        return self.get_status_display()


class InvoiceItem(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice = models.ForeignKey(Invoice, on_delete=models.CASCADE, db_column="invoice_id", related_name="items")
    product = models.ForeignKey(Product, on_delete=models.PROTECT, db_column="product_id", related_name="invoice_items")
    product_name_snapshot = models.CharField(max_length=180)
    product_sku_snapshot = models.CharField(max_length=40, default="")
    unit_snapshot = models.CharField(max_length=32, default="Unité")
    quantity = models.DecimalField(max_digits=12, decimal_places=3)
    unit_price_snapshot = models.DecimalField(max_digits=14, decimal_places=2)
    line_total = models.DecimalField(max_digits=14, decimal_places=2)

    class Meta:
        db_table = "invoice_items"
        ordering = ["id"]


class CashSessionStatus(models.TextChoices):
    OPEN = "OPEN", "Ouverte"
    CLOSED = "CLOSED", "Clôturée"


class CashSession(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    cashier = models.ForeignKey(User, on_delete=models.PROTECT, db_column="cashier_id", related_name="cash_sessions")
    opened_at = models.DateTimeField(default=timezone.now)
    closed_at = models.DateTimeField(null=True, blank=True)
    opening_float = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    expected_cash = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    counted_cash = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    variance = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    notes = models.TextField(blank=True, default="")
    status = models.CharField(max_length=12, choices=CashSessionStatus.choices, default=CashSessionStatus.OPEN)

    class Meta:
        db_table = "cash_sessions"
        ordering = ["-opened_at"]


class PaymentMethod(models.TextChoices):
    CASH = "CASH", "Espèces"
    MOBILE_MONEY = "MOBILE_MONEY", "Mobile Money"
    BANK_TRANSFER = "BANK_TRANSFER", "Virement bancaire"
    CREDIT_SETTLEMENT = "CREDIT_SETTLEMENT", "Règlement crédit"


class BankStatus(models.TextChoices):
    PENDING = "PENDING", "En attente de confirmation bancaire"
    CONFIRMED = "CONFIRMED", "Confirmé"


class Payment(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice = models.ForeignKey(Invoice, on_delete=models.PROTECT, db_column="invoice_id", related_name="payments")
    cash_session = models.ForeignKey(
        CashSession, on_delete=models.PROTECT, null=True, blank=True, db_column="cash_session_id", related_name="payments"
    )
    cashier = models.ForeignKey(User, on_delete=models.PROTECT, db_column="cashier_id", related_name="payments")
    method = models.CharField(max_length=24, choices=PaymentMethod.choices)
    amount = models.DecimalField(max_digits=14, decimal_places=2)
    cash_tendered = models.DecimalField(max_digits=14, decimal_places=2, null=True, blank=True)
    change_given = models.DecimalField(max_digits=14, decimal_places=2, default=Decimal("0.00"))
    operator_name = models.CharField(max_length=60, blank=True, default="")
    transaction_ref = models.CharField(max_length=120, blank=True, default="")
    bank_status = models.CharField(max_length=16, choices=BankStatus.choices, default=BankStatus.CONFIRMED)
    paid_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        db_table = "payments"
        ordering = ["-paid_at"]
        constraints = [
            models.CheckConstraint(condition=Q(amount__gt=Decimal("0.00")), name="chk_payment_amount_pos"),
        ]


class DeliveryPartner(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    name = models.CharField(max_length=140, unique=True)
    contact_phone = models.CharField(max_length=40, blank=True, default="")
    default_commission_rate = models.DecimalField(max_digits=5, decimal_places=4, default=Decimal("0.7000"))
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "delivery_partners"
        ordering = ["name"]
        constraints = [
            models.CheckConstraint(
                condition=Q(default_commission_rate__gte=Decimal("0.0000")) & Q(default_commission_rate__lte=Decimal("1.0000")),
                name="chk_partner_rate_bounds",
            ),
        ]

    def __str__(self):
        return f"{self.name} ({(self.default_commission_rate * 100):.0f}%)"


class PartnerSettlement(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    partner = models.ForeignKey(DeliveryPartner, on_delete=models.PROTECT, db_column="partner_id", related_name="settlements")
    period_start = models.DateField()
    period_end = models.DateField()
    total_amount_paid = models.DecimalField(max_digits=14, decimal_places=2)
    payment_method = models.CharField(max_length=32, default="BANK_TRANSFER")
    payment_ref = models.CharField(max_length=120, blank=True, default="")
    recorded_by = models.ForeignKey(User, on_delete=models.PROTECT, db_column="recorded_by", related_name="partner_settlements")
    paid_at = models.DateTimeField(default=timezone.now)

    class Meta:
        db_table = "partner_settlements"
        ordering = ["-paid_at"]
        constraints = [
            models.CheckConstraint(condition=Q(total_amount_paid__gt=Decimal("0.00")), name="chk_settlement_amount_pos"),
        ]


class DeliveryStatus(models.TextChoices):
    PENDING = "PENDING", "En attente d'enlèvement"
    IN_TRANSIT = "IN_TRANSIT", "En cours de livraison"
    DELIVERED = "DELIVERED", "Livrée"


class Delivery(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    invoice = models.OneToOneField(Invoice, on_delete=models.PROTECT, db_column="invoice_id", related_name="delivery")
    partner = models.ForeignKey(DeliveryPartner, on_delete=models.PROTECT, db_column="partner_id", related_name="deliveries")
    delivery_address = models.CharField(max_length=255)
    site_contact = models.CharField(max_length=120)
    scheduled_date = models.DateField()
    status = models.CharField(max_length=20, choices=DeliveryStatus.choices, default=DeliveryStatus.PENDING, db_index=True)
    fee_billed_to_client = models.DecimalField(max_digits=14, decimal_places=2)
    partner_rate_snapshot = models.DecimalField(max_digits=5, decimal_places=4)
    partner_commission_amount = models.DecimalField(max_digits=14, decimal_places=2)
    company_net_amount = models.DecimalField(max_digits=14, decimal_places=2)
    settlement = models.ForeignKey(
        PartnerSettlement, on_delete=models.PROTECT, null=True, blank=True, db_column="settlement_id", related_name="deliveries"
    )
    created_at = models.DateTimeField(default=timezone.now)
    delivered_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "deliveries"
        ordering = ["-created_at"]
        constraints = [
            models.CheckConstraint(
                condition=Q(fee_billed_to_client=F("partner_commission_amount") + F("company_net_amount")),
                name="chk_delivery_commission_sum",
            ),
            models.CheckConstraint(condition=Q(fee_billed_to_client__gte=Decimal("0.00")), name="chk_delivery_fee_nonneg"),
        ]


class AlertJobStatus(models.TextChoices):
    PENDING = "PENDING", "En attente"
    PROCESSING = "PROCESSING", "En cours"
    DONE = "DONE", "Traité"
    FAILED = "FAILED", "Échec définitif"


class AlertJob(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    product = models.ForeignKey(Product, on_delete=models.CASCADE, db_column="product_id", related_name="alert_jobs")
    stock_qty_at_trigger = models.DecimalField(max_digits=12, decimal_places=3)
    threshold_at_trigger = models.DecimalField(max_digits=12, decimal_places=3)
    status = models.CharField(max_length=16, choices=AlertJobStatus.choices, default=AlertJobStatus.PENDING, db_index=True)
    attempts = models.PositiveSmallIntegerField(default=0)
    max_attempts = models.PositiveSmallIntegerField(default=5)
    next_retry_at = models.DateTimeField(default=timezone.now, db_index=True)
    last_error = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(default=timezone.now)
    processed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "alert_jobs"
        ordering = ["-created_at"]


class AlertLogStatus(models.TextChoices):
    SENT = "SENT", "Envoyé"
    FAILED = "FAILED", "Échec"


class AlertLog(models.Model):
    id = models.UUIDField(primary_key=True, default=uuid.uuid4, editable=False)
    product = models.ForeignKey(Product, on_delete=models.PROTECT, db_column="product_id", related_name="alert_logs")
    stock_qty_at_trigger = models.DecimalField(max_digits=12, decimal_places=3)
    threshold_at_trigger = models.DecimalField(max_digits=12, decimal_places=3)
    recipient_email = models.EmailField()
    recipient_role = models.CharField(max_length=32)
    status = models.CharField(max_length=16, choices=AlertLogStatus.choices)
    error_message = models.TextField(blank=True, default="")
    sent_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        db_table = "alert_logs"
        ordering = ["-sent_at"]


class AuditLog(models.Model):
    id = models.BigAutoField(primary_key=True)
    user = models.ForeignKey(User, on_delete=models.PROTECT, null=True, blank=True, db_column="user_id", related_name="audit_logs")
    user_role = models.CharField(max_length=32, default="SYSTEM")
    action = models.CharField(max_length=80, db_index=True)
    entity_type = models.CharField(max_length=60, db_index=True)
    entity_id = models.CharField(max_length=80, db_index=True)
    old_values = models.JSONField(null=True, blank=True)
    new_values = models.JSONField(null=True, blank=True)
    ip_address = models.GenericIPAddressField(null=True, blank=True)
    created_at = models.DateTimeField(default=timezone.now, db_index=True)

    class Meta:
        db_table = "audit_logs"
        ordering = ["-created_at"]
