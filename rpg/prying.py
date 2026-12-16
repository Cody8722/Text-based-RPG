"""打聽的社交成本：打聽是一件會被人看在眼裡的事。

- 打聽熱度只算「今天」：今天向誰打聽過幾個人、今天打聽過誰幾次、今天一共問了幾回（玩家自己的行為紀錄）。
- 同一個人今天被你問到第三個人，會反問你的來意；再問下去就敷衍你，交情也薄了一點。
- 一天裡到處打聽同一個人，或整體打聽得太兇：這件事本身會成為街坊的話題（一條「打聽」的事實），
  隔天清晨全鎮都在說；被打聽的人聽到了，會對你起戒心，見面時當面問你。
全部是固定門檻的白盒規則，不擲骰；措辭用文字專用亂數。
"""

from __future__ import annotations

from . import sim, speech
from .content import text as T

ASK_SAME_NPC = 3        # 今天向同一個人打聽到第幾個人，對方開始反問
ASK_SAME_NPC_STONEWALL = 4   # 到第幾個人，對方乾脆敷衍
ABOUT_SPREAD = 3        # 今天向幾個不同的人打聽同一個人，這件事會被傳開
TOTAL_SPREAD = 8        # 今天一共打聽了幾回，這件事會被傳開（傳的是你問得最多的那個人）
SPREAD_PER_DAY = 2      # 一天最多傳開幾個「你在打聽誰」
WARY_DAYS = 5           # 被打聽的人聽說之後，戒心維持幾天

QUESTION = ["{n}停下手上的事，看了你一眼：「你打聽這麼多人做什麼？」",
            "{n}眯起眼睛：「你一個外地人，怎麼對誰都這麼有興趣？」",
            "{n}把聲音壓低：「先是這個、又是那個……你到底想知道什麼？」"]
STONEWALL = ["{n}擺擺手：「我什麼都不知道。你問別人去。」", "{n}轉過身去，擺明了不想再答。",
             "{n}乾笑兩聲：「我哪知道那麼多。」"]
WARY_FACE = ["{n}一看是你，臉上的笑收了收：「聽說你一直在打聽我？有什麼話，當面問。」",
             "{n}盯著你：「到處問我的事，是想做什麼？」"]


def _say(w, nid, text):
    sim.beat(w, "speech", text, None)
    w.feed[-1]["speaker"] = nid


def heat(w) -> dict:
    """今天的打聽紀錄（過了一天就重新算）。"""
    p = w.player
    h = p.get("inquiry")
    if not h or h.get("day") != w.day:
        h = p["inquiry"] = {"day": w.day, "by": {}, "about": {}, "total": 0, "spread": []}
    return h


def on_ask(w, nid: str, ref: str) -> str:
    """玩家向 nid 打聽 ref（這場談話裡第一次問這個人）。回傳 "ok"／"question"（照答，但反問你）／"stonewall"（敷衍）。"""
    h = heat(w)
    h["by"][nid] = h["by"].get(nid, 0) + 1
    h["about"].setdefault(ref, [])
    if nid not in h["about"][ref]:
        h["about"][ref].append(nid)
    h["total"] += 1
    asked_here = h["by"][nid]
    mood = "ok"
    if asked_here >= ASK_SAME_NPC_STONEWALL:
        mood = "stonewall"
        w.adjust_opinion(nid, "player", -3)
        _say(w, nid, T.fill(speech.pick(w, nid, STONEWALL), n=w.name(nid)))
        from . import rapport

        rapport.brushed_off(w, nid, "stonewall")     # 跟其他拒答一樣留痕：對方臉色、你的人物頁
    elif asked_here >= ASK_SAME_NPC:
        mood = "question"
        w.adjust_opinion(nid, "player", -2)
        _say(w, nid, T.fill(speech.pick(w, nid, QUESTION), n=w.name(nid)))
    _maybe_spread(w, h)
    return mood


def _maybe_spread(w, h: dict):
    about = h["about"]
    if len(h["spread"]) >= SPREAD_PER_DAY:
        return
    target = None
    for ref, askers in about.items():
        if len(askers) >= ABOUT_SPREAD and ref not in h["spread"]:
            target = ref
            break
    if target is None and h["total"] >= TOTAL_SPREAD and not h["spread"]:
        target = max(about, key=lambda r: (len(about[r]), r))
    if target is None or target not in w.npcs:
        return
    h["spread"].append(target)
    askers = sorted({a for xs in about.values() for a in xs if a in w.npcs and w.active(a) and a != target})
    fid = w.add_fact("prying", {"pryer": "player", "about": target}, place=w.player["location"],
                     data={"askers": len(askers)}, secrecy="public", importance=2, log=False, known_by=askers)
    w.flags.setdefault("_town_news", []).append(fid)


def react(w, who: str, fid: str) -> bool:
    f = w.facts[fid]
    if f["type"] != "prying":
        return False
    if who == f["roles"].get("about"):
        w.adjust_opinion(who, "player", -8)
        w.npcs[who]["wary_of_player"] = w.day + WARY_DAYS
    return True


def wary(w, nid: str) -> bool:
    return w.npcs[nid].get("wary_of_player", 0) >= w.day


def share_penalty(w, nid: str) -> int:
    """對你起了戒心的人，話少說一點。"""
    return 25 if wary(w, nid) else 0


HEARD = ["{n}打量了你一眼：「聽說你到處在打聽{a}？」", "{n}：「街上都在說，有個外地人一直在問{a}的事。」"]


def remark(w, nid: str) -> str | None:
    """被打聽的人當面問你；聽說你到處打聽的人，有時會說一句。每件事只提一次。"""
    n = w.npcs[nid]
    done = w.text.setdefault("remarked", {}).setdefault(nid, {})
    mine = sorted(reversed(list(n["knows"])), key=lambda x: 0 if (w.facts.get(x) or {}).get("roles", {}).get("about") == nid else 1)
    for fid in mine:
        f = w.facts.get(fid)
        if not f or f["type"] != "prying" or done.get(f"fact:{fid}") or f["day"] < w.day - 5:
            continue
        done[f"fact:{fid}"] = 1
        about = f["roles"].get("about")
        if about == nid:
            return T.fill(speech.pick(w, nid, WARY_FACE), n=w.name(nid))
        if speech.chance(w, nid, 30 + n["traits"]["gossip"] * 5):
            return T.fill(speech.pick(w, nid, HEARD), n=w.name(nid), a=w.name(about))
    return None
