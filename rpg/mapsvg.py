"""把 mapgen 長出來的地圖畫成一張 SVG（看圖工具用，顯示層）。

只讀地圖 dict，什麼都不寫回去。這是給開發者看「這個種子的鎮長什麼樣」的除錯圖：
看得到每個地點、每座橋、每個坊門——也就是上帝視角，跟玩家在網頁上看到的水墨地圖不同。
"""

from __future__ import annotations

import base64
import struct
import zlib
from xml.sax.saxutils import escape

from . import mapdecor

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



def _terrain_png(hh: list, c: int, size: int) -> str:
    """粗高度格雙線性內插成 size×size 的小圖：低處淡、高處濃，加上光從西北來的山影。回傳 base64 PNG。"""
    lo, hi = min(hh), max(hh)
    span = max(1, hi - lo)

    def H(x, y):
        x = min(c - 1.0, max(0.0, x))
        y = min(c - 1.0, max(0.0, y))
        x0, y0 = int(x), int(y)
        x1, y1 = min(c - 1, x0 + 1), min(c - 1, y0 + 1)
        fx, fy = x - x0, y - y0
        a = hh[y0 * c + x0] * (1 - fx) + hh[y0 * c + x1] * fx
        b = hh[y1 * c + x0] * (1 - fx) + hh[y1 * c + x1] * fx
        return (a * (1 - fy) + b * fy - lo) / span

    rows = []
    k = c / size
    for py in range(size):
        row = bytearray([0])
        for px in range(size):
            x, y = px * k - 0.5, py * k - 0.5
            v = H(x, y)
            sh = (H(x + 0.5, y) - H(x - 0.5, y)) + (H(x, y + 0.5) - H(x, y - 0.5))
            g = 244 - v * 110 - sh * 220
            g = max(70, min(250, g))
            row += bytes((int(g), int(g - 3 - v * 10), int(g - 12 - v * 22)))
        rows.append(bytes(row))
    raw = zlib.compress(b"".join(rows), 9)

    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    png = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 2, 0, 0, 0)) \
        + chunk(b"IDAT", raw) + chunk(b"IEND", b"")
    return base64.b64encode(png).decode()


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
    deco = mapdecor.decorate(m)
    # 地形：平滑的高度深淺＋山影（一張內嵌的小圖），再描幾條淡淡的等高線
    c = m["coarse"]["n"]
    hh = m["coarse"]["h"]
    f = n // c * PX
    lo, hi = min(hh), max(hh)
    span = max(1, hi - lo)
    out.append(f'<image x="0" y="0" width="{W}" height="{W}" preserveAspectRatio="none" '
               f'href="data:image/png;base64,{_terrain_png(hh, c, 256)}"/>')
    for k, lv in enumerate((0.3, 0.42, 0.54, 0.64, 0.74, 0.83, 0.91)):
        level = lo + int(span * lv)
        d = "".join(f"M{a[0]:.1f} {a[1]:.1f}L{b[0]:.1f} {b[1]:.1f}" for a, b in _contours(hh, c, f, level))
        if d:
            out.append(f'<path d="{d}" stroke="#5a4a36" stroke-opacity="{0.12 + k * 0.05:.2f}" stroke-width="0.8" fill="none"/>')
    # 鎮外：田、路、村、渡口
    for fd in deco["fields"]:
        x, y, w, h = fd["r"]
        out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{"#b9c79a" if fd["wet"] else "#cfc79a"}" '
                   f'fill-opacity="0.55" stroke="#8a8a60" stroke-width="0.5"/>')
        for k in range(2, (h if fd["rows"] == "h" else w), 4):
            if fd["rows"] == "h":
                out.append(f'<line x1="{x}" y1="{y + k}" x2="{x + w}" y2="{y + k}" stroke="#8a8a60" stroke-width="0.4"/>')
            else:
                out.append(f'<line x1="{x + k}" y1="{y}" x2="{x + k}" y2="{y + h}" stroke="#8a8a60" stroke-width="0.4"/>')
    for r in deco["roads"]:
        d = "M" + " L".join(f"{x} {y}" for x, y in r["pts"])
        if r["kind"] == "road":
            out.append(f'<path d="{d}" stroke="#7a6446" stroke-width="{4 if r["to"] == "road" else 2.5}" fill="none" '
                       f'stroke-linecap="round" stroke-linejoin="round"/>')
        else:
            out.append(f'<path d="{d}" stroke="#6a5438" stroke-width="1.6" stroke-dasharray="4 3" fill="none"/>')
    for v in deco["villages"]:
        for x, y, r, _ in v["trees"]:
            out.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="#6f8a5a" fill-opacity="0.7"/>')
        for x, y, w, h in v["houses"]:
            out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#8a6f4e" stroke="#4a3a28" stroke-width="0.5"/>')
    for fe in deco["ferries"]:
        (x, y), (dx, dy) = fe["xy"], fe["dir"]
        ln = max(1.0, (dx * dx + dy * dy) ** 0.5)
        nx, ny = -dy / ln, dx / ln
        out.append(f'<line x1="{x - nx * 18:.1f}" y1="{y - ny * 18:.1f}" x2="{x + nx * 18:.1f}" y2="{y + ny * 18:.1f}" '
                   f'stroke="#3e3426" stroke-width="1" stroke-dasharray="2 2"/>')
        out.append(f'<ellipse cx="{x + nx * 6:.1f}" cy="{y + ny * 6:.1f}" rx="5" ry="2" fill="#5a4630"/>')
    # 山：沿稜線擺、大小照高度與突出程度，一到四個峰頭；外框用經過中點的曲線，山脊才不像摺紙
    def soft(p, closed):
        mids = [((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in zip(p, p[1:])]
        d = f"M{p[0][0]} {p[0][1]} L{mids[0][0]:.1f} {mids[0][1]:.1f}"
        for k in range(1, len(mids)):
            d += f" Q{p[k][0]} {p[k][1]} {mids[k][0]:.1f} {mids[k][1]:.1f}"
        d += f" L{p[-1][0]} {p[-1][1]}"
        return d + (" Z" if closed else "")
    for g in deco["mountains"]:
        out.append(f'<path d="{soft(g["pts"], True)}" fill="#e8dfca" fill-opacity="0.95"/>')
        for sh in g["shades"]:
            out.append(f'<path d="{soft(sh, True)}" fill="#6e5d45" fill-opacity="{0.2 + g["v"] * 0.3:.2f}"/>')
        out.append(f'<path d="{soft(g["pts"], False)}" fill="none" stroke="#3e3426" stroke-opacity="0.85" '
                   f'stroke-width="1" stroke-linejoin="round"/>')
    t = m["town"]
    if t.get("wall"):
        out.append(f'<polygon points="{" ".join(f"{x},{y}" for x, y in t["wall"])}" fill="#efe6d2" fill-opacity="0.6"/>')
    # 山溪：從山谷流進河，越往山裡越細
    for st in deco["streams"]:
        p = st["pts"]
        for k in range(len(p) - 1):
            w = st["w"] * (1 - k / len(p)) + 0.6
            out.append(f'<line x1="{p[k][0]}" y1="{p[k][1]}" x2="{p[k + 1][0]}" y2="{p[k + 1][1]}" stroke="#5b7b8a" '
                       f'stroke-width="{w:.1f}" stroke-linecap="round"/>')
    # 河：曲線，粗細照河寬（源頭那段收細）
    pts, ws = m["river"]["line"], deco["river_w"]
    for k in range(len(pts) - 1):
        (x1, y1), (x2, y2) = pts[k], pts[k + 1]
        out.append(f'<line x1="{x1}" y1="{y1}" x2="{x2}" y2="{y2}" stroke="#5b7b8a" '
                   f'stroke-width="{(ws[k] + ws[k + 1]) / 2:.1f}" stroke-linecap="round"/>')
    # 鎮界
    t = m["town"]
    wall = t.get("wall") or [[t["x"] * PX, t["y"] * PX], [(t["x"] + t["w"] + 1) * PX, t["y"] * PX],
                             [(t["x"] + t["w"] + 1) * PX, (t["y"] + t["h"] + 1) * PX], [t["x"] * PX, (t["y"] + t["h"] + 1) * PX]]
    out.append(f'<polygon points="{" ".join(f"{x},{y}" for x, y in wall)}" fill="none" '
               f'stroke="#3a3328" stroke-width="3" stroke-linejoin="round"/>')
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
    # 坊裡：巷子、院牆、屋、樹
    for bid, bd in deco["blocks"].items():
        for x, y, w, h in deco["lanes"][bid]:
            out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#e2d6bd"/>')
        for it in bd["items"]:
            x, y, w, h = it["r"]
            k = it["k"]
            if k == "tree":
                out.append(f'<circle cx="{x}" cy="{y}" r="{w}" fill="#6f8a5a" fill-opacity="0.75"/>')
            elif k == "court":
                out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#efe6d2" stroke="#7a6446" stroke-width="0.8"/>')
            elif k == "yard":
                out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#e8dcc0" stroke="#9a8a6a" stroke-width="0.5" stroke-dasharray="2 1"/>')
            elif k == "field":
                out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="#c9c897" fill-opacity="0.7"/>')
            else:
                col = {"house": "#9c7f5a", "big": "#7a4f35", "stall": "#b86b45"}[k]
                out.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" fill="{col}" stroke="#3f3122" stroke-width="0.4"/>')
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
    main_names = {mm["name"] for mm in m["mains"]}
    for pid in m["places"]:
        x, y = m["places"][pid]["xy"]
        boxes.add((x * PX, y * PX, 10, 10))
    for g in m["gates"]:
        x, y = nodes[g["node"]]["xy"] if g["node"] else g["xy"]
        out.append(f'<rect x="{x * PX - 3}" y="{y * PX - 3}" width="16" height="16" fill="#8a3b2a"/>')
        word = g.get("name") or GATE_WORD[g["to"]]
        tx = x * PX - 6 - len(word) * 11 if g["side"] == "W" else x * PX + 16
        texts.append(f'<text x="{tx}" y="{y * PX + 9}" font-size="11" fill="#8a3b2a" stroke="#f4efe3" stroke-width="3" '
                     f'paint-order="stroke">{word}</text>')
        boxes.add((min(tx, x * PX - 3), y * PX - 3, len(word) * 11 + 22, 16))
    for fe in deco["ferries"]:
        x, y = fe["xy"]
        for bx, by in ((x + 10, y - 14), (x + 10, y + 18), (x - 34, y - 14), (x - 34, y + 18)):
            if boxes.fits((bx, by - 11, 24, 13)):
                boxes.add((bx, by - 11, 24, 13))
                texts.append(f'<text x="{bx}" y="{by}" font-size="11" fill="#3e3426" stroke="#f4efe3" stroke-width="2.5" '
                             f'paint-order="stroke">渡口</text>')
                break
    for pid in sorted(m["places"]):
        p = m["places"][pid]
        x, y = p["xy"]
        X, Y = x * PX + 5, y * PX + 5
        out.append(f'<circle cx="{X}" cy="{Y}" r="4" fill="#b03a2e"/>')
        label = names.get(pid, pid)
        if label in main_names:
            continue  # 地點就在這條大街上，街名已經寫了
        pick, size = None, 12
        for size in (12, 10, 9):
            w = len(label) * size + 2
            for dx, dy, anchor in ((7, 4, "start"), (-7, 4, "end"), (0, -8, "middle"), (0, 17, "middle"),
                                   (7, -9, "start"), (7, 17, "start"), (-7, -9, "end"), (-7, 17, "end"),
                                   (0, -20, "middle"), (0, 29, "middle"), (16, 4, "start"), (-16, 4, "end"),
                                   (14, -16, "start"), (-14, -16, "end"), (14, 24, "start"), (-14, 24, "end")):
                bx = X + dx if anchor == "start" else (X + dx - w if anchor == "end" else X - w // 2)
                box = (bx, Y + dy - size, w, size + 2)
                if boxes.fits(box):
                    pick = (dx, dy, anchor)
                    boxes.add(box)
                    break
            if pick:
                break
        forced = pick is None
        if forced:
            pick, size = (7, 4, "start"), 9
            boxes.add((X + 7, Y + 4 - 9, len(label) * 9 + 2, 11))
        texts.append(f'<text x="{X + pick[0]}" y="{Y + pick[1]}" text-anchor="{pick[2]}" font-size="{size}" fill="#221c14" '
                     + ('data-forced="1" ' if forced else '') + f'stroke="#f4efe3" stroke-width="3" paint-order="stroke">{escape(label)}</text>')
    # 大街名：沿街找一段空處（兩側都試），不跟城門、地點擠在一起
    for mm in m["mains"]:
        L = len(mm["name"]) * 13
        spots = []
        if mm["dir"] == "h":
            y = (t["y"] + mm["index"] * t["pitch"]) * PX
            for cx in sorted(range(1, t["w"] - 2), key=lambda c: (abs(c - t["w"] // 3), c)):
                x = (t["x"] + cx) * PX
                spots += [(x, y - 16, x, y - 4), (x, y + 13, x, y + 25)]
        else:
            x = (t["x"] + mm["index"] * t["pitch"]) * PX
            for cy in sorted(range(1, t["h"] - 2), key=lambda c: (abs(c - 2 * t["h"] // 3), c)):
                y = (t["y"] + cy) * PX
                spots += [(x + 13, y - 12, x + 13, y), (x - L - 3, y - 12, x - L - 3, y)]
        pick = next((sp for sp in spots if boxes.fits((sp[0], sp[1], L, 14))), None)
        forced = pick is None
        if forced:
            pick = spots[0]
        boxes.add((pick[0], pick[1], L, 14))
        texts.append(f'<text x="{pick[2]}" y="{pick[3]}" font-size="12" font-weight="bold" fill="#4a4032" '
                     + ('data-forced="1" ' if forced else '')
                     + f'stroke="#f4efe3" stroke-width="3" paint-order="stroke">{escape(mm["name"])}</text>')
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
                texts.append(f'<text x="{tx}" y="{ty}" font-size="11" fill="#5d4e38" stroke="#f4efe3" stroke-width="2.5" '
                             f'paint-order="stroke">{escape(b["name"])}</text>')
                break
    out.extend(texts)
    out.append(f'<text x="8" y="{W + 26}" font-size="15" fill="#221c14">{escape(title)}　種子 {m["seed"]}'
               f'（重抽 {m["attempt"]} 次）　山在{ZH[m["mountain"]]}　坊 {sum(b["kind"] == "ward" for b in m["blocks"])}'
               f'　市 {len(m["market"])} 格　橋 {len(m["bridges"])}　城門 {sum(1 for g in m["gates"] if g["node"])}</text>')
    out.append("</svg>")
    return "\n".join(out)
