"""立場與經歷：一個人跟當事人有什麼利害，以及經歷過的事怎麼改寫一個人的傾向。

兩件事都是白盒，而且只讀這個人「自己知道」的東西（自己欠誰的錢、自己記的仇、自己聽說誰幫過自己），不讀真相。

1. 立場（stance）——傳聞往哪個方向走樣：
   欠當事人錢、跟當事人有仇的人，轉述時會把當事人的事說重（加重）；
   受過當事人恩惠、跟當事人交好的人，會說輕（淡化）；
   膽小或想巴結的人，碰上有權勢的當事人，會替他開脫。
   走樣的版本是一條 truth=False 的傳聞事實（rumor_of 指回原始事實），data["slant"] 記方向。
   同一件事經不同的人傳開，玩家拿到的幾個版本差在哪個方向，就能反推講的人站在哪一邊。

2. 經歷（outlook）——同樣性格的人，經歷不同，後來就不一樣：
   被偷過的人變得多疑、不太肯借錢；落難時被拉過一把的人，往後更肯幫人、借錢給人；
   被冤枉過、平白被抓過的人，不再信官府。
   改變記在 npc["outlook"]（幾個傾向的偏移量，有上下限）與 npc["outlook_log"]（哪一天、因為哪件事、改了什麼）。
   行為權重（behaviors.py）讀這些偏移量；性格數值（traits）本身不動。
"""

from __future__ import annotations

from . import office

# ---------------------------------------------------------------- 立場：傳話的人跟當事人的利害
SLANTABLE = {"theft": "thief", "caught_stealing": "thief", "fight": "attacker", "debt_beating": "attacker",
             "gamble_loss": "who"}

# 誰幫過誰：（幫的人的角色, 被幫的人的角色）
FAVOR_TYPES = {"help_money": ("giver", "receiver"), "medicine": ("giver", "receiver"),
               "debt_paid_by": ("payer", "debtor"), "rescue": ("helper", "target"),
               "persuade": ("helper", "target"),
               "thief_stopped": ("helper", "target"), "collapse": ("helper", "who"), "reunited": ("helper", "who"), "debt_forgiven": ("lender", "borrower")}

GUARDS = ("zhao", "xiaoli")


def subject_of(f: dict) -> str | None:
    role = SLANTABLE.get(f["type"])
    return f["roles"].get(role) if role else None


def owes(w, who: str, subject: str) -> bool:
    return any(ln["lender"] == subject for ln in w.open_loans(borrower=who))


def favored_by(w, who: str, subject: str) -> bool:
    """who 知道 subject 幫過自己（或自己的家人）。"""
    fam = set(w.family_of(who)) | {who}
    for fid in w.ent(who)["knows"]:
        f = w.facts.get(fid)
        roles = FAVOR_TYPES.get(f["type"]) if f else None
        if roles and f["roles"].get(roles[0]) == subject and f["roles"].get(roles[1]) in fam:
            return True
    return False


def powerful(w, who: str, subject: str) -> bool:
    """在 who 眼裡，subject 是不是惹不起的人：吃公家飯的、放債的、名下產業多的。"""
    if subject in office.patrol(w):
        return True
    if sum(1 for p in w.properties.values() if p["owner"] == subject) >= 2:
        return True
    for fid in w.ent(who)["knows"]:
        f = w.facts.get(fid)
        if f and f["type"] == "loan" and f["roles"].get("lender") == subject and f["roles"].get("borrower") != who:
            return True
    return False


def stance(w, teller: str, subject: str | None) -> tuple[int, str] | None:
    """teller 對 subject 的利害：回傳 (分數, 主因)。分數正＝想把他的事說重，負＝想說輕；|分數|<2 就沒有明顯的立場。
    主因：debt 欠他錢、grudge 有仇、favor 受過他恩惠、fond 交情好、power 想巴結有權勢的人。"""
    if teller not in w.npcs or not subject or subject == teller or (subject not in w.npcs and subject != "player"):
        return None
    t = w.npcs[teller]
    op = w.opinion(teller, subject)
    blame = t["blame"].get(subject, 0)
    parts: list[tuple[str, int]] = []
    in_debt = owes(w, teller, subject)
    if in_debt:
        parts.append(("debt", 3))
    if blame >= 30:
        parts.append(("grudge", 3))
    elif op <= -40:
        parts.append(("grudge", 2))
    if favored_by(w, teller, subject):
        parts.append(("favor", -3))
    elif op >= 50:
        parts.append(("fond", -2))
    if (t["traits"]["courage"] <= 5 or t["traits"]["greed"] >= 6) and op > -30 and blame < 30 and \
            powerful(w, teller, subject):
        parts.append(("power", -2))
    score = sum(v for _, v in parts)
    if abs(score) < 2:
        return None
    same = [(k, v) for k, v in parts if (v > 0) == (score > 0)]
    reason = max(same, key=lambda kv: abs(kv[1]))[0]
    return score, reason


def direction(score: int, reason: str) -> str:
    if score > 0:
        return "harsh"
    return "shield" if reason == "power" else "soft"


def slant_chance(w, teller: str, score: int) -> float:
    """有立場不代表一定會說歪：立場越強、人越不老實，越容易。"""
    return 10 + abs(score) * 6 + (10 - w.npcs[teller]["traits"]["honesty"]) * 4


def slanted_data(w, f: dict, how: str) -> dict:
    """依方向改寫版本裡聽得到的細節（錢數）。改寫相對於原始事實有上下限，傳得再遠也不會離譜到幾十倍。"""
    d = dict(f["data"])
    d["slant"] = how
    amt = d.get("amount")
    if isinstance(amt, int) and amt > 0:
        root = w.root_fact(f["id"])["data"].get("amount", amt) or amt
        if how == "harsh":
            new = -(-amt * 8 // 5)                   # 多報六成
            new = ((new + 4) // 5) * 5 if new >= 10 else new
            d["amount"] = min(max(amt + 1, new), max(root * 3, amt))
        else:
            new = amt // 2
            new = (new // 5) * 5 if new >= 10 else new
            d["amount"] = max(1, max(new, root // 4))
    return d


# ---------------------------------------------------------------- 經歷：改寫一個人的傾向
LEANS = ("wary", "open", "law")     # 多疑、肯幫人借錢、信官府
LEAN_CAP = 6
LOG_KEEP = 20
REPEAT_DAYS = 7


def outlook(n: dict) -> dict:
    return n.get("outlook") or {}


def lean(n: dict, key: str) -> int:
    return int(outlook(n).get(key, 0))


def lessons(w, who: str, f: dict) -> tuple[str, list[tuple[str, int]]] | None:
    """一件事對 who 是什麼樣的經歷：回傳 (原因代號, [(傾向, 改變量)])。只看 who 自己在這件事裡的位置。"""
    t, r = f["type"], f["roles"]
    if t in ("theft", "theft_report", "caught_stealing") and r.get("victim") == who:
        return "robbed", [("wary", 2), ("open", -1)]
    if t in ("fight", "debt_beating") and r.get("victim") == who:
        return "beaten", [("wary", 1)]
    roles = FAVOR_TYPES.get(t)
    if roles and r.get(roles[1]) == who and r.get(roles[0]) not in (None, who):
        return "helped", [("open", 2), ("wary", -1)]
    if t == "accusation" and r.get("accused") == who:
        crime = w.facts.get(f["data"].get("crime"))
        did_it = crime is not None and who in (crime["roles"].get("thief"), crime["data"].get("thief"))
        if not did_it:     # 自己有沒有做，自己最清楚
            return "wronged", [("law", -1), ("wary", 1)]
    if t == "arrest" and r.get("suspect") == who:
        crime = w.facts.get(f["causes"][0]) if f.get("causes") else None
        did_it = crime is not None and who in (w.culprit_of(crime), crime["roles"].get("actor"), crime["data"].get("thief"))
        if not did_it:
            return "jailed_wrong", [("law", -3)]
    if t == "fled":
        for ln in w.loans.values():
            if ln["borrower"] == r.get("who") and ln["lender"] == who:
                return "burned", [("open", -2)]
    if t == "loan_repaid" and r.get("lender") == who and any(
            ln["lender"] == who and ln["borrower"] == r.get("borrower") and ln["due_amount"] <= ln["principal"]
            for ln in w.loans.values()):
        return "repaid", [("open", 1)]          # 只算講交情的借款；放債收利息的人，還錢是生意
    return None


def experience(w, who: str, fid: str):
    """who 得知 fid 之後：如果這是自己的切身經歷，改寫傾向並記下來。同一件事（含它的各種傳聞版本）只算一次。"""
    if who not in w.npcs:
        return
    f = w.facts.get(fid)
    if not f:
        return
    got = lessons(w, who, f)
    if not got:
        return
    why, changes = got
    n = w.npcs[who]
    root = w.root_fact(fid)["id"]
    crime = f["data"].get("crime")
    log = n.setdefault("outlook_log", [])
    keys = {root, crime} - {None}
    if any(keys & {e["root"], e.get("crime")} for e in log):
        return
    if any(e["why"] == why and w.day - e["day"] < REPEAT_DAYS for e in log):
        return      # 同一種經歷接連發生，頭一回改得最多；幾天內再來一次，人已經是那個樣子了
    ol = n.setdefault("outlook", {})
    applied = []
    for key, delta in changes:
        before = ol.get(key, 0)
        ol[key] = max(-LEAN_CAP, min(LEAN_CAP, before + delta))
        if ol[key] != before:
            applied.append([key, ol[key] - before])
    log.append({"day": w.day, "fact": fid, "root": root, **({"crime": crime} if crime else {}), "why": why,
                "change": applied})
    del log[:-LOG_KEEP]
    w.bump("outlook_shift")
    w.bump(f"outlook:{why}")


def last_reason(n: dict, key: str, sign: int) -> dict | None:
    """最近一次讓 key 往 sign 方向走的經歷。"""
    for e in reversed(n.get("outlook_log", [])):
        if any(k == key and (d > 0) == (sign > 0) for k, d in e["change"]):
            return e
    return None


def describe(n: dict) -> str:
    """開發者看的：這個人的傾向被經歷改成了什麼樣子（玩家介面不用）。"""
    ol = outlook(n)
    if not ol:
        return "（沒有改變）"
    names = {"wary": "多疑", "open": "肯幫人", "law": "信官府"}
    return "、".join(f"{names[k]}{v:+d}" for k, v in ol.items() if v)
