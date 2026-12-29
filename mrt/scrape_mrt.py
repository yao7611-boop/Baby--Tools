"""抓桃園捷運官網「各站時刻表」，存成 mrt/timetable.json 給網頁倒數用。

每次執行只抓還沒有的日期（今天起 4 天）和明天（重抓一次，以防臨時調整）。
某一天只要有一站沒抓成功，那一天就整天不存，避免網頁顯示不完整的班表。
"""
import html
import json
import re
import sys
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

OUT = Path(__file__).with_name("timetable.json")
URL = "https://www.tymetro.com.tw/tymetro-new/tw/_pages/travel-guide/timetable-"
STATIONS = [f"A{n}" for n in range(1, 14)] + ["A14a"] + [f"A{n}" for n in range(15, 23)]
KINDS = {"一般": 0, "加底線": 1, "加星號": 2, "加菱形": 3, "加三角": 4}
TRAIN = re.compile(r"(\d\d) ?點 ?(\d\d)(?!\d)\D{0,12}?(加底線|加星號|加菱形|加三角|一般)")
DAYS_AHEAD, DAYS_KEPT = 4, 10


def parse(source):
    """回傳 {"n": "分鐘:車種 ...", "s": ...}。n 往台北、s 往老街溪；凌晨班次算在前一天 (+1440)。"""
    source = re.sub(r"<!--.*?-->", " ", source, flags=re.S)
    out = {}
    for table in re.findall(r"<table.*?</table", source, flags=re.S | re.I):
        text = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]*>", " ", table)))
        head = re.search(r"往(台北車站|機場|中壢|老街溪)", text)
        if not head:
            continue
        way = "n" if head.group(1) == "台北車站" else "s"
        trains = sorted(
            (int(h) * 60 + int(m) + (1440 if int(h) < 3 else 0), KINDS[kind])
            for h, m, kind in TRAIN.findall(text)
        )
        if trains and way not in out:
            out[way] = " ".join(f"{m}:{k}" for m, k in trains)
    return out


def check(code, table):
    """起訖站只有一個方向，其他站要有兩個方向，每方向至少 30 班。"""
    want = {"A1": {"s"}, "A22": {"n"}}.get(code, {"n", "s"})
    if set(table) != want or any(len(v.split()) < 30 for v in table.values()):
        raise ValueError(f"{code} 班表不完整：{ {k: len(v.split()) for k, v in table.items()} }")


def read_station(page, code, date):
    page.goto(URL + code, wait_until="domcontentloaded", timeout=45000)
    field = page.locator("input[type=date]").first
    if field.input_value() != date:
        with page.expect_navigation(wait_until="domcontentloaded", timeout=30000):
            field.fill(date)
        field = page.locator("input[type=date]").first
    if field.input_value() != date:
        raise ValueError(f"{code} 日期沒有切換到 {date}")
    table = parse(page.content())
    check(code, table)
    return table


def main():
    from playwright.sync_api import sync_playwright

    data = json.loads(OUT.read_text("utf-8")) if OUT.exists() else {"days": {}, "tables": {}}
    today = (datetime.now(timezone.utc) + timedelta(hours=5)).date()  # 台灣時間，凌晨 3 點換日
    dates = [str(today + timedelta(days=i)) for i in range(DAYS_AHEAD)]
    todo = [d for i, d in enumerate(dates) if d not in data["days"] or i == 1]
    failed = False

    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(locale="zh-TW", timezone_id="Asia/Taipei")
        for date in todo:
            day = {}
            try:
                for code in STATIONS:
                    for attempt in range(3):
                        try:
                            day[code] = read_station(page, code, date)
                            break
                        except Exception as error:
                            print(f"{date} {code} 第 {attempt + 1} 次失敗：{error}", flush=True)
                            if attempt == 2:
                                raise
                            time.sleep(5)
                    time.sleep(0.5)
            except Exception:
                failed = True
                print(f"{date} 放棄，保留舊資料", flush=True)
                continue
            same = next((k for k, v in data["tables"].items() if v == day), None)
            data["days"][date] = same or date
            if not same:
                data["tables"][date + datetime.now(timezone.utc).strftime("-%H%M")] = day
                data["days"][date] = list(data["tables"])[-1]
            print(f"{date} 完成", flush=True)
        browser.close()

    oldest = str(today - timedelta(days=DAYS_KEPT))
    data["days"] = {d: k for d, k in sorted(data["days"].items()) if d >= oldest}
    data["tables"] = {k: v for k, v in data["tables"].items() if k in data["days"].values()}
    data["source"] = "桃園捷運公司 各站時刻表"
    OUT.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), "utf-8")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
