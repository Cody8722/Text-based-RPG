// 地圖上的傳聞圖釘與見聞錄連到地點（地圖第 8 支）的瀏覽器測試：由 tests/test_pins.py 呼叫（伺服器那邊已經開好一局、玩過一陣子）。
// 打開地圖要看得到墨點，點一個墨點側欄要說是什麼事；從見聞錄點一條的地方，要打開地圖並標出那根釘；整段沒有 JS 錯誤。
// 用法：node tests/ui_pins_e2e.js http://127.0.0.1:PORT/ [截圖路徑]
const { chromium } = require("playwright");

(async () => {
  const base = process.argv[2];
  const shot = process.argv[3];
  const browser = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const page = await browser.newPage({ viewport: { width: 1100, height: 780 }, deviceScaleFactor: shot ? 2 : 1 });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error" && !/fonts\.g/.test(m.text())) errors.push(m.text()); });
  const out = { ok: false };
  try {
    await page.goto(base);
    await page.waitForSelector("#btn-continue:not([hidden])", { timeout: 10000 });
    await page.click("#btn-continue");
    await page.waitForSelector("#game:not([hidden])");
    await page.waitForSelector("#map-btn:not([hidden])", { timeout: 5000 });
    await page.click("#map-btn");
    await page.waitForSelector("#mymap .pin", { timeout: 10000 });
    out.pins = await page.locator("#mymap .pin").count();
    out.needs = await page.locator("#mm-needs .mm-need").count();
    await page.locator("#mymap .pin").first().dispatchEvent("click");
    // 拖曳偵測用的是 pointer 事件：直接用滑鼠點墨點中心
    const box = await page.locator("#mymap .pin circle").last().boundingBox();
    await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
    await page.waitForSelector("#mm-plans .pin-text", { timeout: 5000 }).catch(() => {});
    out.pinText = await page.locator("#mm-plans .pin-text").count();
    if (shot) await page.screenshot({ path: shot });
    await page.click("#mm-close");
    // 見聞錄：點一條的地方 → 打開地圖、標出那根釘
    await page.click('[data-tab="journal"]');
    const link = page.locator("#tab-journal .jplace").first();
    out.links = await page.locator("#tab-journal .jplace").count();
    if (out.links) {
      await link.click();
      await page.waitForSelector("#mapbox:not([hidden])", { timeout: 5000 });
      await page.waitForTimeout(500);
      out.focus = await page.locator("#mymap .pin.focus").count();
      out.told = await page.locator("#mm-plans .pin-text").count();
    }
    out.errors = errors;
    out.ok = out.pins > 0 && out.pinText > 0 && out.links > 0 && (out.focus === 1 || out.told === 1) && !errors.length;
  } catch (e) {
    out.error = String(e);
    out.errors = errors;
  }
  await browser.close();
  console.log(JSON.stringify(out));
})();
