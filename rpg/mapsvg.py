"""把 mapgen 長出來的地圖畫成一張 SVG（看圖工具用，顯示層）。

只讀地圖 dict，什麼都不寫回去。這是給開發者看「這個種子的鎮長什麼樣」的除錯圖：
看得到每個地點、每座橋、每個坊門——也就是上帝視角，跟玩家在網頁上看到的水墨地圖不同。
"""

from __future__ import annotations

from xml.sax.saxutils import escape

PX = 10   # 一格幾個像素（河道與削角的座標是十分之一格，剛好等於像素）

ZH = {"N": "北", "S": "南", "W": "西", "E": "東"}
GATE_WORD = {"road": "官道", "mountain": "上山", "other": "旁門", "water": "水門"}


def _shade(h: list, n: int, x: int, y: int) -> int:
    """山影：光從西北來，坡面朝光的亮、背光的暗（-1024～1024）。"""
    def at(xx, yy):
        return h[min(n - 1, max(0, yy)) * n + min(n - 1, max(0, xx))]
    dx = at(x + 1, y) - at(x - 1, y)
    dy = at(x, y + 1) - at(x, y - 1)
    return max(-1024, min(1024, -(dx + dy) * 3))


def _contours(h: list, n: int, f: int, level: int) -> list:
    """Marching squares：一條等高線的線段（像素座標）。"""
    segs = []
    for y in range(n - 1):
        for x in range(n - 1):
            v = [h[y * n + x], h[y * n + x + 1], h[(y + 1) * n + x + 1], h[(y + 1) * n + x]]
            corners = [(x, y), (x + 1, y), (x + 1, y + 1), (x, y + 1)]
            pts = []
            for k in range(4):
                a, b = v[k], v[(k + 1) % 4]
                if (a >= level) != (b >= level):
                    t = (level - a) / (b - a)
                    (x1, y1), (x2, y2) = corners[k], corners[(k + 1) % 4]
                    pts.append(((x1 + (x2 - x1) * t + 0.5) * f, (y1 + (y2 - y1) * t + 0.5) * f))
            for k in range(0, len(pts) - 1, 2):
                segs.append((pts[k], pts[k + 1]))
    return segs


def _inside_px(poly, x, y) -> bool:
    inside = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


class _Boxes:
    def __init__(self):
        self.boxes = []

    def fits(self, b):
        return not any(b[0] < o[0] + o[2] and b[0] + b[2] > o[0] and b[1] < o[1] + o[3] and b[1] + b[3] > o[1]
                       for o in self.boxes)

    def add(self, b):
        self.boxes.append(b)


def render(m: dict, names: dict | None = None, title: str = "") -> str:
    names = names or {}
    n = m["size"]
    W = n * PX
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {W + 40}" width="{W}" height="{W + 40}" '
           f'font-family="serif">']
    out.append(f'<rect width="{W}" height="{W + 40}" fill="#f4efe3"/>')
    # 地形：高度深淺＋山影，再描幾條等高線
    c = m["coarse"]["n"]
    hh = m["coarse"]["h"]
    f = n // c * PX
    lo, hi = min(hh), max(hh)
    span = max(1, hi - lo)
    for y in range(c):
        for x in range(c):
            v = (hh[y * c + x] - lo) * 1000 // span
            sh = _shade(hh, c, x, y)
            base = 246 - v * 120 // 1000 + sh * 45 // 1024
            g = max(60, min(250, base))
            out.append(f'<rect x="{x * f}" y="{y * f}" width="{f + 0.5}" height="{f + 0.5}" '
                       f'fill="rgb({g},{g - 4 - v // 120},{g - 14 - v // 60})"/>')
    for k, lv in enumerate((0.3, 0.42, 0.54, 0.64, 0.74, 0.83, 0.91)):
        level = lo + int(span * lv)
        d = "".join(f"M{a[0]:.1f} {a[1]:.1f}L{b[0]:.1f} {b[1]:.1f}" for a, b in _contours(hh, c, f, level))
        if d:
            out.append(f'<path d="{d}" stroke="#5a4a36" stroke-opacity="{0.22 + k * 0.08:.2f}" stroke-width="1" fill="none"/>')
    # 山峰：高處的局部最高點畫一個山形（亮面、暗面）
    def at(xx, yy):
        return hh[min(c - 1, max(0, yy)) * c + min(c - 1, max(0, xx))]
    rel = [hh[y * c + x] - sum(at(x + i, y + j) for i in range(-2, 3) for j in range(-2, 3)) // 25
           for y in range(c) for x in range(c)]
    for y in range(c):
        for x in range(c):
            v = hh[y * c + x]
            if (v - lo) * 1000 // span < 450 or rel[y * c + x] <= 0:
                continue
            if any(rel[yy * c + xx] > rel[y * c + x] for yy in range(max(0, y - 2), min(c, y + 3))
                   for xx in range(max(0, x - 2), min(c, x + 3))):
                continue
            tt = m["town"]
            if tt["x"] - 2 <= (x + 0.5) * f / PX <= tt["x"] + tt["w"] + 2 and tt["y"] - 2 <= (y + 0.5) * f / PX <= tt["y"] + tt["h"] + 3:
                continue                                    # 鎮裡不畫山
            size = 8 + (v - lo) * 14 // span
            X, Y = (x + 0.5) * f, (y + 0.5) * f
            out.append(f'<path d="M{X - size:.1f} {Y + size * 0.6:.1f}L{X:.1f} {Y - size:.1f}L{X:.1f} {Y + size * 0.6:.1f}Z" '
                       f'fill="#d8cfbd"/>')
            out.append(f'<path d="M{X:.1f} {Y - size:.1f}L{X + size:.1f} {Y + size * 0.6:.1f}L{X:.1f} {Y + size * 0.6:.1f}Z" '
                       f'fill="#8c7c62"/>')
            out.append(f'<path d="M{X - size:.1f} {Y + size * 0.6:.1f}L{X:.1f} {Y - size:.1f}L{X + size:.1f} {Y + size * 0.6:.1f}" '
                       f'fill="none" stroke="#3e3426" stroke-width="1.2"/>')
    # 河：曲線，粗細照河寬
    pts, ws = m["river"]["line"], m["river"]["w"]
    for k in range(len(pts) - 1):
        (x1, y1), (x2, y2) = pts[k], pts[k + 1]
        out.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#5b7b8a" '
                   f'stroke-width="{(ws[k] + ws[k + 1]) / 2:.1f}" stroke-linecap="round"/>')
    # 鎮界
    t = m["town"]
    out.append(f'<rect x="{t["x"] * PX}" y="{t["y"] * PX}" width="{t["w"] * PX + PX}" height="{t["h"] * PX + PX}" '
               f'fill="none" stroke="#3a3328" stroke-width="3"/>')
    # 坊：被河削角的照形狀畫
    fills = {"ward": "rgba(250,246,236,0.8)", "market": "rgba(214,170,120,0.85)", "water": "none",
             "open": "rgba(170,185,150,0.45)"}
    for b in m["blocks"]:
        x, y, w, h = b["rect"]
        stroke = "none" if b["kind"] == "water" else "#5a4e3c"
        if b.get("shape"):
            pts_s = " ".join(f"{px},{py}" for px, py in b["shape"])
            out.append(f'<polygon points="{pts_s}" fill="{fills[b["kind"]]}" stroke="{stroke}" stroke-width="1.5"/>')
        elif b["kind"] != "water":
            out.append(f'<rect x="{x * PX}" y="{y * PX}" width="{w * PX}" height="{h * PX}" fill="{fills[b["kind"]]}" '
                       f'stroke="{stroke}" stroke-width="1.5"/>')
    # 街道
    nodes = m["graph"]["nodes"]
    mains = {(mm["dir"], (t["y"] if mm["dir"] == "h" else t["x"]) + mm["index"] * t["pitch"]) for mm in m["mains"]}
    for a, b, _, kind in m["graph"]["edges"]:
        (x1, y1), (x2, y2) = nodes[a]["xy"], nodes[b]["xy"]
        if kind == "lane":
            out.append(f'<line x1="{x1 * PX + 5}" y1="{y1 * PX + 5}" x2="{x2 * PX + 5}" y2="{y2 * PX + 5}" '
                       f'stroke="#a89a80" stroke-width="1" stroke-dasharray="2 2"/>')
            continue
        is_main = (y1 == y2 and ("h", y1) in mains) or (x1 == x2 and ("v", x1) in mains)
        out.append(f'<line x1="{x1 * PX + 5}" y1="{y1 * PX + 5}" x2="{x2 * PX + 5}" y2="{y2 * PX + 5}" '
                   f'stroke="#4a4032" stroke-width="{5 if is_main else 2.5}" stroke-linecap="round"/>')
    for br in m["bridges"]:
        x, y = br["xy"]
        out.append(f'<rect x="{x * PX - 1}" y="{y * PX - 1}" width="12" height="12" fill="#f4efe3" stroke="#8a3b2a" stroke-width="2"/>')
    for k, v in nodes.items():
        if v["kind"] == "mid":
            x, y = v["xy"]
            out.append(f'<circle cx="{x * PX + 5}" cy="{y * PX + 5}" r="2.5" fill="#f4efe3" stroke="#4a4032"/>')
    # 標籤：先佔城門與大街，再擺地點，坊名最後找空角落；擺不下就縮小
    boxes = _Boxes()
    texts = []
    for pid in m["places"]:
        x, y = m["places"][pid]["xy"]
        boxes.add((x * PX, y * PX, 10, 10))
    for mm in m["mains"]:
        if mm["dir"] == "h":
            x, y = t["x"] + 1, t["y"] + mm["index"] * t["pitch"]
            box = (x * PX + 6, y * PX - 15, len(mm["name"]) * 13, 14)
            texts.append(f'<text x="{x * PX + 6}" y="{y * PX - 3}" font-size="12" font-weight="bold" fill="#4a4032" '
                         f'stroke="#f4efe3" stroke-width="3" paint-order="stroke">{escape(mm["name"])}</text>')
        else:
            x, y = t["x"] + mm["index"] * t["pitch"], t["y"] + t["h"] - 5
            box = (x * PX + 8, y * PX - 12, len(mm["name"]) * 13, 14)
            texts.append(f'<text x="{x * PX + 8}" y="{y * PX}" font-size="12" font-weight="bold" fill="#4a4032" '
                         f'stroke="#f4efe3" stroke-width="3" paint-order="stroke">{escape(mm["name"])}</text>')
        boxes.add(box)
    for g in m["gates"]:
        x, y = nodes[g["node"]]["xy"] if g["node"] else g["xy"]
        out.append(f'<rect x="{x * PX - 3}" y="{y * PX - 3}" width="16" height="16" fill="#8a3b2a"/>')
        word = GATE_WORD[g["to"]]
        tx = x * PX - 6 - len(word) * 11 if g["side"] == "W" else x * PX + 16
        texts.append(f'<text x="{tx}" y="{y * PX + 9}" font-size="11" fill="#8a3b2a" stroke="#f4efe3" stroke-width="3" '
                     f'paint-order="stroke">{word}</text>')
        boxes.add((min(tx, x * PX - 3), y * PX - 3, len(word) * 11 + 22, 16))
    for pid in sorted(m["places"]):
        p = m["places"][pid]
        x, y = p["xy"]
        X, Y = x * PX + 5, y * PX + 5
        out.append(f'<circle cx="{X}" cy="{Y}" r="4" fill="#b03a2e"/>')
        label = names.get(pid, pid)
        pick, size = None, 12
        for size in (12, 10):
            w = len(label) * size + 2
            for dx, dy, anchor in ((7, 4, "start"), (-7, 4, "end"), (0, -8, "middle"), (0, 17, "middle"),
                                   (7, -9, "start"), (7, 17, "start"), (-7, -9, "end"), (-7, 17, "end"),
                                   (0, -20, "middle"), (0, 29, "middle")):
                bx = X + dx if anchor == "start" else (X + dx - w if anchor == "end" else X - w // 2)
                box = (bx, Y + dy - size, w, size + 2)
                if boxes.fits(box):
                    pick = (dx, dy, anchor)
                    boxes.add(box)
                    break
            if pick:
                break
        if pick is None:
            pick, size = (7, 4, "start"), 9
        texts.append(f'<text x="{X + pick[0]}" y="{Y + pick[1]}" text-anchor="{pick[2]}" font-size="{size}" fill="#221c14" '
                     f'stroke="#f4efe3" stroke-width="3" paint-order="stroke">{escape(label)}</text>')
    for b in m["blocks"]:
        if not b["name"]:
            continue
        x, y, w, h = b["rect"]
        L = len(b["name"]) * 11 + 2
        corners = [(x * PX + 4, y * PX + 13), ((x + w) * PX - L - 2, y * PX + 13),
                   (x * PX + 4, (y + h) * PX - 4), ((x + w) * PX - L - 2, (y + h) * PX - 4)]
        shape = b.get("shape")
        for tx, ty in corners:
            box = (tx - 1, ty - 11, L, 13)
            if shape and not all(_inside_px(shape, px, py) for px, py in
                                 ((box[0], box[1]), (box[0] + box[2], box[1]), (box[0], box[1] + box[3]),
                                  (box[0] + box[2], box[1] + box[3]))):
                continue
            if boxes.fits(box):
                boxes.add(box)
                texts.append(f'<text x="{tx}" y="{ty}" font-size="11" fill="#7a6a50">{escape(b["name"])}</text>')
                break
    out.extend(texts)
    out.append(f'<text x="8" y="{W + 26}" font-size="15" fill="#221c14">{escape(title)}　種子 {m["seed"]}'
               f'（重抽 {m["attempt"]} 次）　山在{ZH[m["mountain"]]}　坊 {sum(b["kind"] == "ward" for b in m["blocks"])}'
               f'　市 {len(m["market"])} 格　橋 {len(m["bridges"])}　城門 {sum(1 for g in m["gates"] if g["node"])}</text>')
    out.append("</svg>")
    return "\n".join(out)
