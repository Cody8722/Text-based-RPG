"""痕跡層（地圖第 7 支）：街道邊上的幾種痕跡，人走過、事情發生時加上去，每個時辰慢慢變淡。

照設計文件「痕跡層（螞蟻費洛蒙）」：值是整數 0～MAX，每個時辰過場時 v = v * 保留率 // 100（不碰亂數，
衰減本身不會讓世界的骰子位移；讀它的地方才擲骰）。淡到 0 就刪掉，存檔不會越來越大。
只在有地圖（版本 1）時作用。記在 w.flags["_trails"]（世界狀態，進存檔與雜湊；舊存檔沒有就是一片空白）。

通道（邊的鍵是兩個街道節點代號排好序、用「|」接起來）：
- path 慣走路（保留 99）：每個走過的人（NPC、玩家）。推薦路線「熟路」照它挑人常走的街。
- trail 線索（保留 95）：偷了東西的人之後走的路，記在那件事名下（只替偷到玩家身上的事開，有人追）。
  玩家在一個地方「問問有沒有人看到」：問得到的機率就是這裡的線索強度（技藝那一類；一點痕跡都沒有就問不到、不擲骰），拖久了就問不到。
- alarm 警戒（保留 92）：打架、偷竊被當場抓、被巡夜攔、私店被查的地方。NPC 要去那附近閒逛的，擲骰繞開（不是絕對）。
- scent 氣味（保留 90）：特定一個人剛經過。玩家問「某某剛才是不是往這邊走了」，問得到的機率是這裡他的氣味。

去向（left，第六輪試玩）：氣味只記「走過哪幾段街」，沒有方向，問到了也說不出他往哪去。
所以每個人離開一個地方、或從一個地方門前走過時，記下「那時候他往哪裡去」——在場的人看得到的就是這個：
left[人][地點] = [時刻, 去向]（去向是他那時要去的地方；出鎮、被帶走沒有地點的是 None）。
玩家問「某某是不是打這兒經過」問到了，回的是這一筆（他離開這裡後的下一站），不是他現在在哪
（現在在哪是後來又走了幾站的事，問這裡的人不會知道）。
不經過 walk_npc、在一個時辰裡直接換了地方的（被叫去、被帶走、跑去躲），由 sync_places（時辰開頭、時辰過完、玩家每個動作之後）對照
上一次記下的所在（at[人]）補記。只記不擲骰；舊存檔沒有就是空白，懶建立。
"""

from __future__ import annotations

from . import office
from . import townmap
from .world import TICKS_PER_DAY

MAX = 10000
KEEP = {"path": 99, "trail": 95, "alarm": 92, "scent": 90}
ADD = {"path": 60, "trail": 4000, "alarm": 3000, "scent": 6000}
ALARM_TYPES = ("fight", "caught_stealing", "curfew_fine", "private_shop_fined", "quarrel")
ALARM_MIN = 800          # 警戒到這個值以上，閒逛的人才會想繞開
AVOID_PER = 120          # 警戒每這麼多，繞開的機率多 1%
AVOID_CAP = 60           # 繞開的機率最多這麼多（還是擲骰）
LEISURE = ("tavern", "den", "street", "market", "temple", "dock")   # 閒逛會去、繞得開的地方
FAMILIAR_PATH = 3000     # 推薦路線「熟路」：這段路上的慣走路平均到這麼多，算得再短一些
TRAIL_DAYS = 4           # 自己被摸了錢，幾天內還想得到去追
LEFT_DAYS = 7            # 去向記幾天（氣味早就淡光了；留著只是讓存檔不越長越大）


def active(w) -> bool:
    return townmap.version(w) >= 1


def _t(w) -> dict:
    t = w.flags.setdefault("_trails", {"path": {}, "trail": {}, "alarm": {}, "scent": {}})
    return t


def key(a: str, b: str) -> str:
    return f"{a}|{b}" if a < b else f"{b}|{a}"


def _bump(d: dict, k: str, amt: int):
    d[k] = min(MAX, d.get(k, 0) + amt)


# ---------------------------------------------------------------- 留下痕跡

def walked(w, who: str, nodes: list[str]):
    """who 沿著 nodes 走了一段：慣走路、氣味，還有他名下開著的線索。"""
    if not active(w) or len(nodes) < 2:
        return
    t = _t(w)
    edges = [key(a, b) for a, b in zip(nodes, nodes[1:])]
    if who == "player":
        from . import sightings

        at = _place_at_node(w)
        for node in nodes[:-1]:          # 玩家離開的地方、路上經過門口的地方：那裡醒著的人看見你走過（目擊簿）
            if node in at:
                sightings.passing(w, "player", at[node])
    for e in edges:
        _bump(t["path"], e, ADD["path"])
    if who != "player":
        sc = t["scent"].setdefault(who, {})
        for e in edges:
            _bump(sc, e, ADD["scent"])
        for fid, tr in t["trail"].items():
            if tr["who"] == who:
                for e in edges:
                    _bump(tr["v"], e, ADD["trail"])


def _place_at_node(w) -> dict:
    c = townmap._cache(w)
    if "place_at" not in c:
        at: dict = {}
        for pl in sorted(w.map.get("places", {})):
            at.setdefault(w.map["places"][pl]["node"], pl)
        c["place_at"] = at
    return c["place_at"]


def left(w, who: str, place: str, heading: str | None):
    """who 這時候離開 place（或從它門前走過），往 heading 去。

    還沒走到的（一個時辰走不完、停在路上），先記他要去的地方，等他真的走到哪裡（arrived）再改成那裡：
    半路改了主意的，在場的人照他走的方向指的也是他後來到的地方。"""
    if not active(w) or who == "player" or place not in w.map.get("places", {}) or place == heading:
        return
    t = _t(w)
    t.setdefault("left", {}).setdefault(who, {})[place] = [w.clock, heading]
    from . import sightings

    sightings.passing(w, who, place)     # 那裡醒著的人看見他走過（目擊簿；只記、不擲骰）
    if heading is not None and heading in w.map["places"] and w.npcs.get(who, {}).get("location") != heading:
        going = t.setdefault("going", {}).setdefault(who, [])
        if place not in going:
            going.append(place)


def arrived(w, who: str, place: str | None):
    """who 走到了 place：路上還沒定下去向的那幾筆，下一站就是這裡。"""
    t = w.flags.get("_trails") or {}
    if place is None:
        return                    # 還在路上、或不在鎮上：路上的去向先照他要去的地方
    going = (t.get("going") or {}).pop(who, None)
    if not going:
        return
    for pl in going:
        rec = t["left"].get(who, {}).get(pl)
        if rec and pl != place:
            rec[1] = place


def walked_from(w, who: str, nodes: list[str], heading: str | None):
    """沿 nodes 走向 heading：起點那個地方、路上經過門口的地方，都記下他往 heading 去了。"""
    if not active(w) or not nodes:
        return
    at = _place_at_node(w)
    for node in nodes[:-1] if heading and at.get(nodes[-1]) == heading else nodes:
        if node in at:
            left(w, who, at[node], heading)


def sync_places(w):
    """對照上一次記下的所在：換了地方的人記下去向，走到了的把路上還沒定的去向定下來，再記下現在的所在。

    時辰開頭（玩家的動作、眼前的事把人叫走了）、時辰過完（各人做了自己的事以後）、玩家每個動作之後都對一次；
    同一刻裡沿街走過去又被叫去別處的，只算最後到的那一處（在場的人看到的是他往那邊去）。"""
    if not active(w):
        return
    t = _t(w)
    seen = t.setdefault("at", {})
    places = w.map.get("places", {})
    for nid in sorted(w.npcs):
        n = w.npcs[nid]
        cur = n.get("location")
        was = seen.get(nid)
        if was is not None and was != cur:
            rec = t.get("left", {}).get(nid, {}).get(was)
            if not (rec and rec[0] == w.clock and cur is None and n.get("road")):
                left(w, nid, was, cur if cur in places else None)   # 沿街走、還在路上的，walk_npc 這一刻已經記過了
        arrived(w, nid, cur if cur in places else None)
        if cur is None:
            seen.pop(nid, None)
        else:
            seen[nid] = cur


def passed_by(w, place: str) -> bool:
    """這個地方的門口是不是人會走過去（不停下）的路口：鎮口、長街、市裡幾家店門口連著好幾條路。"""
    return len(townmap._graph(w).get(townmap.door(w, place), ())) > 1


def heading_from(w, who: str, place: str):
    """who 最近一次離開 place 時往哪去：[時刻, 去向]；沒記到回 None。"""
    if not active(w) or "_trails" not in w.flags:
        return None
    return w.flags["_trails"].get("left", {}).get(who, {}).get(place)


def open_trail(w, fid: str, who: str, place: str | None):
    """有人追的事（偷到玩家身上）：替這件事開一條線索，從下手的地方起算。"""
    if not active(w) or not place or place not in w.map.get("places", {}):
        return
    tr = _t(w)["trail"].setdefault(fid, {"who": who, "day": w.day, "v": {}})
    for e in around(w, place):
        _bump(tr["v"], e, ADD["trail"])


def alarm(w, place: str | None):
    if not active(w) or not place or place not in w.map.get("places", {}):
        return
    t = _t(w)["alarm"]
    for e in around(w, place):
        _bump(t, e, ADD["alarm"])


def on_fact(w, f: dict):
    """事情發生時：出事的地方記一筆警戒；偷到玩家身上的，替這件事開一條線索。"""
    if not f.get("truth", True):
        return
    if f["type"] in ALARM_TYPES:
        alarm(w, f.get("place"))
    if f["type"] == "theft" and f["roles"].get("victim") == "player" and f["roles"].get("thief") in w.npcs:
        open_trail(w, f["id"], f["roles"]["thief"], f.get("place"))


def around(w, place: str) -> list[str]:
    """一個地點門口連出去的街道邊。"""
    door = townmap.door(w, place)
    return sorted(key(door, nb) for nb, _ in townmap._graph(w).get(door, ()))


# ---------------------------------------------------------------- 變淡

def decay(w):
    """每個時辰過場：每個值乘上保留率（整數），淡到 0 就刪掉。不碰亂數。"""
    if not active(w) or "_trails" not in w.flags:
        return
    t = w.flags["_trails"]

    def fade(d: dict, keep: int):
        for k in list(d):
            v = d[k] * keep // 100
            if v <= 0:
                del d[k]
            else:
                d[k] = v

    fade(t["path"], KEEP["path"])
    fade(t["alarm"], KEEP["alarm"])
    for who in list(t["scent"]):
        fade(t["scent"][who], KEEP["scent"])
        if not t["scent"][who]:
            del t["scent"][who]
    for fid in list(t["trail"]):
        fade(t["trail"][fid]["v"], KEEP["trail"])
        if not t["trail"][fid]["v"]:
            del t["trail"][fid]
    old = w.clock - LEFT_DAYS * TICKS_PER_DAY
    for who in list(t.get("left", {})):
        d = t["left"][who]
        for pl in [pl for pl, rec in d.items() if rec[0] < old]:
            del d[pl]
        if not d:
            del t["left"][who]


# ---------------------------------------------------------------- 讀

def strength(w, channel: str, place: str, sub: str | None = None) -> int:
    """一個地點門口附近某個通道的強度（門口連出去的邊取最大）。"""
    if not active(w) or "_trails" not in w.flags or place not in w.map.get("places", {}):
        return 0
    t = w.flags["_trails"]
    d = t[channel] if sub is None else (t[channel].get(sub, {}) if channel == "scent" else
                                        t["trail"].get(sub, {}).get("v", {}))
    return max((d.get(e, 0) for e in around(w, place)), default=0)


def path_along(w, a: str, b: str) -> int:
    """兩個地點之間那段路的慣走路平均值（推薦路線用）。"""
    if not active(w) or "_trails" not in w.flags:
        return 0
    nodes = townmap.walk_path(w, townmap.door(w, a), townmap.door(w, b))
    es = [key(x, y) for x, y in zip(nodes, nodes[1:])]
    p = w.flags["_trails"]["path"]
    return sum(p.get(e, 0) for e in es) // max(1, len(es))


def avoid(w, n: dict, target: str | None) -> str | None:
    """NPC 要去閒逛的地方最近出過事：擲骰繞開（回家待著）。"""
    if not active(w) or target not in LEISURE or target == n.get("home") or n["id"] in office.patrol(w):
        return target
    if target in (n.get("schedule") or [])[1:3]:   # 白天本來就在那裡做事的，不繞
        return target
    v = strength(w, "alarm", target)
    if v < ALARM_MIN:
        return target
    return n.get("home") if w.roll(min(AVOID_CAP, v / AVOID_PER), "choice") else target


def player_trails(w) -> list[tuple[str, dict]]:
    """玩家自己被摸了錢、幾天內還開著的線索。"""
    if not active(w) or "_trails" not in w.flags:
        return []
    out = []
    for fid, tr in sorted(w.flags["_trails"]["trail"].items()):
        f = w.facts.get(fid)
        if f and f["roles"].get("victim") == "player" and w.day - tr["day"] <= TRAIL_DAYS:
            out.append((fid, tr))
    return out
