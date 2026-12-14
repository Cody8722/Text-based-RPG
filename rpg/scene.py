"""介入分岔前的現場交代：玩家要先看清楚眼前是怎麼回事，才做得了決定。

鬧在玩家眼前、要玩家決定插不插手的事（`w.pending`），開出來的那一刻先寫一段現場：
誰對誰動手（認識的叫名字，不認識的只說身分）、聽得到的理由（當事人嚷出口的話）、旁邊的人什麼反應、
挨打的人跟你是什麼交情（你自己記得的層次）。

全部只用玩家這一側看得到、聽得到的東西：
- 理由是當事人當眾嚷出來的話；動手的人心裡記著哪筆帳，玩家聽過那件事才想得起來（讀玩家自己的版本），
  沒聽過就只聽到一句沒頭沒尾的狠話。
- 交情讀玩家自己記得的層次（`rapport` 的印象），不讀 NPC 心裡的數字。
措辭只用文字專用亂數（`speech.pick`），不消耗 `world.rng`、不改任何狀態：交代現場不改變世界走向。
"""

from __future__ import annotations

from . import speech

# 當事人嚷出口的理由：依動手的人記著的那筆帳是什麼事（只說得出事情的樣子，說不出細節）
GRUDGE_SHOUT = {
    "theft": "「手腳不乾淨的東西，還敢在我面前晃？」",
    "caught_stealing": "「手腳不乾淨的東西，還敢在我面前晃？」",
    "theft_report": "「手腳不乾淨的東西，還敢在我面前晃？」",
    "fight": "「上回那一架，還沒完！」",
    "debt_beating": "「上回那頓打，今天加倍還你！」",
    "accusation": "「在捕頭面前亂咬人的，就是你吧！」",
    "false_accusation": "「在捕頭面前亂咬人的，就是你吧！」",
    "death": "「那條命，你今天得給個交代！」",
}
GRUDGE_DEFAULT = "「那筆帳，今天跟你算清楚！」"
SPITE_SHOUT = ["「看你不順眼很久了！」", "「你瞪什麼瞪？」"]

THREAT = ["{a}一把揪住{v}的衣領，嗓門大得整條街都聽得見：「{l}的{amt}文，你打算拖到什麼時候？」",
          "{a}把{v}堵在牆邊，一根指頭戳著{v}的胸口：「欠{l}的{amt}文，今天給個說法！」"]
BEAT = ["{a}把{v}逼到牆角，捏著拳頭：「{l}的{amt}文一拖再拖——今天不給點教訓，你是不會長記性的。」",
        "{a}一腳踹翻了{v}身邊的凳子：「催了幾回了？{l}的{amt}文，拿不出來，就拿皮肉抵！」"]
FIGHT = ["{a}突然衝到{v}面前，{drunk}一把揪住對方：{shout}",
         "{a}{drunk}朝{v}逼過去，拳頭已經捏緊了：{shout}"]
DRUNK = "滿身酒氣，"
REMEMBER = "你想起聽說過的事：{text}。"

# 旁人的反應：看他自己的性子（只寫看得到的動作）
BYSTANDER = {
    "timid": ["{x}往後縮了縮", "{x}趕緊退到一邊"],
    "kind": ["{x}想上前又不敢，急得直搓手", "{x}低聲說了句「別打了」，沒人理"],
    "nosy": ["{x}伸長了脖子看熱鬧", "{x}湊近了兩步，眼睛一眨不眨"],
    "plain": ["{x}停下手上的事看著", "{x}皺著眉頭看著這邊"],
}
NOBODY = "四下沒有別人，只有你看見了。"
TIE = {2: "{v}是你的熟人。", 3: "{v}是你的朋友。", 4: "{v}跟你是知交。", 5: "{v}是你自己人。"}
TIE_MET = "{v}你是見過的，只是談不上熟。"   # 寫成旁白的感覺，不像系統提示


def label(w, nid: str) -> str:
    """玩家怎麼稱呼這個人：認識的叫名字，不認識的只說身分。"""
    if nid == "player":
        return "你"
    n = w.npcs.get(nid)
    if not n:
        return nid
    return n["call"] if nid in w.player["met"] else f"一個{n['role']}"


def tie_level(w, nid: str) -> int | None:
    """玩家自己記得的、跟這個人的交情層次（沒見過就是 None）。"""
    if nid not in w.player["met"]:
        return None
    from . import rapport

    imp = rapport.impressions(w.player).get(nid)
    return imp.get("level", 0) if imp else 0


def _reaction(w, nid: str) -> str:
    t = w.npcs[nid]["traits"]
    kind = "timid" if t["courage"] <= 3 else "kind" if t["kind"] >= 7 else "nosy" if t["gossip"] >= 7 else "plain"
    return speech.pick(w, f"_scene:{nid}", BYSTANDER[kind]).format(x=label(w, nid))


def again(w, nid: str) -> str:
    """現場交代過之後再提到同一個人：認識的叫名字，不認識的叫「那個某某」。"""
    n = w.npcs.get(nid)
    if not n or nid in w.player["met"]:
        return label(w, nid)
    return f"那個{n['role']}"


def bystanders(w, place: str, exclude) -> str:
    from .player import asleep

    others = [x for x in w.present_npcs(place) if x not in exclude and not w.npcs[x].get("bedridden") and not asleep(w, x)]
    if not others:
        return NOBODY
    lines = []
    for x in others[:2]:
        line = _reaction(w, x)
        if lines and line.replace(label(w, x), "") == lines[0].replace(label(w, others[0]), ""):
            line = speech.pick(w, "_scene_dup", BYSTANDER["plain"]).format(x=label(w, x))   # 兩個人不做一模一樣的動作
        lines.append(line)
    return "，".join(lines) + "。"


def _grudge_line(w, a: str, v: str) -> str:
    n = w.npcs[a]
    if n["blame"].get(v, 0) <= 0:
        return speech.pick(w, f"_scene:{a}", SPITE_SHOUT)
    cause = w.facts.get((n.get("blame_src") or {}).get(v) or "")
    shout = GRUDGE_SHOUT.get(cause["type"], GRUDGE_DEFAULT) if cause else GRUDGE_DEFAULT
    if cause and cause["id"] in w.player["knows"]:
        # 玩家聽過那件事：想得起來的是玩家自己的版本
        shout += REMEMBER.format(text=speech.spoken(w, cause, listener="player", owner="_scene"))
    return shout


def beating_text(w, pd: dict) -> str:
    a, v, place = pd["attacker"], pd["victim"], pd["place"]
    la, lv = label(w, a), label(w, v)
    mode = pd.get("mode")
    if mode in ("threat", "beat"):
        ln = w.loans.get(pd.get("loan")) if pd.get("loan") else None
        lender = w.npcs[ln["lender"]]["call"] if ln and ln["lender"] in w.npcs else "東家"   # 嚷出口的名字，誰都聽得到
        amt = ln["due_amount"] if ln else "那筆"
        pool = THREAT if mode == "threat" else BEAT
        head = speech.pick(w, "_scene", pool).format(a=la, v=lv, l=lender, amt=amt)
    else:
        drunk = DRUNK if w.npcs[a].get("drunk_until", -1) >= w.clock else ""
        head = speech.pick(w, "_scene", FIGHT).format(a=la, v=lv, drunk=drunk, shout=_grudge_line(w, a, v))
    out = [head, bystanders(w, place, (a, v))]
    lvl = tie_level(w, v)
    if lvl is not None:
        out.append((TIE.get(min(5, lvl)) or TIE_MET).format(v=lv))
    return "".join(out)


def open_beating(w, pd: dict):
    """分岔開出來的那一刻：先交代現場（玩家看得到、聽得到的部分）。"""
    from . import sim

    sim.beat(w, "witness", beating_text(w, pd), None)


def stop_label(w, pd: dict) -> str:
    """「出手」選項的說法：挨打的是你認識的人，就寫明護的是誰。"""
    v = pd["victim"]
    if pd.get("mode") in ("threat", "beat") and v in w.player["met"]:
        return f"擋在{label(w, v)}前面"
    if v in w.player["met"]:
        return f"出手護住{label(w, v)}"
    return "出手阻止"


def watch_label(w, pd: dict) -> str:
    lvl = tie_level(w, pd["victim"])
    if lvl is not None and lvl >= 2:
        return "眼睜睜看著，不插手"
    return "袖手旁觀"


# ---------------------------------------------------------------- 當街的場面（street.py）
def _pair(w, a: str, b: str) -> tuple[tuple[str, str], tuple[str, str]]:
    from .content import text as T

    names = T.seen_names(w, {"a": a, "b": b})
    return names["a"], names["b"]


def _tie(w, v: str, name: str) -> str:
    lvl = tie_level(w, v)
    if lvl is None:
        return ""
    return (TIE.get(min(5, lvl)) or TIE_MET).format(v=name)


QUARREL_SHOUT = {
    "grudge": ["「上回那筆帳，我還沒跟你算！」", "「你還有臉在我面前晃？」"],
    "dislike": ["「我早就看你不順眼了！」", "「你那張嘴，少在背後嚼我舌根！」"],
    "debt": ["「欠我的錢，拖到今天還不還？」", "「借錢的時候低聲下氣，還錢的時候人影都不見！」"],
    "jostle": ["「擠什麼擠？踩著我的腳了！」", "「長沒長眼睛？往哪兒撞呢！」"],
}
QUARREL_HEAD = ["{a}跟{b}不知怎麼就嗆了起來，{a2}嗓門一下子拔高：{shout}{b2}也不甘示弱，臉漲得通紅。",
                "{a}一把推開{b}，指著對方的鼻子嚷：{shout}{b2}梗著脖子頂了回去，兩個人越吵越兇。"]
CROWDED = "人擠人的，"


def quarrel_text(w, pd: dict) -> str:
    from . import street

    (a1, a2), (b1, b2) = _pair(w, pd["attacker"], pd["victim"])
    cause = pd.get("cause") or "jostle"
    shout = speech.pick(w, f"_quarrel:{cause}", QUARREL_SHOUT.get(cause, QUARREL_SHOUT["jostle"]))
    head = speech.pick(w, "_quarrel", QUARREL_HEAD).format(a=a1, a2=a2, b=b1, b2=b2, shout=shout)
    if street.crowd(w, pd["place"]) >= street.CROWD:
        head = CROWDED + head
    return head + bystanders(w, pd["place"], (pd["attacker"], pd["victim"])) + _tie(w, pd["attacker"], a2) + \
        _tie(w, pd["victim"], b2)


def open_quarrel(w, pd: dict):
    from . import sim

    sim.beat(w, "witness", quarrel_text(w, pd), None)


def quarrel_labels(w, pd: dict) -> tuple[str, str]:
    """幫哪一邊說話：認識的叫名字，不認識的說「那個某某」（兩個人身分一樣時分得出是哪一個）。"""
    (_, a2), (_, b2) = _pair(w, pd["attacker"], pd["victim"])
    return f"幫{a2}說話", f"幫{b2}說話"


THIEF_RUN = ["「抓賊啊！」{v}一摸腰間，錢袋空了，扯著嗓子大喊。{t}揣著東西，正從人堆裡往外鑽。",
             "{v}忽然尖叫一聲：「我的錢！」{t}已經撥開人群往外跑，懷裡鼓鼓的。"]


def open_thief_run(w, pd: dict):
    from . import sim

    (t1, _), (v1, v2) = _pair(w, pd["thief"], pd["victim"])
    head = speech.pick(w, "_thief_run", THIEF_RUN).format(t=t1, v=v1)
    sim.beat(w, "witness", head + bystanders(w, pd["place"], (pd["thief"], pd["victim"])) + _tie(w, pd["victim"], v2), None)


def catch_label(w, pd: dict) -> str:
    t = pd["thief"]
    return f"伸手攔住{label(w, t)}" if t in w.player["met"] else "伸手攔住那個跑的人"


COLLAPSE = {
    "flare": ["{x}走著走著，忽然捂住胸口，晃了兩晃，一頭栽倒在地。"],
    "weak": ["{x}臉色發白，扶著牆走了兩步，腿一軟就倒了下去。"],
    "hungry": ["{x}腳下一軟，癱坐在地上，嘴唇乾得起皮，半天站不起來。"],
    "drunk": ["{x}一身酒氣，搖搖晃晃走了幾步，一頭栽倒在地，半天爬不起來。"],
}


def open_collapse(w, pd: dict):
    from . import sim

    x = label(w, pd["who"])
    head = speech.pick(w, "_collapse", COLLAPSE.get(pd.get("why"), COLLAPSE["weak"])).format(x=x)
    sim.beat(w, "witness", head + bystanders(w, pd["place"], (pd["who"],)) + _tie(w, pd["who"], x), None)


def help_label(w, pd: dict) -> str:
    v = pd["who"]
    return f"上前扶起{label(w, v)}" if v in w.player["met"] else "上前把人扶起來"
