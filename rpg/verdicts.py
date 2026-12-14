"""誤判成為玩法：見聞錄上的「已證實／已推翻」，只來自玩家自己得知真相的途徑。

玩家得知真相只有兩條路（都是玩家自己知道的事，不讀事實的真假、也不讀事實之間的隱藏關聯）：
  1. 聽說（或親身經歷）案子破了：賊被抓、贓款從身上搜出來（`case_solved`，由世界在抓對人時才產生）。
  2. 親眼看見事情發生（知識來源是 witness）。
拿這件「定論」去對玩家聽過的說法——只比玩家聽得到的特徵：哪一類事、誰丟了錢、多少錢、在哪裡、說的是誰做的。
說法裡做的人跟定論一樣：已證實；不一樣：已推翻。兩件真的不同、聽起來卻一模一樣的事，玩家本來就分不出來，這裡也一樣。

定論出現時，回顧玩家當時的判斷：自己跟捕頭指認過誰、在見聞錄上標過「我信／我不信」——只用來寫回顧的句子，
不改變任何結果（記號仍然沒有任何規則讀它來決定世界）。判定記在玩家腦中（`player.mind.verdicts`）。
"""

from __future__ import annotations

from . import mind, sim, speech
from .content import text as T

CLAIM_TYPES = ("theft", "caught_stealing", "accusation")
ACCUSATION_WINDOW = 12      # 定論之前幾天內的指控，才算在講同一件失竊


def _m(w) -> dict:
    return mind.mind(w.player)


def verdict_of(w, fid: str) -> dict | None:
    return w.player.get("mind", {}).get("verdicts", {}).get(fid)


def is_settler(w, fid: str) -> bool:
    f = w.facts.get(fid)
    info = w.player["knows"].get(fid)
    if not f or not info:
        return False
    if f["type"] == "case_solved":
        return True
    return f["type"] in ("theft", "caught_stealing") and info.get("src") == "witness"


def _signature(f: dict) -> tuple:
    others = tuple(sorted((k, v) for k, v in f["roles"].items() if k not in ("thief", "attacker", "culprit", "accused")))
    return (f["type"], f["place"], others, f["data"].get("amount"))


def judge(w, settler: dict, claim: dict) -> str | None:
    """拿一件定論對一個說法。只用玩家聽得到的特徵。"""
    if claim["id"] == settler["id"]:
        return None
    victim = settler["roles"].get("victim")
    thief = settler["roles"].get("thief")
    if claim["roles"].get("victim") != victim:
        return None
    if claim["type"] == "accusation":
        if settler["type"] == "case_solved":      # 案子破之前那段日子裡的指控
            near = settler["day"] - ACCUSATION_WINDOW <= claim["day"] <= settler["day"]
        else:                                      # 親眼看見之後那段日子裡的指控
            near = settler["day"] <= claim["day"] <= settler["day"] + ACCUSATION_WINDOW
        if not near:
            return None
        actor = claim["roles"].get("accused")
    else:
        if settler["type"] == "case_solved":
            amt = settler["data"].get("amount")
            if amt:
                if claim["type"] != "theft" or claim["data"].get("amount") != amt:
                    return None
            elif claim["type"] != "caught_stealing":
                return None
        elif _signature(claim) != _signature(settler):
            return None
        actor = mind.believed_actor(w, "player", claim["id"])
    if not actor:
        return None
    return "confirmed" if actor == thief else "overturned"


def on_player_learn(w, fid: str):
    """玩家剛知道一件事：是定論，就回頭對一遍聽過的說法；是新的說法，就對一遍已經知道的定論。"""
    f = w.facts.get(fid)
    if not f or fid not in w.player["knows"]:
        return
    m = _m(w)
    verdicts = m.setdefault("verdicts", {})
    settlers = m.setdefault("settlers", [])
    if is_settler(w, fid):
        if fid in settlers:
            return
        settlers.append(fid)
        changed = []
        for cid in list(w.player["knows"]):
            c = w.facts.get(cid)
            if not c or c["type"] not in CLAIM_TYPES or cid in verdicts or is_settler(w, cid):
                continue
            st = judge(w, f, c)
            if st:
                verdicts[cid] = {"status": st, "by": fid, "day": w.day}
                changed.append(cid)
        if changed:
            recall(w, fid, changed)
        return
    if f["type"] in CLAIM_TYPES and fid not in verdicts:
        for sid in settlers:
            s = w.facts.get(sid)
            st = judge(w, s, f) if s else None
            if st:
                verdicts[fid] = {"status": st, "by": sid, "day": w.day}
                if f["roles"].get("accuser") != "player":
                    who = T._n(w, f["roles"].get("thief") or f["roles"].get("accused"))
                    sim.beat(w, "recall", f"（你記得，這件事後來已經有了下文——說是{who}，"
                                          f"{'跟你知道的對得上' if st == 'confirmed' else '跟你知道的對不上'}。）")
                break


# ---------------------------------------------------------------- 回顧
BELIEF = {
    ("believe", "confirmed"): "你當時信了，沒信錯。",
    ("believe", "overturned"): "你當時信了——原來不是這樣。",
    ("doubt", "overturned"): "你當時就不信，果然。",
    ("doubt", "confirmed"): "你當時不信，結果是真的。",
    (None, "confirmed"): "這話說對了。",
    (None, "overturned"): "原來不是這樣。",
}
LEADS = ["你想起先前的那些說法。", "這下，先前那些說法有了著落。"]
RECALL_LIMIT = 3


def _mark_of(w, fid: str) -> str | None:
    from .view import journal_marks

    marks = journal_marks(w)
    key = speech.story_key(w.facts[fid])
    for f in speech.story_facts(w, "player", key):
        mk = marks.get(f["id"])
        if mk and mk.get("mark"):
            return mk["mark"]
    return None


def _src_phrase(w, fid: str) -> str:
    src = w.player["knows"].get(fid, {}).get("src")
    if src in w.npcs:
        return f"聽{T.known_label(w, src)}說"      # 只聽過聲音、沒對上名字的人，照玩家記得的叫
    if src == "town":
        return "聽街坊傳"
    if src == "witness":
        return "親眼看見"
    return "聽說"


def recall(w, settler_id: str, changed: list[str]):
    s = w.facts[settler_id]
    victim = T._n(w, s["roles"].get("victim"))
    lines = []
    own = [c for c in changed if w.facts[c]["type"] == "accusation" and w.facts[c]["roles"].get("accuser") == "player"]
    heard = [c for c in changed if c not in own]
    right = [w.name(w.facts[c]["roles"].get("accused")) for c in own if verdict_of(w, c)["status"] == "confirmed"]
    wronged = [w.name(w.facts[c]["roles"].get("accused")) for c in own if verdict_of(w, c)["status"] == "overturned"]
    if own:
        first = min(w.facts[c]["day"] for c in own)
        when = f"第{w.display_day(first)}日" if w.display_day(first) >= 1 else "先前"
        said = "、".join(right + wronged)
        verdict = []
        if wronged:
            verdict.append(f"原來你冤枉了{'、'.join(wronged)}" if len(wronged) == 1 else f"{'、'.join(wronged)}都是被你冤枉的")
        if right:
            verdict.append(f"說是{right[0]}那一回，你沒看錯" if wronged else "你沒看錯")
        lines.append(f"{when}你跟捕頭說，偷{victim}錢的是{said}——{'；'.join(verdict)}。")
    shown = sorted(heard, key=lambda x: (w.facts[x]["day"], x))[:max(1, RECALL_LIMIT - len(lines))]
    for cid in shown:
        c = w.facts[cid]
        a = T._n(w, mind.believed_actor(w, "player", cid) if c["type"] != "accusation" else c["roles"].get("accused"))
        st = verdict_of(w, cid)["status"]
        day = w.display_day(w.player["knows"][cid].get("day", c["day"]))
        when = f"第{day}日" if day >= 1 else "你來之前"
        lines.append(f"{when}{_src_phrase(w, cid)}，偷{victim}錢的是{a}。{BELIEF[(_mark_of(w, cid), st)]}")
    if len(heard) > len(shown):
        lines.append("還有幾條聽來的說法，也跟著有了著落。")
    if wronged:
        lines.append(f"{'、'.join(wronged)}那邊，只怕已經記下這筆帳了。")
    if lines:
        sim.beat(w, "recall", speech.pick(w, "_recall", LEADS) + "".join(lines))


# ---------------------------------------------------------------- 見聞錄用
def entry_verdict(w, facts: list[dict]) -> dict:
    """見聞錄一條（一件事）的判定：取這件事裡最新一條有判定的說法。"""
    for f in reversed(facts):
        v = verdict_of(w, f["id"])
        if v:
            s = w.facts.get(v["by"])
            how = "你親眼看見" if s and w.player["knows"].get(s["id"], {}).get("src") == "witness" else "得知"
            note = f"第{w.display_day(v['day'])}日{how}：{T.fact_text(w, s)}" if s else None
            return {"verdict": v["status"], **({"verdict_note": note} if note else {})}
    return {}


def source_record(w, src: str) -> str | None:
    """某個人跟你說過的事，後來對得上幾件、對不上幾件——玩家自己記得的帳。"""
    if src not in w.npcs:
        return None
    vs = w.player.get("mind", {}).get("verdicts", {})
    ok = bad = 0
    for fid, v in vs.items():
        if w.player["knows"].get(fid, {}).get("src") == src:
            if v["status"] == "confirmed":
                ok += 1
            else:
                bad += 1
    if not ok and not bad:
        return None
    return f"{w.name(src)}說過的事，後來證實{ok}件、推翻{bad}件"
