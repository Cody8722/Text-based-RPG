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
    jq: "", jchip: "all", jshow: 30, keys: {} };
  // 動作的快捷鍵：1–9、0，再來是英文字母——對話選項常常超過九個
  const KEYS = "1234567890abcdefghijklmnopqrstuvwxyz".split("");

  async function api(path, body) {
    const opt = body === undefined ? {} : { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) };
    const r = await fetch(path, opt);
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || `HTTP ${r.status}`);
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
  async function boot() {
    try {
      const st = await api("/api/status");
      S.llm = st.llm;
      $("#btn-continue").hidden = !st.has_save;
      $("#start-note").textContent = st.llm ? "說書人已就座。" : "說書人今天沒來，故事由鎮上的老規矩來講。";
    } catch (e) {
      $("#start-note").textContent = "連不上遊戲伺服器。";
    }
  }
  $("#btn-new").onclick = async () => {
    const d = await api("/api/backgrounds");
    const box = $("#bg-cards");
    box.replaceChildren();
    for (const c of d.choices) {
      const card = el("button", "bg-card");
      card.append(el("h3", null, c.name), el("p", null, c.desc));
      card.onclick = () => pickCharacter(c, d.skills);
      box.append(card);
    }
    $("#start-buttons").hidden = true;
    $("#bg-pick").hidden = false;
  };
  $("#bg-back").onclick = () => { $("#start-buttons").hidden = false; $("#bg-pick").hidden = true; };

  // 出身之後：固定技能（最多兩項）＋自由填寫的天賦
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
    $("#bg-pick").hidden = true;
    $("#char-pick").hidden = false;
    $("#char-back").onclick = () => { $("#char-pick").hidden = true; $("#bg-pick").hidden = false; };
    $("#char-go").onclick = async () => {
      $("#char-go").disabled = true;
      try {
        enter(await api("/api/new", { background: bg.key, skills: [...chosen], talent: $("#talent").value.trim() }));
      } catch (e) { toast(e.message); }
      $("#char-go").disabled = false;
    };
  }
  $("#btn-continue").onclick = async () => {
    try { enter(await api("/api/continue", {})); } catch (e) { toast(e.message); }
  };

  function enter(resp) {
    $("#start").hidden = true;
    $("#game").hidden = false;
    render(resp);
  }

  // ---------------- turn rendering ----------------
  const TAGS = { witness: "眼前", overheard: "耳聞", news: "街談", approach: "" };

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
  const ORDER = ["clarify", "pending", "talk", "role", "ask", "tell", "money", "accuse", "people", "here", "move", "self"];
  const TITLES = { clarify: "你是想……？", pending: "此刻，你要怎麼做？", talk: "交談", ask: "打聽某人", tell: "說出你知道的事", money: "錢與東西",
    role: "其他", accuse: "向捕頭指認", people: "這裡的人", here: "此地", move: "前往", self: "自己" };
  const COLLAPSED = new Set(["ask", "tell", "accuse", "money"]);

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
    for (const g of ORDER) {
      const list = groups[g];
      if (!list) continue;
      let wrap, btns = el("div", "btns");
      if (COLLAPSED.has(g)) {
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
        if (!b.disabled) keyed.push([b, a.id, COLLAPSED.has(g)]);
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
  document.querySelectorAll("#tabs button").forEach((b) => {
    b.onclick = () => {
      S.tab = b.dataset.tab;
      document.querySelectorAll("#tabs button").forEach((x) => x.classList.toggle("on", x === b));
      document.querySelectorAll(".tab-body").forEach((x) => (x.hidden = x.id !== `tab-${S.tab}`));
    };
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

    // 人物
    const pb = $("#tab-people");
    pb.replaceChildren();
    if (!v.people.length) pb.append(el("p", "empty", "你還沒跟誰說過話。"));
    const ul = el("ul", "plist");
    for (const p of v.people) {
      const li = el("li");
      const nm = el("div", "nm", `${p.name}　`);
      nm.append(el("span", "sub", p.role));
      if (p.status) nm.append(el("span", "st", p.status));
      li.append(nm, el("div", "sub", p.attitude + (p.last_seen ? `；上次見到是第${p.last_seen.day}日，在${p.last_seen.place}` : "")));
      ul.append(li);
    }
    pb.append(ul);

    // 足跡
    const db = $("#tab-deeds");
    db.replaceChildren();
    if (!v.deeds.length) db.append(el("p", "empty", "你在這個鎮上還沒留下什麼痕跡。"));
    for (const d of v.deeds) db.append(el("div", "jentry", d));

    // 行囊
    const kb = $("#tab-pack");
    const pl = v.player;
    kb.replaceChildren(el("h2", null, pl.background));
    const stat = (a, b) => { const r = el("div", "stat"); r.append(el("span", null, a), el("span", null, b)); kb.append(r); };
    stat("銀錢", `${pl.money} 文`);
    stat("身子", pl.health_word);
    stat("身手", pl.prowess_word);
    stat("藥", pl.medicine ? `${pl.medicine} 帖` : "沒有");
    const me = v.self || {};
    kb.append(el("h3", null, "本事"));
    kb.append(el("p", me.skills && me.skills.length ? "desc" : "empty", (me.skills || []).join("、") || "沒有特別學過什麼。"));
    if (me.talent) { kb.append(el("h3", null, "你相信的自己")); kb.append(el("p", "desc", me.talent)); }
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
  }

  // ---------------- 見聞錄 ----------------
  // 搜尋、篩選、釘選、玩家自己的記號（我信／我不信）。記號只是玩家的看法，存在玩家腦中；畫面上不會顯示真假。
  const MARKS = { believe: "我信", doubt: "我不信" };
  const JCHIPS = [["all", "全部"], ["pin", "釘選"], ["believe", "我信"], ["doubt", "我不信"], ["versions", "不同說法"]];
  const dayLabel = (d) => (d >= 1 ? `第${d}日` : "你來之前");

  function journalMatches(j, q) {
    if (!q) return true;
    const hay = [j.text, j.source, dayLabel(j.day), ...j.people, j.mark ? MARKS[j.mark] : "", j.pin ? "釘選" : ""].join(" ");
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
      c.onclick = () => { S.jchip = key; S.jshow = 30; renderJournal(); };
      chips.append(c);
    }
    const list = el("div", "jlist");
    jb.append(f, chips, list);
    if (hadFocus) { f.focus(); f.setSelectionRange(caret, caret); }

    function entryEl(j, inGroup) {
      const d = el("div", "jentry" + (!S.firstRender && !S.knownJournal.has(j.key) ? " new" : "") + (j.pin ? " pinned" : ""));
      d.dataset.key = j.key;
      const meta = el("div", "meta", `${dayLabel(j.day)} · ${j.source}`);
      if (j.mark) meta.append(el("span", `jmark m-${j.mark}`, `你：${MARKS[j.mark]}`));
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
      else if (S.jchip === "versions") items = items.filter((j) => j.group && all.filter((x) => x.group === j.group).length > 1);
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
    $("#clock").textContent = `第${v.day}日 · ${v.period} · ${v.weather}`;
    $("#where").textContent = v.location.name + (v.player.jailed ? "（拘房）" : "");
    const me = $("#me");
    me.replaceChildren();
    const b = (t) => el("b", null, t);
    me.append(b(`${v.player.money}`), document.createTextNode(" 文　"), b(v.player.health_word));
  }

  function render(resp) {
    const v = resp.view;
    S.view = v;
    renderTop(v);
    renderTurn(v.beats, resp.narration, resp.rewrite_kinds);
    renderActions(v);
    renderSide(v);
    v.journal.forEach((j) => S.knownJournal.add(j.key));
    S.firstRender = false;
  }

  boot();
})();
