import json
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path
from playwright.sync_api import TimeoutError as PlaywrightTimeout, sync_playwright

OUTPUT_PATH = Path("events.json")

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
                    print(f"[文化部] 成功取得原始資料 {len(data)} 筆")
                    break
        except Exception as e:
            print(f"[文化部] 來源嘗試失敗 {url}: {e}")

    if not raw_items:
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

    return results


SCHEDULE_PATH = Path("schedule.json")
TPE = timezone(timedelta(hours=8))
TY_URL = "https://babycare.tycg.gov.tw/#/parent-child-apply"
NT_URL = "https://lovebaby.sw.ntpc.gov.tw/#/course-signupcourse"
TY_PREFIXES = ("桃園", "龜山", "蘆竹")
NT_DISTRICTS = ("林口區", "新莊區", "泰山區", "板橋區")
FREE_PLAY = re.compile(r"自由(入館|活動|探索)|館場遊戲區|場館遊戲區")


def weekend_days(now: datetime) -> list[str]:
    """接下來 7 天內的週六、週日（含今天）。"""
    days = [now.date() + timedelta(days=i) for i in range(7)]
    return [d.isoformat() for d in days if d.weekday() >= 5]


def ty_age(text: str) -> tuple[int, int]:
    """'0歲-學齡前'、'0歲-1歲11個月'、'2歲-3歲' -> 月齡"""
    def months(part: str, default: int) -> int:
        if "學齡前" in part:
            return 83
        y, m = re.search(r"(\d+)歲", part), re.search(r"(\d+)個月", part)
        return (int(y[1]) * 12 if y else 0) + (int(m[1]) if m else 0) if (y or m) else default
    lo, _, hi = text.replace(" ", "").partition("-")
    return months(lo, 0), months(hi, 83)


def js_click(locator) -> None:
    # 直接觸發 click，不受網站的教學遮罩或捲動位置影響
    locator.evaluate("e => e.click()")


def parse_ty_card(text: str, href: str, day: str) -> list | None:
    lines = [x.strip() for x in text.splitlines() if x.strip()]
    time_i = next((i for i, x in enumerate(lines) if re.search(r"^\W*\d\d:\d\d-\d\d:\d\d$", x)), None)
    venue = next((x for x in reversed(lines) if re.search(r"(親子館|育兒資源站)$", x)), "")
    if not time_i or not venue:
        return None
    start, end = re.findall(r"\d\d:\d\d", lines[time_i])
    lo, hi = ty_age(lines[time_i + 1]) if time_i + 1 < len(lines) else (0, 83)
    left = re.search(r"剩餘人數[：:]\s*(\d+)", text)
    title = lines[0]
    if FREE_PLAY.search(title):
        title = "自由入館"
    return [re.sub(r"^\W+", "", venue), day, start, end, title, lo, hi, int(left[1]) if left else 0, href.rsplit("/", 1)[-1]]


def scrape_taoyuan(context, days: list[str]) -> dict:
    sessions, centers = [], {}
    for day in days:
        page = context.new_page()
        page.goto(TY_URL, wait_until="domcontentloaded", timeout=60000)
        page.wait_for_selector('a[href*="class-detail/"]', state="attached", timeout=60000)
        page.wait_for_timeout(2000)
        toggle = page.get_by_role("button", name="切換為卡片檢視")
        if toggle.count():
            js_click(toggle.first)
        before = page.evaluate(HREFS)
        js_click(page.get_by_role("button", name=day, exact=True).first)
        try:
            page.wait_for_function("b => { const h = (" + HREFS + ")(); return h && h !== b; }", arg=before, timeout=30000)
        except PlaywrightTimeout:
            # 今天的場次本來就在畫面上，不會變；其他日期沒變代表沒有場次
            if day != datetime.now(TPE).date().isoformat():
                print(f"[桃園] {day} 沒有場次")
                page.close()
                continue
        page.wait_for_timeout(2000)
        cards = page.evaluate("""() => [...document.querySelectorAll('a[href*="class-detail/"]')]
            .map(a => [a.parentElement.innerText, a.getAttribute('href')])""")
        rows = [r for r in (parse_ty_card(t, h, day) for t, h in cards) if r and r[0].startswith(TY_PREFIXES)]
        if cards and not rows:
            raise RuntimeError(f"{day} 有 {len(cards)} 張卡片但都無法解析，官網可能改版")
        if rows:
            # 抽查一場的日期，避免把別天的場次當成這天
            check = context.new_page()
            check.goto("https://babycare.tycg.gov.tw/#/class-detail/" + rows[0][8], timeout=60000)
            check.get_by_text(day).first.wait_for(state="attached", timeout=30000)
            check.close()
        sessions += rows
        print(f"[桃園] {day}：{len(rows)} 場")
        page.close()
    for r in sessions:
        centers[r[0]] = {"district": r[0][:2] + "區"}
    return {"centers": centers, "sessions": sessions}


HREFS = """() => [...document.querySelectorAll('a[href*="class-detail/"]')].map(a => a.getAttribute('href')).join()"""


def parse_nt_card(label: str, text: str, center: str) -> list | None:
    head = re.match(r"(\d{4}-\d\d-\d\d)日\s*(.+?)，\d\d:\d\d 開始", label)
    span = re.search(r"(\d\d:\d\d)\s*~\s*(\d\d:\d\d)", text)
    if not head or not span or "活動取消" in text:
        return None
    age = re.search(r"(\d+)\s*~\s*(\d+)\s*個月", text)
    left = re.search(r"正取\s*(\d+)", text)
    title = re.sub(r"[\U0001F000-\U0001FAFF]", "", head[2]).strip()
    if "自由探索" in title:
        title = "親子自由探索"
    return [center, head[1], span[1], span[2], title, int(age[1]) if age else 0, int(age[2]) if age else 83, int(left[1]) if left else 0]


def scrape_new_taipei(context, days: list[str]) -> dict:
    sessions, centers = [], {}
    for district in NT_DISTRICTS:
        page = context.new_page()
        page.goto(NT_URL, wait_until="domcontentloaded", timeout=60000)
        page.get_by_role("combobox").first.wait_for(state="attached", timeout=60000)
        page.wait_for_timeout(1500)
        js_click(page.get_by_role("combobox").first)
        js_click(page.get_by_role("option", name=district).first)
        page.get_by_role("radio").first.wait_for(state="attached", timeout=30000)
        names = [n.strip() for n in page.get_by_role("radio").all_inner_texts()]
        page.close()
        for name in names:
            # 每館開新分頁，避免讀到上一館的資料
            page = context.new_page()
            try:
                page.goto(NT_URL, wait_until="domcontentloaded", timeout=60000)
                page.get_by_role("combobox").first.wait_for(state="attached", timeout=60000)
                page.wait_for_timeout(1000)
                js_click(page.get_by_role("combobox").first)
                js_click(page.get_by_role("option", name=district).first)
                radio = page.get_by_role("radio", name=name, exact=True)
                radio.wait_for(state="attached", timeout=30000)
                js_click(radio)
                page.wait_for_url(re.compile(r"course-signupcourse/\d+/\w+"), timeout=30000)
                page_id = page.url.split("course-signupcourse/")[1]
                center = name + "親子館"
                centers[center] = {"district": district, "page": page_id}
                page.wait_for_selector('[aria-label*="查看課程詳情"]', state="attached", timeout=30000)
                page.wait_for_timeout(1500)
                cards = page.evaluate("""() => [...document.querySelectorAll('[aria-label*="查看課程詳情"]')]
                    .map(e => [e.getAttribute('aria-label'), e.innerText])""")
                rows = [r for r in (parse_nt_card(l, t, center) for l, t in cards) if r and r[1] in days]
                sessions += rows
                print(f"[新北] {center}：{len(rows)} 場")
            except PlaywrightTimeout:
                print(f"[新北] {name} 沒有讀到場次，略過")
            finally:
                page.close()
    return {"centers": centers, "sessions": sessions}


def update_schedule(browser) -> list[str]:
    """更新 schedule.json。某市失敗時保留該市舊資料，並回傳失敗的城市。"""
    now = datetime.now(TPE)
    days = weekend_days(now)
    try:
        data = json.loads(SCHEDULE_PATH.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        data = {}
    failed = []
    for city, fn in (("桃園市", scrape_taoyuan), ("新北市", scrape_new_taipei)):
        context = browser.new_context(locale="zh-TW", timezone_id="Asia/Taipei", viewport={"width": 1280, "height": 900})
        try:
            result = fn(context, days)
            if not result["sessions"]:
                raise RuntimeError("一場都沒抓到")
            data[city] = {"checkedAt": now.strftime("%Y-%m-%d %H:%M"), "days": days, **result}
        except Exception as e:
            failed.append(city)
            print(f"[{city}] 抓取失敗，保留舊資料：{e}")
        finally:
            context.close()
    SCHEDULE_PATH.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return failed


def load_existing() -> list[dict]:
    if OUTPUT_PATH.exists():
        try:
            return json.loads(OUTPUT_PATH.read_text(encoding="utf-8"))
        except json.JSONDecodeError:
            return []
    return []


def main():
    # 文化部免費活動 -> events.json
    old_moc = [e for e in load_existing() if str(e.get("id", "")).startswith("moc-")]
    try:
        moc = scrape_moc_free_events() or old_moc
    except Exception as e:
        print(f"[文化部] 發生例外，保留舊資料: {e}")
        moc = old_moc
    moc.sort(key=lambda x: x.get("date", "9999-12-31"))
    OUTPUT_PATH.write_text(json.dumps(moc, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[文化部] 共 {len(moc)} 筆")

    # 親子館場次 -> schedule.json
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        failed = update_schedule(browser)
        browser.close()
    if failed:
        sys.exit("抓取失敗：" + "、".join(failed))  # 讓 GitHub 標示紅燈


if __name__ == "__main__":
    main()
