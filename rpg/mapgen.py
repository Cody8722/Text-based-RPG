"""城鎮地圖產生器：給一塊地形（或讓它自己長）、一個種子、一份城鎮規劃，長出一個有坊有市的鎮。

設計見 Claude Doc「青石鎮地圖與城鎮佈局設計」。這一支只產生地圖，還沒接進世界：
不讀也不寫 World，不碰 world.rng，所以標準碼（GOLDEN）不變。

規則
- 亂數只用一條從種子衍生的獨立亂數 `random.Random(f"map:{seed}")`；某一次沒過硬條件，就換
  `map:{seed}:1`、`map:{seed}:2`……重來（次數有上限），結果一樣可重現。
- 全部用整數算（高度 0～1023、噪聲用定點數），換機器、換 PYTHONHASHSEED 都長出同一個鎮；
  所有走訪 dict／set 的地方都先排序。
- 擲骰（橋、坊門、市、地點……）照全專案的規矩夾在 3～97%；硬條件（只有一個市、坊全部連得通、
  至少一座橋、城門在鎮邊、每個地點都擺上）是結構，不是機率：擲完不滿足就補上或重抽，並記進日誌。
- 不寫死青石鎮：地點與偏好來自 `spec`（青石鎮的在 content/townplan.py）；地形可以由呼叫端給
  （`terrain={"heights": [...], "size": n}`，例如之後大地圖切下來的一塊），沒給才自己用噪聲長。

步驟（每一步都寫日誌，`python -m rpg.cli mapgen --seed N --log` 印出來）
  1 噪聲高度  2 修地形（平滑、輕度侵蝕、填窪地）  3 河  4 選鎮址、排坊格  5 大街
  6 街道與橋  7 市  8 城門  9 坊門  10 擺地點  11 街道圖  12 硬條件檢查

輸出是一個只含 JSON 原生型別的 dict（見 generate 的說明），之後會原樣存進 world.map。
"""

from __future__ import annotations

import heapq
import random

MAP_VERSION = 1
SIZE = 64             # 高度格邊長（提案 64×64）
COARSE = 32           # 存給畫面用的粗格邊長
OCTAVES = 4           # fbm 疊幾層（提案 4 層）
BASE_PERIOD = 32      # 最低頻那層一個週期幾格
HMAX = 1023
MAX_ATTEMPTS = 24     # 重抽上限
RIVER_MIN_ACC = 40    # 上游匯進多少格才算河
RIVER_MIN_LEN = 40    # 主河至少多長（格）
STEEP = 150           # 一個坊裡高低差超過這個就太陡、整格變空地
WATER_FRAC = 34       # 一個坊有多少 % 的格子在河道（含兩岸一格）就整格變水面
MIN_WARDS = 9         # 能住人的坊至少幾格
BRIDGE_PCT = 55       # 每個跨河的候選橋位擲一次
GATE_SIDE_PCT = 50    # 坊的每一面擲一次要不要開坊門（至少一個）
EXTRA_GATE_PCT = 40   # 大街另外兩端要不要也開城門
WATER_GATE_PCT = 50   # 河碰到鎮邊的地方要不要有水門
MARKET_TWO_PCT = 50   # 市佔兩個坊格的機率
PLACE_CAP = 2         # 一個坊最多放幾個地點（市不算）
CELLS_PER_TICK = 5    # 走幾格街花一格時間（一個時辰 6 格；邊長存的是十分之一格）

FP = 1 << 12          # 噪聲的定點數
ZH = {"N": "北", "S": "南", "W": "西", "E": "東"}
DIRS = {"N": (0, -1), "S": (0, 1), "W": (-1, 0), "E": (1, 0)}
N4 = ((1, 0), (-1, 0), (0, 1), (0, -1))
N8 = ((1, 0), (-1, 0), (0, 1), (0, -1), (1, 1), (1, -1), (-1, 1), (-1, -1))


def roll(rng: random.Random, pct: int) -> bool:
    """跟 world.roll 一樣夾在 3～97%（地圖用自己的亂數）。"""
    return rng.randrange(100) < max(3, min(97, int(pct)))


def wpick(rng: random.Random, items: list, weights: list):
    """依整數權重抽一個；items 的順序要先排好（可重現）。"""
    total = sum(weights)
    r = rng.randrange(total)
    for it, wt in zip(items, weights):
        r -= wt
        if r < 0:
            return it
    return items[-1]


class MapGenError(RuntimeError):
    """重抽到上限還是沒長出合格的鎮。"""


class Log:
    """日誌：每一步做了什麼、重抽了幾次、為什麼。"""

    def __init__(self):
        self.lines: list[str] = []
        self.attempt = 0

    def __call__(self, step: str, msg: str):
        self.lines.append(f"[第{self.attempt + 1}次] {step}：{msg}")


class Reject(Exception):
    """這一次沒過，換下一個衍生種子。"""


# ---------------------------------------------------------------- 1 噪聲高度

def _fade(t: int) -> int:
    # 6t^5 − 15t^4 + 10t^3，t 在 [0, FP)
    return t * t * t * (t * (t * 6 - 15 * FP) + 10 * FP * FP) // (FP ** 4)


_GRAD = ((FP, 0), (-FP, 0), (0, FP), (0, -FP), (2896, 2896), (-2896, 2896), (2896, -2896), (-2896, -2896))


def _noise(perm: list, x: int, y: int) -> int:
    """定點數的 2D 梯度噪聲（柏林噪聲），輸入輸出都是 FP 為單位的整數。"""
    xi, yi = x >> 12, y >> 12
    xf, yf = x & (FP - 1), y & (FP - 1)
    u, v = _fade(xf), _fade(yf)

    def g(ix, iy, dx, dy):
        gx, gy = _GRAD[perm[(perm[ix & 255] + iy) & 255] & 7]
        return (gx * dx + gy * dy) >> 12

    n00 = g(xi, yi, xf, yf)
    n10 = g(xi + 1, yi, xf - FP, yf)
    n01 = g(xi, yi + 1, xf, yf - FP)
    n11 = g(xi + 1, yi + 1, xf - FP, yf - FP)
    a = n00 + ((n10 - n00) * u >> 12)
    b = n01 + ((n11 - n01) * u >> 12)
    return a + ((b - a) * v >> 12)


def _normalize(h: list) -> list:
    lo, hi = min(h), max(h)
    span = max(1, hi - lo)
    return [(v - lo) * HMAX // span for v in h]


def noise_heights(rng: random.Random, n: int, mountain: str) -> list:
    perm = list(range(256))
    rng.shuffle(perm)
    perm2 = perm + perm
    raw = [0] * (n * n)
    for o in range(OCTAVES):
        period = max(2, BASE_PERIOD >> o)
        amp = 1 << (OCTAVES - o)
        ox, oy = rng.randrange(256) * FP, rng.randrange(256) * FP
        # 格子取樣：每一欄、每一列的整數部分、小數部分與 fade 只算一次（結果跟逐點呼叫 _noise 相同）
        xs = [ox + x * FP // period for x in range(n)]
        ys = [oy + y * FP // period for y in range(n)]
        xcol = [((x >> 12) & 255, x & (FP - 1), _fade(x & (FP - 1))) for x in xs]
        for y in range(n):
            yy = ys[y]
            yi, yf = (yy >> 12) & 255, yy & (FP - 1)
            v = _fade(yf)
            row = y * n
            for x in range(n):
                xi, xf, u = xcol[x]
                pa, pb = perm2[xi], perm2[xi + 1]
                g00 = _GRAD[perm2[pa + yi] & 7]
                g10 = _GRAD[perm2[pb + yi] & 7]
                g01 = _GRAD[perm2[pa + yi + 1] & 7]
                g11 = _GRAD[perm2[pb + yi + 1] & 7]
                n00 = (g00[0] * xf + g00[1] * yf) >> 12
                n10 = (g10[0] * (xf - FP) + g10[1] * yf) >> 12
                n01 = (g01[0] * xf + g01[1] * (yf - FP)) >> 12
                n11 = (g11[0] * (xf - FP) + g11[1] * (yf - FP)) >> 12
                a = n00 + ((n10 - n00) * u >> 12)
                b = n01 + ((n11 - n01) * u >> 12)
                raw[row + x] += amp * (a + ((b - a) * v >> 12))
    base = _normalize(raw)
    # 整體坡度：山那一側高，給「上山」一個真的方向
    out = []
    for y in range(n):
        for x in range(n):
            d = {"N": n - 1 - y, "S": y, "W": n - 1 - x, "E": x}[mountain]   # 離山遠近（越大越近山）
            ramp = d * HMAX // (n - 1)
            out.append((base[y * n + x] * 50 + ramp * 50) // 100)
    return out


# ---------------------------------------------------------------- 2 修地形

def smooth(h: list, n: int) -> list:
    """3×3 高斯平滑，1-2-1 整數權重（拆成橫、直兩次；邊緣取最近的格）。"""
    tmp = [0] * (n * n)
    for y in range(n):
        r = y * n
        for x in range(n):
            tmp[r + x] = h[r + max(0, x - 1)] + 2 * h[r + x] + h[r + min(n - 1, x + 1)]
    out = [0] * (n * n)
    for y in range(n):
        up, dn, r = max(0, y - 1) * n, min(n - 1, y + 1) * n, y * n
        for x in range(n):
            out[r + x] = (tmp[up + x] + 2 * tmp[r + x] + tmp[dn + x]) // 16
    return out


def erode(h: list, n: int, rounds: int = 3, talus: int = 28) -> list:
    """輕度侵蝕：坡太陡就把一點高度往最低的鄰格推，幾輪就停（同步更新，跟走訪順序無關）。"""
    h = list(h)
    for _ in range(rounds):
        delta = [0] * (n * n)
        for y in range(n):
            for x in range(n):
                i = y * n + x
                best, bi = h[i], -1
                for dx, dy in N4:
                    xx, yy = x + dx, y + dy
                    if 0 <= xx < n and 0 <= yy < n and h[yy * n + xx] < best:
                        best, bi = h[yy * n + xx], yy * n + xx
                if bi >= 0 and h[i] - best > talus:
                    m = (h[i] - best - talus) // 3
                    delta[i] -= m
                    delta[bi] += m
        h = [a + b for a, b in zip(h, delta)]
    return h


def fill_depressions(h: list, n: int) -> list:
    """Priority-Flood（含 ε）：從地圖邊往內淹，窪地填到比出口高一點，水一定流得出地圖邊。"""
    h = list(h)
    seen = [False] * (n * n)
    pq = []
    for i in range(n * n):
        x, y = i % n, i // n
        if x in (0, n - 1) or y in (0, n - 1):
            seen[i] = True
            heapq.heappush(pq, (h[i], i))
    while pq:
        hc, i = heapq.heappop(pq)
        x, y = i % n, i // n
        for dx, dy in N4:
            xx, yy = x + dx, y + dy
            if 0 <= xx < n and 0 <= yy < n:
                j = yy * n + xx
                if not seen[j]:
                    seen[j] = True
                    if h[j] <= hc:
                        h[j] = hc + 1
                    heapq.heappush(pq, (h[j], j))
    return h


# ---------------------------------------------------------------- 3 河

def flow(h: list, n: int):
    """每格往哪流（最陡的 8 鄰格；流出地圖是 -1）、上游匯進幾格（水量）。"""
    down = [-1] * (n * n)
    for i in range(n * n):
        x, y = i % n, i // n
        best, bi = h[i], -1
        for dx, dy in N8:
            xx, yy = x + dx, y + dy
            if 0 <= xx < n and 0 <= yy < n:
                j = yy * n + xx
                if h[j] < best:
                    best, bi = h[j], j
        down[i] = bi
    acc = [1] * (n * n)
    for i in sorted(range(n * n), key=lambda k: (-h[k], k)):
        if down[i] >= 0:
            acc[down[i]] += acc[i]
    return down, acc


def main_river(down: list, acc: list, n: int) -> list:
    """一條主河（第 12 題：一條河一面山）：從水量最大的出海口往上游，每次走水量最大的那條支流。"""
    outs = [i for i in range(n * n) if down[i] < 0 and (i % n in (0, n - 1) or i // n in (0, n - 1))]
    if not outs:
        return []
    mouth = max(outs, key=lambda i: (acc[i], -i))
    up = {}
    for i in range(n * n):
        if down[i] >= 0:
            up.setdefault(down[i], []).append(i)
    line = [mouth]
    cur = mouth
    while True:
        ups = [j for j in up.get(cur, []) if acc[j] >= RIVER_MIN_ACC // 4]
        if not ups:
            break
        cur = max(ups, key=lambda j: (acc[j], -j))
        line.append(cur)
    line.reverse()     # 源頭 → 出口
    return line


# ---------------------------------------------------------------- 主程式

def generate(seed: int, spec: dict, terrain: dict | None = None, log: Log | None = None) -> dict:
    """長一個鎮。terrain 可給 {"size": n, "heights": [n*n 個 0～1023 整數], "mountain": "N|S|W|E"}。

    回傳（全部是 JSON 原生型別）：
      version, seed, attempt         地圖版本、種子、第幾次重抽才成功（0＝第一次）
      size, mountain                 高度格邊長、山在哪一側
      coarse                         {"n": 32, "h": [...]} 給畫面用的粗高度格
      river                          {"line": [[x, y], ...]（源頭→出口）, "acc": [...] 每點水量}
      town                           {"x", "y", "w", "h", "grid", "pitch"} 鎮的範圍（格）、坊格數、坊距
      blocks                         [{"id", "name", "ij", "rect": [x, y, w, h], "kind": ward|market|water|open,
                                       "cut": 被河切到一角, "gates": [節點 id], "height": 平均高度}]
      market                         市佔的坊 id
      mains                          [{"name", "dir": h|v, "index", "long": 是不是主幹}]
      gates                          [{"id", "node", "side": N|S|W|E, "to": road|mountain|other|water}]
      bridges                        [{"edge": 街段 id, "xy": [x, y]}]
      places                         {地點代號: {"block": 坊 id 或 None, "node": 節點 id, "xy": [x, y]}}
      graph                          {"nodes": {id: {"xy": [x, y], "kind": cross|mid|door|gate}},
                                      "edges": [[a, b, 長度（十分之一格）, kind]]}
    """
    log = log or Log()
    last = None
    for attempt in range(MAX_ATTEMPTS):
        log.attempt = attempt
        rng = random.Random(f"map:{seed}" if attempt == 0 else f"map:{seed}:{attempt}")
        try:
            m = _attempt(seed, spec, terrain, rng, log)
        except Reject as e:
            last = str(e)
            log("重抽", f"{e}，換下一個衍生種子 map:{seed}:{attempt + 1}")
            continue
        m["attempt"] = attempt
        log("完成", f"第 {attempt + 1} 次長成（重抽 {attempt} 次）")
        return m
    raise MapGenError(f"種子 {seed} 重抽 {MAX_ATTEMPTS} 次都沒長出合格的鎮；最後一次：{last}")


def _attempt(seed: int, spec: dict, terrain: dict | None, rng: random.Random, log: Log) -> dict:
    terrain = terrain or {}
    n = int(terrain.get("size", SIZE))
    mountain = terrain.get("mountain") or rng.choice(sorted(DIRS))
    # 1 噪聲高度
    if terrain.get("heights"):
        h = [max(0, min(HMAX, int(v))) for v in terrain["heights"]]
        if len(h) != n * n:
            raise ValueError("terrain.heights 的長度要是 size×size")
        log("噪聲高度", f"用呼叫端給的 {n}×{n} 地形，山在{ZH[mountain]}側")
    else:
        h = noise_heights(rng, n, mountain)
        log("噪聲高度", f"{n}×{n} 格 fbm {OCTAVES} 層，山在{ZH[mountain]}側")
    # 2 修地形
    h = smooth(h, n)
    h = erode(h, n)
    h = fill_depressions(h, n)
    log("修地形", "平滑、輕度侵蝕、填窪地完成")
    # 3 河
    down, acc = flow(h, n)
    line = main_river(down, acc, n)
    if len(line) < RIVER_MIN_LEN:
        raise Reject(f"主河只有 {len(line)} 格，太短（至少 {RIVER_MIN_LEN}）")
    river = set(line)
    bank = set()
    for i in line:
        x, y = i % n, i // n
        for dx, dy in N4:
            xx, yy = x + dx, y + dy
            if 0 <= xx < n and 0 <= yy < n:
                bank.add(yy * n + xx)
    bank |= river
    log("河", f"主河 {len(line)} 格，出口水量 {acc[line[-1]]}")

    # 4 選鎮址、排坊格
    G, B, S = int(spec["grid"]), int(spec["block"]), int(spec["street"])
    pitch = B + S
    T = G * pitch + S
    if T + 4 > n:
        raise ValueError("城鎮規劃比地形還大")
    x0, y0 = _pick_site(h, n, T, line, rng, log)
    town = {"x": x0, "y": y0, "w": T, "h": T, "grid": G, "pitch": pitch}

    def cell(x, y):
        return y * n + x

    blocks = []
    names = list(spec.get("ward_names") or [])
    rng.shuffle(names)
    for j in range(G):
        for i in range(G):
            bx, by = x0 + S + i * pitch, y0 + S + j * pitch
            cells = [cell(bx + dx, by + dy) for dy in range(B) for dx in range(B)]
            wet = sum(1 for c in cells if c in bank)
            hs = [h[c] for c in cells]
            kind = "ward"
            if wet * 100 >= WATER_FRAC * len(cells):
                kind = "water"
            elif max(hs) - min(hs) > STEEP:
                kind = "open"
            blocks.append({"id": f"b{i}{j}", "name": "", "ij": [i, j], "rect": [bx, by, B, B], "kind": kind,
                           "cut": 0 < wet and kind != "water", "gates": [], "height": sum(hs) // len(hs),
                           "_cells": cells, "_rough": max(hs) - min(hs)})
    wards = [b for b in blocks if b["kind"] == "ward"]
    log("坊格", f"{G}×{G} 格：能住人的 {len(wards)}、水面 {sum(b['kind'] == 'water' for b in blocks)}、"
               f"太陡變空地 {sum(b['kind'] == 'open' for b in blocks)}、被河削角 {sum(b['cut'] for b in blocks)}")
    if len(wards) < MIN_WARDS:
        raise Reject(f"能住人的坊只有 {len(wards)} 格（至少 {MIN_WARDS}）")

    # 6 街道（先算街段；大街要看街段）
    nodes: dict = {}
    segs = {}      # 街段 id → {"a", "b", "mid", "cells", "wet", "dir", "line", "index"}

    def cross_id(gx, gy):
        return f"x{gx}{gy}"

    for gy in range(G + 1):
        for gx in range(G + 1):
            nodes[cross_id(gx, gy)] = {"xy": [x0 + gx * pitch, y0 + gy * pitch], "kind": "cross"}
    for gy in range(G + 1):
        for gx in range(G):
            sid = f"h{gx}{gy}"
            xs = range(x0 + gx * pitch, x0 + (gx + 1) * pitch + 1)
            cs = [cell(x, y0 + gy * pitch) for x in xs]
            segs[sid] = {"a": cross_id(gx, gy), "b": cross_id(gx + 1, gy), "cells": cs, "dir": "h",
                         "line": gy, "pos": gx, "mid_xy": [x0 + gx * pitch + pitch // 2, y0 + gy * pitch]}
    for gx in range(G + 1):
        for gy in range(G):
            sid = f"v{gx}{gy}"
            ys = range(y0 + gy * pitch, y0 + (gy + 1) * pitch + 1)
            cs = [cell(x0 + gx * pitch, y) for y in ys]
            segs[sid] = {"a": cross_id(gx, gy), "b": cross_id(gx, gy + 1), "cells": cs, "dir": "v",
                         "line": gx, "pos": gy, "mid_xy": [x0 + gx * pitch, y0 + gy * pitch + pitch // 2]}
    pts = [(i % n, i // n) for i in line]
    for sid in sorted(segs):
        sg = segs[sid]
        sg["wet"] = sum(1 for c in sg["cells"] if c in river)
        sg["cross"] = _crossing(pts, sg, n)
        if sg["cross"]:
            sg["state"] = "bridge?"          # 河從街的一側穿到另一側：要有橋才過得去
        elif sg["wet"] > 3:
            sg["state"] = "drowned"          # 河順著這段街流：整段淹掉
        else:
            sg["state"] = "street"           # 河只擦過街邊

    # 5 大街：橫豎各挑一條，街段越完整、越靠中間越可能
    mains = []
    for d in ("h", "v"):
        lines = list(range(1, G))
        ws = []
        for ln in lines:
            ok = sum(1 for sg in segs.values() if sg["dir"] == d and sg["line"] == ln and sg["state"] != "drowned")
            center = G // 2 - abs(ln - G / 2)
            ws.append(1 + ok * ok + int(center * 2))
        ln = wpick(rng, lines, ws)
        mains.append({"dir": d, "index": ln})
    long_i = 0 if roll(rng, 50) else 1
    mn = spec.get("main_names") or {}
    for k, mm in enumerate(mains):
        mm["long"] = k == long_i
        mm["name"] = mn.get("long", "長街") if mm["long"] else mn.get(mm["dir"], "大街")
    main_seg = {sid for sid, sg in segs.items() if any(sg["dir"] == mm["dir"] and sg["line"] == mm["index"] for mm in mains)}
    log("大街", "、".join(f"{mm['name']}（{'東西' if mm['dir'] == 'h' else '南北'}向第{mm['index']}條）" for mm in mains))

    # 6 橋：每個跨河的候選橋位擲一次
    built, cands = [], []
    for sid in sorted(segs):
        sg = segs[sid]
        if sg["state"] == "bridge?":
            if roll(rng, BRIDGE_PCT + (20 if sid in main_seg else 0)):
                sg["state"] = "bridge"
                built.append(sid)
            else:
                cands.append(sid)
    log("橋", f"候選 {len(built) + len(cands)} 處，擲出 {len(built)} 座；淹在河裡的街段 "
             f"{sum(sg['state'] == 'drowned' for sg in segs.values())} 段")

    # 7 市：只有一個，依「貼大街、靠河、地平」加權擲
    feats = _block_features(blocks, segs, main_seg, line, n, G)
    pool = [b for b in blocks if b["kind"] == "ward"]
    ws = [(1 + 3 * feats[b["id"]]["main_street"] + 2 * feats[b["id"]]["riverside"] + 2 * feats[b["id"]]["flat"]) ** 2
          for b in pool]
    mk = wpick(rng, pool, ws)
    market = [mk["id"]]
    mk["kind"] = "market"
    if roll(rng, MARKET_TWO_PCT):
        i, j = mk["ij"]
        nb = [b for b in blocks if b["kind"] == "ward" and abs(b["ij"][0] - i) + abs(b["ij"][1] - j) == 1]
        if nb:
            b2 = wpick(rng, nb, [1 + feats[b["id"]]["main_street"] for b in nb])
            b2["kind"] = "market"
            market.append(b2["id"])
    log("市", f"{'、'.join(market)}（{len(market)} 格）")

    # 8 城門：大街碰到鎮邊的地方
    ends = []
    for mm in mains:
        if mm["dir"] == "h":
            ends += [("W", cross_id(0, mm["index"])), ("E", cross_id(G, mm["index"]))]
        else:
            ends += [("N", cross_id(mm["index"], 0)), ("S", cross_id(mm["index"], G))]
    opposite = {"N": "S", "S": "N", "W": "E", "E": "W"}
    gates = []
    m_side = mountain
    road_opts = [s for s, _ in ends if s != m_side]
    road_side = wpick(rng, road_opts, [3 if s == opposite[m_side] else 1 for s in road_opts])
    for side, cid in ends:
        if side == m_side:
            to = "mountain"
        elif side == road_side:
            to = "road"
        elif roll(rng, EXTRA_GATE_PCT):
            to = "other"
        else:
            continue
        dx, dy = DIRS[side]
        cx, cy = nodes[cid]["xy"]
        gid = f"gate{side}"
        nodes[gid] = {"xy": [cx + dx * 2, cy + dy * 2], "kind": "gate"}
        gates.append({"id": gid, "node": gid, "side": side, "to": to, "_cross": cid})
    # 水門：河碰到鎮邊
    edge_hits = _river_town_crossings(line, n, town)
    for side, xy in edge_hits:
        if roll(rng, WATER_GATE_PCT):
            gates.append({"id": f"water{side}", "node": None, "side": side, "to": "water", "xy": xy})
    log("城門", "、".join(f"{ZH[g['side']]}（{ {'road': '官道', 'mountain': '上山', 'other': '旁門', 'water': '水門'}[g['to']] }）"
                         for g in gates))

    # 9 坊門
    for b in blocks:
        if b["kind"] not in ("ward", "market"):
            continue
        i, j = b["ij"]
        sides = {"N": f"h{i}{j}", "S": f"h{i}{j + 1}", "W": f"v{i}{j}", "E": f"v{i + 1}{j}"}
        avail = [s for s in ("N", "E", "S", "W") if segs[sides[s]]["state"] != "drowned"]
        if not avail:
            b["kind"] = "open"
            log("坊門", f"{b['id']} 四面的街都淹在河裡，改成空地")
            continue
        if b["kind"] == "market":
            opened = avail
        else:
            opened = [s for s in avail if roll(rng, GATE_SIDE_PCT)]
            if not opened:
                opened = [rng.choice(avail)]
        b["gates"] = [f"m{sides[s]}" for s in opened]
        for s in opened:
            sid = sides[s]
            nodes.setdefault(f"m{sid}", {"xy": list(segs[sid]["mid_xy"]), "kind": "mid"})
    wards = [b for b in blocks if b["kind"] == "ward"]
    log("坊門", f"共 {sum(len(b['gates']) for b in blocks)} 個坊門")
    if len(wards) + len(market) < MIN_WARDS:
        raise Reject(f"開得了門的坊只剩 {len(wards)} 格")

    # 坊名
    for k, b in enumerate(b for b in blocks if b["kind"] in ("ward", "market")):
        b["name"] = (names[k] if k < len(names) else f"第{k + 1}") + "坊"

    # 10 擺地點
    places = _place_all(spec, blocks, feats, segs, mains, gates, nodes, market, line, n, rng, log, cross_id, G)

    # 11 街道圖（含補橋、檢查連通）
    edges = _build_edges(segs, nodes, blocks, places, gates, n)
    edges, bridges = _connect(edges, segs, cands, nodes, blocks, places, gates, n, rng, log, built)

    # 12 硬條件
    _check(blocks, market, bridges, gates, places, spec, town, nodes, edges)
    log("檢查", "只有一個市、坊全部連得通、至少一座橋、城門在鎮邊、地點都擺上")

    # 粗高度格
    c = COARSE
    f = n // c
    coarse = [sum(h[(y * f + dy) * n + x * f + dx] for dy in range(f) for dx in range(f)) // (f * f)
              for y in range(c) for x in range(c)]
    for b in blocks:
        b.pop("_cells", None)
        b.pop("_rough", None)
    for g in gates:
        g.pop("_cross", None)
    return {
        "version": MAP_VERSION,
        "seed": seed,
        "size": n,
        "mountain": mountain,
        "coarse": {"n": c, "h": [min(HMAX, v) for v in coarse]},
        "river": {"line": [[i % n, i // n] for i in line], "acc": [acc[i] for i in line]},
        "town": town,
        "blocks": blocks,
        "market": market,
        "mains": mains,
        "gates": gates,
        "bridges": bridges,
        "places": places,
        "graph": {"nodes": {k: nodes[k] for k in sorted(nodes)}, "edges": edges},
    }


def _crossing(pts, sg, n):
    """河在這段街上從一側穿到另一側的那一格（沒有就 None）。"""
    a, b = sg["cells"][0], sg["cells"][-1]
    if sg["dir"] == "h":
        Y, lo, hi = a // n, a % n, b % n
        side = [(y > Y) - (y < Y) for x, y in pts]
        along = [x for x, y in pts]
    else:
        Y, lo, hi = a % n, a // n, b // n
        side = [(x > Y) - (x < Y) for x, y in pts]
        along = [y for x, y in pts]
    last, last_k = 0, -1
    for k, sd in enumerate(side):
        if sd == 0:
            continue
        if last and sd != last:
            # 從 last_k 到 k 之間穿過街線；取穿過時落在街線上（或最接近）的那一格
            mid = [j for j in range(last_k + 1, k) if side[j] == 0] or [k]
            pos = along[mid[len(mid) // 2]]
            if lo < pos < hi:
                return [pos, Y] if sg["dir"] == "h" else [Y, pos]
        last, last_k = sd, k
    return None


def _pick_site(h, n, T, line, rng, log):
    """鎮址：河要從中間穿過（進出鎮界的兩側不同）、地要平，依分數加權擲。"""
    riv = [(i % n, i // n) for i in line]
    cands = []
    for y0 in range(2, n - T - 1, 2):
        for x0 in range(2, n - T - 1, 2):
            inside = [(x, y) for x, y in riv if x0 <= x < x0 + T and y0 <= y < y0 + T]
            if len(inside) < T // 2:
                continue
            cx, cy = x0 + T // 2, y0 + T // 2
            near = min(abs(x - cx) + abs(y - cy) for x, y in inside)
            if near > T // 4:
                continue
            sides = set()
            for x, y in (inside[0], inside[-1]):
                d = {"W": x - x0, "E": x0 + T - 1 - x, "N": y - y0, "S": y0 + T - 1 - y}
                sides.add(min(sorted(d), key=lambda s: d[s]))
            if len(sides) < 2:
                continue
            hs = [h[y * n + x] for y in range(y0, y0 + T, 3) for x in range(x0, x0 + T, 3)]
            rough = max(hs) - min(hs)
            cands.append((rough + near * 8, x0, y0))
    if not cands:
        raise Reject("找不到河從中間穿過、又夠平的鎮址")
    cands.sort()
    top = cands[:8]
    pick = wpick(rng, top, [(len(top) - k) ** 2 for k in range(len(top))])
    log("鎮址", f"候選 {len(cands)} 處，取最平的前 {len(top)} 處加權擲，落在 ({pick[1]}, {pick[2]})")
    return pick[1], pick[2]


def _block_features(blocks, segs, main_seg, line, n, G):
    """每個坊的特徵，0～4 的整數：高、低、靠河、貼大街、平。"""
    riv = [(i % n, i // n) for i in line]
    hs = sorted(b["height"] for b in blocks)
    span = max(1, hs[-1] - hs[0])
    out = {}
    for b in blocks:
        i, j = b["ij"]
        x, y, w, hh = b["rect"]
        sides = [f"h{i}{j}", f"h{i}{j + 1}", f"v{i}{j}", f"v{i + 1}{j}"]
        d = min(max(0, abs(rx - (x + w // 2)) - w // 2) + max(0, abs(ry - (y + hh // 2)) - hh // 2) for rx, ry in riv)
        high = (b["height"] - hs[0]) * 4 // span
        out[b["id"]] = {
            "high": high,
            "low": 4 - high,
            "riverside": 4 if d <= 2 else (2 if d <= 5 else 0),
            "bank": 4 if d <= 2 else 0,
            "main_street": 4 if any(s in main_seg for s in sides) else 0,
            "flat": 4 - min(4, b["_rough"] * 4 // STEEP),
        }
    return out


def _place_all(spec, blocks, feats, segs, mains, gates, nodes, market, line, n, rng, log, cross_id, G):
    places = {}
    byid = {b["id"]: b for b in blocks}
    road = next(g for g in gates if g["to"] == "road")
    road_xy = nodes[road["node"]]["xy"]
    mk_xy = [sum(byid[m]["rect"][0] + 3 for m in market) // len(market), sum(byid[m]["rect"][1] + 3 for m in market) // len(market)]
    used_cells: set = set()
    count: dict = {}
    riv = [(i % n, i // n) for i in line]

    def dist_blocks(b, xy):
        x, y, w, hh = b["rect"]
        return (abs(x + w // 2 - xy[0]) + abs(y + hh // 2 - xy[1])) // 7

    for p in spec["places"]:
        pid = p["id"]
        at = p["at"]
        if at == "market":
            b = byid[market[0]] if len(market) == 1 or pid == "market" else byid[rng.choice(market)]
            xy = _free_cell(b, used_cells, rng, None, n)
            places[pid] = {"block": b["id"], "node": f"door_{pid}", "xy": xy}
        elif at == "gate":
            places[pid] = {"block": None, "node": road["node"], "xy": list(road_xy)}
        elif at == "main":
            mm = next(m for m in mains if m["long"])
            mid = G // 2
            cid = cross_id(mid, mm["index"]) if mm["dir"] == "h" else cross_id(mm["index"], mid)
            places[pid] = {"block": None, "node": cid, "xy": list(nodes[cid]["xy"])}
        else:
            pool = [b for b in blocks if b["kind"] == "ward" and count.get(b["id"], 0) < PLACE_CAP
                    and all(feats[b["id"]].get(k, 0) > 0 for k in p.get("need", ()))]
            if not pool:
                raise Reject(f"{pid} 找不到合適又有空位的坊")
            ws = []
            for b in pool:
                f = dict(feats[b["id"]])
                f["near_market"] = max(0, 4 - dist_blocks(b, mk_xy))
                f["near_road_gate"] = max(0, 4 - dist_blocks(b, road_xy))
                s = 1 + sum(int(wt) * f.get(k, 0) for k, wt in sorted((p.get("prefer") or {}).items()))
                ws.append(s * s)
            b = wpick(rng, pool, ws)
            xy = _free_cell(b, used_cells, rng, riv if p.get("cell") == "river" else None, n)
            count[b["id"]] = count.get(b["id"], 0) + 1
            places[pid] = {"block": b["id"], "node": f"door_{pid}", "xy": xy}
        if places[pid]["node"].startswith("door_"):
            nodes[places[pid]["node"]] = {"xy": list(places[pid]["xy"]), "kind": "door"}
    log("擺地點", "、".join(f"{k}→{v['block'] or v['node']}" for k, v in places.items()))
    return places


def _free_cell(b, used, rng, riv, n):
    x, y, w, hh = b["rect"]
    inner = 0 if riv else 1      # 碼頭可以貼著坊牆（靠河那一邊）
    cells = [(x + dx, y + dy) for dy in range(inner, hh - inner) for dx in range(inner, w - inner)
             if (x + dx, y + dy) not in used]
    if riv:
        cells.sort(key=lambda c: (min(abs(c[0] - rx) + abs(c[1] - ry) for rx, ry in riv), c))
        c = cells[0]
    else:
        c = rng.choice(cells)
    used.add(c)
    return [c[0], c[1]]


def _build_edges(segs, nodes, blocks, places, gates, n):
    edges = []
    for sid in sorted(segs):
        sg = segs[sid]
        if sg["state"] not in ("street", "bridge"):
            continue
        kind = "bridge" if sg["state"] == "bridge" else "street"
        mid = f"m{sid}"
        if mid in nodes:
            half = len(sg["cells"]) - 1
            edges.append([sg["a"], mid, half * 5, kind])
            edges.append([mid, sg["b"], half * 5, kind])
        else:
            edges.append([sg["a"], sg["b"], (len(sg["cells"]) - 1) * 10, kind])
    # 坊裡的小巷：地點的門口連到這個坊的每個坊門
    byid = {b["id"]: b for b in blocks}
    for pid in sorted(places):
        p = places[pid]
        if not p["block"]:
            continue
        for g in byid[p["block"]]["gates"]:
            gx, gy = nodes[g]["xy"]
            edges.append([p["node"], g, (abs(gx - p["xy"][0]) + abs(gy - p["xy"][1])) * 10, "lane"])
    for g in gates:
        if g["node"]:
            edges.append([g["node"], g["_cross"], 20, "street"])
    edges.sort()
    return edges


def _components(edges, nodes):
    parent = {k: k for k in nodes}

    def find(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    for a, b, _, _ in edges:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    return find


def _must_reach(blocks, places, gates):
    need = []
    for b in blocks:
        need += b["gates"]
    need += [p["node"] for p in places.values()]
    need += [g["node"] for g in gates if g["node"]]
    return sorted(set(need))


def _connect(edges, segs, cands, nodes, blocks, places, gates, n, rng, log, built):
    """坊全部連得通、至少一座橋：擲完不滿足就把最能接回來的候選橋補上（硬條件，不是機率）。"""
    added = []
    while True:
        find = _components(edges, nodes)
        need = _must_reach(blocks, places, gates)
        groups: dict = {}
        for k in need:
            groups.setdefault(find(k), []).append(k)
        if len(groups) <= 1 and (built or added):
            break
        if not cands:
            raise Reject("街道圖斷成好幾塊（或一座橋都沒有），又沒有候選橋位可以補")
        big = max(groups, key=lambda r: (len(groups[r]), r))

        def gain(sid):
            sg = segs[sid]
            ends = [sg["a"], sg["b"]] + ([f"m{sid}"] if f"m{sid}" in nodes else [])
            roots = {find(k) for k in ends}
            if len(roots) == 1:
                return (0 if (built or added) else 1, sid)
            joined = sum(len(groups.get(r, [])) for r in sorted(roots))
            return (2 + (1 if big in roots else 0) + joined, sid)

        best = max(cands, key=gain)
        if gain(best)[0] == 0:
            raise Reject("街道圖斷成好幾塊，補橋也接不回來")
        cands.remove(best)
        segs[best]["state"] = "bridge"
        added.append(best)
        sg = segs[best]
        mid = f"m{best}"
        if mid in nodes:
            half = len(sg["cells"]) - 1
            edges += [[sg["a"], mid, half * 5, "bridge"], [mid, sg["b"], half * 5, "bridge"]]
        else:
            edges.append([sg["a"], sg["b"], (len(sg["cells"]) - 1) * 10, "bridge"])
        edges.sort()
    if added:
        log("補橋", f"擲完有坊過不了河或沒有橋，補上 {'、'.join(added)}（硬條件）")
    bridges = []
    for sid in sorted(set(built) | set(added)):
        sg = segs[sid]
        bridges.append({"edge": sid, "xy": list(sg["cross"]), "added": sid in added})
    return edges, bridges


def _river_town_crossings(line, n, town):
    x0, y0, T = town["x"], town["y"], town["w"]
    out = []
    prev_in = None
    for i in line:
        x, y = i % n, i // n
        cur = x0 <= x < x0 + T and y0 <= y < y0 + T
        if prev_in is not None and cur != prev_in:
            d = {"W": abs(x - x0), "E": abs(x0 + T - 1 - x), "N": abs(y - y0), "S": abs(y0 + T - 1 - y)}
            side = min(sorted(d), key=lambda s: d[s])
            if side not in [s for s, _ in out]:
                out.append((side, [x, y]))
        prev_in = cur
    return out


def _check(blocks, market, bridges, gates, places, spec, town, nodes, edges):
    if not market or any(b["kind"] == "market" and b["id"] not in market for b in blocks):
        raise Reject("市不只一個")
    if len(market) == 2:
        a, b = [next(x for x in blocks if x["id"] == m)["ij"] for m in market]
        if abs(a[0] - b[0]) + abs(a[1] - b[1]) != 1:
            raise Reject("市的兩格沒有相鄰")
    if not bridges:
        raise Reject("一座橋都沒有")
    find = _components(edges, nodes)
    need = _must_reach(blocks, places, gates)
    if len({find(k) for k in need}) != 1:
        raise Reject("坊沒有全部連得通")
    x0, y0, T = town["x"], town["y"], town["w"]
    for g in gates:
        if not g["node"]:
            continue
        x, y = nodes[g["node"]]["xy"]
        if x0 < x < x0 + T - 1 and y0 < y < y0 + T - 1:
            raise Reject("城門不在鎮邊")
    if not any(g["to"] == "road" for g in gates) or not any(g["to"] == "mountain" for g in gates):
        raise Reject("少了朝官道或朝山的城門")
    missing = [p["id"] for p in spec["places"] if p["id"] not in places]
    if missing:
        raise Reject(f"地點沒擺上：{'、'.join(missing)}")


def check(m: dict, spec: dict) -> list[str]:
    """給測試與 `mapgen --check` 用：重新檢查一張已經長好的地圖，回傳不合格的原因（空清單＝合格）。"""
    bad = []
    blocks = m["blocks"]
    if sum(1 for b in blocks if b["kind"] == "market") != len(m["market"]) or not 1 <= len(m["market"]) <= 2:
        bad.append("市的格數不對")
    if not m["bridges"]:
        bad.append("沒有橋")
    nodes = m["graph"]["nodes"]
    find = _components(m["graph"]["edges"], nodes)
    need = []
    for b in blocks:
        need += b["gates"]
        if b["kind"] in ("ward", "market") and not b["gates"]:
            bad.append(f"{b['id']} 沒有坊門")
    need += [p["node"] for p in m["places"].values()]
    need += [g["node"] for g in m["gates"] if g["node"]]
    if len({find(k) for k in need}) != 1:
        bad.append("街道圖不連通")
    t = m["town"]
    for g in m["gates"]:
        if g["node"]:
            x, y = nodes[g["node"]]["xy"]
            if t["x"] < x < t["x"] + t["w"] - 1 and t["y"] < y < t["y"] + t["h"] - 1:
                bad.append(f"城門 {g['id']} 不在鎮邊")
    for side in ("road", "mountain"):
        if not any(g["to"] == side for g in m["gates"]):
            bad.append(f"沒有朝{side}的城門")
    for p in spec["places"]:
        if p["id"] not in m["places"]:
            bad.append(f"{p['id']} 沒擺上")
    return bad


def travel_ticks(length_tenths: int) -> int:
    """一段路（十分之一格）要走幾格時間；第 3 支接進世界時用。"""
    return max(1, -(-length_tenths // (CELLS_PER_TICK * 10)))


def map_hash(m: dict) -> str:
    import hashlib
    import json

    return hashlib.sha256(json.dumps(m, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()[:16]
