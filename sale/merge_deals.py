"""把另外查到的 ZARA、UNIQLO 特價合併進 sale/deals.json。用法：python3 sale/merge_deals.py 新資料.json

新資料是商品陣列，每件要有 name, ref, category, price, url, image；original（原價）官網有標才填，UNIQLO 可加 until（YYYY-MM-DD）。
UNIQLO 的 image 可省略，會由 productCode 推出。只取代檔案裡有出現的品牌，其他品牌不動；
任何一件資料不對就整批不寫入。
"""
import json
import re
import sys
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

OUT = Path(__file__).with_name("deals.json")
TODAY = datetime.now(timezone(timedelta(hours=8))).date()
CATS = {"女裝", "男裝", "童裝", "嬰幼兒", "包袋/鞋履", "配件", "其他"}
URLS = {
    "ZARA": r"https://www\.zara\.com/tw/zt/\S+-p\d{8}\.html",
    "UNIQLO": r"https://www\.uniqlo\.com/tw/zh_TW/product-detail\.html\?productCode=(u\d{13})",
    "Gap": r"https://www\.gap\.tw/pdp/\S+",
}


def brand_of(url):
    return next((b for b, p in URLS.items() if re.fullmatch(p, url)), None)


def check(x):
    brand = brand_of(x.get("url", ""))
    if brand not in ("ZARA", "UNIQLO"):
        raise ValueError(f"連結不對：{x.get('url')}")
    if brand == "UNIQLO":
        code = re.fullmatch(URLS[brand], x["url"])[1]
        x["image"] = f"https://www.uniqlo.com/tw/hmall/test/{code}/main/first/561/1.jpg"
    elif not re.fullmatch(r"https://static\.zara\.net/assets/public/\S+\.jpg", x.get("image", "")):
        raise ValueError(f"圖片不對：{x.get('name')}")
    o, p = x.get("original"), x.get("price")
    if not (type(p) is int and p > 0 and (o is None or type(o) is int and o * 0.1 <= p < o)):
        raise ValueError(f"價格不對：{x.get('name')} {o} → {p}")
    if not str(x.get("name", "")).strip() or x.get("category") not in CATS:
        raise ValueError(f"名稱或類別不對：{x}")
    out = {k: x.get(k, "") for k in ("name", "ref", "category", "original", "price", "url", "image")}
    if o is None:
        del out["original"]
    out["checked"] = TODAY.isoformat()
    if x.get("until"):
        if date.fromisoformat(x["until"]) < TODAY:
            raise ValueError(f"優惠已結束：{x['name']}")
        out["until"] = x["until"]
    return brand, out


def main():
    new = {}
    for x in json.loads(Path(sys.argv[1]).read_text("utf-8")):
        brand, item = check(x)
        new.setdefault(brand, {})[item["url"]] = item
    if not new:
        sys.exit("沒有商品")
    data = json.loads(OUT.read_text("utf-8"))
    groups = {b: list(new[b].values()) if b in new else [x for x in data["items"] if brand_of(x["url"]) == b] for b in URLS}
    lists = list(groups.values())
    data["items"] = [g[i] for i in range(max(map(len, lists))) for g in lists if i < len(g)]
    data["checked"] = max(x["checked"] for x in data["items"])
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace('{"name"', '\n{"name"') + "\n", "utf-8")
    print({b: len(g) for b, g in groups.items()})


if __name__ == "__main__":
    main()
