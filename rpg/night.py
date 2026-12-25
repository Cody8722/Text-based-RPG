"""坊門、市、夜禁與巡夜（地圖第 4 支）。

只在有地圖（版本 1）時作用；沒有地圖的舊鎮照舊。照設計文件的時辰（一天六個時辰：清晨、上午、午後、傍晚、入夜、深夜）：

- 市：上午開、傍晚收（MARKET_OPEN）。開市前、收市後市裡只剩空架子：照作息要去市集的人改去別處
  （擺攤的人回自己住的地方，其他人回家）。市裡的酒館不跟著收。
- 坊門：深夜關（GATE_SHUT）。關了以後坊裡照樣走；出入坊要過坊門——
  NPC 敲門說情擲一次骰（NPC_GATE_PCT），沒過就留在原地；玩家走到坊門前自己選說情、翻牆或回頭（player 的 ward_gate 分岔）。
- 夜禁：深夜（CURFEW）。巡夜的是巡檢所的人（PATROL，還在鎮上、沒臥床的才算）。在街上走一段擲一次「撞上巡夜」，
  撞上再擲「放不放你過」（去請大夫、抓藥、自己病著的放行機率高很多，但不是 100），沒放就罰錢，錢數也擲；
  罰的錢交到攔人的那個人手上（不憑空消失）。
- 天快黑（第六輪試玩第 19 項）：入夜剩半個時辰、剩最後一格時擂暮鼓。玩家醒著、而且坊門跟他或眼前的人相干
  （今晚落腳處要過坊門、眼前有人照作息要過坊），就看得到、聽得到：鼓擂到第幾通、誰在收拾、照腳程趕不趕得上。只讀狀態。
  第七輪試玩：提醒在玩家動作開始前說（dusk_before），這個動作會跨過上閂那一刻也先說；做的時候門關了，
  做完照實說門已上閂（dusk_after）。原本在時間推進的每一格裡說，動作一長，玩家讀到時門往往已經關了。
- 關在坊門外：除了說情、翻牆、回頭，守門的（這一坊在家的大人，gate_keeper）在家就能塞錢（BRIBE，擲骰，成了錢進他口袋），
  門這一側有人家（lodge_host）就能求借宿（LODGE_PRICE，擲骰，成了錢給主人家、睡到天亮）。

- 上元節（正月十四、十五、十六三晚，rpg/festival.py）：金吾不禁，坊門不關、沒有夜禁、暮鼓不擂，市裡掛燈開著。
  哪幾天是燈節是曆法（世界規矩，不擲骰）；下面每個「關不關」都先看 `lantern_open`。

每一個「過不過得去」「會不會被抓」都是擲骰（world.roll，照性質分類夾範圍）；落到玩家頭上的用 roll_logged 記下。
"""

from __future__ import annotations

from . import office
from . import townmap

MARKET_OPEN = (1, 2, 3)       # 上午、午後、傍晚
GATE_SHUT = (5,)              # 坊門關：深夜（Cody 定的夜禁從深夜開始；坊門跟著，見 PR 說明）
CURFEW = (5,)                 # 夜禁：深夜
PATROL = ("zhao", "xiaoli")   # 巡夜的：巡檢所的人

NPC_GATE_PCT = 50             # NPC 深夜敲坊門說情，守門的肯開
PATROL_PCT = 15               # 夜禁時在街上走一段撞上巡夜
LET_GO_PCT = 30               # 撞上了，放你過去
ERRAND_LET_GO_PCT = 85        # 去請大夫、抓藥，或自己病著：唐律許夜行，放行機率高很多
FINE = (8, 25)                # 罰多少（擲出來的，身上不夠就全拿）

PLEAD_PCT = 40                # 玩家敲坊門說情：基本機率；鎮上越多人認得你越好說話
PLEAD_PER_STAGE = 12
CLIMB_BASE = 10               # 翻牆：看身手
CLIMB_PER_PROWESS = 10
CLIMB_SEEN_PCT = 30           # 翻牆被巡夜的看見

# 關在坊門外還能怎麼辦（第六輪試玩第 19 項，Cody 選 C）：成不成都擲骰，錢有來處也有去處
BRIBE = 10                    # 塞給守坊門的錢（從玩家身上扣，進守門那人的口袋；沒收就不扣）
BRIBE_PCT = 50                # 塞錢開門：基本機率；鎮上越多人認得你、守門的越看得起你越好說話
BRIBE_PER_STAGE = 8
LODGE_PRICE = 6               # 就近求借宿一晚給主人家的錢（比客棧便宜，睡得也不如客棧）
LODGE_PCT = 30                # 求借宿：基本機率；主人家越看得起你越肯
LODGE_PER_STAGE = 8
LODGE_HEAL = 12               # 借宿一晚緩回來多少（比廟簷下好、比客棧差；一樣以 market.TEMPLE_CAP 為頂）

# 天快黑時的徵兆（第六輪試玩第 19 項，Cody 選 B）：坊門深夜關是人人都知道的；入夜這個時辰
# 剩下這麼多格時，暮鼓一通一通擂起來（照鐘點，跟著世界的時刻走）
DUSK_SIGNS = (3, 1)           # 入夜剩半個時辰、剩最後一格
DUSK_PERIOD = 4               # 入夜


def active(w) -> bool:
    return townmap.version(w) >= 1


def block_of(w, loc: str | None):
    if not loc or loc not in w.map.get("places", {}):
        return None
    return w.map["places"][loc].get("block")


def lantern_open(w, day: int | None = None) -> bool:
    """上元燈節的晚上：金吾不禁，坊門不關、不禁夜行（曆法，不擲骰）。"""
    from . import festival

    return festival.active(w, day)


def gate_shut(w, period: int | None = None, day: int | None = None) -> bool:
    """坊門這會兒（或 day 那天的 period 時辰）關著沒有。"""
    return active(w) and (w.period if period is None else period) in GATE_SHUT and not lantern_open(w, day)


def crosses_gate(w, a: str | None, b: str | None) -> bool:
    """從 a 走到 b 要不要出入坊門（兩邊不在同一個坊；大街、城門口不在坊裡）。"""
    if not active(w) or a == b:
        return False
    ba, bb = block_of(w, a), block_of(w, b)
    return ba != bb and (ba is not None or bb is not None)


def market_open(w, period: int) -> bool:
    """市開著沒有。燈節的入夜、深夜市裡掛燈，照樣開著。"""
    from . import festival

    return not active(w) or period in MARKET_OPEN or (period in festival.NIGHTS and lantern_open(w))


def curfew(w) -> bool:
    return active(w) and w.period in CURFEW and not lantern_open(w)


def on_patrol(w) -> list[str]:
    """這會兒在巡夜的人：巡檢所的人還在鎮上、沒臥床、沒病倒。"""
    out = []
    for nid in office.patrol(w):
        n = w.npcs.get(nid)
        if n and n["status"] == "normal" and not n.get("bedridden") and n.get("condition") != "ill" \
                and not n.get("dismissed") and n.get("suspended_until", -1) < w.day:    # 停了差、丟了差事的不巡（sanction）
            out.append(nid)
    return out


def errand(w, who: str, dest: str | None) -> bool:
    """唐律許的夜行：去請大夫、抓藥，或自己病著。"""
    e = w.ent(who)
    return dest == "pharmacy" or e.get("condition") == "ill" or e.get("health", 100) < 40


# ---------------------------------------------------------------- 關在門外：守門的、借宿的主人家
def gate_ward(w, here: str | None, dest: str | None):
    """要過的是哪一坊的門：人在坊裡就是這一坊的門，從大街進坊就是那一坊的門。"""
    return block_of(w, here) or block_of(w, dest)


def _home_now(w, nid: str) -> bool:
    from . import limits, sim

    n = w.npcs[nid]
    return (n["status"] == "normal" and not n.get("bedridden") and not n.get("traveler")
            and n.get("location") == sim.bed(n) and not limits.barred(w, nid, "invite"))


def gate_keeper(w, here: str | None, dest: str | None) -> str | None:
    """看這道坊門的人：住在這一坊、這會兒在家的大人（巡夜的人不算，他們自己有鑰匙）。
    坊裡的人輪著看門，誰看由世界定（照住處離坊門近、再照名字排），不擲骰；這一坊今晚沒人在家，就沒人收錢開門。"""
    blk = gate_ward(w, here, dest)
    if blk is None:
        return None
    side = here if block_of(w, here) == blk else dest
    cands = [nid for nid in w.npcs if nid not in office.patrol(w) and _home_now(w, nid)
             and block_of(w, w.npcs[nid]["location"]) == blk]
    if not cands:
        return None
    return min(cands, key=lambda nid: (townmap.move_ticks(w, side, w.npcs[nid]["location"])
                                       if side != w.npcs[nid]["location"] else 0, nid))


def lodge_host(w, here: str | None, refused=()) -> str | None:
    """在門這一側就近求借宿：住在這裡、這會兒在家的大人（客棧、土地廟本來就能睡，不另求）。
    先找看得起你的；今晚已經拒過你的不再敲。"""
    if not here or here in ("inn", "temple"):
        return None
    cands = [nid for nid in w.npcs if nid not in refused and nid not in office.patrol(w) and _home_now(w, nid)
             and w.npcs[nid]["location"] == here]
    if not cands:
        return None
    return max(cands, key=lambda nid: (w.opinion(nid, "player"), nid))


# ---------------------------------------------------------------- 天快黑的徵兆
def night_spot(w, n: dict) -> str | None:
    """這個人深夜要待的地方（照作息表；不擲骰、不碰天氣，只讀）。"""
    from . import sim

    if n["status"] != "normal":
        return None
    spot = n["schedule"][GATE_SHUT[0]] if n.get("employed", True) else n.get("home")
    return sim.bed(n) if spot == n.get("home") else spot


def route_gates(w, src: str | None, dst: str | None) -> tuple[int, int] | None:
    """從 src 走到 dst：一路要過幾道坊門、要走幾格。走不到回 None。"""
    if not src or not dst:
        return None
    if src == dst:
        return 0, 0
    path = townmap.route(w, src, dst)
    if not path:
        return None
    gates = ticks = 0
    cur = src
    for nxt in path:
        gates += crosses_gate(w, cur, nxt)
        ticks += townmap.move_ticks(w, cur, nxt)
        cur = nxt
    return gates, ticks


def ticks_to_shut(w) -> int | None:
    """離今晚坊門上閂還有幾格；已經關了（深夜）就回 None。"""
    from .world import TICKS_PER_DAY, TICKS_PER_PERIOD

    if lantern_open(w):
        return None             # 燈節：今晚坊門不上閂，暮鼓也不擂
    pos = w.clock % TICKS_PER_DAY
    shut = GATE_SHUT[0] * TICKS_PER_PERIOD
    return shut - pos if pos < shut else None


def step_end(w, aid: str, loc: str | None) -> str | None:
    """這一步做完玩家人在哪：走路的那一步是目的地（或下一站），其他動作就在原地。"""
    from .player import GATE_TICKS

    kind, _, rest = aid.partition(":")
    p = w.player
    if kind == "move" and rest:
        return rest
    if kind == "walk_on" and p.get("walk") and p["walk"].get("hops"):
        return p["walk"]["hops"][0]
    if kind == "goto":              # 按了推薦路線：這一步走的是路線的第一段（第九輪試玩：照出發地算，叫人去這一步就到的客棧）
        from . import routes

        hops = routes.plan_for(w, aid)
        return hops[0] if hops else loc
    pd = w.pending
    if kind == "pend" and pd and pd.get("kind") == "ward_gate" and rest in GATE_TICKS and rest != "lodge":
        return pd.get("dest") or loc
    return loc


def _stake(w, loc: str, end: str | None = None):
    """坊門關不關跟玩家、跟眼前的人相不相干：(眼前收拾著要過坊的人, 今晚落腳處, (幾道坊門, 幾格) 或 None)；
    都不相干回 None（鼓照擂，旁白不提，免得天天同一句）。
    end：這一步做完人在哪（走路那一步的目的地）。去落腳處的路照那裡算——這一步就是往落腳處走的話，
    不再叫人「動身去」它（第八輪試玩：人到了客棧還被叫去客棧）。"""
    from . import market

    leaving = [nid for nid in w.present_npcs(loc)
               if not w.npcs[nid].get("bedridden") and crosses_gate(w, loc, night_spot(w, w.npcs[nid]))]
    bed = "inn" if w.player["money"] >= market.inn_price(w) else "temple"
    src = end or loc
    way = route_gates(w, src, bed) if src != bed else None
    if not leaving and not (way and way[0]):
        return None
    return leaving, bed, way


def _dusk_memory(w) -> dict:
    rec = w.text.get("dusk")
    if not isinstance(rec, dict) or rec.get("day") != w.day:
        rec = w.text["dusk"] = {"day": w.day, "done": []}
    return rec


def dusk_before(w, aid: str) -> bool:
    """玩家動手做事之前，先看坊門還有多久上閂（第七輪試玩：提醒太晚）。

    提醒要在動作開始前說，才對得上玩家讀到它的那一刻：
    - 暮鼓已經擂到 DUSK_SIGNS 的哪一通（入夜剩半個時辰、剩最後一格），今晚還沒說過，就說；
    - 或者這個動作照按鈕的時間會跨過上閂那一刻，就先說還剩多久。
    每一截都從此刻的世界讀出來（鐘點、作息、地圖），只讀狀態、只寫旁白，不擲骰、不改世界；
    說過哪一通是措辭的記性（World.text）。回傳有沒有說。"""
    if not active(w):
        return False
    p = w.player
    loc = p.get("location")
    if loc is None or w.pending or p.get("sleeping") or not p.get("arrived", True) \
            or p.get("jailed_until", 0) >= w.day:
        return False
    left = ticks_to_shut(w)
    if left is None:
        return False
    from .player import action_ticks

    ticks = action_ticks(aid, w)
    if ticks in ("sleep", "day"):
        return False            # 就地睡下、關著過一天：門關不關跟這一步不相干
    rec = _dusk_memory(w)
    reached = [k for k in DUSK_SIGNS if left <= k and k not in rec["done"]]
    stage = min(reached) if reached else None
    crossing = isinstance(ticks, int) and ticks >= left
    if stage is None and not crossing:
        return False
    end = step_end(w, aid, loc)
    stake = _stake(w, loc, end)
    if stake is None:
        return False
    if stage is not None:
        rec["done"].extend(k for k in DUSK_SIGNS if k >= stage and k not in rec["done"])
    from . import outcomes, sim

    leaving, bed, way = stake
    text = outcomes.dusk_text(w, stage, left, loc, leaving, bed, way, end=end)
    # 這是鐘點的提醒（跟清晨「新的一天」同類），不是地點隨機的路人小事（ambient）
    sim.beat(w, "system", text, tag={"what": "dusk_sign", "night": True, "place": bed})
    return True


def dusk_after(w, aid: str, start: int, warned: bool):
    """這一步做的時候坊門上了閂（開始時還開著、做完已經關了）：照實說門已經上閂，
    讓玩家讀到的最後一句坊門消息跟此刻對得上。動作前提醒過的一定交代；沒提醒過的，
    門關跟你、跟眼前的人相干才說。走到坊門前被擋下的，那一句已經說了門關著，不重複。"""
    from .world import TICKS_PER_DAY, TICKS_PER_PERIOD

    if not active(w):
        return
    shut = start - start % TICKS_PER_DAY + GATE_SHUT[0] * TICKS_PER_PERIOD
    if not start < shut <= w.clock or lantern_open(w, start // TICKS_PER_DAY + 1):
        return
    p = w.player
    loc = p.get("location")
    if loc is None or p.get("sleeping") or p.get("jailed_until", 0) >= w.day:
        return
    from .player import action_ticks

    if action_ticks(aid, w) in ("sleep", "day"):
        return
    if any((b.get("tag") or {}).get("what") == "gate_shut" for b in w.feed):
        return
    stake = _stake(w, loc)
    if stake is None and not warned:
        return
    from . import market, outcomes, sim

    bed = stake[1] if stake else ("inn" if p["money"] >= market.inn_price(w) else "temple")
    way = stake[2] if stake else (route_gates(w, loc, bed) if loc != bed else None)
    text = outcomes.dusk_shut_text(w, w.clock - shut, bed, way)
    sim.beat(w, "system", text, tag={"what": "dusk_shut", "night": True, "place": bed})


# ---------------------------------------------------------------- NPC

def npc_night_target(w, n: dict, target: str | None) -> str | None:
    """NPC 這個時辰要去 target：深夜要出入坊門就先敲門說情（擲骰），沒過就留在原地。"""
    here = n.get("location")
    if target is None or here is None or not gate_shut(w) or not crosses_gate(w, here, target):
        return target
    if n["id"] in office.patrol(w):          # 巡夜的人自己有鑰匙
        return target
    return target if w.roll(NPC_GATE_PCT, "choice") else here


def npc_patrol(w, n: dict, here: str | None, target: str | None):
    """NPC 深夜在街上走：撞上巡夜就可能被罰。"""
    if not curfew(w) or target is None or here == target or n["id"] in office.patrol(w):
        return
    guards = [g for g in on_patrol(w) if g != n["id"]]
    if not guards or not w.roll(PATROL_PCT, "skill"):
        return
    if w.roll(ERRAND_LET_GO_PCT if errand(w, n["id"], target) else LET_GO_PCT, "choice"):
        return
    fine(w, n["id"], guards[0] if len(guards) == 1 else w.pick_weighted([(g, 1) for g in guards]))


def fine(w, who: str, guard: str) -> int:
    amount = w.rng.randint(*FINE)
    got = w.transfer(who, guard, amount, why="curfew_fine")
    w.add_fact("curfew_fine", {"who": who, "guard": guard}, place="street", data={"amount": got},
               secrecy="private", importance=1, known_by=[who, guard])
    return got
