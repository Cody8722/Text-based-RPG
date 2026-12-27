"""珠串任務第 3 支前半之一：熟人有急事，出門沿路問人找你（Cody 2026-12-26，設計稿第 3 題）。

Cody 原話：「看事情的輕重緩急，不會知道我在哪裡，沿路問人，所以可能會從別人口中聽的誰誰誰正在找你」。

原本（bonds.seek_player）熟人有難處時擲骰「來找你」，一中就把他的所在地直接設成玩家所在處（瞬移）。
這裡改成：
- 不急的事（被偷、挨打、丟了差事……）：不出門找，照自己的作息碰上你（在同一個地方）才擲骰開口（bonds.seek_player）。
- 急的事（家裡等著買藥、債明後天到期、被上門逼債、傢伙被收走、被趕出門……）：白天每個時辰擲骰要不要出門找你（choice）。
  出了門他也不知道你在哪：在他所在的地方問身邊醒著的人。被問的人肯不肯說（choice）、記得準不準（skill）、
  說不說假話（risk）都擲骰，說的是被問的人目擊簿裡（sightings.book）最後一次見到你的地方，可能是舊消息、記岔、假話。
  他照地圖走過去（sim.npc_location 讀 where，townmap.walk_npc 沿街走、花時間），到了你不在就算撲空，再問、再走。
  問不到就往人多的地方碰碰運氣。找到（同在一處、你醒著能說話）才開口；過了 GIVE_UP 個時辰、難處了了、入夜，就回去。
- 被問過的人記得「某某在找你」（TOLD_DAYS 天）；之後跟你在同一個地方，擲骰會不會跟你說一聲（choice）。

隱藏的紀錄（懶建立，存檔不升版）：
- `flags["_seek"]`：{"on": {找人的人: {...}}, "told": {被問過的人: {...}}}；
- `flags["_seek_log"]`：出門、問人、撲空、找到、放棄、轉告的流水（最近 LOG_KEEP 筆），`beadstats` 讀它量次數。
沒有熟人、熟人沒有急事時，一次骰也不擲。
"""

from __future__ import annotations

from . import sightings

# 急的事：等不得，會出門找人（bonds.trouble_of 回的類型）
URGENT = ("need:medicine", "need:debt", "need:rent", "need:food", "debt_threat", "debt_beating",
          "property_seized", "evicted", "ill")
DAY_PERIODS = (0, 1, 2, 3)        # 白天才出門找人；入夜就回去（夜禁、坊門）
GO_PCT = {2: 8, 3: 12, 4: 16, 5: 20}   # 每個白天時辰，有急事的熟人出門找你的機率（choice，照交情層次）
GIVE_UP = 6                        # 出門後最多找幾個時辰（白天的時辰才算）
ASK_MAX = 2                        # 一個時辰最多問幾個人
ASK_WILL = 40                      # 被問的人肯說的基本機率（choice）；+對找人的人的好感/2 +嘴碎×3
LIE_HI = 30                        # 說假話（risk）的上限：沒拿錢、只是隨口一問，比被玩家塞錢問低
TOLD_DAYS = 2                      # 被問過的人記著「某某在找你」幾天
TELL_BASE = 35                     # 碰上你時說一聲的基本機率（choice）；+嘴碎×4 +對找人的人的好感/4
GUESS = {0: "market", 1: "market", 2: "street", 3: "tavern"}   # 問不到時往人多的地方碰碰運氣
LOG_KEEP = 400


def _s(w) -> dict:
    return w.flags.setdefault("_seek", {"on": {}, "told": {}})


def log(w, **entry):
    lg = w.flags.setdefault("_seek_log", [])
    lg.append({"day": w.day, "period": w.period, **entry})
    del lg[:-LOG_KEEP]


def seeking(w, nid: str) -> dict | None:
    return (w.flags.get("_seek") or {}).get("on", {}).get(nid)


def where(w, nid: str, period: int) -> str | None:
    """找人的人這個時辰要去哪裡（tick 擲過骰、問過人，這裡只讀）。"""
    s = seeking(w, nid)
    if not s or period not in DAY_PERIODS or s.get("day") != w.day:
        return None
    return s.get("target") or GUESS[period]


def urgent(what: str) -> bool:
    return what in URGENT


def _awake_here(w, loc: str | None, exclude: str) -> list[str]:
    from . import player as P

    if loc is None:
        return []
    return sorted(i for i in w.present_npcs(loc) if i != exclude and not P.asleep(w, i))


def _player_at(w) -> str | None:
    p = w.player
    if not p.get("arrived", True) or p.get("jailed_until", 0) >= w.day:
        return None
    return p.get("location")


def tick(w):
    """每個時辰放人之前：出門、問人、撲空、放棄。照找人的人排好序，結果只跟世界狀態有關。"""
    from . import bonds

    st = w.flags.get("_seek")
    on = (st or {}).get("on", {})
    # 收掉：入夜、難處了了、人不能動了、找太久
    for nid in sorted(on):
        s = on[nid]
        n = w.npcs.get(nid)
        tr = bonds.trouble_of(w, nid) if n and n["status"] == "normal" else None
        why = None
        if w.period not in DAY_PERIODS:
            why = "night"
        elif not tr or tr[0] != s["fid"]:
            why = "settled"
        elif n.get("bedridden") or _unwell(n):
            why = "unwell"
        elif s["spent"] >= GIVE_UP:
            why = "gave_up"
        if why:
            del on[nid]
            log(w, kind="stop", who=nid, why=why, missed=s["missed"], asked=s["asked"])
    if w.period not in DAY_PERIODS:
        return
    # 出門：有急事、還沒跟你開過口、這會兒沒碰上你
    here = _player_at(w)
    for nid in sorted(w.player.get("met", ())):
        if nid in on:
            continue
        n = w.npcs.get(nid)
        if not n or n["status"] != "normal" or n.get("bedridden") or n.get("traveler") or _unwell(n):
            continue             # 自己病著、傷著：走不動，只能等人來（碰上了照 bonds.seek_player 開口）
        if not bonds.can(w, nid, "seek_help") or nid in _patrol(w):
            continue
        tr = bonds.trouble_of(w, nid)
        if not tr or not urgent(tr[1]):
            continue
        if n.get("location") is not None and n.get("location") == here:
            continue             # 已經在你身邊：照碰上了的那一套開口（bonds.seek_player）
        pct = GO_PCT[min(5, bonds.effective(w, nid))]
        hit = w.roll(pct, "choice")
        log(w, kind="go", who=nid, what=tr[1], pct=pct, hit=hit)
        if hit:
            st = _s(w)
            on = st["on"]
            on[nid] = {"fid": tr[0], "what": tr[1], "amount": tr[2], "day": w.day, "since": [w.day, w.period],
                       "target": None, "spent": 0, "missed": 0, "asked": 0, "lead": None}
    # 找：到了目標你不在＝撲空；在這裡問人；決定這個時辰往哪裡走
    for nid in sorted(on):
        s = on[nid]
        s["day"] = w.day
        s["spent"] += 1
        loc = w.npcs[nid].get("location")
        if s["target"] and loc == s["target"] and loc != here:
            s["missed"] += 1
            log(w, kind="miss", who=nid, at=loc)
            s["target"] = None
        if loc is not None and loc == here:
            continue             # 碰上了：bonds.seek_player 這個時辰開口
        _ask_around(w, nid, s, loc)


def _unwell(n: dict) -> bool:
    return n["condition"] in ("ill", "injured") or n["health"] < 40


def _patrol(w) -> set:
    from . import office

    return set(office.patrol(w))


def _ask_around(w, nid: str, s: dict, loc: str | None):
    from .content import text as T

    asked = 0
    for o in _awake_here(w, loc, nid):
        if asked >= ASK_MAX:
            break
        if o in (w.flags["_seek"]["on"]):
            continue
        asked += 1
        s["asked"] += 1
        told = w.flags["_seek"]["told"]
        told[o] = {"who": nid, "day": w.day, "period": w.period, "what": s["what"]}
        t = w.npcs[o]["traits"]
        will = w.roll(ASK_WILL + w.opinion(o, nid) / 2 + t["gossip"] * 3, "choice")
        if not will:
            log(w, kind="ask", who=nid, asked=o, at=loc, said=None)
            continue
        e = sightings.book(w, o).get("player")
        if e is None:
            log(w, kind="ask", who=nid, asked=o, at=loc, said="none")
            continue
        day, per, place, _how = e["last"]
        said, how = place, "true"
        if w.roll((10 - t["honesty"]) * 2, "risk", lo=1, hi=LIE_HI):
            cands = sorted(k for k in w.map.get("places", {}) if k not in e["places"] and k != place
                           and k in T.LOCATIONS)
            if cands:
                said, how = w.rng.choice(cands), "lie"
        elif not w.roll(90 - 12 * (w.day - day) + 4 * min(e["n"], 5), "skill"):
            others = sorted((k for k in e["places"] if k != place), key=lambda k: (-e["places"][k], k))
            if others:
                said, how = others[0], "wrong"
        log(w, kind="ask", who=nid, asked=o, at=loc, said=said, how=how, ago=w.day - day)
        s["target"] = said if said != loc else None
        s["lead"] = [said, how, day, per]
        break


def met(w, nid: str):
    """找人的人碰上你、開了口：收掉。"""
    on = (w.flags.get("_seek") or {}).get("on", {})
    s = on.pop(nid, None)
    if s is not None:
        log(w, kind="found", who=nid, missed=s["missed"], asked=s["asked"], spent=s["spent"])


# ---------------------------------------------------------------- 「某某在找你」
TELL = ["{o}瞧見你，招呼一聲：「{s}{when}在找你呢，還問我知不知道你在哪兒。」",
        "{o}跟你說：「欸，{s}{when}到處問你在哪，好像有急事。」",
        "{o}看見你，想起來了：「{s}{when}來問過你的下落。」"]


def tell_hook(w):
    """被問過的人跟你在同一個地方、都醒著：擲骰會不會跟你說「某某在找你」。一個時辰最多一句。"""
    from . import player as P
    from . import sim, speech
    from .content import text as T

    st = w.flags.get("_seek")
    if not st or not st.get("told") or w.pending:
        return
    loc = _player_at(w)
    if loc is None or w.player.get("talking_to"):
        return
    told = st["told"]
    for o in sorted(told):
        e = told[o]
        if w.day - e["day"] > TOLD_DAYS or e["who"] not in w.npcs or w.npcs[e["who"]]["status"] != "normal":
            del told[o]
            continue
        if o not in w.npcs or w.npcs[o].get("location") != loc or P.asleep(w, o) or w.npcs[o]["status"] != "normal":
            continue
        if w.npcs[e["who"]].get("location") == loc:
            del told[o]           # 找你的人就在這裡了，不用別人轉告
            continue
        t = w.npcs[o]["traits"]
        hit = w.roll(TELL_BASE + t["gossip"] * 4 + max(0, w.opinion(o, e["who"])) / 4, "choice")
        log(w, kind="tell", who=e["who"], teller=o, hit=hit)
        del told[o]
        if hit:
            when = {0: "今兒", 1: "昨兒"}.get(w.day - e["day"], "前兩天")
            # 說話的人站在你面前：叫不出名字的只說身分（資訊不越權）；他嘴裡說的是找你的那位熟人（你認得）
            line = T.fill(speech.pick(w, o, TELL), o=T.seen_name(w, o), s=w.name(e["who"]), when=when)
            sim.beat(w, "approach", line)
            w.bump("seek_told")
            return


def stats(lg: list[dict]) -> dict:
    """給量測用：出門幾次、問了幾個人、撲空幾次、找到幾次、放棄幾次、轉告幾次。"""
    out = {"go": 0, "ask": 0, "ask_said": 0, "ask_lie": 0, "ask_wrong": 0, "miss": 0, "found": 0, "gave_up": 0,
           "tell": 0, "go_roll": 0}
    for e in lg:
        k = e["kind"]
        if k == "go":
            out["go_roll"] += 1
            out["go"] += e["hit"]
        elif k == "ask":
            out["ask"] += 1
            if e.get("said") not in (None, "none"):
                out["ask_said"] += 1
                out["ask_lie"] += e.get("how") == "lie"
                out["ask_wrong"] += e.get("how") == "wrong"
        elif k == "miss":
            out["miss"] += 1
        elif k == "found":
            out["found"] += 1
        elif k == "stop":
            out["gave_up"] += 1
        elif k == "tell":
            out["tell"] += e["hit"]
    return out
