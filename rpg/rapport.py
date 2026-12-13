"""玩家對身邊的人的「交情」——全部是玩家自己這一側的認知：

- 熟識（acquaint）：你跟這個人來往過多少回、哪幾天見過面聊過。這是你自己記得的事，不是對方心裡的數字。
- 印象（impression）：你最後一次親眼感覺到的對方態度（`mind.shown_attitude`，對方表現出來的樣子，不是心裡話），
  以及你察覺到的變化（熱絡了些／冷淡了些）。人不在眼前時，印象停在上次見到的樣子——遠方的人怎麼想你，你不會知道。

只在玩家做完一件事之後更新（`player.after_action`），畫面投影（`view.py`）只讀，看一眼不會讓世界不一樣。
"""

from __future__ import annotations

from . import mind, sim, speech
from .content import text as T


def acquaint(p: dict) -> dict:
    return p.setdefault("acquaint", {})


def impressions(p: dict) -> dict:
    return p.setdefault("impression", {})


FOOTPRINT_TIERS = {"打過幾次交道": "跟{n}打過幾次交道了。", "算是熟人": "跟{n}算是熟人了。", "老相識了": "跟{n}成了老相識。"}


def note_exchange(w, nid: str):
    """跟某人說了一回話（開口打招呼、聊天、問事、交易……每一來一往算一回）。熟到新的一層，記進足跡。"""
    before = familiarity_word(w.player, nid)
    a = acquaint(w.player).setdefault(nid, {"talks": 0, "days": 0, "last_day": None})
    a["talks"] += 1
    if a["last_day"] != w.day:
        a["days"] += 1
        a["last_day"] = w.day
    now = familiarity_word(w.player, nid)
    if now != before and now in FOOTPRINT_TIERS and nid in w.npcs:
        from .player import footprint

        footprint(w, FOOTPRINT_TIERS[now].format(n=w.name(nid)), key=f"fam:{nid}:{now}")


def familiarity_word(p: dict, nid: str) -> str:
    a = acquaint(p).get(nid)
    talks, days = (a["talks"], a["days"]) if a else (0, 0)
    if days >= 8 and talks >= 24:
        return "老相識了"
    if days >= 4 and talks >= 12:
        return "算是熟人"
    if days >= 2 and talks >= 5:
        return "打過幾次交道"
    if talks >= 3:
        return "說過幾句話"
    return "才剛認識"


def observe(w, nid: str, announce: bool = False):
    """玩家親眼感覺到某人此刻對自己的態度。態度的分級變了就記下來；announce 時在故事裡寫一句（只寫看得到的變化）。"""
    band = T.attitude_band(mind.shown_attitude(w, nid))
    imp = impressions(w.player)
    old = imp.get(nid)
    if old is None:
        imp[nid] = {"band": band, "day": w.day, "change": None}
        return
    if band == old["band"]:
        return
    warmer = band > old["band"]
    imp[nid] = {"band": band, "day": w.day, "change": {"dir": "warmer" if warmer else "cooler", "day": w.day}}
    if announce:
        tpl = speech.pick(w, "_rapport", T.RAPPORT_SHIFT["warmer" if warmer else "cooler"])
        sim.beat(w, "rapport", tpl.format(n=w.name(nid)))


def after_action(w, partners: set[str]):
    """一回合結束：跟你說過話的人，你感覺得到態度有沒有變（會寫出來）；在眼前的熟人，印象默默更新。"""
    p = w.player
    for nid in sorted(partners):
        if nid in w.npcs and nid in p["met"]:
            observe(w, nid, announce=True)
    for nid in w.present_npcs(p["location"]):
        if nid in p["met"] and nid not in partners:
            observe(w, nid)


def shown(w, nid: str) -> dict:
    """人物頁用：你記得的熟識程度、你上次感覺到的態度、你察覺過的最近一次變化。"""
    p = w.player
    imp = impressions(p).get(nid)
    band = imp["band"] if imp else T.attitude_band(0)
    ch = imp.get("change") if imp else None
    return {
        "familiarity": familiarity_word(p, nid),
        "attitude": T.ATTITUDE_BANDS[band][1],
        "change": (f"第{w.display_day(ch['day'])}日起，{T.RAPPORT_TREND[ch['dir']]}") if ch else None,
    }
