import os
import secrets
import string
from datetime import timedelta
from decimal import Decimal
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from gestion.models import (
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
    InvoiceItem,
    InvoiceSequence,
    InvoiceStatus,
    Payment,
    PaymentMethod,
    Product,
    Role,
    RoleCode,
    StockMovement,
    StockMovementType,
    User,
)
from gestion.services.audit import log_audit
from gestion.services.transport import calculate_commission


def _gen_password(length=14):
    alphabet = string.ascii_letters + string.digits + "!@#$%"
    while True:
        pwd = "".join(secrets.choice(alphabet) for _ in range(length))
        if (
            any(c.islower() for c in pwd)
            and any(c.isupper() for c in pwd)
            and any(c.isdigit() for c in pwd)
            and any(c in "!@#$%" for c in pwd)
        ):
            return pwd


class Command(BaseCommand):
    help = "Peuple la base avec un jeu de démonstration réaliste (matériaux de construction à Lomé, Togo)."

    def add_arguments(self, parser):
        parser.add_argument("--quiet", action="store_true")
        parser.add_argument("--chef-email", type=str, default=os.environ.get("SEED_CHEF_EMAIL", "chef@batipro-negoce.tg"))
        parser.add_argument("--stock-email", type=str, default=os.environ.get("SEED_STOCK_EMAIL", "stock@batipro-negoce.tg"))
        parser.add_argument("--creds-file", type=str, default="/workspace/batipro-gestion-acces-demo.txt")

    @transaction.atomic
    def handle(self, *args, **options):
        quiet = options["quiet"]
        CompanySettings.get_solo()

        # 1. Roles
        roles = {}
        for code, label in RoleCode.choices:
            r, _ = Role.objects.get_or_create(code=code, defaults={"label": label})
            roles[code] = r

        # 2. 5 Users (one per role)
        demo_accounts = [
            ("chef", "Koffi Mensah (Direction)", options["chef_email"], RoleCode.CHEF_ENTREPRISE),
            ("admin", "Afiavi Koudjo (Admin)", "admin@batipro-negoce.tg", RoleCode.ADMIN),
            ("facturier", "Kodjo Amegan (Facturation)", "facturier@batipro-negoce.tg", RoleCode.FACTURIER),
            ("caissier", "Akossiwa Dossou (Caisse)", "caissier@batipro-negoce.tg", RoleCode.CAISSIER),
            ("stock", "Yao Agbeko (Magasinier)", options["stock_email"], RoleCode.GESTIONNAIRE_STOCK),
        ]

        users = {}
        generated_lines = [
            "====================================================================",
            "BâtiPro Gestion — Accès de démonstration (NE PAS COMMITER)",
            "====================================================================",
            "",
        ]
        for uname, fname, email, rcode in demo_accounts:
            existing = User.objects.filter(username=uname).first()
            if existing:
                users[rcode] = existing
                continue
            pwd = _gen_password(14)
            u = User.objects.create_user(
                username=uname,
                full_name=fname,
                email=email,
                role=roles[rcode],
                password=pwd,
                is_staff=(rcode == RoleCode.CHEF_ENTREPRISE),
                is_superuser=(rcode == RoleCode.CHEF_ENTREPRISE),
            )
            users[rcode] = u
            generated_lines.append(f"Rôle : {roles[rcode].label} ({rcode})")
            generated_lines.append(f"  Identifiant : {uname}")
            generated_lines.append(f"  Mot de passe: {pwd}")
            generated_lines.append(f"  E-mail      : {email}")
            generated_lines.append("")

        creds_file = options["creds_file"]
        if len(generated_lines) > 4:
            try:
                with open(creds_file, "w", encoding="utf-8") as fh:
                    fh.write("\n".join(generated_lines))
                os.chmod(creds_file, 0o600)
            except OSError:
                pass

        if Product.objects.exists():
            if not quiet:
                self.stdout.write(self.style.SUCCESS("Catalogue déjà peuplé — seed_demo idempotent terminé."))
            return

        # 3. Categories & Realistic Togo Building Materials Catalog (FCFA)
        cat_names = [
            "Ciments & Liants",
            "Fers & Aciers",
            "Agrégats & Sable",
            "Maçonnerie & Parpaings",
            "Tôles & Couverture",
            "Peinture & Finitions",
            "Plomberie & Électricité",
        ]
        cats = {name: Category.objects.create(name=name) for name in cat_names}

        catalog = [
            ("CIM-425-50", "Ciment CIMTOGO CPJ 42.5 (Sac 50 kg)", "Ciments & Liants", "Sac", "4850.00", "240.000", "40.000"),
            ("CIM-325-50", "Ciment WACEM 32.5R (Sac 50 kg)", "Ciments & Liants", "Sac", "4500.00", "185.000", "35.000"),
            ("FER-HA08", "Fer à béton HA 8 mm (Barre 12 m)", "Fers & Aciers", "Barre", "3600.00", "160.000", "30.000"),
            ("FER-HA10", "Fer à béton HA 10 mm (Barre 12 m)", "Fers & Aciers", "Barre", "5400.00", "95.000", "25.000"),
            ("FER-HA12", "Fer à béton HA 12 mm (Barre 12 m)", "Fers & Aciers", "Barre", "7600.00", "18.000", "20.000"),  # Low stock!
            ("AGR-GRAV", "Gravier concassé 5/15 (Benne / m³)", "Agrégats & Sable", "m³", "28000.00", "42.000", "10.000"),
            ("AGR-SABL", "Sable lagunaire lavé (m³)", "Agrégats & Sable", "m³", "16500.00", "55.000", "12.000"),
            ("PAR-15", "Parpaing creux 15×20×40 vibré", "Maçonnerie & Parpaings", "Unité", "450.00", "1400.000", "250.000"),
            ("PAR-20", "Parpaing creux 20×20×40 vibré", "Maçonnerie & Parpaings", "Unité", "550.00", "920.000", "200.000"),
            ("TOL-ALU35", "Tôle Bac Alu 0.35 mm (Feuille 3 m)", "Tôles & Couverture", "Feuille", "9800.00", "85.000", "15.000"),
            ("PEI-ACR20", "Peinture Acrylique Blanc Mat (Seau 20 L)", "Peinture & Finitions", "Seau", "24500.00", "14.000", "15.000"),  # Low stock!
            ("PLB-PVC100", "Tuyau PVC évacuation Ø100 (Barre 4 m)", "Plomberie & Électricité", "Barre", "4200.00", "64.000", "15.000"),
            ("ELC-CAB25", "Câble électrique VGV 3×2.5 mm² (Rouleau 100 m)", "Plomberie & Électricité", "Rouleau", "38500.00", "9.000", "8.000"),
        ]
        prods = {}
        for sku, name, cname, unit, price, qty, thresh in catalog:
            p = Product.objects.create(
                sku=sku,
                name=name,
                category=cats[cname],
                unit=unit,
                unit_price=Decimal(price),
                stock_qty=Decimal(qty),
                alert_threshold=Decimal(thresh),
            )
            prods[sku] = p
            StockMovement.objects.create(
                product=p,
                type=StockMovementType.IN_SUPPLIER,
                qty_delta=Decimal(qty),
                qty_before=Decimal("0.000"),
                qty_after=Decimal(qty),
                reference_id="BL-INIT-2027",
                supplier_name="Stock initial inventaire",
                reason="Initialisation du stock magasin",
                created_by=users[RoleCode.GESTIONNAIRE_STOCK],
            )

        # 4. Customers (Standard + Gros Clients with credit limits)
        c_comptoir = Customer.objects.create(
            type=CustomerType.STANDARD,
            full_name="Client Comptoir (Passage)",
            phone="+228 90 00 00 00",
            address="Lomé — Vente au comptoir",
        )
        c_std = Customer.objects.create(
            type=CustomerType.STANDARD,
            full_name="M. Kossi Atakora",
            phone="+228 91 24 55 18",
            address="Agoè-Nyivé, Lomé",
        )
        c_gros1 = Customer.objects.create(
            type=CustomerType.GROS_CLIENT,
            full_name="Entreprise SOGEA-BTP Lomé SARL",
            phone="+228 22 26 78 40",
            address="Zone Portuaire, Lomé",
            manager_name="Ing. Mawuli Lawson",
            id_document_ref="NIF-1000841122 / RCCM-TG-LFW-2019",
            credit_allowed=True,
            credit_limit=Decimal("3000000.00"),
            current_balance=Decimal("0.00"),
        )
        c_gros2 = Customer.objects.create(
            type=CustomerType.GROS_CLIENT,
            full_name="Bâtisseurs du Golfe SA",
            phone="+228 90 88 12 45",
            address="Bè-Kpota, Lomé",
            manager_name="Mme Essi Kpogli",
            id_document_ref="NIF-1000993410",
            credit_allowed=True,
            credit_limit=Decimal("1500000.00"),
            current_balance=Decimal("0.00"),
        )

        # 5. Delivery Partner (70% partner / 30% company)
        partner = DeliveryPartner.objects.create(
            name="Trans-Togo BTP Express",
            contact_phone="+228 90 45 77 12",
            default_commission_rate=Decimal("0.7000"),
        )

        # 6. Historical invoices over the last 14 days so Direction Dashboard is rich and realistic
        now = timezone.now()
        year = timezone.localtime(now).year
        seq_by_year = {}
        business_hours = [
            (8, 25), (9, 40), (10, 15), (11, 50),
            (14, 10), (15, 35), (16, 20), (17, 5),
            (17, 22), (17, 48),
        ]
        hour_idx = 0

        def _make_hist_invoice(days_ago, customer, lines, method, paid_ratio=Decimal("1.00"), delivery_fee=Decimal("0.00"), delivery_status=DeliveryStatus.DELIVERED, is_pending=False):
            nonlocal hour_idx
            hh, mm = business_hours[hour_idx % len(business_hours)]
            hour_idx += 1
            local_now = timezone.localtime(now)
            base_day = (local_now - timedelta(days=days_ago)).replace(hour=hh, minute=mm, second=0, microsecond=0)
            if base_day > local_now:
                base_day = (local_now - timedelta(hours=1, minutes=(hour_idx * 7) % 45)).replace(second=0, microsecond=0)
            dt = base_day
            inv_year = dt.year
            seq_by_year[inv_year] = seq_by_year.get(inv_year, 0) + 1
            seq_num = seq_by_year[inv_year]
            sub = Decimal("0.00")
            built = []
            for sku, q in lines:
                p = prods[sku]
                qd = Decimal(str(q))
                lt = (qd * p.unit_price).quantize(Decimal("0.01"))
                sub += lt
                built.append((p, qd, lt))
            tot = (sub + delivery_fee).quantize(Decimal("0.01"))
            paid = Decimal("0.00") if is_pending else (tot * paid_ratio).quantize(Decimal("0.01"))
            bal = (tot - paid).quantize(Decimal("0.01"))
            st = InvoiceStatus.PENDING if is_pending else (InvoiceStatus.PAID if bal == 0 else InvoiceStatus.PARTIAL)

            inv = Invoice.objects.create(
                invoice_number=f"FAC-{inv_year}-{seq_num:05d}",
                customer=customer,
                created_by=users[RoleCode.FACTURIER],
                status=st,
                subtotal_goods=sub,
                delivery_fee=delivery_fee,
                total_amount=tot,
                paid_amount=paid,
                balance_due=bal,
                created_at=dt,
                validated_at=None if is_pending else dt + timedelta(minutes=12),
            )
            for p, qd, lt in built:
                InvoiceItem.objects.create(
                    invoice=inv,
                    product=p,
                    product_name_snapshot=p.name,
                    product_sku_snapshot=p.sku,
                    unit_snapshot=p.unit,
                    quantity=qd,
                    unit_price_snapshot=p.unit_price,
                    line_total=lt,
                )
            if delivery_fee > 0:
                pc, cn = calculate_commission(delivery_fee, partner.default_commission_rate)
                Delivery.objects.create(
                    invoice=inv,
                    partner=partner,
                    delivery_address=f"Chantier {customer.address or 'Lomé'}",
                    site_contact=customer.phone or "+228 90 11 22 33",
                    scheduled_date=(dt + timedelta(days=1)).date(),
                    status=delivery_status,
                    fee_billed_to_client=delivery_fee,
                    partner_rate_snapshot=partner.default_commission_rate,
                    partner_commission_amount=pc,
                    company_net_amount=cn,
                    created_at=dt,
                    delivered_at=(dt + timedelta(hours=5)) if delivery_status == DeliveryStatus.DELIVERED else None,
                )
            if not is_pending:
                if paid > 0:
                    Payment.objects.create(
                        invoice=inv,
                        cashier=users[RoleCode.CAISSIER],
                        method=method,
                        amount=paid,
                        operator_name="TMoney" if method == PaymentMethod.MOBILE_MONEY else "",
                        transaction_ref=f"TX-{inv_year}-{seq_num:04d}" if method != PaymentMethod.CASH else "",
                        bank_status=BankStatus.CONFIRMED,
                        paid_at=dt + timedelta(minutes=12),
                    )
                if bal > 0:
                    customer.current_balance += bal
                    customer.save(update_fields=["current_balance"])
            return inv

        _make_hist_invoice(12, c_gros1, [("CIM-425-50", 100), ("FER-HA10", 40)], PaymentMethod.BANK_TRANSFER, Decimal("1.00"), Decimal("35000.00"))
        _make_hist_invoice(10, c_comptoir, [("PAR-15", 200), ("AGR-SABL", 4)], PaymentMethod.CASH, Decimal("1.00"), Decimal("20000.00"))
        _make_hist_invoice(8, c_gros2, [("CIM-425-50", 120), ("FER-HA12", 60), ("AGR-GRAV", 10)], PaymentMethod.BANK_TRANSFER, Decimal("0.20"), Decimal("45000.00"))
        _make_hist_invoice(6, c_std, [("TOL-ALU35", 30), ("PEI-ACR20", 6)], PaymentMethod.MOBILE_MONEY, Decimal("1.00"), Decimal("15000.00"))
        _make_hist_invoice(4, c_gros1, [("CIM-325-50", 150), ("FER-HA08", 80), ("PAR-20", 400)], PaymentMethod.BANK_TRANSFER, Decimal("0.40"), Decimal("40000.00"), DeliveryStatus.IN_TRANSIT)
        _make_hist_invoice(2, c_comptoir, [("CIM-425-50", 25), ("PLB-PVC100", 12)], PaymentMethod.CASH, Decimal("1.00"), Decimal("0.00"))
        _make_hist_invoice(1, c_std, [("ELC-CAB25", 4), ("PEI-ACR20", 3)], PaymentMethod.MOBILE_MONEY, Decimal("1.00"), Decimal("15000.00"), DeliveryStatus.PENDING)
        _make_hist_invoice(0, c_comptoir, [("CIM-425-50", 15), ("FER-HA08", 10)], PaymentMethod.CASH, Decimal("1.00"), Decimal("0.00"))
        # Two PENDING invoices waiting at Caisse for instant demo testing!
        _make_hist_invoice(0, c_std, [("CIM-425-50", 20), ("AGR-SABL", 3)], PaymentMethod.CASH, is_pending=True, delivery_fee=Decimal("25000.00"), delivery_status=DeliveryStatus.PENDING)
        _make_hist_invoice(0, c_gros2, [("CIM-425-50", 80), ("FER-HA10", 30)], PaymentMethod.CASH, is_pending=True, delivery_fee=Decimal("30000.00"), delivery_status=DeliveryStatus.PENDING)

        for y, last_n in seq_by_year.items():
            InvoiceSequence.objects.update_or_create(year=y, defaults={"last_number": last_n})

        # Historical closed cash session
        CashSession.objects.create(
            cashier=users[RoleCode.CAISSIER],
            opened_at=(timezone.localtime(now) - timedelta(days=1)).replace(hour=8, minute=0, second=0, microsecond=0),
            closed_at=(timezone.localtime(now) - timedelta(days=1)).replace(hour=17, minute=45, second=0, microsecond=0),
            opening_float=Decimal("100000.00"),
            expected_cash=Decimal("271650.00"),
            counted_cash=Decimal("271650.00"),
            variance=Decimal("0.00"),
            notes="Arrêté conforme, aucun écart.",
            status=CashSessionStatus.CLOSED,
        )

        log_audit(users[RoleCode.CHEF_ENTREPRISE], "DEMO_DATA_SEEDED", "System", "seed_demo", new_values={"invoices": seq_num})
        if not quiet:
            self.stdout.write(self.style.SUCCESS(f"seed_demo terminé ({seq_num} factures, 13 articles, 4 clients, 5 comptes)."))
