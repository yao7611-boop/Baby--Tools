/**
 * 加盟站留資後端（Google Apps Script，綁在你自己的 Google 試算表上）
 *
 * 安裝：
 * 1. 開一份新的 Google 試算表 → 擴充功能 → Apps Script
 * 2. 刪掉原本的內容，貼上這整份，按儲存
 * 3. 部署 → 新增部署作業 → 類型選「網頁應用程式」
 *    執行身分：我；誰可以存取：所有人
 * 4. 授權後複製「/exec」結尾的網址，填進 franchise/index.html 的 GAS_ENDPOINT
 *
 * 試算表不要公開分享，裡面是別人的個資。
 */
const SHEET = '名單';
const COLS = [
  ['name', '稱呼', 50], ['contact', '聯絡方式', 120], ['budget', '預算帶', 30], ['region', '想開店地區', 60],
  ['category', '品類', 30], ['openTime', '預計開店時間', 30], ['matchOptIn', '希望協助媒合', 5],
  ['source', '從哪裡點進來', 40], ['estRevenue', '試算月營收', 30], ['estProfit', '試算月淨利', 30],
  ['estPayback', '試算回本', 30], ['noticeVersion', '個資告知版本', 20]
];

function doPost(e) {
  const lock = LockService.getScriptLock();
  try {
    const d = JSON.parse(e.postData.contents);
    if (d.website) return reply({ ok: true }); // 機器人才會填的隱藏欄位，直接丟掉
    if (!text(d.name, 50) || !text(d.contact, 120) || d.privacyOk !== true) return reply({ ok: false, error: '缺少必填欄位' });
    lock.waitLock(10000);
    const book = SpreadsheetApp.getActiveSpreadsheet();
    let sheet = book.getSheetByName(SHEET);
    if (!sheet) {
      sheet = book.insertSheet(SHEET);
      sheet.appendRow(['收到時間'].concat(COLS.map(c => c[1])));
      sheet.setFrozenRows(1);
    }
    sheet.appendRow([new Date()].concat(COLS.map(c => c[0] === 'matchOptIn' ? (d.matchOptIn === true ? '是' : '否') : text(d[c[0]], c[2]))));
    return reply({ ok: true });
  } catch (err) {
    return reply({ ok: false, error: '寫入失敗' });
  } finally {
    lock.releaseLock();
  }
}

// 截短，並避免開頭的 = + - @ 被試算表當成公式執行
function text(v, max) {
  const s = String(v == null ? '' : v).trim().slice(0, max);
  return /^[=+\-@\t]/.test(s) ? "'" + s : s;
}

function reply(obj) {
  return ContentService.createTextOutput(JSON.stringify(obj)).setMimeType(ContentService.MimeType.JSON);
}
