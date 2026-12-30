"""玩家眼中的「一件麻煩」：見聞錄按事情歸類、處境頁列出手上還能追的事（珠串任務：玩家這一側）。

這裡只讀玩家知道的事（w.player["knows"]），跟見聞錄同一層；不讀珠子帳本、不讀熱度、
不讀事實之間的隱藏關聯（causes、案子、借貸紀錄、bonds 的弧線），也不擲骰、不改任何狀態。

怎麼認「同一件麻煩」：每一條事實只看它自己說出口、玩家聽得到的部分——哪一類事、說的是誰
（丟錢的是誰、欠債的是誰、哪兩個人結了梁子、誰走散了、誰被抓了）。同一個人的同一類麻煩歸成一件。
- 只認玩家叫得出名字的人（聽過名字，或就是玩家自己）：見聞錄裡沒名字的人寫成「一個貨郎」，
  兩條都寫「一個貨郎」，玩家分不出是不是同一個人，所以不歸在一起。
- 傳聞換了主角，就照傳聞說的人歸；說錯的也照玩家聽到的樣子。
- 了結也只照玩家聽到的：玩家聽說錢找回來了、債還清了、梁子淡了……才算有下文（「聽說」，不保證是真的）；
  沒聽說就是「還沒聽說下文」，不管世界裡其實怎麼了。之後又聽說新的麻煩（又被偷、又欠債），這件就又開著。
- 同一個人前後兩回丟錢，玩家本來也分不出是一回還是兩回，就歸在同一件裡。
"""

from __future__ import annotations

from .content import text as T

# 事實類型 → (哪一類麻煩, 說的是誰的那個角色, 在這件事裡的作用：open 起頭／close 了結／None 後續)
# 「誰」是一個角色名，或兩個角色名（梁子：兩個人）
ROLE = {
    # 丟錢：被偷、報失、有人指認、破案……說的都是「某某丟錢那件事」
    "theft": ("loss", "victim", "open"),
    "theft_report": ("loss", "victim", "open"),
    "caught_stealing": ("loss", "victim", "close"),
    "accusation": ("loss", "victim", None),
    "false_accusation": ("loss", "victim", None),
    "wild_accusations": ("loss", "victim", None),
    "inquiry_dropped": ("loss", "victim", None),
    "denial": ("loss", "victim", None),
    "case_solved": ("loss", "victim", "close"),
    "accusation_upheld": ("loss", "victim", "close"),
    "case_cold": ("loss", "victim", "close"),           # 聽說捕頭擱下不查了：這件事有了下文（沒下文的下文）
    # 欠債
    "debt_warning": ("debt", "debtor", "open"),
    "debt_threat": ("debt", "debtor", "open"),
    "debt_beating": ("debt", "victim", "open"),
    "property_seized": ("debt", "debtor", "close"),
    "debt_transferred": ("debt", "debtor", "close"),
    "debt_paid_by": ("debt", "debtor", "close"),
    "loan_repaid": ("debt", "borrower", "close"),
    "debt_forgiven": ("debt", "borrower", "close"),
    # 有難處（缺藥錢、缺租錢、餓著）：送藥、接濟了才算有下文
    "help_money": ("need", "receiver", "close"),
    "medicine": ("need", "receiver", "close"),
    # 梁子：同一對人的吵架、打架、放話都歸在一起；只有聽說淡了才算了結
    "grudge": ("feud", ("a", "b"), "open"),
    "revenge_vow": ("feud", ("who", "target"), "open"),
    "quarrel": ("feud", ("a", "b"), None),
    "fight": ("feud", ("attacker", "victim"), None),
    # 走散
    "lost_in_crowd": ("lost", "who", "open"),
    "reunited": ("lost", "who", "close"),
    # 被抓進巡檢所
    "arrest": ("held", "suspect", "open"),
    "release": ("held", "who", "close"),
    "bribe": ("held", "prisoner", "close"),
}

LABEL = {
    "loss": "{a}丟錢的事",
    "debt": "{a}欠債的事",
    "need": "{a}的難處",
    "feud": "{a}跟{b}的梁子",
    "lost": "{a}在人堆裡走散的事",
    "held": "{a}被抓的事",
}
LABEL_PAIR_NO_FEUD = "{a}跟{b}之間的事"     # 只聽過他們吵、打，沒聽說結了梁子

# 聽說了結時怎麼寫（照最後聽說的那一條）
ENDING = {
    "caught_stealing": "聽說賊當場被逮住了",
    "case_solved": "聽說賊抓到了，錢也找了回來",
    "accusation_upheld": "聽說指認對了，錢追了回來",
    "case_cold": "聽說捕頭擱下不查了",
    "property_seized": "聽說東西被拿去抵了債",
    "debt_transferred": "聽說債落到了保人頭上",
    "debt_paid_by": "聽說有人出面替還了",
    "loan_repaid": "聽說債還清了",
    "debt_forgiven": "聽說債主免了這筆債",
    "help_money": "聽說有人拿錢接濟了",
    "medicine": "聽說有人送了藥",
    "tension:feud_eased": "聽說怨氣淡了",
    "reunited": "聽說找著了",
    "release": "聽說放出來了",
    "bribe": "聽說有人塞錢把人弄了出來",
}


def role_of(f: dict):
    """一條事實在「玩家眼中的麻煩」裡的位置：(類, 角色名, 作用) 或 None。"""
    t, data = f["type"], f["data"]
    if t == "need":
        return ("debt", "who", "open") if data.get("need") == "debt" else ("need", "who", "open")
    if t == "tension":
        arc = data.get("arc")
        if arc == "feud":
            return ("feud", ("a", "b"), "open")
        if arc == "feud_eased":
            return ("feud", ("a", "b"), "close")
        return None
    return ROLE.get(t)


def _nameable(w, ref, heard) -> bool:
    return ref == "player" or (ref in w.npcs and T.knows_name(w, ref, heard))


def trouble_key(w, f: dict, heard: set | None = None) -> tuple | None:
    """這條事實說的是玩家眼中的哪一件麻煩：(類, 人…)。說到的人玩家叫不出名字，就認不出是哪一件（None）。"""
    r = role_of(f)
    if r is None:
        return None
    kind, who, _ = r
    roles = f["roles"]
    refs = [roles.get(x) or f["data"].get(x) for x in (who if isinstance(who, tuple) else (who,))]
    if not all(refs):
        return None
    heard = heard if heard is not None else T.heard_names(w)
    if not all(_nameable(w, x, heard) for x in refs):
        return None
    if isinstance(who, tuple):
        if refs[0] == refs[1]:
            return None
        refs = sorted(refs)
    return (kind, *refs)


def _order(f: dict) -> tuple:
    return (f["day"], int(f["id"][1:]) if f["id"][1:].isdigit() else 0)


def label(w, key: tuple, opened: bool) -> str:
    kind, *refs = key
    names = dict(zip("ab", (T.ref_name(w, x) for x in refs)))     # 在 T.player_view 裡：照玩家知道的叫
    if kind == "feud" and not opened:
        return T.fill(LABEL_PAIR_NO_FEUD, **names)
    return T.fill(LABEL[kind], **names)


def collect(w) -> dict[tuple, dict]:
    """玩家知道的事實，照「哪一件麻煩」收在一起。回傳 {key: {"facts": [...], "open": 起頭的最後一條, "close": 了結的最後一條}}。"""
    heard = T.heard_names(w)
    out: dict[tuple, dict] = {}
    for fid in w.player["knows"]:
        f = w.facts.get(fid)
        if not f:
            continue
        key = trouble_key(w, f, heard)
        if key is None:
            continue
        g = out.setdefault(key, {"facts": [], "open": None, "close": None})
        g["facts"].append(f)
        part = role_of(f)[2]
        if part and (g[part] is None or _order(f) > _order(g[part])):
            g[part] = f
    return out


def status(g: dict) -> str | None:
    """照玩家聽到的：起頭之後有沒有聽說了結。沒有起頭（只聽過後續）回 None。"""
    if g["open"] is None:
        return None
    if g["close"] is not None and _order(g["close"]) > _order(g["open"]):
        c = g["close"]
        return ENDING.get(f"tension:{c['data'].get('arc')}" if c["type"] == "tension" else c["type"], "聽說有了下文")
    return ""


def ids(w, groups: dict, pos: dict) -> dict[tuple, str]:
    """每一件麻煩一個代號：玩家最早聽到的那一條事實的 id（跟見聞錄的 key 同一種，不帶任何人的 id）。"""
    return {k: min(g["facts"], key=lambda f: pos.get(f["id"], len(pos)))["id"] for k, g in groups.items()}
