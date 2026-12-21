"""坊裡擲出來的私店（地圖第 5 支）。

只在有地圖（版本 1）時作用；沒有地圖的舊鎮照舊。照設計文件：

- 每天清晨，每個有人住的坊（市不算，市裡的是官府許可的店）擲一次「今天有沒有人在家裡偷開店」。
  坊裡的人越窮（住戶身上的錢平均越少）機率越高（OPEN_BASE＋POOR_LINE）。
- 誰開：坊裡每個能開的住戶都可能，份量看性子、手頭緊不緊，和「被抓到要賠上什麼」（stake）：
  有正當店面／產業的人（店主、攤主）、官差份量很小、挑中了也多半不敢（WILLING），但不是零；
  有一份正經活計的次之；什麼營生都沒有的人最敢。身分只看資料（名下產業、巡夜名單、有沒有收入），不看名字。
- 開店的一定是一個已經在鎮上的住戶，賣的是自己手上的東西，不憑空出貨：
  私酒＝先拿自己的錢跟酒館東家買幾壺（錢進酒館東家）、再一碗一碗賣給鄰居；
  小賭局＝拿自己的錢當莊；私當＝拿自己的錢放給急著用錢的鄰居，利錢比錢三爺低。
  私賣藥草：鎮上手上有藥草的只有收藥草的藥鋪，沒有住戶拿得出貨，所以現在擲不出來（等鎮民也會採藥再接）。
- 鄰居（同一個坊的住戶）各自擲骰知不知道這家私店；NPC 本來就要去喝酒、去賭的時候，知道近處有私店的，擲骰改去私店。
  玩家人在那個坊、私店開著的時辰，看得到，也可以進去喝一碗、賭兩把。
- 開了有代價，機率都跟開店者的身分和私店的地點掛鉤：
  被看到：開店時辰人就在那裡、還不知道的人各自擲骰看出來（開在人來人往的地方，看到的人自然多；有店面的人臉熟，更容易被認出）；
  被告發：知道的人各自擲一次（只在剛知道之後擲一次，不是天天擲）要不要去巡檢所說；信官府、討厭開店的人、
  被搶了生意的同行（有同類正當店面的人）、離巡檢所近的，都比較會去說；有店面的人被盯得緊，官差則少有人敢告；
  被抓：巡檢所的人傍晚到深夜每個時辰擲一次「巡到」；巡的人已經知道（被告發過、自己聽說）的、離巡檢所近的、
  開在有人進出的店面裡的，都比較容易巡到。巡到就罰開店的人，罰的錢交到巡到的人手上，店收掉。
  私酒沒賣完的酒一併收走，也交到那個人手上（不憑空消失）。
- 私店每天清晨擲一次收不收（CLOSE_PCT）；本錢賠光、酒賣完、開店的人不在了也收。

所有的「開不開」「知不知道」「去不去」「巡不巡得到」都是擲骰（world.roll，照性質分類夾範圍）；落到玩家頭上的用 roll_logged 記下。
私店記在 w.flags["_shops"]（世界狀態，進存檔與雜湊；舊存檔沒有就是沒有私店，不用升存檔版本）。
"""

from __future__ import annotations

from . import office
from . import limits, night, sanction

KINDS = ("wine", "gamble", "pawn")
KIND_NAME = {"wine": "私酒", "gamble": "小賭局", "pawn": "私當"}
HOURS = (3, 4, 5)             # 傍晚、入夜、深夜開著

OPEN_BASE = 2                 # 每個坊每天開出一家私店的基本機率（%）
POOR_LINE = 120               # 住戶身上平均的錢比這少，越少越容易有人偷開店
POOR_STEP = 15                # 平均每少這麼多文，機率多 1%
CLOSE_PCT = 35                # 開著的私店每天清晨收掉的機率（%）
KNOW_PCT = 60                 # 同坊的鄰居知道這家私店的機率（%）
WORD_PCT = 6                  # 私店開著的每天清晨，鎮上每個人從開店的人那裡聽說的機率（%）；越好這一口越容易聽說
WORD_PER_VICE = 3
DROP_IN_PCT = 8               # 開店的時辰人就在私店那裡（同住的鄰居）、知道有這家：順手喝一碗、押一把的機率（%）
DROP_IN_PER_VICE = 3
PREFER_PCT = 50               # 本來要去酒館／賭坊的人，知道近處有私店就改去的機率（%）

WINE_STOCK = 3                # 私酒：手上的酒不夠這麼多碗，就跟酒館東家買到這麼多
WINE_COST = 2                 # 一碗的本錢（付給酒館東家）
WINE_PRICE = (2, 4)           # 一碗賣多少（比酒館便宜）
PLAYER_WINE = 3               # 玩家喝一碗私酒的價錢
GAMBLE_BANK = 40              # 小賭局：開莊至少要有的本錢
GAMBLE_CLOSE_BELOW = 10       # 莊家錢輸到這以下就收
GAMBLE_WIN_PCT = 42           # 跟賭坊同一個勝率
PAWN_BANK = 80                # 私當：至少要有的本錢
PAWN_INTEREST = 20            # 利錢（%；錢三爺是 30）
PAWN_DAYS = (4, 7)
PAWN_MAX = 60                 # 私當一次最多放多少

# 身分：被抓到要賠上什麼（從資料判斷：名下有產業＝有正當店面；巡夜名單＝官差；有收入或工錢＝有正經活計）
STAKES = ("shop", "post", "trade", "none")
STAKE_SCALE = {"shop": 0.12, "post": 0.1, "trade": 0.6, "none": 1.0}   # 在坊裡挑誰開店的份量
WILLING = {"shop": 15, "post": None, "trade": 65, "none": 90}         # 挑中了真的敢開的機率（%）；官差見下
# 官差在自己的地方開私店＝官差公然違法，是罕見的大事（2026-12-20 Cody）：照一局 30 天倒算。
OFFICER_P30 = 3               # 一局 30 天裡大約 3% 的局，會有官差開私店（改前約 7%，60 天約 18%）
OFFICER_PICKS_30 = 0.7        # 一局 30 天裡官差大約被挑中幾次（300 局實測）；倒算出挑中後敢開約 4.3%
NEED_FLOOR = 0.3              # 手頭寬裕的人也還有這麼一點想頭
VISIBLE = {"shop": 1.5, "post": 0.6, "trade": 1.0, "none": 0.8}       # 被看出來、被巡到的倍數（臉熟、店面有人進出）
REPORT_STAKE = {"shop": 1.5, "post": 0.4, "trade": 1.0, "none": 1.0}  # 被告發的倍數（官差少有人敢告）

SEE_PCT = 20                  # 開店的時辰人在那裡、還不知道的人，看出來的機率（%）；愛打聽的多一點
REPORT_BASE = 4               # 知道的人去巡檢所說的基本機率（%），一個人對一家只擲一次
REPORT_PER_LAW = 3            # 信官府（stance law）每一級
REPORT_PER_HONEST = 1         # 性子老實每一點（5 以上才加）
REPORT_DISLIKE = 10           # 討厭開店的人：好感每低這麼多 +1%
REPORT_RIVAL = 20             # 被搶了生意的同行
NEAR_TICKS = 3                # 離巡檢所走這麼多格以內算近
NEAR_REPORT = 6               # 近的，多去說一點（%）
RIVAL_OF = {"wine": ("tavern",), "gamble": ("den",), "pawn": ("den",)}   # 哪類正當店面會被搶生意

FIND_PCT = {3: 2, 4: 3, 5: 6}   # 巡檢所的人每個時辰巡到一家開著的私店的機率（%）；深夜夜禁時最常巡
PAWN_FIND_SCALE = 0.5         # 私當不擺在明處，巡到的機率打對折
SHOP_FINE = (20, 60)          # 罰多少（擲出來的，身上不夠就全拿）
KNOWN_FIND_SCALE = 4          # 巡的人已經知道有這家：巡到的倍數
NEAR_FIND_SCALE = 1.5         # 離巡檢所近
CROWD_FIND_STEP = 0.1         # 那裡每多一個人（有人進出的店面），巡到的倍數多這麼多


def shops(w) -> list[dict]:
    return w.flags.get("_shops", [])


def _residents(w, block: str) -> list[str]:
    return [nid for nid, n in w.npcs.items() if n["status"] == "normal" and night.block_of(w, n.get("home")) == block]


def _home_of_block(w, block: str) -> str | None:
    for pid, p in w.map.get("places", {}).items():
        if p.get("block") == block:
            return pid
    return None


def wards(w) -> list[str]:
    """有人住的坊（不含市、不含不在坊裡的地方），照 id 排好（擲骰順序固定）。"""
    kinds = {b["id"]: b["kind"] for b in w.map.get("blocks", [])}
    out = set()
    for n in w.npcs.values():
        b = night.block_of(w, n.get("home"))
        if b and kinds.get(b) == "ward":
            out.add(b)
    return sorted(out)


def open_pct(w, block: str) -> float:
    res = _residents(w, block)
    if not res:
        return 0
    mean = sum(w.money(r) for r in res) / len(res)
    return OPEN_BASE + max(0.0, POOR_LINE - mean) / POOR_STEP


def stake(w, nid: str) -> str:
    """被抓到要賠上什麼：shop 名下有產業（正當店面、攤子、船）／post 官差／trade 有正經活計／none 什麼營生都沒有。"""
    if nid in office.patrol(w):
        return "post"
    if any(p["owner"] == nid for p in w.properties.values()):
        return "shop"
    n = w.npcs[nid]
    if n.get("income", 0) > 0 or (n.get("wage_from") and n.get("wage")):
        return "trade"
    return "none"


def willing(w, nid: str) -> bool:
    """被挑中的人敢不敢真的開：官差是罕見的大事（照 30 天倒算），其他人是違規冒險的選擇。"""
    from .world import rare_pct

    s = stake(w, nid)
    if s == "post":
        return w.roll(rare_pct(OFFICER_P30, OFFICER_PICKS_30), "rare")
    return w.roll(WILLING[s], "risk")


def _need(w, nid: str) -> float:
    """手頭越緊越想多一條財路。"""
    return NEED_FLOOR + max(0.0, POOR_LINE - w.money(nid)) / POOR_LINE


def _feasible(w, nid: str) -> list[tuple[str, float]]:
    n = w.npcs[nid]
    t = n["traits"]
    out = []
    tav = w.properties.get("tavern", {}).get("owner")
    if tav and tav != nid and w.free(tav) and w.money(nid) >= _wine_need(w, nid) * WINE_COST:
        out.append(("wine", 3.0))
    if w.money(nid) >= GAMBLE_BANK:
        out.append(("gamble", 1 + t["vice"] / 3))
    if w.money(nid) >= PAWN_BANK:
        out.append(("pawn", 1 + t["greed"] / 3))
    return out


def _wine_need(w, nid: str) -> int:
    return max(0, WINE_STOCK - (w.npcs[nid].get("goods") or {}).get("wine", 0))


def _operators(w, block: str) -> list[tuple[str, float]]:
    out = []
    for nid in _residents(w, block):
        n = w.npcs[nid]
        if n.get("bedridden") or n.get("traveler") or limits.is_child(w, nid):
            continue
        if not _feasible(w, nid):
            continue
        t = n["traits"]
        temper = 1 + t["vice"] / 2 + (10 - t["honesty"]) / 3 + n["stress"] / 30
        out.append((nid, temper * _need(w, nid) * STAKE_SCALE[stake(w, nid)]))
    return out


def _close(w, shop: dict, why: str):
    shop["closed"] = why
    w.flags["_shops"] = [s for s in shops(w) if s is not shop]
    n = w.npcs.get(shop["who"])
    if n and shop.get("stock"):            # 沒賣完的私酒留在自己手上
        goods = n.setdefault("goods", {})
        goods["wine"] = goods.get("wine", 0) + shop["stock"]
        shop["stock"] = 0


def daily(w):
    """清晨：開著的私店擲收不收，沒有私店的坊擲有沒有人開。"""
    if not night.active(w):
        return
    from . import sim

    for s in list(shops(w)):
        n = w.npcs.get(s["who"])
        if not n or n["status"] != "normal" or n.get("bedridden"):
            _close(w, s, "gone")
        elif s["kind"] == "gamble" and w.money(s["who"]) < GAMBLE_CLOSE_BELOW:
            _close(w, s, "broke")
        elif s["kind"] == "pawn" and w.money(s["who"]) < PAWN_BANK // 2:
            _close(w, s, "broke")
        elif s["kind"] == "wine" and not s.get("stock"):
            _close(w, s, "sold_out")
        elif w.roll(CLOSE_PCT, "choice"):
            _close(w, s, "quit")
    for s in shops(w):
        _word(w, s)
    for s in list(shops(w)):
        _report(w, s)
    taken = {s["block"] for s in shops(w)}
    for block in wards(w):
        if block in taken or not w.roll(open_pct(w, block), "risk"):
            continue
        who = w.pick_weighted(_operators(w, block))
        if not who or not willing(w, who):
            continue
        kind = w.pick_weighted(_feasible(w, who))
        loc = w.npcs[who]["home"]
        shop = {"who": who, "kind": kind, "block": block, "loc": loc, "day": w.day, "mulled": []}
        if kind == "wine":            # 先用手上剩的酒，不夠才跟酒館東家買
            goods = w.npcs[who].setdefault("goods", {})
            have = goods.pop("wine", 0)
            need = max(0, WINE_STOCK - have)
            paid = w.transfer(who, w.properties["tavern"]["owner"], need * WINE_COST, why="privshop_stock") if need else 0
            shop["stock"] = have + paid // WINE_COST
            if not shop["stock"]:
                continue
        vis = VISIBLE[stake(w, who)]
        knows = [who] + [r for r in _residents(w, block) if r != who and w.roll(KNOW_PCT * vis, "skill")]
        fid = w.add_fact("private_shop", {"who": who}, place=loc, data={"kind": kind}, secrecy="private",
                         importance=1, known_by=knows)
        shop["fact"] = fid
        w.flags.setdefault("_shops", []).append(shop)
        w.bump("private_shop")
        sim.emit(w, fid, loc)


def keeps_shop(w, nid: str, period: int) -> bool:
    if period not in HOURS or not night.active(w):
        return False
    n = w.npcs.get(nid)
    if not n or n.get("bedridden") or n.get("condition") == "ill" or n.get("health", 100) < 40:
        return False
    return any(s["who"] == nid and s["kind"] != "pawn" for s in shops(w))


def _word(w, s: dict):
    """口耳相傳：鎮上的人各自擲骰從開店的人那裡聽說，好喝兩口、好賭兩把的人容易聽說（私當不往外說）。"""
    if s["kind"] == "pawn" or not s.get("fact"):
        return
    for nid, n in w.npcs.items():
        if nid == s["who"] or n["status"] != "normal" or s["fact"] in n["knows"] or limits.is_child(w, nid):
            continue
        if w.roll(WORD_PCT + n["traits"]["vice"] * WORD_PER_VICE, "choice"):
            w.learn(nid, s["fact"], s["who"])


def _near_yamen(w, loc: str | None) -> bool:
    from . import townmap

    return "yamen" in w.map.get("places", {}) and townmap.move_ticks(w, loc, "yamen") <= NEAR_TICKS


def report_pct(w, nid: str, s: dict) -> float:
    """nid 知道這家私店：去巡檢所說的機率。看說的人（信不信官府、老不老實、討不討厭開店的、是不是被搶了生意的同行）、
    開店的人的身分、私店離巡檢所多近。"""
    n = w.npcs[nid]
    from . import stance

    pct = REPORT_BASE + max(0, stance.lean(n, "law")) * REPORT_PER_LAW + max(0, n["traits"]["honesty"] - 5) * REPORT_PER_HONEST
    pct += max(0, -w.opinion(nid, s["who"])) / REPORT_DISLIKE
    if any(w.properties[p]["owner"] == nid for p in RIVAL_OF.get(s["kind"], ()) if p in w.properties):
        pct += REPORT_RIVAL
    if _near_yamen(w, s["loc"]):
        pct += NEAR_REPORT
    return pct * REPORT_STAKE[stake(w, s["who"])]


def _report(w, s: dict):
    """知道這家私店、還沒想過要不要告的人，各自擲一次。告了：巡檢所的人從他那裡聽說（照說的人的版本）。"""
    fid = s.get("fact")
    if not fid:
        return
    from . import sim

    mulled = s.setdefault("mulled", [])
    for nid in sorted(w.npcs):
        n = w.npcs[nid]
        if nid == s["who"] or nid in mulled or nid in office.patrol(w) or fid not in n["knows"]:
            continue
        if n["status"] != "normal" or n.get("bedridden") or limits.is_child(w, nid):
            continue
        mulled.append(nid)
        if not w.roll(report_pct(w, nid, s), "risk"):
            continue
        guards = [g for g in office.patrol(w) if g != s["who"] and w.free(g) and sanction.on_duty(w, g)]
        if not guards:
            return
        guard = w.pick_weighted([(g, 1) for g in guards])
        rid = w.add_fact("private_shop_reported", {"who": s["who"], "reporter": nid, "guard": guard}, place="yamen",
                         data={"kind": s["kind"]}, secrecy="private", importance=1, causes=[fid],
                         known_by=[nid, guard])
        w.learn(guard, fid, nid)
        s["reported"] = w.day
        w.bump("private_shop_reported")
        sim.emit(w, rid, "yamen")


def see(w):
    """開店的時辰，人在那裡、還不知道有這家的，各自擲骰看出來（開在人多的店面裡，看到的人就多）。"""
    for s in open_now(w):
        fid = s.get("fact")
        if not fid:
            continue
        vis = VISIBLE[stake(w, s["who"])]
        for nid in w.present_npcs(s["loc"]):
            n = w.npcs[nid]
            if nid == s["who"] or fid in n["knows"] or n.get("bedridden"):
                continue
            if w.roll(SEE_PCT * vis + n["traits"]["gossip"] * 2, "skill"):
                w.learn(nid, fid, "witness")


def open_now(w, period: int | None = None) -> list[dict]:
    """這會兒開著的私店：在開店的時辰，開店的人也在家。"""
    p = w.period if period is None else period
    if not night.active(w) or p not in HOURS:
        return []
    return [s for s in shops(w) if w.npcs.get(s["who"], {}).get("location") == s["loc"]]


def at(w, loc: str | None, kind: str | None = None) -> dict | None:
    for s in open_now(w):
        if s["loc"] == loc and (kind is None or s["kind"] == kind):
            return s
    return None


def _reachable(w, n: dict, s: dict) -> bool:
    """深夜坊門關著：只有本來就在這個坊裡的人去得了。"""
    return not night.gate_shut(w) or night.block_of(w, n.get("location")) == s["block"]


def pick_for(w, n: dict, kind: str) -> dict | None:
    """這個人本來要去喝酒／賭錢：知道哪裡有開著的私店（深夜坊門關了就只能是自己人在的坊），擲骰改去。"""
    cands = [s for s in open_now(w) if s["kind"] == kind and s["who"] != n["id"]
             and s.get("fact") in n["knows"] and _reachable(w, n, s)]
    if kind == "wine":
        cands = [s for s in cands if s.get("stock")]
    if not cands or not w.roll(PREFER_PCT, "choice"):
        return None
    return cands[0]


def serve_wine(w, n: dict, s: dict) -> int:
    n["location"] = s["loc"]
    cost = w.rng.randint(*WINE_PRICE)
    paid = w.transfer(n["id"], s["who"], cost, why="privshop_wine")
    s["stock"] -= 1
    return paid


def bet_table(w, n: dict, s: dict):
    n["location"] = s["loc"]
    bet = min(n["money"], w.rng.randint(1, 3) * 5)
    if w.roll(GAMBLE_WIN_PCT, "odds"):
        w.transfer(s["who"], n["id"], bet, why="privshop_gamble")
    else:
        w.transfer(n["id"], s["who"], bet, why="privshop_gamble")
        w.stress(n["id"], 4)


def pawn_lender(w, n: dict, amount: int) -> dict | None:
    """急著用錢、找不到熟人借：自己住的坊裡有私當，就先去那裡（比錢三爺便宜）。"""
    if amount > PAWN_MAX:
        return None
    block = night.block_of(w, n.get("home"))
    for s in shops(w):
        if s["kind"] != "pawn" or s["block"] != block or s["who"] == n["id"] or s.get("fact") not in n["knows"]:
            continue
        if w.money(s["who"]) >= amount + 20 and w.opinion(s["who"], n["id"]) >= -20:
            return s
    return None


def drop_in(w):
    """開店的時辰，人就在私店那裡又知道有這家的（多半是同住的鄰居），各自擲骰順手喝一碗、押一把。"""
    for s in open_now(w):
        if s["kind"] == "pawn":
            continue
        for nid in w.present_npcs(s["loc"]):
            n = w.npcs[nid]
            if nid == s["who"] or n.get("bedridden") or s.get("fact") not in n["knows"] or limits.is_child(w, nid):
                continue
            if n["money"] < (WINE_PRICE[1] if s["kind"] == "wine" else 5) or (s["kind"] == "wine" and not s.get("stock")):
                continue
            if not w.roll(DROP_IN_PCT + n["traits"]["vice"] * DROP_IN_PER_VICE, "choice"):
                continue
            if s["kind"] == "wine":
                serve_wine(w, n, s)
                w.stress(nid, -6)
            else:
                bet_table(w, n, s)


# ---------------------------------------------------------------- 巡查

def find_pct(w, s: dict, guards: list[str]) -> float:
    """這個時辰巡到這家的機率：時辰、私當不擺明處、巡的人知不知道、離巡檢所多近、那裡人多不多、開店的人的身分。"""
    pct = FIND_PCT.get(w.period, 0) * (PAWN_FIND_SCALE if s["kind"] == "pawn" else 1)
    if any(s.get("fact") in w.npcs[g]["knows"] for g in guards):
        pct *= KNOWN_FIND_SCALE
    if _near_yamen(w, s["loc"]):
        pct *= NEAR_FIND_SCALE
    crowd = len([n for n in w.present_npcs(s["loc"]) if n != s["who"]])
    return pct * (1 + crowd * CROWD_FIND_STEP) * VISIBLE[stake(w, s["who"])]


def patrol(w):
    """傍晚到深夜，每個時辰巡檢所的人擲一次巡不巡得到開著的私店；巡到就罰、收攤。"""
    if not night.active(w) or w.period not in HOURS:
        return
    from . import sim

    for s in list(open_now(w)):
        guards = [g for g in night.on_patrol(w) if g != s["who"]]
        if not guards:
            continue
        if not w.roll(find_pct(w, s, guards), "skill", lo=0.5):
            continue
        aware = [g for g in guards if s.get("fact") in w.npcs[g]["knows"]]
        pool = aware or guards
        guard = pool[0] if len(pool) == 1 else w.pick_weighted([(g, 1) for g in pool])
        fined = w.transfer(s["who"], guard, w.rng.randint(*SHOP_FINE), why="privshop_fine")
        seized = s.get("stock", 0)
        if seized:
            goods = w.npcs[guard].setdefault("goods", {})
            goods["wine"] = goods.get("wine", 0) + seized
            s["stock"] = 0
        loc = s["loc"]
        fid = w.add_fact("private_shop_fined", {"who": s["who"], "guard": guard}, place=loc,
                         data={"kind": s["kind"], "amount": fined, **({"seized": seized} if seized else {})},
                         secrecy="private", importance=2, causes=[s["fact"]] if s.get("fact") else [],
                         known_by=[s["who"], guard],
                         witnesses=sim.witnesses_at(w, loc, exclude=(s["who"], guard), notice_pct=60))
        _close(w, s, "fined")
        w.bump("private_shop_fined")
        sim.emit(w, fid, loc)


def notice_player(w):
    """玩家人在開著的私店那裡（醒著）：看得到這家私店。"""
    if not night.active(w) or w.player.get("sleeping"):
        return
    s = at(w, w.player.get("location"))
    if s and s.get("fact") and s["fact"] not in w.player["knows"]:
        w.learn("player", s["fact"], "witness")
        from . import sim

        sim.emit(w, s["fact"], s["loc"])
