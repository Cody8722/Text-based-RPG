"""玩家：開局、可做的事、做了之後世界怎麼變。

動作清單永遠由伺服器依當下 state 產生，前端只能回傳清單裡的 id——
前端（或任何 LLM）無法憑空發明一個動作，也無法讓顯示文字跟實際行為對不上。
"""

from __future__ import annotations

from . import office
import math

from . import act, behaviors, bonds, dialogue, herbs, market, night, outcomes, privshop, rapport, reactions, routes, trails, scene, scenery, sim, speech, street, townmap, views, vocation
from .content import text as T
from .content.locations import LOCATIONS, NIGHT_PERIODS, scene_touch_pool
from .world import COST, PERIODS_PER_DAY, TICKS_PER_DAY, TICKS_PER_PERIOD, World

BACKGROUNDS = {
    "scholar": {"name": "落魄書生", "money": 40, "prowess": 3.0,
                "desc": "讀過幾年書，考場失意，盤纏所剩無幾。識字、會寫信，說話客氣，打聽事情比別人順利一些。"},
    "escort": {"name": "退役鏢師", "money": 55, "prowess": 6.5,
               "desc": "走了十年鏢，身上有幾道疤，拳腳比一般人硬。不太會說話，但沒人敢隨便惹你。"},
    "peddler": {"name": "走街貨郎", "money": 75, "prowess": 4.0,
                "desc": "挑著擔子走遍各鄉各鎮，耳朵尖、嘴巴甜，最會在人堆裡聽到不該聽的事。"},
    "herbalist": {"name": "遊方郎中", "money": 45, "prowess": 4.0,
                  "desc": "略懂醫術，背著一個藥箱四處行醫。看得出人的病，藥材在你手裡能多撐幾天。"},
    "heir": {"name": "離家的少爺", "money": 130, "prowess": 3.0,
             "desc": "跟家裡大吵一架之後跑了出來，帶出來的盤纏比一般旅人寬裕些，卻不太知道一碗麵多少錢、錢花得也快。",
             "upkeep": (3, 7)},   # 吃不慣粗茶淡飯：頭七天每天多花這麼多（market.daily_cost）；錢多也容易被盯上
    "drifter": {"name": "流浪漢", "money": 15, "prowess": 5.0,
                "desc": "沒有家，也沒有要去的地方。在哪裡都睡得著，街頭巷尾的人反而跟你比較親。"},
}

INN_PRICE = 12
TEMPLE_THEFT_PCT = 35   # 睡廟簷下、身邊有手腳不乾淨的人時，錢袋被摸走的機率（只剩老實人時是違規冒險那一類的下限 1%）
DRINK_PRICE = 5


def new_player(w: World, background: str | None) -> dict:
    bg = background if background in BACKGROUNDS else "drifter"
    b = BACKGROUNDS[bg]
    return {
        "background": bg,
        "bg_name": b["name"],
        "money": b["money"],
        "health": 100,
        "base_prowess": b["prowess"],
        "prowess_n": 0,
        "location": "gate",
        "knows": {},
        "deeds": [],
        "inventory": {"medicine": 0},
        "talking_to": None,
        "met": [],
        "last_seen": {},
        "lodging_until": 0,
        "jailed_until": 0,
        "hungry_days": 0,
        "chatted": {},
        "asked_self": {},
        "commented": [],
        "turn": 0,
    }


def offer_backgrounds(rng, k: int = 3) -> list[str]:
    keys = list(BACKGROUNDS)
    rng.shuffle(keys)
    return keys[:k]


def prowess(w: World) -> float:
    p = w.player
    base = min(9.5, p["base_prowess"] + p.get("prowess_bonus", 0))
    return 10 - (10 - base) * math.exp(-0.25 * p["prowess_n"])


def jailed(w: World) -> bool:
    return w.player.get("jailed_until", 0) >= w.day


def footprint(w: World, text: str, key: str | None = None):
    """足跡頁的一筆：玩家自己做過、值得記下的事（頭一回擺攤、跟誰熟了……）。
    這只是玩家這一側的履歷，不是世界的事實，不會被任何人讀到、也不影響規則。key 有給的話只記第一次。"""
    p = w.player
    if key:
        firsts = p.setdefault("firsts", [])
        if key in firsts:
            return
        firsts.append(key)
    p.setdefault("footprints", []).append({"day": w.day, "turn": p["turn"], "text": text})


def deed(w: World, fid: str):
    w.player["deeds"].append(fid)
    if fid not in w.player["knows"]:
        w.player["knows"][fid] = {"day": w.day, "src": "self"}
    from . import promises

    promises.on_deed(w, fid)


# ---------------- 可做的事 ----------------
def act_(aid, label, group, hint=None):
    d = {"id": aid, "label": label, "group": group}
    if hint:
        d["hint"] = hint
    return d


# ---------------- 每個動作要花多久（顯示在按鈕上） ----------------
FIXED_TICKS = {"move": COST["move"], "look": COST["look"], "wait": COST["wait"], "notices": COST["notices"],
               "drink": COST["drink"], "gamble": COST["gamble"], "privwine": COST["drink"], "privbet": COST["gamble"], "trailask": COST["look"], "trace": COST["look"], "lostfind": COST["look"], "steal": COST["steal"], "work_dock": COST["work"],
               "talk": COST["talk"], "do_opt": COST["act"], "diagnose": COST["act"], "cure": COST["act"],
               "shoptalk": COST["talk"], "stall": COST["work"], "tired": 0, "eat": COST["eat"],
               "eat_credit": COST["eat"], "pay_tab": 0, "gruel": COST["work"], "convoy": COST["work"],
               "alms_gruel": COST["eat"], "no_room": 0, "stall_closed": 0,
               "gather": herbs.GATHER_TICKS, "cut_wood": herbs.WOOD_TICKS, "make_tools": herbs.MAKE_TICKS, "gather_no_tool": 0, "gather_late": 0, "stall_empty": 0}
TALK_TICKS = {"end_talk": 0, "accused": 0, "work": COST["work"], "train": COST["train"]}
# 分岔現場的選擇：多半是當下一句話、一個動作（片刻都不到）；陪人坐坐、去人家吃飯才花時間（bonds.resolve）。
# 被打昏、被押走是世界決定的被迫長時段，事先標不出來（playcheck 另外算）。
PEND_TICKS = {"comfort": 3, "accept": 4}
GATE_TICKS = {"plead": 1, "climb": 2, "bribe": 1, "lodge": 1}   # 深夜在關著的坊門前：說情、翻牆、塞錢、求借宿（night.py）


def action_ticks(aid: str, w: World | None = None):
    """這個動作大約要花幾格時間；睡覺、坐牢這種一次跳很久的回傳字串；不花時間的回傳 0；不是真動作的回傳 None。

    走去別的地方要看路程：給了 w 就照玩家現在的位置算（townmap.move_ticks），沒給就是沒有地圖時的一步。"""
    kind = aid.split(":")[0]
    if kind == "move" and w is not None:
        return townmap.move_ticks(w, w.player.get("location"), aid.partition(":")[2])
    if kind == "walk_on" and w is not None and w.player.get("walk"):
        return townmap.move_ticks(w, w.player.get("location"), w.player["walk"]["hops"][0])
    if kind == "walk_stop":
        return 0
    if kind in ("rest_inn", "sleep_temple", "sleep_rough", "sleep_lodged"):
        return "sleep"
    if kind == "jail_wait":
        return "day"
    if kind == "pend":
        sub = aid.partition(":")[2]
        pd = w.pending if w is not None else None
        if pd and pd.get("kind") == "ward_gate" and sub in GATE_TICKS:
            if sub == "lodge":
                return GATE_TICKS[sub]      # 敲門求借宿：只花敲門的片刻，睡覺是另一個按鈕
            # 過了坊門就接著走完這一段路：按鈕標的是整段
            return GATE_TICKS[sub] + townmap.move_ticks(w, w.player.get("location"), pd["dest"])
        return PEND_TICKS.get(sub, 0)
    if kind == "jail_bribe":
        return 0          # 塞了錢，木柵當場就開
    if kind in FIXED_TICKS:
        return FIXED_TICKS[kind]
    if kind in dialogue.TALK_KINDS:
        return TALK_TICKS.get(kind, COST["talk"])
    return None


def time_label(ticks) -> str | None:
    """格數 → 玩家看得懂的說法（一個時辰 TICKS_PER_PERIOD 格）。"""
    if ticks == "sleep":
        return "睡到天亮"
    if ticks == "day":
        return "一整天"
    if not ticks:
        return None
    if ticks >= TICKS_PER_PERIOD:
        n = round(ticks / TICKS_PER_PERIOD)
        return f"{T.cn_count(n)}個時辰"
    return {1: "片刻", 2: "小半個時辰", 3: "半個時辰"}.get(ticks, "大半個時辰")


DAWN_NOTE = "做完天就亮了"


def shown_time(w: World, aid: str) -> str | None:
    """按鈕上標的時間：深夜裡會做到天亮的動作，先說清楚（不然像是一下子跳到隔天）。"""
    ticks = action_ticks(aid, w)
    label = time_label(ticks)
    if label and isinstance(ticks, int) and w.period in NIGHT_PERIODS and \
            w.clock % TICKS_PER_DAY + ticks >= TICKS_PER_DAY:
        return f"{label}，{DAWN_NOTE}"
    return label


def awake_word(w: World) -> str | None:
    """熬夜的樣子：昨夜沒睡（清晨結算過），或是深夜了還沒睡。如實顯示在身子狀況旁邊。"""
    p = w.player
    n = p.get("sleepless", 0)
    if n >= 2:
        return "連著熬了幾夜，腳步發飄"
    if n == 1:
        return "一夜沒睡，眼皮發沉"
    if w.period == max(NIGHT_PERIODS) and p.get("slept_for") != w.day + 1 and p.get("arrived", True):
        return "夜深了，該歇了"
    return None


def period_progress(w: World) -> str:
    """這個時辰過了多少：剛到、過了一半、快過去了。"""
    into = w.clock % TICKS_PER_PERIOD
    return "剛到" if into < TICKS_PER_PERIOD / 3 else "過了一半" if into < TICKS_PER_PERIOD * 2 / 3 else "快過去了"


NIGHT_VENUES = {"tavern", "inn", "den"}   # 夜裡本來就開著、有人醒著的地方
DEEP_NIGHT = 5
NIGHT_HOME_ACTIVITY = ["關了門，在裡頭收拾", "點著一盞小燈，準備歇下"]


def asleep(w: World, nid: str) -> bool:
    """深夜待在自己家（家就是店面、攤位的人也一樣）的人已經睡了：看得到，叫不起來聊天。"""
    n = w.npcs[nid]
    return (w.period == DEEP_NIGHT and n["status"] == "normal" and n["location"] == sim.bed(n)
            and n["location"] not in NIGHT_VENUES)


def closed_up(w: World, nid: str) -> bool:
    """入夜以後還待在自己店面、攤位的人：生意收了，不是還在做買賣。"""
    n = w.npcs[nid]
    return (w.period in NIGHT_PERIODS and n["status"] == "normal" and n["location"] == n.get("home")
            and n["location"] not in NIGHT_VENUES)


def available_actions(w: World, promote: bool = True) -> list[dict]:
    """promote：自由行動對上了選單上本來就有的事（幹活、吃飯……），把那幾個動作移到最上面當「你想做的是哪一個？」。"""
    out = _available_actions(w)
    picks = [o["action"] for o in (w.flags.get("_do_opts") or []) if o.get("action")] if promote else []
    if not picks:
        return out
    lifted = [dict(a, group="clarify") for x in picks for a in out if a["id"] == x]
    return lifted + [a for a in out if a["id"] not in picks]


def _available_actions(w: World) -> list[dict]:
    p = w.player
    if w.pending:
        return pending_actions(w)
    if jailed(w):
        out = [act_("jail_wait", "在拘房裡熬過這一天", "here")]
        if w.free(office.deputy(w)) and p["money"] >= 30:
            out.append(act_("jail_bribe", "偷偷塞三十文給看守的衙役", "here"))
        return out
    clarify = [act_("do_opt:%d" % i, o["label"], "clarify") for i, o in act.live_options(w)]
    if p.get("talking_to"):
        nid = p["talking_to"]
        if nid in w.npcs and (w.free(nid) and w.npcs[nid]["location"] == p["location"] or
                              w.npcs[nid]["status"] == "jailed" and p["location"] == "yamen"):
            return clarify + dialogue.talk_actions(w, nid) + vocation.actions_for(w, [nid], talking=True)
        p["talking_to"] = None
    loc = p["location"]
    out = list(clarify)
    for nid in w.present_npcs(loc):
        name = w.name(nid) if nid in p["met"] else w.npcs[nid]["role"]
        if asleep(w, nid):
            out.append(act_(f"asleep:{nid}", f"{name}（睡著了）", "people", hint="info"))
        else:
            out.append(act_(f"talk:{nid}", name, "people"))
    out += vocation.actions_for(w, w.present_npcs(loc))
    if loc == "yamen":
        for nid, n in w.npcs.items():
            if n["status"] == "jailed":
                # 叫法照玩家認得的：見過或聽過名字才叫名字，不然只說是關著的哪種人（「認得」規則）
                who = w.name(nid) if nid in p["met"] or nid in T.heard_names(w) else f"關著的{n['role']}"
                out.append(act_(f"talk:{nid}", f"隔著木柵跟{who}說話", "people"))
    out += routes.walk_actions(w, act_)
    for nb in townmap.neighbors(w, loc):
        opens = LOCATIONS[nb].get("open")
        if opens and w.period not in opens:
            out.append(act_(f"move:{nb}", f"{LOCATIONS[nb]['name']}（門還關著）", "move", hint="closed"))
        else:
            out.append(act_(f"move:{nb}", LOCATIONS[nb]["name"], "move"))
    out.append(act_("look", "四處看看", "here"))
    out.append(act_("wait", "待一會兒，看看會發生什麼", "here"))
    if loc == "dock" and w.period not in NIGHT_PERIODS and vocation.can_work(w):
        out.append(act_("work_dock", "到碼頭扛貨賺點錢", "here"))
    out += vocation.work_actions(w)
    out += herbs.actions(w)
    out += herbs.make_actions(w)
    if loc == "tavern" and p["money"] >= DRINK_PRICE:
        out.append(act_("drink", f"要一壺酒，坐著聽人聊天（{DRINK_PRICE}文）", "here"))
    if loc == "den" and w.period in (3, 4, 5):
        for bet in (10, 30):
            if p["money"] >= bet:
                out.append(act_(f"gamble:{bet}", f"下注{bet}文", "here"))
    out += privshop_actions(w)
    out += trace_actions(w)
    from . import lost

    out += lost.help_actions(w, act_)
    meal = market.meal_price(w)
    if p.get("hungry_days") and p["money"] >= meal and loc in EAT_PLACES and (
            loc != "market" or w.period not in NIGHT_PERIODS):
        out.append(act_("eat", f"{EAT_PLACES[loc]}（{meal}文）", "here"))
    out += market.poverty_actions(w)
    out += sleep_actions(w)
    if loc == "gate":
        out.append(act_("notices", "看看告示牌上貼了什麼", "here"))
    if p["money"] < 40 and p.get("watched", {}).get(loc, -1) < w.clock and steal_victim(w, loc):
        out.append(act_("steal", "趁人不注意，摸點錢", "here", hint="risky"))
    carried = carried_words(w)
    if carried:
        out.append(act_("inventory", "身上帶著" + "、".join(carried), "self", hint="info"))
    return out


def carried_words(w: World) -> list[str]:
    p = w.player
    out = [f"{p['inventory']['medicine']}帖藥"] if p["inventory"].get("medicine", 0) > 0 else []
    return out + herbs.carried_words(w)


# 睡到一半被身邊的事吵醒：入睡那句換成沒寫到天亮的版本，再交代被吵醒（只影響措辭，用文字專用亂數）
SLEEP_CUT = ["你找了個地方躺下，沒多久就睡著了。",
             "你合上眼，迷迷糊糊睡了過去。",
             "你翻了個身躺好，很快就睡沉了。"]
WOKEN = ["天還黑著，一陣吵嚷把你驚醒了。",
         "睡到半夜，近處的動靜把你吵醒了。",
         "夜還深，你被一陣人聲驚醒，揉著眼睛坐了起來。"]

# 沒錢住店時，夜裡在別處將就一晚怎麼說（預設是找個屋簷底下）
ROUGH_SPOTS = {
    "inn": ("在客棧門外的長凳上將就一夜", "掌櫃收了門板，你在門外的長凳上蜷著，聽著裡頭的鼾聲，迷迷糊糊熬到天亮。"),
    "street": ("找個屋簷底下將就一夜", "你在街邊一處屋簷下坐著，裹緊了衣服，打了幾個盹，天就亮了。"),
    "market": ("在收了攤的木架底下將就一夜", "你鑽到空攤子的木架底下躺著，地上又潮又硬，半睡半醒地熬到天亮。"),
    "dock": ("在河埠頭的貨棚底下將就一夜", "你在貨棚底下找了堆麻包靠著，河風一陣一陣吹過來，迷迷糊糊熬到天亮。"),
    "alley": ("在巷子裡避風的牆角將就一夜", "你縮在巷子裡避風的牆角，聽著遠處的梆子聲，迷迷糊糊熬到天亮。"),
    "gate": ("在城門洞裡將就一夜", "你靠在城門洞的牆邊，守夜的人看了你一眼，沒說什麼。你打著盹熬到天亮。"),
}
ROUGH_DEFAULT = ("出門找個屋簷底下將就一夜", "你出了門，找了個避風的屋簷底下坐著，裹緊衣服，迷迷糊糊熬到天亮。")


def lodged_here(w: World) -> str | None:
    """今晚在這裡借到了地鋪（關在坊門外求來的，錢已經給了）：回傳主人家；主人家不在了、過了夜就不算。"""
    p = w.player
    rec = p.get("lodged")
    if not rec or rec.get("day") != w.day or w.period not in NIGHT_PERIODS or rec.get("place") != p["location"]:
        return None
    host = rec.get("host")
    n = w.npcs.get(host)
    if not n or n["status"] != "normal" or n.get("location") != rec["place"]:
        return None
    return host


def sleep_actions(w: World) -> list[dict]:
    """在哪裡睡：住得起店就住店；土地廟的屋簷下不收錢；入夜以後，在哪兒都找得到地方將就一夜。
    住不起店也要看得出為什麼（掌櫃報的價、你身上有多少），並指出哪裡不收錢。

    睡覺只在入夜、深夜出現，一覺睡到清晨（最多兩個時辰）；白天不能「睡到天亮」，不然會整整跳過一天。"""
    p = w.player
    if w.period not in NIGHT_PERIODS:
        return []
    loc = p["location"]
    out = []
    inn = market.inn_price(w)
    if loc == "inn":
        if p["money"] >= inn:
            out.append(act_("rest_inn", f"要一間房，睡到天亮（{inn}文）", "here"))
        else:
            out.append(act_("no_room", f"一間房要{inn}文，你身上只有{p['money']}文。土地廟的屋簷下不收錢", "here",
                            hint="info"))
    lodged = lodged_here(w)
    if lodged:
        out.append(act_("sleep_lodged", f"在{T.seen_name(w, lodged)}那裡打地鋪，睡到天亮（錢已經給過了）", "here"))
    if loc == "temple":
        out.append(act_("sleep_temple", "在廟簷下將就睡一晚", "here"))
    elif not (loc == "inn" and p["money"] >= inn):
        out.append(act_("sleep_rough", ROUGH_SPOTS.get(loc, ROUGH_DEFAULT)[0], "here"))
    return out


def pending_actions(w: World) -> list[dict]:
    pd = w.pending
    p = w.player
    out = []
    if pd["kind"] == "beating":
        out.append(act_("pend:stop", scene.stop_label(w, pd), "pending"))
        ln = w.loans.get(pd.get("loan")) if pd.get("loan") else None
        if ln and ln["status"] == "open" and p["money"] >= ln["due_amount"]:
            out.append(act_("pend:pay", f"替{scene.again(w, pd['victim'])}把債還了（{ln['due_amount']}文）", "pending"))
        out.append(act_("pend:talk", "上前好言相勸", "pending"))
        out.append(act_("pend:watch", scene.watch_label(w, pd), "pending"))
    elif pd["kind"] == "theft_seen":
        out.append(act_("pend:shout", "大喊一聲，當場揭穿", "pending"))
        out.append(act_("pend:silent", "裝作沒看見", "pending"))
    elif pd["kind"] == "quarrel":
        back_a, back_b = scene.quarrel_labels(w, pd)
        out.append(act_("pend:talk", "上前勸開", "pending"))
        out.append(act_("pend:back_a", back_a, "pending"))
        out.append(act_("pend:back_b", back_b, "pending"))
        out.append(act_("pend:watch", "在一旁看著", "pending"))
    elif pd["kind"] == "thief_run":
        out.append(act_("pend:catch", scene.catch_label(w, pd), "pending"))
        out.append(act_("pend:shout", "跟著大喊，招呼旁人一起攔", "pending"))
        out.append(act_("pend:watch", "讓到一旁", "pending"))
    elif pd["kind"] == "collapse":
        out.append(act_("pend:help", scene.help_label(w, pd), "pending"))
        out.append(act_("pend:watch", "看看旁人怎麼辦", "pending"))
    elif pd["kind"] == "ward_gate":
        out.append(act_("pend:plead", "敲門，跟守坊門的說說情", "pending"))
        if gate_keeper(w, pd) and p["money"] >= night.BRIBE:
            out.append(act_("pend:bribe", f"從門縫塞{night.BRIBE}文給守坊門的，求他開門", "pending"))
        out.append(act_("pend:climb", "趁黑翻牆過去", "pending"))
        host = lodge_host(w, pd)
        if host and p["money"] >= night.LODGE_PRICE:
            out.append(act_("pend:lodge", f"不過去了，就近敲門求{T.seen_name(w, host)}借宿一晚（說好給{night.LODGE_PRICE}文）", "pending"))
        out.append(act_("pend:leave", "算了，掉頭回去", "pending"))
    elif pd["kind"] == "player_threat":
        ln = w.loans.get(pd["loan"])
        if ln and p["money"] >= ln["due_amount"]:
            out.append(act_("pend:pay", f"把錢還了（{ln['due_amount']}文）", "pending"))
        elif p["money"] > 0:
            out.append(act_("pend:partial", f"把身上的{p['money']}文掏出來，先還一部分", "pending"))
        out.append(act_("pend:beg", "求他再寬限幾天", "pending"))
        out.append(act_("pend:fight", "跟他動手", "pending"))
    else:
        out += bonds.pending_actions(w, pd, act_)
    return out


# ---------------- 執行 ----------------
class ActionError(Exception):
    pass


def see_faces(w: World):
    """在場的人看見玩家的臉：之前只記得這張臉的事，現在知道是誰了。"""
    loc = w.player["location"]
    for nid in w.present_npcs(loc) if loc else []:
        for fid in views.recognize(w, nid, "player"):
            reactions.on_learn_act(w, nid, fid, "self")


def perform(w: World, action_id: str, text: str | None = None, llm=None) -> list[dict]:
    """玩家做一件事。回傳這一回合的所有片段（beats）。"""
    w.feed = []
    valid = {a["id"] for a in available_actions(w)}
    from . import tags

    tags.reset(w)            # 句子標籤的來源紀錄從這個動作開始記（選單上的叫法不算進來）
    if action_id == "say":
        if not w.player.get("talking_to"):
            raise ActionError("現在沒有在跟誰說話")
    elif action_id == "do":
        if w.pending:
            raise ActionError("先處理眼前的事")
        if not (text or "").strip():
            raise ActionError("想做什麼？寫下來吧")
    elif action_id.startswith("goto:"):
        hops = routes.plan_for(w, action_id)     # 自動走的目的地另有一份清單（walk_targets），不在主選單裡
        if not hops:
            raise ActionError(f"現在不能這麼走：{action_id}")
    elif action_id not in valid:
        raise ActionError(f"現在不能這麼做：{action_id}")
    w.player["turn"] += 1
    kind, _, arg = action_id.partition(":")
    if kind not in ("do", "do_opt"):
        # 「你想做的是哪一個？」只回答上一句自由行動；做了別的事，這些選項就過期了
        w.flags.pop("_do_opts", None)
    p = w.player
    partner = p.get("talking_to")   # 這一回合開始時正在說話的人：談話結束了，你還是感覺得到他剛才的態度
    # 這一步牽涉到的人，以及你自己知道的「你剛才做了什麼」（人物頁寫交情變化的原因用）
    involved = bonds.involved_in(w.pending) if kind == "pend" else ({arg} if kind == "talk" else set())
    why = bonds.why_of(action_id)
    shared = bonds.shared_targets(w, action_id, partner)   # 真的一起經歷了一件事的人（不是光聊天）
    see_faces(w)
    start = w.clock
    warned = night.dusk_before(w, action_id)     # 坊門快上閂了：在動手之前說（會跨過上閂那一刻也先說）
    if kind not in ("goto", "walk_on", "pend"):
        routes.stop(w)                  # 做了別的事（或喊停）：自動走就停了
    if kind == "goto":
        routes.step(w, hops)
    elif kind == "walk_on":
        routes.step(w)
    elif kind == "walk_stop":
        sim.beat(w, "system", "你停下腳步，不往前走了。")
    elif kind == "do":
        act.do(w, text or "", llm)
    elif kind == "do_opt":
        act.choose_option(w, int(arg))
    elif kind == "pend":
        resolve_pending(w, arg)
    elif kind == "move":
        do_move(w, arg)
    elif kind == "talk":
        dialogue.start_talk(w, arg)
    elif kind in ("diagnose", "cure", "shoptalk", "stall", "tired"):
        vocation.do(w, kind, arg)
    elif kind == "gather":
        herbs.gather(w)
    elif kind == "cut_wood":
        herbs.cut_wood(w)
    elif kind == "make_tools":
        herbs.make(w)
    elif kind in ("gather_no_tool", "gather_late", "stall_empty"):
        sim.beat(w, "system", next(a["label"] for a in available_actions(w, promote=False) if a["id"] == action_id) + "。")
    elif kind in dialogue.TALK_KINDS or action_id == "say":
        dialogue.do_talk(w, action_id, text)
    elif kind == "look":
        do_look(w)
    elif kind == "wait":
        # 等的時候看見什麼，照眼前的樣子寫（沒人就不寫「看著來來往往的人」）
        st = scenery.state(w, w.player["location"])
        sim.beat(w, "action", speech.pick(w, "_wait", scenery.choose(WAIT_TEXT, st)))
        sim.advance(w, COST["wait"])
    elif kind == "work_dock":
        do_work_dock(w)
    elif kind == "drink":
        do_drink(w)
    elif kind == "eat":
        do_eat(w)
    elif kind == "eat_credit":
        market.eat_credit(w, arg)
    elif kind == "pay_tab":
        market.pay_tab(w, arg)
    elif kind == "gruel":
        market.gruel(w)
    elif kind == "convoy":
        market.convoy(w)
    elif kind == "gamble":
        do_gamble(w, int(arg))
    elif kind == "trailask":
        do_trailask(w, arg)
    elif kind == "trace":
        do_trace(w, arg)
    elif kind == "lostfind":
        from . import lost

        lost.player_help(w, arg)
        sim.advance(w, COST["look"])
    elif kind == "privwine":
        do_privwine(w)
    elif kind == "privbet":
        do_privbet(w, int(arg))
    elif kind == "rest_inn":
        do_sleep(w, inn=True)
    elif kind == "sleep_temple":
        do_sleep(w, inn=False)
    elif kind == "sleep_rough":
        do_sleep(w, inn=False, rough=True)
    elif kind == "sleep_lodged":
        do_sleep(w, inn=False, host=lodged_here(w))
    elif kind == "alms_gruel":
        market.alms_gruel(w)
    elif kind == "notices":
        do_notices(w)
    elif kind == "steal":
        do_steal(w)
    elif kind == "jail_wait":
        jail_day(w)
    elif kind == "jail_bribe":
        w.transfer("player", office.deputy(w), 30)
        p["jailed_until"] = 0
        fid = w.add_fact("bribe", {"briber": "player", "guard": office.deputy(w), "prisoner": "player"}, place="yamen",
                         secrecy="secret", importance=3, known_by=[office.deputy(w)])
        deed(w, fid)
        sim.beat(w, "action", f"{T.seen_name(w, 'xiaoli')}左右看了看，把錢收進袖子裡，悄悄拉開了木柵：「快走，就當我沒看見。」")
    elif kind == "inventory":
        sim.beat(w, "system", "你身上有" + ("、".join(carried_words(w)) or "什麼也沒有") + "。")
    night.dusk_after(w, action_id, start, warned)  # 做的時候坊門上了閂：照實交代
    see_faces(w)
    partners = {x for x in (partner, p.get("talking_to")) if x} | involved
    for nid in shared:
        rapport.note_shared(w, nid)
    after_action(w)
    # 先寫完這一步裡感覺到的態度變化，再寫對方離開：人走了，下一行不該還有他的臉色、台詞
    rapport.after_action(w, partners, why=why)
    partner_left(w)
    if w.pending and sim.pending_gone(w):
        # 等你決定的那件事，當事人已經被抓走、死了或跑了（敘事裡已經看到）：這件事沒得管了
        w.pending = None
    return list(w.feed)


def _seen_gone(w: World, nid: str) -> bool:
    """這一步的敘事裡，玩家已經親眼看到這個人被帶走、倒下或跑了。"""
    for b in w.feed:
        f = w.facts.get(b.get("fid")) if b.get("fid") else None
        if f and f["type"] in GONE_TYPES and nid in (f["roles"].get("suspect"), f["roles"].get("who")):
            return True
    return False


GONE_TYPES = ("arrest", "death", "fled")


def partner_left(w: World):
    """正在說話的人不在了：照實寫一句他走了；已經親眼看到他被帶走的，就不再說「先走了」。
    這個片段帶 gone=nid（不進前端），playcheck 用它檢查人走了以後同一步不再出場。"""
    p = w.player
    nid = p.get("talking_to")
    if not nid or nid not in w.npcs:
        return
    n = w.npcs[nid]
    here = (n["status"] == "normal" and n["location"] == p["location"]) or (n["status"] == "jailed" and p["location"] == "yamen")
    if here and asleep(w, nid):
        p["talking_to"] = None
        sim.beat(w, "action", f"夜深了，{w.name(nid)}打了個呵欠，說要歇了。", gone=nid)
    elif not here:
        p["talking_to"] = None
        if not _seen_gone(w, nid):
            sim.beat(w, "action", T.fill(speech.pick(w, "_leave", LEAVE_TEXT), n=w.name(nid)), gone=nid)


def after_action(w: World):
    p = w.player
    for nid in w.present_npcs(p["location"]):
        p["last_seen"][nid] = {"day": w.day, "place": p["location"]}
    market.after_action(w)
    market.maybe_alms(w)
    privshop.notice_player(w)
    check_collapse(w)
    trails.sync_places(w)          # 玩家眼前把人叫走、帶走的：在場的人看得到往哪去（不碰亂數）


def spread_town_news(w: World):
    """大事會在鎮上口耳相傳：每天清晨把前一天的大消息散給所有人（包括玩家）。

    玩家這邊以「故事」為單位：同一個人一天裡出了三件事，清晨只聽到一段街談；
    一早最多聽兩段，其餘的默默記進見聞錄。"""
    from . import reactions, verdicts

    items = w.flags.get("_town_news", [])
    learned = []
    keep = []
    heard: dict[str, int] = {}
    for fid in items:
        f = w.facts.get(fid)
        if not f:
            continue
        if f["day"] < w.day:
            for nid, n in w.npcs.items():
                if n["status"] in ("normal", "jailed") and fid not in n["knows"]:
                    n["knows"][fid] = {"day": w.day, "src": "town"}
                    reactions.on_learn(w, nid, fid, "town")
            if fid not in w.player["knows"] and not jailed(w) and w.player.get("arrived", True):
                key = speech.story_key(f)
                if key not in heard:
                    heard[key] = len(speech.story_facts(w, "player", key))
                w.player["knows"][fid] = {"day": w.day, "src": "town"}
                learned.append(fid)
        else:
            keep.append(fid)
    w.flags["_town_news"] = keep
    stories = [(k, speech.story_facts(w, "player", k), before) for k, before in heard.items()]
    for line in speech.dawn_digest(w, stories):
        sim.beat(w, "news", line)
    for fid in learned:       # 先聽到消息，再回頭想起先前的說法（見聞錄的已證實／已推翻）
        verdicts.on_player_learn(w, fid)


def check_release(w: World):
    p = w.player
    if p.get("jailed_until") and p["jailed_until"] < w.day:
        p["jailed_until"] = 0
        p["location"] = "yamen"
        sim.beat(w, "action", f"木柵打開了。{T.seen_name(w, 'xiaoli')}朝外頭努了努嘴：「出去吧，別再讓我看見你。」")


def check_collapse(w: World):
    p = w.player
    if p["health"] > 0:
        return
    lost = p["money"] // 2
    w.add_money("player", -lost, why="collapse")
    p["talking_to"] = None
    w.pending = None
    sim.beat(w, "system", "眼前一黑，你什麼都不知道了。", tag={"what": "collapse"})
    sleep_through(w)
    p["location"] = "pharmacy"
    # 在藥鋪醒來：人就在這裡，這地方從此認得（不然之後從這裡走出去，回頭卻找不到路）
    p.setdefault("visits", {})["pharmacy"] = [w.clock, w.period in NIGHT_PERIODS]
    p["health"] = 35
    purse = f"錢袋輕了一大半——少了{lost}文。" if lost > 0 else "你摸了摸錢袋，裡頭本來就沒幾個錢，倒也沒少什麼。"
    sim.beat(w, "action", f"你在濟世堂的竹床上醒來，渾身痠痛。{T.seen_name(w, 'bai')}說是有人把你抬來的。{purse}")


def do_move(w: World, dest: str, gated: bool = False, before: int = 0, goal: str | None = None):
    """走到 dest。gated：已經在坊門前過了門（說情成了、翻過牆）；before：門前那一刻的事已經說完、
    敲門翻牆還要花的格數——先讓這段工夫過去，再照「出發那一刻」的世界看這段路（撞不撞上巡夜）。
    goal：自動走路時真正要去的地方（dest 只是路上的下一站）；在坊門前停下來時，說的是要去哪裡，不是中間那一站。"""
    opens = LOCATIONS[dest].get("open")
    if opens and w.period not in opens:
        sim.beat(w, "action", f"{LOCATIONS[dest]['name']}的門關著，敲了半天也沒人應。")
        return
    p = w.player
    if not gated and night.gate_shut(w) and night.crosses_gate(w, p["location"], dest):
        # 深夜坊門關了：走到門前才知道，要不要過、怎麼過由玩家決定（說情、翻牆、回頭，都是擲骰）
        w.pending = {"kind": "ward_gate", "dest": dest, "place": p["location"]}
        aim = goal or dest
        if aim != dest:
            w.pending["goal"] = aim
        head = f"要往{LOCATIONS[aim]['name']}去"
        if aim != dest:
            head += f"，下一段先到{LOCATIONS[dest]['name']}"
        # 門前的樣子照當下的狀態組：今晚第幾回到這門前、剛才敲過沒開、摔過沒有、下不下雨、
        # 離天亮多久、眼前有誰、是不是去抓藥、鎮上認不認得你（outcomes.gate_shut_text）
        sim.beat(w, "action", f"{head}，" + outcomes.gate_shut_text(w, p["location"], dest, aim),
                 tag={"what": "gate_shut", "night": True, "goal": aim, "place": dest})
        return
    if before:
        sim.advance(w, before)
        if w.pending:             # 門前那段工夫裡眼前出了事：先顧眼前
            return
    if night.curfew(w):
        curfew_patrol(w, dest)
    ticks = townmap.move_ticks(w, p["location"], dest)    # 有地圖時照街道上的路程，沒有就照舊一步
    if townmap.version(w) >= 1 and p["location"] in w.map["places"]:
        trails.walked(w, "player", townmap.walk_path(w, townmap.door(w, p["location"]), townmap.door(w, dest)))
    p["location"] = dest
    p["talking_to"] = None
    mark = len(w.feed)
    sim.advance(w, ticks)
    # 最近剛來過的地方就不再整段描寫，免得長街這種樞紐一直重複
    visits = p.setdefault("visits", {})
    is_night = w.period in NIGHT_PERIODS
    last = visits.get(dest)
    if last is None or w.clock - last[0] > TICKS_PER_DAY or last[1] != is_night:
        desc = scenery.describe(w, dest)          # 在場人數、開沒開由此刻的狀態決定（第六輪試玩第 6 項）
        touch = speech.pick(w, "_touch", scene_touch_pool(dest, w.period, w.weather, scenery.state(w, dest)))
        sim.beat(w, "arrive", f"你來到{LOCATIONS[dest]['name']}。{desc}{touch}", scene="establish")
    else:
        sim.beat(w, "arrive", f"你來到{LOCATIONS[dest]['name']}。", scene="return")
    visits[dest] = [w.clock, is_night]
    from . import pins
    pins.note_crowd(w, dest)      # 人多人少：角色自己看到的，記在 player["crowd"]（角色的認知）
    # 走路的這段工夫裡在目的地發生的事（路人小事、撞見的場面），寫在「你來到……」之後：
    # 人還沒到，不該先看到當地的景象（第三輪試玩）。換日的那句清晨仍在最前面。
    arrive = w.feed.pop()
    new = w.feed[mark:]
    at = mark + max((i + 1 for i, b in enumerate(new) if b["kind"] == "day"), default=0)
    w.feed.insert(at, arrive)


def curfew_patrol(w: World, dest: str):
    """深夜在街上走：可能撞上巡夜（擲骰），撞上了可能被放過、也可能被罰（都擲骰）。"""
    guards = night.on_patrol(w)
    loc = w.player["location"]
    if not guards or not w.roll_logged("curfew_patrol", night.PATROL_PCT, "skill", place=loc):
        return
    guard = guards[0] if len(guards) == 1 else w.pick_weighted([(g, 1) for g in guards])
    who = T.seen_noun(w, guard)          # 接在「巡夜的」後面
    errand = night.errand(w, "player", dest)
    if w.roll_logged("curfew_let_go", night.ERRAND_LET_GO_PCT if errand else night.LET_GO_PCT, "choice", errand=errand):
        sim.beat(w, "action", f"街角一盞燈籠晃了過來，是巡夜的{who}。對方拿燈照了照你的臉，擺擺手讓你走了。",
                 tag={"what": "curfew_let_go", "night": True, "who": guard})
        return
    got = night.fine(w, "player", guard)
    tail = f"罰了你{got}文。" if got else "翻遍你身上也沒摸出一文，罵了兩句才放你走。"
    sim.beat(w, "action", f"街角一盞燈籠晃了過來，是巡夜的{who}：「夜禁了還在街上晃？」{tail}",
             tag={"what": "curfew_fine", "night": True, "who": guard})


def gate_keeper(w: World, pd: dict) -> str | None:
    """這道坊門今晚誰看著（night.gate_keeper）：門前的玩家只有在這個人在家時才塞得了錢。"""
    return night.gate_keeper(w, pd.get("place"), pd.get("dest"))


def lodge_host(w: World, pd: dict) -> str | None:
    """門這一側就近能求借宿的主人家；今晚已經拒過你的不再敲（照隱藏的擲骰紀錄，只讀）。"""
    here = pd.get("place")
    refused = {r.get("host") for r in w.flags.get("_roll_log", []) if r.get("tag") == "ward_lodge"
               and r.get("day") == w.day and r.get("period") == w.period and r.get("place") == here and not r.get("hit")}
    return night.lodge_host(w, here, refused)


def resolve_ward_gate(w: World, pd: dict, choice: str):
    """在關著的坊門前選了說情、翻牆或回頭。

    先後順序：門前那一刻（深夜、門關著、夜禁中）就決定過不過得去、會不會被巡夜撞見（擲骰、罰錢都在這一刻），
    說完這一刻發生的事，才讓敲門、翻牆、走路的工夫往前推。往前推的時候跨過了天亮，換日的那幾句自然排在後面，
    清晨的總結裡的錢數也已經是罰過之後的。不要先推時間再擲骰：推完可能已經天亮、門開了、巡夜也收了。"""
    dest = pd["dest"]
    p = w.player
    if p["location"] != pd.get("place"):
        return
    if choice == "plead":
        pct = night.PLEAD_PCT + bonds.stage(w) * night.PLEAD_PER_STAGE
        ok = w.roll_logged("ward_plead", pct, "choice", place=p["location"])
        # 結果句照當下的狀態組：今晚第幾回、以前敲過沒、鎮上認不認得你、是不是急事（第六輪試玩第 7 項）
        sim.beat(w, "action", outcomes.plead_text(w, ok, p["location"], dest), tag={"what": "ward_plead", "night": True})
        if ok:
            do_move(w, dest, gated=True, before=GATE_TICKS["plead"])
            routes.passed(w, dest)
        else:
            sim.advance(w, GATE_TICKS["plead"])
    elif choice == "bribe":
        keeper = gate_keeper(w, pd)
        if not keeper or p["money"] < night.BRIBE:
            sim.beat(w, "action", outcomes.bribe_text(w, None, keeper, p["location"], dest), tag={"what": "ward_bribe", "night": True})
            sim.advance(w, GATE_TICKS["bribe"])
            return
        pct = night.BRIBE_PCT + bonds.stage(w) * night.BRIBE_PER_STAGE + w.opinion(keeper, "player") / 4
        ok = w.roll_logged("ward_bribe", pct, "risk", place=p["location"], who=keeper)
        if ok:
            w.transfer("player", keeper, night.BRIBE, why="gate_bribe")   # 錢從你身上進守門那人的口袋
        sim.beat(w, "action", outcomes.bribe_text(w, ok, keeper, p["location"], dest),
                 tag={"what": "ward_bribe", "night": True, "who": keeper})
        if ok:
            do_move(w, dest, gated=True, before=GATE_TICKS["bribe"])
            routes.passed(w, dest)
        else:
            sim.advance(w, GATE_TICKS["bribe"])
    elif choice == "lodge":
        host = lodge_host(w, pd)
        here = p["location"]
        if not host or p["money"] < night.LODGE_PRICE:
            sim.beat(w, "action", outcomes.lodge_text(w, None, host, here), tag={"what": "ward_lodge", "night": True})
            sim.advance(w, GATE_TICKS["lodge"])
            return
        pct = night.LODGE_PCT + bonds.stage(w) * night.LODGE_PER_STAGE + w.opinion(host, "player") / 3
        ok = w.roll_logged("ward_lodge", pct, "choice", place=here, host=host)
        sim.beat(w, "action", outcomes.lodge_text(w, ok, host, here), tag={"what": "ward_lodge", "night": True, "who": host})
        if ok:
            # 借宿的錢給主人家；今晚在這裡有個地鋪（睡不睡、什麼時候睡，玩家自己決定：sleep_actions 的 sleep_lodged）
            w.transfer("player", host, night.LODGE_PRICE, why="lodging")
            p["lodged"] = {"day": w.day, "host": host, "place": here}
            routes.stop(w)         # 今晚不過去了：這趟就走到這裡
        sim.advance(w, GATE_TICKS["lodge"])
    elif choice == "climb":
        pct = night.CLIMB_BASE + prowess(w) * night.CLIMB_PER_PROWESS
        if not w.roll_logged("ward_climb", pct, "skill", place=p["location"]):
            w.hurt("player", 3)
            sim.beat(w, "action", outcomes.climb_fall_text(w, p["location"], prowess(w), 3), tag={"what": "ward_climb_fall", "night": True})
            sim.advance(w, GATE_TICKS["climb"])
            return
        guards = night.on_patrol(w)
        if guards and w.roll_logged("ward_climb_seen", night.CLIMB_SEEN_PCT, "skill", place=p["location"]):
            guard = guards[0] if len(guards) == 1 else w.pick_weighted([(g, 1) for g in guards])
            got = night.fine(w, "player", guard)
            sim.beat(w, "action", f"你剛翻過牆頭落地，一盞燈籠就照到了臉上，是巡夜的{T.seen_noun(w, guard)}。"
                     + (f"罰了你{got}文才放你走。" if got else "翻遍你身上也沒摸出一文，罵了兩句才放你走。"),
                     tag={"what": "ward_climb_seen", "night": True, "who": guard})
        else:
            sim.beat(w, "action", outcomes.climb_ok_text(w, p["location"], dest), tag={"what": "ward_climb_ok", "night": True})
        do_move(w, dest, gated=True, before=GATE_TICKS["climb"])
        routes.passed(w, dest)
    else:
        routes.stop(w)             # 掉頭回去：這趟就不走了
        sim.beat(w, "action", outcomes.gate_leave_text(w, p["location"], pd.get("goal") or dest),
                 tag={"what": "gate_leave", "night": True})


def do_look(w: World):
    """四處看看：每個人在做什麼（依身分、地點、時辰），外表看得出的異樣才特別提；
    剛看過、人也沒變，就只說一句沒什麼變化。
    先讓時間走完再描寫：看這一圈的工夫裡有人照作息來去，寫出來的就是看完那一刻眼前的人，
    跟畫面上的在場名單一致（跨過時辰交界時尤其重要）。"""
    p = w.player
    loc = p["location"]
    sim.advance(w, COST["look"])
    if w.pending or p["location"] != loc:
        return
    here = w.present_npcs(loc)
    snap = [loc, w.period, sorted(here), [T.demeanor(w, w.npcs[i]) for i in sorted(here)]]
    # 上一回看到的樣子只決定怎麼說（「沒什麼變化」），是措辭的記性，放 World.text，不放世界狀態：
    # 神情的寫法改了，世界雜湊不該跟著變（舊存檔留在 player 的那份順手拿掉）
    p.pop("last_look", None)
    if w.text.get("last_look") == snap:
        sim.beat(w, "action", speech.pick(w, "_look", LOOK_SAME if here else LOOK_SAME_EMPTY))
    else:
        calls = T.seen_names(w, {nid: nid for nid in here})     # 兩個不認識的人身分一樣，後一個叫「另一個某某」
        lines = [look_line(w, nid, None if nid in w.player["met"] else calls[nid][0]) for nid in here]
        if lines:
            sim.beat(w, "action", speech.pick(w, "_look", LOOK_OPEN) + "；".join(lines) + "。")
        else:
            sim.beat(w, "action", speech.pick(w, "_look", LOOK_EMPTY))
    w.text["last_look"] = snap
    find_clue(w, loc)


def look_line(w: World, nid: str, who: str | None = None) -> str:
    p = w.player
    n = w.npcs[nid]
    who = who or (w.name(nid) if nid in p["met"] else f"一個{n['role']}")
    dem = T.demeanor(w, n)
    if n["status"] == "jailed":
        return f"{who}{dem}"
    if asleep(w, nid):
        return f"{who}已經睡下了"
    if closed_up(w, nid):
        return f"{who}{speech.pick(w, f'_act:{nid}', NIGHT_HOME_ACTIVITY)}"
    acts = T.ACTIVITY.get(office.activity_key(w, nid, n.get("voice_key", nid)), {}).get(p["location"]) or \
        T.PLACE_ACTIVITY.get(p["location"], ["站在一旁"])
    doing = speech.pick(w, f"_act:{nid}", acts)
    if dem in ("看不出什麼異樣", "神情輕鬆"):
        return f"{who}{doing}"
    return f"{who}{doing}，{dem}"


def find_clue(w: World, loc: str):
    """在最近出過事的地方仔細看，有機會找到線索——線索不一定指向真兇。"""
    for case in w.cases.values():
        if case["status"] not in ("open", "pending_arrest") or case["place"] != loc or w.day - case["opened_day"] > 4:
            continue
        if any(w.facts[f]["type"] == "clue" and w.facts[f]["data"].get("crime") == case["crime"] for f in w.player["knows"]):
            continue
        bonus = 10 if w.player["background"] in ("scholar", "peddler") else 0
        if not w.roll(30 + prowess(w) * 3 + bonus, "skill"):
            continue
        truth = case.get("true_culprit")
        # 「在某人身上見過」：只會想到自己見過的人（沒見過的人，玩家不可能認出他身上的東西）
        lucky = truth and w.roll(70, "skill")
        suspect = truth if lucky and T.knows_face(w, truth) else None
        if not suspect:
            pool = [i for i, n in w.npcs.items() if n["status"] in ("normal", "jailed") and i != case.get("victim")
                    and T.knows_face(w, i)]
            suspect = w.rng.choice(pool) if pool else None
        if not suspect or suspect == "player":
            continue
        what = w.rng.choice(["一小塊扯破的衣角", "半個沾著泥的腳印", "一枚掉在角落的銅扣", "一截斷掉的草繩"])
        fid = w.add_fact("clue", {"suspect": suspect}, place=loc, data={"what": what, "crime": case["crime"]},
                         secrecy="private", importance=3, truth=(suspect == truth), log=False)
        w.learn("player", fid, "self")
        sim.beat(w, "action", f"你蹲下來仔細看，在角落發現了{what}。這東西……你好像在{_seen_label(w, suspect)}身上見過類似的。", fid)
        return


def _seen_label(w: World, nid: str) -> str:
    """見過的人：對上名字的叫名字，只記得臉的叫「那個某某」。"""
    return w.name(nid) if nid in w.player["met"] else f"那個{w.npcs[nid]['role']}"


DOCK_PAY = (3, 1.0, 4)   # 底薪、每點身手加幾文、再加 0～N 文的運氣（下雨減半）


# 碼頭扛貨的敘事：天天扛，同一句輪著用（措辭用文字專用亂數，不動世界）
DOCK_DONE = ["你跟著苦力們扛了一個時辰的麻包，肩膀火辣辣地疼，換來{pay}文。",
             "一袋袋米從船上卸下來，你扛了一個時辰，腰都直不起來了，工頭數給你{pay}文。",
             "你把一捆捆貨從跳板上扛到岸邊，汗濕透了衣裳，一個時辰下來掙了{pay}文。",
             "跳板晃得厲害，你咬著牙來回扛了一個時辰，肩頭磨得生疼，拿到{pay}文。",
             "你跟苦力們一起喊著號子搬貨，一個時辰過去，手臂又痠又麻，換來{pay}文。",
             "貨船靠岸，你搶著上前扛貨，忙了一個時辰，背上壓出一道紅印，工錢是{pay}文。"]


def do_work_dock(w: World):
    base, per, luck = DOCK_PAY
    pay = int(base + prowess(w) * per + w.rng.randint(0, luck))
    sh = market.active_shock(w)
    if sh and sh["kind"] == "refugees":
        pay -= 2      # 逃難來的人搶著扛，工錢壓低了
    weak = market.weak(w)
    pay = int(pay * market.effort(w, "dock"))
    if w.weather == "雨":
        pay //= 2
    vocation.spend_work(w)
    w.add_money("player", pay)
    w.hurt("player", 4)
    market.tell_slip(w, pay)
    fid = w.add_fact("player_work", {"who": "player"}, place="dock", secrecy="public", importance=1,
                     witnesses=sim.witnesses_at(w, "dock", exclude=("player",)), log=False)
    sim.beat(w, "action", T.fill(speech.pick(w, "_dock", DOCK_DONE), pay=pay)
             + ("你手腳發軟，扛得比別人慢，工頭少算了你一些。" if weak else ""))
    footprint(w, f"頭一回在河埠頭扛貨，換來{pay}文。", key="work:dock")
    for nid in w.present_npcs("dock"):
        w.adjust_opinion(nid, "player", 2)
    sim.advance(w, COST["work"])


def do_drink(w: World):
    owner = w.properties["tavern"]["owner"]
    if w.free(owner):
        w.transfer("player", owner, DRINK_PRICE)
        w.adjust_opinion(owner, "player", 2)
    else:
        w.add_money("player", -DRINK_PRICE, why="drink_no_owner")
    sim.beat(w, "action", "你要了一壺溫酒，挑了個角落坐下，豎起耳朵聽四周的人聊天。")
    overhear(w, "tavern", 0.7)
    sim.advance(w, COST["drink"])


def overhear(w: World, loc: str, chance: float):
    if not w.roll((chance + (0.15 if w.player["background"] == "peddler" else 0)) * 100, "skill"):
        return
    talkers = [i for i in w.present_npcs(loc) if not w.npcs[i].get("bedridden")]
    w.rng.shuffle(talkers)
    for t in talkers:
        opts = behaviors.shareable(w, t, "player")
        fid = w.pick_weighted(opts)
        if fid:
            w.learn("player", fid, t)
            body = speech.spoken(w, w.facts[fid], speaker=t, listener="others", owner=t)
            sim.beat(w, "overheard", T.fill(speech.pick(w, "_overhear", OVERHEAR), n=T.seen_name(w, t), np=T.seen_noun(w, t), s=body), fid)
            return


def do_gamble(w: World, bet: int):
    house = "qian" if w.free("qian") else None
    if w.roll(42, "odds"):
        if house:
            w.transfer(house, "player", bet)
        else:
            w.add_money("player", bet, why="gamble_no_banker")
        sim.beat(w, "action", w.rng.choice([f"骰子停下來，三個六。你贏了{bet}文。", f"「開——大！」你押對了，贏了{bet}文。"]))
    else:
        if house:
            w.transfer("player", house, bet)
        else:
            w.add_money("player", -bet, why="gamble_no_banker")
        sim.beat(w, "action", w.rng.choice([f"碗一掀，你輸了{bet}文。", f"莊家把你的{bet}文撥了過去，連看都沒看你一眼。"]))
    overhear(w, "den", 0.3)
    sim.advance(w, COST["gamble"])


def trace_actions(w: World) -> list[dict]:
    """痕跡層（第 7 支）：在這裡問問有沒有人看見是誰摸了你的錢；問問某個人剛才是不是往這邊走了。"""
    p = w.player
    loc = p["location"]
    if not trails.active(w) or loc not in w.map.get("places", {}):
        return []
    out = []
    for fid, tr in trails.player_trails(w):
        if loc not in tr.get("asked", []):
            out.append(act_(f"trailask:{fid}", f"問問這附近有沒有人看見，第{w.display_day(tr['day'])}日是誰摸了你的錢", "trace"))
    asked = p.get("traced") or {}
    here = set(w.present_npcs(loc))
    seek = []
    for nid in p["met"]:
        n = w.npcs.get(nid)
        if not n or n["status"] != "normal" or nid in here or asked.get(nid) == [w.day, w.period, loc]:
            continue
        seek.append(nid)
    # 「打聽某某剛才是不是打這兒經過」是同一件事，人只是要問的對象：選單上收成一個入口（群組 seek），
    # 按開了是一張名單，每個名字是一個動作。名單把你正在追查的人排前面（第六輪第 18 項，Cody 選 AC）。
    order = {nid: i for i, nid in enumerate(seek)}
    seek.sort(key=lambda nid: (-trace_interest(w, nid), order[nid]))
    out += [act_(f"trace:{nid}", T.known_label(w, nid), "seek") for nid in seek]
    return out


def trace_interest(w: World, nid: str) -> int:
    """你最近一次在找這個人是什麼時候（越近越大；沒找過是 -1）。只看玩家自己做過、聽過的事：
    打聽過他的去向，或有人跟你說在你被摸錢的那一帶看見他。"""
    p = w.player
    best = -1
    rec = (p.get("traced") or {}).get(nid)
    if rec:
        best = rec[0] * PERIODS_PER_DAY + rec[1]
    for fid in p["knows"]:
        f = w.facts.get(fid)
        if f and f["type"] == "trail_seen" and f["roles"].get("who") == nid:
            best = max(best, f["day"] * PERIODS_PER_DAY + f["period"])
    return best


TRAIL_HIT = ["旁邊一個人想了想：「那陣子？倒是看見{who}從這一帶匆匆走過，頭也不回。」",
             "{asker}壓低聲音說，那時候瞧見{who}在這附近晃，沒多久就不見了。"]


def do_trailask(w: World, fid: str):
    tr = w.flags["_trails"]["trail"][fid]
    loc = w.player["location"]
    tr.setdefault("asked", []).append(loc)
    pct = trails.strength(w, "trail", loc, fid) / 100
    # 那裡根本沒有痕跡：問不到，是世界事實，不擲骰；有痕跡才照強度擲（痕跡很淡時可以低到 1%）
    if (w.roll_logged("trail_ask", pct, "skill", place=loc, lo=1) if pct > 0 else w.no_roll_logged("trail_ask", place=loc)):
        thief = tr["who"]
        sid = w.add_fact("trail_seen", {"who": thief}, place=loc, data={}, causes=[fid], secrecy="private",
                         importance=2, known_by=["player"])
        asker = next((T.seen_name(w, x) for x in w.present_npcs(loc) if x != thief), "一個路人")
        sim.beat(w, "action", T.fill(speech.pick(w, "_trail_hit", TRAIL_HIT), who=T.seen_name(w, thief), asker=asker), sid)
    else:
        # 沒問到的那句照當下的狀態組：眼前有沒有人可以問、這裡還剩多少痕跡、事情過了幾天（第 7 項）
        sim.beat(w, "action", outcomes.trail_miss_text(w, loc, round(pct * 100), w.day - tr["day"], len(tr["asked"]),
                                                       exclude=(tr["who"],)))
    sim.advance(w, COST["look"])


TRACE_LOST = ["有人說是見過{who}打這兒過，可往哪邊去就沒留意了。", "旁人記得{who}來過，走的時候往哪去，誰也說不上來。"]


def do_trace(w: World, nid: str):
    p = w.player
    loc = p["location"]
    p.setdefault("traced", {})[nid] = [w.day, w.period, loc]
    who = T.known_label(w, nid)
    pct = trails.strength(w, "scent", loc, nid) / 100
    # 那裡根本沒有他的痕跡：追不到，是世界事實，不擲骰；有痕跡才照強度擲（痕跡很淡時可以低到 1%）
    if (w.roll_logged("trace", pct, "skill", place=loc, who=nid, lo=1) if pct > 0 else w.no_roll_logged("trace", place=loc, who=nid)):
        # 這裡的人看得到的是他離開這裡（或從門前走過）時往哪去——他的下一站，不是他現在在哪
        rec = trails.heading_from(w, nid, loc)
        if rec and rec[1] in LOCATIONS:
            when = "剛才" if w.clock - rec[0] <= TICKS_PER_PERIOD else ("早些時候" if rec[0] // TICKS_PER_DAY == w.clock // TICKS_PER_DAY else "前些時候")
            where = "往" + LOCATIONS[rec[1]]["name"] + "那邊去了"
            sim.beat(w, "action", outcomes.trace_hit_text(w, loc, nid, who, where, when=when),
                     tag={"what": "trace_hit", "who": nid, "place": rec[1]})
        else:
            sim.beat(w, "action", T.fill(speech.pick(w, "_trace_lost", TRACE_LOST), who=who))
    else:
        times = sum(1 for r in w.flags.get("_roll_log", []) if r.get("tag") == "trace" and r.get("place") == loc
                    and r.get("who") == nid)
        sim.beat(w, "action", outcomes.trace_miss_text(w, loc, nid, who, round(pct * 100), times))
    sim.advance(w, COST["look"])


def privshop_actions(w: World) -> list[dict]:
    """人在開著的私店那裡、自己也知道有這家：喝一碗私酒，或湊一桌小賭。"""
    p = w.player
    s = privshop.at(w, p["location"])
    if not s or s.get("fact") not in p["knows"] or s["who"] not in w.present_npcs(p["location"]):
        return []
    who = T.known_label(w, s["who"])
    if s["kind"] == "wine" and s.get("stock") and p["money"] >= privshop.PLAYER_WINE:
        return [act_("privwine", f"跟{who}要一碗私酒（{privshop.PLAYER_WINE}文）", "here")]
    if s["kind"] == "gamble":
        return [act_(f"privbet:{bet}", f"跟{T.of(who)}小賭局押{bet}文", "here") for bet in (5, 10) if p["money"] >= bet]
    return []


PRIV_WINE = ["{who}從床底下拎出一隻酒罈，舀了一碗給你，壓低聲音說別張揚。酒有點酸，但便宜。",
             "{who}把門掩上一半，倒了一碗自家的酒給你。屋裡還有兩三個鄰居，說話都壓著嗓子。"]


def do_privwine(w: World):
    s = privshop.at(w, w.player["location"], "wine")
    who = T.seen_name(w, s["who"])
    w.transfer("player", s["who"], privshop.PLAYER_WINE, why="privshop_wine")
    s["stock"] -= 1
    w.adjust_opinion(s["who"], "player", 2)
    sim.beat(w, "action", T.fill(speech.pick(w, "_privwine", PRIV_WINE), who=who))
    overhear(w, s["loc"], 0.5)
    sim.advance(w, COST["drink"])


def do_privbet(w: World, bet: int):
    s = privshop.at(w, w.player["location"], "gamble")
    who = T.seen_name(w, s["who"])
    if w.roll_logged("privbet", privshop.GAMBLE_WIN_PCT, "odds"):
        got = w.transfer(s["who"], "player", bet, why="privshop_gamble")
        sim.beat(w, "action", f"碗一掀，你押對了。{who}把{got}文推過來，嘴裡嘀咕了一句。")
    else:
        w.transfer("player", s["who"], bet, why="privshop_gamble")
        sim.beat(w, "action", f"碗一掀，你輸了{bet}文。{who}把錢收進袖子裡。")
    overhear(w, s["loc"], 0.3)
    sim.advance(w, COST["gamble"])


def sleep_through(w: World):
    """睡到天亮。睡著的這段時間看不到路人小事（`sim.ambient` 讀 sleeping）；這個標記不會留進存檔。"""
    w.player["sleeping"] = True
    try:
        sim.advance_to_next_dawn(w)
    finally:
        w.player.pop("sleeping", None)


def do_sleep(w: World, inn: bool, rough: bool = False, host: str | None = None):
    p = w.player
    loc = p["location"]
    lay_down = len(w.feed)          # 下面那句入睡的敘事（寫的是睡到天亮）會落在這個位置
    if host:
        # 關在坊門外，就近跟主人家借宿：屋裡有遮蔽、有人在，不怕被摸錢袋；睡得比廟簷下好、比客棧差
        sim.beat(w, "action", outcomes.lodge_sleep_text(w, host, loc))
        heal = min(night.LODGE_HEAL, max(0, market.TEMPLE_CAP - p["health"]))
    elif rough:
        # 露宿：比廟簷下更難睡（沒有遮蔽、沒有別人作伴），下雨更糟；一樣可能被摸走錢袋
        if p["background"] == "drifter":
            # 流浪漢在哪都睡得著：敘事要跟他實際睡得比別人好（回復較多）對得上
            sim.beat(w, "action", speech.pick(w, "_sleep", DRIFTER_RAIN if w.weather == "雨" else DRIFTER_ROUGH))
        else:
            sim.beat(w, "action", ROUGH_SPOTS.get(loc, ROUGH_DEFAULT)[1])
        heal = 10 if p["background"] == "drifter" else 4
        if w.weather == "雨":
            heal //= 2
        if p["background"] != "drifter":
            heal = min(heal, market.TEMPLE_CAP - p["health"])
        _night_thief(w, loc)
    elif inn:
        w.transfer("player", w.properties["inn"]["owner"], market.inn_price(w))
        p["lodging_until"] = w.day + 1
        sim.beat(w, "action", speech.pick(w, "_sleep", INN_SLEEP))
        heal = 25
    else:
        sim.beat(w, "action", speech.pick(w, "_sleep", TEMPLE_SLEEP_DRIFTER if p["background"] == "drifter" else TEMPLE_SLEEP))
        heal = 15 if p["background"] == "drifter" else 8
        if p["background"] != "drifter":
            # 廟簷下睡不安穩：身子只養得回七八成，要真正緩過來得睡床；夜裡風涼，身子太好的也會被磨掉一點
            heal = min(heal, market.TEMPLE_CAP - p["health"])
        # 睡在廟裡，錢袋可能被摸走
        _night_thief(w, "temple")
    p["talking_to"] = None
    p.pop("lodged", None)
    p["slept_for"] = w.day + 1      # 這一覺睡到明天清晨；清晨時用它判斷昨夜有沒有睡
    p["sleepless"] = 0
    asleep_at = len(w.feed)
    sleep_through(w)
    if w.pending:
        if w.clock % TICKS_PER_DAY:
            # 天還沒亮，就在玩家睡的地方出了事，把人吵醒（世界在原地發生的事，不是挪過來的）：
            # 入睡那句不能再寫「一覺到天亮」；吵醒要先交代，現場才接著演
            if lay_down < asleep_at:
                w.feed[lay_down]["text"] = speech.pick(w, "_sleep_cut", SLEEP_CUT)
            sim.beat(w, "action", speech.pick(w, "_woken", WOKEN))
            w.feed.insert(asleep_at, w.feed.pop())
        return
    if p.get("hungry_days"):
        # 空著肚子睡一夜補不回力氣，醒來只會更餓——要先去吃飯
        w.hurt("player", HUNGRY_NIGHT)
        sim.beat(w, "system", "空著肚子睡了一夜，醒來餓得更厲害，渾身沒力。得先找地方吃點東西。")
        check_collapse(w)
    elif heal < 0:
        w.hurt("player", min(3, -heal))
        n = p.get("rough_n", 0)
        p["rough_n"] = n + 1
        if n % 3 == 0:     # 說一次就懂了，不必每晚都講
            sim.beat(w, "system", speech.pick(w, "_rough", ROUGH_NIGHT))
    else:
        w.heal("player", heal)


def _night_thief(w: World, loc: str):
    """睡在外頭（廟簷下或隨處將就），錢袋可能被摸走。

    跟其他偷竊同一套：身邊有手腳不乾淨的人就容易出事；只剩老實人也不是絕對不會（下限 1%），
    出手的人照 behaviors.thief_weight 挑。每一次擲骰都記進隱藏的 `flags["_roll_log"]`。
    """
    from .behaviors import thief_weight

    p = w.player
    here = set(w.present_npcs(loc))
    if w.period != sim.DEEP_NIGHT_PERIOD:
        # 睡得早：半夜照自己的作息回到這裡睡的人，這一夜也睡在身邊（不是挪人，是他本來就要來）
        here |= {i for i, n in w.npcs.items()
                 if n["status"] == "normal" and sim.npc_location(w, n, sim.DEEP_NIGHT_PERIOD) == loc}
    here = sorted(here)
    rough = any(w.npcs[i]["traits"]["honesty"] <= 3 for i in here)
    tag = "temple_theft" if loc == "temple" else "night_theft"
    if here and p["money"] >= 10 and w.roll_logged(tag, TEMPLE_THEFT_PCT if rough else 0, "risk", rough=rough, place=loc):
        t = w.pick_weighted([(i, thief_weight(w.npcs[i])) for i in sorted(here)])
        got = w.transfer("player", t, max(5, p["money"] // 3))
        fid = w.add_fact("theft", {"thief": t, "victim": "player"}, place=loc, data={"amount": got},
                         secrecy="secret", importance=3, known_by=[t])
        w.flags.setdefault("_undiscovered", []).append(fid)
        sim.purse_lighter(w, got, asleep=True)


# 睡覺的敘事：每晚都要睡，同一句天天出現會很膩，輪著用（只影響措辭，用文字專用亂數，不動世界）。
# 回復多少照規則；措辭要跟它對得上——流浪漢在哪都睡得著（回復比別人多），就不寫他半睡半醒。
INN_SLEEP = ["孫記客棧的床板硬是硬了點，被子倒是曬過的。你一躺下就睡著了。",
             "客房不大，窗紙透著一點月色。你脫了鞋往床上一倒，沒多久就睡沉了。",
             "隔壁房的客人咳了兩聲就沒動靜了。你拉起被子，一覺睡到天亮。",
             "樓下掌櫃撥算盤的聲音停了，四下安靜下來。你翻了個身，很快就睡著了。",
             "被子有股太陽曬過的味道。你本想再想想白天的事，眼皮卻先合上了。",
             "床板吱呀響了一聲。你枕著胳膊躺下，聽著外頭的更鼓，不知不覺睡去。"]
TEMPLE_SLEEP = ["你縮在土地廟的屋簷下，聽著風聲和別人的鼾聲，半睡半醒地熬到天亮。",
                "廟簷下擠著幾個人，地上鋪的稻草又薄又潮。你蜷著身子，睡一陣醒一陣。",
                "香爐裡的餘燼一明一滅。你靠著廊柱打盹，夜裡被凍醒了兩回。",
                "簷下風大，你把衣服裹緊了些，迷迷糊糊挨到天邊發白。"]
TEMPLE_SLEEP_DRIFTER = ["你在土地廟的屋簷下找了個角落一躺。這種地方你睡慣了，一覺到天亮。",
                        "廟簷下照舊擠著幾個人，鼾聲此起彼落。你早就聽慣了，頭一沾稻草就睡著了。",
                        "你把稻草攏了攏，枕著包袱躺下。風聲再大也吵不醒你，一睜眼天已經亮了。",
                        "睡哪兒對你都一樣。你靠著廊柱一閉眼，再醒來時，簷角已經透出天光。"]
DRIFTER_ROUGH = ["你挑了個背風的角落一躺。睡哪兒對你都一樣，一覺睡到天亮。",
                 "你把衣服往身上一裹，就地躺下。這種日子你過慣了，沒多久就睡沉了。",
                 "地上硬是硬了點，你也不在意，枕著胳膊就睡著了，醒來天已經亮了。"]
DRIFTER_RAIN = ["雨水順著屋簷往下滴，你往牆根縮了縮。睡慣了野地，倒也睡了個囫圇覺。",
                "夜裡下著雨，地上潮得很。你換了兩回地方，總算還是睡著了。"]

ROUGH_NIGHT = ["夜風透骨，醒來腰痠背痛，身子沒睡床那麼緩得過來。",
               "石板地又冷又硬，你翻來覆去睡不沉，天亮時脖子都僵了。",
               "半夜被凍醒了好幾回，起身時膝蓋一陣痠。"]


def do_notices(w: World):
    p = w.player
    keys = []
    for fid in reversed(w.event_log[-200:]):
        f = w.facts[fid]
        if f["day"] < w.day - 6 or f["secrecy"] != "public" or f["importance"] < 3:
            continue
        if f["type"] not in ("arrest", "evicted", "death", "trader", "property_seized", "fled", "theft_report", "fire"):
            continue
        key = speech.story_key(f)
        if key not in keys and len(keys) >= 3:
            continue
        if w.learn("player", fid, "notice") and key not in keys:
            keys.append(key)
    if keys:
        items = [speech.story_text(w, [x for x in speech.story_facts(w, "player", k) if x["type"] in NOTICE_TYPES]
                                   or speech.story_facts(w, "player", k), owner="_notice") for k in keys]
        # 一張告示自己分了好幾句（另一個苦主的事另起一句，speech._chain）：張與張之間也用句號隔開
        sep = "。" if any("。" in x for x in items) else "；"
        sim.beat(w, "board", "告示牌上新貼了幾張告示：" + sep.join(items) + "。" if len(items) > 1 else
                 "告示牌上新貼了一張告示：" + items[0] + "。")
    else:
        sim.beat(w, "action", speech.pick(w, "_notice", ["告示牌上都是些舊告示，沒什麼新鮮事。",
                                                         "告示牌上的紙被風吹得卷了邊，沒有新貼的。",
                                                         "還是那幾張舊告示，字都褪色了。"]))
    if not p.get("seen_hiring"):
        # 告示牌角落的招工紙：讓剛到的人知道哪裡找得到正經活（只說一次；之後去碼頭、市集自己看）
        p["seen_hiring"] = True
        sim.beat(w, "board", HIRING_NOTICE)
    if p["background"] == "scholar":
        w.adjust_opinion("wu", "player", 2)
    sim.advance(w, COST["notices"])


HIRING_NOTICE = ("告示牌角落釘著一張被雨打皺的紅紙：「河埠頭缺扛貨人手，白天去，工錢當日結。」"
                 "旁邊有人用炭筆補了一行歪歪扭扭的字：「有手藝的，市集上擺張桌子就能做買賣。」")


STEAL_PLACES = ("market", "tavern", "inn", "pharmacy")


def steal_victim(w: World, loc: str) -> str | None:
    """這裡有沒有下手的對象：店家、攤販的錢匣。入夜以後，不做夜裡生意的地方東西都收走了——
    除非主人就在眼前（睡著也算），否則沒得偷，也就不給這個選項。"""
    if loc not in STEAL_PLACES:
        return None
    owners = [pr["owner"] for pr in w.properties.values() if pr["place"] == loc and pr["owner"] in w.npcs]
    victim = next((o for o in owners if w.in_town(o) and w.money(o) >= 10), None)
    if victim and w.period in NIGHT_PERIODS and loc not in NIGHT_VENUES and victim not in w.present_npcs(loc):
        return None
    return victim


def do_steal(w: World):
    p = w.player
    loc = p["location"]
    victim = steal_victim(w, loc)
    if not victim:
        sim.beat(w, "action", "你看了一圈，沒找到下手的機會。")
        sim.advance(w, COST["steal"])
        return
    here = w.free(victim) and w.npcs[victim]["location"] == loc
    sc = steal_scene(w, loc, victim)
    chance = 55 + prowess(w) * 2 - (25 if here else 0)
    watchers = sim.witnesses_at(w, loc, exclude=("player", victim), notice_pct=20)
    watched = p.setdefault("watched", {})
    # 玩家自己出手的成敗：落在玩家頭上的擲骰，記進隱藏的擲骰日誌（同樣的亂數，世界不變）
    if w.roll_logged("steal", chance, "skill", victim=victim) and not (here and w.roll_logged("steal_owner_eye", 30, "skill", victim=victim)):
        got = w.transfer(victim, "player", max(5, min(60, w.money(victim) // 5)))
        fid = w.add_fact("theft", {"thief": "player", "victim": victim}, place=loc, data={"amount": got},
                         secrecy="secret", importance=4, witnesses=watchers)
        deed(w, fid)
        w.flags.setdefault("_undiscovered", []).append(fid)
        # 剛得手，這裡暫時不能再下手：錢少了很快會被發現
        watched[loc] = w.clock + TICKS_PER_PERIOD * 3
        text = T.fill(speech.pick(w, "_steal_ok", steal_lines(STEAL_OK, sc)), 
            amt=got, v=w.name(victim) if victim in p["met"] else "掌櫃")
        if watchers:
            text += speech.pick(w, "_steal_eye", ["……你好像感覺到有一道視線落在你背上。", "轉身時，你瞥見角落有人飛快地別開了臉。"])
        sim.beat(w, "action", text, fid)
    elif not here and not sc["others"]:
        # 主人不在、四下沒人：沒有人能當場逮到你，只是沒得手
        sim.beat(w, "action", speech.pick(w, "_steal_nobody", STEAL_NOBODY))
    else:
        fid = w.add_fact("caught_stealing", {"thief": "player", "victim": victim}, place=loc, importance=4,
                         known_by=[victim] if here else [], witnesses=sim.witnesses_at(w, loc, exclude=("player",)))
        deed(w, fid)
        if here:
            w.adjust_opinion(victim, "player", -50)
            w.npcs[victim].setdefault("to_report", []).append(fid)
        w.flags.setdefault("_town_news", []).append(fid)
        # 被逮過的地方，兩天內大家都盯著你；人也被轟了出去
        watched[loc] = w.clock + TICKS_PER_DAY * 2
        catcher = victim if here else steal_catcher(w, sc["others"])
        pool = STEAL_CAUGHT_OWNER if here else STEAL_CAUGHT
        c = T.seen_name(w, catcher)
        sim.beat(w, "action", T.fill(speech.pick(w, "_steal_bad", steal_lines(pool, sc)), v=c, c=c), fid)
        if loc != "street":
            p["location"] = "street"
            p["talking_to"] = None
            outs = steal_lines(STEAL_OUT, sc)
            line = speech.pick(w, "_steal_out", outs) if len(sc["others"]) + here >= 2 else T.fill(STEAL_OUT_ONE, c=c)
            sim.beat(w, "action", line)
    sim.advance(w, COST["steal"])


def jail_day(w: World):
    """在拘房裡熬一天：每天的感受不同，偶爾聽見外頭的動靜。"""
    p = w.player
    n = p.get("jail_days", 0)
    p["jail_days"] = n + 1
    pool = JAIL_DAYS[min(n, len(JAIL_DAYS) - 1)]
    sim.beat(w, "action", speech.pick(w, "_jail", pool))
    sounds = [x for x in JAIL_SOUNDS if ("{zhao}" not in x or w.free(office.captain(w))) and ("{li}" not in x or w.free(office.deputy(w)))]
    if speech.chance(w, "_jail", 70):
        sim.beat(w, "ambient", T.fill(speech.pick(w, "_jail_sound", sounds), zhao=T.seen_name(w, office.captain(w)), li=T.seen_name(w, office.deputy(w))))
    sim.advance_to_next_dawn(w)
    check_release(w)
    if not jailed(w):
        p["jail_days"] = 0


DAILY_COST = 3   # 每天的吃飯雜用
HUNGRY_NIGHT = 4  # 餓著肚子睡一夜，再掉這麼多健康（睡覺不會補回來）
EAT_PLACES = {"tavern": "要一碗熱湯麵，先填飽肚子", "inn": "跟客棧要一碗飯菜", "market": "在市集攤子上買兩個饅頭"}
EAT_HEAL = 6


def do_eat(w: World):
    """餓了就得吃飯：付一頓飯錢，不再算挨餓；吃飽了才慢慢緩過來。"""
    p = w.player
    price = market.meal_price(w)
    w.add_money("player", -price)
    p["hungry_days"] = 0
    w.heal("player", EAT_HEAL)
    sim.beat(w, "action", f"你花了{price}文，狼吞虎嚥地吃完，總算緩過一口氣。")
    sim.advance(w, COST["eat"])


FLOOR_HINT = ("走投無路的人都知道：清晨到上午，土地廟前有善堂施粥，不收錢；廟簷下過夜也不收錢。"
              "河埠頭天天缺扛貨的人，去了就有活。")
FLOOR_HINT_EVERY = 3


def floor_hint(w: World):
    """快見底的時候，告訴玩家不靠交情也有的保底（施粥、廟簷、碼頭）。說過了就隔幾天才再提。"""
    p = w.player
    last = p.get("floor_hint_day")
    if last is None or w.day - last >= FLOOR_HINT_EVERY:
        p["floor_hint_day"] = w.day
        sim.beat(w, "system", FLOOR_HINT)


def player_daily(w: World):
    p = w.player
    if jailed(w) or not p.get("arrived", True):
        return
    cost = market.daily_cost(w)
    if p["money"] < cost:
        cost = market.meal_price(w)    # 講究不起了，就跟大家一樣吃
    if p["money"] >= cost:
        w.add_money("player", -cost, why="player_daily")
        p["hungry_days"] = 0
        # 錢會自己變少，就要讓玩家知道花去哪裡（不然會以為被偷了）
        note = f"新的一天。吃飯、雜用花掉了{cost}文，身上還剩{p['money']}文。"
        if cost > market.meal_price(w):
            note += "粗茶淡飯實在咽不下去，你多花了些錢吃得像樣一點。"
        if p["money"] < cost * 3:
            note += "照這樣下去，撐不了幾天了。"
        sim.beat(w, "system", note)
    else:
        p["hungry_days"] += 1
        w.hurt("player", 8)
        sim.beat(w, "system", HUNGER[min(p["hungry_days"], len(HUNGER)) - 1])
    if p["money"] < market.meal_price(w) * 2:
        floor_hint(w)
    herbs.daily(w)
    up_all_night = night_without_sleep(w)
    cap = 100 if p["background"] == "drifter" or p.get("lodging_until", 0) >= w.day else market.TEMPLE_CAP
    if p["health"] < cap and not p.get("hungry_days") and not up_all_night:
        w.heal("player", min(3, cap - p["health"]))


SLEEPLESS_PCT = 50       # 熬一整夜，身子吃不消的機率（%）；連著熬，每多一夜再加 SLEEPLESS_STEP
SLEEPLESS_STEP = 20
SLEEPLESS_HURT = (4, 8)
SLEEPLESS_HIT = ["一夜沒合眼，天亮時頭重腳輕，眼前一陣一陣發黑。",
                 "熬了一整夜，身子骨像被抽乾了，腳步都是虛的。",
                 "整夜沒睡，太陽一出來，額角就突突地跳，渾身發冷。"]
SLEEPLESS_MISS = ["一夜沒睡，眼睛又乾又澀。還撐得住，只是今天身子緩不過來。",
                  "熬了一夜，天亮了你還強打著精神。身子是撐住了，卻也沒歇回來。"]


def night_without_sleep(w: World) -> bool:
    """清晨時看昨夜有沒有睡。沒睡：今天身子不會自己緩過來，另外擲骰看熬不熬得住（連著熬越來越難）。
    不是必然：每一夜各擲一次（`roll_logged`，記進隱藏的 `_roll_log`），身體那一類，最高 99%。"""
    p = w.player
    if p.get("slept_for") == w.day:
        return False
    n = p.get("sleepless", 0) + 1
    p["sleepless"] = n
    if w.roll_logged("sleepless", SLEEPLESS_PCT + SLEEPLESS_STEP * (n - 1), "wear", nights=n, hi=99):
        # 這裡在清晨換日的半途：不在這裡昏倒（昏倒會再睡到下一個清晨），最多熬到只剩一口氣
        w.hurt("player", min(w.rng.randint(*SLEEPLESS_HURT), max(0, p["health"] - 1)))
        sim.beat(w, "system", speech.pick(w, "_sleepless", SLEEPLESS_HIT))
    else:
        sim.beat(w, "system", speech.pick(w, "_sleepless", SLEEPLESS_MISS))
    return True


# ---------------- 介入（玩家在場時的分岔點） ----------------
def resolve_pending(w: World, choice: str):
    pd = w.pending
    w.pending = None
    if not pd:
        return
    gone = sim.pending_gone(w, pd)
    if gone:
        # 當事人已經被帶走、倒下或跑了：沒有人能再對你（或在你眼前）做這件事
        sim.beat(w, "action", f"{'、'.join(T.seen_name(w, x) for x in gone)}已經不在了，這件事也就沒了下文。")
        return
    with scene.following(w, pd):        # 接著開場往下寫，不把開場再講一遍（只影響措辭）
        _resolve_pending(w, pd, choice)


def _resolve_pending(w: World, pd: dict, choice: str):
    if pd["kind"] == "beating":
        resolve_beating(w, pd, choice)
    elif pd["kind"] == "theft_seen":
        resolve_theft_seen(w, pd, choice)
    elif pd["kind"] == "player_threat":
        resolve_player_threat(w, pd, choice)
    elif pd["kind"] == "quarrel":
        resolve_quarrel(w, pd, choice)
    elif pd["kind"] == "thief_run":
        resolve_thief_run(w, pd, choice)
    elif pd["kind"] == "collapse":
        resolve_collapse(w, pd, choice)
    elif pd["kind"] == "ward_gate":
        resolve_ward_gate(w, pd, choice)
    else:
        bonds.resolve(w, pd, choice)


def resolve_beating(w: World, pd: dict, choice: str):
    a, v, loc = pd["attacker"], pd["victim"], pd["place"]
    ln = w.loans.get(pd.get("loan")) if pd.get("loan") else None
    roles = {"helper": "player", "target": v, "attacker": a}
    if choice == "stop":
        mine = behaviors.strength(w, "player") + w.rng.uniform(0, 6)
        theirs = behaviors.strength(w, a) + w.rng.uniform(0, 6)
        if mine >= theirs:
            w.hurt(a, w.rng.randint(15, 30))
            w.npcs[a]["condition"] = "injured"
            took = w.rng.randint(0, 10)
            w.hurt("player", took)
            fid = w.add_fact("rescue", roles, place=loc, importance=4, known_by=[a, v],
                             witnesses=sim.witnesses_at(w, loc, exclude=(a, v, "player")))
            deed(w, fid)
            w.adjust_opinion(a, "player", -45)
            if ln:
                w.adjust_opinion("qian", "player", -25)
                ln["due_day"] = w.day + 1
            sore = "你自己的手臂也挨了一下，隱隱作痛。" if took >= 5 else ""      # 掉了血要交代（A9）
            sim.beat(w, "action", f"你一把扣住{T.of(scene.again(w, a))}手腕，反手一推，對方踉蹌著撞上了牆，瞪著你，捂著肩膀退開了。{sore}", fid)
            sim.emit(w, fid, loc)
            return
        dmg = w.rng.randint(20, 35)
        w.hurt("player", dmg)
        sim.beat(w, "action", f"你衝上去，卻被{scene.again(w, a)}一肘撞在胸口，眼前一陣發黑。")
        w.adjust_opinion(a, "player", -20)
        w.adjust_opinion(v, "player", 15)
        _proceed(w, pd, ln, extra_witness=["player"])
    elif choice == "pay" and ln and ln["status"] == "open" and w.money("player") >= ln["due_amount"]:
        fid = sim.repay(w, ln, payer="player")
        deed(w, fid)
        for x in sim.witnesses_at(w, loc, exclude=("player",)):
            w.learn(x, fid, "witness")
        w.adjust_opinion(a, "player", 5)
        sim.beat(w, "action", f"你把錢數出來，遞到{scene.again(w, a)}面前。對方掂了掂，咧嘴一笑：「爽快。」轉身走了。{scene.again(w, v)}愣愣地看著你。", fid)
    elif choice == "talk":
        a_n = w.npcs[a]
        chance = 20 + w.opinion(a, "player") / 2 + a_n["traits"]["kind"] * 3 + (10 if w.player["background"] == "scholar" else 0)
        if w.roll(chance, "skill"):
            fid = w.add_fact("persuade", roles, place=loc, importance=3, known_by=[a, v],
                             witnesses=sim.witnesses_at(w, loc, exclude=(a, v, "player")))
            deed(w, fid)
            if ln:
                ln["due_day"] = w.day + 2
                ln["stage"] = max(0, ln["stage"] - 1)
            sim.beat(w, "action", f"你擋在兩人中間，好說歹說。{scene.again(w, a)}盯著你看了半晌，啐了一口：「看在你的面子上，再寬限兩天。」", fid)
            sim.emit(w, fid, loc)
        else:
            sim.beat(w, "action", f"{scene.again(w, a)}根本不聽你說話，一把把你推開。")
            _proceed(w, pd, ln, extra_witness=["player"])
    else:
        _proceed(w, pd, ln, extra_witness=["player"])


def _proceed(w: World, pd: dict, ln: dict | None, extra_witness=()):
    a, v, loc = pd["attacker"], pd["victim"], pd["place"]
    if pd["mode"] == "fight":
        behaviors.resolve_fight(w, a, v, loc, pd.get("reason", ""), extra_witness=extra_witness)
    elif pd["mode"] == "threat" and ln:
        fid = w.add_fact("debt_threat", {"collector": a, "debtor": v, "lender": ln["lender"]}, place=loc, importance=3,
                         causes=[ln.get("fact")], known_by=[a, v], witnesses=list(sim.witnesses_at(w, loc, exclude=(a, v))))
        w.stress(v, 25)
        sim.emit(w, fid, loc)
    elif ln:
        sim.do_debt_beating(w, a, v, loc, ln)


def resolve_theft_seen(w: World, pd: dict, choice: str):
    thief, victim, loc, fid = pd["thief"], pd["victim"], pd["place"], pd["fact"]
    if choice == "shout":
        amt = w.facts[fid]["data"].get("amount", 0)
        w.transfer(thief, victim, amt)
        if fid in w.flags.get("_undiscovered", []):
            w.flags["_undiscovered"].remove(fid)
        cid = w.add_fact("caught_stealing", {"thief": thief, "victim": victim}, place=loc, importance=4,
                         causes=[fid], known_by=[thief] + ([victim] if victim != "player" else []),
                         witnesses=sim.witnesses_at(w, loc, exclude=(thief,)))
        deed(w, cid)
        w.adjust_opinion(thief, "player", -40)
        if victim != "player":
            w.adjust_opinion(victim, "player", 30)
            w.npcs[victim].setdefault("to_report", []).append(cid)
        w.flags.setdefault("_town_news", []).append(cid)
        sim.beat(w, "action", f"「站住！」你一聲大喝，{T.seen_name(w, thief)}渾身一僵，錢撒了一地。所有人都轉過頭來。", cid)
    else:
        sim.beat(w, "action", f"你移開了視線，假裝什麼都沒看見。這件事，現在只有你和{T.seen_name(w, thief)}知道。")


def resolve_quarrel(w: World, pd: dict, choice: str):
    """當街吵架：勸開、幫其中一邊說話，或在一旁看著（照規則自己了結，可能動起手來）。"""
    a, b, loc, cause = pd["attacker"], pd["victim"], pd["place"], pd.get("cause")
    a2, b2 = scene.again(w, a), scene.again(w, b)     # 照開場的叫法（兩個不認識的人身分一樣時，分得出是哪一個）
    nm = {a: a2, b: b2}
    if choice == "talk":
        chance = 25 + (w.opinion(a, "player") + w.opinion(b, "player")) / 4 + w.npcs[a]["traits"]["kind"] * 2 + \
            (10 if w.player["background"] == "scholar" else 0)
        if w.roll(chance, "skill"):
            fid = w.add_fact("persuade", {"helper": "player", "target": b, "attacker": a}, place=loc, importance=3,
                             known_by=[a, b], witnesses=sim.witnesses_at(w, loc, exclude=(a, b, "player")))
            deed(w, fid)
            street.settle_quarrel(w, a, b, loc, cause, mediator="player")
            sim.beat(w, "action", f"你擠到兩人中間，一手按住一邊，好說歹說。{a2}哼了一聲，"
                                  f"{b2}也別過臉去，兩個人總算各自散了。", fid)
            return
        w.adjust_opinion(a, "player", -3)
        sim.beat(w, "action", "你上前想勸，兩個人誰也不理你，嗓門反倒更大了。")
        street.settle_quarrel(w, a, b, loc, cause)
    elif choice in ("back_a", "back_b"):
        backed, other = (a, b) if choice == "back_a" else (b, a)
        w.adjust_opinion(backed, "player", 12)
        w.adjust_opinion(other, "player", -18)
        w.stress(other, 8)
        fid = street.settle_quarrel(w, a, b, loc, cause, backer="player", backed=backed)
        deed(w, fid)
        sim.beat(w, "action", f"你站到{nm[backed]}那一邊，幫著說了幾句。{nm[other]}"
                              f"狠狠瞪了你一眼，甩手走了。", fid)
    else:
        street.settle_quarrel(w, a, b, loc, cause)


def resolve_thief_run(w: World, pd: dict, choice: str):
    """扒手被喊破、揣著錢就跑：伸手攔、招呼旁人一起攔，或讓到一旁。錢是失主的，攔下就還回去。"""
    t, v, loc, got = pd["thief"], pd["victim"], pd["place"], pd.get("amount", 0)
    if choice == "catch":
        mine = behaviors.strength(w, "player") + w.rng.uniform(0, 6)
        theirs = behaviors.strength(w, t) + w.rng.uniform(0, 6) + street.RUN_HEAD_START
        if mine >= theirs:
            cid = street.caught(w, t, v, loc, got, "player")
            w.learn("player", cid, "witness")
            fid = w.add_fact("thief_stopped", {"helper": "player", "target": v, "attacker": t}, place=loc,
                             data={"amount": got}, importance=4, causes=[cid], known_by=[t, v],
                             witnesses=sim.witnesses_at(w, loc, exclude=(t, v, "player")))
            deed(w, fid)
            w.adjust_opinion(t, "player", -40)
            sim.beat(w, "action", f"你一步跨出去，正好擋在{scene.again(w, t)}跟前。對方一頭撞上來，被你反手扭住胳膊，"
                                  f"錢袋掉在地上。{scene.again(w, v)}撲過來撿起錢袋，連聲道謝。", fid)
            return
        took = w.rng.randint(0, 8)
        w.hurt("player", took)
        sore = "肩膀撞得生疼。" if took >= 5 else ""
        sim.beat(w, "action", f"你伸手去抓，{scene.again(w, t)}一矮身從你胳膊底下鑽了過去。{sore}")
        street.chase(w, t, v, loc, got)
    elif choice == "shout":
        sim.beat(w, "action", "你跟著扯開嗓子：「攔住他！」")
        street.chase(w, t, v, loc, got, help_pct=street.SHOUT_HELP)
    else:
        street.chase(w, t, v, loc, got)


def resolve_collapse(w: World, pd: dict, choice: str):
    """有人當街倒下：上前扶，或看看旁人怎麼辦（有人扶就扶回去，沒人理就在地上多躺一會兒）。"""
    nid, loc, why = pd["who"], pd["place"], pd.get("why", "weak")
    if choice == "help" and w.free(nid):
        name = scene.again(w, nid)
        fid = street.fallen(w, nid, loc, why, helper="player")
        deed(w, fid)
        sim.beat(w, "action", f"你趕緊上前把{name}扶起來，讓人靠著牆根坐下，緩了好一會兒，臉上才回了點血色。"
                              f"歇夠了，扶著牆慢慢往住處走了。", fid)
        return
    street.fallen(w, nid, loc, why)


def collector_confronts_player(w: World, ln: dict, collector: str, stage: int):
    if stage <= 1:
        fid = w.add_fact("debt_warning", {"collector": collector, "debtor": "player", "lender": ln["lender"]},
                         place=w.player["location"], secrecy="private", importance=2, known_by=[collector])
        w.learn("player", fid, "witness")
        sim.beat(w, "witness", f"{T.seen_name(w, collector)}不知道什麼時候站到了你身後：「錢三爺讓我提醒你，那筆錢該還了。{ln['due_amount']}文，一文都不能少。」", fid)
        return
    w.pending = {"kind": "player_threat", "collector": collector, "loan": ln["id"], "stage": stage,
                 "place": w.player["location"]}
    sim.beat(w, "witness", f"{T.seen_name(w, collector)}擋住你的去路，手往你肩上一搭：「躲得了初一，躲不過十五。今天這筆帳，怎麼算？」")


def resolve_player_threat(w: World, pd: dict, choice: str):
    ln = w.loans.get(pd["loan"])
    c = pd["collector"]
    loc = pd["place"]
    if not ln or ln["status"] != "open":
        return
    if choice == "pay" and w.money("player") >= ln["due_amount"]:
        sim.repay(w, ln)
        sim.beat(w, "action", f"你把錢數給{T.seen_name(w, c)}。對方點了點，滿意地拍拍你的臉：「這才對嘛。」")
    elif choice == "partial":
        # 掏出來之後拿多少由收帳的人決定（擲骰，看性子）：狠的全拿走，心軟的多半留下一頓飯錢
        have = w.money("player")
        paid, all_ = sim.collector_take(w, ln, c)
        if ln["status"] != "open":
            sim.beat(w, "action", f"你把身上的{have}文掏了出來。{T.seen_name(w, c)}點了{paid}文收下：「算你走運，兩清了。」")
        else:
            ln["due_day"] = w.day + 2
            if paid >= have:
                sim.beat(w, "action", f"你把身上的{have}文掏了出來。{T.seen_name(w, c)}一把全抓了過去，哼了一聲：「剩下的，兩天。」")
            else:
                sim.beat(w, "action", f"你把身上的{have}文掏了出來。{T.seen_name(w, c)}拿走{paid}文，把剩下的{have - paid}文丟回給你："
                                      f"「這些你留著。欠的，兩天。」")
    elif choice == "beg":
        if w.roll(35 + w.opinion(c, "player") / 2, "choice"):
            ln["due_day"] = w.day + 2
            sim.beat(w, "action", f"{T.seen_name(w, c)}盯著你看了一會兒，嘆了口氣：「就兩天。兩天後再拿不出來，別怪我。」")
        else:
            _beat_player(w, c, ln, loc)
    elif choice == "fight":
        mine = behaviors.strength(w, "player") + w.rng.uniform(0, 6)
        theirs = behaviors.strength(w, c) + w.rng.uniform(0, 6)
        if mine >= theirs:
            w.hurt(c, w.rng.randint(15, 30))
            w.npcs[c]["condition"] = "injured"
            fid = w.add_fact("fight", {"attacker": "player", "victim": c}, place=loc, data={"winner": "player"},
                             importance=3, known_by=[c], witnesses=sim.witnesses_at(w, loc, exclude=(c,)))
            deed(w, fid)
            w.adjust_opinion("qian", "player", -40)
            ln["due_day"] = w.day + 1
            sim.beat(w, "action", f"你搶先一拳打在{T.of(T.seen_name(w, c))}下巴上，對方摔進了路邊的水溝。爬起來時，眼神很難看。", fid)
        else:
            _beat_player(w, c, ln, loc)


def _beat_player(w: World, c: str, ln: dict, loc: str):
    dmg = w.rng.randint(25, 40)
    w.hurt("player", dmg)
    fid = w.add_fact("debt_beating", {"attacker": c, "victim": "player", "lender": ln["lender"]}, place=loc,
                     importance=4, known_by=[c], witnesses=sim.witnesses_at(w, loc, exclude=(c,)))
    w.learn("player", fid, "self")
    sim.beat(w, "action", f"{T.of(T.seen_name(w, c))}拳頭落在你的肚子上，你彎下腰，又挨了兩腳。「這是利息。」", fid)
    have = w.money("player")
    got, all_ = sim.collector_take(w, ln, c)      # 打完了搜身：拿多少擲骰，看收帳的人的性子
    if got:
        w.facts[fid]["data"]["taken"] = got
        if ln["status"] != "open":
            sim.beat(w, "action", f"對方從你懷裡摸出{got}文：「行了，這筆帳兩清。」")
        elif got >= have:
            sim.beat(w, "action", f"對方蹲下來把你身上摸了個遍，{got}文一文不剩全拿走了。")
        else:
            sim.beat(w, "action", f"對方從你懷裡摸走{got}文，掂了掂，又丟回{have - got}文在你身邊：「留著吃飯，別餓死了沒人還錢。」")


# ---------------- 玩家動作的文字（跨角色共用：不寫代名詞） ----------------
HUNGER = ["你的肚子餓得咕咕叫。身上的錢已經不夠吃一頓飯了。", "又是餓著肚子的一天，走路都有點發飄。",
          "餓了好幾天，眼前一陣一陣發黑。再這樣下去撐不了多久。", "你已經記不得上一頓飽飯是什麼時候了，手腳都在發軟。"]
WAIT_TEXT = [scenery.when("你找了個地方站著，看著來來往往的人。", lo=scenery.BUSY),
             scenery.when("你倚著牆，看了好一會兒人來人往。", lo=scenery.BUSY),
             scenery.when("你靠在簷下，數著過往的人，前後也沒幾個。", lo=scenery.FEW, hi=scenery.FEW, indoor=False),
             scenery.when("你揀了個靠牆的位子坐著，看進進出出的人，前後也沒幾個。", lo=scenery.FEW, hi=scenery.FEW, indoor=True),
             scenery.when("你找了個角落待著，四下一個人也沒有，只有風聲。", hi=scenery.EMPTY, night=False),
             scenery.when("你縮在暗處等著，四下黑漆漆的，一點人聲也沒有。", hi=scenery.EMPTY, night=True),
             scenery.when("你找了塊石階坐下，讓時間慢慢過去。", indoor=False),
             scenery.when("你找了張條凳坐下，讓時間慢慢過去。", indoor=True), "你什麼也沒做，只是聽著周圍的聲音。"]
LEAVE_TEXT = ["{n}說還有事要忙，先走了。", "{n}看了看天色，匆匆走了。", "{n}朝你點點頭，轉身走開了。", "{n}被人叫走了。"]
LOOK_OPEN = ["你四處看了看。", "你環顧四周。", "你打量著這裡的人。"]
LOOK_SAME = ["你又看了一圈，跟剛才差不多。", "四周沒什麼變化。", "還是那幾個人，各做各的。"]
LOOK_SAME_EMPTY = ["這裡還是沒什麼人。", "四下依舊空蕩蕩的。"]
LOOK_EMPTY = ["你四處看了看，這裡現在沒什麼人。", "四下空蕩蕩的，只有風。", "這會兒一個人影也沒有。"]
# {n}：能單獨站著的叫法（不認識的人是「一個某某」）；{np}：接在修飾語後面的叫法（只接身分，見 text.seen_noun）
OVERHEAR = ["隔壁桌的{np}說得正起勁：「{s}。」", "{n}跟旁人咬著耳朵，你聽見一句：「……{s}……」", "{n}的嗓門不小：「你們知道嗎？{s}！」"]
NOTICE_TYPES = {"arrest", "evicted", "death", "trader", "property_seized", "fled", "theft_report", "fire"}
# 偷東西的文字照「當下在場的人」挑（第五輪試玩：老闆不在仍寫「趁他轉身招呼客人」、店裡只有老闆一人卻「幾隻手把你架了出去」）。
# 每一句標著它需要的場面：owner_busy＝主人在、旁邊還有客人；crowd＝旁邊至少兩個人；someone＝旁邊有人；alone＝四下沒人；None＝都行。
STEAL_OK = [("你的手指輕輕一勾，{amt}文錢滑進了袖子。心跳得厲害，但沒有人回頭。", "someone"),
            ("趁著{v}轉身招呼客人，你從錢匣邊撈了{amt}文。手心全是汗。", "owner_busy"),
            ("你裝作看貨，順手摸走了{amt}文，慢慢踱開。", None),
            ("一陣忙亂裡，{amt}文錢落進了你的袖口。沒人注意。", "crowd"),
            ("四下沒有人，你從錢匣裡摸了{amt}文，手還在抖。", "alone")]
# 主人不在，被旁人逮到：{c} 是喊出來的那個人
STEAL_CAUGHT = [("你的手才剛伸出去，就被{c}一把抓住——「好啊，青天白日的做賊！」", "someone"),
                ("「有賊！」{c}喊了一聲，幾個人一擁而上，把你按住。", "crowd"),
                ("你的手碰到錢的那一刻，{c}叫了起來。來不及了。", "someone")]
STEAL_CAUGHT_OWNER = [("{v}一把扣住你的手腕：「好啊，偷到我頭上來了！」", None),
                      ("{v}早就在看你了，手一伸過去就被抓個正著：「你當我瞎了？」", None),
                      ("「放下！」{v}的聲音炸開來，所有人都轉過頭看你。", "someone")]
# 主人不在、四下也沒人：沒有人能逮你，只是沒得手
STEAL_NOBODY = ["錢匣上了鎖，你摸索了半天也撬不開，只好縮回手。", "外頭忽然響起腳步聲，你趕緊縮回了手。走過去的人沒往裡看。"]
STEAL_OUT = [("你被推搡著趕到了長街上，背後還有人在罵。", None),
             ("幾隻手把你架了出去，一路推到長街上。", "crowd2")]
STEAL_OUT_ONE = "{c}揪著你的衣領，一路把你推到了長街上。"


def steal_scene(w: World, loc: str, victim: str) -> dict:
    """偷東西當下，這個地方實際有誰：主人在不在、旁邊還有誰（不含主人與玩家）。只讀世界，不擲骰。"""
    present = w.present_npcs(loc)
    others = [x for x in present if x != victim]
    return {"owner": victim in present, "others": others}


def steal_lines(pool, sc: dict, extra_ok=()):
    """挑出場面對得上的句子。"""
    n = len(sc["others"])
    ok = {None, *extra_ok}
    if sc["owner"] and n:
        ok.add("owner_busy")
    if n:
        ok.add("someone")
    if n >= 2:
        ok.add("crowd")
    if n + (1 if sc["owner"] else 0) >= 2:
        ok.add("crowd2")
    if not n and not sc["owner"]:
        ok.add("alone")
    return [t for t, need in pool if need in ok]


def steal_catcher(w: World, others: list[str]) -> str | None:
    """主人不在時，誰喊出來：在場的人裡膽子最大的（不擲骰）。"""
    if not others:
        return None
    return max(sorted(others), key=lambda x: w.npcs[x]["traits"].get("courage", 5))


JAIL_DAYS = [
    ["拘房的稻草發著霉味，你靠著潮濕的牆坐下，聽著外頭的聲音一點點變遠。", "木柵關上的聲音在背後響起。拘房又冷又暗，只有高處一扇小窗透進一點光。"],
    ["第二天。你數著牆上前人刻下的道道，數到一半就數亂了。", "又是一天。送來的飯是冷的，你還是吃完了。"],
    ["你開始分得出外頭每個人的腳步聲。", "日子在這裡過得特別慢。你閉著眼，聽小窗外的麻雀吵架。"],
]
JAIL_SOUNDS = ["外頭傳來{zhao}的聲音，像是在問誰的話。", "{li}在門口打著哈欠，跟人抱怨今晚又輪到自己守夜。",
               "門外有人在吵著要見捕頭，被擋了回去。", "遠處傳來賣糖人的鑼聲，叮——叮——。", "隔壁的木柵後面，有人整夜都在咳嗽。"]
