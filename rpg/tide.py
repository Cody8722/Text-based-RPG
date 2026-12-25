"""潮汐：調事件節奏的管理者（第一支：接口、日誌、手寫排程；遊戲裡永遠關著）。

Cody 定（2026-12-15、2026-12-24／25）：固定的規則就算有機率也會死板，所以加一個小型的管理者，
讀鎮上的狀態，微調「這一類事今天起不起頭」的機率；成不成仍由骰子決定。三種口味（平靜、經典、隨機）
將來各是一份訓練好的小網路，開局選一種。設計稿：Claude Doc「調事件節奏的管理者「潮汐」設計稿」。
它不是 `narrator.py` 的說書人：說書人在世界算完之後講故事、什麼都不能改；潮汐在世界擲骰之前只動門檻、什麼字都不寫。

正常遊戲裡**沒有任何地方會打開它**；只有量測工具，以及給試玩用的開發者指令（`attach_flavor`：
CLI `play --tide 口味`、除錯模式的 POST /api/debug/tide）掛得上，玩家選不到、畫面不顯示：
- 每天清晨（`sim.day_start` 開頭）`day_hook` 讀一次鎮況，交給「推手」算出今天每一類的倍率。
- 兩類（FAMILIES）：conflict＝偷、打架（`behaviors.risk_pct`）與吵架（`street.w_quarrel` 的權重）；
  mishap＝當街倒下（`street.maybe_collapse`）。倍率乘上去之後，擲骰時照 `world.ROLL_KINDS` 夾回該類範圍。
- 倍率在 ×0.5～×2（1/8 一格，4～16 格；Cody 2026-12-25 選第 2 題 A）。
- 推手這一支只有手寫的排程（`SCHEDULES`），只給量測工具 `rpg/tidestats.py` 用 `attach` 掛上；網路是下一支。

邊界：
- 不讀玩家：鎮況只數鎮民自己的事，任何一個角色是玩家的事實都不算；不看玩家的錢、位置、做過什麼。
  （`tests/test_tide.py` 守住：改玩家的欄位，倍率一樣。）
- 不擲骰、不碰 `world.rng`：世界擲骰的次數與順序跟沒有潮汐時一模一樣，只是門檻變了。
  推「出門做事的頻率」時，替自己或家人張羅的事（`behaviors.NEED_ERRANDS`）維持原本的份量，只推其他的事
  （`behaviors._maybe_act_paced`：出門的門檻與挑事的份量一起換，擲骰的次數照舊）。
  需要「亂」的排程用 `noise`：由種子與日子算出的整數（第 4 題 A），同種子一定一樣。
- 關著（沒有 `flags["_tide"]`）時倍率恆為 1.0，什麼都不寫：存檔、state_hash、GOLDEN 跟沒有這個檔案時一模一樣。
- 掛上時狀態與日誌都在 `flags["_tide"]`（進存檔、進 state_hash：同種子同輸入同時間點一定一樣）。
- 不分地點、不分人：全鎮同一個倍率，推不到玩家身邊。
- 隨離起始鎮的距離變淡（第 5 題 A）：先留公式，`REACH` 只有「0 站＝100%」，鎮上全部 100%。
"""

from __future__ import annotations

import hashlib

FAMILIES = ("conflict", "mishap", "chain", "daily", "bustle", "shock")
DEFAULT_FAM = ("conflict", "mishap")      # 排程沒說推哪幾類時，推第一支的兩類
CONFLICT_TYPES = ("theft", "caught_stealing", "quarrel", "fight")
MISHAP_TYPES = ("collapse",)
# 第二支（Cody 2026-12-25 選 D、A、B，只在量測裡試）多了四類，一樣只有 tidestats 會掛上：
# chain＝事引出事（D）：有世界裡真原因的「下一件」——對記恨的人動手、為舊帳或逾期的債吵起來、吵到動手、去報官；
#   原因（記恨 blame、逾期的債、待報的案）都是之前的事留下來的，潮汐只動「接不接著發生」的門檻，照樣擲骰。
# daily＝日常的事（A）：會留下一件事的日常行為（賭、喝、借錢、幫人、送藥、報官、行賄、瞎猜）挑中的份量。
# bustle＝出門做事的頻率（B）：每個時辰「做點什麼」那一擲（behaviors.ACT_CHANCE）。
# shock＝鎮外衝擊（B）：衝擊到期之後每天來不來那一擲（market.SHOCK_DUE_PCT）。
DAILY_PUSH = ("gamble", "drink", "borrow", "help", "medicine", "report", "bribe", "speculate")
STEP = 8                     # 倍率以 1/8 為一格
LO, HI = 4, 16               # ×0.5～×2
LOG_KEEP = 30                # 日誌只留最近這麼多天
REACH = {0: 100}             # 離起始鎮幾站 → 影響力（%）；只有一個鎮，先只有 0 站
HOOKS = {"risk": ("conflict", 60.0), "quarrel": ("conflict", None), "collapse": ("mishap", 10.0),
         "chain_fight": ("chain", 60.0), "chain_quarrel": ("chain", None), "chain_escalate": ("chain", 60.0),
         "chain_report": ("chain", None), "daily": ("daily", None), "bustle": ("bustle", 95.0),
         "shock": ("shock", 100.0)}
# 接上倍率的地方 → (類別, 分類上限)：只用來記「推完超過上限、擲骰時被夾掉」幾次；吵架是權重，沒有上限


# 試玩用（2026-12-25 Cody 選 A）：三種口味的手寫推法，只推衝突、意外、出門做事的頻率（不推鎮外衝擊）。
# 只有開發者指令掛得上（`python -m rpg.cli play --tide 口味`、除錯模式的 POST /api/debug/tide）；
# 正常玩時照樣關著，玩家選不到，畫面與選單都不顯示口味。
PLAY_FAM = ("conflict", "mishap", "bustle")
# 2026-12-25 換尺重調（Cody 選 A）：改看玩家第一次看到／聽到的事（tidestats.seen_daily）。平靜、隨機的空檔太長
# → 加 guard（鎮上連著幾天沒衝突就推到最熱，見 day_hook）；經典看不出起伏 → 9 天一波、冷熱拉開。
# 上一版：平靜 space{gap2,low4,high10}、經典 wave{period8,hot10,cold6}、隨機 switch{p_hot2,hold2,cold5}。
PLAY_FLAVORS = {"calm": ("space", {"gap": 3, "low": 5, "high": 14, "guard": 5}),
                "classic": ("wave", {"period": 9, "hot": 12, "cold": 4}),
                "random": ("switch", {"p_hot": 2, "hold": 2, "cold": 5, "guard": 7})}


def attach_flavor(w, flavor: str):
    """開發者指令：掛上一種口味（off＝拿掉）。從下一個清晨開始推。"""
    if flavor == "off":
        w.flags.pop("_tide", None)
        return
    if flavor not in PLAY_FLAVORS:
        raise ValueError(f"沒有這種口味：{flavor}")
    sched, params = PLAY_FLAVORS[flavor]
    attach(w, sched, **dict(params, fam=list(PLAY_FAM)))
    w.flags["_tide"]["flavor"] = flavor


def state(w) -> dict | None:
    return w.flags.get("_tide")


def attach(w, schedule: str, **params):
    """掛上一個手寫排程（量測工具與開發者指令 attach_flavor 用；正常遊戲裡沒有任何地方呼叫）。從下一個清晨開始推。"""
    if schedule not in SCHEDULES:
        raise ValueError(f"沒有這個排程：{schedule}")
    w.flags["_tide"] = {"driver": schedule, "params": dict(params), "mem": [0, 0, 0, 0],
                        "m": {f: STEP for f in FAMILIES}, "start": w.day, "log": [], "nf": len(w.facts)}


def mult(w, family: str) -> float:
    """今天這一類的倍率。關著時恆為 1.0。"""
    st = w.flags.get("_tide")
    if not st:
        return 1.0
    reach = REACH.get(0, 0)          # 現在只有起始鎮（0 站）
    m = st["m"][family] / STEP
    return 1 + (m - 1) * reach / 100


def scale(w, hook: str, pct: float, key: str | None = None, log: bool = True) -> float:
    """把一處的機率（%，挑行為的是權重）乘上今天那一類的倍率，並記進今天的日誌（key 預設＝hook）。
    關著時原樣回傳、什麼都不記。log=False：只算不記（事先估一個份量時用）。"""
    st = w.flags.get("_tide")
    if not st or pct <= 0:
        return pct
    family, cap = HOOKS[hook]
    out = pct * mult(w, family)
    if log:
        record(w, hook, pct, out, key)
    return out


def record(w, hook: str, before: float, after: float, key: str | None = None):
    """記一筆「推前、推後」進今天的日誌（倍率不是直接乘上去、要另外算的地方用）。"""
    st = w.flags.get("_tide")
    if not st:
        return
    family, cap = HOOKS[hook]
    pct, out = before, after
    c = _counter(st, w.day, key or hook)
    if c is not None:
        c[1] += 1
        c[2] = round(c[2] + pct, 4)
        c[3] = round(c[3] + out, 4)
        if cap is not None and out > cap:
            c[4] += 1


def _counter(st, day, key):
    if st["log"] and st["log"][-1]["day"] == day:
        # [這一處屬於哪一類, 擲了／算了幾次, 推前和, 推後和, 推完超過上限幾次, 中了幾次]
        return st["log"][-1]["n"].setdefault(key, [HOOKS.get(key.split(":")[0], ("",))[0], 0, 0.0, 0.0, 0, 0])
    return None


def hit(w, key: str):
    """這一處今天又中了一次（擲骰成功、或行為被挑中）。只記日誌；關著時什麼都不做。"""
    st = w.flags.get("_tide")
    if st:
        c = _counter(st, w.day, key)
        if c is not None:
            c[5] += 1


def on(w) -> bool:
    return "_tide" in w.flags


def noise(w, day: int) -> int:
    """0～255 的整數，由種子與日子決定（不碰 world.rng）。"""
    return hashlib.sha256(f"tide:{w.seed}:{day}".encode()).digest()[0]


def _has_player(f: dict) -> bool:
    return "player" in (f.get("roles") or {}).values()


def observe(w) -> dict:
    """今天清晨的鎮況（只數鎮民自己的事，玩家當任何角色的事實都不算），各項切成 0～15 的整數級。"""
    d = w.day
    c3 = c7 = m7 = 0
    last = None
    for f in w.facts.values():
        if not f.get("truth", True) or _has_player(f):
            continue
        t = f["type"]
        if t in CONFLICT_TYPES:
            age = d - f["day"]
            if 0 < age <= 3:
                c3 += 1
            if 0 < age <= 7:
                c7 += 1
            if age > 0 and (last is None or f["day"] > last):
                last = f["day"]
        elif t in MISHAP_TYPES and 0 < d - f["day"] <= 7:
            m7 += 1
    people = [n for n in w.npcs.values() if n["status"] == "normal"]
    stress = sum(n["stress"] for n in people) // max(1, len(people))
    sick = sum(1 for n in people if n.get("bedridden") or n["condition"] != "healthy")
    overdue = sum(1 for ln in w.loans.values()
                  if ln["status"] == "open" and ln["due_day"] < d
                  and "player" not in (ln.get("lender"), ln.get("borrower")))
    from . import market

    q = lambda v, k=1: max(0, min(15, int(v) // k))
    return {"c3": q(c3), "c7": q(c7), "m7": q(m7), "stress": q(stress, 7), "sick": q(sick), "overdue": q(overdue),
            "shock": 1 if market.active_shock(w) else 0, "prosper": q(w.prosperity, 7),
            "quiet": q(d - last if last is not None else 15), "noise": noise(w, d) >> 4}


def day_hook(w):
    """清晨：讀鎮況、交給推手、定下今天每一類的倍率、記日誌。關著時什麼都不做。"""
    st = w.flags.get("_tide")
    if not st:
        return
    _tally(w, st)
    obs = observe(w)
    out = dict(SCHEDULES[st["driver"]](w, st, obs))
    g = st["params"].get("guard")
    if g and obs["quiet"] >= g:                      # 久旱：鎮上連著好幾天沒有衝突，各類推到最熱（只是倍率，照樣各自擲骰）
        out = _both(HI, st)
    out.update(st["params"].get("fix", {}))          # 其他類固定在某個倍率（例如推「接著發生」時，起頭照舊 ×1）
    for f in FAMILIES:
        st["m"][f] = max(LO, min(HI, int(out.get(f, STEP))))
    st["log"].append({"day": w.day, "obs": obs, "mem": list(st["mem"]), "m": dict(st["m"]),
                      "n": {}, "ev": {}})
    del st["log"][:-LOG_KEEP]


def _tally(w, st):
    """把上次清晨以來新記下的事實（鎮民自己的事）照類型、照日子記進那天的日誌 ev。"""
    ids = list(w.facts)
    days = {e["day"]: e for e in st["log"]}
    for fid in ids[st.get("nf", 0):]:
        f = w.facts[fid]
        e = days.get(f["day"])
        if e is not None and f.get("truth", True) and not _has_player(f):
            e["ev"][f["type"]] = e["ev"].get(f["type"], 0) + 1
    st["nf"] = len(ids)


# ---------------- 手寫排程（只給量測用：看 ×0.5～×2 這個推力範圍能做出什麼形狀） ----------------
# 每個排程：(w, 狀態, 鎮況) → {類別: 格數}；可以讀寫自己的四格記憶 st["mem"]，不擲骰。

def _both(k: int, st=None) -> dict:
    fam = (st or {}).get("params", {}).get("fam", DEFAULT_FAM)
    return {f: k for f in fam}


def s_fixed(w, st, obs):
    """整局固定倍率（同量對照組）。k＝格數（8＝×1）。"""
    return _both(st["params"].get("k", STEP), st)


def s_wave(w, st, obs):
    """固定週期的波：一個週期前半熱、後半冷；amp_up＞0 時每一波的熱度往上加（經典的「一波一波往上」）。"""
    p = st["params"]
    period, hot, cold = p.get("period", 8), p.get("hot", HI), p.get("cold", LO)
    k = w.day - st["start"]
    n, ph = divmod(k, period)
    if ph < period // 2:
        return _both(min(HI, hot - p.get("amp_up", 0) * max(0, p.get("waves", 4) - 1 - n)), st)
    return _both(cold, st)


def s_build(w, st, obs):
    """看鎮況的漲退：安靜幾天就一天比一天熱，出了一陣事就退潮幾天（mem[0]＝退潮還剩幾天、mem[1]＝已經漲了幾天）。"""
    p = st["params"]
    mem = st["mem"]
    if obs["c3"] >= p.get("burst", 2) and obs["quiet"] <= 1 and mem[0] == 0:   # 昨天又出了事、這幾天已經一陣了
        mem[0], mem[1] = p.get("rest", 3), 0
    if mem[0] > 0:
        mem[0] -= 1
        return _both(LO, st)
    mem[1] = min(15, mem[1] + 1)
    return _both(min(HI, p.get("base", 6) + mem[1] * p.get("rise", 2)), st)


def s_space(w, st, obs):
    """拉長間隔：最近一件事之後壓低幾天，隔夠久才放回來（平靜用）。"""
    p = st["params"]
    if obs["quiet"] <= p.get("gap", 4):
        return _both(p.get("low", LO), st)
    return _both(p.get("high", STEP), st)


def s_cluster(w, st, obs):
    """扎堆：一出事就熱幾天（事情引出事情），平常偏冷；hot_noise＞0 時另外由雜訊隨機起一陣熱（隨機用）。"""
    p = st["params"]
    mem = st["mem"]
    if obs["c3"] >= 1 and obs["quiet"] <= 1 and mem[0] == 0:
        mem[0] = p.get("hold", 2)
    if p.get("hot_noise", 0) and obs["noise"] < p["hot_noise"] and mem[0] == 0:
        mem[0] = p.get("hold", 2)
    if mem[0] > 0:
        mem[0] -= 1
        return _both(HI, st)
    return _both(p.get("cold", LO), st)


def s_switch(w, st, obs):
    """雜訊切換：由種子與日子決定今天熱或冷，熱會延續（mem[0]）。"""
    p = st["params"]
    mem = st["mem"]
    if mem[0] > 0:
        mem[0] -= 1
        return _both(HI, st)
    if obs["noise"] < p.get("p_hot", 3):
        mem[0] = p.get("hold", 3) - 1
        return _both(HI, st)
    return _both(p.get("cold", LO), st)


SCHEDULES = {"fixed": s_fixed, "wave": s_wave, "build": s_build, "space": s_space, "cluster": s_cluster,
             "switch": s_switch}
