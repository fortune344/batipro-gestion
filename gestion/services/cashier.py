from decimal import Decimal, ROUND_HALF_UP
from django.db import transaction
from django.db.models import Sum
from django.utils import timezone
from gestion.models import (
    BankStatus,
    CashSession,
    CashSessionStatus,
    Customer,
    CustomerType,
    Invoice,
    InvoiceStatus,
    Payment,
    PaymentMethod,
    Product,
    StockMovement,
    StockMovementType,
)
from gestion.services.alerts import schedule_post_commit_alert
from gestion.services.audit import log_audit
from gestion.services.exceptions import (
    BusinessRuleError,
    CreditLimitExceededError,
    InsufficientStockError,
    InvalidStateError,
)

TWO_PLACES = Decimal("0.01")


def get_open_session(cashier) -> CashSession | None:
    return CashSession.objects.filter(cashier=cashier, status=CashSessionStatus.OPEN).first()


@transaction.atomic
def open_cash_session(cashier, opening_float: Decimal, ip_address: str | None = None) -> CashSession:
    existing = CashSession.objects.select_for_update().filter(
        cashier=cashier, status=CashSessionStatus.OPEN
    ).first()
    if existing:
        raise InvalidStateError("Une session de caisse est déjà ouverte pour ce caissier.")

    flt = Decimal(str(opening_float)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    if flt < Decimal("0.00"):
        raise BusinessRuleError("Le fond de caisse ne peut pas être négatif.")

    session = CashSession.objects.create(
        cashier=cashier,
        opening_float=flt,
        expected_cash=flt,
        status=CashSessionStatus.OPEN,
    )
    log_audit(
        user=cashier,
        action="CASH_SESSION_OPENED",
        entity_type="CashSession",
        entity_id=session.id,
        new_values={"opening_float": flt},
        ip_address=ip_address,
    )
    return session


@transaction.atomic
def close_cash_session(session_id, counted_cash: Decimal, actor, notes: str = "", ip_address: str | None = None) -> CashSession:
    session = CashSession.objects.select_for_update().get(pk=session_id)
    if session.status != CashSessionStatus.OPEN:
        raise InvalidStateError("Cette session de caisse est déjà clôturée.")
    if session.cashier_id != actor.id and actor.role_code != "CHEF_ENTREPRISE":
        raise BusinessRuleError("Vous ne pouvez clôturer que votre propre session de caisse.")

    counted = Decimal(str(counted_cash)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    if counted < Decimal("0.00"):
        raise BusinessRuleError("Le montant compté ne peut pas être négatif.")

    cash_in = (
        Payment.objects.filter(cash_session=session, method=PaymentMethod.CASH)
        .aggregate(total=Sum("amount"))["total"]
        or Decimal("0.00")
    )
    expected = (session.opening_float + cash_in).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    variance = (counted - expected).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

    session.expected_cash = expected
    session.counted_cash = counted
    session.variance = variance
    session.notes = (notes or "").strip()
    session.status = CashSessionStatus.CLOSED
    session.closed_at = timezone.now()
    session.save(update_fields=["expected_cash", "counted_cash", "variance", "notes", "status", "closed_at"])

    log_audit(
        user=actor,
        action="CASH_SESSION_CLOSED",
        entity_type="CashSession",
        entity_id=session.id,
        new_values={
            "opening_float": session.opening_float,
            "expected_cash": expected,
            "counted_cash": counted,
            "variance": variance,
        },
        ip_address=ip_address,
    )
    return session


@transaction.atomic
def pay_invoice(
    invoice_id,
    method: str,
    amount_paid: Decimal,
    cashier,
    cash_tendered: Decimal | None = None,
    operator_name: str = "",
    transaction_ref: str = "",
    allow_credit: bool = False,
    ip_address: str | None = None,
) -> tuple[Invoice, Payment | None]:
    """
    Step 2 (Poste Caisse) — CDCT §2.2 ACID transaction:
    1. SELECT FOR UPDATE invoice (must be PENDING)
    2. SELECT FOR UPDATE products ordered by ID ascending (deadlock-free)
    3. Verify stock_qty >= item.quantity
    4. If amount_paid < total_amount (credit / partial):
       SELECT FOR UPDATE customer, verify GROS_CLIENT + credit_allowed +
       current_balance + remaining <= credit_limit, else ROLLBACK + HTTP 422 CREDIT_LIMIT_EXCEEDED
    5. Insert Payment (if amount_paid > 0), update cash_session expected_cash if CASH
    6. Update Invoice status (PAID or PARTIAL), validated_at
    7. Decrement Product.stock_qty & insert append-only StockMovement
    8. Write AuditLog
    9. Schedule post-commit stock alerts for any product at or below alert_threshold
    """
    invoice = Invoice.objects.select_for_update().select_related("customer").get(pk=invoice_id)
    if invoice.status != InvoiceStatus.PENDING:
        raise InvalidStateError(f"La facture {invoice.invoice_number} n'est plus en attente de paiement (statut : {invoice.status}).")

    amt = Decimal(str(amount_paid)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    if amt < Decimal("0.00"):
        raise BusinessRuleError("Le montant encaissé ne peut pas être négatif.")
    if amt > invoice.total_amount:
        raise BusinessRuleError("Le montant encaissé ne peut pas dépasser le total de la facture.")

    remaining = (invoice.total_amount - amt).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)

    if remaining > Decimal("0.00") and not allow_credit and method != "CREDIT":
        raise BusinessRuleError(
            "Le montant est inférieur au total de la facture. Activez la vente à crédit (réservée aux gros clients autorisés)."
        )

    if amt > Decimal("0.00"):
        if method == PaymentMethod.MOBILE_MONEY:
            if not (transaction_ref or "").strip() or not (operator_name or "").strip():
                raise BusinessRuleError("La référence de transaction et le nom de l'opérateur sont obligatoires pour Mobile Money.")
        elif method == PaymentMethod.BANK_TRANSFER:
            if not (transaction_ref or "").strip():
                raise BusinessRuleError("La référence bancaire est obligatoire pour un virement.")
        elif method not in (PaymentMethod.CASH, PaymentMethod.MOBILE_MONEY, PaymentMethod.BANK_TRANSFER):
            raise BusinessRuleError("Mode de paiement invalide pour un encaissement.")

    # Lock products in ascending ID order to prevent deadlocks (CDCT §2.2)
    items = list(invoice.items.select_related("product").all())
    product_ids = sorted({str(item.product_id) for item in items})
    locked_products = {
        str(p.id): p for p in Product.objects.select_for_update().filter(id__in=product_ids).order_by("id")
    }

    # Check stock availability against locked rows
    needed: dict[str, Decimal] = {}
    for item in items:
        pid = str(item.product_id)
        needed[pid] = needed.get(pid, Decimal("0.000")) + item.quantity
    for pid, req_qty in needed.items():
        prod = locked_products[pid]
        if prod.stock_qty < req_qty:
            raise InsufficientStockError(
                f"Stock insuffisant en caisse pour {prod.name} : demandé {req_qty}, disponible {prod.stock_qty}.",
                details={"product_id": pid, "available": str(prod.stock_qty), "requested": str(req_qty)},
            )

    # Lock customer and enforce credit rules if remaining > 0
    customer = Customer.objects.select_for_update().get(pk=invoice.customer_id)
    if remaining > Decimal("0.00"):
        if customer.type != CustomerType.GROS_CLIENT or not customer.credit_allowed:
            raise CreditLimitExceededError(
                f"Le client {customer.full_name} n'est pas autorisé à acheter à crédit (réservé aux Gros Clients habilités).",
                details={"customer_id": str(customer.id), "credit_allowed": customer.credit_allowed},
            )
        projected = (customer.current_balance + remaining).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        if projected > customer.credit_limit:
            raise CreditLimitExceededError(
                f"Plafond de crédit dépassé pour {customer.full_name} : encours {customer.current_balance} + solde {remaining} = {projected} > plafond {customer.credit_limit} FCFA.",
                details={
                    "current_balance": str(customer.current_balance),
                    "new_credit": str(remaining),
                    "projected_balance": str(projected),
                    "credit_limit": str(customer.credit_limit),
                },
            )
        customer.current_balance = projected
        customer.save(update_fields=["current_balance"])

    # Cash session handling
    session = get_open_session(cashier)
    payment = None
    if amt > Decimal("0.00"):
        change_given = Decimal("0.00")
        tendered_val = None
        if method == PaymentMethod.CASH:
            if cash_tendered is not None and str(cash_tendered).strip() != "":
                tendered_val = Decimal(str(cash_tendered)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
                if tendered_val < amt:
                    raise BusinessRuleError("Le montant remis en espèces est inférieur au montant à encaisser.")
                change_given = (tendered_val - amt).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
            else:
                tendered_val = amt

        b_status = BankStatus.PENDING if method == PaymentMethod.BANK_TRANSFER else BankStatus.CONFIRMED
        payment = Payment.objects.create(
            invoice=invoice,
            cash_session=session,
            cashier=cashier,
            method=method,
            amount=amt,
            cash_tendered=tendered_val,
            change_given=change_given,
            operator_name=(operator_name or "").strip(),
            transaction_ref=(transaction_ref or "").strip(),
            bank_status=b_status,
        )
        if session and method == PaymentMethod.CASH:
            session.expected_cash = (session.expected_cash + amt).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
            session.save(update_fields=["expected_cash"])

    # Update invoice status
    now = timezone.now()
    invoice.paid_amount = amt
    invoice.balance_due = remaining
    invoice.status = InvoiceStatus.PAID if remaining == Decimal("0.00") else InvoiceStatus.PARTIAL
    invoice.validated_at = now
    invoice.save(update_fields=["paid_amount", "balance_due", "status", "validated_at"])

    # Decrement stock & append StockMovement + schedule post-commit alerts
    for item in items:
        prod = locked_products[str(item.product_id)]
        qty_before = prod.stock_qty
        qty_after = (qty_before - item.quantity).quantize(Decimal("0.001"), rounding=ROUND_HALF_UP)
        prod.stock_qty = qty_after
        prod.save(update_fields=["stock_qty"])

        StockMovement.objects.create(
            product=prod,
            type=StockMovementType.OUT_SALE,
            qty_delta=-item.quantity,
            qty_before=qty_before,
            qty_after=qty_after,
            reference_id=invoice.invoice_number,
            reason=f"Vente validée en caisse ({invoice.invoice_number})",
            created_by=cashier,
        )

        if qty_after <= prod.alert_threshold:
            schedule_post_commit_alert(prod.id, qty_after, prod.alert_threshold)

    log_audit(
        user=cashier,
        action="INVOICE_VALIDATED_IN_CAISSE",
        entity_type="Invoice",
        entity_id=invoice.id,
        old_values={"status": InvoiceStatus.PENDING},
        new_values={
            "invoice_number": invoice.invoice_number,
            "status": invoice.status,
            "method": method if amt > 0 else "CREDIT",
            "paid_amount": amt,
            "balance_due": remaining,
            "customer_balance": customer.current_balance,
        },
        ip_address=ip_address,
    )
    return invoice, payment


@transaction.atomic
def settle_customer_credit(
    customer_id,
    invoice_id,
    method: str,
    amount: Decimal,
    actor,
    operator_name: str = "",
    transaction_ref: str = "",
    ip_address: str | None = None,
) -> tuple[Invoice, Payment]:
    """Records a partial or full credit repayment on a PARTIAL invoice."""
    amt = Decimal(str(amount)).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    if amt <= Decimal("0.00"):
        raise BusinessRuleError("Le montant du règlement doit être strictement positif.")

    if method == PaymentMethod.MOBILE_MONEY and (not (transaction_ref or "").strip() or not (operator_name or "").strip()):
        raise BusinessRuleError("Référence et opérateur obligatoires pour un règlement Mobile Money.")
    if method == PaymentMethod.BANK_TRANSFER and not (transaction_ref or "").strip():
        raise BusinessRuleError("Référence bancaire obligatoire pour un virement.")

    customer = Customer.objects.select_for_update().get(pk=customer_id)
    invoice = Invoice.objects.select_for_update().get(pk=invoice_id, customer=customer)

    if invoice.status != InvoiceStatus.PARTIAL or invoice.balance_due <= Decimal("0.00"):
        raise InvalidStateError("Cette facture n'a plus de solde à crédit en cours.")
    if amt > invoice.balance_due:
        raise BusinessRuleError(
            f"Le règlement ({amt} FCFA) dépasse le solde restant dû sur cette facture ({invoice.balance_due} FCFA)."
        )

    session = get_open_session(actor)
    b_status = BankStatus.PENDING if method == PaymentMethod.BANK_TRANSFER else BankStatus.CONFIRMED
    payment = Payment.objects.create(
        invoice=invoice,
        cash_session=session,
        cashier=actor,
        method=method if method in PaymentMethod.values else PaymentMethod.CREDIT_SETTLEMENT,
        amount=amt,
        operator_name=(operator_name or "").strip(),
        transaction_ref=(transaction_ref or "").strip(),
        bank_status=b_status,
    )
    if session and method == PaymentMethod.CASH:
        session.expected_cash = (session.expected_cash + amt).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
        session.save(update_fields=["expected_cash"])

    old_balance = invoice.balance_due
    invoice.paid_amount = (invoice.paid_amount + amt).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    invoice.balance_due = (invoice.balance_due - amt).quantize(TWO_PLACES, rounding=ROUND_HALF_UP)
    if invoice.balance_due == Decimal("0.00"):
        invoice.status = InvoiceStatus.PAID
        invoice.is_credit_settled = True
    invoice.save(update_fields=["paid_amount", "balance_due", "status", "is_credit_settled"])

    customer.current_balance = max(Decimal("0.00"), (customer.current_balance - amt).quantize(TWO_PLACES, rounding=ROUND_HALF_UP))
    customer.save(update_fields=["current_balance"])

    log_audit(
        user=actor,
        action="CREDIT_SETTLEMENT_RECORDED",
        entity_type="Invoice",
        entity_id=invoice.id,
        old_values={"balance_due": old_balance},
        new_values={
            "invoice_number": invoice.invoice_number,
            "settlement_amount": amt,
            "new_balance_due": invoice.balance_due,
            "status": invoice.status,
            "customer_balance": customer.current_balance,
        },
        ip_address=ip_address,
    )
    return invoice, payment


@transaction.atomic
def confirm_bank_transfer(payment_id, actor, ip_address: str | None = None) -> Payment:
    payment = Payment.objects.select_for_update().get(pk=payment_id)
    if payment.method != PaymentMethod.BANK_TRANSFER:
        raise BusinessRuleError("Ce règlement n'est pas un virement bancaire.")
    if payment.bank_status == BankStatus.CONFIRMED:
        return payment
    payment.bank_status = BankStatus.CONFIRMED
    payment.save(update_fields=["bank_status"])
    log_audit(
        user=actor,
        action="BANK_TRANSFER_CONFIRMED",
        entity_type="Payment",
        entity_id=payment.id,
        old_values={"bank_status": BankStatus.PENDING},
        new_values={"bank_status": BankStatus.CONFIRMED, "transaction_ref": payment.transaction_ref},
        ip_address=ip_address,
    )
    return payment
