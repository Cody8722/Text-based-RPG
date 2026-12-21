"""巡檢所的差事由誰當（2026-12-21 Cody：丟差事的空缺 A＋C）。

差事是位子，不是人：捕頭（captain）、衙役（deputy）兩個位子，開局由原本那兩個人坐著。
規則裡要找「這會兒當捕頭的人」都問 holder／captain／deputy／patrol，不寫死人。
人本身的來歷、跟誰有過節、說話的口氣，照舊跟著那個人走。

丟了差事（sanction.discipline）以後：
A 空缺：縣衙過幾天派新人補上。先等 FILL_MIN 天，之後每天擲骰（縣衙辦事，到期後每天擲，不排定哪一天）；
  新人從鎮上現有的人裡挑（不憑空生人）：成年、在鎮上、沒臥床、不是外地來的、沒丟過差事，
  沒營生的人最願意接，有自家產業的人最不願意。新人接過這個位子的作息、俸祿與稱呼。
C 求情／走門路：空缺還在的時候，丟差的人每天可能去求情（人的反應，擲骰）或花錢走門路（錢從他身上出、
  交到鎮上有門路的人手上（照身分擲骰挑：名下有產業的人、還在當差的同僚）；給了錢不保證成）。成了就復職、不派新人；新人一上任，這條路就斷了。
  復職不抹掉前科：再被查到一次，照樣丟差事。

新欄位都懶建立（flags["_office"]、flags["_vacancy"]），存檔版本不變。
"""
from __future__ import annotations

FOUNDERS = {"captain": "zhao", "deputy": "xiaoli"}
POSTS = tuple(FOUNDERS)
TITLE = {"captain": "巡檢所捕頭", "deputy": "衙役"}
CALL_SUFFIX = {"captain": "捕頭", "deputy": ""}          # 新捕頭的稱呼：姓＋捕頭；衙役照舊叫原本的叫法
ALIAS = {"captain": "捕頭", "deputy": "衙役"}
FORMER = {"captain": "革了職的捕頭", "deputy": "革了職的衙役"}

# A 空缺
FILL_MIN = 3               # 縣衙至少要這麼多天才派得出人
FILL_PCT = 35              # 之後每天：派人下來（縣衙的選擇）
STAKE_WANT = {"none": 3.0, "trade": 1.0, "shop": 0.2}   # 誰願意接這份差事

# C 求情／走門路
TRY_PCT = 45               # 空缺的每一天：丟差的人想不想再去試一次（人的選擇）
PLEAD_PCT = 8              # 求情：上頭心軟（人的反應）
PLEAD_HI = 60
STRINGS_PRICE = 30         # 走門路要塞的錢
STRINGS_PCT = 40           # 塞了錢，門路真的走得通（人的反應）
STRINGS_HI = 90
BROKER_BASE = 1.0          # 有門路的人：名下有產業、或還在當差的同僚；擲骰挑一個去託
BROKER_PER_PROP = 0.5      # 名下每多一處產業
BROKER_MONEY_UNIT = 100    # 手頭每一百文多一份（最多算到 BROKER_MONEY_CAP）
BROKER_MONEY_CAP = 300
BROKER_COLLEAGUE = 1.0     # 同僚跟縣衙天天打交道


def _founder_spec(post: str) -> dict:
    from .content.npcs import NPCS

    return NPCS[FOUNDERS[post]]


def holder(w, post: str) -> str:
    """這個位子現在掛在誰名下（空缺期間仍是丟差的那個人，由 sanction.on_duty 說他不辦事）。"""
    return w.flags.get("_office", {}).get(post, FOUNDERS[post])


def captain(w) -> str:
    return holder(w, "captain")


def deputy(w) -> str:
    return holder(w, "deputy")


def patrol(w) -> tuple:
    """巡檢所的人（巡夜、扣人、辦案的那幾個位子）。"""
    return tuple(holder(w, p) for p in POSTS)


def post_of(w, nid: str) -> str | None:
    for p in POSTS:
        if holder(w, p) == nid:
            return p
    return None


def is_officer(w, nid: str) -> bool:
    return post_of(w, nid) is not None


def activity_key(w, nid: str, key: str) -> str:
    """閒時在做什麼（只影響措辭）：接了差事的人照這個位子的樣子做事；丟了差事的人不再翻卷宗、巡街。"""
    post = post_of(w, nid)
    if post and FOUNDERS[post] != nid:
        return FOUNDERS[post]
    if nid in FOUNDERS.values() and post is None:
        return ""
    return key


def vacancy(w, post: str) -> dict | None:
    return w.flags.get("_vacancy", {}).get(post)


def vacate(w, nid: str):
    """丟了差事：位子空出來，等縣衙派人（丟差的人在這段時間裡還能求情、走門路）。"""
    post = post_of(w, nid)
    if post is None:
        return
    w.flags.setdefault("_vacancy", {})[post] = {"who": nid, "day": w.day}


def daily(w):
    """每天清晨（sanction.audit 之後）：空缺裡的人求情或走門路，縣衙決定派不派人。"""
    for post in POSTS:
        v = vacancy(w, post)
        if not v:
            continue
        who = v["who"]
        n = w.npcs.get(who)
        if n and w.free(who) and _try_back(w, post, who):
            continue
        if w.day - v["day"] >= FILL_MIN and w.roll(FILL_PCT, "choice"):
            appoint(w, post)


def brokers(w, who: str) -> list[tuple[str, float]]:
    """鎮上有門路的人（照身分）：名下有產業的人、還在當差的同僚。份量看身分與財力，不固定是哪一個。"""
    from . import limits, sanction

    out = []
    for i, n in w.npcs.items():
        if i == who or not w.free(i) or limits.is_child(w, i) or n.get("traveler"):
            continue
        props = sum(1 for p in w.properties.values() if p["owner"] == i)
        colleague = is_officer(w, i) and sanction.on_duty(w, i)
        if not props and not colleague:
            continue
        weight = BROKER_BASE + props * BROKER_PER_PROP + min(w.money(i), BROKER_MONEY_CAP) / BROKER_MONEY_UNIT
        if colleague:
            weight += BROKER_COLLEAGUE
        out.append((i, weight))
    return out


def broker(w, who: str) -> str | None:
    """擲骰從有門路的人裡挑一個去託（世界亂數）。"""
    return w.pick_weighted(brokers(w, who))


def _try_back(w, post: str, who: str) -> bool:
    n = w.npcs[who]
    if not w.roll(TRY_PCT, "choice"):
        return False
    b = broker(w, who) if w.money(who) >= STRINGS_PRICE else None
    if b:
        w.transfer(who, b, STRINGS_PRICE)
        ok = w.roll(STRINGS_PCT, "react", hi=STRINGS_HI)
        w.flags.setdefault("_strings_log", []).append({"day": w.day, "who": who, "via": b, "ok": ok})   # 隱藏：誰託了誰
        w.bump("office_strings")
        how = "paid"
    else:
        pct = PLEAD_PCT - n["traits"]["pride"] * 0.5 + n["traits"]["kind"] * 0.5   # 放得下身段、平日待人和氣的，上頭比較肯聽
        ok = w.roll(pct, "react", hi=PLEAD_HI)
        w.bump("office_plead")
        how = "plead"
        b = None
    if not ok:
        return False
    reinstate(w, post, who, how, b)
    return True


def reinstate(w, post: str, who: str, how: str, via: str | None):
    n = w.npcs[who]
    n["dismissed"] = False
    n["suspended_until"] = -1
    w.flags["_vacancy"].pop(post, None)
    roles = {"who": who}
    if via:
        roles["via"] = via
    known = [who] + [o for o in patrol(w) if o != who and o in w.npcs] + ([via] if via else [])
    did = w.add_fact("officer_reinstated", roles, place="yamen", data={"how": how},
                     importance=3, known_by=known)
    w.flags.setdefault("_town_news", []).append(did)
    w.bump("office_reinstated")


def candidates(w, post: str) -> list[tuple[str, float]]:
    from . import limits, privshop

    out = []
    for i, n in w.npcs.items():
        if not w.free(i) or is_officer(w, i) or n.get("dismissed") or n.get("traveler") \
                or n.get("bedridden") or limits.is_child(w, i):
            continue
        want = STAKE_WANT.get(privshop.stake(w, i), 1.0)
        want *= 1 + (n["traits"]["courage"] + n["traits"]["honesty"]) / 10
        out.append((i, want))
    return out


def appoint(w, post: str):
    """縣衙派人：從鎮上的人裡挑一個接這個位子；丟差的人從此只是鎮上一個閒人。"""
    v = w.flags["_vacancy"].pop(post)
    old = v["who"]
    new = w.pick_weighted(candidates(w, post))
    if new is None:                       # 鎮上挑不出人：空缺照舊，明天再說
        w.flags["_vacancy"][post] = v
        return
    spec = _founder_spec(post)
    o, n = w.npcs.get(old), w.npcs[new]
    n["role"] = TITLE[post]
    n["work"] = spec["work"]
    n["schedule"] = list(spec["schedule"])
    n["income"] = spec.get("income", 0)
    n["wage_from"], n["wage"] = None, 0
    surname = n["name"][0]
    if CALL_SUFFIX[post] and n["call"] == n["name"]:
        n["call"] = surname + CALL_SUFFIX[post]
    for a in (ALIAS[post], n["call"]):
        if a not in n["aliases"]:
            n["aliases"].append(a)
    if o:
        o["role"] = FORMER[post]
        o["income"] = 0
        o["work"] = "street"
        if o["home"] == spec["home"]:      # 住在巡檢所裡的人，差事沒了就得搬出去
            o["home"] = "temple"
        o["schedule"] = [o["home"], "street", "tavern", "street", "tavern", o["home"]]
        if o["call"].endswith(ALIAS[post]):
            o["call"] = o["name"]
        o["aliases"] = [a for a in o["aliases"] if a != ALIAS[post]]
    w.flags.setdefault("_office", {})[post] = new
    days = w.day - v["day"]
    did = w.add_fact("officer_appointed", {"who": new, "former": old}, place="yamen",
                     data={"post": post, "days": days}, importance=3,
                     known_by=[x for x in (new, old, *patrol(w)) if x in w.npcs])
    w.flags.setdefault("_town_news", []).append(did)
    w.flags.setdefault("_vacancy_days", []).append(days)
    w.bump("office_appointed")
