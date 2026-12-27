"""珠子帳本的量測（開發工具，只印數字，不劇透）：`python -m rpg.cli beads`。

腳本玩家在很多個種子上過幾十天，局末用 beads.scan 推一次帳本，數：
- 每局幾顆（玩家抵達之後才開的；各類分開）；玩家自己是當事人的幾顆。
- 各類傳到玩家耳裡的比例：到局末知道（任何一條相關事實）／趁還沒了結就知道。
- 串接：由別顆引出（開頭事實往回四層原因裡有別顆的事實）、引出別顆；次要：跟另一顆（前後七天內開的）有同一個當事人。
- 結局分布。
- 方向感基準：玩家抵達後每一天，手上有沒有「知道、還沒了結」的珠子；有幾成的日子至少一顆、平均幾顆、
  最長連續幾天一顆都沒有。除了平均也列最差的幾局。

只讀世界：帳本不寫進 world、不碰 world.rng；腳本玩家照 econ／playcheck／scenestats 原本的挑法。
"""

from __future__ import annotations

import random
import statistics as st
from collections import Counter, defaultdict

from . import beads

POLICIES = ("work", "honest", "wander", "social")
SHARE_DAYS = 7


def _chooser(policy: str, seed: int, bg: str):
    from . import econ, playcheck, scenestats
    from . import player as P

    rng = random.Random(f"beads:{policy}:{bg}:{seed}")
    if policy == "work":
        return lambda w, state: econ.choose(w, "work", state)
    if policy == "honest":
        return lambda w, state: playcheck.choose_honest(w, P.available_actions(w), rng, state)[0]
    if policy == "wander":
        return lambda w, state: scenestats.choose_wander(w, state, rng)
    if policy == "social":
        return lambda w, state: choose_social(w, state, rng)
    raise ValueError(policy)


SOCIAL_TALK = 0.45      # 白天手上沒事時，跟眼前的人搭話的機會（每人一天最多聊一回）
SOCIAL_CHATS = 2        # 搭上話以後閒聊幾句再走


def choose_social(w, state: dict, rng) -> str:
    """常跟人聊天的老實人：照 econ 的 work 過日子（做活、吃飯、睡覺），白天得空就跟眼前的人聊兩句。
    量「交到朋友以後，熟人有急事會不會來找你」用；不偷不搶，熟人開口照 econ 的做法回應。"""
    from . import econ
    from . import player as P

    p = w.player
    if w.pending or P.jailed(w):
        return econ.choose(w, "work", state)
    ids = [a["id"] for a in P.available_actions(w)]
    talked = state.setdefault("talked", {})
    if p.get("talking_to"):
        nid = p["talking_to"]
        if talked.get(nid) == w.day and state.get("chats", 0) < SOCIAL_CHATS and "chat" in ids:
            state["chats"] = state.get("chats", 0) + 1
            return "chat"
        if talked.get(nid) == w.day:
            return "end_talk" if "end_talk" in ids else econ.choose(w, "work", state)
        return econ.choose(w, "work", state)
    if w.period in (1, 2, 3):
        people = [i[5:] for i in ids if i.startswith("talk:") and talked.get(i[5:]) != w.day]
        if people and rng.random() < SOCIAL_TALK:
            nid = rng.choice(sorted(people))
            talked[nid] = w.day
            state["chats"] = 0
            return "talk:" + nid
    return econ.choose(w, "work", state)


def play(seed: int, bg: str, days: int = 30, policy: str = "work", allow_holdout: bool = False):
    from . import holdout
    from . import player as P
    from .world import new_world

    holdout.refuse("beads", [seed], allow_holdout)
    w = new_world(seed, bg)
    start = w.day
    choose = _chooser(policy, seed, bg)
    state: dict = {}
    steps = 0
    seen = None
    w.text["_bead_heat"] = snaps = {}       # 每天第一次看到時各顆珠子的熱度（量測用，放在措辭層，不進世界）
    while w.day - start < days and steps < days * 120:
        if w.day != seen:
            seen = w.day
            snaps[w.day] = {k: v[0] for k, v in (w.flags.get("_beads") or {}).get("heat", {}).items()}
        steps += 1
        try:
            P.perform(w, choose(w, state))
        except P.ActionError:
            P.perform(w, "wait")
    if w.day not in snaps:
        snaps[w.day] = {k: v[0] for k, v in (w.flags.get("_beads") or {}).get("heat", {}).items()}
    return w, start


def measure(w, start: int, days: int) -> dict:
    bs = beads.scan(w)
    last = start + days - 1
    known = {b["id"]: beads.known_day(w, b) for b in bs}
    mine = [b for b in bs if b["opened_day"] >= start]
    snaps = w.text.get("_bead_heat") or {}

    def heat(b, d):
        return (snaps.get(d) or {}).get(beads.bead_key(b), 0)

    per_day, per_day_hot = [], []
    for d in range(start, last + 1):
        ks = [b for b in bs if beads.open_on(b, d) and known[b["id"]] is not None and known[b["id"]] <= d]
        per_day.append(len(ks))
        per_day_hot.append(sum(1 for b in ks if heat(b, d) >= beads.COLD))
    best = _longest_zero(per_day)
    # 每顆的熱度：開了之後最熱多少、熱著（≥ COLD）的天數、還沒了結就冷了、從開到冷幾天、玩家知道那天還熱不熱
    heat_info = {}
    for b in mine:
        d0 = b["opened_day"] + 1
        d1 = min(last + 1, b["end_day"] if b["end_day"] is not None else last + 1)
        hs = [(d, heat(b, d)) for d in range(d0, last + 2) if d in snaps]
        peak = max((h for _, h in hs), default=0)
        cold_day = next((d for d, h in hs if h < beads.COLD), None)
        kd = known[b["id"]]
        heat_info[b["id"]] = {
            "peak": peak,
            "hot_days": sum(1 for d, h in hs if d <= d1 and h >= beads.COLD),
            "cold_open": cold_day is not None and cold_day < d1,     # 還沒了結（或到局末還開著）就冷了
            "to_cold": (cold_day - b["opened_day"]) if cold_day is not None else None,
            "known_hot": None if kd is None else heat(b, max(kd, d0)) >= beads.COLD,
        }
    shared = set()
    for b in mine:
        people = set(b["who"]) - {"player"}
        for o in bs:
            if o is not b and abs(o["opened_day"] - b["opened_day"]) <= SHARE_DAYS and people & (set(o["who"]) - {"player"}):
                shared.add(b["id"])
                break
    return {
        "beads": mine,
        "all": bs,
        "known": known,
        "shared": shared,
        "days_known": sum(1 for n in per_day if n) / max(1, len(per_day)),
        "avg_known": sum(per_day) / max(1, len(per_day)),
        "longest_blank": best,
        "per_day": per_day,
        "heat": heat_info,
        "days_known_hot": sum(1 for n in per_day_hot if n) / max(1, len(per_day_hot)),
        "seek": _seek_counts(w, start),
        "longest_blank_hot": _longest_zero(per_day_hot),
    }


def _seek_counts(w, start: int) -> dict:
    """熟人來找你（第 3 支前半）：開口幾次（其中幾次是出門找到的）、出門找幾次、問了幾個人、撲空幾次、
    聽人說「某某在找你」幾次、鄰居看出難處幾次。舊版本沒有這些紀錄就是 0。"""
    from . import seek

    lg = [e for e in w.flags.get("_seek_log", []) if e["day"] >= start]
    out = seek.stats(lg)
    arcs = [e for e in w.flags.get("_arc_log", []) if e.get("kind") == "seek" and e.get("hit") and e.get("day", start) >= start]
    out["plea"] = len(arcs)
    out["plea_found"] = sum(1 for e in arcs if e.get("found"))
    nl = [e for e in w.flags.get("_notice_log", []) if e["day"] >= start]
    out["notice"] = sum(1 for e in nl if e["hit"])
    out["notice_roll"] = len(nl)
    return out


def _longest_zero(xs) -> int:
    streak = best = 0
    for n in xs:
        streak = streak + 1 if n == 0 else 0
        best = max(best, streak)
    return best


def report(seeds: int, days: int, policy: str = "work", bgs=None, first_seed: int = 1, allow_holdout: bool = False) -> dict:
    from .player import BACKGROUNDS

    bgs = list(bgs or BACKGROUNDS)
    games = []
    stuck = []
    for s in range(first_seed, first_seed + seeds):
        bg = bgs[(s - first_seed) % len(bgs)]
        w, start = play(s, bg, days, policy, allow_holdout)
        if w.day - start < days:     # 腳本玩家卡在某個迴圈、時間沒走完：不算進統計，另外列出來
            stuck.append({"seed": s, "bg": bg, "days": w.day - start})
            continue
        m = measure(w, start, days)
        m.update(seed=s, bg=bg)
        games.append(m)
    kinds = Counter()
    own = Counter()
    heard = Counter()
    heard_open = Counter()
    from_ = Counter()
    leads = Counter()
    shared = Counter()
    heavy = Counter()
    ends: dict[str, Counter] = defaultdict(Counter)
    beaten = 0
    pairs = Counter()
    hot: dict[str, dict] = defaultdict(lambda: {"peak": [], "hot_days": [], "cold_open": 0, "to_cold": [],
                                                "known": 0, "known_hot": 0})
    for g in games:
        for b in g["beads"]:
            k = b["kind"]
            kinds[k] += 1
            own[k] += b["own"]
            heavy[k] += b["weight"] == "heavy"
            kd = g["known"][b["id"]]
            if kd is not None:
                heard[k] += 1
                if b["end_day"] is None or kd < b["end_day"]:
                    heard_open[k] += 1
            from_[k] += bool(b["from"])
            for j in b["from"]:
                pairs[(g["all"][j]["kind"], k)] += 1
            leads[k] += bool(b["leads"])
            shared[k] += b["id"] in g["shared"]
            ends[k][b["end"] or "還開著"] += 1
            beaten += bool(b.get("beaten"))
            hi = g["heat"][b["id"]]
            for key in (k, "all"):
                h = hot[key]
                h["peak"].append(hi["peak"])
                h["hot_days"].append(hi["hot_days"])
                h["cold_open"] += bool(hi["cold_open"])
                if hi["to_cold"] is not None:
                    h["to_cold"].append(hi["to_cold"])
                if hi["known_hot"] is not None:
                    h["known"] += 1
                    h["known_hot"] += hi["known_hot"]
    per_game = [len(g["beads"]) for g in games]
    worst = sorted(games, key=lambda g: (g["days_known"], -g["longest_blank"], g["seed"]))[:5]
    return {
        "n": len(games), "days": days, "policy": policy, "stuck": stuck,
        "per_game": {"mean": st.mean(per_game), "median": st.median(per_game), "min": min(per_game), "max": max(per_game)},
        "kinds": kinds, "own": own, "heard": heard, "heard_open": heard_open, "from": from_, "leads": leads,
        "shared": shared, "heavy": heavy, "ends": ends, "beaten": beaten, "pairs": pairs,
        "days_known": {"mean": st.mean(g["days_known"] for g in games), "min": min(g["days_known"] for g in games)},
        "avg_known": st.mean(g["avg_known"] for g in games),
        "hot": {k: dict(v) for k, v in hot.items()},
        "seek": {k: sum(g["seek"].get(k, 0) for g in games) for k in sorted({k for g in games for k in g["seek"]})},
        "seek_games": sum(1 for g in games if g["seek"].get("plea")),
        "days_known_hot": {"mean": st.mean(g["days_known_hot"] for g in games),
                           "min": min(g["days_known_hot"] for g in games)},
        "longest_blank_hot": {"mean": st.mean(g["longest_blank_hot"] for g in games),
                              "max": max(g["longest_blank_hot"] for g in games),
                              "games_3plus": sum(1 for g in games if g["longest_blank_hot"] >= 3)},
        "longest_blank": {"mean": st.mean(g["longest_blank"] for g in games), "max": max(g["longest_blank"] for g in games),
                          "games_3plus": sum(1 for g in games if g["longest_blank"] >= 3)},
        "worst": [{"seed": g["seed"], "bg": g["bg"], "days_known": g["days_known"], "longest_blank": g["longest_blank"],
                   "days_known_hot": g["days_known_hot"], "longest_blank_hot": g["longest_blank_hot"],
                   "beads": len(g["beads"]), "heard": sum(1 for b in g["beads"] if g["known"][b["id"]] is not None)}
                  for g in worst],
    }


def pct(a, b) -> str:
    return f"{100 * a / b:.0f}%" if b else "—"


def report_lines(r: dict) -> list[str]:
    from .player import BACKGROUNDS

    n = r["n"]
    pg = r["per_game"]
    out = [f"policy={r['policy']} 局數={n} 天數={r['days']}"
           + (f"（另有 {len(r['stuck'])} 局腳本玩家卡住、時間沒走完，不算：" + "、".join(
               f"種子 {g['seed']} 走了 {g['days']} 天" for g in r["stuck"]) + "）" if r["stuck"] else ""),
           f"每局珠子（抵達後才開的）：平均 {pg['mean']:.1f}、中位數 {pg['median']}、最少 {pg['min']}、最多 {pg['max']}",
           "",
           f"{'類':<8}{'每局':>6}{'玩家當事':>8}{'局末知道':>8}{'趁開著知道':>10}{'由別顆引出':>10}{'引出別顆':>8}{'同一當事人':>10}{'份量重':>6}"]
    for k, name in beads.KINDS.items():
        c = r["kinds"][k]
        out.append(f"{name:<6}{c / n:>8.2f}{pct(r['own'][k], c):>8}{pct(r['heard'][k], c):>10}{pct(r['heard_open'][k], c):>11}"
                   f"{pct(r['from'][k], c):>11}{pct(r['leads'][k], c):>10}{pct(r['shared'][k], c):>11}{pct(r['heavy'][k], c):>8}")
    tot = sum(r["kinds"].values())
    out.append(f"{'全部':<6}{tot / n:>8.2f}{pct(sum(r['own'].values()), tot):>8}{pct(sum(r['heard'].values()), tot):>10}"
               f"{pct(sum(r['heard_open'].values()), tot):>11}{pct(sum(r['from'].values()), tot):>11}"
               f"{pct(sum(r['leads'].values()), tot):>10}{pct(sum(r['shared'].values()), tot):>11}{pct(sum(r['heavy'].values()), tot):>8}")
    out.append("")
    out.append("結局：")
    for k, name in beads.KINDS.items():
        c = r["kinds"][k]
        if c:
            out.append(f"  {name}：" + "、".join(f"{e} {pct(v, c)}" for e, v in r["ends"][k].most_common())
                       + (f"（途中挨打 {pct(r['beaten'], c)}）" if k == "debt" else ""))
    out.append("")
    out.append("誰引出誰（前一顆 → 後一顆，次數／局）：")
    for (a, b), v in r["pairs"].most_common():
        out.append(f"  {beads.KINDS[a]} → {beads.KINDS[b]}：{v / n:.2f}")
    dk, lb = r["days_known"], r["longest_blank"]
    out += ["",
            "方向感（玩家手上有知道、還沒了結的珠子）：",
            f"  至少一顆的日子：平均 {100 * dk['mean']:.0f}%、最差一局 {100 * dk['min']:.0f}%；平均同時知道 {r['avg_known']:.1f} 顆",
            f"  最長連續一顆都沒有：平均 {lb['mean']:.1f} 天、最長 {lb['max']} 天；有連續 3 天以上的局 {lb['games_3plus']}/{n}",
            "  最差的幾局："]
    for g in r["worst"]:
        out.append(f"    種子 {g['seed']} {BACKGROUNDS[g['bg']]['name']}：至少一顆的日子 {100 * g['days_known']:.0f}%、"
                   f"最長空白 {g['longest_blank']} 天、珠子 {g['beads']} 顆、知道 {g['heard']} 顆；"
                   f"只算還熱的 {100 * g['days_known_hot']:.0f}%、最長空白 {g['longest_blank_hot']} 天")
    out += ["", f"熱度（第 2 支；每個時辰輕的留 {beads.KEEP['light']}%、重的留 {beads.KEEP['heavy']}%，低於 {beads.COLD} 算冷）：",
            f"{'類':<8}{'最熱中位':>8}{'熱著的天數':>10}{'開到冷(天)':>10}{'沒了結就冷了':>12}{'知道時還熱':>10}"]
    for k, name in list(beads.KINDS.items()) + [("all", "全部")]:
        h = r["hot"].get(k)
        if not h or not h["peak"]:
            continue
        c = len(h["peak"])
        tc = f"{st.median(h['to_cold']):.0f}" if h["to_cold"] else "—"
        out.append(f"{name:<6}{st.median(h['peak']):>10.0f}{st.mean(h['hot_days']):>12.1f}{tc:>12}"
                   f"{pct(h['cold_open'], c):>14}{pct(h['known_hot'], h['known']):>12}")
    sk = r["seek"]
    out += ["", "熟人來找你（每局平均；第 3 支前半起才有出門找、問人、撲空、轉告、鄰居看出來）：",
            f"  開口 {sk.get('plea', 0) / n:.2f} 次（有開口的局 {r['seek_games']}/{n}），其中出門找到你才開口 {sk.get('plea_found', 0) / n:.2f}",
            f"  出門找你 {sk.get('go', 0) / n:.2f} 次（擲了 {sk.get('go_roll', 0) / n:.1f} 次）、問了 {sk.get('ask', 0) / n:.2f} 個人"
            f"（說了下落 {sk.get('ask_said', 0) / n:.2f}，其中假話 {sk.get('ask_lie', 0)}、記岔 {sk.get('ask_wrong', 0)} 次，全部局合計）",
            f"  撲空 {sk.get('miss', 0) / n:.2f} 次、找到 {sk.get('found', 0) / n:.2f} 次、沒找到就回去 {sk.get('gave_up', 0) / n:.2f} 次",
            f"  聽人說「某某在找你」{sk.get('tell', 0) / n:.2f} 次；鄰居看出誰家有急難處 {sk.get('notice', 0) / n:.2f} 次（擲了 {sk.get('notice_roll', 0) / n:.1f} 次）"]
    dh, bh = r["days_known_hot"], r["longest_blank_hot"]
    out += ["", "方向感（只算知道、還沒了結、而且還熱的）：",
            f"  至少一顆的日子：平均 {100 * dh['mean']:.0f}%、最差一局 {100 * dh['min']:.0f}%",
            f"  最長連續一顆都沒有：平均 {bh['mean']:.1f} 天、最長 {bh['max']} 天；有連續 3 天以上的局 {bh['games_3plus']}/{n}"]
    return out
