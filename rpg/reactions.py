"""得知一條事實之後的白盒反應。

這是「傳聞會改變世界」的關鍵：NPC 不管聽到的是真相還是走樣的傳聞，都會依自己相信的版本調整好感、
記恨、決定要不要報官。捕頭辦案也只能依據他聽到的東西——所以假消息真的能讓無辜的人被抓。
"""

from __future__ import annotations

from . import office
from . import stance

HARM_TYPES = {"theft", "caught_stealing", "debt_beating", "fight", "accusation", "death"}
# 玩家說出口的話與承諾的後果：各自的模組處理（accuse.py、prying.py、promises.py）
CONSEQUENCE_TYPES = {"denial", "wild_accusations", "accusation_upheld", "false_accusation", "case_solved",
                     "prying", "promise", "promise_kept", "promise_broken", "inquiry_dropped"}


def _victim_of(f):
    r = f["roles"]
    for k in ("victim", "debtor"):
        if k in r:
            return r[k]
    return None


def _cares(w, who, target):
    if who == target:
        return 100
    if who == "player" or target is None:
        return 0
    if target in w.family_of(who):
        return 90
    return max(0, w.opinion(who, target))


HARM_EFFECTS = {"pain", "collapse", "power_loss", "thing_cracked", "thing_shattered", "bleed"}
CURIOUS_DOMAINS = {"acoustics", "cultivation", "neigong", "physics", "mystic"}


def on_learn_act(w, who: str, fid: str, src: str):
    """自由行動造成的事：每個人只依自己的版本（view）反應——不知道是誰做的，就只能記著、去報官、去打聽。"""
    from . import mind

    n = w.npcs[who]
    f = w.facts[fid]
    v = n["knows"][fid].get("view") or {}
    culprit, victim = v.get("actor"), v.get("host")
    effects = set(v.get("effects", []))
    harmful = bool(effects & HARM_EFFECTS) and victim is not None
    if harmful:
        care = _cares(w, who, victim)
        if culprit and culprit != who:
            w.adjust_opinion(who, culprit, -(6 + care // 4))
            if care >= 60:
                n["blame"][culprit] = min(200, n["blame"].get(culprit, 0) + (45 if victim == who else 30))
                n.setdefault("blame_src", {})[culprit] = fid
        elif care >= 60:
            n.setdefault("mysteries", [])     # 有人傷了自己在乎的人，卻不知道是誰：一個懸著的疑問
            if fid not in n["mysteries"]:
                n["mysteries"].append(fid)
        if victim == who:
            w.stress(who, 15)
        if who != office.captain(w) and (src == "witness" or victim == who or care >= 80):
            n.setdefault("to_report", [])
            if fid not in n["to_report"]:
                n["to_report"].append(fid)
        if CURIOUS_DOMAINS & set(mind.mind(n)["domains"]) and v.get("modality") and who != culprit:
            n.setdefault("curious", [])     # 懂行的人聽到沒見過的手法，會想弄明白
            if fid not in n["curious"]:
                n["curious"].append(fid)
    if "relief" in effects and culprit and culprit != who:
        w.adjust_opinion(who, culprit, 25 if victim == who or victim in w.family_of(who) else 5)
    if who == office.captain(w) and harmful:
        _open_case(w, "act", fid, victim=victim, place=f["place"])


def on_learn(w, who: str, fid: str, src: str):
    f = w.facts[fid]
    t, r = f["type"], f["roles"]
    if who == "player":
        from . import verdicts

        verdicts.on_player_learn(w, fid)
        return
    n = w.npcs[who]
    stance.experience(w, who, fid)     # 切身的經歷會改寫一個人往後的傾向（被偷過的人變多疑……）
    if t == "act":
        return on_learn_act(w, who, fid, src)
    if t in CONSEQUENCE_TYPES or (t == "accusation" and r.get("accuser") == "player"):
        from . import accuse, promises, prying

        if accuse.react(w, who, fid) or prying.react(w, who, fid) or promises.react(w, who, fid):
            if t != "accusation":
                return
            # 玩家的指認：當事人與在乎他的人已經反應完；捕頭照樣把它掛到案子上
            if who == office.captain(w):
                _attach_case(w, who, f, fid)
            return

    culprit = w.culprit_of(f)
    victim = _victim_of(f)
    if t == "accusation":
        culprit, victim = r.get("accused"), r.get("victim")

    if culprit and t in HARM_TYPES and culprit != who:
        care = _cares(w, who, victim)
        hit = 6 + care // 4
        if t == "accusation":
            # 指控的可信度取決於聽的人信不信得過指控的人
            trust = w.opinion(who, r.get("accuser")) if r.get("accuser") not in (None, "player") else 10
            hit = hit // 2 if trust < 20 else hit
        slant = f["data"].get("slant")      # 聽到的是說重了還是說輕了的版本：照自己聽到的版本反應
        if slant == "harsh":
            hit += 4
        elif slant in ("soft", "shield"):
            hit //= 2
        w.adjust_opinion(who, culprit, -hit)
        if care >= 60:
            add = 70 if t == "death" else 45 if victim == who else 30
            n["blame"][culprit] = min(200, n["blame"].get(culprit, 0) + add)
            n.setdefault("blame_src", {})[culprit] = fid
            if victim == who:
                w.stress(who, 12)

    if t == "debt_paid_by":
        if r.get("debtor") == who:
            w.adjust_opinion(who, r.get("payer"), 45)
            w.stress(who, -35)
        else:
            w.adjust_opinion(who, r.get("payer"), 6)
    elif t in ("help_money", "medicine"):
        if r.get("receiver") == who or r.get("receiver") in w.family_of(who):
            w.adjust_opinion(who, r.get("giver"), 25)
        else:
            w.adjust_opinion(who, r.get("giver"), 4)
    elif t == "secret_support":
        ben = r.get("beneficiary")
        if who == ben or ben in w.family_of(who):
            w.adjust_opinion(who, r.get("patron"), 40)
    elif t == "collapse" and r.get("helper"):
        # 當街倒下時有人扶：自己、家人記這份情；旁人只覺得這人心腸不壞
        if r.get("who") == who or r.get("who") in w.family_of(who):
            w.adjust_opinion(who, r.get("helper"), 20)
        else:
            w.adjust_opinion(who, r.get("helper"), 3)
    elif t in ("rescue", "persuade", "thief_stopped"):
        if r.get("target") == who:
            w.adjust_opinion(who, r.get("helper"), 35)
        else:
            w.adjust_opinion(who, r.get("helper"), 5)
            w.adjust_opinion(who, r.get("attacker"), -3)
    elif t == "arrest":
        s = r.get("suspect")
        if s in w.family_of(who) or w.opinion(who, s) >= 50:
            w.adjust_opinion(who, r.get("guard"), -20)
            w.stress(who, 15)
        elif s != who:
            w.adjust_opinion(who, s, -6)
    elif t == "death":
        dead = r.get("who")
        if dead in w.family_of(who):
            w.stress(who, 60)
            n["grief_until"] = w.day + 7
        elif w.opinion(who, dead) >= 40:
            w.stress(who, 20)
    elif t == "smuggling" and who == office.captain(w):
        _open_case(w, "smuggling", fid, victim=None, place=f["place"], suspect_hint=r.get("boatman"))
    elif t == "guard_gambles":
        w.adjust_opinion(who, r.get("who"), -8)
    elif t == "secret_love" and r.get("beloved") == "ayue" and who == "shitou" and r.get("lover") != "shitou":
        w.adjust_opinion(who, r.get("lover"), -30)
    elif t == "fled":
        for ln in w.loans.values():
            if ln["borrower"] == r.get("who") and ln["lender"] == who:
                w.adjust_opinion(who, r.get("who"), -40)

    # 聽信了指控、又本來就看被指控的人不順眼：會想去跟捕頭說
    if t == "accusation" and r.get("accused") not in (None, who) and who != office.captain(w):
        if w.opinion(who, r["accused"]) <= -30 or r.get("victim") == who:
            n.setdefault("to_report", [])
            if fid not in n["to_report"]:
                n["to_report"].append(fid)

    # 自己是被害人或旁觀者：要不要去報官，交給 behaviors 的 report 行為（依老實/恩怨/膽量擲骰）
    if t in ("theft", "caught_stealing", "debt_beating", "fight") and culprit and culprit != who and \
            (src == "witness" or who == victim or _cares(w, who, victim) >= 80):
        n.setdefault("to_report", [])
        if fid not in n["to_report"]:
            n["to_report"].append(fid)

    # 捕頭聽到跟犯罪有關的事，掛到案件上（案件只看他「知道」什麼）
    if who == office.captain(w):
        _attach_case(w, who, f, fid)


def _attach_case(w, who, f, fid):
    victim = _victim_of(f)
    if f["type"] == "accusation":
        victim = f["roles"].get("victim")
    if f["type"] in ("theft", "theft_report", "caught_stealing", "debt_beating", "fight", "accusation", "clue"):
        root = w.root_fact(fid)
        crime_id = f["data"].get("crime") or root["id"]
        from . import sanction

        if crime_id in w.facts and not sanction.handled(w, crime_id):     # 當場扣下、賠過了的，不再立案
            ctype = w.facts[crime_id]["type"]
            if ctype in ("theft", "theft_report", "caught_stealing", "debt_beating", "fight"):
                _open_case(w, ctype, crime_id, victim=victim, place=f["place"])


def _open_case(w, ctype, crime_id, victim=None, place=None, suspect_hint=None):
    for c in w.cases.values():
        if c["crime"] == crime_id:
            return c["id"]
    w.case_seq += 1
    cid = f"C{w.case_seq}"
    crime = w.facts[crime_id]
    true_culprit = w.culprit_of(crime) if crime["truth"] else None
    if crime["type"] == "theft_report":
        true_culprit = crime["data"].get("thief")
    w.cases[cid] = {
        "id": cid,
        "type": ctype,
        "crime": crime_id,
        "victim": victim or crime["roles"].get("victim"),
        "place": place or crime["place"],
        "opened_day": w.day,
        "status": "open",
        "true_culprit": true_culprit or suspect_hint,
        "arrested": None,
    }
    return cid


def suspicion(w, case: dict) -> dict[str, int]:
    """捕頭對一個案件的懷疑分數：只根據他知道的事實（包括走樣的傳聞與不實指控）。"""
    scores: dict[str, int] = {}
    zhao = w.npcs.get(office.captain(w))
    if not zhao:
        return scores
    crime_id = case["crime"]
    for fid, info in zhao["knows"].items():
        f = w.facts.get(fid)
        if not f:
            continue
        related = w.root_fact(fid)["id"] == crime_id or f["data"].get("crime") == crime_id
        if case["type"] == "smuggling" and f["type"] == "smuggling":
            related = True
        if not related:
            continue
        from . import mind

        culprit = mind.believed_actor(w, office.captain(w), fid)     # 捕頭以為是誰，不是真相是誰
        if f["type"] == "smuggling":
            culprit = f["roles"].get("boatman")
        if not culprit or culprit == case.get("victim"):
            continue
        src = info["src"]
        if src == "witness":
            pts = 70
        elif f["type"] == "accusation":
            accuser = f["roles"].get("accuser")
            trust = w.opinion(office.captain(w), accuser) if accuser != "player" else w.opinion(office.captain(w), "player")
            if f["data"].get("speculation"):
                pts = 19 + max(-10, min(15, trust // 3))   # 街坊閒話，捕頭只信三分
            else:
                pts = 30 + max(-20, min(30, trust // 2))
                if accuser == "player":   # 一再改口：後來說的話分量更輕
                    from .accuse import SHIFT_WEIGHT

                    pts -= SHIFT_WEIGHT * f["data"].get("shift", 0)
        elif f["type"] == "clue":
            pts = 35
        else:
            # 轉述：講的人自己有沒有親眼看到，可信度不同
            teller = w.npcs.get(src)
            saw = teller and fid in teller["knows"] and teller["knows"][fid]["src"] in ("witness", "self")
            pts = 55 if saw else 30
            pts += w.opinion(office.captain(w), src) // 5 if src in w.npcs else 0
        scores[culprit] = scores.get(culprit, 0) + pts
    for s in list(scores):
        scores[s] += max(0, -w.opinion(office.captain(w), s)) // 4
    return scores
