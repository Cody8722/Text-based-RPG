"""保留給人工試玩的種子區間（驗證集）。

為了不讓修正「只對 playcheck 抓的那幾個種子有效」，種子 ≥ HOLDOUT_MIN 的整段保留下來，
只在人工試玩時用（網頁或 HTTP API 的 /api/new 帶 seed、除錯開局，這些路徑照常可用）。
自動工具一律不碰這一段：

- `python -m rpg.cli playcheck`、`python -m rpg.cli econ` 碰到保留區間的種子直接拒絕，
  除非明確加上 `--holdout`（只給人工試玩那一方用，修 bug 時不要加）。
- 單元測試：`tests/support.py` 一載入就 `arm()`，之後任何 `new_world` 拿到保留區間的種子都會失敗；
  `tests/test_holdout.py` 另外掃過所有測試檔，確定沒有寫死保留區間的種子。
- 沒指定種子的開局從 1～HOLDOUT_MIN−1 抽（`random_seed`），所以隨機開局不會落進保留區間。

真正用來試玩的是哪幾個種子不進存放庫；程式只需要知道整段區間。
這是工具層的限制：世界規則、擲骰、存檔都不看這個模組。
"""

from __future__ import annotations

import random
from contextlib import contextmanager

HOLDOUT_MIN = 900000
FLAG = "--holdout"

_armed = False


class HoldoutSeedError(ValueError):
    """自動工具拿到保留給人工試玩的種子。"""


def is_holdout(seed) -> bool:
    return isinstance(seed, int) and not isinstance(seed, bool) and seed >= HOLDOUT_MIN


def why(tool: str, seeds) -> str:
    hit = sorted({s for s in seeds if is_holdout(s)})
    show = f"{hit[0]}" if len(hit) == 1 else f"{hit[0]}～{hit[-1]} 等 {len(hit)} 個"
    return (f"{tool}：種子 {show} 在保留區間（≥ {HOLDOUT_MIN}）。這一段只留給人工試玩當驗證集，"
            f"自動檢查與修 bug 時不用它；要改用 {HOLDOUT_MIN} 以下的種子。"
            f"確定是人工試玩要用，才加 {FLAG}。")


def refuse(tool: str, seeds, allow: bool = False) -> None:
    """seeds 裡有保留區間的種子、又沒有明確允許，就丟 HoldoutSeedError。"""
    seeds = list(seeds)
    if not allow and any(is_holdout(s) for s in seeds):
        raise HoldoutSeedError(why(tool, seeds))


def random_seed() -> int:
    """沒指定種子時的隨機種子：落在保留區間以外。"""
    return random.SystemRandom().randint(1, HOLDOUT_MIN - 1)


def arm(on: bool = True) -> None:
    """單元測試用：開了之後，new_world 拿到保留區間的種子就失敗。"""
    global _armed
    _armed = on


def armed() -> bool:
    return _armed


def guard_world(seed) -> None:
    if _armed and is_holdout(seed):
        raise HoldoutSeedError(why("單元測試", [seed]))


@contextmanager
def allowed():
    """測試裡要驗證「人工試玩的路徑能用保留種子」時，暫時解除。"""
    global _armed
    old, _armed = _armed, False
    try:
        yield
    finally:
        _armed = old
