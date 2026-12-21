"""自由行動的世界模擬：意圖 → 世界規則 → 真實結果 → 各人察覺到的版本 → 玩家看得到的片段。

流程（每一步都在世界這邊，LLM 不參與決定）：
1. 目標：意圖裡的 target 是「玩家以為的東西」（例如玩家叫它結石）。這裡把它對回世界裡真實的那個東西。
2. 能力：玩家「實際上」做得到什麼——技能、天賦裁定後的能力、手上的工具；什麼都沒有就是徒手。
   能力有可靠度（可能使不出來）與代價（會傷到自己）。玩家以為自己能做到的程度，世界不採信。
3. 規則：作用方式 × 目標的客觀性質（硬度、會不會共振、脆不脆、蘊藏多少能量、跟宿主的什麼連在一起……）。
   規則只看性質，不看東西叫什麼——同一套規則套在結石上和套在別的東西上，自然會有不同的結果。
4. 後果：寫成一條真實的事實（type="act"），每個在場的人各自得到自己察覺到的版本（views.perceive）。
5. 玩家只看到自己察覺到的東西；玩家的理解（例如「那是結石」）不會被偷偷改正，除非新的證據讓他自己改觀。
"""

from __future__ import annotations

from . import office
from . import intent as intent_mod
from . import mind, sim, tags, townmap, views
from .content.locations import LOCATIONS
from .content.nature import CAUSES

PHYSICAL = {"vibration", "blunt", "cut", "heat", "cold", "qi"}


# ---------------------------------------------------------------- 入口
def do(w, text: str, llm=None):
    p = w.player

    sim.beat(w, "player_say", f"你打算：{tags.note(w, clean(text), verbatim='player')}")
    t = intent_mod.normalize((text or "").strip()[:200])
    # 先看玩家是不是想去別處、或想做一件選單上本來就有的事（幹活、吃飯、睡覺……）：對上了就照那個做，不硬套成察看／動手
    if (dest := wants_to_go(w, t)) is not None:
        w.flags["_do_opts"] = []
        return go_toward(w, dest)
    # 整句話先拆成分、定讀法（intent.analyze）；後面每一步都讀同一份結果，不再各自掃字、比誰先命中
    an = intent_mod.sentence(w, text)
    reads, tv = an["reads"], an["masked"]      # 說得不明確的動手／拿走／給東西已經遮掉（「殺價」不是動手）
    if not reads and an["deeds"]:
        deed = an["deeds"][0]
        if deed["kind"] == "haggle":
            return offer_everyday(w, "buy", t, nid=_deed_person(w, deed["who"], t))
        if deed["kind"] == "pickup":
            w.flags["_do_opts"] = []
            return pick_up(w, deed)
        if deed["kind"] == "help" and not any(x in deed["deed"] for x in HELP_WORK):
            w.flags["_do_opts"] = []
            return help_deed(w, deed, t)
    if not reads and (soc := social(w, (text or "").strip()[:200])) is not None:
        return soc(w)
    if not reads and (bye := leaving(w, t)) is not None:
        return bye(w)
    if not reads and (cat := everyday_kind(tv)) is not None:
        return offer_everyday(w, cat, t)
    if chore := tidy_up(t):
        w.flags["_do_opts"] = []
        return chore(w)
    it, opts = intent_mod.parse(w, text, llm)
    if not it and not _confirming(opts) and (gone := intent_mod.absent_mention(w, text, intent_mod.candidates(w))):
        w.flags["_do_opts"] = []
        sim.beat(w, "system", f"你要找的「{gone}」不在眼前。")
        return
    if not it and not _confirming(opts) and (who := absent_person(w, t)):
        w.flags["_do_opts"] = []

        sim.beat(w, "system", f"{tags.note(w, who, verbatim='player')}不在這裡。")   # 名字是玩家自己說出口的
        return
    if not it and not opts and reads:
        w.flags["_do_opts"] = []      # 說明白了要動手／拿／給，可是「他」已經不在眼前（或分不出是哪一位）：不改找旁邊的人
        sim.beat(w, "system", "你看了看四周，對不上你說的是哪一位。", tag={"outcome": "no_one"})
        return
    if not it and not opts and intent_mod.first_verb(tv) == "treat" and not intent_mod.can_heal(w):
        w.flags["_do_opts"] = []      # 想醫治，可是不懂醫藥、身上也沒藥：老實說，不列做不到的選項
        sim.beat(w, "system", "你不懂醫藥，身上也沒有藥，一時不知道能怎麼治。")
        return
    if not it:
        w.flags["_do_opts"] = opts
        if opts and all(o.get("confirm") for o in opts):
            sim.beat(w, "system", "這一下做了就收不回來。你真的要這麼做嗎？")
        elif opts:
            sim.beat(w, "system", "你想做的是哪一個？")
        else:
            sim.beat(w, "system", "你想了想，一時不知道該從何下手。"
                     "（可以說說想去哪裡、想找誰、想看看什麼，或直接從選項裡挑。）", tag={"outcome": "unread"})
        return
    w.flags["_do_opts"] = []
    resolve(w, it)
    p["last_intent"] = {k: it.get(k) for k in ("verb", "target", "modality", "means", "purpose")}


def _confirming(opts) -> bool:
    """選項是「真的要動手／下手嗎」的確認：句子裡的人名、東西是成分的一部分（工具、對象），不再另外說誰不在。"""
    return bool(opts) and all(o.get("confirm") for o in opts)


def live_options(w) -> list[tuple[int, dict]]:
    """還有效的「你想做的是哪一個？」選項（保留原本的編號）。

    對象必須還在玩家眼前（跟解析自由行動時用的是同一份候選）：人走了、東西不見了，那個選項就不給。
    """
    opts = w.flags.get("_do_opts") or []
    if not opts:
        return []
    cands = intent_mod.candidates(w)
    here = {c["id"] for c in cands["targets"]}
    usable = {c["id"] for c in cands["means"]}
    return [(i, o) for i, o in enumerate(opts) if not o.get("action")
            and (not o.get("target") or o["target"] in here) and (not o.get("means") or o["means"] in usable)]


def choose_option(w, idx: int):
    live = dict(live_options(w))
    w.flags["_do_opts"] = []
    if idx in live:
        it = dict(live[idx])
        it.pop("label", None)
        resolve(w, it)


def clean(s: str) -> str:
    return "".join(ch for ch in (s or "") if ch.isprintable() and ch not in "\r\n\t")[:120]


def _target(w, ref: str | None):
    """意圖的 target → 世界裡真實的對象。('person', nid) / ('thing', tid) / ('self', 'player') / (None, None)。"""
    if not ref:
        return None, None
    if ref == "self":
        return "self", "player"
    if ref == "here":
        return "around", "here"
    kind, _, rid = ref.partition(":")
    if kind == "p" and rid in w.npcs:
        return "person", rid
    if kind == "t" and rid in w.things and w.things[rid]["active"]:
        return "thing", rid
    return None, None


def resolve(w, it: dict):
    p = w.player
    verb = it["verb"]
    kind, ref = _target(w, it.get("target"))
    if verb == "note":
        return note(w, it, ref if kind == "thing" else None)
    if verb in ("talk", "give", "take", "move", "wait"):
        return route_existing(w, it, kind, ref)
    if kind == "self" and verb not in intent_mod.SELF_VERBS:
        sim.beat(w, "action", "你比劃了一下，終究沒有對自己下手。")
        return
    if kind == "around":
        if verb in ("examine", "tap"):
            return sense_around(w, it)
        kind = None
    if kind is None:
        sim.beat(w, "action", "你看了看四周，找不到你說的對象。")
        return
    if kind == "person":
        p["focus_person"] = ref
    if kind == "thing":
        p["focus_thing"] = ref
    if verb in ("examine", "tap"):
        return examine(w, it, kind, ref)
    if verb in ("apply", "treat", "strike"):
        return apply(w, it, kind, ref)
    sim.beat(w, "action", "你試了試，卻不太確定自己到底想做什麼，最後什麼也沒發生。")
    sim.advance(w, 1)


# ---------------------------------------------------------------- 只在腦中：推測
def note(w, it: dict, tid: str | None):
    """玩家的推測只寫進玩家自己的腦中——不會讓世界變成那樣，也不會被系統糾正。"""
    m = mind.mind(w.player)
    m.setdefault("notes", []).append({"day": w.day, "text": it["text"], "about": tid})
    del m["notes"][:-30]
    if tid and mind.belief(w.player, tid):
        mind.belief(w.player, tid)["hypothesis"] = it["text"]
    sim.beat(w, "action", "你在心裡記下了這個想法。")


# ---------------------------------------------------------------- 交給原本就有的系統
def route_existing(w, it, kind, ref):
    from . import dialogue, player as player_mod

    p = w.player
    verb = it["verb"]
    if verb == "talk" and kind == "person":
        if it.get("social"):
            return social_talk(w, ref, it)
        if it.get("show"):
            sim.beat(w, "action", f"你招呼{w.name(ref) if ref in p['met'] else '對方'}過來瞧瞧。")
        if p.get("talking_to") != ref:
            return dialogue.start_talk(w, ref)
        return dialogue.do_talk(w, "chat")
    if verb == "move":
        dest = place_in(intent_mod.normalize(it["text"]))
        if dest:
            return go_toward(w, dest)
        sim.beat(w, "action", "你想了想，不知道該往哪裡去。")
        return
    if verb == "wait":
        sim.beat(w, "action", "你找了個地方歇著，讓時間過去。")
        return sim.advance(w, player_mod.COST["wait"])
    if verb == "take" and it.get("theft") and kind != "person" and p["location"] in ("market", "tavern", "inn", "pharmacy"):
        return player_mod.do_steal(w)     # 只有明說偷、扒、摸走（或拿走別人的錢）才是偷；單說「拿」不算
    if verb == "give" and kind == "person":
        if p.get("talking_to") != ref:
            dialogue.start_talk(w, ref)
            if p.get("talking_to") != ref:
                return
        return offer_gift(w, ref, it)
    sim.beat(w, "action", "你比劃了一下，最後沒有真的動手。")


def offer_gift(w, nid: str, it: dict):
    """給人東西：對上談話裡本來就有的「給錢／給藥」。說的東西身上沒有（請人吃包子，可是身上沒帶），就照實說；
    給多少、給不給得出，全照那個選項原本的規則。"""
    from . import dialogue

    goods = intent_mod.clauses.goods_head(it.get("goods") or "")
    acts = [a for a in dialogue.talk_actions(w, nid) if a["id"].startswith("give:") or a["id"] == "give_med"]
    lead = ""
    if goods and "藥" in goods:
        acts = [a for a in acts if a["id"] == "give_med"] or acts
    elif goods and (it.get("food") or not intent_mod.clauses.goods_at(goods, {"means": [], "targets": []}, money=True)):
        held = [c for c in intent_mod.candidates(w)["means"] if any(x and (x in goods or goods in x) for x in c["words"])]
        if not held:
            lead = f"你身上沒帶{'吃的' if goods in ('飯', '粥', '麵') else goods}。"
    if it.get("amount"):
        fit = [a for a in acts if a["id"] == f"give:{it['amount']}"]
        acts = fit or acts
    w.flags["_do_opts"] = [{"action": a["id"], "label": a["label"]} for a in acts[:4]]
    sim.beat(w, "system", lead + "（要給什麼、給多少，請從談話選項裡挑。）", tag={"outcome": "give"})


# ---------------------------------------------------------------- 察看
def allows_contact(w, nid: str, verb: str) -> bool:
    """要碰到對方的身體，對方得肯：病著、傷著、昏著的人比較肯讓人看；陌生人無故摸過來會被推開。"""
    n = w.npcs[nid]
    if n["status"] == "jailed" and w.player["location"] != "yamen":
        return False
    if n["health"] < 30 or n.get("bedridden"):
        return w.opinion(nid, "player") > -40
    unwell = n["condition"] != "healthy" or n.get("symptom_until", -1) >= w.day
    need = -10 if unwell else 20
    if w.player.get("talking_to") == nid:
        need -= 15
    return w.opinion(nid, "player") >= need


def examine(w, it, kind, ref):
    p = w.player
    events = ("tapped",) if it["verb"] == "tap" else ()
    if kind == "person":
        n = w.npcs[ref]
        touch = it.get("touch", True)
        contact = touch and allows_contact(w, ref, "examine")
        lines = [f"你打量{w.name(ref) if ref in p['met'] else '對方'}。" + outward(w, ref)]
        if touch and not contact:
            lines.append(f"{w.name(ref)}往後一縮，不讓你碰。你只能遠遠看著。" if ref in p["met"] else "對方往後一縮，不讓你碰。")
        found = 0
        for t in mind.things_of(w, ref, held=False):
            noticed = mind.noticeable(w, p, t, contact=contact, events=events)
            if not noticed:
                continue
            found += 1
            lines.append(observe_line(w, t["id"], noticed))
        if contact and not found:
            lines.append("你仔細察看了一遍，沒有發現什麼特別的。")
        elif not touch and not found:
            lines.append("遠遠看去，看不出什麼特別的。")
        record(w, "examine", ref, None, None, effects=[], contact=contact, magnitude=0)
        sim.beat(w, "action", "".join(lines))
    elif kind == "thing":
        t = w.things[ref]
        reach = t["holder"] == "player" or t["host"] in (None, "player") or \
            it.get("touch", True) and allows_contact(w, t["host"], "examine")
        noticed = mind.noticeable(w, p, t, contact=reach, events=events)
        sim.beat(w, "action", observe_line(w, ref, noticed) if noticed else "你看不出什麼名堂。")
    else:
        lines = []
        for t in mind.things_of(w, "player"):
            noticed = mind.noticeable(w, p, t, contact=True, events=events)
            if noticed:
                lines.append(observe_line(w, t["id"], noticed))
        sim.beat(w, "action", "".join(lines) or "你仔細感覺了一下自己的身體，沒覺得哪裡不對。")
    sim.advance(w, 1)


def sense_around(w, it):
    """不指定對象，凝神感應身邊：只用不必碰到對方的感官（看、氣感、靈視……），所以誰也不會察覺你在做什麼。"""
    p = w.player
    lines = []
    for who in ["player"] + [n for n in w.present_npcs(p["location"])]:
        found = []
        for t in mind.things_of(w, who, held=False):
            noticed = mind.noticeable(w, p, t, contact=who == "player")
            if noticed:
                found.append(observe_line(w, t["id"], noticed))
        if found:
            whose = "你自己身上" if who == "player" else \
                f"{w.name(who) if who in p['met'] else '那個' + w.npcs[who]['role']}身上"
            lines.append(f"{whose}——" + "".join(found))
    if lines:
        sim.beat(w, "action", "你靜下心來，留意身邊的動靜。" + "".join(lines))
    elif mind.sense(p, "qi") or mind.sense(p, "spirit"):
        sim.beat(w, "action", "你凝神感應了好一會兒，四周的氣息平平常常，沒有什麼異樣。")
    else:
        sim.beat(w, "action", "你閉上眼睛靜了一會兒，只聽見周圍的人聲和風聲，什麼也沒察覺到。")
    sim.advance(w, 1)


# ---------------------------------------------------------------- 去哪裡
# 玩家對各個地方的說法（地名、短稱、一般人會這麼叫的別稱）。只做精確的詞比對。
PLACE_WORDS = {
    "street": ["長街", "大街", "街上"], "tavern": ["老王酒館", "酒館", "酒鋪", "酒肆"], "market": ["市集", "集市", "市場"],
    "inn": ["孫記客棧", "客棧", "旅店"], "gate": ["鎮口", "城門", "鎮門"], "dojo": ["鐵家武館", "武館"],
    "pharmacy": ["濟世堂", "藥鋪", "醫館", "藥房"], "yamen": ["巡檢所", "衙門", "官府"], "alley": ["窄巷", "巷子", "小巷"],
    "temple": ["土地廟", "廟"], "den": ["後巷賭坊", "賭坊", "賭場"],
    "dock": ["河埠頭", "埠頭", "碼頭", "河邊", "河岸", "河畔", "渡口", "岸邊"], "mansion": ["馮家大宅", "大宅", "馮家", "馮府"],
}
GO_WORDS = ["走到", "前往", "回到", "跑到", "趕到", "去", "往", "到"]
NOT_GO_BEFORE_DAO = "看找聽遇想收拿得受做碰"   # 「看到」「找到」不是要去哪裡


def place_in(t: str) -> str | None:
    """句子裡提到的地方（取最長的那個說法）。"""
    hits = [(len(x), loc) for loc, ws in PLACE_WORDS.items() for x in ws if x in t]
    return max(hits)[1] if hits else None


def wants_to_go(w, t: str) -> str | None:
    """「去河邊洗把臉」「到客棧」：地名前面緊跟著去哪裡的字眼（中間最多隔兩個字，像「回到那家客棧」）。"""
    dest = place_in(t)
    if not dest:
        return None
    for x in PLACE_WORDS[dest]:
        i = t.find(x)
        if i < 0:
            continue
        before = t[max(0, i - 4):i]
        for g in GO_WORDS:
            j = before.rfind(g)
            if j < 0 or len(before) - (j + len(g)) > 2:
                continue
            k = i - len(before) + j      # 這個字眼在原句裡的位置
            if g == "到" and k > 0 and t[k - 1] in NOT_GO_BEFORE_DAO:
                continue
            return dest
    return None


def go_toward(w, dest: str):
    """往一個地方去：一次走一段（跟點地名一樣花一次移動的時間）；不相鄰就先到路上的下一個地方。"""
    from . import player as player_mod

    here = w.player["location"]
    if dest == here:
        sim.beat(w, "system", f"你就在{LOCATIONS[here]['name']}。")
        return
    path = townmap.route(w, here, dest)
    if not path:
        sim.beat(w, "action", "你想了想，不知道該往哪裡去。")
        return
    if len(path) > 1:
        sim.beat(w, "system", f"{LOCATIONS[dest]['name']}還要再過去一段，你先往{LOCATIONS[path[0]]['name']}走。")
    player_mod.do_move(w, path[0])


# ---------------------------------------------------------------- 跟人打聽、把事情告訴人、替人幫手
# 「向繡娘打聽小虎」「把剛剛聽到的事告訴捕頭」「幫陳伯搬東西」：對上談話裡本來就有的選項（打聽某人、告訴對方一件事、
# 問問有沒有活），照那個選項原本的規則做。這裡只負責聽懂「跟誰」「問誰的事」；對象只做精確比對（玩家認得的叫法）。
# 對象一律是眼前的人：被打聽的人不在這裡不要緊，問的是眼前這位。
ASK_ABOUT_WORDS = ["打聽", "探聽", "打探", "問起", "問問", "請教", "問"]
TELL_WORDS = ["告訴", "轉告", "稟報", "通報", "報官", "說給", "講給", "說", "講"]
TELL_WHAT = ["聽到", "聽來", "聽說", "看到", "看見", "見到", "撞見", "那件事", "這件事", "那些事", "消息", "風聲", "的事"]
LEADS = ["向", "跟", "對", "找", "和", "同", "請教", "問問", "問", "告訴", "轉告", "稟報", "幫", "替", "給"]
ABOUT_LEADS = ["打聽", "探聽", "打探", "問起", "關於", "有沒有見過", "見過", "知不知道"]
HELP_WORK = ["搬", "扛", "幹活", "打雜", "做工", "做活", "看攤", "出力", "幫忙", "幫手", "搭把手", "做事", "打下手"]
TELL_KINDS = ("tell",)
ACCUSE_WORDS = ["偷", "賊", "扒", "摸走"]


def _person_words(w, nid: str, here: bool, heard: set) -> list[tuple[list[str], str]]:
    """玩家叫得出這個人的說法，以及認得的程度：seen（眼前、認得出來）/ name（只聽過名字，對不上眼前哪一位）/
    away（認得、不在眼前）。"""
    n = w.npcs[nid]
    met = nid in w.player["met"]
    names = [x for x in [*n.get("aliases", []), n.get("call"), n.get("name")] if x and len(x) >= 2]
    if here:
        out = [((names if met else []) + intent_mod.seen_words(n), "seen")]
        if not met and nid in heard:
            out.append((names, "name"))
        return out
    return [(names, "away")] if met or nid in heard else []


def mentions(w, text: str) -> list[dict]:
    """句子裡提到的人（玩家認得的叫法，取最長的說法，不重疊）。"""
    here = set(w.present_npcs(w.player["location"]))
    if w.player["location"] == "yamen":
        here |= {i for i, n in w.npcs.items() if n["status"] == "jailed"}
    from .content import text as T

    heard = T.heard_names(w)
    hits = []
    for nid in sorted(w.npcs):
        for words, how in _person_words(w, nid, nid in here, heard):
            for x in words:
                i = text.find(x)
                while i >= 0:
                    hits.append({"nid": nid, "at": i, "end": i + len(x), "how": how, "word": x})
                    i = text.find(x, i + 1)
    hits.sort(key=lambda h: (h["at"], -(h["end"] - h["at"])))
    out, upto = [], -1
    for h in hits:
        if h["at"] >= upto:
            out.append(h)
            upto = h["end"]
    return out


def unknown_recipient(w, t: str) -> tuple[str, str] | None:
    """要找、要轉告的對象是一個玩家還不認得（沒見過、沒聽過）的名字：(nid, 玩家說的名字)。
    只看緊跟在「跟、告訴、轉告……」後面的名字，不從句子別處猜。"""
    from .content import text as T

    known = set(w.player["met"]) | T.heard_names(w)
    for nid, n in sorted(w.npcs.items()):
        if nid in known:
            continue
        for x in dict.fromkeys((n.get("name"), n.get("call"))):
            if not x or len(x) < 2:
                continue
            i = t.find(x)
            if i >= 0 and any(t[:i].endswith(lead) for lead in LEADS):
                return nid, x
    return None


def _after(text: str, h: dict, words) -> bool:
    return any(text[:h["at"]].endswith(x) for x in words)


def social(w, text: str):
    """看看這句話是不是「跟某人打聽／告訴某人／替某人幫手」。是的話回傳要做的事（一個函式），不是就回傳 None。"""
    t = text
    ask = any(x in t for x in ASK_ABOUT_WORDS)
    tell = any(x in t for x in TELL_WORDS[:6]) or (any(x in t for x in TELL_WORDS) and any(x in t for x in TELL_WHAT)
                                                    and "說說" not in t)   # 「說說最近的事」是閒聊
    work = any(x in t for x in HELP_WORK) and any(x in t for x in ("幫", "替", "給", "搭"))
    ms = mentions(w, t)
    # 「幫／替＋眼前的人＋做件事」（顧攤、寫信、跑腿……）：替那個人幫手，不必是詞表上的活
    work = work or any(h["how"] == "seen" and _after(t, h, ("幫", "替", "幫忙", "幫著")) for h in ms)
    if not (ask or tell or work):
        return None
    if ask and not tell and not work and any(x in t for x in ("價", "怎麼賣", "多少錢", "便宜", "貴")):
        return None      # 問價錢是講價、買東西，不是打聽消息
    if intent_mod.verb_hits(intent_mod.read(w, t)[1]) & {"strike", "treat", "apply", "give", "take"}:
        return None      # 句子裡有明確的「對人做什麼」：交給意圖解析
    to = next((h for h in ms if _after(t, h, LEADS) and not _after(t, h, ABOUT_LEADS)), None)
    if to is None and (stranger := unknown_recipient(w, t)):
        nid, word = stranger
        if nid not in set(w.present_npcs(w.player["location"])):
            def nobody(w):     # 說了一個名字要找、要轉告，可是玩家還不認得這個人：喊一聲，沒人應
                w.flags["_do_opts"] = []

                sim.beat(w, "system", f"你喊了一聲「{tags.note(w, word, verbatim='player')}」，這裡沒有人應。")
            return nobody
        to = {"nid": nid, "how": "name", "word": word}
    about = next((h for h in ms if h is not to and (to is None or h["nid"] != to["nid"])
                  and (_after(t, h, ABOUT_LEADS) or ask)), None)
    if to is None and about is not None and not ask:
        to, about = about, None
    if to is None:
        to = next((h for h in ms if h is not about and h["how"] == "seen"), None)
    if to is not None and to["how"] == "away":
        def gone(w):      # 對象認得但不在眼前：老實說不在（不說他在哪裡）
            w.flags["_do_opts"] = []

            sim.beat(w, "system", f"{tags.note(w, to['word'], verbatim='player')}不在這裡。")   # 名字是玩家自己說出口的
        return gone
    kind = "work" if work and not ask else "tell" if tell and not ask else "ask"
    if kind == "work" and to is None:
        return None      # 沒說替誰幹活：照「找活幹」對上選單上的活（碼頭扛貨、擺攤……）
    if kind == "ask" and about is None and to is None and not w.player.get("talking_to") and \
            not any(x in t for x in ("打聽", "探聽", "打探")):
        return None      # 光說「問」又沒有對象：可能是別的意思（問診、問路），交給意圖解析
    about_id = about["nid"] if about else None
    if about_id == "player":
        about_id = None

    def run(w):
        p = w.player
        w.flags["_do_opts"] = []
        it = {"verb": "talk", "social": kind, "about": about_id, "text": t, "modality": None, "means": None,
              "purpose": None, "hypothesis": None}
        if to is not None and to["how"] == "seen":
            return resolve(w, {**it, "target": f"p:{to['nid']}"})
        # 沒說跟誰，或說了一個還對不上臉的名字：問的是眼前的人——正在說話的、剛關注的、或這裡唯一的那一位
        here = [c for c in intent_mod.candidates(w)["targets"] if c["kind"] == "person"]
        if to is None:
            focus = p.get("talking_to") or p.get("focus_person")
            pick = next((c for c in here if c["id"] == f"p:{focus}"), None) or (here[0] if len(here) == 1 else None)
            if pick:
                return resolve(w, {**it, "target": pick["id"]})
        if not here:
            sim.beat(w, "system", "這裡沒有人可以說話。")
            return
        # 名字是玩家自己說出口的（照錄）
        lead = f"你還認不出哪一位是{tags.note(w, to['word'], verbatim='player')}。" if to is not None else ""
        verb = {"ask": "打聽", "tell": "說這件事", "work": "幫手"}[kind]
        tail = f"{_about_label(w, about_id)}的事" if kind == "ask" and about_id else ""
        w.flags["_do_opts"] = [{**it, "target": c["id"],
                                "label": f"{'向' if kind == 'ask' else '跟' if kind == 'tell' else '替'}{c['label']}"
                                         f"{verb if kind != 'ask' else '打聽' + tail}"} for c in here[:4]]
        sim.beat(w, "system", lead + "你想找哪一位？")
    return run


def _about_label(w, ref):
    from .content import text as T

    return T.known_label(w, ref) if ref else ""


def social_talk(w, nid: str, it: dict):
    """對上談話裡本來就有的選項：先開口（還沒在跟對方說話的話），再照那個選項做；能不能做全照原本的規則。"""
    from . import dialogue, vocation

    p = w.player
    if p.get("talking_to") != nid:
        dialogue.start_talk(w, nid)
        if p.get("talking_to") != nid:
            return
    name = w.name(nid)
    kind = it["social"]
    acts = dialogue.talk_actions(w, nid)
    if kind == "ask":
        ref = it.get("about")
        if ref and ref != nid:
            return dialogue.do_talk(w, f"ask_about:{ref}")
        return dialogue.do_talk(w, "ask_news")
    if kind == "work":
        if any(a["id"] == "work" for a in acts):
            return dialogue.do_talk(w, "work")
        if not vocation.can_work(w):
            why = "今天的力氣已經用完了，明天再說。"
        elif nid != w.properties["tavern"]["owner"] and nid not in ("chenbo", "sun"):
            why = f"{name}那兒沒有要人搭手的活。"
        elif w.period not in (1, 2, 3):
            why = f"這個時辰{name}那兒沒什麼活要人幫。"
        else:
            why = f"你跟{name}還不算熟，人家不好意思使喚你。"
        sim.beat(w, "system", why)
        return
    # 告訴對方一件事：列出能跟這個人說的事讓玩家挑（說的是玩家自己記得的版本）
    groups = ("tell", "accuse") if nid == office.captain(w) and any(x in it["text"] for x in ACCUSE_WORDS) else ("tell",)
    opts = [a for a in acts if a["group"] in groups and a.get("hint") != "info"]
    ref = it.get("about")
    if ref:
        from .content import text as T

        label = T.known_label(w, ref)
        opts = [a for a in opts if label in a["label"]] or opts
    if not opts:
        sim.beat(w, "system", f"你想了想，一時沒有什麼新消息可以跟{name}說。")
        return
    w.flags["_do_opts"] = [{"action": a["id"], "label": a["label"]} for a in opts[:4]]
    sim.beat(w, "system", "你想說的是哪一件？")


# ---------------------------------------------------------------- 選單上本來就有的事
# 玩家用自己的話說要幹活、吃飯、睡覺……：找出眼下選單裡對得上的那幾個動作給玩家挑。
# 能不能做、做了會怎樣，全照那個動作原本的規則；這裡只負責「聽懂」。
EVERYDAY = [
    ("gather", ["採藥", "採草藥", "採些藥", "挖藥", "上山採", "採藥草", "摘藥"],
     ("gather", "gather_no_tool", "gather_late"), "要上山採藥，得先到鎮口出鎮。"),
    ("work", ["搬", "扛", "幹活", "做工", "做活", "找活", "找事做", "幫工", "出力", "賺錢", "掙錢", "幫忙", "擺攤", "賣藝",
              "看車"],
     ("work_dock", "stall:", "convoy", "gruel", "tired", "stall_closed", "stall_empty:"),
     "這裡一時沒有要人出力的活。"),
    ("eat", ["吃飯", "吃點", "吃東西", "吃碗", "吃個", "填肚子", "填飽", "吃一頓", "討口飯", "領粥", "喝粥"],
     ("eat", "eat_credit:", "alms_gruel"), "這裡一時找不到吃的。"),
    ("drink", ["喝酒", "喝一壺", "喝兩杯", "喝一杯", "買酒", "來壺酒"], ("drink",), "這裡沒有酒賣。"),
    ("sleep", ["睡覺", "睡一覺", "睡一晚", "過夜", "歇一晚", "住店", "住一晚", "要間房", "開間房", "找地方睡", "睡"],
     ("sleep_lodged", "rest_inn", "sleep_temple", "sleep_rough", "no_room"), "天還亮著，還不是睡覺的時候。"),
    ("gamble", ["賭", "下注", "押注", "押一把"], ("gamble:",), "這裡沒有賭局。"),
    # 講價、問價錢、想買點什麼：對上眼下能買的東西（吃的、酒）；沒有就老實說
    ("buy", ["價", "便宜", "貴", "買", "划算", "多少錢", "怎麼賣"], ("eat", "eat_credit:", "drink"), "眼下沒有你要買的東西，價錢也就無從講起。"),
    ("notices", ["告示"], ("notices",), "這裡沒有告示可看。"),
    ("look", ["四處看看", "到處看看", "看看四周", "環顧", "四下看看", "四周看看", "看看周圍", "四處逛逛", "到處走走"],
     ("look",), ""),
]
EVERYDAY_ORDER = [k for k, *_ in EVERYDAY]


def everyday_kind(t: str) -> str | None:
    rest = intent_mod.verb_hits(t) - {"examine", "move", "wait"}
    if rest == {"talk"} and any(x in t for x in next(e[1] for e in EVERYDAY if e[0] == "buy")):
        return "buy"   # 問價錢、跟人講價：說話本身就是在買東西
    if rest:
        return None    # 句子裡有明確的「對人做什麼」（醫治、動手、給東西……）：交給意圖解析
    for kind, words, _, _ in EVERYDAY:
        if any(x in t for x in words):
            return kind
    return None


# 跟眼前點了名的人講價、問價錢：對上那個人談話裡本來就有的買賣（買藥、買藥鋤藥簍）
BUY_TALK = ("buy_med", "buy_tools")


def named_here(w, t: str) -> str | None:
    """句子裡點了名、就在眼前、玩家認得出來的那一位（只有一位時）。"""
    seen = {h["nid"] for h in mentions(w, t) if h["how"] == "seen"}
    return seen.pop() if len(seen) == 1 else None


def buy_from(w, nid: str) -> bool:
    from . import dialogue

    p = w.player
    acts = [a for a in dialogue.talk_actions(w, nid) if a["id"] in BUY_TALK]
    if not acts:
        return False
    if p.get("talking_to") != nid:
        dialogue.start_talk(w, nid)
        if p.get("talking_to") != nid:
            return True
    w.flags["_do_opts"] = [{"action": a["id"], "label": a["label"]} for a in acts]
    sim.beat(w, "system", "你想做的是哪一個？")
    return True


def offer_everyday(w, kind: str, t: str = "", nid: str | None = None):
    from . import player as player_mod

    if kind == "buy" and (nid := nid or named_here(w, t)) and buy_from(w, nid):
        return
    _, _, prefixes, none_here = next(e for e in EVERYDAY if e[0] == kind)
    acts = [a for a in player_mod.available_actions(w, promote=False)
            if any(a["id"] == x or (x.endswith(":") and a["id"].startswith(x)) for x in prefixes)]
    real = [a for a in acts if a.get("hint") != "info"]
    if real:
        w.flags["_do_opts"] = [{"action": a["id"], "label": a["label"]} for a in real[:4]]
        sim.beat(w, "system", "你想做的是哪一個？")
        return
    w.flags["_do_opts"] = []
    if kind == "sleep" and w.period in player_mod.NIGHT_PERIODS:
        none_here = "這裡找不到睡的地方。"
    sim.beat(w, "system", acts[0]["label"] + "。" if acts else none_here or "這裡沒有什麼可做的。",
             tag={"outcome": "none_here", "what": kind})


# ---------------------------------------------------------------- 成分讀出來的幾件事：講價的對象、撿東西、替人做事
def _deed_person(w, who: str | None, t: str) -> str | None:
    """講價、替人做事說到的那一位（候選 id 或代名詞）→ 眼前那個人的 nid。代名詞只指正在說話、剛關注的人。"""
    if not who:
        return None
    if who == "pronoun":
        p = w.player
        focus = p.get("talking_to") or p.get("focus_person")
        here = set(w.present_npcs(p["location"]))
        return focus if focus in here else None
    return who[2:] if who.startswith("p:") else None


def pick_up(w, deed: dict):
    """撿起某處的東西：眼前真的有一件對得上的東西（沒有人拿著、不在誰身上），才撿得到；沒有就照實說。
    錢貨不會憑空出現在地上——世界裡沒有，就是沒有。"""
    goods = intent_mod.clauses.goods_head(deed.get("goods") or "東西")
    cands = intent_mod.candidates(w)
    loose = [c for c in cands["targets"] if c["kind"] == "thing" and not c.get("host")
             and any(x and (x in goods or goods in x) for x in c["words"])]
    if loose:
        return resolve(w, {"verb": "take", "target": loose[0]["id"], "theft": False, "text": goods, "modality": None,
                           "means": None, "purpose": None, "hypothesis": None})
    sim.beat(w, "action", f"你低頭找了找，這裡並沒有{goods}可撿。", tag={"outcome": "none_to_take"})


def help_deed(w, deed: dict, t: str):
    """替／幫某人做一件選單上沒有的事（寫信、跑腿……）：先跟對方說上話，再照實說這件事眼下沒有對應的做法。
    「幫忙搬東西」這類活照原本的幫手規則（social）。"""
    from . import dialogue

    nid = _deed_person(w, deed["who"], t)
    if not nid:
        sim.beat(w, "system", "你看了看四周，對不上你說的是哪一位。", tag={"outcome": "no_one"})
        return
    if w.player.get("talking_to") != nid:
        dialogue.start_talk(w, nid)
        if w.player.get("talking_to") != nid:
            return
    name = w.name(nid) if nid in w.player["met"] else "對方"
    sim.beat(w, "system", f"（替{name}{deed['deed']}，眼下沒有對應的做法；可以從談話選項裡挑。）")


# ---------------------------------------------------------------- 走開（拿對方沒轍、不想再說）
# 沒說要去哪裡的「走開」：在說話就結束談話；沒在說話就只是退開幾步，不挪到別的地方去。
LEAVE_WORDS = ["走開", "離開", "走人", "轉身走", "掉頭走", "告辭", "先走了", "走了", "離去", "退開", "躲開"]


def leaving(w, t: str):
    last = [c for c in t.replace("，", "|").replace("。", "|").replace(",", "|").replace("！", "|").split("|") if c.strip()]
    if not last or not any(x in last[-1] for x in LEAVE_WORDS):
        return None
    if mentions(w, last[-1]) and not any(last[-1].startswith(x) for x in ("就", "只好", "便", "於是", "乾脆", "還是")):
        return None      # 「陳伯走了」：說的是別人走了

    def run(w):
        from . import dialogue

        w.flags["_do_opts"] = []
        if w.player.get("talking_to"):
            return dialogue.do_talk(w, "end_talk")
        sim.beat(w, "action", "你退開幾步，不再多說什麼。")
    return run


# ---------------------------------------------------------------- 打理自己（只花一點時間，不改變任何人）
TIDY_WORDS = ["洗臉", "洗把臉", "洗手", "洗把手", "洗個手", "梳頭", "整理衣", "理一理衣", "拍拍身上", "擦把汗", "擦擦汗"]
WATER_PLACES = {"dock": "你蹲在埠頭的石階上，掬起河水洗了一把，涼意一下子讓人清醒了些。",
                "inn": "你跟店裡討了一盆水，草草洗了一把。", "tavern": "你跟店裡討了一瓢水，草草洗了一把。",
                "temple": "你在廟後的水缸舀了點水，洗了一把。"}


def tidy_up(t: str):
    if not any(x in t for x in TIDY_WORDS):
        return None

    def run(w):
        loc = w.player["location"]
        if any(x in t for x in ("洗", "擦")):
            sim.beat(w, "action", WATER_PLACES.get(loc, "這附近找不到水，你只拍了拍身上的灰，理了理衣裳。"))
        else:
            sim.beat(w, "action", "你理了理頭髮和衣裳，看起來精神了些。")
        sim.advance(w, 1)
    return run


def absent_person(w, t: str) -> str | None:
    """玩家叫得出名字、卻不在眼前的人（「跟老何打聽」而老何不在）。只看玩家認得的人，不洩漏誰在哪裡。"""
    from .content import text as T

    here = set(w.present_npcs(w.player["location"]))
    known = set(w.player["met"]) | T.heard_names(w)
    for nid in sorted(known - here):
        n = w.npcs.get(nid)
        for x in [*n.get("aliases", []), n.get("call"), n.get("name")] if n else []:
            if x and len(x) >= 2 and x in t:
                return x
    return None


def outward(w, nid: str) -> str:
    from .content import text as T

    n = w.npcs[nid]
    bits = [T.demeanor(w, n)]
    for t in mind.things_of(w, nid, held=False):
        c = CAUSES.get(t.get("cause") or "")
        if c and (n["condition"] == "ill" or n.get("symptom_until", -1) >= w.day):
            bits.append(c["label"])
    return "，".join(b for b in bits if b) + "。"


def observe_line(w, tid: str, noticed: dict) -> str:
    p = w.player
    before = (mind.belief(p, tid) or {}).get("label")
    b = mind.believe_thing(w, "player", tid, noticed, "self")
    desc = mind.describe(b["noticed"], mind.mind(p)["domains"])
    t = w.things[tid]
    if t.get("label_self") and t.get("holder") == "player":
        p["focus_thing"] = tid
        return f"你把它拿在手裡端詳：{desc}。這是你自己帶來的東西（照你的說法：「{t['label_self']}」）。"
    if b["concept"]:
        line = f"你察覺到{desc}。依你的見識，這像是{b['label']}。"
    else:
        line = f"你察覺到{desc}。你說不上來這是什麼。"
    if before and before != b["label"]:
        line += f"——跟你原本以為的「{before}」不太一樣。"
    p["focus_thing"] = tid
    return line


# ---------------------------------------------------------------- 作用（下手、醫治、動手）
def capability(w, it: dict) -> dict:
    """玩家這一次「實際上」用得出來的能力。玩家以為的不算——只看世界裁定過的能力、技能與手上的東西。"""
    p = w.player
    mod = it.get("modality") or ("care" if it["verb"] == "treat" else "blunt")
    abilities = p.get("abilities", [])
    tools = {m: (t, mag) for t in mind.things_of(w, "player", held=True) for m, mag in t["tool"].items()}
    chosen = None
    means = it.get("means") or ""
    if means.startswith("a:"):
        chosen = next((a for a in abilities if a["id"] == means[2:]), None)
    if means.startswith("i:") and means[2:] in w.things:
        t = w.things[means[2:]]
        if t["tool"]:
            m, mag = next(iter(t["tool"].items()))
            skill = next((a for a in abilities if a["modality"] == m), None)
            return {"modality": m, "magnitude": mag + (1 if skill else 0), "precision": skill["precision"] if skill else 3,
                    "reliability": 95, "cost": 0, "label": "手上的東西", "tool": t["id"]}
    if not chosen:
        usable = [a for a in abilities if a["modality"] == mod and (not a.get("needs_tool") or a["needs_tool"] in tools)]
        chosen = max(usable, key=lambda a: (a["magnitude"] * 2 + a["precision"]), default=None)
    if chosen:
        return {**chosen, "modality": chosen["modality"]}
    from .player import prowess

    return {"modality": mod, "magnitude": 1 + (prowess(w) / 4 if mod == "blunt" else 0), "precision": 2,
            "reliability": 95, "cost": 0, "label": "徒手", "improvised": True}


def apply(w, it, kind, ref):
    p = w.player
    cap = capability(w, it)
    mod = cap["modality"]
    host = ref if kind == "person" else (w.things[ref]["host"] if kind == "thing" else None)
    if host == "player":
        host = None
    contact = True
    if host:
        contact = allows_contact(w, host, it["verb"]) or it["verb"] == "strike"
        if not contact and it["purpose"] != "harm":
            sim.beat(w, "action", f"{w.name(host) if host in p['met'] else '對方'}一把推開你：「你要做什麼？」")
            record(w, it["verb"], host, None, mod, effects=["refused"], contact=False, magnitude=0)
            return sim.advance(w, 1)
    if kind == "person" and it["verb"] == "strike" and mod == "blunt":
        return strike(w, host, cap)
    if cap.get("cost"):
        w.hurt("player", cap["cost"])
    if not w.roll(cap.get("reliability", 90), "skill", hi=95):
        sim.beat(w, "action", "你凝神想照著自己記得的方式做，卻怎麼也使不出來。")
        record(w, it["verb"], host, ref if kind == "thing" else None, None, effects=["nothing"], contact=contact,
               magnitude=0)     # 什麼也沒使出來：旁人感覺不到任何作用
        return sim.advance(w, 1)
    if kind == "thing":
        out = hit_thing(w, w.things[ref], mod, cap["magnitude"], cap["precision"], contact)
    else:
        out = act_on_body(w, host or "player", mod, cap["magnitude"], cap["precision"], it["verb"])
    fid = record(w, it["verb"], host, ref if kind == "thing" else None, mod, effects=out["effects"], contact=contact,
                 magnitude=cap["magnitude"], truth_data=out)
    sim.beat(w, "action", player_sees(w, fid, it, cap, ref if kind == "thing" else None, out), fid)
    if host:
        sim.check_death(w, host, fid, "身子受了說不清的重創", attacker="player")
    sim.advance(w, 1)


def hit_thing(w, t: dict, mod: str, mag: float, prec: float, contact: bool) -> dict:
    """作用在一個東西上。只看客觀性質：硬度、會不會共振、脆不脆、蘊藏的能量與爆發性、跟宿主連著什麼。"""
    tr = t["traits"]
    hard = tr.get("hardness", 3)
    eff = mag
    if mod == "vibration":
        eff *= (1 + prec / 5) if tr.get("resonant") else 0.4
    elif mod in ("blunt", "qi"):
        eff *= 0.5 if t["internal"] else 1.0
        if mod == "qi" and tr.get("energy"):
            eff *= 1.4
    elif mod == "cut":
        eff *= 0.5 if t["internal"] else 1.2
    elif mod in ("heat", "cold"):
        eff *= 0.7
    elif mod == "chemical":
        eff *= 1.3 if tr.get("form") == "lesion" else 0.2
    else:      # care、craft 不是拿來破壞東西的
        eff *= 0.1
    dmg = eff * 12 - hard * 6 + w.rng.uniform(-8, 8)
    if dmg > 0 and t["brittle"]:
        dmg *= 1.6
    dmg = max(0.0, min(100.0, dmg))
    out = {"damage": round(dmg), "effects": [], "host_hurt": 0, "actor_hurt": 0, "events": ["vibrated"] if mod == "vibration" else []}
    host = t["host"]
    if dmg <= 0:
        out["effects"].append("nothing")
    else:
        t["integrity"] = max(0, t["integrity"] - round(dmg))
        out["effects"].append("thing_shattered" if t["integrity"] <= 0 else "thing_cracked")
    if host and t["internal"] and mod in PHYSICAL:
        # 隔著身體下手，力道多少會傷到宿主；手法越精準，傷得越少
        coll = round(mag * max(0, 10 - prec) * (0.4 if mod == "vibration" else 0.9))
        out["host_hurt"] += coll
    if dmg > 0 and tr.get("energy") and t["volatile"]:
        # 蘊藏能量的東西受損，能量會往外洩
        release = tr["energy"] * t["volatile"] * dmg / 100 * 1.2
        out["host_hurt"] += round(release * 1.5)
        out["actor_hurt"] += round(release * 0.5) if contact else 0
        out["effects"].append("heat_wave")
        out["events"].append("released")
    if dmg > 0 and t["vital"] == "power":
        out["effects"].append("power_loss")
    if dmg > 0 and t["vital"] == "life":
        out["host_hurt"] += round(dmg * 0.4)
    if t["integrity"] <= 0:
        t["active"] = False
        if t.get("cause") and host:
            out["effects"].append("relief")
            n = w.npcs.get(host)
            if n:
                n["symptom_until"] = -1
                if t["cause"] in ("fever",):
                    n["ill_days"] = 0
    if host:
        if out["host_hurt"]:
            w.hurt(host, out["host_hurt"])
            out["effects"].append("pain")
            if host in w.npcs and w.npcs[host]["condition"] == "healthy":
                w.npcs[host]["condition"] = "injured"
            if w.ent(host)["health"] < 25:
                out["effects"].append("collapse")
    if out["actor_hurt"]:
        w.hurt("player", out["actor_hurt"])
    return out


def act_on_body(w, who: str, mod: str, mag: float, prec: float, verb: str) -> dict:
    """直接作用在人身上（沒有指定體內哪個東西）。醫治會幫上忙；其他方式會傷人。"""
    e = w.ent(who)
    out = {"effects": [], "host_hurt": 0, "actor_hurt": 0, "events": ["vibrated"] if mod == "vibration" else []}
    if mod in ("care", "chemical") and verb == "treat":
        sick = who != "player" and (e["condition"] != "healthy" or e["health"] < 90)
        if not sick:
            out["effects"].append("nothing")
            return out
        heal = round(mag * (1 + prec / 5) * 2)
        w.heal(who, heal)
        if who in w.npcs:
            w.npcs[who]["doctored"] = True
            if mod == "chemical":
                w.npcs[who]["medicine_days"] += 1
            for t in mind.things_of(w, who, held=False):
                if t.get("cause") == "fever" and mod == "chemical":
                    t["integrity"] = max(0, t["integrity"] - round(mag * 15))
                    if t["integrity"] <= 0:
                        t["active"] = False
                        w.npcs[who]["ill_days"] = 0
        out["effects"].append("relief")
        return out
    hurt = round(mag * (2 if mod in PHYSICAL else 0.5) + w.rng.uniform(0, 4))
    if hurt:
        w.hurt(who, hurt)
        out["host_hurt"] = hurt
        out["effects"].append("pain")
        if e["health"] < 25:
            out["effects"].append("collapse")
    else:
        out["effects"].append("nothing")
    return out


def strike(w, nid: str, cap: dict):
    """揍人交給原本的打架規則（有目擊、會報官、會記恨）；天賦給的蠻力另外算，而且有代價。"""
    from . import behaviors

    fid, winner = behaviors.resolve_fight(w, "player", nid, w.player["location"], "")
    extra = 0
    if not cap.get("improvised") and cap.get("magnitude", 0) > 5:
        if cap.get("cost"):
            w.hurt("player", cap["cost"])
        if w.roll(cap.get("reliability", 90), "skill", hi=95):
            extra = round((cap["magnitude"] - 5) * 6)
            w.hurt(nid, extra)
    who = w.name(nid) if nid in w.player["met"] else "對方"
    if winner == "player":
        sim.beat(w, "action", f"你一拳揮了出去，{who}被打得踉蹌倒退。" + ("這一拳的力道連你自己都吃了一驚。" if extra else ""), fid)
    else:
        sim.beat(w, "action", f"你衝上去動手，卻被{who}擋了下來，反挨了幾下。", fid)
    sim.check_death(w, nid, fid, "被人打成重傷", attacker="player")
    sim.advance(w, 1)


# ---------------------------------------------------------------- 記錄真實＋分發各人的版本
def record(w, verb, host, tid, mod, effects, contact, magnitude, truth_data=None) -> str:
    p = w.player
    loc = p["location"]
    harmful = any(e in ("pain", "collapse", "power_loss", "thing_cracked", "thing_shattered", "bleed") for e in effects) \
        and host is not None
    watchers = [x for x in sim.witnesses_at(w, loc, exclude=("player", host), notice_pct=60 if verb != "examine" else 30)
                if x != "player"]
    fid = w.add_fact("act", {"actor": "player", **({"target": host} if host else {})}, place=loc,
                     data={"verb": verb, "modality": mod, "thing": tid, "effects": list(effects),
                           "truth": truth_data or {}},
                     secrecy="public" if watchers else "private", importance=4 if harmful else 1)
    ev = {"actor": "player", "host": host, "thing": tid, "verb": verb, "modality": mod, "effects": list(effects),
          "contact": contact, "magnitude": magnitude}
    for who in ["player"] + ([host] if host else []) + watchers:
        if who != "player" and (who not in w.npcs or w.npcs[who]["status"] == "dead"):
            continue
        w.learn(who, fid, "self" if who in ("player", host) else "witness", view=views.perceive(w, who, ev))
    if verb != "examine":
        p["deeds"].append(fid)
    return fid


def player_sees(w, fid, it, cap, tid, out) -> str:
    """玩家這一回合看到的：只來自玩家自己的版本與感官，不會把真相塞進玩家的腦中。"""
    p = w.player
    v = p["knows"][fid]["view"]
    host = v.get("host")
    hname = (w.name(host) if host in p["met"] else "對方") if host else "你自己"
    how = "徒手" if cap.get("improvised") else (cap.get("phrase") or f"憑著{cap.get('label') or '自己'}的本事")
    lines = []
    b = mind.belief(p, tid) if tid else None
    before = b["label"] if b else None
    if tid:
        lines.append(f"你{how}，對準{hname}{'體內' if w.things[tid]['internal'] else ''}的{before or '那東西'}。")
    else:
        lines.append(f"你{how}，{'替' + hname + '施治' if it['verb'] == 'treat' else '對' + hname + '下手'}。")
    eff = set(v["effects"])
    if "nothing" in eff:
        lines.append("可是什麼也沒發生。")
    if "thing_cracked" in eff:
        lines.append("你感覺到那東西在你手下微微一顫，裂開了。")
    if "thing_shattered" in eff:
        lines.append("那東西在你手下碎開了。")
    if "heat_wave" in eff:
        lines.append("一股說不出的熱浪猛地從裡面衝了出來，你被震得手掌發麻。")
    if "pain" in eff:
        lines.append(f"{hname}痛得臉都白了。")
    if "collapse" in eff:
        lines.append(f"{hname}整個人軟倒下去。")
    if "relief" in eff:
        lines.append(f"{hname}長長吐了口氣，臉色好看了些。")
    if tid and b:
        # 這次作用帶來的新證據（例如被震動時才聽得出的共鳴、炸開的熱浪），讓玩家重新理解那個東西
        t = w.things[tid]
        noticed = mind.noticeable(w, p, t, contact=True, events=out.get("events", ()))
        if "released" in out.get("events", ()):
            noticed["energy"] = t["traits"].get("energy", 0)
        nb = mind.believe_thing(w, "player", tid, noticed, "self")
        if nb["label"] != before:
            lines.append(f"你愣住了：這東西，恐怕不是你以為的{before}。")
    return "".join(lines)
