import os, re, sys, json
from playwright.sync_api import sync_playwright

BASE=os.environ.get("QC_BASE_URL","http://127.0.0.1:8017")
OUT="/workspace/batipro-gestion/qc/redesign-v4"
PREFIX=os.environ.get("QC_PREFIX","")
os.makedirs(OUT,exist_ok=True)
text=open("/workspace/batipro-gestion-acces-demo.txt",encoding="utf-8").read()
creds={}
for b in re.split(r"\n(?=Rôle\s*:)",text):
    mr=re.search(r"\(([A-Z_]+)\)",b)
    mu=re.search(r"Identifiant\s*:\s*(\S+)",b)
    mp=re.search(r"Mot de passe\s*:\s*(\S+)",b)
    if mr and mu and mp: creds[mr.group(1)]=(mu.group(1),mp.group(1))

errors=[]
def check(page,name):
    data=page.evaluate("""() => {
      const issues=[];
      const ov=document.documentElement.scrollWidth-window.innerWidth;
      if(ov>0) issues.push('page overflow '+ov);
      document.querySelectorAll('.data-table-wrap').forEach(w=>{
        if(w.offsetParent!==null && w.scrollWidth>w.clientWidth+1) issues.push('table overflow '+(w.scrollWidth-w.clientWidth));
      });
      return issues;
    }""")
    print(name, "issues",data)

def shot(page,name,full=True):
    page.wait_for_timeout(200)
    check(page,name)
    page.screenshot(path=os.path.join(OUT,PREFIX+name+".png"),full_page=full)

with sync_playwright() as p:
  browser=p.chromium.launch(executable_path="/usr/bin/google-chrome",headless=True)
  for vp,size in [("desktop",{"width":1440,"height":900}),("mobile",{"width":390,"height":844})]:
    ctx=browser.new_context(viewport=size)
    page=ctx.new_page()
    page.on("pageerror",lambda e:errors.append("page: "+str(e)))
    page.on("console",lambda m:errors.append("console: "+m.type+" "+m.text) if m.type=="error" else None)
    u,pw=creds["CHEF_ENTREPRISE"]
    page.goto(BASE+"/login/",wait_until="networkidle")
    page.fill("#username",u);page.fill("#password",pw)
    page.click("button[type=submit]");page.wait_for_load_state("networkidle")

    page.goto(BASE+"/livraisons/",wait_until="networkidle")
    shot(page,"01-livraisons-"+vp)
    page.locator("[data-delivery-menu]:visible").first.click()
    shot(page,"01b-livraisons-modal-"+vp,False)

    page.goto(BASE+"/system/override/",wait_until="networkidle")
    shot(page,"02-corrections-"+vp)
    page.locator("#ovr-tab-balance").click()
    shot(page,"02b-corrections-regularisation-"+vp)

    page.goto(BASE+"/facturation/",wait_until="networkidle")
    shot(page,"03-facturation-"+vp)
    if vp=="desktop":
      print(json.dumps(page.evaluate("""() => {
        const t=document.querySelector('table');
        return Array.from(t.querySelectorAll('tbody tr')).map(tr=>{
          const td=tr.children[1], d=td.querySelector('div');
          const rg=document.createRange(); rg.selectNodeContents(d);
          return {text:d.textContent,width:Math.round(td.getBoundingClientRect().width),lines:rg.getClientRects().length,height:Math.round(d.getBoundingClientRect().height)};
        });
      }"""),ensure_ascii=False))
      print(page.evaluate("""() => Array.from(document.querySelectorAll('table tbody tr:first-child td')).map(td=>Math.round(td.getBoundingClientRect().width))"""))
      first=page.locator("table tbody tr").filter(has_text="En attente").first
      btn=first.locator("[data-doc-toggle]")
      btn.scroll_into_view_if_needed()
      page.wait_for_timeout(150)
      btn.click()
      print("menu visible",first.locator("[data-doc-menu]").is_visible(),first.locator("[data-doc-menu]").inner_text())
      shot(page,"03b-facturation-menu-"+vp,False)
      page.keyboard.press("Escape")
      print("menu closed",not first.locator("[data-doc-menu]").is_visible())
      last=page.locator("[data-doc-toggle]").last
      last.scroll_into_view_if_needed();page.wait_for_timeout(150);last.click()
      print("last menu",page.locator("[data-doc-menu]:visible").bounding_box())
      page.keyboard.press("Escape")

    page.goto(BASE+"/clients/",wait_until="networkidle")
    page.locator('[data-open-modal="edit-client-modal"]:visible').first.click()
    shot(page,"04-clients-modifier-"+vp,False)
    ctx.close()
  browser.close()
print("ERRORS",errors)
