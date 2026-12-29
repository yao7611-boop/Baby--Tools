// 機捷下一班：Scriptable 桌面／鎖定畫面小工具
// 小工具的 Parameter 可以填車站代號（例如 A18）固定車站；留空就用離你最近的站。
const SITE = "https://yao7611-boop.github.io/Baby--Tools/mrt/";
const STATIONS = [
  ["A1", "台北車站", 25.0488, 121.5137], ["A2", "三重", 25.0553, 121.4831], ["A3", "新北產業園區", 25.0617, 121.4589], ["A4", "新莊副都心", 25.0592, 121.4456],
  ["A5", "泰山", 25.0532, 121.4403], ["A6", "泰山貴和", 25.0332, 121.4226], ["A7", "體育大學", 25.0412, 121.3854], ["A8", "長庚醫院", 25.0605, 121.3707],
  ["A9", "林口", 25.0662, 121.3616], ["A10", "山鼻", 25.0808, 121.2848], ["A11", "坑口", 25.0865, 121.2664], ["A12", "第一航廈", 25.0811, 121.2370],
  ["A13", "第二航廈", 25.0768, 121.2316], ["A14A", "機場旅館", 25.0700, 121.2216], ["A15", "大園", 25.0560, 121.2105], ["A16", "橫山", 25.0367, 121.2156],
  ["A17", "領航", 25.0242, 121.2210], ["A18", "高鐵桃園", 25.0137, 121.2141], ["A19", "體育園區", 25.0020, 121.2035], ["A20", "興南", 24.9802, 121.2163],
  ["A21", "環北", 24.9672, 121.2211], ["A22", "老街溪", 24.9584, 121.2195],
];
const WAYS = { n: "往台北", s: "往老街溪" };
const KINDS = { n: ["普通", "直達", "直達", "跳站", "只到機場"], s: ["普通", "直達到機場", "直達到環北", "跳站", "只到機場"] };
const MIN = 60000, HOUR = 60 * MIN, DAY = 24 * HOUR;
const INK = new Color("#FFFFFF"), SOFT = new Color("#FFFFFF", 0.78), FAST = new Color("#FFD84D");
const GROUND = Color.dynamic(new Color("#6A2C9C"), new Color("#2E1548"));

const files = FileManager.local(), folder = files.documentsDirectory();
const save = (name, value) => files.writeString(files.joinPath(folder, name), JSON.stringify(value));
const read = name => { const p = files.joinPath(folder, name); return files.fileExists(p) ? JSON.parse(files.readString(p)) : null; };

async function loadTable() {
  try {
    const r = new Request(SITE + "timetable.json"); r.timeoutInterval = 10;
    const data = await r.loadJSON();
    if (!data.days) throw new Error("班表格式不對");
    save("mrt-table.json", data);
    return data;
  } catch (e) { const old = read("mrt-table.json"); if (old) return old; throw e; }
}
async function findStation() {
  const typed = String(args.widgetParameter ?? "").trim().toUpperCase();
  const fixed = STATIONS.find(s => s[0] === typed);
  if (fixed) return fixed;
  try {
    Location.setAccuracyToHundredMeters();
    const at = await Location.current();
    const far = s => Math.hypot(s[2] - at.latitude, (s[3] - at.longitude) * 0.906);
    const best = STATIONS.reduce((a, b) => (far(b) < far(a) ? b : a));
    save("mrt-station.json", best[0]);
    return best;
  } catch (e) { const old = read("mrt-station.json"); return STATIONS.find(s => s[0] === old) ?? null; }
}
// 營運日從台灣時間凌晨 3 點起算，午夜後的末班車仍屬前一天
const dayNumber = now => Math.floor((now + 5 * HOUR) / DAY);
const dateOf = n => new Date(n * DAY).toISOString().slice(0, 10);
const isWeekend = n => [0, 6].includes(new Date(n * DAY).getUTCDay());
const hm = ms => new Date(ms + 8 * HOUR).toISOString().slice(11, 16);
function trains(data, code, way, n) {
  const like = Object.keys(data.days).sort().reverse().find(d => isWeekend(Date.parse(d) / DAY) === isWeekend(n));
  const day = data.tables[data.days[dateOf(n)] ?? data.days[like]] ?? {};
  const raw = day[code === "A14A" ? "A14a" : code]?.[way] ?? "";
  return raw.split(" ").filter(Boolean).map(x => { const [m, kind] = x.split(":").map(Number); return { at: n * DAY - 8 * HOUR + m * MIN, kind }; });
}
function put(box, value, size, color = INK, bold = false) {
  const t = box.addText(value);
  t.font = bold ? Font.boldSystemFont(size) : Font.systemFont(size);
  t.textColor = color; t.lineLimit = 1; t.minimumScaleFactor = 0.7;
  return t;
}
function timer(box, at, size) {
  const t = box.addDate(new Date(at));
  t.applyTimerStyle(); t.font = Font.boldMonospacedSystemFont(size);
  t.textColor = INK; t.lineLimit = 1; t.minimumScaleFactor = 0.6; t.leftAlignText();
}
function message(value) {
  const w = new ListWidget(); w.backgroundColor = GROUND; w.url = SITE;
  put(w, "機捷下一班", 14, INK, true); w.addSpacer(6);
  const t = put(w, value, 13, SOFT); t.lineLimit = 4;
  w.refreshAfterDate = new Date(Date.now() + 10 * MIN);
  return w;
}
async function build(family) {
  const station = await findStation();
  if (!station) return message("沒有取得位置。請先打開 Scriptable 執行一次並允許定位，或在 Parameter 填車站代號，例如 A18");
  let data;
  try { data = await loadTable(); } catch (e) { return message("班表載入失敗，稍後會自動再試"); }

  const now = Date.now(), n = dayNumber(now), [code, name] = station;
  const ways = ["n", "s"].map(way => {
    const all = trains(data, code, way, n), next = all.filter(x => x.at > now);
    return { way, all, next, first: trains(data, code, way, n + 1)[0] };
  }).filter(w => w.all.length);
  const w = new ListWidget(); w.url = SITE;
  // 下一班一開走就請 iOS 重畫（實際時間由 iOS 決定）
  const soon = Math.min(...ways.map(x => x.next[0]?.at ?? x.first?.at ?? now + HOUR));
  w.refreshAfterDate = new Date(Math.min(soon + 1000, now + HOUR));

  if (family === "accessoryInline") {
    const x = ways[0]?.next[0];
    w.addText(x ? `${code} ${WAYS[ways[0].way]} ${hm(x.at)}` : `${code} 收班了`);
    return w;
  }
  if (family === "accessoryCircular") {
    w.addAccessoryWidgetBackground = true;
    const x = ways[0]?.next[0];
    put(w, code, 12, INK, true).centerAlignText();
    if (x) { const t = w.addDate(new Date(x.at)); t.applyTimerStyle(); t.font = Font.boldSystemFont(14); t.lineLimit = 1; t.minimumScaleFactor = 0.6; t.centerAlignText(); }
    else put(w, "收班", 12).centerAlignText();
    return w;
  }
  if (family === "accessoryRectangular") {
    put(w, `${code} ${name}`, 13, INK, true);
    for (const x of ways) {
      const line = w.addStack(); line.spacing = 4; line.centerAlignContent();
      put(line, WAYS[x.way] + (x.next.length ? "還有" : " 收班"), 13);
      if (x.next.length) timer(line, x.next[0].at, 13);
    }
    return w;
  }

  w.backgroundColor = GROUND;
  const small = family === "small";
  w.setPadding(small ? 12 : 16, small ? 14 : 18, small ? 12 : 16, small ? 10 : 18);
  put(w, `${code} ${name}`, small ? 13 : 16, INK, true);
  w.addSpacer(small ? 6 : 10);
  const board = w.addStack();
  if (small) board.layoutVertically();
  ways.forEach((x, i) => {
    if (i) board.addSpacer(small ? 6 : 12);
    const col = board.addStack(); col.layoutVertically();
    if (!small) col.size = new Size(ways.length > 1 ? 140 : 290, 0);
    put(col, WAYS[x.way] + (x.next.length ? "還有" : ""), small ? 11 : 13, SOFT);
    if (!x.next.length) {
      put(col, "收班了", small ? 20 : 26, INK, true);
      if (x.first) put(col, "首班 " + hm(x.first.at), small ? 11 : 13, SOFT);
      return;
    }
    timer(col, x.next[0].at, small ? 22 : 32);
    const rows = family === "large" || family === "extraLarge" ? 8 : small ? 1 : 2;
    x.next.slice(0, rows).forEach((y, k) => {
      if (k && !small) col.addSpacer(family === "medium" ? 2 : 6);
      put(col, `${hm(y.at)} ${KINDS[x.way][y.kind]}`, small ? 11 : family === "medium" ? 12 : 14, y.kind === 1 || y.kind === 2 ? FAST : SOFT);
    });
  });
  w.addSpacer();
  return w;
}

const widget = await build(config.widgetFamily ?? "medium");
if (config.runsInWidget || config.runsInAccessoryWidget) Script.setWidget(widget);
else await widget.presentMedium();
Script.complete();
