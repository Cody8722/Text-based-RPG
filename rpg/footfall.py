"""人流熱力圖（第一段：每天各坊、各時辰的人來人往）。

Cody 定（2026-12-21）：世界層要有一張「人員流動」的圖，讓程式知道人往哪裡流、哪裡人多。
這一段只**記錄**，不改任何行為規則；之後節日（某幾天人潮往某幾個坊集中）、線人（他每天在哪些坊、
哪些時辰碰得到誰）才拿來用。長期的移出移入（有人搬走、有人搬來）是下一段，見 HANDOFF.md。

怎麼記：
- 每個時辰過場（`sim.period_tick` 最後，各人做完這個時辰的事之後），看每個在鎮上的人（NPC 與玩家）
  此刻在哪一區，跟上一個時辰比：
  - 區＝地點所在的坊或市（地圖 `blocks`）；不在任何坊裡的地方（大街、城門口）算 STREET；
    一個時辰走不完、停在街上的人算 ROAD；不在鎮上的（出遠門、走了、死了）不算任何區。
  - 停留（stay）：上個時辰就在這一區、現在還在。
  - 進（in）：上個時辰不在這一區（在別區、在鎮外、剛來）。
  - 出（out）：上個時辰在這一區、現在不在。
  - 流向（m）：「從哪區 > 到哪區」各幾個人；從鎮外來、往鎮外去用 OUTSIDE。
- 只看時辰之間的落點，同一個時辰裡穿過哪幾個坊不算（那是痕跡層 `trails` 的慣走路在記）。

邊界：
- 世界層：記在 `w.flags["_footfall"]`（進存檔、進 state_hash），同種子、同一串玩家動作、同一個時間點一定一樣。
  只讀人在哪，不擲骰、不碰 `world.rng`，也不讀措辭、說書人、顯示——下層不讀上層。
- 只在有地圖（版本 1）時記；舊鎮（版本 0）沒有坊，什麼都不記，存檔與雜湊跟以前一模一樣。
- 懶建立：舊存檔讀進來沒有這一欄，從讀進來之後的下一個時辰開始記，不升存檔版本。
- 只留最近 KEEP_DAYS 天，存檔不會越長越大。
- 不給玩家看（前端拿不到）：玩家角色沒有理由知道全鎮每一坊有多少人進出。
  玩家自己記得的「人多人少」是另一回事（`player["crowd"]`，只記他去過時親眼看到的）。

  python -m rpg.cli footfall --seed 42 --days 10 [--day 9]
"""

from __future__ import annotations

from . import townmap

STREET = "_street"     # 大街、城門口：不在任何坊裡的地方
ROAD = "_road"         # 一個時辰走不完、停在街上的人
OUTSIDE = "_out"       # 鎮外（只出現在流向裡）
KEEP_DAYS = 30         # 只留最近這麼多天

ZONE_LABEL = {STREET: "大街與城門口", ROAD: "走在路上", OUTSIDE: "鎮外"}


def active(w) -> bool:
    return townmap.version(w) >= 1


def _ff(w) -> dict:
    return w.flags.setdefault("_footfall", {"at": {}, "days": {}})


def zone_of_place(w, loc: str | None) -> str | None:
    if loc is None:
        return None
    p = w.map.get("places", {}).get(loc)
    if p is None:
        return STREET
    return p.get("block") or STREET


def zone_of(w, who: str) -> str | None:
    """這個人此刻在哪一區；不在鎮上就是 None。"""
    if who == "player":
        e = w.player
    else:
        e = w.npcs[who]
        if e.get("status") not in ("normal", "jailed"):
            return None
    loc = e.get("location")
    if loc is None:
        return ROAD if e.get("road") else None
    return zone_of_place(w, loc)


def snapshot(w) -> dict:
    """此刻每個在鎮上的人在哪一區（照人的代號排好，結果與字典順序無關）。"""
    out = {}
    for who in sorted(w.npcs):
        z = zone_of(w, who)
        if z is not None:
            out[who] = z
    if w.player:
        z = zone_of(w, "player")
        if z is not None:
            out["player"] = z
    return out


def record(w):
    """時辰過場時呼叫：把這個時辰的進、出、停留、流向記下來。只讀人在哪，不擲骰。"""
    if not active(w):
        return
    ff = _ff(w)
    prev = ff.get("at") or {}
    now = snapshot(w)
    zones: dict[str, list[int]] = {}
    moves: dict[str, int] = {}

    def z(k):
        return zones.setdefault(k, [0, 0, 0])      # [停留, 進, 出]

    for who in sorted(set(prev) | set(now)):
        a, b = prev.get(who), now.get(who)
        if a == b:
            z(b)[0] += 1
            continue
        if a is not None:
            z(a)[2] += 1
        if b is not None:
            z(b)[1] += 1
        k = f"{a or OUTSIDE}>{b or OUTSIDE}"
        moves[k] = moves.get(k, 0) + 1
    ff["at"] = now
    day = ff["days"].setdefault(str(w.day), {})
    day[str(w.period)] = {"z": {k: zones[k] for k in sorted(zones)}, "m": {k: moves[k] for k in sorted(moves)}}
    for d in [d for d in ff["days"] if int(d) <= w.day - KEEP_DAYS]:
        del ff["days"][d]


# ---------------------------------------------------------------- 讀（給之後的節日、線人與量測用）

def period(w, day: int, per: int) -> dict | None:
    """某天某時辰：{"z": {區: [停留, 進, 出]}, "m": {"甲>乙": 人數}}；沒記到就是 None。"""
    return (w.flags.get("_footfall") or {}).get("days", {}).get(str(day), {}).get(str(per))


def present(w, day: int, per: int) -> dict[str, int]:
    """某天某時辰各區有多少人（停留＋進）。"""
    rec = period(w, day, per) or {}
    return {k: v[0] + v[1] for k, v in rec.get("z", {}).items() if v[0] + v[1]}


def days(w) -> list[int]:
    return sorted(int(d) for d in (w.flags.get("_footfall") or {}).get("days", {}))


def zone_label(w, z: str) -> str:
    if z in ZONE_LABEL:
        return ZONE_LABEL[z]
    for b in w.map.get("blocks", []):
        if b["id"] == z:
            return b.get("name") or z
    return z


def zones_in_order(w) -> list[str]:
    """表的列：有地點的坊與市（照地圖順序），再加大街、路上。"""
    used = {p.get("block") for p in w.map.get("places", {}).values() if p.get("block")} | _seen(w)
    out = [b["id"] for b in w.map.get("blocks", []) if b["kind"] in ("ward", "market") and b["id"] in used]
    return out + [STREET, ROAD]


def _seen(w) -> set:
    s = set()
    for d in (w.flags.get("_footfall") or {}).get("days", {}).values():
        for rec in d.values():
            s.update(rec.get("z", {}))
    return s


def _w(s: str) -> int:
    import unicodedata

    return sum(2 if unicodedata.east_asian_width(c) in "WF" else 1 for c in s)


def _ljust(s: str, n: int) -> str:
    return s + " " * max(0, n - _w(s))


def _rjust(s: str, n: int) -> str:
    return " " * max(0, n - _w(s)) + s


def table_lines(w, day: int) -> list[str]:
    """某天各區各時辰的流量表（開發者用；上帝視角）。每格「在場 / +進 -出」。"""
    from .content.locations import PERIODS as names

    rows = zones_in_order(w)
    head = f"第 {day} 日（顯示日 {w.display_day(day)}）各區人流：每格是「在場人數 +進 -出」"
    lines = [head, _ljust("區", 14) + "".join(_rjust(str(n), 12) for n in names[:6])]
    day_moves: dict[str, int] = {}
    for z in rows:
        cells = []
        for p in range(6):
            rec = period(w, day, p)
            if rec is None:
                cells.append(_rjust("—", 12))
                continue
            s, i, o = rec["z"].get(z, [0, 0, 0])
            cells.append(_rjust(f"{s + i} +{i} -{o}", 12))
        lines.append(_ljust(zone_label(w, z), 14) + "".join(cells))
    for p in range(6):
        for k, n in ((period(w, day, p) or {}).get("m") or {}).items():
            day_moves[k] = day_moves.get(k, 0) + n
    if day_moves:
        lines.append("")
        lines.append("這天的流向（從哪區到哪區，人次，多的在前）：")
        for k, n in sorted(day_moves.items(), key=lambda kv: (-kv[1], kv[0]))[:15]:
            a, b = k.split(">")
            lines.append(f"  {zone_label(w, a)} → {zone_label(w, b)}：{n}")
    return lines
