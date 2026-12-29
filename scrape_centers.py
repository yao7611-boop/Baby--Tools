import json
import re
from datetime import datetime
from pathlib import Path
from playwright.sync_api import sync_playwright

OUTPUT_PATH = Path("events.json")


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


def normalize_event(raw: dict) -> dict:
    min_m, max_m = parse_age_months(raw.get("age_text", ""))
    return {
        "id": raw["id"],
        "title": raw["title"].strip(),
        "city": raw["city"],
        "district": raw.get("district", ""),
        "venue": raw["venue"].strip(),
        "category": "親子館課程",
        "date": raw["date"],
        "time": raw.get("time", ""),
        "isWeekend": is_weekend(raw["date"]),
        "indoor": True,
        "price": "免費",
        "ageRange": raw.get("age_text", "0-6歲"),
        "min_months": min_m,
        "max_months": max_m,
        "quotaStatus": raw.get("quota_status", "請見官網"),
        "bookingOpenAt": raw.get("booking_open_at", ""),
        "bookingUrl": raw.get("booking_url", ""),
        "updatedAt": datetime.now().strftime("%Y-%m-%d %H:%M"),
    }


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
    old_ty = [e for e in existing if e.get("city") == "桃園市"]
    old_ntpc = [e for e in existing if e.get("city") == "新北市"]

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

    merged = sorted(final_ty + final_ntpc, key=lambda x: x.get("date", "9999-12-31"))
    OUTPUT_PATH.write_text(
        json.dumps(merged, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    print(f"完成！共寫入 {len(merged)} 筆活動至 {OUTPUT_PATH}")


if __name__ == "__main__":
    main()
