/**
 * 加盟站留資後端（Google Apps Script，綁在你自己的 Google 試算表上）
 *
 * 安裝：
 * 1. 開一份新的 Google 試算表 → 擴充功能 → Apps Script
 * 2. 刪掉原本的內容，貼上這整份，按儲存
 * 3. 部署 → 新增部署作業 → 類型選「網頁應用程式」
 *    執行身分：我；誰可以存取：所有人
 *    第一次會要求授權：寫入試算表、用你的帳號寄信。信會從這個 Google 帳號寄出
 * 4. 授權後複製「/exec」結尾的網址，填進 franchise/index.html 的 GAS_ENDPOINT
 *
 * 試算表不要公開分享，裡面是別人的個資。
 */
const SHEET = '名單';
const SENDER_NAME = '加盟回本試算器';
// 檢核表頁面；這頁上線之前，留資表單不開放
const CHECKLIST_URL = 'https://yao7611-boop.github.io/Baby--Tools/franchise/checklist.html';
const COLS = [
  ['name', '稱呼', 50], ['email', 'Email', 120], ['lineId', 'LINE ID', 50], ['budget', '預算帶', 30], ['region', '想開店地區', 60],
  ['category', '品類', 30], ['openTime', '預計開店時間', 30], ['matchOptIn', '希望協助媒合', 5],
  ['source', '從哪裡點進來', 40], ['estRevenue', '試算月營收', 30], ['estProfit', '試算月淨利', 30],
  ['estPayback', '試算回本', 30], ['noticeVersion', '個資告知版本', 20]
];

function doPost(e) {
  const lock = LockService.getScriptLock();
  try {
    const d = JSON.parse(e.postData.contents);
    if (d.website) return reply({ ok: true }); // 機器人才會填的隱藏欄位，直接丟掉
    const email = String(d.email || '').trim();
    if (!text(d.name, 50) || !isEmail(email) || d.privacyOk !== true) return reply({ ok: false, error: '缺少必填欄位' });
    lock.waitLock(10000);
    const book = SpreadsheetApp.getActiveSpreadsheet();
    let sheet = book.getSheetByName(SHEET);
    if (!sheet) {
      sheet = book.insertSheet(SHEET);
      sheet.appendRow(['收到時間'].concat(COLS.map(c => c[1]), '檢核表寄送'));
      sheet.setFrozenRows(1);
    }
    sheet.appendRow([new Date()].concat(COLS.map(c => c[0] === 'matchOptIn' ? (d.matchOptIn === true ? '是' : '否') : text(d[c[0]], c[2]))));
    // 名單先寫入，再寄信；寄信失敗也不會掉名單
    const result = sendChecklist(email);
    sheet.getRange(sheet.getLastRow(), COLS.length + 2).setValue(result);
    return reply({ ok: true, mailed: result !== '寄送失敗' });
  } catch (err) {
    return reply({ ok: false, error: '寫入失敗' });
  } finally {
    lock.releaseLock();
  }
}

function isEmail(v) {
  return v.length <= 120 && /^[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+$/.test(v);
}

// 信的內容固定，不放對方填的文字；同一個信箱 6 小時內只寄一次，避免被拿來亂寄
function sendChecklist(email) {
  const cache = CacheService.getScriptCache(), key = 'sent:' + email.toLowerCase();
  if (cache.get(key)) return '剛寄過，未重寄';
  try {
    MailApp.sendEmail({
      to: email,
      name: SENDER_NAME,
      subject: '你索取的加盟簽約前 15 項隱藏成本檢核表',
      body: '你好，\n\n這是你在加盟回本試算器索取的檢核表：\n' + CHECKLIST_URL +
        '\n\n簽約前可以逐項拿去問總部。內容是成本整理，不保證回本或收入。' +
        '\n\n如果不是你本人填寫，或想刪除資料，直接回覆這封信就可以。'
    });
    cache.put(key, '1', 21600);
    return '已寄出';
  } catch (err) {
    return '寄送失敗';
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
