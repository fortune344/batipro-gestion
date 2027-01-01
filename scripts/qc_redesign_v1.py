import os
import re
import sys
from playwright.sync_api import sync_playwright

BASE_URL = os.environ.get("QC_BASE_URL", "http://127.0.0.1:8017")
OUT_DIR = "/workspace/batipro-gestion/qc/redesign-v1"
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


def check_page(page, name):
    overflow = page.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
    return overflow


def main():
    creds = load_creds(CREDS_FILE)
    required = ["CHEF_ENTREPRISE", "FACTURIER", "CAISSIER"]
    for r in required:
        if r not in creds:
            print(f"MISSING CREDENTIAL FOR {r}", file=sys.stderr)
            sys.exit(1)

    console_errors = []
    page_errors = []
    overflows = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True, executable_path="/usr/bin/google-chrome")

        for vp_name, vp in [("desktop", {"width": 1440, "height": 900}), ("mobile", {"width": 390, "height": 844})]:
            # 1. Login
            ctx = browser.new_context(viewport=vp)
            page = ctx.new_page()
            page.on("console", lambda msg: console_errors.append((f"login-{vp_name}", msg.text)) if msg.type == "error" else None)
            page.on("pageerror", lambda err: page_errors.append((f"login-{vp_name}", str(err))))
            page.goto(f"{BASE_URL}/login/", wait_until="networkidle")
            page.wait_for_timeout(400)
            ov = check_page(page, f"login-{vp_name}")
            if ov > 0:
                overflows.append((f"login-{vp_name}", ov))
            page.screenshot(path=f"{OUT_DIR}/01-login-{vp_name}.png", full_page=True)

            # 2. Dashboard (Chef)
            login_as(page, *creds["CHEF_ENTREPRISE"])
            page.goto(f"{BASE_URL}/dashboard/", wait_until="networkidle")
            page.wait_for_timeout(800)
            ov = check_page(page, f"dashboard-{vp_name}")
            if ov > 0:
                overflows.append((f"dashboard-{vp_name}", ov))
            page.screenshot(path=f"{OUT_DIR}/02-dashboard-{vp_name}.png", full_page=True)

            if vp_name == "desktop":
                page.goto(f"{BASE_URL}/dashboard/?period=month", wait_until="networkidle")
                page.wait_for_timeout(600)
                page.screenshot(path=f"{OUT_DIR}/02b-dashboard-empty-month-desktop.png", full_page=True)
            ctx.close()

            # 3. Facturation (Facturier)
            ctx = browser.new_context(viewport=vp)
            page = ctx.new_page()
            page.on("console", lambda msg: console_errors.append((f"facturation-{vp_name}", msg.text)) if msg.type == "error" else None)
            page.on("pageerror", lambda err: page_errors.append((f"facturation-{vp_name}", str(err))))
            login_as(page, *creds["FACTURIER"])
            page.goto(f"{BASE_URL}/facturation/", wait_until="networkidle")
            page.wait_for_timeout(400)
            # Click first product to show populated cart + active CTA
            first_btn = page.locator("#search-results button").first
            if first_btn.count() > 0:
                first_btn.click()
                page.wait_for_timeout(200)
            ov = check_page(page, f"facturation-{vp_name}")
            if ov > 0:
                overflows.append((f"facturation-{vp_name}", ov))
            page.screenshot(path=f"{OUT_DIR}/03-facturation-{vp_name}.png", full_page=True)
            ctx.close()

            # 4. Caisse + Caisse Pay (Caissier)
            ctx = browser.new_context(viewport=vp)
            page = ctx.new_page()
            page.on("console", lambda msg: console_errors.append((f"caisse-{vp_name}", msg.text)) if msg.type == "error" else None)
            page.on("pageerror", lambda err: page_errors.append((f"caisse-{vp_name}", str(err))))
            login_as(page, *creds["CAISSIER"])
            page.goto(f"{BASE_URL}/caisse/", wait_until="networkidle")
            page.wait_for_timeout(400)
            ov = check_page(page, f"caisse-{vp_name}")
            if ov > 0:
                overflows.append((f"caisse-{vp_name}", ov))
            page.screenshot(path=f"{OUT_DIR}/04-caisse-{vp_name}.png", full_page=True)

            # Navigate to first pending invoice pay screen
            pay_link = page.locator("a[href*='/caisse/facture/']").first
            if pay_link.count() > 0:
                href = pay_link.get_attribute("href")
                page.goto(f"{BASE_URL}{href}", wait_until="networkidle")
                page.wait_for_timeout(400)
                ov = check_page(page, f"caisse-pay-{vp_name}")
                if ov > 0:
                    overflows.append((f"caisse-pay-{vp_name}", ov))
                page.screenshot(path=f"{OUT_DIR}/05-caisse-pay-{vp_name}.png", full_page=True)
            ctx.close()

        browser.close()

    print("CONSOLE_ERRORS:", len(console_errors), console_errors)
    print("PAGE_ERRORS:", len(page_errors), page_errors)
    print("OVERFLOWS:", len(overflows), overflows)


if __name__ == "__main__":
    main()
