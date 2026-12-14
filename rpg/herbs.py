"""藥草的來路：賣的藥草要先上山採，採回來的放久了會枯，上山前得先花錢買藥鋤、藥簍。全部是白盒規則。

世界規則「不能憑空出現東西」：
- 藥草從山上採來（`gather`）：清晨或上午從鎮口出發，花兩個時辰，一天上山一趟；採到幾把，每一把各擲一次骰。
  上山不算擺攤、扛貨那種「一趟活」（`vocation.WORK_PER_DAY`），代價是時辰：上了山，當天最多只剩一兩個時辰能擺攤。
- 採回來的藥草一批一批記著哪天採的（`player["inventory"]["herbs"] = [[採的那天, 幾把], ...]`）；
  每天清晨，隔了夜的每一把各擲一次骰會不會枯（放得越久越容易枯，`WILT_PCT`），枯了就丟掉。
- 擺藥草攤一位客人買走一把；身上沒有藥草就擺不了（`vocation.work_actions` 說明為什麼）。
- 藥鋤、藥簍向鎮上實際賣這種東西的人買（`seller_ids`：身上有 `goods["herb_tools"]` 這門貨的人），錢轉到對方身上；
  賣家的存貨是開局帶著的幾副，賣完了要等行商回鎮時拿錢跟行商進貨（`restock`），錢也從賣家轉給行商。
- 藥鋤用久了會壞：每上山一趟擲一次骰（`TOOL_BREAK_PCT`），壞了要再買。
"""

from __future__ import annotations

from . import sim, speech

TOOL = "herb_tools"
TOOL_NAME = "一把藥鋤和一隻藥簍"
TOOL_PRICE = 24          # 跟雜貨攤買一副的價錢
TOOL_COST = 15           # 雜貨攤跟行商進一副的本錢
TOOL_STOCK = 2           # 雜貨攤開局帶著的存貨
TOOL_STOCK_MAX = 3       # 行商回鎮時，雜貨攤最多補到幾副
TOOL_BREAK_PCT = 6       # 每上山一趟，藥鋤用壞的機率（%）

GATHER_TICKS = 12        # 上山採一趟藥：兩個時辰（來回加上找）
GATHER_PERIODS = (0, 1)  # 清晨或上午出發，回來還趕得上擺攤；再晚就趕不及天黑前回來
GATHER_TRIES = 10        # 一趟最多採得到幾把
GATHER_PCT = 55          # 每一把採不採得到（%）；下雨、身子虛都會打折
WILT_PCT = {1: 12, 2: 35, 3: 65}   # 採了幾天的藥草，每一把當天清晨枯掉的機率（%）；更久的照最高（夾到 97）
WILT_MAX = 90


# ---------------------------------------------------------------- 身上的東西
def inv(w) -> dict:
    return w.player.setdefault("inventory", {})


def batches(w) -> list:
    return inv(w).setdefault("herbs", [])


def count(w) -> int:
    return sum(n for _, n in inv(w).get("herbs", []))


def has_tools(w) -> bool:
    return inv(w).get(TOOL, 0) > 0


def take(w, k: int) -> int:
    """賣出 k 把（先賣最早採的）。回傳實際拿出來幾把。"""
    left, got = k, 0
    for b in batches(w):
        use = min(left, b[1])
        b[1] -= use
        left -= use
        got += use
        if not left:
            break
    inv(w)["herbs"] = [b for b in batches(w) if b[1] > 0]
    return got


def knows_herbs(w) -> bool:
    """會採藥的人：手藝裡有草藥（認得百草，才知道山上哪些挖得、哪些挖不得）。"""
    from .vocation import craft_domains

    return "herbal" in craft_domains(w.player)


def carried_words(w) -> list[str]:
    """行囊裡的藥草與工具怎麼說（玩家自己身上的東西，自己知道）。"""
    out = []
    n = count(w)
    if n:
        old = any(w.day - d >= 1 for d, k in batches(w) if k)
        out.append(f"{n}把藥草" + ("（有些不是今天採的）" if old else ""))
    if has_tools(w):
        out.append("藥鋤和藥簍")
    return out


# ---------------------------------------------------------------- 動作清單
def actions(w) -> list[dict]:
    """鎮口：上山採藥（或說明為什麼不行）。"""
    from .content.locations import NIGHT_PERIODS
    from .player import act_
    if w.player["location"] != "gate" or w.period in NIGHT_PERIODS or not knows_herbs(w):
        return []
    if w.player.get("gathered_day") == w.day:
        return [act_("gather_late", "今天已經上過一趟山了，好找的都挖過了，明天再去", "here", hint="info")]
    if w.period not in GATHER_PERIODS:
        return [act_("gather_late", "想上山採藥，可這時候出發，天黑前回不來，明天趁早吧", "here", hint="info")]
    if not has_tools(w):
        return [act_("gather_no_tool", "想上山採藥，可手邊沒有藥鋤和藥簍（市集的雜貨攤有賣）", "here", hint="info")]
    return [act_("gather", "出鎮上山採些藥草", "here")]


GATHER_DONE = ["你出了鎮口，往後山的林子裡鑽，{how}，兩個時辰後背著藥簍回到鎮上，採到{n}把藥草。",
               "你沿著山溪往上走，翻石頭、扒草叢，{how}，忙了兩個時辰，藥簍裡有了{n}把藥草。",
               "你在後山的坡上找了兩個時辰，{how}，回來時數了數，一共{n}把藥草。"]
GATHER_HOW = ["挖了些根、掐了些葉", "認準了幾叢車前、蒲公英", "在背陰的石縫裡找到幾株好的"]
GATHER_NONE = "你在後山轉了兩個時辰，{why}，藥簍裡空空的，只好兩手空空地回到鎮上。"


def gather(w):
    """上山採一趟藥：每一把各擲一次骰；下雨山路滑、身子虛手腳慢，都採得少。藥鋤用久了可能壞掉。"""
    from . import market

    w.player["gathered_day"] = w.day
    pct = GATHER_PCT * market.vigor(w) / (2 if w.weather == "雨" else 1)
    n = sum(1 for _ in range(GATHER_TRIES) if w.roll(pct))
    if n:
        bs = batches(w)
        if bs and bs[-1][0] == w.day:
            bs[-1][1] += n
        else:
            bs.append([w.day, n])
        sim.beat(w, "action", speech.pick(w, "_gather", GATHER_DONE).format(
            n=n, how=speech.pick(w, "_gather_how", GATHER_HOW)))
    else:
        why = "雨下個不停，山路又濕又滑" if w.weather == "雨" else "好找的都被人挖過了"
        sim.beat(w, "action", GATHER_NONE.format(why=why))
    if w.roll_logged("herb_tool_break", TOOL_BREAK_PCT):
        inv(w)[TOOL] = 0
        sim.beat(w, "action", "下山時藥鋤的木柄「喀」一聲斷了，要再採藥，得另外買一把。")
    from .player import footprint

    footprint(w, f"頭一回上山採藥，採到{n}把藥草。", key="gather")
    sim.advance(w, GATHER_TICKS)


# ---------------------------------------------------------------- 枯掉
def daily(w):
    """清晨：隔了夜的藥草，每一把各擲一次骰會不會枯。只有身上真的有藥草才擲。"""
    if not inv(w).get("herbs"):
        return
    lost = 0
    for b in batches(w):
        age = w.day - b[0]
        if age < 1:
            continue
        pct = WILT_PCT.get(age, WILT_MAX)
        gone = sum(1 for _ in range(b[1]) if w.roll(pct))
        b[1] -= gone
        lost += gone
    inv(w)["herbs"] = [b for b in batches(w) if b[1] > 0]
    if lost:
        left = count(w)
        sim.beat(w, "system", f"擱了一夜，有{lost}把藥草蔫了、發黃，賣不出去了，只好扔掉。"
                 + (f"還剩{left}把能賣。" if left else ""))


# ---------------------------------------------------------------- 跟賣家買工具
def seller_ids(w) -> list[str]:
    return [nid for nid, n in w.npcs.items() if TOOL in (n.get("goods") or {})]


def stock(w, nid: str) -> int:
    return (w.npcs[nid].get("goods") or {}).get(TOOL, 0)


def talk_options(w, nid: str) -> list[tuple[str, str]]:
    """談話選單：會採藥、手邊沒有工具的人，可以跟賣這門貨的人買。"""
    n = w.npcs[nid]
    if TOOL not in (n.get("goods") or {}) or n["status"] != "normal" or not knows_herbs(w) or has_tools(w):
        return []
    if stock(w, nid) <= 0:
        return [("buy_tools", f"問問{w.name(nid)}還有沒有藥鋤、藥簍")]
    if w.player["money"] < TOOL_PRICE:
        return []
    return [("buy_tools", f"跟{w.name(nid)}買{TOOL_NAME}（{TOOL_PRICE}文）")]


def buy(w, nid: str):
    from .dialogue import say

    if stock(w, nid) <= 0:
        say(w, nid, f"{w.name(nid)}攤開手：「藥鋤？上回那幾把都賣光啦，得等行商下回帶貨來。」")
        return
    if w.player["money"] < TOOL_PRICE:
        say(w, nid, f"{w.name(nid)}瞄了瞄你的錢袋：「{TOOL_PRICE}文，一文都不能少。」")
        return
    w.transfer("player", nid, TOOL_PRICE)
    w.npcs[nid]["goods"][TOOL] -= 1
    inv(w)[TOOL] = 1
    w.adjust_opinion(nid, "player", 1)
    say(w, nid, f"{w.name(nid)}從攤子底下抽出一把藥鋤、一隻竹編的藥簍：「{TOOL_PRICE}文。鋤頭是鐵打的，別拿去撬石頭就好。」")


def restock(w, trader: str):
    """行商回鎮：賣藥鋤的人拿自己的錢跟行商進貨（錢從賣家轉給行商）；錢不夠就少進。"""
    for nid in seller_ids(w):
        n = w.npcs[nid]
        if n["status"] != "normal":
            continue
        while n["goods"][TOOL] < TOOL_STOCK_MAX and w.money(nid) >= TOOL_COST * 2:
            w.transfer(nid, trader, TOOL_COST)
            n["goods"][TOOL] += 1
