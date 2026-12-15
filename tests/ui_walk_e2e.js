// 遊戲裡的地圖與自動走（地圖第 6 支）的瀏覽器測試：由 tests/test_routes.py 呼叫（伺服器那邊已經開好一局）。
// 打開地圖、點地圖上的一個地方、挑一條路走過去，角色要真的換了地方；整段沒有 JS 錯誤。
// 用法：node tests/ui_walk_e2e.js http://127.0.0.1:PORT/
const { chromium } = require("playwright");

(async () => {
  const base = process.argv[2];
  const browser = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const page = await browser.newPage({ viewport: { width: 1100, height: 780 } });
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
    const where0 = await page.textContent("#where");
    await page.click("#map-btn");
    await page.waitForSelector("#mm-list button", { timeout: 10000 });
    out.targets = await page.locator("#mm-list button").count();
    out.streets = await page.locator("#mymap line").count();
    // 點地圖上的地方（不是側欄的按鈕）：會列出路線、畫出虛線
    const spot = page.locator("#mymap [data-place]").last();
    const box = await spot.boundingBox();
    await page.mouse.click(box.x + box.width / 2, box.y + box.height / 2);
    await page.waitForSelector(".mm-plan", { timeout: 5000 });
    out.plans = await page.locator(".mm-plan").count();
    out.routeDrawn = (await page.locator("#mymap .route polyline").count()) === 1;
    const dest = (await page.textContent("#mm-plans h4")).replace("往", "");
    await page.locator(".mm-plan button").first().click();
    await page.waitForFunction((d) => document.getElementById("where").textContent.startsWith(d), dest, { timeout: 20000 })
      .catch(() => {});
    out.where = await page.textContent("#where");
    out.moved = out.where !== where0;
    out.errors = errors;
    out.ok = out.targets > 0 && out.streets > 0 && out.plans > 0 && out.routeDrawn && out.moved && !errors.length;
  } catch (e) {
    out.error = String(e);
    out.errors = errors;
  }
  console.log(JSON.stringify(out));
  await browser.close();
})();
