import json
import re
import urllib.request
from datetime import datetime
from pathlib import Path
from playwright.sync_api import sync_playwright

OUTPUT_PATH = Path("events.json")

# 文化部開放資料親子活動 JSON 候選端點（依序嘗試，確保可用性）
MOC_FAMILY_JSON_URLS = [
    "https://cloud.culture.tw/frontsite/trans/emapOpenDataAction.do?method=exportEmapJson&typeId=6",
    "https://opendata.culture.tw/frontsite/openData/json/4271490f-494a-4848-8d0a-1b7c1f9b0a1c",
]


def parse_age_months(text: str) -> tuple[int, int]:
    if not text:
        return (0, 72)
    t = text.replace("～", "-").replace("~", "-").replace("至", "-").replace(" ", "")

    m_month = re.search(r"(\d+)-(\d+)個?月", t)
    if m_month:
        return (int(m_month.group(1)), int(m_month.group(2)))

    m_year = re.search(r"(\d+)-(\d+)歲", t)
    if m_year:
        return (int(m_year.group(1)) * 12, int(m_year.group(2)) * 12)

    m_month_min = re.search(r"(\d+)個?月以上", t)
    if m_month_min:
        return (int(m_month_min.group(1)), 72)

    return (0, 72)


def is_weekend(date_str: str) -> bool:
    try:
        dt = datetime.strptime(date_str[:10], "%Y-%m-%d")
        return dt.weekday() >= 5
    except ValueError:
        return False


def is_free_event(price_text: str, title_text: str, desc_text: str) -> bool:
    combined = f"{price_text} {title_text} {desc_text}".lower()
    if any(k in combined for k in ["售票", "門票", "票價", "報名費", "材料費", "元/"]):
        if "免費" not in combined and "免門票" not in combined:
            return False
    return ("免費" in combined) or ("免門票" in combined) or (price_text.strip() in ["", "0", "0元"])


def is_story_or_exhibition(title: str, desc: str) -> bool:
    text = f"{title} {desc}"
    keywords = ["說故事", "故事", "繪本", "展覽", "特展", "親子", "兒童", "手作", "共讀"]
    return any(k in text for k in keywords)


def normalize_event(raw: dict) -> dict:
    min_m, max_m = parse_age_months(raw.get("age_text", ""))
    date_val = (raw.get("date") or "")[:10]
    return {
        "id": raw["id"],
        "title": raw["title"].strip(),
        "city": raw.get("city", "全台").strip(),
        "district": raw.get("district", "").strip(),
        "venue": raw.get("venue", "藝文場館").strip(),
        "category": raw.get("category", "親子藝文"),
        "date": date_val,
        "time": raw.get("time", ""),
        "isWeekend": is_weekend(date_val) if date_val else True,
        "indoor": raw.get("indoor", True),
        "price": raw.get("price", "免費"),
        "ageRange": raw.get("age_text", "0-6歲"),
        "min_months": min_m,
        "max_months": max_m,
        "quotaStatus": raw.get("quota_status", "免費參加"),
        "bookingOpenAt": raw.get("booking_open_at", ""),
        "bookingUrl": raw.get("booking_url", ""),
        "updatedAt": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }


def extract_city(text: str) -> str:
    cities = [
        "臺北市", "台北市", "新北市", "桃園市", "臺中市", "台中市",
        "臺南市", "台南市", "高雄市", "基隆市", "新竹市", "新竹縣",
        "苗栗縣", "彰化縣", "南投縣", "雲林縣", "嘉義市", "嘉義縣",
        "屏東縣", "宜蘭縣", "花蓮縣", "臺東縣", "台東縣", "澎湖縣", "金門縣", "連江縣"
    ]
    for c in cities:
        if c in text:
            return c.replace("臺", "台")
    return "全台"


def scrape_moc_free_events() -> list[dict]:
    """抓取文化部開放資料中全台免費的親子展覽與說故事活動"""
    raw_items = None
    for url in MOC_FAMILY_JSON_URLS:
        try:
            req = urllib.request.Request(
                url,
                headers={"User-Agent": "Mozilla/5.0 (compatible; BabyToolsBot/1.0)"}
            )
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                if isinstance(data, list) and len(data) > 0:
                    raw_items = data
                    print(f"[文化部] 成功取得原始資料 {len(data)} 筆（來源：{url}）")
                    break
        except Exception as e:
            print(f"[文化部] 來源嘗試失敗 {url}: {e}")

    if not raw_items:
        print("[文化部] 無法取得最新 JSON，略過本輪新增")
        return []

    today_str = datetime.now().strftime("%Y-%m-%d")
    results = []

    for idx, item in enumerate(raw_items):
        if not isinstance(item, dict):
            continue
        title = str(item.get("title") or item.get("name") or item.get("Title") or "").strip()
        desc = str(item.get("descriptionFilterHtml") or item.get("description") or item.get("desc") or "").strip()
        price_info = str(item.get("charge") or item.get("price") or item.get("ticketInfo") or "").strip()
        address = str(item.get("address") or item.get("location") or "").strip()
        venue = str(item.get("showUnit") or item.get("venue") or address or "文化部合作場館").strip()
        start_date = str(item.get("startDate") or item.get("time") or item.get("date") or "")[:10]
        end_date = str(item.get("endDate") or start_date)[:10]
        link = str(item.get("sourceWebName") or item.get("website") or item.get("url") or "https://cloud.culture.tw/").strip()

        if not title:
            continue
        if end_date and len(end_date) == 10 and end_date < today_str:
            continue
        if not is_free_event(price_info, title, desc):
            continue
        if not is_story_or_exhibition(title, desc):
            continue

        cat_label = "說故事活動" if any(k in f"{title} {desc}" for k in ["說故事", "故事", "繪本", "共讀"]) else "親子展覽"
        city = extract_city(f"{address} {venue}")

        results.append(normalize_event({
            "id": f"moc-{idx}-{start_date or 'open'}",
            "title": title,
            "city": city,
            "venue": venue,
            "category": cat_label,
            "date": start_date if len(start_date) == 10 else today_str,
            "time": f"至 {end_date}" if end_date and end_date != start_date else "",
            "indoor": True,
            "price": "免費",
            "age_text": "0-6歲",
            "quota_status": "免費參加",
            "booking_url": link if link.startswith("http") else "https://cloud.culture.tw/",
        }))

    print(f"[文化部] 篩選出全台免費親子展覽/說故事 {len(results)} 筆")
    return results


def scrape_taoyuan(page, target_districts=None) -> list[dict]:
    results = []
    url = "https://www.taoyuan-parent-child.tw/"
    print(f"[桃園] 前往 {url}")
    page.goto(url, wait_until="networkidle", timeout=30000)
    page.wait_for_timeout(1500)

    cards = page.locator(".activity-card, .event-item").all()
    for idx, card in enumerate(cards):
        try:
            title = card.locator(".title, h3").inner_text().strip()
            venue = card.locator(".venue, .center-name").inner_text().strip()
            date_text = card.locator(".date").inner_text().strip()
            age_text = card.locator(".age").inner_text().strip() if card.locator(".age").count() else "0-6歲"
            link = card.locator("a").first.get_attribute("href") or url

            if target_districts and not any(d in venue for d in target_districts):
                continue

            results.append(normalize_event({
                "id": f"ty-{idx}-{date_text}",
                "title": title,
                "city": "桃園市",
                "district": next((d for d in (target_districts or []) if d in venue), ""),
                "venue": venue,
                "date": date_text[:10],
                "category": "親子館課程",
                "age_text": age_text,
                "booking_url": link if link.startswith("http") else f"{url.rstrip('/')}/{link.lstrip('/')}",
            }))
        except Exception as e:
            print(f"[桃園] 解析單筆略過: {e}")

    print(f"[桃園] 共取得 {len(results)} 筆")
    return results


def scrape_new_taipei(page, target_districts=None) -> list[dict]:
    results = []
    url = "https://lovebaby.sw.ntpc.gov.tw/"
    print(f"[新北] 前往 {url}")
    page.goto(url, wait_until="networkidle", timeout=30000)
    page.wait_for_timeout(1500)

    cards = page.locator(".course-item, .activity-list li").all()
    for idx, card in enumerate(cards):
        try:
            title = card.locator(".title, h3").inner_text().strip()
            venue = card.locator(".place, .center").inner_text().strip()
            date_text = card.locator(".date").inner_text().strip()
            age_text = card.locator(".age").inner_text().strip() if card.locator(".age").count() else "0-6歲"
            quota_text = card.locator(".quota, .status").inner_text().strip() if card.locator(".quota, .status").count() else "請見官網"
            link = card.locator("a").first.get_attribute("href") or url

            if target_districts and not any(d in venue for d in target_districts):
                continue

            results.append(normalize_event({
                "id": f"ntpc-{idx}-{date_text}",
                "title": title,
                "city": "新北市",
                "district": next((d for d in (target_districts or []) if d in venue), ""),
                "venue": venue,
                "date": date_text[:10],
                "category": "親子館課程",
                "age_text": age_text,
                "quota_status": quota_text,
                "booking_url": link if link.startswith("http") else f"{url.rstrip('/')}/{link.lstrip('/')}",
            }))
        except Exception as e:
            print(f"[新北] 解析單筆略過: {e}")

    print(f"[新北] 共取得 {len(results)} 筆")
    return results


def load_existing() -> list[dict]:
    if OUTPUT_PATH.exists():
        try:
            return json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return []
    return []


def main():
    existing = load_existing()
    old_ty = [e for e in existing if e.get("city") == "桃園市" and e.get("category") == "親子館課程"]
    old_ntpc = [e for e in existing if e.get("city") == "新北市" and e.get("category") == "親子館課程"]
    old_moc = [e for e in existing if str(e.get("id", "")).startswith("moc-")]

    try:
        new_moc = scrape_moc_free_events()
        final_moc = new_moc if new_moc else old_moc
    except Exception as e:
        print(f"[文化部] 發生例外，保留舊資料: {e}")
        final_moc = old_moc

    ty_districts = ["龜山區", "桃園區", "蘆竹區"]
    ntpc_districts = ["林口區", "新莊區", "泰山區", "板橋區"]

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36"
        )
        page = context.new_page()

        try:
            new_ty = scrape_taoyuan(page, target_districts=ty_districts)
            final_ty = new_ty if new_ty else old_ty
        except Exception as e:
            print(f"[桃園] 抓取失敗，保留舊資料: {e}")
            final_ty = old_ty

        try:
            new_ntpc = scrape_new_taipei(page, target_districts=ntpc_districts)
            final_ntpc = new_ntpc if new_ntpc else old_ntpc
        except Exception as e:
            print(f"[新北] 抓取失敗，保留舊資料: {e}")
            final_ntpc = old_ntpc

        browser.close()

    merged = sorted(final_moc + final_ty + final_ntpc, key=lambda x: x.get("date", "9999-12-31"))
    OUTPUT_PATH.write_text(
        json.dumps(merged, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"完成！共寫入 {len(merged)} 筆資料至 {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
