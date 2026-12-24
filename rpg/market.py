"""鎮上的行情：生意好不好做、同行怎麼看你、東西為什麼漲價、鎮外來的衝擊、窮了會怎樣。全部是白盒規則。

- 擺攤的客流＝需求 × 口碑 × 競爭 × 力氣（`stall_odds`）。需求看鎮況（有人生病、行商在鎮上、鎮外衝擊）；
  口碑是玩家擺同一門攤擺出來的（不擺就慢慢淡掉）；競爭是同一行、開著門做生意的人。
- 搶同行的生意：玩家看病收的錢，是同行少看的病人——清晨從同行的進帳扣掉一半（`daily`）。
  連著幾天，同行會有反應：照自己的性子與對玩家的看法，來談合作、讓價、或在背後說話（`note_competition`）。
- 藥價（`medicine_price`）回傳價錢與原因代號；`PRICE_REASONS` 是賣藥的人會怎麼說（玩家是聽賣藥的人說的，所以知道）。
- 鎮外衝擊（`shocks_daily`）：隔幾天之後每天擲骰，平均大約每五到七天一次，持續兩三天；同時改變物價、鎮上的人、玩家能做的事。
- 窮的牙齒：挨餓、露宿讓人虛，虛了做活打折扣（`vigor`）；翻身的路：熟人賒一頓飯、有人看不下去塞錢、碼頭零工。
- 出身的壓力：帶著一大筆錢進鎮的人吃不慣粗茶淡飯（頭幾天花得多），也容易被人盯上（`mark_daily`）。
"""

from __future__ import annotations

from . import mind, sim, speech
from .content import text as T

MED = {"medicine_trad", "medicine_modern", "herbal"}

# ---------------------------------------------------------------- 擺攤：需求、口碑、競爭
REP_MAX = 9
REP_LINES = {   # 口碑跨過門檻那一次會寫出來
    3: "有人說是聽街坊介紹，特地找過來的。",
    6: "已經有熟客專程來找你，還帶了別人一起來。",
}
SECOND_STALL = 0.7     # 同一天第二趟，人也乏了、客也少了


def family(domain: str) -> str:
    return "med" if domain in MED else domain


def sick_people(w) -> list[str]:
    """走得動、看得出不舒服的人（臥床的走不到市集）。"""
    from .vocation import unwell

    return [nid for nid, n in w.npcs.items() if n["status"] == "normal" and not n.get("bedridden") and unwell(w, nid)]


def trader_in_town(w) -> bool:
    return any(n.get("traveler") and n["status"] == "normal" for n in w.npcs.values())


def demand(w, domain: str) -> tuple[float, list[str]]:
    fam = family(domain)
    mult, why = 1.0, []
    if fam == "med":
        k = min(4, len(sick_people(w)))
        if k:
            mult += 0.25 * k
            why.append("sick")
        else:
            mult -= 0.25
    elif fam in ("trade", "lore") and trader_in_town(w):
        mult += 0.4
        why.append("trader")
    sh = active_shock(w)
    if sh and SHOCKS[sh["kind"]]["demand"].get(fam):
        mult += SHOCKS[sh["kind"]]["demand"][fam]
        why.append(sh["kind"])
    return mult, why


def reputation(w, fam: str) -> int:
    r = w.player.get("stall_rep", {}).get(fam)
    if not r:
        return 0
    idle = w.day - r["day"]
    return max(0, r["n"] - max(0, idle - 2) // 2)


def add_rep(w, fam: str, k: int) -> int | None:
    """口碑加減 k；跨過門檻時回傳那個門檻（要寫一句出來）。"""
    before = reputation(w, fam)
    after = max(0, min(REP_MAX, before + k))
    w.player.setdefault("stall_rep", {})[fam] = {"n": after, "day": w.day}
    return next((t for t in sorted(REP_LINES) if before < t <= after), None)


def competitors(w, domain: str) -> list[str]:
    """同一行、在鎮上有固定營生的人（看見識，不看名字）。看病的同行不限地方；其他手藝只算在市集做的。"""
    fam = family(domain)
    out = []
    for nid, n in w.npcs.items():
        if n["status"] == "dead" or n.get("traveler") or n["income"] <= 0:
            continue
        ds = set(mind.mind(n)["domains"])
        if (fam == "med" and ds & MED) or (fam != "med" and domain in ds and n["work"] == "market"):
            out.append(nid)
    return out


def open_for_business(w, nid: str) -> bool:
    n = w.npcs[nid]
    if not w.free(nid) or n.get("bedridden") or n["health"] < 40:
        return False
    sh = active_shock(w)
    return not (sh and sh["kind"] == "herb_short" and set(mind.mind(n)["domains"]) & MED)   # 藥櫃空了，看了也抓不到藥


def rival_cut(w, nid: str) -> bool:
    return w.flags.get("_rivals", {}).get(nid, {}).get("cut_until", -1) >= w.day


def stall_odds(w, domain: str, pct: float, vig: float | None = None) -> dict:
    """一個時辰裡每位路人上門的機會（%）、多出來的路人、這次為什麼生意好或差（給敘述用）。"""
    mult, why = demand(w, domain)
    rep = reputation(w, family(domain))
    open_rivals = [r for r in competitors(w, domain) if open_for_business(w, r)]
    comp = 1.0
    for r in open_rivals:
        comp *= 0.75 if rival_cut(w, r) else 0.85
    if any(w.flags.get("_rivals", {}).get(r, {}).get("coop") for r in open_rivals):
        comp = max(comp, 0.95)     # 談好了互相介紹，就不是搶生意了
    vig = vigor(w) if vig is None else vig
    rec = w.player.get("stalled") or {}
    second = rec.get("day") == w.day and rec.get("n", 0) >= 1
    final = pct * mult * comp * vig * (SECOND_STALL if second else 1) + rep * 2
    if w.weather == "雨":
        final /= 2
    return {"pct": max(5, min(85, final)), "extra": 0, "demand": mult, "why": why, "rep": rep,
            "rivals": open_rivals, "comp": comp, "vigor": vig, "second": second}


def note_stall(w):
    rec = w.player.get("stalled") or {}
    w.player["stalled"] = {"day": w.day, "n": (rec.get("n", 0) if rec.get("day") == w.day else 0) + 1}


def stall_color(w, domain: str, odds: dict, served: int = 1) -> str:
    """生意好壞的一句原因（最多一句；玩家在攤子前看得到的）。跟上一趟一樣的原因不再重講。
    served：這一趟實際招呼了幾位客人（結果出來之後才挑句子，沒人上門就不說「招呼客人」）。"""
    line = _stall_color(w, domain, odds, served)
    if line == w.player.get("stall_color"):
        return ""
    w.player["stall_color"] = line
    return line


def _stall_color(w, domain: str, odds: dict, served: int = 1) -> str:
    if odds["vigor"] < 1:
        return weak_line(w, served)
    if "cold_wave" in odds["why"] or ("sick" in odds["why"] and odds["demand"] >= 1.5):
        return "鎮上這幾天病的人多，攤子前一直有人等著。"
    if "herb_short" in odds["why"]:
        return "藥鋪抓不到藥，不少人轉到你這兒來問。"
    if "trader" in odds["why"]:
        return "行商進了鎮，要寫信捎貨、估價的人也多了起來。"
    if "levy" in odds["why"]:
        return "衙門在徵糧，找人寫呈子、算帳的人一下子多了。"
    if odds["rivals"] and odds["comp"] < 0.8:
        r = odds["rivals"][0]
        shop = next((p["name"] for p in w.properties.values() if p["owner"] == r and p["place"] == w.npcs[r]["work"]), None)
        return f"{shop or '同行的鋪子'}今天開著門，不少人還是往那邊走。"
    if family(domain) == "med" and "sick" not in odds["why"]:
        return "這幾天鎮上沒什麼人病著，上門的多半是些小毛病。"
    return ""


# ---------------------------------------------------------------- 具名的病人
NAMED_PCT = 42        # 舊版「35%＋第四趟保底」平均下來約 42%，拿掉保底後維持同樣的平均


def named_patient(w, domain: str) -> str | None:
    """擺攤看病時，鎮上看得出不舒服的人可能找上門來：每一趟各自擲骰，沒有「幾趟沒人來就保證有」。
    前兩天才看過的不會馬上回來。"""
    if family(domain) != "med":
        return None
    p = w.player
    rivals = set(competitors(w, domain))
    cand = [nid for nid in sick_people(w) if nid not in rivals and p.get("treated", {}).get(nid, -99) < w.day - 2
            and w.npcs[nid]["location"] != "yamen"]
    if not cand:
        return None
    if not w.roll_logged("named_patient", NAMED_PCT, "choice", candidates=len(cand)):
        return None
    return w.rng.choice(sorted(cand))


def see_patient(w, nid: str, domain: str):
    """具名的病人上門：看診、施治、收診金都走原本的規則；治好了會替你說話，治不好或收得太多會不滿。"""
    from . import vocation

    p = w.player
    n = w.npcs[nid]
    n["location"] = p["location"]
    if nid in p["met"]:
        sim.beat(w, "action", f"{w.name(nid)}聽說市集上有人擺攤看病，捂著不舒服的地方找了過來。")
    else:
        p["met"].append(nid)      # 看病總要報上名來
        sim.beat(w, "action", f"一個{n['role']}聽說市集上有人擺攤看病，捂著不舒服的地方找了過來，說自己叫{w.name(nid)}。")
    before_money, before_op = p["money"], w.opinion(nid, "player")
    if vocation.treat_modality(w):
        deeds = len(p["deeds"])
        vocation.cure(w, nid)
        new = [w.facts[f] for f in p["deeds"][deeds:] if f in w.facts]
        relief = any("relief" in f["data"].get("effects", []) for f in new)
    else:
        vocation.diagnose(w, nid)
        relief = True
        w.adjust_opinion(nid, "player", 2)
    name = w.name(nid)
    fee = p["money"] - before_money
    if not relief:
        w.adjust_opinion(nid, "player", -4)
        sim.beat(w, "action", f"{name}摸了摸還是不舒服的地方，搖著頭走了。")
        add_rep(w, "med", -1)
    elif fee > 0 and w.npcs[nid]["money"] < 12:
        w.adjust_opinion(nid, "player", -3)
        sim.beat(w, "action", f"{name}掏錢的時候手頓了一下，臉色不太好看。")
    else:
        line = add_rep(w, "med", 1)
        sim.beat(w, "action", f"臨走前，{name}說回頭要叫街坊也來找你。")
        if line:
            sim.beat(w, "action", REP_LINES[line])
    p.setdefault("patients", {})[nid] = {"day": w.day, "relief": relief, "op": w.opinion(nid, "player") - before_op}


# ---------------------------------------------------------------- 同行的反應
RIVAL_DAYS = 3        # 搶了幾天生意，同行會有反應
RIVAL_LINES = {
    "coop": "{n}朝你拱了拱手：「你在市集看的那幾個病人，我聽說了，手底下有東西。往後{shop}忙不過來的，就讓他們去找你；"
            "你碰上要抓藥的，也往這邊指一指。」",
    "cut": "{n}看了你一眼，嘆了口氣：「市集上那個攤子是你擺的吧？也罷，各憑本事——{shop}的藥，往後算便宜幾文。」",
    "badmouth": "{n}瞥了你一眼，冷冷地說：「外地來的走方郎中，看好了是運氣，看壞了可沒地方找人。」",
}


RIVAL_SORE = 2        # 反應過了還接著搶：每多一天，同行對你的看法再掉這麼多
RIVAL_COOL_DAYS = 7   # 最後一次搶生意之後幾天內，同行見了你臉上不會太熱絡
RIVAL_SHOWN_CAP = 14  # 那幾天裡臉上最多「還算客氣」
RIVAL_REMARK = {
    "cut": ["{n}淡淡地說：「市集上那攤子，生意不錯吧？」", "{n}笑得有點勉強：「又來啦。最近市集上的病人，可都往你那兒跑。」"],
    "badmouth": ["{n}頭也不抬：「走方郎中又來了？我這兒不缺看病的。」", "{n}哼了一聲：「搶生意搶到我門口來了。」"],
}


def rivals(w) -> dict:
    return w.flags.setdefault("_rivals", {})


def sore_rival(w, nid: str) -> str | None:
    """同行跟你較上勁了，而且你最近還在搶他的生意：回傳他的反應（cut／badmouth），否則 None。"""
    r = w.flags.get("_rivals", {}).get(nid)
    if not r or r.get("stage") not in ("cut", "badmouth"):
        return None
    if not r.get("days") or w.day - max(r["days"]) > RIVAL_COOL_DAYS:
        return None
    return r["stage"]


def rival_remark(w, nid: str) -> str | None:
    """見面時，跟你較上勁的同行一天提一次（措辭用文字亂數，不改狀態以外的東西）。"""
    stage = sore_rival(w, nid)
    if not stage:
        return None
    done = w.text.setdefault("remarked", {}).setdefault(nid, {})
    if done.get("rival_day") == w.day:
        return None
    done["rival_day"] = w.day
    return T.fill(speech.pick(w, nid, RIVAL_REMARK[stage]), n=T.seen_name(w, nid))


def note_competition(w, domain: str, pay: int):
    """玩家這一趟從同行那裡分走的生意。"""
    if family(domain) != "med" or pay <= 0:
        return
    for nid in competitors(w, domain):
        r = rivals(w).setdefault(nid, {"days": [], "taken": 0, "stage": None})
        r["taken"] += pay
        if w.day not in r["days"]:
            r["days"] = (r["days"] + [w.day])[-8:]
        recent = [d for d in r["days"] if d > w.day - 7]
        if len(recent) >= RIVAL_DAYS and not r["stage"] and w.free(nid):
            react(w, nid, domain)
        elif r["stage"] in ("cut", "badmouth") and r.get("sore_day") != w.day:
            # 反應過了還接著搶：每多搶一天，心裡的疙瘩就大一點
            r["sore_day"] = w.day
            w.adjust_opinion(nid, "player", -RIVAL_SORE)


def react(w, nid: str, domain: str):
    """同行察覺被搶了生意：看自己的性子與對玩家的看法，決定怎麼辦。"""
    n = w.npcs[nid]
    r = rivals(w)[nid]
    op = w.opinion(nid, "player")
    tr = n["traits"]
    if op >= 25:
        stage = "coop"
        r["coop"] = True
        w.adjust_opinion(nid, "player", 3)
    elif tr["kind"] >= 6:
        stage = "cut"
        r["cut_until"] = w.day + 7
        w.adjust_opinion(nid, "player", -10)
    else:
        stage = "badmouth"
        w.adjust_opinion(nid, "player", -15)
        add_rep(w, "med", -2)
    r["stage"] = stage
    r["say"] = stage
    trade = "看病" if family(domain) == "med" else "營生"
    fid = w.add_fact("trade_rivalry", {"rival": nid, "who": "player"}, place=n["work"],
                     data={"trade": trade, "stance": stage}, secrecy="public" if stage != "coop" else "private",
                     importance=2, known_by=[nid] + [f for f in w.family_of(nid) if w.free(f)])
    if stage != "coop":
        w.flags.setdefault("_town_news", []).append(fid)


def after_action(w):
    """同行有話要說：玩家跟他碰上面時才說（說一次）。"""
    p = w.player
    for nid, r in rivals(w).items():
        if not r.get("say") or nid not in w.npcs or not w.free(nid) or w.npcs[nid]["location"] != p["location"]:
            continue
        from .player import asleep

        if asleep(w, nid):
            continue
        shop = next((x["name"] for x in w.properties.values() if x["owner"] == nid), "我這兒")
        # 還叫不出名字的同行（只見過臉、或頭一回碰面）：旁白照外貌、身分叫，不直接叫出名字（「認得」規則）
        sim.beat(w, "speech", T.fill(RIVAL_LINES[r.pop("say")], n=T.seen_name(w, nid), shop=shop))


# ---------------------------------------------------------------- 藥價
PRICE_REASONS = {
    "short": "藥材快斷貨了，進價跟著漲",
    "restock": "行商剛送來一批藥材，算便宜些",
    "demand": "這幾天病的人多，藥材搶手",
    "peer": "同行之間，少算幾文",
    "rival_cut": "為了把病人拉回來，藥價讓了幾文",
    "friend": "老熟人了，少算一點",
}


def pharmacist(w) -> str | None:
    pr = w.properties.get("pharmacy")
    return pr["owner"] if pr and pr["owner"] in w.npcs else None


def medicine_price(w, buyer: str = "player") -> tuple[int, list[str]]:
    """一帖藥多少錢、為什麼是這個價（原因代號，見 PRICE_REASONS）。"""
    from .vocation import domains

    price, why = sim.MEDICINE_PRICE, []
    sh = active_shock(w)
    if w.medicine_stock <= 1 or (sh and sh["kind"] == "herb_short"):
        price += 8
        why.append("short")
    elif w.flags.get("_restock_day", -99) >= w.day - 2:
        price -= 4
        why.append("restock")
    if sh and sh["kind"] == "cold_wave":
        price += 4
        why.append("demand")
    if buyer == "player":
        seller = pharmacist(w)
        if domains(w.player) & MED:
            price -= 8
            why.append("peer")
        if seller and rival_cut(w, seller):
            price -= 4
            why.append("rival_cut")
        if seller and w.opinion(seller, "player") >= 40:
            price -= 3
            why.append("friend")
    return max(12, price), why


def price_note(why: list[str]) -> str:
    return "；".join(PRICE_REASONS[k] for k in why if k in PRICE_REASONS)


def price_say(price: int, why: list[str]) -> str:
    """賣藥的人交藥時順口說的價錢與原因（玩家是聽賣藥的人說的，所以知道）。"""
    if not why:
        return f"「一帖{price}文。藥材都是行商從外地運來的，價錢就是這樣。」"
    if why == ["peer"]:
        return f"「都是行醫的，照本錢算你{price}文就好。」"
    return f"「一帖{price}文。{price_note(why)}。」"


# ---------------------------------------------------------------- 窮的牙齒
TEMPLE_CAP = 80        # 睡廟簷下，身子最多養回這麼多（流浪漢在哪都睡得著，不受限）
CREDIT_MAX = 9         # 最多賒這麼多文
TAB_DAYS = 7           # 賒的帳拖過這麼多天，店家開始不高興


def vigor(w) -> float:
    """有沒有力氣做活：餓著、身子虛、熬了夜沒睡（清晨結算過、到下一次睡覺為止），做起活來都打折扣。"""
    p = w.player
    v = 1.0
    if p.get("hungry_days"):
        v = 0.6
    if p["health"] < 40:
        v = min(v, 0.5)
    elif p["health"] < 60:
        v = min(v, 0.75)
    nights = p.get("sleepless", 0)
    if nights:
        v = min(v, SLEEPLESS_VIGOR[min(nights, len(SLEEPLESS_VIGOR)) - 1])
    return v


# 整夜沒睡的隔天（第六輪試玩第 19 項，Cody 選 D）：體力差（vigor 打折，照實顯示在身子狀況旁），
# 做活時另擲「失手」（effort）。Cody 2026-12-20 定：每一趟各擲一次 33%，一天裡失手幾次都算；
# 失手那一趟收成砍一半，每砍一次再擲 10% 再砍一半，一直連下去，沒有次數上限（roll_logged，Cody 定的數字原樣擲）
SLEEPLESS_VIGOR = (0.8, 0.6)    # 熬了一夜、兩夜以上
SLIP_PCT = 33                   # 熬了夜，做一趟活失手的機率（%）
SLIP_FACTOR = 0.5               # 每砍一次：這一趟的成果再剩一半
SLIP_AGAIN_PCT = 10             # 每砍一次之後，再砍一次的機率（%）
# 失手那一句要等這一趟的結果出來才挑（第七輪試玩：先說「好幾個客人沒招呼到」，同一趟又說「沒有人上門」）。
# 每一種活兩個說法：(這趟還有收成時, 這趟什麼都沒有時)；沒有收成的說法不預設有客人、有草、有木頭。
SLIP_WHAT = {
    "dock": ("扛著麻包腳下一軟，摔破了一袋，工頭把它記在你的工錢上",) * 2,
    "convoy": ("搬貨箱時手一滑，磕壞了一角，鏢頭臉色不大好看",) * 2,
    "chores": ("幫忙時一個恍神，把東西弄翻了，又得重來",) * 2,
    "stall": ("守著攤子直打瞌睡，好幾個走過的客人沒招呼到", "守著攤子直打瞌睡，連吆喝都提不起勁"),
    "gather": ("在山上一個恍神，好幾回認錯了草、挖斷了根", "在山上一個恍神，眼前的草看來看去都是一個樣"),
    "wood": ("砍木頭時眼皮直打架，好幾刀都砍歪了", "在山上眼皮直打架，看哪根木頭都拿不定主意"),
}
SLIP_DEFAULT = ("手上一個恍神，做岔了",) * 2


def effort(w, what: str) -> float:
    """這一趟活實際使得出幾分力：vigor 之外，熬了夜的人每一趟各擲一次失手（落到玩家頭上，記進 _roll_log）。
    沒熬夜就不擲骰（不多消耗亂數）。失手了成果砍一半，接著每砍一次再擲 SLIP_AGAIN_PCT 再砍一半，沒有上限。
    這裡只擲骰、算成果；怎麼失的手要等這一趟的結果出來，由做活的那一段呼叫 `tell_slip` 說
    （記在措辭的記性 w.text["_slip"]，不進世界狀態）。"""
    w.text.pop("_slip", None)
    v = vigor(w)
    nights = w.player.get("sleepless", 0)
    if not nights:
        return v
    if not w.roll_logged("tired_slip", SLIP_PCT, "odds", what=what, nights=nights):
        return v
    cuts = 1
    while w.roll_logged("tired_slip_again", SLIP_AGAIN_PCT, "odds", what=what, cuts=cuts):
        cuts += 1
    w.text["_slip"] = {"what": what, "cuts": cuts, "nights": nights}
    return v * SLIP_FACTOR ** cuts


def tell_slip(w, got) -> None:
    """這一趟失了手，結果出來之後說一句怎麼失的手：got 是這一趟實際的收成（客人、藥草、木頭、工錢），
    沒有收成就用不預設有客人／有東西的說法。沒失手就什麼都不說。砍了不只一次就照實說又出了幾回岔子。"""
    slip = w.text.pop("_slip", None)
    if not slip:
        return
    from . import sim

    nights, cuts = slip["nights"], slip["cuts"]
    head = "一夜沒睡" if nights == 1 else f"連著熬了{'兩' if nights == 2 else '好幾'}夜"
    more = "" if cuts == 1 else f"，跟著又{'接連' if cuts > 2 else ''}出了{T_count(cuts - 1)}回岔子"
    line = SLIP_WHAT.get(slip["what"], SLIP_DEFAULT)[0 if got else 1]
    sim.beat(w, "action", f"{head}，{line}{more}。", tag={"what": "tired_slip"})


def T_count(k: int) -> str:
    """幾回：一、兩、三……十，再多說「好幾」。"""
    return "兩" if k == 2 else "一二三四五六七八九十"[k - 1] if 1 <= k <= 10 else "好幾"


def weak_line(w, served) -> str:
    """擺攤時沒力氣的那一句：照實際的原因說（餓、身子虛、熬了夜，同 vigor 的順序），
    這一趟有客人才說招呼慢了，沒人上門就只說吆喝沒力氣（第七輪試玩：熬夜沒餓也說「餓得手腳發軟」，
    沒有人上門也說「招呼客人也慢了半拍」）。"""
    p = w.player
    why = ("你餓得手腳發軟" if p.get("hungry_days") else "你身子虛，坐都坐不大住" if p["health"] < 60
           else "你熬了夜，人直打呵欠")
    return f"{why}，{'招呼客人也慢了半拍' if served else '吆喝起來也有氣無力'}。"


def weak(w) -> bool:
    return vigor(w) < 1


def meal_price(w) -> int:
    from .player import DAILY_COST

    sh = active_shock(w)
    return DAILY_COST + (2 if sh and sh["kind"] == "levy" else 0)


def daily_cost(w) -> int:
    """一天的吃飯雜用：米價、出身的講究都算進來。"""
    p = w.player
    from .player import BACKGROUNDS

    extra, days = BACKGROUNDS.get(p["background"], {}).get("upkeep", (0, 0))
    arrived = w.day_offset + 1
    return meal_price(w) + (extra if w.day < arrived + days else 0)


def inn_price(w) -> int:
    from .player import INN_PRICE

    sh = active_shock(w)
    return INN_PRICE + (4 if sh and sh["kind"] == "convoy" else 0)


def eatery_hosts(w, loc: str) -> list[str]:
    from .player import asleep

    return [pr["owner"] for pr in w.properties.values() if pr["place"] == loc and pr["owner"] in w.npcs
            and w.free(pr["owner"]) and w.npcs[pr["owner"]]["location"] == loc and not asleep(w, pr["owner"])]


def tab(w) -> dict:
    return w.player.setdefault("tab", {})


def will_give_credit(w, nid: str) -> bool:
    """肯不肯讓你賒一頓飯：看交情那一層肯讓你先欠多少（bonds.credit_limit），飯錢另外有上限 CREDIT_MAX。"""
    from . import bonds

    owed = tab(w).get(nid, {}).get("amt", 0)
    return owed + meal_price(w) <= CREDIT_MAX and bonds.will_extend_credit(w, nid, owed + meal_price(w))


def credit_host(w) -> str | None:
    from .player import EAT_PLACES

    p = w.player
    loc = p["location"]
    if not p.get("hungry_days") or p["money"] >= meal_price(w) or loc not in EAT_PLACES:
        return None
    return next((h for h in eatery_hosts(w, loc) if will_give_credit(w, h)), None)


def poverty_actions(w) -> list[dict]:
    from .player import act_

    out = []
    host = credit_host(w)
    if host:
        out.append(act_(f"eat_credit:{host}", f"跟{w.name(host)}賒一頓飯，改天再還", "here"))
    for nid, t in sorted(tab(w).items()):
        if nid in eatery_hosts(w, w.player["location"]) and w.player["money"] >= t["amt"]:
            out.append(act_(f"pay_tab:{nid}", f"把欠{w.name(nid)}的飯錢還上（{t['amt']}文）", "here"))
    if free_gruel_open(w):
        out.append(act_("alms_gruel", "到廟前排隊，領一碗善堂施的粥", "here"))
    sh = active_shock(w)
    if sh and sh["kind"] == "refugees" and w.player["location"] == "temple" and w.player["money"] >= ALMS_COST \
            and w.player.get("gruel_day") != w.day:
        out.append(act_("gruel", f"在廟前替逃難的人煮一鍋粥（{ALMS_COST}文）", "here"))
    if sh and sh["kind"] == "convoy" and w.player["location"] == "inn":
        from .vocation import can_work

        if can_work(w) and w.period in (0, 1, 2, 3):
            out.append(act_("convoy", "替過路的鏢隊看車、搬貨", "here"))
    return out


# 善堂施粥：不看交情、不看出身，誰餓著、身上又買不起一頓飯，清晨到上午都能去土地廟前領一碗。一天一碗。
# 這是剛到鎮上、誰也不認識的人的保底；熟人賒飯（交情）、碼頭零工（力氣）是往上爬的路。
GRUEL_PERIODS = (0, 1)
GRUEL_HEAL = 3


def free_gruel_open(w) -> bool:
    p = w.player
    return (p["location"] == "temple" and w.period in GRUEL_PERIODS and p.get("hungry_days", 0) > 0
            and p["money"] < meal_price(w) and p.get("alms_gruel_day") != w.day)


def alms_gruel(w):
    from .world import COST

    p = w.player
    p["alms_gruel_day"] = w.day
    p["hungry_days"] = 0
    w.heal("player", GRUEL_HEAL)
    sim.beat(w, "action", speech.pick(w, "_alms_gruel", ALMS_GRUEL_TEXT))
    sim.advance(w, COST["eat"])


ALMS_GRUEL_TEXT = [
    "善堂的人在廟前支起大鍋，排隊的多是些衣衫破舊的人。輪到你時，勺子在鍋底颳了一下，盛了一碗稀粥給你。不飽，總算不餓了。",
    "你跟著幾個乞丐排在廟前，接過一碗照得見人影的稀粥，蹲在台階上喝完了。肚子裡總算有了點熱的。",
    "施粥的老人看了你一眼，沒多問，舀了滿滿一碗給你。你捧著碗喝得一滴不剩。",
]


def eat_credit(w, nid: str):
    from .player import EAT_HEAL
    from .world import COST

    p = w.player
    price = meal_price(w)
    t = tab(w).setdefault(nid, {"amt": 0, "day": w.day})
    t["amt"] += price
    p["hungry_days"] = 0
    w.heal("player", EAT_HEAL)
    sim.beat(w, "action", f"{w.name(nid)}擺了擺手：「先吃吧，記在帳上。」你埋頭吃完，總算緩過一口氣。")
    sim.advance(w, COST["eat"])


def pay_tab(w, nid: str):
    t = tab(w).pop(nid, None)
    if not t:
        return
    w.transfer("player", nid, t["amt"])
    w.adjust_opinion(nid, "player", 3 if w.day - t["day"] <= TAB_DAYS else 1)
    sim.beat(w, "action", f"你把欠{w.name(nid)}的{t['amt']}文飯錢還上了。{w.name(nid)}點點頭，把帳上那一筆劃掉。")


ALMS_COST = 8
ALMS_GIFT = 3


def maybe_alms(w):
    """餓了兩天以上、臉色發青：身邊心腸軟、手頭還寬的人，可能看不下去，塞幾文錢讓你去買吃的。一天最多一次。"""
    p = w.player
    if p.get("hungry_days", 0) < 2 or p.get("alms_day") == w.day or p["money"] >= meal_price(w) or w.pending:
        return
    from .player import asleep, jailed

    if jailed(w):
        return
    givers = [nid for nid in w.present_npcs(p["location"]) if w.npcs[nid]["traits"]["kind"] >= 6
              and w.money(nid) >= 10 and w.opinion(nid, "player") >= -5 and not asleep(w, nid)]
    if not givers:
        return
    p["alms_day"] = w.day
    if not w.roll(45, "choice"):
        return
    g = w.rng.choice(sorted(givers))
    amt = w.transfer(g, "player", max(ALMS_GIFT, meal_price(w)))
    fid = w.add_fact("help_money", {"giver": g, "receiver": "player"}, place=p["location"], data={"amount": amt},
                     secrecy="public", importance=1, known_by=[g, "player"],
                     witnesses=sim.witnesses_at(w, p["location"], exclude=(g,)))
    sim.beat(w, "action", f"{T.seen_name(w, g)}看你臉色發青，硬塞了{amt}文給你：「先去買點東西填填肚子。」", fid)


def gruel(w):
    from .world import COST

    p = w.player
    p["gruel_day"] = w.day
    w.add_money("player", -ALMS_COST)
    here = [n for n in w.present_npcs("temple") if not w.npcs[n].get("bedridden")]
    fid = w.add_fact("charity", {"giver": "player"}, place="temple", secrecy="public", importance=2,
                     witnesses=sim.witnesses_at(w, "temple", exclude=("player",)))
    w.player["deeds"].append(fid)
    w.learn("player", fid, "self")
    for nid in here:
        w.adjust_opinion(nid, "player", 4)
    sim.beat(w, "action", "你買了米，借廟裡的大鍋熬了一鍋稀粥。逃難的人排著隊，一碗一碗地接過去，有人朝你作揖。", fid)
    sim.advance(w, COST["work"])


CONVOY_PAY = (5, 1.0, 3)


def convoy(w):
    from .player import prowess
    from .vocation import spend_work
    from .world import COST

    base, per, luck = CONVOY_PAY
    pay = int((base + prowess(w) * per + w.rng.randint(0, luck)) * effort(w, "convoy"))
    spend_work(w)
    w.add_money("player", pay)
    w.hurt("player", 3)
    w.add_fact("player_work", {"who": "player"}, place="inn", secrecy="public", importance=1,
               witnesses=sim.witnesses_at(w, "inn", exclude=("player",)), log=False)
    tell_slip(w, pay)
    sim.beat(w, "action", f"你替鏢隊把貨箱一口口搬上車，又守了一陣車，鏢頭數了{pay}文給你。")
    sim.advance(w, COST["work"])


def tab_daily(w):
    for nid, t in tab(w).items():
        if nid in w.npcs and w.day - t["day"] > TAB_DAYS:
            w.adjust_opinion(nid, "player", -2)


# ---------------------------------------------------------------- 帶著大錢進鎮的人
MARK_MONEY = 40
MARK_FRESH_DAYS = 4      # 剛進鎮這幾天，一身好衣裳最顯眼
MARK_FRESH_PCT = 40      # 還沒被摸過的頭幾天，每天被盯上的機率
MARK_LATER_PCT = 12      # 之後錢袋鼓（≥80 文）時，每天的機率
MARK_LATER_MONEY = 80


def mark_daily(w):
    """出身闊綽（`upkeep` 有設定）的人容易被盯上：剛進鎮、還沒被摸過的頭幾天機率高，之後錢多就偶爾再來。
    每天各自擲骰（違規冒險那一類），每一次都記進隱藏的擲骰日誌；沒有排定「哪一天一定會發生」。"""
    from .player import BACKGROUNDS, jailed

    p = w.player
    if not p.get("arrived", True) or jailed(w) or not BACKGROUNDS.get(p["background"], {}).get("upkeep"):
        return
    since = w.day - (w.day_offset + 1)          # 進鎮後第幾天；進鎮當天還沒在人堆裡擠過
    if since < 1 or p["money"] < MARK_MONEY:
        return
    fresh = since <= MARK_FRESH_DAYS and not p.get("marked")
    if fresh:
        pct = MARK_FRESH_PCT
    elif p["money"] >= MARK_LATER_MONEY:
        pct = MARK_LATER_PCT
    else:
        return
    if not w.roll_logged("heir_pickpocket", pct, "risk", fresh=fresh, money=p["money"]):
        return
    from .behaviors import thief_weight

    t = w.pick_weighted([(nid, thief_weight(n)) for nid, n in sorted(w.npcs.items())
                         if w.free(nid) and not n.get("bedridden")])     # 老實人也可能，只是份量很小
    if not t:
        return
    got = w.transfer("player", t, max(8, p["money"] // 6))
    fid = w.add_fact("theft", {"thief": t, "victim": "player"}, place="market", data={"amount": got},
                     secrecy="secret", importance=3, known_by=[t])
    w.flags.setdefault("_undiscovered", []).append(fid)
    p["marked"] = p.get("marked", 0) + 1
    p.setdefault("pressure", []).append({"day": w.day, "kind": "pickpocket"})
    sim.beat(w, "system", f"你數了數錢袋，少了{got}文——昨天在人堆裡擠過，一身好衣裳太顯眼，不知道什麼時候被人摸了去。")


# ---------------------------------------------------------------- 鎮外的衝擊
# start／end 是一件事的內容，跟其他事實的文字一樣不帶句尾標點（句號由說出口、寫進見聞錄的那一層加）
SHOCKS = {
    "herb_short": {"days": (2, 3), "demand": {"med": 0.4},
                   "start": "上游的藥材船遲遲沒到，濟世堂的藥櫃空了好幾格，藥價跟著往上翻",
                   "end": "藥材船總算靠了岸，濟世堂的藥櫃又補上了"},
    "levy": {"days": (2, 3), "demand": {"lore": 0.5, "trade": 0.2},
             "start": "衙門貼出告示加徵一筆糧錢，家家戶戶都得掏錢，米價也跟著漲了",
             "end": "徵糧的差役走了，米價慢慢落了回來"},
    "refugees": {"days": (2, 3), "demand": {"med": 0.2},
                 "start": "鄰鎮發了水，一撥逃難的人沿著官道進了鎮，土地廟一下子擠滿了人",
                 "end": "逃難的人有的往下一站去了，土地廟清靜了些"},
    "convoy": {"days": (2, 2), "demand": {"trade": 0.3, "lore": 0.2},
               "start": "一支過路的鏢隊在孫記客棧歇腳，正招人手看車搬貨，客棧的房錢也跟著漲了",
               "end": "鏢隊一早上了路，客棧空了下來"},
    "cold_wave": {"days": (2, 3), "demand": {"med": 0.3},
                  "start": "這幾天忽冷忽熱，鎮上不少人著了風寒，咳嗽聲此起彼落",
                  "end": "天氣穩了下來，街上咳嗽的人少了"},
}
SHOCK_GAP = (4, 6)      # 一次衝擊開始之後，至少隔幾天才可能有下一次
SHOCK_DUE_PCT = 60      # 到期之後每天擲一次要不要來（不排定哪一天一定來；平均間隔約跟舊的五到七天一樣）


def active_shock(w) -> dict | None:
    sh = w.flags.get("_shock")
    return sh if sh and sh["until"] >= w.day else None


def announce(w, text: str, kind: str, start: bool):
    text = T.bare(text)
    fid = w.add_fact("news", {}, data={"text": text, "shock": kind, "phase": "start" if start else "end"},
                     importance=3 if start else 1)
    for nid, n in w.npcs.items():
        if n["status"] in ("normal", "jailed"):
            w.learn(nid, fid, "town")
    from .player import jailed

    if w.player.get("arrived", True) and not jailed(w):
        w.learn("player", fid, "town")
        sim.beat(w, "news", text + "。", fid)
    return fid


def shocks_daily(w):
    sh = w.flags.get("_shock")
    if sh and sh["until"] == w.day - 1:
        end_shock(w, sh)
    if "_shock_next" not in w.flags:
        w.flags["_shock_next"] = w.day + w.rng.randint(*SHOCK_GAP)
    if active_shock(w):
        during(w, w.flags["_shock"])
        return
    from . import tide

    # 潮汐（只在量測裡掛上）：「鎮外衝擊」那一類的倍率；關著時恆為 1
    if w.day < w.flags["_shock_next"] or not w.roll(tide.scale(w, "shock", SHOCK_DUE_PCT), "odds"):
        return
    tide.hit(w, "shock")
    kind = w.rng.choice(sorted(k for k in SHOCKS if not (sh and sh["kind"] == k)))
    lo, hi = SHOCKS[kind]["days"]
    sh = {"kind": kind, "start": w.day, "until": w.day + w.rng.randint(lo, hi) - 1}
    w.flags["_shock"] = sh
    w.flags["_shock_next"] = w.day + w.rng.randint(*SHOCK_GAP)
    start_shock(w, sh)
    during(w, sh)


def start_shock(w, sh: dict):
    kind = sh["kind"]
    sh["fact"] = announce(w, SHOCKS[kind]["start"], kind, True)
    w.bump(f"shock:{kind}")
    if kind == "herb_short":
        w.medicine_stock = 0
    elif kind == "levy":
        for nid, n in w.npcs.items():
            if w.free(nid) and not n.get("traveler") and n["money"] >= 20:
                w.add_money(nid, -min(30, n["money"] // 10), why="levy")
                w.stress(nid, 8)
    elif kind == "refugees":
        for _ in range(w.rng.randint(1, 2)):
            sim.spawn_drifter(w)
    elif kind == "cold_wave":
        healthy = [nid for nid, n in w.npcs.items() if w.free(nid) and n["condition"] == "healthy"
                   and not n.get("bedridden") and not n.get("traveler")]
        w.rng.shuffle(healthy)
        for nid in healthy[:w.rng.randint(2, 3)]:
            n = w.npcs[nid]
            n["condition"] = "ill"
            n["ill_days"] = w.rng.randint(2, 4)
            w.hurt(nid, 15)
            mind.add_thing(w, "inflamed", host=nid, origin="ill")
            w.add_fact("ill", {"who": nid}, place=n["home"], secrecy="public", importance=2,
                       causes=[sh["fact"]], known_by=[nid] + w.family_of(nid))


def during(w, sh: dict):
    kind = sh["kind"]
    if kind == "herb_short":
        w.medicine_stock = 0
    elif kind == "convoy":
        # 會拳腳的人被鏢隊雇去押一段路，多了一份進帳
        for nid, n in w.npcs.items():
            if w.free(nid) and "martial" in mind.mind(n)["domains"] and not n.get("traveler"):
                w.add_money(nid, 8, why="convoy_npc")


def end_shock(w, sh: dict):
    kind = sh["kind"]
    if kind == "herb_short":
        w.medicine_stock = max(w.medicine_stock, 2)
        w.flags["_restock_day"] = w.day
    announce(w, SHOCKS[kind]["end"], kind, False)


# ---------------------------------------------------------------- 每天清晨
def daily(w):
    """sim.day_start 在經濟結算之後呼叫：同行少掉的進帳、鎮外衝擊、賒帳、出身的壓力。"""
    for nid, r in rivals(w).items():
        if r.get("taken") and nid in w.npcs:
            w.add_money(nid, -(r["taken"] // 2), why="rival_loss")
            r["taken"] = 0
    shocks_daily(w)
    tab_daily(w)
    mark_daily(w)
