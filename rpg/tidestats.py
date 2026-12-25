"""潮汐的量測（開發者用，上帝視角）：手寫排程在 ×0.5～×2 的推力裡，做不做得出三種口味的形狀。

  python -m rpg.cli tide --seed 42 --days 30 --schedule build            # 一局的逐日日誌
  python -m rpg.cli tide --seeds 100 --days 30 --grid [--jobs 4]          # 每種口味的候選排程對目標、單局盲分類

每一局：新開一局（玩家抵達前世界照舊自己跑），抵達時掛上排程（`tide.attach`），腳本玩家照 econ 的 work 過日子，
跑滿 N 天；讀世界自己留下的事實，數每天鎮民之間的偷、被逮、吵架、打架（衝突）與當街倒下（意外）。
玩家當任何角色的事都不算（潮汐不讀玩家，量的也只看鎮上自己的事）。只讀，不改世界。

形狀指標（設計稿第 5 節；目標值照稿子，這裡不放寬）：
- total：一局幾件；gap：兩件事之間平均隔幾天；burst3：3 天內三件以上的窗口數；
- fano：每天件數的變異／平均；B：事件間隔的扎堆係數 (σ−μ)/(σ+μ)；
- ac59：3 天平滑後、間隔 5～9 天自相關的最大值；ac310：間隔 3～10 天自相關的最大值；
- rise：3 天平滑後的波頭（隔至少 4 天的局部最高）一個比一個高的比例；rest：波頭之後兩天都低於平均的比例。
"""

from __future__ import annotations

import statistics as st

from . import tide

TYPES = tide.CONFLICT_TYPES + tide.MISHAP_TYPES


# 日常事（第二支 A：Cody 2026-12-25 選「把日常的事也算進節奏」）：鎮民自己做、跟別人有關、別人看得到或事後聽得到的一件事。
# 不算的：鎮外來的消息與來去（news、trader、arrival、letter）；身子與處境（ill、recovered、need）；
# 前一件事的自動收尾或記帳（release、reunited、case_solved、theft_report、trail_seen、sighting）。
DAILY_TYPES = ("gamble_win", "gamble_loss", "loan", "loan_repaid", "loan_refused", "debt_forgiven", "help_money", "medicine",
               "accusation", "arrest", "curfew_fine", "private_shop", "private_shop_fined", "private_shop_reported",
               "debt_threat", "debt_warning", "debt_beating", "property_seized", "rent_unpaid", "fired", "promise_broken",
               "tension", "found_purse", "lost_in_crowd", "officer_disciplined", "bribe", "theft_stopped")
WIDE = TYPES + DAILY_TYPES
OFFICIAL = ("guard", "collector", "lender", "landlord", "owner")     # 這些角色天天碰上一堆事，不拿來把事串成一串


def mingle(seed: int):
    """新尺用的腳本玩家（比 econ 的 work 像真人）：白天一半時候照老實過日子做工、吃飯，另一半到處走、
    碰到人就聊兩句、問問近來的事；夜裡、被事情找上門、被關照 frugal。玩家的選擇用自己的亂數，不碰 world.rng。"""
    import random as _r

    from . import econ
    from . import player as P
    from .content.locations import NIGHT_PERIODS

    rng = _r.Random(seed * 31 + 7)

    def choose(w, state):
        if w.pending or P.jailed(w) or w.period in NIGHT_PERIODS:
            a = econ.choose(w, "frugal", state)
            if not w.pending and state.get("gate_night") == w.day and a.startswith("move:"):
                # 今晚已經在坊門前碰過壁：econ 的老實腳本少數地方會在門前來回，這裡就地等天亮
                ids = [x["id"] for x in P.available_actions(w)]
                return "sleep_rough" if "sleep_rough" in ids else "wait"
            return a
        ids = [a["id"] for a in P.available_actions(w)]
        who = w.player.get("talking_to")
        if who:
            said = state.setdefault("said", set())
            for k in ("ask_news", "chat"):
                if k in ids and (who, k) not in said:
                    said.add((who, k))
                    return k
            return "end_talk" if "end_talk" in ids else ids[-1]
        for k in ("eat", "alms_gruel"):
            if k in ids:
                return k
        if state.get("m_day") != w.day:
            state["m_day"], state["talked"] = w.day, set()
            state.pop("said", None)
        if rng.random() < 0.5:
            return econ.choose(w, "work", state)
        talks = [i for i in ids if i.startswith("talk:") and i not in state["talked"]]
        if talks:
            t = rng.choice(talks)
            state["talked"].add(t)
            return t
        moves = [i for i in ids if i.startswith("move:")]
        if moves and rng.random() < 0.4:
            return rng.choice(moves)
        return "wait"

    return choose


def run(seed: int, days: int = 30, schedule: str | None = None, params: dict | None = None,
        bg: str = "peddler", policy: str = "work", keep_world: bool = False, allow_holdout: bool = False) -> dict:
    from . import econ, market

    prices = []

    def setup(w):
        if schedule:
            tide.attach(w, schedule, **(params or {}))

    care = {"bed_days": 0, "sick_days": 0, "no_med": 0}

    def on_day(w):
        prices.append((market.meal_price(w), market.medicine_price(w)[0], 1 if market.active_shock(w) else 0))
        for n in w.npcs.values():        # 病人：臥病、急病的人日，以及病著卻沒藥的人日（量死因用）
            if n["status"] != "normal":
                continue
            if n.get("bedridden"):
                care["bed_days"] += 1
            elif n["condition"] == "ill":
                care["sick_days"] += 1
            else:
                continue
            if n["medicine_days"] <= 0:
                care["no_med"] += 1

    r = econ.run(seed, bg, days, mingle(seed) if policy == "mingle" else policy, setup=setup, on_day=on_day, keep_world=True, allow_holdout=allow_holdout)
    w = r.pop("world")
    start = w.day - days
    daily, wide, deaths, evs = [0] * days, [0] * days, 0, []
    causes, med = {}, 0
    for fid, f in w.facts.items():
        if not f.get("truth", True) or tide._has_player(f):
            continue
        k = f["day"] - start
        if 0 <= k < days:
            if f["type"] == "death":
                c = (f.get("data") or {}).get("cause_text", "?")
                causes[c] = causes.get(c, 0) + 1
            elif f["type"] == "medicine":
                med += 1
            if f["type"] in TYPES:
                daily[k] += 1
                evs.append((fid, f))
            if f["type"] in WIDE:
                wide[k] += 1
            elif f["type"] == "death":
                deaths += 1
    seen, seen_own = seen_daily(w, start, days)
    people = [n for n in w.npcs.values() if n["status"] != "dead"]
    out = {"seed": seed, "daily": daily, "seen": seen, "seen_own": seen_own, "wide": wide, "deaths": deaths, "broke": r["broke_days"] >= 3,
           "chain": longest_chain(evs), "money": r["money"], "hungry": r["hungry"],
           "npc_money": sum(n["money"] for n in people), "npc_hungry": sum(1 for n in people if n.get("hungry_days", 0) >= 2),
           "npc_broke": sum(1 for n in people if n["money"] < 5),
           "meal": st.mean(p[0] for p in prices) if prices else 0, "med": st.mean(p[1] for p in prices) if prices else 0,
           "shock_days": sum(p[2] for p in prices), "causes": causes, "med_trips": med, **care}
    if keep_world:
        out["world"] = w
    return out


def _root(w, fid):
    seen = set()
    f = w.facts.get(fid)
    while f and f.get("rumor_of") and f["rumor_of"] in w.facts and f["id"] not in seen:
        seen.add(f["id"])
        f = w.facts[f["rumor_of"]]
    return f


def seen_daily(w, start: int, days: int) -> tuple[list[int], list[int]]:
    """新尺（2026-12-25 Cody 選 A：改量玩家看得到、聽得到的事）：每件衝突／意外（TYPES），玩家第一次知道它的那一天算一件——
    親眼看到、當場被扯進去、事後聽人說（聽到的是走樣版本也算，對回原本那件事，同一件事只算第一次）。
    第二個序列只數玩家自己是當事人的那幾件（被偷、被打、跟人吵），另外報、不拿來調。
    知道的日子讀 player["knows"]（World.learn 記的那一天）；潮汐本身仍然不讀玩家，這只是量。"""
    first, own = {}, set()
    for fid, k in w.player.get("knows", {}).items():
        f = _root(w, fid)
        if not f or not f.get("truth", True) or f["type"] not in TYPES:
            continue
        d = k.get("day", f["day"])
        if f["id"] not in first or d < first[f["id"]]:
            first[f["id"]] = d
        if tide._has_player(f):
            own.add(f["id"])
    out, mine = [0] * days, [0] * days
    for rid, d in first.items():
        i = d - start
        if 0 <= i < days:
            out[i] += 1
            if rid in own:
                mine[i] += 1
    return out, mine


def longest_quiet(daily: list[int]) -> int:
    """最長連續幾天沒有新的事（玩家那一側）。"""
    best = cur = 0
    for x in daily:
        cur = cur + 1 if x == 0 else 0
        best = max(best, cur)
    return best


def _who(f) -> set:
    return {v for k, v in (f.get("roles") or {}).items() if k not in OFFICIAL and isinstance(v, str) and v != "player"}


def longest_chain(evs) -> int:
    """衝突與意外連成的最長一串：兩件事有因果（causes）、或 3 天內有同一個鎮民牽涉其中，就算接上。"""
    if not evs:
        return 0
    idx = {fid: i for i, (fid, _) in enumerate(evs)}
    parent = list(range(len(evs)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, (fid, f) in enumerate(evs):
        for c in f.get("causes") or ():
            if c in idx:
                parent[find(i)] = find(idx[c])
        wi = _who(f)
        for j in range(i):
            g = evs[j][1]
            if abs(f["day"] - g["day"]) <= 3 and wi & _who(g):
                parent[find(i)] = find(j)
    size = {}
    for i in range(len(evs)):
        r = find(i)
        size[r] = size.get(r, 0) + 1
    return max(size.values())


# ---------------- 形狀指標 ----------------
def _ac(x, k):
    m = st.mean(x)
    v = sum((a - m) ** 2 for a in x)
    if not v or k >= len(x):
        return 0.0
    return sum((x[i] - m) * (x[i + k] - m) for i in range(len(x) - k)) / v


def _smooth(x):
    return [sum(x[max(0, i - 1):i + 2]) / len(x[max(0, i - 1):i + 2]) for i in range(len(x))]


def _gaps(daily):
    t = [d for d, n in enumerate(daily) for _ in range(n)]
    return [b - a for a, b in zip(t, t[1:])]


def _peaks(s):
    cand = sorted(((v, i) for i, v in enumerate(s) if v > 0 and (i == 0 or v >= s[i - 1]) and (i == len(s) - 1 or v >= s[i + 1])),
                  reverse=True)
    keep = []
    for v, i in cand:
        if all(abs(i - j) >= 4 for _, j in keep):
            keep.append((v, i))
    return sorted(keep, key=lambda p: p[1])


def metrics(daily: list[int]) -> dict:
    total = sum(daily)
    g = _gaps(daily)
    mu = st.mean(daily) if daily else 0
    fano = st.pvariance(daily) / mu if mu else 0.0
    if len(g) >= 2:
        gm, gs = st.mean(g), st.pstdev(g)
        b = (gs - gm) / (gs + gm) if gs + gm else 0.0
    else:
        gm, b = float(len(daily)), 0.0
    s = _smooth(daily)
    pk = _peaks(s)
    pairs = list(zip(pk, pk[1:]))
    rise = sum(1 for a, c in pairs if c[0] > a[0]) / len(pairs) if pairs else 0.0
    sm = st.mean(s) if s else 0
    rests = [all(daily[j] < max(sm, 1e-9) for j in range(i + 1, min(len(daily), i + 3))) for _, i in pk if i + 2 < len(daily)]
    return {"total": total, "gap": gm, "burst3": sum(1 for i in range(len(daily) - 2) if sum(daily[i:i + 3]) >= 3),
            "fano": fano, "B": b, "ac59": max(_ac(s, k) for k in range(5, 10)), "ac310": max(_ac(s, k) for k in range(3, 11)),
            "rise": rise, "rest": sum(rests) / len(rests) if rests else 0.0}


def metrics_wide(daily: list[int]) -> dict:
    """新指標（連日常事一起算，第二支 A）：一天平均四、五件，「兩件事隔幾天」「3 天內三件」永遠飽和，所以換成不看多寡的量法：
    hot＝件數到自己平均 1.5 倍的天數；peak3＝最熱的 3 天是平常 3 天的幾倍；cv＝每天件數的標準差÷平均；
    fano、ac59、ac310、rise、rest 跟舊指標同一個算法。"""
    m = metrics(daily)
    mu = st.mean(daily) if daily else 0
    hot = sum(1 for x in daily if mu and x >= 1.5 * mu)
    win = [sum(daily[i:i + 3]) for i in range(max(1, len(daily) - 2))]
    peak3 = max(win) / (3 * mu) if mu else 0.0
    cv = st.pstdev(daily) / mu if mu else 0.0
    return {"total": m["total"], "hot": hot, "peak3": peak3, "cv": cv, "fano": m["fano"], "ac59": m["ac59"],
            "ac310": m["ac310"], "rise": m["rise"], "rest": m["rest"]}


def targets_wide(base: dict) -> dict:
    """新指標的目標：跟舊目標同一個意思，換成不看多寡的量法（平靜：熱的日子少三成、最熱的 3 天沒那麼突出；
    經典：一樣；隨機：更忽高忽低、最熱的 3 天更突出、不規則）。"""
    t = base["total"]
    return {
        "calm": [("total", ">=", 0.70 * t), ("total", "<=", 1.15 * t), ("hot", "<=", base["hot"] / 1.3),
                 ("peak3", "<", base["peak3"])],
        "classic": [("total", ">=", 0.85 * t), ("total", "<=", 1.15 * t), ("ac59", ">=", 0.2), ("rise", ">", 0.5),
                    ("rest", ">=", 0.5)],
        "random": [("total", ">=", 0.85 * t), ("total", "<=", 1.15 * t), ("peak3", ">=", 1.3 * base["peak3"]),
                   ("fano", ">=", 1.4 * base["fano"]), ("ac310", "<", 0.15)],
    }


# ---------------- 目標（設計稿第 5 節，Cody 2026-12-25 選第 3 題 A：經典、隨機總量差 15% 內，平靜可少到三成） ----------------
def targets(base: dict) -> dict:
    """base：沒有潮汐時各指標的平均。每一項：(指標, 比較, 目標值)。"""
    t = base["total"]
    return {
        "calm": [("total", ">=", 0.70 * t), ("total", "<=", 1.15 * t), ("gap", ">=", 1.3 * base["gap"]),
                 ("burst3", "<", base["burst3"])],
        "classic": [("total", ">=", 0.85 * t), ("total", "<=", 1.15 * t), ("ac59", ">=", 0.2), ("rise", ">", 0.5),
                    ("rest", ">=", 0.5)],
        "random": [("total", ">=", 0.85 * t), ("total", "<=", 1.15 * t), ("B", ">", 0.2), ("fano", ">=", 1.4),
                   ("ac310", "<", 0.15)],
    }


def _ok(v, op, t):
    return {">=": v >= t, "<=": v <= t, ">": v > t, "<": v < t}[op]


# 每種口味的候選手寫排程（看推力範圍能到哪；不是最終做法）
CANDIDATES = {
    "calm": [("space", {"gap": 3, "low": 4, "high": 8}), ("space", {"gap": 4, "low": 4, "high": 10}),
             ("space", {"gap": 5, "low": 4, "high": 12}), ("space", {"gap": 6, "low": 4, "high": 16}),
             ("fixed", {"k": 6})],
    "classic": [("wave", {"period": 8, "hot": 16, "cold": 4, "amp_up": 2, "waves": 4}),
                ("wave", {"period": 7, "hot": 16, "cold": 4, "amp_up": 2, "waves": 5}),
                ("wave", {"period": 10, "hot": 16, "cold": 4, "amp_up": 3, "waves": 3}),
                ("build", {"burst": 2, "rest": 3, "base": 6, "rise": 2}),
                ("build", {"burst": 3, "rest": 4, "base": 4, "rise": 2})],
    "random": [("cluster", {"hold": 2, "cold": 4}), ("cluster", {"hold": 3, "cold": 4}),
               ("cluster", {"hold": 3, "cold": 5, "hot_noise": 2}), ("switch", {"p_hot": 3, "hold": 3, "cold": 5}),
               ("switch", {"p_hot": 2, "hold": 4, "cold": 4})],
}


def _job(args):
    seed, days, sched, params, bg = args
    return run(seed, days, sched, params, bg=bg)


def batch(seeds, days, sched=None, params=None, jobs=1, bg="peddler"):
    args = [(s, days, sched, params, bg) for s in seeds]
    if jobs > 1:
        from multiprocessing import Pool

        with Pool(jobs) as p:
            return p.map(_job, args)
    return [_job(a) for a in args]


def summarize(rows, key: str = "daily") -> dict:
    ms = [(metrics_wide if key == "wide" else metrics)(r[key]) for r in rows]
    keys = ms[0].keys()
    out = {k: {"mean": st.mean(m[k] for m in ms), "min": min(m[k] for m in ms), "max": max(m[k] for m in ms),
               "p10": sorted(m[k] for m in ms)[len(ms) // 10], "p50": st.median(m[k] for m in ms),
               "p90": sorted(m[k] for m in ms)[len(ms) * 9 // 10]} for k in keys}
    out["deaths"] = st.mean(r["deaths"] for r in rows)
    if "chain" in rows[0]:
        ch = [r["chain"] for r in rows]
        out["chain"] = {"mean": st.mean(ch), "min": min(ch), "max": max(ch), "p10": sorted(ch)[len(ch) // 10],
                        "p50": st.median(ch), "p90": sorted(ch)[len(ch) * 9 // 10]}
    out["_per"] = ms
    return out


# ---------------- 單局盲分類（最近中心法；指標先標準化，總量先拿掉） ----------------
SHAPE = ("gap", "burst3", "fano", "B", "ac59", "ac310", "rise", "rest")
SHAPE_WIDE = ("hot", "peak3", "cv", "fano", "ac59", "ac310", "rise", "rest")


def _norm(m, total_mean):
    if "hot" in m:                       # 新指標本來就不看多寡
        return [m[k] for k in SHAPE_WIDE]
    k = total_mean / m["total"] if m["total"] else 1.0     # 拿掉多寡：gap、burst3 照總量換算
    return [m["gap"] / k if k else m["gap"], m["burst3"] * k, m["fano"], m["B"], m["ac59"], m["ac310"], m["rise"], m["rest"]]


def classify(train: dict[str, list[dict]], test: dict[str, list[dict]]) -> dict:
    """train／test：{口味: [每局指標]}。回傳每個口味猜對幾成與混淆表。"""
    allm = [m for v in train.values() for m in v]
    tmean = st.mean(m["total"] for m in allm) or 1
    vecs = {k: [_norm(m, tmean) for m in v] for k, v in train.items()}
    dim = len(next(iter(vecs.values()))[0])
    mu = [st.mean(x[i] for v in vecs.values() for x in v) for i in range(dim)]
    sd = [st.pstdev([x[i] for v in vecs.values() for x in v]) or 1 for i in range(dim)]
    z = lambda x: [(x[i] - mu[i]) / sd[i] for i in range(dim)]
    cent = {k: [st.mean(z(x)[i] for x in v) for i in range(dim)] for k, v in vecs.items()}
    conf, acc = {}, {}
    for k, v in test.items():
        row = {c: 0 for c in cent}
        for m in v:
            x = z(_norm(m, tmean))
            g = min(cent, key=lambda c: sum((a - b) ** 2 for a, b in zip(x, cent[c])))
            row[g] += 1
        conf[k] = row
        acc[k] = row.get(k, 0) / len(v) if v else 0
    return {"acc": acc, "conf": conf}


# ---------------- 報告 ----------------
def _fmt(s, k):
    d = s[k]
    return f"{d['mean']:.2f}（p10 {d['p10']:.2f}／中位 {d['p50']:.2f}／p90 {d['p90']:.2f}；最小 {d['min']:.2f}～最大 {d['max']:.2f}）"


def grid_report(seeds: int = 100, first_seed: int = 1, days: int = 30, jobs: int = 1) -> list[str]:
    train = list(range(first_seed, first_seed + seeds))
    test = list(range(first_seed + 1000, first_seed + 1000 + seeds))
    lines = [f"潮汐手寫排程量測：{seeds} 個種子 × {days} 天（目標照設計稿；推力 ×0.5～×2），另 {seeds} 個種子做盲分類測試"]
    base_rows = batch(train, days, jobs=jobs)
    base = summarize(base_rows)
    bmean = {k: base[k]["mean"] for k in base if not k.startswith("_") and k != "deaths"}
    lines.append(f"\n沒有潮汐（基準）：死亡 {base['deaths']:.2f} 人／局")
    for k in ("total",) + SHAPE:
        lines.append(f"  {k:7s} {_fmt(base, k)}")
    tg = targets(bmean)
    best = {}
    for flavor, cands in CANDIDATES.items():
        lines.append(f"\n【{ {'calm': '平靜', 'classic': '經典', 'random': '隨機'}[flavor] }】目標：" +
                     "、".join(f"{k} {op} {v:.2f}" for k, op, v in tg[flavor]))
        scored = []
        for sched, params in cands:
            rows = batch(train, days, sched, params, jobs)
            s = summarize(rows)
            hit = [(k, op, v, s[k]["mean"], _ok(s[k]["mean"], op, v)) for k, op, v in tg[flavor]]
            n_ok = sum(h[-1] for h in hit)
            broke = sum(r["broke"] for r in rows)
            scored.append((n_ok, sched, params, s, hit, rows))
            lines.append(f"  {sched} {params}：過 {n_ok}/{len(hit)} 項，死亡 {s['deaths']:.2f}，破產 {broke}")
            for k, op, v, got, ok in hit:
                lines.append(f"    {'過' if ok else '沒過'} {k}: 實測 {_fmt(s, k)}；目標 {op} {v:.2f}；差 {got - v:+.2f}")
        scored.sort(key=lambda t: -t[0])
        best[flavor] = scored[0]
    # 盲分類：每種口味取過最多項的那個排程，加上「沒有潮汐」與「同量固定倍率」兩個對照
    lines.append("\n單局盲分類（訓練種子求中心、另一批種子測；形狀指標先拿掉多寡）：")
    trn = {f: best[f][3]["_per"] for f in best}
    tst = {f: summarize(batch(test, days, best[f][1], best[f][2], jobs))["_per"] for f in best}
    res = classify(trn, tst)
    for f in best:
        lines.append(f"  {f}（{best[f][1]} {best[f][2]}）猜對 {res['acc'][f] * 100:.0f}%：{res['conf'][f]}")
    ctrl = {"off": summarize(batch(test, days, jobs=jobs))["_per"]}
    for f in best:
        k = max(tide.LO, min(tide.HI, round(tide.STEP * best[f][3]["total"]["mean"] / max(0.01, bmean["total"]))))
        ctrl[f"fixed_k{k}"] = summarize(batch(test, days, "fixed", {"k": k}, jobs))["_per"]
    cres = classify(trn, ctrl)
    lines.append("  對照組被判成哪一種（應該分散、不集中在某一種口味）：")
    for k, row in cres["conf"].items():
        lines.append(f"    {k}：{row}")
    return lines


def day_report(seed: int, days: int, schedule: str | None, params: dict | None) -> list[str]:
    r = run(seed, days, schedule, params, keep_world=True)
    w = r["world"]
    lines = [f"種子 {seed}、{days} 天、排程 {schedule or '（關著）'} {params or ''}：一共 {sum(r['daily'])} 件"]
    log = {e["day"]: e for e in (tide.state(w) or {}).get("log", [])}
    start = w.day - days
    for k, n in enumerate(r["daily"]):
        e = log.get(start + k)
        if e:
            m = e["m"]
            hooks = "、".join(f"{h}〔{c[0]}〕{c[1]}次 {c[2] / max(1, c[1]):.2f}→{c[3] / max(1, c[1]):.2f} 中{c[5]}"
                              + (f"（超上限{c[4]}）" if c[4] else "") for h, c in sorted(e["n"].items()))
            evs = "、".join(f"{t} {k}" for t, k in sorted(e.get("ev", {}).items()))
            lines.append(f"  第{k + 1:2d}天 倍率 " + " ".join(f"{f}×{m[f] / 8:.3g}" for f in tide.FAMILIES if f in m) +
                         f" 記憶{e['mem']} 鎮況{e['obs']}\n      推了哪裡｜{hooks or '沒擲'}\n      當天的事｜{evs or '（隔天清晨才記）'}｜衝突與意外 {n}")
        else:
            lines.append(f"  第{k + 1:2d}天 出事 {n}")
    lines.append("指標：" + "、".join(f"{k} {v:.2f}" for k, v in metrics(r["daily"]).items()))
    return lines


# ================= 第二支：事引出事（D）、日常事（A）、多推幾類（B） =================
# Cody 2026-12-25（經監督頻道，「dab」）：先量再做。三個改法只接進量測，遊戲裡照樣關著（倍率恆 1、GOLDEN 不變）、不訓練。

def paths_report(seeds: int = 100, days: int = 60, jobs: int = 1, first_seed: int = 1) -> list[str]:
    """現有「事引出事」的路各自多強（沒有潮汐）：一件事的當事人，接下來 7 天捲進衝突（偷、被逮、吵、打）的機率，
    跟「隨便一個鎮民、隨便一天」比；另外數世界自己記下的因果（causes）與吵架、打架的起因。"""
    rows = _worlds(range(first_seed, first_seed + seeds), days, jobs)
    after, cnt, cause_pairs, qcause, fight_why = {}, {}, {}, {}, {"報仇": 0, "其他": 0}
    base_hit = base_n = 0
    esc = [0, 0]
    for facts, alive, start in rows:
        inv = {}                         # 人 → 他捲進衝突的日子
        for f in facts.values():
            if f["type"] in tide.CONFLICT_TYPES:
                for p in _who(f):
                    inv.setdefault(p, []).append(f["day"])
        end = start + days
        for p in alive:                  # 基準：隨便一個鎮民、隨便一天，接下來 7 天捲進衝突
            ds = inv.get(p, [])
            for d in range(start, end - 7):
                base_n += 1
                base_hit += any(d < x <= d + 7 for x in ds)
        for fid, f in facts.items():
            if not (start <= f["day"] < end - 7):
                continue
            t = f["type"]
            who = _who(f)
            if who:
                cnt[t] = cnt.get(t, 0) + 1
                after[t] = after.get(t, 0) + any(any(f["day"] < x <= f["day"] + 7 for x in inv.get(p, ())) for p in who)
            for c in f.get("causes") or ():
                if c in facts:
                    k = (facts[c]["type"], t)
                    cause_pairs[k] = cause_pairs.get(k, 0) + 1
            if t == "quarrel":
                qcause[f["data"].get("cause")] = qcause.get(f["data"].get("cause"), 0) + 1
                esc[0] += 1
                esc[1] += bool(f["data"].get("escalated"))
            if t == "fight":
                fight_why["報仇" if f["data"].get("reason") == "報仇" else "其他"] += 1
    b = base_hit / max(1, base_n)
    lines = [f"現有「事引出事」的路（沒有潮汐，{seeds} 局 × {days} 天，只算鎮民自己的事）",
             f"基準：隨便一個鎮民、隨便一天，接下來 7 天捲進衝突的機率 {b * 100:.1f}%",
             "一件事的當事人（不算官差、債主、東家這些天天碰上事的角色）接下來 7 天捲進衝突："]
    for t in sorted(cnt, key=lambda t: -(after[t] / cnt[t]) if cnt[t] >= 3 * seeds // 10 else 0):
        if cnt[t] < max(5, seeds // 10):
            continue
        r = after[t] / cnt[t]
        lines.append(f"  {t:22s} {cnt[t] / seeds:5.1f} 件／局  {r * 100:5.1f}%（基準的 {r / b if b else 0:.1f} 倍）")
    lines.append("世界自己記下的因果（前一件 → 後一件，每局幾次，只列跟衝突、意外或日常事有關的）：")
    for (a, c), n in sorted(cause_pairs.items(), key=lambda kv: -kv[1]):
        if (a in WIDE or c in WIDE) and n >= seeds // 10:
            lines.append(f"  {a} → {c}：{n / seeds:.2f}")
    lines.append("吵架的起因（每局）：" + "、".join(f"{k} {v / seeds:.2f}" for k, v in sorted(qcause.items(), key=lambda kv: -kv[1])) +
                 f"；吵到動手 {esc[1]}/{esc[0]}")
    lines.append("打架：" + "、".join(f"{k} {v / seeds:.2f}" for k, v in fight_why.items()) + " 件／局")
    return lines


def _world_job(args):
    seed, days = args
    r = run(seed, days, keep_world=True)
    w = r["world"]
    facts = {fid: {"type": f["type"], "day": f["day"], "roles": f["roles"], "data": f.get("data") or {},
                   "causes": list(f.get("causes") or ())}
             for fid, f in w.facts.items() if f.get("truth", True) and not tide._has_player(f)}
    return facts, [i for i, n in w.npcs.items() if n["status"] != "dead"], w.day - days


def _worlds(seeds, days, jobs):
    args = [(s, days) for s in seeds]
    if jobs > 1:
        from multiprocessing import Pool

        with Pool(jobs) as p:
            return p.map(_world_job, args)
    return [_world_job(a) for a in args]


# 每個改法推哪幾類（其他類照舊 ×1）
LEVERS = {
    "D": ["chain"],
    "A": ["conflict", "mishap", "daily"],
    "B": ["conflict", "mishap", "bustle", "shock"],
    "D+A": ["chain", "daily"],
    "D+A+B": ["chain", "daily", "bustle", "shock"],
}
# 每種口味的候選手寫排程（推力照舊 ×0.5～×2；不是最終做法，只看這個改法能做到哪）
CANDIDATES2 = {
    "calm": [("fixed", {"k": 4}), ("space", {"gap": 4, "low": 4, "high": 10})],
    "classic": [("wave", {"period": 8, "hot": 16, "cold": 4, "amp_up": 2, "waves": 4}),
                ("build", {"burst": 2, "rest": 3, "base": 6, "rise": 2})],
    "random": [("cluster", {"hold": 3, "cold": 5, "hot_noise": 2}), ("fixed", {"k": 16})],
}
FLAVOR_ZH = {"calm": "平靜", "classic": "經典", "random": "隨機"}


def _score(s, tg):
    return [(k, op, v, s[k]["mean"], _ok(s[k]["mean"], op, v)) for k, op, v in tg]


def _econ_line(rows):
    m = lambda k: st.mean(r[k] for r in rows)
    money = sorted(r["money"] for r in rows)
    return (f"玩家錢中位數 {money[len(money) // 2]}（最少 {money[0]}～最多 {money[-1]}）、破產 {sum(r['broke'] for r in rows)}/{len(rows)}、"
            f"玩家餓肚子 {m('hungry'):.2f} 天；鎮民錢合計 {m('npc_money'):.0f}、挨餓的鎮民 {m('npc_hungry'):.2f} 人、"
            f"手頭不到 5 文 {m('npc_broke'):.2f} 人；飯錢 {m('meal'):.2f} 文、藥價 {m('med'):.1f} 文、衝擊天數 {m('shock_days'):.1f}")


def lever_report(levers=None, day_list=(30, 60, 120), seeds=100, first_seed: int = 1, jobs: int = 1,
                 out=None) -> list[str]:
    """D、A、B 單獨與組合，各口味的候選排程對目標（舊指標＝只算衝突與意外；新指標＝連日常事一起算），
    單局盲分類（舊、新指標各一次），最長一串、死亡，以及玩家與鎮上的錢、糧、物價。
    第一個天數跑全部候選；之後的天數只跑第一個天數裡每種口味最好的那個（省時間）。seeds 可以給每個天數各自的數目。"""
    levers = levers or list(LEVERS)
    seed_list = list(seeds) if isinstance(seeds, (list, tuple)) else [seeds] * len(day_list)
    chosen = {}
    lines = []

    def say(x=""):
        lines.append(x)
        if out:
            print(x, file=out, flush=True)

    for di, days in enumerate(day_list):
        seeds = seed_list[di]
        train = list(range(first_seed, first_seed + seeds))
        test = list(range(first_seed + 1000, first_seed + 1000 + seeds))
        say(f"\n==================== {days} 天（{seeds} 個種子求平均、另 {seeds} 個種子做盲分類） ====================")
        base_rows = batch(train, days, jobs=jobs)
        bases = {key: summarize(base_rows, key) for key in ("daily", "wide")}
        bm = {key: {k: v["mean"] for k, v in b.items() if not k.startswith("_") and isinstance(v, dict)}
              for key, b in bases.items()}
        tg = {"daily": targets(bm["daily"]), "wide": targets_wide(bm["wide"])}
        say(f"沒有潮汐：死亡 {bases['daily']['deaths']:.2f}／局、最長一串 {_fmt(bases['daily'], 'chain')}")
        say("  " + _econ_line(base_rows))
        for key, name, shp in (("daily", "舊指標（衝突＋意外）", SHAPE), ("wide", "新指標（再加日常事）", SHAPE_WIDE)):
            say(f"  {name}：" + "；".join(f"{k} {bases[key][k]['mean']:.2f}（{bases[key][k]['min']:.2f}～{bases[key][k]['max']:.2f}）"
                                        for k in ("total",) + shp))
        off_test = batch(test, days, jobs=jobs)
        for lv in levers:
            say(f"\n—— 改法 {lv}（推 {'、'.join(LEVERS[lv])}） ——")
            best = {}
            for flavor, cands in CANDIDATES2.items():
                if di:
                    cands = [chosen[(lv, flavor)]]
                scored = []
                for sched, params in cands:
                    prm = dict(params, fam=LEVERS[lv])
                    rows = batch(train, days, sched, prm, jobs)
                    s = {key: summarize(rows, key) for key in ("daily", "wide")}
                    hits = {key: _score(s[key], tg[key][flavor]) for key in s}
                    n_old, n_new = (sum(h[-1] for h in hits[k]) for k in ("daily", "wide"))
                    scored.append((n_old + n_new, sched, prm, s, hits, rows))
                    say(f"  【{FLAVOR_ZH[flavor]}】{sched} {params}：舊指標過 {n_old}/{len(hits['daily'])}、新指標過 {n_new}/{len(hits['wide'])}；"
                        f"死亡 {s['daily']['deaths']:.2f}、最長一串 {_fmt(s['daily'], 'chain')}")
                    for key, name in (("daily", "舊"), ("wide", "新")):
                        for k, op, v, got, ok in hits[key]:
                            say(f"      {name} {'過' if ok else '沒過'} {k}: 實測 {_fmt(s[key], k)}；目標 {op} {v:.2f}；差 {got - v:+.2f}")
                    tot = s["daily"]["total"]["mean"] / bm["daily"]["total"] - 1
                    totw = s["wide"]["total"]["mean"] / bm["wide"]["total"] - 1
                    say(f"      總量比沒有潮汐：舊 {tot * 100:+.0f}%、新 {totw * 100:+.0f}%")
                    if any(f in LEVERS[lv] for f in ("daily", "bustle", "shock")):
                        say("      經濟：" + _econ_line(rows))
                scored.sort(key=lambda t: -t[0])
                best[flavor] = scored[0]
                if not di:
                    p0 = dict(scored[0][2])
                    p0.pop("fam")
                    chosen[(lv, flavor)] = (scored[0][1], p0)
            for key, name in (("daily", "舊指標"), ("wide", "新指標")):
                trn = {f: best[f][3][key]["_per"] for f in best}
                tst = {}
                for f in best:
                    tr = batch(test, days, best[f][1], best[f][2], jobs) if key == "daily" else best[f][6]
                    best[f] = best[f][:6] + (tr,)
                    tst[f] = summarize(tr, key)["_per"]
                res = classify(trn, tst)
                ctrl = classify(trn, {"off": summarize(off_test, key)["_per"]})
                say(f"  單局盲分類（{name}）：" + "、".join(f"{FLAVOR_ZH[f]}（{best[f][1]}）猜對 {res['acc'][f] * 100:.0f}% {res['conf'][f]}"
                                                    for f in best) + f"；沒有潮汐被判成 {ctrl['conf']['off']}")
    return lines


ECON_BGS = None      # None＝全部出身


def econ_lever_report(levers=("A", "B", "D+A", "D+A+B"), seeds: int = 30, days: int = 60, jobs: int = 1,
                      out=None) -> list[str]:
    """A、B 對經濟的影響：每個出身各跑 seeds 局 × days 天，推力兩端（整局 ×2、整局 ×0.5）把所有口味的排程夾在中間。"""
    from .player import BACKGROUNDS

    lines = []

    def say(x=""):
        lines.append(x)
        if out:
            print(x, file=out, flush=True)

    say(f"\n==================== 經濟（每個出身 {seeds} 局 × {days} 天；推力兩端 ×2／×0.5） ====================")
    confs = [("沒有潮汐", None, None)] + [(f"{lv} ×{k / 8:g}", "fixed", {"k": k, "fam": LEVERS[lv]})
                                         for lv in levers for k in (16, 4)]
    for name, sched, prm in confs:
        say(f"{name}：")
        for bg in ECON_BGS or BACKGROUNDS:
            rows = batch(range(1, 1 + seeds), days, sched, prm, jobs, bg=bg)
            say(f"  {bg}：" + _econ_line(rows))
    return lines


# ================= 第三輪：用 B 守住總量，手寫推法調準（Cody 2026-12-25 選 A） =================
# 推衝突、意外、出門做事頻率、鎮外衝擊（×0.5～×2）；總量限制不放寬；不訓練。調參一批種子、驗證另一批沒用過的，
# 驗收看 120 天（30、60 天取同一局的前段，當參考）。
B_FAM = ["conflict", "mishap", "bustle", "shock"]
TUNE_CANDIDATES = {   # 先用 12 局 120 天粗掃過，留下總量大致守得住的（出門頻率一壓，事情少得很快，冷的一端不能太低）
    "calm": [("space", {"gap": 3, "low": 6, "high": 10}), ("space", {"gap": 2, "low": 5, "high": 10}),
             ("space", {"gap": 3, "low": 6, "high": 9}), ("space", {"gap": 2, "low": 4, "high": 10}),
             ("space", {"gap": 4, "low": 6, "high": 10}), ("fixed", {"k": 7})],
    "classic": [("wave", {"period": 8, "hot": 11, "cold": 6}), ("wave", {"period": 8, "hot": 10, "cold": 6}),
                ("wave", {"period": 10, "hot": 11, "cold": 6}), ("wave", {"period": 10, "hot": 12, "cold": 5}),
                ("wave", {"period": 12, "hot": 12, "cold": 5}), ("wave", {"period": 8, "hot": 12, "cold": 6})],
    "random": [("switch", {"p_hot": 1, "hold": 3, "cold": 6}), ("switch", {"p_hot": 2, "hold": 3, "cold": 5}),
               ("switch", {"p_hot": 1, "hold": 4, "cold": 6}), ("switch", {"p_hot": 2, "hold": 2, "cold": 6}),
               ("switch", {"p_hot": 2, "hold": 4, "cold": 5}), ("switch", {"p_hot": 1, "hold": 3, "cold": 7})],
}
TOTAL_BAND = {"calm": (0.70, 1.15), "classic": (0.85, 1.15), "random": (0.85, 1.15)}


def _cut(rows, days):
    """同一局的前 days 天（世界前段跟跑多久無關，所以 120 天的局可以直接切出 30、60 天）。"""
    return [dict(r, daily=r["daily"][:days], wide=r["wide"][:days]) for r in rows]


def _per(rows, key="daily"):
    return [(metrics_wide if key == "wide" else metrics)(r[key]) for r in rows]


def _cv_acc(per: dict) -> dict:
    """調參批內的交叉驗證：單數種子求中心、雙數種子測，再反過來，平均每種口味猜對幾成。"""
    acc = {f: 0.0 for f in per}
    for a, b in ((0, 1), (1, 0)):
        res = classify({f: v[a::2] for f, v in per.items()}, {f: v[b::2] for f, v in per.items()})
        for f in per:
            acc[f] += res["acc"][f] / 2
    return acc


def tune_report(tune_seeds=range(201, 241), check_seeds=range(3001, 3101), days: int = 120, jobs: int = 1,
                fam=None, out=None, bustle_only_seeds: int = 50) -> list[str]:
    import itertools

    fam = fam or B_FAM
    lines = []

    def say(x=""):
        lines.append(x)
        if out:
            print(x, file=out, flush=True)

    tune_seeds, check_seeds = list(tune_seeds), list(check_seeds)
    say(f"潮汐第三輪：推 {'、'.join(fam)}，×0.5～×2；調參種子 {tune_seeds[0]}～{tune_seeds[-1]}（{len(tune_seeds)} 局）、"
        f"驗證種子 {check_seeds[0]}～{check_seeds[-1]}（{len(check_seeds)} 局，沒用過）；驗收 {days} 天")
    base = batch(tune_seeds, days, jobs=jobs)
    bt = st.mean(sum(r["daily"]) for r in base)
    say(f"\n—— 調參批 ——\n沒有潮汐：一局 {bt:.1f} 件、死亡 {st.mean(r['deaths'] for r in base):.2f}")
    cand_rows = {}
    for flavor, cands in TUNE_CANDIDATES.items():
        lo, hi = TOTAL_BAND[flavor]
        for sched, params in cands:
            rows = batch(tune_seeds, days, sched, dict(params, fam=fam), jobs)
            ratio = st.mean(sum(r["daily"]) for r in rows) / bt
            ok = lo <= ratio <= hi
            cand_rows[(flavor, sched, str(params))] = (sched, params, rows, ratio, ok)
            m = summarize(rows)
            say(f"  【{FLAVOR_ZH[flavor]}】{sched} {params}：總量 {ratio * 100 - 100:+.0f}%（限制 {lo:g}～{hi:g} 倍，{'在內' if ok else '超出'}）、"
                f"死亡 {m['deaths']:.2f}；" + "、".join(f"{k} {m[k]['mean']:.2f}" for k in SHAPE))
    pool = {}
    for flavor in TUNE_CANDIDATES:
        c = [v for k, v in cand_rows.items() if k[0] == flavor]
        ok = [v for v in c if v[4]]
        if not ok:                       # 沒有一個守得住總量：留最接近的，照實標出來
            lo, hi = TOTAL_BAND[flavor]
            ok = [min(c, key=lambda v: max(lo - v[3], v[3] - hi))]
            say(f"  {FLAVOR_ZH[flavor]}沒有一個推法守得住總量，只拿最接近的一個去比")
        pool[flavor] = ok
    combos = []
    for combo in itertools.product(*(pool[f] for f in TUNE_CANDIDATES)):
        per = {f: _per(v[2]) for f, v in zip(TUNE_CANDIDATES, combo)}
        acc = _cv_acc(per)
        combos.append((min(acc.values()), st.mean(acc.values()), combo, acc))
    combos.sort(key=lambda t: (-t[0], -t[1]))
    say(f"\n守得住總量的組合 {len(combos)} 個；調參批交叉驗證盲分類（{days} 天）最好的五個：")
    for mn, mean, combo, acc in combos[:5]:
        say("  " + "；".join(f"{FLAVOR_ZH[f]} {v[0]} {v[1]} 猜對 {acc[f] * 100:.0f}%" for f, v in zip(TUNE_CANDIDATES, combo)))
    chosen = dict(zip(TUNE_CANDIDATES, combos[0][2]))

    say("\n—— 驗證批（沒用過的種子；中心用調參批求，這批只拿來測） ——")
    off = batch(check_seeds, days, jobs=jobs)
    val = {f: batch(check_seeds, days, v[0], dict(v[1], fam=fam), jobs) for f, v in chosen.items()}
    for d in (days, 60, 30):
        if d > days:
            continue
        say(f"\n【{d} 天】" + ("（驗收）" if d == days else "（參考：同一局的前段）"))
        offc = _cut(off, d)
        for key, name in (("daily", "舊指標（衝突＋意外）"), ("wide", "新指標（連日常事）")):
            b = summarize(offc, key)
            bm = {k: v["mean"] for k, v in b.items() if not k.startswith("_") and isinstance(v, dict)}
            tg = (targets if key == "daily" else targets_wide)(bm)
            say(f"  {name}，沒有潮汐：total {_fmt(b, 'total')}")
            for f, v in chosen.items():
                rows = _cut(val[f], d)
                s = summarize(rows, key)
                hits = _score(s, tg[f])
                ratio = s["total"]["mean"] / bm["total"] - 1
                say(f"    【{FLAVOR_ZH[f]}】{v[0]} {v[1]}：總量 {ratio * 100:+.0f}%，過 {sum(h[-1] for h in hits)}/{len(hits)} 項")
                for k, op, t, got, ok in hits:
                    say(f"      {'過' if ok else '沒過'} {k}: 實測 {_fmt(s, k)}；目標 {op} {t:.2f}；差 {got - t:+.2f}")
            trn = {f: _per(_cut(v[2], d), key) for f, v in chosen.items()}
            tst = {f: _per(_cut(val[f], d), key) for f in chosen}
            res = classify(trn, tst)
            ctrl = classify(trn, {"off": _per(offc, key)})
            say(f"    單局盲分類：" + "、".join(f"{FLAVOR_ZH[f]} {res['acc'][f] * 100:.0f}% {res['conf'][f]}" for f in chosen)
                + f"（目標各 90%）；沒有潮汐被判成 {ctrl['conf']['off']}")
        if d == days:
            say(f"  死亡（每局）：沒有潮汐 {st.mean(r['deaths'] for r in off):.2f}、" +
                "、".join(f"{FLAVOR_ZH[f]} {st.mean(r['deaths'] for r in val[f]):.2f}" for f in chosen))
            say("  最長一串：沒有潮汐 " + _fmt(summarize(off), "chain") + "；" +
                "；".join(f"{FLAVOR_ZH[f]} {_fmt(summarize(val[f]), 'chain')}" for f in chosen))
            say("  經濟（走街貨郎）：沒有潮汐 " + _econ_line(off))
            for f in chosen:
                say(f"    {FLAVOR_ZH[f]}：" + _econ_line(val[f]))
    if bustle_only_seeds:
        say(f"\n—— 對照：只推出門頻率、不推鎮外衝擊（驗證批前 {bustle_only_seeds} 局，{days} 天） ——")
        cs = check_seeds[:bustle_only_seeds]
        offs = off[:bustle_only_seeds]
        bt2 = st.mean(sum(r["daily"]) for r in offs)
        rows2 = {f: batch(cs, days, v[0], dict(v[1], fam=["conflict", "mishap", "bustle"]), jobs) for f, v in chosen.items()}
        trn = {f: _per(v[2]) for f, v in chosen.items()}
        res_all = classify(trn, {f: _per(val[f][:bustle_only_seeds]) for f in chosen})
        res_nos = classify(trn, {f: _per(rows2[f]) for f in chosen})
        for f in chosen:
            say(f"  {FLAVOR_ZH[f]}：有衝擊 總量 {st.mean(sum(r['daily']) for r in val[f][:bustle_only_seeds]) / bt2 * 100 - 100:+.0f}% 猜對 {res_all['acc'][f] * 100:.0f}%；"
                f"不推衝擊 總量 {st.mean(sum(r['daily']) for r in rows2[f]) / bt2 * 100 - 100:+.0f}% 猜對 {res_nos['acc'][f] * 100:.0f}%")
    say("\n選定的推法：" + "；".join(f"{FLAVOR_ZH[f]} {v[0]} {v[1]}" for f, v in chosen.items()))
    return lines


def econ_tune_report(chosen: dict, seeds: int = 30, days: int = 60, jobs: int = 1, out=None, fam=None) -> list[str]:
    """選定的三種推法對各出身經濟的影響。chosen：{口味: (排程, 參數)}。"""
    from .player import BACKGROUNDS

    fam = fam or B_FAM
    lines = []

    def say(x=""):
        lines.append(x)
        if out:
            print(x, file=out, flush=True)

    say(f"\n—— 經濟（每個出身 {seeds} 局 × {days} 天） ——")
    for name, sched, prm in [("沒有潮汐", None, None)] + [(FLAVOR_ZH[f], s, dict(p, fam=fam)) for f, (s, p) in chosen.items()]:
        say(f"{name}：")
        for bg in BACKGROUNDS:
            say(f"  {bg}：" + _econ_line(batch(range(1, 1 + seeds), days, sched, prm, jobs, bg=bg)))
    return lines


# ---------------- 收掉網路之後：手寫推法先修再玩（2026-12-25） ----------------
HAND = {"calm": ("space", {"gap": 2, "low": 4, "high": 10}),        # 上一輪在挑選批挑出的手寫推法（不推鎮外衝擊）；
        # 這次調過之後試玩用的版本在 tide.PLAY_FLAVORS（隨機的冷端 6→5）
        "classic": ("wave", {"period": 8, "hot": 10, "cold": 6}),
        "random": ("switch", {"p_hot": 2, "hold": 2, "cold": 6})}
HAND_FAM = ["conflict", "mishap", "bustle"]
FLAVORS = ("calm", "classic", "random")
SAFE_BAND = {f: (lo + 0.03, hi - 0.03) for f, (lo, hi) in TOTAL_BAND.items()}   # 調參時留 3 個百分點餘裕
RANDOM_CANDIDATES = [("switch", {"p_hot": ph, "hold": hd, "cold": cd})
                     for ph in (1, 2) for hd in (2, 3) for cd in (5, 6, 7)]
DEATH_SEEDS = range(8001, 8301)      # 查死亡用（沒用過）
TUNE_SEEDS = range(201, 241)         # 調隨機的總量（第三輪的調參批）
CHECK_SEEDS = range(7001, 7101)      # 沒用過：總量守不守得住、盲分類
PICK_SEEDS = range(501, 541)         # 上一輪的挑選批：拿來求分類中心，跟上一輪最後驗證（5001～5100）同一套比法
PREV_FINAL = range(5001, 5101)


def _pool_runs(specs, days, jobs):
    """specs：[(種子, 排程, 參數)] → 同順序的結果。"""
    args = [(s, days, sch, prm, "peddler") for s, sch, prm in specs]
    if jobs > 1:
        from multiprocessing import Pool

        with Pool(jobs) as p:
            return p.map(_job, args, chunksize=1)
    return [_job(a) for a in args]


def _spec(hand, f):
    sch, prm = hand[f]
    return sch, dict(prm, fam=HAND_FAM)


def _se(xs):
    return (st.pstdev(xs) / len(xs) ** 0.5) if len(xs) > 1 else 0.0


def deaths_report(seeds=DEATH_SEEDS, days: int = 120, jobs: int = 4, hand=None, out=None, tag: str = "") -> list[str]:
    """三種手寫推法跟沒有潮汐比：死亡（分布、死因）、送藥次數、臥病與急病人日、病著卻沒藥的人日。"""
    hand = hand or HAND
    seeds = list(seeds)
    lines = []

    def say(x=""):
        lines.append(x)
        if out:
            print(x, file=out, flush=True)

    cfgs = [("沒有潮汐", None, None)] + [(FLAVOR_ZH[f], *_spec(hand, f)) for f in FLAVORS]
    res = _pool_runs([(s, c[1], c[2]) for c in cfgs for s in seeds], days, jobs)
    n = len(seeds)
    say(f"死亡與照顧病人{tag}：種子 {seeds[0]}～{seeds[-1]}（{n} 局 × {days} 天，走街貨郎）")
    base = res[:n]
    for i, (name, sch, prm) in enumerate(cfgs):
        rr = res[i * n:(i + 1) * n]
        d = [r["deaths"] for r in rr]
        dist = [sum(1 for x in d if x == k) for k in (0, 1, 2)] + [sum(1 for x in d if x >= 3)]
        causes = {}
        for r in rr:
            for c, k in r["causes"].items():
                causes[c] = causes.get(c, 0) + k
        say(f"\n【{name}】" + (f"{sch} {prm}" if sch else ""))
        say(f"  死亡每局 {st.mean(d):.3f}（±{_se(d):.3f}，標準誤）；死 0／1／2／3 人以上的局：{'／'.join(map(str, dist))}")
        say("  死因（合計）：" + ("、".join(f"{c} {k}" for c, k in sorted(causes.items(), key=lambda t: -t[1])) or "沒有"))
        say(f"  送藥 {st.mean(r['med_trips'] for r in rr):.1f} 次／局（±{_se([r['med_trips'] for r in rr]):.1f}）；"
            f"臥病人日 {st.mean(r['bed_days'] for r in rr):.1f}、急病人日 {st.mean(r['sick_days'] for r in rr):.1f}、"
            f"病著卻沒藥的人日 {st.mean(r['no_med'] for r in rr):.1f}")
        if i:
            more = sum(1 for a, b in zip(base, rr) if b["deaths"] > a["deaths"])
            less = sum(1 for a, b in zip(base, rr) if b["deaths"] < a["deaths"])
            diff = [b["deaths"] - a["deaths"] for a, b in zip(base, rr)]
            say(f"  跟沒有潮汐同一局比：死得多的局 {more}、死得少的局 {less}、一樣 {n - more - less}；"
                f"差 {st.mean(diff):+.3f}（±{_se(diff):.3f}）")
    return lines


def tune_random_report(seeds=TUNE_SEEDS, days: int = 120, jobs: int = 4, out=None) -> tuple[list[str], dict]:
    """隨機的總量壓回 15% 內：在調參批上掃 switch 的參數，留下總量在餘裕線內的，再跟平靜、經典一起挑盲分類最好的。
    平靜、經典也在這批重量一次總量（修了送藥之後總量可能動）。"""
    seeds = list(seeds)
    lines = []

    def say(x=""):
        lines.append(x)
        if out:
            print(x, file=out, flush=True)

    specs = [(s, None, None) for s in seeds]
    cands = [("calm", HAND["calm"]), ("classic", HAND["classic"])] + [("random", c) for c in RANDOM_CANDIDATES]
    for f, (sch, prm) in cands:
        specs += [(s, sch, dict(prm, fam=HAND_FAM)) for s in seeds]
    res = _pool_runs(specs, days, jobs)
    n = len(seeds)
    bt = st.mean(sum(r["daily"]) for r in res[:n])
    say(f"調隨機的總量：調參種子 {seeds[0]}～{seeds[-1]}（{n} 局 × {days} 天）；挑的時候留 3 個百分點餘裕"
        f"（平靜 {SAFE_BAND['calm'][0]:g}～{SAFE_BAND['calm'][1]:g} 倍，經典、隨機 {SAFE_BAND['random'][0]:g}～{SAFE_BAND['random'][1]:g} 倍）")
    say(f"  沒有潮汐：一局 {bt:.1f} 件")
    rows = {}
    for j, (f, (sch, prm)) in enumerate(cands):
        rr = res[(j + 1) * n:(j + 2) * n]
        ratio = st.mean(sum(r["daily"]) for r in rr) / bt
        lo, hi = SAFE_BAND[f]
        ok = lo <= ratio <= hi
        rows[(f, sch, str(prm))] = (sch, prm, rr, ratio, ok)
        say(f"  【{FLAVOR_ZH[f]}】{sch} {prm}：總量 {ratio * 100 - 100:+.1f}%（{'在餘裕線內' if ok else '超出'}）、"
            f"死亡 {st.mean(r['deaths'] for r in rr):.2f}")
    best = None
    for key, v in rows.items():
        if key[0] != "random" or not v[4]:
            continue
        per = {"calm": _per(rows[("calm",) + (HAND["calm"][0], str(HAND["calm"][1]))][2]),
               "classic": _per(rows[("classic",) + (HAND["classic"][0], str(HAND["classic"][1]))][2]),
               "random": _per(v[2])}
        acc = _cv_acc(per)
        say(f"    隨機 {v[0]} {v[1]}：交叉驗證猜對 " + "、".join(f"{FLAVOR_ZH[f]} {acc[f] * 100:.0f}%" for f in FLAVORS))
        score = (min(acc.values()), st.mean(acc.values()))
        if best is None or score > best[0]:
            best = (score, v)
    hand = dict(HAND)
    if best:
        hand["random"] = (best[1][0], best[1][1])
        say(f"  隨機選定：{best[1][0]} {best[1][1]}")
    else:
        say("  隨機沒有一個在餘裕線內：照實停下，不換參數")
    for f in ("calm", "classic"):
        v = rows[(f, HAND[f][0], str(HAND[f][1]))]
        if not v[4]:
            say(f"  注意：{FLAVOR_ZH[f]}在調參批超出餘裕線（{v[3] * 100 - 100:+.1f}%）")
    return lines, hand


def check_report(hand: dict, seeds=CHECK_SEEDS, tune_seeds=TUNE_SEEDS, pick_seeds=PICK_SEEDS, prev_final=PREV_FINAL,
                 days: int = 120, jobs: int = 4, out=None) -> list[str]:
    """沒用過的種子上：總量守不守得住、單局盲分類（中心用調參批）；另外照上一輪的比法
    （中心用挑選批 501～540、測 5001～5100）重量一次，跟修之前的 82／63／68% 比。也報經濟。"""
    seeds, tune_seeds, pick_seeds, prev_final = map(list, (seeds, tune_seeds, pick_seeds, prev_final))
    lines = []

    def say(x=""):
        lines.append(x)
        if out:
            print(x, file=out, flush=True)

    groups = [("off_check", seeds, None), ("off_prev", prev_final, None)]
    for f in FLAVORS:
        groups += [((f, "check"), seeds, f), ((f, "tune"), tune_seeds, f), ((f, "pick"), pick_seeds, f),
                   ((f, "prev"), prev_final, f)]
    specs, idx = [], {}
    for key, ss, f in groups:
        idx[key] = (len(specs), len(ss))
        specs += [(s, *_spec(hand, f)) if f else (s, None, None) for s in ss]
    res = _pool_runs(specs, days, jobs)
    get = lambda k: res[idx[k][0]:idx[k][0] + idx[k][1]]
    say("手寫推法：" + "；".join(f"{FLAVOR_ZH[f]} {hand[f][0]} {hand[f][1]}" for f in FLAVORS) + f"（推 {'、'.join(HAND_FAM)}）")
    for name, off_k, tag, ctr in (("沒用過的種子", "off_check", "check", "tune"), ("上一輪的最後驗證批", "off_prev", "prev", "pick")):
        off = get(off_k)
        ss = seeds if tag == "check" else prev_final
        cs = tune_seeds if ctr == "tune" else pick_seeds
        say(f"\n—— {name} {ss[0]}～{ss[-1]}（{len(ss)} 局；分類中心用 {cs[0]}～{cs[-1]}） ——")
        for d in (days, 60, 30):
            offc = _cut(off, d)
            bt = st.mean(sum(r["daily"]) for r in offc)
            tr = {f: _per(_cut(get((f, ctr)), d)) for f in FLAVORS}
            te = {f: _per(_cut(get((f, tag)), d)) for f in FLAVORS}
            r = classify(tr, te)
            parts = []
            for f in FLAVORS:
                ratio = st.mean(sum(x["daily"]) for x in _cut(get((f, tag)), d)) / bt
                lo, hi = TOTAL_BAND[f]
                parts.append(f"{FLAVOR_ZH[f]} 猜對 {r['acc'][f] * 100:.0f}%、總量 {ratio * 100 - 100:+.1f}%"
                             f"（{'限制內' if lo <= ratio <= hi else '超出'}）")
            say(f"  【{d} 天】{'（驗收）' if d == days else '（參考）'}" + "；".join(parts))
        say(f"  經濟（走街貨郎，{days} 天）：沒有潮汐 " + _econ_line(off))
        for f in FLAVORS:
            rr = get((f, tag))
            say(f"    {FLAVOR_ZH[f]}：死亡 {st.mean(x['deaths'] for x in rr):.2f}（沒有潮汐 {st.mean(x['deaths'] for x in off):.2f}）；"
                + _econ_line(rr))
    return lines


# ---------------- 換尺重調（2026-12-25 Cody 選 A）：玩家第一次看到／聽到的事 ----------------
SEEN_TUNE = range(9101, 9121)      # 調參批（兩輪 26 組手寫推法在這裡挑）
SEEN_CHECK = range(9201, 9301)     # 驗證批（調參沒碰過）


def _seen_job(args):
    seed, fl, days = args
    if fl == "off":
        sched, par = None, None
    else:
        sched, par = tide.PLAY_FLAVORS[fl]
        par = dict(par, fam=list(tide.PLAY_FAM))
    r = run(seed, days, sched, par, policy="mingle")
    return {"fl": fl, "seed": seed, "daily": r["daily"], "seen": r["seen"], "own": r["seen_own"], "deaths": r["deaths"]}


def seen_rows(seeds, days: int = 120, jobs: int = 4) -> list[dict]:
    args = [(s, f, days) for f in ("off",) + FLAVORS for s in seeds]
    if jobs > 1:
        from multiprocessing import Pool

        with Pool(jobs) as p:
            return p.map(_seen_job, args)
    return [_seen_job(a) for a in args]


def seen_report(tune_rows: list[dict], check_rows: list[dict]) -> list[str]:
    """新尺（玩家第一次知道的衝突與意外，腳本玩家 mingle）與舊尺（世界裡鎮民自己的事）並列：
    總量比沒潮汐、最長幾天沒新事、3 天內三件、波動；單局盲分類（中心用調參批、測驗證批）。"""
    lines = []
    for key, name in (("seen", "新尺：玩家第一次看到／聽到"), ("daily", "舊尺：世界裡鎮民自己的事")):
        lines.append(f"—— {name} ——")
        off = [r for r in check_rows if r["fl"] == "off"]
        base = st.mean(sum(r[key]) for r in off)
        for f in ("off",) + FLAVORS:
            rr = [r for r in check_rows if r["fl"] == f]
            ms = [metrics(r[key]) for r in rr]
            q = [longest_quiet(r[key]) for r in rr]
            tot = st.mean(m["total"] for m in ms)
            band = "" if f == "off" else (f"，總量 {tot / base * 100 - 100:+.1f}%（"
                                          f"{'限制內' if TOTAL_BAND[f][0] <= tot / base <= TOTAL_BAND[f][1] else '超出'}）")
            lines.append(f"  {FLAVOR_ZH.get(f, '沒有潮汐')}：{tot:.1f} 件{band}；最長沒新事平均 {st.mean(q):.1f} 天"
                         f"（最多 {max(q)}）；3 天內三件 {st.mean(m['burst3'] for m in ms):.1f}；fano {st.mean(m['fano'] for m in ms):.2f}；"
                         f"起伏 ac59 {st.mean(m['ac59'] for m in ms):.2f}")
        tr = {f: [metrics(r[key]) for r in tune_rows if r["fl"] == f] for f in FLAVORS}
        te = {f: [metrics(r[key]) for r in check_rows if r["fl"] == f] for f in FLAVORS}
        acc = classify(tr, te)["acc"]
        lines.append("  單局盲分類：" + "、".join(f"{FLAVOR_ZH[f]} {acc[f] * 100:.0f}%" for f in FLAVORS) + "（目標九成）")
    lines.append("死亡（每局）：" + "、".join(f"{FLAVOR_ZH.get(f, '沒有潮汐')} {st.mean(r['deaths'] for r in check_rows if r['fl'] == f):.2f}"
                                         for f in ("off",) + FLAVORS))
    return lines
