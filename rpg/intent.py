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
    ("strike", ["揍", "攻擊", "踢", "殺", "砍", "打"]),
    ("give", ["給", "送給", "遞給"]),
    ("take", ["拿走", "偷", "搶", "拿"]),
    ("talk", ["問問", "問", "告訴", "說", "聊"]),
    ("wait", ["休息", "等一會", "等", "坐一會"]),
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
    verb = _first(t, VERB_WORDS)
    if not verb and any(x in t for x in NOTE_WORDS):
        verb = "note"
    modality = _first(t, MODALITY_CUES)
    means = next((m for m in cands["means"] if any(x and x in t for x in m["words"])), None)
    if not modality and means:
        modality = means["modality"]
    if verb == "apply" and not modality:
        modality = "blunt"
    if verb == "treat" and not modality:
        modality = "chemical" if "藥" in t else "care"
    target = resolve_target(w, t, cands, verb)
    if not target and verb == "examine" and (modality == "qi" or any(x in t for x in SENSE_WORDS)):
        target = next(c for c in cands["targets"] if c["id"] == "here")   # 運功感應：不必指定對象，感應身邊
    purpose = "help" if any(x in t for x in HELP_WORDS) else "harm" if any(x in t for x in HARM_WORDS) else \
        "learn" if verb in ("examine", "tap") else None
    intent = {"verb": verb or "other", "target": target["id"] if target else None, "modality": modality,
              "means": means["id"] if means else None, "purpose": purpose,
              "hypothesis": raw if verb == "note" or any(x in t for x in NOTE_WORDS) else None, "text": raw,
              "deep": any(x in t for x in INSIDE_WORDS)}
    needs_target = intent["verb"] in NEEDS_TARGET
    if verb and (target or not needs_target):
        return intent, []
    if not verb and not target:
        return None, []   # 動作和對象都對不上：不拿「察看／說話／醫治」這幾個固定選項去猜
    return None, clarify(w, intent, cands)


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


def clarify(w, partial: dict, cands: dict) -> list[dict]:
    """解析不完整時，給玩家幾個具體的選項（伺服器產生、伺服器驗證）。"""
    opts = []
    verbs = [partial["verb"]] if partial["verb"] not in (None, "other") else ["examine", "talk", "treat"]
    # 只給身邊的人和東西：「你自己」「四周」不當成猜測的選項（不會冒出「對你自己下手」）
    targets = [c for c in cands["targets"] if c["kind"] in ("person", "thing")]
    if partial.get("target"):
        targets = [c for c in targets if c["id"] == partial["target"]]
    for v in verbs:
        for c in targets[:4]:
            opts.append({**partial, "verb": v, "target": c["id"], "label": f"{VERB_LABEL.get(v, v)}：{c['label']}"})
            if len(opts) >= 4:
                return opts
    return opts


# ---------------------------------------------------------------- 詞表解析夠不夠可靠
def verb_hits(text: str) -> set[str]:
    """句子裡出現了哪幾類動詞。被更長的命中詞包住的短詞不算（「敲碎」裡的「敲」）。"""
    hits = [(x, v) for v, ws in VERB_WORDS for x in ws if x in text]
    return {v for x, v in hits if not any(x != y and x in y for y, _ in hits)}


def reliable(text: str, it: dict | None) -> bool:
    """詞表解析的結果可以直接用，不必再問 LLM：只認出一種動作，對象有著落（或這種動作不需要對象），
    要「作用」在東西上時，用什麼方式也講明了。其餘（開放式的說法）才交給 LLM 理解。"""
    if not it or it["verb"] == "other":
        return False
    if len(verb_hits(normalize(text))) > 1:
        return False
    if it["verb"] == "apply" and not (_first(normalize(text), MODALITY_CUES) or it.get("means")):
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
            "deep": any(x in text for x in INSIDE_WORDS)}


def parse(w, text: str, llm=None) -> tuple[dict | None, list[dict]]:
    """llm：可選，(system, user, schema) -> dict。
    先用詞表解析；詞表能可靠確定的就直接用（不呼叫 LLM）。開放式的說法才問 LLM，過不了白名單就回到詞表的結果／澄清選項。"""
    cands = candidates(w)
    it, opts = parse_rules(w, text, cands)
    if not llm or reliable((text or "").strip()[:200], it):
        return it, opts
    try:
        got = validate_llm_intent(llm(*llm_prompt(text, cands)), cands, (text or "")[:200])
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
