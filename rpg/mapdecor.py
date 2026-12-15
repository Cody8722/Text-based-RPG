"""地圖的畫面裝飾（顯示層）：坊裡的屋舍院落巷弄、鎮外的官道田地村落渡口、山形。

只從 mapgen 的地圖 dict 推出「怎麼畫」的幾何，給看圖工具（mapsvg）和網頁水墨頁（mapview → map.js）共用。
這些都不是世界裡的東西：不新增地點、不進存檔、不影響街道圖與時間；世界只認 mapgen 的地圖。
用自己的亂數 random.Random(f"mapdecor:{seed}")，同一張地圖畫出來一樣，但跟地圖亂數、世界亂數都分開。

座標一律是十分之一格（跟河道、坊的削角一樣），1 格＝10。
"""

from __future__ import annotations

import heapq
import math
import random

IN = 4          # 坊牆往內留多寬（十分之一格）
LANE = 4        # 巷子寬


def decorate(m: dict) -> dict:
    rng = random.Random(f"mapdecor:{m['seed']}:{m.get('attempt', 0)}")
    river_cells = _river_cells(m)
    out = {"blocks": {}, "lanes": {}}
    hs = sorted(b["height"] for b in m["blocks"])
    for b in m["blocks"]:
        if b["kind"] == "water":
            continue
        style = _style(m, b, hs)
        items, lanes = _block(m, b, style, rng)
        lanes = _crop_lanes(lanes, b.get("shape"))
        out["blocks"][b["id"]] = {"style": style, "items": items}
        out["lanes"][b["id"]] = lanes
    if m["town"].get("wall"):
        out["blocks"]["outer"] = {"style": "outer", "items": _outer(m, rng)}
        out["lanes"]["outer"] = []
    terr = _Terrain(m, river_cells)
    out["roads"] = _roads(m, terr)
    out["ferries"] = _ferries(m, terr, out["roads"], rng)
    out["fields"] = _fields(m, terr, out["roads"], rng)
    out["villages"] = _villages(m, terr, out["roads"], out["fields"], rng)
    out["mountains"] = _mountains(m, terr, rng)
    out["streams"] = _streams(m, terr, rng)
    out["river_w"] = _taper(m["river"]["w"])
    return out


def _taper(ws):
    """源頭那段河收細：前三成的點從細細一道慢慢放寬到原本的河寬，看得出是從山裡流出來的。"""
    k = max(2, len(ws) // 3)
    return [max(3, w * (25 + 75 * i // k) // 100) if i < k else w for i, w in enumerate(ws)]


def _streams(m, terr, rng):
    """山溪：從河的源頭、和上游幾處，沿著山谷（水往下流的路，倒著走）往山裡爬，畫成越上去越細的一道。

    水往哪流照粗格高度算最陡的下坡；倒著走就是往上游。只是畫面，不改河、不改地形。
    """
    n = terr.n
    hh = terr.h

    def down(c):
        x, y = c % n, c // n
        best, bi = hh[c], -1
        for dx in (-1, 0, 1):
            for dy in (-1, 0, 1):
                xx, yy = x + dx, y + dy
                if (dx or dy) and 0 <= xx < n and 0 <= yy < n and hh[yy * n + xx] < best:
                    best, bi = hh[yy * n + xx], yy * n + xx
        return bi

    ups = {}
    for c in range(n * n):
        d = down(c)
        if d >= 0:
            ups.setdefault(d, []).append(c)
    acc = [1] * (n * n)
    for c in sorted(range(n * n), key=lambda k: (hh[k], k), reverse=True):
        d = down(c)
        if d >= 0:
            acc[d] += acc[c]
    river = terr.river

    def climb(c, start, steps):
        pts = [start]
        seen = {c}
        for _ in range(steps):
            cand = [u for u in ups.get(c, []) if u not in seen and (u % n, u // n) not in river]
            if cand:
                c = max(cand, key=lambda u: (acc[u], -u))
            else:
                # 粗格上沒有流進來的格：往比這裡高、但高得最少的鄰格走（沿著谷底往上）
                x0, y0 = c % n, c // n
                up = [yy * n + xx for xx in (x0 - 1, x0, x0 + 1) for yy in (y0 - 1, y0, y0 + 1)
                      if 0 <= xx < n and 0 <= yy < n and yy * n + xx not in seen
                      and (xx, yy) not in river and hh[yy * n + xx] > hh[c]]
                if not up:
                    break
                c = min(up, key=lambda u: (hh[u], u))
            seen.add(c)
            x, y = terr.center(c % n, c // n)
            pts.append([x + rng.randint(-4, 4), y + rng.randint(-4, 4)])
        return pts

    def cell(x, y):
        return min(n - 1, max(0, int(y) // terr.f)) * n + min(n - 1, max(0, int(x) // terr.f))

    line = m["river"]["line"]
    out = []
    src = climb(cell(*line[0]), list(line[0]), 9)
    if len(src) >= 2:                                   # 源頭貼著地圖邊時，山溪只到圖邊
        out.append({"pts": _smooth(src, 2), "w": 3})
    # 上游的支流：河的前四成裡，找兩三處旁邊有山谷流進來的地方
    picks = list(range(len(line) // 12, len(line) * 2 // 5, max(1, len(line) // 15)))
    rng.shuffle(picks)
    for k in picks:
        if len(out) >= 4:
            break
        x, y = line[k]
        if terr.in_town(int(x) // terr.f, int(y) // terr.f, 30):
            continue
        c = cell(x, y)
        side = [u for u in ups.get(c, []) if (u % n, u // n) not in river and acc[u] >= 3]
        if not side:
            continue
        u = max(side, key=lambda v: (acc[v], -v))
        pts = climb(u, list(line[k]), 6)
        if len(pts) >= 3 and all(math.hypot(pts[-1][0] - o["pts"][-1][0], pts[-1][1] - o["pts"][-1][1]) > 40 for o in out):
            out.append({"pts": _smooth(pts, 2), "w": 2})
    return out


# ---------------------------------------------------------------- 坊裡

def _style(m, b, hs):
    """這個坊畫成什麼樣：看坊裡有什麼地點、地勢高低（高處的坊富、低處的坊擠）。"""
    if b["kind"] == "market":
        return "market"
    if b["kind"] == "open":
        return "open"
    here = {pid for pid, p in m["places"].items() if p["block"] == b["id"]}
    if "mansion" in here:
        return "rich"
    if "temple" in here:
        return "temple"
    if "yamen" in here:
        return "office"
    if here & {"den", "alley"}:
        return "poor"
    rank = hs.index(b["height"]) * 3 // max(1, len(hs))
    return ("poor", "common", "rich")[rank] if not here else "common"


def _block(m, b, style, rng):
    x, y, w, h = (v * 10 for v in b["rect"])
    L, T, R, B = x + IN, y + IN, x + w - IN, y + h - IN
    items, lanes = [], []
    special = {}
    for pid, p in sorted(m["places"].items()):
        if p["block"] == b["id"]:
            special[pid] = (p["xy"][0] * 10 + 5, p["xy"][1] * 10 + 5)

    def add(k, r):
        items.append({"k": k, "r": [int(r[0]), int(r[1]), max(1, int(r[2])), max(1, int(r[3]))]})

    shape = b.get("shape")
    if shape:
        # 被河削過的坊：只留形狀裡的屋與巷
        inner = add

        def add(k, r):                                   # noqa: F811
            x0, y0, w0, h0 = r
            pts = [(x0, y0)] if k == "tree" else [(x0, y0), (x0 + w0, y0), (x0, y0 + h0), (x0 + w0, y0 + h0)]
            if all(_inside(shape, px, py) for px, py in pts):
                inner(k, r)
    if style == "open":
        for _ in range(9):
            add("tree", (rng.randint(L + 3, R - 3), rng.randint(T + 3, B - 3), rng.randint(3, 5), 0))
        add("field", (L + 4, (T + B) // 2, R - L - 8, (B - T) // 2 - 4))
        return items, lanes
    if style == "market":
        # 市：幾排攤棚，中間是走道
        for k in range(4):
            yy = T + 4 + k * (B - T - 8) // 4
            lanes.append([L, yy + 9, R - L, 3])
            xx = L + 3
            while xx < R - 6:
                sw = rng.randint(5, 8)
                add("stall", (xx, yy, sw, 5))
                xx += sw + rng.randint(1, 2)
        return items, lanes
    if style in ("temple", "office"):
        # 中軸對稱：山門、正殿、後殿、兩廂；廟多樹，衙門前有空場
        cx = (L + R) // 2
        add("court", (L + 6, T + 4, R - L - 12, B - T - 8))
        add("big", (cx - 8, B - 12, 16, 5))                      # 門
        add("big", (cx - 12, T + 22, 24, 9))                     # 正殿
        add("big", (cx - 10, T + 8, 20, 7))                      # 後殿
        add("house", (L + 9, T + 21, 6, 14))
        add("house", (R - 15, T + 21, 6, 14))
        if style == "temple":
            for _ in range(8):
                side = rng.choice((L + 3, R - 3))
                add("tree", (side + rng.randint(-1, 1), rng.randint(T + 4, B - 4), rng.randint(2, 4), 0))
        lanes.append([cx - 2, B - 7, 4, 7])
        return items, lanes
    # 其他坊：照貧富分巷子，再一格一格填屋
    if style == "rich":
        cuts_x, cuts_y = [], [(T + B) // 2]
    elif style == "poor":
        cuts_x = [L + (R - L) // 3, L + 2 * (R - L) // 3]
        cuts_y = [T + (B - T) // 3, T + 2 * (B - T) // 3]
    else:
        cuts_x, cuts_y = [(L + R) // 2], [(T + B) // 2]
    lw = 3 if style == "poor" else LANE
    for cxl in cuts_x:
        jitter = rng.randint(-2, 2) if style == "poor" else 0
        lanes.append([cxl - lw // 2 + jitter, T, lw, B - T])
    for cyl in cuts_y:
        lanes.append([L, cyl - lw // 2, R - L, lw])
    xs = [L] + [c for c in cuts_x] + [R]
    ys = [T] + [c for c in cuts_y] + [B]
    for j in range(len(ys) - 1):
        for i in range(len(xs) - 1):
            cl, ct = xs[i] + (lw // 2 + 1 if i else 0), ys[j] + (lw // 2 + 1 if j else 0)
            cr, cb = xs[i + 1] - (lw // 2 + 1 if i < len(xs) - 2 else 0), ys[j + 1] - (lw // 2 + 1 if j < len(ys) - 2 else 0)
            spot = next((pid for pid, (px, py) in special.items() if cl - 3 <= px <= cr + 3 and ct - 3 <= py <= cb + 3), None)
            if spot:
                special.pop(spot)
                _compound(add, rng, cl, ct, cr, cb, spot)
            elif style == "rich":
                _courtyard(add, rng, cl, ct, cr, cb)
            elif style == "poor":
                _packed(add, rng, cl, ct, cr, cb)
            else:
                _row_houses(add, rng, cl, ct, cr, cb, facing="S" if j == 0 else "N")
    return items, lanes


def _crop_lanes(lanes, shape):
    """巷子碰到被河削掉的地方就斷掉：切成小段，只留落在坊裡的。"""
    if not shape:
        return lanes
    out = []
    for x, y, w, h in lanes:
        if w >= h:
            for k in range(0, w, 4):
                if _inside(shape, x + k + 2, y + h / 2):
                    out.append([x + k, y, min(4, w - k), h])
        else:
            for k in range(0, h, 4):
                if _inside(shape, x + w / 2, y + k + 2):
                    out.append([x, y + k, w, min(4, h - k)])
    return out


def _outer(m, rng):
    """城牆外凸、坊格外圈街以外的那一圈地：牆根下的菜園、零星的屋舍、樹，不留一圈空白。

    大街出城門那條路、河、城門口都空著。只是畫面，不是世界裡的地點。
    """
    t = m["town"]
    wall = t["wall"]
    G, pitch = t["grid"], t["pitch"]
    lo_x, hi_x = 10 * t["x"] + 5, 10 * (t["x"] + G * pitch) + 5
    lo_y, hi_y = 10 * t["y"] + 5, 10 * (t["y"] + G * pitch) + 5
    nodes = m["graph"]["nodes"]
    gates = [(10 * nodes[g["node"]]["xy"][0] + 5, 10 * nodes[g["node"]]["xy"][1] + 5) if g["node"]
             else (10 * g["xy"][0] + 5, 10 * g["xy"][1] + 5) for g in m["gates"]]
    vx = [10 * (t["x"] + mm["index"] * pitch) + 5 for mm in m["mains"] if mm["dir"] == "v"]
    hy = [10 * (t["y"] + mm["index"] * pitch) + 5 for mm in m["mains"] if mm["dir"] == "h"]
    rpts, rws = m["river"]["line"], m["river"]["w"]
    edges = list(zip(wall, wall[1:] + wall[:1]))

    def to_wall(x, y):
        best = 1e9
        for (x1, y1), (x2, y2) in edges:
            dx, dy = x2 - x1, y2 - y1
            L = dx * dx + dy * dy or 1
            u = max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / L))
            best = min(best, math.hypot(x - x1 - u * dx, y - y1 - u * dy))
        return best

    xs, ys = [p[0] for p in wall], [p[1] for p in wall]
    items = []
    for cy in range(min(ys) + 4, max(ys), 8):
        for cx in range(min(xs) + 4, max(xs), 8):
            if lo_x - 6 <= cx <= hi_x + 6 and lo_y - 6 <= cy <= hi_y + 6:
                continue                                   # 坊格裡（含外圈街）
            if not _inside(wall, cx, cy) or to_wall(cx, cy) < 6:
                continue
            if any(abs(cx - v) < 10 for v in vx) or any(abs(cy - v) < 10 for v in hy):
                continue                                   # 大街出城門的路
            if any(math.hypot(cx - gx, cy - gy) < 18 for gx, gy in gates):
                continue
            if any(math.hypot(cx - rx, cy - ry) < w / 2 + 9 for (rx, ry), w in zip(rpts, rws)):
                continue
            kind = rng.choices(["house", "field", "tree", None], [50, 30, 15, 5])[0]
            if kind == "house":
                w, h = rng.randint(5, 6), rng.randint(3, 5)
                items.append({"k": "house", "r": [cx - 3, cy - 3, w, h]})
            elif kind == "field":
                items.append({"k": "field", "r": [cx - 4, cy - 4, 7, 7]})
            elif kind == "tree":
                items.append({"k": "tree", "r": [cx + rng.randint(-2, 2), cy + rng.randint(-2, 2), rng.choice((2, 3)), 0]})
    return items


def _inside(poly, x, y) -> bool:
    inside = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            inside = not inside
    return inside


def _courtyard(add, rng, l, t, r, b):
    """院落：外牆一圈，北邊正房、東西廂房、南邊倒座，中間是院子，角落一兩棵樹。"""
    add("court", (l + 1, t + 1, r - l - 2, b - t - 2))
    w, h = r - l, b - t
    add("house", (l + 4, t + 3, w - 8, 6))
    add("house", (l + 3, t + 11, 5, h - 17))
    add("house", (r - 8, t + 11, 5, h - 17))
    add("house", (l + 6, b - 7, w - 12, 4))
    add("tree", (l + w // 2 + rng.randint(-4, 4), t + h // 2 + 2, 3, 0))


def _packed(add, rng, l, t, r, b):
    """擠的坊：小屋挨著小屋，大小不一，縫很窄。"""
    yy = t + 1
    while yy < b - 3:
        rh = min(b - yy - 1, rng.randint(4, 7))
        xx = l + 1
        while xx < r - 3:
            rw = min(r - xx - 1, rng.randint(3, 7))
            if rng.random() < 0.88:
                add("house", (xx, yy, rw, rh - 1))
            xx += rw + 1
        yy += rh + 1


def _row_houses(add, rng, l, t, r, b, facing):
    """一般的坊：臨巷一排屋，屋後是小院，院角偶爾一棵樹。"""
    depth = rng.randint(8, 11)
    xx = l + 1
    while xx < r - 4:
        rw = min(r - xx - 1, rng.randint(6, 9))
        if facing == "S":
            add("house", (xx, b - depth - 1, rw, depth))
        else:
            add("house", (xx, t + 1, rw, depth))
        xx += rw + 1
    # 後排小屋或院子
    if b - t > 2 * depth + 6:
        yy = t + 2 if facing == "S" else b - 8
        xx = l + 2
        while xx < r - 5:
            rw = rng.randint(4, 7)
            if rng.random() < 0.6:
                add("house", (xx, yy, min(rw, r - xx - 2), 5))
            xx += rw + rng.randint(2, 4)
    if rng.random() < 0.5:
        add("tree", (rng.randint(l + 3, max(l + 3, r - 3)), (t + b) // 2, 3, 0))


def _compound(add, rng, l, t, r, b, pid):
    """有招牌的地點：比一般屋大的一進院落（館子、客棧、藥鋪、武館……），武館院子空著練武。"""
    add("court", (l + 1, t + 1, r - l - 2, b - t - 2))
    w, h = r - l, b - t
    add("big", (l + 3, t + 3, w - 6, max(6, h // 3)))
    if pid == "dojo":
        add("yard", (l + 4, t + h // 3 + 5, w - 8, h - h // 3 - 9))
    else:
        add("house", (l + 3, t + h // 3 + 5, 6, h - h // 3 - 8))
        add("house", (r - 9, t + h // 3 + 5, 6, h - h // 3 - 8))
    if pid == "dock":
        add("yard", (l + 10, b - 8, w - 20, 5))


# ---------------------------------------------------------------- 鎮外

class _Terrain:
    def __init__(self, m, river_cells):
        self.n = m["coarse"]["n"]
        self.h = m["coarse"]["h"]
        self.f = m["size"] // self.n * 10           # 一個粗格幾個十分之一格
        lo, hi = min(self.h), max(self.h)
        self.lo, self.span = lo, max(1, hi - lo)
        t = m["town"]
        if t.get("wall"):
            xs, ys = [p[0] for p in t["wall"]], [p[1] for p in t["wall"]]
            self.town = (min(xs), min(ys), max(xs), max(ys))
        else:
            self.town = (t["x"] * 10, t["y"] * 10, (t["x"] + t["w"] + 1) * 10, (t["y"] + t["h"] + 1) * 10)
        self.river = {(x * 10 // self.f, y * 10 // self.f) for x, y in river_cells}

    def at(self, x, y):
        n = self.n
        return self.h[min(n - 1, max(0, y)) * n + min(n - 1, max(0, x))]

    def norm(self, x, y):
        return (self.at(x, y) - self.lo) / self.span

    def center(self, x, y):
        return (x * self.f + self.f // 2, y * self.f + self.f // 2)

    def in_town(self, x, y, pad=0):
        px, py = self.center(x, y)
        L, T, R, B = self.town
        return L - pad <= px <= R + pad and T - pad <= py <= B + pad


def _river_cells(m):
    """河道經過的格子（地圖格）。"""
    out = set()
    pts, ws = m["river"]["line"], m["river"]["w"]
    for (x1, y1), (x2, y2), w in zip(pts, pts[1:], ws):
        steps = max(1, int(math.hypot(x2 - x1, y2 - y1) // 4))
        for k in range(steps + 1):
            x, y = x1 + (x2 - x1) * k / steps, y1 + (y2 - y1) * k / steps
            out.add((int(x // 10), int(y // 10)))
    return out


def _roads(m, terr):
    """每個城門往外的路：官道、旁門一路走到地圖邊，上山門是走進山裡的小路。照地勢找最省力的走法。"""
    nodes = m["graph"]["nodes"]
    n = terr.n
    out = []
    for g in m["gates"]:
        if not g["node"]:
            continue
        gx, gy = nodes[g["node"]]["xy"]
        start = (gx * 10 // terr.f, gy * 10 // terr.f)
        dx, dy = {"N": (0, -1), "S": (0, 1), "W": (-1, 0), "E": (1, 0)}[g["side"]]
        start = (min(n - 1, max(0, start[0] + dx)), min(n - 1, max(0, start[1] + dy)))
        if g["to"] == "mountain":
            hi = sorted(terr.h)[len(terr.h) * 85 // 100]
            goal = {(x, y) for y in range(n) for x in range(n) if terr.at(x, y) >= hi}
        else:
            edge = {"N": [(x, 0) for x in range(n)], "S": [(x, n - 1) for x in range(n)],
                    "W": [(0, y) for y in range(n)], "E": [(n - 1, y) for y in range(n)]}[g["side"]]
            goal = set(edge)
        path = _cheapest(terr, start, goal, g["to"] == "mountain")
        if not path:
            continue
        pts = [list(nodes[g["node"]]["xy"])]
        pts = [[pts[0][0] * 10 + 5, pts[0][1] * 10 + 5]] + [list(terr.center(x, y)) for x, y in path]
        pts = _smooth(pts, 3)
        out.append({"to": g["to"], "kind": "trail" if g["to"] == "mountain" else "road", "pts": pts,
                    "cells": [list(c) for c in path]})
    return out


def _cheapest(terr, start, goal, uphill):
    n = terr.n
    dist = {start: 0}
    prev = {}
    pq = [(0, start)]
    while pq:
        d, cur = heapq.heappop(pq)
        if cur in goal:
            path = [cur]
            while path[-1] in prev:
                path.append(prev[path[-1]])
            return list(reversed(path))
        if d > dist[cur]:
            continue
        x, y = cur
        for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1)):
            nx, ny = x + dx, y + dy
            if not (0 <= nx < n and 0 <= ny < n) or terr.in_town(nx, ny, 5):
                continue
            step = 14 if dx and dy else 10
            slope = abs(terr.at(nx, ny) - terr.at(x, y)) * 100 // terr.span
            cost = step + slope * (2 if uphill else 6)
            if (nx, ny) in terr.river and (x, y) not in terr.river:
                cost += 120                     # 過河很貴：一條路最多過一次
            nd = d + cost
            if nd < dist.get((nx, ny), 1 << 60):
                dist[(nx, ny)] = nd
                prev[(nx, ny)] = cur
                heapq.heappush(pq, (nd, (nx, ny)))
    return None


def _smooth(pts, rounds):
    for _ in range(rounds):
        out = [pts[0]]
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            out.append([(3 * x1 + x2) // 4, (3 * y1 + y2) // 4])
            out.append([(x1 + 3 * x2) // 4, (y1 + 3 * y2) // 4])
        out.append(pts[-1])
        pts = out
    return pts


def _ferries(m, terr, roads, rng):
    """路過河的地方是渡口；沒有路過河，就在離鎮不遠、靠路的河邊擺一個。"""
    out = []
    for r in roads:
        cells = [tuple(c) for c in r["cells"]]
        for a, b in zip(cells, cells[1:]):
            if b in terr.river and a not in terr.river:
                out.append({"xy": list(terr.center(*b)), "road": r["to"]})
                break
    if not out:
        best = None
        line, ws = m["river"]["line"], m["river"]["w"]
        cut = len(line) // 8
        cands = [k for k in range(cut, len(line) - cut, 3)          # 河的兩頭不擺（源頭太細、出口在地圖邊）
                 if not terr.in_town(int(line[k][0] // terr.f), int(line[k][1] // terr.f), 60)]
        wide = [k for k in cands if ws[k] >= 14 and terr.in_town(int(line[k][0] // terr.f), int(line[k][1] // terr.f), 220)]
        for k in (wide or cands):
            x, y = line[k]
            cx, cy = int(x // terr.f), int(y // terr.f)
            d = min((abs(cx - c[0]) + abs(cy - c[1]) for r in roads for c in r["cells"]), default=99)
            if best is None or d < best[0]:
                best = (d, [x, y])
        if best:
            out.append({"xy": best[1], "road": None})
    # 渡口要知道河往哪個方向流，才畫得出橫過去的擺渡線
    pts = m["river"]["line"]
    for fe in out:
        k = min(range(len(pts)), key=lambda i: abs(pts[i][0] - fe["xy"][0]) + abs(pts[i][1] - fe["xy"][1]))
        a, b = pts[max(0, k - 2)], pts[min(len(pts) - 1, k + 2)]
        fe["xy"] = list(pts[k])
        fe["dir"] = [b[0] - a[0], b[1] - a[1]]
    return out


def _fields(m, terr, roads, rng):
    """田：鎮外靠河、靠路、地勢低平的地方。先撒幾個田頭，再往旁邊長成一片，每塊大小、壟向不同。"""
    n = terr.n
    road_cells = {tuple(c) for r in roads for c in r["cells"]}

    def ok(x, y):
        if not (0 <= x < n and 0 <= y < n) or terr.in_town(x, y, 15) or (x, y) in terr.river:
            return False
        slope = max(abs(terr.at(x + 1, y) - terr.at(x - 1, y)), abs(terr.at(x, y + 1) - terr.at(x, y - 1))) / terr.span
        return terr.norm(x, y) <= 0.48 and slope <= 0.08

    def near_water_or_road(x, y):
        return any((x + i, y + j) in terr.river or (x + i, y + j) in road_cells
                   for i in range(-3, 4) for j in range(-3, 4))

    seeds = [(x, y) for y in range(n) for x in range(n) if ok(x, y) and near_water_or_road(x, y)]
    rng.shuffle(seeds)
    taken, out = set(), []
    for sx, sy in seeds[:7]:
        patch = [(sx, sy)]
        frontier = [(sx, sy)]
        size = rng.randint(5, 12)
        while frontier and len(patch) < size:
            x, y = frontier.pop(rng.randrange(len(frontier)))
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                c = (x + dx, y + dy)
                if c not in patch and c not in taken and c not in road_cells and ok(*c) and rng.random() < 0.7:
                    patch.append(c)
                    frontier.append(c)
        for x, y in patch:
            if (x, y) in taken:
                continue
            taken.add((x, y))
            cx, cy = terr.center(x, y)
            s = terr.f // 2
            # 一個粗格切成一到兩塊，邊界錯開一點，看起來不像棋盤
            if rng.random() < 0.5:
                cut = rng.randint(-4, 4)
                parts = [[cx - s, cy - s, s + cut, 2 * s], [cx + cut, cy - s, s - cut, 2 * s]]
            else:
                parts = [[cx - s, cy - s, 2 * s, 2 * s]]
            for px, py, w, h in parts:
                out.append({"r": [px + 1, py + 1, max(3, w - 2), max(3, h - 2)], "rows": rng.choice(("h", "v")),
                            "wet": any((x + i, y + j) in terr.river for i in (-1, 0, 1) for j in (-1, 0, 1))})
    return out


def _villages(m, terr, roads, fields, rng):
    """零星村落：沿著路、離鎮有段距離、地平的地方，幾間屋加幾棵樹。"""
    out = []
    taken = []
    for r in roads:
        cells = r["cells"]
        for k in range(len(cells) // 2, len(cells)):
            x, y = cells[k]
            if terr.in_town(x, y, 70) or terr.norm(x, y) > 0.55 or (x, y) in terr.river:
                continue
            cx, cy = terr.center(x, y)
            if any(abs(cx - a) + abs(cy - b) < 120 for a, b in taken):
                continue
            ox = 14 if rng.random() < 0.5 else -14
            houses = []
            for _ in range(rng.randint(4, 7)):
                hx, hy = cx + ox + rng.randint(-12, 12), cy + rng.randint(-10, 10)
                houses.append([hx, hy, rng.randint(4, 6), rng.randint(3, 5)])
            trees = [[cx + ox + rng.randint(-16, 16), cy + rng.randint(-14, 14), rng.randint(2, 4), 0] for _ in range(4)]
            out.append({"xy": [cx + ox, cy], "houses": houses, "trees": trees})
            taken.append((cx, cy))
            break
        if len(out) >= 3:
            break
    return out


def _mountains(m, terr, rng):
    """山形：先沿著稜線（比左右或上下都高的格）由高往低擺，再在山坡上零星補幾座小的；鎮裡與鎮邊不畫。

    每座山的大小照那裡的高度與突出的程度，峰頭一到四個、高低不一，山脊有起伏，兩側長短不同。
    給的是畫好的外框點（pts，從左山腳到右山腳）與背光面（shades），兩種圖照同一份畫。
    """
    n, f = terr.n, terr.f
    cells = []
    for y in range(n):
        for x in range(n):
            v = terr.norm(x, y)
            if v < 0.5 or terr.in_town(x, y, 40):
                continue
            hv = terr.at(x, y)
            ridge = (hv >= terr.at(x - 1, y) and hv >= terr.at(x + 1, y)) or (hv >= terr.at(x, y - 1) and hv >= terr.at(x, y + 1))
            around = sum(terr.at(x + i, y + j) for i in (-2, 0, 2) for j in (-2, 0, 2)) / 9
            rel = (hv - around) / terr.span
            cells.append((not ridge, -hv, x, y, v, rel))
    cells.sort()
    placed = []
    out = []
    for slope, _, x, y, v, rel in cells:
        size = (1.0 + (v - 0.5) * 4.0 + max(0.0, rel) * 6) * f
        if slope:
            size *= 0.55
        size *= rng.uniform(0.75, 1.25)
        size = max(f * 0.8, min(f * 3.6, size))
        cx, cy = terr.center(x, y)
        cx += rng.randint(-f // 2, f // 2)
        cy += rng.randint(-f // 3, f // 3)
        gap = size * (1.05 if not slope else 1.8)
        if any(abs(cx - px) < gap * 1.1 and abs(cy - py) < gap * 0.5 for px, py, _ in placed):
            continue
        if slope and rng.random() < 0.85:
            continue
        placed.append((cx, cy, size))
        out.append(_one_mountain(rng, cx, cy, size, v))
    out.sort(key=lambda g: (g["y"], g["x"]))
    return out


def _one_mountain(rng, cx, cy, size, v):
    h = size * rng.uniform(0.7, 0.9)
    w = size * rng.uniform(1.8, 3.2)
    left, right = cx - w * rng.uniform(0.38, 0.62), None
    right = left + w
    k = 1 if size < 14 else rng.choice((1, 2, 2, 3, 3, 4))
    # 峰頭：位置在山寬的兩成到八成之間，主峰最高，其他的矮一些
    xs = sorted(rng.uniform(0.2, 0.8) for _ in range(k))
    main = rng.randrange(k)
    peaks = [(left + w * fx, cy - h * (1.0 if i == main else rng.uniform(0.5, 0.85))) for i, fx in enumerate(xs)]
    pts = [(left, cy)]
    shades = []

    def slope(a, b, jag):
        """a 到 b 之間補兩個點，往外或往內偏一點，山坡才不是一條直線。"""
        out = []
        for t in (0.35, 0.7):
            mx, my = a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            out.append((mx + rng.uniform(-jag, jag) * w, my + rng.uniform(-jag, jag * 0.6) * h))
        return out

    for i, pk in enumerate(peaks):
        pts += slope(pts[-1], pk, 0.025)
        pts.append(pk)
        nxt = peaks[i + 1] if i + 1 < len(peaks) else None
        if nxt:
            sad = ((pk[0] + nxt[0]) / 2 + rng.uniform(-0.03, 0.03) * w, max(pk[1], nxt[1]) + h * rng.uniform(0.12, 0.3))
            run = slope(pk, sad, 0.02) + [sad]
        else:
            run = slope(pk, (right, cy), 0.025) + [(right, cy)]
        # 背光面：峰頭往右下那一段坡，到山腳，再沿一條稍歪的線回到峰頭
        foot_x = run[-1][0] if not nxt else run[-1][0]
        shades.append([list(map(round, pk))] + [list(map(round, p)) for p in run] +
                      [[round(foot_x), round(cy)], [round(pk[0] + w * rng.uniform(0.03, 0.12)), round(cy)]])
        pts += run
    return {"x": int(cx), "y": int(cy), "w": int(w), "h": int(h), "v": round(v, 2),
            "pts": [[round(x), round(y)] for x, y in pts], "shades": shades}
