"""承諾：說出口的承諾會被記住——內容、對象、期限、當時誰在旁邊。

玩家這邊：對方跟你說了難處（或家裡有人病著、正在傷心）時，你可以答應「明天再來看看」或「幫忙想辦法」。
  - 答應的當下就是一條事實（對方知道，旁邊聽見的人也知道），記在你的足跡裡、行囊的「你答應過的事」裡。
  - 做到了（照約定那天來看他；期限內接濟、送藥、替他還債、替他或家人治病）：一條「說到做到」的事實，對方記你的好。
  - 期限過了沒做到：一條「答應了沒做到」的事實，對方記你的帳，見面會當面提；在旁邊聽見過的人也會知道，話會傳開。
別人那邊（同一套規則）：借了錢、說好日子要還，到期沒還，就是一件「答應了沒做到」的事，
債主記著，街坊聽到也會看輕他；欠你錢的人到期沒還，你自己當然知道。
結果全由白盒規則決定（日子到了沒、做了沒），不擲骰。
"""

from __future__ import annotations

from . import sim, speech
from .content import text as T

KINDS = {
    "visit": {"label": "答應{n}明天再來看看", "what": "隔天再來探望", "days": 1},
    "help": {"label": "答應幫{n}想想辦法（三天內）", "what": "三天內幫忙想辦法", "days": 3},
}
HELP_TYPES = ("help_money", "medicine", "debt_paid_by", "act")
KEPT_GAIN, BROKEN_COST, OTHERS_COST = 12, 15, 3

MADE = ["{n}看了你好一會兒：「……那我就等著了。」", "{n}點點頭：「這話我可記下了。」", "{n}愣了一下，低聲說：「你肯這麼說，我心裡就好受多了。」"]
KEPT_VISIT = ["{n}一見是你，眼睛亮了一下：「你真的來了。」", "{n}：「我還以為你隨口說說的。」說著，臉上有了點笑意。"]
KEPT_HELP = ["{n}：「你說到做到。這份情，我記著。」", "{n}握了握你的手：「說要幫，你真的幫了。」"]
BROKEN_FACE = ["{n}看見你，臉色淡了下來：「你說過要{what}，結果呢？」",
               "{n}別過臉去：「說好的{what}——算了，我本來也沒指望。」"]
BROKEN_HEARD = ["{n}看了你一眼：「聽說你答應了{p}的事，沒做到？」", "{n}語氣平平：「答應人家的事，總得算數吧。」"]


def _say(w, nid, text):
    sim.beat(w, "speech", text, None)
    w.feed[-1]["speaker"] = nid


def book(w) -> dict:
    return w.player.setdefault("promises", {})


def open_to(w, nid: str) -> list[dict]:
    return [p for p in w.player.get("promises", {}).values() if p["to"] == nid and p["status"] == "open"]


def troubled(w, nid: str) -> bool:
    """對方這時候需不需要人幫——玩家看得出來或聽他說過的：病著、家裡有人臥床、正在傷心、親口說過的難處。"""
    n = w.npcs[nid]
    p = w.player
    if n.get("bedridden") or n["condition"] != "healthy" or n.get("grief_until", 0) >= w.day:
        return True
    if any(w.npcs[f].get("bedridden") for f in w.family_of(nid)):
        return True
    for fid in (n.get("need_fact") or {}).values():
        if fid in p["knows"]:
            return True
    return False


def offers(w, nid: str) -> list[tuple[str, str]]:
    n = w.npcs[nid]
    if n["status"] != "normal" or open_to(w, nid) or not troubled(w, nid):
        return []
    return [(f"promise:{k}", T.fill(spec["label"], n=w.name(nid))) for k, spec in KINDS.items()]


def make(w, nid: str, kind: str):
    from .player import deed

    spec = KINDS.get(kind)
    if not spec or open_to(w, nid):
        return
    loc = w.player["location"]
    witnesses = sim.witnesses_at(w, loc, exclude=(nid, "player"), notice_pct=50)
    present = [x for x in w.present_npcs(loc) if x != nid]     # 玩家看得到誰在旁邊（不知道誰聽進去了）
    due = w.day + spec["days"]
    fid = w.add_fact("promise", {"promiser": "player", "promisee": nid}, place=loc,
                     data={"kind": kind, "what": spec["what"], "due": due}, secrecy="private", importance=2,
                     log=False, known_by=[nid], witnesses=witnesses)
    deed(w, fid)
    book(w)[fid] = {"fact": fid, "to": nid, "kind": kind, "what": spec["what"], "made": w.day, "due": due,
                    "status": "open", "witnesses": witnesses, "present": present}
    w.adjust_opinion(nid, "player", 3)
    _say(w, nid, T.fill(speech.pick(w, nid, MADE), n=w.name(nid)))


def _settle(w, pr: dict, ok: bool):
    from .player import deed

    pr["status"] = "kept" if ok else "broken"
    nid = pr["to"]
    know = [x for x in [nid] + pr.get("witnesses", []) if x in w.npcs and w.active(x)]
    fid = w.add_fact("promise_kept" if ok else "promise_broken", {"promiser": "player", "promisee": nid},
                     place=w.player["location"] if ok else None, data={"kind": pr["kind"], "what": pr["what"]},
                     secrecy="private", importance=2 if ok else 3, causes=[pr["fact"]], log=False, known_by=know)
    pr["result"] = fid
    deed(w, fid)
    return fid


def on_talk(w, nid: str):
    """開口跟 nid 說話：今天是約好來看他的日子，就算做到了。"""
    for pr in open_to(w, nid):
        if pr["kind"] == "visit" and pr["due"] == w.day:
            _settle(w, pr, True)
            _say(w, nid, T.fill(speech.pick(w, nid, KEPT_VISIT), n=w.name(nid)))


def on_deed(w, fid: str):
    """玩家做了一件事：是不是兌現了「幫忙想辦法」。"""
    f = w.facts.get(fid)
    if not f or f["type"] not in HELP_TYPES:
        return
    r = f["roles"]
    if f["type"] == "act":
        if r.get("actor") != "player" or "relief" not in f["data"].get("effects", []):
            return
        who = r.get("target")
    else:
        if "player" not in (r.get("giver"), r.get("payer")):
            return
        who = r.get("receiver") or r.get("debtor")
    if not who or who not in w.npcs:
        return
    for pr in list(w.player.get("promises", {}).values()):
        if pr["status"] == "open" and pr["kind"] == "help" and (who == pr["to"] or who in w.family_of(pr["to"])):
            _settle(w, pr, True)
            if w.player.get("talking_to") == pr["to"] or w.npcs[pr["to"]]["location"] == w.player["location"]:
                _say(w, pr["to"], T.fill(speech.pick(w, pr["to"], KEPT_HELP), n=w.name(pr["to"])))


def daily(w):
    """清晨：過了期限還沒做到的承諾，算沒做到。別人借錢到期沒還，也是一樣。"""
    for pr in list(w.player.get("promises", {}).values()):
        if pr["status"] == "open" and pr["due"] < w.day:
            _settle(w, pr, False)
    for ln in w.loans.values():
        if ln["status"] != "open" or ln.get("broken_fact") or w.day <= ln["due_day"] or ln["lender"] == "qian":
            continue
        b, lender = ln["borrower"], ln["lender"]
        if b == "player" or b not in w.npcs:
            continue
        fid = w.add_fact("promise_broken", {"promiser": b, "promisee": lender},
                         data={"kind": "repay", "what": "說好的日子把錢還上"}, secrecy="private", importance=2,
                         causes=[ln.get("fact")], log=False, known_by=[b] + ([lender] if lender != "player" else []))
        ln["broken_fact"] = fid
        if lender == "player":
            w.learn("player", fid, "self")


def react(w, who: str, fid: str) -> bool:
    f = w.facts[fid]
    t = f["type"]
    if t not in ("promise", "promise_kept", "promise_broken"):
        return False
    r = f["roles"]
    promiser, promisee = r.get("promiser"), r.get("promisee")
    if who == promiser:
        return True
    if t == "promise_kept":
        w.adjust_opinion(who, promiser, KEPT_GAIN if who == promisee else OTHERS_COST)
    elif t == "promise_broken":
        if who == promisee:
            if promiser == "player":       # 欠錢不還的帳，債主每天已經在記了（sim.loans_daily）
                w.adjust_opinion(who, promiser, -BROKEN_COST)
                w.stress(who, 5)
        elif w.opinion(who, promiser) < 40:
            w.adjust_opinion(who, promiser, -OTHERS_COST)
    return True


# ---------------------------------------------------------------- 畫面：玩家自己記得自己答應過的事
def shown(w) -> list[dict]:
    p = w.player
    out = []
    for pr in p.get("promises", {}).values():
        if pr["status"] != "open":
            continue
        here = pr.get("present", [])
        names = [w.name(x) for x in here if x in p["met"]]
        strangers = len(here) - len(names)
        if strangers:
            names.append(f"{strangers}個生面孔" if strangers > 1 else "一個生面孔")
        out.append({"to": w.name(pr["to"]), "what": pr["what"], "due_day": w.display_day(pr["due"]),
                    "present": "、".join(names)})
    return out


def remark(w, nid: str) -> str | None:
    """見面時提起承諾：被你失約的人當面問你；聽說你失約的人，有時會說一句。每件事只提一次。"""
    n = w.npcs[nid]
    done = w.text.setdefault("remarked", {}).setdefault(nid, {})
    for fid in reversed(list(n["knows"])):
        f = w.facts.get(fid)
        if not f or f["type"] != "promise_broken" or f["roles"].get("promiser") != "player" or done.get(f"fact:{fid}"):
            continue
        if f["day"] < w.day - 10:
            continue
        done[f"fact:{fid}"] = 1
        if f["roles"].get("promisee") == nid:
            what = f["data"].get("what", "那件事")
            line = speech.pick(w, nid, BROKEN_FACE)
            if "說好的{what}" in line and what.startswith("說好的"):
                what = what[3:]
            return T.fill(line, n=w.name(nid), what=what)
        if speech.chance(w, nid, 35 + n["traits"]["gossip"] * 4):
            return T.fill(speech.pick(w, nid, BROKEN_HEARD), n=w.name(nid), p=w.name(f["roles"].get("promisee")))
    return None
