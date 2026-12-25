"""世界狀態：唯一的 authoritative state。

設計原則（吸收自 docs/reviews/ 的歷次審查）：
- 所有會改變遊戲因果的東西都在這裡，全部是 JSON 原生型別（dict/list/int/str/bool），可以整包存檔、整包比對。
- 所有隨機都走 world.rng（以 seed 建立），存檔時連 rng 狀態一起存，所以同樣 seed + 同樣玩家動作 = 同樣的世界。
- 「事實」(facts) 由 Python 產生，是世界記憶的唯一來源。LLM 寫的文字永遠不會變成事實。
- 知識是結構化的：誰知道哪條事實、從誰那裡聽來的。傳聞是另一條 truth=False 的事實，指向原始事實。
- 世界真實只有一份（facts 的 truth=True、things、每個人的真實狀態）；每個角色的理解是自己的：
  knows 的每一筆可以帶一個 view（這個人看到／聽到的版本：可能不知道是誰做的、用自己的話說那是什麼、被誇大過），
  對東西的理解在 entity["mind"]["things"]（見 mind.py）。角色做決定只讀自己的版本。
"""

from __future__ import annotations

import copy
import json
import random

from .content.npcs import FAMILY, NPCS, RELATIONS, TENANTS

TICKS_PER_PERIOD = 6           # 一個時辰 = 6 格（一格約一刻多）。玩家的動作依實際長短花 1～6 格；NPC 仍是每個時辰動一次
PERIODS_PER_DAY = 6
TICKS_PER_DAY = TICKS_PER_PERIOD * PERIODS_PER_DAY
# 每個動作花幾格時間（一個時辰 TICKS_PER_PERIOD 格）。按鈕上會標出來，玩家才能規劃一天。
COST = {"move": 2, "look": 1, "wait": 3, "talk": 1, "work": 6, "train": 6, "gamble": 2, "drink": 3, "notices": 1, "steal": 1,
        "act": 1, "act_long": 3, "eat": 2}
# 存檔版本與舊存檔換算（包括一個時辰從 2 格改成 6 格）都在 rpg/savefile.py。

OPINION_MIN, OPINION_MAX = -100, 100
HEALTH_MAX = 100
ROLL_LOG_KEEP = 300           # 隱藏的擲骰日誌只留最近這麼多筆


def clamp(v, lo, hi):
    return lo if v < lo else hi if v > hi else v


# 機率的性質與大概的範圍（%）。數字是紀律，不是每件事都要頂到邊：每件事在範圍裡各自定。
# 一件事真的要範圍外的數字（例如欠帳不還的人借得到錢的機會可以低於 5），在擲骰那一行給 lo／hi，並寫為什麼。
GONE_STATUSES = ("dead", "fled", "away")   # 不在鎮上：死了、跑了、出遠門（行商）

ROLL_KINDS = {
    "choice": (5, 95),     # 人的日常選擇：出門、買賣、閒聊、肯不肯借、還不還
    "risk": (1, 60),       # 違規或冒險的選擇：偷、說謊、栽贓、開私店、收賄；看身分和處境，有正當身分、會失去很多的人偏低
    "react": (5, 99),      # 人的反應（說話以外）：仍不到 100，上限照反應的性質在那一行給 hi（有的 99、有的 90）
    "skill": (10, 90),     # 技藝和運氣的結果：得不得手、找不找得到、注不注意到
    "wear": (0.1, 99),     # 磨損、衰敗與身體：東西會壞、藥草會枯、舊疾發作、熬夜吃不消；可以低於 10
    "rare": (0, 10),       # 罕見的大事：每次的機率由 rare_pct 從一局 30 天的頻率倒算，所以每次都很小
    "odds": (0, 100),      # 定好的比例：賭局的賠率、Cody 定的數字（熬夜失手 33%、再砍 10%…），原樣不夾
}
HUMAN_KINDS = ("choice", "risk", "react")   # 人的心思：永遠不到 100（也不到 0）

PERIOD_DAYS = 30           # 罕見的事用「一局 30 天」當一段時間（2026-12-20 Cody 決定）


def roll_pct(pct: float, kind: str, lo: float | None = None, hi: float | None = None) -> float:
    k_lo, k_hi = ROLL_KINDS[kind]
    lo = k_lo if lo is None else lo
    hi = k_hi if hi is None else hi
    if kind in HUMAN_KINDS and not (0 < lo <= hi < 100):
        raise ValueError("人的選擇與反應不會是 0 或 100")
    return clamp(pct, lo, hi)


def rare_pct(p30: float, n30: float) -> float:
    """罕見的事：想要「一局 30 天裡大約 p30% 的局會發生（至少一次）」，這段時間裡大約擲 n30 次——
    每次的機率 ＝ 1 −（1 − p30）^(1 / n30)。擲得越頻繁，每次就自動越小。"""
    if p30 <= 0 or n30 <= 0:
        return 0.0
    return 100 * (1 - (1 - min(p30, 99.9) / 100) ** (1 / n30))


class World:
    """世界狀態容器。屬性皆可 JSON 序列化（rng 例外，存檔時轉成 state list）。"""

    def __init__(self, seed: int):
        self.seed = seed
        self.rng = random.Random(seed)
        self.world_id = f"{self.rng.getrandbits(64):016x}"
        self.clock = 0
        self.npcs: dict[str, dict] = {}
        self.player: dict = {}
        self.facts: dict[str, dict] = {}
        self.fact_seq = 0
        self.loans: dict[str, dict] = {}
        self.loan_seq = 0
        self.cases: dict[str, dict] = {}
        self.case_seq = 0
        self.properties: dict[str, dict] = {}
        self.event_log: list[str] = []      # 真實事件的 fact id，依發生順序（開發者用）
        self.feed: list[dict] = []          # 這一回合玩家看得到的片段（beats）
        self.pending: dict | None = None    # 玩家在場、需要玩家決定是否介入的情況
        self.weather = "晴"
        self.prosperity = 50
        self.medicine_stock = 3
        self.trader_next_day = 4
        self.genes: list[dict] = []         # 這個世界抽到的基因（開發者用，絕不送到前端）
        self.mischief_log: list[dict] = []  # 調皮事件的隱藏日誌
        self.stats: dict[str, int] = {}
        self.drifter_seq = 0
        self.flags: dict[str, bool] = {}
        self.day_offset = 0                 # 玩家抵達前，世界先自己跑了幾天
        self.things: dict[str, dict] = {}   # 世界裡實際存在的東西（體內的、隨身的、地上的），上帝視角
        self.thing_seq = 0
        # 鎮的地圖（rpg/townmap.py）：新開的局在 new_world 長一張；版本 0＝沒有地圖、照舊長街掛全部（舊存檔）
        self.map: dict = {"version": 0}
        # 措辭的記性（誰最近說過哪句、文字亂數的計數、聽過哪些鎮上瑣事、誰已經跟玩家提過哪件事）：只影響「怎麼說」，不是世界狀態。
        # 不在 to_dict()／state_hash() 裡——換一套措辭，世界雜湊照樣一樣；存檔時另外存在同一個檔案的 "text" 欄位。
        self.text: dict = empty_text_memory()
        # 錢與藥的流水帳（rpg/flows.py）：只在量測工具裡掛上，只記錄、不改任何東西；不在 to_dict()／state_hash()／存檔裡。
        self.flows = None

    def display_day(self, d: int) -> int:
        return d - self.day_offset

    # ---------------- 藥鋪存貨（掛了流水帳時，每一次增減都記下來源） ----------------
    @property
    def medicine_stock(self) -> int:
        return self._medicine_stock

    @medicine_stock.setter
    def medicine_stock(self, v: int):
        fl = getattr(self, "flows", None)
        if fl is not None and hasattr(self, "_medicine_stock") and v != self._medicine_stock:
            fl.goods(self, "medicine", v - self._medicine_stock)
        self._medicine_stock = v

    # ---------------- 時間 ----------------
    @property
    def day(self) -> int:
        return self.clock // TICKS_PER_DAY + 1

    @property
    def period(self) -> int:
        return (self.clock % TICKS_PER_DAY) // TICKS_PER_PERIOD

    # ---------------- 骰子（白盒） ----------------
    # 2026-12-20 Cody 決定：拿掉「一律夾在 3～97%」，每件事各自定機率，只保留「人不會百分之百」；
    # 照事情的性質分類，每類有自己大概的範圍（ROLL_KINDS）。每一次擲骰都要說它是哪一類。
    # 世界規矩（入夜關坊門、錢貨要有來源、沒有痕跡就追不到）不擲骰。罕見的大事用 rare_pct 從「一局 30 天裡幾成的局會發生」倒算。
    def roll(self, pct: float, kind: str, lo: float | None = None, hi: float | None = None) -> bool:
        """判定：成功率 pct（%），夾在這一類的範圍裡（lo、hi 可以照這件事的性質另給，見 ROLL_KINDS）。"""
        return self.rng.random() * 100 < roll_pct(pct, kind, lo, hi)

    def roll_logged(self, tag: str, pct: float, kind: str, lo: float | None = None, hi: float | None = None, **ctx) -> bool:
        """跟 roll 一樣擲一次骰（消耗同樣的亂數），另外把這一次記進隱藏的 `flags["_roll_log"]`：
        用在「專門落到玩家頭上」的事，事後查得到當時的機率與結果。"""
        p = roll_pct(pct, kind, lo, hi)
        hit = self.rng.random() * 100 < p
        lg = self.flags.setdefault("_roll_log", [])
        lg.append({"day": self.day, "period": self.period, "tag": tag, "pct": round(p, 1), "hit": hit, **ctx})
        del lg[:-ROLL_LOG_KEEP]
        return hit

    def no_roll_logged(self, tag: str, **ctx) -> bool:
        """世界規矩判定「不可能」：不擲骰、不耗亂數，但照樣在隱藏的擲骰日誌記一筆（機率 0、沒中），
        跟擲過骰的那幾次放在一起查得到。"""
        lg = self.flags.setdefault("_roll_log", [])
        lg.append({"day": self.day, "period": self.period, "tag": tag, "pct": 0, "hit": False, "rule": True, **ctx})
        del lg[:-ROLL_LOG_KEEP]
        return False

    def pick_weighted(self, items: list[tuple[object, float]]):
        items = [(x, w) for x, w in items if w > 0]
        if not items:
            return None
        total = sum(w for _, w in items)
        r = self.rng.random() * total
        for x, w in items:
            r -= w
            if r <= 0:
                return x
        return items[-1][0]

    def bump(self, key: str, n: int = 1):
        self.stats[key] = self.stats.get(key, 0) + n

    # ---------------- 實體 ----------------
    def ent(self, ref: str) -> dict:
        return self.player if ref == "player" else self.npcs[ref]

    def name(self, ref: str) -> str:
        if ref == "player":
            return "你"
        n = self.npcs.get(ref)
        if not n:
            return ref
        from . import tags

        return tags.named(self, ref, n["call"], "name")     # 句子標籤：記下點了誰（只在記憶體裡）

    def active(self, npc_id: str) -> bool:
        n = self.npcs.get(npc_id)
        return bool(n) and n["status"] in ("normal", "jailed")

    def in_town(self, npc_id: str) -> bool:
        """人還在鎮上（活著、沒跑、沒出遠門；被關著也算在鎮上）。挑「誰的錢、誰的生意、誰知道」時用：
        離開的人帶著自己的錢走了，鎮上的人碰不到他。"""
        n = self.npcs.get(npc_id)
        return bool(n) and n["status"] not in GONE_STATUSES

    def free(self, npc_id: str) -> bool:
        """在鎮上、可以自由行動（沒被關、沒死、沒走）。"""
        n = self.npcs.get(npc_id)
        return bool(n) and n["status"] == "normal"

    def present_npcs(self, loc: str) -> list[str]:
        if loc is None:                    # 走在路上的人不在任何地點，彼此也不算碰在一起
            return []
        return [i for i, n in self.npcs.items() if n["status"] == "normal" and n["location"] == loc]

    # ---------------- 金錢（永不為負） ----------------
    def money(self, ref: str) -> int:
        return self.ent(ref)["money"]

    def add_money(self, ref: str, amount: int, why: str | None = None) -> int:
        """不經過任何人的手，直接讓某人的錢變多或變少（正值＝憑空多出來，負值＝憑空消失）。
        why：流水帳的分類（只用來記帳，不影響結果）；沒給就記呼叫的函式名。"""
        e = self.ent(ref)
        before = e["money"]
        e["money"] = max(0, before + int(amount))
        got = e["money"] - before
        if self.flows is not None and got:
            self.flows.money(self, ref, None, got, why)
        return got

    def transfer(self, src: str, dst: str, amount: int, why: str | None = None) -> int:
        amount = max(0, min(int(amount), self.money(src)))
        self.ent(src)["money"] -= amount
        self.ent(dst)["money"] += amount
        if self.flows is not None and amount:
            self.flows.money(self, src, dst, amount, why)
        return amount

    # ---------------- 健康 ----------------
    def hurt(self, ref: str, amount: int) -> int:
        e = self.ent(ref)
        e["health"] = clamp(e["health"] - int(amount), 0, HEALTH_MAX)
        return e["health"]

    def heal(self, ref: str, amount: int) -> int:
        e = self.ent(ref)
        e["health"] = clamp(e["health"] + int(amount), 0, HEALTH_MAX)
        return e["health"]

    # ---------------- 人際 ----------------
    def opinion(self, who: str, of: str) -> int:
        if who == "player":
            return 0
        return self.npcs[who]["opinions"].get(of, 0)

    def adjust_opinion(self, who: str, of: str, delta: int):
        if who == "player" or who == of or who not in self.npcs:
            return
        ops = self.npcs[who]["opinions"]
        ops[of] = int(clamp(ops.get(of, 0) + int(delta), OPINION_MIN, OPINION_MAX))

    def stress(self, npc_id: str, delta: int):
        n = self.npcs.get(npc_id)
        if n:
            n["stress"] = int(clamp(n["stress"] + int(delta), 0, 100))

    def family_of(self, npc_id: str) -> list[str]:
        return list(self.npcs[npc_id].get("family", [])) if npc_id in self.npcs else []

    # ---------------- 事實與知識 ----------------
    def add_fact(
        self,
        ftype: str,
        roles: dict[str, str],
        place: str | None = None,
        data: dict | None = None,
        secrecy: str = "public",
        importance: int = 2,
        causes: list[str] | tuple = (),
        truth: bool = True,
        rumor_of: str | None = None,
        witnesses: list[str] | tuple = (),
        known_by: list[str] | tuple = (),
        log: bool = True,
    ) -> str:
        self.fact_seq += 1
        fid = f"f{self.fact_seq}"
        self.facts[fid] = {
            "id": fid,
            "type": ftype,
            "day": self.day,
            "period": self.period,
            "roles": dict(roles),
            "place": place,
            "data": dict(data or {}),
            "secrecy": secrecy,
            "importance": importance,
            "causes": [c for c in causes if c and c in self.facts],
            "truth": truth,
            "rumor_of": rumor_of,
        }
        if truth and log:
            self.event_log.append(fid)
            self.bump(f"event:{ftype}")
        if truth and self.map.get("version", 0) >= 1:
            from . import trails      # 痕跡層：出事的地方記警戒、偷到玩家身上的開線索（不碰亂數）

            trails.on_fact(self, self.facts[fid])
        for w in witnesses:
            self.learn(w, fid, "witness")
        for k in known_by:
            self.learn(k, fid, "self")
        return fid

    def knows(self, who: str, fid: str) -> bool:
        return fid in self.ent(who)["knows"]

    def learn(self, who: str, fid: str, src: str, view: dict | None = None) -> bool:
        """讓 who 知道 fid。回傳是否是新知道的。知道後會觸發白盒反應（見 reactions.on_learn）。
        view：who 所知道的版本（誰做的、怎麼做的、做了什麼——用 who 自己的理解）。沒有 view 代表知道事實記載的全貌。"""
        if who != "player" and who not in self.npcs:
            return False
        e = self.ent(who)
        if fid in e["knows"]:
            return False
        if view is None and (src == "player" or src in self.npcs) and "view" in self.ent(src)["knows"].get(fid, {}):
            from . import views   # 從某人那裡聽來的：聽到的是那個人的版本（經過轉述），不是事實的全貌

            view = views.retell(self, src, who, fid)
        e["knows"][fid] = {"day": self.day, "src": src, **({"view": dict(view)} if view is not None else {})}
        from . import reactions  # 延遲匯入，避免循環

        reactions.on_learn(self, who, fid, src)
        return True

    def facts_known(self, who: str) -> list[dict]:
        return [self.facts[f] for f in self.ent(who)["knows"] if f in self.facts]

    def culprit_of(self, fact: dict) -> str | None:
        r = fact["roles"]
        for key in ("thief", "attacker", "culprit", "accused"):
            if key in r:
                return r[key]
        return None

    def root_fact(self, fid: str) -> dict:
        f = self.facts[fid]
        seen = set()
        while f.get("rumor_of") and f["rumor_of"] in self.facts and f["id"] not in seen:
            seen.add(f["id"])
            f = self.facts[f["rumor_of"]]
        return f

    # ---------------- 借貸 ----------------
    def add_loan(self, lender: str, borrower: str, amount: int, days: int, interest_pct: int,
                 guarantor: str | None = None, secured: str | None = None, cause: str | None = None,
                 fact_id: str | None = None) -> str:
        self.loan_seq += 1
        lid = f"L{self.loan_seq}"
        self.loans[lid] = {
            "id": lid,
            "lender": lender,
            "borrower": borrower,
            "principal": int(amount),
            "due_amount": int(round(amount * (100 + interest_pct) / 100)),
            "due_day": self.day + days,
            "status": "open",       # open / repaid / defaulted / forgiven / transferred
            "stage": 0,             # 逾期催收階段（錢三爺的帳）
            "guarantor": guarantor,
            "secured": secured,     # 用哪個產業抵押
            "fact": fact_id,
            "cause": cause,
            "opened_day": self.day,
        }
        return lid

    def open_loans(self, borrower: str | None = None, lender: str | None = None) -> list[dict]:
        out = []
        for ln in self.loans.values():
            if ln["status"] != "open":
                continue
            if borrower and ln["borrower"] != borrower:
                continue
            if lender and ln["lender"] != lender:
                continue
            out.append(ln)
        return out

    # ---------------- 序列化 ----------------
    _FIELDS = [
        "seed", "world_id", "clock", "npcs", "player", "facts", "fact_seq", "loans", "loan_seq",
        "cases", "case_seq", "properties", "event_log", "feed", "pending", "weather", "prosperity",
        "medicine_stock", "trader_next_day", "genes", "mischief_log", "stats", "drifter_seq", "flags", "day_offset",
        "things", "thing_seq", "map",
    ]

    def to_dict(self) -> dict:
        d = {k: copy.deepcopy(getattr(self, k)) for k in self._FIELDS}
        # 片段的標籤（sim.beat 的 tag）只是輸出層、只給 playcheck 讀：不進存檔，存檔的形狀跟加標籤之前一樣
        d["feed"] = [{k: v for k, v in b.items() if k != "tag"} for b in d["feed"]]
        if d["map"].get("version", 0) == 0:
            del d["map"]                   # 沒有地圖（舊鎮）：存檔與雜湊跟加地圖之前一模一樣
        st = self.rng.getstate()
        d["rng_state"] = [st[0], list(st[1]), st[2]]
        return d

    @classmethod
    def from_dict(cls, d: dict, text: dict | None = None) -> "World":
        """text：措辭的記性（存檔的 "text" 欄位）。舊的 world dict 把它放在 player 裡，這裡一併搬出來。"""
        w = cls.__new__(cls)
        w.flows = None
        defaults = {"things": {}, "thing_seq": 0, "map": {"version": 0}}     # 舊存檔沒有這些欄位
        for k in cls._FIELDS:
            setattr(w, k, copy.deepcopy(d[k]) if k in d else copy.deepcopy(defaults[k]))
        w.rng = random.Random()
        st = d["rng_state"]
        w.rng.setstate((st[0], tuple(st[1]), st[2]))
        old = split_text_memory(w.player)
        w.text = copy.deepcopy(text) if text is not None else old
        for k, v in empty_text_memory().items():
            w.text.setdefault(k, v)
        return w

    def text_to_dict(self) -> dict:
        return copy.deepcopy(self.text)

    def clone(self) -> "World":
        """連措辭的記性一起複製（to_dict／from_dict 只複製世界）。"""
        return World.from_dict(self.to_dict(), text=self.text_to_dict())

    def state_hash(self) -> str:
        import hashlib

        d = self.to_dict()
        d.pop("feed", None)
        return hashlib.sha256(json.dumps(d, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


# ---------------- 措辭的記性 ----------------
TEXT_MEMORY_KEYS = ("said", "said_n", "said_day", "small_news", "remarked")


def empty_text_memory() -> dict:
    return {"said": {}, "said_n": 0, "said_day": {}, "small_news": [], "remarked": {}}


def split_text_memory(player: dict) -> dict:
    """把舊格式放在 player 裡的措辭記性拿出來（會從 player 移除）。"""
    out = empty_text_memory()
    for k in TEXT_MEMORY_KEYS:
        if k in player:
            out[k] = player.pop(k)
    return out


# ---------------- 建立世界 ----------------
def make_npc(world: World, npc_id: str, spec: dict) -> dict:
    lo, hi = spec.get("money", (10, 20))
    return {
        "id": npc_id,
        "name": spec["name"],
        "call": spec["call"],
        "aliases": list(spec.get("aliases", [spec["call"]])),
        "role": spec["role"],
        "home": spec["home"],
        "work": spec["work"],
        "schedule": list(spec["schedule"]),
        "traits": dict(spec["traits"]),
        "money": world.rng.randint(lo, hi),
        "income": spec.get("income", 0),
        "wage_from": spec.get("wage_from"),
        "wage": spec.get("wage", 0),
        "rent": spec.get("rent", 0),
        "health": HEALTH_MAX,
        "stress": world.rng.randint(5, 25),
        "status": "normal",       # normal / jailed / fled / dead / away
        "location": spec["schedule"][0],
        "opinions": {},
        "knows": {},
        "family": [],
        "bedridden": bool(spec.get("bedridden", False)),
        "condition": "ill" if spec.get("bedridden") else "healthy",   # healthy / ill / injured
        "medicine_days": 0,
        "jail_until": 0,
        "drunk_until": -1,
        "employed": True,
        "traveler": bool(spec.get("traveler", False)),
        "met_player": False,
        "talks_today": 0,
        "last_talk_day": 0,
        "appearance": spec.get("appearance", ""),
        "persona": spec.get("persona", ""),
        "voice_key": npc_id if npc_id in NPCS else "generic",
        "grief_until": 0,
        "unpaid_rent": 0,
        "blame": {},
        "plans": [],
    }


ESTATE = "estate"   # 地主名下的田產（產業 id）


def new_world(seed: int | None = None, background: str | None = None, skills=(), talent: str = "",
              talent_llm=None, map_version: int = 1) -> World:
    """map_version=0：不長地圖，照舊是長街掛全部的鎮（跟舊存檔一樣；測試拿來確認沒有地圖時世界一模一樣）。"""
    from . import genes, holdout, player as player_mod

    if seed is None:
        seed = holdout.random_seed()
    holdout.guard_world(seed)
    w = World(seed)
    from . import townmap

    if map_version:
        w.map = townmap.new_map(seed)      # 地圖用自己的亂數（map:{seed}），不碰 world.rng
    for nid, spec in NPCS.items():
        w.npcs[nid] = make_npc(w, nid, spec)
    for a, b, v in RELATIONS:
        w.npcs[a]["opinions"][b] = v
    for a, b in FAMILY:
        w.npcs[a]["family"].append(b)
        w.npcs[b]["family"].append(a)
    w.npcs["linshen"]["health"] = w.rng.randint(48, 62)
    w.npcs["linshen"]["decay"] = w.rng.choice([3, 4, 4, 5])
    w.npcs["hu"]["status"] = "away"
    w.npcs["hu"]["location"] = None
    w.properties = {
        "tavern": {"name": "老王酒館", "owner": "wang", "place": "tavern"},
        "inn": {"name": "孫記客棧", "owner": "sun", "place": "inn"},
        "den": {"name": "後巷賭坊", "owner": "qian", "place": "den"},
        "stall_chen": {"name": "陳伯的雜貨攤", "owner": "chenbo", "place": "market"},
        "stall_su": {"name": "蘇娘子的繡攤", "owner": "su", "place": "market"},
        "pharmacy": {"name": "濟世堂", "owner": "bai", "place": "pharmacy"},
        "dojo": {"name": "鐵家武館", "owner": "tie", "place": "dojo"},
        "boat": {"name": "老何的船", "owner": "laohe", "place": "dock"},
        # 地主收租的田產與鋪面（他名下的產業）。私店「被抓到要賠上什麼」照名下產業判斷，這一筆沒登記，
        # 鎮上最有錢的人就被當成「有正經活計」（2026-12-20 Cody 決定登記成名下產業）。
        ESTATE: {"name": "馮家田產", "owner": "feng", "place": "mansion"},
    }
    from . import herbs

    w.npcs["chenbo"]["goods"] = {herbs.TOOL: herbs.TOOL_STOCK}   # 雜貨攤開局帶著的幾副藥鋤、藥簍
    w.npcs["laohe"]["goods"] = {herbs.IRON: herbs.BOAT_IRON}     # 船上換下來的幾塊舊鐵（自己綁藥鋤用）
    for tenant, landlord in TENANTS.items():
        w.npcs[tenant]["landlord"] = landlord
    from . import mind
    from .content.nature import CHRONIC_POOL, NPC_DOMAINS, NPC_THINGS

    for nid, n in w.npcs.items():
        domains, senses = NPC_DOMAINS.get(nid, ([], {}))
        mind.init_mind(n, domains, senses)
        for kind in NPC_THINGS.get(nid, []):
            mind.add_thing(w, kind, host=nid)
    for kind, pool in CHRONIC_POOL:
        if w.rng.random() < 0.6:
            mind.add_thing(w, kind, host=w.rng.choice(pool))
    for nid, n in w.npcs.items():          # 每個人用自己的感官感覺自己的身體（不一定感覺得到）
        for t in mind.things_of(w, nid, held=False):
            noticed = mind.noticeable(w, n, t, contact=True)
            if noticed:
                mind.believe_thing(w, nid, t["id"], noticed, "self")
    w.trader_next_day = w.rng.randint(3, 5)
    w.player = player_mod.new_player(w, background)
    from . import talents

    talents.setup_character(w, "player", w.player["background"], skills, talent, llm=talent_llm)
    genes.apply_genes(w)
    from . import sim

    sim.place_npcs(w)
    warm_up(w, WARMUP_DAYS)
    return w


WARMUP_DAYS = 7


def warm_up(w: World, days: int):
    """玩家抵達前，讓鎮子先自己過幾天日子：恩怨、債務、八卦都已經在發酵。"""
    from . import player as player_mod, sim

    p = w.player
    p["arrived"] = False
    real_loc = p["location"]
    p["location"] = None
    for _ in range(days):
        sim.advance_to_next_dawn(w)
        w.pending = None
    p["location"] = real_loc
    p["arrived"] = True
    p["knows"] = {}
    p["money"] = player_mod.BACKGROUNDS[p["background"]]["money"]
    p["health"] = 100
    w.day_offset = w.day - 1
    w.feed = []
    sim.place_npcs(w)
