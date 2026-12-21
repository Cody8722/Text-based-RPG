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
- 藥鋤藥簍的三條來路、沒人賣時鎮上的人接手：見「跟賣家買工具」那一段。
- 誰都能上山採（2026-12 Cody 決定）：不會草藥的人採得少，採回來的裡頭常混著認錯的草（`NOVICE_*`）；
  自己看不出哪幾把是錯的（行囊裡只看得到總數），拿去賣時才被懂行的人挑出來扔掉。上山的趟數多了會慢慢熟練
  （`player["herb_trips"]`）：採得多、採錯少。會草藥的人照原本的規則，不擲採錯的骰。
  不會草藥的人不能擺藥草攤（不是他的手藝），採到的可以拿去濟世堂，大夫挑過、照自己的錢和需要收（`sell`）。
- 一批藥草記成 `[採的那天, 採對的幾把, 採錯的幾把]`（存檔版本 6）。
"""

from __future__ import annotations

from . import sim, speech
from .content import text as T

TOOL = "herb_tools"
TOOL_NAME = "一把藥鋤和一隻藥簍"
TOOL_PRICE = 24          # 跟雜貨攤買一副的價錢
TOOL_COST = 15           # 雜貨攤跟行商進一副的本錢
TOOL_STOCK = 2           # 雜貨攤開局帶著的存貨
TOOL_STOCK_MAX = 3       # 行商回鎮時，雜貨攤最多補到幾副
# 藥鋤壞掉有兩條路，各自獨立擲骰（2026-12-20 Cody：「技藝不精也會破壞工具」「技藝不精是兩次投擲」）：
# 1. 自然磨損：每上山一趟擲一次，只看東西耐不耐用，跟技藝無關（磨損那一類，可以低於 10%）。
# 2. 技藝：不會草藥的人先擲有沒有失手（鋤到石頭、硬撬樹根），失手了再擲藥鋤會不會因此壞。
# 所以手生的人一趟最多擲三次；真懂草藥的人只擲自然磨損那一次。
TOOL_BREAK_PCT = 6       # 買的藥鋤：每上山一趟自然磨損壞掉的機率（%）
NOVICE_SLIP = 30         # 不會草藥的人第一趟失手的機率（%）；每多上山一趟少 NOVICE_SLIP_STEP，到技藝那一類的下限為止
NOVICE_SLIP_STEP = 2
NOVICE_SLIP_MIN = 10     # 再熟也偶爾失手（技藝那一類的下限）
SLIP_BREAK_PCT = 25      # 失手時，買的藥鋤因此壞掉的機率（%）

GATHER_TICKS = 12        # 上山採一趟藥：兩個時辰（來回加上找）
GATHER_PERIODS = (0, 1)  # 清晨或上午出發，回來還趕得上擺攤；再晚就趕不及天黑前回來
GATHER_TRIES = 10        # 一趟最多採得到幾把
GATHER_PCT = 55          # 每一把採不採得到（%）；下雨、身子虛都會打折
WILT_PCT = {1: 12, 2: 35, 3: 65}   # 採了幾天的藥草，每一把當天清晨枯掉的機率（%）；更久的照最高（夾到 97）
WILT_MAX = 90

# 不會草藥的人上山：起初每一把只有 NOVICE_PCT 採得到，採到的每一把有 NOVICE_WRONG 是認錯的草；
# 每多上山一趟，採得到 +NOVICE_PCT_STEP、採錯 −NOVICE_WRONG_STEP，各自到上下限為止（擲骰是技藝那一類，10～90%）
NOVICE_PCT = 25
NOVICE_PCT_STEP = 2
NOVICE_PCT_MAX = 45      # 熟練了也還是比真懂草藥的人（GATHER_PCT）少
NOVICE_WRONG = 50
NOVICE_WRONG_STEP = 3
NOVICE_WRONG_MIN = 8     # 再熟也偶爾認錯

# 濟世堂收藥草：大夫自己挑過，只收採對的，一把給 BUY_PRICE 文；手邊的藥草夠用了（BUY_CAP）就不收，
# 每天配藥用掉 BUY_USE 把（收來的藥草有去處，需要也會再長出來）
BUYER = "bai"
BUY_PRICE = 2
BUY_CAP = 10
BUY_USE = 2


# ---------------------------------------------------------------- 身上的東西
def inv(w) -> dict:
    return w.player.setdefault("inventory", {})


def batches(w) -> list:
    return inv(w).setdefault("herbs", [])


def count(w) -> int:
    """玩家以為自己身上有幾把（採對的加上認錯的：自己分不出來）。"""
    return sum(b[1] + b[2] for b in inv(w).get("herbs", []))


def good(w) -> int:
    """真正是藥草的幾把（世界的真實；玩家看不到這個數）。"""
    return sum(b[1] for b in inv(w).get("herbs", []))


def wrong(w) -> int:
    return sum(b[2] for b in inv(w).get("herbs", []))


def _tidy(w):
    inv(w)["herbs"] = [b for b in batches(w) if b[1] + b[2] > 0]


def has_tools(w) -> bool:
    return inv(w).get(TOOL, 0) > 0


def take(w, k: int) -> int:
    """賣出 k 把採對的（先賣最早採的）。回傳實際拿出來幾把。"""
    left, got = k, 0
    for b in batches(w):
        use = min(left, b[1])
        b[1] -= use
        left -= use
        got += use
        if not left:
            break
    _tidy(w)
    return got


def throw_wrong(w) -> int:
    """懂行的人挑出認錯的草，扔掉。回傳扔了幾把。"""
    n = wrong(w)
    for b in batches(w):
        b[2] = 0
    _tidy(w)
    return n


def practice(w) -> int:
    return w.player.get("herb_trips", 0)


def gather_odds(w) -> tuple[float, float]:
    """(每一把採得到的機率, 採到的每一把是認錯的機率)，都是 %。會草藥的人不會認錯（不擲那顆骰）。"""
    if knows_herbs(w):
        return GATHER_PCT, 0
    t = practice(w)
    return (min(NOVICE_PCT_MAX, NOVICE_PCT + NOVICE_PCT_STEP * t),
            max(NOVICE_WRONG_MIN, NOVICE_WRONG - NOVICE_WRONG_STEP * t))


def slip_pct(w) -> float:
    """不會草藥的人這一趟失手的機率（%）；真懂草藥的人不擲這顆骰（回傳 0）。"""
    if knows_herbs(w):
        return 0
    return max(NOVICE_SLIP_MIN, NOVICE_SLIP - NOVICE_SLIP_STEP * practice(w))


def tool_rolls(w) -> tuple[bool, bool]:
    """這一趟藥鋤會不會壞：(自然磨損壞了, 失手弄壞了)。兩條路各自獨立擲骰，都記進隱藏的擲骰日誌。
    自然磨損只看東西耐不耐用；失手那一路只有手生的人擲：先擲失手，失手了再擲壞不壞。"""
    made = crude(w)
    worn = w.roll_logged("herb_tool_wear", CRUDE_BREAK_PCT if made else TOOL_BREAK_PCT, "wear", crude=made)
    broke = False
    if not knows_herbs(w) and w.roll_logged("herb_slip", slip_pct(w), "skill", trips=practice(w)):
        broke = w.roll_logged("herb_slip_break", CRUDE_SLIP_BREAK_PCT if made else SLIP_BREAK_PCT, "wear", crude=made)
    return worn, broke


def knows_herbs(w) -> bool:
    """會採藥的人：手藝裡有草藥（認得百草，才知道山上哪些挖得、哪些挖不得）。"""
    from .vocation import craft_domains

    return "herbal" in craft_domains(w.player)


def carried_words(w) -> list[str]:
    """行囊裡的藥草與工具怎麼說（玩家自己身上的東西，自己知道）。"""
    out = []
    n = count(w)
    if n:
        old = any(w.day - b[0] >= 1 for b in batches(w))
        out.append(f"{n}把藥草" + ("（有些不是今天採的）" if old else ""))
    if has_tools(w):
        out.append("自己綁的藥鋤和藥簍" if crude(w) else "藥鋤和藥簍")
    if inv(w).get(WOOD):
        out.append("一根木柄和一捆藤條")
    if inv(w).get(IRON):
        out.append(f"{inv(w)[IRON]}塊舊鐵件")
    return out


# ---------------------------------------------------------------- 動作清單
def actions(w) -> list[dict]:
    """鎮口：上山採藥（或說明為什麼不行）。"""
    from .content.locations import NIGHT_PERIODS
    from .player import act_
    if w.player["location"] != "gate" or w.period in NIGHT_PERIODS:
        return []
    if w.player.get("gathered_day") == w.day:
        return [act_("gather_late", "今天已經上過一趟山了，好找的都挖過了，明天再去", "here", hint="info")]
    if w.period not in GATHER_PERIODS:
        return [act_("gather_late", "想上山採藥，可這時候出發，天黑前回不來，明天趁早吧", "here", hint="info")]
    if not has_tools(w):
        return [act_("gather_no_tool", "想上山採藥，可手邊沒有藥鋤和藥簍（鎮上有人賣，行商路過也帶；"
                     "或是自己找木料、鐵件綁一副）", "here", hint="info")]
    return [act_("gather", "出鎮上山採些藥草", "here")]


GATHER_DONE = ["你出了鎮口，往後山的林子裡鑽，{how}，兩個時辰後背著藥簍回到鎮上，採到{n}把藥草。",
               "你沿著山溪往上走，翻石頭、扒草叢，{how}，忙了兩個時辰，藥簍裡有了{n}把藥草。",
               "你在後山的坡上找了兩個時辰，{how}，回來時數了數，一共{n}把藥草。"]
GATHER_HOW = ["挖了些根、掐了些葉", "認準了幾叢車前、蒲公英", "在背陰的石縫裡找到幾株好的"]
GATHER_HOW_NOVICE = ["哪些是藥、哪些是野草，你其實認不太準，看著像的就挖", "照著聽來的樣子找，葉子長得差不多的都掐了些",
                     "挖了幾叢自己覺得像藥的"]
GATHER_HOW_PRACTICED = ["比起頭幾回，眼睛利了些", "這回認得比較有把握了", "認熟了幾種常見的，挖得順手多了"]
GATHER_NONE = "你在後山轉了兩個時辰，{why}，藥簍裡空空的，只好兩手空空地回到鎮上。"
PRACTICED_TRIPS = 6      # 不會草藥的人上山幾趟之後，旁白改說「認得比較有把握了」（只影響措辭）


def gather(w):
    """上山採一趟藥：每一把各擲一次骰；下雨山路滑、身子虛手腳慢，都採得少。藥鋤用久了可能壞掉。"""
    from . import market

    w.player["gathered_day"] = w.day
    base, wrong_pct = gather_odds(w)
    novice = not knows_herbs(w)
    pct = base * market.effort(w, "gather") / (2 if w.weather == "雨" else 1) * (CRUDE_YIELD if crude(w) else 1)
    n = sum(1 for _ in range(GATHER_TRIES) if w.roll(pct, "skill"))
    bad = sum(1 for _ in range(n) if w.roll(wrong_pct, "skill")) if novice else 0
    w.player["herb_trips"] = practice(w) + 1
    market.tell_slip(w, n)
    if n:
        bs = batches(w)
        if bs and bs[-1][0] == w.day:
            bs[-1][1] += n - bad
            bs[-1][2] += bad
        else:
            bs.append([w.day, n - bad, bad])
        if novice:
            how = speech.pick(w, "_gather_how_n", GATHER_HOW_PRACTICED if practice(w) > PRACTICED_TRIPS
                              else GATHER_HOW_NOVICE)
        else:
            how = speech.pick(w, "_gather_how", GATHER_HOW)
        # 採到幾把是玩家自己數的（認錯的也算進去，自己分不出來）
        sim.beat(w, "action", T.fill(speech.pick(w, "_gather", GATHER_DONE), n=n, how=how))
    else:
        why = "雨下個不停，山路又濕又滑" if w.weather == "雨" else "好找的都被人挖過了"
        sim.beat(w, "action", T.fill(GATHER_NONE, why=why))
    worn, slipped = tool_rolls(w)
    if worn or slipped:
        made = crude(w)
        lose_tools(w)
        if slipped and not worn:
            sim.beat(w, "action", "你一鋤下去鋤在石頭上，自己綁的藥鋤當場散了架，要再採藥，得另外弄一副。" if made else
                     "你使力去撬一截樹根，藥鋤的木柄「喀」一聲斷了，要再採藥，得另外買一把。")
        else:
            sim.beat(w, "action", "下山時自己綁的藥鋤散了架，藤條鬆了、鐵件也崩了口，要再採藥，得另外弄一副。" if made else
                     "下山時藥鋤的木柄「喀」一聲斷了，要再採藥，得另外買一把。")
    from .player import footprint

    footprint(w, f"頭一回上山採藥，採到{n}把藥草。", key="gather")
    sim.advance(w, GATHER_TICKS)


# ---------------------------------------------------------------- 枯掉
def daily(w):
    """清晨：隔了夜的藥草，每一把各擲一次骰會不會枯。只有身上真的有藥草才擲。"""
    buyer_daily(w)
    if not inv(w).get("herbs"):
        return
    lost = 0
    for b in batches(w):
        age = w.day - b[0]
        if age < 1:
            continue
        pct = WILT_PCT.get(age, WILT_MAX)
        for i in (1, 2):      # 採對的、認錯的一樣會蔫
            gone = sum(1 for _ in range(b[i]) if w.roll(pct, "wear"))
            b[i] -= gone
            lost += gone
    _tidy(w)
    if lost:
        left = count(w)
        sim.beat(w, "system", f"擱了一夜，有{lost}把藥草蔫了、發黃，賣不出去了，只好扔掉。"
                 + (f"還剩{left}把能賣。" if left else ""))


# ---------------------------------------------------------------- 濟世堂收藥草
def buyer_stash(w) -> int:
    return (w.npcs[BUYER].get("goods") or {}).get("herbs", 0) if BUYER in w.npcs else 0


def buyer_daily(w):
    """大夫每天配藥用掉幾把收來的藥草（不擲骰；收過才有）。"""
    if buyer_stash(w):
        w.npcs[BUYER]["goods"]["herbs"] = max(0, buyer_stash(w) - BUY_USE)


def sell_options(w, nid: str) -> list[tuple[str, str]]:
    n = w.npcs[nid]
    if nid != BUYER or n["status"] != "normal" or n.get("bedridden") or not count(w):
        return []
    return [("sell_herbs", f"把身上的藥草拿給{w.name(nid)}看看收不收")]


def sell(w, nid: str):
    """大夫一把一把挑過：認錯的挑出來扔掉（玩家這才知道），採對的照自己手邊缺多少、錢夠不夠收。"""
    from .dialogue import say

    bad = throw_wrong(w)
    lines = []
    if bad:
        lines.append(f"{w.name(nid)}把藥草攤在櫃上一把一把翻，挑出{bad}把撥到一邊：「這些不是藥，長得像罷了，"
                     "有的還吃不得。」順手扔進了簍子。")
    have = good(w)
    want = max(0, BUY_CAP - buyer_stash(w))
    k = min(have, want, w.money(nid) // BUY_PRICE)
    if k:
        take(w, k)
        w.transfer(nid, "player", k * BUY_PRICE)
        goods = w.npcs[nid].setdefault("goods", {})
        goods["herbs"] = goods.get("herbs", 0) + k
        lines.append(f"「剩下這{k}把還行，一把{BUY_PRICE}文，我收了。」" if bad else
                     f"{w.name(nid)}一把一把翻過，點點頭：「{k}把，一把{BUY_PRICE}文，我收了。」")
        if have > k:
            lines.append("「其餘的我這幾天用不上，你拿去別處問問吧。」")
    elif have:
        lines.append("「藥草我手邊還夠用，這幾天不收了。」" if not want else "「這陣子手頭緊，收不起。」")
    elif not bad:
        lines.append("「你這兒沒什麼能用的。」")
    say(w, nid, "".join(lines))


# ---------------------------------------------------------------- 跟賣家買工具
# 藥鋤藥簍有三條來路（2026-12 Cody 決定，甲 2 選 BCD）：
# - 跟賣這門貨的鎮民買（開局是雜貨攤，`TOOL_PRICE`）；存貨拿自己的錢跟行商進（`restock`）。
# - 行商在鎮上時也直接賣，比鎮上貴（`TRADER_PRICE`）；貨是他從鎮外帶進來的（`trader_arrives`）。
# - 自己綁一副（`make`）：木柄、藤條上山自己砍（`cut_wood`），鐵件跟船家買船上換下來的舊鐵、或跟行商買；
#   綁出來的比較爛（`CRUDE_*`：採得少、容易壞）。
# 賣這門貨的鎮民都不在了（走了、倒了、被抓），鎮上的人每天擲骰看有沒有人動念接手（`takeover`）：
# 接手的人要有本錢，貨照樣拿自己的錢跟行商進。誰都不會被搬到玩家身邊。
TRADER = "hu"
TRADER_PRICE = 34        # 行商直接賣一副的價錢（比鎮上貴）
TRADER_CARRY = 2         # 行商每回進鎮隨身帶幾副（從鎮外帶進來）
IRON = "iron"
IRON_NAME = "一塊舊鐵件"
IRON_PRICE = {"laohe": 6, "hu": 9}     # 船家賣船上換下來的舊鐵；行商的貴些
IRON_SELLERS = ("laohe", TRADER)
BOAT_IRON = 2            # 船家開局手邊有幾塊換下來的舊鐵
TRADER_IRON = 3          # 行商每回進鎮隨身帶幾塊
WOOD = "wood"
WOOD_TICKS = 6           # 上山砍木柄、割藤條：一個時辰
WOOD_PCT = 80            # 找得到合用的木頭、藤條（下雨、身子虛打折）
MAKE_TICKS = 6           # 自己綁一副：一個時辰
MAKE_PCT = 70            # 綁得成（不成就是木柄劈了，鐵件還在）
CRUDE = "herb_tools_crude"
CRUDE_BREAK_PCT = 20     # 自己綁的每上山一趟自然磨損壞掉的機率（買的是 TOOL_BREAK_PCT）
CRUDE_SLIP_BREAK_PCT = 50   # 失手時，自己綁的因此壞掉的機率（買的是 SLIP_BREAK_PCT）
CRUDE_YIELD = 0.8        # 自己綁的挖起來不順手，每把採得到的機率打八折
TAKEOVER_PCT = 20        # 賣藥鋤的鎮民都不在時，每天有人動念接手的機率
TAKEOVER_CAPITAL = 45    # 要有這麼多錢才接得起（進貨的本錢加上撐幾天）


def seller_ids(w) -> list[str]:
    return [nid for nid, n in w.npcs.items() if TOOL in (n.get("goods") or {})]


def stock(w, nid: str) -> int:
    return (w.npcs[nid].get("goods") or {}).get(TOOL, 0)


def price(nid: str) -> int:
    return TRADER_PRICE if nid == TRADER else TOOL_PRICE


def crude(w) -> bool:
    return bool(inv(w).get(CRUDE))


def lose_tools(w):
    inv(w)[TOOL] = 0
    inv(w).pop(CRUDE, None)


def talk_options(w, nid: str) -> list[tuple[str, str]]:
    """談話選單：手邊沒有工具的人，可以跟賣這門貨的人買；要自己綁的，可以跟有舊鐵的人買鐵件。"""
    n = w.npcs[nid]
    if n["status"] != "normal" or n.get("bedridden") or has_tools(w):
        return []
    out = []
    if TOOL in (n.get("goods") or {}):
        if stock(w, nid) <= 0:
            out.append(("buy_tools", f"問問{w.name(nid)}還有沒有藥鋤、藥簍"))
        elif w.player["money"] >= price(nid):
            out.append(("buy_tools", f"跟{w.name(nid)}買{TOOL_NAME}（{price(nid)}文）"))
    if nid in IRON_SELLERS and iron_stock(w, nid) > 0 and not inv(w).get(IRON) and \
            w.player["money"] >= IRON_PRICE[nid]:
        out.append(("buy_iron", f"跟{w.name(nid)}買{IRON_NAME}，自己綁藥鋤用（{IRON_PRICE[nid]}文）"))
    return out


def buy(w, nid: str):
    from .dialogue import say

    cost = price(nid)
    if stock(w, nid) <= 0:
        if nid == TRADER:
            say(w, nid, f"{w.name(nid)}搖搖頭：「這趟帶的藥鋤都出手了，下回吧。」")
        else:
            say(w, nid, f"{w.name(nid)}攤開手：「藥鋤？上回那幾把都賣光啦，得等行商下回帶貨來。」")
        return
    if w.player["money"] < cost:
        say(w, nid, f"{w.name(nid)}瞄了瞄你的錢袋：「{cost}文，一文都不能少。」")
        return
    w.transfer("player", nid, cost)
    w.npcs[nid]["goods"][TOOL] -= 1
    lose_tools(w)
    inv(w)[TOOL] = 1
    w.adjust_opinion(nid, "player", 1)
    if nid == TRADER:
        say(w, nid, f"{w.name(nid)}從貨擔裡翻出一把藥鋤、一隻藥簍：「{cost}文。府城的鐵匠打的，鎮上可買不到這麼好的。」")
    else:
        say(w, nid, f"{w.name(nid)}從攤子底下抽出一把藥鋤、一隻竹編的藥簍：「{cost}文。鋤頭是鐵打的，別拿去撬石頭就好。」")


def restock(w, trader: str):
    """行商回鎮：賣藥鋤的鎮民拿自己的錢跟行商進貨（錢從賣家轉給行商）；錢不夠就少進。"""
    for nid in seller_ids(w):
        n = w.npcs[nid]
        if nid == trader or n["status"] != "normal":
            continue
        while n["goods"][TOOL] < TOOL_STOCK_MAX and w.money(nid) >= TOOL_COST * 2:
            w.transfer(nid, trader, TOOL_COST)
            n["goods"][TOOL] += 1


def trader_arrives(w, trader: str):
    """行商進鎮：先賣貨給鎮上賣藥鋤的人（他們付錢），自己再隨身帶幾副、幾塊鐵件直接賣（從鎮外帶進來的貨）。"""
    restock(w, trader)
    goods = w.npcs[trader].setdefault("goods", {})
    goods[TOOL] = max(goods.get(TOOL, 0), TRADER_CARRY)
    goods[IRON] = max(goods.get(IRON, 0), TRADER_IRON)


# ---------------------------------------------------------------- 自己綁一副
def iron_stock(w, nid: str) -> int:
    return (w.npcs[nid].get("goods") or {}).get(IRON, 0) if nid in w.npcs else 0


def buy_iron(w, nid: str):
    from .dialogue import say

    cost = IRON_PRICE.get(nid, 0)
    if not cost or iron_stock(w, nid) <= 0 or w.player["money"] < cost:
        say(w, nid, f"{w.name(nid)}擺擺手：「沒了沒了，舊鐵早給人收走啦。」")
        return
    w.transfer("player", nid, cost)
    w.npcs[nid]["goods"][IRON] -= 1
    inv(w)[IRON] = inv(w).get(IRON, 0) + 1
    if nid == "laohe":
        say(w, nid, f"{w.name(nid)}從船艙底下摸出一塊鏽了半邊的舊鐵箍：「船上換下來的，{cost}文拿去。磨一磨還能用。」")
    else:
        say(w, nid, f"{w.name(nid)}挑了一塊鐵片給你：「{cost}文。拿去讓人敲一敲，當鋤頭使也湊合。」")


def make_actions(w) -> list[dict]:
    """手邊沒有藥鋤：鎮口可以上山砍木柄、割藤條；木料、鐵件都齊了，到哪兒都能坐下來自己綁一副。"""
    from .content.locations import NIGHT_PERIODS
    from .player import act_
    if has_tools(w) or w.period in NIGHT_PERIODS:
        return []
    out = []
    if w.player["location"] == "gate" and not inv(w).get(WOOD) and w.period in GATHER_PERIODS and \
            w.player.get("wood_day") != w.day:
        out.append(act_("cut_wood", "上山砍根木柄、割些藤條，回來自己綁藥鋤藥簍", "here"))
    if inv(w).get(WOOD) and inv(w).get(IRON):
        out.append(act_("make_tools", "拿木柄、藤條和鐵件，自己綁一副藥鋤藥簍", "here"))
    return out


def cut_wood(w):
    from . import market

    w.player["wood_day"] = w.day
    pct = WOOD_PCT * market.effort(w, "wood") / (2 if w.weather == "雨" else 1)
    got = w.roll(pct, "skill")
    market.tell_slip(w, got)
    if got:
        inv(w)[WOOD] = 1
        sim.beat(w, "action", "你上了後山，挑了一根粗細合手的硬木砍下來當柄，又割了一捆青藤，揹著下山。"
                 + ("" if inv(w).get(IRON) else "要綁成藥鋤，還缺一塊鐵。"))
    else:
        why = "雨下得山路濕滑，" if w.weather == "雨" else ""
        sim.beat(w, "action", f"你在後山轉了一個時辰，{why}合用的木頭不是太粗就是太脆，只好空手回來。")
    sim.advance(w, WOOD_TICKS)


def make(w):
    """自己綁：擲骰綁不綁得成；綁成了是一副比較爛的（`CRUDE_*`）；綁不成木柄劈了，鐵件還在。"""
    inv(w)[WOOD] = 0
    if w.roll(MAKE_PCT, "skill"):
        inv(w)[IRON] = max(0, inv(w).get(IRON, 0) - 1)
        inv(w)[TOOL] = 1
        inv(w)[CRUDE] = True
        sim.beat(w, "action", "你把鐵件在石頭上磨出刃口，楔進木柄，用藤條一圈圈紮緊，又編了個歪歪扭扭的藥簍。"
                 "看著不怎麼樣，總算能用。")
    else:
        sim.beat(w, "action", "你把鐵件往木柄裡楔，用力一敲，木柄「啪」地從中間劈開了。鐵件還在，木頭得另外再找。")
    sim.advance(w, MAKE_TICKS)


# ---------------------------------------------------------------- 有人接手這門生意
def active_sellers(w) -> list[str]:
    return [nid for nid in seller_ids(w) if nid != TRADER and w.npcs[nid]["status"] == "normal"
            and not w.npcs[nid].get("bedridden")]


def takeover_candidates(w) -> list[str]:
    return [nid for nid, n in w.npcs.items()
            if n["status"] == "normal" and not n.get("bedridden") and not n.get("child")
            and nid != TRADER and TOOL not in (n.get("goods") or {}) and w.money(nid) >= TAKEOVER_CAPITAL]


def takeover_weight(w, nid: str) -> float:
    n = w.npcs[nid]
    return n["traits"].get("greed", 5) + (4 if n.get("work") == "market" else 0) + 1


def takeover(w):
    """每天清晨：鎮上賣藥鋤的人都不在了（走了、倒了、被抓），擲骰看有沒有人動念接手。
    接手的人拿自己的錢跟行商進貨（行商在鎮上就當場進，不在就等他回來）。不排定哪天一定有人接。"""
    if not seller_ids(w) or active_sellers(w):
        return
    cands = takeover_candidates(w)
    if not cands or not w.roll(TAKEOVER_PCT, "choice"):
        return
    weights = [takeover_weight(w, c) for c in cands]
    r = w.rng.random() * sum(weights)
    who = cands[-1]
    for c, wt in zip(cands, weights):
        r -= wt
        if r < 0:
            who = c
            break
    gone = next((s for s in seller_ids(w) if s != TRADER), None)
    w.npcs[who].setdefault("goods", {})[TOOL] = 0
    w.npcs[who]["took_over_day"] = w.day
    w.flags.setdefault("_takeovers", []).append({"day": w.day, "who": who, "from": gone})
    if w.free(TRADER):
        restock(w, TRADER)
    roles = {"who": who} | ({"from": gone} if gone else {})
    fid = w.add_fact("took_over_trade", roles, place="market", secrecy="public", importance=2,
                     known_by=[who] + [n for n in w.present_npcs("market") if n != who])
    w.flags.setdefault("_town_news", []).append(fid)
