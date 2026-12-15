// 地圖小頁的瀏覽器測試：畫得出來、拖得動、縮放得了、點了不會送出任何動作。由 tests/test_mapview.py 呼叫。
// 用法：node tests/ui_map_e2e.js http://127.0.0.1:PORT/
const { chromium } = require("playwright");

(async () => {
  const base = process.argv[2];
  const browser = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const page = await browser.newPage({ viewport: { width: 1000, height: 760 } });
  const errors = [], posts = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error" && !/fonts\.g/.test(m.text())) errors.push(m.text()); });
  page.on("request", (r) => { if (r.method() !== "GET") posts.push(r.url()); });
  const out = { ok: false };
  const vb = async () => (await page.getAttribute("#map", "viewBox")).split(" ").map(Number);
  try {
    await page.goto(base + "map.html?seed=5");
    await page.waitForFunction(() => document.getElementById("map").dataset.seed === "5", null, { timeout: 15000 });
    out.texts = await page.locator("#map text").count();
    const v0 = await vb();
    const box = await page.locator("#map").boundingBox();
    const mx = box.x + box.width / 2, my = box.y + box.height / 2;
    await page.mouse.move(mx, my);
    await page.mouse.down();
    await page.mouse.move(mx - 120, my - 60, { steps: 6 });
    await page.mouse.up();
    const v1 = await vb();
    out.dragged = v1[0] > v0[0] && v1[1] > v0[1];
    await page.mouse.wheel(0, -400);
    await page.waitForTimeout(100);
    const v2 = await vb();
    out.zoomedIn = v2[2] < v1[2];
    await page.click("#zoom-fit");
    const v3 = await vb();
    out.fitBack = Math.abs(v3[0] - v0[0]) < 0.01 && Math.abs(v3[2] - v0[2]) < 0.01;
    await page.locator("#map .place").first().click();
    await page.fill("#seed", "8");
    await page.click("#seed-form button[type=submit]");
    await page.waitForFunction(() => document.getElementById("map").dataset.seed === "8", null, { timeout: 15000 });
    out.reseeded = true;
    out.posts = posts.length;
    out.errors = errors;
    out.ok = errors.length === 0 && out.texts > 10 && out.dragged && out.zoomedIn && out.fitBack && posts.length === 0;
  } catch (e) {
    out.msg = String(e);
    out.errors = errors;
  }
  console.log(JSON.stringify(out));
  await browser.close();
})();
