"""上山採藥的統計（開發工具，不會劇透：只印數字）。

用 econ 的「老實過日子」腳本玩家在很多個 seed 上跑幾十天，但每個出身都會去買藥鋤、上山採藥
（會草藥的擺藥草攤賣，不會的拿去濟世堂賣），數：上山幾趟、藥鋤從哪來（雜貨攤、行商、接手的鎮民、自己綁）、有沒有人接手賣藥鋤、採到幾把、採錯幾把（依第幾趟分段看熟練）、
濟世堂收了幾把。

  python -m rpg.cli herbs --seeds 100 --days 60
  python -m rpg.cli herbs --seeds 100 --days 60 --bg escort,scholar
  python -m rpg.cli herbs --seeds 100 --days 60 --no-chen   # 對照：雜貨攤攤主一開始就不在，看工具從哪來、多久有人接手

腳本玩家只能從 `available_actions` 挑 id，跟真玩家一樣。
"""

from __future__ import annotations

from collections import Counter

TRIP_BANDS = ((1, 3), (4, 8), (9, 15), (16, 999))   # 第幾趟上山


def band(t: int) -> str:
    for lo, hi in TRIP_BANDS:
        if lo <= t <= hi:
            return f"{lo}-{hi}" if hi < 999 else f"{lo}+"
    return "?"


def tool_source(nid: str) -> str:
    from . import herbs

    return "trader" if nid == herbs.TRADER else "chen" if nid == "chenbo" else "successor"


def run(seed: int, background: str, days: int = 60, skills=(), no_chen: bool = False) -> dict:
    from . import econ, herbs, holdout
    from . import player as P
    from .world import new_world

    holdout.refuse("herbs", [seed], False)
    w = new_world(seed, background, skills)
    if no_chen:
        # 對照組：玩家抵達時雜貨攤的攤主已經離鎮（開發工具的假設情境，只為了量「沒有雜貨攤時工具從哪來」）
        w.npcs["chenbo"]["status"] = "fled"
        w.npcs["chenbo"]["location"] = None
    start = w.day
    state = {"gather_any": True}
    c = Counter()
    steps = 0
    while w.day - start < days and steps < days * 120:
        steps += 1
        aid = econ.choose(w, "work", state)
        n0, b0, m0 = herbs.count(w), herbs.wrong(w), w.player["money"]
        had, talk = herbs.has_tools(w), w.player.get("talking_to")
        try:
            P.perform(w, aid)
        except P.ActionError:
            P.perform(w, "wait")
        if aid == "gather":
            t = w.player.get("herb_trips", 0)
            k = band(t)
            c["trips"] += 1
            c[f"trips:{k}"] += 1
            c[f"got:{k}"] += max(0, herbs.count(w) - n0)
            c[f"bad:{k}"] += max(0, herbs.wrong(w) - b0)
        elif aid == "sell_herbs":
            c["sold"] += max(0, w.player["money"] - m0) // herbs.BUY_PRICE
            c["sold_coin"] += max(0, w.player["money"] - m0)
            c["thrown"] += b0 - herbs.wrong(w)
        elif aid == "buy_tools" and not had and herbs.has_tools(w):
            c[f"tool:{tool_source(talk)}"] += 1
        elif aid == "make_tools" and herbs.has_tools(w):
            c["tool:made"] += 1
        elif aid == "make_tools":
            c["make_failed"] += 1
        elif aid.startswith("stall:herbal"):
            c["stall_coin"] += max(0, w.player["money"] - m0)
    c["money"] = w.player["money"]
    c["takeovers"] = len(w.flags.get("_takeovers", []))
    c["no_seller_at_end"] = int(not herbs.active_sellers(w))
    tk = w.flags.get("_takeovers", [])
    if tk:
        c["takeover_wait"] = max(0, tk[0]["day"] - start)
    return dict(c)


def report(seeds: int = 100, days: int = 60, backgrounds=None, first_seed: int = 1, skills=(), no_chen=False) -> dict:
    from . import holdout
    from .player import BACKGROUNDS

    holdout.refuse("herbs", range(first_seed, first_seed + seeds), False)
    out = {}
    for bg in backgrounds or BACKGROUNDS:
        total = Counter()
        games_with_trips = 0
        for s in range(first_seed, first_seed + seeds):
            r = run(s, bg, days, skills, no_chen)
            games_with_trips += bool(r.get("trips"))
            total["games_with_takeover"] += bool(r.get("takeovers"))
            total.update(r)
        out[bg] = {"n": seeds, "games_with_trips": games_with_trips, **total}
    return out


def lines(r: dict) -> list[str]:
    out = []
    for bg, t in r.items():
        trips = t.get("trips", 0)
        out.append(f"{bg}: {t['n']} 局，有上山的 {t['games_with_trips']} 局，共上山 {trips} 趟"
                   f"，每局平均剩 {t.get('money', 0) // max(1, t['n'])} 文")
        for lo, hi in TRIP_BANDS:
            k = band(lo)
            n = t.get(f"trips:{k}", 0)
            if n:
                got, bad = t.get(f"got:{k}", 0), t.get(f"bad:{k}", 0)
                out.append(f"    第 {k} 趟：{n} 趟，每趟採到 {got / n:.1f} 把，採錯率 {100 * bad / max(1, got):.0f}%")
        if t.get("sold") or t.get("thrown"):
            out.append(f"    濟世堂收了 {t.get('sold', 0)} 把（{t.get('sold_coin', 0)} 文），挑出扔掉 {t.get('thrown', 0)} 把")
        src = {"chen": "雜貨攤", "trader": "行商", "successor": "接手的鎮民", "made": "自己綁"}
        tools = "、".join(f"{v} {t.get('tool:' + k, 0)}" for k, v in src.items())
        out.append(f"    藥鋤來源：{tools}（綁壞了 {t.get('make_failed', 0)} 次）")
        out.append(f"    有人接手賣藥鋤的局：{t.get('games_with_takeover', 0)}，共接手 {t.get('takeovers', 0)} 次；"
                   f"（第一次接手平均在玩家抵達後第 {t.get('takeover_wait', 0) / max(1, t.get('games_with_takeover', 0)):.1f} 天）；"
                   f"局末沒有鎮民在賣藥鋤的局：{t.get('no_seller_at_end', 0)}")
        if t.get("stall_coin"):
            out.append(f"    藥草攤收入 {t['stall_coin']} 文")
    return out
