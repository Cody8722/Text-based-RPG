"""犯了事的後果：讓社會來制裁（2026-12-20 Cody：「如果做成打架會被拘役呢？就是讓社會來制裁？」）。

偷東西、打架、當街吵架、官差違法——行為本身的機率不先砍（behaviors.RISK_RATE 照舊），
壓次數靠後果，後果都擲骰、跟身分和地點掛鉤，錢都有來源、有去處：

A 當場被巡的人扣下：出事的地方剛好有巡檢所的人在（在當差、醒著），擲骰把人扣進巡檢所一兩天；
  扣著的這幾天不能做工、沒有收入（sim.economy 只發給 status == "normal" 的人）。
  捕頭照舊會依報案查案、抓人（sim.investigate），那一路另外加上 B 與 D。
B 賠：打傷了人賠湯藥費，偷到手的錢退回去——從犯事的人身上拿、交到苦主手上，身上有多少賠多少。
C 名聲：被抓過的事照舊是一條「arrest」事實，進鎮上的新聞、一傳十十傳百（reactions 已會讓聽到的人看輕他）；
  知道他被抓過的人，借錢給他的意願打折（behaviors.lend_chance 讀 shunned）。
D 吃過虧的人（被扣、被抓、被罰，或偷東西當場被逮住）：往後再犯的機率往下降（behaviors.risk_pct、street.w_quarrel 讀 deterred），每吃一次虧再降一些，
  但不會降到零（人不會百分之百）。

官差那一路：官差自己犯事（收錢放人、私下做買賣被告、打人、偷東西），不會被同僚當場扣，
而是看這件事有多少鎮民知道，每天擲骰會不會傳到上頭；查到了停差、扣俸幾天，再犯就丟了差事。
停差、丟差事的人不巡夜、不辦案（on_duty）。

處理方式：每個時辰鎮民做完事之後，掃一遍這個時辰新出的事實（sweep），不必在每個出事的地方各掛一次。
新欄位都懶建立（npc["sanctions"]、npc["suspended_until"]、npc["dismissed"]、flags 裡的幾個表），存檔版本不變。
"""
from __future__ import annotations

from .world import clamp

OFFENSES = {"fight": "attacker", "caught_stealing": "thief", "theft": "thief", "quarrel": "a"}
CHARGE = {"fight": "鬥毆傷人", "caught_stealing": "偷竊", "theft": "偷竊", "quarrel": "當街滋事"}

# A：巡檢所的人就在眼前，扣不扣人（人的反應，照性質定上限：當面看見動手、看見伸手，多半會扣，但不到百分之百）
SPOT_PCT = {"fight": 75, "caught_stealing": 70, "theft": 55, "quarrel": 25}
SPOT_HI = {"fight": 95, "caught_stealing": 95, "theft": 90, "quarrel": 60}
STAKE_SPOT = {"shop": -15, "trade": 0, "none": 10}     # 有頭有臉的人好說話一些；沒營生的人最容易被扣
PLACE_SPOT = {"yamen": 20, "street": 5, "den": -30}    # 巡檢所門口犯事最不給面子；賭坊裡巡的人多半睜一隻眼閉一隻眼
DETAIN_DAYS = (1, 2)       # 坊裡扣押：一兩天（捕頭查案抓的照舊三到五天）
QUARREL_DETAIN = False     # 吵架只訓斥兩句、記上一筆，不扣人

# B：賠錢
FIGHT_FEE = 15             # 打了人：湯藥費
HURT_FEE = 15              # 把人打傷躺下了：再多賠這些

# C：名聲
SHUN_LEND = 0.35           # 知道他被抓過的人，借錢給他的意願打這個折

# D：吃過虧
DETER = 0.45               # 每吃一次虧，往後犯同類事的份量乘上這個（吃兩次虧約剩兩成，不會是零）
DETER_FLOOR = 0.05

# 官差：上頭查到
AUDIT_TYPES = {"bribe": "guard", "private_shop_reported": "who", "private_shop_fined": "who",
               "fight": "attacker", "caught_stealing": "thief", "theft": "thief"}
AUDIT_BASE = 1.0           # 每天：這件事傳到上頭耳裡的基本機率（%）
AUDIT_PER_KNOWER = 1.5     # 每多一個知道的鎮民，多這麼多（%）
AUDIT_HI = 40
AUDIT_DAYS = 20            # 二十天沒人追究，這件事就算過去了
SUSPEND_DAYS = 5           # 第一次：停差扣俸幾天
DISMISS_AFTER = 2          # 第幾次被查到就丟差事


def _patrol(w):
    from . import office

    return office.patrol(w)


def on_duty(w, nid: str) -> bool:
    """官差這會兒還有沒有差事在身：沒被停差、沒丟差事。"""
    n = w.npcs.get(nid)
    return bool(n) and not n.get("dismissed") and n.get("suspended_until", -1) < w.day


def offender_of(f: dict) -> str | None:
    role = OFFENSES.get(f["type"])
    return f["roles"].get(role) if role else None


def deterred(n: dict, kinds=None) -> float:
    """吃過幾次虧：往後犯事的份量乘上這個數（D）。"""
    k = len([s for s in n.get("sanctions", ()) if kinds is None or s.get("kind") in kinds])
    return max(DETER_FLOOR, DETER ** k) if k else 1.0


def record(w, nid: str, kind: str, fid: str | None):
    """記下這個人吃過一次虧（被扣、被抓、被罰、被停差）。"""
    if nid in w.npcs:
        w.npcs[nid].setdefault("sanctions", []).append({"day": w.day, "kind": kind, "fact": fid})


def shunned(w, judge: str, who: str) -> bool:
    """judge 知不知道 who 被抓過（C）：知道的人借錢、賒帳都多一分戒心。"""
    if judge not in w.npcs:
        return False
    knows = w.npcs[judge]["knows"]
    return any(fid in knows for fid in w.flags.get("_records", {}).get(who, ()))


def note_record(w, who: str, fid: str):
    recs = w.flags.setdefault("_records", {}).setdefault(who, [])
    if fid not in recs:
        recs.append(fid)


def handled(w, crime: str) -> bool:
    return crime in w.flags.get("_sanctioned", ())


def _mark(w, crime: str):
    w.flags.setdefault("_sanctioned", []).append(crime)
    for c in w.cases.values():          # 已經扣下、賠過了：捕頭那邊的案子就算結了
        if c["crime"] == crime and c["status"] in ("open", "pending_arrest"):
            c["status"] = "closed"
            c["arrested"] = offender_of(w.facts[crime])


def compensate(w, f: dict, who: str) -> int:
    """B：打傷人賠湯藥費、偷到的錢退回去。錢從犯事的人身上來，交到苦主手上；身上沒那麼多就賠多少算多少。"""
    victim = f["roles"].get("victim") if f["type"] != "quarrel" else None
    if victim is None or victim == who or (victim != "player" and victim not in w.npcs):
        return 0
    if f["type"] == "fight":
        due = FIGHT_FEE + (HURT_FEE if victim != "player" and w.npcs[victim].get("condition") == "injured" else 0)
    elif f["type"] == "theft":
        due = f["data"].get("amount", 0)
    else:
        return 0
    return w.transfer(who, victim, due) if due > 0 else 0


def spot_pct(w, f: dict, who: str) -> float:
    from . import privshop

    s = privshop.stake(w, who)
    return SPOT_PCT[f["type"]] + STAKE_SPOT.get(s, 0) + PLACE_SPOT.get(f["place"], 0)


def guards_at(w, loc, exclude=()) -> list[str]:
    from .player import asleep

    out = []
    for g in _patrol(w):
        n = w.npcs.get(g)
        if not n or g in exclude or n["status"] != "normal" or n.get("bedridden") or not on_duty(w, g):
            continue
        if n["location"] == loc and not asleep(w, g):
            out.append(g)
    return out


def spot(w, fid: str):
    """A：出事的地方有巡檢所的人在，擲骰當場扣人；扣了就照 B 賠、照 D 記一筆。"""
    f = w.facts[fid]
    who = offender_of(f)
    if who in (None, "player") or who not in w.npcs or who in _patrol(w) or handled(w, fid):
        return
    n = w.npcs[who]
    if n["status"] != "normal":
        return
    if f["type"] == "theft" and not any(g in w.npcs and fid in w.npcs[g]["knows"] for g in _patrol(w)):
        return      # 偷到手而沒被看見：只有巡的人親眼看到才當場扣（其他照舊等失主報案）
    guards = guards_at(w, f["place"], exclude=(who,))
    if not guards:
        return
    t = f["type"]
    if not w.roll(spot_pct(w, f, who), "react", hi=SPOT_HI[t]):
        return
    guard = guards[0]
    paid = compensate(w, f, who)
    _mark(w, fid)
    from . import sim

    if t == "quarrel" and not QUARREL_DETAIN:
        record(w, who, t, fid)
        w.stress(who, 8)
        return
    from . import bonds

    loc = f["place"]
    bonds.note_burst(w, (who,), "arrest", loc)
    n["status"] = "jailed"
    n["jail_until"] = w.day + w.rng.randint(*DETAIN_DAYS)
    victim = f["roles"].get("victim")
    aid = w.add_fact("arrest", {"guard": guard, "suspect": who}, place=loc,
                     data={"charge": CHARGE[t], "spot": True, **({"paid": paid} if paid else {})},
                     importance=4, causes=[fid], witnesses=sim.witnesses_at(w, loc),
                     known_by=[guard, who] + ([victim] if victim in w.npcs and paid else []))
    w.flags.setdefault("_town_news", []).append(aid)
    note_record(w, who, aid)
    record(w, who, t, aid)
    n["location"] = "yamen"
    w.stress(who, 20)
    sim.emit(w, aid, loc)


def after_arrest(w, case: dict, suspect: str, aid: str):
    """捕頭查案抓到真兇（sim.do_arrest）：打傷人的照 B 賠湯藥費（偷竊退錢那邊原本就有），照 D 記一筆。"""
    note_record(w, suspect, aid)
    if case.get("true_culprit") != suspect or suspect not in w.npcs:
        return
    crime = w.facts.get(case["crime"])
    if crime and crime["type"] == "fight":
        compensate(w, crime, suspect)
    record(w, suspect, case["type"], aid)


def sweep(w):
    """每個時辰鎮民做完事之後：這個時辰新出的打架、偷竊、吵架，眼前有沒有巡的人。"""
    last = w.flags.get("_sanction_seq")
    if last is None:            # 舊存檔第一次讀進來：從現在算起，不回頭翻舊帳
        w.flags["_sanction_seq"] = w.fact_seq
        return
    for i in range(last + 1, w.fact_seq + 1):
        fid = f"f{i}"
        f = w.facts.get(fid)
        if f and f["truth"] and f["type"] in OFFENSES:
            spot(w, fid)
            who = offender_of(f)
            if f["type"] == "caught_stealing" and not handled(w, fid) and who in w.npcs:
                record(w, who, "caught", fid)     # 伸手被當場逮住，沒被扣也算吃了一次虧（丟臉、苦主記恨）
    w.flags["_sanction_seq"] = w.fact_seq


def officer_offenses(w, g: str) -> list[str]:
    out = []
    for fid in w.flags.get("_officer_watch", ()):
        f = w.facts.get(fid)
        if f and f["roles"].get(AUDIT_TYPES.get(f["type"], "")) == g:
            out.append(fid)
    return out


def watch_officers(w):
    """把新出的官差違法的事記進待查表（只看事實本身，不擲骰）。"""
    last = w.flags.get("_audit_seq")
    if last is None:
        w.flags["_audit_seq"] = w.fact_seq
        return
    watch = w.flags.setdefault("_officer_watch", [])
    for i in range(last + 1, w.fact_seq + 1):
        f = w.facts.get(f"f{i}")
        if not f or not f["truth"] or f["type"] not in AUDIT_TYPES:
            continue
        if f["roles"].get(AUDIT_TYPES[f["type"]]) in _patrol(w):
            watch.append(f["id"])
    w.flags["_audit_seq"] = w.fact_seq


def audit(w):
    """官差那一路（每天一次）：違法的事知道的鎮民越多，越可能傳到上頭；查到了停差扣俸，再犯丟差事。"""
    watch_officers(w)
    watch = w.flags.get("_officer_watch", [])
    if not watch:
        return
    keep = []
    for fid in watch:
        f = w.facts.get(fid)
        if not f or w.day - f["day"] > AUDIT_DAYS:
            continue
        g = f["roles"].get(AUDIT_TYPES[f["type"]])
        n = w.npcs.get(g)
        if not n or n["status"] == "dead" or n.get("dismissed"):
            continue
        knowers = sum(1 for o, on in w.npcs.items() if o not in _patrol(w) and on["status"] != "dead" and fid in on["knows"])
        pct = clamp(AUDIT_BASE + knowers * AUDIT_PER_KNOWER, 0, AUDIT_HI)
        if not w.roll(pct, "risk", hi=AUDIT_HI):
            keep.append(fid)
            continue
        discipline(w, g, fid)
    w.flags["_officer_watch"] = keep


def discipline(w, g: str, fid: str):
    n = w.npcs[g]
    times = len([s for s in n.get("sanctions", ()) if s.get("kind") == "officer"]) + 1
    dismissed = times >= DISMISS_AFTER
    if dismissed:
        from . import office

        n["dismissed"] = True
        office.vacate(w, g)
    else:
        n["suspended_until"] = w.day + SUSPEND_DAYS
    did = w.add_fact("officer_disciplined", {"who": g}, place="yamen", data={"dismissed": dismissed},
                     importance=4, causes=[fid], known_by=[o for o in _patrol(w) if o in w.npcs])
    w.flags.setdefault("_town_news", []).append(did)
    record(w, g, "officer", did)
    note_record(w, g, did)
    w.stress(g, 30)
    w.bump("officer_disciplined")
