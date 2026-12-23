"""上元燈節人擠人時走散（Cody 2026-12-23 選定）。

走散只可能發生在：燈節的入夜、深夜，「結伴的人」（一家人，或彼此看對方都到 COMPANION_OP 以上）
同在一個看燈的去處，而且那裡人擠人（street.CROWD 以上）。是否走散、誰走散、走散多久、怎麼找回，
都由擲骰和人流決定，沒有一定會發生的事、也沒有保底：

- 走散（`drift`，放完人之後）：每一對各擲一次（運氣 skill：人越擠越容易看不住身邊的人；孩子、喝多了、身子虛的
  更容易被人潮帶開）。被帶開的是兩人裡比較容易走失的那個，人潮把他帶到另一個看燈的去處
  （照燈節同樣的權重：地方的看頭 × 人流）。他是被人潮帶走的，不是被搬到玩家身邊；玩家剛好在那裡才看得到。
- 找回（`tick`，下一個時辰放人之前）：
  1. 走散的人自己摸回住處（人的選擇 choice：大人多半會，孩子、醉了的少）；
  2. 不然同伴找人（choice：一家人、找的是孩子更不肯放棄）：照看頭與人流挑一個去處去找，剛好找到他在的那一處，
     再擲找不找得到（skill：人越擠越難）；不找了就回去睡；
  3. 還沒找到，而走散的是孩子、醉了或身子虛的：在他身邊心腸好的人擲骰要不要帶他回住處（choice）；
  4. 都沒有，他就還在那一處人堆裡。天亮了（或燈節過了）各自照平常作息回去，才碰上面。
- 玩家：剛好在走散的地方會看到；剛好在走散的人身邊，可以「幫他找人」——在原地陪他喊人，
  同伴就在這裡或隔壁、正找著他，才可能聽見過來（skill）；玩家走開、不在場，就只會事後聽說。

隱藏的紀錄（都懶建立，燈節以前不存在，存檔版本不升）：
- `flags["_lost"]`：每一件走散 {id, who, with, day, period, from, at, fid, where, done}；where 是這個時辰
  走散的人／找人的人／帶他回去的人要去哪裡（`sim.npc_location` 讀，只讀不擲骰）。只留最近 KEEP 件。
- `flags["_lost_log"]`：每晚每個時辰擠在一起的結伴兩人（`note`，只記錄），以及每一件怎麼收場；
  `python -m rpg.cli festival --seeds 100` 讀它。
"""

from __future__ import annotations

from . import festival, street

COMPANION_OP = 40        # 彼此看對方都到這個程度，才算會結伴出門看燈的人（一家人不看交情）
LOG_KEEP = 30
KEEP = 20

# 走散（運氣 skill，10～90）
LOST_PCT = 10            # 剛好人擠人（CROWD 個人）時，一轉眼看不住身邊的人
LOST_PER_HEAD = 2        # 每多一個人，多這麼多（%）
PRONE = {"child": 10, "drunk": 8, "weak": 4}   # 這個人比較容易被人潮帶開（兩人取較容易走失的那個）
WEAK_HEALTH = 55

# 找回
HOME_PCT = 55            # 大人自己摸回住處（choice）
HOME_CHILD = 15          # 孩子自己摸回去
HOME_DRUNK = -25         # 喝多了
SEARCH_PCT = 60          # 同伴還找不找（choice）
SEARCH_FAMILY = 15
SEARCH_CHILD = 15
FIND_PCT = 70            # 找到他在的那一處以後，人堆裡找不找得到（skill）
FIND_PER_HEAD = 4        # 人越擠越難
HELP_PCT = 10            # 身邊心腸好的人把走失的孩子／醉漢帶回去（choice），再加心腸與交情
PLAYER_FIND_PCT = 45     # 玩家陪著喊人：同伴在隔壁、正找著他，聽見過來（skill）
PLAYER_FIND_HERE = 15    # 同伴就在這一處


def companions(w, a: str, b: str) -> bool:
    if b in w.family_of(a):
        return True
    return w.opinion(a, b) >= COMPANION_OP and w.opinion(b, a) >= COMPANION_OP


def _spots(w) -> list[str]:
    return [s for s in sorted(festival.APPEAL) if s in w.map.get("places", {})]


def together(w) -> list[tuple[str, str, str, int]]:
    """此刻同在一個看燈去處、人擠人的結伴兩人：(甲, 乙, 去處, 那裡的人數)。只讀，不碰亂數。"""
    out = []
    for spot in _spots(w):
        n_here = street.crowd(w, spot)
        if n_here < street.CROWD:
            continue
        here = sorted(x for x in w.present_npcs(spot)
                      if festival.spot_of(w, x, w.period) == spot and not w.npcs[x].get("bedridden"))
        for i, a in enumerate(here):
            for b in here[i + 1:]:
                if companions(w, a, b):
                    out.append((a, b, spot, n_here))
    return out


def note(w):
    """放完人之後（只讀）：記下這個時辰擠在一起的結伴兩人。"""
    if w.period not in festival.NIGHTS or not festival.active(w):
        return
    pairs = together(w)
    if not pairs:
        return
    lg = w.flags.setdefault("_lost_log", [])
    lg.append({"day": w.day, "period": w.period, "pairs": [list(p) for p in pairs]})
    del lg[:-LOG_KEEP]


# ---------------------------------------------------------------- 誰容易走失

def prone(w, nid: str) -> tuple[int, str | None]:
    from . import limits

    n = w.npcs[nid]
    if limits.is_child(w, nid):
        return PRONE["child"], "child"
    if n.get("drunk_until", -1) >= w.clock:
        return PRONE["drunk"], "drunk"
    if n.get("health", 100) < WEAK_HEALTH:
        return PRONE["weak"], "weak"
    return 0, None


def lost_pct(w, a: str, b: str, crowd: int) -> float:
    return LOST_PCT + LOST_PER_HEAD * max(0, crowd - street.CROWD) + max(prone(w, a)[0], prone(w, b)[0])


def cases(w) -> list[dict]:
    rec = w.flags.get("_lost")
    return rec if isinstance(rec, list) else []


def open_case(w, nid: str) -> dict | None:
    """這個人此刻是不是走散了還沒找回（只看走散的那一個）。"""
    for c in cases(w):
        if c["who"] == nid and not c.get("done"):
            return c
    return None


def _busy(w, nid: str) -> bool:
    return any(not c.get("done") and nid in (c["who"], c["with"]) for c in cases(w))


def where(w, nid: str, period: int) -> str | None:
    """這個時辰，走散的人／找人的人／帶他回去的人在哪裡（tick 擲過骰，這裡只讀）。"""
    if period not in festival.NIGHTS:
        return None
    for c in cases(w):
        wh = c.get("where")
        if wh and wh.get("day") == w.day and wh.get("period") == period and nid in wh.get("at", {}):
            return wh["at"][nid]
    return None


def _log(w, entry: dict):
    lg = w.flags.setdefault("_lost_log", [])
    lg.append(entry)
    del lg[:-LOG_KEEP]


# ---------------------------------------------------------------- 走散

def drift(w):
    """放完人之後：擠在一起的結伴兩人，各對擲一次會不會被人潮沖散。"""
    if w.period not in festival.NIGHTS or not festival.active(w):
        return
    for a, b, spot, crowd in together(w):
        if _busy(w, a) or _busy(w, b) or w.npcs[a]["location"] != spot or w.npcs[b]["location"] != spot:
            continue
        if not w.roll(lost_pct(w, a, b, crowd), "skill"):
            continue
        pa, pb = prone(w, a)[0], prone(w, b)[0]
        who, other = (a, b) if pa > pb else (b, a) if pb > pa else tuple(w.rng.sample([a, b], 2))
        _separate(w, who, other, spot, crowd)


def _separate(w, who: str, other: str, spot: str, crowd: int):
    from . import sim

    weights = festival._weights(w, w.period)          # 可能還在同一處人堆裡，只是一轉眼看不見了
    dest = w.pick_weighted(weights) if weights else spot
    n = w.npcs[who]
    n["location"] = dest                 # 被人潮帶走（同一個時辰裡在看燈的去處之間，跟倒下被扶回去一樣直接落地）
    n.pop("road", None)
    witnesses = sim.witnesses_at(w, spot, exclude=(who, other), notice_pct=20)
    fid = w.add_fact("lost_in_crowd", {"who": who, "with": other}, place=spot,
                     data={"why": prone(w, who)[1] or "crowd"}, importance=2,
                     known_by=[who, other], witnesses=witnesses)
    rec = w.flags.setdefault("_lost", [])
    seq = w.flags.get("_lost_seq", 0) + 1
    w.flags["_lost_seq"] = seq
    rec.append({"id": seq, "who": who, "with": other, "day": w.day, "period": w.period,
                "from": spot, "at": dest, "fid": fid, "crowd": crowd, "where": None, "done": None})
    del rec[:-KEEP]
    sim.emit(w, fid, spot)
    c = rec[-1]
    if dest == spot and w.roll(find_pct(crowd), "skill"):
        _close(w, c, "found", place=spot)          # 還在同一處：同伴轉頭在人堆裡找，當下就找著了
        return
    if dest != spot and w.player.get("location") == dest and not w.player.get("sleeping"):
        _seen_lost(w, w.facts[fid])


LOST_SEEN = ["{who}在人堆裡東張西望，一聲一聲喊著{with}。",
             "{who}被人潮擠到這邊來，踮著腳四處張望，像是在找誰。"]


def _seen_lost(w, f: dict):
    from . import sim, speech

    sim.beat(w, "witness", sim.fmt(w, speech.pick(w, "_lost_seen", LOST_SEEN), f), f["id"],
             tag={"what": "lost_seen"})


# ---------------------------------------------------------------- 找回

def home_pct(w, nid: str) -> float:
    why = prone(w, nid)[1]
    pct = HOME_CHILD if why == "child" else HOME_PCT
    if why == "drunk":
        pct += HOME_DRUNK
    return pct


def search_pct(w, seeker: str, who: str) -> float:
    pct = SEARCH_PCT + (SEARCH_FAMILY if who in w.family_of(seeker) else 0)
    if prone(w, who)[1] == "child":
        pct += SEARCH_CHILD
    return pct


def find_pct(crowd: int) -> float:
    return FIND_PCT - FIND_PER_HEAD * max(0, crowd - street.CROWD)


def _helper(w, who: str, other: str, loc: str) -> str | None:
    from . import limits
    from .player import asleep

    cands = []
    for x in w.present_npcs(loc):
        if x in (who, other) or w.npcs[x].get("bedridden") or asleep(w, x) or limits.is_child(w, x) or _busy(w, x):
            continue
        fam = x in w.family_of(who)
        cands.append((w.npcs[x]["traits"]["kind"] * 4 + max(0, w.opinion(x, who)) / 3 + (30 if fam else 0), x))
    if not cands:
        return None
    score, x = max(cands)
    return x if w.roll(HELP_PCT + score / 2, "choice") else None


def tick(w):
    """時辰過場、放人之前：還沒找回的走散，照順序各擲一輪（一個時辰只擲一次）。"""
    for c in cases(w):
        if c.get("done"):
            continue
        if not (w.period in festival.NIGHTS and festival.active(w) and c["day"] == w.day):
            _close(w, c, "dawn")         # 天亮了（或燈節過了）：各自照平常作息回去，才碰上面
            continue
        wh = c.get("where")
        if wh and wh.get("day") == w.day and wh.get("period") == w.period:
            continue
        _round(w, c)


def _round(w, c: dict):
    from . import sim

    who, other, loc = c["who"], c["with"], c["at"]
    at: dict[str, str] = {}
    c["where"] = {"day": w.day, "period": w.period, "at": at}
    if not w.free(who) or w.npcs[who]["location"] != loc:
        _close(w, c, "gone")             # 被抓走、病倒、自己走開了：這件事不再往下擲
        return
    if w.roll(home_pct(w, who), "choice"):
        at[who] = sim.bed(w.npcs[who])
        _close(w, c, "self")
        return
    if w.free(other) and festival._able(w, w.npcs[other]):
        if w.roll(search_pct(w, other, who), "choice"):
            weights = festival._weights(w, w.period)
            spot = w.pick_weighted(weights) if weights else loc
            at[other] = spot
            if spot == loc and w.roll(find_pct(street.crowd(w, loc)), "skill"):
                at[who] = loc
                _close(w, c, "found", place=loc)
                return
        else:
            at[other] = sim.bed(w.npcs[other])     # 找不著，先回去了
    if prone(w, who)[1]:
        helper = _helper(w, who, other, loc)
        if helper:
            home = sim.bed(w.npcs[who])
            at[who] = home
            at[helper] = home
            _close(w, c, "helped", helper=helper, place=loc)
            return
    at[who] = loc                        # 還在那一處人堆裡


def _close(w, c: dict, how: str, helper: str | None = None, place: str | None = None):
    from . import sim

    c["done"] = {"how": how, "day": w.day, "period": w.period}
    if helper:
        c["done"]["helper"] = helper
    _log(w, {"day": c["day"], "period": c["period"], "case": c["id"], "who": c["who"], "with": c["with"],
             "how": how, "helper": helper, "periods": (w.day - c["day"]) * 6 + w.period - c["period"]})
    if how == "gone":
        return
    who, other = c["who"], c["with"]
    roles = {"who": who, "with": other}
    if helper:
        roles["helper"] = helper
    if place is None:
        place = sim.bed(w.npcs[who]) if who in w.npcs else c["at"]
    known = [x for x in (who, other, helper) if x and x != "player" and w.free(x)]
    witnesses = sim.witnesses_at(w, place, exclude=tuple(roles.values())) if how in ("found", "helped") else []
    fid = w.add_fact("reunited", roles, place=place, data={"how": how, "lost": c["fid"]}, importance=2,
                     known_by=known, witnesses=witnesses)
    c["done"]["fid"] = fid
    if helper and helper != "player":
        w.adjust_opinion(who, helper, 15)
        w.adjust_opinion(other, helper, 10)
    if how in ("found", "helped") and helper != "player":
        _seen_close(w, fid, place)


SEEN_CLOSE = {
    "found": ["人堆裡有人一把拉住了{who}，是{with}。兩個人這才鬆了口氣。",
              "{with}擠開人群，總算找著了{who}，拉著不放。"],
    "helped": ["{helper}看{who}一個人在人堆裡打轉，問了兩句，便領著往住處去了。"],
}


def _seen_close(w, fid: str, place: str):
    """玩家剛好在場、看見了（跟 sim.emit 同一個條件）：照怎麼找回的寫一句。"""
    from . import sim, speech

    f = w.facts[fid]
    if w.player.get("location") != place or fid not in w.player["knows"]:
        return
    sim.beat(w, "witness", sim.fmt(w, speech.pick(w, "_lost_close", SEEN_CLOSE[f["data"]["how"]]), f), fid,
             tag={"what": "lost_found"})


# ---------------------------------------------------------------- 玩家：剛好在走散的人身邊

def help_actions(w, act_) -> list[dict]:
    from .player import asleep

    p = w.player
    loc = p.get("location")
    if not loc or not festival.active(w) or w.period not in festival.NIGHTS:
        return []
    out = []
    for c in cases(w):
        who = c["who"]
        if c.get("done") or c.get("asked") or c["at"] != loc or not w.free(who) or w.npcs[who]["location"] != loc \
                or asleep(w, who):
            continue
        name = w.name(who) if who in p.get("met", []) else w.npcs[who]["role"]
        out.append(act_(f"lostfind:{who}", f"幫{name}在人堆裡喊人、找同伴", "here"))
    return out


PLAYER_CALL = ["你陪著{who}在人堆裡扯開嗓子喊了好一陣。", "你跟{who}一起踮著腳，在人縫裡一邊找一邊喊。"]
PLAYER_FOUND = "人群那頭有人應了一聲，{with}擠了過來，一把拉住{who}，這才鬆了口氣。"
PLAYER_MISSED = ["喊了好一陣，人聲燈影裡沒有誰應。", "找了一圈，沒看見要找的人。"]


def player_help(w, nid: str):
    """玩家陪走散的人在原地喊人、找同伴。同伴就在這裡或隔壁、正找著他，才可能聽見過來（擲骰）；
    不把誰挪到玩家眼前：同伴自己在找人，聽到喊聲才往這邊擠。"""
    from . import sim, speech, townmap

    c = open_case(w, nid)
    if c is None:
        return
    c["asked"] = True
    f = w.facts[c["fid"]]
    sim.beat(w, "action", sim.fmt(w, speech.pick(w, "_lost_call", PLAYER_CALL), f))
    loc = w.player["location"]
    other = c["with"]
    o_loc = w.npcs[other]["location"] if w.free(other) else None
    searching = o_loc is not None and o_loc != sim.bed(w.npcs[other]) and o_loc in _spots(w)
    near = o_loc == loc or (o_loc in townmap.neighbors(w, loc) if o_loc else False)
    if searching and near and w.roll(PLAYER_FIND_PCT + (PLAYER_FIND_HERE if o_loc == loc else 0), "skill"):
        w.npcs[other]["location"] = loc           # 同伴聽見喊聲，自己擠過來（他本來就在找這個人）
        w.npcs[other].pop("road", None)
        c["at"] = loc
        _close(w, c, "found", helper="player", place=loc)
        sim.beat(w, "witness", sim.fmt(w, PLAYER_FOUND, f), c["done"].get("fid"), tag={"what": "lost_found"})
        w.adjust_opinion(nid, "player", 15)
        w.adjust_opinion(other, "player", 10)
        from .player import deed

        deed(w, c["done"]["fid"])
        return
    sim.beat(w, "action", speech.pick(w, "_lost_missed", PLAYER_MISSED))
