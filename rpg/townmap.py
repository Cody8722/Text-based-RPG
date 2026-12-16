"""世界裡的鎮地圖（第 3 支：地圖接進世界）。

新開的局在 `new_world` 裡用 `mapgen.generate(seed, TOWN)` 長一張鎮（地圖自己的亂數 `map:{seed}`，不碰 `world.rng`），
結果整份存在 `world.map`（世界層，進存檔、進 state_hash）。舊存檔沒有地圖，讀進來是「地圖版本 0」：
還是原本 `LOCATIONS[...]["neighbors"]` 那張長街掛全部的鎮，一步照舊花 `COST["move"]`。

有地圖（版本 1）時：
- 兩個地點之間要走多久，照街道圖上兩個門口之間的最短路長換算（`mapgen.travel_ticks`：七格街一格時間）。
- 「相鄰」不再是寫死的一張表：每個地點跟走得到四格時間以內的地點、加上最近的三個相鄰（兩邊都算），
  再補幾條最短的路讓整張圖連通。走過去花的就是這一段真正的路程。
- NPC 每個時辰照行程表決定要去哪，沿街走過去；一個時辰走得完就到，走不完就停在路上的街道節點（`npc["road"]`），
  位置記成「不在任何地點」（`location` 是 None），下個時辰從那個節點接著走。

路徑都是整數、照節點代號排序決定先後，同一張圖算出來一定一樣；算過的最短路放在 world 的暫存裡（不進存檔、不進雜湊）。
"""

from __future__ import annotations

import heapq

from . import mapgen
from .content.locations import LOCATIONS
from .world import COST, TICKS_PER_PERIOD

NEAR_TICKS = 4       # 走這麼久以內的地點都算相鄰
NEAR_MIN = 3         # 再近也至少跟最近的這幾個地點相鄰
PRIVATE = ("mansion",)   # 人家的宅子：可以去，但不當成路過的一站


def passable(loc: str) -> bool:
    """能不能當成「路上的一站」：有開門時段的店（賭坊）、人家的宅子不從裡面穿過去。"""
    return loc not in PRIVATE and not LOCATIONS.get(loc, {}).get("open")


_MADE: dict = {}      # 同一個程序裡長過的鎮（同一個種子一定長得一樣，量測工具一個種子會開好幾局）


def new_map(seed: int) -> dict:
    """新開的局：長一張鎮。地圖用自己的亂數，不碰 world.rng。"""
    import copy

    from .content.townplan import TOWN

    if seed not in _MADE:
        if len(_MADE) > 64:
            _MADE.clear()
        _MADE[seed] = mapgen.generate(seed, TOWN)
    return copy.deepcopy(_MADE[seed])


def version(w) -> int:
    m = getattr(w, "map", None) or {}
    return m.get("version", 0)


# ---------------------------------------------------------------- 暫存（不進存檔）

def _cache(w) -> dict:
    c = getattr(w, "_map_cache", None)
    if c is None or c.get("_of") is not w.map:
        c = {"_of": w.map}
        w._map_cache = c
    return c


def _graph(w) -> dict:
    c = _cache(w)
    if "graph" not in c:
        g: dict[str, list] = {}
        for a, b, length, _kind in w.map["graph"]["edges"]:
            g.setdefault(a, []).append((b, length))
            g.setdefault(b, []).append((a, length))
        for k in g:
            g[k].sort()
        c["graph"] = g
    return c["graph"]


def _dijkstra(w, src: str) -> tuple[dict, dict]:
    """從一個街道節點出發到每個節點的最短路長（十分之一格）與前一個節點。"""
    c = _cache(w).setdefault("sp", {})
    if src in c:
        return c[src]
    g = _graph(w)
    dist, prev = {src: 0}, {src: None}
    pq = [(0, src)]
    while pq:
        d, u = heapq.heappop(pq)
        if d > dist[u]:
            continue
        for v, length in g.get(u, ()):
            nd = d + length
            if nd < dist.get(v, 1 << 60):
                dist[v], prev[v] = nd, u
                heapq.heappush(pq, (nd, v))
    c[src] = (dist, prev)
    return c[src]


def door(w, loc: str) -> str:
    return w.map["places"][loc]["node"]


def node_ticks(w, a: str, b: str) -> int:
    """兩個街道節點之間要走幾格時間（同一個節點是 0）。"""
    if a == b:
        return 0
    dist, _ = _dijkstra(w, a)
    return mapgen.travel_ticks(dist[b])


def walk_path(w, a: str, b: str) -> list[str]:
    """節點 a 走到節點 b 經過的節點（含兩端）。"""
    _, prev = _dijkstra(w, a)
    out, cur = [], b
    while cur is not None:
        out.append(cur)
        cur = prev[cur]
    return out[::-1]


# ---------------------------------------------------------------- 地點之間

def move_ticks(w, a: str | None, b: str) -> int:
    """從地點 a 走到地點 b 要幾格時間。沒有地圖（版本 0）照舊一步 COST["move"]。"""
    if version(w) == 0 or a is None or a not in w.map["places"] or b not in w.map["places"]:
        return COST["move"]
    return max(1, node_ticks(w, door(w, a), door(w, b)))


def neighbors(w, loc: str | None) -> list[str]:
    """從這個地點走得到的「相鄰」地點（選單上的去處）。"""
    if not loc:
        return []
    if version(w) == 0:
        return list(LOCATIONS.get(loc, {}).get("neighbors", []))
    return list(_neighbor_map(w).get(loc, []))


def _neighbor_map(w) -> dict:
    c = _cache(w)
    if "nb" in c:
        return c["nb"]
    places = sorted(p for p in w.map["places"] if p in LOCATIONS)
    t = {(a, b): move_ticks(w, a, b) for a in places for b in places if a != b}
    nb = {p: set() for p in places}
    for a in places:
        near = sorted((b for b in places if b != a), key=lambda b: (t[(a, b)], b))
        for k, b in enumerate(near):
            if t[(a, b)] <= NEAR_TICKS or k < NEAR_MIN:
                nb[a].add(b)
                nb[b].add(a)
    # 補最短的邊讓「能路過的地點」連成一片（Kruskal，照路程再照代號）；賭坊、宅子至少接到一個能路過的地點
    hubs = [p for p in places if passable(p)]
    root = {p: p for p in hubs}

    def find(x):
        while root[x] != x:
            root[x] = root[root[x]]
            x = root[x]
        return x
    for a in hubs:
        for b in nb[a]:
            if b in root:
                root[find(a)] = find(b)
    for (a, b) in sorted(t, key=lambda e: (t[e], e)):
        if a in root and b in root and find(a) != find(b):
            root[find(a)] = find(b)
            nb[a].add(b)
            nb[b].add(a)
    for p in places:
        if not any(passable(b) for b in nb[p]):
            b = min((b for b in hubs if b != p), key=lambda b: (t[(p, b)], b))
            nb[p].add(b)
            nb[b].add(p)
    c["nb"] = {p: sorted(nb[p], key=lambda b: (t[(p, b)], b)) for p in places}
    return c["nb"]


def route(w, src: str, dest: str) -> list[str]:
    """從地點 src 走到 dest 經過的地點（不含 src），走相鄰的地點；有地圖時照路程最短。"""
    if src == dest:
        return []
    if version(w) == 0:
        return _bfs(w, src, dest)
    dist, prev = {src: 0}, {src: None}
    pq = [(0, src)]
    while pq:
        d, u = heapq.heappop(pq)
        if u == dest:
            break
        if d > dist[u] or (u != src and not passable(u)):
            continue
        for v in neighbors(w, u):
            nd = d + move_ticks(w, u, v)
            if nd < dist.get(v, 1 << 60):
                dist[v], prev[v] = nd, u
                heapq.heappush(pq, (nd, v))
    if dest not in prev:
        return []
    out, cur = [], dest
    while cur != src:
        out.append(cur)
        cur = prev[cur]
    return out[::-1]


def _bfs(w, src, dest):
    prev, todo = {src: None}, [src]
    while todo:
        cur = todo.pop(0)
        if cur == dest:
            break
        for nb in neighbors(w, cur):
            if nb not in prev:
                prev[nb] = cur
                todo.append(nb)
    if dest not in prev:
        return []
    out, cur = [], dest
    while cur != src:
        out.append(cur)
        cur = prev[cur]
    return out[::-1]


# ---------------------------------------------------------------- NPC 走在路上

def walk_npc(w, n: dict, target: str | None):
    """這個時辰 NPC 要去 target：沿街走，一個時辰走得完就到，走不完就停在路上的節點。

    版本 0、要去的地方不在地圖上、或人本來不在鎮上（剛回來、剛放出來），照舊直接到。
    """
    if version(w) == 0 or target is None or target not in w.map["places"]:
        n["location"] = target
        n.pop("road", None)
        return
    here = n.get("location")
    if here is not None and here in w.map["places"]:
        start = door(w, here)
    elif here is None and n.get("road") in w.map["graph"]["nodes"]:
        start = n["road"]
    else:
        n["location"] = target
        n.pop("road", None)
        return
    goal = door(w, target)
    from . import trails

    if node_ticks(w, start, goal) <= TICKS_PER_PERIOD:
        if start != goal:
            trails.walked(w, n["id"], walk_path(w, start, goal))
            trails.walked_from(w, n["id"], walk_path(w, start, goal), target)
        n["location"] = target
        n.pop("road", None)
        return
    # 走不完：沿最短路走到一個時辰走得到的最遠節點
    path = walk_path(w, start, goal)
    stop = start
    for node in path[1:]:
        if node_ticks(w, start, node) > TICKS_PER_PERIOD:
            break
        stop = node
    trails.walked(w, n["id"], walk_path(w, start, stop))
    trails.walked_from(w, n["id"], walk_path(w, start, stop), target)
    n["location"] = None
    n["road"] = stop


def nearest_place(w, node: str | None) -> str | None:
    """路上某個街道節點最近的地點（走過去最快的那個門口）。"""
    if version(w) == 0 or not node or node not in w.map["graph"]["nodes"]:
        return None
    dist, _ = _dijkstra(w, node)
    best = sorted((dist.get(door(w, p), 1 << 60), p) for p in sorted(w.map["places"]))
    return best[0][1] if best else None
