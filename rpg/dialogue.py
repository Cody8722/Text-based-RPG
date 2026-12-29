"""對話：玩家跟 NPC 說話時，NPC 願意講什麼、怎麼回應。

規則決定「說不說、說哪一條、好感怎麼變、錢怎麼動」；文字用 NPC 自己的口吻模板組出來。
有 LLM 時，說書人只把這些已確定的台詞潤飾得更像那個人在說話。
自由輸入的一句話，只會被對應到既有的幾種意圖（白名單），不會產生新的效果。
"""

from __future__ import annotations

from . import office
from . import accuse, behaviors, bonds, confess, informant, market, mind, promises, prying, rapport, sim, speech
from .world import COST
from .content import text as T
from .content.npcs import CHATTER, NPCS, TALK

TALK_KINDS = {"chat", "ask_news", "ask_about", "ask_self", "tell", "give", "lend", "collect", "give_med",
              "work", "buy_med", "treat", "train", "borrow", "ask_loan", "ease", "repay_own", "pay_for", "bribe_release", "bail",
              "accuse", "accused", "promise", "fortune", "alms", "end_talk", "doctor_self", "buy_tools", "sell_herbs", "buy_iron",
              "who_knows", "seen", "seen_paid", "entrust", "entrust_news"}

FREE_KINDS = {"accused"}     # 提醒按鈕（「你已經跟捕頭說過了」）：對方回一句就完，不花時間（player.TALK_TICKS 標 0）

GENERIC_VOICE = {
    "warm": ["「是你啊，坐。」", "「你來得正好。」"],
    "neutral": ["「有事嗎？」", "「嗯？」"],
    "cold": ["「……我跟你沒什麼好說的。」"],
    "deflect": ["「這我可不清楚。」", "「別問我。」"],
    "trouble": ["「……既然你問了。」"],
    "thanks": ["「多謝你。」"],
}


EXTRA_COLD = ["「我跟你沒什麼好說的。」", "「你走吧。」", "「……」連看都沒看你一眼。", "「別在這兒礙眼。」"]
EXTRA_DEFLECT = ["「這人我不熟。」", "「不清楚，你問別人吧。」", "「你問錯人了。」", "「沒聽說什麼。」", "「這種事，少打聽為妙。」"]


def voice(w, nid, key):
    vk = w.npcs[nid].get("voice_key", nid)
    lines = list(NPCS.get(vk, {}).get("voice", GENERIC_VOICE).get(key) or GENERIC_VOICE[key])
    if key == "deflect":
        lines += EXTRA_DEFLECT
    elif key == "cold":
        lines += EXTRA_COLD
    return speech.pick(w, nid, lines)


def rebuff(w, nid):
    """對你沒好感的人，問什麼都碰釘子；碰到第三次，對方就不理你了。"""
    c = w.player.get("convo") or {}
    c["rebuffs"] = c.get("rebuffs", 0) + 1
    rapport.brushed_off(w, nid, "rebuff")
    if c["rebuffs"] >= 3:
        wear_out(w, nid)
    else:
        say(w, nid, f"{w.name(nid)}：{voice(w, nid, 'cold')}")


# 同一天第二次以後碰面：不再用初見的招呼
AGAIN = {
    "warm": ["「又來啦？」", "「還有事？說吧。」", "「怎麼，又想起什麼了？」"],
    "neutral": ["「又是你。」", "「還有什麼事？」", "「嗯？剛才不是才見過。」"],
    "cold": ["「怎麼又是你。」", "「沒完沒了是吧？」"],
}
# 同一場談話裡問了又問
REPEAT_ASK = ["「剛不是說過了？」", "「同樣的話，你要我說幾遍？」", "「你今天怎麼老問這個。」", "「就那樣，沒別的了。」"]
# 入夜以後還在自己店裡、家裡的人（player.closed_up）：門關了、正要歇下。還是肯隔著門說兩句，
# 但話不會多——說完幾句就送客（不扣好感：是天晚了，不是你惹人煩）。深夜睡著的人另有處理（player.asleep）。
LATE_TURNS = 2
LATE_GREET = ["天晚了，正要歇下。有什麼事，長話短說吧。", "這麼晚了……門都關了。說吧，什麼事？",
              "嗯？這時候來，是有急事？我這兒正要熄燈了。"]
LATE_CLOSE = ["{n}掩著嘴打了個呵欠：「天晚了，明兒再說吧。」說著就要關門。",
              "{n}看了看快燒完的燈芯：「不早了，我得歇了。」把你送到門口。",
              "{n}搖搖頭：「今天就到這兒吧，明兒早點來。」"]

WEARY = ["{n}擺擺手，不想再說了。", "{n}打了個哈欠：「改天再聊吧。」說完就忙自己的去了。",
         "{n}看了看天色：「好了，我還有事。」", "{n}的眼神已經飄到別處去了，顯然不想再聊。"]
# 臥床的人沒有「還有事」「忙自己的去」：是累了、喘不過氣
WEARY_BED = ["{n}閉上眼，輕輕擺了擺手：「我累了，你先回吧。」", "{n}喘了口氣，聲音低了下去：「改天再聊吧。」",
             "{n}靠回枕頭上，半天沒再開口。"]


def tier(w, nid):
    op = w.opinion(nid, "player")
    return "warm" if op >= 40 else "cold" if op <= -25 else "neutral"


def say(w, nid, text, facts=None):
    # 同一個人接著說的兩段話（招呼＋正事、報價＋囑咐）併成一段引號，不寫成「……」「……」黏在一起
    # facts：這段話講的是哪幾件事（輸出標籤，檢查讀它；不影響世界）
    sim.beat(w, "speech", text.replace("」「", ""), None, tag={"facts": list(facts)} if facts else None)
    w.feed[-1]["speaker"] = nid


def act(aid, label, group, hint=None):
    from .player import act_ as _act

    return _act(aid, label, group, hint)


# ---------------- 對話中可選的事 ----------------
def known_jailed(w) -> list[str]:
    """玩家知道被關著的人：在巡檢所親眼看到，或聽說過他被抓（且還沒聽說被放）。"""
    out = []
    for jid, j in w.npcs.items():
        if j["status"] != "jailed":
            continue
        if w.player["location"] == "yamen":
            out.append(jid)
            continue
        arrests = [w.facts[f]["day"] for f in w.player["knows"] if f in w.facts and w.facts[f]["type"] == "arrest"
                   and w.facts[f]["roles"].get("suspect") == jid]
        if arrests:
            out.append(jid)
    return out


ASK_LIMIT = 6        # 一次最多列幾個可以打聽的人
TELL_LIMIT = 5       # 一次最多列幾件可以說出去的事
ASK_RECENT_DAYS = 3  # 沒見過的人，要是最近幾天才聽說的，才會想到要打聽


def people_of_interest(w, exclude: str) -> list[str]:
    """玩家此刻會想打聽的人：最近聽說的事裡的人在前，見過面的人在後；很久以前在別人嘴裡聽過一次的陌生人不列。"""
    p = w.player
    seen = []
    for fid in reversed(list(p["knows"])):
        f = w.facts.get(fid)
        if not f or p["knows"][fid].get("day", w.day) < w.day - ASK_RECENT_DAYS:
            continue
        v = p["knows"][fid].get("view")      # 玩家的版本：不知道是誰做的，就不會想打聽那個人（view.story_people）
        refs = (v.get("actor"), v.get("host")) if v is not None else f["roles"].values()
        for ref in refs:
            if ref in w.npcs and ref != exclude and ref not in seen:
                seen.append(ref)
    for m in reversed(p["met"]):
        if m != exclude and m not in seen and m in w.npcs:
            seen.append(m)
    return seen[:ASK_LIMIT]


def lived_through(w, nid, f) -> bool:
    """照玩家知道的版本，nid 是不是這件事的當事人、不用別人告訴他就知道。
    被偷、被打的人不見得知道是誰下的手：玩家的版本裡有別人當兇手，這件事對他仍是新消息。"""
    r = f["roles"]
    if nid not in r.values():
        return False
    v = (w.player["knows"].get(f["id"]) or {}).get("view") or {}
    culprit = v.get("actor") if v else w.culprit_of(f)
    for role, who in r.items():
        if who == nid and role not in ("victim", "accused"):
            return True
    # nid 只是苦主（或被指認的人）：玩家說得出另一個人下的手（或誰在指認他），才算新消息
    return not (culprit and culprit != nid) and f["type"] not in ("accusation",)


# 苦主當場在的事：被打、被當場逮住伸手——苦主自己就知道是誰，玩家說不出新的東西
VICTIM_PRESENT = {"fight", "debt_beating", "caught_stealing", "debt_threat"}
NEWS_ROLES = ("victim", "accused")      # 只有這兩種身分，這件事對他才可能是新消息


def party_to(w, nid, facts) -> bool:
    """nid 是不是這件事（一整個故事）的當事人：故事裡任何一條，他是失主以外的角色（賊、抓賊的、被抓的、債主、
    討債的、指認的人……），或是當場就在的苦主。當事人不用別人告訴，「告訴他」就不列。
    只是失主（或被指認）、又不是當場知道的，照 lived_through：玩家說得出另一個人下的手，才算新消息。"""
    for f in facts:
        for role, who in f["roles"].items():
            if who != nid:
                continue
            if role not in NEWS_ROLES or (role == "victim" and f["type"] in VICTIM_PRESENT):
                return True
    return all(lived_through(w, nid, f) for f in facts)


def heard_from(w, nid, facts) -> bool:
    """玩家知道的這件事（一整個故事），每一段都是從 nid 那裡聽來的。只看玩家自己的記憶（聽誰說的），不看 nid 真正知道什麼。"""
    return bool(facts) and all((w.player["knows"].get(f["id"]) or {}).get("src") == nid for f in facts)


PLAYER_NEWS_ROLES = ("victim", "target")    # 玩家在事情裡是吃虧、被幫的那一方：說出去才算一件消息


def own_affair(facts) -> bool:
    """這件事（一整個故事）每一段都是玩家自己的事——玩家是動手的、欠錢的、借出去的、答應人的、被醫治的……
    那是玩家的私事，不是「告訴」選單裡的消息。玩家是苦主（被偷、被打、被救）的，照樣算消息。"""
    if not facts:
        return False
    for f in facts:
        mine = [r for r, who in f["roles"].items() if who == "player"]
        if not mine or any(r in PLAYER_NEWS_ROLES for r in mine):
            return False
    return True


def talk_actions(w, nid) -> list[dict]:
    n = w.npcs[nid]
    p = w.player
    out = [act("chat", talk_spec(w, nid)["label"], "talk"), act("ask_news", "問問最近鎮上有什麼事", "talk"),
           act("ask_self", f"問問{w.name(nid)}最近過得怎麼樣", "talk")]
    asked = (p.get("convo") or {}).get("asked", {}) if (p.get("convo") or {}).get("nid") == nid else {}
    heard = T.heard_names(w)
    people = people_of_interest(w, nid)
    # 問這一帶誰最清楚、這幾天見過某某沒有（線人第二支：對方照自己的目擊簿說）；打聽過某某之後，
    # 那一行換成問他的下落，所以子選單每個人只佔一行，整個子選單不超過 ASK_LIMIT
    extra = informant.talk_actions(w, nid, people)
    news = [a for a in extra if a["id"].startswith("entrust_news:")]     # 託過他的事，問問有消息沒：排在最前面
    follow = {a["id"].split(":", 1)[1]: a for a in extra if ":" in a["id"] and a not in news}
    asks = [a for a in extra if ":" not in a["id"]] + news
    told = {a["id"].split(":", 1)[1] for a in news}
    for ref in people:
        if ref in told:
            continue
        if not asked.get(f"ask_about:{ref}"):   # 這場談話裡問過的人就不再列出
            # 叫法照玩家知道的：沒聽過名字的人，只能說「見過的那個某某」（content/text.known_label）
            asks.append(act(f"ask_about:{ref}", f"打聽{T.known_label(w, ref, heard)}", "ask"))
        elif ref in follow:
            asks.append(follow[ref])
    out += asks[:ASK_LIMIT]
    # 能說出去的是「一件事」（一個故事），不是見聞錄的每一行
    stories = sorted(speech.stories_of(w, "player").values(), key=lambda fs: (fs[-1]["day"], fs[-1]["id"]), reverse=True)
    tried = p.get("told_to", {}).get(nid, {})
    # 跟這個人說過（或被回「早知道了」）的事，除非後來又有新進展，否則不再列出
    stories = [fs for fs in stories if tried.get(speech.story_key(fs[-1]), 0) < len(fs)]
    # 對方自己經歷的事（自己丟的錢、自己收下的錢、自己病倒）不拿去跟本人說——除非玩家知道是誰下的手，那對他才是新消息
    # 合併起來的故事也一樣：只要他是其中任何一段的當事人（抓賊的、被抓的、賊本人、債主），就不拿去跟他說
    stories = [fs for fs in stories if not party_to(w, nid, fs)]
    # 這件事是他講給你聽的（你知道的每一段都是從他那裡聽來的）：不拿回去講給他聽
    stories = [fs for fs in stories if not heard_from(w, nid, fs)]
    # 自己的事不是消息：自己欠的債、自己給的錢、自己的承諾、自己偷東西被抓……（吃了虧的那一方例外：丟了錢、被打，說出去是有用的）
    stories = [fs for fs in stories if not own_affair(fs)]
    # 只列跟眼前這個人有關的（事情裡有他）或剛聽來的新鮮事；有關的排前面。舊而不相干的事就不一一攤出來
    mine = [fs for fs in stories if any(nid in f["roles"].values() for f in fs)]
    fresh = [fs for fs in stories if fs not in mine
             and p["knows"].get(fs[-1]["id"], {}).get("day", w.day) >= w.day - ASK_RECENT_DAYS]
    for fs in (mine + fresh)[:TELL_LIMIT]:
        with T.player_view(w):     # 玩家要講出去的是自己記得的版本：沒聽過名字的人只說身分
            if fs in mine:         # 事情裡有他（失主、被指認的人）：選項就是當面要說的話，講到他叫「你」、講到自己叫「我」
                label = speech.story_text(w, fs, speaker="player", listener=nid, timed=False, owner="_label")
            else:
                label = speech.story_text(w, fs, timed=False, owner="_label")
        out.append(act(f"tell:{fs[-1]['id']}", (label[:38] + "……") if len(label) > 40 else label + "。", "tell"))
    if n["status"] == "normal":
        for amt in (10, 30, 50):
            if p["money"] >= amt:
                out.append(act(f"give:{amt}", f"給{w.name(nid)}{amt}文", "money"))
        for amt in (30, 60):
            if p["money"] >= amt:
                out.append(act(f"lend:{amt}", f"借{w.name(nid)}{amt}文（約定七天後還）", "money"))
        for ln in w.open_loans(borrower=nid, lender="player"):
            out.append(act(f"collect:{ln['id']}", f"提醒{w.name(nid)}欠你的{ln['due_amount']}文", "money"))
            if can_ease(w, ln):
                out.append(act(f"ease:{ln['id']}", f"跟{w.name(nid)}說那{ln['due_amount']}文不急，再寬限五天", "money"))
        if nid != "qian":
            for ln in w.open_loans(borrower="player", lender=nid):
                if p["money"] >= ln["due_amount"]:
                    out.append(act(f"repay_own:{ln['id']}", f"把欠{w.name(nid)}的{ln['due_amount']}文還了", "money"))
            if can_ask_loan(w, nid):
                out.append(act("ask_loan", f"開口跟{w.name(nid)}借點錢", "money"))
        for aid, label in promises.offers(w, nid):
            out.append(act(aid, label, "promise"))
        if p["inventory"].get("medicine", 0) > 0 and (n.get("bedridden") or n["condition"] != "healthy" or
                                                     any(w.npcs[f].get("bedridden") for f in w.family_of(nid))):
            out.append(act("give_med", f"把身上的藥給{w.name(nid)}", "money"))
    # 角色專屬
    if nid == w.properties["tavern"]["owner"] or nid in ("chenbo", "sun"):
        from . import vocation

        if w.opinion(nid, "player") >= 10 and w.period in (1, 2, 3) and vocation.can_work(w):
            out.append(act("work", "問問有沒有活可以幫忙", "role"))
    from . import herbs

    for aid, label in herbs.talk_options(w, nid) + herbs.sell_options(w, nid):
        out.append(act(aid, label, "role"))
    if nid == "bai" and n["status"] == "normal":
        from . import market

        price, why = market.medicine_price(w)
        if p["money"] >= price:
            note = market.price_note(why) if w.medicine_stock > 0 else "好像斷貨了"
            out.append(act("buy_med", f"買一帖藥（{price}文）" + (f"——{note}" if note else ""), "role"))
        if p["health"] < 80 and p["money"] >= sim.DOCTOR_FEE:
            out.append(act("doctor_self", f"請白大夫看看你的傷（{sim.DOCTOR_FEE}文）", "role"))
    if nid == "tie" and n["status"] == "normal" and p["money"] >= 10 and w.period in (0, 1, 2, 3):
        out.append(act("train", "跟鐵師傅學一陣拳（10文）", "role"))
    if nid == "qian" and n["status"] == "normal":
        mine = w.open_loans(borrower="player", lender="qian")
        if not mine and w.opinion("qian", "player") > -40:
            for amt in (50, 100):
                out.append(act(f"borrow:{amt}", f"跟錢三爺借{CN_AMT[amt]}文（{QIAN_DAYS_CN}天後還{qian_due(amt)}文，拖一天加{qian_late(amt)}文）",
                               "role", hint="risky"))
        for ln in mine:
            if p["money"] >= ln["due_amount"]:
                out.append(act(f"repay_own:{ln['id']}", f"把欠的{ln['due_amount']}文還清", "role"))
        for ln in w.open_loans(lender="qian"):
            if ln["borrower"] != "player" and ln.get("fact") in p["knows"] and p["money"] >= ln["due_amount"]:
                out.append(act(f"pay_for:{ln['id']}", f"替{w.name(ln['borrower'])}還清欠款（{ln['due_amount']}文）", "money"))
    if nid == office.deputy(w) and n["status"] == "normal":
        for jid in known_jailed(w):
            if p["money"] >= 30:
                out.append(act(f"bribe_release:{jid}", f"塞錢讓他放了{w.name(jid)}（30文）", "money", hint="risky"))
    if nid == office.captain(w) and n["status"] == "normal":
        for jid in known_jailed(w):
            if p["money"] >= 50:
                out.append(act(f"bail:{jid}", f"替{w.name(jid)}繳保釋金（50文）", "money"))
        # 指認：一樁案子只列一次（同一筆失竊的幾份報失算一樁），只列最近的幾樁、每樁幾個人
        # （第三輪試玩：一次跳出 19 個指認選項）。說過的人不再列成可按的選項，一樁案子只留一行提醒。
        crimes = {}
        for fid in p["knows"]:
            f = w.facts.get(fid)
            if f and f["type"] == "theft_report":
                case = next((c for c in w.cases.values() if c["crime"] in (fid, f["data"].get("crime")) and c["status"] == "open"), None)
                if case is None and f["roles"]["victim"] != "player":
                    continue
                crimes[accuse.crime_of(f)] = fid          # 同一樁案子留最後聽到的那份報失
        recent = sorted(crimes.values(), key=lambda x: (w.facts[x]["day"], w.facts[x].get("period", 0)), reverse=True)
        people = people_of_interest(w, office.captain(w))
        for fid in recent[:ACCUSE_CASES]:
            f = w.facts[fid]
            said = accuse.player_claims(w, accuse.crime_of(f))
            told = [ref for ref in said if ref in w.npcs][:1]
            for ref in told:   # 同一樁案子同一個人，說過就不能再說一次
                who = T.known_label(w, ref, heard)
                out.append(act(f"accused:{fid}:{ref}", f"偷{w.name(f['roles']['victim'])}錢的是{who}——你已經跟捕頭說過了", "accuse", hint="info"))
            for ref in [r for r in people if r != f["roles"]["victim"] and r not in said][:ACCUSE_PEOPLE]:
                who = T.known_label(w, ref, heard)
                out.append(act(f"accuse:{fid}:{ref}", f"跟捕頭說：偷{w.name(f['roles']['victim'])}錢的，八成是{who}", "accuse"))
    if nid == "banxian" and n["status"] == "normal" and p["money"] >= 5:
        out.append(act("fortune", "請半仙算一卦（5文）", "role"))
    if nid == "zhang" and n["status"] == "normal" and p["money"] >= 5:
        out.append(act("alms", "給他五文錢買點吃的", "role"))
    out.append(act("end_talk", "結束談話", "talk"))
    return out


ACCUSE_CASES = 2      # 跟捕頭指認：最多列最近幾樁案子
ACCUSE_PEOPLE = 4     # 每樁案子最多列幾個人（最近聽說的事裡的人在前）


# 前端收成子選單的群組（web/app.js 的 COLLAPSED）：首層只算一個入口
SUBMENU_GROUPS = ("ask", "tell", "accuse", "money", "promise", "trace", "seek")
FIRST_LAYER_MAX = 10


ROLE_COLLAPSE = 3     # 「其他」群組（身分、手藝的動作）有這麼多個以上也收成子選單（web/app.js 同一個數）


def collapsed_groups(actions: list[dict]) -> set:
    """收成子選單的群組。「其他」（身分、手藝）夠多就收；不多，但攤開會讓首層超過 FIRST_LAYER_MAX 也收
    （例如放貸的人兩個借錢選項，加上聊行話、四個子選單入口，攤開是 11 個）。web/app.js 同一套規則。"""
    sub = set(SUBMENU_GROUPS)
    role = sum(1 for a in actions if a["group"] == "role")
    if role >= ROLE_COLLAPSE:
        return sub | {"role"}
    shown = sum(1 for a in actions if a["group"] not in sub) + len({a["group"] for a in actions if a["group"] in sub})
    return sub | ({"role"} if role > 1 and shown > FIRST_LAYER_MAX else set())


def first_layer(actions: list[dict]) -> int:
    """畫面首層看得到幾個選項：攤開的群組每個動作各算一個，收合的群組只算一個入口。"""
    sub = collapsed_groups(actions)
    return sum(1 for a in actions if a["group"] not in sub) + len({a["group"] for a in actions if a["group"] in sub})


# ---------------- 開始／進行 ----------------
def start_talk(w, nid):
    p = w.player
    p["talking_to"] = nid
    p["convo"] = {"nid": nid, "asked": {}, "turns": 0}
    w.text.pop("claims", None)     # 新的一段對話：誰拿了哪筆錢的說法重新記
    n = w.npcs[nid]
    first = nid not in p["met"]
    if first:
        p["met"].append(nid)
        n["met_player"] = True
        sim.beat(w, "action", f"{n['appearance']}這人是{w.name(nid)}，{n['role']}。", None)
    rapport.note_exchange(w, nid)
    t = tier(w, nid)
    greeted = p.setdefault("greeted", {})
    from .player import closed_up
    if closed_up(w, nid):
        p["convo"]["late"] = True
        say(w, nid, f"{w.name(nid)}：「{speech.pick(w, nid, LATE_GREET)}」")
    elif not first and greeted.get(nid) == w.day:
        say(w, nid, f"{w.name(nid)}：{speech.pick(w, nid, AGAIN[t])}")
    else:
        # 在鎮上待熟了，大家打招呼的方式不一樣（bonds.greeting；對你冷淡的人照舊）
        g = bonds.greeting(w, nid) if t != "cold" and not first else None
        say(w, nid, f"{w.name(nid)}：{g or voice(w, nid, t)}")
    greeted[nid] = w.day
    promises.on_talk(w, nid)
    # 你說過的話、答應過的事、到處打聽的事：對方記得，見面會提（一次只提一件，其餘下次）
    # 偷了你錢的人：平常不提，偶爾當面招認（世界層擲骰，招認了玩家就知道是他；見 confess.py）
    # 欠著對方過了期的帳：當面碰上了，對方多半先提帳（擲骰；sim.dun_on_talk），其餘的事下回再說
    if sim.dun_on_talk(w, nid):
        return
    line = confess.confession(w, nid) or accuse.remark(w, nid) or promises.remark(w, nid) or prying.remark(w, nid) or market.rival_remark(w, nid)
    if line:
        say(w, nid, line)
    else:
        comment_on_deeds(w, nid)


def comment_on_deeds(w, nid):
    """NPC 聽說過你做的事，會提起——世界記得你。每個故事只提一次，不是每個人都會提（見 speech.deed_remark）。"""
    line = speech.deed_remark(w, nid)
    if line:
        say(w, nid, line)


def asked_again(w, nid, kind: str, arg: str = "") -> int:
    """這場談話裡，這個問題已經問過幾次（不含這次）。"""
    c = w.player.get("convo") or {}
    if c.get("nid") != nid:
        c = w.player["convo"] = {"nid": nid, "asked": {}, "turns": 0}
    k = f"{kind}:{arg}"
    n = c["asked"].get(k, 0)
    c["asked"][k] = n + 1
    return n


def wear_out(w, nid, opinion_cost: int = 0):
    """問煩了：對方結束談話。"""
    sim.beat(w, "action", T.fill(speech.pick(w, nid, WEARY_BED if w.npcs[nid].get("bedridden") else WEARY), n=w.name(nid)))
    rapport.brushed_off(w, nid, "weary")
    if opinion_cost:
        w.adjust_opinion(nid, "player", -opinion_cost)
    w.player["talking_to"] = None


# 結束談話：天天都要跟人道別，同一句輪著用（措辭用文字專用亂數，不動世界）
BYE = ["你跟{n}道了別。", "你跟{n}點點頭，告辭了。", "你跟{n}說了聲改天再聊，轉身走開。",
       "你向{n}拱了拱手，就此別過。", "說完這些，你跟{n}告了辭。", "你朝{n}擺擺手，先走一步。",
       "話說到這裡，你跟{n}揮了揮手。", "你跟{n}說還有事要辦，先告退了。"]


def do_talk(w, action_id, text=None):
    nid = w.player["talking_to"]
    kind, _, arg = action_id.partition(":")
    if action_id == "say":
        kind, arg = route_free_text(w, nid, text or "")
        from . import tags

        sim.beat(w, "player_say", f"你說：「{tags.note(w, clean_text(text or ''), verbatim='player')}」")
    n = w.npcs[nid]
    p = w.player
    if kind == "end_talk":
        p["talking_to"] = None
        sim.beat(w, "action", T.fill(speech.pick(w, "_bye", BYE), n=w.name(nid)))
        return
    handler = HANDLERS.get(kind)
    if handler:
        convo = p.get("convo") or {}
        convo["turns"] = convo.get("turns", 0) + 1
        rapport.note_exchange(w, nid)
        if action_id == "say" and kind == "ask_about":
            # 玩家自己把名字說出口了：旁白就照他說的叫，不再換回「一個某某」
            h_ask_about(w, nid, arg, named=said_name(w, arg, text or ""))
        else:
            handler(w, nid, arg)
        if convo.get("late") and convo["turns"] >= LATE_TURNS and p.get("talking_to") == nid:
            p["talking_to"] = None
            sim.beat(w, "action", T.fill(speech.pick(w, nid, LATE_CLOSE), n=w.name(nid)))
            return
    if p.get("talking_to") and kind not in FREE_KINDS:
        sim.advance(w, 1)


def clean_text(s: str) -> str:
    s = "".join(ch for ch in s if ch.isprintable() and ch not in "\r\n\t")
    return s[:80]


def route_free_text(w, nid, text: str) -> tuple[str, str]:
    """自由輸入 → 既有意圖（白名單、精確比對別名，不做模糊比對）。"""
    t = clean_text(text)
    for ref, other in w.npcs.items():
        if ref == nid or other["status"] == "dead" and ref not in w.player["met"]:
            continue
        for alias in other["aliases"]:
            if alias and alias in t:
                return "ask_about", ref
    if any(k in t for k in ("最近", "消息", "新鮮事", "發生", "聽說", "八卦")):
        return "ask_news", ""
    if any(k in t for k in ("還好嗎", "怎麼了", "難處", "幫忙", "需要", "臉色", "煩", "你最近")):
        return "ask_self", ""
    return "chat", ""


# ---------------- 各種談話動作 ----------------
def talk_spec(w, nid) -> dict:
    return TALK.get(w.npcs[nid].get("voice_key", nid), TALK["generic"])


def chat_scene(w, nid) -> str:
    """場景（在哪、白天晚上）× 這個人會聊的話題 × 交情與心情，組出寒暄的敘述。"""
    n = w.npcs[nid]
    p = w.player
    loc = p["location"]
    day_frames, night_frames = T.PLACE_FRAME.get(loc, (["在一旁"], ["在夜色裡"]))
    frames = night_frames if w.period >= 4 else day_frames
    frame = "坐在床邊" if n.get("bedridden") else "隔著木柵" if n["status"] == "jailed" else speech.pick(w, f"_frame:{loc}", frames)
    topics = talk_spec(w, nid)["topics"]
    used = p.setdefault("topics_used", {}).setdefault(nid, [])
    fresh = [t for t in topics if t not in used[-(len(topics) - 1):]] or topics
    topic = w.rng.choice(fresh)
    used.append(topic)
    del used[:-6]
    if n.get("bedridden"):
        mood = "bedridden"
    elif n["status"] == "jailed":
        mood = "jailed"
    elif n["stress"] >= 70:
        mood = "stressed"
    else:
        mood = tier(w, nid)
    reaction = T.fill(speech.pick(w, nid, T.CHAT_REACTION[mood]), n=w.name(nid))
    from . import tags

    # 話題是對方聊起的：裡頭出現的人名是對方說出口的（句子標籤記成閒聊話題，playcheck A4 讀）
    tags.note(w, f"聊起{topic}", what="chat_topic")
    tags.note(w, topic, verbatim=nid)      # 話題是對方聊起的（話題裡的人名是對方說出口的）
    return f"{frame}，你和{w.name(nid)}聊起{topic}。{reaction}"


def h_chat(w, nid, _):
    p = w.player
    n = w.npcs[nid]
    again = asked_again(w, nid, "chat")
    if again >= 3:
        wear_out(w, nid)
        return
    first_today = p["chatted"].get(nid) != w.day
    p["chatted"][nid] = w.day
    gain = 4 if first_today else 1
    if p["background"] in ("peddler", "drifter") and first_today:
        gain += 1
    w.adjust_opinion(nid, "player", gain)
    line = state_line(w, nid) or outlook_line(w, nid)
    if line:
        say(w, nid, f"{w.name(nid)}：{line}")
    elif n.get("voice_key") in CHATTER and w.opinion(nid, "player") > -25:
        chatter = speech.pick(w, f"{nid}:chatter", CHATTER[n["voice_key"]], optional=True, keep=30)
        if chatter:   # 說過的家常話短期內不再說；說完了就只寫聊天的場景
            say(w, nid, f"{w.name(nid)}：{chatter}")
    sim.beat(w, "action", chat_scene(w, nid))
    if w.roll(n["traits"]["gossip"] * 6 + w.opinion(nid, "player") / 3, "choice"):
        share_one(w, nid, None, lead=True)


def state_line(w, nid) -> str | None:
    """處境會改變說話內容：喪親、受傷、被關、丟了生計的人，聊天聊不出輕鬆話。"""
    n = w.npcs[nid]
    if n.get("grief_until", 0) >= w.day:
        return speech.pick(w, nid, ["「……」只是盯著桌面，什麼也沒說。", "「別跟我說話。現在不想。」", "「人啊，說沒就沒了。」"])
    if n["status"] == "jailed":
        return speech.pick(w, nid, ["「你來看我笑話的？」", "「我是冤枉的……你信不信？」", "「這裡的飯，狗都不吃。」"])
    if not n.get("employed", True):
        return speech.pick(w, nid, ["「活兒沒了，以後怎麼辦，誰知道呢。」", "「別問了，我現在是個閒人。」"])
    if n["health"] < 50 and not n.get("bedridden"):
        return speech.pick(w, nid, ["「沒事，摔了一跤。」說話時扯到傷口，眉頭一皺。", "「這點傷，死不了。」"])
    if n["stress"] >= 75:
        return speech.pick(w, nid, ["「最近煩心事多，你別見怪。」", "「唉……」一聲長嘆，好像有話卡在喉嚨裡。"])
    from . import mood

    blow = mood.recent_blow(w, nid)     # 剛吃過虧的人，不會說「還過得去」
    if blow:
        return speech.pick(w, nid, mood.SAY[blow])
    return None


# 經歷改寫了一個人之後，聊天時會說出來的話（只說自己的事；同一句不重複，說完就不再提）
OUTLOOK_LINES = {
    "robbed": ["「自從錢被人摸走，我現在看誰都像賊。」", "「上回丟了錢，如今錢袋都縫在衣服裡。」"],
    "beaten": ["「挨過一回打，走夜路都得回頭看。」"],
    "helped": ["「落難那陣子有人拉了我一把，這份情我記著。往後誰有難處，我也不會裝沒看見。」"],
    "wronged": ["「被人平白冤枉過一回，才知道人言可畏。」"],
    "jailed_wrong": ["「我什麼也沒做，就在拘房裡蹲了幾天。官府？哼。」", "「報官？上回冤枉人的時候，可沒見誰手軟。」"],
    "burned": ["「借出去的錢，人一跑就沒了。往後誰再開口，我得多想想。」"],
    "repaid": ["「借錢給人，人家也守信還了。這鎮上還是有講信用的人。」"],
}


def outlook_line(w, nid) -> str | None:
    n = w.npcs[nid]
    recent = [e for e in n.get("outlook_log", []) if w.day - e["day"] <= 10 and e["why"] in OUTLOOK_LINES and e["change"]]
    if not recent or w.opinion(nid, "player") < 0 or not speech.chance(w, nid, 45):
        return None
    return speech.pick(w, f"{nid}:outlook", OUTLOOK_LINES[recent[-1]["why"]], optional=True, keep=30)


OWN_NOT_NEWS = ("arrival", "trader")      # 自己進了鎮：人就站在你面前，不拿來當新聞講


def stale_own_news(w, nid, f) -> bool:
    """nid 自己就在這件事裡，這件事對玩家卻不是新消息（只看世界狀態，不看措辭的記性）：
    - 自己進鎮、行商自己回鎮；
    - 玩家已經知道這件事裡同樣晚、或更晚的一段（同一件事的舊段落、另一種說法，隔了十幾天再講一次）；
    - 傳開的走樣版本，說的卻是自己親身經歷、換了人的那件事（自己知道原本是怎麼回事）。"""
    if nid not in f["roles"].values():
        return False
    if f["type"] in OWN_NOT_NEWS:
        return True
    if f.get("rumor_of") in w.facts and not f["data"].get("slant"):
        root = w.facts[f["rumor_of"]]
        if nid in root["roles"].values() and root["id"] in w.npcs[nid]["knows"]:
            return True
    key = speech.story_key(f)
    day = speech.event_day(w, f)
    known = [x for x in speech.story_facts(w, "player", key)]
    return any(speech.event_day(w, x) >= day for x in known)


def note_told(w, nid, skey) -> tuple[bool, bool]:
    """記下 nid 把這個故事講給玩家聽了（任何講法都要記：問消息、一口飯換一句話……）。
    回傳（之前講過、今天才講過）。哪天講的是措辭的記性，放 World.text：同一天才講過，就不說「上回跟你提的」。"""
    told = w.player.setdefault("told_by", {}).setdefault(nid, [])
    told_before = skey in told
    if not told_before:
        told.append(skey)
    told_day = w.text.setdefault("told_day", {}).setdefault(nid, {})
    told_today = told_day.get(skey) == w.day
    told_day[skey] = w.day
    return told_before, told_today


def worth_telling(w, nid, opts: list) -> list:
    """從 shareable 的候選裡拿掉對玩家不算消息的：自己的事玩家早就知道（stale_own_news）；
    同一件事（追到原本那件事）這個人已經跟玩家講過某個版本了——不然同一段對話裡會把同一場架先說成甲打的、
    再說成乙打的（走樣版本的故事鍵各自不同）。"""
    heard = {w.root_fact(x)["id"] for x, k in w.player["knows"].items() if k.get("src") == nid and x in w.facts}
    return [(fid, wt) for fid, wt in opts
            if not stale_own_news(w, nid, w.facts[fid]) and w.root_fact(fid)["id"] not in heard]


def share_one(w, nid, topic, lead=False, types=None) -> bool:
    """nid 挑一件玩家還不知道的事告訴他——以「故事」為單位：
    玩家已經聽過的故事，權重大降（只有新進展才值得再提）；講的時候把同一個故事裡能說的一起說完。"""
    opts = worth_telling(w, nid, behaviors.shareable(w, nid, "player", topic, types))
    if not opts:
        return False
    known = {speech.story_key(w.facts[f]) for f in w.player["knows"] if f in w.facts}
    told = w.player.setdefault("told_by", {}).setdefault(nid, [])
    weighted = []
    for fid, wt in opts:
        k = speech.story_key(w.facts[fid])
        weighted.append((fid, wt * (0.15 if k in told else 0.4 if k in known else 1.0)))
    fid = w.pick_weighted(weighted)
    if not fid:
        return False
    key = speech.story_key(w.facts[fid])
    before = len(speech.story_facts(w, "player", key))
    shared = behaviors.tell(w, nid, "player", fid)
    shaky = hesitation(w, nid, fid, shared)
    if shared == fid:
        for other, _ in opts:
            if other != fid and speech.story_key(w.facts[other]) == key:
                w.learn("player", other, nid)
    skey = speech.story_key(w.facts[shared])
    if skey != key:
        before = len([f for f in speech.story_facts(w, "player", skey) if f["id"] != shared])
    facts = [f for f in speech.story_facts(w, "player", skey) if f["id"] in w.npcs[nid]["knows"] or f["id"] == shared]
    told_before, told_today = note_told(w, nid, skey)
    say(w, nid, speech.retell(w, nid, facts, known_before=before, intro=lead, told_before=told_before,
                              told_today=told_today), facts=[f["id"] for f in facts])
    if shaky:
        notice_hesitation(w, nid, shared, shaky)
    return True


# ---------------------------------------------------------------- 聽得出話裡的遲疑（察言觀色）
HESITATION_LINES = {
    "lie": ["說到這裡，{n}頓了一下，眼神往旁邊飄——你聽得出這話裡有遲疑。",
            "{n}說得很快，像是怕你多問；你總覺得這話說得有點虛。"],
    "guess": ["{n}說完自己也皺了皺眉——你聽得出，這話連說的人都拿不太準。",
              "{n}的語氣含含糊糊的，你聽得出這多半是猜的。"],
}
HOLDING_BACK = ["{n}答得輕描淡寫，可是你聽得出話底下壓著什麼沒說出口。",
                "{n}頓了半拍才接話——你聽得出這人知道的不只這些。"]
NOTICE_PCT = {"lie": (0, 55, 85), "guess": (0, 30, 65), "hold": (0, 45, 75)}   # 依察言觀色的深淺（1、2 以上）；0 就完全聽不出


def hesitation(w, nid: str, asked: str, shared: str) -> str | None:
    """這一次說出口的，對說的人自己而言有沒有底：
    lie＝說的人知道不是這樣（當場把主角換成別人）；guess＝自己揣測的。只看說話的人自己的知識，不看真相。"""
    f = w.facts.get(shared)
    if not f:
        return None
    own = w.npcs[nid]["knows"].get(shared, {})
    if shared != asked and f.get("rumor_of") and own.get("src") == "self" and not f["type"] == "accusation":
        return "lie"
    if f["type"] == "accusation" and f["data"].get("speculation") and f["roles"].get("accuser") == nid:
        return "guess"
    if f["type"] == "act":
        mine = (w.npcs[nid]["knows"].get(shared) or {}).get("view") or {}
        heard = (w.player["knows"].get(shared) or {}).get("view") or {}
        if mine.get("actor") and heard.get("actor") and mine["actor"] != heard["actor"]:
            return "lie"
    return None


def notice_hesitation(w, nid: str, fid: str, kind: str):
    """玩家察言觀色的本事夠，就聽得出遲疑——只知道「有遲疑」，不知道真相是什麼；記在玩家自己的見聞錄裡。"""
    lvl = min(2, mind.sense(w.player, "insight"))
    if not lvl or not w.roll(NOTICE_PCT[kind][lvl], "skill"):
        return
    # 天賦起作用時標成「天賦」片段，玩家看得出這是自己那份本事察覺到的
    sim.beat(w, "talent", T.fill(speech.pick(w, f"_hes:{nid}", HESITATION_LINES[kind]), n=w.name(nid)))
    w.player["knows"][fid]["doubt"] = kind


def notice_holding_back(w, nid: str):
    """對方明明心裡有事、知道些什麼，嘴上卻打了個哈哈：察言觀色的人聽得出「有保留」，聽不出保留的是什麼。
    只看說話的人自己的狀況（知道卻沒說、心裡壓著事），不讀真相。"""
    lvl = min(2, mind.sense(w.player, "insight"))
    if not lvl or not w.roll(NOTICE_PCT["hold"][lvl], "skill"):
        return
    sim.beat(w, "talent", T.fill(speech.pick(w, f"_hold:{nid}", HOLDING_BACK), n=w.name(nid)))


NOTHING_NEW = ["「最近？沒什麼新鮮的。」", "「該說的都說了，鎮上這幾天就這樣。」", "「我知道的，你大概也都聽過了。」",
               "「沒了沒了，再問我也變不出來。」"]


def h_ask_news(w, nid, _):
    n = w.npcs[nid]
    bonus = 10 if w.player["background"] == "scholar" else 0
    again = asked_again(w, nid, "ask_news")
    if w.opinion(nid, "player") < -30:
        rebuff(w, nid)
        return
    if again >= 3:
        wear_out(w, nid)
        return
    if w.roll(40 + n["traits"]["gossip"] * 6 + bonus - again * 15, "choice") and share_one(w, nid, None):
        return
    # 鎮上的瑣事：玩家聽過的不再聽一遍（不管是誰說的）
    heard = w.text.setdefault("small_news", [])
    pool = T.LOCAL_NEWS.get(w.player["location"], []) + T.SMALL_NEWS
    fresh = [x for x in pool if x not in heard]
    if again or not fresh:
        say(w, nid, f"{w.name(nid)}：{speech.pick(w, nid, NOTHING_NEW)}")
        return
    line = speech.text_rng(w, "_small").choice(fresh)
    heard.append(line)
    del heard[:-20]
    say(w, nid, f"{w.name(nid)}想了想：{line}")


FEEL = {
    "respect": ["說起{t}，{s}的語氣裡帶著敬重", "{s}一聽是{t}，坐直了些"],
    "like": ["提到{t}，{s}笑了笑", "{s}一聽是問{t}，神情軟了下來"],
    "plain": ["{s}想了想{t}這個人", "{s}聽你問起{t}，抬了抬眉毛", "「{t}？」{s}重複了一遍", "{s}摸著下巴想了一會兒"],
    "dislike": ["聽到{t}的名字，{s}皺了皺眉", "{s}的臉色淡了下來"],
    "hate": ["說到{t}，{s}撇了撇嘴", "{s}一聽{t}的名字就哼了一聲"],
}
HEARD_IT = ["{n}聽完，若有所思地點了點頭。", "{n}「嗯」了一聲，沒多說什麼。", "{n}聽得很仔細，末了只說了句：「知道了。」",
            "{n}眉毛挑了挑：「還有這種事。」", "{n}沉默了一會兒，像是在掂量這話的分量。"]


def said_name(w, ref, text: str) -> bool:
    """玩家說的話裡有這個人的名字或稱呼（不只是「算命的」「收帳的」這種身分叫法）。"""
    n = w.npcs.get(ref) or {}
    t = clean_text(text)
    return any(x and x in t for x in (n.get("call"), n.get("name")))


def h_ask_about(w, nid, ref, named: bool = False):
    n = w.npcs[nid]
    if ref not in w.npcs:
        return
    if asked_again(w, nid, "ask_about", ref):
        say(w, nid, f"{w.name(nid)}：「{w.name(ref)}的事，我知道的就這些了。」")
        return
    op = w.opinion(nid, ref)
    band = "respect" if op >= 50 else "like" if op >= 20 else "hate" if op <= -40 else "dislike" if op <= -15 else "plain"
    shared = 0
    cold_to_you = w.opinion(nid, "player") < -30
    feel_line = T.fill(speech.pick(w, nid, FEEL[band]), t=w.name(ref) if named else T.known_label(w, ref), s=w.name(nid)) + "。"
    # 對方先衝著你來（嫌你問東問西、根本不想理你）：就不再寫他聽到那個名字時神情怎麼變——兩種臉色擺在一起讀起來是矛盾的
    n0 = len(w.feed)
    mood = prying.on_ask(w, nid, ref)   # 打聽是會被看在眼裡的：問多了，對方反問你、敷衍你
    if band == "plain" or not (len(w.feed) > n0 or cold_to_you):
        # 旁白裡怎麼稱呼被問的人：跟選項一樣照玩家知道的叫（沒聽過名字的人說「見過的那個某某」）
        sim.beat(w, "action", feel_line)
        w.feed.insert(n0, w.feed.pop())     # 神情寫在對方開口之前
    if mood == "stonewall":
        return
    if cold_to_you:
        rebuff(w, nid)
        return
    bonus = 10 if w.player["background"] == "scholar" else 0
    bonus -= (20 if mood == "question" else 0) + prying.share_penalty(w, nid)
    for _ in range(2):
        if w.roll(55 + n["traits"]["gossip"] * 4 + bonus + w.opinion(nid, "player") / 4, "choice") and share_one(w, nid, ref):
            shared += 1
    if not shared:
        # 擲骰照舊（世界亂數的次數不變）；對被問的人有好感的，不會一面神情軟下來、一面推說不清楚
        if ref in w.npcs and (w.roll(70, "choice") or band in ("respect", "like")):
            # 跟上面寫神情用同一組門檻：神情軟下來，接的就是好話
            key = "warm" if band in ("respect", "like") else "cold" if band in ("hate", "dislike") else "neutral"
            line = T.fill(speech.pick(w, nid, T.IMPRESSION[key]), t=w.name(ref), role=w.npcs[ref]["role"])
            say(w, nid, f"{w.name(nid)}：{line}")
        else:
            say(w, nid, f"{w.name(nid)}：{voice(w, nid, 'deflect')}")
        # 知道這個人的事卻沒說出口
        if any(ref in w.facts[f]["roles"].values() and f not in w.player["knows"] for f in n["knows"] if f in w.facts):
            notice_holding_back(w, nid)


def h_ask_self(w, nid, _):
    n = w.npcs[nid]
    p = w.player
    threshold = 30 + (n["traits"]["pride"] - 5) * 4 - 5 * bonds.stage(w)   # 融入越深，越肯說自己的難處
    op = w.opinion(nid, "player")
    again = asked_again(w, nid, "ask_self")
    if again:
        # 同一場談話裡追問：第二次被頂回來，第三次對方不想聊了（交情也薄了一點）
        if again >= 2:
            wear_out(w, nid, opinion_cost=2)
        else:
            say(w, nid, f"{w.name(nid)}：{speech.pick(w, nid, REPEAT_ASK)}")
        return
    if op < threshold:
        if tier(w, nid) == "cold":
            rebuff(w, nid)
            return
        else:
            from . import mood

            blow = mood.recent_blow(w, nid)
            # 不想跟你說心裡話，但身上的傷、病是藏不住的：不會嘴硬說「還過得去」
            pool = mood.GUARDED.get(blow) or (T.GUARDED + list(NPCS.get(n.get('voice_key'), {}).get('voice', {}).get('deflect', [])))
            say(w, nid, f"{w.name(nid)}：{speech.pick(w, nid, pool)}")
        if n["stress"] >= 60:
            sim.beat(w, "action", f"可是{w.name(nid)}眼神閃了一下，看得出心裡壓著事。")
        elif n["stress"] >= 30 or n.get("need_fact"):
            notice_holding_back(w, nid)
        return
    told = False
    for key, fid in (n.get("need_fact") or {}).items():
        f = w.facts.get(fid)
        if f and f["day"] >= w.day - 6 and fid not in p["knows"]:
            say(w, nid, f"{w.name(nid)}：{voice(w, nid, 'trouble')}「{speech.spoken(w, f, speaker=nid, owner=nid)}。」")
            w.learn("player", fid, nid)
            told = True
            break
    if not told and op >= threshold + 15:
        for fid in n["knows"]:
            f = w.facts.get(fid)
            if f and f["type"] == "loan" and f["roles"].get("borrower") == nid and fid not in p["knows"]:
                ln = next((l for l in w.loans.values() if l.get("fact") == fid and l["status"] == "open"), None)
                if ln:
                    say(w, nid, f"{w.name(nid)}：{voice(w, nid, 'trouble')}「{speech.spoken(w, f, speaker=nid, owner=nid)}，日子到了還不知道拿什麼還。」")
                    w.learn("player", fid, nid)
                    told = True
                    break
    if not told:
        if n.get("grief_until", 0) >= w.day:
            say(w, nid, f"{w.name(nid)}沉默了很久，只說了一句：「……人沒了。」")
        else:
            line = state_line(w, nid)
            say(w, nid, f"{w.name(nid)}：{line or speech.pick(w, nid, FINE_BED if n.get('bedridden') else FINE)}")
    w.adjust_opinion(nid, "player", 2)


FINE = ["「我？好得很，多謝關心。」", "「托你的福，還過得去。」", "「老樣子，餓不死也撐不著。」", "「沒什麼好抱怨的。」"]
FINE_BED = ["「老樣子，躺著也是躺著。」", "「今天精神還算好些。」", "「還能說說話，就算不錯了。」"]
ALREADY = ["「這事我早知道了。」", "「你也聽說了？我早就知道了。」", "「這還用你說。」", "「嗯，聽說了。」"]


def h_tell(w, nid, fid):
    f = w.facts.get(fid)
    if not f or fid not in w.player["knows"]:
        return
    story = speech.story_facts(w, "player", speech.story_key(f))
    w.player.setdefault("told_to", {}).setdefault(nid, {})[speech.story_key(f)] = len(story)
    new = [x for x in story if x["id"] not in w.npcs[nid]["knows"]]
    if not new:
        say(w, nid, f"{w.name(nid)}：{speech.pick(w, nid, ALREADY)}")
        return
    for x in new:
        w.learn(nid, x["id"], "player")
    f = new[-1]
    # 玩家親口說的：玩家自稱「我」、眼前的人是「你」，其他人照玩家知道的叫法。
    # 不寫成「你把……的事告訴了誰」：事情本身常帶著「把」（劉六把欠你的錢還清了），套進去就成了「把……把」、「把自己把」
    with T.player_view(w):
        what = speech.story_text(w, story, speaker="player", listener=nid, timed=False, owner="_player")
    sim.beat(w, "action", f"你跟{w.name(nid)}說：「{what}。」")
    culprit = w.culprit_of(f)
    if nid == office.captain(w) and f["type"] in ("theft", "caught_stealing", "debt_beating", "fight", "clue", "theft_report", "smuggling"):
        say(w, nid, f"{w.name(nid)}眉頭一皺，掏出一本皺巴巴的冊子記了幾筆：「這消息有用。」")
        w.adjust_opinion(office.captain(w), "player", 5)
    elif f["type"] == "secret_support" and f["roles"].get("beneficiary") in w.family_of(nid) + [nid]:
        say(w, nid, f"{w.name(nid)}愣住了，好一陣子說不出話。")
    elif culprit and w.opinion(nid, culprit) >= 50:
        say(w, nid, f"{w.name(nid)}的臉色沉了下來：「你別胡說。」")
        w.adjust_opinion(nid, "player", -5)
    else:
        say(w, nid, T.fill(speech.pick(w, nid, HEARD_IT), n=w.name(nid)))
        w.adjust_opinion(nid, "player", 1)


def h_give(w, nid, amt):
    amt = int(amt)
    n = w.npcs[nid]
    op = w.opinion(nid, "player")
    if n["traits"]["pride"] >= 8 and op < 50 and not n.get("bedridden"):
        say(w, nid, f"{w.name(nid)}把你的手推了回去：「你這是什麼意思？我不需要人可憐。」")
        w.adjust_opinion(nid, "player", -3)
        return
    got = w.transfer("player", nid, amt)
    fid = w.add_fact("help_money", {"giver": "player", "receiver": nid}, place=w.player["location"],
                     data={"amount": got}, secrecy="private", importance=2, known_by=[nid],
                     witnesses=sim.witnesses_at(w, w.player["location"], exclude=(nid, "player"), notice_pct=40))
    from .player import deed

    deed(w, fid)
    w.stress(nid, -10)
    say(w, nid, f"{w.name(nid)}：{voice(w, nid, 'thanks')}")


# 借錢給人：借出去那一下不加好感（sim.loan_thanks：對方順利還了、或你肯寬限，才記著這份情）。
EARLY_SORE_PCT = 97    # 還沒到期就上門討：對方會不痛快（97，不是一定）
EARLY_SORE = (2, 8)    # 不痛快時，態度掉多少（擲骰）；好面子的多掉一點，借出去越久越不在意
EASE_DAYS = 5          # 肯寬限：從今天（或原本的日子，哪個晚算哪個）再往後幾天


def h_lend(w, nid, amt):
    amt = int(amt)
    got = w.transfer("player", nid, amt)
    fid = w.add_fact("loan", {"lender": "player", "borrower": nid}, place=w.player["location"],
                     data={"amount": got, "due": w.day + 7}, secrecy="private", importance=2, known_by=[nid])
    from .player import deed

    deed(w, fid)
    w.add_loan("player", nid, got, 7, 0, fact_id=fid)
    w.stress(nid, -8)
    say(w, nid, f"{w.name(nid)}接過錢：{voice(w, nid, 'thanks')}頓了頓又說：「七天，七天之內一定還你。」")


def h_collect(w, nid, lid):
    ln = w.loans.get(lid)
    if not ln or ln["status"] != "open":
        return
    n = w.npcs[nid]
    early = w.day < ln["due_day"]
    same_day = ln.get("opened_day") == w.day
    if w.money(nid) >= ln["due_amount"] and w.roll(30 + n["traits"]["honesty"] * 7, "choice"):
        sim.repay(w, ln)
        if same_day:
            # 當天借、當天討回去：這筆錢等於沒借過，也不算一起經歷過一件事
            w.adjust_opinion(nid, "player", -ln.get("goodwill", 0))      # 舊存檔：借出當下加過的那份
            rapport.unnote_shared(w, nid)
            rapport.unnote_exchanges(w, nid, 2)     # 借、討這兩來一往一筆勾銷：不能靠一借一還刷熟
        sore = early and early_sore(w, nid, ln)
        if sore:
            say(w, nid, f"{w.name(nid)}把錢數給你，臉色不大好看：「拿去吧，一文不少。才借出手就來討，怕我跑了不成？」")
        else:
            if not early:
                sim.loan_thanks(w, ln)        # 到了日子才來拿：順順當當還清，這份情才算數
            say(w, nid, f"{w.name(nid)}把錢數給你：「拿去吧，一文不少。」")
    else:
        w.adjust_opinion(nid, "player", -5)
        if early:
            early_sore(w, nid, ln)
            say(w, nid, f"{w.name(nid)}面有難色：「不是說好七天嗎？日子還沒到呢……再寬限幾天。」")
        else:
            say(w, nid, f"{w.name(nid)}面有難色：「再……再寬限幾天。」")


def early_sore(w, nid, ln) -> bool:
    """還沒到期就上門討：對方幾乎一定不痛快（97%），掉多少擲骰。"""
    n = w.npcs[nid]
    if not w.roll(EARLY_SORE_PCT, "react", hi=99):
        return False
    days = w.day - ln.get("opened_day", w.day)
    hit = w.rng.randint(*EARLY_SORE) + (n["traits"].get("pride", 5) - 5) // 2 - days // 3
    w.adjust_opinion(nid, "player", -max(1, hit))
    return True


def can_ease(w, ln) -> bool:
    """借出去的錢快到日子或過了日子，還沒寬限過：可以跟對方說不急。"""
    return ln["lender"] == "player" and ln["status"] == "open" and not ln.get("eased") and w.day >= ln["due_day"] - 1


def h_ease(w, nid, lid):
    ln = w.loans.get(lid)
    if not ln or ln["borrower"] != nid or not can_ease(w, ln):
        return
    ln["eased"] = True
    ln["due_day"] = max(ln["due_day"], w.day) + EASE_DAYS
    sim.loan_thanks(w, ln)
    w.stress(nid, -6)
    say(w, nid, f"{w.name(nid)}鬆了一口氣：{voice(w, nid, 'thanks')}「再五天，五天之內一定湊齊。」")


# ---------------------------------------------------------------- 跟人開口借錢
# 肯不肯借擲骰：交情越淺越難（不到零），對方手頭、性子也算進去。交情淺的就算借到，條件也比較差（期限短，或要利錢）。
# 條件由對方在對話裡說出口：多少、幾天還、要不要利錢；不肯借的人會說為什麼，順口指點錢三爺那條路。
FRIEND_LOAN_DAYS = 7
FRIEND_LOAN_MAX = 50
FRIEND_LOAN_KEEP = 20    # 對方自己手頭至少留這麼多
# 交情（有效層次）→ 肯借的機率打幾折；朋友以上不打折。疏遠、記仇的也還有一點點機會（日常選擇，這一骰下限給到 1%）
LOAN_LEVEL_SCALE = {-3: 0.1, -2: 0.15, -1: 0.25, 0: 0.3, 1: 0.45, 2: 0.65}
SHALLOW_LOAN = {2: 20}   # 不到朋友：最多借多少（其他層次 10 文）
SHALLOW_DAYS = {2: 5}    # 不到朋友、不收利錢的話：幾天就得還（其他層次 3 天）
SHALLOW_INTEREST = {2: 10}   # 不到朋友、要利錢的話：幾成（其他層次 20%），期限照七天
INTEREST_PCT = 30        # 要利錢還是縮短期限：擲骰；貪的人多半要利錢
OVERDUE_SCALE = 0.2      # 外頭有過了期沒還的帳：肯借的機率再打這個折
CN_PCT = {10: "一成", 20: "兩成", 30: "三成"}
QIAN_DAYS, QIAN_DAYS_CN, QIAN_INTEREST = 4, "四", 30
CN_AMT = {50: "五十", 100: "一百"}


def qian_due(amt: int) -> int:
    return int(round(amt * (100 + QIAN_INTEREST) / 100))


def qian_late(amt: int) -> int:
    return max(1, amt // 20)       # 跟 sim.loans_daily 逾期加利息同一個算法


def can_ask_loan(w, nid) -> bool:
    from . import limits

    n = w.npcs[nid]
    if limits.is_child(w, nid) or n.get("bedridden") or w.open_loans(borrower="player", lender=nid):
        return False
    return w.flags.get("_loan_asked", {}).get(nid) != w.day     # 同一個人一天問一次


def friend_loan_amount(w, nid) -> int:
    lv = bonds.effective(w, nid)
    cap = bonds.credit_limit(w, nid) if bonds.can(w, nid, "credit") else SHALLOW_LOAN.get(lv, 10)
    room = min(cap, FRIEND_LOAN_MAX, w.money(nid) - FRIEND_LOAN_KEEP)
    return max(0, room // 10 * 10)


def ask_loan_chance(w, nid) -> float:
    """肯不肯借的機率（%，日常選擇那一類，下限給到 1%）：性子＋對你的態度，再看交情打折；外頭有過期的帳再打折。"""
    pct = behaviors.lend_chance(w, nid, "player")
    if not bonds.can(w, nid, "credit"):
        pct *= LOAN_LEVEL_SCALE.get(max(-3, min(2, bonds.effective(w, nid))), 0.3)
    if any(ln["due_day"] < w.day for ln in w.open_loans(borrower="player")):
        pct *= OVERDUE_SCALE
    return pct


def loan_terms(w, nid) -> tuple[int, int]:
    """(幾天還, 幾成利錢)。朋友以上：七天、不收利錢。交情淺的：擲骰——要利錢（期限照七天），或不收利錢但期限短。"""
    if bonds.can(w, nid, "credit"):
        return FRIEND_LOAN_DAYS, 0
    lv = bonds.effective(w, nid)
    if w.roll(INTEREST_PCT + (w.npcs[nid]["traits"].get("greed", 5) - 5) * 8, "choice"):
        return FRIEND_LOAN_DAYS, SHALLOW_INTEREST.get(lv, 20)
    return SHALLOW_DAYS.get(lv, 3), 0


def qian_hint(w, nid) -> str:
    if nid == "qian" or w.npcs.get("qian", {}).get("status") != "normal":
        return ""
    return (f"「真急著用，賭坊的{w.name('qian')}肯借，五十、一百都行——不過{QIAN_DAYS_CN}天就得連本帶三成利還，"
            f"拖一天還要再加。」")


# 上回跟同一個人借錢晚還了：再開口被拒時，對方說的理由是上回那筆（只換說法，肯不肯借的骰子不變——
# 晚還那幾天的好感早已一天天扣在對方心裡，lend_chance 讀得到）。
LATE_BEFORE = ["{n}擺擺手：「上回借你的錢，說好的日子你拖了{d}天才還。這回就免了吧。」",
               "{n}搖搖頭：「上回那筆，過了日子{d}天我才拿回來。不是我小氣，這回……還是算了。」",
               "{n}嘆了口氣：「上回說好幾天還，結果晚了{d}天。我這點本錢，經不起再等一回。」"]
FORGIVEN_BEFORE = ["{n}擺擺手：「上回那筆我都沒跟你計較了，這回就別再開口了。」"]


def late_before(w, nid) -> tuple[str, int] | None:
    """玩家先前向這個人借的錢，有沒有晚還（或乾脆沒還、對方認了）。回傳 ("late", 晚了幾天) 或 ("forgiven", 0)；沒有就 None。
    只讀已經發生的帳與事實，不改任何狀態。"""
    worst = None
    for ln in w.loans.values():
        if ln["lender"] != nid or ln["borrower"] != "player":
            continue
        if ln["status"] in ("forgiven", "defaulted"):
            return "forgiven", 0
        if ln["status"] != "repaid" or not ln.get("fact"):
            continue
        paid = next((f["day"] for f in w.facts.values() if f["type"] in ("loan_repaid", "debt_paid_by")
                     and ln["fact"] in (f.get("causes") or [])), None)
        if paid is not None and paid > ln["due_day"]:
            d = paid - ln["due_day"]
            worst = max(worst or 0, d)
    return ("late", worst) if worst else None


def h_ask_loan(w, nid, _):
    asked = w.flags.setdefault("_loan_asked", {})
    asked[nid] = w.day
    for k in [k for k, d in asked.items() if d != w.day]:
        del asked[k]
    nm = w.name(nid)
    overdue = any(ln["due_day"] < w.day for ln in w.open_loans(borrower="player"))
    friend = bonds.can(w, nid, "credit")
    amt = friend_loan_amount(w, nid)
    if amt < 10:
        say(w, nid, f"{nm}嘆了口氣：「我自己手頭也緊，實在挪不出來。」" + qian_hint(w, nid))
        return
    if not w.roll(ask_loan_chance(w, nid), "choice", lo=1):
        before = late_before(w, nid)
        if overdue:
            say(w, nid, f"{nm}擺擺手：「你外頭還有過了期沒還的帳吧？先把那頭了了，再來說。」")
        elif before:
            kind, d = before
            pool = LATE_BEFORE if kind == "late" else FORGIVEN_BEFORE
            say(w, nid, T.fill(speech.pick(w, nid, pool), n=nm, d=T.cn_count(d)) + qian_hint(w, nid))
        elif not friend:
            say(w, nid, f"{nm}搖搖頭：「咱們還沒熟到這個份上。等哪天交情夠了，手頭緊再跟我說。」" + qian_hint(w, nid))
        else:
            say(w, nid, f"{nm}猶豫了半天：「這回……真的不方便。你別見怪。」" + qian_hint(w, nid))
        return
    days, interest = loan_terms(w, nid)
    got = w.transfer(nid, "player", amt)
    fid = w.add_fact("loan", {"lender": nid, "borrower": "player"}, place=w.player["location"],
                     data={"amount": got, "due": w.day + days}, secrecy="private", importance=2,
                     known_by=[nid])
    from .player import deed

    deed(w, fid)
    lid = w.add_loan(nid, "player", got, days, interest, fact_id=fid)
    due = w.loans[lid]["due_amount"]
    dn = T.cn_count(days)
    if friend:
        say(w, nid, f"{nm}數了{got}文塞給你：「先拿去用。{dn}天之內還我就成，不收你利錢。過了日子，我可是會來討的。」")
    elif interest:
        say(w, nid, f"{nm}想了想，數了{got}文給你：「咱們交情還淺，醜話說在前頭：{dn}天，"
                    f"要收你{CN_PCT.get(interest, f'{interest}%')}利錢，到時候還我{due}文。」")
    else:
        say(w, nid, f"{nm}猶豫了一下，數了{got}文給你：「利錢就不收了，可咱們不算熟，{dn}天之內就得還我。」")


def h_give_med(w, nid, _):
    n = w.npcs[nid]
    patient = nid if (n.get("bedridden") or n["condition"] != "healthy") else next(
        (f for f in w.family_of(nid) if w.npcs[f].get("bedridden")), nid)
    w.player["inventory"]["medicine"] -= 1
    days = 4 if w.player["background"] == "herbalist" else 3
    w.npcs[patient]["medicine_days"] += days
    w.heal(patient, 5)
    fid = w.add_fact("medicine", {"giver": "player", "receiver": patient}, place=w.player["location"],
                     secrecy="private", importance=3, known_by=[nid, patient])
    from .player import deed

    deed(w, fid)
    say(w, nid, f"{w.name(nid)}捧著那包藥：{voice(w, nid, 'thanks')}")


def h_work(w, nid, _):
    from . import vocation

    from . import market

    vocation.spend_work(w)
    pay = int(w.rng.randint(6, 10) * market.effort(w, "chores"))     # 餓著、身子虛、熬了夜，做得慢，拿得也少
    w.add_money("player", pay)
    w.adjust_opinion(nid, "player", 4)
    chores = talk_spec(w, nid).get("work", "搬東西、打雜")
    market.tell_slip(w, pay)
    sim.beat(w, "action", f"你在{w.name(nid)}那兒幫了一個時辰的忙，{chores}，拿到{pay}文。")
    from .player import footprint

    footprint(w, f"頭一回在{w.name(nid)}那兒幫忙打雜，拿到{pay}文。", key=f"work:{nid}")
    w.player["talking_to"] = None
    sim.advance(w, COST["work"])


def h_buy_med(w, nid, _):
    if w.medicine_stock <= 0:
        say(w, nid, f"{w.name(nid)}搖搖頭：「藥材斷了，得等行商來。」")
        return
    from . import market

    price, why = market.medicine_price(w)
    w.transfer("player", "bai", price)
    w.medicine_stock -= 1
    w.player["inventory"]["medicine"] = w.player["inventory"].get("medicine", 0) + 1
    say(w, nid, f"{w.name(nid)}把幾味藥包成一帖遞給你：{market.price_say(price, why)}「三碗水煎成一碗，一天一次。」")


def h_buy_tools(w, nid, _):
    from . import herbs

    herbs.buy(w, nid)


def h_buy_iron(w, nid, _):
    from . import herbs

    herbs.buy_iron(w, nid)


def h_sell_herbs(w, nid, _):
    from . import herbs

    herbs.sell(w, nid)


def h_doctor_self(w, nid, _):
    w.transfer("player", "bai", sim.DOCTOR_FEE)
    w.heal("player", 25)
    say(w, nid, f"{w.name(nid)}替你敷了藥、正了骨：「年輕人，別逞強。」")


def h_train(w, nid, _):
    from .player import prowess

    before = round(prowess(w), 1)
    w.transfer("player", nid, 10)
    w.player["prowess_n"] += 1
    w.adjust_opinion(nid, "player", 3)
    after = round(prowess(w), 1)
    msg = "你覺得出拳比以前穩了。" if after - before >= 0.3 else "練到後來，你覺得自己好像卡在某個地方，怎麼都過不去。"
    sim.beat(w, "action", f"{w.name('tie')}讓你扎馬步、打木樁，一個時辰下來，汗水濕透了衣裳。{msg}")
    w.player["talking_to"] = None
    sim.advance(w, COST["train"])


def h_borrow(w, nid, amt):
    amt = int(amt)
    got = w.transfer("qian", "player", amt)
    fid = w.add_fact("loan", {"lender": "qian", "borrower": "player"}, place="den",
                     data={"amount": got, "due": w.day + 4}, secrecy="private", importance=3, known_by=["qian", "liu6"])
    from .player import deed

    deed(w, fid)
    w.add_loan("qian", "player", got, QIAN_DAYS, QIAN_INTEREST, fact_id=fid)
    say(w, nid, f"{w.name(nid)}笑瞇瞇地把錢推給你：「{QIAN_DAYS_CN}天後，連本帶利{w.loans[f'L{w.loan_seq}']['due_amount']}文。"
                f"晚一天，加{qian_late(got)}文。我的規矩，你懂的。」")


def h_repay_own(w, nid, lid):
    ln = w.loans.get(lid)
    if ln and ln["status"] == "open" and ln["borrower"] == "player" and w.money("player") >= ln["due_amount"]:
        from .player import deed

        late = w.day > ln["due_day"]
        deed(w, sim.repay(w, ln))
        if nid == "qian":
            say(w, nid, f"{w.name(nid)}：「好說，好說。下次再來。」")
        elif late:
            say(w, nid, f"{w.name(nid)}把錢收下：「總算還了。下回可別再拖。」")
        else:
            w.adjust_opinion(nid, "player", int(round(3 * sim.loan_repeat_factor(w, ln))))   # 反覆借還：一次比一次淡
            say(w, nid, f"{w.name(nid)}把錢收下，點點頭：「有借有還，再借不難。」")


def h_pay_for(w, nid, lid):
    ln = w.loans.get(lid)
    if not ln or ln["status"] != "open" or w.money("player") < ln["due_amount"]:
        return
    fid = sim.repay(w, ln, payer="player")
    from .player import deed

    deed(w, fid)
    say(w, nid, f"{w.name(nid)}挑了挑眉：「替{w.name(ln['borrower'])}還？有意思。」他把帳本上那一行劃掉了。")


def h_bribe_release(w, nid, jid):
    j = w.npcs.get(jid)
    if not j or j["status"] != "jailed":
        return
    if w.roll(w.npcs[office.deputy(w)]["traits"]["greed"] * 9, "risk"):
        w.transfer("player", office.deputy(w), 30)
        j["status"] = "normal"
        j["jail_until"] = 0
        fid = w.add_fact("bribe", {"briber": "player", "guard": office.deputy(w), "prisoner": jid}, place="yamen",
                         secrecy="secret", importance=3, known_by=[office.deputy(w), jid])
        from .player import deed

        deed(w, fid)
        w.adjust_opinion(jid, "player", 30)
        say(w, nid, f"{w.name(nid)}把錢收進袖子：「趁捕頭不在……快點。」")
    else:
        say(w, nid, f"{w.name(nid)}縮了縮脖子：「你、你想害死我啊？捕頭盯著呢。」")
        w.adjust_opinion(office.captain(w), "player", -5)


def h_bail(w, nid, jid):
    j = w.npcs.get(jid)
    if not j or j["status"] != "jailed":
        return
    w.transfer("player", office.captain(w), 50)
    j["status"] = "normal"
    j["jail_until"] = 0
    fid = w.add_fact("release", {"who": jid}, place="yamen", importance=2, known_by=[jid, office.captain(w)])
    w.adjust_opinion(jid, "player", 35)
    say(w, nid, f"{w.name(nid)}收了錢，開了木柵：「既然有人作保，就先放你出去。」")


def h_accuse(w, nid, arg):
    report_id, _, ref = arg.partition(":")
    accuse.accuse(w, nid, report_id, ref)


def h_promise(w, nid, kind):
    promises.make(w, nid, kind)


def h_fortune(w, nid, _):
    w.transfer("player", nid, 5)
    pool = []
    for fid, info in w.npcs[nid]["knows"].items():
        f = w.facts.get(fid)
        if f and f["secrecy"] in ("secret", "private") and fid not in w.player["knows"] and f["type"] in T.FORTUNE:
            pool.append(f)
    # 半仙耳朵尖：鎮上的秘密他知道的比他承認的多
    for f in w.facts.values():
        if f["secrecy"] == "secret" and f["truth"] and f["type"] in T.FORTUNE and f["id"] not in w.player["knows"]:
            pool.append(f)
    line = T.FORTUNE[w.rng.choice(pool)["type"]] if pool else T.FORTUNE["default"]
    say(w, nid, f"{w.name(nid)}掐著指頭唸唸有詞，半晌才睜開眼：「{line}」")


def h_alms(w, nid, _):
    w.transfer("player", nid, 5)
    w.adjust_opinion(nid, "player", 15)
    say(w, nid, f"{w.name(nid)}：{voice(w, nid, 'thanks')}")
    # 瞎眼張的規矩：一口飯換一句話——他會挑一件你還不知道的事說（連平常不外傳的也可能）
    opts = worth_telling(w, nid, behaviors.shareable(w, nid, "player"))
    if not opts:
        n = w.npcs[nid]
        saved = n["opinions"].get("player", 0)
        n["opinions"]["player"] = max(saved, 60)
        opts = worth_telling(w, nid, behaviors.shareable(w, nid, "player"))
        n["opinions"]["player"] = saved
    fid = w.pick_weighted(opts)
    if fid:
        shared = behaviors.tell(w, nid, "player", fid)
        f = w.facts[shared]
        note_told(w, nid, speech.story_key(f))     # 之後再講到這件事，知道是今天才講過
        how = "嘆了口氣" if nid in f["roles"].values() else "側著頭，壓低聲音"   # 拿自己的事抵一口飯，就不必耳語了
        say(w, nid, f"{w.name(nid)}{how}：「{speech.spoken(w, f, speaker=nid, owner=nid)}。」")
        speech.note_said(w, nid, f)                # 說了這筆失竊是誰拿的：同一段對話之後不改口（措辭記性）
    else:
        say(w, nid, f"{w.name(nid)}想了半天：「最近……倒是安靜得很。」")


HANDLERS = {
    "chat": h_chat, "ask_news": h_ask_news, "ask_about": h_ask_about, "ask_self": h_ask_self, "tell": h_tell,
    "give": h_give, "lend": h_lend, "collect": h_collect, "ease": h_ease, "give_med": h_give_med, "work": h_work,
    "buy_med": h_buy_med, "buy_tools": h_buy_tools, "sell_herbs": h_sell_herbs, "buy_iron": h_buy_iron, "doctor_self": h_doctor_self, "train": h_train, "borrow": h_borrow, "ask_loan": h_ask_loan,
    "repay_own": h_repay_own, "pay_for": h_pay_for, "bribe_release": h_bribe_release, "bail": h_bail,
    "accuse": h_accuse, "accused": h_accuse, "promise": h_promise, "fortune": h_fortune, "alms": h_alms,
}


def _informant_handlers():
    from . import informant

    HANDLERS.update({"who_knows": informant.h_who_knows, "seen": informant.h_seen, "seen_paid": informant.h_seen_paid,
                     "entrust": informant.h_watch, "entrust_news": informant.h_watch_news})


_informant_handlers()
