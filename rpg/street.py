"""當街的場面：吵架、扒手被喊破拔腿就跑、有人當街倒下。

這些都是世界本來就會發生的事，由當事人自己的處境與性子擲骰觸發，在他們原本所在的地方發生：
- 吵架（quarrel）：兩個人之間有摩擦（記仇、看不順眼、欠錢逾期不還），或是人擠人的地方磕磕碰碰。
  有人勸得開就散了；勸不開、火氣又大的，可能就動起手來（照原本的打架規則）。
- 扒手（pickpocket）：走投無路的人想偷錢（`behaviors.w_steal`），人擠人的地方多了一種下手的對象——身邊的人的錢袋。
  被摸的人當下察覺，喊一聲「抓賊」，賊揣著錢拔腿就跑；旁邊有膽子的人可能伸手攔下。錢是從被偷的人身上來的，
  攔下來就還回去（不憑空生錢）。
- 當街倒下（collapse）：舊疾發作、身子虛、餓了好幾天、喝多了的人在外頭可能一頭栽倒；旁邊心腸好的人、家人
  可能扶他回去歇著。好端端的人不會無緣無故倒下（沒有成因就不擲骰）。

熱鬧的地方事情多，是因為那裡本來就人多（作息表把人帶到市集、酒館）：吵架的「人擠人」摩擦、扒手的下手機會、
倒下時有沒有人扶，都只看當地實際有多少人，不看玩家在不在。

玩家剛好在同一處、醒著，世界就停在那一刻讓玩家決定插不插手（`w.pending`）；不在就照規則自己了結，
玩家事後只能從別人口中聽說。世界不把人或事挪到玩家面前。
所有機率都用 `world.roll`（照性質分類夾範圍；當街倒下是罕見的事，照一局 30 天倒算），沒有保底、沒有必然。
"""

from __future__ import annotations

from . import limits, sanction, sim, speech
from .world import rare_pct
from .content import text as T

PUBLIC = {"street", "market", "tavern", "inn", "gate", "temple", "dock", "den"}   # 會當街出事的地方（醫館不算：倒下就在大夫跟前）

# ---------------------------------------------------------------- 人多不多
CROWD = 5            # 在場（醒著、沒臥床）的人到這個數，就算人擠人


def crowd(w, loc: str) -> int:
    """這個地方此刻實際有多少人（不算玩家：熱鬧不熱鬧跟玩家在不在無關）。"""
    from .player import asleep

    return sum(1 for x in w.present_npcs(loc) if not w.npcs[x].get("bedridden") and not asleep(w, x))


def awake_here(w, loc: str) -> bool:
    """玩家剛好在這裡、醒著：看得到，插得上手。睡著的人什麼也沒看見。"""
    return sim.player_here(w, loc) and not w.player.get("sleeping")


# ---------------------------------------------------------------- 吵架
QUARREL_SCALE = 150      # 權重：火氣 × 摩擦 ÷ 這個數（跟「閒著」4.0、「聊八卦」約 8～16 比）
QUARREL_GAP = 3          # 天：同一個人吵完一架，至少隔這麼多天才會再找人吵
PAIR_GAP = 7             # 天：同一對人吵過，氣出過了，至少隔這麼多天才會再吵
DISLIKE = -25            # 看對方不順眼到這個程度，才算有摩擦
QUARREL_MIN = 10         # 摩擦分數到這裡才吵得起來
JOSTLE = 2               # 人擠人時，每多一個人，跟身邊的人磕碰的摩擦分數
SETTLE_PCT = 25          # 旁邊有心腸好的人時，勸得開的基本機率（%）
ESCALATE_BASE = -10      # 吵到動手：基本值（%），再加火氣、酒氣、記仇


def friction(w, n: dict, o: str) -> tuple[float, str | None]:
    """n 跟身邊的 o 之間有多少摩擦，為了什麼（這個人自己知道的帳）。"""
    score, cause = 0.0, None
    blame = n["blame"].get(o, 0)
    if blame > 0:
        score += 20 + blame / 5
        cause = "grudge"
    op = w.opinion(n["id"], o)
    if op < DISLIKE:
        score += (DISLIKE - op) / 2
        cause = cause or "dislike"
    for ln in w.open_loans(borrower=o):
        if ln["lender"] == n["id"] and ln["due_day"] < w.day:
            score += 25
            cause = cause or "debt"
    c = crowd(w, n["location"])
    if c >= CROWD:
        score += (c - CROWD + 1) * JOSTLE
        cause = cause or "jostle"
    return score, cause


def quarrel_target(w, n: dict):
    best, bw, why = None, 0.0, None
    for o in w.present_npcs(n["location"]):
        if o == n["id"] or w.npcs[o].get("bedridden"):
            continue
        if w.day - n.get("quarrel_with", {}).get(o, -99) < PAIR_GAP:
            continue
        s, c = friction(w, n, o)
        if s > bw:
            best, bw, why = o, s, c
    return best, bw, why


def w_quarrel(w, n: dict) -> float:
    if n["location"] not in PUBLIC or w.day - n.get("last_quarrel_day", -99) < QUARREL_GAP:
        return 0
    target, score, cause = quarrel_target(w, n)
    if not target or score < QUARREL_MIN:
        return 0
    drunk = 1.6 if n.get("drunk_until", -1) >= w.clock else 1
    from . import tide

    # 潮汐：今天「衝突」這一類的倍率乘在挑不挑這件事做的權重上（關著時恆為 1）
    out = tide.scale(w, "quarrel",
                     max(0.3, n["traits"]["temper"] - 2) * score / QUARREL_SCALE * drunk * sanction.deterred(n, ("quarrel", "fight")))
    if cause in ("grudge", "debt"):       # 為舊帳（記恨、逾期的債）吵起來：之前的事引出的「下一件」
        out = tide.scale(w, "chain_quarrel", out)
    return out


def r_quarrel(w, n: dict):
    target, _, cause = quarrel_target(w, n)
    if not target:
        return
    if cause in ("grudge", "debt"):
        from . import tide

        tide.hit(w, "chain_quarrel")
    a, loc = n["id"], n["location"]
    for x, y in ((a, target), (target, a)):
        w.npcs[x]["last_quarrel_day"] = w.day
        w.npcs[x].setdefault("quarrel_with", {})[y] = w.day
    if awake_here(w, loc):
        w.pending = {"kind": "quarrel", "attacker": a, "victim": target, "place": loc, "cause": cause}
        from . import scene

        scene.open_quarrel(w, w.pending)
        return
    settle_quarrel(w, a, target, loc, cause)


def peacemaker(w, loc: str, exclude) -> str | None:
    """旁邊肯出面勸的人：心腸好、或跟其中一方有交情的。"""
    from .player import asleep

    best, bk = None, 0
    for x in w.present_npcs(loc):
        if x in exclude or w.npcs[x].get("bedridden") or asleep(w, x) or limits.is_child(w, x):
            continue
        k = w.npcs[x]["traits"]["kind"] + max(w.opinion(x, e) for e in exclude) / 20
        if k > bk:
            best, bk = x, k
    return best if bk >= 6 else None


def settle_quarrel(w, a: str, b: str, loc: str, cause: str | None, extra_witness=(), mediator: str | None = None,
                   backer: str | None = None, backed: str | None = None) -> str:
    """一場吵架照規則了結：有人勸開就散；勸不開，火氣大的人可能動手。回傳吵架那條事實。"""
    # 吵一架傷和氣，但吵過了氣也出了一些：好感掉得不多（掉多了會越吵越兇，停不下來）
    w.adjust_opinion(a, b, -3)
    w.adjust_opinion(b, a, -6)
    w.stress(a, 6)
    w.stress(b, 10)
    roles = {"a": a, "b": b}
    data = {"cause": cause or "jostle"}
    if backer:
        roles["backer"] = backer
        data["backed"] = backed
    if not mediator and not backer:
        mediator = peacemaker(w, loc, (a, b))
        if mediator and not w.roll(SETTLE_PCT + w.npcs[mediator]["traits"]["kind"] * 3, "choice"):
            mediator = None
    if mediator:
        roles["mediator"] = mediator
        for x in (a, b):
            w.adjust_opinion(x, mediator, 4)
    escalate = False
    if not mediator and not backer:
        an = w.npcs[a]
        pct = ESCALATE_BASE + (an["traits"]["temper"] - 4) * 8 + (15 if an.get("drunk_until", -1) >= w.clock else 0) \
            + (10 if an["blame"].get(b, 0) > 0 else 0)
        from . import tide

        escalate = w.roll(tide.scale(w, "chain_escalate", pct), "risk")     # 潮汐：吵到動手＝接著發生的下一件
        if escalate:
            tide.hit(w, "chain_escalate")
    data["escalated"] = escalate
    fid = w.add_fact("quarrel", roles, place=loc, data=data, importance=3 if escalate else 2,
                     known_by=[a, b] + ([mediator] if mediator and mediator != "player" else []),
                     witnesses=list(sim.witnesses_at(w, loc, exclude=(a, b, mediator, backer))) + list(extra_witness))
    sim.emit(w, fid, loc)
    if escalate:
        from . import behaviors

        behaviors.resolve_fight(w, a, b, loc, extra_witness=extra_witness)
    return fid


# ---------------------------------------------------------------- 扒手
POCKET_W = 2.0          # 人擠人好下手：身邊錢袋的份量（跟偷鋪子、偷人家裡的份量比）
POCKET_MIN_GUESS = 15    # 覺得對方身上至少有這麼多錢，才值得下手
NOTICE_PCT = 30          # 被摸的人當下察覺、喊出來的基本機率（%）
CATCH_PER_BRAVE = 9      # 旁邊每多一個有膽子的人，攔下賊的機率多這麼多（%）
SHOUT_HELP = 15          # 玩家跟著喊、招呼旁人一起攔：多這麼多（%）
RUN_HEAD_START = 2       # 賊已經先跑了一步：玩家伸手攔，跟賊比力氣時賊先多這麼多


def pocket_targets(w, n: dict) -> list[tuple[str, float]]:
    """人擠人的地方，身邊的人的錢袋（看的是「覺得對方有錢」，不是對方錢包裡的真實數字）。"""
    from . import mind

    loc = n["location"]
    c = crowd(w, loc)
    if loc not in PUBLIC or c < CROWD:
        return []
    out = []
    for o in w.present_npcs(loc):
        if o == n["id"] or o in w.family_of(n["id"]) or w.npcs[o].get("bedridden"):
            continue
        guess = mind.perceived_wealth(w, n["id"], o)
        if guess >= POCKET_MIN_GUESS and w.opinion(n["id"], o) < 40:
            out.append((o, min(4.0, guess / 40) * POCKET_W * c / CROWD))
    return out


def braves(w, loc: str, exclude) -> list[str]:
    from .player import asleep

    return [x for x in w.present_npcs(loc) if x not in exclude and not w.npcs[x].get("bedridden") and not asleep(w, x)
            and not limits.is_child(w, x) and w.npcs[x]["traits"]["courage"] >= 5]


def r_pickpocket(w, n: dict, victim: str):
    """人群裡摸身邊人的錢袋。摸到了，對方可能當下察覺喊「抓賊」，賊揣著錢就跑。"""
    from . import stance

    thief, loc = n["id"], n["location"]
    v = w.npcs[victim]
    wary = max(0, stance.lean(v, "wary"))
    pct = 50 + crowd(w, loc) * 2 - wary * 3 + (5 - n["traits"]["honesty"]) * 2
    if not w.roll(pct, "skill"):
        # 手才伸過去就被抓住：跟偷別的東西被當場撞破一樣
        watchers = sim.witnesses_at(w, loc, exclude=(thief,))
        fid = w.add_fact("caught_stealing", {"thief": thief, "victim": victim}, place=loc, importance=4,
                         known_by=[thief, victim], witnesses=watchers)
        w.stress(thief, 25)
        w.adjust_opinion(victim, thief, -40)
        v.setdefault("to_report", []).append(fid)
        w.flags.setdefault("_town_news", []).append(fid)
        sim.emit(w, fid, loc)
        return
    if w.money(victim) <= 0:
        return          # 摸了個空：錢袋裡什麼也沒有，沒有失竊這回事（世界規矩，不擲骰）
    got = w.transfer(victim, thief, min(60, max(3, int(w.money(victim) * w.rng.uniform(0.1, 0.25)))))
    w.bump("thefts")
    if w.roll(NOTICE_PCT + wary * 5 + v["traits"]["courage"] * 2, "skill"):
        # 當下察覺：「抓賊啊！」——賊揣著錢拔腿就跑
        if awake_here(w, loc):
            w.pending = {"kind": "thief_run", "thief": thief, "victim": victim, "place": loc, "amount": got}
            from . import scene

            scene.open_thief_run(w, w.pending)
            return
        chase(w, thief, victim, loc, got)
        return
    # 沒察覺：跟平常的偷竊一樣，等失主自己發現錢少了
    watchers = sim.witnesses_at(w, loc, exclude=(thief, victim), notice_pct=18)
    fid = w.add_fact("theft", {"thief": thief, "victim": victim}, place=loc, data={"amount": got},
                     secrecy="secret", importance=4, causes=n.get("losses", [])[-1:], known_by=[thief], witnesses=watchers)
    w.flags.setdefault("_undiscovered", []).append(fid)
    if "player" in watchers:
        w.pending = {"kind": "theft_seen", "thief": thief, "victim": victim, "place": loc, "fact": fid}
        sim.emit(w, fid, loc)


def caught(w, thief: str, victim: str, loc: str, got: int, catcher: str, extra_witness=()) -> str:
    """賊被攔下：錢還給失主（從賊身上拿回來，不多不少）。"""
    back = w.transfer(thief, victim, got)
    roles = {"thief": thief, "victim": victim, "catcher": catcher}
    fid = w.add_fact("caught_stealing", roles, place=loc, data={"amount": back, "ran": True}, importance=4,
                     known_by=[thief, victim] + ([catcher] if catcher != "player" else []),
                     witnesses=list(sim.witnesses_at(w, loc, exclude=(thief, victim, catcher))) + list(extra_witness))
    w.stress(thief, 25)
    w.adjust_opinion(victim, thief, -40)
    w.npcs[victim].setdefault("to_report", []).append(fid)
    w.flags.setdefault("_town_news", []).append(fid)
    if catcher != "player":
        w.adjust_opinion(victim, catcher, 25)
        w.adjust_opinion(thief, catcher, -30)
    return fid


def chase(w, thief: str, victim: str, loc: str, got: int, extra_witness=(), help_pct: float = 0) -> str:
    """喊了「抓賊」之後：旁邊有膽子的人越多，越可能有人伸手攔下。"""
    hands = braves(w, loc, (thief, victim))
    catcher = None
    if hands and w.roll(CATCH_PER_BRAVE * len(hands) + help_pct, "skill"):
        catcher = max(hands, key=lambda x: w.npcs[x]["traits"]["courage"] + w.rng.random())
    if catcher:
        fid = caught(w, thief, victim, loc, got, catcher, extra_witness)
    else:
        fid = w.add_fact("theft", {"thief": thief, "victim": victim}, place=loc, data={"amount": got, "ran": True},
                         importance=4, known_by=[thief, victim],
                         witnesses=list(sim.witnesses_at(w, loc, exclude=(thief, victim))) + list(extra_witness))
        w.adjust_opinion(victim, thief, -40)
        w.stress(victim, 15)
        w.npcs[victim].setdefault("to_report", []).append(fid)
    sim.emit(w, fid, loc)
    return fid


# ---------------------------------------------------------------- 當街倒下
COLLAPSE_GAP = 2         # 天：倒下過的人，隔這麼多天才可能再倒
FLARE_PCT = 10           # 舊疾今天發作過
WEAK_PCT = 4             # 身子虛（還撐著出門）
HUNGRY_PCT = 4           # 餓了兩天以上
DRUNK_PCT = 3            # 喝多了
# 當街倒下是罕見的事（2026-12-20 Cody：罕見的事照一局 30 天倒算）。上面四個數是各成因之間的輕重，
# 真正每次的機率＝倒算出來的基準 ×（這個人的成因合起來 ÷ 喝多了那一份）。
COLLAPSE_P30 = 50        # 一局 30 天裡大約一半的局，鎮上會有人當街倒下（改前約七成）
COLLAPSE_N30 = 34        # 一局 30 天裡大約擲幾次（300 局實測：有成因又人在外頭的時辰數）
WEAK_HEALTH = 55
HELP_PCT = 20            # 旁邊有人時，有人扶的基本機率（%），再加心腸、交情


def collapse_pct(w, n: dict) -> tuple[float, str | None]:
    """這個人此刻在外頭倒下的機率與成因。沒有成因就是 0（不擲骰）：好端端的人不會無緣無故倒下。"""
    pct, why = 0.0, None
    if n.get("symptom_until", -1) >= w.day:
        pct += FLARE_PCT
        why = "flare"
    if n["health"] < WEAK_HEALTH:
        pct += WEAK_PCT
        why = why or "weak"
    if n.get("hungry_days", 0) >= 2:
        pct += HUNGRY_PCT
        why = why or "hungry"
    if n.get("drunk_until", -1) >= w.clock:
        pct += DRUNK_PCT
        why = why or "drunk"
    return pct, why


def maybe_collapse(w, nid: str) -> bool:
    """在外頭的人當街倒下。倒下了就不再做別的事（回傳 True）。"""
    n = w.npcs[nid]
    loc = n["location"]
    if loc not in PUBLIC or loc in (n.get("home"), sim.bed(n)) or w.day - n.get("last_collapse_day", -99) < COLLAPSE_GAP:
        return False
    pct, why = collapse_pct(w, n)
    from . import tide

    # 潮汐：今天「意外」這一類的倍率（關著時恆為 1），擲骰時照樣夾在 rare 的範圍
    if not why or not w.roll(tide.scale(w, "collapse", rare_pct(COLLAPSE_P30, COLLAPSE_N30) * pct / DRUNK_PCT), "rare"):
        return False
    tide.hit(w, "collapse")
    n["last_collapse_day"] = w.day
    w.hurt(nid, w.rng.randint(2, 6))
    w.stress(nid, 10)
    if awake_here(w, loc):
        w.pending = {"kind": "collapse", "who": nid, "place": loc, "why": why}
        from . import scene

        scene.open_collapse(w, w.pending)
        return True
    fallen(w, nid, loc, why)
    return True


def fallen(w, nid: str, loc: str, why: str, helper: str | None = None, extra_witness=()) -> str:
    """倒下之後：有人扶，就扶回去歇著；沒人理，就在地上多躺一會兒（傷得更重）。"""
    from .player import asleep

    n = w.npcs[nid]
    if helper is None:
        cands = []
        for x in w.present_npcs(loc):
            if x == nid or w.npcs[x].get("bedridden") or asleep(w, x) or limits.is_child(w, x):
                continue
            fam = x in w.family_of(nid)
            score = w.npcs[x]["traits"]["kind"] * 4 + max(0, w.opinion(x, nid)) / 3 + (30 if fam else 0)
            cands.append((score, x))
        if cands:
            score, x = max(cands)
            if w.roll(HELP_PCT + score, "choice"):
                helper = x
    roles = {"who": nid}
    if helper:
        roles["helper"] = helper
    fid = w.add_fact("collapse", roles, place=loc, data={"why": why}, importance=3,
                     known_by=[nid] + ([helper] if helper and helper != "player" else []),
                     witnesses=list(sim.witnesses_at(w, loc, exclude=(nid, helper))) + list(extra_witness))
    if helper:
        n["location"] = sim.bed(n)          # 扶回自己住的地方歇著（是當事人自己的家，不是挪到誰面前）
        if helper != "player":
            w.adjust_opinion(nid, helper, 20)
            w.npcs[helper]["location"] = n["location"]
    else:
        w.hurt(nid, w.rng.randint(2, 5))
        w.stress(nid, 10)
        sim.check_death(w, nid, fid, "倒在街上，沒能再起來")
    sim.emit(w, fid, loc)
    return fid
