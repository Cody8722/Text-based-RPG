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
import math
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
CANAL_W = (11, 17)    # 城裡河段的寬（十分之一格）：最窄～最寬
CANAL_MEANDER = 16    # 城裡河段左右擺動的幅度（十分之一格），路口附近只擺四分之一
CANAL_STEP = 45       # 多長擺一次
CANAL_ROUND = 25      # 轉角圓多大
BANK = 5              # 河岸再往外留多寬才是坊牆（十分之一格）
WATER_KEEP = 55       # 一個坊被河削掉後剩不到這麼多 %，整格變水面
APPROACH = 70         # 河在離城牆多遠（十分之一格）開始轉向河道口
MIN_WARDS = 9         # 能住人的坊至少幾格
BRIDGE_PCT = 55       # 每個跨河的候選橋位擲一次
GATE_SIDE_PCT = 50    # 坊的每一面擲一次要不要開坊門（至少一個）
EXTRA_GATE_PCT = 40   # 大街另外兩端要不要也開城門
WATER_GATE_PCT = 50   # 河碰到鎮邊的地方要不要有水門
MARKET_TWO_PCT = 50   # 市佔兩個坊格的機率
SITE_MARGIN = 5       # 鎮離地圖邊至少幾格（四周看得到地勢）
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


def _fbm(rng: random.Random, n: int, octaves: int, base_period: int) -> list:
    perm = list(range(256))
    rng.shuffle(perm)
    perm2 = perm + perm
    raw = [0] * (n * n)
    for o in range(octaves):
        period = max(2, base_period >> o)
        amp = 1 << (octaves - o)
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
    return raw


MOUNTAIN_FROM = 400   # 坡度（0～1024，往山那側越大）超過這裡開始隆起成山


def noise_heights(rng: random.Random, n: int, mountain: str) -> list:
    """低地是緩的 fbm 起伏；往山那一側先是緩坡，過了 MOUNTAIN_FROM 就隆起成有稜線的山。"""
    base = _normalize(_fbm(rng, n, OCTAVES, BASE_PERIOD))
    ridge_raw = _normalize(_fbm(rng, n, 3, 16))
    out = []
    for y in range(n):
        for x in range(n):
            i = y * n + x
            d = {"N": n - 1 - y, "S": y, "W": n - 1 - x, "E": x}[mountain]   # 越大越靠山
            r = d * 1024 // (n - 1)
            m = max(0, r - MOUNTAIN_FROM) * 1024 // (1024 - MOUNTAIN_FROM)
            m2 = m * m // 1024
            ridge = 1023 - abs(2 * ridge_raw[i] - 1023)          # 脊線：中間值最高
            mtn = m2 * (300 + ridge * 7 // 10) // 1024           # 山的高度隨脊線起伏
            out.append(base[i] * 28 // 100 + r * 22 // 100 + mtn * 110 // 100)
    return _normalize(out)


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


# ---------------------------------------------------------------- 河道曲線
# 河的格子路徑（沿最陡的方向走）只決定河「大致往哪流」；真正的河道是一條平滑、會彎、粗細有變化的曲線，
# 單位是十分之一格（格子 (x, y) 的中心是 (10x+5, 10y+5)）。之後的削角、橋、碼頭都照這條曲線算。

MEANDER = 26          # 河道左右擺動的幅度（十分之一格）
MEANDER_STEP = 90     # 多長擺一次（十分之一格）
RIVER_W = (10, 26)    # 河寬（十分之一格）：上游最細、下游最寬


def _chaikin(pts: list, rounds: int) -> list:
    for _ in range(rounds):
        out = [pts[0]]
        for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
            out.append(((3 * x1 + x2) // 4, (3 * y1 + y2) // 4))
            out.append(((x1 + 3 * x2) // 4, (y1 + 3 * y2) // 4))
        out.append(pts[-1])
        pts = out
    return pts


def _smooth_noise(rng: random.Random, length: int, step: int, amp: int) -> list:
    """沿著長度的一維平滑噪聲（控制點之間用 smoothstep 內插），回傳每個長度單位的值。"""
    k = length // step + 2
    ctl = [rng.randrange(-amp, amp + 1) for _ in range(k + 1)]
    out = []
    for s in range(length + 1):
        i, f = s // step, (s % step) * 1024 // step
        f = f * f * (3072 - 2 * f) // (1024 * 1024)
        out.append(ctl[i] + (ctl[i + 1] - ctl[i]) * f // 1024)
    return out


def river_curve(line: list, acc: list, n: int, rng: random.Random):
    """格子路徑 → 平滑、會彎的河道（點與每點的河寬，都是十分之一格）。"""
    raw = [(10 * (i % n) + 5, 10 * (i // n) + 5) for i in line]
    raw = raw[::5] + ([raw[-1]] if (len(raw) - 1) % 5 else [])
    pts = _chaikin(raw, 3)
    # 沿法線方向擺動：兩端（地圖邊）不動，中間擺得多
    lens = [0]
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        lens.append(lens[-1] + math.isqrt((x2 - x1) ** 2 + (y2 - y1) ** 2))
    total = max(1, lens[-1])
    wob = _smooth_noise(rng, total, MEANDER_STEP, MEANDER)
    out = []
    for k, (x, y) in enumerate(pts):
        a, b = pts[max(0, k - 1)], pts[min(len(pts) - 1, k + 1)]
        dx, dy = b[0] - a[0], b[1] - a[1]
        dl = max(1, math.isqrt(dx * dx + dy * dy))
        taper = min(lens[k], total - lens[k], 120) * 1024 // 120
        off = wob[lens[k]] * taper // 1024
        out.append((x - dy * off // dl, y + dx * off // dl))
    pts = _chaikin(out, 2)
    pts = pts[::2] + ([pts[-1]] if (len(pts) - 1) % 2 else [])     # 平滑後再疏一點，存檔不胖
    # 河寬：照水量（開根號）由細到粗，再加一點忽寬忽窄
    top = max(acc[i] for i in line)
    lens = [0]
    for (x1, y1), (x2, y2) in zip(pts, pts[1:]):
        lens.append(lens[-1] + math.isqrt((x2 - x1) ** 2 + (y2 - y1) ** 2))
    total = max(1, lens[-1])
    vary = _smooth_noise(rng, total, 90, 22)
    ws = []
    for k in range(len(pts)):
        i = line[min(len(line) - 1, lens[k] * (len(line) - 1) // total)]
        q = math.isqrt(acc[i] * 1024 * 1024 // top)            # 0～1024
        w = RIVER_W[0] + (RIVER_W[1] - RIVER_W[0]) * q // 1024
        ws.append(max(RIVER_W[0] - 2, w * (100 + vary[lens[k]]) // 100))
    return [[int(x), int(y)] for x, y in pts], ws


def _seg_dist2(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    l2 = dx * dx + dy * dy
    t = (px - ax) * dx + (py - ay) * dy
    if l2 == 0 or t <= 0:
        return (px - ax) ** 2 + (py - ay) ** 2
    if t >= l2:
        return (px - bx) ** 2 + (py - by) ** 2
    c = (px - ax) * dy - (py - ay) * dx
    return c * c // l2


def river_field(pts: list, ws: list, n: int, reach: int = 60) -> dict:
    """每一格中心到河岸的距離（十分之一格；≤0 表示在河裡），只算河附近 reach 以內的格子。"""
    best: dict = {}
    for k in range(len(pts) - 1):
        (ax, ay), (bx, by) = pts[k], pts[k + 1]
        half = max(ws[k], ws[k + 1]) // 2
        lo_x = max(0, (min(ax, bx) - half - reach) // 10)
        hi_x = min(n - 1, (max(ax, bx) + half + reach) // 10)
        lo_y = max(0, (min(ay, by) - half - reach) // 10)
        hi_y = min(n - 1, (max(ay, by) + half + reach) // 10)
        for y in range(lo_y, hi_y + 1):
            for x in range(lo_x, hi_x + 1):
                d = math.isqrt(_seg_dist2(10 * x + 5, 10 * y + 5, ax, ay, bx, by)) - half
                i = y * n + x
                if d <= reach and (i not in best or d < best[i]):
                    best[i] = d
    return best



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
        log("噪聲高度", f"{n}×{n} 格 fbm {OCTAVES} 層＋{ZH[mountain]}側隆起的山")
    # 2 修地形
    h = smooth(h, n)
    h = erode(h, n)
    h = fill_depressions(h, n)
    log("修地形", "平滑、輕度侵蝕、填窪地完成")
    # 3 河：格子路徑決定往哪流，河道是平滑會彎的曲線
    down, acc = flow(h, n)
    line = main_river(down, acc, n)
    if len(line) < RIVER_MIN_LEN:
        raise Reject(f"主河只有 {len(line)} 格，太短（至少 {RIVER_MIN_LEN}）")
    rpts, rws = river_curve(line, acc, n, rng)
    field = river_field(rpts, rws, n)
    river = {i for i, d in field.items() if d <= 0}
    log("河", f"主河 {len(line)} 格、曲線 {len(rpts)} 點，河寬 {min(rws) / 10:.1f}～{max(rws) / 10:.1f} 格")

    # 4 選鎮址、排坊格
    G, B, S = int(spec["grid"]), int(spec["block"]), int(spec["street"])
    pitch = B + S
    T = G * pitch + S
    if T + 4 > n:
        raise ValueError("城鎮規劃比地形還大")
    x0, y0 = _pick_site(h, n, T, pitch, rpts, mountain, rng, log)
    town = {"x": x0, "y": y0, "w": T, "h": T, "grid": G, "pitch": pitch}
    # 城裡的河整治成順著坊格的河道（佔一條街線，可能轉一個直角），坊不被河切開
    rpts, rws, canal = _canalize(rpts, rws, town, rng)
    field = river_field(rpts, rws, n)
    river = {i for i, d in field.items() if d <= 0}
    log("河道", f"從{ZH[canal['ends'][0][0]]}邊進、{ZH[canal['ends'][1][0]]}邊出，"
               + "、".join(f"{'南北' if d == 'v' else '東西'}向第{ln}條" for d, ln in canal["lines"]))

    def cell(x, y):
        return y * n + x

    blocks = []
    names = list(spec.get("ward_names") or [])
    rng.shuffle(names)
    for j in range(G):
        for i in range(G):
            bx, by = x0 + S + i * pitch, y0 + S + j * pitch
            cells = [cell(bx + dx, by + dy) for dy in range(B) for dx in range(B)]
            shape, kept_cells, kept = _bank_cut(bx, by, B, rpts, rws, n)
            kind = "ward" if kept >= WATER_KEEP * 1024 // 100 and kept_cells else "water"
            hs = [h[c] for c in (kept_cells or cells)]
            if kind == "ward" and max(hs) - min(hs) > STEEP:
                kind = "open"
            blocks.append({"id": f"b{i}{j}", "name": "", "ij": [i, j], "rect": [bx, by, B, B], "kind": kind,
                           "cut": shape is not None and kind != "water", "shape": shape if kind != "water" else None,
                           "gates": [], "height": sum(hs) // len(hs),
                           "_cells": kept_cells or cells, "_rough": max(hs) - min(hs)})
    wards = [b for b in blocks if b["kind"] == "ward"]
    log("坊格", f"{G}×{G} 格：能住人的 {len(wards)}、水面 {sum(b['kind'] == 'water' for b in blocks)}、"
               f"太陡變空地 {sum(b['kind'] == 'open' for b in blocks)}、被河削角 {sum(b['cut'] for b in blocks)}")
    if len(wards) < MIN_WARDS:
        raise Reject(f"能住人的坊只有 {len(wards)} 格（至少 {MIN_WARDS}）")

    # 6 街道（先算街段；大街要看街段）
    nodes: dict = {}
    segs = {}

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
    # 河道佔的街段整段是水；河道經過的路口，往「+」那側（東、南）的街段要有橋才過得去
    for sid in sorted(segs):
        sg = segs[sid]
        sg["wet"] = sum(1 for c in sg["cells"] if c in river)
        sg["state"], sg["cross"], sg["at"] = "street", None, None
        if sid in canal["seg_ids"]:
            sg["state"] = "drowned"
    for gx, gy in canal["nodes"]:
        d = canal["node_dir"][(gx, gy)]
        sid = f"h{gx}{gy}" if d == "v" else f"v{gx}{gy}"
        if sid in segs and segs[sid]["state"] == "street":
            nx_, ny_ = nodes[cross_id(gx, gy)]["xy"]
            # 橋架在河真正橫過這條街的地方（河在路口附近會偏開一點）
            cx_, cy_ = 10 * nx_ + 5, 10 * ny_ + 5
            close = [(x, y) for x, y in rpts if abs(x - cx_) <= 30 and abs(y - cy_) <= 30]
            if d == "v":
                bx_ = min(close, key=lambda p: (abs(p[1] - cy_), p))[0] if close else cx_
                where = [bx_ // 10, ny_]
            else:
                by_ = min(close, key=lambda p: (abs(p[0] - cx_), p))[1] if close else cy_
                where = [nx_, by_ // 10]
            segs[sid]["state"], segs[sid]["cross"], segs[sid]["at"] = "bridge?", where, "a"

    edge_hits = [(side, [x0 + gx * pitch, y0 + gy * pitch]) for side, (gx, gy) in canal["ends"]]

    # 5 大街：橫豎各挑一條，街段越完整、越靠中間越可能；街口碰到河出入鎮的地方就不選
    mains = []
    for d in ("h", "v"):
        lines = list(range(1, G))
        ws = []
        for ln in lines:
            ok = sum(1 for sg in segs.values() if sg["dir"] == d and sg["line"] == ln and sg["state"] != "drowned")
            center = G // 2 - abs(ln - G / 2)
            wt = 1 + ok * ok + int(center * 2)
            pos = (x0 if d == "v" else y0) + ln * pitch
            if (d, ln) in canal["lines"]:
                wt = 0                          # 河道佔掉的街線不當大街
            ws.append(wt)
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
    feats = _block_features(blocks, main_seg, field, n)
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
    # 水門：河碰到鎮邊的地方；離城門太近就不另開（擠在同一角）
    for side, xy in edge_hits:
        near_gate = any(g["side"] == side and abs(nodes[g["node"]]["xy"][0] - xy[0]) + abs(nodes[g["node"]]["xy"][1] - xy[1]) < 8
                        for g in gates if g["node"])
        if not near_gate and roll(rng, WATER_GATE_PCT):
            gates.append({"id": f"water{side}", "node": None, "side": side, "to": "water", "xy": xy})
    # 城門的名字：同一個鎮裡同類的門不只一個，就在前面加方位（北水門、南水門），不讓兩個門同名
    word = {"road": "官道", "mountain": "上山", "other": "旁門", "water": "水門"}
    for g in gates:
        same = sum(1 for o in gates if o["to"] == g["to"])
        g["name"] = (ZH[g["side"]] + word[g["to"]]) if same > 1 else word[g["to"]]
    log("城門", "、".join(f"{ZH[g['side']]}（{g['name']}）" for g in gates))

    town["wall"] = _wall(town, h, n, field, gates, nodes, mains, mountain, rng)
    log("城牆", f"{len(town['wall'])} 個轉折")

    # 9 坊門：街段沒淹掉、而且那一面的牆中間沒被河削掉才能開
    for b in blocks:
        if b["kind"] not in ("ward", "market"):
            continue
        i, j = b["ij"]
        sides = {"N": f"h{i}{j}", "S": f"h{i}{j + 1}", "W": f"v{i}{j}", "E": f"v{i + 1}{j}"}
        bx, by = b["rect"][0], b["rect"][1]
        mids = {"N": (bx * 10 + B * 5, by * 10 + 3), "S": (bx * 10 + B * 5, (by + B) * 10 - 3),
                "W": (bx * 10 + 3, by * 10 + B * 5), "E": ((bx + B) * 10 - 3, by * 10 + B * 5)}
        avail = [s for s in ("N", "E", "S", "W") if segs[sides[s]]["state"] != "drowned"
                 and (b["shape"] is None or _inside(b["shape"], *mids[s]))]
        if not avail:
            b["kind"] = "open"
            log("坊門", f"{b['id']} 四面不是淹在河裡就是被河削掉，改成空地")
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
    places = _place_all(spec, blocks, feats, mains, gates, nodes, market, field, n, rng, log, cross_id, G)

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
        "river": {"line": rpts, "w": rws},
        "town": town,
        "blocks": blocks,
        "market": market,
        "mains": mains,
        "gates": gates,
        "bridges": bridges,
        "places": places,
        "graph": {"nodes": {k: nodes[k] for k in sorted(nodes)}, "edges": edges},
    }



def _bank_cut(bx, by, B, rpts, rws, n):
    """被河彎進來的坊照河岸削掉一塊：坊的每一面往內退到離河岸 BANK 以外，退多少照那一段河實際彎到哪裡。

    回傳 (形狀, 留下的格子, 留下的面積比例×1024)；河沒碰到時形狀是 None、留下全部。
    """
    L, T, R, Bt = bx * 10, by * 10, (bx + B) * 10, (by + B) * 10
    pad = 40
    near = [k for k, (x, y) in enumerate(rpts) if L - pad <= x <= R + pad and T - pad <= y <= Bt + pad]
    cells = [(bx + dx, by + dy) for dy in range(B) for dx in range(B)]
    whole = [c[1] * n + c[0] for c in cells]
    if not near:
        return None, whole, 1024
    segs = [(rpts[k], rpts[k + 1], max(rws[k], rws[k + 1]) // 2) for k in near if k + 1 < len(rpts)]

    def clear(x, y):
        for (ax, ay), (qx, qy), half in segs:
            if math.isqrt(_seg_dist2(x, y, ax, ay, qx, qy)) < half + BANK:
                return False
        return True

    # 坊裡每 3 個十分之一格取一點，看離河岸夠不夠遠；只留最大的一塊（河把一角切開時，那一小角也不要，免得留殘塊）
    g = 3
    m = B * 10 // g + 1
    ok = [[clear(L + i * g, T + j * g) for i in range(m)] for j in range(m)]
    if all(all(r) for r in ok):
        return None, whole, 1024
    comp = [[0] * m for _ in range(m)]
    best, label = (0, 0), 0
    for j in range(m):
        for i in range(m):
            if ok[j][i] and not comp[j][i]:
                label += 1
                stack, size = [(i, j)], 0
                comp[j][i] = label
                while stack:
                    a, b_ = stack.pop()
                    size += 1
                    for da, db in ((1, 0), (-1, 0), (0, 1), (0, -1)):
                        u, v = a + da, b_ + db
                        if 0 <= u < m and 0 <= v < m and ok[v][u] and not comp[v][u]:
                            comp[v][u] = label
                            stack.append((u, v))
                best = max(best, (size, -label))
    main = -best[1]

    # 沿著留下那一塊的邊走一圈（Moore 鄰點追蹤），得到有順序的外框
    def inside_main(i, j):
        return 0 <= i < m and 0 <= j < m and comp[j][i] == main

    start = next((i, j) for j in range(m) for i in range(m) if comp[j][i] == main)
    ring = [(-1, -1), (0, -1), (1, -1), (1, 0), (1, 1), (0, 1), (-1, 1), (-1, 0)]
    cur, back = start, (start[0] - 1, start[1])
    outline = [start]
    for _ in range(4 * m * m):
        k0 = ring.index((back[0] - cur[0], back[1] - cur[1]))
        nxt = None
        for s_ in range(1, 9):
            dx, dy = ring[(k0 + s_) % 8]
            cand = (cur[0] + dx, cur[1] + dy)
            if inside_main(*cand):
                pdx, pdy = ring[(k0 + s_ - 1) % 8]
                back = (cur[0] + pdx, cur[1] + pdy)
                nxt = cand
                break
        if nxt is None or nxt == start:
            break
        cur = nxt
        outline.append(cur)
    pts = [[L + i * g, T + j * g] for i, j in outline]
    # 河岸那幾段抹圓（貼著坊原本四邊的點不動，坊角保持方正）
    edge = [p[0] in (L, R) or p[1] in (T, Bt) for p in pts]
    for _ in range(3):
        sm = []
        for k, p in enumerate(pts):
            if edge[k]:
                sm.append(p)
                continue
            a_, c_ = pts[k - 1], pts[(k + 1) % len(pts)]
            sm.append([(a_[0] + 2 * p[0] + c_[0]) // 4, (a_[1] + 2 * p[1] + c_[1]) // 4])
        pts = sm
    slim = []
    for p in pts:
        if len(slim) >= 2:
            (x1, y1), (x2, y2) = slim[-2], slim[-1]
            if (x2 - x1) * (p[1] - y2) == (y2 - y1) * (p[0] - x2):
                slim[-1] = p
                continue
        if not slim or p != slim[-1]:
            slim.append(p)
    area = abs(sum(x1 * y2 - x2 * y1 for (x1, y1), (x2, y2) in zip(slim, slim[1:] + slim[:1])))
    kept = area * 1024 // (2 * (B * 10) ** 2)
    keep = [c[1] * n + c[0] for c in cells if _inside(slim, c[0] * 10 + 5, c[1] * 10 + 5)]
    return slim, keep, kept


def _wall(town, h, n, field, gates, nodes, mains, mountain, rng):
    """城牆外形：坊格不動，城牆在外圍依地勢往外凸、往內收（離坊格 1～3 格），靠山、貼河、陡的轉角切角。

    城門那一點城牆一定經過門（離坊格 2 格），水門那一點貼著坊格（1 格）。回傳多邊形（十分之一格）。
    """
    x0, y0, T, G, pitch = town["x"], town["y"], town["w"], town["grid"], town["pitch"]
    pos = [10 * (x0 + g * pitch) + 5 for g in range(G + 1)]
    posy = [10 * (y0 + g * pitch) + 5 for g in range(G + 1)]

    def xL(o):
        return pos[0] - 10 * o

    def xR(o):
        return pos[G] + 10 * o

    def yT(o):
        return posy[0] - 10 * o

    def yB(o):
        return posy[G] + 10 * o

    def hc(cx, cy):
        cx, cy = min(n - 1, max(0, cx)), min(n - 1, max(0, cy))
        return h[cy * n + cx]

    out_dir = {"N": (0, -1), "S": (0, 1), "W": (-1, 0), "E": (1, 0)}
    fixed = {}
    for g in gates:
        if g["node"]:
            cx_, cy_ = nodes[g["node"]]["xy"]
            k = min(range(G + 1), key=lambda i: abs((pos if g["side"] in "NS" else posy)[i] - (10 * (cx_ if g["side"] in "NS" else cy_) + 5)))
            fixed[(g["side"], k)] = 2
        else:
            wx, wy = g["xy"]
            k = min(range(G + 1), key=lambda i: abs((pos if g["side"] in "NS" else posy)[i] - (10 * (wx if g["side"] in "NS" else wy) + 5)))
            fixed[(g["side"], k)] = 1
    off = {}
    for side in ("N", "E", "S", "W"):
        dx, dy = out_dir[side]
        row = []
        for k in range(G + 1):
            if (side, k) in fixed:
                row.append(fixed[(side, k)])
                continue
            # 牆外 3 格的地：平、低就往外凸；陡、靠山、貼河就收在坊格邊
            if side in "NS":
                cx_, cy_ = pos[k] // 10, (y0 if side == "N" else y0 + T) + dy * 3
            else:
                cx_, cy_ = (x0 if side == "W" else x0 + T) + dx * 3, posy[k] // 10
            slope = abs(hc(cx_ + dx, cy_ + dy) - hc(cx_, cy_)) + abs(hc(cx_ + dy, cy_ + dx) - hc(cx_ - dy, cy_ - dx))
            wet = field.get(min(n - 1, max(0, cy_)) * n + min(n - 1, max(0, cx_)), 99) <= 10
            if wet or side == mountain or slope > STEEP // 2:
                row.append(1)
            else:
                row.append(wpick(rng, [1, 2, 3], [2, 3, 2]))
        off[side] = row

    def corner(cx, cy, ix, iy, oa, ob, mtn):
        """一個轉角：要不要切角。ix, iy 是往鎮裡的方向；順時針走，先到的那一點在前。"""
        rough = mtn or any(field.get(min(n - 1, max(0, cy // 10 + j)) * n + min(n - 1, max(0, cx // 10 + i)), 99) <= 15
                                           for i in (-2, 0, 2) for j in (-2, 0, 2))
        if rough or roll(rng, 35):
            c = rng.randint(8, 10 * (oa + ob) - 6)   # 切角不切到外圈街的轉角
            return [[cx, cy + iy * c], [cx + ix * c, cy]] if ix * iy > 0 else [[cx + ix * c, cy], [cx, cy + iy * c]]
        return [[cx, cy]]

    oN, oE, oS, oW = off["N"], off["E"], off["S"], off["W"]
    poly = []
    poly += corner(xL(oW[0]), yT(oN[0]), 1, 1, oW[0], oN[0], mountain in "NW")
    poly += [[pos[k], yT(oN[k])] for k in range(1, G)]
    poly += corner(xR(oE[0]), yT(oN[G]), -1, 1, oE[0], oN[G], mountain in "NE")
    poly += [[xR(oE[k]), posy[k]] for k in range(1, G)]
    poly += corner(xR(oE[G]), yB(oS[G]), -1, -1, oE[G], oS[G], mountain in "SE")
    poly += [[pos[k], yB(oS[k])] for k in range(G - 1, 0, -1)]
    poly += corner(xL(oW[G]), yB(oS[0]), 1, -1, oW[G], oS[0], mountain in "SW")
    poly += [[xL(oW[k]), posy[k]] for k in range(G - 1, 0, -1)]
    return poly


def _canalize(rpts: list, rws: list, town: dict, rng: random.Random):
    """把河在城裡的那一段整治成順著坊格的河道。

    河道佔一條街線（從河進城那一邊走到出城那一邊；進出在相鄰兩邊就轉一個直角），
    城外的河在離城牆 APPROACH 的地方開始轉向河道口。回傳新的河道點、河寬，跟河道佔了哪些街線、街段、路口。
    """
    x0, y0, T, G, pitch = town["x"], town["y"], town["w"], town["grid"], town["pitch"]
    L, R, Tp, Bt = 10 * x0, 10 * (x0 + T), 10 * y0, 10 * (y0 + T)
    idx = [k for k, (x, y) in enumerate(rpts) if L <= x < R and Tp <= y < Bt]

    def side_of(x, y):
        d = {"W": x - L, "E": R - x, "N": y - Tp, "S": Bt - y}
        return min(sorted(d), key=lambda s: d[s])

    def X(g):
        return 10 * (x0 + g * pitch) + 5

    def Y(g):
        return 10 * (y0 + g * pitch) + 5

    def nearest(v, f):
        return min(range(1, G), key=lambda g: (abs(f(g) - v), g))

    s1, s2 = side_of(*rpts[idx[0]]), side_of(*rpts[idx[-1]])
    ins = [rpts[k] for k in idx]
    wall = {"N": 0, "W": 0, "S": G, "E": G}
    if {s1, s2} == {"N", "S"}:
        gx = nearest(sum(p[0] for p in ins) // len(ins), X)
        path = [(gx, g) for g in (range(G + 1) if s1 == "N" else range(G, -1, -1))]
    elif {s1, s2} == {"W", "E"}:
        gy = nearest(sum(p[1] for p in ins) // len(ins), Y)
        path = [(g, gy) for g in (range(G + 1) if s1 == "W" else range(G, -1, -1))]
    elif s1 in ("N", "S"):
        gx, gy = nearest(ins[0][0], X), nearest(ins[-1][1], Y)
        a, b = wall[s1], wall[s2]
        path = [(gx, g) for g in (range(a, gy + 1) if a < gy else range(a, gy - 1, -1))]
        path += [(g, gy) for g in (range(gx + 1, b + 1) if b > gx else range(gx - 1, b - 1, -1))]
    else:
        gy, gx = nearest(ins[0][1], Y), nearest(ins[-1][0], X)
        a, b = wall[s1], wall[s2]
        path = [(g, gy) for g in (range(a, gx + 1) if a < gx else range(a, gx - 1, -1))]
        path += [(gx, g) for g in (range(gy + 1, b + 1) if b > gy else range(gy - 1, b - 1, -1))]
    seg_ids, lines, node_dir = set(), set(), {}
    for (ax, ay), (bx, by) in zip(path, path[1:]):
        d = "v" if ax == bx else "h"
        seg_ids.add(f"v{ax}{min(ay, by)}" if d == "v" else f"h{min(ax, bx)}{ay}")
        lines.add((d, ax if d == "v" else ay))
        for nd in ((ax, ay), (bx, by)):
            node_dir.setdefault(nd, set()).add(d)
    corner = [nd for nd, ds in node_dir.items() if len(ds) > 1]
    nodes = [nd for nd in path if nd not in corner]
    node_dir = {nd: next(iter(ds)) for nd, ds in node_dir.items() if nd not in corner}

    # 河道的幾何：沿著那條街線走，但左右擺動、忽寬忽窄（路口附近擺得少，好架橋；兩個路口中間擺得多），轉角是圓的
    out_dir = {"N": (0, -1), "S": (0, 1), "W": (-1, 0), "E": (1, 0)}
    geo = [(X(gx), Y(gy)) for gx, gy in path]
    base = []
    for k, (px, py) in enumerate(geo):
        if path[k] in corner:
            (ax, ay), (bx, by) = geo[k - 1], geo[k + 1]
            da, db = max(1, abs(ax - px) + abs(ay - py)), max(1, abs(bx - px) + abs(by - py))
            base.append((px + (ax - px) * CANAL_ROUND // da, py + (ay - py) * CANAL_ROUND // da))
            base.append((px + (bx - px) * CANAL_ROUND // db, py + (by - py) * CANAL_ROUND // db))
            continue
        if k:
            qx, qy = base[-1]
            dist = abs(px - qx) + abs(py - qy)
            for t in range(10, dist, 10):
                base.append((qx + (px - qx) * t // dist, qy + (py - qy) * t // dist))
        base.append((px, py))
    keys = [geo[k] for k in range(len(path))]          # 路口與牆口：這裡擺得少
    total = 10 * len(base) + 10
    wob = _smooth_noise(rng, total, CANAL_STEP, CANAL_MEANDER)
    wide = _smooth_noise(rng, total, 60, CANAL_W[1] - CANAL_W[0])
    canal_pts, canal_ws = [], []
    for k, (px, py) in enumerate(base):
        a_, b_ = base[max(0, k - 1)], base[min(len(base) - 1, k + 1)]
        dx, dy = b_[0] - a_[0], b_[1] - a_[1]
        dl = max(1, math.isqrt(dx * dx + dy * dy))
        near = min(abs(px - qx) + abs(py - qy) for qx, qy in keys)
        f = min(1024, near * 1024 // 35)                 # 0（路口上）～1024（兩路口中間）
        f = 260 + f * 764 // 1024
        if k < 3 or k > len(base) - 4:
            f = 0                                        # 牆口對準水門
        off = wob[10 * k] * f // 1024
        canal_pts.append((px - dy * off // dl, py + dx * off // dl))
        canal_ws.append(CANAL_W[0] + abs(wide[10 * k]) * f // 1024)
    canal_pts = _chaikin(canal_pts, 2)
    canal_ws = [canal_ws[min(len(canal_ws) - 1, k // 4)] for k in range(len(canal_pts))]

    def dist_out(x, y):
        return max(L - x, x - R, Tp - y, y - Bt)

    before = [k for k in range(idx[0]) if dist_out(*rpts[k]) >= APPROACH]
    after = [k for k in range(idx[-1] + 1, len(rpts)) if dist_out(*rpts[k]) >= APPROACH]
    kA = before[-1] if before else 0
    kB = after[0] if after else len(rpts) - 1

    def junction(far, wall_pt, side):
        dx, dy = out_dir[side]
        o2 = (wall_pt[0] + dx * 55, wall_pt[1] + dy * 55)
        o1 = (wall_pt[0] + dx * 20, wall_pt[1] + dy * 20)
        return _chaikin([tuple(far), o2, o1, wall_pt], 3)

    jin = junction(rpts[kA], canal_pts[0], s1)[1:-1]
    jout = list(reversed(junction(rpts[kB], canal_pts[-1], s2)))[1:-1]
    pts = [tuple(p) for p in rpts[:kA + 1]] + jin + canal_pts + jout + [tuple(p) for p in rpts[kB:]]
    ws = list(rws[:kA + 1])
    ws += [rws[kA] + (canal_ws[0] - rws[kA]) * (k + 1) // (len(jin) + 1) for k in range(len(jin))]
    ws += canal_ws
    ws += [canal_ws[-1] + (rws[kB] - canal_ws[-1]) * (k + 1) // (len(jout) + 1) for k in range(len(jout))]
    ws += list(rws[kB:])
    # 接頭附近如果折回頭（轉超過直角），把那一點拿掉，直到整條河都順
    k = 1
    while k < len(pts) - 1:
        (x1, y1), (x2, y2), (x3, y3) = pts[k - 1], pts[k], pts[k + 1]
        if (x2 - x1) * (x3 - x2) + (y2 - y1) * (y3 - y2) < 0:
            del pts[k], ws[k]
            k = max(1, k - 1)
        else:
            k += 1
    ends = [(s1, path[0]), (s2, path[-1])]
    canal = {"lines": lines, "seg_ids": seg_ids, "nodes": nodes, "node_dir": node_dir, "ends": ends,
             "path": [list(p) for p in path]}
    return [[int(x), int(y)] for x, y in pts], ws, canal


def _inside(poly, x, y) -> bool:
    """點在不在多邊形裡（射線法，整數）。"""
    c = False
    for (x1, y1), (x2, y2) in zip(poly, poly[1:] + poly[:1]):
        if (y1 > y) != (y2 > y):
            if (x - x1) * (y2 - y1) * (1 if y2 > y1 else -1) < (x2 - x1) * (y - y1) * (1 if y2 > y1 else -1):
                c = not c
    return c



def _pick_site(h, n, T, pitch, rpts, mountain, rng, log):
    """鎮址：河要橫穿過鎮（從一邊進、另一邊出，城裡那段之後整治成河道）；地平、河靠近鎮中心、背著山。"""
    cands = []
    for y0 in range(SITE_MARGIN, n - T - SITE_MARGIN + 1, 2):
        for x0 in range(SITE_MARGIN, n - T - SITE_MARGIN + 1, 2):
            L, R, Tp, Bt = 10 * x0, 10 * (x0 + T), 10 * y0, 10 * (y0 + T)
            idx = [k for k, (x, y) in enumerate(rpts) if L <= x < R and Tp <= y < Bt]
            if len(idx) < 6 or idx[-1] - idx[0] + 1 != len(idx):
                continue                                   # 河沒進來，或進出鎮好幾次
            first, last = rpts[idx[0]], rpts[idx[-1]]
            sides = set()
            for x, y in (first, last):
                d = {"W": x - L, "E": R - x, "N": y - Tp, "S": Bt - y}
                sides.add(min(sorted(d), key=lambda s: d[s]))
            if len(sides) < 2:
                continue
            cxm, cym = (L + R) // 2, (Tp + Bt) // 2
            near = min(abs(x - cxm) + abs(y - cym) for x, y in (rpts[k] for k in idx)) // 10
            if near > T // 3:
                continue
            hs = [h[y * n + x] for y in range(y0, y0 + T, 3) for x in range(x0, x0 + T, 3)]
            rough = max(hs) - min(hs)
            # 背山：鎮的中心落在離山不遠的低地（往山的坡度約四成）
            ccx, ccy = x0 + T // 2, y0 + T // 2
            dm = {"N": n - 1 - ccy, "S": ccy, "W": n - 1 - ccx, "E": ccx}[mountain] * 100 // (n - 1)
            score = rough + near * 8 + abs(dm - 38) * 4
            cands.append((score, x0, y0, near, dm))
    if not cands:
        raise Reject("找不到河橫穿過、又夠平的鎮址")
    cands.sort()
    top = cands[:6]
    pick = wpick(rng, top, [(len(top) - k) ** 2 for k in range(len(top))])
    log("鎮址", f"候選 {len(cands)} 處，取分數最好的 {len(top)} 處加權擲，落在 ({pick[1]}, {pick[2]})，"
               f"河離鎮中心 {pick[3]} 格、離山 {pick[4]}%")
    return pick[1], pick[2]


def _block_features(blocks, main_seg, field, n):
    """每個坊的特徵，0～4 的整數：高、低、靠河、貼河岸、貼大街、平。"""
    hs = sorted(b["height"] for b in blocks)
    span = max(1, hs[-1] - hs[0])
    out = {}
    for b in blocks:
        i, j = b["ij"]
        sides = [f"h{i}{j}", f"h{i}{j + 1}", f"v{i}{j}", f"v{i + 1}{j}"]
        d = min([field.get(c, 99) for c in b["_cells"]] or [99]) // 10      # 離河岸幾格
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


def _place_all(spec, blocks, feats, mains, gates, nodes, market, field, n, rng, log, cross_id, G):
    """依規劃的偏好擺地點；同一個坊、相鄰的坊已經有地點就少放（地點分散，不擠在中間）。"""
    places = {}
    byid = {b["id"]: b for b in blocks}
    road = next(g for g in gates if g["to"] == "road")
    road_xy = nodes[road["node"]]["xy"]
    mk_xy = [sum(byid[m]["rect"][0] + 3 for m in market) // len(market), sum(byid[m]["rect"][1] + 3 for m in market) // len(market)]
    used_cells: set = set()
    count: dict = {}

    def dist_blocks(b, xy):
        x, y, w, hh = b["rect"]
        return (abs(x + w // 2 - xy[0]) + abs(y + hh // 2 - xy[1])) // 7

    def crowd(b):
        i, j = b["ij"]
        own = count.get(b["id"], 0)
        nb = sum(count.get(o["id"], 0) for o in blocks if max(abs(o["ij"][0] - i), abs(o["ij"][1] - j)) == 1)
        return own, nb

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
            ok = [b for b in blocks if b["kind"] == "ward"
                  and all(feats[b["id"]].get(k, 0) > 0 for k in p.get("need", ()))]
            pool = [b for b in ok if not count.get(b["id"])] or [b for b in ok if count.get(b["id"], 0) < PLACE_CAP]
            if not pool:
                raise Reject(f"{pid} 找不到合適又有空位的坊")
            ws = []
            for b in pool:
                f = dict(feats[b["id"]])
                f["near_market"] = max(0, 4 - dist_blocks(b, mk_xy))
                f["near_road_gate"] = max(0, 4 - dist_blocks(b, road_xy))
                sc = 1 + sum(int(wt) * f.get(k, 0) for k, wt in sorted((p.get("prefer") or {}).items()))
                own, nb = crowd(b)
                ws.append(max(1, sc * sc * 8 // ((1 + 12 * own) * (2 + 3 * nb))))
            b = wpick(rng, pool, ws)
            xy = _free_cell(b, used_cells, rng, field if p.get("cell") == "river" else None, n)
            count[b["id"]] = count.get(b["id"], 0) + 1
            places[pid] = {"block": b["id"], "node": f"door_{pid}", "xy": xy}
        if places[pid]["node"].startswith("door_"):
            nodes[places[pid]["node"]] = {"xy": list(places[pid]["xy"]), "kind": "door"}
    log("擺地點", "、".join(f"{k}→{v['block'] or v['node']}" for k, v in places.items()))
    return places


def _free_cell(b, used, rng, field, n):
    """坊裡（削角後留下的部分）一格空地；碼頭（給了 field）挑最靠河的那格，可以貼著牆。"""
    x, y, w, hh = b["rect"]
    kept = set(b["_cells"])
    inner = 0 if field is not None else 1
    cells = [(x + dx, y + dy) for dy in range(inner, hh - inner) for dx in range(inner, w - inner)
             if (x + dx, y + dy) not in used and (y + dy) * n + x + dx in kept]
    if not cells:
        cells = [(c % n, c // n) for c in sorted(kept) if (c % n, c // n) not in used]
    if field is not None:
        cells.sort(key=lambda c: (field.get(c[1] * n + c[0], 99), c))
        c = cells[0]
    else:
        c = rng.choice(cells)
    used.add(c)
    return [c[0], c[1]]


def _build_edges(segs, nodes, blocks, places, gates, n):
    edges = []
    for sid in sorted(segs):
        sg = segs[sid]
        if sg["state"] == "bridge?" and sg.get("at") == "a" and f"m{sid}" in nodes:
            half = len(sg["cells"]) - 1                   # 橋沒蓋：河道那頭過不去，坊門到另一頭的街照樣在
            edges.append([f"m{sid}", sg["b"], half * 5, "street"])
            continue
        if sg["state"] not in ("street", "bridge"):
            continue
        kind = "bridge" if sg["state"] == "bridge" else "street"
        mid = f"m{sid}"
        if mid in nodes:
            half = len(sg["cells"]) - 1
            edges.append([sg["a"], mid, half * 5, kind])
            edges.append([mid, sg["b"], half * 5, "street" if sg.get("at") == "a" else kind])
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
        if mid in nodes and sg.get("at") == "a":
            half = len(sg["cells"]) - 1
            edges.append([sg["a"], mid, half * 5, "bridge"])
        elif mid in nodes:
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
