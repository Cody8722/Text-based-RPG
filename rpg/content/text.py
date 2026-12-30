"""所有由 Python 產生的文字模板。

沒有 LLM 時，遊戲完全靠這些模板也要讀起來像樣；有 LLM 時，這些模板是「已確定的事實」，
說書人只能潤飾、不能改寫結果。
"""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar

from .. import tags
from ..scenery import FEW, when
from .locations import LOCATIONS, PERIODS

# 玩家視角：見聞錄這類「玩家自己記得的事」用玩家知道的叫法——聽過名字才叫名字，不然只說身分。
_PLAYER_VIEW: ContextVar = ContextVar("player_view", default=None)


@contextmanager
def player_view(w):
    """在這個區塊裡產生的文字，人名一律照玩家知道的來叫（known_name）。只影響措辭。"""
    tok = _PLAYER_VIEW.set({"w": w, "heard": heard_names(w)})
    try:
        yield
    finally:
        _PLAYER_VIEW.reset(tok)


def ref_name(w, ref):
    """說故事、記見聞時怎麼叫一個人：平常是他的稱呼；在 player_view 裡照玩家知道的叫。"""
    ctx = _PLAYER_VIEW.get()
    if ctx is not None and ref in w.npcs:
        return known_name(w, ref, ctx["heard"])
    return w.name(ref)      # w.name 自己會記下點了誰


def _n(w, ref):
    return ref_name(w, ref) if ref else "某人"


# ---------------- 玩家認得一個人的兩種方式：見過臉、聽過名字 ----------------
# 見過面（臉）：在同一個地方待過（player["last_seen"] 記著）。聽過名字：從別人嘴裡、告示上聽到過。
# 兩者各自成立；對得上（當面報過名字，記在 player["met"]）才知道「這張臉就是那個名字」。
def heard_names(w) -> set:
    """玩家從別人口中、告示上聽過名字的人（從玩家知道的事與來源推出來，不另外記）。"""
    out = set()
    for fid, info in w.player["knows"].items():
        src = info.get("src")
        if src not in w.npcs and src not in ("town", "notice"):
            continue
        f = w.facts.get(fid)
        if not f:
            continue
        v = info.get("view")
        refs = (v.get("actor"), v.get("host")) if v is not None else f["roles"].values()
        out.update(r for r in refs if r in w.npcs)
    return out


def knows_face(w, ref) -> bool:
    return ref in w.player["met"] or ref in w.player.get("last_seen", {})


def knows_name(w, ref, heard: set | None = None) -> bool:
    return ref in w.player["met"] or ref in (heard if heard is not None else heard_names(w))


def known_name(w, ref, heard: set | None = None) -> str:
    """玩家記得的叫法：聽過名字就叫名字，不然只說身分。"""
    n = w.npcs.get(ref)
    if not n:
        return w.name(ref)
    if knows_name(w, ref, heard):
        return tags.named(w, ref, n["call"], "name")
    return tags.named(w, ref, f"一個{n['role']}", "role")


def known_label(w, ref, heard: set | None = None) -> str:
    """選項上怎麼稱呼一個人：聽過名字叫名字；只見過臉的是「見過的那個某某」；都沒有就是「一個某某」。"""
    n = w.npcs.get(ref)
    if not n:
        return w.name(ref)
    if knows_name(w, ref, heard):
        return tags.named(w, ref, n["call"], "name")
    return tags.named(w, ref, f"見過的那個{n['role']}" if knows_face(w, ref) else f"一個{n['role']}", "role")


def unclear_note(w, refs, heard: set | None = None) -> str:
    """見聞錄裡的人，玩家哪一半不清楚：聽過名字但對不上臉的「不清楚長相」，只見過的「不清楚名字」。"""
    heard = heard if heard is not None else heard_names(w)
    parts = []
    for r in refs:
        n = w.npcs.get(r)
        if not n or r in w.player["met"]:
            continue
        if r in heard:
            parts.append(f"{n['call']}：不清楚長相")
        else:
            parts.append(f"一個{n['role']}：不清楚名字" + ("" if knows_face(w, r) else "，也沒見過"))
    return "；".join(dict.fromkeys(parts))


def seen_name(w, ref):
    """旁白（玩家親眼看到、親耳聽到的那一句）怎麼叫這個人：認識的叫名字，沒對上臉的只說身分。
    玩家角色叫不出名字的人，畫面上也不能替他叫出來（資訊不越權）。"""
    if ref == "player":
        return "你"
    n = w.npcs.get(ref) if ref else None
    if not n:
        return _n(w, ref)
    if ref in w.player["met"]:
        return tags.named(w, ref, n["call"], "name")
    return tags.named(w, ref, f"一個{n['role']}", "role")


def seen_noun(w, ref):
    """接在修飾語後面（「巡夜的＿」「旁邊的＿」「背著小包袱的＿」）怎麼叫這個人：認識的叫名字，沒對上臉的只說身分。
    跟 seen_name 的差別：seen_name 給不認識的人「一個某某」，那是能單獨站著的說法；放在「的」後面就成了
    「巡夜的一個巡檢所捕頭」。修飾語已經把人指出來了，後面只接身分本身。"""
    if ref == "player":
        return "你"
    n = w.npcs.get(ref) if ref else None
    if not n:
        return _n(w, ref)
    if ref in w.player["met"]:
        return tags.named(w, ref, n["call"], "name")
    return tags.named(w, ref, n["role"], "role")


def of(name: str) -> str:
    """「某人的」：身分本身以「的」結尾（替人收帳的）就不再疊一個「的」。"""
    return name if name.endswith("的") else name + "的"


END_MARKS = "。！？；，、"


def bare(text: str) -> str:
    """一件事的內容（事實 data 裡的 text）不帶句尾標點：句號一律由說出口、寫進見聞錄的那一層加。
    舊存檔裡有些事實的內容自己帶了句號（鎮外衝擊結束那幾句），讀的時候也照這條收掉，才不會變成「。。」。"""
    return (text or "").rstrip(END_MARKS)


def fill(tpl: str, **kw) -> str:
    """像 str.format 一樣把稱呼填進句型；填進去的稱呼以「的」結尾（替人收帳的）、句型接著又是「的」時，
    只留一個「的」（「替人收帳的的手」→「替人收帳的手」）。只看填進去的接縫，不動句型本身的字。"""
    from string import Formatter

    out, tail_de = [], False
    for lit, field, spec, conv in Formatter().parse(tpl):
        if tail_de and lit.startswith("的"):
            lit = lit[1:]
        out.append(lit)
        if field is None:
            tail_de = False
            continue
        val = format(kw[field], spec or "")
        out.append(val)
        tail_de = val.endswith("的")
    return "".join(out)


def seen_names(w, refs: dict) -> dict:
    """一句旁白裡的幾個角色（key → 人）：不認識的同一個人第二次出現叫「那個某某」；
    兩個不認識的人身分一樣，後一個叫「另一個某某」。回傳 key → (第一次的叫法, 之後的叫法)。"""
    out = {}
    used_roles = {}
    for k, ref in refs.items():
        n = w.npcs.get(ref) if ref else None
        if not n or ref in w.player["met"]:
            name = seen_name(w, ref)
            out[k] = (name, name)
            continue
        role = n["role"]
        first = f"一個{role}" if used_roles.get(role, ref) == ref else f"另一個{role}"
        used_roles.setdefault(role, ref)
        later = f"那個{role}" if first.startswith("一個") else f"另一個{role}"
        out[k] = (tags.named(w, ref, first, "role"), tags.named(w, ref, later, "role"))
    return out


def _loc(place):
    return LOCATIONS[place]["name"] if place in LOCATIONS else (place or "某處")


# ---------------- 數字怎麼說（第六輪試玩第 11 項） ----------------
# 畫面上的次數、天數、人數、時辰數一律用中文說，同一個函式產生，不再各處各寫一張只到十的小表
# （原本小表查不到就退回阿拉伯數字，才會「來過兩次」「來過4次」混著出現）。錢數照舊是帳目寫法（阿拉伯數字）。
_DIG = "零一二三四五六七八九"


def cn_int(k: int) -> str:
    """整數的中文寫法（第二天的「二」）：十一、二十、一百零五、一千二百。一萬以上照阿拉伯數字。"""
    k = int(k)
    if k < 0:
        return "負" + cn_int(-k)
    if k < 10:
        return _DIG[k]
    if k < 20:
        return "十" + (_DIG[k - 10] if k % 10 else "")
    if k < 100:
        return _DIG[k // 10] + "十" + (_DIG[k % 10] if k % 10 else "")
    if k < 10000:
        unit, size = ("百", 100) if k < 1000 else ("千", 1000)
        head, rest = divmod(k, size)
        if not rest:
            return _DIG[head] + unit
        tail = cn_int(rest)
        if rest < size // 10:
            tail = "零" + tail
        elif 10 <= rest < 20:
            tail = "一" + tail
        return _DIG[head] + unit + tail
    return str(k)


def cn_count(k: int) -> str:
    """量詞前面的數（兩次、兩個人、兩百文）：二在量詞前說「兩」。"""
    s = cn_int(k)
    return "兩" + s[1:] if s.startswith("二") and (k == 2 or s[1:2] in ("百", "千")) else s


def cn_num(k: int) -> str:
    return cn_count(k)


# ---------------- 傳聞說重／說輕時，講的人順口帶上的那句 ----------------
# 只是這個版本自己的說法（講的人怎麼說，就怎麼記），不透露這個版本是真是假、也不說講的人為什麼這麼說
SLANT_TAIL = {
    "harsh": {"fight": "，下手可狠了", "debt_beating": "，下手可狠了", "gamble_loss": "，輸得精光",
              "_": "，聽說還不是頭一回"},
    "soft": {"fight": "，其實也就推搡了幾下", "debt_beating": "，其實也就推搡了幾下", "gamble_loss": "，也不算多",
             "_": "，說起來也不是什麼大事"},
    "shield": {"fight": "，八成是對方先惹的事", "debt_beating": "，人家也是照規矩辦事",
               "debt_warning": "，人家也是照規矩辦事", "debt_threat": "，人家也是照規矩辦事",
               "property_seized": "，人家也是照規矩辦事", "gamble_loss": "，誰沒個手氣背的時候",
               "gamble_win": "，不過是碰上了好手氣", "_": "，這裡頭八成有什麼誤會"},
}
# 「_」那句只配得上這幾類事（偷、指認、抓人、欠債）；其他的事（賭輸、進鎮、生病……）說重說輕不另加一句，免得接錯話
SLANT_GENERIC = {
    "harsh": {"theft", "caught_stealing", "theft_report", "accusation", "arrest", "bribe", "petty_theft_past",
              "loan", "rent_unpaid", "debt_warning", "debt_threat", "property_seized", "wages_unpaid"},
    "soft": {"theft", "caught_stealing", "theft_report", "accusation", "arrest", "bribe", "petty_theft_past",
             "loan", "rent_unpaid", "debt_warning", "debt_threat", "property_seized", "wages_unpaid", "trade_rivalry"},
    "shield": {"theft", "caught_stealing", "accusation", "arrest", "bribe", "petty_theft_past", "false_accusation",
               "wild_accusations", "inquiry_dropped"},
}


def slant_tail(f: dict) -> str:
    how = f["data"].get("slant")
    if not how or how not in SLANT_TAIL or (f["type"] == "fight" and f["data"].get("escaped")):
        return ""
    pool = SLANT_TAIL[how]
    if f["type"] in pool:
        return pool[f["type"]]
    return pool["_"] if f["type"] in SLANT_GENERIC[how] else ""


# ---------------- 一個人為什麼變了：經歷改寫了傾向之後做的事，旁人說起來會帶上原因 ----------------
BECAUSE_TAIL = {
    "helped": "——{x}說，自己落難的時候也有人拉過一把",
    "repaid": "——{x}說，借出去的錢人家都守信還了",
    "robbed": "——自從被人偷過，{x}就誰也不太信了",
    "beaten": "——自從挨過那頓打，{x}對誰都留著一手",
    "wronged": "——自從被人平白冤枉過，{x}就不太信人了",
    "burned": "——{x}借出去的錢打過水漂，從此就不太肯借了",
}
BECAUSE_ROLE = {"loan": "lender", "loan_refused": "lender", "help_money": "giver"}


def because_tail(w, f: dict, speaker: str | None = None, listener: str = "player", as_seen: bool = False) -> str:
    why = f["data"].get("because")
    role = BECAUSE_ROLE.get(f["type"])
    if not why or why not in BECAUSE_TAIL or not role:
        return ""
    ref = f["roles"].get(role)
    x = "我" if speaker and ref == speaker else "那個外地人" if ref == "player" and listener != "player" else \
        "對方" if as_seen else _n(w, ref)       # 旁白裡這個人前面已經出現過了
    return fill(BECAUSE_TAIL[why], x=x)


# 打架事實裡記的原因（behaviors.r_fight 的 reason）→ 說出口的樣子；沒列的原因不說
FIGHT_WHY = {"報仇": "，說是為了報仇"}


# ---------------- 事實 → 一句話（見聞錄、傳話、算命都用它） ----------------
def fact_text(w, f: dict, speaker: str | None = None, listener: str = "player", as_seen: bool = False) -> str:
    """as_seen：這是旁白（玩家親眼看到的），不認識的人只說身分（seen_name）。"""
    out = _fact_text(w, f, speaker=speaker, listener=listener, as_seen=as_seen)
    tail = slant_tail(f) + because_tail(w, f, speaker=speaker, listener=listener, as_seen=as_seen)
    if tail and out.endswith("。"):
        out = out[:-1] + tail + "。"
    return out


def owned_thing(w, name: str, owner: str | None) -> str:
    """產業名裡已經帶著主人（「陳伯的雜貨攤」），句子又寫「{主人}的{產業}」時，拿掉重複的那一截。"""
    n = getattr(w, "npcs", {}).get(owner) if owner else None
    if n and name:
        for alias in (n.get("call"), n.get("name")):
            if alias and name.startswith(alias + "的"):
                return name[len(alias) + 1:]
    return name


def unmet_owner_stripped(w, name: str) -> str:
    """產業名帶著主人的名字（「某某的雜貨攤」）：玩家還沒對上那個人的臉，旁白就只說「雜貨攤」（資訊不越權）。"""
    met = w.player.get("met", [])
    for nid, n in getattr(w, "npcs", {}).items():
        if nid in met:
            continue
        for alias in (n.get("call"), n.get("name")):
            if alias and name.startswith(alias + "的"):
                return name[len(alias) + 1:]
    return name


# ---- 自己講自己的事：所有說法（spoken 的口語句、fact_text 的事實句——偷聽、轉告、選項都走這裡）共用同一套判斷 ----
def self_role(role: str) -> str:
    """自報來歷：用自己的說法（npcs.DRIFTER_SELF），不用旁人的眼光（「來路不明」是別人的看法）。"""
    from .npcs import DRIFTER_SELF

    return DRIFTER_SELF.get(role, role)


def self_ill_now(w, speaker: str | None) -> str:
    """講自己生病的人此刻怎樣：bed＝還躺著（才說得出「病倒了」）、ill＝病著但起來走動了、well＝好了。"""
    n = getattr(w, "npcs", {}).get(speaker) if speaker else None
    if not n or n.get("bedridden"):
        return "bed"
    return "ill" if n.get("condition") == "ill" else "well"


SELF_ILL_FACT = {"bed": "我病倒了。", "ill": "我病了一場，到現在還沒好利索。", "well": "我病了一場，這會兒好多了。"}


def _self_ref(w, text: str, speaker: str | None) -> str:
    """寫好的一句話裡帶著人名（舊恩怨的原因、告示）：那個人自己講的時候，把自己的名字換成「我」。"""
    if not speaker or speaker not in getattr(w, "npcs", {}) or not text:
        return text
    keep = {}
    for i, loc in enumerate(sorted({x["name"] for x in LOCATIONS.values()}, key=len, reverse=True)):
        if loc in text:                      # 地名裡的人名（老王酒館）不換
            keep[f"\x00{i}\x00"] = loc
            text = text.replace(loc, f"\x00{i}\x00")
    for alias in sorted({w.npcs[speaker].get("name", ""), _n(w, speaker)}, key=len, reverse=True):
        if alias:
            text = text.replace(alias, "我")
    for k, loc in keep.items():
        text = text.replace(k, loc)
    return text


def _fact_text(w, f: dict, speaker: str | None = None, listener: str = "player", as_seen: bool = False) -> str:
    """speaker：說這句話的人（提到自己時用「我」）；listener：聽的人（是玩家時，提到玩家用「你」）。"""
    r, d, t = f["roles"], f["data"], f["type"]

    def g(k):
        ref = r.get(k)
        if speaker and ref == speaker:
            return "我"
        if ref == "player" and listener != "player":
            from .. import bonds

            return bonds.player_called(w)
        if ref and ref == listener:
            return "你"     # 當面講到聽的人自己：叫「你」
        return seen_name(w, ref) if as_seen else _n(w, ref)

    def gn(k):
        """接在修飾語後面（「錢袋的＿」「巡夜的＿」）的叫法：親眼看到時不認識的人只接身分，不接「一個某某」。"""
        ref = r.get(k)
        if as_seen and ref and ref != speaker and ref != listener and ref != "player":
            return seen_noun(w, ref)
        return g(k)

    amt = d.get("amount")
    if t == "grudge":
        reason = _self_ref(w, d.get("reason", ""), speaker)
        return f"{g('a')}和{g('b')}之間有過節：{reason}。"
    if t == "loan":
        extra = f"，還拿{d['secured']}作抵押" if d.get("secured") else ""
        guar = f"，{g('guarantor')}是保人" if r.get("guarantor") else ""
        span = d.get("due", f["day"]) - f["day"]
        when = f"說好{cn_count(span)}天內還清" if span > 0 else "說好立刻就還"
        return f"{g('borrower')}欠{g('lender')}{amt}文，{when}{extra}{guar}。"
    if t == "loan_repaid":
        return f"{g('borrower')}把欠{g('lender')}的錢還清了。"
    if t == "loan_refused":
        return f"{g('borrower')}開口跟{g('lender')}借錢，對方沒肯借。"
    if t == "debt_paid_by":
        return f"{g('payer')}替{g('debtor')}還清了欠{g('lender')}的{amt}文。"
    if t == "debt_warning":
        return f"{g('collector')}找上{g('debtor')}，說欠{g('lender')}的錢已經過期了。"
    if t == "debt_threat":
        return f"{g('collector')}揪住{g('debtor')}的衣領當眾逼債，要人把欠{g('lender')}的錢吐出來。"
    if t == "debt_beating":
        return f"{g('attacker')}為了討{g('lender')}的債，把{g('victim')}打傷了。"
    if t == "property_seized":
        return f"{g('lender')}收走了{g('debtor')}的{owned_thing(w, d.get('property', '產業'), f['roles'].get('debtor'))}抵債。"
    if t == "debt_transferred":
        return f"{g('debtor')}還不出錢，{g('lender')}的債落到了保人{g('guarantor')}頭上。"
    if t == "debt_forgiven":
        return f"{g('lender')}免了{g('borrower')}的債。"
    if t == "theft":
        return f"{g('thief')}從{_loc(f['place'])}偷走了{g('victim')}{amt}文錢。"
    if t == "theft_report":
        return f"{g('victim')}在{_loc(f['place'])}丟了{amt}文錢，還不知道是誰偷的。"
    if t == "caught_stealing":
        if r.get("catcher"):
            return f"{g('thief')}摸了{g('victim')}的錢袋想跑，被{g('catcher')}當場攔了下來。"
        return f"{g('thief')}想偷{g('victim')}的錢，被當場撞破。"
    if t == "thief_stopped":
        return f"{g('helper')}在{_loc(f['place'])}攔下了摸走{g('target')}錢袋的{gn('attacker')}，錢都還了回去。"
    if t == "quarrel":
        tail = ""
        if r.get("mediator"):
            tail = f"，後來{g('mediator')}出面勸開了"
        elif r.get("backer"):
            tail = f"，{g('backer')}幫著{g('a') if d.get('backed') == r.get('a') else g('b')}說話"
        elif d.get("escalated"):
            tail = "，吵著吵著就動了手"
        return f"{g('a')}和{g('b')}在{_loc(f['place'])}當街吵了一架{tail}。"
    if t == "collapse":
        tail = f"，是{g('helper')}扶起來的" if r.get("helper") else "，好一陣子沒人扶"
        return f"{g('who')}在{_loc(f['place'])}突然倒在地上{tail}。"
    if t == "fight":
        why = FIGHT_WHY.get(d.get("reason"), "") if d.get("reason") else ""   # 內部的原因標記不直接印出來
        if d.get("escaped"):        # 孩子跟大人：拉扯一陣，沒傷著人（limits.overpowers）
            return f"{g('attacker')}在{_loc(f['place'])}跟{g('victim')}拉扯了一陣，沒傷著人{why}。"
        hurt = "我" if g('victim') == "我" else "你" if g('victim') == "你" else "人"
        return f"{g('attacker')}在{_loc(f['place'])}對{g('victim')}動了手，把{hurt}打傷了{why}。"
    if t == "gamble_loss":
        return f"{g('who')}在賭坊輸了{amt}文。"
    if t == "gamble_win":
        return f"{g('who')}在賭坊贏了{amt}文。"
    if t == "help_money":
        return f"{g('giver')}拿了{amt}文給{g('receiver')}應急。"
    if t == "secret_support":
        return f"{g('patron')}一直暗中替{g('beneficiary')}付藥錢，從沒讓人知道。"
    if t == "medicine":
        return f"{g('giver')}給{g('receiver')}送了一帖藥。"
    if t == "ill":
        if g('who') == "我":            # 自己講自己：照此刻的樣子說（好好站著說話的人不說「病倒了」）
            return SELF_ILL_FACT[self_ill_now(w, speaker)]
        return f"{g('who')}病倒了。"
    if t == "worse":
        return f"{g('who')}的病一天比一天重。"
    if t == "recovered":
        return f"{g('who')}的身子好些了。"
    if t == "death":
        cause = d.get("cause_text", "")
        return f"{g('who')}過世了{('，' + cause) if cause else ''}。"
    if t == "arrest":
        if d.get("spot"):        # 巡的人當場扣下（sanction.spot）
            paid = f"，賠了{d['paid']}文" if d.get("paid") else ""
            return f"{g('guard')}當場以「{d.get('charge', '犯事')}」把{g('suspect')}扣進了巡檢所{paid}。"
        return f"{g('guard')}以「{d.get('charge', '犯事')}」把{g('suspect')}抓進了巡檢所。"
    if t == "officer_disciplined":
        if d.get("dismissed"):
            return f"{g('who')}犯的事傳到了上頭，丟了巡檢所的差事。"
        return f"{g('who')}犯的事傳到了上頭，被停了差、扣了俸。"
    if t == "officer_reinstated":
        if d.get("how") == "paid":
            return f"{g('who')}託{g('via')}走了門路，又回巡檢所當差了。"
        return f"{g('who')}去上頭求了情，差事又給了回來。"
    if t == "officer_appointed":
        return f"縣裡派{g('who')}接了{g('former')}在巡檢所的差事。"
    if t == "release":
        return f"{g('who')}從巡檢所的拘房放出來了。"
    if t == "bribe":
        return f"{g('briber')}塞錢給{g('guard')}，把{g('prisoner')}從拘房弄了出來。"
    if t == "sighting":
        shown = w.display_day(f["day"]) if hasattr(w, "display_day") else 0
        when = (f"第{cn_int(shown)}日" if shown >= 1 else "你來鎮上之前，有一天") + PERIODS[f.get("period", 0)]
        verb = "從" + _loc(f["place"]) + "門前走過" if d.get("how") == "pass" else "在" + _loc(f["place"])
        return f"{g('witness')}說，{when}看見{g('who')}{verb}。"
    if t == "trail_seen":
        return f"有人說，那陣子看見{g('who')}從那一帶匆匆走過。"
    if t == "private_shop":
        what = {"wine": "賣起私酒", "gamble": "擺了一桌小賭局", "pawn": "私下放錢給街坊應急"}.get(d.get("kind"), "偷偷做起買賣")
        return f"{g('who')}在家裡{what}，沒跟官府報過。"
    if t == "private_shop_reported":
        what = {"wine": "賣私酒", "gamble": "擺小賭局", "pawn": "私下放錢"}.get(d.get("kind"), "私下做買賣")
        return f"{g('reporter')}到巡檢所跟{gn('guard')}說，{g('who')}在家裡{what}。"
    if t == "private_shop_fined":
        what = {"wine": "私酒", "gamble": "小賭局", "pawn": "私下放錢"}.get(d.get("kind"), "私下的買賣")
        tail = "，沒賣完的酒也被拎走了" if d.get("seized") else ""
        return f"{g('who')}在家裡的{what}被上門巡查的{gn('guard')}查到，罰了{d.get('amount', 0)}文，只好收了{tail}。"
    if t == "curfew_fine":
        return f"{g('who')}深夜在街上被巡夜的{gn('guard')}攔下，罰了{d.get('amount', 0)}文。"
    if t == "fled":
        how = "搭船" if d.get("via") == "boat" else "趁天沒亮出了鎮口"
        return f"{g('who')}{how}離開了青石鎮，沒說要去哪。"
    if t == "arrival":
        who = g('who')
        if who == "我":                 # 自己講自己剛來
            return f"我剛到青石鎮，是個{self_role(d.get('role', '外地人'))}。"
        if who.startswith("一個"):      # 叫不出名字（旁白、玩家視角）：生面孔就只是生面孔
            return f"鎮上來了個生面孔，看起來是{d.get('role', '外地人')}。"
        return f"鎮上來了個生面孔：{who}，看起來是{d.get('role', '外地人')}。"
    if t == "rent_unpaid":
        return f"{g('tenant')}付不出這七天給{g('landlord')}的租錢。"
    if t == "evicted":
        return f"{g('landlord')}收回了{g('tenant')}的鋪位。"
    if t == "trader":
        return "我這趟進鎮，帶來一批藥材和南貨。" if g('trader') == "我" else f"行商{g('trader')}進鎮了，帶來一批藥材和南貨。"
    if t == "news":
        return f"{_self_ref(w, bare(d.get('text', '')), speaker)}。"
    if t == "need":
        return f"{g('who')}{bare(d.get('text', '有難處'))}。"
    if t == "smuggling":
        return f"{g('boatman')}三更半夜替{g('boss')}運一些見不得光的貨。"
    if t == "hidden_savings":
        return f"{g('who')}在某個地方藏了一筆不小的錢。"
    if t == "petty_theft_past":
        return f"{g('who')}手腳不乾淨，以前偷過東西。"
    if t == "secret_love":
        return f"{g('lover')}心裡喜歡{g('beloved')}，只是一直沒說出口。"
    if t == "guard_gambles":
        return f"{g('who')}下了差常常窩在賭坊，帳上還欠著不少。"
    if t == "accusation":
        return f"{g('accuser')}說，偷{g('victim')}錢的人就是{g('accused')}。"
    if t == "clue":
        return f"在{_loc(f['place'])}找到{d.get('what', '一點痕跡')}，看起來跟{g('suspect')}有關。"
    # ---- 說出口的話的後果（rpg/accuse.py、prying.py、promises.py）
    if t == "case_solved":
        return f"偷{g('victim')}錢的{gn('thief')}被抓了，贓款也從身上搜了出來。"
    if t == "accusation_upheld":
        return f"{g('accuser')}當初跟捕頭指認{g('accused')}偷了{g('victim')}的錢，指認得沒錯。"
    if t == "false_accusation":
        return f"{g('accuser')}跟捕頭說偷{g('victim')}錢的是{g('accused')}，結果賊另有其人——{g('accused')}是被冤枉的。"
    if t == "wild_accusations":
        return f"{g('accuser')}為了{g('victim')}丟錢的事，一連在捕頭面前指認了{cn_num(d.get('count', 3))}個人。"
    if t == "inquiry_dropped":
        return f"{g('accuser')}跟捕頭指認{g('accused')}偷了{g('victim')}的錢，捕頭查過，查無實據。"
    if t == "case_cold" and d.get("attempt"):
        return f"{g('victim')}被人摸錢袋那件案子，{g('guard')}擱下不查了。"
    if t == "case_cold":
        return f"{g('victim')}丟錢那件案子，{g('guard')}查不出下落，擱下不查了。"
    if t == "denial":
        if g('who') == "我":
            return f"是{g('accuser')}在捕頭面前冤枉了我，這話我逢人都要說。"
        return f"{g('who')}逢人就說，是{g('accuser')}在捕頭面前冤枉了自己。"
    if t == "prying":
        return f"{g('pryer')}一天裡到處跟人打聽{g('about')}的事。"
    if t == "promise":
        return f"{g('promiser')}答應了{g('promisee')}：{d.get('what', '一件事')}。"
    if t == "promise_kept":
        return f"{g('promiser')}答應{g('promisee')}的事做到了：{d.get('what', '那件事')}。"
    if t == "promise_broken":
        return f"{g('promiser')}答應{g('promisee')}的事沒做到：{d.get('what', '那件事')}。"
    if t == "quit_job":
        return f"{g('who')}不在{_loc(d.get('place'))}幹活了。"
    if t == "fired":
        return f"{g('owner')}把{g('who')}辭退了。"
    if t == "wages_unpaid":
        return f"{g('employer')}已經好幾天沒付{g('who')}工錢了。"
    if t == "found_purse":
        return f"{g('who')}在路邊撿到一個錢袋，裡頭有{amt}文。"
    if t == "fire":
        prop = owned_thing(w, d.get('property', '鋪子'), r.get('owner'))      # 「老何的船」不再疊成「老何的老何的船」
        return f"{g('owner')}的{_self_ref(w, prop, speaker)}半夜起了一場小火，燒掉不少東西。"
    if t == "dog_bite":
        return f"{g('who')}被一條野狗咬傷了腿。"
    if t == "letter":
        return f"{g('who')}收到一封外地寄來的信。"
    if t == "rescue":
        return f"{g('helper')}替{g('target')}擋下了{g('attacker')}。"
    if t == "tension":
        arc = d.get("arc", "") + ("_side" if d.get("side") else "")
        return fill(TENSION_TEXT.get(arc, TENSION_TEXT["luck"]), who=g("who"), a=g("a"), b=g("b"),
                    over=d.get("over", ""))
    if t == "invited":
        return f"{g('host')}請{g('guest')}到家裡吃了頓飯。"
    if t == "vouch":
        return f"{g('guard')}要帶走{g('for')}時，{g('voucher')}出面作了保。"
    if t == "persuade":
        return f"{g('helper')}好說歹說，勸住了{g('attacker')}。"
    if t == "trained":
        return f"{g('who')}在鐵家武館跟鐵師傅學了一陣拳。"
    if t == "grieving":
        return f"{g('who')}失去了{g('lost')}，整個人都變了。"
    if t == "revenge_vow":
        return f"{g('who')}認定是{g('target')}害的，放話絕不放過{g('target')}。"
    if t == "hired":
        return f"{g('owner')}雇了{g('who')}到{_loc(d.get('place'))}幹活。"
    if t == "act":
        from .. import views

        knower = speaker or listener
        info = (w.ent(knower)["knows"].get(f["id"]) if knower == "player" or knower in w.npcs else None) or {}
        return views.render(w, f, info.get("view"), speaker=speaker, listener=listener) + "。"
    if t == "trade_rivalry":
        return f"{g('rival')}嫌{g('who')}在市集擺攤{d.get('trade', '')}，搶了自己的生意。"
    if t == "took_over_trade":
        return (f"{g('who')}接手了{g('from')}那門雜貨生意，往後藥鋤、藥簍也找{g('who')}買。" if f["roles"].get("from")
                else f"{g('who')}做起了賣藥鋤、藥簍的生意。")
    if t == "charity":
        return f"{g('giver')}在土地廟前熬粥，分給逃難來的人。"
    if t == "player_work":
        return f"{g('who')}在{_loc(f['place'])}幹了一陣活。"
    if t == "lost_in_crowd":
        return f"{g('who')}跟{g('with')}在{_loc(f['place'])}看燈，人一擠就走散了。"
    if t == "reunited":
        how = d.get("how")
        if how == "found" and r.get("helper"):
            return f"{g('who')}看燈跟{g('with')}走散了，{g('helper')}幫著喊人，{g('with')}才在{_loc(f['place'])}找著了。"
        if how == "found":
            return f"{g('who')}看燈跟{g('with')}走散了，{g('with')}在{_loc(f['place'])}的人堆裡找著了。"
        if how == "helped":
            return f"{g('who')}看燈跟{g('with')}走散了，是{g('helper')}帶回住處的。"
        if how == "self":
            return f"{g('who')}看燈跟{g('with')}走散了，後來自己摸回了住處。"
        return f"{g('who')}看燈跟{g('with')}走散了，一直到天亮才碰上面。"
    return f"（{t}）"


# ---------------- 玩家目擊事件時的敘述（比見聞錄生動） ----------------
WITNESS = {
    "theft": [
        "你眼角瞥見{thief}的手飛快地伸進{victim}的錢匣，抓了一把，塞進袖子裡。沒有人注意到。",
        "{thief}趁{victim}轉身的工夫，把一串銅錢撈進懷裡，動作熟練得不像第一次。",
    ],
    "caught_stealing": [
        "「抓賊啊！」{victim}一把扣住了{thief}的手腕，銅錢叮叮噹噹撒了一地。",
        "{thief}的手才剛碰到錢袋，就被{victim}當場逮住，四周的人全圍了過來。",
    ],
    "debt_warning": [
        "{collector}慢吞吞地走到{debtor}身邊，壓低聲音說了幾句。{debtor}的臉色一下子白了。",
    ],
    "debt_threat": [
        "{collector}一把揪住{debtor}的衣領，聲音大到半條街都聽得見：「錢三爺的錢，你打算拖到什麼時候？」",
    ],
    "debt_beating": [
        "{attacker}一拳砸在{victim}的臉上，又補了兩腳。「這是利息。本金，下次再來拿。」",
    ],
    "fight": [
        "{attacker}和{victim}不知道為了什麼吵起來，三兩句話就動了手，桌椅翻了一地。",
        "{attacker}突然掄起拳頭朝{victim}揮過去，旁邊的人尖叫著閃開。",
    ],
    "arrest": [
        "{guard}帶著鐵尺走過來，二話不說把{suspect}的胳膊反扭到背後：「跟我回巡檢所一趟。」",
    ],
    "help_money": [
        "{giver}把一個小布包塞進{receiver}手裡，低聲說了句什麼。{receiver}愣了一下，眼眶紅了。",
    ],
    "medicine": ["{giver}把一包藥小心地放在{receiver}床頭。"],
    "gamble_loss": ["{who}盯著碗裡的骰子，臉色一點一點灰下去。又輸了。"],
    "gamble_win": ["{who}一拍桌子跳起來：「開！開！老子贏了！」"],
    "fled": ["{who}揹著一個小包袱，頭也不回地走了。"],
    # 身分只從 {who} 一處說出來（sim.fmt 照認得規則：叫不出名字就是「一個某某」）；
    # 不再另外接 {role}，否則叫不出名字時身分會說兩遍（第六輪試玩第 10 項）
    "arrival": ["{who}走了進來，四處打量，是張你沒見過的生面孔。"],
    "death": ["{who}的屋子裡傳出壓抑的哭聲。人，走了。"],
    "property_seized": ["{lender}的人搬來一塊新招牌，把{property}原來的掛了下來。{debtor}站在一旁，一句話也沒說。"],
    "release": ["{who}從巡檢所的門裡走出來，瞇著眼睛看了看太陽。"],
    "trader": ["一陣騾鈴聲由遠而近——行商{trader}的貨隊進鎮了。"],
    "fire": ["濃煙從{owner}的鋪子竄出來，街坊們提著水桶跑來跑去。"],
    "rescue": ["{helper}一步跨上前，硬生生架住了{attacker}的手。"],
    # 扒手被喊破、拔腿就跑（street.py）：data["ran"]
    "caught_stealing_run": ["{thief}揣著錢袋往外跑，被{catcher}一把揪住後領，錢袋掉在地上。"],
    "theft_run": ["{thief}撥開人群一溜煙跑了，{victim}追了兩步，只能站在原地跺腳。"],
    "quarrel": ["{a}跟{b}當街吵了起來，你一句我一句，越吵越大聲。"],
    "collapse": ["{who}腳下一軟，倒在了地上。"],
    "lost_in_crowd": ["人潮猛地一湧，{who}跟{with}一下子被擠散了。{with}踮著腳喊了兩聲，人已經不見了。"],
    "thief_stopped": ["{helper}伸手一攔，把{attacker}扭住了。"],
    "persuade": ["{helper}擋在中間說了好一陣，{attacker}終於啐了一口，悻悻地走了。"],
    "quit_job": ["{who}把圍裙往桌上一丟，頭也不回地走了出去。"],
    "fired": ["{owner}冷著臉對{who}說：「明天起不用來了。」"],
    "revenge_vow": ["{who}紅著眼睛，咬牙切齒地說：「{target}……這筆帳，我一定要算。」"],
    "evicted": ["{landlord}的管家帶著兩個家丁，把{tenant}攤子上的東西一件件搬了出來。"],
    "found_purse": ["{who}彎腰從地上撿起一個錢袋，左右看了看，飛快地塞進懷裡。"],
    "dog_bite": ["一條野狗突然竄出來，在{who}腿上狠狠咬了一口。"],
    "rent_unpaid": ["{landlord}的管家翻著帳本，對{tenant}搖了搖頭：「下次再拖，鋪子就收回來。」"],
    "hired": ["{owner}拍了拍{who}的肩膀：「明天開始來幹活吧。」"],
    "debt_paid_by": ["{payer}把一疊銅錢推到{lender}面前：「{debtor}的帳，我來結。」"],
    "loan_repaid": ["{borrower}把錢一枚枚數清楚，推到{lender}面前，總算鬆了口氣。"],
}

# 遠處聽到的動靜（玩家不在場，但在相鄰地點或事件很大）
DISTANT = {
    "fight": "不遠處傳來一陣叫罵和桌椅翻倒的聲音。",
    "debt_beating": "巷子那頭傳來幾聲悶響和壓抑的哀叫。",
    "debt_threat": "街上有人在大聲嚷嚷，好像是在討債。",
    "arrest": "遠處有人喊：「捕頭抓人了！」",
    "fire": "空氣裡飄來一股焦味，有人喊著「走水了」。",
    "caught_stealing": "遠遠聽見一聲「抓賊啊」，接著一陣騷動。",
    "quarrel": "不遠處有人扯著嗓子在吵架。",
    "death": "窄巷那邊隱約傳來哭聲。",
}

# ---------------- 外表看得出來的狀態（不洩漏內部數值） ----------------
def demeanor(w, n: dict) -> str:
    cues = []
    if n["status"] == "jailed":
        return "關在拘房的木柵後面"
    if n.get("bedridden") or n["condition"] == "ill":
        cues.append("臉色蠟黃，像是病著")
    elif n["health"] < 45:
        cues.append("身上帶著傷")
    elif n["health"] < 75:
        cues.append("臉上有些淤青")
    if n.get("grief_until", 0) >= w.day:
        cues.append("一身素服，眼睛紅腫")
    if n.get("drunk_until", -1) >= w.clock:
        cues.append("滿身酒氣")
    if n["stress"] >= 80:
        cues.append("神色焦躁，坐立不安")
    elif n["stress"] >= 60:
        cues.append("看起來心事重重")
    if not cues:
        # 長期的壓力不高，但剛吃過虧（輸錢、被抓、挨打、病倒……）：臉上藏不住，不會是「神情輕鬆」
        from .. import mood

        blow = mood.recent_blow(w, n["id"])
        if blow:
            cues.append(mood.FACE[blow])
        elif n["stress"] <= 15:
            cues.append("神情輕鬆")
    if not n.get("employed", True):
        cues.append("看起來無所事事")
    return "，".join(cues[:2]) if cues else "看不出什麼異樣"


# 對方表現出來的態度，由冷到熱分級（門檻是「至少多少」）。靠近中間的幾階分得比較細：
# 聊過幾回、幫過一點小忙，人的態度就會鬆動，玩家應該感覺得到；越往兩端越要大事才推得動。
ATTITUDE_BANDS = [
    (-10**9, "對你恨之入骨"),
    (-69, "對你頗為不滿"),
    (-39, "對你有些戒心"),
    (-14, "對你有點冷淡"),
    (-4, "對你不冷不熱"),
    (5, "對你還算客氣"),
    (15, "對你挺和氣"),
    (40, "對你頗有好感"),
    (70, "把你當自己人"),
]

# 風聲（bonds.update_arcs 長出來的 tension 事實）：只說「事情在升溫」，不說底細
TENSION_TEXT = {
    "luck": "{who}這陣子接二連三地出事，街坊都說，再這樣下去人要撐不住了。",
    # 只說街坊看得到的：為了哪一類事結的梁子、兩人現在怎樣；不替世界預言「遲早要出事」（多半不會發生）
    "feud": "{a}跟{b}{over}結了梁子，碰了面都不打招呼。",
    "feud_eased": "{a}跟{b}之間那點過節，近來像是淡了。",
    # 好幾個人為了同一件事記恨同一個人（bonds._feud_side）：一條風聲說那一邊，不一對一對各說
    "feud_side": "{b}那一邊的人{over}跟{a}結了梁子，碰了面都不打招呼。",
    "feud_eased_side": "{b}那一邊跟{a}的過節，近來像是淡了。",
    "secret": "{who}有件事，私底下已經好幾個人在傳了。",
}

RAPPORT_TREND = {"warmer": "對你熱絡了些", "cooler": "對你冷淡了些"}

RAPPORT_SHIFT = {
    "warmer": ["{n}看你的眼神，比先前熱絡了些。", "說話間，{n}對你明顯少了幾分客套。"],
    "cooler": ["{n}對你的態度，好像比先前冷淡了些。", "{n}說話時，跟你隔得比先前遠了一點。"],
}


def attitude_band(op: int) -> int:
    band = 0
    for i, (floor, _) in enumerate(ATTITUDE_BANDS):
        if op >= floor:
            band = i
    return band


def attitude_word(op: int) -> str:
    return ATTITUDE_BANDS[attitude_band(op)][1]


def health_word(h: int) -> str:
    if h >= 90:
        return "精神飽滿"
    if h >= 70:
        return "還算硬朗"
    if h >= 45:
        return "有些虛弱"
    if h >= 20:
        return "傷痕累累"
    return "搖搖欲墜"


# ---------------- 算命：用真的秘密，說得似是而非 ----------------
FORTUNE = {
    "loan": "你身邊有個人，肩上背著一筆不該背的債，日子一天比一天近。",
    "secret_support": "有人在暗處替別人撐著一把傘，被撐傘的人卻不知道。",
    "smuggling": "水上有船，夜裡比白天忙。",
    "secret_love": "有一顆心偷偷繫在別人身上，繫了很久了。",
    "petty_theft_past": "這鎮上有一雙手，不太老實。",
    "hidden_savings": "最窮的地方，未必最窮。",
    "grudge": "兩個人之間有一筆舊帳，總有一天要算。",
    "guard_gambles": "掌管公道的人，夜裡也有自己的賭局。",
    "theft": "丟了的東西，未必在你以為的人手上。",
    "default": "你的命裡有貴人，也有小人，只是你現在還分不清誰是誰。",
}

MISCHIEF_NOTICE = [
    "風向忽然變了一下，像是有誰在暗處撥動了一根看不見的線。",
    "土地廟的長明燈無緣無故跳了一下。",
    "你心裡沒來由地一動，好像有什麼事情，悄悄偏了方向。",
    "天邊的雲走得特別快。",
]

OUTSIDE_NEWS = [
    "外頭傳說北邊的官道上鬧了山賊，好幾支商隊都繞路走了",
    "聽說府城的米價又漲了，一斗米要多出十幾文",
    "上游的堤壩前些日子差點決口，好多人家連夜往高處搬",
    "府城有個大戶人家在招護院，說是給的工錢很高",
    "聽說隔壁縣的捕頭因為收黑錢被摘了帽子",
    "南邊的藥材今年收成不好，價錢翻了一倍",
    "有人在河下游撈起一隻刻著字的木箱，誰也看不懂上面寫的什麼",
]

NEED_TEXT = {
    "medicine": "急需一筆錢給家裡的病人買藥",
    "rent": "這七天的租錢還沒著落",
    "debt": "欠{lender}的債快到期了，還不出來",     # {lender}：借錢給他的人（sim 記成 need 事實的 lender 角色）
    "food": "已經好幾天沒吃上一頓飽飯",
    "tuition": "武館的學費交不出來",
    "stake": "在賭坊輸光了，正想找門路翻本",
}

PERIOD_OPENERS = [
    "時辰往前挪了一格。",
]

DAY_OPENERS = [
    "天亮了。雞叫了三遍，青石鎮慢慢醒過來。",
    when("新的一天。晨霧還沒散，街上已經有人在走動。", at="street", lo=FEW),
    when("天剛濛濛亮，遠處傳來第一聲叫賣。", at="market", open=True),
    "新的一天。晨霧還沒散，街上還是空的，只有幾聲狗叫。",
    "東邊的天泛起魚肚白，誰家的門板咿呀一聲卸了下來。",
    "又是一天。炊煙一縷一縷從屋頂升起來。",
    "天亮得很快。河上的霧散了，碼頭那邊傳來號子聲。",
    "早上的風帶著點涼意，街角的狗伸了個懶腰。",
]
DAY_OPENERS_JAIL = ["小窗外的天色一點一點亮了。", "外頭的雞叫了，拘房裡還是一樣暗。", "一道灰白的光從高處的小窗斜斜照進來。"]
DAY_OPENERS_RAIN = [
    "天亮了，下著小雨。青石板濕漉漉的，屋簷滴滴答答。",
    when("雨從半夜下到現在，天灰濛濛的，街上撐傘的人匆匆走過。", at="street", lo=FEW),
    "雨從半夜下到現在，天灰濛濛的，屋簷的水一串一串往下掉。",
    when("細雨裡，新的一天開始了。攤販們都往屋簷底下擠。", at="market", open=True),
    "雨絲斜斜地飄著，連雞都叫得有氣無力。",
]

GUARDED = ["「我？老樣子。」", "「還過得去。」", "「問這做什麼？」", "「好得很，多謝。」", "「……沒什麼好說的。」"]

SMALL_NEWS = [
    "「聽說最近米價又要漲了。」",
    "「這兩天夜裡風大，你注意門窗。」",
    "「前幾天有隻野狗在市集咬傷了人，到現在還沒抓到。」",
    "「河水漲了一點，船家都在說今年雨水多。」",
    "「府城那邊好像有什麼大官要下來巡視，也不知真假。」",
]

IMPRESSION = {
    "warm": ["「{t}啊，是個好人，鎮上誰不知道。」", "「{t}？我們熟得很，人不錯。」", "「{t}這個人，靠得住。」"],
    "neutral": ["「{t}？就是那個{role}嘛，沒什麼交情。」", "「{t}啊……點頭之交，不太清楚。」", "「{t}？見過幾面，人怎麼樣就不知道了。」"],
    "cold": ["「{t}？哼，少跟那種人來往。」", "「別跟我提{t}。」", "「{t}那傢伙，我看不順眼很久了。」"],
}

# ---------------- 寒暄的場景與反應（跨角色共用：不寫代名詞） ----------------
PLACE_FRAME = {
    "tavern": (["隔著吧台", "在酒桌邊坐下來"], ["在划拳聲裡湊近了", "就著昏黃的油燈"]),
    "market": (["在攤子前", "站在人來人往的攤位邊"], ["在收了攤的空木架旁"]),
    "street": (["在街邊的屋簷下", "沿著青石板並肩走了一段"], ["在一盞燈籠底下"]),
    "inn": (["在大堂的方桌邊", "倚著櫃檯"], ["在只點了一盞燈的大堂裡"]),
    "gate": (["在城門洞的陰涼裡", "在告示牌下"], ["在城門洞的風燈下"]),
    "dojo": (["在院子的木樁旁", "在兵器架邊"], ["在廂房透出的燈光裡"]),
    "pharmacy": (["在一整面藥櫃前", "在滿屋子的藥味裡"], ["在上了門板的藥鋪裡"]),
    "yamen": (["在巡檢所門口", "在那面蒙灰的大鼓旁"], ["在巡檢所昏暗的燈籠下"]),
    "alley": (["在窄巷的屋簷下", "在矮房門口"], ["在窄巷的黑暗裡"]),
    "temple": (["在廟簷下", "在供桌旁"], ["就著長明燈的微光"]),
    "den": (["在煙霧繚繞的賭桌邊"], ["在嘩啦作響的骰子聲裡", "在煙霧繚繞的賭桌邊"]),
    "dock": (["在河邊的石階上", "在堆著麻包的碼頭邊"], ["在拍岸的水聲裡"]),
    "mansion": (["在朱漆大門前", "在門房的注視下"], ["在大宅高牆的陰影裡"]),
}

CHAT_REACTION = {
    "warm": ["{n}說得興起，話匣子一開就關不上。", "{n}笑了起來，說話也隨意多了。", "聊著聊著，{n}的話越來越多。"],
    "neutral": ["{n}應了幾句，神情鬆了些。", "{n}聽著，偶爾接一兩句。", "{n}話不多，倒也沒有要走的意思。"],
    "cold": ["{n}愛理不理，敷衍了兩句。", "{n}的回應冷冷淡淡的。"],
    "stressed": ["{n}心不在焉，眼神不時飄向別處。", "{n}說著說著就停下來，像是想起了別的事。"],
    "bedridden": ["{n}靠在床頭，聽得很專心。", "{n}說幾句就要喘一下，臉上倒是有了點笑意。", "{n}握著被角，慢慢地說，慢慢地笑。"],
    "jailed": ["{n}隔著木柵，聲音壓得很低。", "{n}靠在牆角，有一句沒一句地答著。"],
}

LOCAL_NEWS = {
    "market": ["「今天的菜價又漲了，這日子怎麼過。」", "「東頭賣豆腐的說，他家老母豬下了十二隻小豬。」", "「聽說有人在市集撿到一隻金耳環，到現在沒人認領。」"],
    "dock": ["「河水這兩天漲了，上游怕是下了大雨。」", "「下游來的船說，碼頭那邊在招人扛貨。」", "「前天有條船擱淺了，搬了一整夜才弄下來。」"],
    "tavern": ["「昨晚有個客人喝醉了，抱著柱子喊娘。」", "「新來的那批酒，聽說是從南邊運來的。」", "「角落那桌天天來，天天賒帳。」"],
    "temple": ["「這陣子來上香的人少了，菩薩也寂寞。」", "「前幾天有人在廟裡求了支下下籤，臉都白了。」"],
    "gate": ["「這兩天進城的騾隊少了，聽說北邊的路不好走。」", "「昨天有個挑擔子的，說是從府城一路走來的。」"],
    "inn": ["「樓上住了個怪人，三天沒下樓了。」", "「這陣子投宿的客人不多，淡季。」"],
    "den": ["「昨晚有人一把押上全副身家，結果你猜怎麼著？」", "「莊家換了新骰子，有人說手氣變了。」"],
    "dock_night": [],
}

# ---------------- 四處看看：每個人在做什麼（依身分與地點；不寫代名詞） ----------------
ACTIVITY = {
    "wang": {"tavern": ["在吧台後面擦著酒碗", "正往酒罈裡舀酒", "皺著眉頭翻帳本", "吆喝著要跑堂去收桌子"]},
    "ayue": {"tavern": ["端著酒盤在桌子間穿梭", "蹲在角落收拾碎碗", "被一桌客人叫住，正陪著笑"],
             "alley": ["坐在門檻上補衣裳", "在屋外的小爐子上煎藥"]},
    "linshen": {"alley": ["靠在床頭，望著窗外", "閉著眼，呼吸很輕"]},
    "chenbo": {"market": ["守著雜貨攤，一邊撥算盤", "正跟客人為兩文錢磨嘴皮", "把針線一包包排整齊"],
               "tavern": ["一個人喝著小酒，跟鄰桌搭話"]},
    "sun": {"inn": ["在櫃檯後面慢慢泡茶", "拿著雞毛撢子撢那塊舊匾額", "翻著住客的名簿"]},
    "liu6": {"street": ["叼著根草，在街邊晃來晃去", "斜靠在牆上，眼睛盯著來往的人"],
             "market": ["在攤子間轉悠，攤販們都不太敢看", "跟一個攤販低聲說著什麼"],
             "tavern": ["一個人佔著一張桌子喝悶酒"], "den": ["在賭桌邊看人下注", "替人跑腿，進進出出"],
             "alley": ["蹲在巷口抽菸"]},
    "qian": {"den": ["坐在最裡頭的太師椅上撥著念珠", "慢條斯理地翻著一本厚帳", "看著賭桌，臉上看不出喜怒"],
             "street": ["帶著兩個跟班慢慢走過長街"]},
    "zhao": {"yamen": ["坐在案後翻著卷宗", "背著手在院子裡踱步"], "street": ["巡著街，目光掃過每個攤子"],
             "tavern": ["一個人喝著酒，腰間的鐵尺擱在桌上"]},
    "xiaoli": {"yamen": ["靠在門框上打哈欠", "拿著掃帚有一下沒一下地掃地"], "street": ["跟在後頭東張西望"],
               "den": ["擠在賭桌邊，手裡捏著幾枚銅錢"]},
    "bai": {"pharmacy": ["在藥櫃前抓藥", "低頭碾著藥材", "替一個病人把脈"]},
    "tie": {"dojo": ["盯著弟子們扎馬步", "一拳一拳打著木樁", "擦拭著兵器架上的刀"], "tavern": ["一個人慢慢喝著酒"]},
    "shitou": {"dojo": ["在院子裡練拳，汗濕了衣裳"], "dock": ["扛著麻包往船上走", "跟苦力們一起吆喝著號子"],
               "tavern": ["跟人比腕力，周圍一陣起鬨"]},
    "zhou": {"market": ["支著一張小桌替人寫信", "搖頭晃腦地讀一本破書"], "tavern": ["端著一碗酒，對著窗外發呆"],
             "den": ["縮在賭桌的角落，盯著骰盅"], "alley": ["在屋簷下曬書"]},
    "laohe": {"dock": ["蹲在船頭補漁網", "撐著篙，把船靠到岸邊", "坐在石階上抽旱菸"]},
    "aniu": {"dock": ["扛著麻包一趟又一趟", "坐在麻包上大口啃著乾餅"], "tavern": ["埋頭扒著一碗麵"],
             "temple": ["縮在廟簷下打盹"]},
    "su": {"market": ["低頭繡著一方帕子，針腳細密", "在攤子上整理繡品"], "inn": ["替客棧縫補床帳"]},
    "zhang": {"temple": ["靠在廟柱邊，捧著破碗", "側著耳朵聽人說話"], "street": ["坐在街角，敲著破碗", "摸索著沿牆走"],
              "alley": ["坐在巷口曬太陽"]},
    "xiaohu": {"street": ["在人堆裡鑽來鑽去", "蹲在牆角，眼睛跟著過路人的錢袋轉"], "market": ["在攤子間晃，順手拿起東西又放下"],
               "tavern": ["縮在角落，盯著別人桌上的菜"], "temple": ["蜷在供桌底下"]},
    "feng": {"mansion": ["站在門口，聽管家回話"], "market": ["由管家陪著巡視鋪面"]},
    "wu": {"gate": ["坐在竹椅上，瞇著眼打量進城的人", "用拐杖撥弄著地上的石子", "跟騾隊的人搭著話"]},
    "hu": {"market": ["守著一堆南貨，大聲吆喝", "跟人比劃著價錢"], "inn": ["在大堂裡清點貨物"]},
    "banxian": {"street": ["守著卦攤，捋著山羊鬍", "攔住一個路人，說對方印堂發黑"], "temple": ["在廟裡上香，唸唸有詞"]},
}

PLACE_ACTIVITY = {
    "tavern": ["坐著喝酒", "跟同桌的人說著話", "一個人悶頭吃菜"],
    "market": ["在攤子前挑挑揀揀", "跟攤販講價"],
    "street": ["在街邊歇腳", "匆匆走過"],
    "inn": ["坐在大堂裡歇腳", "倚著櫃檯等人"],
    "gate": ["在城門洞裡張望"],
    "dojo": ["在院子裡看人練拳"],
    "pharmacy": ["坐著等大夫"],
    "yamen": ["在門口等著"],
    "alley": ["坐在門口"],
    "temple": ["在廟簷下歇著", "跪在神像前"],
    "den": ["盯著賭桌", "攥著幾枚銅錢猶豫"],
    "dock": ["在碼頭邊幫忙搬貨", "望著河面發呆"],
    "mansion": ["在門外候著"],
}
