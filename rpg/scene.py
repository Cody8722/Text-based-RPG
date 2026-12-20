"""介入分岔前的現場交代：玩家要先看清楚眼前是怎麼回事，才做得了決定。

鬧在玩家眼前、要玩家決定插不插手的事（`w.pending`），開出來的那一刻先寫一段現場：
誰對誰動手（認識的叫名字，不認識的只說身分）、聽得到的理由（當事人嚷出口的話）、旁邊的人什麼反應、
挨打的人跟你是什麼交情（你自己記得的層次）。

全部只用玩家這一側看得到、聽得到的東西：
- 理由是當事人當眾嚷出來的話；動手的人心裡記著哪筆帳，玩家聽過那件事才想得起來（讀玩家自己的版本），
  沒聽過就只聽到一句沒頭沒尾的狠話。
- 交情讀玩家自己記得的層次（`rapport` 的印象），不讀 NPC 心裡的數字。
措辭只用文字專用亂數（`speech.pick`），不消耗 `world.rng`、不改任何狀態：交代現場不改變世界走向。

玩家做了決定之後（`player.resolve_pending`），世界照規則把事情了結，那些事實照樣記下來、照樣傳開；
但玩家眼前的敘事只接著寫「後來怎麼了」，不把開場再講一遍（`follow_text`）：
- 開場交代過的人，之後一律照開場的叫法往下叫（不認識的叫「那個某某」，`again`）；
- 玩家自己出手的那件事（救人、勸開、攔賊、幫腔），玩家自己那句已經寫了，世界不再補一句；
- 有人倒下、玩家袖手，有沒有人扶是世界擲的骰（`street.fallen`），敘事照擲出來的結果交代。
開場叫了誰、現在是不是在接場面，記在措辭的記性 `w.text["scene"]`，不在世界狀態裡。
"""

from __future__ import annotations

from contextlib import contextmanager

from . import scenery, speech, tags
from .content import text as T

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

# {a}／{v} 第一次提到；{a2}／{v2} 同一句再提到（不認識的叫「那個某某」）
THREAT = ["{a}一把揪住{v}的衣領，嗓門大得整條街都聽得見：「{l}的{amt}文，你打算拖到什麼時候？」",
          "{a}把{v}堵在牆邊，一根指頭戳著{v2}的胸口：「欠{l}的{amt}文，今天給個說法！」"]
BEAT = ["{a}把{v}逼到牆角，捏著拳頭：「{l}的{amt}文一拖再拖——今天不給點教訓，你是不會長記性的。」",
        "{a}一腳踹翻了{v}身邊的凳子：「催了幾回了？{l}的{amt}文，拿不出來，就拿皮肉抵！」"]
FIGHT = ["{a}突然衝到{v}面前，{drunk}一把揪住對方：{shout}",
         "{a}{drunk}朝{v}逼過去，拳頭已經捏緊了：{shout}"]
DRUNK = "滿身酒氣，"
REMEMBER = "你想起聽說過的事：{text}。"

# 旁人的反應：看場面是什麼事，再看他自己的性子（只寫看得到的動作、喊得出口的話）。
# 動手打人、逼債、吵架、扒手、有人倒下，心軟的人說的話各不相同：勸架的話不能拿去對倒在地上的人說。
BYSTANDER = {
    "fight": {
        "timid": ["{x}往後縮了縮", "{x}趕緊退到一邊"],
        "kind": ["{x}想上前又不敢，急得直搓手", "{x}低聲說了句「別打了」，沒人理"],
        "nosy": ["{x}伸長了脖子看熱鬧", "{x}湊近了兩步，眼睛一眨不眨"],
        "plain": ["{x}停下手上的事看著", "{x}皺著眉頭看著這邊"],
    },
    "threat": {
        "timid": ["{x}往後縮了縮", "{x}低著頭，裝作沒看見"],
        "kind": ["{x}小聲嘀咕了句「有話好好說」，沒人理", "{x}想替人說句話，張了張嘴又閉上了"],
        "nosy": ["{x}豎著耳朵聽", "{x}湊近了兩步，想聽清楚欠了多少"],
        "plain": ["{x}停下手上的事看著", "{x}皺著眉頭看著這邊"],
    },
    "quarrel": {
        "timid": ["{x}往後縮了縮", "{x}趕緊退到一邊"],
        "kind": ["{x}在旁邊勸了句「都少說兩句」，沒人理", "{x}想上前勸，又怕惹火上身"],
        "nosy": ["{x}伸長了脖子看熱鬧", "{x}湊近了兩步，眼睛一眨不眨"],
        "plain": ["{x}停下手上的事看著", "{x}皺著眉頭看著這邊"],
    },
    "thief": {
        "timid": ["{x}慌忙捂住自己的錢袋", "{x}往旁邊一閃，讓出一條路"],
        "kind": ["{x}跟著喊了一聲「有賊」", "{x}回頭問丟錢的人丟了多少"],
        "nosy": ["{x}踮起腳往人堆外張望", "{x}伸長了脖子，想看清跑的是誰"],
        "plain": ["{x}回頭看了一眼", "{x}愣在原地"],
    },
    "collapse": {
        "timid": ["{x}嚇得退了一步", "{x}捂著嘴不敢上前"],
        "kind": ["{x}「哎喲」一聲，探身往這邊看", "{x}急忙問了句「要不要緊」"],
        "nosy": ["{x}伸長了脖子看熱鬧", "{x}湊近了兩步，眼睛一眨不眨"],
        "plain": ["{x}停下腳步看著", "{x}皺著眉頭看著這邊"],
    },
}
NOBODY = "四下沒有別人，只有你看見了。"
TIE = {2: "{v}是你的熟人。", 3: "{v}是你的朋友。", 4: "{v}跟你是知交。", 5: "{v}是你自己人。"}
TIE_MET = "{v}你是見過的，只是談不上熟。"   # 寫成旁白的感覺，不像系統提示
# 兩個人跟你的交情一樣：併成一句交代，不連著用同一句（第六輪試玩第 13 項）
TIE_BOTH = {2: "{v}都是你的熟人。", 3: "{v}都是你的朋友。", 4: "{v}跟你都是知交。", 5: "{v}都是你自己人。"}
TIE_BOTH_MET = "{v}你都見過，只是談不上熟。"


def label(w, nid: str) -> str:
    """玩家怎麼稱呼這個人：認識的叫名字，不認識的只說身分。"""
    if nid == "player":
        return "你"
    n = w.npcs.get(nid)
    if not n:
        return nid
    return T.seen_name(w, nid)


def tie_level(w, nid: str) -> int | None:
    """玩家自己記得的、跟這個人的交情層次（沒見過就是 None）。"""
    if nid not in w.player["met"]:
        return None
    from . import rapport

    imp = rapport.impressions(w.player).get(nid)
    return imp.get("level", 0) if imp else 0


def _reaction(w, nid: str, scene: str = "fight") -> str:
    t = w.npcs[nid]["traits"]
    kind = "timid" if t["courage"] <= 3 else "kind" if t["kind"] >= 7 else "nosy" if t["gossip"] >= 7 else "plain"
    return T.fill(speech.pick(w, f"_scene:{nid}", BYSTANDER[scene][kind]), x=label(w, nid))


def again(w, nid: str) -> str:
    """現場交代過之後再提到同一個人：照開場的叫法（認識的叫名字，不認識的叫「那個某某」「另一個某某」）。"""
    told = (w.text.get("scene") or {}).get("names", {})
    if nid in told:
        return _told(w, nid, told[nid])
    n = w.npcs.get(nid)
    if not n or nid in w.player["met"]:
        return label(w, nid)
    return tags.named(w, nid, f"那個{n['role']}", "role")


def _told(w, nid: str, call: str) -> str:
    """開場記下的叫法，之後再用時照樣記下叫的是誰（叫名字還是只說身分）。"""
    n = w.npcs.get(nid)
    return tags.named(w, nid, call, "name" if n and call == n["call"] else "role")


# ---------------------------------------------------------------- 開場叫了誰、接場面
SCENE_KINDS = {"beating", "quarrel", "thief_run", "collapse"}


def _remember(w, place: str, names: dict, refs: dict):
    """開場交代過的人與之後的叫法（只影響措辭）。names：T.seen_names 的結果；refs：key → 人。"""
    w.text["scene"] = {"place": place, "names": {refs[k]: names[k][1] for k in refs if refs[k] and k in names},
                       "crowd": any(k.startswith("x") for k in refs)}


@contextmanager
def following(w, pd: dict | None):
    """玩家對眼前的場面做了決定、世界接著把事情了結的這段時間：敘事只寫後來怎麼了。結束後忘掉開場叫法。"""
    sc = w.text.get("scene")
    live = bool(pd) and pd.get("kind") in SCENE_KINDS and sc is not None and sc.get("place") == pd.get("place")
    if live:
        sc["live"] = True
    try:
        yield
    finally:
        if live:
            w.text.pop("scene", None)


# 接著開場往下寫的那一句（事實已經照規則記下了，這裡只決定玩家眼前怎麼寫）
FOLLOW = {
    "quarrel:mediator": ["{mediator}擠過來把兩個人拉開，好說歹說，{a}跟{b}這才各自散了。",
                         "{mediator}上前一手攔住一個，勸了好一陣，{a}哼了一聲，{b}也別過臉去，兩人各走各的。"],
    "quarrel:escalated": ["吵著吵著，{a}先動了手。", "嚷到後來，{a}按捺不住，掄起了拳頭。"],
    "quarrel:apart": ["{a}跟{b}又嚷了幾句，誰也不讓誰，最後各自甩手走了。",
                      "{a}罵罵咧咧地走開了，{b}衝著背影又回了兩句，這才作罷。"],
    "fight:a": ["{attacker}的拳頭結結實實落了下去，{victim}招架不住，挨了好幾下。",
                "{victim}躲閃不及，被{attacker}打得連退幾步，撞在牆上。"],
    "fight:b": ["{attacker}一拳揮空，反被{victim}推倒在地，半天爬不起來。",
                "{victim}一把架開{attacker}的拳頭，反手推了回去，{attacker}踉蹌著跌坐在地上。"],
    "fight:a_escaped": ["{victim}一扭身掙脫開來，一溜煙跑了。"],
    "fight:b_escaped": ["{attacker}被推了個踉蹌，沒討到便宜，悻悻地走了。"],
    "debt_threat": ["{collector}又逼了{debtor}幾句，撂下一句「過兩天再來」，這才鬆手走了。",
                    "{collector}揪著{debtor}又罵了一陣，往地上啐了一口，甩手走了。"],
    "debt_beating": ["{attacker}掄起拳頭就往{victim}身上招呼，打完了又補上兩腳：「這是利息。本金，下次再來拿。」"],
    "theft:ran": ["沒人攔得住，{thief}一轉眼就鑽進人堆不見了，{victim}追了兩步，只能站在原地跺腳。"],
    "caught_stealing:ran": ["{catcher}伸手一攔，一把揪住{thief}的後領，錢袋掉在地上，{victim}撲過去撿了起來。"],
    "collapse:helped": ["{helper}趕緊上前，把{who}扶了起來，攙著往住處去了。",
                        "{helper}蹲下身把{who}架起來，讓人靠著自己，一步一步扶著走了。"],
    "collapse:alone": ["旁人圍著看了一會兒，沒有誰上前。{who}在地上躺了好一陣，才自己撐著慢慢爬起來，一步一挪地走了。"],
    "collapse:dead": ["旁人圍著看了一會兒，沒有誰上前。"],
    "collapse:alone_empty": ["{who}在地上躺了好一陣，才自己撐著慢慢爬起來，一步一挪地走了。"],
    "death": ["{who}躺在那裡，再也沒有起來。"],
}


def follow_key(w, f: dict) -> str | None:
    """None：沒有接場面的說法（照平常寫）；""：這一句不用寫。"""
    t, roles, data = f["type"], f["roles"], f["data"]
    if t == "quarrel":
        return "quarrel:mediator" if roles.get("mediator") else "quarrel:escalated" if data.get("escalated") \
            else "quarrel:apart"
    if t == "fight":
        side = "a" if data.get("winner") == roles.get("attacker") else "b"
        return f"fight:{side}" + ("_escaped" if data.get("escaped") else "")
    if t in ("theft", "caught_stealing") and data.get("ran"):
        return f"{t}:ran"
    if t == "collapse":
        if roles.get("helper"):
            return "collapse:helped"
        if w.npcs[roles["who"]]["status"] == "dead":
            return "collapse:dead" if (w.text.get("scene") or {}).get("crowd") else ""
        return "collapse:alone" if (w.text.get("scene") or {}).get("crowd") else "collapse:alone_empty"
    return t if t in FOLLOW else None


def follow_text(w, f: dict, place: str) -> str | None:
    """接場面的那一句。None：不是在接場面（照平常的寫法）；""：玩家自己那句已經交代了，不再補。"""
    sc = w.text.get("scene") or {}
    if not sc.get("live") or sc.get("place") != place:
        return None
    if "player" in f["roles"].values():
        return ""
    key = follow_key(w, f)
    if not key:
        return key       # None：照平常的寫法；""：不用接（四下沒人、人就這麼沒了，下一句會交代）
    from .content import text as T
    from .sim import fmt

    names = T.seen_names(w, f["roles"])
    for k, nid in f["roles"].items():
        if nid in sc.get("names", {}):
            call = _told(w, nid, sc["names"][nid])
            names[k] = (call, call)
    return fmt(w, speech.pick(w, f"_follow:{key}", FOLLOW[key]), f, names)


def onlookers(w, place: str, exclude) -> list[str]:
    """開場時寫得到的旁人（最多兩個）。"""
    from .player import asleep

    return [x for x in w.present_npcs(place) if x not in exclude and not w.npcs[x].get("bedridden")
            and not asleep(w, x)][:2]


def cast(w, place: str, parties: dict) -> tuple[dict, dict]:
    """開場要寫到的人：當事人加上旁人。回傳（叫法 key → (第一次, 之後), key → 人），並記住開場的叫法。
    一起算叫法，兩個不認識的人身分一樣時，後一個叫「另一個某某」。"""
    from .content import text as T

    refs = dict(parties)
    for i, x in enumerate(onlookers(w, place, tuple(parties.values()))):
        refs[f"x{i}"] = x
    names = T.seen_names(w, refs)
    _remember(w, place, names, refs)
    return names, refs


def bystanders(w, place: str, exclude, names: dict | None = None, refs: dict | None = None,
               scene: str = "fight") -> str:
    """旁人的反應。scene：場面的種類（BYSTANDER 的鍵），反應要對得上是什麼事。"""
    if refs is None:
        others = onlookers(w, place, exclude)
        refs = {f"x{i}": x for i, x in enumerate(others)}
    keys = [k for k in refs if k.startswith("x")]
    if not keys:
        return NOBODY
    call = {k: (names[k][0] if names and k in names else label(w, refs[k])) for k in keys}
    lines = []
    for k in keys:
        x = refs[k]
        line = _reaction(w, x, scene).replace(label(w, x), call[k], 1)
        if lines and line.replace(call[k], "") == lines[0].replace(call[keys[0]], ""):
            line = T.fill(speech.pick(w, "_scene_dup", BYSTANDER[scene]["plain"]), x=call[k])   # 兩個人不做一模一樣的動作
        lines.append(tags.note(w, line, bystander=scene))    # 這是哪一種場面的旁人反應（S1 讀這個）
    return "，".join(lines) + "。"


def _grudge_line(w, a: str, v: str) -> str:
    n = w.npcs[a]
    if n["blame"].get(v, 0) <= 0:
        return speech.pick(w, f"_scene:{a}", SPITE_SHOUT)
    cause = w.facts.get((n.get("blame_src") or {}).get(v) or "")
    shout = GRUDGE_SHOUT.get(cause["type"], GRUDGE_DEFAULT) if cause else GRUDGE_DEFAULT
    if cause and cause["id"] in w.player["knows"]:
        # 玩家聽過那件事：想得起來的是玩家自己的版本
        shout += T.fill(REMEMBER, text=speech.spoken(w, cause, listener="player", owner="_scene"))
    return shout


def beating_text(w, pd: dict) -> str:
    a, v, place = pd["attacker"], pd["victim"], pd["place"]
    names, refs = cast(w, place, {"a": a, "v": v})
    la, lv = names["a"][0], names["v"][0]
    mode = pd.get("mode")
    if mode in ("threat", "beat"):
        ln = w.loans.get(pd.get("loan")) if pd.get("loan") else None
        lender = w.name(ln["lender"]) if ln and ln["lender"] in w.npcs else "東家"   # 嚷出口的名字，誰都聽得到
        amt = ln["due_amount"] if ln else "那筆"
        pool = THREAT if mode == "threat" else BEAT
        head = T.fill(speech.pick(w, "_scene", pool), a=la, v=lv, a2=names["a"][1], v2=names["v"][1], l=lender, amt=amt)
    else:
        drunk = DRUNK if w.npcs[a].get("drunk_until", -1) >= w.clock else ""
        head = T.fill(speech.pick(w, "_scene", FIGHT), a=la, v=lv, drunk=drunk, shout=_grudge_line(w, a, v))
    out = [head, bystanders(w, place, (a, v), names, refs, "threat" if mode == "threat" else "fight")]
    lvl = tie_level(w, v)
    if lvl is not None:
        out.append(T.fill((TIE.get(min(5, lvl)) or TIE_MET), v=lv))
    return "".join(out)


def open_beating(w, pd: dict):
    """分岔開出來的那一刻：先交代現場（玩家看得到、聽得到的部分）。"""
    from . import sim

    sim.beat(w, "witness", beating_text(w, pd), None, tag={"opening": ["beating"]})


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
def _tie(w, v: str, name: str) -> str:
    return ties(w, [(v, name)])


def ties(w, people: list[tuple[str, str]]) -> str:
    """在場的人跟玩家的交情：照交情分組，同一組的人併成一句（「甲跟乙你都見過」），不一人一句同樣的話。
    people：[(人, 這句裡怎麼叫他)]，照出場順序。"""
    groups: dict[int, list[str]] = {}
    for nid, name in people:
        lvl = tie_level(w, nid)
        if lvl is not None:
            groups.setdefault(min(5, lvl) if lvl >= 2 else 0, []).append(name)
    out = []
    for lvl, names in groups.items():
        if len(names) == 1:
            out.append(T.fill(TIE.get(lvl) or TIE_MET, v=names[0]))
        else:
            out.append(T.fill(TIE_BOTH.get(lvl) or TIE_BOTH_MET, v="跟".join(names)))
    return "".join(out)


QUARREL_SHOUT = {
    "grudge": ["「上回那筆帳，我還沒跟你算！」", "「你還有臉在我面前晃？」"],
    "dislike": ["「我早就看你不順眼了！」", "「你那張嘴，少在背後嚼我舌根！」"],
    "debt": ["「欠我的錢，拖到今天還不還？」", "「借錢的時候低聲下氣，還錢的時候人影都不見！」"],
    "jostle": ["「擠什麼擠？踩著我的腳了！」", "「長沒長眼睛？往哪兒撞呢！」"],
}
QUARREL_HEAD = ["{a}跟{b}不知怎麼就嗆了起來，{a2}嗓門一下子拔高：{shout}{b2}也不甘示弱，臉漲得通紅。",
                "{a}一把推開{b}，指著對方的鼻子嚷：{shout}{b2}梗著脖子頂了回去，兩個人越吵越兇。"]


def quarrel_text(w, pd: dict) -> str:

    names, refs = cast(w, pd["place"], {"a": pd["attacker"], "b": pd["victim"]})
    (a1, a2), (b1, b2) = names["a"], names["b"]
    cause = pd.get("cause") or "jostle"
    shout = speech.pick(w, f"_quarrel:{cause}", QUARREL_SHOUT.get(cause, QUARREL_SHOUT["jostle"]))
    head = T.fill(speech.pick(w, "_quarrel", QUARREL_HEAD), a=a1, a2=a2, b=b1, b2=b2, shout=shout)
    head = scenery.crowd_phrase(w, pd["place"]) + head     # 人多不多、怎麼說，照此刻這個地方的樣子（第 13 項）
    return head + bystanders(w, pd["place"], (pd["attacker"], pd["victim"]), names, refs, "quarrel") + \
        ties(w, [(pd["attacker"], a2), (pd["victim"], b2)])


def open_quarrel(w, pd: dict):
    from . import sim

    sim.beat(w, "witness", quarrel_text(w, pd), None, tag={"opening": ["quarrel"]})


def quarrel_labels(w, pd: dict) -> tuple[str, str]:
    """幫哪一邊說話：認識的叫名字，不認識的說「那個某某」（兩個人身分一樣時分得出是哪一個）。"""
    return f"幫{again(w, pd['attacker'])}說話", f"幫{again(w, pd['victim'])}說話"


THIEF_RUN = ["「抓賊啊！」{v}一摸腰間，錢袋空了，扯著嗓子大喊。{t}揣著東西，正從人堆裡往外鑽。",
             "{v}忽然尖叫一聲：「我的錢！」{t}已經撥開人群往外跑，懷裡鼓鼓的。"]


def open_thief_run(w, pd: dict):
    from . import sim

    names, refs = cast(w, pd["place"], {"t": pd["thief"], "v": pd["victim"]})
    (t1, _), (v1, v2) = names["t"], names["v"]
    head = T.fill(speech.pick(w, "_thief_run", THIEF_RUN), t=t1, v=v1)
    sim.beat(w, "witness", head + bystanders(w, pd["place"], (pd["thief"], pd["victim"]), names, refs, "thief") +
             _tie(w, pd["victim"], v2), None, tag={"opening": ["thief_run"]})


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

    names, refs = cast(w, pd["place"], {"who": pd["who"]})
    x = names["who"][0]
    head = T.fill(speech.pick(w, "_collapse", COLLAPSE.get(pd.get("why"), COLLAPSE["weak"])), x=x)
    sim.beat(w, "witness", head + bystanders(w, pd["place"], (pd["who"],), names, refs, "collapse") + _tie(w, pd["who"], names["who"][1]),
             None, tag={"opening": ["collapse"]})


def help_label(w, pd: dict) -> str:
    v = pd["who"]
    return f"上前扶起{label(w, v)}" if v in w.player["met"] else "上前把人扶起來"
