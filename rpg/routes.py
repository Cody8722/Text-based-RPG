"""玩家自己走路：角色認得的街、推薦路線、自動走（地圖第 6 支）。

這一支只動玩家「怎麼走」：每走一段照舊是 player.do_move（時間照花、世界照常往前），
所以走路本身不新增任何擲骰。角色認得哪些街、哪幾條路線推薦給玩家，都是從玩家自己已經有的記憶算出來的
（去過哪些地方 visits、出身、見聞錄裡聽來的事），不另存一份，也不碰 world.rng。

- 認得的地方：去過的、出身熟的（BACKGROUND_KNOWN），加上人人都知道的鎮口、長街、市集。
  沒走過卻認得的地方（人人都知道的、出身熟的），認得的不只是名字，還有「從鎮口進來怎麼走過去」：
  那條路（鎮口到那裡最短、能路過的走法）上經過的地方也一起認得（told_ways）。
  不然「認得長街」卻不知道從鎮口怎麼去——地圖上鎮口跟長街不一定相鄰，中間那站不認得就走不到。
- 認得的街：任兩個認得、又是相鄰（townmap.neighbors）的地方之間那段路上的街。
- 推薦路線：只走認得的地方當中途站，給兩三條：最快的、熟路（走自己去得多的地方）、避開
  （繞開巡夜常在的大街和衙門口；夜裡多繞一些；也繞開自己聽說最近出過事的地方；
  還有角色自己記得「走到那裡的那個時辰人很多」的地方——只看 player["crowd"]，角色沒去過、沒看過的地方不算）。
  一樣的只留一條。
  三條都把夜裡的坊門算進去：照這條路走到某一段時正是坊門關著的時辰、這一段又要出入坊門，
  就多算一大段（GATE_SHUT_COST：要說情或翻牆，成不成都擲骰，不成就卡在門前；「避開」另外再加，門前有守門的人）。哪個地方在哪個坊，玩家的地圖上畫得出來；
  深夜坊門要關，是這一帶人人都知道的規矩（跟「夜裡巡夜多」同一類常識）。路線另外記下夜裡要過幾道關著的門（gates）。
- 自動走：玩家選目的地（和一條路線），角色一段一段走過去；每一段走完看一次要不要停下來：
  到了、眼前出了事（分岔）、路上看到事情、碰到說過幾次話的人、夜禁開始了、走到關著的坊門前。
  停下來時可以「繼續往……走」或「就停在這裡」。正在走的路記在 player["walk"]（只在走路時有）。

自動走不在 available_actions 的主清單裡長出新去處（那份清單仍只列相鄰的地方）；目的地由伺服器依角色認得的地方
另外列出（walk_targets），前端只能送清單裡的代號。
"""

from __future__ import annotations

import heapq

from . import night, rapport, townmap
from .content.locations import LOCATIONS, NIGHT_PERIODS
from .world import TICKS_PER_DAY, TICKS_PER_PERIOD

COMMON_KNOWN = ("gate", "street", "market")      # 進鎮的人都知道：鎮口、長街、市集
BACKGROUND_KNOWN = {
    "scholar": ("temple",),
    "escort": ("inn", "yamen"),
    "peddler": ("inn", "dock"),
    "herbalist": ("pharmacy",),
    "heir": ("inn", "tavern"),
    "drifter": ("temple", "dock"),
}
FAMILIAR_SCALE = 0.6        # 熟路：去過的地方當中途站，路程算得短一些
AVOID_PLACES = ("street", "yamen")   # 巡夜常在的大街、衙門口
AVOID_EXTRA = 4             # 避開：每經過一處要避的地方多算幾格
AVOID_NIGHT = 2             # 夜裡再多算幾格
TROUBLE_DAYS = 5            # 自己聽說幾天內在那裡出過事，就算要避開
TROUBLE_TYPES = ("theft_report", "caught_stealing", "fight", "quarrel", "robbery", "beating", "curfew_fine",
                 "private_shop_fined")
CROWD_BUSY = 5              # 角色記得那個時辰平均看到幾個人以上，就算「人很多」（跟地圖上「人很多」同一條線）
CROWD_EXTRA = 3             # 避開：走到時記得人很多的地方，多算幾格
GATE_SHUT_COST = 2 * TICKS_PER_PERIOD   # 夜裡每過一道關著的坊門多算幾格（兩個時辰的路：寧可多繞，也少敲一道門）
MEET_TALKS = 2              # 跟這個人說過幾次話以上，走路碰到就停下來
PLAN_NAMES = {"fast": "最快的", "familiar": "熟路（自己去過、大家常走的）", "avoid": "避開人多眼雜的地方"}


def active(w) -> bool:
    return townmap.version(w) >= 1


# ---------------------------------------------------------------- 認得的地方與街

ENTRY = "gate"              # 外地人都從鎮口進來：沒走過卻認得的地方，認得的是從這裡過去的路


def told_places(w) -> tuple[str, ...]:
    """沒走過也認得的地方：人人都知道的，加上出身熟的。"""
    return tuple(COMMON_KNOWN) + tuple(BACKGROUND_KNOWN.get(w.player.get("background"), ()))


def told_ways(w) -> list[str]:
    """沒走過卻認得的地方，從鎮口過去那條路上經過的地方（含兩端）。

    只看地圖（不看玩家的記憶、不碰亂數），照 townmap.route 的最短走法；同一張圖、同一個出身算出來一定一樣，
    放在地圖暫存裡（不進存檔、不進雜湊）。"""
    if not active(w) or ENTRY not in w.map.get("places", {}):
        return []
    c = townmap._cache(w)
    k = ("told_ways", told_places(w))
    if k not in c:
        out = {ENTRY}
        for x in k[1]:
            if x in w.map["places"] and x != ENTRY:
                out.add(x)
                out.update(townmap.route(w, ENTRY, x))
        c[k] = sorted(out)
    return c[k]


def known_places(w) -> list[str]:
    p = w.player
    out = set(told_places(w)) | set(told_ways(w))
    out |= set(p.get("visits", {}))
    if p.get("location"):
        out.add(p["location"])
    return sorted(x for x in out if x in LOCATIONS and x in w.map.get("places", {}))


def _known_hops(w) -> dict[str, list[str]]:
    kp = set(known_places(w))
    return {a: [b for b in townmap.neighbors(w, a) if b in kp] for a in sorted(kp)}


def known_edges(w) -> list[tuple[str, str]]:
    """認得的街：相鄰的兩個認得的地方之間，那段路經過的每一條街道邊（排好序、不重複）。"""
    out = set()
    for a, nbs in _known_hops(w).items():
        for b in nbs:
            path = townmap.walk_path(w, townmap.door(w, a), townmap.door(w, b))
            for x, y in zip(path, path[1:]):
                out.add((x, y) if x < y else (y, x))
    return sorted(out)


# ---------------------------------------------------------------- 推薦路線

def _trouble(w) -> set[str]:
    """自己聽說幾天內出過事的地方（玩家知道的事實；只看玩家知道的）。"""
    out = set()
    for fid, k in w.player["knows"].items():
        f = w.facts.get(fid)
        if f and f["type"] in TROUBLE_TYPES and f.get("place") and w.day - f["day"] <= TROUBLE_DAYS:
            out.add(f["place"])
    return out


def remembered_busy(w, loc: str, period: int) -> bool:
    """角色記不記得 loc 在這個時辰人很多：只讀角色自己去過時看到的（player["crowd"]，pins.note_crowd 記的）。
    沒在這個時辰去過、或根本沒去過，就是不知道——不算擠。"""
    rec = (w.player.get("crowd") or {}).get(loc, {}).get(str(period))
    return bool(rec and rec[0] and rec[1] / rec[0] >= CROWD_BUSY)


def _period_at(w, ticks_later: int) -> int:
    return ((w.clock + ticks_later) % TICKS_PER_DAY) // TICKS_PER_PERIOD


def gate_shut_at(w, a: str, b: str, leave: int) -> bool:
    """照路線走到 a、幾格以後（leave）要往 b 去：這一段要不要出入坊門、那時坊門關不關。
    只用玩家看得到的東西：兩個地方在不在同一個坊（地圖上看得到）、深夜關門的規矩。"""
    t = w.clock + leave
    return night.crosses_gate(w, a, b) and night.gate_shut(w, (t % TICKS_PER_DAY) // TICKS_PER_PERIOD, t // TICKS_PER_DAY + 1)


def _cost(w, kind: str, a: str, b: str, trouble: set[str], visits: dict, arrive: int = 0) -> float:
    """arrive：照這條路走，大約幾格以後走到 a、從 a 出發（用來看那時是哪個時辰、坊門開不開）。"""
    extra = 0
    if gate_shut_at(w, a, b, arrive):
        # 關著的坊門：得敲門說情或翻牆，成不成都要擲骰，不成就卡在門前——每一道都算一大段路
        extra = GATE_SHUT_COST
        if kind == "avoid":
            # 門前有守門的人，說情、翻牆都要驚動人：對「避開人多眼雜」來說，跟巡夜常在的大街一樣要躲
            extra += AVOID_EXTRA + AVOID_NIGHT
    return _walk_cost(w, kind, a, b, trouble, visits, arrive) + extra


def _walk_cost(w, kind: str, a: str, b: str, trouble: set[str], visits: dict, arrive: int = 0) -> float:
    t = townmap.move_ticks(w, a, b)
    if kind == "familiar":
        from . import trails

        busy = trails.path_along(w, a, b) >= trails.FAMILIAR_PATH     # 大家常走的街（痕跡層的慣走路）
        return t * (FAMILIAR_SCALE if b in visits else 1) * (0.8 if busy else 1)
    if kind == "avoid":
        extra = 0
        if b in AVOID_PLACES or b in trouble:
            extra += AVOID_EXTRA + (AVOID_NIGHT if w.period in NIGHT_PERIODS else 0)
        if remembered_busy(w, b, _period_at(w, arrive + t)):
            extra += CROWD_EXTRA
        return t + extra
    return t


def _shortest(w, src: str, dest: str, kind: str) -> list[str] | None:
    hops = _known_hops(w)
    trouble = _trouble(w) if kind == "avoid" else set()
    visits = w.player.get("visits", {})
    dist, prev, when = {src: 0.0}, {src: None}, {src: 0}
    pq = [(0.0, src)]
    while pq:
        d, u = heapq.heappop(pq)
        if u == dest:
            break
        if d > dist[u]:
            continue
        for v in hops.get(u, ()):
            if v != dest and not townmap.passable(v):
                continue                 # 不從人家宅子、賭坊裡穿過去
            nd = d + _cost(w, kind, u, v, trouble, visits, when[u])
            if nd < dist.get(v, float("inf")) - 1e-9:
                dist[v], prev[v] = nd, u
                when[v] = when[u] + townmap.move_ticks(w, u, v)
                heapq.heappush(pq, (nd, v))
    if dest not in prev:
        return None
    out, cur = [], dest
    while cur is not None:
        out.append(cur)
        cur = prev[cur]
    return out[::-1][1:]


def plans(w, dest: str) -> list[dict]:
    """到 dest 的推薦路線（只用認得的地方當中途站）：最多三條，一樣的只留一條。"""
    src = w.player.get("location")
    if not active(w) or not src or dest == src or dest not in known_places(w):
        return []
    out, seen = [], set()
    for kind in ("fast", "familiar", "avoid"):
        hops = _shortest(w, src, dest, kind)
        if not hops or tuple(hops) in seen:
            continue
        seen.add(tuple(hops))
        ticks = sum(townmap.move_ticks(w, a, b) for a, b in zip([src] + hops, hops))
        plan = {"kind": kind, "name": PLAN_NAMES[kind], "hops": hops, "ticks": ticks,
                "via": [LOCATIONS[h]["name"] for h in hops[:-1]], "gates": shut_gates(w, src, hops)}
        if kind == "avoid":
            plan["busy_skipped"] = _busy_skipped(w, src, out[0]["hops"] if out else [], hops)
        out.append(plan)
    return out


def shut_gates(w, src: str, hops: list[str]) -> int:
    """照這條路走（不算在門前等的工夫），會碰上幾段「要出入坊門、那時門又關著」。"""
    n, t, cur = 0, 0, src
    for h in hops:
        if gate_shut_at(w, cur, h, t):
            n += 1
        t += townmap.move_ticks(w, cur, h)
        cur = h
    return n


def _busy_skipped(w, src: str, fast: list[str], hops: list[str]) -> list[str]:
    """避開的路線比最快的那條少經過哪些「角色記得走到時人很多」的地方（給玩家看的理由；只用角色自己的記憶）。"""
    def busy(route):
        out, t, cur = [], 0, src
        for h in route[:-1]:
            t += townmap.move_ticks(w, cur, h)
            cur = h
            if remembered_busy(w, h, _period_at(w, t)):
                out.append(h)
        return out
    mine = set(busy(hops))
    return [LOCATIONS[h]["name"] for h in busy(fast) if h not in mine]


def walk_targets(w) -> list[dict]:
    """自動走可以選的目的地：認得、走得到（只經過認得的地方）的地方，各附推薦路線。"""
    if not active(w) or w.pending or w.player.get("talking_to") or w.player.get("jailed_until", 0) >= w.day:
        return []
    out = []
    for loc in known_places(w):
        ps = plans(w, loc)
        if ps:
            out.append({"id": f"goto:{loc}", "place": loc, "name": LOCATIONS[loc]["name"], "plans": ps})
    return out


def plan_for(w, action_id: str) -> list[str] | None:
    """goto:<地點>[:<路線>] → 要走的中途站（最後一站是目的地）；不在清單上回傳 None。"""
    _, _, rest = action_id.partition(":")
    dest, _, kind = rest.partition(":")
    for t in walk_targets(w):
        if t["place"] == dest:
            for pl in t["plans"]:
                if pl["kind"] == (kind or "fast"):
                    return list(pl["hops"])
            return list(t["plans"][0]["hops"]) if not kind else None
    return None


# ---------------------------------------------------------------- 自動走

STOP_KINDS = ("witness", "overheard", "speech", "distant", "approach", "scene", "action", "notice", "mischief")


def walking(w) -> dict | None:
    return w.player.get("walk")


def step(w, hops: list[str] | None = None):
    """走下一段。hops 有給就是剛開始走（換一條新路線）。"""
    from . import player as P

    p = w.player
    if hops is not None:
        p["walk"] = {"dest": hops[-1], "hops": list(hops)}
    wk = p.get("walk")
    if not wk or not wk["hops"]:
        p.pop("walk", None)
        return
    nxt = wk["hops"][0]
    if nxt not in townmap.neighbors(w, p["location"]):
        P.sim.beat(w, "system", f"往{LOCATIONS[wk['dest']]['name']}的路從這裡接不上了，你停了下來。")
        p.pop("walk", None)
        return
    curfew_before = night.curfew(w)
    mark = len(w.feed)
    P.do_move(w, nxt, goal=wk["dest"])
    if p["location"] != nxt:
        if (w.pending or {}).get("kind") == "ward_gate":
            wk["stop"] = "gate"          # 停在關著的坊門前：這趟還沒放棄，過了門可以接著走
        else:
            p.pop("walk", None)          # 門關著（店）之類的：走不過去
        return
    wk["hops"].pop(0)
    reason = _stop_reason(w, w.feed[mark:], curfew_before)
    if not wk["hops"]:
        p.pop("walk", None)
        return
    wk["stop"] = reason
    if reason == "curfew":
        P.sim.beat(w, "system", f"夜禁了。要停在{LOCATIONS[p['location']]['name']}，還是冒險繼續往{LOCATIONS[wk['dest']]['name']}走？",
                   tag={"what": "curfew_start", "night": True, "goal": wk["dest"]})


def _stop_reason(w, beats: list[dict], curfew_before: bool) -> str | None:
    if w.pending:
        return "pending"
    if any(b["kind"] in STOP_KINDS for b in beats):
        return "event"
    if not curfew_before and night.curfew(w):
        return "curfew"
    p = w.player
    for nid in w.present_npcs(p["location"]):
        if nid in p["met"] and rapport.acquaint(p).get(nid, {}).get("talks", 0) >= MEET_TALKS:
            return "met"
    return None


def stop(w):
    w.player.pop("walk", None)


def passed(w, dest: str):
    """在坊門前說情、翻牆過去了，走到了 dest：自動走的那一站算走完了；到底了就不再走。"""
    p = w.player
    wk = p.get("walk")
    if not wk or p.get("location") != dest or not wk.get("hops") or wk["hops"][0] != dest:
        return
    wk["hops"].pop(0)
    if not wk["hops"]:
        p.pop("walk", None)
    else:
        wk["stop"] = "gate"


def walk_actions(w, act_) -> list[dict]:
    """正在走路（停在半路）時的兩個選項：繼續走、就停在這裡。"""
    wk = walking(w)
    if not wk or not wk.get("hops") or w.pending or w.player.get("talking_to"):
        return []
    nxt = wk["hops"][0]
    if nxt not in townmap.neighbors(w, w.player["location"]):
        return []
    return [act_("walk_on", f"繼續往{LOCATIONS[wk['dest']]['name']}走（下一段到{LOCATIONS[nxt]['name']}）", "move"),
            act_("walk_stop", "就停在這裡", "move")]


def view(w) -> dict | None:
    """給前端：正在走的路（目的地、還剩的站、這回停下來的原因；auto＝前端可以自己接著走下一段）。"""
    wk = walking(w)
    if not wk or not wk.get("hops"):
        return None
    reason = wk.get("stop")
    return {"dest": LOCATIONS[wk["dest"]]["name"], "next": LOCATIONS[wk["hops"][0]]["name"],
            "left": [LOCATIONS[h]["name"] for h in wk["hops"]], "stop": reason, "auto": reason is None}
