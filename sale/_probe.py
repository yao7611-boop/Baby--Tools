
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b=p.chromium.launch()
    for name in ["女裝","男裝","女童裝","男童裝","女幼童裝","男幼童裝","嬰兒裝"]:
        g=b.new_page(locale="zh-TW",viewport={"width":1280,"height":1000})
        try:
            g.goto("https://www.gap.tw/plp/19082100002378.html?tags=PRM_MKD",wait_until="domcontentloaded");g.wait_for_selector("a[href*='/pdp/']",timeout=40000)
            g.evaluate("""n=>{const h=[...document.querySelectorAll('*')].filter(e=>!e.children.length&&e.textContent.trim()==='減價商品').pop();let b=h;while(b&&![...b.querySelectorAll('*')].some(e=>!e.children.length&&e.textContent.trim()==='嬰兒裝'))b=b.parentElement;[...b.querySelectorAll('*')].find(e=>!e.children.length&&e.textContent.trim()===n).click()}""",name)
            g.wait_for_timeout(5000);print("PROBE",name,[x.url for x in g.context.pages])
        except Exception as e: print("PROBE",name,str(e)[:200])
        g.close()
