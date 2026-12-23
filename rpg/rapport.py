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

        footprint(w, T.fill(FOOTPRINT_TIERS[now], n=w.name(nid)), key=f"fam:{nid}:{now}")


BRUSH = {"stonewall": "接連打聽，被敷衍了", "weary": "問得太多，被打發了", "rebuff": "碰了釘子"}


def brushed_off(w, nid: str, kind: str):
    """對方拒答、敷衍、不想再聊：每一條路都留同樣的痕跡——
    對方今天臉上掛著不耐煩（真的被問煩了，mind.shown_attitude 讀它），你也記得自己碰過這個釘子（人物頁寫出來）。"""
    if nid not in w.npcs:
        return
    w.npcs[nid]["annoyed_day"] = w.day
    w.player.setdefault("brushed", {})[nid] = {"day": w.day, "why": BRUSH[kind]}


def brushed_word(w, nid: str) -> str | None:
    b = w.player.get("brushed", {}).get(nid)
    if not b or w.day - b["day"] > 6:
        return None
    return f"第{w.display_day(b['day'])}日{b['why']}"


def note_shared(w, nid: str):
    """跟這個人一起經歷了一件事（不是光聊天）：記下日子，每天最多一次。"""
    a = acquaint(w.player).setdefault(nid, {"talks": 0, "days": 0, "last_day": None})
    days = a.setdefault("shared", [])
    if w.day not in days:
        days.append(w.day)
        del days[:-20]


def unnote_shared(w, nid: str):
    """今天那件「一起經歷的事」被收回了（例如借出去的錢當天就討回來）：把今天這一筆拿掉。"""
    a = acquaint(w.player).get(nid)
    if a and w.day in a.get("shared", []):
        a["shared"].remove(w.day)


def unnote_exchanges(w, nid: str, k: int):
    """剛才那幾來一往不算數（例如借出去又當場討回來）。"""
    a = acquaint(w.player).get(nid)
    if a:
        a["talks"] = max(0, a["talks"] - k)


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


def observe(w, nid: str, announce: bool = False, why: str | None = None):
    """玩家親眼感覺到某人此刻對自己的態度。態度的分級變了就記下來；announce 時在故事裡寫一句（只寫看得到的變化）。

    交情的層次（bonds.LEVELS）也在這裡記：用你記得的來往次數＋你感覺到的態度算，所以人物頁上的層次是「你的感覺」。
    why：你剛才對這個人做了什麼（你自己知道的事）；層次變了就記成原因。不是你做的事讓它變的，原因就留空。"""
    from . import bonds

    shown_op = mind.shown_attitude(w, nid)
    band = T.attitude_band(shown_op)
    imp = impressions(w.player)
    old = imp.get(nid)
    a = acquaint(w.player).get(nid) or {"talks": 0, "days": 0}
    # 層次看的是平常的態度：今天被問煩了的那張臉，不會讓交情忽上忽下
    lv = bonds.level_from(a["talks"], a["days"], mind.shown_attitude(w, nid, mood=False), len(a.get("shared", [])))
    if old is None:
        imp[nid] = {"band": band, "day": w.day, "change": None, "level": lv, "level_change": None}
        return
    if old.get("level") is None:
        old["level"] = lv
    if lv != old["level"]:
        up = lv > old["level"]
        # 原因只寫方向對得上的：上門要債、袖手旁觀不會是交情變好的原因（那是更早的事累積的），就留空
        why = None if up and why in bonds.COOLING_WHY else why
        old["level_change"] = {"dir": "up" if up else "down", "day": w.day, "level": lv, "why": why}
        old["level"] = lv
        told = old.setdefault("told", [])
        if announce and up and lv in bonds.UNLOCK_LINES and lv not in told:
            told.append(lv)
            sim.beat(w, "rapport", T.fill(speech.pick(w, f"_unlock:{lv}", bonds.unlock_lines(w, nid, lv)), n=w.name(nid)))
    if band == old["band"]:
        return
    warmer = band > old["band"]
    old.update({"band": band, "day": w.day, "change": {"dir": "warmer" if warmer else "cooler", "day": w.day}})
    if announce:
        tpl = speech.pick(w, "_rapport", T.RAPPORT_SHIFT["warmer" if warmer else "cooler"])
        sim.beat(w, "rapport", T.fill(tpl, n=w.name(nid)))


def after_action(w, partners: set[str], why: str | None = None):
    """一回合結束：跟你說過話的人，你感覺得到態度有沒有變（會寫出來）；在眼前的熟人，印象默默更新。"""
    p = w.player
    here = w.present_npcs(p["location"])
    for nid in sorted(partners):
        if nid in w.npcs and nid in p["met"]:
            # 臉色要當面才看得到：這一回合裡人被帶走、走開了，態度照樣默默記下，不寫「他跟你隔遠了」
            observe(w, nid, announce=nid in here, why=why)
    for nid in here:
        if nid in p["met"] and nid not in partners:
            observe(w, nid)


def shown(w, nid: str) -> dict:
    """人物頁用：你記得的熟識程度、你上次感覺到的態度、你察覺過的最近一次變化、交情的層次與它最近一次怎麼變的。"""
    from . import bonds

    p = w.player
    imp = impressions(p).get(nid)
    band = imp["band"] if imp else T.attitude_band(0)
    ch = imp.get("change") if imp else None
    lv = imp.get("level", 0) if imp else 0
    lc = imp.get("level_change") if imp else None
    level_change = None
    if lc:
        verb = "成了" if lc["dir"] == "up" else "退成了"
        level_change = f"第{w.display_day(lc['day'])}日{verb}{bonds.level_name(lc['level'])}" + \
            (f"（{lc['why']}）" if lc.get("why") else "（說不上來為什麼）")
    return {
        "familiarity": familiarity_word(p, nid),
        "attitude": T.ATTITUDE_BANDS[band][1],
        "change": (f"第{w.display_day(ch['day'])}日起，{T.RAPPORT_TREND[ch['dir']]}") if ch else None,
        "level": bonds.level_name(lv),
        "level_change": level_change,
        "brushed": brushed_word(w, nid),
    }
