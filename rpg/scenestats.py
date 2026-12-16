"""能碰上的場面有多少（開發工具，不會劇透：只印數字）。

用腳本玩家在很多個 seed 上跑幾十天，數兩件事：
- 世界裡各種「當街發生、旁人看得到」的事一共發生幾次（不管玩家在不在）；
- 其中有幾次玩家剛好在場、親眼看到（世界開了分岔讓玩家決定插不插手，或玩家是目擊者）。

  python -m rpg.cli scenes --seeds 40 --days 60                 # 預設：老實做活的腳本玩家（econ 的 work）
  python -m rpg.cli scenes --seeds 40 --days 60 --policy wander  # 白天在鎮上隨意走動、停留

腳本玩家只能從 `available_actions` 挑 id，碰上分岔一律旁觀（不改變事情的走向）。
"""

from __future__ import annotations

import random
from collections import Counter

# 當街發生、旁人看得到的事（事實類型）
SCENE_TYPES = ("fight", "debt_threat", "debt_beating", "theft", "caught_stealing",
               "quarrel", "thief_run", "collapse")
WATCH = ("pend:watch", "pend:silent", "pend:let_go", "pend:pass", "pend:ignore", "pend:leave",
         "pend:refuse", "pend:decline")


def choose_wander(w, state: dict, rng: random.Random) -> str:
    from . import econ
    from . import player as P
    from .content.locations import NIGHT_PERIODS

    if w.pending or P.jailed(w) or w.player.get("talking_to") or w.period in NIGHT_PERIODS:
        return econ.choose(w, "frugal", state)
    ids = [a["id"] for a in P.available_actions(w)]
    for k in ("eat", "alms_gruel"):
        if k in ids:
            return k
    moves = [i for i in ids if i.startswith("move:")]
    if moves and rng.random() < 0.3:
        return rng.choice(moves)
    return "wait"


def choose_haunt(w, state: dict) -> str:
    """白天待在市集、傍晚到入夜待在酒館（熱鬧的地方），夜裡睡廟裡。"""
    from . import econ
    from . import player as P
    from .content.locations import NIGHT_PERIODS

    if w.pending or P.jailed(w) or w.player.get("talking_to") or w.period == 5:
        return econ.choose(w, "frugal", state)
    ids = [a["id"] for a in P.available_actions(w)]
    for k in ("eat", "alms_gruel"):
        if k in ids:
            return k
    target = "tavern" if w.period in (3, 4) else "market"
    if w.player["location"] == target:
        return "wait"
    nxt = econ.path_step(w, w.player["location"], target)
    return f"move:{nxt}" if nxt and f"move:{nxt}" in ids else "wait"


def run(seed: int, background: str, days: int = 60, policy: str = "work") -> dict:
    from . import econ
    from . import player as P
    from .world import new_world

    w = new_world(seed, background, ())
    start = w.day
    state: dict = {}
    rng = random.Random(seed * 7 + 1)
    pend = Counter()
    last_pending = None
    steps = 0
    first_fact = w.fact_seq + 1
    while w.day - start < days and steps < days * 150:
        steps += 1
        if w.pending is not None and w.pending is not last_pending:
            pend[w.pending["kind"] + (":" + w.pending["mode"] if w.pending.get("mode") else "")] += 1
            last_pending = w.pending
        if w.pending:
            ids = [a["id"] for a in P.available_actions(w)]
            aid = next((x for x in WATCH if x in ids), ids[-1] if ids else "wait")
        elif policy == "haunt":
            aid = choose_haunt(w, state)
        elif policy == "wander":
            aid = choose_wander(w, state, rng)
        else:
            aid = econ.choose(w, policy, state)
        try:
            P.perform(w, aid)
        except P.ActionError:
            P.perform(w, "wait")
    world = Counter()
    seen = Counter()
    for i in range(first_fact, w.fact_seq + 1):
        f = w.facts.get(f"f{i}")
        if not f or not f["truth"] or f["type"] not in SCENE_TYPES:
            continue
        t = "thief_run" if f["data"].get("ran") else f["type"]     # 扒手被喊破、拔腿就跑（攔下或跑掉）
        world[t] += 1
        k = w.player["knows"].get(f["id"])
        if k and k["src"] == "witness":
            seen[t] += 1
    return {"world": world, "seen": seen, "pending": pend, "w": w, "first_fact": first_fact}


def report(seeds: int = 40, days: int = 60, policy: str = "work", background: str = "drifter",
           first_seed: int = 1) -> dict:
    world, seen, pend = Counter(), Counter(), Counter()
    games_with_pending = 0
    for s in range(first_seed, first_seed + seeds):
        r = run(s, background, days, policy)
        world.update(r["world"])
        seen.update(r["seen"])
        pend.update(r["pending"])
        games_with_pending += 1 if r["pending"] else 0
    return {"world": world, "seen": seen, "pending": pend, "games_with_pending": games_with_pending, "n": seeds}
