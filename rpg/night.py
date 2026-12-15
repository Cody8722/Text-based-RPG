"""坊門、市、夜禁與巡夜（地圖第 4 支）。

只在有地圖（版本 1）時作用；沒有地圖的舊鎮照舊。照設計文件的時辰（一天六個時辰：清晨、上午、午後、傍晚、入夜、深夜）：

- 市：上午開、傍晚收（MARKET_OPEN）。開市前、收市後市裡只剩空架子：照作息要去市集的人改去別處
  （擺攤的人回自己住的地方，其他人回家）。市裡的酒館不跟著收。
- 坊門：深夜關（GATE_SHUT）。關了以後坊裡照樣走；出入坊要過坊門——
  NPC 敲門說情擲一次骰（NPC_GATE_PCT），沒過就留在原地；玩家走到坊門前自己選說情、翻牆或回頭（player 的 ward_gate 分岔）。
- 夜禁：深夜（CURFEW）。巡夜的是巡檢所的人（PATROL，還在鎮上、沒臥床的才算）。在街上走一段擲一次「撞上巡夜」，
  撞上再擲「放不放你過」（去請大夫、抓藥、自己病著的放行機率高很多，但不是 100），沒放就罰錢，錢數也擲；
  罰的錢交到攔人的那個人手上（不憑空消失）。

每一個「過不過得去」「會不會被抓」都是擲骰（world.roll，夾 3～97）；落到玩家頭上的用 roll_logged 記下。
"""

from __future__ import annotations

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


def active(w) -> bool:
    return townmap.version(w) >= 1


def block_of(w, loc: str | None):
    if not loc or loc not in w.map.get("places", {}):
        return None
    return w.map["places"][loc].get("block")


def gate_shut(w, period: int | None = None) -> bool:
    return active(w) and (w.period if period is None else period) in GATE_SHUT


def crosses_gate(w, a: str | None, b: str | None) -> bool:
    """從 a 走到 b 要不要出入坊門（兩邊不在同一個坊；大街、城門口不在坊裡）。"""
    if not active(w) or a == b:
        return False
    ba, bb = block_of(w, a), block_of(w, b)
    return ba != bb and (ba is not None or bb is not None)


def market_open(w, period: int) -> bool:
    return not active(w) or period in MARKET_OPEN


def curfew(w) -> bool:
    return active(w) and w.period in CURFEW


def on_patrol(w) -> list[str]:
    """這會兒在巡夜的人：巡檢所的人還在鎮上、沒臥床、沒病倒。"""
    out = []
    for nid in PATROL:
        n = w.npcs.get(nid)
        if n and n["status"] == "normal" and not n.get("bedridden") and n.get("condition") != "ill":
            out.append(nid)
    return out


def errand(w, who: str, dest: str | None) -> bool:
    """唐律許的夜行：去請大夫、抓藥，或自己病著。"""
    e = w.ent(who)
    return dest == "pharmacy" or e.get("condition") == "ill" or e.get("health", 100) < 40


# ---------------------------------------------------------------- NPC

def npc_night_target(w, n: dict, target: str | None) -> str | None:
    """NPC 這個時辰要去 target：深夜要出入坊門就先敲門說情（擲骰），沒過就留在原地。"""
    here = n.get("location")
    if target is None or here is None or not gate_shut(w) or not crosses_gate(w, here, target):
        return target
    if n["id"] in PATROL:          # 巡夜的人自己有鑰匙
        return target
    return target if w.roll(NPC_GATE_PCT) else here


def npc_patrol(w, n: dict, here: str | None, target: str | None):
    """NPC 深夜在街上走：撞上巡夜就可能被罰。"""
    if not curfew(w) or target is None or here == target or n["id"] in PATROL:
        return
    guards = [g for g in on_patrol(w) if g != n["id"]]
    if not guards or not w.roll(PATROL_PCT):
        return
    if w.roll(ERRAND_LET_GO_PCT if errand(w, n["id"], target) else LET_GO_PCT):
        return
    fine(w, n["id"], guards[0] if len(guards) == 1 else w.pick_weighted([(g, 1) for g in guards]))


def fine(w, who: str, guard: str) -> int:
    amount = w.rng.randint(*FINE)
    got = w.transfer(who, guard, amount, why="curfew_fine")
    w.add_fact("curfew_fine", {"who": who, "guard": guard}, place="street", data={"amount": got},
               secrecy="private", importance=1, known_by=[who, guard])
    return got
