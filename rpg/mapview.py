"""地圖給網頁的投影（顯示層）。

第 2 支只有「看一個種子長出來的鎮」的小頁（/map.html）：還沒接進世界、還沒有角色認得哪些街，
所以這裡給的是「一張鎮的平面圖」——地形、河、坊、街、橋、城門、市，跟公開的地點招牌。
刻意不給：街道圖的節點代號與邊長（那是世界拿來算時間的）、坊門的內部代號、生成用的亂數與重抽次數。

之後接進遊戲（第 6、8 支），遊戲裡的地圖改由 view.py 依「角色認得哪些街、聽過哪些傳聞」投影，不走這裡。
"""

from __future__ import annotations

from . import mapdecor, mapgen
from .content.locations import LOCATIONS
from .content.townplan import TOWN


def preview(seed: int) -> dict:
    """一個種子的鎮的平面圖（只含畫圖需要的形狀，全部是 JSON 原生型別）。"""
    m = mapgen.generate(seed, TOWN)
    return project(m)


def project(m: dict) -> dict:
    nodes = m["graph"]["nodes"]
    t = m["town"]
    blocks = []
    for b in m["blocks"]:
        blocks.append({"rect": list(b["rect"]), "kind": b["kind"], "name": b["name"], "cut": b["cut"],
                       "shape": [list(p) for p in b["shape"]] if b.get("shape") else None,
                       "gates": [list(nodes[g]["xy"]) for g in b["gates"]]})
    streets = []
    main_lines = {(mm["dir"], t["y"] + mm["index"] * t["pitch"] if mm["dir"] == "h" else t["x"] + mm["index"] * t["pitch"])
                  for mm in m["mains"]}
    for a, b, _, kind in m["graph"]["edges"]:
        if kind == "lane":
            continue                     # 坊裡的小巷：平面圖上不畫
        (x1, y1), (x2, y2) = nodes[a]["xy"], nodes[b]["xy"]
        main = (y1 == y2 and ("h", y1) in main_lines) or (x1 == x2 and ("v", x1) in main_lines)
        streets.append({"a": [x1, y1], "b": [x2, y2], "main": main, "bridge": kind == "bridge"})
    gates = []
    for g in m["gates"]:
        xy = nodes[g["node"]]["xy"] if g["node"] else g["xy"]
        gates.append({"xy": list(xy), "side": g["side"], "to": g["to"], "name": g["name"]})
    places = {}
    for pid in sorted(m["places"]):
        p = m["places"][pid]
        places[pid] = {"name": LOCATIONS.get(pid, {}).get("name", pid), "xy": list(p["xy"]),
                       "street": p["block"] is None and pid != "gate"}
    mains = []
    for mm in m["mains"]:
        if mm["dir"] == "h":
            y = t["y"] + mm["index"] * t["pitch"]
            mains.append({"name": mm["name"], "a": [t["x"], y], "b": [t["x"] + t["w"], y], "long": mm["long"]})
        else:
            x = t["x"] + mm["index"] * t["pitch"]
            mains.append({"name": mm["name"], "a": [x, t["y"]], "b": [x, t["y"] + t["h"]], "long": mm["long"]})
    decor = mapdecor.decorate(m)
    for r in decor["roads"]:
        r.pop("cells", None)             # 找路用的粗格，畫圖用不到
    river_w = decor.pop("river_w")       # 源頭那段收細的河寬（畫面用）
    return {
        "version": m["version"],
        "size": m["size"],
        "mountain": m["mountain"],
        "coarse": {"n": m["coarse"]["n"], "h": list(m["coarse"]["h"])},
        "river": {"line": [list(p) for p in m["river"]["line"]], "w": river_w},   # 十分之一格；源頭收細
        "town": {"x": t["x"], "y": t["y"], "w": t["w"], "h": t["h"],
                 "wall": [list(p) for p in t["wall"]]},   # 城牆外形，十分之一格
        "blocks": blocks,
        "streets": streets,
        "mains": mains,
        "bridges": [list(br["xy"]) for br in m["bridges"]],
        "gates": gates,
        "places": places,
        "decor": decor,                  # 畫面裝飾（屋舍、路、田、村、渡口、山形），不是世界裡的東西
    }


# ---------------------------------------------------------------- 遊戲裡（第 6 支）

def player_map(w) -> dict:
    """遊戲裡角色自己的地圖：鎮的外形（城牆、坊、河、山）照畫，街與地點只畫角色認得的；
    附上角色現在在哪、自動走可以去的地方與推薦路線（畫在圖上的線）。不給街道圖的節點代號。"""
    from . import pins, player as player_mod, routes

    m = w.map
    full = project(m)
    nodes = m["graph"]["nodes"]
    known = set(routes.known_edges(w))
    full["streets"] = []
    seen_lines = set()
    for a, b, _, kind in m["graph"]["edges"]:
        if kind == "lane" or ((a, b) if a < b else (b, a)) not in known:
            continue
        (x1, y1), (x2, y2) = nodes[a]["xy"], nodes[b]["xy"]
        seen_lines.add(("h", y1) if y1 == y2 else ("v", x1))
        full["streets"].append({"a": [x1, y1], "b": [x2, y2], "main": False, "bridge": kind == "bridge"})
    mains = []
    for mm in full["mains"]:
        line = ("h", mm["a"][1]) if mm["a"][1] == mm["b"][1] else ("v", mm["a"][0])
        if line in seen_lines:
            mains.append(mm)
    full["mains"] = mains
    kp = set(routes.known_places(w))
    full["places"] = {k: v for k, v in full["places"].items() if k in kp}
    here = w.player.get("location")

    def path_xy(hops):
        pts, cur = [], here
        for h in hops:
            path = townmap_walk(w, cur, h)
            for nid in (path if not pts else path[1:]):
                pts.append(list(nodes[nid]["xy"]))
            cur = h
        return pts

    targets = []
    for t in routes.walk_targets(w):
        targets.append({"id": t["id"], "place": t["place"], "name": t["name"],
                        "plans": [{"kind": pl["kind"], "name": pl["name"], "time": player_mod.time_label(pl["ticks"]), "via": pl["via"],
                                   "busy_skipped": pl.get("busy_skipped", []), "gates": pl.get("gates", 0),
                                   "path": path_xy(pl["hops"])} for pl in t["plans"]]})
    full["here"] = here
    full["targets"] = targets
    full["walk"] = routes.view(w)
    full["pins"] = pins.rumor_pins(w)       # 傳聞圖釘（第 8 支）
    full["needs"] = pins.needs(w)           # 自己的處境
    full["crowd"] = {k: v for k, v in pins.crowd(w).items() if k in full["places"]}   # 去過時看到的人多人少
    return full


def townmap_walk(w, a: str, b: str) -> list[str]:
    from . import townmap

    return townmap.walk_path(w, townmap.door(w, a), townmap.door(w, b))
