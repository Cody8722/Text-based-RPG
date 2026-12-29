"use strict";
(() => {
  const $ = (s) => document.querySelector(s);
  const el = (tag, cls, text) => {
    const e = document.createElement(tag);
    if (cls) e.className = cls;
    if (text != null) e.textContent = text;
    return e;
  };
  const S = { view: null, busy: false, llm: false, knownJournal: new Set(), firstRender: true, tab: "here",
    jq: "", jchip: "all", jshow: 30, jtrouble: null, keys: {},
    slots: [], latest: null, newSlot: null, overwrite: false, game: null };
  // 動作的快捷鍵：1–9、0，再來是英文字母——對話選項常常超過九個
  const KEYS = "1234567890abcdefghijklmnopqrstuvwxyz".split("");

  async function api(path, body) {
    const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
    const r = await fetch(path, opt);
    const data = await r.json().catch(() => ({}));
    if (!r.ok) {
      const err = new Error(data.error || `HTTP ${r.status}`);
      err.status = r.status;
      err.data = data;
      throw err;
    }
    return data;
  }
  function toast(msg) {
    const t = $("#toast");
    t.textContent = msg;
    t.hidden = false;
    clearTimeout(toast._t);
    toast._t = setTimeout(() => (t.hidden = true), 2600);
  }

  // ---------------- start screen ----------------
  const STAGES = ["#start-buttons", "#slot-pick", "#bg-pick", "#char-pick"];
  function stage(sel) { for (const s of STAGES) $(s).hidden = s !== sel; }

  function slotSummary(s) {
    if (s.empty) return "空的槽位";
    if (s.broken) return "這個存檔讀不出來";
    return `${s.background} · 第${s.day}日 ${s.period} · ${s.place}`;
  }
  function slotSub(s) {
    if (s.empty) return "";
    if (s.broken) return s.broken;
    const when = s.saved_at ? new Date(s.saved_at * 1000).toLocaleString("zh-TW", { hour12: false }) : "";
    return [when && `存於 ${when}`, `世界種子 ${s.seed}`].filter(Boolean).join("　");
  }
  function slotCard(s, tag, go) {
    const b = el(tag, `slot${s.empty ? " empty" : ""}${s.broken ? " broken" : ""}`);
    b.dataset.slot = s.slot;
    const body = el("div", "body");
    body.append(el("div", "sum", slotSummary(s)));
    const sub = slotSub(s);
    if (sub) body.append(el("div", "sub", sub));
    b.append(el("span", "no", `存檔 ${s.slot}`), body);
    if (go) b.append(el("span", "go", go));
    return b;
  }

  async function boot() {
    stage("#start-buttons");
    try {
      const st = await api("/api/status");
      S.llm = st.llm;
      S.slots = st.slots || [];
      S.latest = st.latest;
      $("#btn-continue").hidden = !st.latest;
      renderSlotList();
      $("#start-note").textContent = st.llm ? "說書人已就座。" : "說書人今天沒來，故事由鎮上的老規矩來講。";
    } catch (e) {
      $("#start-note").textContent = "連不上遊戲伺服器。";
    }
  }

  // 開始畫面：每個有旅程的槽位都能直接接著玩
  function renderSlotList() {
    const box = $("#slot-list");
    box.replaceChildren();
    const used = S.slots.filter((s) => !s.empty);
    box.hidden = !used.length;
    if (!used.length) return;
    box.append(el("h3", null, "存檔"));
    for (const s of used) {
      if (s.broken) { box.append(slotCard(s, "div")); continue; }
      const b = slotCard(s, "button", "繼續");
      b.classList.add("slot-continue");
      b.onclick = () => resume(s.slot);
      box.append(b);
    }
  }
  async function resume(slot) {
    try { enter(await api("/api/continue", slot ? { slot } : {})); } catch (e) { toast(e.message); }
  }
  $("#btn-continue").onclick = () => resume(S.latest);

  // 開新局：先選要記在哪個槽位；有旅程的槽位要明確確認才覆蓋（伺服器也會再擋一次）
  $("#btn-new").onclick = () => {
    S.overwrite = false;
    if (S.slots.every((s) => s.empty)) { S.newSlot = (S.slots[0] || {}).slot || 1; return pickBackground(); }
    const box = $("#slot-cards");
    box.replaceChildren();
    for (const s of S.slots) {
      const b = slotCard(s, "button", s.empty ? "記在這裡" : "覆蓋");
      b.onclick = () => (s.empty ? chooseSlot(s.slot, false) : askOverwrite(s));
      box.append(b);
    }
    $("#overwrite-confirm").hidden = true;
    stage("#slot-pick");
  };
  function askOverwrite(s) {
    $("#overwrite-text").textContent = `存檔 ${s.slot} 已經有一段旅程（${slotSummary(s)}）。開始新的旅程會蓋掉它。`;
    $("#overwrite-confirm").hidden = false;
    $("#overwrite-yes").onclick = () => chooseSlot(s.slot, true);
    $("#overwrite-yes").focus();
  }
  $("#overwrite-no").onclick = () => { $("#overwrite-confirm").hidden = true; };
  $("#slot-back").onclick = () => stage("#start-buttons");
  function chooseSlot(slot, overwrite) {
    S.newSlot = slot;
    S.overwrite = overwrite;
    pickBackground();
  }

  async function pickBackground() {
    // 每一段新旅程都從隨機世界開始，除非玩家這次自己填了種子（上一局的種子不會悄悄沿用）
    $("#seed").value = "";
    $(".seed-box").open = false;
    let d;
    try { d = await api("/api/backgrounds"); } catch (e) { return toast(e.message); }
    const box = $("#bg-cards");
    box.replaceChildren();
    for (const c of d.choices) {
      const card = el("button", "bg-card");
      card.append(el("h3", null, c.name), el("p", null, c.desc));
      card.onclick = () => pickCharacter(c, d.skills);
      box.append(card);
    }
    stage("#bg-pick");
  }
  $("#bg-back").onclick = () => stage(S.slots.every((s) => s.empty) ? "#start-buttons" : "#slot-pick");

  // 出身之後：固定技能（最多兩項）＋自由填寫的天賦＋（選填）世界種子
  function pickCharacter(bg, skills) {
    const chosen = new Set();
    const box = $("#skill-chips");
    box.replaceChildren();
    for (const s of skills) {
      const chip = el("button", "chip");
      chip.append(el("span", null, s.name), el("small", null, s.desc));
      chip.onclick = () => {
        if (chosen.has(s.key)) chosen.delete(s.key);
        else if (chosen.size < (s.max || 2)) chosen.add(s.key);
        else return toast(`最多選${s.max || 2}項`);
        chip.classList.toggle("on", chosen.has(s.key));
      };
      box.append(chip);
    }
    stage("#char-pick");
    $("#char-back").onclick = () => stage("#bg-pick");
    $("#char-go").onclick = async () => {
      const seed = $("#seed").value.trim();
      if (seed && !/^[0-9０-９]{1,10}$/.test(seed)) return toast("世界種子要是一個正整數");
      $("#char-go").disabled = true;
      try {
        enter(await api("/api/new", { background: bg.key, skills: [...chosen], talent: $("#talent").value.trim(),
          seed: seed || null, slot: S.newSlot, overwrite: S.overwrite }));
      } catch (e) {
        if (e.status === 409) {   // 槽位在這段時間裡有了旅程：回去讓玩家確認
          toast(e.message);
          await boot();
          $("#btn-new").onclick();
        } else toast(e.message);
      }
      $("#char-go").disabled = false;
    };
  }

  function enter(resp) {
    // 從開始畫面進來（可能換了一個槽位）：清掉上一段旅程的畫面
    $("#story").replaceChildren();
    S.knownJournal = new Set();
    S.firstRender = true;
    $("#start").hidden = true;
    $("#game").hidden = false;
    render(resp);
  }

  // ---------------- in-game menu ----------------
  function renderMenu() {
    const g = S.game || {};
    $("#menu-slot").textContent = g.slot ? `存檔 ${g.slot}（自動存檔）` : "";
    $("#menu-seed").textContent = g.seed != null ? String(g.seed) : "";
  }
  // ---------------- 地圖（第 6 支）：只有角色認得的街與地方；點地方、挑路線、自動走 ----------------
  let inkmap = null, mapData = null, routeLayer = null;
  async function openMap(focusKey, focusPlace) {
    clearTimeout(S.walkTimer);
    $("#mapbox").hidden = false;
    try {
      const r = await api("/api/mymap");
      mapData = r.map;
      if (!mapData) { $("#mapbox").hidden = true; return toast("這個存檔的鎮還沒有地圖"); }
      inkmap = inkmap || window.InkMap($("#mymap"));
      inkmap.draw(mapData);
      inkmap.onTap((t) => {
        const g = t.closest && t.closest("[data-place]");
        if (g) return pickPlace(g.dataset.place);
        const pin = t.closest && t.closest("[data-pin]");
        if (pin) showPin(pin.dataset.pin);
      });
      const top = inkmap.layer("me");
      routeLayer = inkmap.layer("route");
      for (const [pid, p] of Object.entries(mapData.places)) {
        const reach = mapData.targets.some((t) => t.place === pid);
        const g = inkmap.el("g", reach ? { class: "pick", "data-place": pid } : {}, top);
        inkmap.el("title", {}, g).textContent = p.name;
        inkmap.el("circle", { cx: inkmap.cx(p.xy[0]), cy: inkmap.cy(p.xy[1]), r: reach ? 9 : 6, fill: "#a33a2a",
                              "fill-opacity": reach ? 0.25 : 0.12, stroke: "#a33a2a", "stroke-width": 1.2 }, g);
      }
      const here = mapData.places[mapData.here];
      if (here) {
        const X = inkmap.cx(here.xy[0]), Y = inkmap.cy(here.xy[1]);
        inkmap.el("circle", { cx: X, cy: Y, r: 6, fill: "#a33a2a" }, top);
        const t = inkmap.el("text", { x: X, y: Y - 10, "text-anchor": "middle", "font-size": 13, fill: "#a33a2a", class: "halo", "font-weight": 700 }, top);
        t.textContent = "你";
      }
      drawPins(focusKey);     // 墨點蓋在地方上面：點墨點先說是什麼事，再給「往那裡去」
      const list = $("#mm-list");
      list.replaceChildren();
      for (const t of mapData.targets) {
        const b = el("button", null, t.name);
        b.dataset.place = t.place;
        b.onclick = () => pickPlace(t.place);
        list.append(b);
      }
      $("#mm-plans").replaceChildren(el("p", "pick-note", mapData.targets.length ? "要往哪裡去？" : "這會兒走不了（先處理眼前的事）。"));
      drawNeeds();
      if (focusKey) showPin(focusKey, focusPlace);
    } catch (e) { toast(e.message); }
  }
  // 傳聞圖釘（第 8 支）：一團模糊的墨點，越舊越淡；只聽說過、沒去過的地方墨點大、位置也只是大概
  function drawPins(focusKey) {
    const svg = $("#mymap");
    if (!svg.querySelector("#pinblur")) {
      const d = svg.querySelector("defs") || inkmap.el("defs", {}, svg);
      const f = inkmap.el("filter", { id: "pinblur", x: "-50%", y: "-50%", width: "200%", height: "200%" }, d);
      inkmap.el("feGaussianBlur", { stdDeviation: 3 }, f);
    }
    const layer = inkmap.layer("pins");
    for (const p of mapData.pins || []) {
      const X = inkmap.cx(p.xy[0]), Y = inkmap.cy(p.xy[1]);
      const g = inkmap.el("g", { class: "pin" + (p.alarm ? " alarm" : "") + (p.key === focusKey ? " focus" : ""), "data-pin": p.key }, layer);
      inkmap.el("title", {}, g).textContent = `${dayLabel(p.day)}　${p.text}${p.known ? "" : "（只聽說在" + p.name + "一帶）"}`;
      inkmap.el("circle", { cx: X, cy: Y, r: p.blur * 10, fill: p.alarm ? "#7a2a1f" : "#2b2622",
                            "fill-opacity": (p.known ? 0.32 : 0.18) * p.ink, filter: "url(#pinblur)" }, g);
      inkmap.el("circle", { cx: X, cy: Y, r: 2.4, fill: p.alarm ? "#7a2a1f" : "#2b2622", "fill-opacity": 0.8 * p.ink }, g);
    }
  }
  function showPin(key, place) {
    let p = (mapData.pins || []).find((x) => x.key === key);
    if (!p) {   // 太舊、已經有下文、自己的事或平常的小事，圖上不插釘：只說在哪
      const pl = place && mapData.places[place];
      if (!place) return;
      p = { key, place, name: pl ? pl.name : place, known: !!pl, day: 0, text: "這件事圖上沒插釘（太久以前、已經有下文，或只是平常的事）" };
    }
    document.querySelectorAll("#mymap .pin").forEach((g) => g.classList.toggle("focus", g.dataset.pin === key));
    const box = $("#mm-plans");
    box.replaceChildren(el("h4", null, p.known ? p.name : `${p.name}一帶（只是聽說）`),
                        el("p", "pin-text", p.day ? `${dayLabel(p.day)}　${p.text}` : p.text));
    for (const c of (mapData.crowd || {})[p.place] || []) box.append(el("p", "via", c));
    if (mapData.targets.some((t) => t.place === p.place)) {
      const b = el("button", null, `往${p.name}去`);
      b.onclick = () => pickPlace(p.place);
      box.append(b);
    }
  }
  // 自己的處境：欠誰的錢、誰欠你、藥鋪
  function drawNeeds() {
    const side = $("#mm-needs");
    side.replaceChildren();
    const needs = mapData.needs || [];
    if (needs.length) side.append(el("h4", null, "自己的事"));
    const layer = inkmap.layer("needs");
    for (const n of needs) {
      const b = el("button", "mm-need n-" + n.kind, `${n.name}：${n.text}`);
      b.onclick = () => (mapData.targets.some((t) => t.place === n.place) ? pickPlace(n.place) : null);
      side.append(b);
      const X = inkmap.cx(n.xy[0]), Y = inkmap.cy(n.xy[1]);
      const g = inkmap.el("g", { class: "need" }, layer);
      inkmap.el("title", {}, g).textContent = `${n.name}：${n.text}`;
      inkmap.el("rect", { x: X + 5, y: Y - 15, width: 9, height: 9, fill: "#a33a2a", "fill-opacity": 0.85, rx: 1.5 }, g);
    }
  }
  function drawRoute(pl) {
    routeLayer.replaceChildren();
    if (!pl) return;
    const pts = pl.path.map(([x, y]) => `${inkmap.cx(x)},${inkmap.cy(y)}`).join(" ");
    inkmap.el("polyline", { points: pts, fill: "none", stroke: "#a33a2a", "stroke-width": 3.2, "stroke-opacity": 0.75,
                            "stroke-dasharray": "7 5", "stroke-linecap": "round", "stroke-linejoin": "round" }, routeLayer);
  }
  function pickPlace(pid) {
    const t = mapData.targets.find((x) => x.place === pid);
    if (!t) return;
    document.querySelectorAll("#mm-list button").forEach((b) => b.classList.toggle("on", b.dataset.place === pid));
    const box = $("#mm-plans");
    box.replaceChildren(el("h4", null, `往${t.name}`));
    t.plans.forEach((pl, i) => {
      const card = el("div", "mm-plan" + (i === 0 ? " on" : ""));
      card.append(el("b", null, `${pl.name}　約${pl.time || "片刻"}`),
                  el("p", "via", pl.via.length ? `經過${pl.via.join("、")}` : "直接過去"));
      if (pl.gates) card.append(el("p", "via", `夜裡坊門關著，路上要過${pl.gates}道門`));
      if ((pl.busy_skipped || []).length) card.append(el("p", "via", `繞開你記得這時候人很多的${pl.busy_skipped.join("、")}`));
      const go = el("button", null, "走過去");
      go.onclick = () => { $("#mapbox").hidden = true; act(`${t.id}:${pl.kind}`); };
      card.append(go);
      card.onmouseenter = () => { box.querySelectorAll(".mm-plan").forEach((c) => c.classList.toggle("on", c === card)); drawRoute(pl); };
      card.onclick = card.onmouseenter;
      box.append(card);
    });
    drawRoute(t.plans[0]);
    const crowd = (mapData.crowd || {})[pid];
    if (crowd && crowd.length) {
      box.append(el("h5", null, "你來過時看到的"));
      for (const c of crowd) box.append(el("p", "pin-text", c));
    }
    const heard = (mapData.pins || []).filter((p) => p.place === pid && p.known);
    if (heard.length) {
      box.append(el("h5", null, "聽說這裡出過的事"));
      for (const p of heard) box.append(el("p", "pin-text", `${dayLabel(p.day)}　${p.text}`));
    }
  }
  $("#map-btn").onclick = () => openMap();
  $("#mm-close").onclick = () => { $("#mapbox").hidden = true; };
  $("#mm-in").onclick = () => inkmap && inkmap.zoomAt(1.4);
  $("#mm-out").onclick = () => inkmap && inkmap.zoomAt(1 / 1.4);
  $("#mm-fit").onclick = () => inkmap && inkmap.fit();

  $("#menu-btn").onclick = () => { renderMenu(); $("#menu").hidden = !$("#menu").hidden; };
  $("#menu-close").onclick = () => { $("#menu").hidden = true; };
  $("#menu-copy").onclick = async () => {
    try { await navigator.clipboard.writeText($("#menu-seed").textContent); toast("已複製世界種子"); }
    catch (e) { toast("沒辦法自動複製，請手動選取"); }
  };
  $("#menu-home").onclick = () => {
    $("#menu").hidden = true;
    $("#side").classList.remove("open");
    $("#game").hidden = true;
    $("#start").hidden = false;
    boot();
  };

  // ---------------- turn rendering ----------------
  const TAGS = { witness: "眼前", overheard: "耳聞", news: "街談", approach: "", talent: "天賦" };

  function beatEl(b) {
    const p = el("p", `beat k-${b.kind}`);
    if (b.kind === "arrive" && b.text.startsWith("你來到")) {
      // 粗體只包住地名那句、不含句號：粗體以標點結尾又緊接中文時，複製成 Markdown 會被迫把下一個字
      // 轉成 &#x....; 實體（CommonMark 的強調規則），所以句號留在粗體外面
      const i = b.text.indexOf("。");
      const place = el("span", "place", b.text.slice(0, i));
      p.append(place, document.createTextNode(b.text.slice(i)));
      return p;
    }
    if (TAGS[b.kind]) p.append(el("span", "tag", TAGS[b.kind]));
    p.append(document.createTextNode(b.text));
    return p;
  }

  function reveal(nodes) {
    nodes.forEach((n, i) => setTimeout(() => { n.classList.add("in"); scrollStory(); }, 90 * i + 20));
  }
  function scrollStory() {
    const s = $("#story");
    s.scrollTop = s.scrollHeight;
  }

  function renderTurn(beats, job, rewriteKinds) {
    if (!beats || !beats.length) return;
    const story = $("#story");
    const turn = el("div", "turn");
    story.append(turn);
    const rewrite = new Set(rewriteKinds || []);
    const nodes = [];
    let holder = null;
    const originals = [];
    for (const b of beats) {
      if (job && rewrite.has(b.kind)) {
        originals.push(b);
        if (!holder) {
          holder = el("div", "holder");
          const t = el("p", "beat thinking");
          t.append(document.createTextNode("說書人清了清嗓子"), el("span", "dots"));
          holder.append(t);
          turn.append(holder);
          nodes.push(t);
        }
        continue;
      }
      const n = beatEl(b);
      turn.append(n);
      nodes.push(n);
    }
    reveal(nodes);
    if (holder) pollNarration(job, holder, originals);
    // keep the log from growing forever
    while (story.children.length > 60) story.firstChild.remove();
  }

  async function pollNarration(job, holder, originals) {
    const started = Date.now();
    const fill = (items) => {
      holder.replaceChildren(...items);
      reveal(items);
    };
    const fallback = () => fill(originals.map(beatEl));
    while (Date.now() - started < 75000) {
      await new Promise((r) => setTimeout(r, 600));
      let d;
      try { d = await api(`/api/narration?id=${encodeURIComponent(job)}`); } catch (e) { break; }
      if (d.status === "done") {
        if (d.source === "llm") {
          fill(d.text.split(/\n+/).filter(Boolean).map((t) => el("p", "beat k-narration", t)));
        } else fallback();
        return;
      }
      if (d.status === "unknown") break;
    }
    fallback();
  }

  // ---------------- actions ----------------
  const ORDER = ["clarify", "pending", "talk", "role", "ask", "tell", "money", "promise", "accuse", "people", "here", "trace", "seek", "move", "self"];
  const TITLES = { clarify: "你是想……？", pending: "此刻，你要怎麼做？", talk: "交談", ask: "打聽某人", tell: "說出你知道的事", money: "錢與東西", promise: "答應對方",
    role: "其他", accuse: "向捕頭指認", people: "這裡的人", here: "此地", trace: "追查", seek: "打聽某人剛才是不是打這兒經過", move: "前往", self: "自己" };
  const COLLAPSED = new Set(["ask", "tell", "accuse", "money", "promise", "trace", "seek"]);   // rpg/dialogue.py 的 SUBMENU_GROUPS
  const ROLE_COLLAPSE = 3;   // 「其他」群組有這麼多個以上也收起來（rpg/dialogue.py 的 ROLE_COLLAPSE）
  const FIRST_LAYER_MAX = 10;   // 攤開會讓首層超過這麼多個，「其他」也收起來（rpg/dialogue.py 的 collapsed_groups）

  function renderActions(v) {
    const box = $("#actions");
    box.replaceChildren();
    if (v.conversation) {
      const c = el("div", "convo");
      c.append(el("span", "who", `與${v.conversation.name}交談`), el("span", "att", `${v.conversation.look}；${v.conversation.attitude}`));
      box.append(c);
    }
    if (!v.pending) {
      // 自由行動：玩家可以提出任何想法；世界決定實際會發生什麼
      const row = el("form", "do-row");
      const inp = el("input");
      inp.placeholder = "你想做什麼？（自由描述，例如：我想仔細看看他哪裡不舒服）";
      inp.maxLength = 200;
      const go = el("button", null, "做");
      go.type = "submit";
      row.append(inp, go);
      row.onsubmit = (e) => { e.preventDefault(); const t = inp.value.trim(); if (t) act("do", t); };
      box.append(row);
    }
    const groups = {};
    for (const a of v.actions) (groups[a.group] = groups[a.group] || []).push(a);
    const present = Object.fromEntries((v.present || []).map((p) => [p.key, p]));
    const keyed = [];   // [按鈕, 動作 id, 是否在收合的群組裡]
    const roleN = (groups.role || []).length;
    let shown = 0;
    for (const g of Object.keys(groups)) shown += COLLAPSED.has(g) ? 1 : groups[g].length;
    const foldRole = roleN >= ROLE_COLLAPSE || (roleN > 1 && shown > FIRST_LAYER_MAX);
    for (const g of ORDER) {
      const list = groups[g];
      if (!list) continue;
      let wrap, btns = el("div", "btns");
      const fold = COLLAPSED.has(g) || (g === "role" && foldRole);
      if (fold) {
        wrap = el("details", `group g-${g}`);
        wrap.append(el("summary", null, `${TITLES[g]}（${list.length}）`));
      } else {
        wrap = el("div", `group g-${g}`);
        wrap.append(el("div", "group-title", TITLES[g] || g));
      }
      for (const a of list) {
        const b = el("button", "act");
        if (a.hint === "risky") b.classList.add("risky");
        if (a.hint === "closed") b.classList.add("closed");
        if (g === "pending") b.classList.add("pend");
        if (a.hint === "info") b.disabled = true;
        if (g === "people") {
          const key = a.id.split(":")[1];
          const p = present[key];
          b.classList.add("person-btn");
          b.append(el("span", null, a.label));
          if (p) { b.append(el("small", null, p.look)); b.title = p.appearance || ""; }
        } else {
          b.append(document.createTextNode(a.label));
        }
        if (a.time) b.append(el("small", "cost", a.time));   // 這件事要花多久
        if (!b.disabled) keyed.push([b, a.id, fold]);
        b.onclick = () => act(a.id);
        btns.append(b);
      }
      wrap.append(btns);
      box.append(wrap);
      if (g === "talk" && v.conversation) {
        const row = el("form", "say-row");
        const inp = el("input");
        inp.placeholder = `對${v.conversation.name}說……`;
        inp.maxLength = 80;
        const send = el("button", null, "說");
        send.type = "submit";
        row.append(inp, send);
        row.onsubmit = (e) => { e.preventDefault(); const t = inp.value.trim(); if (t) act("say", t); };
        box.insertBefore(row, wrap.nextSibling);
      }
    }
    // 快捷鍵先給攤開的群組（照畫面上的順序），剩下的才給收合起來的群組
    S.keys = {};
    let k = 0;
    for (const pass of [false, true]) {
      for (const [b, id, collapsed] of keyed) {
        if (collapsed !== pass || k >= KEYS.length) continue;
        const key = KEYS[k++];
        b.prepend(el("span", "k", key));
        b.dataset.key = key;
        S.keys[key] = id;
      }
    }
  }

  async function act(id, text) {
    if (S.busy) return;
    clearTimeout(S.walkTimer);
    S.busy = true;
    document.querySelectorAll("#actions button").forEach((b) => (b.disabled = true));
    try {
      const resp = await api("/api/act", text ? { id, text } : { id });
      render(resp);
    } catch (e) {
      toast(e.message);
      document.querySelectorAll("#actions button").forEach((b) => (b.disabled = false));
    } finally {
      S.busy = false;
    }
  }

  document.addEventListener("keydown", (e) => {
    const typing = e.target.tagName === "INPUT" || e.target.tagName === "TEXTAREA";
    if (typing && e.key === "Escape") { e.target.blur(); return; }
    if (typing || e.metaKey || e.ctrlKey || e.altKey || $("#game").hidden) return;
    if (e.key === "Escape") { $("#menu").hidden = true; $("#mapbox").hidden = true; return; }
    if (e.key === "/") {   // 直接跳到自由行動的輸入框
      const inp = $(".do-row input");
      if (inp) { e.preventDefault(); inp.focus(); }
      return;
    }
    const id = S.keys[e.key.toLowerCase()];
    if (id && !e.shiftKey) {
      e.preventDefault();
      act(id);
    }
  });

  // ---------------- side panel ----------------
  function showTab(tab) {
    S.tab = tab;
    document.querySelectorAll("#tabs button").forEach((x) => x.classList.toggle("on", x.dataset.tab === tab));
    document.querySelectorAll(".tab-body").forEach((x) => (x.hidden = x.id !== `tab-${S.tab}`));
  }
  document.querySelectorAll("#tabs button").forEach((b) => {
    b.onclick = () => showTab(b.dataset.tab);
  });
  $("#drawer-btn").onclick = () => $("#side").classList.toggle("open");
  $("#story").addEventListener("click", () => $("#side").classList.remove("open"));

  function renderSide(v) {
    // 此地
    const here = $("#tab-here");
    here.replaceChildren(el("h2", null, v.location.name), el("p", "desc", v.location.desc));
    here.append(el("h3", null, "這裡的人"));
    if (v.present.length) {
      const ul = el("ul", "plist");
      for (const p of v.present) {
        const li = el("li");
        li.append(el("div", "nm", p.label), el("div", "sub", p.look));
        li.title = p.appearance || "";
        ul.append(li);
      }
      here.append(ul);
    } else here.append(el("p", "empty", "四下無人。"));
    here.append(el("h3", null, "從這裡可以去"), el("p", "desc", v.location.exits.join("、")));

    // 見聞錄
    renderJournal();

    // 處境
    renderSituation();

    // 人物
    const pb = $("#tab-people");
    pb.replaceChildren();
    if (v.standing) pb.append(el("p", "standing", `鎮上的人看你：${v.standing.stage}` + (v.standing.since ? `（第${v.standing.since}日起）` : "")));
    if (!v.people.length) pb.append(el("p", "empty", "你還沒跟誰說過話。"));
    const ul = el("ul", "plist");
    for (const p of v.people) {
      const li = el("li");
      const nm = el("div", "nm", `${p.name}　`);
      nm.append(el("span", "sub", p.role));
      if (p.level) nm.append(el("span", "lv", p.level));
      if (p.status) nm.append(el("span", "st", p.status));
      li.append(nm, el("div", "sub", `${p.familiarity}，${p.attitude}` + (p.last_seen ? `；上次見到是第${p.last_seen.day}日，在${p.last_seen.place}` : "")));
      if (p.level_change) li.append(el("div", "sub trend", p.level_change));
      if (p.brushed) li.append(el("div", "sub trend", p.brushed));
      if (p.change) li.append(el("div", "sub trend", p.change));
      ul.append(li);
    }
    pb.append(ul);

    // 足跡
    const db = $("#tab-deeds");
    db.replaceChildren();
    if (!v.deeds.length) db.append(el("p", "empty", "你在這個鎮上還沒留下什麼痕跡。"));
    for (const d of v.deeds) {
      const row = el("div", "jentry");
      if (typeof d === "string") row.textContent = d;
      else row.append(el("div", "meta", dayLabel(d.day)), el("div", "jtext", d.text));
      db.append(row);
    }

    // 行囊
    const kb = $("#tab-pack");
    const pl = v.player;
    kb.replaceChildren(el("h2", null, pl.background));
    const stat = (a, b) => { const r = el("div", "stat"); r.append(el("span", null, a), el("span", null, b)); kb.append(r); };
    stat("銀錢", `${pl.money} 文`);
    stat("身子", pl.health_word);
    stat("身手", pl.prowess_word);
    stat("藥", pl.medicine ? `${pl.medicine} 帖` : "沒有");
    if (pl.herbs) stat("藥草", `${pl.herbs} 把`);
    if (pl.herb_tools) stat("家什", "藥鋤、藥簍");
    const me = v.self || {};
    kb.append(el("h3", null, "本事"));
    kb.append(el("p", me.skills && me.skills.length ? "desc" : "empty", (me.skills || []).join("、") || "沒有特別學過什麼。"));
    if (me.talent) { kb.append(el("h3", null, "你相信的自己")); kb.append(el("p", "desc", me.talent)); }
    if (me.talent_background && me.talent_background.length)
      kb.append(el("p", "desc", `「${me.talent_background.join("」「")}」只是你的來歷，不會在這裡帶來特別的本事。`));
    kb.append(el("h3", null, "你對身邊事物的理解"));
    if (!(me.observations || []).length) kb.append(el("p", "empty", "還沒有特別留意到什麼。"));
    for (const o of me.observations || []) {
      const d = el("div", "obs", o.label);
      const sub = [o.where, o.before.length ? `原本以為是：${o.before.join("、")}` : "", o.hypothesis ? `你的推測：${o.hypothesis}` : ""]
        .filter(Boolean).join("；");
      if (sub) d.append(el("div", "sub", sub));
      kb.append(d);
    }
    if ((me.notes || []).length) {
      kb.append(el("h3", null, "你的推測"));
      for (const n of me.notes) kb.append(el("div", "obs", n));
    }
    kb.append(el("h3", null, "你欠的"));
    if (!pl.debts.length) kb.append(el("p", "empty", "一身輕。"));
    for (const d of pl.debts) stat(d.to, `${d.amount} 文，第${d.due_day}日前`);
    kb.append(el("h3", null, "欠你的"));
    if (!pl.owed.length) kb.append(el("p", "empty", "沒有。"));
    for (const d of pl.owed) stat(d.by, `${d.amount} 文，第${d.due_day}日前`);
    kb.append(el("h3", null, "你答應過的事"));
    if (!(pl.promises || []).length) kb.append(el("p", "empty", "沒有。"));
    for (const pr of pl.promises || []) {
      const d = el("div", "obs", `答應${pr.to}：${pr.what}（第${pr.due_day}日為限）`);
      if (pr.present) d.append(el("div", "sub", `當時在旁邊的：${pr.present}`));
      kb.append(d);
    }
  }

  // ---------------- 處境 ----------------
  // 手上還能追的事：只照玩家聽到的歸類，有沒有下文也只照玩家聽到的（伺服器 view.situation）。
  function renderSituation() {
    const sb = $("#tab-situation");
    const st = (S.view && S.view.situation) || { open: [], settled: [] };
    sb.replaceChildren(el("h3", null, "手上還能追的事"));
    if (!st.open.length) sb.append(el("p", "empty", "眼下沒聽說哪件事還懸著。"));
    const item = (t) => {
      const d = el("div", "sitem" + (t.own ? " own" : ""));
      const head = el("div", "nm", t.own ? `${t.label}　` : t.label);
      if (t.own) head.append(el("span", "lv", "你自己的事"));
      d.append(head);
      d.append(el("div", "sub", `${t.state}；最近一次聽到是${dayLabel(t.heard)}` + (t.count > 1 ? `，見聞錄裡有 ${t.count} 條` : "")));
      d.append(el("div", "jtext", t.latest));
      const b = el("button", "jt", "看這件事的見聞");
      b.onclick = () => { S.jtrouble = t.id; S.jchip = "trouble"; S.jq = ""; S.jshow = 30; renderJournal(); showTab("journal"); };
      d.append(b);
      return d;
    };
    for (const t of st.open) sb.append(item(t));
    if (st.settled.length) {
      sb.append(el("h3", null, "聽說有了下文的"));
      for (const t of st.settled) sb.append(item(t));
    }
  }

  // ---------------- 見聞錄 ----------------
  // 搜尋、篩選、釘選、玩家自己的記號（我信／我不信）。記號只是玩家的看法，存在玩家腦中；畫面上不會顯示真假。
  const MARKS = { believe: "我信", doubt: "我不信" };
  const VERDICTS = { confirmed: "已證實", overturned: "已推翻" };
  const JCHIPS = [["all", "全部"], ["trouble", "按事情"], ["pin", "釘選"], ["believe", "我信"], ["doubt", "我不信"], ["versions", "不同說法"], ["settled", "有下文"]];
  const dayLabel = (d) => (d >= 1 ? `第${d}日` : "你來之前");

  function journalMatches(j, q) {
    if (!q) return true;
    const hay = [j.text, j.source, dayLabel(j.day), ...j.people, j.mark ? MARKS[j.mark] : "", j.pin ? "釘選" : "", j.doubt ? "遲疑" : "",
      j.verdict ? VERDICTS[j.verdict] : "", j.verdict_note || "", j.unclear || ""].join(" ");
    return q.split(/\s+/).every((t) => hay.includes(t));
  }

  function renderJournal() {
    const jb = $("#tab-journal");
    const all = (S.view && S.view.journal) || [];
    const active = document.activeElement;
    const hadFocus = active && active.classList && active.classList.contains("jfilter");
    const caret = hadFocus ? active.selectionStart : null;
    jb.replaceChildren();
    const f = el("input", "jfilter");
    f.type = "search";
    f.placeholder = "找人名、地方、日子或關鍵字……";
    f.value = S.jq;
    f.oninput = () => { S.jq = f.value; S.jshow = 30; drawList(); };
    const chips = el("div", "jchips");
    for (const [key, label] of JCHIPS) {
      const c = el("button", "jchip" + (S.jchip === key ? " on" : ""), label);
      c.dataset.chip = key;
      c.onclick = () => { S.jchip = key; S.jtrouble = null; S.jshow = 30; renderJournal(); };
      chips.append(c);
    }
    const list = el("div", "jlist");
    jb.append(f, chips, list);
    if (hadFocus) { f.focus(); f.setSelectionRange(caret, caret); }

    function entryEl(j, inGroup) {
      const d = el("div", "jentry" + (!S.firstRender && !S.knownJournal.has(j.key) ? " new" : "") + (j.pin ? " pinned" : ""));
      d.dataset.key = j.key;
      const meta = el("div", "meta", `${dayLabel(j.day)} · ${j.source}${j.doubt ? " · 說的人語氣有些遲疑" : ""}`);
      if (j.mark) meta.append(el("span", `jmark m-${j.mark}`, `你：${MARKS[j.mark]}`));
      // 已證實／已推翻：只在玩家自己得知下文之後才有（伺服器依玩家知道的事判定）
      if (j.verdict) meta.append(el("span", `jverdict v-${j.verdict}`, VERDICTS[j.verdict]));
      const tools = el("span", "jtools");
      const pin = el("button", "jt jpin" + (j.pin ? " on" : ""), j.pin ? "取消釘選" : "釘選");
      pin.onclick = () => markJournal(j.key, { pin: !j.pin });
      tools.append(pin);
      for (const m of ["believe", "doubt"]) {
        const b = el("button", `jt j-${m}` + (j.mark === m ? " on" : ""), MARKS[m]);
        b.onclick = () => markJournal(j.key, { mark: j.mark === m ? null : m });
        tools.append(b);
      }
      meta.append(tools);
      d.append(meta, el("div", "jtext", j.text));
      if (j.unclear) d.append(el("div", "jnote jwho", j.unclear));
      if (j.verdict_note) d.append(el("div", "jnote", j.verdict_note));
      if (j.source_record) d.append(el("div", "jnote jsrc", j.source_record));
      // 這件事提到的地方：點了打開地圖、找到這件事的釘（第 8 支）
      if (j.places && j.places.length && S.view && S.view.has_map) {
        const where = el("div", "jnote jplaces", "地方：");
        for (const pl of j.places) {
          const b = el("button", "jt jplace", pl.name);
          b.onclick = () => openMap(j.group || j.key, pl.id);   // 同一件事的幾種說法共用一根釘（釘的 key＝這一組的 group）
          where.append(b);
        }
        d.append(where);
      }
      if (inGroup) d.classList.add("in-group");
      return d;
    }

    // 聽起來像同一件事的幾條，排在一起（位置跟著最新的那條）
    function appendWithGroups(target, items) {
      const done = new Set();
      for (const j of items) {
        if (done.has(j.key)) continue;
        if (!j.group) { target.append(entryEl(j, false)); done.add(j.key); continue; }
        const mates = items.filter((x) => x.group === j.group);
        if (mates.length < 2) { target.append(entryEl(j, false)); done.add(j.key); continue; }
        const box = el("div", "jgroup");
        box.append(el("div", "jgroup-title", `聽起來像同一件事，有 ${mates.length} 種說法`));
        for (const m of mates) { box.append(entryEl(m, true)); done.add(m.key); }
        target.append(box);
      }
    }

    function drawList() {
      list.replaceChildren();
      const q = S.jq.trim();
      let items = all.filter((j) => journalMatches(j, q));
      if (S.jchip === "pin") items = items.filter((j) => j.pin);
      else if (S.jchip === "believe" || S.jchip === "doubt") items = items.filter((j) => j.mark === S.jchip);
      else if (S.jchip === "settled") items = items.filter((j) => j.verdict);
      else if (S.jchip === "versions") items = items.filter((j) => (j.versions || 1) > 1);
      else if (S.jchip === "trouble") {
        // 按事情看：同一件事的見聞收在一起（只照玩家聽到的歸）；從處境頁點進來的只看那一件
        const labels = (S.view && S.view.situation && S.view.situation.labels) || {};
        if (S.jtrouble) items = items.filter((j) => (j.troubles || []).includes(S.jtrouble));
        if (!items.length) { list.append(el("p", "empty", "沒有符合的見聞。")); return; }
        const order = [];
        const by = {};
        for (const j of items) {
          const ts = (j.troubles || []).filter((t) => !S.jtrouble || t === S.jtrouble);
          for (const t of (ts.length ? ts : [""])) {
            if (!by[t]) { by[t] = []; order.push(t); }
            by[t].push(j);
          }
        }
        order.sort((a, b) => (a === "") - (b === ""));     // 認不出是哪一件的放最後
        for (const t of order) {
          const sec = el("div", "jsec");
          sec.append(el("h3", null, t ? (labels[t] || "同一件事") : "其他見聞"));
          appendWithGroups(sec, by[t]);
          list.append(sec);
        }
        if (S.jtrouble) {
          const all2 = el("button", "jmore", "看全部的事");
          all2.onclick = () => { S.jtrouble = null; drawList(); };
          list.append(all2);
        }
        return;
      }
      if (!items.length) {
        list.append(el("p", "empty", all.length ? "沒有符合的見聞。" : "你剛到鎮上，還什麼都不知道。"));
        return;
      }
      // 釘選的放最上面
      const pinned = S.jchip === "all" ? items.filter((j) => j.pin) : [];
      const rest = S.jchip === "all" ? items.filter((j) => !j.pin) : items;
      if (pinned.length) {
        const sec = el("div", "jsec jpinned");
        sec.append(el("h3", null, "釘選"));
        for (const j of pinned) sec.append(entryEl(j, false));
        list.append(sec);
        if (rest.length) list.append(el("h3", null, "其餘見聞"));
      }
      const shown = rest.slice(0, S.jshow);
      // 同一組的不要被分頁切開
      const groupsShown = new Set(shown.map((j) => j.group).filter(Boolean));
      const extra = rest.slice(S.jshow).filter((j) => groupsShown.has(j.group));
      appendWithGroups(list, shown.concat(extra));
      const left = rest.length - shown.length - extra.length;
      if (left > 0) {
        const more = el("button", "jmore", `再往前翻（還有 ${left} 條）`);
        more.onclick = () => { S.jshow += 30; drawList(); };
        list.append(more);
      }
    }
    drawList();
  }

  async function markJournal(key, change) {
    try {
      const r = await api("/api/journal", { key, ...change });
      S.view.journal = r.journal;
      renderJournal();
    } catch (e) { toast(e.message); }
  }

  function renderTop(v) {
    $("#clock").textContent = `第${v.day}日 · ${v.period}${v.period_progress ? `（${v.period_progress}）` : ""} · ${v.weather}`;
    $("#where").textContent = v.location.name + (v.player.jailed ? "（拘房）" : "");
    const me = $("#me");
    me.replaceChildren();
    const b = (t) => el("b", null, t);
    me.append(b(`${v.player.money}`), document.createTextNode(" 文　"), b(v.player.health_word));
  }

  function render(resp) {
    const v = resp.view;
    S.view = v;
    if (resp.game) { S.game = resp.game; renderMenu(); }
    renderTop(v);
    renderTurn(v.beats, resp.narration, resp.rewrite_kinds);
    renderActions(v);
    renderSide(v);
    $("#map-btn").hidden = !v.has_map;
    // 自動走：這一段沒停下來，就自己接著走下一段（按「就停在這裡」或做別的事就停）
    clearTimeout(S.walkTimer);
    if (v.walk && v.walk.auto && v.actions.some((a) => a.id === "walk_on")) {
      const note = el("p", "walk-note", `正往${v.walk.dest}走，下一段到${v.walk.next}……（按「就停在這裡」可以停下）`);
      $("#actions").prepend(note);
      S.walkTimer = setTimeout(() => act("walk_on"), 900);
    }
    v.journal.forEach((j) => S.knownJournal.add(j.key));
    S.firstRender = false;
  }

  boot();
})();
