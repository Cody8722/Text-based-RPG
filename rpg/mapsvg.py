"""把 mapgen 長出來的地圖畫成一張 SVG（看圖工具用，顯示層）。

只讀地圖 dict，什麼都不寫回去。這是給開發者看「這個種子的鎮長什麼樣」的除錯圖：
看得到每個地點、每座橋、每個坊門——也就是上帝視角，跟玩家在網頁上看到的水墨地圖（第 2 支）不同。
"""

from __future__ import annotations

from xml.sax.saxutils import escape

PX = 10   # 一格幾個像素

PLACE_MARK = {"market": "市", "gate": "門", "street": "街"}


def _ink(v: int) -> str:
    # 高度 0～1023 → 紙色到淡墨
    t = min(1023, max(0, v)) / 1023
    c = int(244 - 120 * t)
    return f"rgb({c},{c - 4},{c - 14})"


def render(m: dict, names: dict | None = None, title: str = "") -> str:
    names = names or {}
    n = m["size"]
    W = n * PX
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {W + 40}" width="{W}" height="{W + 40}" '
           f'font-family="serif">']
    out.append(f'<rect width="{W}" height="{W + 40}" fill="#f4efe3"/>')
    # 地形
    c = m["coarse"]["n"]
    f = n // c * PX
    for y in range(c):
        for x in range(c):
            out.append(f'<rect x="{x * f}" y="{y * f}" width="{f}" height="{f}" fill="{_ink(m["coarse"]["h"][y * c + x])}"/>')
    # 河
    pts = m["river"]["line"]
    acc = m["river"]["acc"]
    top = max(acc) or 1
    for k in range(len(pts) - 1):
        (x1, y1), (x2, y2) = pts[k], pts[k + 1]
        w = 3 + 9 * acc[k] / top
        out.append(f'<line x1="{x1 * PX + 5}" y1="{y1 * PX + 5}" x2="{x2 * PX + 5}" y2="{y2 * PX + 5}" '
                   f'stroke="#5b7b8a" stroke-width="{w:.1f}" stroke-linecap="round"/>')
    # 鎮界
    t = m["town"]
    out.append(f'<rect x="{t["x"] * PX}" y="{t["y"] * PX}" width="{t["w"] * PX + PX}" height="{t["h"] * PX + PX}" '
               f'fill="none" stroke="#3a3328" stroke-width="3"/>')
    # 坊
    fills = {"ward": "rgba(250,246,236,0.75)", "market": "rgba(214,170,120,0.8)", "water": "rgba(120,150,165,0.35)",
             "open": "rgba(180,190,160,0.45)"}
    for b in m["blocks"]:
        x, y, w, h = b["rect"]
        dash = ' stroke-dasharray="4 3"' if b["cut"] else ""
        out.append(f'<rect x="{x * PX}" y="{y * PX}" width="{w * PX}" height="{h * PX}" fill="{fills[b["kind"]]}" '
                   f'stroke="#5a4e3c" stroke-width="1.5"{dash}/>')
        if b["name"]:
            out.append(f'<text x="{x * PX + 4}" y="{y * PX + 13}" font-size="11" fill="#7a6a50">{escape(b["name"])}</text>')
    # 街道
    nodes = m["graph"]["nodes"]
    main_ids = set()
    for mm in m["mains"]:
        main_ids.add((mm["dir"], mm["index"]))
    for a, b, _, kind in m["graph"]["edges"]:
        (x1, y1), (x2, y2) = nodes[a]["xy"], nodes[b]["xy"]
        if kind == "lane":
            out.append(f'<line x1="{x1 * PX + 5}" y1="{y1 * PX + 5}" x2="{x2 * PX + 5}" y2="{y2 * PX + 5}" '
                       f'stroke="#a89a80" stroke-width="1" stroke-dasharray="2 2"/>')
            continue
        is_main = (y1 == y2 and any(d == "h" and nodes[a]["xy"][1] == t["y"] + i * t["pitch"] for d, i in main_ids)) or \
                  (x1 == x2 and any(d == "v" and nodes[a]["xy"][0] == t["x"] + i * t["pitch"] for d, i in main_ids))
        col = "#4a4032"
        out.append(f'<line x1="{x1 * PX + 5}" y1="{y1 * PX + 5}" x2="{x2 * PX + 5}" y2="{y2 * PX + 5}" '
                   f'stroke="{col}" stroke-width="{5 if is_main else 2.5}" stroke-linecap="round"/>')
    for br in m["bridges"]:
        x, y = br["xy"]
        out.append(f'<rect x="{x * PX - 1}" y="{y * PX - 1}" width="12" height="12" fill="none" stroke="#8a3b2a" stroke-width="2"/>')
    # 坊門
    for k, v in nodes.items():
        if v["kind"] == "mid":
            x, y = v["xy"]
            out.append(f'<circle cx="{x * PX + 5}" cy="{y * PX + 5}" r="2.5" fill="#f4efe3" stroke="#4a4032"/>')
    # 城門
    labels = {"road": "官道", "mountain": "上山", "other": "旁門", "water": "水門"}
    for g in m["gates"]:
        x, y = nodes[g["node"]]["xy"] if g["node"] else g["xy"]
        out.append(f'<rect x="{x * PX - 3}" y="{y * PX - 3}" width="16" height="16" fill="#8a3b2a"/>')
        out.append(f'<text x="{x * PX + 16}" y="{y * PX + 9}" font-size="11" fill="#8a3b2a">{labels[g["to"]]}</text>')
    # 地點
    for pid in sorted(m["places"]):
        p = m["places"][pid]
        x, y = p["xy"]
        out.append(f'<circle cx="{x * PX + 5}" cy="{y * PX + 5}" r="4" fill="#b03a2e"/>')
        out.append(f'<text x="{x * PX + 11}" y="{y * PX + 9}" font-size="12" fill="#221c14" '
                   f'stroke="#f4efe3" stroke-width="3" paint-order="stroke">{escape(names.get(pid, pid))}</text>')
    # 大街名
    for mm in m["mains"]:
        if mm["dir"] == "h":
            x, y = t["x"] + t["w"] - 6, t["y"] + mm["index"] * t["pitch"]
        else:
            x, y = t["x"] + mm["index"] * t["pitch"], t["y"] + t["h"] - 3
        out.append(f'<text x="{x * PX + 8}" y="{y * PX - 3}" font-size="12" font-weight="bold" fill="#4a4032" '
                   f'stroke="#f4efe3" stroke-width="3" paint-order="stroke">{escape(mm["name"])}</text>')
    mtn = {"N": "北", "S": "南", "W": "西", "E": "東"}[m["mountain"]]
    out.append(f'<text x="8" y="{W + 26}" font-size="15" fill="#221c14">{escape(title)}　種子 {m["seed"]}'
               f'（重抽 {m["attempt"]} 次）　山在{mtn}　坊 {sum(b["kind"] == "ward" for b in m["blocks"])}'
               f'　市 {len(m["market"])} 格　橋 {len(m["bridges"])}　城門 {sum(1 for g in m["gates"] if g["node"])}</text>')
    out.append("</svg>")
    return "\n".join(out)
