"""自由行動的理解：玩家的一句話 → 結構化的意圖（不是結果）。

意圖只有幾個封閉欄位：
  verb      做什麼（examine/apply/tap/treat/strike/talk/give/take/move/wait/note/other）
  target    對誰／對什麼——只能是伺服器列出的候選（玩家「以為」在這裡的人與東西，用玩家自己的叫法）
  modality  用什麼方式作用（震動、熱、割……）
  means     用自己的哪一項能力或哪件東西
  purpose   想達成什麼（help/harm/learn/None）
  hypothesis 玩家自己的推測（只記進玩家的腦中，不會變成世界真實）
裡面沒有任何「結果」欄位——結果只由世界模擬器（act.py）決定。

理解的方式：
- 詞表解析（parse_rules）：不需要 LLM。只認得意圖的形狀，認不出時回傳候選選項讓玩家點選，而不是猜。
- 先用詞表；詞表能可靠確定的（reliable）就不呼叫 LLM。
- LLM 解析（可選）：讓 LLM 從候選清單裡挑（schema 依這次的候選動態產生 enum）；輸出過白名單驗證（多出來的欄位、包括任何「結果」一律丟掉，
  target／means 必須是清單裡的 id）。驗證不過就退回詞表解析。這是 CLAUDE.md「模糊比對排除」原則的延伸：
  LLM 只能在伺服器給的精確選項之間選，不能發明對象。
"""

from __future__ import annotations

import json

from . import mind
from .content.nature import MODALITY_CUES, SAME_THING

VERBS = ["examine", "apply", "tap", "treat", "strike", "talk", "give", "take", "move", "wait", "note", "other"]
PURPOSES = ["help", "harm", "learn"]
MODALITIES = ["vibration", "heat", "cold", "cut", "chemical", "qi", "blunt", "care", "craft"]

VERB_WORDS = [
    ("apply", ["震碎", "打碎", "擊碎", "弄碎", "碎掉", "敲碎", "壓碎", "燒掉", "燒", "烤", "凍住", "凍", "割開", "割掉", "切開",
               "切掉", "刺穿", "劈開", "震"]),
    ("treat", ["治療", "醫治", "救治", "治好", "治一治", "診治", "包紮", "上藥", "施針", "針灸", "止血", "推拿", "治", "救"]),
    ("tap", ["敲敲", "敲一敲", "叩", "彈一彈", "敲"]),
    ("examine", ["檢查", "看看", "查看", "觀察", "診察", "診斷", "把脈", "摸摸", "摸一摸", "摸", "端詳", "研究", "打量",
                 "看一下", "瞧瞧", "聽聽", "感應", "感知", "探查", "感覺", "看"]),
    ("strike", ["揍", "攻擊", "毆打", "動手", "動粗", "踢", "殺", "砍", "打"]),
    ("give", ["給", "送給", "遞給", "交給", "塞給", "送"]),
    ("take", ["拿走", "摸走", "順走", "偷", "搶", "扒", "拿"]),
    ("talk", ["問問", "問", "告訴", "說", "聊"]),
    ("wait", ["休息", "等一會", "等", "坐一會", "消磨", "發呆", "時間", "歇", "坐下", "坐坐", "躺", "喘口氣", "靠著"]),
    ("move", ["走到", "前往", "回到", "去"]),
]
# 帶「打」字卻不是動手的詞：先換成意思相同、不會被當成「打人」的說法，再做比對（「打聽」不是揍人）。
# 只影響比對，玩家的原話照樣保留。
SOFT_DA = [("打招呼", "招呼"), ("打聲招呼", "招呼"), ("打個招呼", "招呼"), ("打交道", "往來"), ("打主意", "盤算"),
           ("打哈欠", "哈欠"), ("打噴嚏", "噴嚏"), ("打個盹", "小睡"), ("打聽", "問問"), ("打探", "問問"),
           ("打量", "端詳"), ("打工", "做工"), ("打雜", "做工"), ("打掃", "收拾"), ("打水", "提水"), ("打酒", "買酒"),
           ("打算", "想要"), ("打擾", "叨擾"), ("打烊", "收攤"), ("打包", "包好"), ("打坐", "靜坐"), ("打盹", "小睡"),
           ("打扮", "裝扮"), ("打賭", "賭"), ("打開", "開"), ("打點", "張羅"), ("打發", "應付"), ("打理", "料理")]


def normalize(text: str) -> str:
    for a, b in SOFT_DA:
        text = text.replace(a, b)
    return text


# ---------------------------------------------------------------- 高風險動作：說得明確才算
# 動手、拿走、給東西會真的改變世界（傷人、偷錢、送出東西），可是「打、殺、砍、拿、給、搶、送」這些字在日常說法裡
# 多半是別的意思（殺價、砍價、殺時間、拿主意、說給人聽、給人打招呼、搶著付帳）。這裡不替每個說法列例外，
# 而是看句子的結構：這個動詞的受詞是不是一個人（或東西、或錢貨），而且是玩家自己要做。
#   動手：動詞後面緊接著對象（「揍他」「打傷了陳伯」），或「把／將＋對象＋動詞」「跟／對／朝＋對象＋動詞」，
#         動詞後面沒有另外的受詞（「跟陳伯砍價」的受詞是「價」，不是陳伯）。
#   拿走：只有偷、搶、扒、摸走、順走這類字眼才是偷；受詞要是東西或錢貨（「偷點錢」「把錢袋摸走」）。
#         單說「拿」不算偷（拿藥、拿主意）——對上東西也只是比劃，不會變成順手牽羊。
#   給東西：要有交出去的東西（錢、幾文、酒、藥……或身上帶著的東西）；「說給他聽」「給他看看」的「給」只是介詞。
# 說不明確的，這幾個動詞就當作不在句子裡（其餘照常理解：講價、說消息、殺時間對上原有的動作，對不上就老實說）。
# 別人做的事（「聽說小虎打了人」「是誰偷了錢」）、否定（「別打他」）也不算玩家要動手。
RISKY = ("strike", "take", "give")
THEFT_WORDS = ["摸走", "順走", "偷", "搶", "扒"]
CLAUSE_BREAKS = "，。！？；、,.!?;：:「」『』…\n "
OBJ_PARTICLES = ["了", "死", "傷", "暈", "昏", "倒", "翻", "一頓", "幾下", "一下", "到", "中"]   # 「打死他」「打中陳伯」：受詞在後面
DONE_TAILS = ["一頓", "一拳", "一腳", "一巴掌", "一耳光", "一刀", "一棍", "一架", "架", "一下", "幾下", "兩下", "過去",
              "下去", "起來", "了", "走", "過來", "掉", "死", "傷", "暈", "倒"]
COVERBS = ["跟", "和", "同", "與", "對", "朝", "向", "找", "往"]
# 動詞後面接的是結果或去處，不是另一個受詞：先有結果（倒、翻、飛……）才接得上去處（「打倒在地」「踢飛到牆邊」）；
# 「得」後面要是人或身上吃的虧（「打得他直不起腰」「揍得鼻青臉腫」），「打得火熱」不算。
COMPLEMENTS = ("在", "到", "進", "出", "回", "向", "往")
HURT_MARKS = "傷腫血倒暈昏趴疼痛死殘斷青紫哭叫饒爬滾跪"
REPORT_WORDS = ["說", "講", "告訴", "聽", "看到", "看見", "見到", "懷疑", "猜", "覺得", "認為", "以為", "誰", "是不是",
                "有沒有", "為什麼", "怎麼", "問", "知道", "記得", "據說", "好像"]
NEGATIONS = ["不", "別", "沒", "莫", "勿", "甭", "休想"]
GOODS = ["錢", "文", "銅板", "銅錢", "銀子", "銀兩", "碎銀", "財物", "荷包", "錢袋", "錢包", "包袱", "東西", "藥", "酒",
         "飯", "吃的", "喝的", "饅頭", "包子", "乾糧", "點心", "糖", "果子", "禮", "貨", "水"]
MONEY_GOODS = ["錢", "文", "銅板", "銅錢", "銀子", "銀兩", "碎銀", "財物", "荷包", "錢袋", "錢包", "包袱", "東西"]   # 偷得走的
BLOWS = ["一拳", "一腳", "一巴掌", "一耳光", "耳光", "巴掌", "拳頭", "一刀", "一棍", "一記"]
QUANTITY = "一兩二三四五六七八九十百幾點些個把碗壺帖包塊串袋顆杯0123456789"
BODY_PARTS = ["臉", "頭", "手", "腿", "腳", "肚子", "背", "胸", "嘴", "鼻", "腰", "肩", "後腦"]


def _clause(t: str, i: int) -> tuple[int, int]:
    a = max((t.rfind(c, 0, i) for c in CLAUSE_BREAKS), default=-1) + 1
    ends = [j for c in CLAUSE_BREAKS if (j := t.find(c, i)) >= 0]
    return a, min(ends) if ends else len(t)


def _who_at(s: str, cands: dict) -> tuple[str | None, int]:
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


def _goods_at(s: str, cands: dict, money: bool = False) -> int:
    """s 開頭是不是交得出去、拿得走的東西（可以帶數量：「三文」「一壺酒」「點錢」）：回傳長度，不是就 0。"""
    k = 0
    while k < len(s) and s[k] in QUANTITY:
        k += 1
    rest = s[k:]
    words = (MONEY_GOODS if money else GOODS) + [x for m in cands["means"] for x in m["words"] if x]
    words += [x for c in cands["targets"] if c["kind"] == "thing" for x in c["words"] if x]
    hit = max((len(x) for x in words if rest.startswith(x)), default=0)
    if not hit and k and s[k - 1] in "0123456789十百" and rest.startswith("文"):
        hit = 1
    return k + hit if hit else 0


def _obj(s: str, cands: dict, want_goods: bool) -> tuple[str | None, int]:
    """動詞後面的受詞：對象（人／東西）或錢貨。「陳伯的臉」算陳伯本人、「陳伯的錢」算別人的錢貨（owned）；
    「陳伯的主意」兩樣都不是。回傳 (候選 id／"pronoun"／"goods"／"owned"／None, 長度)。"""
    who, n = _who_at(s, cands)
    if who:
        rest = s[n:]
        if rest.startswith("的"):
            if any(rest[1:].startswith(b) for b in BODY_PARTS):
                return who, n
            g = _goods_at(rest[1:], cands)
            return ("owned", n + 1 + g) if (g and want_goods and who != "self") else (None, 0)
        return who, n
    if want_goods and (g := _goods_at(s, cands, money=want_goods == "money")):
        return "goods", g
    return None, 0


def _strip(s: str, parts) -> str:
    changed = True
    while changed:
        changed = False
        for x in parts:
            if s.startswith(x):
                s, changed = s[len(x):], True
    return s


def _done(s: str, cands: dict | None = None) -> bool:
    """動詞後面沒有別的受詞：句子到這裡就完了，或只接著「一頓」「過去」「走」這類補語，
    或接著結果與去處（「打倒在地」「打得他直不起腰」）。"""
    t = _strip(s, DONE_TAILS)
    if not t or t[0] in CLAUSE_BREAKS:
        return True
    if t != s and t[0] in COMPLEMENTS:
        return True
    if t[0] == "得":
        rest = t[1:]
        return any(c in HURT_MARKS for c in rest[:6]) or bool(cands and _who_at(rest, cands)[0])
    return False


def _ba_object(before: str, cands: dict, goods: bool):
    """「把／將＋受詞」：受詞是誰（或什麼）。"""
    for ba in ("把", "將"):
        j = before.rfind(ba)
        if j >= 0:
            obj, _ = _obj(before[j + 1:], cands, want_goods=goods)
            if obj:
                return obj
    return None


def _negated(before: str) -> bool:
    tail = before[-3:].replace("不住", "")       # 「忍不住揍了他」不是否定
    return any(x in tail for x in NEGATIONS)


def _reading(t: str, i: int, word: str, verb: str, cands: dict) -> dict | None:
    """句子第 i 個字起的 word（某個高風險動詞）是不是玩家明確要做的事。是就回傳 {verb, target, theft}。"""
    a, b = _clause(t, i)
    before, after = t[a:i], t[i + len(word):b]
    if _negated(before) or any(x in before for x in REPORT_WORDS):
        return None       # 別這麼做、別人做的事、問誰做的：都不是玩家要動手
    if after.startswith(word[-1]):
        return None       # 疊字（「殺殺價」「偷偷溜走」）：當副詞或口頭禪，不是動手
    theft = verb == "take" and word in THEFT_WORDS
    obj, n = _obj(_strip(after, OBJ_PARTICLES), cands,
                  want_goods="money" if verb == "take" else verb == "give")   # 偷的是錢財（「扒飯」不是扒竊）
    if verb == "give":
        # 給東西：要有交出去的東西——「給陳伯三文」「送他一壺酒」「把錢給他」；「給他一拳」其實是動手
        if obj in (None, "goods", "owned"):
            return None
        rest = _strip(after, OBJ_PARTICLES)[n:]
        if any(rest.startswith(x) for x in BLOWS):
            return {"verb": "strike", "target": obj, "theft": False}
        if _goods_at(rest, cands) or (_ba_object(before, cands, goods=True) == "goods" and _done(rest)):
            return {"verb": "give", "target": obj, "theft": False}
        if _done(rest) and _goods_in(before, cands):
            return {"verb": "give", "target": obj, "theft": False}     # 「五文錢給陳伯」「掏出三文塞給他」：東西說在前面
        return None
    if verb == "take":
        if obj == "owned":
            return {"verb": "take", "target": "here", "theft": True}   # 拿走別人的錢：就是偷
        if obj == "goods":
            return {"verb": "take", "target": "here", "theft": True} if theft else None
        if obj and obj != "pronoun":
            if _kind(cands, obj) != "thing":
                return None      # 「拿他沒轍」「拿陳伯開玩笑」：人拿不走，這個「拿」不是拿東西
            return {"verb": "take", "target": obj, "theft": theft}       # 一件看得到的東西
        ba = _ba_object(before, cands, goods="money")
        if ba and _done(after) and (theft or ba not in ("goods", "pronoun")):
            return {"verb": "take", "target": "here" if ba in ("goods", "owned") else ba, "theft": theft or ba == "owned"}
        return None
    # 動手：動詞後面緊接著對象，或「把／將＋對象＋動詞」「跟／對／朝＋對象＋動詞」且動詞後面沒有另外的受詞
    if obj:
        return {"verb": "strike", "target": obj, "theft": False}
    ba = _ba_object(before, cands, goods=False)
    if ba and ba != "goods" and _strip(after, DONE_TAILS).startswith("得"):
        return {"verb": "strike", "target": ba, "theft": False}      # 「把他打得……」：受詞已經在前面，「得」後面只是打成什麼樣
    if not _done(after, cands):
        return None
    if ba:
        return {"verb": "strike", "target": ba, "theft": False}
    for cv in COVERBS:
        j = before.rfind(cv)
        if j < 0:
            continue
        who, n = _who_at(before[j + len(cv):], cands)
        if who and len(before) - (j + len(cv) + n) <= 4:
            return {"verb": "strike", "target": who, "theft": False}
    return None


def _kind(cands: dict, cid: str) -> str | None:
    return next((c["kind"] for c in cands["targets"] if c["id"] == cid), None)


def _goods_in(s: str, cands: dict, money: bool = False) -> bool:
    """s 裡面有沒有交得出去的東西（任何位置）。"""
    return any(_goods_at(s[k:], cands, money) for k in range(len(s)))


def _people_in(s: str, cands: dict) -> list[tuple[int, str, int]]:
    """s 裡提到的對象（人、代名詞）：[(位置, id, 長度)]，不重疊。"""
    out, k = [], 0
    while k < len(s):
        who, n = _who_at(s[k:], cands)
        if who and who != "self" and (who == "pronoun" or _kind(cands, who) == "person"):
            out.append((k, who, n))
            k += n
        else:
            k += 1
    return out


# ---------------------------------------------------------------- 看結果，不看動詞
# 動詞說法無窮（踹、搧、賞一巴掌、撂倒、順手牽走、塞到手裡……），不替它們一一列詞。
# 改看這一句話裡有沒有「明確的對象」加上「明確的結果」：
#   動手：對象＋落在對方身上的一下（一拳、一腳、一巴掌、耳光、一棍……），或「把對象＋……＋倒／傷／暈」這種吃了虧的結果。
#   偷：別人的錢財（「陳伯的錢袋」）＋離開對方的結果（……走、揣進懷裡、到手），或「從對方身上／懷裡＋……＋錢財」。
#   給：錢貨＋落到對方手上（「塞到他手裡」「放進乞丐碗裡」）。
# 別人做的事、否定、被動（「被打倒」）都不算；對象對不上（說的人不在）就不成立，不改找旁邊的人。
BLOW_UNITS = "拳腳掌棍刀鞭記"
BLOW_FORMS = ("巴掌", "耳光", "嘴巴子", "拳頭", "老拳", "拳腳", "窩心腳")
HURT_RESULTS = ("倒", "傷", "暈", "昏", "趴", "翻", "殘", "死", "斷", "腫")
AWAY_RESULTS = ("走", "到手", "過來", "據為己有", "佔為己有", "揣")
POCKETS = ("懷裡", "懷中", "袖裡", "袖中", "口袋", "兜裡", "包袱裡", "身上", "腰間", "錢袋裡", "荷包裡")
HANDS = ("手裡", "手上", "手中", "懷裡", "懷中", "碗裡", "碗中", "面前", "跟前", "腳邊")
NOT_MINE = ("被", "挨", "讓人", "叫人")


def _blow_in(s: str) -> bool:
    if any(x in s for x in BLOW_FORMS):
        return True
    for k, ch in enumerate(s[1:], 1):
        if ch in BLOW_UNITS and s[k - 1] in QUANTITY and not s[k + 1:k + 2] == "法":   # 一拳、兩腳、幾記；「一刀法」不算
            return True
    return False


def _clause_reading(t: str, a: int, b: int, cands: dict) -> dict | None:
    c = t[a:b]
    if not c or any(x in c for x in REPORT_WORDS + list(NOT_MINE)):
        return None
    people = _people_in(c, cands)
    if not people:
        return None
    k, who, n = people[0]
    if _negated(c[:k]):
        return None
    if "我" in c[k + n:]:
        return None      # 「陳伯給了我一巴掌」：動手的是對方
    after = c[k + n:]
    owned = after.startswith("的") and _goods_at(after[1:], cands, money=True)
    # 動手：對象＋落在身上的一下；或「把／將對象……倒／傷」。句子一開頭就是那個人（「陳伯一巴掌打過來」），動手的是他
    if not owned and k > 0 and _blow_in(c):
        return {"verb": "strike", "target": who, "theft": False}
    if not owned and any(c[max(0, k - 2):k].endswith(x) for x in ("把", "將")) and \
            any(r in after for r in HURT_RESULTS) and not after.startswith("的"):
        return {"verb": "strike", "target": who, "theft": False}
    if not owned and k >= 2 and not after.startswith("的") and \
            any(c[:k].endswith(r) or c[:k].endswith(r + "了") for r in HURT_RESULTS):
        return {"verb": "strike", "target": who, "theft": False}      # 「撂倒了陳伯」「踹傷他」
    # 偷：別人的錢財＋離開對方
    if owned:
        tail = after[1 + owned:]
        if any(c[:k].endswith(r) or c[:k].endswith(r + "了") for r in AWAY_RESULTS if r != "揣") or \
                ("把" in c[:k] or "將" in c[:k]) and (any(r in tail for r in AWAY_RESULTS) or "進" in tail):
            return {"verb": "take", "target": "here", "theft": True}
    if c[:k].endswith("從") and any(after.startswith(x) for x in POCKETS) and _goods_in(after, cands, money=True):
        return {"verb": "take", "target": "here", "theft": True}      # 「從他懷裡摸出幾文」
    # 給：錢貨＋落到對方手上
    if c[:k].endswith(("到", "進", "在")) and _goods_in(c[:k], cands) and \
            any(after.lstrip("的").startswith(x) for x in HANDS):
        return {"verb": "give", "target": who, "theft": False}
    return None


def readings(t: str, cands: dict) -> tuple[list[dict], str]:
    """找出句子裡所有高風險動詞，各自判斷是不是明確的。回傳 (明確的讀法, 遮掉不明確那些字之後的句子)。"""
    hits = [(m, x, v) for v, ws in VERB_WORDS for x in ws for m in _finds(t, x)]
    out, masked = [], list(t)
    for i, x, v in hits:
        if v not in RISKY:
            continue
        if any(y != x and j <= i and i + len(x) <= j + len(y) for j, y, _ in hits):
            continue     # 被更長的詞包住（「打碎」的「打」、「拿走」的「拿」）
        r = _reading(t, i, x, v, cands)
        if r:
            out.append(r)
        else:
            masked[i:i + len(x)] = "〇" * len(x)
    seen, k = set(), 0
    while k < len(t):
        a, b = _clause(t, k)
        if (a, b) not in seen:
            seen.add((a, b))
            r = _clause_reading(t, a, b, cands)
            if r and not any(o["verb"] == r["verb"] for o in out):
                out.append(r)
        k = b + 1
    return out, "".join(masked)


def _finds(t: str, x: str) -> list[int]:
    out, i = [], t.find(x)
    while i >= 0:
        out.append(i)
        i = t.find(x, i + 1)
    return out


def read(w, text: str, cands: dict | None = None) -> tuple[list[dict], str]:
    """玩家的一句話 → (明確的高風險讀法, 拿來認動詞的句子)。認動詞（動作、日常的事、打聽告訴）都用後者。"""
    return readings(normalize((text or "").strip()[:200]), cands or candidates(w))


# 「四周」：不指定對象，感應、察看身邊所有的人與東西（只用不必碰到對方的感官）
AROUND_WORDS = ["四周", "周圍", "附近", "身邊", "周遭", "四下"]
SENSE_WORDS = ["感應", "感知", "探查", "運功", "凝神"]
# 能對自己做的事：看看、敲敲、醫治、（明說了的）作用。對自己動手打、跟自己說話、給自己東西都不成立。
SELF_VERBS = ("examine", "tap", "treat", "apply", "note")
NOTE_WORDS = ["懷疑", "猜", "覺得", "認為", "推測", "大概是", "應該是", "可能是", "看來是"]
HELP_WORDS = ["救", "治", "幫", "病因", "緩解", "減輕", "好起來"]
HARM_WORDS = ["殺", "傷", "打死", "弄死", "教訓", "報仇"]
PERSON_PRONOUNS = ["這個人", "那個人", "對方", "病人", "他", "她"]
THING_PRONOUNS = ["那個東西", "這個東西", "那東西", "這東西", "那顆", "這顆", "那塊", "這塊", "它", "異物", "硬塊", "團塊"]
NEEDS_TARGET = ("examine", "apply", "tap", "treat", "strike", "give", "take", "talk")
SELF_WORDS = ["我自己", "自己", "自身", "我身上", "我的身體"]
INSIDE_WORDS = ["體內", "身體裡", "肚子", "肚裡", "腹中", "裡面", "身上"]
# 看一個人：只有說到要碰（摸、把脈、按一按）或要看病看傷，才是要碰到對方；光是看、偷偷看，不必對方肯
TOUCH_WORDS = ["摸", "把脈", "號脈", "切脈", "按", "捏", "碰", "診", "檢查", "掀開", "翻開", "推拿", "揉"]
BODY_CUES = ["病", "傷", "脈", "身子", "身體", "不舒服", "哪裡疼", "症"]
# 「請陳伯看看我的東西」：看的是對方，不是要看對方
VIEWER_LEADS = ["讓", "請", "叫", "拿給", "遞給", "指給", "秀給", "亮給"]


def wants_touch(text: str, verb: str) -> bool:
    if verb == "tap":
        return True
    return any(x in text for x in TOUCH_WORDS + BODY_CUES + INSIDE_WORDS)


def viewer(text: str, cands: dict) -> str | None:
    """「讓／請／叫＋某人＋看」：某人是看的那一方。回傳那個人的候選 id。"""
    for k in range(len(text)):
        for lead in VIEWER_LEADS:
            if not text.startswith(lead, k):
                continue
            who, n = _who_at(text[k + len(lead):], cands)
            rest = text[k + len(lead) + n:]
            if who and who != "pronoun" and _kind(cands, who) == "person" and rest.startswith(("看", "瞧", "過目")):
                return who
    return None


# ---------------------------------------------------------------- 候選：玩家「以為」在這裡的人與東西
def candidates(w) -> dict:
    p = w.player
    loc = p["location"]
    targets = [{"id": "self", "kind": "self", "label": "你自己", "words": ["我自己", "自己"]}]
    present = list(w.present_npcs(loc))
    if loc == "yamen":
        present += [i for i, n in w.npcs.items() if n["status"] == "jailed" and i not in present]
    for nid in present:
        n = w.npcs[nid]
        met = nid in p["met"]
        words = ([*n["aliases"], n["call"]] if met else []) + seen_words(n)
        targets.append({"id": f"p:{nid}", "kind": "person", "label": n["call"] if met else f"一個{n['role']}",
                        "words": [x for x in words if x]})
    targets.append({"id": "here", "kind": "place", "label": "四周", "words": AROUND_WORDS})
    reach = set(present) | {"player"}
    for tid, b in mind.mind(p)["things"].items():
        t = w.things.get(tid)
        if not t or not t["active"]:
            continue
        host = b.get("host") or b.get("holder")
        if host not in reach:
            continue
        where = ""
        if b.get("host") and b["host"] != "player":
            # 對象清單跟人一樣照玩家認得的叫：沒對上名字的只說身分
            who = n_host["call"] if (n_host := w.npcs.get(b["host"])) and b["host"] in p["met"] else \
                f"那個{n_host['role']}" if n_host else w.name(b["host"])
            where = f"（{who}{mind.region_label(b['noticed'].get('region'), mind.mind(p)['domains'])}）"
        words = thing_words(b, held=b.get("holder") == "player")
        targets.append({"id": f"t:{tid}", "kind": "thing", "label": f"{b['label']}{where}", "words": words,
                        "host": b.get("host")})
    means = []
    for ab in p.get("abilities", []):
        means.append({"id": f"a:{ab['id']}", "label": ab.get("label", ""), "modality": ab["modality"],
                      "words": [x for x in (ab.get("label"), ab.get("claim")) if x]})
    for t in mind.things_of(w, "player", held=True):
        b = mind.belief(p, t["id"]) or {}
        means.append({"id": f"i:{t['id']}", "label": b.get("label", "隨身的東西"), "modality": next(iter(t["tool"]), None),
                      "words": thing_words(b, held=True)})
    return {"targets": targets, "means": means}


def absent_mention(w, text: str, cands: dict) -> str | None:
    """玩家提到一個自己知道、但現在不在眼前的東西（例如那個人已經走了）：回傳玩家對它的叫法。"""
    here = {c["id"] for c in cands["targets"]}
    for tid, b in mind.mind(w.player)["things"].items():
        if f"t:{tid}" in here:
            continue
        if any(x and x in text for x in thing_words(b)):
            return b["label"]
    return None


def seen_words(n: dict) -> list[str]:
    """還不認識的人，玩家只能用看得到的樣子叫他：身分（「鎮口守門人」「守門人」）、外表（「老兵」「姑娘」）。"""
    role = n["role"]
    out = [role] + [role[-k:] for k in (3, 2) if len(role) > k]
    first = (n.get("appearance") or "").split("，")[0].split("。")[0]
    if "的" in first:
        head = first.rsplit("的", 1)[1].strip()
        if 2 <= len(head) <= 4:
            out.append(head)
    return list(dict.fromkeys(x for x in out if len(x) >= 2))


def thing_words(b: dict, held: bool = False) -> list[str]:
    """玩家對一個東西的叫法，以及它的短稱（「老菜刀」→「菜刀」）。隨身的東西連最後一個字也算（「那把刀」）。"""
    out = []
    for s in (b.get("label") or "", (b.get("named") or {}).get("word") or ""):
        if not s:
            continue
        out.append(s)
        for part in s.replace("（", "|").replace("）", "|").replace("「", "|").replace("」", "|").split("|"):
            part = part.strip("的 ")
            if len(part) >= 2:
                out.append(part)
                if part.startswith("體內的") and len(part) > 3:
                    out.append(part[3:])
                out += [part[-k:] for k in (3, 2) if len(part) > k]
                if held and part:
                    out.append(part[-1])
    return list(dict.fromkeys(x for x in out if x))


# ---------------------------------------------------------------- 詞表解析
def first_verb(text: str) -> str | None:
    """句子裡的動作（照 VERB_WORDS 的先後）；被更長的命中詞包住的短詞不算（「摸走」裡的「摸」不是察看）。"""
    hits = verb_hits(text)
    return next((v for v, _ in VERB_WORDS if v in hits), None)


def _first(text, table):
    for name, words in table:
        if any(x in text for x in words):
            return name
    return None


def parse_rules(w, text: str, cands: dict | None = None) -> tuple[dict | None, list[dict]]:
    """回傳 (意圖, 候選選項)。意圖為 None 時，前端顯示選項讓玩家挑（「你是想……？」）。"""
    cands = cands or candidates(w)
    raw = (text or "").strip()[:200]
    t = normalize(raw)
    reads, tv = readings(t, cands)      # 認動詞用 tv：說得不明確的動手／拿走／給東西已經遮掉
    verb = first_verb(tv)
    if not verb and any(x in t for x in NOTE_WORDS):
        verb = "note"
    risky = None
    if verb in RISKY or (reads and verb not in ("treat", "apply")):
        risky = reads[0] if reads else None     # 說明白了的動手／偷／給：結果比旁邊的「過去」「看」更算數
        verb = risky["verb"] if risky else None
    modality = _first(tv, MODALITY_CUES)
    means = next((m for m in cands["means"] if any(x and x in t for x in m["words"])), None)
    if not modality and means:
        modality = means["modality"]
    if verb == "apply" and not modality:
        modality = "blunt"
    if verb == "treat" and not modality:
        modality = "chemical" if "藥" in t else "care"
    show = None
    if verb in ("examine", None) and not risky and (show := viewer(t, cands)):
        verb = "talk"      # 請對方看東西：是跟對方打交道，不是去看對方
    target = risky_target(w, risky, cands, t) if risky else resolve_target(w, t, cands, verb)
    if show:
        target = next(c for c in cands["targets"] if c["id"] == show)
    if verb == "move" and target and target["kind"] == "person" and not any(x in t for x in ("到", "往", "回")):
        verb = "talk"      # 「去找陳伯」「過去跟他說」：要找的是眼前的人，不是要去哪裡
    if not verb and target and target["kind"] == "person":
        verb = "talk"      # 說了要跟眼前哪一位做件事（陪、請、過兩招……），選單上沒有這件事：就是走過去跟對方打交道
    if not target and verb == "examine" and (modality == "qi" or any(x in t for x in SENSE_WORDS)):
        target = next(c for c in cands["targets"] if c["id"] == "here")   # 運功感應：不必指定對象，感應身邊
    purpose = "help" if any(x in tv for x in HELP_WORDS) else "harm" if any(x in tv for x in HARM_WORDS) else \
        "learn" if verb in ("examine", "tap") else None
    intent = {"verb": verb or "other", "target": target["id"] if target else None, "modality": modality,
              "means": means["id"] if means else None, "purpose": purpose,
              "hypothesis": raw if verb == "note" or any(x in t for x in NOTE_WORDS) else None, "text": raw,
              "deep": any(x in t for x in INSIDE_WORDS), "touch": wants_touch(t, verb or ""), "show": bool(show)}
    if risky:
        intent["theft"] = risky["theft"]
    needs_target = intent["verb"] in NEEDS_TARGET
    if verb and (target or not needs_target):
        return intent, []
    if not verb and not target:
        return None, []   # 動作和對象都對不上：不拿「察看／說話／醫治」這幾個固定選項去猜
    return None, clarify(w, intent, cands)


def risky_target(w, r: dict, cands: dict, text: str = ""):
    """明確的動手／拿走／給東西指向誰。代名詞只指正在說話、剛關注的那一位（人還在眼前才算）；
    那個人走了，不改猜成旁邊的人。"""
    by_id = {c["id"]: c for c in cands["targets"]}
    if r["target"] != "pronoun":
        return by_id.get(r["target"])
    if text:      # 「陳伯，……給他三文」：「他」先指同一句話裡點了名、就在眼前的那一位
        named = {c["id"] for c in cands["targets"] if c["kind"] == "person" and any(x and x in text for x in c["words"])}
        if len(named) == 1:
            return by_id.get(named.pop())
    p = w.player
    focus = p.get("talking_to") or p.get("focus_person")
    if focus:
        return by_id.get(f"p:{focus}")
    people = [c for c in cands["targets"] if c["kind"] == "person"]
    return people[0] if len(people) == 1 else None


def resolve_target(w, t: str, cands: dict, verb: str | None):
    """精確比對：候選的叫法出現在句子裡，或用代名詞指向剛剛關注的人／東西。不做模糊比對。"""
    p = w.player
    named = [c for c in cands["targets"] if any(x and x in t for x in c["words"])]
    things = [c for c in named if c["kind"] == "thing"]
    persons = [c for c in named if c["kind"] == "person"]
    if things:
        return max(things, key=lambda c: max(len(x) for x in c["words"] if x in t))
    focus_thing = p.get("focus_thing")
    if any(x in t for x in THING_PRONOUNS) and focus_thing:
        hit = next((c for c in cands["targets"] if c["id"] == f"t:{focus_thing}"), None)
        if hit:
            return hit
    person = persons[0] if persons else None
    if not person and any(x in t for x in PERSON_PRONOUNS):
        focus = p.get("talking_to") or p.get("focus_person")
        person = next((c for c in cands["targets"] if c["id"] == f"p:{focus}"), None)
        if not person:
            people = [c for c in cands["targets"] if c["kind"] == "person"]
            person = people[0] if len(people) == 1 else None
    if person and verb in ("apply", "tap", "treat") and any(x in t for x in INSIDE_WORDS):
        inside = [c for c in cands["targets"] if c["kind"] == "thing" and c.get("host") == person["id"][2:]]
        if len(inside) == 1:
            return inside[0]
    if person:
        return person
    if any(x in t for x in ("我自己", "自己")):     # 明說對自己：做不成的（打自己）由 act 回絕，不改猜別人
        return cands["targets"][0]
    places = [c for c in named if c["kind"] == "place"]
    if places and verb in ("examine", "tap"):
        return places[0]
    return None


VERB_LABEL = {"examine": "仔細察看", "apply": "對它下手", "tap": "敲一敲", "treat": "替對方醫治", "strike": "動手打",
              "talk": "跟對方說話", "give": "給對方東西", "take": "拿走", "other": "試試看"}


HEAL_DOMAINS = ("medicine_trad", "herbal")
HEAL_MODALITIES = ("care", "chemical")


def can_heal(w) -> bool:
    """玩家實際上治得了人：懂醫藥（見識）、有裁定過的醫治本事，或身上帶著藥。"""
    p = w.player
    return any(d in mind.mind(p)["domains"] for d in HEAL_DOMAINS) or \
        any(a["modality"] in HEAL_MODALITIES for a in p.get("abilities", [])) or p["inventory"].get("medicine", 0) > 0


def doable(w, verb: str, target: dict) -> bool:
    """這個動作對這個對象，玩家做得到嗎。說話只對人；醫治要懂醫藥或帶著藥；給東西要身上有東西。"""
    if verb == "talk":
        return target["kind"] == "person"
    if verb == "treat":
        return can_heal(w)
    if verb == "give":
        return target["kind"] == "person" and (w.player["money"] > 0 or bool(mind.things_of(w, "player", held=True)))
    return True


def said_verbs(text: str) -> list[str]:
    """句子本身提到的動作（照 VERB_WORDS 的先後）。"""
    hits = verb_hits(normalize(text or ""))
    return [v for v, _ in VERB_WORDS if v in hits]


def clarify(w, partial: dict, cands: dict) -> list[dict]:
    """解析不完整時，給玩家幾個具體的選項（伺服器產生、伺服器驗證）。

    只列「這句話提到的」而且「玩家做得到的」動作：沒提到醫治就不問要不要醫治，不懂醫藥也不列；
    句子沒提到任何動作時，人只給「跟對方說話」，東西只給「仔細察看」——不拿固定的幾個動作去猜。"""
    opts = []
    if partial["verb"] in RISKY:
        return opts       # 動手、拿走、給東西不替玩家猜對象：說了誰就是誰，對不上就不做
    # 只給身邊的人和東西：「你自己」「四周」不當成猜測的選項（不會冒出「對你自己下手」）
    targets = [c for c in cands["targets"] if c["kind"] in ("person", "thing")]
    if partial.get("target"):
        targets = [c for c in targets if c["id"] == partial["target"]]
    for c in targets[:4]:
        if partial["verb"] not in (None, "other"):
            verbs = [partial["verb"]]
        else:
            verbs = [v for v in said_verbs(partial.get("text") or "") if v not in RISKY] or \
                (["talk"] if c["kind"] == "person" else ["examine"])
        for v in verbs:
            if not doable(w, v, c):
                continue
            opts.append({**partial, "verb": v, "target": c["id"], "label": f"{VERB_LABEL.get(v, v)}：{c['label']}"})
            if len(opts) >= 4:
                return opts
    return opts


# ---------------------------------------------------------------- 詞表解析夠不夠可靠
def verb_hits(text: str) -> set[str]:
    """句子裡出現了哪幾類動詞。被更長的命中詞包住的短詞不算（「敲碎」裡的「敲」）。"""
    hits = [(x, v) for v, ws in VERB_WORDS for x in ws if x in text]
    return {v for x, v in hits if not any(x != y and x in y for y, _ in hits)}


def reliable(text: str, it: dict | None, tv: str | None = None) -> bool:
    """詞表解析的結果可以直接用，不必再問 LLM：只認出一種動作，對象有著落（或這種動作不需要對象），
    要「作用」在東西上時，用什麼方式也講明了。其餘（開放式的說法）才交給 LLM 理解。"""
    if not it or it["verb"] == "other":
        return False
    tv = tv if tv is not None else normalize(text)
    if len(verb_hits(tv)) > 1:
        return False
    if it["verb"] == "apply" and not (_first(tv, MODALITY_CUES) or it.get("means")):
        return False
    return True


# ---------------------------------------------------------------- LLM 解析（可選）
VERB_MEANING = {
    "examine": "看、摸、聽、診察，想弄清楚對象的狀況", "apply": "用某種方式作用在一個東西上（弄碎、加熱、割開……）",
    "tap": "敲一敲、叩一叩，聽它的聲音", "treat": "替人醫治、減輕病痛", "strike": "動手打人",
    "talk": "跟人說話", "give": "把東西給人", "take": "把東西拿走", "move": "去別的地方", "wait": "等待、休息",
    "note": "只是說出自己的推測", "other": "以上都不像",
}


def codes(cands: dict) -> dict:
    """給 LLM 看的短代號 → 真正的候選 id。代號沒有冒號（實測模型會把「t:t7：石淋」截成 t7），
    依候選順序固定產生；伺服器自己對回去，模型永遠碰不到真正的 id 格式。"""
    # 「你自己」排在最後：實測模型對不上時會挑第一項，不能讓「對不上」變成「對自己下手」
    order = [c for c in cands["targets"] if c["id"] != "self"] + [c for c in cands["targets"] if c["id"] == "self"]
    out = {f"T{i}": c["id"] for i, c in enumerate(order, 1)}
    out.update({f"M{i}": m["id"] for i, m in enumerate(cands["means"], 1)})
    return out


def schema_for(cands: dict) -> dict:
    """這一次請求專用的 schema：target／means 只能是這次的代號，其他欄位只能是固定清單裡的值。
    注意：實測 Ollama 0.31.1 + qwen3.5 不會依 format 的 schema 限制輸出（連必填欄位都不管），
    所以真正的防線是提示（代號、一個欄位一個值）＋伺服器端白名單；schema 只是在支援的版本上多一層。"""
    code = codes(cands)

    def one_of(values):
        return {"type": ["string", "null"], "enum": [*values, None]}
    return {"type": "object", "properties": {
        "verb": {"type": "string", "enum": VERBS},
        "target": one_of(k for k in code if k.startswith("T")),
        "means": one_of(k for k in code if k.startswith("M")),
        "modality": one_of(MODALITIES),
        "purpose": one_of(PURPOSES),
    }, "required": ["verb", "target", "means", "modality", "purpose"]}


def llm_prompt(text: str, cands: dict) -> tuple[str, str, dict]:
    """回傳 (system, user, schema)。"""
    verbs = "；".join(f"{v}＝{VERB_MEANING[v]}" for v in VERBS)
    system = ("你是一個文字冒險遊戲的指令理解器，把玩家的一句話整理成一個 JSON 物件，欄位是 verb、target、means、modality、purpose，"
              "每個欄位只放一個值。"
              "target 是對象清單裡的一個代號（像 T2 這樣一個英文字母加數字），means 是能力與物品清單裡的一個代號（像 M1）；"
              "清單裡沒有合適的就填 null。"
              f"verb 的意思：{verbs}。"
              f"modality 是作用的方式，從 {MODALITIES} 選一個或填 null；purpose 從 {PURPOSES} 選一個或填 null。"
              "玩家可能用自己的說法稱呼清單裡的東西，依意思對應到最接近的那一項。"
              "你只負責理解玩家想做什麼，事情的結果由遊戲世界決定。")
    code = codes(cands)
    label = {c["id"]: c["label"] for c in cands["targets"] + cands["means"]}
    tl = [f"{k}　{label[v]}" for k, v in code.items() if k.startswith("T")]
    ml = [f"{k}　{label[v]}" for k, v in code.items() if k.startswith("M")]
    user = "【對象】\n" + "\n".join(tl) + "\n【能力與物品】\n" + ("\n".join(ml) or "（無）") + f"\n【玩家說】{text}"
    return system, user, schema_for(cands)


def validate_llm_intent(raw, cands: dict, text: str) -> dict | None:
    """白名單：target／means 必須一字不差地是這次的代號（或原本的候選 id）；「t7」這種不完整的寫法不收、不補全。
    欄位只能是字串或 null；其餘欄位（包括任何「結果」）一律丟掉。"""
    if not isinstance(raw, dict) or not isinstance(raw.get("verb"), str) or raw["verb"] not in VERBS:
        return None
    if any(raw.get(k) is not None and not isinstance(raw.get(k), str) for k in ("target", "means", "modality", "purpose")):
        return None   # 欄位只能是字串或 null（實測模型偶爾會回陣列）：不收，不猜
    code = codes(cands)
    tids = {c["id"] for c in cands["targets"]}
    mids = {m["id"] for m in cands["means"]}

    def pick(v, ids, prefix):
        if v is None:
            return None, True
        if v in ids:
            return v, True
        if v.startswith(prefix) and v in code:
            return code[v], True
        return None, False
    target, ok_t = pick(raw.get("target"), tids, "T")
    means, ok_m = pick(raw.get("means"), mids, "M")
    if not (ok_t and ok_m):
        return None
    if target == "self" and not any(x in text for x in SELF_WORDS):
        target = None   # 玩家沒提到自己，LLM 卻挑了「你自己」：多半是對不上時的預設值，不當真（改問玩家）
    return {"verb": raw["verb"], "target": target, "means": means,
            "modality": raw.get("modality") if raw.get("modality") in MODALITIES else None,
            "purpose": raw.get("purpose") if raw.get("purpose") in PURPOSES else None,
            "hypothesis": text if raw["verb"] == "note" else None, "text": text,
            "deep": any(x in text for x in INSIDE_WORDS), "touch": wants_touch(text, raw["verb"])}


def parse(w, text: str, llm=None) -> tuple[dict | None, list[dict]]:
    """llm：可選，(system, user, schema) -> dict。
    先用詞表解析；詞表能可靠確定的就直接用（不呼叫 LLM）。開放式的說法才問 LLM，過不了白名單就回到詞表的結果／澄清選項。
    動手、拿走、給東西不論誰讀出來，都要句子本身說得明確（readings）才成立：LLM 讀成動手、句子卻沒有明確的動手，就不採信。"""
    cands = candidates(w)
    raw = (text or "").strip()[:200]
    it, opts = parse_rules(w, text, cands)
    reads, tv = readings(normalize(raw), cands)
    if not llm or reliable(raw, it, tv):
        return it, opts
    try:
        got = validate_llm_intent(llm(*llm_prompt(text, cands)), cands, raw)
        if got and got["verb"] in RISKY:
            r = next((r for r in reads if r["verb"] == got["verb"]), None)
            if not r:
                return it, opts        # 句子裡沒有明確的這種動作：不照 LLM 的讀法動手
            tgt = risky_target(w, r, cands, raw)
            got.update(target=tgt["id"] if tgt else None, theft=r["theft"])
            return (got, []) if tgt else (None, [])
        if got and got["target"] is None and got["verb"] in NEEDS_TARGET:
            return None, clarify(w, got, cands)   # 懂了想做什麼，但對象對不上：給選項，不猜
        if got:
            return got, []
    except Exception:
        pass
    return it, opts


def same_concept(a: str | None, b: str | None) -> bool:
    return bool(a and b) and (a == b or any(a in g and b in g for g in SAME_THING))


def describe_intent(intent: dict) -> str:
    return json.dumps({k: intent.get(k) for k in ("verb", "target", "modality", "means", "purpose")}, ensure_ascii=False)
