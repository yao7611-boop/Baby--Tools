"""抓 ZARA、UNIQLO、Gap 台灣官網的特價商品，存成 sale/deals.json 給特價追蹤站用。

只讀公開的商品列表頁，每家幾頁、一天一次。某一家抓不到（改版或拒絕存取）時，
保留那一家上次的商品和查價日期，並讓這次執行顯示失敗，方便發現問題。
"""
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

OUT = Path(__file__).with_name("deals.json")
TODAY = datetime.now(timezone(timedelta(hours=8))).date()
PER_BRAND, MIN_FOUND, KEEP_DAYS = 8, 3, 7

ZARA, UNIQLO, GAP = "https://www.zara.com/tw/zt/", "https://www.uniqlo.com/tw/zh_TW/c/", "https://www.gap.tw/plp/"
SOURCES = {
    "UNIQLO": [
        (UNIQLO + "feature-limited-offers.html", None),
        (UNIQLO + "feature-limited-offers-kids.html", "童裝"),
        (UNIQLO + "feature-limited-offers-baby.html", "童裝"),
    ],
    "Gap": [(GAP + "19082100002377.html?tags=PRM_MKD", None)],
}
LINK = {
    "ZARA": r"zara\.com/tw/zt/.*-p\d{8}\.html",
    "UNIQLO": r"product-detail\.html\?productCode=u\d{13}",
    "Gap": r"gap\.tw/pdp/\d+/[\w-]+",
}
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


def tidy(brand, raw, category):
    """整理成一筆商品；不是特價或資料不完整就回傳 None。"""
    text = raw["text"]
    prices = [int(p.replace(",", "")) for p in re.findall(r"NT\$\s*([\d,]+)", text)]
    if len(set(prices)) < 2 or (brand == "UNIQLO" and "原價" not in text):
        return None
    original, price = max(prices), min(prices)
    if not original * 0.1 <= price < original:
        return None
    lines = [s.strip() for s in text.splitlines() if s.strip()]
    plain = [s for s in lines if "NT$" not in s and re.search(r"[\u4e00-\u9fff]", s) and not re.fullmatch(r"新品|之前價格|現價|期間限定|特價商品", s)]
    name = " ".join((raw["head"] or (plain[0] if plain else raw["alt"])).split())
    ref, until, image, url = "", None, "", raw["url"]
    if brand == "ZARA":
        ref = "{}/{}".format(*re.search(r"-p\d(\d{4})(\d{3})\.html", url).groups())
        url = url.split("?")[0]
        image = next((i.split("?")[0] for i in raw["imgs"] if re.search(r"static\.zara\.net/assets/public/.+\.jpg", i)), "")
    elif brand == "UNIQLO":
        code = re.search(r"productCode=(u\d{13})", url).group(1)
        url = f"https://www.uniqlo.com/tw/zh_TW/product-detail.html?productCode={code}"
        image = f"https://www.uniqlo.com/tw/hmall/test/{code}/main/first/561/1.jpg"
        numbers = re.search(r"(\d{6})[\d /]*$", name)
        name = re.sub(r"\s*\d{6}[\d /]*$", "", name)
        ref = numbers.group(1) if numbers else ""
        if "嬰幼兒" in text or "童裝" in text:
            category = "童裝"
        category = category or ("女裝" if "女裝" in text and "男裝" not in text else "男裝")
        end = re.search(r"截至\s*(\d\d)/(\d\d)", text)
        if end:
            until = date(TODAY.year, int(end[1]), int(end[2]))
            if (TODAY - until).days > 180:  # 跨年
                until = until.replace(year=TODAY.year + 1)
            if until < TODAY:
                return None
    else:
        url = url.split("?")[0]
        ref = re.search(r"/pdp/(\d+)/", url).group(1)
        image = next((i.split("?")[0] for i in raw["imgs"] if re.search(r"^https://[^?]+\.(jpg|jpeg|png)", i, re.I) and "aliyuncs" not in i), "")
        category = "童裝" if re.search(r"嬰|幼|兒童|男孩|女孩", name) else "其他"
    if not (name and image.startswith("https://")):
        return None
    item = dict(name=name[:80], ref=ref, category=category or "其他", original=original, price=price, url=url, image=image, checked=TODAY.isoformat())
    if until:
        item["until"] = until.isoformat()
    return item


def pick(items):
    """各類別輪流挑折扣最多的；同款不同色只留一件。"""
    groups, names = {}, set()
    for it in sorted(items, key=lambda x: x["price"] / x["original"]):
        if it["name"].lower() not in names:
            names.add(it["name"].lower())
            groups.setdefault(it["category"], []).append(it)
    out = []
    while len(out) < PER_BRAND and any(groups.values()):
        for g in groups.values():
            if g and len(out) < PER_BRAND:
                out.append(g.pop(0))
    return out


def scrape(browser, brand):
    found = {}
    for url, category in SOURCES[brand]:
        page = browser.new_page(locale="zh-TW", viewport={"width": 1280, "height": 1000})
        bad = []
        page.on("response", lambda r: bad.append(f"{r.status} {r.url[:110]}") if r.status >= 400 else None)
        page.on("requestfailed", lambda r: bad.append(f"{r.failure} {r.url[:110]}"))
        try:
            res = page.goto(url, wait_until="domcontentloaded", timeout=45000)
            try:
                page.wait_for_function("/NT\\$/.test(document.body.innerText)", timeout=25000)
            except Exception:
                pass
            for _ in range(8):  # 捲動讓圖片載入
                page.mouse.wheel(0, 900)
                page.wait_for_timeout(500)
            rows = page.evaluate(READ, LINK[brand])
            good = [x for x in (tidy(brand, r, category) for r in rows) if x]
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


def main():
    from playwright.sync_api import sync_playwright

    old = json.loads(OUT.read_text("utf-8")) if OUT.exists() else {"items": []}
    fresh, prices, failed = {}, {}, []
    with sync_playwright() as p:
        browser = p.chromium.launch()
        for brand in SOURCES:
            got = scrape(browser, brand)
            if len(got) >= MIN_FOUND:
                fresh[brand] = pick(got)
                prices.update({x["url"]: x["price"] for x in got})
            else:
                failed.append(brand)
                fresh[brand] = [
                    x for x in old["items"]
                    if brand_of(x) == brand
                    and (TODAY - date.fromisoformat(x.setdefault("checked", old.get("checked", "2000-01-01")))).days <= KEEP_DAYS
                    and x.get("until", "9999") >= TODAY.isoformat()
                ]
            print(f"{brand}: {'失敗，保留上次' if brand in failed else '更新'} {len(fresh[brand])} 件")
        browser.close()
    if len(failed) < len(SOURCES):
        lists = list(fresh.values())
        items = [x[i] for i in range(max(map(len, lists))) for x in lists if i < len(x)]
        OUT.write_text(json.dumps({"checked": TODAY.isoformat(), "items": items, "prices": prices}, ensure_ascii=False, indent=1) + "\n", "utf-8")
    if failed:
        sys.exit("沒有更新成功：" + "、".join(failed))


if __name__ == "__main__":
    main()
