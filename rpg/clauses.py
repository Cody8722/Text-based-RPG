"""句子成分讀法：先把玩家的一句話拆成成分，再由成分的組合決定意圖。

舊讀法是「先找字，再補洞」：哪一類動詞先命中就是哪一種動作，受詞只看開頭是不是一個人。
所以「殺某某一點價」被讀成動手（人名緊跟在動詞後面），表外的動詞（砸、撿、賞……）只剩「提到了一個人」而退成說話，
工具、時機、東西在哪裡讀的時候直接丟掉。

這裡改成兩步：
1. 拆成分。依**虛詞**（介詞、量詞、方位詞、助詞這些封閉的小類，可以列全）標出每個子句的成分：
     時機   趁／乘＋（某人）＋分心的樣子；冷不防、偷偷……（covert）
     工具   拿／用／抄起……＋東西，後面還接著另一個動作（instrument）
     對誰   跟、對、朝、向、給、替、幫、請＋人（with）
     處置   把／將＋受詞（ba）
     述語   剩下的動詞（pred；開放的，不靠列全）
     受詞   名詞組：領屬（某某的、或不帶「的」直接接數量）＋數量＋中心詞（obj）
     地點   某處＋上／裡／邊……（place：地上這類沒人的地方，或攤上、櫃上這類有主的地方）
     補語   結果與去處（倒、傷、走、進懷裡、到手上、起來……）
2. 由成分定意圖（decide）：受詞的中心詞、工具、補語、時機、地點一起決定在做什麼；動詞字只當佐證。
   中心詞是價錢 → 講價；別人或攤上的錢貨＋離開對方（或趁人不備）→ 偷；人＋器械或吃虧的結果 → 動手；
   錢貨或吃的落到某人那裡 → 給；地上的東西＋撿起 → 撿；替／幫某人做一件事 → 幫手。
   像要動手、像要偷，但成分不夠確定的（器械＋人＋表外的動詞）→ 回傳「要確認」，由玩家點了才算。

別人做的事、否定、被動、對方先動手都不算玩家要做。對象只做精確比對（候選的叫法、代名詞），不做模糊比對。
這裡只讀懂玩家想做什麼；能不能做到、做了怎樣，全由世界規則決定（act.py）。
"""

from __future__ import annotations

import re

# ---------------------------------------------------------------- 封閉的小類
CLAUSE_BREAKS = "，。！？；、,.!?;：:「」『』…\n "
PERSON_PRONOUNS = ["這個人", "那個人", "對方", "病人", "他", "她"]
# 數量：指示詞、數詞、量詞（封閉的小類）
QUANTITY = "這那每一兩二三四五六七八九十百幾點些個把碗壺帖包塊串袋顆杯半成折枚張粒根條隻件份盒罐籃筐吊貫0123456789"
NEGATIONS = ["不", "別", "沒", "莫", "勿", "甭", "休想"]
# 說的是別人做的事、在問誰做的、在轉述：都不是玩家要做
OTHER_AGENTS = ("有人", "別人", "某人", "人家", "誰")
REPORT_WORDS = ["說", "講", "告訴", "聽", "看到", "看見", "見到", "懷疑", "猜", "覺得", "認為", "以為", "誰", "是不是",
                "有沒有", "為什麼", "怎麼", "問", "知道", "記得", "據說", "好像"]
NOT_MINE = ("被", "挨", "讓人", "叫人")
COVERBS = ("跟", "和", "同", "與", "對", "朝", "向", "往", "給", "替", "幫", "請", "找", "衝")
BA = ("把", "將")
FROM = ("從", "自")
# 時機：趁人不備
COVERT_LEADS = ("趁著", "趁機", "趁", "乘機", "乘著", "乘")
COVERT_STATES = ("一不留神", "不注意", "不留神", "沒留神", "沒注意", "不備", "沒防備", "不防", "分心", "走神", "轉過身",
                 "背過身", "轉身", "回頭", "低頭", "小睡", "睡著", "忙著", "不在意", "沒看見", "沒瞧見", "看別處", "不在")
COVERT_TAILS = ("的時候", "的工夫", "之際", "時", "了", "的")
COVERT_ADVERBS = ("神不知鬼不覺", "暗地裡", "不動聲色", "偷偷摸摸", "冷不防", "偷偷", "悄悄", "暗中")
# 偷竊的成語與俗稱：本身就是「偷」這個動作（跟「打聽」一樣是一個詞，不是一個字）
THEFT_IDIOMS = ("順手牽羊", "三隻手", "妙手空空", "手腳不乾淨", "據為己有", "佔為己有", "中飽私囊", "順走", "摸走")
# 工具：這些字後面接一樣東西、再接另一個動作時，那樣東西是工具（「拿刀砍」「抄起板凳砸」）
INSTR_LEADS = ("抄起", "掄起", "舉起", "抓起", "操起", "提起", "拎起", "拔出", "抽出", "揮起", "拿起", "握著", "拿著",
               "攥著", "拿", "用", "持")
BODY_INSTR = ("手指頭", "手指", "指頭", "手掌", "拳頭", "手", "腳", "腦袋", "額頭", "肩膀")
# 受詞的中心詞
PRICE_HEADS = ("價錢", "價碼", "價格", "價兒", "價")
MONEY = ["文錢", "錢", "文", "銅板", "銅錢", "銀子", "銀兩", "碎銀", "財物", "荷包", "錢袋", "錢包", "包袱", "東西"]
FOOD = ["飯", "吃的", "喝的", "饅頭", "包子", "乾糧", "點心", "糖", "果子", "餅", "粥", "麵", "茶", "酒", "水"]
GOODS = MONEY + FOOD + ["藥", "禮", "貨"]
BODY_PARTS = ["後腦", "肚子", "臉", "頭", "手", "腿", "腳", "背", "胸", "嘴", "鼻", "腰", "肩", "腦袋", "胳膊"]
BLOW_FORMS = ("巴掌", "耳光", "嘴巴子", "拳頭", "老拳", "拳腳", "窩心腳", "一頓", "一記")
BLOW_UNITS = "拳腳掌棍刀鞭記"
# 地點：某處＋方位詞。沒人的地方（地上、路邊）撿得起來；其他「某處上的東西」是那裡的主人的
LOCALIZERS = "上裡中下邊旁內前"
NOT_PLACE_START = "撿拾抓拿摸偷收揣起來去到進出回上下了著過把將從在給往朝向跟和對我你他她這那"
GROUND = ("地上", "地下", "地面", "路上", "路邊", "街上", "腳邊", "腳下", "地裡", "泥裡", "溝裡", "石縫裡", "牆角",
          "草叢裡", "水裡")
POCKETS = ("懷裡", "懷中", "袖裡", "袖中", "袖子裡", "口袋", "兜裡", "包袱裡", "身上", "腰間", "錢袋裡", "荷包裡")
HANDS = ("手裡", "手上", "手中", "懷裡", "懷中", "碗裡", "碗中", "面前", "跟前", "腳邊")
# 補語：結果與去處
HURT_RESULTS = ("倒", "傷", "暈", "昏", "趴", "翻", "殘", "死", "斷", "腫")
HURT_MARKS = "傷腫血倒暈昏趴疼痛死殘斷青紫哭叫饒爬滾跪"
AWAY_RESULTS = ("走", "到手", "過來", "據為己有", "佔為己有", "揣")
UP_RESULTS = ("起來", "起", "上來")
DONE_TAILS = ["一頓", "一拳", "一腳", "一巴掌", "一耳光", "一刀", "一棍", "一架", "架", "一下", "幾下", "兩下", "過去",
              "下去", "起來", "了", "走", "過來", "掉", "死", "傷", "暈", "倒"]
COMPLEMENTS = ("在", "到", "進", "出", "回", "向", "往")
OBJ_PARTICLES = ["了", "死", "傷", "暈", "昏", "倒", "翻", "一頓", "幾下", "一下", "到", "中"]
# 句子裡不帶意思的虛字（「可靠」的時候不算沒著落）
PARTICLES = set("了著過的地得吧呢嗎啊呀啦嘛喔哦唄去來一下個點些我你自己就也都還再先又才要想打算準備好")

# 動詞只當佐證：方向（給出去／拿過來）。認不得方向的「某動詞＋人＋錢」不猜，交給追問。
GIVE_DIR = ("送給", "遞給", "交給", "塞給", "分給", "借給", "打賞", "施捨", "孝敬", "給", "送", "賞", "遞", "塞", "捐", "贈")
TAKE_DIR = ("騙", "訛", "坑", "敲詐", "勒索", "贏", "要", "討", "借")
FEED_PREDS = ("吃", "喝", "嚐", "用")


def _clause(t: str, i: int) -> tuple[int, int]:
    a = max((t.rfind(c, 0, i) for c in CLAUSE_BREAKS), default=-1) + 1
    ends = [j for c in CLAUSE_BREAKS if (j := t.find(c, i)) >= 0]
    return a, min(ends) if ends else len(t)


def clauses(t: str) -> list[tuple[int, int]]:
    out, k = [], 0
    while k <= len(t):
        a, b = _clause(t, k)
        if b > a:
            out.append((a, b))
        k = b + 1
    return out


def kind_of(cands: dict, cid: str) -> str | None:
    return next((c["kind"] for c in cands["targets"] if c["id"] == cid), None)


def who_at(s: str, cands: dict) -> tuple[str | None, int]:
    """s 開頭是不是一個對象（候選的叫法、代名詞、你自己）：回傳 (候選 id 或 "pronoun", 長度)。"""
    best = (None, 0)
    for c in cands["targets"]:
        if c["kind"] not in ("person", "thing", "self"):
            continue
        for x in c["words"]:
            if x and s.startswith(x) and len(x) > best[1]:
                best = (c["id"], len(x))
    for x in PERSON_PRONOUNS:
        if s.startswith(x) and len(x) > best[1]:
            best = ("pronoun", len(x))
    return best


def person_at(s: str, cands: dict) -> tuple[str | None, int]:
    who, n = who_at(s, cands)
    if who and (who == "pronoun" or kind_of(cands, who) == "person"):
        return who, n
    return None, 0


def qty_at(s: str) -> int:
    k = 0
    while k < len(s) and s[k] in QUANTITY:
        k += 1
    return k


def goods_at(s: str, cands: dict, money: bool = False) -> int:
    """s 開頭是不是交得出去、拿得走的東西（可以帶數量：「三文」「一壺酒」「點錢」）：回傳長度，不是就 0。"""
    words = (MONEY if money else GOODS) + [x for m in cands["means"] for x in m["words"] if x]
    words += [x for c in cands["targets"] if c["kind"] == "thing" for x in c["words"] if x]
    for k in range(qty_at(s), -1, -1):     # 數量字也可能是東西的一部分（「個包子」的「包」）：從長到短試
        rest = s[k:]
        hit = max((len(x) for x in words if rest.startswith(x)), default=0)
        if not hit and k and s[k - 1] in "0123456789十百" and rest.startswith("文"):
            hit = 1
        if hit:
            return k + hit
    return 0


def goods_head(g: str) -> str:
    """「個包子」「三文錢」「一把錢」的中心詞（包子、錢）；認不出就去掉開頭的數量。"""
    hit = max((x for x in GOODS if g.endswith(x)), key=len, default=None)
    if hit and hit != "文":
        return hit
    if hit == "文":
        return g
    k = qty_at(g)
    return g[k:] or g


def goods_in(s: str, cands: dict, money: bool = False) -> bool:
    return any(goods_at(s[k:], cands, money) for k in range(len(s)))


def amount_of(s: str) -> int | None:
    m = re.search(r"([0-9]+|[一二兩三四五六七八九十百]+)\s*文", s)
    if not m:
        return None
    x = m.group(1)
    if x.isdigit():
        return int(x)
    digits = {"一": 1, "二": 2, "兩": 2, "三": 3, "四": 4, "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
    total, cur = 0, 0
    for ch in x:
        if ch in digits:
            cur = digits[ch]
        elif ch == "十":
            total += (cur or 1) * 10
            cur = 0
        elif ch == "百":
            total += (cur or 1) * 100
            cur = 0
    return total + cur or None


def strip(s: str, parts) -> str:
    changed = True
    while changed:
        changed = False
        for x in parts:
            if s.startswith(x):
                s, changed = s[len(x):], True
    return s


def blow_at(s: str) -> int:
    """s 開頭是不是落在身上的一下（一拳、兩腳、一巴掌、一頓）：回傳長度。"""
    for x in sorted(BLOW_FORMS, key=len, reverse=True):
        if s.startswith(x):
            return len(x)
    k = qty_at(s)
    if k and len(s) > k and s[k] in BLOW_UNITS and s[k + 1:k + 2] != "法":
        n = k + 1
        return n + (1 if s[n:n + 1] in ("子", "頭") else 0)
    if k and any(s[k:].startswith(x) for x in BLOW_FORMS):
        return k + max(len(x) for x in BLOW_FORMS if s[k:].startswith(x))
    return 0


def blow_in(s: str) -> bool:
    return any(blow_at(s[k:]) for k in range(len(s)))


def negated(before: str) -> bool:
    tail = before[-3:].replace("不住", "")       # 「忍不住揍了他」不是否定
    return any(x in tail for x in NEGATIONS)


def done(s: str, cands: dict | None = None) -> bool:
    """述語後面沒有別的受詞：到這裡就完了，或只接「一頓」「過去」「走」這類補語，或接著結果與去處。"""
    t = strip(s, DONE_TAILS)
    if not t or t[0] in CLAUSE_BREAKS:
        return True
    if t != s and t[0] in COMPLEMENTS:
        return True
    if t[0] == "得":
        rest = t[1:]
        return any(c in HURT_MARKS for c in rest[:6]) or bool(cands and who_at(rest, cands)[0])
    return False


def place_at(s: str, loose: bool = False) -> tuple[str | None, int]:
    """s 開頭是不是一個「某處＋方位詞」（地上、攤上、攤子上、櫃檯上、懷裡）：回傳 ("ground"/"pocket"/"owned", 長度)。"""
    for x in sorted(GROUND, key=len, reverse=True):
        if s.startswith(x):
            return "ground", len(x)
    for x in sorted(POCKETS, key=len, reverse=True):
        if s.startswith(x):
            return "pocket", len(x)
    if any(s[1:].startswith(x) for x in GROUND + POCKETS):
        return None, 0     # 「起地上的錢」：從下一個字起才是地點
    for n in (1, 2, 3):
        if not s or s[0] in NOT_PLACE_START:
            break
        if len(s) > n and s[n] in LOCALIZERS and all("一" <= ch <= "鿿" and ch not in NOT_PLACE_START
                                                      for ch in s[:n]) and \
                not any(s[k:].startswith(x) for k in range(1, n + 1) for x in GROUND + POCKETS) and \
                s[0] not in "我你他她" and not s[:n].endswith(tuple(BODY_PARTS)) and s[:n] not in ("手", "身"):
            follow = s[n + 1:n + 2]
            if loose or follow == "的" or (follow and goods_at(s[n + 1:], {"means": [], "targets": []}, money=True)):
                return "owned", n + 1
    return None, 0


# ---------------------------------------------------------------- 拆成分
def _covert(c: str, cands: dict) -> tuple[str, bool, str | None]:
    """拿掉「趁某某不注意」「冷不防」這類時機成分：回傳 (剩下的子句, 有沒有趁人不備, 時機裡提到的人)。"""
    covert, who = False, None
    for adv in COVERT_ADVERBS:
        if adv in c:
            c, covert = c.replace(adv, ""), True
    for lead in COVERT_LEADS:
        i = c.find(lead)
        if i < 0:
            continue
        rest = c[i + len(lead):]
        p, n = person_at(rest, cands)
        ends = [(rest.find(s), len(s)) for s in COVERT_STATES if rest.find(s) >= 0]
        if not ends:
            if p:      # 「趁陳伯……」沒說分心的樣子：時機只到那個人為止
                c, covert, who = c[:i] + rest[n:], True, p
            break
        j, m = min(ends)
        end = j + m
        for tail in COVERT_TAILS:
            if rest.startswith(tail, end):
                end += len(tail)
                break
        c, covert, who = c[:i] + rest[end:], True, p if p and n <= j else who
        break
    return c, covert, who


def _instrument(c: str, cands: dict, known_verb) -> tuple[str, dict | None, int]:
    """開頭（或趁人不備之後）的「拿／用／抄起＋東西」：後面還接著別的動作時，那樣東西是工具。
    回傳 (拿掉工具成分後的子句, 工具, 錢貨說在前面的長度)。"""
    for lead in sorted(INSTR_LEADS, key=len, reverse=True):
        if not c.startswith(lead):
            continue
        rest = c[len(lead):]
        if known_verb(c, longer_than=len(lead)) or rest[:1] in "走去來到出起回給開了":
            return c, None, 0     # 「拿走」「拿起來」「用了」：這是一個動作，不是「拿著某樣東西去做別的」
        if goods_at(rest, cands):
            return c, None, 0     # 「拿三文給他」「掏出錢塞給他」：錢貨，不是工具（交給「給」去判斷）
        anchor = None
        for k in range(1, len(rest)):
            s = rest[k:]
            if person_at(s, cands)[0] or any(s.startswith(cv) and person_at(s[len(cv):], cands)[0] for cv in COVERBS) \
                    or s.startswith(BA) or known_verb(s):
                anchor = k
                break
        if anchor is None:
            return c, None, 0     # 「拿藥」「用飯」：這個字就是主要的動作
        np = rest[:anchor].lstrip("".join(QUANTITY)).lstrip("根把支條塊個")
        if not np:
            return c, None, 0
        means = next((m["id"] for m in cands["means"] if any(x and (x in np or np in x) for x in m["words"])), None)
        body = np in BODY_INSTR
        return rest[anchor:], {"text": np, "means": means, "body": body}, 0
    return c, None, 0


def _object(s: str, cands: dict) -> dict:
    """述語後面的受詞名詞組：領屬＋數量＋中心詞。"""
    o = {"who": None, "owner": None, "head": None, "len": 0, "goods": "", "money": False, "amount": None,
         "place": None, "body": False}
    k = 0
    place, n = place_at(s)
    if place:
        o["place"], k = place, n + (1 if s[n:n + 1] == "的" else 0)
    who, n = who_at(s[k:], cands)
    if who:
        rest = s[k + n:]
        if rest.startswith("的"):
            r2 = rest[1:]
            if any(r2.startswith(b) for b in BODY_PARTS):
                o.update(who=who, head="body", len=k + n + 1)
                return o
            pl, pn = place_at(r2)
            if pl:      # 「陳伯的攤上的錢」：那裡的東西是陳伯的
                r2 = r2[pn:].lstrip("的")
                o["place"] = "owned"
            g = goods_at(r2, cands)
            if g:
                o.update(owner=who, head="goods", goods=r2[:g], money=bool(goods_at(r2, cands, money=True)),
                         amount=amount_of(r2[:g]), len=k + n + 1 + g)
                return o
            q = qty_at(r2)
            if r2[q:].lstrip("文錢").startswith(PRICE_HEADS):
                o.update(owner=who, head="price", len=k + n + 1)
                return o
            return o     # 「陳伯的主意」：不是人、也不是拿得走的東西
        q = qty_at(rest)
        if rest[q:].lstrip("文錢").startswith(PRICE_HEADS):
            o.update(owner=who, head="price", len=k + n)      # 「殺陳伯一點價」：人名只是「誰的價」
            return o
        b = blow_at(rest)
        if b:
            o.update(who=who, head="blow", len=k + n + b)
            return o
        if any(rest.startswith(x) for x in BODY_PARTS) and kind_of(cands, who) != "thing":
            o.update(who=who, head="body", len=k + n)
            return o
        g = goods_at(rest, cands)
        if g and q:     # 「賞陳伯兩文」：雙受詞，人是收的一方
            o.update(who=who, head="goods2", goods=rest[:g], money=bool(goods_at(rest, cands, money=True)),
                     amount=amount_of(rest[:g]), len=k + n + g)
            return o
        if g and (rest[:g] in POCKETS or rest[g:g + 1] in ("", "，")) and goods_at(rest, cands, money=True):
            o.update(owner=who, head="goods", goods=rest[:g], money=True, len=k + n + g)   # 「摸陳伯荷包」
            return o
        o.update(who=who, head="thing" if kind_of(cands, who) == "thing" else "person", len=k + n)
        return o
    q = qty_at(s[k:])
    if s[k + q:].lstrip("文錢").startswith(PRICE_HEADS):
        o.update(head="price", len=k + q + 1)
        return o
    g = goods_at(s[k:], cands)
    if g:
        o.update(head="goods", goods=s[k:k + g], money=bool(goods_at(s[k:], cands, money=True)),
                 amount=amount_of(s[k:k + g]), len=k + g)
    return o


def _source(s: str, cands: dict) -> dict | None:
    """「從＋某人（＋懷裡）」「從＋某處」：東西原本在誰那裡、在哪裡。"""
    who, n = person_at(s, cands)
    pl, pn = place_at(s[n:], loose=True)
    if not (who or pl):
        return None
    return {"who": who, "place": pl, "len": n + pn}


def frame(c: str, cands: dict, known_verb, sentence_covert: bool = False) -> dict:
    """一個子句的成分。"""
    f = {"text": c, "other": False, "neg": False, "covert": sentence_covert, "covert_who": None, "idiom": False,
         "instrument": None, "with": [], "ba": None, "from": None, "pred": "", "obj": _object("", cands),
         "after": "", "place": None, "goods_front": False}
    if not c:
        return f
    f["idiom"] = any(x in c for x in THEFT_IDIOMS)
    if any(x in c for x in REPORT_WORDS) or any(x in c for x in NOT_MINE) or any(x in c for x in OTHER_AGENTS):
        f["other"] = True
    c, cov, cw = _covert(c, cands)
    f["covert"] = f["covert"] or cov
    f["covert_who"] = cw
    lead_who, lead_n = person_at(c, cands)
    if lead_who and lead_n and not c[lead_n:].startswith(("的", "，")):
        f["other"] = True      # 句子一開頭就是那個人在做事（「陳伯一巴掌打過來」）
    if lead_who and "我" in c[lead_n:]:
        f["other"] = True      # 「陳伯給了我一巴掌」：動手的是對方
    c, inst, _ = _instrument(c, cands, known_verb)
    f["instrument"] = inst
    # 對誰（跟／朝／給……＋人）、處置（把＋受詞）、來處（從＋某人／某處）：在子句裡找出來；
    # 最後一個成分之後是述語＋受詞，第一個成分之前是開頭的副詞（別、不要、上前……）
    k, pred_from, first = 0, 0, None
    while k < len(c):
        s = c[k:]
        start = k
        cv = next((x for x in COVERBS if s.startswith(x) and person_at(s[len(x):], cands)[0]), None)
        if cv and not (k == 0 and lead_who):
            who, n = person_at(s[len(cv):], cands)
            f["with"].append((cv, who))
            k += len(cv) + n
        elif s.startswith(BA) and (o := _object(s[1:], cands))["len"]:
            f["ba"] = o
            k += 1 + o["len"]
        elif s.startswith(FROM) and (src := _source(s[1:], cands)):
            f["from"] = src
            k += 1 + src["len"]
        else:
            k += 1
            continue
        first = start if first is None else first
        pred_from = k
    f["lead"] = c[:first] if first is not None else ""
    rest = c[pred_from:]
    f["before"] = c[:pred_from]
    f["rest"] = rest
    # 述語：到受詞為止（受詞是一個人、地點、錢貨、價錢、身上的一下）
    j = 0
    while j < len(rest):
        o = _object(strip(rest[j:], OBJ_PARTICLES), cands)
        lead = len(rest[j:]) - len(strip(rest[j:], OBJ_PARTICLES))
        if o["len"] and (o["who"] or o["owner"] or o["head"] in ("price", "goods")):
            if j == 0 and not (f["with"] or f["ba"] or f["instrument"] or f["from"]) and o["head"] != "price":
                pass      # 受詞前面沒有述語：可能是動作還在後面（「三文給他」「錢袋順手摸走」）
            f["pred"], f["obj"] = rest[:j + lead], o
            after = rest[j + lead + o["len"]:]
            tail = strip(after, ("遞", "丟", "扔", "塞", "交", "送", "分", "拿", "端", "捧"))
            cv = next((x for x in ("給", "替", "幫") if tail.startswith(x) and person_at(tail[1:], cands)[0]), None)
            if cv and o["head"] in ("goods", "price") and not o["who"]:
                who, n = person_at(tail[1:], cands)
                f["with"].append((cv, who))      # 「分半個饅頭給陳伯」：東西說在前面，給誰說在後面
                after = tail[1 + n:]
            f["after"] = after
            break
        j += 1
    else:
        f["pred"] = rest
    if not f["pred"] and not f["obj"]["len"]:
        f["pred"] = rest
    return f


# ---------------------------------------------------------------- 由成分定意圖
def _verb_class(pred: str, classes) -> str | None:
    """述語屬於哪一類（只當佐證）：照 classes 的先後，取最長的命中。"""
    best = (None, 0)
    for v, words in classes:
        for x in words:
            if x and x in pred and len(x) > best[1]:
                best = (v, len(x))
    return best[0]


def _lead_negated(f: dict, classes) -> bool:
    """否定只看動作之前：開頭的副詞（別、不要），或述語裡第一個認得的動作之前（「別揍他」；「打得直不起腰」不算）。"""
    if negated(f.get("lead", "")[-4:] or "") or any(f.get("lead", "").startswith(x) for x in NEGATIONS):
        return True
    pred = f["pred"]
    first = min((pred.find(x) for _, ws in classes for x in ws if x in pred), default=len(pred))
    return negated(pred[:first])


def _gift(who, goods: str = "", amount=None, **more) -> dict:
    return {"kind": "give", "verb": "give", "target": who, "theft": False, "goods": goods, "amount": amount, **more}


def _hit(who, **more) -> dict:
    return {"kind": "strike", "verb": "strike", "target": who, "theft": False, **more}


def _steal(goods: str = "", **more) -> dict:
    return {"kind": "take", "verb": "take", "target": "here", "theft": True, "goods": goods, **more}


def _landing(s: str, cands: dict) -> str | None:
    """s 是不是「到／進／在＋某人（的）＋手裡、碗裡、面前」：東西落到誰那裡。"""
    s = s.lstrip("".join(ch for ch in "擱放丟扔塞遞搋送"))
    if not s.startswith(("到", "進", "在")):
        return None
    who, n = person_at(s[1:], cands)
    if who and any(s[1 + n:].lstrip("的").startswith(x) for x in HANDS):
        return who
    return None


def decide(f: dict, cands: dict, classes, theft_words) -> dict | None:
    """一個子句的成分 → 這句話要做的事。回傳 {kind, verb, target, theft, confirm, ...} 或 None。

    kind：strike／take／give（會改變世界的三種，要說得明確）、haggle（講價）、pickup（撿東西）、help（替人做事）。
    confirm=True：像要動手或偷，但成分不夠確定，給玩家一個確認的選項，不直接做。"""
    if f["other"] or _lead_negated(f, classes):
        return None
    o, pred, after, rest = f["obj"], f["pred"], f["after"], f.get("rest", "")
    vc = _verb_class(pred, classes)
    withs = dict((cv, w) for cv, w in reversed(f["with"]))
    to_who, feed_who = withs.get("給"), withs.get("請")
    help_who = withs.get("替") or withs.get("幫")
    attack_who = next((w for cv, w in f["with"] if cv in ("朝", "往", "衝", "向", "對")), None)
    fight_with = next((w for cv, w in f["with"] if cv in ("跟", "和", "同", "與", "找")), None)
    inst, ba, src = f["instrument"], f["ba"], f["from"]
    text = f["text"]
    # 價錢：講價（不管動詞是殺、砍還是表外的字；人名只是「誰的價」）
    if o["head"] == "price" or any(x in pred for x in PRICE_HEADS):
        return {"kind": "haggle", "who": o["owner"] or (f["with"][0][1] if f["with"] else None)}
    theft_word = any(x in pred or x in after for x in theft_words) or f["idiom"]
    away = any(pred.endswith(r) or pred.endswith(r + "了") for r in AWAY_RESULTS) or \
        any(r in after for r in AWAY_RESULTS) or bool(re.search("[進入](自己的)?[懷袖兜腰口包囊]", pred + after))
    goods_obj = o if o["head"] in ("goods", "goods2") else ba if ba and ba["head"] == "goods" else None
    money = bool(goods_obj and goods_obj["money"])
    what = goods_obj["goods"] if goods_obj else ""
    # 「給＋某人＋……」說在最前面、後面沒有別的動作：「給」本身就是動作（給陳伯三文／給陳伯一拳）
    if to_who and to_who != "self" and f["with"][0][0] == "給" and (not f["lead"] or not pred.strip("了")):
        if blow_at(rest):
            return _hit(to_who)
        if o["head"] == "goods" and not o["owner"]:
            return _gift(to_who, o["goods"], o["amount"])
    # 錢貨：誰的、在哪裡、往哪裡去
    owner_place = goods_obj and (goods_obj.get("owner") or goods_obj.get("place") == "owned")
    from_someone = src and (src["who"] or src["place"] in ("owned", "pocket"))
    if (owner_place and money) or (from_someone and (money or goods_in(pred + after, cands, money=True))):
        if src and src["who"] and src["place"] == "pocket" or f["covert"] or theft_word or away or vc == "take":
            return _steal(what)
        if vc in ("examine", "talk", "treat", "give") and not (src and src["who"]):
            return None
        return _steal(what, confirm=True)
    if goods_obj and money and not goods_obj.get("owner") and (theft_word and (vc == "take" or f["idiom"]) or
                                                                  theft_word and ba is goods_obj):
        return _steal(what)       # 「偷點錢」「把錢袋摸走」：明說偷，偷的是這裡的錢財
    ground = (o["place"] == "ground" or (ba and ba["place"] == "ground") or (src and src["place"] == "ground"))
    if goods_obj and ground:
        return {"kind": "pickup", "goods": goods_obj["goods"]}
    # 給：錢貨或吃的落到某人那裡
    if o["head"] == "goods2" and o["who"] and o["who"] != "self":
        if any(x in pred for x in GIVE_DIR):
            return _gift(o["who"], o["goods"], o["amount"])
        return None      # 「騙陳伯三文」：方向是拿過來，不是給
    if to_who and to_who != "self" and done(after, cands) and not (pred.strip("吧了啦") and not goods_obj) and \
            not _verb_class(rest, classes) in ("examine", "talk") and \
            (goods_obj or goods_in(f.get("before", "") + pred, cands)):
        g = what or next((text[i:i + goods_at(text[i:], cands)] for i in range(len(text))
                          if goods_at(text[i:], cands)), "")
        return _gift(to_who, g, amount_of(g))
    landed = _landing(after, cands) if goods_obj else None
    if not landed and o["who"] and pred.endswith(("到", "進", "在")) and \
            (ba and ba["head"] == "goods" or goods_in(pred, cands)):
        landed = o["who"] if any(after.lstrip("的").startswith(x) for x in HANDS) else None
    if landed and landed != "self":
        return _gift(landed, what, amount_of(what))
    if feed_who and feed_who != "self" and pred.startswith(FEED_PREDS):
        g = o["goods"] if o["head"] == "goods" else "吃的" if pred[1:] in ("", "飯", "頓飯") else goods_head(pred[1:])
        return _gift(feed_who, g, food=True)
    if vc == "give" and o["who"] and o["head"] == "person":
        if blow_at(after):
            return _hit(o["who"])
        g = goods_at(after, cands)
        if g:
            return _gift(o["who"], after[:g], amount_of(after[:g]))
        if ba and ba["head"] == "goods" and done(after, cands):
            return _gift(o["who"], ba["goods"], ba["amount"])
        if done(after, cands) and goods_in(f.get("before", ""), cands):
            return _gift(o["who"])
        return None
    # 拿東西：看得到的一件東西
    if vc == "take" and o["head"] == "thing":
        return {"kind": "take", "verb": "take", "target": o["who"], "theft": theft_word}
    if vc == "take" and ba and ba["head"] == "thing" and done(after, cands):
        return {"kind": "take", "verb": "take", "target": ba["who"], "theft": theft_word}
    # 動手：人＋落在身上的一下、器械、吃虧的結果
    target = o["who"] if o["head"] in ("person", "body", "blow") else None
    ba_who = ba["who"] if ba and ba["head"] in ("person", "body") else None
    benign = vc in ("examine", "talk", "treat", "give")
    if (target == "self" or ba_who == "self") and vc == "strike":
        return _hit("self")
    if target == "self" or ba_who == "self":
        return None
    if o["head"] == "blow" and target:
        return _hit(target)
    if target and any(pred.endswith(r) or pred.endswith(r + "了") for r in HURT_RESULTS) and not benign:
        return _hit(target)       # 「撂倒了陳伯」
    if ba_who and not benign:
        hurt = any(r in pred + after for r in HURT_RESULTS) or \
            ("得" in pred and any(ch in HURT_MARKS for ch in pred[pred.find("得") + 1:][:6]))
        word = max((x for v, ws in classes if v == "strike" for x in ws if x in pred), key=len, default="")
        tail = strip(pred[pred.find(word) + len(word):], DONE_TAILS) if word else ""
        struck = vc == "strike" and (done(tail + after, cands) or tail.startswith("得"))   # 「把他打得……」
        if hurt or struck:
            return _hit(ba_who)
    if blow_in(text) and (target or attack_who):
        return _hit(target or attack_who)
    if inst and not inst["body"] and (target or attack_who) and not benign:
        sure = vc == "strike" and bool(inst["means"])
        return _hit(target or attack_who, instrument=inst, confirm=not sure)
    if vc == "strike":
        if target:
            return _hit(target)
        word = max((x for v, ws in classes if v == "strike" for x in ws if x in pred), key=len, default="")
        if (attack_who or fight_with) and not o["len"] and done(pred[pred.find(word) + len(word):] + after, cands):
            return _hit(attack_who or fight_with)
    # 替／幫某人做一件事（不是上面那些）
    if help_who and help_who != "self" and pred and vc != "strike":
        return {"kind": "help", "who": help_who, "deed": (pred + after).strip("吧了")}
    return None


def mask_names(t: str, cands: dict) -> str:
    """認動作、日常的事用的句子：眼前的人的叫法整個遮掉（「賭坊東家」的賭不是要去賭、「打鐵的」的打不是動手）。"""
    words = sorted({x for c in cands["targets"] if c["kind"] == "person" for x in c["words"] if x and len(x) >= 2},
                   key=len, reverse=True)
    for x in words:
        t = t.replace(x, "＠" * len(x))
    return t


def mask_text(t: str, words_by_class, risky_classes, keep: set) -> str:
    """認動詞用的句子：高風險的動詞字，句子沒有明確對上那一類，就遮掉（「殺價」的殺不是動手）。"""
    out = list(t)
    hits = [(i, x, v) for v, ws in words_by_class for x in ws for i in _finds(t, x)]
    for i, x, v in hits:
        if v not in risky_classes or v in keep:
            continue
        if any(y != x and j <= i and i + len(x) <= j + len(y) for j, y, _ in hits):
            continue
        out[i:i + len(x)] = "〇" * len(x)
    return "".join(out)


def _finds(t: str, x: str) -> list[int]:
    out, i = [], t.find(x)
    while i >= 0:
        out.append(i)
        i = t.find(x, i + 1)
    return out


def leftover(t: str, cands: dict, known_words) -> str:
    """句子裡沒有著落的實詞：不是對象、錢貨、地點、虛詞，也不是認得的動作。"""
    covered = [False] * len(t)

    def cover(i, n):
        for k in range(i, min(len(t), i + n)):
            covered[k] = True
    for i in range(len(t)):
        if t[i] in CLAUSE_BREAKS or t[i] in PARTICLES or t[i] in QUANTITY:
            covered[i] = True
        who, n = who_at(t[i:], cands)
        if who:
            cover(i, n)
        g = goods_at(t[i:], cands)
        if g:
            cover(i, g)
        pl, n = place_at(t[i:])
        if pl:
            cover(i, n)
        b = blow_at(t[i:])
        if b:
            cover(i, b)
        for words in (known_words, COVERBS, BA, FROM, COVERT_LEADS, COVERT_STATES, COVERT_ADVERBS, THEFT_IDIOMS,
                      INSTR_LEADS, PRICE_HEADS, BODY_PARTS, HURT_RESULTS, AWAY_RESULTS, UP_RESULTS, DONE_TAILS,
                      COMPLEMENTS, NEGATIONS, REPORT_WORDS, NOT_MINE, POCKETS, HANDS, GROUND):
            for x in words:
                if x and t.startswith(x, i):
                    cover(i, len(x))
    return "".join(ch for ch, c in zip(t, covered) if not c)
