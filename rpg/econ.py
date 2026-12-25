"""玩家經濟的模擬統計（開發工具，不會劇透：只印數字）。

用一個「老實過日子」的腳本玩家（不偷、不賭、不借錢）在很多個 seed 上跑幾十天，看錢夠不夠活：
白天找正當的活做（依出身與技能，動作清單裡有什麼就做什麼），入夜找地方睡，傷得重了就歇著。

  python -m rpg.cli econ --seeds 40 --days 60
  python -m rpg.cli econ --seeds 40 --days 60 --policy frugal   # 一樣做活，但永遠睡廟裡（不花住店錢）
  python -m rpg.cli econ --seeds 40 --days 60 --policy idle     # 什麼活都不做，對照組
  python -m rpg.cli econ --seeds 40 --days 60 --skills herbal   # 每一局都帶草藥學（賣藥草要先買藥鋤、上山採）

腳本玩家只能從 `available_actions` 挑 id——跟真玩家一樣，不能憑空做事。
"""

from __future__ import annotations

from . import townmap
from .world import COST, TICKS_PER_DAY, TICKS_PER_PERIOD
from .content.locations import LOCATIONS, NIGHT_PERIODS

# 正當收入的動作（依優先順序）；腳本玩家看到就做
INCOME_KINDS = ("cure", "stall", "work_dock", "work")   # 上山採藥（gather）不直接進帳，賣出去才算
WORK_PLACES = ("market", "dock")       # 找不到活時往這些地方走


def path_step(w, src: str, dst: str | None) -> str | None:
    """從 src 往 dst 走的下一步（相鄰地點的最短路；有地圖時照路程）。dst 是 None（人還在路上）就不走。"""
    if src == dst or dst is None or src is None:
        return None
    path = townmap.route(w, src, dst)
    return path[0] if path else None


def _gather_in_time(w, loc) -> bool:
    """現在去鎮口上山採一趟、再走到市集，還趕得上擺最後一趟攤嗎？"""
    from . import herbs, vocation

    day0 = w.clock // TICKS_PER_DAY * TICKS_PER_DAY
    close = day0 + (max(vocation.STALL_PERIODS) + 1) * TICKS_PER_PERIOD - COST["work"]
    back = w.clock + (walk_ticks(w, loc, "gate") or 0) + herbs.GATHER_TICKS + (walk_ticks(w, "gate", "market") or 0)
    return back <= close


def walk_ticks(w, src: str, dst: str) -> int | None:
    """從 src 走到 dst 一共要幾格時間（走不到回 None）。"""
    if src == dst:
        return 0
    path = townmap.route(w, src, dst)
    if not path:
        return None
    total, cur = 0, src
    for nxt in path:
        total += townmap.move_ticks(w, cur, nxt)
        cur = nxt
    return total


def _reach(w, loc: str, dst: str, left: int, state: dict) -> bool:
    """天亮前走得到。今晚已經在坊門前說情不成、掉頭回來過：要過坊門的地方就不再去碰（就地將就），
    不然會整夜在門前來回。還沒碰過門的，照舊走過去、到門前再敲。"""
    from . import night

    t = walk_ticks(w, loc, dst)
    if t is None or t >= left:
        return False
    if state.get("gate_night") == w.day and night.gate_shut(w):
        way = night.route_gates(w, loc, dst)
        return not (way and way[0])
    return True


def choose(w, policy: str, state: dict) -> str:
    from . import player as P

    acts = P.available_actions(w)
    ids = [a["id"] for a in acts]
    kinds = {}
    for a in acts:
        kinds.setdefault(a["id"].split(":")[0], a["id"])
    p = w.player
    if w.pending and w.pending.get("kind") == "ward_gate":
        # 深夜坊門關了：老實人先敲門說情，不翻牆；今晚在這道門前已經被拒過，就近求借宿，再不成就回頭找地方將就
        here = w.pending.get("place")
        refused = any(r.get("tag") == "ward_plead" and not r.get("hit") and r.get("day") == w.day
                      and r.get("period") == w.period and r.get("place") == here for r in w.flags.get("_roll_log", []))
        if not refused and "pend:plead" in ids:
            return "pend:plead"
        state["gate_night"] = w.day
        for pref in ("pend:lodge", "pend:leave"):
            if pref in ids:
                return pref
        return ids[0]
    if w.pending:
        # pend:partial 原本是「欠債被找上門，先還一部分」；熟人開口時同一個 id 是「把身上的錢全給」，
        # 老實過日子的腳本不會掏空自己去幫忙（夠錢時照樣給，見下面 ids[0]），改陪對方坐一會兒
        own_debt = w.pending.get("kind") != "plea"
        prefs = ("pend:ignore", "pend:leave", "pend:watch", "pend:pay") + (("pend:partial",) if own_debt else ("pend:comfort",))
        for pref in prefs:
            if pref in ids:
                return pref
        return ids[0]
    if P.jailed(w):
        return ids[0]
    if p.get("talking_to"):
        from . import vocation

        wants_herbs = "herbal" in vocation.stall_trades(w) or state.get("gather_any")
        from . import herbs

        cash_ok = p["money"] >= herbs.price(p["talking_to"]) + 12      # 跟走過去買時一樣，留一頓飯錢的底
        if policy != "idle" and wants_herbs and cash_ok and "buy_tools" in kinds and state.get("tools_try") != w.day:
            state["tools_try"] = w.day
            return kinds["buy_tools"]
        if policy != "idle" and "buy_iron" in kinds and state.get("iron_try") != w.day:
            state["iron_try"] = w.day
            return kinds["buy_iron"]
        if policy != "idle" and "sell_herbs" in kinds and state.get("sell_try") != w.day:
            state["sell_try"] = w.day
            return kinds["sell_herbs"]
        if policy != "idle" and "work" in kinds:
            return kinds["work"]
        return "end_talk" if "end_talk" in ids else ids[-1]
    loc = p["location"]
    if "eat" in kinds:            # 餓著就先吃飯（睡覺補不回來）
        return "eat"
    if "alms_gruel" in kinds:     # 買不起飯：廟前的施粥
        return "alms_gruel"
    night = w.period in NIGHT_PERIODS
    if night:                     # 睡覺只在入夜出現；白天累了也只能撐到晚上
        if "sleep_lodged" in ids:             # 關在坊門外求到了地鋪：錢給過了，就睡
            return "sleep_lodged"
        inn_ok = policy != "frugal" and p["money"] >= 40
        if "rest_inn" in ids and inn_ok:
            return "rest_inn"
        # 天亮前走得到才往那裡走（有了地圖，從鎮邊走回來可能要走掉大半夜）
        left = TICKS_PER_DAY - w.clock % TICKS_PER_DAY
        reach = lambda dst: _reach(w, loc, dst, left, state)  # noqa: E731
        if inn_ok and reach("inn"):
            # 住得起客棧就往客棧走；回客棧的路上可能先經過廟，不在廟裡將就
            nxt = path_step(w, loc, "inn")
            if nxt and f"move:{nxt}" in ids:
                return f"move:{nxt}"
        if "sleep_temple" in ids:
            return "sleep_temple"
        if reach("temple"):
            nxt = path_step(w, loc, "temple")
            if nxt and f"move:{nxt}" in ids:
                return f"move:{nxt}"
        if "sleep_rough" in ids:              # 哪兒都趕不到了：就地將就一夜
            return "sleep_rough"
        nxt = path_step(w, loc, "temple")
        return f"move:{nxt}" if nxt and f"move:{nxt}" in ids else "wait"
    if policy == "idle":
        return "wait"
    from . import herbs, vocation

    # 賣藥草的：先買藥鋤（錢夠、賣家有貨），身上沒藥草就趁早上山採。
    # state["gather_any"]（herbstats 用）：不會草藥的出身也上山採，採到的拿去濟世堂賣
    stall_herbal = "herbal" in vocation.stall_trades(w)
    herbal = stall_herbal or state.get("gather_any")
    if herbal and not stall_herbal and herbs.count(w) and state.get("sell_go") != w.day and \
            w.period not in NIGHT_PERIODS and (herbs.count(w) >= 4 or p.get("gathered_day") == w.day):
        bai = w.npcs.get(herbs.BUYER)
        if bai and w.free(herbs.BUYER) and bai["location"]:
            if bai["location"] == loc and f"talk:{herbs.BUYER}" in ids:
                state["sell_go"] = w.day
                return f"talk:{herbs.BUYER}"
            nxt = path_step(w, loc, bai["location"])
            if nxt and f"move:{nxt}" in ids:
                return f"move:{nxt}"
    if herbal and not herbs.has_tools(w) and p["money"] >= herbs.TOOL_PRICE + 12 and state.get("tools_try") != w.day:
        seller = next((n for n in herbs.seller_ids(w) if herbs.stock(w, n) > 0 and w.free(n)
                       and p["money"] >= herbs.price(n) + 12 and w.npcs[n]["location"]), None)
        if seller:
            if w.npcs[seller]["location"] == loc and f"talk:{seller}" in ids:
                return f"talk:{seller}"
            nxt = path_step(w, loc, w.npcs[seller]["location"])
            if nxt and f"move:{nxt}" in ids:
                return f"move:{nxt}"
    if herbal and not herbs.has_tools(w) and policy != "idle" and not herbs.active_sellers(w):
        # 鎮上沒人賣藥鋤了（暫時賣完的話就等行商補貨）：自己綁一副（木柄藤條上山砍、鐵件跟船家或行商買）
        got = herbs.inv(w)
        if "make_tools" in kinds:
            return "make_tools"
        if "cut_wood" in kinds:
            return "cut_wood"
        if not got.get(herbs.IRON) and state.get("iron_go") != w.day:
            src = next((n for n in herbs.IRON_SELLERS if herbs.iron_stock(w, n) > 0 and w.free(n)
                        and w.npcs[n]["location"] and p["money"] >= herbs.IRON_PRICE[n] + 12), None)
            if src:
                if w.npcs[src]["location"] == loc and f"talk:{src}" in ids:
                    state["iron_go"] = w.day
                    return f"talk:{src}"
                nxt = path_step(w, loc, w.npcs[src]["location"])
                if nxt and f"move:{nxt}" in ids:
                    return f"move:{nxt}"
        if not got.get(herbs.WOOD) and p.get("wood_day") != w.day and w.period in herbs.GATHER_PERIODS:
            nxt = path_step(w, loc, "gate")
            if nxt and f"move:{nxt}" in ids:
                return f"move:{nxt}"
    # 手上還有藥草、上山一趟回來市集已經收了：先把手上的賣掉（有了地圖，鎮口、市集可能隔得很遠）
    late = herbs.count(w) and not _gather_in_time(w, loc)
    if "gather" in kinds and herbs.count(w) < 4 and not late:
        return "gather"
    if herbal and herbs.has_tools(w) and herbs.count(w) < 4 and p.get("gathered_day") != w.day and \
            w.period in herbs.GATHER_PERIODS and not late:
        nxt = path_step(w, loc, "gate")
        if nxt and f"move:{nxt}" in ids:
            return f"move:{nxt}"
    if herbal and herbs.count(w) and vocation.can_work(w) and w.period <= max(vocation.STALL_PERIODS) and loc != "market":
        nxt = path_step(w, loc, "market")
        if nxt and f"move:{nxt}" in ids:
            return f"move:{nxt}"
    for k in INCOME_KINDS[:3]:
        if k in kinds:
            # 做完這一趟就趕不回去睡了（有了地圖，碼頭、市集可能離住處很遠）：今天收工，先往回走
            home = "inn" if policy != "frugal" and p["money"] >= 40 else "temple"
            far = walk_ticks(w, loc, home)
            done = w.clock + P.action_ticks(kinds[k], w) if isinstance(P.action_ticks(kinds[k], w), int) else w.clock
            dawn = (w.clock // TICKS_PER_DAY + 1) * TICKS_PER_DAY
            if far and done + far >= dawn:
                nxt = path_step(w, loc, home)
                if nxt and f"move:{nxt}" in ids:
                    return f"move:{nxt}"
            return kinds[k]
    if not vocation.can_work(w):
        # 今天的活做完了：往住處走（有了地圖，住處可能很遠，等到入夜才走就趕不上睡）
        home = "inn" if policy != "frugal" and p["money"] >= 40 else "temple"
        nxt = path_step(w, loc, home)
        return f"move:{nxt}" if nxt and f"move:{nxt}" in ids else "wait"
    # 熟人那裡的零活：好感夠的話，跟在場的店家聊聊、問問有沒有活
    for a in acts:
        if a["id"].startswith("talk:") and state.get("asked", {}).get(a["id"]) != w.day:
            state.setdefault("asked", {})[a["id"]] = w.day
            return a["id"]
    places = ("market", "dock") if vocation.stall_trades(w) else ("dock", "market")
    target = places[0] if state.get("tries", 0) < 2 else places[state.setdefault("turn", 0) % 2]
    if loc == target:
        state["turn"] = state.get("turn", 0) + 1
        state["tries"] = state.get("tries", 0) + 1
        return "wait"
    nxt = path_step(w, loc, target)
    return f"move:{nxt}" if nxt and f"move:{nxt}" in ids else "wait"


def run(seed: int, background: str, days: int = 60, policy: str = "work", skills=(), allow_holdout: bool = False,
        setup=None, on_day=None, keep_world: bool = False) -> dict:
    """policy 可以是函式 policy(w, state) → 動作 id（量測工具自己的腳本玩家，例如潮汐的「到處走、跟人聊」）。
    setup(w)：開局後、第一步前呼叫一次；on_day(w)：每換一天呼叫一次（給量測工具用，例如潮汐；預設都不用）。"""
    from . import holdout, player as P
    from .world import new_world

    holdout.refuse("econ", [seed], allow_holdout)
    w = new_world(seed, background, skills)
    if setup:
        setup(w)
    start_day = w.day
    lo = w.player["money"]
    broke_days = 0
    seen_day = w.day
    income = 0
    state: dict = {}
    steps = 0
    while w.day - start_day < days and steps < days * 120:
        steps += 1
        before = w.player["money"]
        aid = policy(w, state) if callable(policy) else choose(w, policy, state)
        try:
            P.perform(w, aid)
        except P.ActionError:
            P.perform(w, "wait")
        gained = w.player["money"] - before
        if gained > 0 and aid.split(":")[0] in INCOME_KINDS:
            income += gained
        if w.day != seen_day:
            seen_day = w.day
            if on_day:
                on_day(w)
            lo = min(lo, w.player["money"])
            if w.player["money"] < P.DAILY_COST:
                broke_days += 1
    p = w.player
    return {"seed": seed, "bg": background, "money": p["money"], "low": lo, "broke_days": broke_days,
            "income_per_day": round(income / max(1, days), 1), "health": p["health"],
            "hungry": p.get("hungry_days", 0), **({"world": w} if keep_world else {})}


def report(seeds: int = 40, days: int = 60, policy: str = "work", backgrounds=None, first_seed: int = 1,
           skills=(), allow_holdout: bool = False) -> dict:
    from . import holdout
    from .player import BACKGROUNDS

    holdout.refuse("econ", range(first_seed, first_seed + seeds), allow_holdout)
    out = {}
    for bg in backgrounds or BACKGROUNDS:
        rows = [run(s, bg, days, policy, skills, allow_holdout=allow_holdout) for s in range(first_seed, first_seed + seeds)]
        money = sorted(r["money"] for r in rows)
        out[bg] = {
            "median": money[len(money) // 2], "p10": money[len(money) // 10], "p90": money[len(money) * 9 // 10],
            "max": money[-1], "broke_worlds": sum(1 for r in rows if r["broke_days"] >= 3),
            "income_per_day": round(sum(r["income_per_day"] for r in rows) / len(rows), 1),
            "n": len(rows),
        }
    return out
