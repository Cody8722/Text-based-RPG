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
