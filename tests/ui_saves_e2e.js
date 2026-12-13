// 瀏覽器端到端：存檔槽、覆蓋前確認、世界種子。由 tests/test_ui_e2e.py 啟動伺服器後呼叫。
// 用法：node tests/ui_saves_e2e.js http://127.0.0.1:PORT/
const { chromium } = require("playwright");

(async () => {
  const base = process.argv[2];
  const browser = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const page = await browser.newPage({ viewport: { width: 1280, height: 860 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error" && !/fonts\.g/.test(m.text())) errors.push(m.text()); });
  const fail = async (msg) => { console.log(JSON.stringify({ ok: false, msg, errors })); await browser.close(); process.exit(1); };
  const visible = (sel) => page.locator(sel).isVisible();

  // 選出身、（可選）填種子、走進鎮子
  const startJourney = async (seed) => {
    await page.waitForSelector("#bg-pick:not([hidden]) .bg-card");
    await page.locator(".bg-card").first().click();
    await page.waitForSelector("#char-pick:not([hidden])");
    await page.fill("#talent", "");
    if (await page.locator("#seed").isVisible()) await fail("seed box should start closed");
    if (seed != null) {
      await page.click(".seed-box summary");
      if ((await page.inputValue("#seed")) !== "") await fail("an old seed was carried over");
      await page.fill("#seed", String(seed));
    }
    await page.click("#char-go");
    await page.waitForSelector("#game:not([hidden])");
    await page.waitForSelector(".turn");
  };
  const menu = async () => {
    await page.click("#menu-btn");
    await page.waitForSelector("#menu:not([hidden])");
    const out = { slot: await page.textContent("#menu-slot"), seed: await page.textContent("#menu-seed") };
    return out;
  };
  const home = async () => {
    if (await page.locator("#menu").isHidden()) await page.click("#menu-btn");
    await Promise.all([page.waitForResponse((r) => r.url().includes("/api/status")), page.click("#menu-home")]);
    await page.waitForSelector("#start:not([hidden]) #start-buttons:not([hidden])");
    await page.waitForTimeout(50);
  };
  const wait = async () => {
    const before = await page.locator(".turn").count();
    await page.locator('#actions button:has-text("待一會兒")').first().click().catch(() => {});
    await page.waitForFunction((n) => document.querySelectorAll(".turn").length > n, before, { timeout: 5000 }).catch(() => {});
  };

  await page.goto(base);
  await page.waitForFunction(() => document.querySelector("#start-note").textContent.length > 0);
  if (await visible("#btn-continue")) await fail("fresh install offers to continue");
  if (await visible("#slot-list")) await fail("fresh install lists saves");

  // 1. 空的存檔：直接選出身；指定世界種子
  await page.click("#btn-new");
  await startJourney(777);
  await wait();
  let m = await menu();
  if (m.seed !== "777") await fail(`menu seed ${m.seed}`);
  if (!m.slot.includes("1")) await fail(`menu slot ${m.slot}`);
  await home();

  // 2. 開始畫面列出存檔；開新局要先選槽位，有旅程的槽位要確認，取消就什麼都不動
  if ((await page.locator(".slot-continue").count()) !== 1) await fail("one saved journey listed");
  if (!(await page.textContent(".slot-continue")).includes("777")) await fail("slot shows its seed");
  if (!(await visible("#btn-continue"))) await fail("continue button after saving");
  await page.click("#btn-new");
  await page.waitForSelector("#slot-pick:not([hidden])");
  if ((await page.locator("#slot-cards .slot").count()) !== 3) await fail("three slots offered");
  if (await visible("#bg-pick")) await fail("skipped the slot choice");
  await page.click('#slot-cards .slot[data-slot="1"]');
  await page.waitForSelector("#overwrite-confirm:not([hidden])");
  if (!(await page.textContent("#overwrite-text")).includes("存檔 1")) await fail("confirm names the slot");
  if (await visible("#bg-pick")) await fail("went on without confirmation");
  await page.click("#overwrite-no");
  if (await visible("#overwrite-confirm")) await fail("cancel did not close the confirmation");
  await page.click('#slot-cards .slot[data-slot="2"]');   // 空槽位：不用確認
  await startJourney(null);
  m = await menu();
  if (!m.slot.includes("2")) await fail(`new journey went to ${m.slot}`);
  if (!/^\d+$/.test(m.seed)) await fail(`random seed is shown: ${m.seed}`);
  const seed2 = m.seed;
  await home();
  if ((await page.locator(".slot-continue").count()) !== 2) await fail("two saved journeys listed");

  // 3. 確認後覆蓋存檔 1（伺服器端會先備份）
  await page.click("#btn-new");
  await page.click('#slot-cards .slot[data-slot="1"]');
  await page.click("#overwrite-yes");
  await startJourney(4321);
  m = await menu();
  if (m.seed !== "4321" || !m.slot.includes("1")) await fail(`overwrite: ${JSON.stringify(m)}`);
  await page.click("#menu-close");
  if (!(await page.locator("#menu").isHidden())) await fail("menu did not close");
  await home();

  // 4. 從列表接回存檔 2
  await page.click('.slot-continue[data-slot="2"]');
  await page.waitForSelector("#game:not([hidden])");
  m = await menu();
  if (!m.slot.includes("2") || m.seed !== seed2) await fail(`continue slot 2: ${JSON.stringify(m)}`);
  if ((await page.locator(".turn").count()) !== 1) await fail("story of the previous journey was not cleared");
  await page.keyboard.press("Escape");

  // 5. 種子欄位擋掉不是數字的輸入
  await home();
  await page.click("#btn-new");
  await page.click('#slot-cards .slot[data-slot="3"]');
  await page.waitForSelector("#bg-pick:not([hidden]) .bg-card");
  await page.locator(".bg-card").first().click();
  await page.click(".seed-box summary");
  await page.fill("#seed", "abc");
  await page.click("#char-go");
  await page.waitForTimeout(300);
  if (await visible("#game")) await fail("a bad seed started a game");

  if (errors.length) await fail("page errors");
  console.log(JSON.stringify({ ok: true, seed2 }));
  await browser.close();
})().catch((e) => { console.log(JSON.stringify({ ok: false, msg: String(e) })); process.exit(1); });
