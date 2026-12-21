"""出身與技能進到世界裡：「只有你做得到」的事。

- 懂醫的人看得出誰病著，可以替人看診、施治；看好了，病人會照自己的家底付一點診金（玩家的收入來源之一）。
  看診與施治都走自由行動的同一條路（`act.resolve`）：看到什麼由玩家的感官與見識決定，治不治得好由世界決定。
- 跟同行（見識有重疊的人）可以聊行話：對方挑一件那一行的事告訴你——醫者聊病人、練武的聊打架、做生意的聊錢。
  這是通用規則，不是寫死哪個出身配哪個人。
- 擺攤營生：會的那一門手藝能在市集換錢（識字的代寫書信、懂醫的擺攤看病、懂生意的替人估貨……）。
  一樣是通用規則：看玩家實際有的見識（出身＋技能＋裁定後的天賦），不看出身名字。
- 力氣有限：一天最多做 `WORK_PER_DAY` 趟正經的活（碼頭扛貨、店家打雜、擺攤都算），做完了就要等明天。
  這是讓老實過日子「活得下去、但發不了大財」的那道閘。
- 這裡只產生動作與它的結果；動作 id 一樣由伺服器產生、驗證。
"""

from __future__ import annotations

from . import mind, sim, speech
from .content import text as T
from .world import COST

MED_DOMAINS = {"medicine_trad", "medicine_modern", "herbal"}

# 每一門見識：聊起來叫什麼、那一行的人會聊哪一類事
DOMAIN_TALK = {
    "medicine_trad": ("醫術", {"ill", "worse", "recovered", "medicine", "death"}),
    "medicine_modern": ("醫術", {"ill", "worse", "recovered", "medicine", "death"}),
    "herbal": ("藥材", {"ill", "worse", "recovered", "medicine"}),
    "martial": ("拳腳功夫", {"fight", "debt_beating", "rescue", "revenge_vow"}),
    "neigong": ("內家功夫", {"fight", "rescue"}),
    "trade": ("生意", {"trader", "loan", "loan_repaid", "property_seized", "wages_unpaid", "rent_unpaid", "gamble_win"}),
    "lore": ("學問", {"letter", "news", "accusation"}),
}
FEE_CAP = 10          # 一次診金最多幾文
FEE_SHARE = 4         # 病人拿出家底的幾分之一（家底不夠就少給，甚至不給）


WORK_PER_DAY = 2      # 一天最多做幾趟活（每趟一個時辰）

# 擺攤：哪一門見識能在市集換錢、怎麼說、一位客人付幾文、一個時辰裡每位路過的人上門的機會（%）
STALL = {
    "lore": ("在市集擺張桌子，替人代寫書信", "替人寫了幾封家書、念了兩張契紙", 3, 50),
    "medicine_trad": ("在市集擺攤替人看病", "替人號脈、看舌苔、開了方子", 4, 40),
    "herbal": ("在市集擺攤賣些自己配的藥草", "把配好的藥草一小包一小包地賣出去", 5, 50),   # 自己上山採的鮮藥草：要本錢、會枯、採一趟花掉整個早上，一包賣得比代寫書信貴（4 文時郎中比扛貨還窮，2026-12-14 Cody 定 5 文）
    "medicine_modern": ("在市集擺攤替人看病", "替人看了傷口、問了病情", 4, 40),
    "trade": ("在市集替攤販吆喝、幫人估貨抽成", "替人看貨、喊價，抽了幾成佣錢", 3, 50),
    "engineering": ("在市集擺攤替人修補家什", "補了兩口鍋、修了一把斷了柄的鋤頭", 3, 50),
}
# 只來了一位客人的時候：做了多少事照實寫（第三輪試玩：收 12 文和收 3 文寫的是同一句「替人寫了幾封家書」）
STALL_ONE = {
    "lore": "等了半天，只替一個人寫了封家書",
    "medicine_trad": "只有一個人上門，號了脈、開了張方子",
    "herbal": "只賣出去一小包藥草",
    "medicine_modern": "只有一個人上門，看了看傷口、問了問病情",
    "trade": "只替一個攤販喊了一回價，抽了點佣錢",
    "engineering": "只補了一口鍋",
}
# 擺攤的敘事框：一天可能擺兩趟，同一句天天出現會很膩，輪著用（措辭用文字專用亂數，不動世界）
STALL_DONE = ["你{label}，一個時辰下來，{done}，收了{pay}文。",
              "你{label}，{done}，一個時辰過去，攢下{pay}文。",
              "一個時辰裡，你{label}，{done}，前後進帳{pay}文。",
              "你{label}，{done}，一個時辰後數了數錢，共{pay}文。",
              "你{label}，忙了一個時辰，{done}，錢袋裡多了{pay}文。",
              "這一個時辰，你{label}，{done}，算下來得了{pay}文。"]
STALL_PERIODS = (1, 2, 3)   # 上午到傍晚
STALL_EARLY = "攤販們還在卸貨搭棚，要到上午才開市，那時再來擺攤"
STALL_LATE = "市集已經收了，擺攤要等明天上午"
STALL_SLOTS = 4             # 一個時辰最多招呼得了幾位客人（一門手藝的進帳上限由此而來，各門手藝才不會差太遠）
PATIENT_SLOTS = 2           # 一位具名的病人要看多久（以客人數算）
STALL_PASSERS = 3           # 市集上除了眼前的熟面孔，一個時辰裡還會有幾個路人可能上門


def worked_today(w) -> int:
    rec = w.player.get("worked") or {}
    return rec.get("n", 0) if rec.get("day") == w.day else 0


def can_work(w) -> bool:
    return worked_today(w) < WORK_PER_DAY


def spend_work(w):
    w.player["worked"] = {"day": w.day, "n": worked_today(w) + 1}


# 出身裡哪幾門是「吃飯的手藝」：郎中本來就靠看病賣藥過活、貨郎靠買賣、書生靠筆墨。
# 其他出身帶來的見識只是見過、聽過（少爺從小看家裡做生意，懂得看人有沒有錢，卻不會站在攤子後面招呼客人）——
# 夠聊行話、估人家底，不夠擺攤。
BACKGROUND_CRAFTS = {"herbalist": {"herbal", "medicine_trad"}, "peddler": {"trade"}, "scholar": {"lore"}}


def craft_domains(e: dict) -> set[str]:
    """拿得出手、能換錢的手藝：選的技能、出身本行、天賦裁定後帶來的學識。"""
    from .content.nature import SKILLS

    out = set(BACKGROUND_CRAFTS.get(e.get("background"), ()))
    for s in e.get("skills", []):
        sk = SKILLS.get(s, {})
        out |= set(sk.get("crafts", sk.get("domains", [])))     # 技能帶來的見識不一定都是能擺攤的手藝（crafts）
    for rec in e.get("talents", []):
        out |= set(rec.get("granted", {}).get("domains", []))
    return out & domains(e)


def stall_trades(w) -> list[str]:
    """玩家實際會、而且能在市集換錢的那幾門（同一種說法只列一次）。只算真正的手藝（craft_domains）。"""
    seen, out = set(), []
    for d in sorted(craft_domains(w.player)):
        if d in STALL and STALL[d][0] not in seen:
            seen.add(STALL[d][0])
            out.append(d)
    return out


def work_actions(w) -> list[dict]:
    """此地能做的正經營生（碼頭扛貨在 player.py，這裡是擺攤），以及力氣用完時的提示。"""
    from .content.locations import NIGHT_PERIODS
    from .player import act_

    loc = w.player["location"]
    here = (loc == "dock" and w.period not in NIGHT_PERIODS) or (loc == "market" and w.period in STALL_PERIODS)
    if not here:
        if loc == "market" and stall_trades(w):
            # 會擺攤的人來早了或來晚了：說清楚什麼時候開市，不讓攤子無聲無息地不見
            why = STALL_EARLY if w.period < STALL_PERIODS[0] else STALL_LATE
            return [act_("stall_closed", why, "here", hint="info")]
        return []
    if not can_work(w):
        return [act_("tired", "今天的力氣已經用完了，明天再說", "here", hint="info")]
    if loc != "market":
        return []
    from . import herbs

    out = []
    for d in stall_trades(w):
        if d == "herbal" and not herbs.count(w):
            # 賣的藥草要自己上山採：身上沒有就擺不了，說清楚為什麼
            out.append(act_("stall_empty:herbal", "身上沒有藥草可賣，得先上山採些回來", "here", hint="info"))
        else:
            out.append(act_(f"stall:{d}", STALL[d][0], "here"))
    return out


def do_stall(w, domain: str):
    """擺一個時辰的攤。客流＝需求 × 口碑 × 競爭 × 力氣（`market.stall_odds`），每個可能上門的人各擲一次骰；全是白盒規則。
    看病的攤子還可能有鎮上認得的病人找上門（`market.named_patient`）。"""
    from . import market, sim
    from .world import COST

    label, done, price, pct = STALL[domain]
    loc = "market"
    present = [n for n in w.present_npcs(loc) if w.npcs[n]["status"] == "normal"]
    odds = market.stall_odds(w, domain, pct, market.effort(w, "stall"))
    spend_work(w)
    market.note_stall(w)
    patient = market.named_patient(w, domain)
    start = w.clock
    if patient:
        market.see_patient(w, patient, domain)     # 看診、施治花的工夫算在這一個時辰裡
    customers = sum(1 for _ in range(STALL_PASSERS + odds["extra"] + min(3, len(present))) if w.roll(odds["pct"], "choice"))
    # 一個時辰就那麼點工夫：招呼得了的客人有限；具名的病人看得久，占掉兩個人的工夫
    customers = min(customers, STALL_SLOTS - (PATIENT_SLOTS if patient else 0))
    sold_out = False
    if domain == "herbal":
        # 賣的是自己上山採的藥草：一位客人買走一把，帶來的賣完了，後來的客人只好空手走
        from . import herbs

        have = herbs.count(w)
        sold_out = customers > have
        customers = herbs.take(w, min(customers, have))
    each = price + (1 if odds["demand"] >= 1.5 else 0)     # 生意好的時候，價錢也硬氣些
    pay = customers * each
    market.tell_slip(w, customers)     # 熬夜失手那一句等這一趟有沒有客人出來才挑
    color = market.stall_color(w, domain, odds, customers) + ("帶來的藥草賣光了，後來的客人只好空手走。" if sold_out else "")
    if pay:
        w.add_money("player", pay)
        done_now = STALL_ONE.get(domain, done) if customers == 1 else done     # 做了多少事照實寫
        sim.beat(w, "action", T.fill(speech.pick(w, "_stall", STALL_DONE), label=label, done=done_now, pay=pay) + color)
        line = market.add_rep(w, market.family(domain), 1)
        if line:
            sim.beat(w, "action", market.REP_LINES[line])
    else:
        sim.beat(w, "action", "你在市集守了一個時辰，" + ("雨下個不停，" if w.weather == "雨" else "") + "沒有人上門。" + color)
    market.note_competition(w, domain, pay)
    from .player import footprint

    footprint(w, f"頭一回{label}，" + (f"收了{pay}文。" if pay else "那天沒有人上門。"), key=f"stall:{domain}")
    w.add_fact("player_work", {"who": "player"}, place=loc, secrecy="public", importance=1,
               witnesses=sim.witnesses_at(w, loc, exclude=("player",)), log=False)
    for nid in present:
        w.adjust_opinion(nid, "player", 1)
    sim.advance(w, max(0, COST["work"] - (w.clock - start)))


def domains(e: dict) -> set[str]:
    return set(mind.mind(e)["domains"])


def unwell(w, nid: str) -> bool:
    """看得出來不舒服：病著、帶著傷、躺著起不來。這是外表看得到的樣子，不是讀別人的病歷。"""
    n = w.npcs[nid]
    return n["status"] == "normal" and (n["condition"] != "healthy" or n["health"] < 70 or bool(n.get("bedridden"))
                                        or n.get("symptom_until", -1) >= w.day)


def treat_modality(w) -> str | None:
    """玩家實際會的施治方式（世界裁定過的能力）：會用藥的用藥，會推拿診治的施治。"""
    mods = {a["modality"] for a in w.player.get("abilities", [])}
    return "chemical" if "chemical" in mods else "care" if "care" in mods else None


def shared_trades(w, nid: str) -> list[str]:
    """玩家跟這個人有交集的那幾門見識（依 DOMAIN_TALK 的說法去重）。"""
    common = domains(w.player) & domains(w.npcs[nid])
    seen, out = set(), []
    for d in sorted(common):
        if d in DOMAIN_TALK and DOMAIN_TALK[d][0] not in seen:
            seen.add(DOMAIN_TALK[d][0])
            out.append(d)
    return out


def actions_for(w, nids, talking: bool = False) -> list[dict]:
    from .player import act_, asleep

    out = []
    p = w.player
    med = bool(domains(p) & MED_DOMAINS)
    mod = treat_modality(w)
    for nid in nids:
        if nid not in w.npcs or asleep(w, nid) or not unwell(w, nid):
            continue
        name = w.name(nid) if nid in p["met"] else f"那個{w.npcs[nid]['role']}"
        if med:
            out.append(act_(f"diagnose:{nid}", f"替{name}看看哪裡不舒服", "role"))
        if mod and p.get("treated", {}).get(nid) != w.day:   # 同一個人一天治一次就夠了，再治也只是折騰人家
            out.append(act_(f"cure:{nid}", f"替{name}{'抓藥用藥' if mod == 'chemical' else '推拿施治'}", "role"))
    if talking and nids:
        nid = nids[0]
        done = p.get("shop_talk", {}).get(nid) == w.day
        # 同行的話一天只聊一回：兩人有好幾門共同的手藝，也只給一個入口（哪一門照日子輪），免得選項擠爆首層
        trades = list(shared_trades(w, nid))
        if trades and not done:
            d = trades[w.day % len(trades)]
            out.append(act_(f"shoptalk:{d}", f"跟{w.name(nid)}聊聊{DOMAIN_TALK[d][0]}上的事", "talk"))
    return out


def do(w, kind: str, arg: str):
    if kind == "diagnose":
        return diagnose(w, arg)
    if kind == "cure":
        return cure(w, arg)
    if kind == "shoptalk":
        return shoptalk(w, arg)
    if kind == "stall":
        return do_stall(w, arg)
    if kind == "tired":
        from . import sim

        sim.beat(w, "system", "你今天已經做了兩趟活，渾身痠軟，再做下去只會傷了身子。")


def diagnose(w, nid: str):
    """看診＝仔細察看一個人（觸診、聞、問）。看到什麼、當它是什麼病，都出自玩家自己的感官與見識。"""
    from . import act

    act.resolve(w, {"verb": "examine", "target": f"p:{nid}", "purpose": "learn", "means": None, "modality": None,
                    "text": "", "deep": True, "hypothesis": None})


def cure(w, nid: str):
    """施治：走自由行動的「醫治」。有效時病人依家底付診金；家底薄的給不起，玩家也照樣幫了。"""
    from . import act

    w.player.setdefault("treated", {})[nid] = w.day
    before = len(w.player["deeds"])
    act.resolve(w, {"verb": "treat", "target": f"p:{nid}", "purpose": "help", "means": None,
                    "modality": treat_modality(w), "text": "", "deep": False, "hypothesis": None})
    new = [w.facts[f] for f in w.player["deeds"][before:] if f in w.facts]
    if any("relief" in f["data"].get("effects", []) for f in new):
        pay_fee(w, nid)


def pay_fee(w, nid: str):
    n = w.npcs[nid]
    paid = w.player.setdefault("fees", {})
    if paid.get(nid) == w.day or w.opinion(nid, "player") < -10:
        return
    fee = min(FEE_CAP, n["money"] // FEE_SHARE)
    paid[nid] = w.day
    if fee <= 0:
        sim.beat(w, "action", f"{T.seen_name(w, nid)}拿不出錢來，只是一個勁地道謝。")
        w.adjust_opinion(nid, "player", 3)
        return
    w.transfer(nid, "player", fee)
    w.adjust_opinion(nid, "player", 2)
    sim.beat(w, "action", f"{T.seen_name(w, nid)}執意塞給你{fee}文，算是診金。")


def shoptalk(w, domain: str):
    """跟同行聊行話：對方挑一件那一行裡你還不知道的事說給你聽；沒有新鮮事，就只是聊得投機。一天一次。"""
    from . import dialogue

    nid = w.player["talking_to"]
    label, types = DOMAIN_TALK[domain]
    w.player.setdefault("shop_talk", {})[nid] = w.day
    w.adjust_opinion(nid, "player", 3)
    if not dialogue.share_one(w, nid, None, lead=True, types=types):
        sim.beat(w, "action", f"你跟{w.name(nid)}聊了好一陣{label}上的門道，彼此都覺得遇到了懂行的人。")
    sim.advance(w, COST["talk"])
