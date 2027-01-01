import os
import re
import subprocess
import sys
from playwright.sync_api import sync_playwright

BASE_URL = os.environ.get("QC_BASE_URL", "http://127.0.0.1:8017")
OUT_DIR = "/workspace/batipro-gestion/qc/redesign-v2"
CREDS_FILE = "/workspace/batipro-gestion-acces-demo.txt"
os.makedirs(OUT_DIR, exist_ok=True)


def load_creds(path):
    creds = {}
    with open(path, "r", encoding="utf-8") as fh:
        text = fh.read()
    blocks = re.split(r"\n(?=Rôle\s*:)", text)
    for b in blocks:
        m_role = re.search(r"\(([A-Z_]+)\)", b)
        m_user = re.search(r"Identifiant\s*:\s*(\S+)", b)
        m_pass = re.search(r"Mot de passe\s*:\s*(\S+)", b)
        if m_role and m_user and m_pass:
            creds[m_role.group(1)] = (m_user.group(1), m_pass.group(1))
    return creds


def login_as(page, username, password):
    page.goto(f"{BASE_URL}/login/", wait_until="networkidle")
    page.fill("#username", username)
    page.fill("#password", password)
    page.click("button[type=submit]")
    page.wait_for_load_state("networkidle")


def check_overflow(page):
    return page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")


def render_pdfs_and_email():
    # Generate all 6 PDFs + stock alert email HTML via Django ORM on local DB
    code = """
import os
from datetime import timedelta
from django.utils import timezone
from gestion.models import CashSession, Customer, CustomerType, Delivery, DeliveryPartner, Invoice, InvoiceStatus, Product
from gestion.services.pdfs import (
    build_cash_closing_pdf,
    build_customer_statement_pdf,
    build_delivery_note_pdf,
    build_invoice_pdf,
    build_receipt_and_exit_slip_pdf,
    build_transport_commissions_pdf,
)
from gestion.services.alerts import build_alert_email

out = "/workspace/batipro-gestion/qc/redesign-v2"
inv_paid = Invoice.objects.filter(status__in=[InvoiceStatus.PAID, InvoiceStatus.PARTIAL]).order_by("-created_at").first()
inv_any = Invoice.objects.order_by("-created_at").first()
delivery = Delivery.objects.select_related("invoice", "partner").first()
cust_gros = Customer.objects.filter(type=CustomerType.GROS_CLIENT).first()
session = CashSession.objects.order_by("-opened_at").first()
partner = DeliveryPartner.objects.first()
deliveries = list(Delivery.objects.filter(partner=partner).select_related("invoice", "invoice__customer"))
today = timezone.localdate()

pdfs = {
    "pdf-01-facture-a4": build_invoice_pdf(inv_any, "A4"),
    "pdf-02-recu-sortie": build_receipt_and_exit_slip_pdf(inv_paid),
    "pdf-03-bon-livraison": build_delivery_note_pdf(delivery),
    "pdf-04-releve-client": build_customer_statement_pdf(cust_gros),
    "pdf-05-cloture-caisse": build_cash_closing_pdf(session),
    "pdf-06-commissions-transport": build_transport_commissions_pdf(partner, deliveries, today - timedelta(days=30), today),
}
for name, data in pdfs.items():
    p = f"{out}/{name}.pdf"
    with open(p, "wb") as fh:
        fh.write(data)

prod = Product.objects.filter(sku="FER-HA12").first() or Product.objects.first()
subj, txt, html = build_alert_email(prod, prod.stock_qty, prod.alert_threshold, timezone.now())
with open(f"{out}/email-alerte-stock.html", "w", encoding="utf-8") as fh:
    fh.write(html)
print("EMAIL SUBJECT:", subj)
"""
    subprocess.run([".venv/bin/python", "manage.py", "shell", "-c", code], check=True)
    for name in [
        "pdf-01-facture-a4",
        "pdf-02-recu-sortie",
        "pdf-03-bon-livraison",
        "pdf-04-releve-client",
        "pdf-05-cloture-caisse",
        "pdf-06-commissions-transport",
    ]:
        pdf_path = f"{OUT_DIR}/{name}.pdf"
        subprocess.run(["pdftoppm", "-png", "-r", "150", "-singlefile", pdf_path, f"{OUT_DIR}/{name}"], check=True)


def main():
    creds = load_creds(CREDS_FILE)
    console_errors = []
    page_errors = []
    overflows = []

    render_pdfs_and_email()

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path="/usr/bin/google-chrome")

        # Email preview on mobile 390x844
        ectx = browser.new_context(viewport={"width": 390, "height": 844})
        epage = ectx.new_page()
        epage.goto(f"file://{OUT_DIR}/email-alerte-stock.html", wait_until="load")
        epage.wait_for_timeout(200)
        epage.screenshot(path=f"{OUT_DIR}/email-alerte-stock-mobile.png", full_page=True)
        ectx.close()

        for vp_name, vp in [("desktop", {"width": 1440, "height": 900}), ("mobile", {"width": 390, "height": 844})]:
            # 1. Login + Chef screens (dashboard, clients, livraisons, audit, override, 404)
            ctx = browser.new_context(viewport=vp)
            page = ctx.new_page()
            cur = ["login"]
            page.on("console", lambda msg: console_errors.append((f"{cur[0]}-{vp_name}", msg.text)) if msg.type == "error" else None)
            page.on("pageerror", lambda err: page_errors.append((f"{cur[0]}-{vp_name}", str(err))))

            page.goto(f"{BASE_URL}/login/", wait_until="networkidle")
            page.wait_for_timeout(300)
            ov = check_overflow(page)
            if ov > 0: overflows.append((f"login-{vp_name}", ov))
            page.screenshot(path=f"{OUT_DIR}/01-login-{vp_name}.png", full_page=True)

            login_as(page, *creds["CHEF_ENTREPRISE"])

            for slug, path, wait_ms in [
                ("02-dashboard", "/dashboard/", 700),
                ("06-clients", "/clients/", 300),
                ("08-livraisons", "/livraisons/", 300),
                ("10-audit", "/audit/", 300),
                ("11-override", "/system/override/", 300),
            ]:
                cur[0] = slug
                page.goto(f"{BASE_URL}{path}", wait_until="networkidle")
                page.wait_for_timeout(wait_ms)
                ov = check_overflow(page)
                if ov > 0: overflows.append((f"{slug}-{vp_name}", ov))
                page.screenshot(path=f"{OUT_DIR}/{slug}-{vp_name}.png", full_page=True)

            if vp_name == "desktop":
                cur[0] = "13-error-404"
                page.goto(f"{BASE_URL}/page-inexistante/", wait_until="networkidle")
                page.wait_for_timeout(200)
                page.screenshot(path=f"{OUT_DIR}/13-error-404-desktop.png", full_page=True)
            ctx.close()

            # 2. Facturier (facturation + 403)
            ctx = browser.new_context(viewport=vp)
            page = ctx.new_page()
            cur = ["03-facturation"]
            page.on("console", lambda msg: console_errors.append((f"{cur[0]}-{vp_name}", msg.text)) if msg.type == "error" else None)
            page.on("pageerror", lambda err: page_errors.append((f"{cur[0]}-{vp_name}", str(err))))
            login_as(page, *creds["FACTURIER"])
            page.goto(f"{BASE_URL}/facturation/", wait_until="networkidle")
            page.wait_for_timeout(300)
            first_btn = page.locator("#search-results button").first
            if first_btn.count() > 0:
                first_btn.click()
                page.wait_for_timeout(200)
            ov = check_overflow(page)
            if ov > 0: overflows.append((f"03-facturation-{vp_name}", ov))
            page.screenshot(path=f"{OUT_DIR}/03-facturation-{vp_name}.png", full_page=True)
            if vp_name == "desktop":
                cur[0] = "12-error-403"
                page.goto(f"{BASE_URL}/dashboard/", wait_until="networkidle")
                page.wait_for_timeout(200)
                page.screenshot(path=f"{OUT_DIR}/12-error-403-desktop.png", full_page=True)
            ctx.close()

            # 3. Caissier (caisse + caisse_pay)
            ctx = browser.new_context(viewport=vp)
            page = ctx.new_page()
            cur = ["04-caisse"]
            page.on("console", lambda msg: console_errors.append((f"{cur[0]}-{vp_name}", msg.text)) if msg.type == "error" else None)
            page.on("pageerror", lambda err: page_errors.append((f"{cur[0]}-{vp_name}", str(err))))
            login_as(page, *creds["CAISSIER"])
            page.goto(f"{BASE_URL}/caisse/", wait_until="networkidle")
            page.wait_for_timeout(300)
            ov = check_overflow(page)
            if ov > 0: overflows.append((f"04-caisse-{vp_name}", ov))
            page.screenshot(path=f"{OUT_DIR}/04-caisse-{vp_name}.png", full_page=True)

            pay_link = page.locator("a[href*='/caisse/facture/']").first
            if pay_link.count() > 0:
                cur[0] = "05-caisse-pay"
                href = pay_link.get_attribute("href")
                page.goto(f"{BASE_URL}{href}", wait_until="networkidle")
                page.wait_for_timeout(300)
                ov = check_overflow(page)
                if ov > 0: overflows.append((f"05-caisse-pay-{vp_name}", ov))
                page.screenshot(path=f"{OUT_DIR}/05-caisse-pay-{vp_name}.png", full_page=True)
            ctx.close()

            # 4. Gestionnaire Stock (stocks)
            ctx = browser.new_context(viewport=vp)
            page = ctx.new_page()
            cur = ["07-stocks"]
            page.on("console", lambda msg: console_errors.append((f"{cur[0]}-{vp_name}", msg.text)) if msg.type == "error" else None)
            page.on("pageerror", lambda err: page_errors.append((f"{cur[0]}-{vp_name}", str(err))))
            login_as(page, *creds["GESTIONNAIRE_STOCK"])
            page.goto(f"{BASE_URL}/stocks/", wait_until="networkidle")
            page.wait_for_timeout(300)
            ov = check_overflow(page)
            if ov > 0: overflows.append((f"07-stocks-{vp_name}", ov))
            page.screenshot(path=f"{OUT_DIR}/07-stocks-{vp_name}.png", full_page=True)
            ctx.close()

            # 5. Admin (parametres)
            ctx = browser.new_context(viewport=vp)
            page = ctx.new_page()
            cur = ["09-parametres"]
            page.on("console", lambda msg: console_errors.append((f"{cur[0]}-{vp_name}", msg.text)) if msg.type == "error" else None)
            page.on("pageerror", lambda err: page_errors.append((f"{cur[0]}-{vp_name}", str(err))))
            login_as(page, *creds["ADMIN"])
            page.goto(f"{BASE_URL}/parametres/", wait_until="networkidle")
            page.wait_for_timeout(300)
            ov = check_overflow(page)
            if ov > 0: overflows.append((f"09-parametres-{vp_name}", ov))
            page.screenshot(path=f"{OUT_DIR}/09-parametres-{vp_name}.png", full_page=True)
            ctx.close()

        browser.close()

    print("CONSOLE_ERRORS:", len(console_errors), console_errors)
    print("PAGE_ERRORS:", len(page_errors), page_errors)
    print("OVERFLOWS:", len(overflows), overflows)


if __name__ == "__main__":
    main()
