// 青石鎮輿圖：把伺服器存好的鎮畫成水墨風格的 SVG，能拖、能縮放（地圖第 2 支）。
// 只畫伺服器給的形狀，自己不算地形，也不寫回任何東西；點地圖不會「過去」。
"use strict";

// 畫圖的部分做成 InkMap(svg)：看圖頁（/map.html）跟遊戲裡角色自己的地圖（第 6 支）共用。
window.InkMap = (svg) => {
  const NS = "http://www.w3.org/2000/svg";
  const U = 10;                       // 一格幾個 SVG 單位
  let tap = null;                     // 點一下（沒有拖）時呼叫：tap(被點到的元素)
  let world = { w: 640, h: 640 };     // 整張地圖的範圍
  let home = null;                    // 「回到全鎮」的視窗
  let vb = { x: 0, y: 0, w: 640, h: 640 };

  const el = (tag, attrs = {}, parent) => {
    const e = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) e.setAttribute(k, v);
    if (parent) parent.appendChild(e);
    return e;
  };
  const cx = (c) => c * U + U / 2;    // 格子中心

  // ---------------------------------------------------------------- 畫

  function defs() {
    const d = el("defs", {}, svg);
    // 紙紋
    const paper = el("filter", { id: "paper", x: 0, y: 0, width: "100%", height: "100%" }, d);
    el("feTurbulence", { type: "fractalNoise", baseFrequency: "0.9", numOctaves: 3, seed: 7, result: "n" }, paper);
    el("feColorMatrix", { type: "matrix", values: "0 0 0 0 0.35  0 0 0 0 0.28  0 0 0 0 0.18  0 0 0 0.55 0" }, paper);
    // 暈染：邊緣不規則、會化開
    const wash = el("filter", { id: "wash", x: "-20%", y: "-20%", width: "140%", height: "140%" }, d);
    el("feTurbulence", { type: "fractalNoise", baseFrequency: "0.035", numOctaves: 2, seed: 3, result: "t" }, wash);
    el("feDisplacementMap", { in: "SourceGraphic", in2: "t", scale: 22, xChannelSelector: "R", yChannelSelector: "G", result: "d" }, wash);
    el("feGaussianBlur", { in: "d", stdDeviation: 4 }, wash);
    // 筆觸：線條有毛邊
    const brush = el("filter", { id: "brush", x: "-5%", y: "-5%", width: "110%", height: "110%" }, d);
    el("feTurbulence", { type: "fractalNoise", baseFrequency: "0.7", numOctaves: 2, seed: 11, result: "t" }, brush);
    el("feDisplacementMap", { in: "SourceGraphic", in2: "t", scale: 2.2, xChannelSelector: "R", yChannelSelector: "G" }, brush);
    // 乾筆：山
    const dry = el("filter", { id: "dry", x: "-10%", y: "-10%", width: "120%", height: "120%" }, d);
    el("feTurbulence", { type: "fractalNoise", baseFrequency: "0.08 0.6", numOctaves: 3, seed: 5, result: "t" }, dry);
    el("feDisplacementMap", { in: "SourceGraphic", in2: "t", scale: 9, xChannelSelector: "R", yChannelSelector: "G", result: "d" }, dry);
    el("feGaussianBlur", { in: "d", stdDeviation: 0.6 }, dry);
    const bleed = el("filter", { id: "bleed", x: "-10%", y: "-10%", width: "120%", height: "120%" }, d);
    el("feGaussianBlur", { stdDeviation: 3 }, bleed);
    const g = el("linearGradient", { id: "peak", x1: 0, y1: 0, x2: 0, y2: 1 }, d);
    el("stop", { offset: "0", "stop-color": "#2a241d", "stop-opacity": "0.55" }, g);
    el("stop", { offset: "1", "stop-color": "#2a241d", "stop-opacity": "0" }, g);
  }

  function terrain(m) {
    const n = m.coarse.n, h = m.coarse.h, f = (m.size / n) * U;
    const lo = Math.min(...h), hi = Math.max(...h), span = Math.max(1, hi - lo);
    const at = (x, y) => h[Math.min(n - 1, Math.max(0, y)) * n + Math.min(n - 1, Math.max(0, x))];
    // 粗高度格 → 一張小圖：高處墨濃、背光的坡更濃（光從西北來），交給瀏覽器平滑放大、暈染毛邊
    const c = document.createElement("canvas");
    c.width = n;
    c.height = n;
    const ctx = c.getContext("2d");
    const img = ctx.createImageData(n, n);
    for (let y = 0; y < n; y++) for (let x = 0; x < n; x++) {
      const i = y * n + x;
      const v = (h[i] - lo) / span;
      const shade = ((at(x + 1, y) - at(x - 1, y)) + (at(x, y + 1) - at(x, y - 1))) / span;   // 正＝背光
      img.data[i * 4] = 52; img.data[i * 4 + 1] = 45; img.data[i * 4 + 2] = 36;
      img.data[i * 4 + 3] = Math.max(0, Math.min(225, Math.round(6 + v * v * 130 + shade * 300)));
    }
    ctx.putImageData(img, 0, 0);
    const g = el("g", { "aria-hidden": "true", filter: "url(#wash)" }, svg);
    el("image", { href: c.toDataURL(), x: -f / 2, y: -f / 2, width: n * f + f, height: n * f + f,
                  preserveAspectRatio: "none", style: "image-rendering:auto" }, g);
  }

  function mountains(m) {
    // 山：伺服器的 decor 照高度與稜線擺好、畫好外框與背光面（上帝視角同一份），遠的先畫、近的蓋上去；
    // 這裡只上墨：外框淡底、背光面濃墨、輪廓乾筆，再沿主峰往下加兩筆皴
    const mg = el("g", { filter: "url(#dry)", "aria-hidden": "true" }, svg);
    const pts = (list) => list.map((p) => p.join(",")).join(" ");
    for (const gm of m.decor.mountains) {
      el("polygon", { points: pts(gm.pts), fill: "#efe7d6", "fill-opacity": 0.9 }, mg);
      for (const sh of gm.shades) {
        el("polygon", { points: pts(sh), fill: "#2a241d", "fill-opacity": (0.18 + gm.v * 0.35).toFixed(2) }, mg);
      }
      el("polyline", { points: pts(gm.pts), fill: "none", stroke: "#2a241d", "stroke-opacity": (0.45 + gm.v * 0.4).toFixed(2),
                       "stroke-width": 1.3, "stroke-linejoin": "round" }, mg);
      const top = gm.pts.reduce((a, b) => (b[1] < a[1] ? b : a));
      for (let k = 1; k <= 2; k++) {
        const yy = top[1] + gm.h * (0.3 + k * 0.2), xx = top[0] + gm.w * 0.05 * k;
        el("path", { d: `M${xx} ${yy} q${gm.w * 0.06} ${gm.h * 0.08} ${gm.w * 0.1} ${gm.h * 0.2}`, fill: "none",
                     stroke: "#2a241d", "stroke-opacity": 0.3, "stroke-width": 1 }, mg);
      }
    }
  }

  function outskirts(m) {
    const d = m.decor;
    // 田：淡淡一塊，壟線幾條
    const fg = el("g", { "aria-hidden": "true", filter: "url(#brush)" }, svg);
    for (const fd of d.fields) {
      const [x, y, w, h] = fd.r;
      el("rect", { x, y, width: w, height: h, fill: fd.wet ? "#7f9a74" : "#a39a62", "fill-opacity": 0.16,
                   stroke: "#5d5838", "stroke-opacity": 0.3, "stroke-width": 0.7 }, fg);
      const len = fd.rows === "h" ? h : w;
      for (let k = 3; k < len; k += 4) {
        const ln = el("line", fd.rows === "h" ? { x1: x + 1, y1: y + k, x2: x + w - 1, y2: y + k } : { x1: x + k, y1: y + 1, x2: x + k, y2: y + h - 1 }, fg);
        ln.setAttribute("stroke", "#5d5838");
        ln.setAttribute("stroke-opacity", 0.22);
        ln.setAttribute("stroke-width", 0.5);
      }
    }
    // 路：官道粗、旁門細、上山是虛線小路
    const rg = el("g", { "aria-hidden": "true", fill: "none", "stroke-linecap": "round", "stroke-linejoin": "round", filter: "url(#brush)" }, svg);
    for (const r of d.roads) {
      const path = smoothPath(r.pts);
      if (r.kind === "trail") {
        el("path", { d: path, stroke: "#3b342a", "stroke-opacity": 0.55, "stroke-width": 1.4, "stroke-dasharray": "4 4" }, rg);
      } else {
        el("path", { d: path, stroke: "#3b342a", "stroke-opacity": r.to === "road" ? 0.5 : 0.35, "stroke-width": r.to === "road" ? 3.6 : 2.2 }, rg);
      }
    }
    // 村：幾間小屋、幾棵樹
    const vg = el("g", { "aria-hidden": "true", filter: "url(#brush)" }, svg);
    for (const v of d.villages) {
      for (const [x, y, r] of v.trees) el("circle", { cx: x, cy: y, r: r + 0.5, fill: "#2a241d", "fill-opacity": 0.22 }, vg);
      for (const [x, y, w, h] of v.houses) el("rect", { x, y, width: w, height: h, fill: "#2a241d", "fill-opacity": 0.5 }, vg);
    }
  }

  function ferries(m) {
    // 渡口：橫過河的擺渡虛線、一條小船
    const g = el("g", { "aria-hidden": "true" }, svg);
    for (const fe of m.decor.ferries) {
      const [x, y] = fe.xy, [dx, dy] = fe.dir, l = Math.hypot(dx, dy) || 1;
      const nx = -dy / l, ny = dx / l;
      el("line", { x1: x - nx * 18, y1: y - ny * 18, x2: x + nx * 18, y2: y + ny * 18, stroke: "#2a241d",
                   "stroke-opacity": 0.6, "stroke-width": 1, "stroke-dasharray": "2 2" }, g);
      const a = Math.atan2(dy, dx) * 180 / Math.PI;
      el("path", { d: "M-6 -1.5 Q0 3 6 -1.5 Z", fill: "#2a241d", "fill-opacity": 0.75,
                   transform: `translate(${x + nx * 6} ${y + ny * 6}) rotate(${a.toFixed(1)})` }, g);
    }
  }

  function wardInside(m) {
    // 坊裡：巷子、院牆、屋舍、樹；富坊院落大、貧坊屋擠、市是一排排攤棚
    const g = el("g", { "aria-hidden": "true", filter: "url(#brush)" }, svg);
    for (const [bid, bd] of Object.entries(m.decor.blocks)) {
      for (const [x, y, w, h] of m.decor.lanes[bid] || []) el("rect", { x, y, width: w, height: h, fill: "#f3ecdc", "fill-opacity": 0.8 }, g);
      for (const it of bd.items) {
        const [x, y, w, h] = it.r;
        if (it.k === "tree") el("circle", { cx: x, cy: y, r: w, fill: "#2a241d", "fill-opacity": 0.2 }, g);
        else if (it.k === "court") el("rect", { x, y, width: w, height: h, fill: "none", stroke: "#2a241d", "stroke-opacity": 0.4, "stroke-width": 0.8 }, g);
        else if (it.k === "yard") el("rect", { x, y, width: w, height: h, fill: "none", stroke: "#2a241d", "stroke-opacity": 0.3, "stroke-width": 0.6, "stroke-dasharray": "2 2" }, g);
        else if (it.k === "field") el("rect", { x, y, width: w, height: h, fill: "#7f9a74", "fill-opacity": 0.18 }, g);
        else {
          const op = { house: 0.42, big: 0.62, stall: 0.45 }[it.k];
          el("rect", { x, y, width: w, height: h, fill: it.k === "stall" ? "#7a3322" : "#2a241d", "fill-opacity": op }, g);
        }
      }
    }
  }

  function smoothPath(pts) {
    // Catmull-Rom → 三次貝茲，讓河道是一筆而不是一格一格
    if (pts.length < 2) return "";
    let d = `M${pts[0][0]} ${pts[0][1]}`;
    for (let i = 0; i < pts.length - 1; i++) {
      const p0 = pts[Math.max(0, i - 1)], p1 = pts[i], p2 = pts[i + 1], p3 = pts[Math.min(pts.length - 1, i + 2)];
      const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6];
      const c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
      d += ` C${c1[0].toFixed(1)} ${c1[1].toFixed(1)} ${c2[0].toFixed(1)} ${c2[1].toFixed(1)} ${p2[0]} ${p2[1]}`;
    }
    return d;
  }

  function river(m) {
    // 河道已經是十分之一格的平滑曲線（1 單位＝十分之一格＝1 SVG 單位），寬度照每一點的河寬
    const pts = m.river.line, ws = m.river.w;
    const g = el("g", { "aria-hidden": "true", "stroke-linecap": "round", "stroke-linejoin": "round", fill: "none" }, svg);
    // 山溪：從山谷流進河，越往山裡越細
    const sg = el("g", { stroke: "#4c636b", "stroke-opacity": 0.55, filter: "url(#brush)" }, g);
    for (const st of m.decor.streams) {
      const p = st.pts;
      for (let k = 0; k + 1 < p.length; k += 2) {
        const w = st.w * (1 - k / p.length) + 0.6;
        el("path", { d: smoothPath(p.slice(k, k + 3)), "stroke-width": w.toFixed(1) }, sg);
      }
    }
    el("path", { d: smoothPath(pts), stroke: "#6d8790", "stroke-opacity": 0.2, "stroke-width": Math.max(...ws) + 18, filter: "url(#bleed)" }, g);
    // 分段畫出粗細；整組一起半透明，段與段接頭才不會疊出一顆顆深色
    const body = el("g", { opacity: 0.5 }, g);
    const step = 4;
    for (let i = 0; i < pts.length - 1; i += step) {
      const seg = pts.slice(i, i + step + 1);
      const wk = ws.slice(i, i + step + 1);
      const w = wk.reduce((a, b) => a + b, 0) / wk.length;
      el("path", { d: smoothPath(seg), stroke: "#4c636b", "stroke-width": w.toFixed(1) }, body);
    }
    // 兩岸的筆觸
    el("path", { d: smoothPath(pts), stroke: "#2f4248", "stroke-opacity": 0.18, "stroke-width": 1.2, filter: "url(#brush)" }, g);
  }
  const cy = cx;

  function outline(b) {
    // 坊的外框（SVG 單位）：被河削角的照形狀，其他就是方框
    if (b.shape) return b.shape.map(([x, y]) => [x, y]);
    const [x, y, w, h] = b.rect;
    return [[x * U, y * U], [(x + w) * U, y * U], [(x + w) * U, (y + h) * U], [x * U, (y + h) * U]];
  }

  function wallSides(b) {
    // 坊牆沿著外框畫，坊門的地方留缺口（坊門在牆外半格的街上，投影到最近的那面牆）
    const poly = outline(b), gap = 12, segs = [];
    const gates = b.gates.map(([gx, gy]) => [cx(gx), cy(gy)]);
    for (let k = 0; k < poly.length; k++) {
      const [x1, y1] = poly[k], [x2, y2] = poly[(k + 1) % poly.length];
      const len = Math.hypot(x2 - x1, y2 - y1);
      if (len < 1) continue;
      const ux = (x2 - x1) / len, uy = (y2 - y1) / len;
      const cuts = [];
      for (const [gx, gy] of gates) {
        const t = (gx - x1) * ux + (gy - y1) * uy;
        const d = Math.abs((gx - x1) * uy - (gy - y1) * ux);
        if (t > 0 && t < len && d < 8) cuts.push(t);
      }
      let s = 0;
      for (const c of cuts.sort((p, q) => p - q)) {
        if (c - gap > s) segs.push([x1 + ux * s, y1 + uy * s, x1 + ux * (c - gap), y1 + uy * (c - gap)]);
        s = c + gap;
      }
      if (len > s) segs.push([x1 + ux * s, y1 + uy * s, x2, y2]);
    }
    return segs;
  }

  function inside(poly, x, y) {
    let inn = false;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      const [xi, yi] = poly[i], [xj, yj] = poly[j];
      if ((yi > y) !== (yj > y) && x < xi + ((y - yi) * (xj - xi)) / (yj - yi)) inn = !inn;
    }
    return inn;
  }

  let wardNames = [];

  function town(m) {
    const t = m.town;
    wardNames = [];
    // 街：坊與坊之間的空隙；大街粗一點
    const sg = el("g", { "stroke-linecap": "round", filter: "url(#brush)" }, svg);
    for (const s of m.streets) {
      el("line", { x1: cx(s.a[0]), y1: cy(s.a[1]), x2: cx(s.b[0]), y2: cy(s.b[1]), stroke: "#3b342a",
                   "stroke-opacity": s.main ? 0.42 : 0.2, "stroke-width": s.main ? 4 : 1.6 }, sg);
    }
    // 坊
    const bg = el("g", {}, svg);
    for (const b of m.blocks) {
      const [x, y, w, h] = b.rect;
      if (b.kind === "water") {
        const wv = el("g", { stroke: "#4c636b", "stroke-opacity": 0.35, fill: "none", "stroke-width": 1.2 }, bg);
        for (let k = 0; k < 3; k++) {
          const yy = (y + 1.5 + k * 1.5) * U, xx = (x + 1 + (k % 2)) * U;
          el("path", { d: `M${xx} ${yy} q6 -4 12 0 t12 0 t12 0`, filter: "url(#brush)" }, wv);
        }
        continue;
      }
      if (b.kind === "open") {
        const og = el("g", { fill: "#3f5a3a", "fill-opacity": 0.28 }, bg);
        for (let k = 0; k < 7; k++) {
          const px = (x + 0.8 + ((k * 37) % 9) * 0.5) * U, py = (y + 0.8 + ((k * 53) % 9) * 0.5) * U;
          el("ellipse", { cx: px, cy: py, rx: 3.2, ry: 1.4, transform: `rotate(${-30 + k * 9} ${px} ${py})` }, og);
        }
        continue;
      }
      const market = b.kind === "market";
      el("polygon", { points: outline(b).map((p) => p.join(",")).join(" "), fill: market ? "#b0623c" : "#fbf7ee",
                      "fill-opacity": market ? 0.13 : 0.5 }, bg);
      const wg = el("g", { stroke: market ? "#7a3322" : "#2a241d", "stroke-opacity": market ? 0.75 : 0.62,
                           "stroke-width": 1.7, "stroke-linecap": "round", filter: "url(#brush)" }, bg);
      for (const [x1, y1, x2, y2] of wallSides(b)) el("line", { x1, y1, x2, y2 }, wg);
      if (market) {
        el("text", { x: (x + w / 2) * U, y: (y + h / 2) * U + 11, "text-anchor": "middle", class: "big-char",
                     "font-size": 32, fill: "#7a3322", "fill-opacity": 0.22 }, bg).textContent = "市";
      }
      if (b.name) wardNames.push(b);
    }
    // 城牆：照伺服器給的外形（依地勢外凸、切角），城門、水門留缺口
    const holes = m.gates.map((g) => [cx(g.xy[0]), cy(g.xy[1])]);
    const wg = el("g", { stroke: "#2a241d", "stroke-opacity": 0.8, "stroke-width": 3.2, "stroke-linecap": "round",
                         "stroke-linejoin": "round", fill: "none", filter: "url(#brush)" }, svg);
    let run = [];
    const flush = () => { if (run.length > 1) el("polyline", { points: run.map((p) => p.join(",")).join(" ") }, wg); run = []; };
    const W = t.wall.concat([t.wall[0]]);
    for (let i = 0; i + 1 < W.length; i++) {
      const [x1, y1] = W[i], [x2, y2] = W[i + 1];
      const n = Math.max(1, Math.ceil(Math.hypot(x2 - x1, y2 - y1) / 3));
      for (let k = 0; k <= n; k++) {
        if (k === 0 && i > 0) continue;
        const p = [x1 + (x2 - x1) * k / n, y1 + (y2 - y1) * k / n];
        if (holes.some(([hx, hy]) => Math.hypot(p[0] - hx, p[1] - hy) < 13)) flush();
        else run.push(p);
      }
    }
    flush();
    // 橋
    const brg = el("g", { stroke: "#2a241d", "stroke-opacity": 0.8, "stroke-width": 2, fill: "none", "stroke-linecap": "round" }, svg);
    for (const [x, y] of m.bridges) {
      const st = m.streets.find((s) => s.bridge && (s.a[0] === s.b[0] ? s.a[0] === x : s.a[1] === y));
      const vertical = st ? st.a[0] === st.b[0] : false;
      const X = cx(x), Y = cy(y);
      if (vertical) {
        el("path", { d: `M${X - 5} ${Y - 9} q-4 9 0 18 M${X + 5} ${Y - 9} q4 9 0 18` }, brg);
      } else {
        el("path", { d: `M${X - 9} ${Y - 5} q9 -4 18 0 M${X - 9} ${Y + 5} q9 4 18 0` }, brg);
      }
    }
  }

  const GATE_CHAR = { road: "門", mountain: "山", other: "門", water: "水" };
  const GATE_WORD = { road: "官道", mountain: "上山", other: "", water: "水門" };

  function labels(m) {
    const boxes = [];
    const fits = (b) => !boxes.some((o) => b.x < o.x + o.w && b.x + b.w > o.x && b.y < o.y + o.h && b.y + b.h > o.y);
    const lg = el("g", { class: "labels" }, svg);
    for (const id of Object.keys(m.places)) {
      const p = m.places[id];
      boxes.push({ x: cx(p.xy[0]) - 4, y: cy(p.xy[1]) - 4, w: 8, h: 8 });
    }
    // 城門：印章
    for (const g of m.gates) {
      const X = cx(g.xy[0]), Y = cy(g.xy[1]);
      const sg = el("g", { transform: `translate(${X} ${Y})` }, lg);
      el("rect", { x: -9, y: -9, width: 18, height: 18, rx: 2.5, fill: "#a33a2a", "fill-opacity": g.to === "water" ? 0.7 : 0.9 }, sg);
      el("text", { x: 0, y: 5, "text-anchor": "middle", "font-size": 13, fill: "#fbf3e6", "font-weight": 700 }, sg).textContent = GATE_CHAR[g.to];
      const word = g.name === "旁門" ? "" : (g.name || GATE_WORD[g.to]);
      if (word) {
        const dx = g.side === "W" ? -14 : 14, anchor = g.side === "W" ? "end" : "start";
        const dy = g.side === "N" ? -6 : (g.side === "S" ? 16 : 5);
        el("text", { x: dx, y: dy, "text-anchor": anchor, "font-size": 11, fill: "#a33a2a", class: "halo" }, sg).textContent = word;
      }
      boxes.push({ x: X - 10, y: Y - 10, w: 20, h: 20 });
    }
    // 渡口
    for (const fe of m.decor.ferries) {
      const [x, y] = fe.xy;
      for (const [bx, by] of [[x + 10, y - 12], [x + 10, y + 18], [x - 36, y - 12], [x - 36, y + 18]]) {
        const box = { x: bx, y: by - 12, w: 26, h: 14 };
        if (fits(box)) {
          boxes.push(box);
          el("text", { x: bx, y: by, "font-size": 11, fill: "#2a241d", class: "halo" }, lg).textContent = "渡口";
          break;
        }
      }
    }
    // 地點：小朱點＋招牌名；名字擺不下就換個方向
    const ids = Object.keys(m.places).sort();
    for (const id of ids) {
      const p = m.places[id];
      if (id === "gate" || id === "market" || p.street) continue;  // 鎮口就是城門、市集就是市、長街就是那條街
      const X = cx(p.xy[0]), Y = cy(p.xy[1]);
      const g = el("g", { class: "place" }, lg);
      el("title", {}, g).textContent = p.name;
      el("circle", { cx: X, cy: Y, r: 3.4, fill: "#a33a2a", "fill-opacity": 0.85 }, g);
      const w = p.name.length * 12.5 + 4, h = 15;
      const tries = [[7, 4, "start"], [-7, 4, "end"], [0, -8, "middle"], [0, 17, "middle"],
                     [7, -9, "start"], [7, 17, "start"], [-7, -9, "end"], [-7, 17, "end"], [0, -20, "middle"], [0, 29, "middle"],
                     [16, 4, "start"], [-16, 4, "end"], [14, -16, "start"], [-14, -16, "end"], [14, 24, "start"], [-14, 24, "end"]];
      let pick = null;
      for (const tr of tries) {
        const bx = tr[2] === "start" ? X + tr[0] : tr[2] === "end" ? X + tr[0] - w : X - w / 2;
        const box = { x: bx, y: Y + tr[1] - 12, w, h };
        if (fits(box)) { pick = tr; boxes.push(box); break; }
      }
      const small = !pick;
      pick = pick || [0, 15, "middle"];        // 真的擺不下：縮小字放在點的正下方
      const attrs = { x: X + pick[0], y: Y + pick[1], "text-anchor": pick[2], "font-size": small ? 10 : 12, fill: "#2a241d", class: "halo" };
      if (small) attrs["data-forced"] = "1";
      el("text", attrs, g).textContent = p.name;
    }
    // 大街名：沿街找一段沒被城門、地點佔掉的地方
    for (const s of m.mains) {
      const horiz = s.a[1] === s.b[1];
      const size = s.long ? 15 : 13, len = s.name.length * (size + 4);
      const fracs = [0.3, 0.62, 0.15, 0.45, 0.78, 0.08, 0.55, 0.88, 0.22, 0.7, 0.38];
      let pick = null;
      for (const f of fracs) {
        for (const side of [1, -1]) {
          const X = horiz ? cx(s.a[0]) + (s.b[0] - s.a[0]) * U * f : cx(s.a[0]) + (side > 0 ? 7 : -7);
          const Y = horiz ? cy(s.a[1]) + (side > 0 ? -7 : 19) : cy(s.a[1]) + (s.b[1] - s.a[1]) * U * f;
          const box = horiz ? { x: X, y: Y - 15, w: len, h: 18 }
                            : { x: side > 0 ? X - 9 : X - 9, y: Y, w: 18, h: len };
          if (fits(box)) { pick = { X, Y, box }; break; }
        }
        if (pick) break;
      }
      const forced = !pick;
      if (forced) {
        const X = horiz ? cx(s.a[0]) + (s.b[0] - s.a[0]) * U * 0.3 : cx(s.a[0]) + 7;
        const Y = horiz ? cy(s.a[1]) - 7 : cy(s.a[1]) + (s.b[1] - s.a[1]) * U * 0.3;
        pick = { X, Y, box: horiz ? { x: X, y: Y - 15, w: len, h: 18 } : { x: X - 9, y: Y, w: 18, h: len } };
      }
      const attrs = { x: pick.X, y: pick.Y, "font-size": size, "font-weight": 700, "letter-spacing": 3,
                      fill: "#2a241d", "fill-opacity": 0.78, class: "halo", "writing-mode": horiz ? "horizontal-tb" : "vertical-rl" };
      if (forced) attrs["data-forced"] = "1";
      el("text", attrs, lg).textContent = s.name;
      boxes.push(pick.box);
    }
    // 坊名最後擺：四個角找一個在坊裡、又沒被地點名字佔掉的
    for (const b of wardNames) {
      const [x, y, w, h] = b.rect, poly = outline(b), L = b.name.length * 10.5 + 2;
      const corners = [[x * U + 5, y * U + 14], [(x + w) * U - L - 3, y * U + 14],
                       [x * U + 5, (y + h) * U - 5], [(x + w) * U - L - 3, (y + h) * U - 5]];
      for (const [tx, ty] of corners) {
        const box = { x: tx - 1, y: ty - 11, w: L, h: 13 };
        const ok = [[box.x, box.y], [box.x + box.w, box.y], [box.x, box.y + box.h], [box.x + box.w, box.y + box.h]]
          .every(([px, py]) => inside(poly, px, py));
        if (ok && fits(box)) {
          boxes.push(box);
          el("text", { x: tx, y: ty, "font-size": 10.5, fill: "#4a4238", class: "halo" }, lg).textContent = b.name;
          break;
        }
      }
    }
  }

  function draw(m) {
    while (svg.firstChild) svg.removeChild(svg.firstChild);
    world = { w: m.size * U, h: m.size * U };
    el("style", {}, svg).textContent =
      ".halo{paint-order:stroke;stroke:#f3ecdc;stroke-width:3.2px;stroke-linejoin:round}" +
      "text{font-family:'Noto Serif TC','Songti TC','PMingLiU',serif}";
    defs();
    el("rect", { x: -400, y: -400, width: world.w + 800, height: world.h + 800, fill: "#f3ecdc" }, svg);
    terrain(m);
    outskirts(m);
    mountains(m);
    river(m);
    ferries(m);
    town(m);
    wardInside(m);
    labels(m);
    el("rect", { x: -400, y: -400, width: world.w + 800, height: world.h + 800, filter: "url(#paper)",
                 opacity: 0.28, "pointer-events": "none", style: "mix-blend-mode:multiply" }, svg);
    const t = m.town, pad = 15;          // 連鎮外的路、田、山一起看
    home = { x: (t.x - pad) * U, y: (t.y - pad) * U, w: (t.w + 2 * pad) * U, h: (t.h + 2 * pad) * U };
    vb = { ...home };
    apply();
  }

  // ---------------------------------------------------------------- 拖、縮放

  const MIN_W = 90, MAX_W = 1100;

  function apply() {
    vb.w = Math.min(MAX_W, Math.max(MIN_W, vb.w));
    vb.h = vb.w * (home ? home.h / home.w : 1);
    const cxm = vb.x + vb.w / 2, cym = vb.y + vb.h / 2;
    const clampX = Math.min(world.w + 120, Math.max(-120, cxm)), clampY = Math.min(world.h + 120, Math.max(-120, cym));
    vb.x += clampX - cxm;
    vb.y += clampY - cym;
    svg.setAttribute("viewBox", `${vb.x.toFixed(2)} ${vb.y.toFixed(2)} ${vb.w.toFixed(2)} ${vb.h.toFixed(2)}`);
  }

  function toMap(clientX, clientY) {
    const pt = svg.createSVGPoint();
    pt.x = clientX;
    pt.y = clientY;
    const ctm = svg.getScreenCTM();
    return ctm ? pt.matrixTransform(ctm.inverse()) : { x: vb.x + vb.w / 2, y: vb.y + vb.h / 2 };
  }

  function zoomAt(factor, clientX, clientY) {
    const p = clientX === undefined ? { x: vb.x + vb.w / 2, y: vb.y + vb.h / 2 } : toMap(clientX, clientY);
    const nw = Math.min(MAX_W, Math.max(MIN_W, vb.w / factor));
    const f = vb.w / nw;
    vb.x = p.x - (p.x - vb.x) / f;
    vb.y = p.y - (p.y - vb.y) / f;
    vb.w = nw;
    apply();
  }

  const pointers = new Map();
  let pinch = null;
  let press = null;
  svg.addEventListener("pointerdown", (e) => {
    press = pointers.size ? null : { x: e.clientX, y: e.clientY, target: e.target };
    svg.setPointerCapture(e.pointerId);
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    svg.classList.add("dragging");
    if (pointers.size === 2) {
      const [a, b] = [...pointers.values()];
      pinch = { d: Math.hypot(a.x - b.x, a.y - b.y) };
    }
  });
  svg.addEventListener("pointermove", (e) => {
    const prev = pointers.get(e.pointerId);
    if (!prev) return;
    const ctm = svg.getScreenCTM();
    const k = ctm ? 1 / ctm.a : 1;
    if (pointers.size === 1) {
      vb.x -= (e.clientX - prev.x) * k;
      vb.y -= (e.clientY - prev.y) * k;
      apply();
    }
    pointers.set(e.pointerId, { x: e.clientX, y: e.clientY });
    if (pointers.size === 2 && pinch) {
      const [a, b] = [...pointers.values()];
      const d = Math.hypot(a.x - b.x, a.y - b.y);
      if (d > 0 && pinch.d > 0) zoomAt(d / pinch.d, (a.x + b.x) / 2, (a.y + b.y) / 2);
      pinch.d = d;
    }
  });
  const up = (e) => {
    if (press && e.type === "pointerup" && Math.hypot(e.clientX - press.x, e.clientY - press.y) < 6 && tap) tap(press.target);
    press = null;
    pointers.delete(e.pointerId);
    if (pointers.size < 2) pinch = null;
    if (!pointers.size) svg.classList.remove("dragging");
  };
  svg.addEventListener("pointerup", up);
  svg.addEventListener("pointercancel", up);
  svg.addEventListener("wheel", (e) => {
    e.preventDefault();
    zoomAt(Math.exp(-e.deltaY * 0.0015), e.clientX, e.clientY);
  }, { passive: false });
  const fit = () => { if (home) { vb = { ...home }; apply(); } };
  return { draw, zoomAt, fit, el, cx, cy, onTap: (fn) => { tap = fn; }, layer: (cls) => el("g", { class: cls }, svg) };
};

// ---------------------------------------------------------------- 看圖頁
(() => {
  const svg = document.getElementById("map");
  if (!svg || !document.getElementById("seed-form")) return;
  const info = document.getElementById("map-info");
  const err = document.getElementById("map-error");
  const seedInput = document.getElementById("seed");
  const M = window.InkMap(svg);
  const draw = M.draw;
  document.getElementById("zoom-in").onclick = () => M.zoomAt(1.4);
  document.getElementById("zoom-out").onclick = () => M.zoomAt(1 / 1.4);
  document.getElementById("zoom-fit").onclick = M.fit;

  // ---------------------------------------------------------------- 載入

  const MTN = { N: "北", S: "南", W: "西", E: "東" };

  async function load(seed) {
    err.hidden = true;
    info.textContent = "畫圖中……";
    try {
      const r = await fetch(`/api/map/preview?seed=${encodeURIComponent(seed)}`);
      const m = await r.json();
      if (!r.ok) throw new Error(m.error || "讀不到地圖");
      draw(m);
      const wards = m.blocks.filter((b) => b.kind === "ward").length;
      info.textContent = `種子 ${seed}　山在${MTN[m.mountain]}　坊 ${wards}　市 ${m.blocks.filter((b) => b.kind === "market").length} 格　橋 ${m.bridges.length} 座`;
      svg.dataset.seed = String(seed);
      history.replaceState(null, "", `?seed=${seed}`);
    } catch (e) {
      info.textContent = "";
      err.textContent = String(e.message || e);
      err.hidden = false;
    }
  }

  document.getElementById("seed-form").addEventListener("submit", (e) => {
    e.preventDefault();
    const v = parseInt(seedInput.value, 10);
    if (v > 0) load(v);
  });
  document.getElementById("seed-random").onclick = () => {
    const v = 1 + Math.floor(Math.random() * 899999);    // 不抽保留給人工試玩的那一段
    seedInput.value = v;
    load(v);
  };
  const q = new URLSearchParams(location.search).get("seed");
  const first = q && /^\d+$/.test(q) ? parseInt(q, 10) : 1 + Math.floor(Math.random() * 899999);
  seedInput.value = first;
  load(first);
})();
