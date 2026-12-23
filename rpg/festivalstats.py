"""上元節的量測（開發者用，上帝視角）：燈節三晚跟前三晚比，人往哪裡走、出了哪些事。

  python -m rpg.cli festival --seeds 40 [--first-seed 1] [--policy work] [-v]

每一局：腳本玩家照 econ 的方式過日子，跑到燈節過完的隔天清晨，然後讀世界自己留下的紀錄——
- 人流：`footfall`（每個時辰各區有多少人）：大街、市、其他各坊在入夜、深夜各有多少人；
- 事：這幾晚（入夜、深夜）發生的偷竊、扒手被喊破、吵架、打架、當街倒下、夜禁罰錢（`w.facts` 的 day／period）；
- 坊門：落到玩家頭上的坊門、夜禁擲骰（`_roll_log`）；
- 出門看燈的人：`flags["_lantern_log"]`（rpg/festival.py 寫的隱藏日誌；沒有這個功能時是空的）；
- 結伴擠在一起的人：`flags["_lost_log"]`（rpg/lost.py，走散只可能在這種時候發生）。
只讀，不改世界。
"""

from __future__ import annotations

from statistics import mean

from . import almanac, footfall

NIGHTS = (4, 5)          # 入夜、深夜
EVENT_TYPES = ("theft", "caught_stealing", "quarrel", "fight", "collapse", "curfew_fine", "lost_in_crowd")
GATE_TAGS = ("ward_plead", "ward_climb", "ward_climb_seen", "ward_bribe", "ward_lodge", "curfew_patrol", "curfew_let_go")


def _market_zones(w) -> set:
    return {b["id"] for b in w.map.get("blocks", []) if b["kind"] == "market"}


def night_record(w, day: int) -> dict:
    """某一天入夜、深夜的人流與事情（day 是世界的第幾天）。"""
    mz = _market_zones(w)
    out = {"day": day, "date": almanac.date_word(w, day), "lantern": almanac.lantern_night(w, day)}
    for per in NIGHTS:
        pres = footfall.present(w, day, per)
        out[f"street{per}"] = pres.get(footfall.STREET, 0)
        out[f"market{per}"] = sum(v for k, v in pres.items() if k in mz)
        out[f"wards{per}"] = sum(v for k, v in pres.items() if k not in mz and k not in (footfall.STREET, footfall.ROAD))
        out[f"road{per}"] = pres.get(footfall.ROAD, 0)
    ev = {t: 0 for t in EVENT_TYPES}
    for f in w.facts.values():
        if f["day"] == day and f["period"] in NIGHTS and f.get("truth", True) and f["type"] in ev:
            ev[f["type"]] += 1
    out["events"] = ev
    out["gate_rolls"] = sum(1 for r in w.flags.get("_roll_log", [])
                            if r["day"] == day and r["tag"] in GATE_TAGS)
    out["lantern_log"] = [r for r in w.flags.get("_lantern_log", []) if r.get("day") == day]
    out["lost_log"] = [r for r in w.flags.get("_lost_log", []) if r.get("day") == day]
    return out


def run(seed: int, policy: str = "work", background: str = "peddler", allow_holdout: bool = False) -> dict | None:
    from . import econ, holdout, player as P
    from .world import new_world

    holdout.refuse("festival", [seed], allow_holdout)
    w = new_world(seed, background)
    if not footfall.active(w):
        return None
    first = next((d for d in range(1, w.day + 40) if almanac.lantern_night(w, d) == 1), None)
    if first is None or first < w.day:
        return {"seed": seed, "missed": True}
    end = first + 3                      # 燈節過完的隔天清晨
    state, steps = {}, 0
    while w.day < end + 1 and steps < 40 * 120:
        steps += 1
        try:
            P.perform(w, econ.choose(w, policy, state))
        except P.ActionError:
            P.perform(w, "wait")
    ordinary = [night_record(w, d) for d in range(first - 3, first)]
    lantern = [night_record(w, d) for d in range(first, first + 3)]
    lost_cases = [g for g in w.flags.get("_lost_log", []) if "case" in g and first <= g["day"] < first + 3]
    return {"seed": seed, "arrive": almanac.date_word(w, w.day_offset + 1), "lost_cases": lost_cases,
            "first_shown": w.display_day(first), "ordinary": ordinary, "lantern": lantern}


def _avg(rows, key):
    return mean(r[key] for r in rows) if rows else 0.0


def _avg_ev(rows, t):
    return mean(r["events"][t] for r in rows) if rows else 0.0


def report(results: list[dict]) -> list[str]:
    ok = [r for r in results if r and not r.get("missed")]
    lines = [f"上元節量測：{len(ok)} 局（燈節落在抵達後第 "
             f"{min((r['first_shown'] for r in ok), default=0)}～{max((r['first_shown'] for r in ok), default=0)} 天）"]
    missed = [r["seed"] for r in results if r and r.get("missed")]
    if missed:
        lines.append(f"燈節落在抵達前、沒量到的局：{missed}")
    ordn = [n for r in ok for n in r["ordinary"]]
    lant = [n for r in ok for n in r["lantern"]]
    lines.append("")
    lines.append("每晚平均（前三晚 → 燈節三晚）：")
    for per, name in ((4, "入夜"), (5, "深夜")):
        for key, label in (("street", "大街與城門口"), ("market", "市（兩個市坊）"), ("wards", "其他各坊"), ("road", "走在路上")):
            k = f"{key}{per}"
            lines.append(f"  {name}・{label}：{_avg(ordn, k):.1f} → {_avg(lant, k):.1f} 人")
    lines.append("")
    lines.append("入夜、深夜發生的事（每晚平均，前三晚 → 燈節三晚）：")
    for t in EVENT_TYPES:
        lines.append(f"  {t}：{_avg_ev(ordn, t):.2f} → {_avg_ev(lant, t):.2f}")
    lines.append(f"  玩家的坊門／夜禁擲骰：{_avg(ordn, 'gate_rolls'):.2f} → {_avg(lant, 'gate_rolls'):.2f}")
    lines.append("")
    lines.append("燈節每一晚分開看（大街＋市，入夜／深夜；吵架＋偷竊＋扒手）：")
    for i in range(3):
        rows = [r["lantern"][i] for r in ok]
        lines.append(f"  第 {i + 1} 晚：入夜 {_avg(rows, 'street4') + _avg(rows, 'market4'):.1f} 人、"
                     f"深夜 {_avg(rows, 'street5') + _avg(rows, 'market5'):.1f} 人；"
                     f"事 {mean(sum(x['events'][t] for t in ('quarrel', 'theft', 'caught_stealing')) for x in rows) if rows else 0:.2f}")
    logs = [g for n in lant for g in n["lantern_log"]]
    if logs:
        lines.append("")
        lines.append("出門看燈的隱藏日誌（每晚平均）：")
        for per, name in ((4, "入夜"), (5, "深夜")):
            rs = [g for g in logs if g["period"] == per]
            if not rs:
                continue
            spots: dict[str, float] = {}
            for g in rs:
                for k, v in g["spots"].items():
                    spots[k] = spots.get(k, 0) + v / len(rs)
            crowd: dict[str, list] = {}
            for g in rs:
                for k, v in (g.get("crowd") or {}).items():
                    crowd.setdefault(k, []).append(v)
            lines.append(f"  {name}：擲了 {mean(g['asked'] for g in rs):.1f} 人、出門 {mean(g['out'] for g in rs):.1f} 人；"
                         + "、".join(f"{k} {v:.1f}" for k, v in sorted(spots.items(), key=lambda kv: -kv[1])))
            if crowd:
                lines.append("      放完人後各去處實際人數（平均／人擠人 ≥5 的晚數比例）："
                             + "、".join(f"{k} {mean(v):.1f}／{sum(x >= 5 for x in v) / len(v):.0%}"
                                        for k, v in sorted(crowd.items())))
    lines.append("")
    games = [sum(len(g.get("pairs", [])) for n in r["lantern"] for g in n.get("lost_log", [])) for r in ok]
    lines.append(f"結伴的人擠在同一個看燈去處（rpg/lost.py，走散只可能在這時擲骰）：每局燈節三晚共 "
                 f"{mean(games) if games else 0:.1f} 對次（有這種時候的局 {sum(1 for g in games if g) }/{len(games)}）")
    who: dict[str, int] = {}
    for r in ok:
        for n in r["lantern"]:
            for g in n.get("lost_log", []):
                for a, b, _s, _c in g.get("pairs", []):
                    k = f"{a}+{b}"
                    who[k] = who.get(k, 0) + 1
    if who:
        lines.append("  最常結伴的：" + "、".join(f"{k} {v}" for k, v in sorted(who.items(), key=lambda kv: -kv[1])[:8]))
    closed = [g for r in ok for g in r.get("lost_cases", [])]
    per_game = [len(r.get("lost_cases", [])) for r in ok]
    lines.append(f"走散：共 {len(closed)} 件，有走散的局 {sum(1 for x in per_game if x)}/{len(per_game)}，"
                 f"一局最多 {max(per_game, default=0)} 件")
    if closed:
        hows: dict[str, int] = {}
        for g in closed:
            hows[g["how"]] = hows.get(g["how"], 0) + 1
        names = {"found": "同伴找著", "helped": "旁人帶回去", "self": "自己摸回去", "dawn": "到天亮才碰上",
                 "gone": "被別的事打斷"}
        lines.append("  怎麼收場：" + "、".join(f"{names.get(k, k)} {v}" for k, v in sorted(hows.items(), key=lambda kv: -kv[1])))
        lines.append(f"  走散多久（時辰）：平均 {mean(g['periods'] for g in closed):.1f}，最長 {max(g['periods'] for g in closed)}")
        lines.append(f"  玩家幫著找著的：{sum(1 for g in closed if g.get('helper') == 'player')} 件")
        kinds: dict[str, int] = {}
        for g in closed:
            kinds[g["who"]] = kinds.get(g["who"], 0) + 1
        lines.append("  走散的人：" + "、".join(f"{k} {v}" for k, v in sorted(kinds.items(), key=lambda kv: -kv[1])[:8]))
    return lines


def row_line(r: dict) -> str:
    if r.get("missed"):
        return f"種子 {r['seed']}：燈節在抵達前"
    lant = r["lantern"]
    return (f"種子 {r['seed']}：抵達 {r['arrive']}，燈節第 {r['first_shown']} 日起；"
            f"大街＋市（入夜）前三晚 {[n['street4'] + n['market4'] for n in r['ordinary']]} → 燈節 "
            f"{[n['street4'] + n['market4'] for n in lant]}")
