"""目擊簿（線人第一支：只記錄）：每個人這幾天親眼看見誰、在哪、哪個時辰、當時還有誰在。

Cody 定（2026-12-22，線人設計說明 7 題選「全 A、第 2 題 B」）：線人不是一種身分。
每個鎮民都記得最近幾天親眼看見的人；玩家想辦法讓某個人肯把這段記憶說出來，那個人就是線人。
他值不值錢，由他平常實際待在哪、碰到誰自然決定（人多的地方看見的多）。
第 2 題選 B：除了「誰、在哪、哪個時辰」，也記「當時跟誰在一起」。

這一支只**記錄**，不改任何行為：沒有人讀它做決定，玩家也看不到。肯不肯說、記不記得準、會不會說謊或出賣你，
是下一支（談話選項與擲骰）的事。

怎麼記（兩種「看見」，都是世界規矩，不擲骰）：
- 同處一地（census）：每個時辰過場（`sim.period_tick` 最後，跟人流熱力圖同一處），記下每個地點此刻有哪些人。
  同一個地點的人彼此看得見。深夜在自己家睡著的人（`player.asleep`）、睡著的玩家關在屋裡：看不見別人，也不算被看見
  （窄巷這種好幾戶人家算同一個地點的地方，夜裡走過的人看不到屋裡睡著的人）。
- 從面前走過（pass）：痕跡層記某人離開一個地方、或從它門前走過時（`trails.left`；玩家走路是 `trails.walked`），
  那一刻待在那個地方、醒著的人看見他走過。記下走過的人和看見的人。

邊界：
- 世界層：記在 `w.flags["_sightings"]`（進存檔、進 `state_hash`），同種子、同一串玩家動作、同一個時間點一定一樣。
  只讀人在哪，不擲骰、不碰 `world.rng`，不讀措辭、說書人、顯示。
- 只在有地圖（版本 1）時記，跟人流熱力圖一樣；舊鎮什麼都不記，舊鎮的雜湊不變。
- 懶建立：舊存檔讀進來沒有這一欄，從讀進來之後開始記，不升存檔版本。
- 只留最近 KEEP_DAYS 天。
- 看見的是「那個人」這個事實；他認不認得那張臉、叫不叫得出名字、眼睛好不好，是說出口時（下一支）的事，這裡不管。
- 不在場的人不會被記成看見（CLAUDE.md：不在場的人不能被記成目擊者）。

  python -m rpg.cli sightings --seed 42 --days 10 [--who 某人代號]
"""

from __future__ import annotations

from . import townmap

KEEP_DAYS = 7


def active(w) -> bool:
    return townmap.version(w) >= 1


def _s(w) -> dict:
    return w.flags.setdefault("_sightings", {"days": {}})


def _slot(w) -> dict:
    """這一天這個時辰的那一格：{"at": {地點: [人]}, "zz": [睡著的人], "pass": [[地點, 走過的人, [看見的人]]]}。"""
    return _s(w)["days"].setdefault(str(w.day), {}).setdefault(str(w.period), {})


def _awake_here(w, place: str, exclude: str | None = None) -> list[str]:
    """此刻待在 place、醒著、看得見的人（照代號排好）。"""
    from . import player as P

    out = [i for i in sorted(w.npcs) if i != exclude and w.npcs[i]["status"] in ("normal", "jailed")
           and w.npcs[i].get("location") == place and not P.asleep(w, i)]
    p = w.player
    if p and exclude != "player" and p.get("location") == place and not p.get("sleeping"):
        out.append("player")
    return out


def record(w):
    """時辰過場時呼叫：記下每個地點此刻有哪些人、哪些人睡著了。只讀人在哪，不擲骰。"""
    if not active(w):
        return
    from . import player as P

    at: dict[str, list[str]] = {}
    zz = []
    for nid in sorted(w.npcs):
        n = w.npcs[nid]
        loc = n.get("location")
        if loc is None or n["status"] not in ("normal", "jailed"):
            continue
        at.setdefault(loc, []).append(nid)
        if P.asleep(w, nid):
            zz.append(nid)
    p = w.player
    if p and p.get("location") is not None:
        at.setdefault(p["location"], []).append("player")
        if p.get("sleeping"):
            zz.append("player")
    slot = _slot(w)
    slot["at"] = {k: at[k] for k in sorted(at)}
    if zz:
        slot["zz"] = zz
    else:
        slot.pop("zz", None)
    days = _s(w)["days"]
    for d in [d for d in days if int(d) <= w.day - KEEP_DAYS]:
        del days[d]


def passing(w, who: str, place: str):
    """who 這一刻離開 place、或從它門前走過：那裡醒著的人看見他走過。同一個時辰同一處同一個人只記一次。"""
    if not active(w) or place not in w.map.get("places", {}):
        return
    eyes = _awake_here(w, place, exclude=who)
    if not eyes:
        return
    rows = _slot(w).setdefault("pass", [])
    for r in rows:
        if r[0] == place and r[1] == who:
            r[2] = sorted(set(r[2]) | set(eyes))
            return
    rows.append([place, who, eyes])


# ---------------------------------------------------------------- 讀（下一支的線人、量測與日誌用；上帝視角）

def days(w) -> list[int]:
    return sorted(int(d) for d in (w.flags.get("_sightings") or {}).get("days", {}))


def _slots(w):
    for d in days(w):
        for per, slot in sorted(w.flags["_sightings"]["days"][str(d)].items(), key=lambda kv: int(kv[0])):
            yield d, int(per), slot


def book(w, observer: str, since: tuple[int, int] | None = None) -> dict[str, dict]:
    """observer 的目擊簿：{被看見的人: {"last": [日, 時辰, 地點, "here"|"pass"], "n": 次數,
    "places": {地點: 次數}, "with": {同在的人: 次數}}}。只算 observer 醒著、在場的時候。
    since＝(日, 時辰)：只算那個時辰之後的（託人留意：託付之後才看見的才算）。"""
    out: dict[str, dict] = {}

    def note(seen, d, per, place, how, others=()):
        e = out.setdefault(seen, {"last": None, "n": 0, "places": {}, "with": {}})
        e["n"] += 1
        e["places"][place] = e["places"].get(place, 0) + 1
        e["last"] = [d, per, place, how]
        for o in others:
            e["with"][o] = e["with"].get(o, 0) + 1

    for d, per, slot in _slots(w):
        if since is not None and (d, per) <= tuple(since):
            continue
        zz = set(slot.get("zz", ()))
        for place, ids in slot.get("at", {}).items():
            if observer not in ids or observer in zz:
                continue
            others = [i for i in ids if i != observer and i not in zz]
            for seen in others:
                note(seen, d, per, place, "here", [o for o in others if o != seen])
        for place, who, eyes in slot.get("pass", ()):
            if observer in eyes:
                note(who, d, per, place, "pass")
    return out


def coverage(w) -> dict[str, dict]:
    """每個人這幾天看見了多少：{人: {"people": 看見過幾個不同的人, "times": 人次, "slots": 看見別人的 (人, 日, 時辰) 格數,
    "pass": 其中從面前走過的人次}}。給日誌與之後的量測用。"""
    out: dict[str, dict] = {}

    def e(o):
        return out.setdefault(o, {"people": set(), "times": 0, "slots": set(), "pass": 0})

    for d, per, slot in _slots(w):
        zz = set(slot.get("zz", ()))
        for place, ids in slot.get("at", {}).items():
            for o in ids:
                if o in zz:
                    continue
                for s in ids:
                    if s != o and s not in zz:
                        x = e(o)
                        x["people"].add(s)
                        x["times"] += 1
                        x["slots"].add((s, d, per))
        for place, who, eyes in slot.get("pass", ()):
            for o in eyes:
                x = e(o)
                x["people"].add(who)
                x["times"] += 1
                x["pass"] += 1
                x["slots"].add((who, d, per))
    return {o: {"people": len(v["people"]), "times": v["times"], "slots": len(v["slots"]), "pass": v["pass"]}
            for o, v in out.items()}


# ---------------------------------------------------------------- 日誌（開發者用，上帝視角）

def _who(w, ref: str) -> str:
    if ref == "player":
        return "玩家"
    n = w.npcs.get(ref)
    return f"{n['name']}（{n.get('role', '')}）" if n else ref


def _place(w, loc: str) -> str:
    from .content.locations import LOCATIONS

    p = w.map.get("places", {}).get(loc) or {}
    return p.get("name") or LOCATIONS.get(loc, {}).get("name") or loc


def book_lines(w, observer: str, top_with: int = 3) -> list[str]:
    from .content.locations import PERIODS

    b = book(w, observer)
    lines = [f"{_who(w, observer)}的目擊簿（最近 {KEEP_DAYS} 天，上帝視角；次數多的在前）："]
    if not b:
        return lines + ["  （這幾天誰也沒看見）"]
    for seen, e in sorted(b.items(), key=lambda kv: (-kv[1]["n"], kv[0])):
        d, per, place, how = e["last"]
        last = f"第{w.display_day(d)}日{PERIODS[per]}在{_place(w, place)}" + ("（從面前走過）" if how == "pass" else "")
        where = "、".join(f"{_place(w, k)}{v}" for k, v in sorted(e["places"].items(), key=lambda kv: (-kv[1], kv[0]))[:3])
        withs = "、".join(f"{_who(w, k).split('（')[0]}{v}" for k, v in
                          sorted(e["with"].items(), key=lambda kv: (-kv[1], kv[0]))[:top_with])
        lines.append(f"  {_who(w, seen)}：{e['n']} 次；最後 {last}；常在 {where}" + (f"；常同在 {withs}" if withs else ""))
    return lines


def coverage_lines(w) -> list[str]:
    cov = coverage(w)
    alive = [i for i in w.npcs if w.npcs[i]["status"] in ("normal", "jailed")] + (["player"] if w.player else [])
    ds = days(w)
    slots_total = max(1, (len(alive) - 1) * len(ds) * 6)
    lines = [f"誰看見得多（最近 {len(ds)} 天；時辰覆蓋＝看見別人某個時辰在哪的格數 ÷ (別人數×天數×6)）：",
             "  人 | 看見過幾人 | 人次 | 其中走過門前 | 時辰覆蓋"]
    for o, v in sorted(cov.items(), key=lambda kv: (-kv[1]["slots"], kv[0])):
        lines.append(f"  {_who(w, o)} | {v['people']} | {v['times']} | {v['pass']} | {v['slots'] / slots_total:.0%}")
    return lines
