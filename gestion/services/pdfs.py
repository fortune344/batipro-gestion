import io
from decimal import Decimal
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, A5
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from gestion.models import CompanySettings, InvoiceStatus, PaymentMethod

SLATE_900 = colors.HexColor("#0f172a")
SLATE_700 = colors.HexColor("#334155")
SLATE_500 = colors.HexColor("#64748b")
SLATE_200 = colors.HexColor("#e2e8f0")
SLATE_100 = colors.HexColor("#f1f5f9")
BRAND_600 = colors.HexColor("#4338ca")
EMERALD_700 = colors.HexColor("#047857")
RED_700 = colors.HexColor("#b91c1c")


def fmt_fcfa(amount) -> str:
    val = Decimal(str(amount or "0"))
    rounded = int(val.quantize(Decimal("1")))
    return f"{rounded:,} FCFA".replace(",", " ")


def fmt_qty(q) -> str:
    val = Decimal(str(q or "0"))
    if val == val.to_integral():
        return f"{int(val):,}".replace(",", " ")
    return f"{val.normalize():f}".replace(".", ",")


def fmt_dt(dt) -> str:
    if not dt:
        return "—"
    return timezone.localtime(dt).strftime("%d/%m/%Y à %H:%M")


def _styles():
    base = getSampleStyleSheet()
    return {
        "company": ParagraphStyle("company", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=14, textColor=SLATE_900, leading=18),
        "sub": ParagraphStyle("sub", parent=base["Normal"], fontName="Helvetica", fontSize=8.5, textColor=SLATE_500, leading=12),
        "doc_title": ParagraphStyle("doc_title", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=13, textColor=BRAND_600, alignment=2, leading=16),
        "doc_meta": ParagraphStyle("doc_meta", parent=base["Normal"], fontName="Helvetica", fontSize=8.5, textColor=SLATE_700, alignment=2, leading=12),
        "section": ParagraphStyle("section", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=9.5, textColor=SLATE_900, spaceBefore=6, spaceAfter=4),
        "body": ParagraphStyle("body", parent=base["Normal"], fontName="Helvetica", fontSize=8.5, textColor=SLATE_700, leading=12),
        "bold": ParagraphStyle("bold", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8.5, textColor=SLATE_900, leading=12),
        "footer": ParagraphStyle("footer", parent=base["Normal"], fontName="Helvetica", fontSize=7.5, textColor=SLATE_500, alignment=1, leading=10),
    }


def _header_block(title: str, meta_lines: list[str], usable_w: float, st: dict):
    c = CompanySettings.get_solo()
    left = Paragraph(
        f"<b>{c.company_name}</b><br/>"
        f"<font size='8' color='#64748b'>{c.address}<br/>"
        f"Tél : {c.phone} — {c.email}<br/>"
        f"NIF : {c.nif} | RCCM : {c.rccm}</font>",
        st["body"],
    )
    right = Paragraph(
        f"<b><font size='12' color='#4338ca'>{title}</font></b><br/>"
        + "<br/>".join(meta_lines),
        st["doc_meta"],
    )
    t = Table([[left, right]], colWidths=[usable_w * 0.56, usable_w * 0.44])
    t.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("LINEBELOW", (0, 0), (-1, -1), 1.2, SLATE_900),
    ]))
    return t


def _table_style():
    return TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), SLATE_900),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 8),
        ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 1), (-1, -1), 8),
        ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, SLATE_100]),
        ("GRID", (0, 0), (-1, -1), 0.4, SLATE_200),
        ("TOPPADDING", (0, 0), (-1, -1), 5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ])


# 1. Facture client (A4 ou A5)
def build_invoice_pdf(invoice, page_format: str = "A4") -> bytes:
    buf = io.BytesIO()
    pagesize = A5 if page_format.upper() == "A5" else A4
    margin = 12 * mm if page_format.upper() == "A5" else 16 * mm
    doc = SimpleDocTemplate(buf, pagesize=pagesize, leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=margin)
    w = pagesize[0] - 2 * margin
    st = _styles()
    company = CompanySettings.get_solo()

    story = [
        _header_block(
            "FACTURE CLIENT",
            [
                f"N° <b>{invoice.invoice_number}</b>",
                f"Date : {fmt_dt(invoice.created_at)}",
                f"Statut : <b>{invoice.display_status}</b>",
            ],
            w,
            st,
        ),
        Spacer(1, 5 * mm),
    ]

    cust = invoice.customer
    cust_info = Paragraph(
        f"<b>Client :</b> {cust.full_name} ({cust.get_type_display()})<br/>"
        f"Tél : {cust.phone or '—'} | Adresse : {cust.address or '—'}<br/>"
        f"Établie par : {invoice.created_by.full_name}",
        st["body"],
    )
    story.append(cust_info)
    story.append(Spacer(1, 4 * mm))

    rows = [["Réf.", "Désignation", "Qté", "P.U.", "Total"]]
    for item in invoice.items.all():
        rows.append([
            item.product_sku_snapshot,
            item.product_name_snapshot,
            f"{fmt_qty(item.quantity)} {item.unit_snapshot}",
            fmt_fcfa(item.unit_price_snapshot),
            fmt_fcfa(item.line_total),
        ])
    t = Table(rows, colWidths=[w * 0.14, w * 0.36, w * 0.16, w * 0.16, w * 0.18])
    ts = _table_style()
    ts.add("ALIGN", (2, 1), (-1, -1), "RIGHT")
    t.setStyle(ts)
    story.append(t)
    story.append(Spacer(1, 4 * mm))

    totals = [
        ["Sous-total marchandises", fmt_fcfa(invoice.subtotal_goods)],
    ]
    if invoice.delivery_fee > Decimal("0.00"):
        totals.append(["Frais de livraison chantier", fmt_fcfa(invoice.delivery_fee)])
    totals.append(["TOTAL NET À PAYER", fmt_fcfa(invoice.total_amount)])
    if invoice.paid_amount > Decimal("0.00"):
        totals.append(["Montant déjà réglé", fmt_fcfa(invoice.paid_amount)])
        totals.append(["Reste à payer", fmt_fcfa(invoice.balance_due)])

    tt = Table(totals, colWidths=[w * 0.65, w * 0.35])
    tt.setStyle(TableStyle([
        ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 9),
        ("FONTNAME", (0, len(totals) - (3 if invoice.paid_amount > 0 else 1)), (-1, len(totals) - (3 if invoice.paid_amount > 0 else 1)), "Helvetica-Bold"),
        ("BACKGROUND", (0, len(totals) - (3 if invoice.paid_amount > 0 else 1)), (-1, len(totals) - (3 if invoice.paid_amount > 0 else 1)), SLATE_100),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
    ]))
    story.append(tt)

    if hasattr(invoice, "delivery"):
        d = invoice.delivery
        story.append(Spacer(1, 4 * mm))
        story.append(Paragraph(
            f"<b>Livraison chantier :</b> {d.delivery_address} — Contact : {d.site_contact} — Date prévue : {d.scheduled_date.strftime('%d/%m/%Y')} (Transporteur : {d.partner.name})",
            st["body"],
        ))

    if invoice.status == InvoiceStatus.PENDING:
        story.append(Spacer(1, 5 * mm))
        story.append(Paragraph("<b>NOTE :</b> Document à présenter au poste Caisse pour règlement. Aucune sortie de stock n'est autorisée avant validation caisse.", st["body"]))

    story.append(Spacer(1, 8 * mm))
    story.append(Paragraph(company.pdf_footer, st["footer"]))
    doc.build(story)
    return buf.getvalue()


# 2. Reçu de caisse & Bon de sortie
def build_receipt_and_exit_slip_pdf(invoice, payment=None) -> bytes:
    buf = io.BytesIO()
    pagesize = A5
    margin = 10 * mm
    doc = SimpleDocTemplate(buf, pagesize=pagesize, leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=margin)
    w = pagesize[0] - 2 * margin
    st = _styles()
    company = CompanySettings.get_solo()

    last_pay = payment or invoice.payments.order_by("-paid_at").first()
    pay_line = f"Mode : {last_pay.get_method_display()} ({fmt_fcfa(last_pay.amount)})" if last_pay else "Validation vente à crédit (acompte 0 FCFA)"
    ref_line = f"Réf. transaction : {last_pay.transaction_ref}" if (last_pay and last_pay.transaction_ref) else ""

    story = [
        _header_block(
            "REÇU DE CAISSE &amp; BON DE SORTIE",
            [
                f"Facture : <b>{invoice.invoice_number}</b>",
                f"Validée le : {fmt_dt(invoice.validated_at or invoice.created_at)}",
                f"Statut : <b>{invoice.display_status}</b>",
            ],
            w,
            st,
        ),
        Spacer(1, 4 * mm),
        Paragraph(
            f"<b>Client :</b> {invoice.customer.full_name}<br/>"
            f"<b>{pay_line}</b> {('— ' + ref_line) if ref_line else ''}<br/>"
            f"Total facture : {fmt_fcfa(invoice.total_amount)} | Payé cumulé : {fmt_fcfa(invoice.paid_amount)} | Reste dû : <b>{fmt_fcfa(invoice.balance_due)}</b>",
            st["body"],
        ),
        Spacer(1, 4 * mm),
        Paragraph("AUTORISATION DE SORTIE MAGASIN — Articles à remettre :", st["section"]),
    ]

    rows = [["Réf.", "Article", "Qté à sortir"]]
    for item in invoice.items.all():
        rows.append([item.product_sku_snapshot, item.product_name_snapshot, f"{fmt_qty(item.quantity)} {item.unit_snapshot}"])
    t = Table(rows, colWidths=[w * 0.22, w * 0.54, w * 0.24])
    ts = _table_style()
    ts.add("ALIGN", (2, 1), (2, -1), "RIGHT")
    t.setStyle(ts)
    story.append(t)
    story.append(Spacer(1, 8 * mm))

    sig = Table([["Visa Caissier", "Visa Magasinier", "Signature Client"]], colWidths=[w / 3, w / 3, w / 3])
    sig.setStyle(TableStyle([
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("TOPPADDING", (0, 0), (-1, -1), 16),
        ("LINEABOVE", (0, 0), (-1, -1), 0.5, SLATE_500),
    ]))
    story.append(sig)
    story.append(Spacer(1, 5 * mm))
    story.append(Paragraph(company.pdf_footer, st["footer"]))
    doc.build(story)
    return buf.getvalue()


# 3. Bon de livraison chantier (A4)
def build_delivery_note_pdf(delivery) -> bytes:
    buf = io.BytesIO()
    margin = 16 * mm
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=margin)
    w = A4[0] - 2 * margin
    st = _styles()
    inv = delivery.invoice
    company = CompanySettings.get_solo()

    story = [
        _header_block(
            "BON DE LIVRAISON CHANTIER",
            [
                f"Facture liée : <b>{inv.invoice_number}</b>",
                f"Date prévue : <b>{delivery.scheduled_date.strftime('%d/%m/%Y')}</b>",
                f"Statut : <b>{delivery.get_status_display()}</b>",
            ],
            w,
            st,
        ),
        Spacer(1, 5 * mm),
        Paragraph(
            f"<b>Client destinataire :</b> {inv.customer.full_name}<br/>"
            f"<b>Adresse du chantier :</b> {delivery.delivery_address}<br/>"
            f"<b>Contact sur site :</b> {delivery.site_contact}<br/>"
            f"<b>Prestataire transport :</b> {delivery.partner.name} ({delivery.partner.contact_phone or '—'})",
            st["body"],
        ),
        Spacer(1, 5 * mm),
    ]

    rows = [["Réf.", "Matériaux / Désignation", "Quantité", "Contrôle réception"]]
    for item in inv.items.all():
        rows.append([item.product_sku_snapshot, item.product_name_snapshot, f"{fmt_qty(item.quantity)} {item.unit_snapshot}", "[  ] Conforme"])
    t = Table(rows, colWidths=[w * 0.16, w * 0.46, w * 0.18, w * 0.20])
    t.setStyle(_table_style())
    story.append(t)
    story.append(Spacer(1, 14 * mm))

    sig = Table(
        [["Départ Magasin (Nom & Visa)", "Chauffeur / Partenaire Transport", "Réception Chantier (Client)"]],
        colWidths=[w / 3, w / 3, w / 3],
    )
    sig.setStyle(TableStyle([
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 36),
        ("BOX", (0, 0), (-1, -1), 0.5, SLATE_500),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, SLATE_500),
    ]))
    story.append(sig)
    story.append(Spacer(1, 8 * mm))
    story.append(Paragraph(company.pdf_footer, st["footer"]))
    doc.build(story)
    return buf.getvalue()


# 4. Relevé de compte client à crédit
def build_customer_statement_pdf(customer) -> bytes:
    buf = io.BytesIO()
    margin = 16 * mm
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=margin)
    w = A4[0] - 2 * margin
    st = _styles()
    now = timezone.localtime(timezone.now())

    story = [
        _header_block(
            "RELEVÉ DE COMPTE CLIENT",
            [
                f"Édité le : {now.strftime('%d/%m/%Y à %H:%M')}",
                f"Plafond crédit : <b>{fmt_fcfa(customer.credit_limit)}</b>",
                f"Encours actuel : <b>{fmt_fcfa(customer.current_balance)}</b>",
            ],
            w,
            st,
        ),
        Spacer(1, 5 * mm),
        Paragraph(
            f"<b>Client :</b> {customer.full_name} — {customer.get_type_display()}<br/>"
            f"Tél : {customer.phone or '—'} | Adresse : {customer.address or '—'} | Responsable : {customer.manager_name or '—'}<br/>"
            f"Crédit disponible : <b>{fmt_fcfa(customer.available_credit)}</b>",
            st["body"],
        ),
        Spacer(1, 5 * mm),
        Paragraph("Factures émises et suivi des règlements :", st["section"]),
    ]

    rows = [["N° Facture", "Date", "Statut", "Total", "Réglé", "Reste dû", "Ancienneté"]]
    for inv in customer.invoices.exclude(status=InvoiceStatus.CANCELLED).order_by("-created_at"):
        age = f"{(now.date() - timezone.localtime(inv.created_at).date()).days} j" if inv.balance_due > 0 else "—"
        rows.append([
            inv.invoice_number,
            timezone.localtime(inv.created_at).strftime("%d/%m/%Y"),
            inv.display_status,
            fmt_fcfa(inv.total_amount),
            fmt_fcfa(inv.paid_amount),
            fmt_fcfa(inv.balance_due),
            age,
        ])
    t = Table(rows, colWidths=[w * 0.16, w * 0.11, w * 0.21, w * 0.14, w * 0.14, w * 0.14, w * 0.10])
    ts = _table_style()
    ts.add("ALIGN", (3, 1), (-1, -1), "RIGHT")
    t.setStyle(ts)
    story.append(t)
    doc.build(story)
    return buf.getvalue()


# 5. Rapport de clôture de caisse journalière
def build_cash_closing_pdf(session) -> bytes:
    buf = io.BytesIO()
    margin = 16 * mm
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=margin)
    w = A4[0] - 2 * margin
    st = _styles()

    payments = list(session.payments.select_related("invoice", "invoice__customer").order_by("paid_at"))
    by_method = {m: Decimal("0.00") for m in PaymentMethod.values}
    for p in payments:
        by_method[p.method] = by_method.get(p.method, Decimal("0.00")) + p.amount

    story = [
        _header_block(
            "RAPPORT DE CLÔTURE DE CAISSE",
            [
                f"Caissier : <b>{session.cashier.full_name}</b>",
                f"Ouverture : {fmt_dt(session.opened_at)}",
                f"Clôture : {fmt_dt(session.closed_at)}",
            ],
            w,
            st,
        ),
        Spacer(1, 5 * mm),
        Paragraph("Synthèse financière de la session :", st["section"]),
    ]

    summary_rows = [
        ["Poste", "Montant"],
        ["Fond de caisse d'ouverture", fmt_fcfa(session.opening_float)],
        ["Encaissements Espèces (session)", fmt_fcfa(by_method[PaymentMethod.CASH])],
        ["Caisse espèces théorique attendue", fmt_fcfa(session.expected_cash)],
        ["Espèces réellement comptées", fmt_fcfa(session.counted_cash) if session.counted_cash is not None else "Non clôturée"],
        ["ÉCART DE CAISSE (Compté - Attendu)", fmt_fcfa(session.variance) if session.variance is not None else "—"],
        ["Encaissements Mobile Money (hors tiroir)", fmt_fcfa(by_method[PaymentMethod.MOBILE_MONEY])],
        ["Encaissements Virements bancaires (hors tiroir)", fmt_fcfa(by_method[PaymentMethod.BANK_TRANSFER])],
    ]
    stbl = Table(summary_rows, colWidths=[w * 0.65, w * 0.35])
    sts = _table_style()
    sts.add("ALIGN", (1, 1), (1, -1), "RIGHT")
    sts.add("FONTNAME", (0, 5), (-1, 5), "Helvetica-Bold")
    stbl.setStyle(sts)
    story.append(stbl)

    if session.notes:
        story.append(Spacer(1, 4 * mm))
        story.append(Paragraph(f"<b>Observations :</b> {session.notes}", st["body"]))

    story.append(Spacer(1, 5 * mm))
    story.append(Paragraph(f"Détail des encaissements ({len(payments)} opérations) :", st["section"]))
    prows = [["Heure", "Facture", "Client", "Mode", "Référence", "Montant"]]
    for p in payments:
        prows.append([
            timezone.localtime(p.paid_at).strftime("%H:%M"),
            p.invoice.invoice_number,
            p.invoice.customer.full_name[:28],
            p.get_method_display(),
            p.transaction_ref or "—",
            fmt_fcfa(p.amount),
        ])
    pt = Table(prows, colWidths=[w * 0.09, w * 0.18, w * 0.25, w * 0.16, w * 0.16, w * 0.16])
    pts = _table_style()
    pts.add("ALIGN", (5, 1), (5, -1), "RIGHT")
    pt.setStyle(pts)
    story.append(pt)
    doc.build(story)
    return buf.getvalue()


# 6. État périodique des commissions transport (PDF)
def build_transport_commissions_pdf(partner, deliveries, period_start, period_end) -> bytes:
    buf = io.BytesIO()
    margin = 16 * mm
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=margin)
    w = A4[0] - 2 * margin
    st = _styles()

    total_billed = sum((d.fee_billed_to_client for d in deliveries), Decimal("0.00"))
    total_partner = sum((d.partner_commission_amount for d in deliveries), Decimal("0.00"))
    total_net = sum((d.company_net_amount for d in deliveries), Decimal("0.00"))
    total_unpaid = sum((d.partner_commission_amount for d in deliveries if d.settlement_id is None), Decimal("0.00"))

    story = [
        _header_block(
            "ÉTAT DES COMMISSIONS TRANSPORT",
            [
                f"Partenaire : <b>{partner.name}</b>",
                f"Période : {period_start.strftime('%d/%m/%Y')} au {period_end.strftime('%d/%m/%Y')}",
                f"Solde à reverser : <b>{fmt_fcfa(total_unpaid)}</b>",
            ],
            w,
            st,
        ),
        Spacer(1, 5 * mm),
    ]

    rows = [["Date", "Facture", "Client / Chantier", "Frais facturés", "Taux", "Part Partenaire", "Part Entreprise", "Reversé"]]
    for d in deliveries:
        rows.append([
            d.scheduled_date.strftime("%d/%m/%Y"),
            d.invoice.invoice_number,
            f"{d.invoice.customer.full_name[:20]}",
            fmt_fcfa(d.fee_billed_to_client),
            f"{(d.partner_rate_snapshot * 100):.0f}%",
            fmt_fcfa(d.partner_commission_amount),
            fmt_fcfa(d.company_net_amount),
            "Oui" if d.settlement_id else "En attente",
        ])
    rows.append(["TOTAL", f"{len(deliveries)} livr.", "", fmt_fcfa(total_billed), "", fmt_fcfa(total_partner), fmt_fcfa(total_net), fmt_fcfa(total_unpaid)])

    t = Table(rows, colWidths=[w * 0.11, w * 0.15, w * 0.18, w * 0.13, w * 0.06, w * 0.13, w * 0.13, w * 0.11])
    ts = _table_style()
    ts.add("ALIGN", (3, 1), (-1, -1), "RIGHT")
    ts.add("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold")
    ts.add("BACKGROUND", (0, -1), (-1, -1), SLATE_100)
    t.setStyle(ts)
    story.append(t)
    doc.build(story)
    return buf.getvalue()


# 6b. Export Excel (.xlsx) des commissions transport
def export_commissions_xlsx(partner, deliveries, period_start, period_end) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Commissions Transport"

    header_fill = PatternFill(start_color="0F172A", end_color="0F172A", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=10)
    bold_font = Font(bold=True, size=10)
    thin = Side(border_style="thin", color="CBD5E1")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    company = CompanySettings.get_solo()
    ws.append([f"{company.company_name} — État des commissions transport"])
    ws["A1"].font = Font(bold=True, size=13)
    ws.append([f"Partenaire : {partner.name} | Période : {period_start.strftime('%d/%m/%Y')} au {period_end.strftime('%d/%m/%Y')}"])
    ws.append([])

    headers = ["Date prévue", "N° Facture", "Client", "Adresse chantier", "Statut livraison", "Frais facturés (FCFA)", "Taux partenaire", "Commission partenaire (FCFA)", "Part nette entreprise (FCFA)", "Statut reversement"]
    ws.append(headers)
    for col_idx in range(1, len(headers) + 1):
        cell = ws.cell(row=4, column=col_idx)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center", vertical="center")
        cell.border = border

    tot_billed = Decimal("0.00")
    tot_partner = Decimal("0.00")
    tot_net = Decimal("0.00")
    for d in deliveries:
        tot_billed += d.fee_billed_to_client
        tot_partner += d.partner_commission_amount
        tot_net += d.company_net_amount
        ws.append([
            d.scheduled_date.strftime("%d/%m/%Y"),
            d.invoice.invoice_number,
            d.invoice.customer.full_name,
            d.delivery_address,
            d.get_status_display(),
            int(d.fee_billed_to_client),
            f"{(d.partner_rate_snapshot * 100):.2f}%",
            int(d.partner_commission_amount),
            int(d.company_net_amount),
            "Reversé" if d.settlement_id else "À reverser",
        ])

    ws.append(["TOTAL", f"{len(deliveries)} livraisons", "", "", "", int(tot_billed), "", int(tot_partner), int(tot_net), ""])
    last_row = ws.max_row
    for col_idx in range(1, len(headers) + 1):
        c = ws.cell(row=last_row, column=col_idx)
        c.font = bold_font
        c.border = border

    widths = [14, 18, 24, 28, 20, 20, 15, 24, 24, 18]
    for idx, width in enumerate(widths, start=1):
        ws.column_dimensions[ws.cell(row=4, column=idx).column_letter].width = width

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
