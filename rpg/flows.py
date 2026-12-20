"""錢與藥的流水帳＋影子物價（量測工具，只記錄，不改任何東西）。

為什麼有這個檔：Cody 定了「不能憑空出現東西」。在動規則之前，先把現在的錢怎麼流看清楚：
- **流水帳**：每一文錢從哪來、到哪去。`World.add_money`（不經任何人的手，憑空多出或憑空消失）與
  `World.transfer`（從一個人轉到另一個人，守恆）都會在掛了流水帳時通知這裡，依分類加總到每一天。
  藥鋪存貨（`medicine_stock`）的每一次增減也記下來源。
- **影子物價**：每個店主／攤主每天照自己手上的錢、昨天的生意、存貨、客人手頭寬不寬，
  「如果能自己定價」會往哪邊喊一小步，用擲骰決定動不動、動多少（貪心的人比較敢漲）。只記下來，
  實際成交價完全不變，也不給任何 NPC 或玩家看。

邊界（不能讓量測改變世界）：
- 流水帳掛在 `World.flows`，不在 `to_dict()`／`state_hash()`／存檔裡；沒掛時 `World` 完全照舊。
- 影子物價的擲骰用自己的亂數流（由種子推出來的 `random.Random`），不碰 `world.rng`；只讀世界、不寫世界。
- `tests/test_flows.py` 守住：掛不掛流水帳，同一個種子、同一串動作，世界雜湊一模一樣。

  python -m rpg.cli flows --seeds 120 --days 60 --out 報告.md
"""

from __future__ import annotations

import math
import random
import statistics
import sys
from collections import Counter, defaultdict

# 分類：程式裡的名字 → 報告裡的說法。add_money 有 why 就用 why，沒有就用呼叫它的函式名。
LABELS = {
    # 憑空多出來
    "income": "鎮民每日收入",
    "income_shop": "鎮民每日收入：店主（客人另外有付錢）",
    "income_craft": "鎮民每日收入：其他手藝與活計（遊戲裡沒有客人付錢）",
    "income_garnish": "鎮民每日收入：被扣去抵債的那一半",
    "income_seized": "收走的產業每日進帳",
    "do_work_dock": "玩家碼頭扛貨",
    "do_stall": "玩家擺攤",
    "h_work": "玩家替熟人打雜",
    "convoy": "玩家替鏢隊幹活",
    "convoy_npc": "鎮民替鏢隊押車",
    "r_work": "鎮民碼頭零工",
    "trader_return": "行商回鎮帶回的錢",
    "found_purse": "撿到無主錢袋",
    "drifter_arrival": "新面孔帶進鎮的錢（鎮外帶進來）",
    "gamble_no_banker": "賭局（莊家不在時的輸贏）",
    # 憑空消失
    "npc_meal": "鎮民每天吃飯",
    "player_daily": "玩家每天吃飯雜用",
    "do_eat": "玩家買一頓飯",
    "gruel": "玩家煮粥施捨",
    "levy": "加徵糧錢",
    "rival_loss": "同行被搶走的生意",
    "drink_no_owner": "喝酒（店主不在時）",
    "collapse": "玩家昏倒少掉的錢",
    "fire": "失火",
    "windfall_loss": "莫名少掉的錢",
    # 轉手（守恆）
    "economy": "工錢與扣薪",
    "rent_day": "房租",
    "repay": "還債",
    "r_borrow": "鎮民借錢",
    "r_gamble": "賭局（莊家在場）",
    "do_gamble": "玩家賭錢（莊家在場）",
    "r_drink": "鎮民喝酒",
    "do_drink": "玩家喝酒",
    "do_sleep": "玩家住客棧",
    "r_medicine": "鎮民買藥看病",
    "h_buy_med": "玩家買藥",
    "h_doctor_self": "玩家看傷",
    "daily": "家裡先備一帖藥",
    "health_daily": "替病人買藥",
    "r_steal": "鎮民偷竊",
    "do_steal": "玩家偷竊",
    "r_help": "鎮民資助",
    "do_arrest": "罰款與賠還",
    "pay_fee": "病人付診金",
    "mark_daily": "玩家被扒",
    "_night_thief": "玩家睡著被摸",
    "maybe_alms": "好心人塞錢給玩家",
    "r_flee": "坐船逃走的船錢",
    "r_bribe": "行賄",
    "h_train": "玩家學拳",
    "pay_tab": "玩家還飯錢",
    "resolve_theft_seen": "當場討回贓款",
    "resolve_plea": "玩家給熟人錢或借錢",
    "h_ask_loan": "玩家向熟人借錢",
    "h_borrow": "玩家向放債的借錢",
    "h_repay_own": "玩家還債",
    "h_collect": "玩家討債",
    "curfew_fine": "夜禁罰款（交給巡夜的）",
    "gate_bribe": "塞給守坊門的錢（關在坊門外）",
    "lodging": "就近借宿一晚（關在坊門外，給主人家）",
    "privshop_stock": "私酒進貨（跟酒館東家買）",
    "privshop_wine": "坊裡私酒",
    "privshop_gamble": "坊裡小賭局",
    "privshop_fine": "私店被罰（交給巡到的）",
    # 藥
    "trader": "行商進貨（藥鋪沒付錢）",
    "end_shock": "藥材短缺結束補貨（沒人付錢）",
    "start_shock": "藥材短缺清空存貨",
    "during": "藥材短缺期間清空",
    "g_medicine_shortage": "開局藥材短缺",
}

# 影子物價：哪些店／攤、一開始照遊戲裡的實際價錢、哪幾類轉手算「做成一筆生意」
SELLERS = {
    "tavern": {"label": "酒館（一壺酒）", "base": "DRINK", "sales": {"r_drink", "do_drink", "pay_tab", "privshop_stock"}},
    "inn": {"label": "客棧（一晚）", "base": "INN", "sales": {"do_sleep", "pay_tab"}},
    "pharmacy": {"label": "藥鋪（一帖藥）", "base": "MED", "sales": {"r_medicine", "h_buy_med", "h_doctor_self",
                                                                "daily", "health_daily"}},
    "dojo": {"label": "武館（學一陣拳）", "base": 10, "sales": {"h_train"}},
    "boat": {"label": "船家（一趟船）", "base": 20, "sales": {"r_flee"}},
    "stall_chen": {"label": "雜貨攤（一頓吃食；遊戲裡還沒有實際買賣）", "base": "MEAL", "sales": set()},
    "stall_su": {"label": "繡攤（一件繡活；遊戲裡還沒有實際買賣）", "base": 10, "sales": set()},
}

# 遊戲裡客人會真的付錢給店主的店（店主同時又有每日收入＝重複計算）：店 → 算生意收入的轉手類別
PAID_SHOPS = {pid: spec["sales"] for pid, spec in SELLERS.items() if spec["sales"]}
PAID_SHOPS["den"] = {"r_gamble", "do_gamble"}
SHOP_LABELS = {"tavern": "酒館", "inn": "客棧", "pharmacy": "藥鋪", "dojo": "武館", "boat": "船家", "den": "賭坊"}

SHADOW_STEP = 0.05        # 一天最多動一小步：基本步幅是現價的 5%
LOW_CASH = 30             # 手頭低於這個數，想多掙一點
RICH_CASH = 300           # 手頭高於這個數，不急著漲
MOVE_BASE = 20            # 沒有任何理由時，一天也有這麼多機率試著動一下（往哪邊擲骰）


def base_price(spec) -> float:
    from . import player, sim

    b = spec["base"]
    return float({"DRINK": player.DRINK_PRICE, "INN": player.INN_PRICE, "MED": sim.MEDICINE_PRICE,
                  "MEAL": player.DAILY_COST}.get(b, b) if isinstance(b, str) else b)


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


class Flows:
    def __init__(self, w):
        self.rng = random.Random(f"flows-shadow:{w.seed}")     # 獨立亂數流：不碰 world.rng
        self.start_day = w.day
        self.days: dict[int, dict] = {}
        self.prices = {pid: base_price(s) for pid, s in SELLERS.items()}
        self.ema: dict[str, float] = {}
        self.purse0 = self._purse(w)
        self.money0 = self._town_money(w)

    # ---------------- 記帳 ----------------
    def _day(self, d: int) -> dict:
        if d not in self.days:
            self.days[d] = {"created": Counter(), "destroyed": Counter(), "moved": Counter(),
                            "sales": Counter(), "into": defaultdict(Counter),
                            "goods": Counter(), "shop_free": Counter(), "shop_paid": Counter()}
        return self.days[d]

    def money(self, w, a: str, b: str | None, amt: int, why: str | None):
        cat = why or sys._getframe(2).f_code.co_name
        rec = self._day(w.day)
        if b is None:
            if cat == "income":
                shop = self._paid_shop(w, a)
                cat = "income_shop" if shop else "income_craft"
                if shop:
                    rec["shop_free"][shop] += amt
            side = "player" if a == "player" else "npc"
            if amt > 0:
                rec["created"][(cat, side)] += amt
            else:
                rec["destroyed"][(cat, side)] += -amt
            return
        rec["moved"][cat] += amt
        rec["into"][b][cat] += amt
        for pid, sales in PAID_SHOPS.items():
            prop = w.properties.get(pid)
            if prop and prop["owner"] == b and cat in sales:
                rec["sales"][pid] += 1
                rec["shop_paid"][pid] += amt

    def arrived(self, w, nid: str, amt: int):
        """新面孔進鎮：身上的錢從鎮外帶進來（不是 add_money，另外記）。"""
        if amt:
            self._day(w.day)["created"][("drifter_arrival", "npc")] += amt

    def goods(self, w, item: str, delta: int):
        cat = sys._getframe(2).f_code.co_name
        self._day(w.day)["goods"][(item, cat)] += delta

    @staticmethod
    def _paid_shop(w, nid: str) -> str | None:
        """這個人是不是在自己那家「客人會付錢」的店裡做事（每日收入因此跟客人付的錢重複）。"""
        n = w.npcs.get(nid)
        if not n:
            return None
        return next((pid for pid in PAID_SHOPS if pid in w.properties and w.properties[pid]["owner"] == nid
                     and w.properties[pid]["place"] == n["work"]), None)

    @staticmethod
    def _town_money(w) -> int:
        return sum(n["money"] for n in w.npcs.values() if n["status"] in ("normal", "jailed")) + w.player.get("money", 0)

    @staticmethod
    def _purse(w) -> float:
        """客人手頭寬不寬：在鎮上自由走動的鎮民，手上錢數的中位數。"""
        vals = [n["money"] for n in w.npcs.values() if n["status"] == "normal" and not n.get("traveler")]
        return float(statistics.median(vals)) if vals else 1.0

    # ---------------- 每天清晨：結算昨天、喊影子價 ----------------
    def day_start(self, w):
        prev = w.day - 1
        rec = self._day(prev)
        rec["town_money"] = self._town_money(w)
        rec["medicine_stock"] = w.medicine_stock
        rec["shops"] = {}
        for pid in PAID_SHOPS:          # 店主撐不撐得下去：誰的店、手上多少錢、人還在不在
            prop = w.properties.get(pid)
            if not prop:
                continue
            o = w.npcs.get(prop["owner"])
            orig = prop.get("orig_owner", prop["owner"])
            rec["shops"][pid] = {"owner": prop["owner"], "orig": orig,
                                 "money": o["money"] if o else 0, "status": o["status"] if o else "none",
                                 "orig_money": w.npcs[orig]["money"] if orig in w.npcs else 0,
                                 "orig_status": w.npcs[orig]["status"] if orig in w.npcs else "none",
                                 "unpaid": sum(1 for n in w.npcs.values() if n.get("wage_from") == orig
                                               and n.get("unpaid_wage_days", 0) > 0)}
        purse = self._purse(w)
        rec["purse"] = purse
        rec["shadow"] = {}
        for pid, spec in SELLERS.items():
            prop = w.properties.get(pid)
            owner = prop["owner"] if prop else None
            n = w.npcs.get(owner) if owner else None
            if not n or n["status"] != "normal":
                rec["shadow"][pid] = None          # 店主不在：這天沒喊價
                continue
            rec["shadow"][pid] = self._step(w, pid, spec, n, rec, purse)

    def _step(self, w, pid, spec, n, rec, purse) -> float:
        p = self.prices[pid]
        base = base_price(spec)
        reasons = 0.0
        # 1. 客人手頭變寬（或變緊）：比起剛開始，客人的錢跟這個價錢的比例變了多少
        reasons += clamp(math.log(max(purse, 1.0) / max(self.purse0, 1.0)) - math.log(p / base), -1.0, 1.0)
        # 2. 昨天的生意跟平常比
        sold = rec["sales"][pid]
        avg = self.ema.get(pid)
        if spec["sales"] and avg is not None:
            reasons += clamp((sold - avg) / max(1.0, avg), -1.0, 1.0) * 0.6
        self.ema[pid] = sold if avg is None else avg * 0.8 + sold * 0.2
        # 3. 自己手頭
        if n["money"] < LOW_CASH:
            reasons += 0.5
        elif n["money"] > RICH_CASH:
            reasons -= 0.2
        # 4. 存貨（目前只有藥鋪有實際存貨）
        if pid == "pharmacy":
            if w.medicine_stock <= 1:
                reasons += 0.7
            elif w.medicine_stock >= 5:
                reasons -= 0.3
        greed = n["traits"].get("greed", 5)
        if not self.rng.random() * 100 < clamp(MOVE_BASE + abs(reasons) * 40, 3, 97):
            return round(p, 2)
        up_pct = clamp(50 + reasons * 35 + (greed - 5) * 4, 3, 97)
        if self.rng.random() * 100 < up_pct:
            step = SHADOW_STEP * (1 + max(0, greed - 5) / 10) * self.rng.uniform(0.5, 1.5)
            p *= 1 + step
        else:
            p *= 1 - SHADOW_STEP * self.rng.uniform(0.5, 1.5)
        self.prices[pid] = max(1.0, p)
        return round(self.prices[pid], 2)


def attach(w) -> Flows:
    w.flows = Flows(w)
    return w.flows


# ---------------- 多局量測 ----------------
BACKGROUND_CYCLE = ("scholar", "escort", "peddler", "herbalist", "heir", "drifter")


def run_one(seed: int, background: str, days: int, policy: str = "work") -> Flows:
    from . import econ, player as P
    from .world import new_world

    w = new_world(seed, background)
    fl = attach(w)
    start = w.day
    state: dict = {}
    steps = 0
    while w.day - start < days and steps < days * 120:
        steps += 1
        aid = econ.choose(w, policy, state)
        try:
            P.perform(w, aid)
        except P.ActionError:
            P.perform(w, "wait")
    fl.end_day = w.day
    return fl


def collect(seeds: int, days: int, first_seed: int = 1, policy: str = "work", progress=None,
            allow_holdout: bool = False) -> list[Flows]:
    from . import holdout

    holdout.refuse("flows", range(first_seed, first_seed + seeds), allow_holdout)
    out = []
    for i in range(seeds):
        s = first_seed + i
        fl = run_one(s, BACKGROUND_CYCLE[s % len(BACKGROUND_CYCLE)], days, policy)
        out.append(fl)
        if progress:
            progress(s)
    return out


def label(cat: str) -> str:
    return LABELS.get(cat, cat)


def _pct(vals, q):
    vals = sorted(vals)
    if not vals:
        return 0
    return vals[min(len(vals) - 1, int(q * (len(vals) - 1) + 0.5))]


def summarize(runs: list[Flows], days: int) -> dict:
    """把很多局的流水帳合起來：每天憑空多出／消失多少、來源分布、店主重複計算、影子物價走勢。"""
    created, destroyed, moved, goods = Counter(), Counter(), Counter(), Counter()
    per_day_created = defaultdict(list)     # 進鎮後第幾天 → 各局那天憑空多出的錢
    money_curve = defaultdict(list)
    purse_curve = defaultdict(list)
    shop_free, shop_paid = Counter(), Counter()
    shadow = defaultdict(lambda: defaultdict(list))   # pid → 第幾天 → 各局的（影子價／原價）
    vol = defaultdict(list)                  # pid → 各局每天變動幅度（絕對值％）
    flips = defaultdict(list)                # pid → 各局方向反轉次數
    n_days = 0
    shop_end = defaultdict(list)       # 店 → 各局第 N 天原店主手上的錢
    shop_broke = Counter()             # 店 → 原店主曾經一文不剩的局數
    shop_lost = Counter()              # 店 → 店被收走（換了東家）的局數
    shop_gone = Counter()              # 店 → 原店主逃走或死了的局數
    shop_unpaid = Counter()            # 店 → 原店主曾經欠夥計工錢的局數
    for fl in runs:
        seen = defaultdict(set)
        last_money = {}
        start = fl.start_day
        last = {}
        dirs = {}
        flipc = Counter()
        for d in sorted(fl.days):
            rec = fl.days[d]
            k = d - start + 1
            if k < 1 or k > days:
                continue
            n_days += 1
            created.update(rec["created"])
            destroyed.update(rec["destroyed"])
            moved.update(rec["moved"])
            goods.update(rec["goods"])
            per_day_created[k].append(sum(rec["created"].values()))
            if "town_money" in rec:
                money_curve[k].append(rec["town_money"] / max(1, fl.money0))
                purse_curve[k].append(rec["purse"] / max(1.0, fl.purse0))
            shop_free.update(rec["shop_free"])
            shop_paid.update(rec["shop_paid"])
            for pid, sh in (rec.get("shops") or {}).items():
                if sh["orig_money"] <= 0 and sh["orig_status"] in ("normal", "jailed"):
                    seen[pid].add("broke")
                if sh["owner"] != sh["orig"]:
                    seen[pid].add("lost")
                if sh["orig_status"] in ("fled", "dead"):
                    seen[pid].add("gone")
                if sh["unpaid"]:
                    seen[pid].add("unpaid")
                last_money[pid] = sh["orig_money"]
            for pid, price in (rec.get("shadow") or {}).items():
                if price is None:
                    continue
                base = base_price(SELLERS[pid])
                shadow[pid][k].append(price / base)
                if pid in last:
                    ch = (price - last[pid]) / last[pid]
                    vol[pid].append(abs(ch) * 100)
                    if ch:
                        dr = 1 if ch > 0 else -1
                        if pid in dirs and dirs[pid] != dr:
                            flipc[pid] += 1
                        dirs[pid] = dr
                last[pid] = price
        for pid in SELLERS:
            flips[pid].append(flipc[pid])
        for pid, m in last_money.items():
            shop_end[pid].append(m)
        for pid, tags in seen.items():
            shop_broke[pid] += "broke" in tags
            shop_lost[pid] += "lost" in tags
            shop_gone[pid] += "gone" in tags
            shop_unpaid[pid] += "unpaid" in tags
    games = max(1, len(runs))
    return {"games": len(runs), "days": days, "game_days": n_days,
            "created": created, "destroyed": destroyed, "moved": moved, "goods": goods,
            "per_day_created": per_day_created, "money_curve": money_curve, "purse_curve": purse_curve,
            "shop_free": shop_free, "shop_paid": shop_paid,
            "shadow": shadow, "vol": vol, "flips": flips, "per_game": games,
            "shop_end": shop_end, "shop_broke": shop_broke, "shop_lost": shop_lost, "shop_gone": shop_gone,
            "shop_unpaid": shop_unpaid}


def report_lines(s: dict) -> list[str]:
    gd = max(1, s["game_days"])
    L = [f"# 錢的流水帳與影子物價（{s['games']} 局 × {s['days']} 天）", ""]
    tc, td, tm = sum(s["created"].values()), sum(s["destroyed"].values()), sum(s["moved"].values())
    L += ["## 一、每天的錢從哪裡來", "",
          f"- 平均每局每天：憑空多出 **{tc / gd:.1f}** 文、憑空消失 {td / gd:.1f} 文、轉手（守恆）{tm / gd:.1f} 文。",
          f"- 憑空多出佔所有進到某人口袋的錢：{tc / max(1, tc + tm) * 100:.0f}%。", ""]
    mc = s["money_curve"]
    if mc:
        marks = [k for k in (1, 7, 15, 30, 45, 60, 90) if k in mc]
        L.append("- 鎮上總錢量（跟玩家進鎮那天比，各局中位數）：" +
                 "、".join(f"第{k}天 {statistics.median(mc[k]):.2f} 倍" for k in marks) + "。")
        pc = s["purse_curve"]
        L.append("- 一般鎮民手上錢數的中位數（同上比法）：" +
                 "、".join(f"第{k}天 {statistics.median(pc[k]):.2f} 倍" for k in marks if k in pc) + "。")
        L.append("")
    L += ["### 憑空多出（依來源）", "", "| 來源 | 誰拿到 | 每局每天 | 佔比 |", "|---|---|---|---|"]
    for (cat, side), v in s["created"].most_common():
        L.append(f"| {label(cat)} | {'玩家' if side == 'player' else '鎮民'} | {v / gd:.1f} | {v / max(1, tc) * 100:.1f}% |")
    L += ["", "### 憑空消失（依去處）", "", "| 去處 | 誰少了 | 每局每天 |", "|---|---|---|"]
    for (cat, side), v in s["destroyed"].most_common():
        L.append(f"| {label(cat)} | {'玩家' if side == 'player' else '鎮民'} | {v / gd:.1f} |")
    L += ["", "### 轉手（守恆，前 20 類）", "", "| 類別 | 每局每天 |", "|---|---|"]
    for cat, v in s["moved"].most_common(20):
        L.append(f"| {label(cat)} | {v / gd:.1f} |")
    L += ["", "### 店主的收入重複計算", "",
          "這幾家店的客人會真的付錢給店主，店主每天另外又有一份固定收入：那一份等於把生意重算一次。", "",
          "| 店 | 每天平白多出的收入 | 客人實際付的錢 |", "|---|---|---|"]
    for pid in PAID_SHOPS:
        L.append(f"| {SHOP_LABELS[pid]} | {s['shop_free'][pid] / gd:.1f} | {s['shop_paid'][pid] / gd:.1f} |")
    L.append(f"| 合計 | {sum(s['shop_free'].values()) / gd:.1f} | {sum(s['shop_paid'].values()) / gd:.1f} |")
    L.append("")
    L += ["### 店主撐不撐得下去（原本的店主）", "",
          f"| 店 | 最後一天手上的錢（P10／中位數／P90） | 曾經一文不剩 | 欠過夥計工錢 | 店被收走 | 逃走或死了 |",
          "|---|---|---|---|---|---|"]
    g = s["games"]
    for pid in PAID_SHOPS:
        v = s["shop_end"].get(pid) or []
        mid = f"{_pct(v, .1)}／**{statistics.median(v)}**／{_pct(v, .9)}" if v else "—"
        L.append(f"| {SHOP_LABELS[pid]} | {mid} | {s['shop_broke'][pid]}/{g} | {s['shop_unpaid'][pid]}/{g} | "
                 f"{s['shop_lost'][pid]}/{g} | {s['shop_gone'][pid]}/{g} |")
    L.append("")
    L += ["### 藥（藥鋪存貨的增減，依來源，全部局合計）", "", "| 來源 | 帖數 |", "|---|---|"]
    for (item, cat), v in sorted(s["goods"].items(), key=lambda x: -abs(x[1])):
        L.append(f"| {label(cat)} | {v:+d} |")
    L += ["", "## 二、影子物價（只記錄，實際價錢沒有動）", "",
          "每個店主每天照客人手頭寬緊、昨天的生意、自己手頭、存貨，擲骰決定要不要往上或往下喊一小步（約 5%，貪心的人漲得比較大步）。"
          "下表是影子價對原價的倍數（各局的 P10／中位數／P90）。", "",
          "| 店／攤 | 第7天 | 第15天 | 第30天 | 第45天 | 第60天 | 每天平均變動 | 每局方向反轉 |", "|---|---|---|---|---|---|---|---|"]
    for pid, spec in SELLERS.items():
        cells = []
        for k in (7, 15, 30, 45, 60):
            v = s["shadow"][pid].get(k)
            cells.append(f"{_pct(v, .1):.2f}／**{statistics.median(v):.2f}**／{_pct(v, .9):.2f}" if v else "—")
        vol = s["vol"][pid]
        fl = s["flips"][pid]
        L.append(f"| {spec['label']} | " + " | ".join(cells) +
                 f" | {statistics.mean(vol):.1f}% | {statistics.mean(fl):.1f} |" if vol else
                 f"| {spec['label']} | " + " | ".join(cells) + " | — | — |")
    return L
