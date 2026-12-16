"""偷了你錢的人，見了你的面會不會說出口。

- 做了虧心事的人，平常不會跟苦主提這件事（speech.deed_remark 跳過說話者自己下手的事）。
- 可是人心說不準：見面時擲一次骰（夾在 3～97%，看這人老不老實、心軟不軟、對你怎麼看），
  中了就當面招認。每一筆帳只擲一次（`flags["_confess"]` 記著擲過哪些），不是見一次面擲一次。
- 招認是世界層的事：玩家從這個人口中得知「是他拿的」（World.learn，來源是他），
  會進見聞錄、這個人會出現在跟捕頭指認的名單裡。說出口的話一定算數，不會只是一句台詞。
- 擲骰記進隱藏的 `flags["_roll_log"]`（tag "confess"）。
"""

from __future__ import annotations

from . import speech
from .content.text import _loc
from .content import text as T

CONFESS_TYPES = ("theft",)
RECENT_DAYS = 8               # 這麼多天以前的事，見面不會再翻出來


def pct(w, nid: str) -> float:
    """這個人當面招認的機率（%）：老實、心軟、對你有好感的人比較說得出口。"""
    tr = w.npcs[nid]["traits"]
    return tr["honesty"] * 2 + tr["kind"] * 1.5 + max(0, w.opinion(nid, "player")) / 5


def pending(w, nid: str) -> list[dict]:
    """nid 對玩家下過手、玩家還不知道是他、還沒擲過骰的事。"""
    n = w.npcs[nid]
    rolled = w.flags.get("_confess", [])
    p = w.player
    out = []
    for fid in n["knows"]:
        f = w.facts.get(fid)
        if not f or not f["truth"] or f["type"] not in CONFESS_TYPES or fid in rolled or fid in p["knows"]:
            continue
        if f["roles"].get("thief") != nid or f["roles"].get("victim") != "player" or f["day"] < w.day - RECENT_DAYS:
            continue
        out.append(f)
    out.sort(key=lambda f: (f["day"], f["id"]))
    return out


def confession(w, nid: str) -> str | None:
    """見面時呼叫（世界層）。招認了就讓玩家知道這件事，回傳那句話；沒有就回傳 None。"""
    facts = pending(w, nid)
    if not facts:
        return None
    rolled = w.flags.setdefault("_confess", [])
    line = None
    for f in facts:
        rolled.append(f["id"])
        if line is None and w.roll_logged("confess", pct(w, nid), who=nid, fact=f["id"]):
            w.learn("player", f["id"], nid)
            amt = f["data"].get("amount", 0)
            body = T.fill(speech.pick(w, nid, LINES), when=speech.when(w, speech.event_day(w, f)), place=_loc(f["place"]), amt=amt)
            line = f"{w.name(nid)}{speech.pick(w, nid, LOOK)}：「{body}」"
    return line


LOOK = ["避開你的眼睛，聲音壓得很低", "支支吾吾了半天，才擠出一句", "搓著手，臉漲得通紅"]
LINES = ["{when}在{place}，你少的那{amt}文……是我拿的。", "{place}那回的事，是我。那{amt}文……我手癢，對不住。",
         "我憋不住了——{when}{place}，摸你錢袋的是我。"]
