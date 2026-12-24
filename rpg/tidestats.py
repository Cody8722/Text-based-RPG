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


def run(seed: int, days: int = 30, schedule: str | None = None, params: dict | None = None,
        bg: str = "peddler", policy: str = "work", keep_world: bool = False, allow_holdout: bool = False) -> dict:
    from . import econ, holdout, player as P
    from .world import new_world

    holdout.refuse("tide", [seed], allow_holdout)
    w = new_world(seed, bg)
    start = w.day
    if schedule:
        tide.attach(w, schedule, **(params or {}))
    state, steps = {}, 0
    while w.day < start + days and steps < days * 150:
        steps += 1
        try:
            P.perform(w, econ.choose(w, policy, state))
        except P.ActionError:
            P.perform(w, "wait")
    daily = [0] * days
    deaths = 0
    for f in w.facts.values():
        if not f.get("truth", True) or tide._has_player(f):
            continue
        k = f["day"] - start
        if 0 <= k < days:
            if f["type"] in TYPES:
                daily[k] += 1
            elif f["type"] == "death":
                deaths += 1
    out = {"seed": seed, "daily": daily, "deaths": deaths, "broke": w.player["money"] < 0}
    if keep_world:
        out["world"] = w
    return out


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
    seed, days, sched, params = args
    r = run(seed, days, sched, params)
    return {"seed": seed, "daily": r["daily"], "deaths": r["deaths"], "broke": r["broke"]}


def batch(seeds, days, sched=None, params=None, jobs=1):
    args = [(s, days, sched, params) for s in seeds]
    if jobs > 1:
        from multiprocessing import Pool

        with Pool(jobs) as p:
            return p.map(_job, args)
    return [_job(a) for a in args]


def summarize(rows) -> dict:
    ms = [metrics(r["daily"]) for r in rows]
    keys = ms[0].keys()
    out = {k: {"mean": st.mean(m[k] for m in ms), "min": min(m[k] for m in ms), "max": max(m[k] for m in ms),
               "p10": sorted(m[k] for m in ms)[len(ms) // 10], "p50": st.median(m[k] for m in ms),
               "p90": sorted(m[k] for m in ms)[len(ms) * 9 // 10]} for k in keys}
    out["deaths"] = st.mean(r["deaths"] for r in rows)
    out["_per"] = ms
    return out


# ---------------- 單局盲分類（最近中心法；指標先標準化，總量先拿掉） ----------------
SHAPE = ("gap", "burst3", "fano", "B", "ac59", "ac310", "rise", "rest")


def _norm(m, total_mean):
    k = total_mean / m["total"] if m["total"] else 1.0     # 拿掉多寡：gap、burst3 照總量換算
    return [m["gap"] / k if k else m["gap"], m["burst3"] * k, m["fano"], m["B"], m["ac59"], m["ac310"], m["rise"], m["rest"]]


def classify(train: dict[str, list[dict]], test: dict[str, list[dict]]) -> dict:
    """train／test：{口味: [每局指標]}。回傳每個口味猜對幾成與混淆表。"""
    allm = [m for v in train.values() for m in v]
    tmean = st.mean(m["total"] for m in allm) or 1
    vecs = {k: [_norm(m, tmean) for m in v] for k, v in train.items()}
    dim = len(SHAPE)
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
            hooks = "、".join(f"{h} {c[0]}次 {c[1] / max(1, c[0]):.2f}→{c[2] / max(1, c[0]):.2f}" + (f"（超上限{c[3]}）" if c[3] else "")
                              for h, c in sorted(e["n"].items()))
            lines.append(f"  第{k + 1:2d}天 衝突×{m['conflict'] / 8:.3g} 意外×{m['mishap'] / 8:.3g} 記憶{e['mem']} 鎮況{e['obs']} "
                         f"｜{hooks or '沒擲'}｜出事 {n}")
        else:
            lines.append(f"  第{k + 1:2d}天 出事 {n}")
    lines.append("指標：" + "、".join(f"{k} {v:.2f}" for k, v in metrics(r["daily"]).items()))
    return lines
