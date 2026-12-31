"""抓 Gap 台灣官網的特價商品，更新 sale/deals.json 給特價追蹤站用。

只讀公開的減價商品列表頁，一天一次。抓不到時保留上次的商品和查價日期，並讓這次執行顯示失敗。
ZARA（403）和 UNIQLO（商品資料連線被切斷）會拒絕 GitHub 的自動程式，所以這裡不抓；
檔案裡這兩家的商品每週五另外查（merge_deals.py），保留 10 天，過期就移除，避免顯示舊價格。
"""
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

OUT = Path(__file__).with_name("deals.json")
TODAY = datetime.now(timezone(timedelta(hours=8))).date()
MIN_FOUND, KEEP_DAYS, MAX_SCROLL = 3, 10, 400

PLP = "https://www.gap.tw/plp/{}.html?tags=PRM_MKD"  # PRM_MKD = 減價商品
SOURCES = {"Gap": [(PLP.format(code), category) for code, category in (
    ("19082100002378", "女裝"), ("19082100002461", "男裝"),
    ("19082100002528", "童裝"), ("19082100002598", "童裝"),  # 女童、男童
    ("19082100002656", "嬰幼兒"), ("19082100002717", "嬰幼兒"), ("19082100002765", "嬰幼兒"),  # 女幼童、男幼童、嬰兒
)]}
LINK = {"Gap": r"gap\.tw/pdp/\d+/[\w-]+"}
# 從商品連結往上找到同時含價格的區塊，且區塊內只有這一件商品
READ = """(pattern) => {
  const re = new RegExp(pattern, 'i'), seen = new Map();
  const key = a => (a.href.match(re) || [''])[0].toLowerCase();
  for (const a of document.querySelectorAll('a[href]')) {
    const k = key(a);
    if (!k || seen.has(k)) continue;
    let box = a;
    while (box && !/NT\\$/.test(box.textContent)) box = box.parentElement;
    if (!box) continue;
    if ([...box.querySelectorAll('a[href]')].some(x => key(x) && key(x) !== k)) continue;
    const imgs = [...box.querySelectorAll('img')].flatMap(i => [i.currentSrc, i.src, i.dataset.src]).filter(Boolean);
    const head = box.querySelector('h1,h2,h3,h4');
    seen.set(k, {url: a.href, text: box.innerText, head: head ? head.innerText : '', alt: (box.querySelector('img[alt]') || {}).alt || '', imgs});
  }
  return [...seen.values()];
}"""

# 按最後一件商品之後的「載入更多商品」圖片按鈕；有按到就回傳 true
MORE = """() => {
  const last = [...document.querySelectorAll("a[href*='/pdp/']")].filter(a => /NT\\$/.test(a.textContent)).pop();
  if (!last) return false;
  const b = [...document.images].find(i => last.compareDocumentPosition(i) & 4 && !last.contains(i) && !i.closest('a') &&
    getComputedStyle(i).cursor === 'pointer' && i.offsetParent);
  if (b) b.click();
  return !!b;
}"""


def tidy(raw, category):
    """整理成一筆商品；不是特價或資料不完整就回傳 None。"""
    text = raw["text"]
    prices = [int(p.replace(",", "")) for p in re.findall(r"NT\$\s*([\d,]+)", text)]
    if len(set(prices)) < 2:
        return None
    original, price = max(prices), min(prices)
    if not original * 0.1 <= price < original:
        return None
    lines = [s.strip() for s in text.splitlines() if s.strip()]
    plain = [s for s in lines if "NT$" not in s and re.search(r"[\u4e00-\u9fff]", s) and not re.fullmatch(r"新品|之前價格|現價|期間限定|特價商品", s)]
    name = " ".join((raw["head"] or (plain[0] if plain else raw["alt"])).split())
    url = raw["url"].split("?")[0]
    ref = re.search(r"/pdp/(\d+)/", url).group(1)
    image = next((i.split("?")[0] for i in raw["imgs"] if re.search(r"^https://[^?]+\.(jpg|jpeg|png)", i, re.I) and "aliyuncs" not in i), "")
    category = ("嬰幼兒" if re.search(r"嬰|幼兒", name) else "童裝" if re.search(r"兒童|男孩|女孩|幼童", name) else category or "其他")
    if not (name and image.startswith("https://")):
        return None
    return dict(name=name[:80], ref=ref, category=category, original=original, price=price, url=url, image=image, checked=TODAY.isoformat())


def dedupe(items):
    """同對象、同名稱、同價格只留一件（不同顏色不重複列），折扣深的排前面。"""
    out = {}
    for it in sorted(items, key=lambda x: x["price"] / x["original"]):
        out.setdefault((it["category"], it["name"].lower(), it["price"]), it)
    return list(out.values())


def scrape(browser, brand):
    found = {}
    for url, category in SOURCES[brand]:
        page = browser.new_page(locale="zh-TW", viewport={"width": 1280, "height": 1000})
        bad = []
        page.on("response", lambda r: bad.append(f"{r.status} {r.url[:110]}") if r.status >= 400 else None)
        page.on("requestfailed", lambda r: bad.append(f"{r.failure} {r.url[:110]}"))
        try:
            res = page.goto(url, wait_until="domcontentloaded", timeout=45000)
            page.wait_for_selector("a[href*='/pdp/']", timeout=40000)
            seen, idle = {}, 0
            for step in range(MAX_SCROLL):  # 每捲一段才載入 12 件，邊捲邊收；連續 10 次沒有新商品就停
                before = len(seen)
                for row in page.evaluate(READ, LINK[brand]):
                    if row["url"] not in seen or not any(i.startswith("https://awsresources") for i in seen[row["url"]]["imgs"]):
                        seen[row["url"]] = row
                idle = 0 if len(seen) > before else idle + 1
                if idle >= 10:
                    break
                if idle >= 2 and page.evaluate(MORE):  # 每 36 件要按一次「載入更多商品」
                    page.wait_for_timeout(1500)
                page.mouse.wheel(0, -500 if idle % 4 == 3 else 1500)
                page.wait_for_timeout(700)
            rows = list(seen.values())
            total = re.search(r"\[\s*共\s*(\d+)\s*件", page.inner_text("body"))
            print(f"  官網標示 {total[1] if total else '?'} 件，捲動 {step} 次")
            good = [x for x in (tidy(r, category) for r in rows) if x]
            for it in good:
                found.setdefault(it["url"], it)
            print(f"{brand} {url.rsplit('/', 1)[1]}: HTTP {res.status if res else '?'}，標題「{page.title()[:40]}」，商品 {len(rows)}，特價 {len(good)}")
            if not good:
                print("  頁面文字：", " ".join(page.inner_text("body").split())[:300])
                print("  失敗的請求：", *bad[:12], sep="\n    ")
            if rows and not good:
                print("  範例：", json.dumps(rows[0], ensure_ascii=False)[:600])
        except Exception as e:
            print(f"{brand} {url}: 失敗 {type(e).__name__}: {str(e)[:200]}")
        finally:
            page.close()
    return list(found.values())


def brand_of(item):
    host = item["url"].split("/")[2]
    return "ZARA" if "zara" in host else "UNIQLO" if "uniqlo" in host else "Gap"


def keep(item, old):
    """上次的商品還能不能留：查價不超過 10 天，優惠也還沒結束。"""
    checked = item.setdefault("checked", old.get("checked", "2000-01-01"))
    return (TODAY - date.fromisoformat(checked)).days <= KEEP_DAYS and item.get("until", "9999") >= TODAY.isoformat()


def main():
    from playwright.sync_api import sync_playwright

    old = json.loads(OUT.read_text("utf-8")) if OUT.exists() else {"items": []}
    groups = {b: [x for x in old["items"] if brand_of(x) == b and keep(x, old)] for b in ("ZARA", "UNIQLO", "Gap")}
    prices, prices_date, failed = old.get("prices", {}), old.get("pricesChecked", ""), []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for brand in SOURCES:
            got = scrape(browser, brand)
            if len(got) >= MIN_FOUND:
                groups[brand] = dedupe(got)
                prices, prices_date = {x["url"]: x["price"] for x in got}, TODAY.isoformat()
            else:
                failed.append(brand)
            print(f"{brand}: {'失敗，保留上次' if brand in failed else '更新'} {len(groups[brand])} 件")
        browser.close()
    lists = list(groups.values())
    items = [x[i] for i in range(max(map(len, lists))) for x in lists if i < len(x)]
    data = {"checked": max((x["checked"] for x in items), default=TODAY.isoformat()), "items": items, "pricesChecked": prices_date, "prices": prices}
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace('{"name"', '\n{"name"') + "\n", "utf-8")
    if failed:
        sys.exit("沒有更新成功：" + "、".join(failed))


if __name__ == "__main__":
    main()
