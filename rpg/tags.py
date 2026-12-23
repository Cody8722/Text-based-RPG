"""句子標籤的來源紀錄（輸出層，標籤第二批）。

產生句子零件的地方（叫人名的函式、說話層挑故事與時間詞、場面描寫挑句子、場面開場的句型……）
在產生那一截文字的當下，順手記下「這一截是什麼」：

    tags.note(w, 那一截文字, who="zhao", how="name")
    tags.note(w, 那一截文字, fact="f12", when="昨天", day=5)

sim.beat 收到一個片段時，把「文字確實出現在這個片段裡」的那幾筆紀錄收進片段的標籤（sim.TAG_KEYS），
其餘的留著（可能是下一個片段的零件）。標籤因此是產生句子的那一刻寫下的結構，不是事後從句子裡猜的。

- 只在記憶體裡：不進存檔、不進世界雜湊、不送前端；不擲骰、不碰 world.rng。
- 每個玩家動作開始時清空（player.perform）；同一步裡最多留 MAX 筆（舊的先丟）。
- 「這一截文字有沒有出現在片段裡」是對照零件與成品，不是解讀句意：零件是誰、講哪件事，都由產生它的程式寫下。
"""

from __future__ import annotations

MAX = 3000
_ATTR = "_tagbuf"


def _buf(w) -> list:
    buf = w.__dict__.get(_ATTR)
    if buf is None:
        buf = w.__dict__[_ATTR] = []
    return buf


def reset(w):
    w.__dict__[_ATTR] = []


def note(w, frag: str | None, **data) -> str | None:
    """記下一截文字是什麼。回傳原文字，方便包在回傳值外面用。"""
    if w is None or not frag:
        return frag
    buf = _buf(w)
    buf.append((frag, data))
    if len(buf) > MAX:
        del buf[: len(buf) - MAX]
    return frag


def named(w, ref, text: str, how: str) -> str:
    """叫人名的函式回傳之前呼叫：記下這一截叫的是誰、怎麼叫的（name＝叫出名字、role＝只說身分）。"""
    if ref and ref != "player" and text:
        note(w, text, who=ref, how=how)
    return text


def quoted_at(text: str, pos: int) -> bool:
    """這個位置是不是別人說的話：「」裡（可以巢狀），或同一行裡全形冒號後面（「街坊們說的都是同一件事：……」）。"""
    line_start = text.rfind("\n", 0, pos) + 1
    d, said = 0, False
    for ch in text[line_start:pos]:
        if ch == "「":
            if not d:
                said = False    # 冒號後面接的是引號（「某某一搭：「……」」）：說的話到引號收起來就完了，後面又是旁白
            d += 1
        elif ch == "」":
            d = max(0, d - 1)
        elif ch == "：" and not d:
            said = True
    return d > 0 or said


def collect(w, text: str) -> dict:
    """把出現在這段文字裡的零件紀錄收成標籤欄位。"""
    buf = w.__dict__.get(_ATTR)
    if not buf or not text:
        return {}
    out: dict = {}
    mentions, seen = [], set()
    latest = set()
    used = []
    # 從最新的紀錄往回看：同一截文字、同一類紀錄只認最近的那一筆（同一步裡跨過半夜，
    # 先前替別件事產生的「昨天」、替別人產生的「一個挑夫」不會被誤認成這一句的零件）
    for i in range(len(buf) - 1, -1, -1):
        frag, data = buf[i]
        sort = (frag, "who" in data, tuple(sorted(data)) if "who" not in data else data.get("how"))
        if sort in latest:
            continue
        pos = text.find(frag)
        if pos < 0:
            continue
        latest.add(sort)
        if "who" in data:
            # 同一截文字在片段裡出現幾次就記幾次（第二次可能在引號外）
            start = 0
            while pos >= 0:
                key = (data["who"], data["how"], pos)
                if key not in seen:
                    seen.add(key)
                    mentions.append({"id": data["who"], "how": data["how"], "text": frag, "at": pos,
                                     "quoted": quoted_at(text, pos)})
                start = pos + len(frag)
                pos = text.find(frag, start)
            continue
        if data.get("verbatim"):
            # 玩家自己打的字（照錄）：裡頭的人名是玩家自己說的，記下位置
            out.setdefault("verbatim", []).append([pos, pos + len(frag), data["verbatim"]])
            continue
        if "_day" in data and data["_day"] != getattr(w, "day", data["_day"]):
            # 「今天」「昨天」是替那一天挑的詞：挑完沒用上、過了半夜還留著的，不能被後來的句子認走
            continue
        if "whens" in data:
            # 時間詞是替某一句話挑的零件，收進那一句就用掉了：「今天」「昨天」這種短詞，
            # 同一步裡後面的旁白（「只是今天身子緩不過來」）碰巧也有，不能再被認成那件事的時間詞
            used.append(i)
        for k, v in data.items():
            if k.startswith("_"):      # 紀錄自己用的欄位（_day），不是標籤
                continue
            if k in LIST_KEYS:
                lst = out.setdefault(k, [])
                item = v      # 一筆紀錄是清單裡的一項（whens 一項是 [詞, fid]）
                if item not in lst:
                    lst.append(item)
            else:
                out.setdefault(k, v)
    for i in used:          # 由後往前排，刪了不影響前面的位置
        del buf[i]
    if mentions:
        # 地名裡帶著人名（「老王酒館」）：那一截是地名，不是點了那個人
        places = _place_spans(text)
        mentions = [m for m in mentions
                    if not any(a <= m["at"] and m["at"] + len(m["text"]) <= e and e - a > len(m["text"]) for a, e in places)]
    if mentions:
        # 較長的叫法優先（「另一個衙役」裡面也有「衙役」）：被更長的同位置紀錄蓋住的短紀錄丟掉
        mentions.sort(key=lambda m: (m["at"], -len(m["text"])))
        kept, end = [], -1
        for m in mentions:
            if m["at"] < end:
                continue
            kept.append(m)
            end = m["at"] + len(m["text"])
        out["mentions"] = kept
    return out


def _place_spans(text: str) -> list[tuple[int, int]]:
    from .content.locations import LOCATIONS

    out = []
    for L in LOCATIONS.values():
        nm = L.get("name") or ""
        pos = text.find(nm) if nm else -1
        while pos >= 0:
            out.append((pos, pos + len(nm)))
            pos = text.find(nm, pos + len(nm))
    return out


def tag_plain(w, beats: list[dict]):
    """不是經 sim.beat 產生的片段（開場那幾段）：照樣把來源紀錄收成標籤。"""
    for b in beats:
        if "tag" not in b:
            got = collect(w, b.get("text") or "")
            if got:
                b["tag"] = got


# 標籤裡是清單的欄位（同一片段可以有好幾筆）
LIST_KEYS = {"facts", "whens", "claims", "opening", "bystander", "chains"}
