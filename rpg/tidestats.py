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


def run(seed: int, days: int = 30, schedule: str | None = None, params: dict | None = None,
        bg: str = "peddler", policy: str = "work", keep_world: bool = False, allow_holdout: bool = False) -> dict:
    from . import econ, market

    prices = []

    def setup(w):
        if schedule:
            tide.attach(w, schedule, **(params or {}))

    seq = []

    def on_day(w):
        t = w.flags.get("_tide")
        if t and t["log"] and t["log"][-1]["day"] == w.day:      # 今天清晨潮汐看到的鎮況與定下的倍率（模仿、篩突變用）
            e = t["log"][-1]
            seq.append((e["obs"], w.day - t["start"], [e["m"][f] for f in ("conflict", "mishap", "bustle")]))
        prices.append((market.meal_price(w), market.medicine_price(w)[0], 1 if market.active_shock(w) else 0))

    r = econ.run(seed, bg, days, policy, setup=setup, on_day=on_day, keep_world=True, allow_holdout=allow_holdout)
    w = r.pop("world")
    start = w.day - days
    daily, wide, deaths, evs = [0] * days, [0] * days, 0, []
    for fid, f in w.facts.items():
        if not f.get("truth", True) or tide._has_player(f):
            continue
        k = f["day"] - start
        if 0 <= k < days:
            if f["type"] in TYPES:
                daily[k] += 1
                evs.append((fid, f))
            if f["type"] in WIDE:
                wide[k] += 1
            elif f["type"] == "death":
                deaths += 1
    people = [n for n in w.npcs.values() if n["status"] != "dead"]
    out = {"seed": seed, "daily": daily, "wide": wide, "deaths": deaths, "broke": r["broke_days"] >= 3,
           "chain": longest_chain(evs), "money": r["money"], "hungry": r["hungry"],
           "npc_money": sum(n["money"] for n in people), "npc_hungry": sum(1 for n in people if n.get("hungry_days", 0) >= 2),
           "npc_broke": sum(1 for n in people if n["money"] < 5),
           "meal": st.mean(p[0] for p in prices) if prices else 0, "med": st.mean(p[1] for p in prices) if prices else 0,
           "shock_days": sum(p[2] for p in prices), "seq": seq}
    if keep_world:
        out["world"] = w
    return out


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


# ================= 第 2 支：訓練小網路，跟手寫推法並排比（Cody 2026-12-25 選 B） =================
# 只推衝突、意外、出門做事頻率（不推鎮外衝擊）；×0.5～×2；總量限制不放寬。
# 種子三批互不重疊：訓練、挑選、最後驗證（最後那批只測一次）；900000 以上不碰。
NET_FAM = ["conflict", "mishap", "bustle"]
TRAIN_SEEDS = range(401, 413)
PICK_SEEDS = range(501, 541)
FINAL_SEEDS = range(5001, 5101)
FLAVORS = ("calm", "classic", "random")
# 挑選時留 3 個百分點的餘裕（限制本身不變：最後驗證照原本的 TOTAL_BAND 判），網路與手寫一律同一套
SAFE_BAND = {f: (lo + 0.03, hi - 0.03) for f, (lo, hi) in TOTAL_BAND.items()}


def _z(per):
    allm = [m for v in per.values() for m in v]
    tmean = st.mean(m["total"] for m in allm) or 1
    vecs = {k: [_norm(m, tmean) for m in v] for k, v in per.items()}
    dim = len(next(iter(vecs.values()))[0])
    mu = [st.mean(x[i] for v in vecs.values() for x in v) for i in range(dim)]
    sd = [st.pstdev([x[i] for v in vecs.values() for x in v]) or 1 for i in range(dim)]
    return {k: [[(x[i] - mu[i]) / sd[i] for i in range(dim)] for x in v] for k, v in vecs.items()}


def _sep(per) -> float:
    """最難分的那一對口味：中心距離除以口味內的散開程度（比猜對幾成平滑，訓練時拿來分高下）。"""
    zs = _z(per)
    cent = {k: [st.mean(x[i] for x in v) for i in range(len(v[0]))] for k, v in zs.items()}
    spread = {k: st.mean(sum((a - b) ** 2 for a, b in zip(x, cent[k])) ** 0.5 for x in v) for k, v in zs.items()}
    best = None
    for a in zs:
        for b in zs:
            if a < b:
                d = sum((x - y) ** 2 for x, y in zip(cent[a], cent[b])) ** 0.5 / ((spread[a] + spread[b]) / 2 or 1)
                best = d if best is None else min(best, d)
    return best or 0.0


def _fit(rows: dict) -> tuple[float, dict, float]:
    per = {f: _per(v) for f, v in rows.items()}
    acc = _cv_acc(per)
    sep = _sep(per)
    return min(acc.values()) + 0.5 * st.mean(acc.values()) + 0.05 * sep, acc, sep


def _live_mutants(net, rows, lam, rng, tries: int = 400):
    """重練第二步：突變後先拿目前這份網路在訓練局裡實際看到的鎮況重算一遍；每一天的倍率都一樣，
    世界就會一模一樣（世界只靠倍率跟網路互動），不必花一整局去跑。回傳（候選, 篩掉幾個）。"""
    from . import tidenet

    seqs = [([(o, k) for o, k, _ in r["seq"]], [m for _, _, m in r["seq"]]) for r in rows]
    whole = all([k for _, k in sq] == list(range(sq[0][1], sq[0][1] + len(sq))) for sq, _ in seqs if sq)
    out, skipped = [], 0
    for _ in range(tries):
        if len(out) >= lam:
            break
        c = tidenet.mutate(net, rng)
        if whole and all(tidenet.rollout(c, sq) == ms for sq, ms in seqs):     # 有漏記的天就不篩（保守）
            skipped += 1
            continue
        out.append(c)
    return out, skipped


def _fit2(rows: dict) -> tuple[float, dict, float]:
    """重練用的分數：多靠「分離」這種連續的分數（24 局的猜對率一局就差 4 個百分點，容易挑到運氣好的）。"""
    per = {f: _per(v) for f, v in rows.items()}
    acc = _cv_acc(per)
    sep = _sep(per)
    return min(acc.values()) + 0.5 * st.mean(acc.values()) + 0.5 * sep, acc, sep


def _pool_runs(specs, days, jobs):
    """specs：[(種子, 排程, 參數)] → 同順序的結果。"""
    args = [(s, days, sch, prm, "peddler") for s, sch, prm in specs]
    if jobs > 1:
        from multiprocessing import Pool

        with Pool(jobs) as p:
            return p.map(_job, args, chunksize=1)
    return [_job(a) for a in args]


def train_nets(gens: int = 8, lam: int = 6, init: int = 10, seeds=TRAIN_SEEDS, days: int = 120, jobs: int = 4,
               out=None, state_path: str | None = None, resume: bool = False, exact: bool = False,
               fit=None) -> dict:
    """演化訓練三份網路。每代每種口味做 lam 個突變（第 0 代是 init 個隨機網路），
    跟另外兩種口味目前最好的一起算分；比目前最好的不差就換上。總量超出限制（含餘裕）或有人破產就淘汰。"""
    import json

    from . import tidenet

    seeds = list(seeds)

    def say(x=""):
        if out:
            print(x, file=out, flush=True)

    rng = tidenet.train_rng("train" + (":resume" if resume else ""))
    base = batch(seeds, days, jobs=jobs)
    bt = st.mean(sum(r["daily"]) for r in base)
    bd = st.mean(r["deaths"] for r in base)
    say(f"訓練種子 {seeds[0]}～{seeds[-1]}（{len(seeds)} 局 × {days} 天）；沒有潮汐 一局 {bt:.1f} 件、死亡 {bd:.2f}")
    say(f"網路 {tidenet.N_IN}→{tidenet.N_HID}→{tidenet.N_OUT}，權重 {tidenet.size(tidenet.blank())} 個（−8～8 的整數）")
    best = {f: tidenet.blank() for f in FLAVORS}
    rows = {f: base for f in FLAVORS}
    hist = {f: [] for f in FLAVORS}
    log = []
    g0 = 0
    if resume:              # 接著上一段訓練：從上一段最好的三份網路往下演化（第 0 代不再撒隨機網路）
        with open(state_path, encoding="utf-8") as fh:
            S = json.load(fh)
        best, hist, log = S["best"], S["hist"], S["log"]
        g0 = 1 + max((e["gen"] for e in log), default=-1)
        res = _pool_runs([(s, "net", {"net": best[f], "fam": NET_FAM}) for f in FLAVORS for s in seeds], days, jobs)
        rows = {f: res[i * len(seeds):(i + 1) * len(seeds)] for i, f in enumerate(FLAVORS)}
        say(f"接著第 {g0} 代往下；目前分數 {(fit or _fit)(rows)[0]:.3f}（" +
            "／".join(f"{(fit or _fit)(rows)[1][k] * 100:.0f}" for k in FLAVORS) + "%）")
    for g in range(g0, g0 + gens):
        for f in FLAVORS:
            if g == 0 and not resume:
                cands = [tidenet.random_net(rng) for _ in range(init)]
            elif exact:
                cands, skipped = _live_mutants(best[f], rows[f], lam, rng)
                if skipped:
                    say(f"  第{g}代 {FLAVOR_ZH[f]}：先篩掉 {skipped} 個在目前這幾局裡改不到任何一天倍率的突變（世界會一模一樣，不必跑）")
            else:
                cands = [(tidenet.mutate_live if resume else tidenet.mutate)(best[f], rng) for _ in range(lam)]
            res = _pool_runs([(s, "net", {"net": c, "fam": NET_FAM}) for c in cands for s in seeds], days, jobs)
            fit = fit or _fit
            cur, cacc, csep = fit(rows)
            pick = None
            lo, hi = SAFE_BAND[f]
            for i, c in enumerate(cands):
                rr = res[i * len(seeds):(i + 1) * len(seeds)]
                ratio = st.mean(sum(r["daily"]) for r in rr) / bt
                broke = sum(r["broke"] for r in rr)
                deaths = st.mean(r["deaths"] for r in rr)
                why = None
                if not lo <= ratio <= hi:
                    why = f"總量 {ratio * 100 - 100:+.0f}% 超出 {lo:.2f}～{hi:.2f}"
                elif broke:
                    why = f"{broke} 局破產"
                trial = dict(rows, **{f: rr})
                sc, acc, sep = fit(trial) if why is None else (None, None, None)
                ent = {"gen": g, "flavor": f, "i": i, "ratio": round(ratio, 3), "deaths": deaths, "broke": broke,
                       "score": sc, "acc": acc, "sep": sep, "out": why}
                log.append(ent)
                say(f"  第{g}代 {FLAVOR_ZH[f]} #{i}：總量 {ratio * 100 - 100:+.0f}%、死亡 {deaths:.2f}、" +
                    (f"淘汰（{why}）" if why else
                     f"分數 {sc:.3f}（" + "／".join(f"{acc[k] * 100:.0f}" for k in FLAVORS) + f"%，分離 {sep:.2f}）"))
                if why is None and (pick is None or sc > pick[0]):
                    pick = (sc, c, rr, acc, sep)
            if pick and pick[0] >= cur:
                best[f], rows[f] = pick[1], pick[2]
                hist[f].append({"gen": g, "net": pick[1], "score": pick[0]})
                say(f"第{g}代 {FLAVOR_ZH[f]}：換上（分數 {cur:.3f} → {pick[0]:.3f}；" +
                    "／".join(f"{pick[3][k] * 100:.0f}" for k in FLAVORS) + "%）")
            else:
                say(f"第{g}代 {FLAVOR_ZH[f]}：沒有比目前好的，留著（分數 {cur:.3f}）")
        if state_path:
            with open(state_path, "w", encoding="utf-8") as fh:
                json.dump({"best": best, "hist": hist, "log": log, "base_total": bt}, fh, ensure_ascii=False)
    return {"best": best, "hist": hist, "log": log}


KIND_ZH = {"hand": "手寫", "imit": "只模仿的網路", "net": "往上練的網路"}


def pick_report(state_path: str, seeds=PICK_SEEDS, days: int = 120, jobs: int = 4, keep: int = 3, out=None,
                weights_path: str | None = None) -> dict:
    """挑選批：網路每種口味拿最後 keep 次換上的版本，手寫推法拿第三輪那六組（只推三類、不推衝擊），
    都用同一批種子、同一套總量限制（含餘裕）挑出最好的組合。"""
    import itertools
    import json

    seeds = list(seeds)

    def say(x=""):
        if out:
            print(x, file=out, flush=True)

    with open(state_path, encoding="utf-8") as fh:
        S = json.load(fh)
    base = batch(seeds, days, jobs=jobs)
    bt = st.mean(sum(r["daily"]) for r in base)
    say(f"挑選種子 {seeds[0]}～{seeds[-1]}（{len(seeds)} 局 × {days} 天）；沒有潮汐 一局 {bt:.1f} 件")
    specs, names = [], []
    for f in FLAVORS:
        for h in S["hist"][f]:                    # 只模仿、沒往上練的那份（gen −1）另外一組，才看得出往上練有沒有用
            if h["gen"] < 0:
                names.append(("imit", f, "只模仿", ("net", {"net": h["net"], "fam": NET_FAM})))
                break
        picked, seen = [], set()
        for h in reversed([h for h in S["hist"][f] if h["gen"] >= 0]):          # 換上時分數相同的多半是改不到世界的突變：每個分數只留最新的一份
            sc = round(h["score"], 4)
            if sc not in seen:
                seen.add(sc)
                picked.append(h)
            if len(picked) >= keep:
                break
        for h in picked:
            names.append(("net", f, f"第{h['gen']}代", ("net", {"net": h["net"], "fam": NET_FAM})))
        for sch, prm in TUNE_CANDIDATES[f]:
            names.append(("hand", f, f"{sch} {prm}", (sch, dict(prm, fam=NET_FAM))))
    for _, _, _, (sch, prm) in names:
        specs += [(s, sch, prm) for s in seeds]
    res = _pool_runs(specs, days, jobs)
    cand = {(k, f): [] for k in KIND_ZH for f in FLAVORS}
    for i, (kind, f, label, sp) in enumerate(names):
        rr = res[i * len(seeds):(i + 1) * len(seeds)]
        ratio = st.mean(sum(r["daily"]) for r in rr) / bt
        lo, hi = SAFE_BAND[f]
        ok = lo <= ratio <= hi and not any(r["broke"] for r in rr)
        say(f"  {KIND_ZH[kind]} {FLAVOR_ZH[f]} {label}：總量 {ratio * 100 - 100:+.0f}%、"
            f"死亡 {st.mean(r['deaths'] for r in rr):.2f}、破產 {sum(r['broke'] for r in rr)}，{'可用' if ok else '淘汰'}")
        if ok:
            cand[(kind, f)].append((label, sp, rr))
    chosen = {}
    for kind in KIND_ZH:
        pools = [cand[(kind, f)] for f in FLAVORS]
        if not any(pools):
            continue
        if not all(pools):
            say(f"{KIND_ZH[kind]}：有口味沒有守得住總量的版本，沒法組合")
            continue
        combos = []
        for combo in itertools.product(*pools):
            acc = _cv_acc({f: _per(c[2]) for f, c in zip(FLAVORS, combo)})
            combos.append((min(acc.values()), st.mean(acc.values()), combo, acc))
        combos.sort(key=lambda t: (-t[0], -t[1]))
        mn, mean, combo, acc = combos[0]
        chosen[kind] = {f: {"label": c[0], "spec": c[1]} for f, c in zip(FLAVORS, combo)}
        say(f"{KIND_ZH[kind]}挑出：" + "；".join(f"{FLAVOR_ZH[f]} {c[0]} 猜對 {acc[f] * 100:.0f}%"
                                                                   for f, c in zip(FLAVORS, combo)))
    wk = "net" if "net" in chosen else "imit"
    if weights_path and wk in chosen:
        with open(weights_path, "w", encoding="utf-8") as fh:
            fh.write('"""潮汐第 2 支訓練出來的三份權重（rpg/tidenet.py 的網路；由 tidestats.pick_report 寫出，不要手改）。"""\n\n')
            fh.write("WEIGHTS = {\n")
            for f in FLAVORS:
                fh.write(f"    {f!r}: {json.dumps(chosen[wk][f]['spec'][1]['net'])},\n")
            fh.write("}\n")
    return chosen


def final_report(chosen: dict, pick_seeds=PICK_SEEDS, seeds=FINAL_SEEDS, days: int = 120, jobs: int = 4,
                 out=None) -> list[str]:
    """最後驗證（這批種子只測一次）：沒有潮汐、手寫三份、網路三份並排；中心用挑選批求。"""
    seeds, pick_seeds = list(seeds), list(pick_seeds)
    lines = []

    def say(x=""):
        lines.append(x)
        if out:
            print(x, file=out, flush=True)

    kinds = [k for k in KIND_ZH if k in chosen]
    specs = [(s, None, None) for s in seeds]
    for k in kinds:
        for f in FLAVORS:
            sch, prm = chosen[k][f]["spec"]
            specs += [(s, sch, prm) for s in seeds] + [(s, sch, prm) for s in pick_seeds]
    res = _pool_runs(specs, days, jobs)
    n, m = len(seeds), len(pick_seeds)
    off = res[:n]
    val, trn = {}, {}
    i = n
    for k in kinds:
        for f in FLAVORS:
            val[(k, f)] = res[i:i + n]
            trn[(k, f)] = res[i + n:i + n + m]
            i += n + m
    say(f"最後驗證：種子 {seeds[0]}～{seeds[-1]}（{n} 局，只測這一次）；分類中心用挑選批 {pick_seeds[0]}～{pick_seeds[-1]}")
    for k in kinds:
        say(f"  {KIND_ZH[k]}：" + "；".join(f"{FLAVOR_ZH[f]} {chosen[k][f]['label']}" for f in FLAVORS))
    for d in (days, 60, 30):
        say(f"\n【{d} 天】" + ("（驗收）" if d == days else "（參考：同一局的前段）"))
        offc = _cut(off, d)
        for key, name in (("daily", "舊指標（衝突＋意外）"), ("wide", "新指標（連日常事）")):
            b = summarize(offc, key)
            bm = b["total"]["mean"]
            say(f"  {name}，沒有潮汐：total {_fmt(b, 'total')}")
            for k in kinds:
                tr = {f: _per(_cut(trn[(k, f)], d), key) for f in FLAVORS}
                te = {f: _per(_cut(val[(k, f)], d), key) for f in FLAVORS}
                r = classify(tr, te)
                parts = []
                for f in FLAVORS:
                    s = summarize(_cut(val[(k, f)], d), key)
                    ratio = s["total"]["mean"] / bm
                    lo, hi = TOTAL_BAND[f]
                    parts.append(f"{FLAVOR_ZH[f]} 猜對 {r['acc'][f] * 100:.0f}%、總量 {ratio * 100 - 100:+.0f}%"
                                 f"（{'限制內' if lo <= ratio <= hi else '超出'}）")
                say(f"    {KIND_ZH[k]}：" + "；".join(parts))
                if d == days and key == "daily":
                    for f in FLAVORS:
                        s = summarize(val[(k, f)])
                        say(f"      {FLAVOR_ZH[f]}：" + "、".join(f"{x} {_fmt(s, x)}" for x in ("total",) + SHAPE))
    say("\n—— 120 天：死亡、最長一串、經濟（走街貨郎） ——")
    say(f"  沒有潮汐：死亡 {st.mean(r['deaths'] for r in off):.2f}、最長一串 {_fmt(summarize(off), 'chain')}")
    say("    " + _econ_line(off))
    for k in kinds:
        for f in FLAVORS:
            rr = val[(k, f)]
            say(f"  {KIND_ZH[k]} {FLAVOR_ZH[f]}：死亡 {st.mean(r['deaths'] for r in rr):.2f}、"
                f"最長一串 {_fmt(summarize(rr), 'chain')}")
            say("    " + _econ_line(rr))
    return lines


# ================= 網路重練一次（Cody 2026-12-25 選 A）：先模仿手寫，再往上練 =================
TRAIN2_SEEDS = range(421, 445)        # 24 局：模仿的資料、往上練的打分
PICK2_SEEDS = range(601, 641)         # 挑選
FINAL2_SEEDS = range(7001, 7101)      # 最後驗證（只測一次）
TEACHER = {"calm": ("space", {"gap": 2, "low": 4, "high": 10}),        # 上一輪在挑選批挑出的手寫推法
           "classic": ("wave", {"period": 8, "hot": 10, "cold": 6}),
           "random": ("switch", {"p_hot": 2, "hold": 2, "cold": 6})}


def _imitate_job(args):
    from . import tidenet

    f, i, fit, test, steps, start = args
    if start is None and i > 0:                # 第 0 個起點從全零開始，其他從不同的隨機權重開始
        start = tidenet.random_net(tidenet.train_rng(f"imitate-start:{f}:{i}"))
    net = tidenet.imitate(fit, steps, tag=f"imitate:{f}:{i}", start=start)
    e, same = tidenet.imitation_loss(net, test)
    nd = sum(len(t) for _, t in test)
    fe, _ = tidenet.imitation_loss(net, fit)
    return f, i, net, same / nd, e / nd / 3, fe


def imitate_report(seeds=TRAIN2_SEEDS, days: int = 120, jobs: int = 4, steps: int = 6000, out=None,
                   state_path: str | None = None, starts: int = 4) -> dict:
    """在訓練種子上跑手寫推法、記下每天的鎮況與倍率；前一半局拿來學、後一半只拿來看像不像。
    每種口味試 starts 個起點，每個都報，挑最像的；「學像」的標準在 tidenet.LEARNED_SAME／LEARNED_DIFF（跑之前寫定）。"""
    import json

    from . import tidenet

    seeds = list(seeds)

    def say(x=""):
        if out:
            print(x, file=out, flush=True)

    specs = [(s, sch, dict(prm, fam=NET_FAM)) for f in FLAVORS for sch, prm in [TEACHER[f]] for s in seeds]
    res = _pool_runs(specs, days, jobs)
    data = {}
    for i, f in enumerate(FLAVORS):
        rr = res[i * len(seeds):(i + 1) * len(seeds)]
        data[f] = [([(o, k) for o, k, _ in r["seq"]], [m for _, _, m in r["seq"]]) for r in rr]
    half = len(seeds) // 2
    say("模仿：老師＝手寫推法 " + "；".join(f"{FLAVOR_ZH[f]} {TEACHER[f][0]} {TEACHER[f][1]}" for f in FLAVORS))
    say(f"網路 {tidenet.N_IN}→{tidenet.N_HID}→{tidenet.N_OUT}（輸入多了「第幾天除以 8 的餘數」）；資料：訓練種子 "
        f"{seeds[0]}～{seeds[-1]} 各 {days} 天，前 {half} 局拿來學、後 {len(seeds) - half} 局只拿來看像不像；每個起點爬 {steps} 步")
    say(f"學像的標準（跑之前寫定）：沒學過的局裡三類倍率都一模一樣的天數 ≥ {tidenet.LEARNED_SAME * 100:.0f}%，"
        f"且平均每天每類差 ≤ {tidenet.LEARNED_DIFF} 格")
    args = [(f, i, data[f][:half], data[f][half:], steps, None) for f in FLAVORS for i in range(starts)]
    if jobs > 1:
        from multiprocessing import Pool

        with Pool(jobs) as p:
            got = p.map(_imitate_job, args, chunksize=1)
    else:
        got = [_imitate_job(a) for a in args]
    nets, ok_all = {}, True
    for f in FLAVORS:
        mine = [g for g in got if g[0] == f]
        for _, i, net, same, diff, _fe in mine:
            ok = same >= tidenet.LEARNED_SAME and diff <= tidenet.LEARNED_DIFF
            say(f"  {FLAVOR_ZH[f]} 起點 {i}（{'全零' if i == 0 else '隨機權重'}）：一模一樣 {same * 100:.0f}%、每天差 {diff:.2f} 格 → "
                f"{'學像' if ok else '沒學像'}")
        best = min(mine, key=lambda g: g[5])        # 挑起點只看學的那一半局（不偷看拿來檢查的那一半）
        ok = best[3] >= tidenet.LEARNED_SAME and best[4] <= tidenet.LEARNED_DIFF
        ok_all &= ok
        nets[f] = best[2]
        say(f"【{FLAVOR_ZH[f]}】挑起點 {best[1]}：{best[3] * 100:.0f}%、{best[4]:.2f} 格，{'學像' if ok else '沒學像'}")
    say("三種都學像，可以往上練" if ok_all else "有口味沒學像：照範圍停下")
    if state_path:
        with open(state_path, "w", encoding="utf-8") as fh:
            json.dump({"best": nets, "hist": {f: [{"gen": -1, "net": nets[f], "score": 0}] for f in FLAVORS}, "log": [],
                       "imitated": True, "learned": ok_all}, fh, ensure_ascii=False)
    return {"nets": nets, "learned": ok_all}


# ---------------- 平靜為什麼死人變多（只查，不改遊戲行為） ----------------
def _death_job(args):
    from . import econ

    seed, days, sched, params = args
    acc = {"no_med": 0, "sick_days": 0, "bed_days": 0}

    def setup(w):
        if sched:
            tide.attach(w, sched, **params)

    def on_day(w):
        for n in w.npcs.values():
            if n["status"] != "normal":
                continue
            if n.get("bedridden"):
                acc["bed_days"] += 1
                if n["medicine_days"] <= 0:
                    acc["no_med"] += 1
            elif n["condition"] == "ill":
                acc["sick_days"] += 1
                if n["medicine_days"] <= 0:
                    acc["no_med"] += 1

    r = econ.run(seed, "peddler", days, "work", setup=setup, on_day=on_day, keep_world=True)
    w = r["world"]
    start = w.day - days
    causes, types = {}, {}
    for f in w.facts.values():
        if not f.get("truth", True) or tide._has_player(f) or not 0 <= f["day"] - start < days:
            continue
        types[f["type"]] = types.get(f["type"], 0) + 1
        if f["type"] == "death":
            c = (f.get("data") or {}).get("cause_text", "?")
            causes[c] = causes.get(c, 0) + 1
    return {"seed": seed, "causes": causes, "types": types, **acc}


def deaths_report(seeds=range(5001, 5101), days: int = 120, jobs: int = 4, out=None) -> list[str]:
    """平靜（手寫 space）死人變多的原因：照死因分、看送藥與斷藥的人日，再把推力拆開（只推出門頻率／只推衝突意外）。
    這批種子是上一輪的最後驗證批，這裡只拿來查原因，不拿來驗收。"""
    lines = []

    def say(x=""):
        lines.append(x)
        if out:
            print(x, file=out, flush=True)

    seeds = list(seeds)
    sch, prm = TEACHER["calm"]
    cfgs = [("沒有潮汐", None, None), ("平靜（三類都推）", sch, dict(prm, fam=NET_FAM)),
            ("平靜只推出門頻率", sch, dict(prm, fam=["bustle"])),
            ("平靜只推衝突與意外", sch, dict(prm, fam=["conflict", "mishap"]))]
    args = [(s, days, c[1], c[2]) for c in cfgs for s in seeds]
    if jobs > 1:
        from multiprocessing import Pool

        with Pool(jobs) as p:
            res = p.map(_death_job, args, chunksize=1)
    else:
        res = [_death_job(a) for a in args]
    n = len(seeds)
    say(f"平靜死人變多：種子 {seeds[0]}～{seeds[-1]}（{n} 局 × {days} 天，走街貨郎；只查原因）")
    keys = ("medicine", "help_money", "loan", "theft", "fight", "quarrel", "collapse")
    for i, (name, _, _) in enumerate(cfgs):
        rr = res[i * n:(i + 1) * n]
        causes = {}
        for r in rr:
            for c, k in r["causes"].items():
                causes[c] = causes.get(c, 0) + k
        say(f"\n【{name}】死亡每局 {sum(sum(r['causes'].values()) for r in rr) / n:.2f}；死因（{n} 局合計）：" +
            "、".join(f"{c} {k}" for c, k in sorted(causes.items(), key=lambda t: -t[1])))
        say("  每局：" + "、".join(f"{k} {st.mean(r['types'].get(k, 0) for r in rr):.1f}" for k in keys) +
            f"；臥病人日 {st.mean(r['bed_days'] for r in rr):.1f}、急病人日 {st.mean(r['sick_days'] for r in rr):.1f}、"
            f"病著卻沒藥的人日 {st.mean(r['no_med'] for r in rr):.1f}")
        if i:
            base = res[:n]
            more = sum(1 for a, b in zip(base, rr) if sum(b["causes"].values()) > sum(a["causes"].values()))
            less = sum(1 for a, b in zip(base, rr) if sum(b["causes"].values()) < sum(a["causes"].values()))
            say(f"  跟沒有潮汐同一局比：死得多的局 {more}、死得少的局 {less}")
    return lines
