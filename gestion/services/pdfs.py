import io
import re
from decimal import Decimal
from zoneinfo import ZoneInfo
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from reportlab.lib import colors
from reportlab.lib.pagesizes import A4, A5
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import mm
from reportlab.graphics.shapes import Drawing, Rect
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle
from gestion.models import CompanySettings, InvoiceStatus, PaymentMethod

# BâtiPro Latérite Palette (matches web design system)
INK = colors.HexColor("#16233E")
INK_SECONDARY = colors.HexColor("#4C453E")
INK_MUTED = colors.HexColor("#6B6258")
LINE = colors.HexColor("#DDD0BC")
LINE_STRONG = colors.HexColor("#C9B99F")
SURFACE_SUBTLE = colors.HexColor("#FAF6EF")
SURFACE_MUTED = colors.HexColor("#F3ECE1")
ACCENT = colors.HexColor("#A63E20")
OCHRE = colors.HexColor("#C88A2E")
SAND_DEEP = colors.HexColor("#E5D9C7")
SUCCESS = colors.HexColor("#1B6B49")
WARNING = colors.HexColor("#9A6512")
DANGER = colors.HexColor("#9F2519")

LOME_TZ = ZoneInfo("Africa/Lome")

SHORT_STATUS = {
    "PENDING": "En attente",
    "PAID": "Payée",
    "PARTIAL": "Crédit partiel",
    "CANCELLED": "Annulée",
}


def _client_name(full_name: str) -> str:
    return re.sub(r"\s*\((?:passage|comptoir|standard)\)\s*$", "", str(full_name or ""), flags=re.I).strip()


def _clean_name(full_name: str) -> str:
    return re.sub(r"\s*\([^)]*\)\s*$", "", str(full_name or "")).strip()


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
    return timezone.localtime(dt, LOME_TZ).strftime("%d/%m/%Y à %H:%M")


def _styles():
    base = getSampleStyleSheet()
    return {
        "company": ParagraphStyle("company", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=12.5, textColor=INK, leading=16),
        "sub": ParagraphStyle("sub", parent=base["Normal"], fontName="Helvetica", fontSize=8, textColor=INK_MUTED, leading=11.5),
        "doc_title": ParagraphStyle("doc_title", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=11.5, textColor=ACCENT, alignment=2, leading=15),
        "doc_meta": ParagraphStyle("doc_meta", parent=base["Normal"], fontName="Helvetica", fontSize=8, textColor=INK_SECONDARY, alignment=2, leading=11.5),
        "section": ParagraphStyle("section", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=9, textColor=INK, spaceBefore=6, spaceAfter=4),
        "body": ParagraphStyle("body", parent=base["Normal"], fontName="Helvetica", fontSize=8.5, textColor=INK_SECONDARY, leading=12),
        "cell": ParagraphStyle("cell", parent=base["Normal"], fontName="Helvetica", fontSize=8, textColor=INK, leading=10.5),
        "cell_muted": ParagraphStyle("cell_muted", parent=base["Normal"], fontName="Helvetica", fontSize=7.5, textColor=INK_MUTED, leading=10),
        "bold": ParagraphStyle("bold", parent=base["Normal"], fontName="Helvetica-Bold", fontSize=8.5, textColor=INK, leading=12),
        "footer": ParagraphStyle("footer", parent=base["Normal"], fontName="Helvetica", fontSize=7.5, textColor=INK_MUTED, alignment=1, leading=10),
    }


def _logo_drawing(size: float = 28) -> Drawing:
    """BâtiPro geometric masonry / Éwé monogram in Indigo, Laterite, Ochre & Sand."""
    d = Drawing(size, size)
    s = size / 40.0
    d.add(Rect(0, 0, 40 * s, 40 * s, rx=7 * s, ry=7 * s, fillColor=INK, strokeColor=None))
    d.add(Rect(8 * s, 9 * s, 14 * s, 6 * s, rx=1 * s, ry=1 * s, fillColor=ACCENT, strokeColor=None))
    d.add(Rect(24 * s, 9 * s, 8 * s, 6 * s, rx=1 * s, ry=1 * s, fillColor=SURFACE_SUBTLE, strokeColor=None))
    d.add(Rect(8 * s, 17 * s, 8 * s, 6 * s, rx=1 * s, ry=1 * s, fillColor=OCHRE, strokeColor=None))
    d.add(Rect(18 * s, 17 * s, 14 * s, 6 * s, rx=1 * s, ry=1 * s, fillColor=SURFACE_SUBTLE, strokeColor=None))
    d.add(Rect(8 * s, 25 * s, 14 * s, 6 * s, rx=1 * s, ry=1 * s, fillColor=SURFACE_SUBTLE, strokeColor=None))
    d.add(Rect(24 * s, 25 * s, 8 * s, 6 * s, rx=1 * s, ry=1 * s, fillColor=ACCENT, strokeColor=None))
    return d


def _weave_strip(usable_w: float, h: float = 3.2) -> Drawing:
    """Discreet Éwé / Kente-inspired geometric crown strip."""
    d = Drawing(usable_w, h)
    pattern = [(24, INK), (16, ACCENT), (8, OCHRE), (16, INK), (8, SAND_DEEP), (16, ACCENT), (8, OCHRE)]
    x = 0.0
    while x < usable_w:
        for w, col in pattern:
            if x >= usable_w:
                break
            seg = min(float(w), usable_w - x)
            d.add(Rect(x, 0, seg, h, fillColor=col, strokeColor=None))
            x += seg
    return d


def _header_block(title: str, meta_lines: list[str], usable_w: float, st: dict):
    c = CompanySettings.get_solo()
    logo = _logo_drawing(28)
    company_p = Paragraph(
        f"<b><font size='12' color='#16233E'>{c.company_name}</font></b><br/>"
        f"<font size='7.8' color='#6B6258'>{c.address}<br/>"
        f"Tél. : {c.phone} · {c.email}<br/>"
        f"NIF : {c.nif} · RCCM : {c.rccm}</font>",
        st["body"],
    )
    left_inner = Table([[logo, company_p]], colWidths=[34, usable_w * 0.56 - 34])
    left_inner.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0),
    ]))
    right = Paragraph(
        f"<b><font size='11' color='#A63E20'>{title}</font></b><br/>"
        + "<br/>".join(meta_lines),
        st["doc_meta"],
    )
    t = Table(
        [
            [_weave_strip(usable_w, 3.2), ""],
            [left_inner, right],
        ],
        colWidths=[usable_w * 0.56, usable_w * 0.44],
    )
    t.setStyle(TableStyle([
        ("SPAN", (0, 0), (1, 0)),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("TOPPADDING", (0, 0), (1, 0), 0),
        ("BOTTOMPADDING", (0, 0), (1, 0), 7),
        ("TOPPADDING", (0, 1), (1, 1), 2),
        ("BOTTOMPADDING", (0, 1), (1, 1), 10),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("LINEBELOW", (0, 1), (1, 1), 0.75, LINE_STRONG),
    ]))
    return t


def _info_box(html_text: str, usable_w: float, st: dict):
    t = Table([[Paragraph(html_text, st["body"])]], colWidths=[usable_w])
    t.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), SURFACE_SUBTLE),
        ("BOX", (0, 0), (-1, -1), 0.5, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 7),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 7),
        ("LEFTPADDING", (0, 0), (-1, -1), 9),
        ("RIGHTPADDING", (0, 0), (-1, -1), 9),
    ]))
    return t


def _table_style():
    return TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), SURFACE_MUTED),
        ("TEXTCOLOR", (0, 0), (-1, 0), INK_SECONDARY),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, 0), 7.5),
        ("FONTNAME", (0, 1), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 1), (-1, -1), 8),
        ("TEXTCOLOR", (0, 1), (-1, -1), INK),
        ("LINEABOVE", (0, 0), (-1, 0), 0.75, INK),
        ("LINEBELOW", (0, 0), (-1, 0), 0.75, LINE_STRONG),
        ("LINEBELOW", (0, 1), (-1, -1), 0.4, LINE),
        ("TOPPADDING", (0, 0), (-1, -1), 5.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 5.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ])


def _footer_block(company, usable_w: float, st: dict):
    t = Table([[Paragraph(company.pdf_footer or f"{company.company_name} — Lomé, Togo", st["footer"])]], colWidths=[usable_w])
    t.setStyle(TableStyle([
        ("LINEABOVE", (0, 0), (-1, 0), 0.5, LINE),
        ("TOPPADDING", (0, 0), (-1, 0), 6),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
    ]))
    return t


# 1. Facture client (A4 ou A5)
def build_invoice_pdf(invoice, page_format: str = "A4") -> bytes:
    buf = io.BytesIO()
    pagesize = A5 if page_format.upper() == "A5" else A4
    margin = 12 * mm if page_format.upper() == "A5" else 16 * mm
    doc = SimpleDocTemplate(buf, pagesize=pagesize, leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=margin)
    w = pagesize[0] - 2 * margin
    st = _styles()
    company = CompanySettings.get_solo()
    status_label = SHORT_STATUS.get(invoice.status, invoice.display_status)

    story = [
        _header_block(
            "FACTURE CLIENT",
            [
                f"N° <font color='#16233E'><b>{invoice.invoice_number}</b></font>",
                f"Émise le {fmt_dt(invoice.created_at)}",
                f"Statut : <font color='#16233E'><b>{status_label}</b></font>",
            ],
            w,
            st,
        ),
        Spacer(1, 5 * mm),
    ]

    cust = invoice.customer
    story.append(_info_box(
        f"<b><font color='#16233E'>Client :</font></b> {_client_name(cust.full_name)}<br/><font size='8' color='#6B6760'>Type : {cust.get_type_display()}</font><br/>"
        f"Tél. : {cust.phone or '—'} · Adresse : {cust.address or '—'}<br/>"
        f"Établie par : {_clean_name(invoice.created_by.full_name)}",
        w,
        st,
    ))
    story.append(Spacer(1, 4.5 * mm))

    rows = [["Réf.", "Désignation", "Qté", "P.U.", "Total"]]
    for item in invoice.items.all():
        rows.append([
            Paragraph(f"<font name='Courier' size='7.5'>{item.product_sku_snapshot}</font>", st["cell_muted"]),
            Paragraph(item.product_name_snapshot, st["cell"]),
            f"{fmt_qty(item.quantity)} {item.unit_snapshot}",
            fmt_fcfa(item.unit_price_snapshot),
            fmt_fcfa(item.line_total),
        ])
    ref_w = 0.21 if page_format.upper() == "A5" else 0.15
    t = Table(rows, colWidths=[w * ref_w, w * (0.52 - ref_w), w * 0.14, w * 0.16, w * 0.18])
    ts = _table_style()
    ts.add("ALIGN", (2, 0), (-1, -1), "RIGHT")
    ts.add("FONTNAME", (4, 1), (4, -1), "Helvetica-Bold")
    t.setStyle(ts)
    story.append(t)
    story.append(Spacer(1, 4.5 * mm))

    totals = [["Sous-total marchandises", fmt_fcfa(invoice.subtotal_goods)]]
    if invoice.delivery_fee > Decimal("0.00"):
        totals.append(["Frais de livraison chantier", fmt_fcfa(invoice.delivery_fee)])
    total_row_idx = len(totals)
    totals.append(["Total net à payer", fmt_fcfa(invoice.total_amount)])
    if invoice.paid_amount > Decimal("0.00"):
        totals.append(["Déjà réglé", fmt_fcfa(invoice.paid_amount)])
        totals.append(["Reste à payer", fmt_fcfa(invoice.balance_due)])

    tt = Table(totals, colWidths=[w * 0.68, w * 0.32])
    tt.setStyle(TableStyle([
        ("ALIGN", (0, 0), (-1, -1), "RIGHT"),
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
        ("FONTSIZE", (0, 0), (-1, -1), 8.5),
        ("TEXTCOLOR", (0, 0), (-1, -1), INK_SECONDARY),
        ("FONTNAME", (0, total_row_idx), (-1, total_row_idx), "Helvetica-Bold"),
        ("FONTSIZE", (0, total_row_idx), (-1, total_row_idx), 9.5),
        ("TEXTCOLOR", (0, total_row_idx), (-1, total_row_idx), INK),
        ("BACKGROUND", (0, total_row_idx), (-1, total_row_idx), SURFACE_MUTED),
        ("LINEABOVE", (0, total_row_idx), (-1, total_row_idx), 0.75, INK),
        ("TOPPADDING", (0, 0), (-1, -1), 4.5),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.5),
        ("LEFTPADDING", (0, 0), (-1, -1), 6),
        ("RIGHTPADDING", (0, 0), (-1, -1), 6),
    ]))
    story.append(tt)

    if hasattr(invoice, "delivery"):
        d = invoice.delivery
        story.append(Spacer(1, 4.5 * mm))
        story.append(_info_box(
            f"<b><font color='#16233E'>Livraison chantier :</font></b> {d.delivery_address} · Contact : {d.site_contact}<br/>"
            f"Date prévue : {d.scheduled_date.strftime('%d/%m/%Y')} · Transporteur : {d.partner.name}",
            w,
            st,
        ))

    if invoice.status == InvoiceStatus.PENDING:
        story.append(Spacer(1, 4 * mm))
        story.append(Paragraph(
            "<font color='#A15C07'><b>Note :</b></font> Document à présenter en caisse pour règlement. Aucune sortie magasin n'est autorisée avant encaissement.",
            st["body"],
        ))

    story.append(Spacer(1, 8 * mm))
    story.append(_footer_block(company, w, st))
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
    status_label = SHORT_STATUS.get(invoice.status, invoice.display_status)

    last_pay = payment or invoice.payments.order_by("-paid_at").first()
    pay_line = f"Mode : {last_pay.get_method_display()} ({fmt_fcfa(last_pay.amount)})" if last_pay else "Vente à crédit (acompte 0 FCFA)"
    ref_line = f" · Réf. {last_pay.transaction_ref}" if (last_pay and last_pay.transaction_ref) else ""

    story = [
        _header_block(
            "REÇU &amp; BON DE SORTIE",
            [
                f"Facture <font color='#16233E'><b>{invoice.invoice_number}</b></font>",
                f"Validée le {fmt_dt(invoice.validated_at or invoice.created_at)}",
                f"Statut : <font color='#16233E'><b>{status_label}</b></font>",
            ],
            w,
            st,
        ),
        Spacer(1, 4 * mm),
        _info_box(
            f"<b><font color='#16233E'>Client :</font></b> {_client_name(invoice.customer.full_name)}<br/>"
            f"<b><font color='#16233E'>{pay_line}</font></b>{ref_line}<br/>"
            f"Total : {fmt_fcfa(invoice.total_amount)} · Réglé : {fmt_fcfa(invoice.paid_amount)} · Reste dû : <b>{fmt_fcfa(invoice.balance_due)}</b>",
            w,
            st,
        ),
        Spacer(1, 4 * mm),
        Paragraph("Autorisation de sortie magasin — Articles à remettre", st["section"]),
    ]

    rows = [["Réf.", "Article", "Qté à sortir"]]
    for item in invoice.items.all():
        rows.append([
            Paragraph(f"<font name='Courier' size='7.5'>{item.product_sku_snapshot}</font>", st["cell_muted"]),
            Paragraph(item.product_name_snapshot, st["cell"]),
            f"{fmt_qty(item.quantity)} {item.unit_snapshot}",
        ])
    t = Table(rows, colWidths=[w * 0.22, w * 0.54, w * 0.24])
    ts = _table_style()
    ts.add("ALIGN", (2, 0), (2, -1), "RIGHT")
    ts.add("FONTNAME", (2, 1), (2, -1), "Helvetica-Bold")
    t.setStyle(ts)
    story.append(t)
    story.append(Spacer(1, 8 * mm))

    sig = Table([["Visa caissier", "Visa magasinier", "Signature client"]], colWidths=[w / 3, w / 3, w / 3])
    sig.setStyle(TableStyle([
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 7.8),
        ("TEXTCOLOR", (0, 0), (-1, -1), INK_SECONDARY),
        ("TOPPADDING", (0, 0), (-1, -1), 16),
        ("LINEABOVE", (0, 0), (-1, -1), 0.5, LINE_STRONG),
    ]))
    story.append(sig)
    story.append(Spacer(1, 6 * mm))
    story.append(_footer_block(company, w, st))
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
                f"Facture <font color='#16233E'><b>{inv.invoice_number}</b></font>",
                f"Date prévue : <font color='#16233E'><b>{delivery.scheduled_date.strftime('%d/%m/%Y')}</b></font>",
                f"Statut : {delivery.get_status_display()}",
            ],
            w,
            st,
        ),
        Spacer(1, 5 * mm),
        _info_box(
            f"<b><font color='#16233E'>Destinataire :</font></b> {_client_name(inv.customer.full_name)}<br/>"
            f"<b><font color='#16233E'>Chantier :</font></b> {delivery.delivery_address} · Contact : {delivery.site_contact}<br/>"
            f"<b><font color='#16233E'>Transporteur :</font></b> {delivery.partner.name} ({delivery.partner.contact_phone or '—'})",
            w,
            st,
        ),
        Spacer(1, 5 * mm),
    ]

    rows = [["Réf.", "Matériaux / Désignation", "Quantité", "Contrôle réception"]]
    for item in inv.items.all():
        rows.append([
            Paragraph(f"<font name='Courier' size='7.5'>{item.product_sku_snapshot}</font>", st["cell_muted"]),
            Paragraph(item.product_name_snapshot, st["cell"]),
            f"{fmt_qty(item.quantity)} {item.unit_snapshot}",
            "[  ] Conforme",
        ])
    t = Table(rows, colWidths=[w * 0.16, w * 0.48, w * 0.16, w * 0.20])
    ts = _table_style()
    ts.add("ALIGN", (2, 0), (2, -1), "RIGHT")
    t.setStyle(ts)
    story.append(t)
    story.append(Spacer(1, 14 * mm))

    sig = Table(
        [["Départ magasin (nom & visa)", "Chauffeur / transporteur", "Réception chantier (client)"]],
        colWidths=[w / 3, w / 3, w / 3],
    )
    sig.setStyle(TableStyle([
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("FONTNAME", (0, 0), (-1, -1), "Helvetica-Bold"),
        ("FONTSIZE", (0, 0), (-1, -1), 8),
        ("TEXTCOLOR", (0, 0), (-1, -1), INK_SECONDARY),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 36),
        ("BOX", (0, 0), (-1, -1), 0.5, LINE_STRONG),
        ("INNERGRID", (0, 0), (-1, -1), 0.5, LINE_STRONG),
    ]))
    story.append(sig)
    story.append(Spacer(1, 8 * mm))
    story.append(_footer_block(company, w, st))
    doc.build(story)
    return buf.getvalue()


# 4. Relevé de compte client à crédit
def build_customer_statement_pdf(customer) -> bytes:
    buf = io.BytesIO()
    margin = 16 * mm
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=margin)
    w = A4[0] - 2 * margin
    st = _styles()
    company = CompanySettings.get_solo()
    now = timezone.localtime(timezone.now(), LOME_TZ)

    story = [
        _header_block(
            "RELEVÉ DE COMPTE CLIENT",
            [
                f"Édité le {now.strftime('%d/%m/%Y à %H:%M')}",
                f"Plafond : <font color='#16233E'><b>{fmt_fcfa(customer.credit_limit)}</b></font>",
                f"Encours : <font color='#A63E20'><b>{fmt_fcfa(customer.current_balance)}</b></font>",
            ],
            w,
            st,
        ),
        Spacer(1, 5 * mm),
        _info_box(
            f"<b><font color='#16233E'>Client :</font></b> {_client_name(customer.full_name)}<br/><font size='8' color='#6B6760'>Type : {customer.get_type_display()}</font><br/>"
            f"Tél. : {customer.phone or '—'} · Adresse : {customer.address or '—'} · Contact : {customer.manager_name or '—'}<br/>"
            f"Crédit disponible : <b><font color='#1B6B49'>{fmt_fcfa(customer.available_credit)}</font></b>",
            w,
            st,
        ),
        Spacer(1, 5 * mm),
        Paragraph("Factures émises et suivi des règlements", st["section"]),
    ]

    rows = [["N° Facture", "Date", "Statut", "Total", "Réglé", "Reste dû", "Âge"]]
    for inv in customer.invoices.exclude(status=InvoiceStatus.CANCELLED).order_by("-created_at"):
        age = f"{(now.date() - timezone.localtime(inv.created_at, LOME_TZ).date()).days} j" if inv.balance_due > 0 else "—"
        rows.append([
            Paragraph(f"<font name='Courier' size='7.8'>{inv.invoice_number}</font>", st["cell"]),
            timezone.localtime(inv.created_at, LOME_TZ).strftime("%d/%m/%Y"),
            SHORT_STATUS.get(inv.status, inv.display_status),
            fmt_fcfa(inv.total_amount),
            fmt_fcfa(inv.paid_amount),
            fmt_fcfa(inv.balance_due),
            age,
        ])
    t = Table(rows, colWidths=[w * 0.17, w * 0.12, w * 0.15, w * 0.15, w * 0.15, w * 0.16, w * 0.10])
    ts = _table_style()
    ts.add("ALIGN", (3, 0), (-1, -1), "RIGHT")
    ts.add("FONTNAME", (5, 1), (5, -1), "Helvetica-Bold")
    t.setStyle(ts)
    story.append(t)
    story.append(Spacer(1, 8 * mm))
    story.append(_footer_block(company, w, st))
    doc.build(story)
    return buf.getvalue()


# 5. Rapport de clôture de caisse journalière
def build_cash_closing_pdf(session) -> bytes:
    buf = io.BytesIO()
    margin = 16 * mm
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=margin)
    w = A4[0] - 2 * margin
    st = _styles()
    company = CompanySettings.get_solo()

    payments = list(session.payments.select_related("invoice", "invoice__customer").order_by("paid_at"))
    by_method = {m: Decimal("0.00") for m in PaymentMethod.values}
    for p in payments:
        by_method[p.method] = by_method.get(p.method, Decimal("0.00")) + p.amount

    story = [
        _header_block(
            "RAPPORT DE CLÔTURE DE CAISSE",
            [
                f"Caissier : <font color='#16233E'><b>{_clean_name(session.cashier.full_name)}</b></font>",
                f"Ouverture : {fmt_dt(session.opened_at)}",
                f"Clôture : {fmt_dt(session.closed_at)}",
            ],
            w,
            st,
        ),
        Spacer(1, 5 * mm),
        Paragraph("Synthèse financière de la session", st["section"]),
    ]

    summary_rows = [
        ["Poste", "Montant"],
        ["Fond de caisse d'ouverture", fmt_fcfa(session.opening_float)],
        ["Encaissements espèces (session)", fmt_fcfa(by_method[PaymentMethod.CASH])],
        ["Espèces théoriques attendues", fmt_fcfa(session.expected_cash)],
        ["Espèces réellement comptées", fmt_fcfa(session.counted_cash) if session.counted_cash is not None else "Session ouverte"],
        ["Écart de caisse (compté − attendu)", fmt_fcfa(session.variance) if session.variance is not None else "—"],
        ["Encaissements Mobile Money (hors tiroir)", fmt_fcfa(by_method[PaymentMethod.MOBILE_MONEY])],
        ["Encaissements virements bancaires (hors tiroir)", fmt_fcfa(by_method[PaymentMethod.BANK_TRANSFER])],
    ]
    stbl = Table(summary_rows, colWidths=[w * 0.68, w * 0.32])
    sts = _table_style()
    sts.add("ALIGN", (1, 0), (1, -1), "RIGHT")
    sts.add("FONTNAME", (0, 5), (-1, 5), "Helvetica-Bold")
    sts.add("BACKGROUND", (0, 5), (-1, 5), SURFACE_SUBTLE)
    stbl.setStyle(sts)
    story.append(stbl)

    if session.notes:
        story.append(Spacer(1, 4 * mm))
        story.append(_info_box(f"<b><font color='#16233E'>Observations :</font></b> {session.notes}", w, st))

    story.append(Spacer(1, 5 * mm))
    story.append(Paragraph(f"Détail des encaissements ({len(payments)} opération{'s' if len(payments) > 1 else ''})", st["section"]))
    prows = [["Heure", "Facture", "Client", "Mode", "Référence", "Montant"]]
    for p in payments:
        prows.append([
            timezone.localtime(p.paid_at, LOME_TZ).strftime("%H:%M"),
            Paragraph(f"<font name='Courier' size='7.5'>{p.invoice.invoice_number}</font>", st["cell"]),
            Paragraph(_client_name(p.invoice.customer.full_name), st["cell"]),
            p.get_method_display(),
            p.transaction_ref or "—",
            fmt_fcfa(p.amount),
        ])
    if not payments:
        prows.append(["—", "Aucun encaissement enregistré sur cette session.", "", "", "", ""])
    pt = Table(prows, colWidths=[w * 0.09, w * 0.18, w * 0.25, w * 0.16, w * 0.15, w * 0.17])
    pts = _table_style()
    pts.add("ALIGN", (5, 0), (5, -1), "RIGHT")
    pt.setStyle(pts)
    story.append(pt)
    story.append(Spacer(1, 8 * mm))
    story.append(_footer_block(company, w, st))
    doc.build(story)
    return buf.getvalue()


# 6. État périodique des commissions transport (PDF)
def build_transport_commissions_pdf(partner, deliveries, period_start, period_end) -> bytes:
    buf = io.BytesIO()
    margin = 16 * mm
    doc = SimpleDocTemplate(buf, pagesize=A4, leftMargin=margin, rightMargin=margin, topMargin=margin, bottomMargin=margin)
    w = A4[0] - 2 * margin
    st = _styles()
    company = CompanySettings.get_solo()

    total_billed = sum((d.fee_billed_to_client for d in deliveries), Decimal("0.00"))
    total_partner = sum((d.partner_commission_amount for d in deliveries), Decimal("0.00"))
    total_net = sum((d.company_net_amount for d in deliveries), Decimal("0.00"))
    total_unpaid = sum((d.partner_commission_amount for d in deliveries if d.settlement_id is None), Decimal("0.00"))

    story = [
        _header_block(
            "ÉTAT DES COMMISSIONS TRANSPORT",
            [
                f"Transporteur : <font color='#16233E'><b>{partner.name}</b></font>",
                f"Période : {period_start.strftime('%d/%m/%Y')} au {period_end.strftime('%d/%m/%Y')}",
                f"Solde à reverser : <font color='#A63E20'><b>{fmt_fcfa(total_unpaid)}</b></font>",
            ],
            w,
            st,
        ),
        Spacer(1, 5 * mm),
    ]

    rows = [["Date", "Facture", "Client", "Frais client", "Taux", "Part transport", "Marge nette", "Reversé"]]
    for d in deliveries:
        rows.append([
            d.scheduled_date.strftime("%d/%m/%Y"),
            d.invoice.invoice_number,
            Paragraph(_client_name(d.invoice.customer.full_name), st["cell"]),
            fmt_fcfa(d.fee_billed_to_client),
            f"{(d.partner_rate_snapshot * 100):.0f} %",
            fmt_fcfa(d.partner_commission_amount),
            fmt_fcfa(d.company_net_amount),
            "Oui" if d.settlement_id else "À régler",
        ])
    rows.append(["TOTAL", f"{len(deliveries)} livr.", "", fmt_fcfa(total_billed), "", fmt_fcfa(total_partner), fmt_fcfa(total_net), fmt_fcfa(total_unpaid)])

    t = Table(rows, colWidths=[w * 0.10, w * 0.175, w * 0.155, w * 0.125, w * 0.055, w * 0.13, w * 0.125, w * 0.135])
    ts = _table_style()
    ts.add("ALIGN", (3, 0), (-1, -1), "RIGHT")
    ts.add("FONTNAME", (1, 1), (1, -2), "Courier")
    ts.add("FONTSIZE", (1, 1), (1, -2), 7.5)
    ts.add("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold")
    ts.add("BACKGROUND", (0, -1), (-1, -1), SURFACE_MUTED)
    ts.add("LINEABOVE", (0, -1), (-1, -1), 0.75, INK)
    t.setStyle(ts)
    story.append(t)
    story.append(Spacer(1, 8 * mm))
    story.append(_footer_block(company, w, st))
    doc.build(story)
    return buf.getvalue()


# 6b. Export Excel (.xlsx) des commissions transport
def export_commissions_xlsx(partner, deliveries, period_start, period_end) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Commissions Transport"

    header_fill = PatternFill(start_color="161513", end_color="161513", fill_type="solid")
    total_fill = PatternFill(start_color="F3F1EC", end_color="F3F1EC", fill_type="solid")
    header_font = Font(color="FFFFFF", bold=True, size=10)
    bold_font = Font(bold=True, size=10, color="181715")
    thin = Side(border_style="thin", color="D6D3CC")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)

    company = CompanySettings.get_solo()
    ws.append([f"{company.company_name} — État des commissions transport"])
    ws["A1"].font = Font(bold=True, size=13, color="181715")
    ws.append([f"Partenaire : {partner.name} | Période : {period_start.strftime('%d/%m/%Y')} au {period_end.strftime('%d/%m/%Y')}"])
    ws.append([])

    headers = ["Date prévue", "N° Facture", "Client", "Adresse chantier", "Statut livraison", "Frais facturés (FCFA)", "Taux partenaire", "Commission partenaire (FCFA)", "Part nette entreprise (FCFA)", "Statut reversement"]
    ws.append(headers)
    for col in range(1, len(headers) + 1):
        cell = ws.cell(row=4, column=col)
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")
        cell.border = border

    total_billed = Decimal("0.00")
    total_partner = Decimal("0.00")
    total_net = Decimal("0.00")

    for d in deliveries:
        total_billed += d.fee_billed_to_client
        total_partner += d.partner_commission_amount
        total_net += d.company_net_amount
        ws.append([
            d.scheduled_date.strftime("%d/%m/%Y"),
            d.invoice.invoice_number,
            _client_name(d.invoice.customer.full_name),
            d.delivery_address,
            d.get_status_display(),
            float(d.fee_billed_to_client),
            float(d.partner_rate_snapshot),
            float(d.partner_commission_amount),
            float(d.company_net_amount),
            "Reversé" if d.settlement_id else "En attente",
        ])

    ws.append(["TOTAL", "", f"{len(deliveries)} livraisons", "", "", float(total_billed), "", float(total_partner), float(total_net), ""])
    last_row = ws.max_row
    for col in range(1, len(headers) + 1):
        cell = ws.cell(row=last_row, column=col)
        cell.font = bold_font
        cell.fill = total_fill
        cell.border = border

    for r in range(5, last_row + 1):
        for col in (6, 8, 9):
            ws.cell(row=r, column=col).number_format = "#,##0"
        ws.cell(row=r, column=7).number_format = "0%"

    widths = [14, 18, 28, 32, 16, 20, 14, 24, 22, 18]
    for i, w in enumerate(widths, start=1):
        ws.column_dimensions[ws.cell(row=4, column=i).column_letter].width = w

    out = io.BytesIO()
    wb.save(out)
    return out.getvalue()
