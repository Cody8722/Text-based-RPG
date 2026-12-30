"""世界模擬：時間、作息、每日規則、催收、辦案、行商、調皮事件、新面孔。

世界不只在玩家動的時候動：玩家每做一件事都會花時間，時間一過，所有 NPC 照自己的作息與需要行動，
每天清晨結算一次經濟、債務、病情與案件。玩家只是世界裡的其中一個行動者。
"""

from __future__ import annotations

from string import Formatter

from . import office
from . import behaviors, townmap, care, mind, night, reactions, street
from .content import text as T
from .content.locations import LOCATIONS, NIGHT_PERIODS, OPEN_AIR, SLEEP_QUARTERS
from .content.npcs import (DRIFTER_GENDER, DRIFTER_GIVEN_F, DRIFTER_GIVEN_M, DRIFTER_MARKS, DRIFTER_ROLES,
                           DRIFTER_SURNAMES)
from .world import PERIOD_DAYS, TICKS_PER_DAY, TICKS_PER_PERIOD, World, make_npc, rare_pct

MEDICINE_PRICE = 30
DOCTOR_FEE = 15
MAX_MED_STOCK = 6
MISCHIEF_P30 = 50     # 一局 30 天裡大約一半的局，「上天」會出手一次（每天擲一次，倒算出每天約 2.3%）
DEEP_NIGHT_PERIOD = 5


# ---------------- 對玩家的輸出片段 ----------------
def beat(w: World, kind: str, text: str, fid: str | None = None, tag: dict | None = None, **extra):
    """extra：給說書人的結構資訊（例如抵達片段的 scene="establish"／"return"），不影響世界。
    tag：這一句的結構化標籤（輸出層，見 TAG_KEYS）：句子在講什麼（what）、跟夜禁坊門有沒有關（night）、
    要去哪（goal）、說到哪個地方（place）、說的是誰（who）。只給 playcheck 讀，不送前端、不進存檔、不回頭影響世界。
    here：這個片段發生的當下，玩家身邊有誰（動作花了時間、有人照作息離開之後，說書人仍知道剛才誰在場）。
    tick：這個片段發生在哪一刻（playcheck 用來判斷「同一刻」；不進前端）。"""
    loc = w.player.get("location")
    here = w.present_npcs(loc) if loc else []
    b = {"kind": kind, "text": text, "fid": fid, "here": here, "tick": w.clock, **extra}
    from . import tags

    got = tags.collect(w, text)          # 產生這句零件時記下的來源（點了誰、講哪件事……，見 tags.py）
    if tag:
        bad = set(tag) - TAG_KEYS
        if bad:
            raise ValueError(f"未知的標籤欄位：{sorted(bad)}")
        got.update(tag)
    if got:
        b["tag"] = got
    w.feed.append(b)


# 句子標籤的欄位（白名單；新增欄位要在這裡登記，playcheck 才讀得到）
TAG_KEYS = {"what", "night", "goal", "place", "who",
            # 第二批（tags.collect 從來源紀錄收進來的）：
            "mentions",      # 點了誰：[{id, how: name/role, text, at, quoted}]
            "facts",         # 說到哪幾件事（fid）
            "whens",         # 用了哪個時間詞：[[詞, 那件事的 fid]]
            "chains",        # 好幾件事串成一句時，每一段講誰、講哪幾件事、怎麼接上（speech._chain；playcheck C1 讀）
            "claims",        # 照條件挑的描寫說了什麼：[[哪個地方, 條件（人數階 lo/hi、open、night……）, 那一截文字]]
            "opening",       # 用了場面開場的句型（場面或事實的種類）
            "bystander",     # 旁人反應出自哪一種場面的反應表
            "mood",          # 鎮民提起玩家的事時的口氣（speech.deed_remark：bad…、good、sorry…）
            "outcome",       # 自由行動結果的種類（no_one、unread、give、none_here、none_to_take）
            "verbatim",      # 照錄的話（玩家自己打的字）在句子裡的位置：[[起, 迄, 誰說的]]
            "again"}         # 「不是頭一回了」那半句：[故事種類, 站哪一邊說（dunner／fighter／plain）]         # 「不是頭一回了」那半句：[故事種類, 站哪一邊說（dunner／fighter／plain）]


def player_here(w: World, place: str) -> bool:
    p = w.player
    return p["location"] == place and p.get("jailed_until", 0) < w.day


def emit(w: World, fid: str, place: str | None):
    """事件發生後，決定玩家看不看得到、聽不聽得到。"""
    f = w.facts[fid]
    if place and w.player["location"] == place and fid in w.player["knows"]:
        tpl = (T.WITNESS.get(f["type"] + "_run") if f["data"].get("ran") else None) or T.WITNESS.get(f["type"])
        # 這裡原本就抽一次世界亂數挑句子（歷史包袱）；接場面的時候照樣抽，世界走向才跟原本一模一樣
        text = fmt(w, w.rng.choice(tpl), f) if tpl else None
        from . import scene

        follow = scene.follow_text(w, f, place)
        if follow is not None:
            # 玩家剛在這裡看完開場、做了決定：只寫接下來怎麼了，不把開場再講一遍（""＝玩家自己那句已經交代了）
            if follow:
                beat(w, "witness", follow, fid, tag={"what": "scene_follow"})
            return
        # 照開場句型（WITNESS）寫的那一句：記下「這是開場的寫法」，接場面時不該再出現
        beat(w, "witness", text or T.fact_text(w, f, as_seen=True), fid, tag={"opening": [f["type"]]} if text else None)
    elif place and w.player["location"] and f["type"] in T.DISTANT and place in townmap.neighbors(w, w.player["location"]):
        beat(w, "distant", T.DISTANT[f["type"]], None)


def fmt(w: World, tpl: str, f: dict, names: dict | None = None) -> str:
    """玩家親眼看到的那一句：認識的人叫名字，不認識的只說身分（同一個人第二次出現叫「那個某某」）。
    names：呼叫的人已經決定好的叫法（key → (第一次, 之後)），例如場面開場交代過的人一律叫「那個某某」。"""
    names = names or T.seen_names(w, f["roles"])
    data = {k: v for k, v in f["data"].items() if isinstance(v, (str, int))}
    seen: set[str] = set()
    out = []
    try:
        for lit, field, spec, conv in Formatter().parse(tpl):
            if out and out[-1].endswith("的") and lit.startswith("的"):
                lit = lit[1:]                    # 「替人收帳的」＋「的手」：只留一個「的」
            out.append(lit)
            if field is None:
                continue
            if field in names:
                out.append(names[field][1] if field in seen else names[field][0])
                seen.add(field)
            elif field == "property":
                # 產業名帶著主人的名字（「某某的雜貨攤」）：主人另有欄位照認得規則叫，這裡拿掉那一截（#72）；
                # 其餘還沒對上臉的主人名字也拿掉（#67），免得越權叫出名字
                owner = f["roles"].get("debtor") or f["roles"].get("owner")
                name = T.owned_thing(w, str(data[field]), owner)
                out.append(format(T.unmet_owner_stripped(w, name), spec or ""))
            else:
                out.append(format(data[field], spec or ""))
        return "".join(out)
    except (KeyError, IndexError, ValueError):
        return T.fact_text(w, f, as_seen=True)


def witnesses_at(w: World, place: str, exclude=(), notice_pct: float = 100) -> list[str]:
    out = []
    for nid in w.present_npcs(place):
        if nid in exclude or w.npcs[nid].get("bedridden"):
            continue
        if notice_pct >= 100 or w.roll(notice_pct + w.npcs[nid]["traits"]["gossip"] * 2, "skill"):
            out.append(nid)
    if player_here(w, place) and "player" not in exclude and not w.player.get("sleeping"):   # 睡著的人什麼也沒看見
        if notice_pct >= 100 or w.roll(notice_pct + 10, "skill"):
            out.append("player")
    return out


# ---------------- 作息 ----------------
def bed(n: dict) -> str:
    """一個人夜裡、病倒時待的地方。家就是露天攤位的人（擺在市集、街邊），收了攤回巷子裡的住處睡——
    不會睡在攤子上。"""
    home = n.get("home")
    return SLEEP_QUARTERS if home in OPEN_AIR else home


def npc_location(w: World, n: dict, period: int) -> str | None:
    from . import festival, lost

    lantern = None
    if n["status"] == "normal":
        # 燈節走散的人、找人的人、帶他回去的人（lost.tick 擲過骰，這裡只讀），其次是出門看燈去哪裡
        lantern = lost.where(w, n["id"], period) or festival.spot_of(w, n["id"], period)
    if lantern is not None and not (n.get("bedridden") or n["condition"] == "ill" or n["health"] < 40):
        return lantern            # 燈節出門看燈（入夜時擲過骰，這裡只讀）
    if n["status"] == "normal" and "_seek" in w.flags:
        from . import seek

        hunt = seek.where(w, n["id"], period)
        if hunt is not None:
            return hunt           # 有急事出門找玩家：往打聽到的地方走（seek.tick 擲過骰、問過人，這裡只讀）
    loc = _npc_location(w, n, period)
    if loc == "market" and n["status"] == "normal":
        from . import night

        if not night.market_open(w, period):
            # 開市前、收市後市裡只剩空架子：擺攤的回自己住的地方，其他人回家
            return bed(n) if n.get("home") == "market" else n["home"]
    if loc is not None and n["status"] == "normal" and "_shops" in w.flags:
        from . import privshop

        if privshop.keeps_shop(w, n["id"], period):    # 在家裡偷開店的人，開店的時辰守在家裡
            loc = n["home"]
    if loc is not None and loc == n.get("home") and loc in OPEN_AIR and (
            period == DEEP_NIGHT_PERIOD or n.get("bedridden") or n["condition"] == "ill" or n["health"] < 40):
        return bed(n)
    return loc


def _npc_location(w: World, n: dict, period: int) -> str | None:
    if n["status"] == "jailed":
        return "yamen"
    if n["status"] != "normal":
        return None
    if n.get("bedridden") or n["condition"] == "ill" or n["health"] < 40:
        return n["home"]
    if n.get("grief_until", 0) >= w.day:
        return "tavern" if period in (3, 4) and n["traits"]["vice"] >= 3 else n["home"]
    if not n.get("employed", True):
        day_spot = "dock" if n["money"] < 10 else "street"
        return [n["home"], day_spot, day_spot, "tavern", "den" if n["traits"]["vice"] >= 5 else "tavern", n["home"]][period]
    loc = n["schedule"][period]
    if w.weather == "雨" and loc in ("market", "dock") and period not in NIGHT_PERIODS and w.roll(50, "choice"):
        loc = "tavern" if n["traits"]["vice"] >= 3 else n["home"]
    return loc


def place_npcs(w: World):
    """每個時辰照行程表把人放到該去的地方。有地圖時是沿街走過去，走不完就停在路上（townmap.walk_npc）。"""
    from . import night, townmap, trails

    trails.sync_places(w)         # 玩家的動作、眼前的事把人叫走了：先記下去向
    for n in w.npcs.values():
        target = npc_location(w, n, w.period)
        if n["status"] == "normal":
            here = n.get("location")
            target = trails.avoid(w, n, target)               # 最近出過事的地方，閒逛的人擲骰繞開
            target = night.npc_night_target(w, n, target)    # 深夜出入坊門要敲門說情（有地圖才有）
            night.npc_patrol(w, n, here, target)              # 夜禁時在街上走可能撞上巡夜
            townmap.walk_npc(w, n, target)
        else:
            n["location"] = target
            n.pop("road", None)


# ---------------- 時間推進 ----------------
def advance(w: World, ticks: int):
    for _ in range(max(0, ticks)):
        if w.pending:
            return
        w.clock += 1
        if w.clock % TICKS_PER_PERIOD == 0:
            if w.clock % TICKS_PER_DAY == 0:
                day_start(w)
            period_tick(w)


def advance_to_next_dawn(w: World):
    while not w.pending:
        w.clock += 1
        if w.clock % TICKS_PER_PERIOD == 0:
            if w.clock % TICKS_PER_DAY == 0:
                day_start(w)
                period_tick(w)
                return
            period_tick(w)


def period_tick(w: World):
    from . import trails

    trails.decay(w)                  # 痕跡每個時辰變淡（整數、不碰亂數）
    from . import festival

    festival.plan(w)                 # 上元燈節的入夜、深夜：各人擲骰出不出門看燈、往哪裡去（不是燈節不擲）
    from . import lost

    lost.tick(w)                     # 燈節走散還沒找回的：自己回去、同伴找人、旁人帶回去（各自擲骰）；天亮各自回去
    from . import seek

    seek.tick(w)                     # 有急事的熟人：擲骰出門找玩家、沿路問人、撲空、回去（不知道玩家在哪，不瞬移）
    place_npcs(w)
    festival.note_crowd(w)           # 燈節：各去處實際有多少人，記進隱藏日誌（只讀）
    from . import lost

    lost.note(w)                     # 燈節：結伴的人擠在同一個去處，記進隱藏日誌（只讀）
    lost.drift(w)                    # 燈節：擠在一起的結伴兩人，各對擲骰會不會被人潮沖散
    run_scheduled(w)
    order = [i for i, n in w.npcs.items() if n["status"] == "normal"]
    w.rng.shuffle(order)
    for nid in order:
        if w.pending:
            break
        if w.npcs[nid]["status"] != "normal" or w.npcs[nid].get("bedridden"):
            continue
        if w.npcs[nid]["location"] is None:   # 還走在路上（這個時辰走不到），路上的事之後的支再接
            continue
        if street.maybe_collapse(w, nid):     # 在外頭撐不住、當街倒下（有成因才擲骰），就不再做別的事
            continue
        behaviors.maybe_act(w, nid)
    from . import bonds, privshop, sanction

    sanction.sweep(w)                # 這個時辰新出的打架、偷竊、吵架：眼前有巡的人就可能當場扣下

    privshop.drop_in(w)
    privshop.see(w)
    privshop.patrol(w)
    privshop.notice_player(w)

    bonds.period_hook(w)
    dun_hook(w)
    trails.sync_places(w)            # 這個時辰各人做完自己的事：換了地方的記下去向（不碰亂數）
    from . import footfall

    footfall.record(w)               # 人流熱力圖：各坊這個時辰的進、出、停留（只記錄、不碰亂數）
    from . import sightings

    sightings.record(w)              # 目擊簿：每個地點此刻有誰、誰睡著了（線人第一支，只記錄、不碰亂數）
    from . import informant

    informant.period_hook(w)         # 出賣你的人跟被打聽的人碰上了，就說給他聽（不挪人、不擲骰）
    informant.watch_hook(w)          # 受託留意的人：會不會忘、看見了又碰上你，開不開口（線人第三支）
    ambient(w)
    from . import beads

    beads.tick(w)                    # 珠子熱度：每件麻煩照份量變淡、新出的相關事實加熱（珠串第 2 支，只記錄、不碰亂數）


AMBIENT_COOLDOWN = 6   # 天：同一句路人景象隔這麼多天才會再出現


def ambient(w: World):
    loc = w.player["location"]
    if loc is None or w.player.get("jailed_until", 0) >= w.day:   # 關在拘房裡看不到外頭
        return
    if w.player.get("sleeping"):   # 睡著的人看不到路人小事
        return
    if w.pending:                  # 眼前正鬧著事、等你決定：不在現場交代後面再插一句路人景象
        return
    from . import speech
    from .content.locations import ambient_pool

    if loc in LOCATIONS and speech.chance(w, "_amb", 25):   # 純文字：不消耗 world.rng
        from . import scenery

        pool = ambient_pool(loc, w.period in NIGHT_PERIODS, w.weather, scenery.state(w, loc))
        # 寧可不說也不重複：同一句隔好幾天才再出現
        line = speech.pick_cooled(w, f"_amb:{loc}", pool, AMBIENT_COOLDOWN)
        if line:
            beat(w, "ambient", line)


# ---------------- 排程的事件（催收上門、抓人） ----------------
def schedule(w: World, period: int, kind: str, **data):
    w.flags.setdefault("_sched", [])
    w.flags["_sched"].append({"day": w.day, "period": period, "kind": kind, **data})


def run_scheduled(w: World):
    """到了時辰的排程照順序執行。眼前一出事等玩家決定（pending），後面的排程先擱著、事情了結後的下一個時辰補上：
    不然收帳的人剛擋住你的去路，同一刻又被捕頭扭走，回頭還能收你的錢。"""
    items = w.flags.get("_sched", [])
    keep = []
    for it in items:
        if it["day"] < w.day:
            continue
        if it["day"] == w.day and it["period"] <= w.period and not w.pending:
            if it["kind"] == "collect":
                collection_visit(w, it["loan"])
            elif it["kind"] == "arrest":
                do_arrest(w, it["case"], it["suspect"])
        else:
            keep.append(it)
    w.flags["_sched"] = keep


# ---------------- 每日清晨 ----------------
def day_start(w: World):
    if w.flows is not None:          # 量測用的流水帳：結算前一天、喊影子價（獨立亂數，只記錄）
        w.flows.day_start(w)
    w.weather = "雨" if w.rng.random() < 0.15 else ("陰" if w.rng.random() < 0.25 else "晴")
    w.prosperity += (50 - w.prosperity) // 6
    from . import speech

    if w.player.get("jailed_until", 0) >= w.day:
        pool = T.DAY_OPENERS_JAIL
    else:
        pool = T.DAY_OPENERS_RAIN if w.weather == "雨" else T.DAY_OPENERS
    from . import scenery

    # 「街上已經有人在走動」「第一聲叫賣」照那個地方此刻的樣子挑（第六輪試玩第 6 項）
    beat(w, "day", speech.pick(w, "_day", scenery.choose_at(w, pool, w.player.get("location"))))
    from . import festival

    note = festival.dawn_note(w)     # 曆上的日子（上元燈節前後）：人人都知道
    if note:
        beat(w, "system", note, tag={"what": "lantern_day"})
    for n in w.npcs.values():
        n["talks_today"] = 0
    from . import player as player_mod

    player_mod.spread_town_news(w)
    releases(w)
    economy(w)
    if w.day % 7 == 0:
        rent_day(w)
    loans_daily(w)
    health_daily(w)
    update_needs(w)
    from . import hardship

    hardship.notice(w)               # 鄰居擲骰看不看得出誰家有急難處（看出來了才知道、才會傳）
    discover_thefts(w)
    from . import accuse, promises

    accuse.daily(w)
    promises.daily(w)
    from . import sanction

    sanction.audit(w)                # 官差違法的事傳到上頭耳裡沒有
    office.daily(w)                  # 丟了差事的空缺：求情、走門路，或縣衙派新人
    investigate(w)
    trader(w)
    from . import herbs, market

    herbs.takeover(w)

    market.daily(w)
    from . import privshop

    privshop.daily(w)
    mischief(w)
    drifters(w)
    for n in w.npcs.values():
        if n["status"] == "normal":
            base = 4 if n.get("grief_until", 0) < w.day else 0
            n["stress"] = max(0, n["stress"] - base)
        for k in list(n["blame"]):
            n["blame"][k] = int(n["blame"][k] * 0.9)
            if n["blame"][k] < 10:
                del n["blame"][k]
        # 時間會沖淡怨氣：很深的成見會非常緩慢地回到中間（不碰正面感情，也不碰仇人的血債）
        for o, v in n["opinions"].items():
            if v < -30 and o not in n["blame"] and w.roll(40, "choice"):
                n["opinions"][o] = v + 1
    player_mod.player_daily(w)
    from . import bonds

    bonds.day_start(w)


# 放出來了：跟抓人一樣是一件事（珠串任務：「人放出來了」也變成一條可以傳的消息，比照失竊案擱下）。
# 當下真的知道的人先知道：放出來的人自己、捕頭、衙役，加上這時候在巡檢所親眼看見他走出來的人。
# 之後照一般閒話傳，誰說、肯不肯說照舊擲骰；不進清晨的街談、不特地告訴玩家。份量跟擱下的案子一樣（2）。
RELEASE_IMPORTANCE = 2


def releases(w: World):
    for nid, n in w.npcs.items():
        if n["status"] == "jailed" and n["jail_until"] <= w.day:
            n["status"] = "normal"
            fid = w.add_fact("release", {"who": nid}, place="yamen", importance=RELEASE_IMPORTANCE,
                             witnesses=witnesses_at(w, "yamen", exclude=(nid,)),
                             known_by=[nid, office.captain(w), office.deputy(w)])
            emit(w, fid, "yamen")


def owner_of(w: World, prop: str) -> str | None:
    p = w.properties.get(prop)
    return p["owner"] if p else None


# 客人付的錢夠店主過日子的店（客棧、賭坊、藥鋪）：店主靠客人付的錢過日子，
# 不再另外每天平白多一份固定收入（那一份等於把生意重算一次，見 rpg/flows.py 的流水帳）。
# 酒館、武館、船家的客人付的錢不夠（或幾乎沒有客人），留到勞動力那一層再一起改（2026-12-14 Cody 決定）。
CUSTOMER_SHOPS = ("inn", "den", "pharmacy")


def runs_customer_shop(w: World, nid: str) -> bool:
    n = w.npcs[nid]
    return any(pid in w.properties and w.properties[pid]["owner"] == nid and w.properties[pid]["place"] == n["work"]
               for pid in CUSTOMER_SHOPS)


def economy(w: World):
    mult = (w.prosperity + 50) / 100
    owned = {}
    for pid, p in w.properties.items():
        owned.setdefault(p["owner"], []).append(pid)
    for nid, n in w.npcs.items():
        if n["status"] != "normal":
            continue
        # 自己開的店若被收走，原本的收入就沒了（收入改由新東家拿）
        works = n.get("employed", True) and not n.get("bedridden") and n["health"] >= 40
        if works and n["income"] > 0:
            own_prop = [pid for pid, p in w.properties.items() if p["place"] == n["work"] and p.get("orig_owner", p["owner"]) == nid]
            if own_prop and owner_of(w, own_prop[0]) != nid:
                pass
            elif runs_customer_shop(w, nid):
                pass                # 店主的進帳就是客人付的錢
            else:
                inc = int(n["income"] * mult)
                if w.weather == "雨" and n["work"] in ("market", "dock"):
                    inc //= 2
                garnish = n.get("garnished_by")
                if garnish and w.free(garnish):
                    take = inc // 2
                    w.add_money(garnish, take, why="income_garnish")
                    inc -= take
                    for ln in w.open_loans(borrower=nid, lender=garnish):
                        if ln.get("garnish"):
                            ln["due_amount"] -= take
                            if ln["due_amount"] <= 0:
                                ln["status"] = "repaid"
                                ln["repaid_by"] = "garnish"
                                n.pop("garnished_by", None)
                            break
                w.add_money(nid, inc, why="income")
        if works and n.get("wage_from") and n["wage"]:
            emp = n["wage_from"]
            if emp in w.npcs and w.npcs[emp]["status"] == "normal" and w.money(emp) >= n["wage"]:
                w.transfer(emp, nid, n["wage"])
                n["unpaid_wage_days"] = 0
                if n.get("garnished_by") == emp:
                    for ln in w.open_loans(borrower=nid, lender=emp):
                        if ln.get("garnish"):
                            take = w.transfer(nid, emp, n["wage"] // 2 + 1)
                            ln["due_amount"] -= take
                            if ln["due_amount"] <= 0:
                                ln["status"] = "repaid"
                                ln["repaid_by"] = "garnish"
                                n.pop("garnished_by", None)
                            break
            else:
                n["unpaid_wage_days"] = n.get("unpaid_wage_days", 0) + 1
                w.stress(nid, 4)
                if n["unpaid_wage_days"] == 3 and emp in w.npcs:
                    fid = w.add_fact("wages_unpaid", {"employer": emp, "who": nid}, place=n["work"],
                                     secrecy="private", importance=2, known_by=[nid, emp])
                    w.adjust_opinion(nid, emp, -15)
        # 被收走的產業，收入歸新東家
        for pid in owned.get(nid, []):
            p = w.properties[pid]
            if p.get("orig_owner") and p["orig_owner"] != nid:
                w.add_money(nid, int(18 * mult), why="income_seized")
        # 吃飯
        if not n.get("bedridden"):
            if n["money"] >= 2:
                w.add_money(nid, -2, why="npc_meal")
                n["hungry_days"] = 0
            else:
                n["hungry_days"] = n.get("hungry_days", 0) + 1
                w.stress(nid, 6)
                if n["hungry_days"] >= 4:
                    w.hurt(nid, 6)


def rent_day(w: World):
    for nid, n in w.npcs.items():
        landlord = n.get("landlord")
        if not landlord or n["status"] != "normal" or not n.get("employed", True) or n["rent"] <= 0:
            continue
        if not w.free(landlord):
            continue
        if w.money(nid) >= n["rent"]:
            w.transfer(nid, landlord, n["rent"])
            n["unpaid_rent"] = 0
        else:
            n["unpaid_rent"] += 1
            w.stress(nid, 18)
            fid = w.add_fact("rent_unpaid", {"tenant": nid, "landlord": landlord}, place=n["work"],
                             secrecy="public", importance=2, known_by=[nid, landlord])
            emit(w, fid, n["work"])
            if n["unpaid_rent"] >= 2:
                evict(w, nid, landlord, cause=fid)


def evict(w: World, nid: str, landlord: str, cause: str | None = None):
    n = w.npcs[nid]
    n["employed"] = False
    n["income"] = 0
    for pid, p in w.properties.items():
        if p["owner"] == nid and p["place"] == n["work"]:
            p.setdefault("orig_owner", nid)
            p["owner"] = landlord
    fid = w.add_fact("evicted", {"tenant": nid, "landlord": landlord}, place=n["work"], importance=3,
                     causes=[cause] if cause else [], witnesses=witnesses_at(w, n["work"]), known_by=[nid, landlord])
    w.stress(nid, 30)
    w.adjust_opinion(nid, landlord, -40)
    emit(w, fid, n["work"])


# ---------------- 借貸與催收 ----------------
def loans_daily(w: World):
    for ln in list(w.loans.values()):
        if ln["status"] != "open":
            continue
        b, lender = ln["borrower"], ln["lender"]
        bent = w.player if b == "player" else w.npcs.get(b)
        if b != "player" and bent["status"] in ("fled", "dead"):
            handle_vanished_borrower(w, ln)
            continue
        # 有錢就還（老實的人更會還）
        if b != "player" and w.money(b) >= ln["due_amount"] and w.day >= ln["due_day"] - 1:
            # 救命優先：還了這筆就買不起家人的藥，越危急越可能先拖著（care.py）
            if w.roll((40 + bent["traits"]["honesty"] * 7) * care.repay_scale(w, bent, ln["due_amount"]), "choice"):
                fid = repay(w, ln)
                if lender == "player":
                    loan_thanks(w, ln)          # 順利還了：這時才記著你肯借的這份情
                    repaid_notice(w, ln, fid)
                continue
        if w.day <= ln["due_day"]:
            continue
        if lender == "qian":
            if ln.get("garnish"):
                if not bent.get("employed", True) and w.day - ln.get("garnish_day", w.day) >= 7:
                    ln["status"] = "defaulted"
                    bent.pop("garnished_by", None)
                    w.adjust_opinion("qian", b, -30)
                continue
            ln["due_amount"] += max(1, ln["principal"] // 20)   # 逾期一天加利息
            if ln.get("garnish"):
                continue
            if ln["stage"] > 0 and w.day - ln.get("last_stage_day", 0) < 2:
                continue
            collector = pick_collector(w)
            if not collector:
                continue
            if ln["stage"] < 4:
                ln["stage"] += 1
            ln["last_stage_day"] = w.day
            schedule(w, w.rng.choice([1, 2, 3]), "collect", loan=ln["id"])
        elif lender == "player":
            pass  # 玩家借出去的錢，要不要催由玩家自己決定
        else:
            overdue = w.day - ln["due_day"]
            w.adjust_opinion(lender, b, -2)
            if b == "player":
                dun_player(w, ln, overdue)
            if overdue >= 5 and w.npcs[lender]["traits"]["kind"] >= 7 and w.opinion(lender, b) >= 30:
                ln["status"] = "forgiven"
                w.add_fact("debt_forgiven", {"lender": lender, "borrower": b}, secrecy="private", importance=2,
                           known_by=[lender, b], causes=[ln.get("fact")])


# 玩家欠鎮上人的錢過了期：通常會被催。哪天來催、催得多兇都擲骰（記進 _roll_log），沒有一定哪天。
DUN_PCT = 35            # 過期第一天來催的機率（%）；每多拖一天加 DUN_PCT_STEP
DUN_PCT_STEP = 12
DUN_HARSH_PCT = 20      # 催得很兇的基本機率：好面子的、拖得越久越容易；心腸軟的少一些
DUN_FIRM_PCT = 50
DUN_HIT = {"mild": 1, "firm": 4, "harsh": 8}
DUN_FACE = {
    "mild": ["{n}瞧見你，猶豫了一下才開口：「那{amt}文……你手頭方便的時候，記得還我。」"],
    "firm": ["{n}攔住你：「說好日子還的{amt}文，日子早過了。你打算拖到什麼時候？」"],
    "harsh": ["{n}當著旁人的面數落你：「借錢的時候好聲好氣，到了日子就裝沒事人？那{amt}文，今天就得給個說法！」"],
}
DUN_WORD = {
    "mild": ["有人捎話來：{n}問你，借的那{amt}文什麼時候方便還。"],
    "firm": ["有人捎話來：{n}說借你的{amt}文早過了日子，要你給個準話。"],
    "harsh": ["有人捎話來，{n}的話說得很難聽：借了{amt}文就不見人影，再不還，就要上門去要了。"],
}


# 當面催的時候，債主會不會伸手從你身上先拿一些：催得越兇越可能（擲骰）；拿多少另外擲骰（collector_take）。
DUN_TAKE_PCT = {"mild": 10, "firm": 40, "harsh": 75}
DUN_TOOK = {
    "all": ["{n}不由分說，把你身上的{got}文全拿了去：「這些先抵著。」", "{n}伸手就把你身上的{got}文都掏走了：「先抵一點是一點。」"],
    "some": ["{n}從你身上拿了{got}文，剩下的{left}文塞回給你：「這些你留著。欠的，你自己看著辦。」",
             "{n}數了{got}文收下，剩下{left}文推回給你：「總不能讓你餓著。」"],
    "cleared": ["{n}從你身上拿了{got}文：「行了，這筆帳兩清。」"],
}


def dun_player(w: World, ln: dict, overdue: int):
    """清晨：玩家欠的帳過了期，債主今天要不要催（擲骰）、催得多兇（擲骰）。
    要催的話先記著（ln["dun_due"]）：今天碰得上面就當面說（dun_hook／談話一開頭），整天沒碰上，隔天清晨才托人捎話。
    世界不為此挪人：債主照自己的作息走，碰不碰得上看兩人各自在哪。"""
    lender = ln["lender"]
    n = w.npcs.get(lender)
    if not n or n["status"] != "normal":
        ln.pop("dun_due", None)
        return
    old = ln.get("dun_due")
    if old and old["day"] < w.day:      # 昨天想催卻一整天沒碰上面：托人捎話
        ln.pop("dun_due", None)
        _dun_deliver(w, ln, old["sev"], face=False)
    if not w.roll_logged("dun", DUN_PCT + DUN_PCT_STEP * (overdue - 1), "choice", lender=lender, overdue=overdue):
        return
    ln["dun_due"] = {"day": w.day, "sev": _dun_severity(w, ln, overdue)}
    if dun_can_face(w, ln):
        dun_face(w, ln)


def _dun_severity(w: World, ln: dict, overdue: int) -> str:
    lender = ln["lender"]
    tr = w.npcs[lender]["traits"]
    harsh = DUN_HARSH_PCT + (tr.get("pride", 5) - 5) * 4 - (tr.get("kind", 5) - 5) * 4 + overdue * 4
    if w.roll_logged("dun_harsh", harsh, "choice", lender=lender):
        return "harsh"
    if w.roll_logged("dun_firm", DUN_FIRM_PCT, "choice", lender=lender):
        return "firm"
    return "mild"


def dun_can_face(w: World, ln: dict) -> bool:
    """債主跟玩家此刻在同一個地方、玩家醒著、沒關著：碰得上面。"""
    n = w.npcs.get(ln["lender"])
    p = w.player
    return bool(n and n["status"] == "normal" and n["location"] == p["location"] and not p.get("sleeping")
                and not p.get("jailed_until", 0) >= w.day)


def dun_face(w: World, ln: dict):
    sev = (ln.pop("dun_due", None) or {}).get("sev", "mild")
    _dun_deliver(w, ln, sev, face=True)


def dun_hook(w: World):
    """每個時辰：今天要催的帳，債主跟玩家碰上面了就當面說。"""
    if w.pending:
        return
    for ln in list(w.loans.values()):
        d = ln.get("dun_due")
        if d and d["day"] == w.day and ln["status"] == "open" and ln["borrower"] == "player" and dun_can_face(w, ln):
            dun_face(w, ln)


DUN_TALK_PCT = 70       # 帳過了期、今天還沒催過，跟債主說上話：對方開口提帳的機率（%）


def dun_on_talk(w: World, nid: str) -> bool:
    """玩家找債主說話：今天本來就要催的當場說；還沒打算催的，過了期也多半會提（擲骰）。回傳有沒有提。"""
    for ln in w.open_loans(borrower="player", lender=nid):
        if ln["due_day"] >= w.day or ln.get("dunned_day") == w.day:
            continue
        if ln.get("dun_due", {}).get("day") == w.day:
            dun_face(w, ln)
            return True
        overdue = w.day - ln["due_day"]
        if w.roll_logged("dun_talk", DUN_TALK_PCT, "choice", lender=nid, overdue=overdue):
            ln["dun_due"] = {"day": w.day, "sev": _dun_severity(w, ln, overdue)}
            dun_face(w, ln)
            return True
    return False


def _dun_deliver(w: World, ln: dict, sev: str, face: bool):
    from . import speech

    lender = ln["lender"]
    ln["dunned_day"] = w.day
    w.adjust_opinion(lender, "player", -DUN_HIT[sev])
    pool = DUN_FACE if face else DUN_WORD
    beat(w, "action", T.fill(speech.pick(w, "_dun", pool[sev]), n=w.name(lender), amt=ln["due_amount"]))
    if face and w.money("player") > 0 and w.roll_logged("dun_take", DUN_TAKE_PCT[sev], "choice", lender=lender):
        got, all_ = collector_take(w, ln, lender)
        if got:
            key = "cleared" if ln["status"] != "open" else ("all" if all_ else "some")
            beat(w, "action", T.fill(speech.pick(w, "_dun_took", DUN_TOOK[key]), n=w.name(lender), got=got,
                                                                              left=w.money("player")))


# 借錢的人情（玩家借錢給鎮上人）：借出去那一下不加好感，等對方順利還了、或你肯寬限，才記著這份情。
# 多少擲骰；同一對人短時間內反覆借還，一次比一次淡（不能靠一借一還刷交情）。
LOAN_THANKS = (5, 10)
REPEAT_WINDOW = 10      # 這筆借款開出前幾天內，同一對人之間還有別的借款：每多一筆，人情打一次折
REPEAT_DECAY = 0.5


def _loan_no(ln: dict) -> int:
    return int(str(ln["id"]).lstrip("L") or 0)


def loan_repeat_factor(w: World, ln: dict) -> float:
    """這筆借款之前 REPEAT_WINDOW 天內，玩家跟同一個人之間開過幾筆借款（不管誰借誰）：每一筆打一次折。"""
    other = ln["borrower"] if ln["lender"] == "player" else ln["lender"]
    start = ln.get("opened_day", w.day)
    k = sum(1 for o in w.loans.values()
            if o is not ln and {o["lender"], o["borrower"]} == {"player", other}
            and start - REPEAT_WINDOW <= o.get("opened_day", -10 ** 6) <= start and _loan_no(o) < _loan_no(ln))
    return REPEAT_DECAY ** k


def loan_thanks(w: World, ln: dict) -> int:
    """玩家借出去的錢，對方順利還了或玩家寬限了：對方記著這份情（每筆借款最多一次）。回傳加了多少。"""
    if ln["lender"] != "player" or ln.get("thanked") or ln.get("goodwill"):
        return 0            # goodwill：舊存檔借出當下就加過了，不重複
    ln["thanked"] = True
    b = ln["borrower"]
    if b not in w.npcs:
        return 0
    amt = int(round(w.rng.randint(*LOAN_THANKS) * loan_repeat_factor(w, ln)))
    if amt > 0:
        w.adjust_opinion(b, "player", amt)
    return amt


# 收帳的人當面把錢拿走：拿多少擲骰，收帳的人的脾氣影響骰子（Cody 定的 Q2）。
# 先擲「搜光」：脾氣兇的、貪的容易一文不剩全拿走，心軟的少；身上只剩飯錢時，搜光要再狠一點才下得了手。
# 沒搜光：留下一頓飯錢，其餘拿多少成數再擲一次（兇的、貪的拿得多，心軟的拿得少）；所以就算身上的錢夠還，也不一定一次兩清。
TAKE_ALL_PCT = 30       # 搜光的基本機率（%）
TAKE_ALL_TEMPER = 5     # 脾氣每兇一分多這麼多
TAKE_ALL_GREED = 4      # 每貪一分多這麼多
TAKE_ALL_KIND = 6       # 心腸每軟一分少這麼多
TAKE_ALL_LAST_MEAL = 0.5    # 身上只剩一頓飯錢以下：搜光的機率打這個折
TAKE_SHARE_MID = 55     # 沒搜光時拿走「飯錢以外」的幾成（%）的中心；上下各 TAKE_SHARE_SPREAD
TAKE_SHARE_SPREAD = 25
TAKE_SHARE_TEMPER = 5
TAKE_SHARE_GREED = 3
TAKE_SHARE_KIND = 6


def _temperament(w: World, taker: str) -> tuple[int, int, int]:
    """兇的程度：脾氣、貪心加分，心腸軟扣分（以 5 為中）。"""
    tr = w.npcs[taker]["traits"] if taker in w.npcs else {}
    return tr.get("temper", 5) - 5, tr.get("greed", 5) - 5, tr.get("kind", 5) - 5


def take_all_pct(w: World, taker: str, have: int | None = None) -> float:
    t, g, k = _temperament(w, taker)
    pct = TAKE_ALL_PCT + t * TAKE_ALL_TEMPER + g * TAKE_ALL_GREED - k * TAKE_ALL_KIND
    if have is not None:
        from . import market

        if have <= market.meal_price(w):
            pct *= TAKE_ALL_LAST_MEAL
    return pct


def take_share_range(w: World, taker: str) -> tuple[int, int]:
    """沒搜光時，飯錢以外拿走幾成的範圍（%）。"""
    t, g, k = _temperament(w, taker)
    mid = TAKE_SHARE_MID + t * TAKE_SHARE_TEMPER + g * TAKE_SHARE_GREED - k * TAKE_SHARE_KIND
    lo = int(max(10, min(90, mid - TAKE_SHARE_SPREAD)))
    hi = int(max(lo, min(100, mid + TAKE_SHARE_SPREAD)))
    return lo, hi


def collector_take(w: World, ln: dict, taker: str) -> tuple[int, bool]:
    """收帳的（或債主自己）從欠錢的人身上拿錢抵債。錢從欠債的人手上轉到債主手上（不憑空生出或消失）。
    回傳 (拿了多少, 是不是搜光)。拿到的從欠款裡扣；扣完了，這筆帳就算還清。"""
    from . import market

    debtor = ln["borrower"]
    have = w.money(debtor)
    if have <= 0 or ln["status"] != "open":
        return 0, False
    pct = take_all_pct(w, taker, have)
    if debtor == "player":
        all_ = w.roll_logged("take_all", pct, "choice", taker=taker, have=have)
    else:
        all_ = w.roll(pct, "choice")
    if all_:
        want = have
    else:
        spare = have - market.meal_price(w)
        if spare <= 0:
            return 0, False
        lo, hi = take_share_range(w, taker)
        share = w.rng.randint(lo, hi)
        want = max(1, int(round(spare * share / 100)))
        if debtor == "player":
            w.flags["_roll_log"][-1]["share"] = share
    want = min(want, ln["due_amount"])
    if want <= 0:
        return 0, all_
    got = w.transfer(debtor, ln["lender"], want)
    ln["due_amount"] -= got
    if ln["due_amount"] <= 0:
        ln["due_amount"] = 0
        repay(w, ln)
    return got, all_ and got >= have


def pick_collector(w: World) -> str | None:
    for cid in ("liu6", w.flags.get("collector2")):
        if cid and w.free(cid) and w.npcs[cid]["health"] >= 50:
            return cid
    # 收帳的人倒了：錢三爺過幾天會找個新的打手
    if not w.flags.get("collector2") and w.roll(30, "choice"):
        nid = spawn_drifter(w, role_index=4)
        if nid:
            w.flags["collector2"] = nid
            w.npcs[nid]["wage_from"] = "qian"
            w.npcs[nid]["wage"] = 6
            w.npcs[nid]["schedule"] = ["den", "street", "market", "tavern", "den", "den"]
    return None


def repay(w: World, ln: dict, payer: str | None = None):
    b = ln["borrower"]
    payer = payer or b
    amount = w.transfer(payer, ln["lender"], ln["due_amount"])
    ln["status"] = "repaid"
    ln["repaid_by"] = payer
    if payer == b:
        fid = w.add_fact("loan_repaid", {"borrower": b, "lender": ln["lender"]}, secrecy="private", importance=1,
                         known_by=[b, ln["lender"]] + (["liu6"] if ln["lender"] == "qian" else []),
                         causes=[ln.get("fact")])
    else:
        fid = w.add_fact("debt_paid_by", {"payer": payer, "debtor": b, "lender": ln["lender"]},
                         data={"amount": amount}, secrecy="private", importance=3,
                         known_by=[payer, ln["lender"]], causes=[ln.get("fact")])
        w.learn(b, fid, ln["lender"]) if b != "player" else None
    for n in (w.npcs.get(b),):
        if n:
            n.pop("garnished_by", None)
    return fid


REPAID_HERE = ["{b}走過來，把欠你的錢數給你：「{amt}文，一文不少。這些天多虧你了。」",
               "{b}把一串銅錢塞進你手裡：「欠你的{amt}文，還你。」"]
REPAID_AWAY = ["{b}托人捎來{amt}文，說是還你先前借的那筆錢。",
               "有人把一個小布包交到你手上：{b}還你的{amt}文，一文不少。"]


def repaid_notice(w: World, ln: dict, fid: str | None = None):
    """借你錢的人把錢還了：玩家一定看得到一句交代。人在你身邊就當面還，不在就托人捎來（世界不為此挪人）。"""
    from . import speech

    b = ln["borrower"]
    here = b in w.present_npcs(w.player["location"]) if w.player.get("location") else False
    pool = REPAID_HERE if here else REPAID_AWAY
    beat(w, "action", T.fill(speech.pick(w, "_repaid", pool), b=w.name(b), amt=ln["due_amount"]), fid)


PURSE_LIGHTER = ["你摸了摸腰間，錢袋輕了一些——少了{amt}文，不知道什麼時候被人摸走的。",
                 "掏錢的時候你才發覺，錢袋裡少了{amt}文。剛才人擠，什麼也沒察覺。"]
PURSE_LIGHTER_NIGHT = ["醒來一摸錢袋，少了{amt}文。夜裡睡得沉，什麼也沒察覺。",
                       "醒來時你發現錢袋的繩子鬆了，裡頭少了{amt}文。"]


def purse_lighter(w: World, amt: int, asleep: bool = False):
    """玩家的錢被人摸走：玩家摸得到自己的錢袋，知道少了多少；不知道是誰（只影響措辭）。"""
    from . import speech

    if amt > 0:
        beat(w, "action", T.fill(speech.pick(w, "_purse", PURSE_LIGHTER_NIGHT if asleep else PURSE_LIGHTER), amt=amt))


def able(w: World, nid: str) -> bool:
    return w.free(nid) and not w.npcs[nid].get("bedridden")


def handle_vanished_borrower(w: World, ln: dict):
    b = ln["borrower"]
    heir = ln.get("guarantor")
    if not heir or not able(w, heir):
        fam = [x for x in w.family_of(b) if able(w, x)]
        heir = fam[0] if fam and ln["lender"] == "qian" else None
    if heir:
        ln["borrower"] = heir
        ln["guarantor"] = None
        ln["due_day"] = w.day + 3
        ln["stage"] = 0
        fid = w.add_fact("debt_transferred", {"debtor": b, "lender": ln["lender"], "guarantor": heir},
                         secrecy="public", importance=4, causes=[ln.get("fact")],
                         known_by=[heir, ln["lender"]] + (["liu6"] if ln["lender"] == "qian" else []))
        ln["fact"] = fid
        w.stress(heir, 30)
        w.adjust_opinion(heir, b, -50)
    else:
        ln["status"] = "defaulted"
        if ln["lender"] in w.npcs:
            w.adjust_opinion(ln["lender"], b, -60)


def collection_visit(w: World, loan_id: str):
    ln = w.loans.get(loan_id)
    if not ln or ln["status"] != "open":
        return
    collector = pick_collector(w)
    if not collector:
        return
    debtor = ln["borrower"]
    if debtor == "player":
        loc = w.player["location"]
        if w.player.get("jailed_until", 0) >= w.day:
            return
    else:
        if not w.free(debtor):
            return
        if w.npcs[debtor].get("bedridden"):
            handle_vanished_borrower(w, ln)
            return
        loc = w.npcs[debtor]["location"]
        if loc is None:              # 欠債的人還走在路上（地圖上一個時辰走不到），這一趟找不到人
            return
    if collector == debtor:
        # 收帳的人自己欠錢：錢三爺直接扣他的工錢，不用自己打自己
        ln["garnish"] = True
        ln["garnish_day"] = w.day
        w.npcs[debtor]["garnished_by"] = ln["lender"]
        w.stress(debtor, 15)
        return
    stage = ln["stage"]
    if debtor != "player" and stage in (2, 3):
        from . import bonds

        bonds.note_burst(w, (debtor,), "debt", loc)
    w.npcs[collector]["location"] = loc
    cause = [ln.get("fact")]
    roles = {"collector": collector, "debtor": debtor, "lender": ln["lender"]}
    if debtor == "player":
        from . import player as player_mod

        player_mod.collector_confronts_player(w, ln, collector, stage)
        return
    if stage <= 1:
        fid = w.add_fact("debt_warning", roles, place=loc, secrecy="private", importance=2, causes=cause,
                         known_by=[collector, debtor], witnesses=[x for x in witnesses_at(w, loc, exclude=(collector, debtor), notice_pct=30)])
        w.stress(debtor, 15)
        emit(w, fid, loc)
    elif stage == 2:
        if player_here(w, loc):
            open_pending_beating(w, collector, debtor, loc, ln, mode="threat")
            return
        fid = w.add_fact("debt_threat", roles, place=loc, importance=3, causes=cause,
                         known_by=[collector, debtor], witnesses=witnesses_at(w, loc, exclude=(collector, debtor)))
        w.stress(debtor, 25)
        emit(w, fid, loc)
    elif stage == 3:
        if player_here(w, loc):
            open_pending_beating(w, collector, debtor, loc, ln, mode="beat")
            return
        do_debt_beating(w, collector, debtor, loc, ln)
    else:
        seize_or_garnish(w, ln, collector, loc)


def do_debt_beating(w: World, collector: str, debtor: str, loc: str, ln: dict, extra_witness=()):
    # 收帳的人要的是錢，不是人命：下手有分寸
    dmg = w.rng.randint(15, 28)
    w.npcs[debtor]["health"] = max(8, w.npcs[debtor]["health"] - dmg)
    w.npcs[debtor]["condition"] = "injured"
    roles = {"attacker": collector, "victim": debtor, "lender": ln["lender"]}
    taken, _ = collector_take(w, ln, collector)     # 打完了搜身：拿多少看收帳的人的性子（擲骰）
    fid = w.add_fact("debt_beating", roles, place=loc, importance=4, causes=[ln.get("fact")],
                     data={"taken": taken} if taken else {},
                     known_by=[collector, debtor], witnesses=list(witnesses_at(w, loc, exclude=(collector, debtor))) + list(extra_witness))
    w.stress(debtor, 30)
    check_death(w, debtor, fid, "被打成重傷，沒能撐過去", attacker=collector)
    emit(w, fid, loc)
    return fid


def seize_or_garnish(w: World, ln: dict, collector: str, loc: str):
    debtor = ln["borrower"]
    props = [pid for pid, p in w.properties.items() if p["owner"] == debtor]
    if ln.get("secured") and ln["secured"] in props:
        props = [ln["secured"]]
    if props:
        pid = props[0]
        p = w.properties[pid]
        p.setdefault("orig_owner", debtor)
        p["owner"] = ln["lender"]
        ln["status"] = "repaid"
        ln["repaid_by"] = "seizure"
        fid = w.add_fact("property_seized", {"lender": ln["lender"], "debtor": debtor}, place=p["place"],
                         data={"property": p["name"]}, importance=5, causes=[ln.get("fact")],
                         known_by=[debtor, ln["lender"], collector], witnesses=witnesses_at(w, p["place"]))
        w.npcs[debtor]["employed"] = False
        w.stress(debtor, 40)
        w.adjust_opinion(debtor, ln["lender"], -50)
        # 新東家對店裡的夥計：貪心的人會把人辭掉
        for eid, e in w.npcs.items():
            if e.get("wage_from") == debtor and e["work"] == p["place"] and e["status"] == "normal":
                if w.npcs[ln["lender"]]["traits"]["greed"] >= 7 and w.roll(60, "choice"):
                    e["employed"] = False
                    e["wage_from"] = None
                    f2 = w.add_fact("fired", {"owner": ln["lender"], "who": eid}, place=p["place"], importance=3,
                                    causes=[fid], known_by=[eid, ln["lender"]], witnesses=witnesses_at(w, p["place"]))
                    w.stress(eid, 25)
                    emit(w, f2, p["place"])
                else:
                    e["wage_from"] = ln["lender"]
        emit(w, fid, p["place"])
    else:
        # 沒有產業可收：從此每天的收入被抽走一半，直到還清
        w.npcs[debtor]["garnished_by"] = ln["lender"]
        ln["garnish"] = True
        ln["garnish_day"] = w.day
        fid = w.add_fact("debt_threat", {"collector": collector, "debtor": debtor, "lender": ln["lender"]}, place=loc,
                         data={"garnish": True}, importance=3, causes=[ln.get("fact")], known_by=[collector, debtor],
                         witnesses=witnesses_at(w, loc, exclude=(collector, debtor)))
        w.stress(debtor, 20)
        emit(w, fid, loc)


def pending_gone(w: World, pd: dict | None = None) -> list[str]:
    """眼前這件等你決定的事裡，已經不能再出手的當事人（被抓走、死了、逃了）。"""
    from . import bonds

    pd = pd if pd is not None else w.pending
    if not pd:
        return []
    return sorted(x for x in bonds.involved_in(pd) if x in w.npcs and not w.free(x))


def open_pending_beating(w: World, attacker: str, victim: str, loc: str, ln: dict | None, mode: str, reason: str = ""):
    w.pending = {
        "kind": "beating",
        "mode": mode,
        "attacker": attacker,
        "victim": victim,
        "place": loc,
        "loan": ln["id"] if ln else None,
        "reason": reason,
    }
    from . import scene

    scene.open_beating(w, w.pending)   # 先交代現場：誰對誰、為了什麼、旁人怎樣（玩家看得到的部分）


def check_death(w: World, nid: str, cause_fid: str | None, cause_text: str, attacker: str | None = None):
    n = w.npcs[nid]
    if n["health"] > 0 or n["status"] == "dead":
        return None
    n["status"] = "dead"
    loc = n["location"]
    n["location"] = None
    roles = {"who": nid}
    if attacker:
        roles["culprit"] = attacker
    fid = w.add_fact("death", roles, place=loc, data={"cause_text": cause_text}, importance=5,
                     causes=[cause_fid] if cause_fid else [], known_by=w.family_of(nid),
                     witnesses=witnesses_at(w, loc) if loc else [])
    # 大事：一天之內全鎮都會知道（透過街坊口耳相傳，算是公開消息）
    w.flags.setdefault("_town_news", []).append(fid)
    for fam in w.family_of(nid):
        if w.npcs[fam]["status"] == "normal":
            w.npcs[fam]["grief_until"] = w.day + 7
            w.npcs[fam]["grief_for"] = nid
    emit(w, fid, loc)
    return fid


# ---------------- 健康 ----------------
def things_daily(w: World):
    """體內的東西會發作：有成因的病灶偶爾造成症狀（看得到的是症狀，成因要診察才知道）。"""
    from .content.nature import CAUSES

    for t in list(w.things.values()):
        if not t["active"] or not t["host"] or t["host"] not in w.npcs:
            continue
        n = w.npcs[t["host"]]
        c = CAUSES.get(t.get("cause") or "")
        if n["status"] != "normal" or not c or not c["flare_pct"]:
            continue
        if w.roll(c["flare_pct"], "wear", hi=50):
            w.hurt(n["id"], c["hurt"])
            n["symptom_until"] = w.day + 1
            w.stress(n["id"], 8)
            check_death(w, n["id"], None, "舊疾發作")


def health_daily(w: World):
    for nid, n in w.npcs.items():
        if n["status"] not in ("normal", "jailed"):
            continue
        if n.get("bedridden"):
            if n.get("patron_of") is None:
                pass
            # 慢性病：吃藥只能撐住，停藥就往下掉；身子最多恢復到八成
            if n["medicine_days"] > 0:
                n["medicine_days"] -= 1
                if n["health"] < 80:
                    w.heal(nid, 1)
            else:
                w.hurt(nid, n.get("decay", 3))
                if n["health"] < 30 and not n.get("worse_noted"):
                    n["worse_noted"] = True
                    fid = w.add_fact("worse", {"who": nid}, place=bed(n), secrecy="private", importance=3,
                                     known_by=[nid] + w.family_of(nid) + ["bai"])
            if n["health"] >= 40:
                n["worse_noted"] = False
            check_death(w, nid, None, "病沒熬過去")
            continue
        if n["condition"] == "ill":
            if n["medicine_days"] > 0:
                n["medicine_days"] -= 1
                w.heal(nid, 12)
            else:
                w.hurt(nid, 4)
            n["ill_days"] = n.get("ill_days", 0) - 1
            if n["ill_days"] <= 0 and n["health"] >= 50:
                n["condition"] = "healthy"
                for t in mind.things_of(w, nid, held=False):
                    if t["kind"] == "inflamed":
                        t["active"] = False
                w.add_fact("recovered", {"who": nid}, secrecy="private", importance=1, known_by=[nid])
            check_death(w, nid, None, "一場急病")
        elif n["condition"] == "injured" or n["health"] < 100:
            w.heal(nid, 6 + (6 if n.get("doctored") else 0))
            n["doctored"] = False
            if n["health"] >= 75:
                n["condition"] = "healthy"
        if n["status"] == "normal" and n["condition"] == "healthy" and w.roll(0.4, "wear"):
            n["condition"] = "ill"
            n["ill_days"] = w.rng.randint(3, 6)
            w.hurt(nid, 25)
            # 病有成因：一個真實存在、診察得到的病灶（好了就會消失）
            mind.add_thing(w, "inflamed", host=nid, origin="ill")
            w.add_fact("ill", {"who": nid}, place=bed(n), secrecy="public", importance=2,
                       known_by=[nid] + w.family_of(nid))
    things_daily(w)
    care.daily(w)
    # 暗中的資助者：每隔幾天替病人買藥
    for nid, n in w.npcs.items():
        pat = n.get("patron_of")
        if not pat or n["status"] != "normal" or pat not in w.npcs or w.npcs[pat]["status"] != "normal":
            continue
        if w.day % 3 == 0 and w.npcs[pat]["medicine_days"] <= 1 and w.medicine_stock > 0 and w.money(nid) >= MEDICINE_PRICE + 10:
            w.transfer(nid, "bai", MEDICINE_PRICE)
            w.medicine_stock -= 1
            w.npcs[pat]["medicine_days"] += 3
            w.add_fact("medicine", {"giver": nid, "receiver": pat}, place="pharmacy", secrecy="secret",
                       importance=2, known_by=[nid, "bai"])


# ---------------- 需要（驅動借錢、偷、求助） ----------------
def update_needs(w: World):
    for nid, n in w.npcs.items():
        if n["status"] != "normal" or n.get("bedridden"):
            n["needs"] = []
            continue
        needs = []
        for fam in w.family_of(nid):
            fn = w.npcs[fam]
            if fn["status"] == "normal" and fn.get("bedridden") and fn["medicine_days"] <= 1 and fn["health"] < 75:
                needs.append({"type": "medicine", "amount": MEDICINE_PRICE, "for": fam, "cause": last_fact_about(w, fam, ("worse", "ill"))})
        if n["condition"] in ("ill", "injured") and n["health"] < 60:
            needs.append({"type": "medicine", "amount": DOCTOR_FEE, "for": nid,
                          "cause": last_fact_about(w, nid, ("ill", "debt_beating", "fight", "dog_bite"))})
        if n.get("landlord") and n.get("employed", True) and (7 - w.day % 7) <= 2 and n["money"] < n["rent"]:
            needs.append({"type": "rent", "amount": n["rent"] - n["money"], "cause": last_fact_about(w, nid, ("rent_unpaid", "fire"))})
        for ln in w.open_loans(borrower=nid):
            if ln["due_day"] - w.day <= 2 and n["money"] < ln["due_amount"] and not ln.get("garnish"):
                needs.append({"type": "debt", "amount": ln["due_amount"] - n["money"], "loan": ln["id"], "cause": ln.get("fact")})
        if n.get("hungry_days", 0) >= 2:
            needs.append({"type": "food", "amount": 10})
        # 賭徒輸光了想翻本：這是債務最常見的來源
        recent_losses = [f for f in n.get("losses", []) if w.facts.get(f, {}).get("day", 0) >= w.day - 3]
        if n["traits"]["vice"] >= 6 and n["money"] < 10 and recent_losses and not w.open_loans(borrower=nid, lender="qian"):
            needs.append({"type": "stake", "amount": 40, "cause": recent_losses[-1]})
        n["needs"] = needs
        # 把「有難處」這件事變成一條事實（自己和家人知道；交情夠的人問得出來）
        for nd in needs:
            key = f"need:{nd['type']}"
            if n.get("need_fact", {}).get(key) and w.facts.get(n["need_fact"][key], {}).get("day", 0) >= w.day - 6:
                continue
            roles = {"who": nid}
            text = T.NEED_TEXT[nd["type"]]
            if nd.get("loan"):              # 欠的是誰的債：債主是這件事的當事人（不用別人告訴他），說法也照真的債主
                lender = w.loans[nd["loan"]]["lender"]
                roles["lender"] = lender
                # 債主是玩家：誰說都不寫成「欠你的」（玩家轉述時會變成自己說自己），只說欠的債
                text = text.replace("欠{lender}的", "欠的") if lender == "player" else text.replace("{lender}", w.name(lender))
            fid = w.add_fact("need", roles, data={"text": text, "need": nd["type"]},
                             secrecy="private", importance=3 if nd["type"] in ("medicine", "debt") else 2,
                             causes=[nd.get("cause")],
                             known_by=[nid] + [f for f in w.family_of(nid) if w.npcs[f]["status"] == "normal"] +
                             [o for o, on in w.npcs.items() if o != nid and on["status"] == "normal"
                              and on["opinions"].get(nid, 0) >= 55], log=False)
            n.setdefault("need_fact", {})[key] = fid


def last_fact_about(w: World, nid: str, types) -> str | None:
    for fid in reversed(list(w.npcs[nid]["knows"]) if nid in w.npcs else []):
        f = w.facts.get(fid)
        if f and f["type"] in types and nid in f["roles"].values():
            return fid
    return None


def unmet_need(n: dict) -> dict | None:
    for nd in n.get("needs", []):
        if nd["amount"] > n["money"]:
            return nd
    return None


# ---------------- 竊案：失主隔天發現，報官 ----------------
def discover_thefts(w: World):
    for fid in list(w.flags.get("_undiscovered", [])):
        f = w.facts[fid]
        victim = f["roles"]["victim"]
        rid = w.add_fact("theft_report", {"victim": victim}, place=f["place"],
                         data={"amount": f["data"]["amount"], "crime": fid, "thief": f["roles"]["thief"]},
                         secrecy="public", importance=3, causes=[fid], known_by=[victim] if victim != "player" else [])
        if victim == "player":
            w.learn("player", rid, "self")
            beat(w, "notice", f"你摸了摸錢袋，心裡一沉——少了{f['data']['amount']}文。", rid)
        elif victim in w.npcs and w.npcs[victim]["status"] == "normal" and w.opinion(victim, office.captain(w)) >= -30:
            w.learn(office.captain(w), rid, victim)
        w.flags.setdefault("_town_news", []).append(rid)
    w.flags["_undiscovered"] = []


def investigate(w: World):
    from . import sanction

    if not w.free(office.captain(w)) or not sanction.on_duty(w, office.captain(w)):     # 停了差、丟了差事的捕頭不辦案
        return
    lazy = 20 if w.npcs[office.captain(w)].get("lazy") else 0
    for case in w.cases.values():
        if case["status"] != "open":
            continue
        if w.day - case["opened_day"] > 10:
            case["status"] = "cold"
            shelved(w, case)
            continue
        scores = reactions.suspicion(w, case)
        if not scores:
            continue
        scores = {k: v for k, v in scores.items() if k not in case.get("cleared", ())}   # 有人作過保的，這案子不再抓他
        if not scores:
            continue
        suspect, score = max(scores.items(), key=lambda kv: kv[1])
        if suspect != "player" and (suspect not in w.npcs or w.npcs[suspect]["status"] != "normal"):
            continue
        if score >= 60 + lazy and w.roll(30 + score / 2 - lazy, "choice"):
            schedule(w, w.rng.choice([1, 2]), "arrest", case=case["id"], suspect=suspect)
            case["status"] = "pending_arrest"


# 失竊案查了十天沒下文，捕頭擱下：這個轉折本身是一件事（珠串任務第 4 題 A：線索冷掉變成一條消息）。
# 知道的人是有來源的：擱下案子的捕頭自己，加上報案的失主（案子是他報的，問一聲就知道不查了；玩家是失主也一樣，
# 只是不會有人特地跑來告訴你——你沒去問，就要等從別人口中聽說）。之後照一般的閒話傳：誰會說、肯不肯說都照舊擲骰。
# 只有失竊這幾類；當場撞破、沒丟成錢的（caught_stealing）記成「摸錢袋那件案子」（data attempt），不是丟錢；打架、討債打人的案子轉冷不另記。不擲骰。
SHELVED_TYPES = ("theft", "theft_report", "caught_stealing")


def shelved(w: World, case: dict):
    crime = w.facts.get(case.get("crime"))
    victim = case.get("victim")
    if case.get("type") not in SHELVED_TYPES or not crime or not victim:
        return None
    orig = crime["data"].get("crime") if crime["type"] == "theft_report" else crime["id"]   # 跟報失那條算同一件事
    guard = office.captain(w)
    knowers = [guard] + ([victim] if victim in w.npcs and w.npcs[victim]["status"] == "normal" else [])
    return w.add_fact("case_cold", {"guard": guard, "victim": victim}, place="yamen",
                      data={"crime": orig, "amount": crime["data"].get("amount"),
                            **({"attempt": True} if crime["type"] == "caught_stealing" else {})}, secrecy="public", importance=2,
                      causes=[case["crime"]], known_by=knowers)


def do_arrest(w: World, case_id: str, suspect: str):
    case = w.cases.get(case_id)
    if not case or case["status"] != "pending_arrest" or not w.free(office.captain(w)):
        if case:
            case["status"] = "open"
        return
    charge = {"theft": "偷竊", "theft_report": "偷竊", "caught_stealing": "偷竊", "debt_beating": "傷人", "act": "傷人",
              "fight": "鬥毆傷人", "smuggling": "私運"}.get(case["type"], "犯事")
    if suspect == "player":
        if w.player.get("jailed_until", 0) >= w.day:
            return
        loc = w.player["location"]
        from . import bonds

        voucher = bonds.find_voucher(w)
        if voucher:
            fid = w.add_fact("vouch", {"guard": office.captain(w), "for": "player", "voucher": voucher}, place=loc, importance=3,
                             causes=[case["crime"]], witnesses=witnesses_at(w, loc), known_by=[office.captain(w), voucher, "player"])
            case.setdefault("cleared", []).append("player")
            case["status"] = "open"
            w.adjust_opinion(office.captain(w), voucher, -3)
            w.bump("vouched")
            cap = office.captain(w)         # 這會兒當捕頭的人（差事是位子，不寫死人；作保的可能正是丟了差的舊捕頭）
            beat(w, "witness", f"{T.seen_name(w, cap)}攔住你，鐵尺往你肩上一搭：「有人看見了。跟我走一趟吧。」"
                               f"話還沒說完，{T.seen_name(w, voucher)}擠了過來：「{w.name(cap)}，這人我擔保，真有什麼事，你來找我。」"
                               f"捕頭盯著你們看了半晌，把鐵尺收了回去。", fid)
            return
        days = w.rng.randint(2, 3)
        w.player["jailed_until"] = w.day + days
        w.player["location"] = "yamen"
        w.player.setdefault("visits", {})["yamen"] = [w.clock, w.period in NIGHT_PERIODS]   # 被押進來的地方，從此認得
        fine = w.transfer("player", office.captain(w), 20)
        fid = w.add_fact("arrest", {"guard": office.captain(w), "suspect": "player"}, place=loc, data={"charge": charge},
                         importance=4, causes=[case["crime"]], witnesses=witnesses_at(w, loc), known_by=[office.captain(w)])
        w.learn("player", fid, "self")
        from . import sanction

        sanction.note_record(w, "player", fid)
        beat(w, "witness", f"{T.seen_name(w, office.captain(w))}攔住你，鐵尺往你肩上一搭：「有人看見了。跟我走一趟吧。」你被押進巡檢所的拘房，身上被搜走了{fine}文。", fid)
    else:
        n = w.npcs[suspect]
        if n["status"] != "normal":
            case["status"] = "open"
            return
        from . import bonds

        loc = n["location"]
        bonds.note_burst(w, (suspect,), "arrest", loc)
        n["status"] = "jailed"
        n["jail_until"] = w.day + (w.rng.randint(5, 8) if case["type"] == "smuggling" else w.rng.randint(3, 5))
        w.transfer(suspect, office.captain(w), 20)
        fid = w.add_fact("arrest", {"guard": office.captain(w), "suspect": suspect}, place=loc, data={"charge": charge},
                         importance=4, causes=[case["crime"]], witnesses=witnesses_at(w, loc), known_by=[office.captain(w), suspect])
        w.flags.setdefault("_town_news", []).append(fid)
        n["location"] = "yamen"
        w.stress(suspect, 30)
        emit(w, fid, loc)
        from . import sanction

        sanction.after_arrest(w, case, suspect, fid)     # 抓到真兇：打傷人的賠湯藥費、記上吃過一次虧
        if case.get("true_culprit") == suspect:
            crime = w.facts[case["crime"]]
            amt = crime["data"].get("amount", 0)
            if amt and case.get("victim") in w.npcs:
                w.transfer(suspect, case["victim"], amt)
        else:
            # 冤枉：被抓的人會恨那些他知道在背後說他的人
            for nid2, info in w.npcs[office.captain(w)]["knows"].items():
                f2 = w.facts.get(nid2)
                if f2 and w.culprit_of(f2) == suspect and info["src"] in w.npcs:
                    w.adjust_opinion(suspect, info["src"], -40)
            if suspect != "player":
                w.adjust_opinion(suspect, office.captain(w), -40)
    case["status"] = "closed"
    case["arrested"] = suspect
    from . import accuse

    accuse.on_arrest(w, case, suspect, fid)


# ---------------- 行商 ----------------
# 行商的來去也是擲骰：住到第幾天之後、離開幾天之後，每天各擲一次要不要動身——不排定「哪一天一定來／一定走」。
TRADER_GAP = (3, 5)         # 離開後至少隔幾天才可能回來
TRADER_RETURN_PCT = 60      # 之後每天回鎮的機率（平均約跟舊的「4～6 天後一定回來」一樣）
TRADER_STAY = 2             # 回鎮後至少住幾天
TRADER_LEAVE_PCT = 70       # 之後每天動身的機率


def trader(w: World):
    hu = w.npcs.get("hu")
    if not hu or hu["status"] == "dead":
        return
    if hu["status"] == "normal" and hu.get("leave_day", 0) <= w.day:
        if not w.roll(TRADER_LEAVE_PCT, "choice"):
            return
        hu["status"] = "away"
        hu["location"] = None
        w.trader_next_day = w.day + w.rng.randint(*TRADER_GAP)
        return
    if hu["status"] == "away" and w.day >= w.trader_next_day:
        if not w.roll(TRADER_RETURN_PCT, "choice"):
            return
        hu["status"] = "normal"
        hu["leave_day"] = w.day + TRADER_STAY
        w.medicine_stock = min(MAX_MED_STOCK, w.medicine_stock + w.rng.randint(3, 5))
        w.flags["_restock_day"] = w.day
        w.prosperity = min(90, w.prosperity + 8)
        w.add_money("hu", 100, why="trader_return")
        from . import herbs

        herbs.trader_arrives(w, "hu")     # 賣藥鋤的鎮民跟行商補貨（錢從攤主轉給行商），行商自己也帶幾副來賣
        fid = w.add_fact("trader", {"trader": "hu"}, place="gate", importance=2, known_by=["hu", "wu", "bai"])
        w.flags.setdefault("_town_news", []).append(fid)
        news = w.add_fact("news", {}, data={"text": w.rng.choice(T.OUTSIDE_NEWS)}, importance=1, known_by=["hu"])
        if w.player["location"] == "gate":
            emit(w, fid, "gate")


# ---------------- 調皮的故事編織者（白盒版：觸發與內容都由骰子決定，只對玩家隱藏） ----------------
def mischief(w: World):
    if not w.roll(rare_pct(MISCHIEF_P30, PERIOD_DAYS), "rare"):
        return
    kinds = ["rain", "found_purse", "dog_bite", "recovery", "fire", "stranger_rumor", "letter", "windfall_loss"]
    kind = w.rng.choice(kinds)
    alive = [i for i, n in w.npcs.items() if n["status"] == "normal" and not n.get("bedridden")]
    if not alive:
        return
    who = w.rng.choice(alive)
    entry = {"day": w.day, "kind": kind, "who": who}
    if kind == "rain":
        w.weather = "雨"
        w.prosperity = max(10, w.prosperity - 10)
    elif kind == "found_purse":
        amt = w.rng.randint(3, 7) * 10
        w.add_money(who, amt, why="found_purse")
        w.add_fact("found_purse", {"who": who}, data={"amount": amt}, secrecy="private", importance=2, known_by=[who])
    elif kind == "dog_bite":
        w.hurt(who, 20)
        w.npcs[who]["condition"] = "injured"
        w.add_fact("dog_bite", {"who": who}, importance=1, known_by=[who])
    elif kind == "recovery":
        sick = [i for i, n in w.npcs.items() if n["status"] == "normal" and (n.get("bedridden") or n["condition"] != "healthy")]
        if sick:
            who = w.rng.choice(sick)
            entry["who"] = who
            w.heal(who, 30)
            w.npcs[who]["medicine_days"] += 2
            w.add_fact("recovered", {"who": who}, importance=2, known_by=[who] + w.family_of(who))
    elif kind == "fire":
        props = [p for p in w.properties.values() if p["owner"] in w.npcs and w.free(p["owner"])]
        if props:
            p = w.rng.choice(props)
            loss = w.money(p["owner"]) // 3
            w.add_money(p["owner"], -loss, why="fire")
            w.stress(p["owner"], 25)
            fid = w.add_fact("fire", {"owner": p["owner"]}, place=p["place"], data={"property": p["name"]},
                             importance=3, known_by=[p["owner"]], witnesses=witnesses_at(w, p["place"]))
            w.flags.setdefault("_town_news", []).append(fid)
            entry["who"] = p["owner"]
    elif kind == "stranger_rumor":
        # 一條無中生有的傳聞：某個人「被看見」做了某件事。沒有原始事實，純屬子虛烏有。
        victim = w.rng.choice(alive)
        accused = w.rng.choice([a for a in alive if a != victim] or alive)
        fid = w.add_fact("accusation", {"accuser": w.rng.choice(alive), "accused": accused, "victim": victim},
                         secrecy="public", importance=2, truth=False, known_by=[w.rng.choice(alive)])
        entry.update({"accused": accused, "victim": victim})
    elif kind == "letter":
        w.stress(who, -30)
        w.add_fact("letter", {"who": who}, importance=1, known_by=[who])
    elif kind == "windfall_loss":
        loss = w.money(who) // 4
        w.add_money(who, -loss, why="windfall_loss")
        w.stress(who, 10)
    w.mischief_log.append(entry)
    beat(w, "mischief", w.rng.choice(T.MISCHIEF_NOTICE))


# ---------------- 新面孔（懶惰生成的最小版本） ----------------
def drifters(w: World):
    pop = sum(1 for n in w.npcs.values() if n["status"] in ("normal", "jailed") and not n.get("traveler"))
    if (pop < 18 and w.rng.random() < 0.18) or (pop < 26 and w.rng.random() < 0.025):
        spawn_drifter(w)


MARK_PARTS = ("臉上", "疤")    # 同一處寫兩種特徵就打架（臉上的新疤配上滿臉雀斑、新疤配舊疤）


def mark_clash(look: str, mark: str) -> bool:
    """外貌特徵跟身分本來的樣子寫到同一處：一個人臉上不會同時是「新疤」又「長滿雀斑」。"""
    return any(part in look and part in mark for part in MARK_PARTS)


def spawn_drifter(w: World, role_index: int | None = None) -> str | None:
    w.drifter_seq += 1
    nid = f"d{w.drifter_seq}"
    role, work, traits, look = DRIFTER_ROLES[role_index if role_index is not None else w.rng.randrange(len(DRIFTER_ROLES))]
    from .content.nature import DRIFTER_NATURE
    # 不跟鎮上任何人同名（活著、走了、過世的都算：同名會讓傳聞、見聞錄對不上人）；名字的男女跟身分對得上
    taken = {x for m in w.npcs.values() for x in (m.get("name"), m.get("call"))}
    gender = DRIFTER_GENDER.get(role)
    given = DRIFTER_GIVEN_F if gender == "f" else DRIFTER_GIVEN_M if gender == "m" else DRIFTER_GIVEN_M + DRIFTER_GIVEN_F
    names = [s + g for s in DRIFTER_SURNAMES for g in given if s + g not in taken]
    name = w.rng.choice(names) if names else f"{w.rng.choice(DRIFTER_SURNAMES)}{given[0]}{w.drifter_seq}"
    # 外貌：身分的樣子＋一個自己的特徵（盡量跟同身分的人不一樣）
    seen = {m.get("appearance", "") for m in w.npcs.values() if m.get("role") == role}
    marks = [mk for mk in DRIFTER_MARKS if not any(mk in a for a in seen)] or DRIFTER_MARKS
    mark = w.rng.choice(marks)
    # 不跟身分本來的樣子打架：身分已經寫了臉上的疤，就不再配「臉上長滿雀斑」「眉毛上有一道舊疤」。
    # 擲骰照舊（同一份清單、同一次 choice），抽到打架的就往後順延到第一個不打架的：外貌只是外貌，不該改動世界的骰子序列
    if mark_clash(look, mark):
        i = marks.index(mark)
        mark = next((m for m in marks[i + 1:] + marks[:i] if not mark_clash(look, m)), mark)
    look = f"{look}{mark}。"
    base = {"kind": 5, "greed": 5, "temper": 5, "courage": 5, "honesty": 5, "gossip": 4, "pride": 5, "vice": 3}
    base.update(traits)
    for k in base:
        base[k] = max(0, min(10, base[k] + w.rng.randint(-2, 2)))
    spec = {
        "name": name, "call": name, "aliases": [name], "role": role, "home": "temple", "work": work,
        "schedule": ["temple", work, work, "tavern", "den" if base["vice"] >= 5 else "tavern", "temple"],
        "traits": base, "money": (5, 30), "income": 6, "appearance": look,
        "persona": f"剛到青石鎮的{role}，沒人知道底細。",
    }
    n = make_npc(w, nid, spec)
    n["voice_key"] = "generic"
    n["location"] = "gate"
    w.npcs[nid] = n
    if w.flows is not None:          # 量測用：新面孔身上的錢是從鎮外帶進來的
        w.flows.arrived(w, nid, n["money"])
    domains, senses, kinds = DRIFTER_NATURE.get(role, ([], {}, []))
    mind.init_mind(n, domains, senses)
    for kind in kinds:
        tid = mind.add_thing(w, kind, host=nid, origin="arrival")
        noticed = mind.noticeable(w, n, w.things[tid], contact=True)
        if noticed:
            mind.believe_thing(w, nid, tid, noticed, "self")
    fid = w.add_fact("arrival", {"who": nid}, place="gate", data={"role": role}, importance=1,
                     known_by=[nid, "wu"], witnesses=witnesses_at(w, "gate", exclude=(nid,)))
    emit(w, fid, "gate")
    return nid
