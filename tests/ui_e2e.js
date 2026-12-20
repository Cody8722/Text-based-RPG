// 瀏覽器端到端：真的點介面玩一段。由 tests/test_ui_e2e.py 啟動伺服器後呼叫。
// 用法：node tests/ui_e2e.js http://127.0.0.1:PORT/ expectNarration(0|1) [世界種子]
// 給了種子（伺服器端出身的順序也固定）就每次玩到同一局：檢查的是介面，不該因為這局見聞少、選項少而時過時不過。
const { chromium } = require("playwright");

(async () => {
  const base = process.argv[2];
  const expectNarration = process.argv[3] === "1";
  const seed = process.argv[4] || "";
  const browser = await chromium.launch(process.env.PW_CHROMIUM ? { executablePath: process.env.PW_CHROMIUM } : {});
  const page = await browser.newPage({ viewport: { width: 1280, height: 860 } });
  const errors = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => { if (m.type() === "error" && !/fonts\.g/.test(m.text())) errors.push(m.text()); });
  const fail = async (msg) => { console.log(JSON.stringify({ ok: false, msg, errors })); await browser.close(); process.exit(1); };

  await page.goto(base);
  await page.click("#btn-new");
  await page.waitForSelector(".bg-card");
  if ((await page.locator(".bg-card").count()) !== 3) await fail("expected 3 backgrounds");
  await page.locator(".bg-card").first().click();
  // 角色設定：選一項固定技能、寫一段自訂天賦
  await page.waitForSelector("#char-pick:not([hidden])");
  if ((await page.locator(".chip").count()) < 4) await fail("expected the skill pool");
  await page.locator(".chip").first().click();
  await page.fill("#talent", "前世是一名研究超聲波的醫生。我帶著一把老菜刀。");
  if (seed) {
    await page.click(".seed-box summary");
    await page.fill("#seed", seed);
  }
  await page.click("#char-go");
  await page.waitForSelector("#game:not([hidden])");
  // 自由行動：輸入一句沒有預設選項的話，世界要有回應（不卡住、不報錯）
  {
    const before = await page.locator(".turn").count();
    await page.fill(".do-row input", "我想仔細感覺一下自己的身體");
    await page.click(".do-row button");
    await page.waitForFunction((n) => document.querySelectorAll(".turn").length > n, before, { timeout: 5000 }).catch(() => {});
    if ((await page.locator(".turn").count()) <= before) await fail("free action produced no turn");
  }
  const turns0 = await page.locator(".turn").count();

  // 快捷鍵：每個能按的動作都有一個鍵（1–9、0、再來是字母），超過九個也選得到
  const KEYS = "1234567890abcdefghijklmnopqrstuvwxyz".split("");
  let beyondNine = 0;
  const checkKeys = async () => {
    const info = await page.evaluate(() => {
      const btns = [...document.querySelectorAll("#actions button.act:not([disabled])")];
      return { n: btns.length, keys: btns.map((b) => b.dataset.key || null) };
    });
    const keys = info.keys.filter(Boolean);
    if (keys.length !== Math.min(info.n, KEYS.length)) await fail(`only ${keys.length} of ${info.n} actions have a key`);
    if (new Set(keys).size !== keys.length) await fail("two actions share a key");
    if (!keys.every((k) => KEYS.includes(k))) await fail(`odd key label ${keys}`);
    return keys;
  };
  const pressBeyondNine = async () => {
    const keys = await checkKeys();
    if (keys.length < 10 || beyondNine) return;
    const k = keys[keys.length - 1];   // 最後一個鍵（一定不是 1–9）
    const before = await page.locator(".turn").count();
    await page.keyboard.press(k);
    await page.waitForFunction((n) => document.querySelectorAll(".turn").length > n, before, { timeout: 5000 }).catch(() => {});
    if ((await page.locator(".turn").count()) <= before) await fail(`key ${k} did nothing`);
    beyondNine = keys.length;
  };
  await pressBeyondNine();

  const click = async (selector) => {
    const btn = page.locator(selector).first();
    if (!(await btn.count())) return false;
    if (await btn.isDisabled()) return false;   // 多走幾圈可能走到深夜，人不理你時按鈕是灰的
    const before = await page.locator(".turn").count();
    await btn.click();
    // 等這一回合真的畫出來，而不是固定等一段時間（伺服器或瀏覽器慢一點時不會漏點）
    await page.waitForFunction((n) => document.querySelectorAll(".turn").length > n, before, { timeout: 5000 }).catch(() => {});
    await page.waitForTimeout(100);
    return true;
  };
  // 移動、交談、寒暄、打聽
  await click('#actions button:has-text("長街")');
  // 前 6 圈照走；見聞錄還不到兩條（這一局碰巧沒人肯說新鮮事）就多走幾圈，最多 16 圈——不靠種子運氣
  for (let i = 0; i < 16 && (i < 6 || (await page.locator("#tab-journal .jentry").count()) < 2); i++) {
    // 世界不等人：途中可能撞見要你當場決定的事（介入），先回應它
    await click('.group:has(.group-title:has-text("此刻")) button');
    if (await click("#actions .person-btn")) {
      await pressBeyondNine();
      await click('#actions button:has-text("寒暄")');
      await click('#actions button:has-text("最近鎮上")');
      await click('#actions button:has-text("結束談話")');
    }
    const moves = page.locator('.group:has(.group-title:text("前往")) button:not(.closed)');
    const n = await moves.count();
    if (n) {
      const before = await page.locator(".turn").count();
      await moves.nth(i % n).click();
      await page.waitForFunction((k) => document.querySelectorAll(".turn").length > k, before, { timeout: 5000 }).catch(() => {});
    }
  }
  // 鍵盤快捷鍵
  await page.keyboard.press("1");
  await page.waitForTimeout(300);
  const turns = await page.locator(".turn").count();
  if (turns <= turns0 + 5) await fail(`story did not grow (${turns0} -> ${turns})`);
  if (expectNarration) {
    await page.waitForSelector(".k-narration", { timeout: 15000 }).catch(() => null);
    if (!(await page.locator(".k-narration").count())) await fail("LLM narration never appeared");
    await page.waitForFunction(() => !document.querySelector(".thinking"), null, { timeout: 15000 }).catch(() => null);
    if (await page.locator(".thinking").count()) await fail("a narration placeholder never resolved");
  }
  for (const tab of ["journal", "people", "deeds", "pack", "here"]) {
    await page.click(`#tabs button[data-tab=${tab}]`);
    if (await page.locator(`#tab-${tab}`).isHidden()) await fail(`tab ${tab} did not open`);
  }
  const journal = await page.locator("#tab-journal .jentry").count();
  // 畫面上的文字不能出現 HTML 實體原文（&#x6591; 之類）；粗體地名不以標點結尾（複製成 Markdown 時才不會被轉成實體）
  {
    const story = await page.locator("#story").innerText();
    if (/&#x?[0-9a-f]+;|&[a-z]+;/i.test(story)) await fail("story shows a raw HTML entity");
    const places = await page.locator(".k-arrive .place").allInnerTexts();
    if (!places.length && !expectNarration) await fail("no arrival line rendered");   // 有說書人時抵達句可能被改寫成敘事
    if (places.some((t) => /[。，！？、；：]$/.test(t))) await fail("bold place label ends with punctuation");
  }
  // 介面上不能出現數字化的好感度或內部欄位
  const html = await page.content();
  for (const bad of ["opinion", "traits", "truth", "undefined", "NaN", "[object Object]"]) {
    if (html.includes(bad)) await fail(`page shows internal token: ${bad}`);
  }
  // 見聞錄：搜尋、釘選、玩家自己的記號；記號跟著存檔走
  if (journal < 2) await fail(`journal too short to test (${journal})`);
  await page.click("#tabs button[data-tab=journal]");
  {
    const first = (await page.locator("#tab-journal .jentry .jtext").first().innerText()).trim();
    const term = first.slice(0, 4);
    await page.fill("#tab-journal .jfilter", term);
    // 搜尋不只比對正文，也比對「聽誰說」、日子、人名等畫面上看得到的欄位，所以看整條見聞
    const hits = await page.locator("#tab-journal .jentry").allInnerTexts();
    if (!hits.length || !hits.every((t) => t.includes(term))) await fail(`search for ${term} gave ${hits.length} hits`);
    await page.fill("#tab-journal .jfilter", "絕對不會出現的字ㄅㄆㄇ");
    if (await page.locator("#tab-journal .jentry").count()) await fail("search for nonsense still shows entries");
    if (!(await page.locator("#tab-journal .empty").count())) await fail("no empty-search hint");
    await page.fill("#tab-journal .jfilter", "");
    if ((await page.locator("#tab-journal .jentry").count()) !== journal) await fail("clearing the search does not bring entries back");
  }
  const turnsBeforeMarks = await page.locator(".turn").count();
  await page.locator("#tab-journal .jentry .jpin").first().click();
  await page.waitForSelector("#tab-journal .jpinned .jentry");
  await page.locator("#tab-journal .jentry:not(.pinned) .j-doubt").first().click();
  await page.waitForSelector("#tab-journal .jmark.m-doubt");
  await page.click('#tab-journal .jchip[data-chip="doubt"]');
  if ((await page.locator("#tab-journal .jentry").count()) !== 1) await fail("the 'doubt' filter does not narrow to the marked entry");
  await page.click('#tab-journal .jchip[data-chip="pin"]');
  if ((await page.locator("#tab-journal .jentry").count()) !== 1) await fail("the 'pinned' filter does not narrow to the pinned entry");
  await page.click('#tab-journal .jchip[data-chip="all"]');
  if ((await page.locator(".turn").count()) !== turnsBeforeMarks) await fail("marking advanced the story");
  // 重新整理、繼續上次的旅程：記號還在
  await page.reload();
  await page.waitForSelector("#btn-continue:not([hidden])");
  await page.click("#btn-continue");
  await page.waitForSelector("#game:not([hidden])");
  await page.click("#tabs button[data-tab=journal]");
  if ((await page.locator("#tab-journal .jpinned .jentry").count()) !== 1) await fail("pin did not survive a reload");
  if ((await page.locator("#tab-journal .jmark.m-doubt").count()) !== 1) await fail("mark did not survive a reload");
  {
    const html2 = await page.content();
    for (const bad of ["opinion", "traits", "truth", "rumor", "undefined", "NaN", "[object Object]"]) {
      if (html2.includes(bad)) await fail(`journal shows internal token: ${bad}`);
    }
  }
  if (errors.length) await fail("page errors");
  await page.setViewportSize({ width: 390, height: 844 });
  await page.waitForTimeout(400);
  // 手機：動作列表不橫向溢出、不占掉半個畫面以上、按鈕是緊湊的一行
  const mobile = await page.evaluate(() => {
    const box = document.querySelector("#actions");
    const hs = [...box.querySelectorAll("button.act")].filter((b) => b.offsetParent).map((b) => b.offsetHeight).sort((a, b) => a - b);
    return { overflow: box.scrollWidth - box.clientWidth, height: box.clientHeight, median: hs[Math.floor(hs.length / 2)] || 0, n: hs.length };
  });
  if (mobile.overflow > 1) await fail(`actions overflow sideways on a phone (${mobile.overflow}px)`);
  if (mobile.height > 844 * 0.45) await fail(`actions take ${mobile.height}px of an 844px phone screen`);
  if (!mobile.n || mobile.median > 34) await fail(`action buttons are not compact on a phone (median ${mobile.median}px)`);
  await page.click("#drawer-btn");
  await page.waitForTimeout(300);
  const drawer = await page.locator("#side.open").count();
  console.log(JSON.stringify({ ok: true, turns, journal, drawer, beyondNine, mobile }));
  await browser.close();
})().catch((e) => { console.log(JSON.stringify({ ok: false, msg: String(e) })); process.exit(1); });
