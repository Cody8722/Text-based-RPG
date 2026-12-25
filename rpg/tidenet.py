"""潮汐第 2 支：整數小網路（Cody 2026-12-25 選 B「直接訓練網路，看讀鎮上狀態能不能贏過手寫的」）。

網路只做一件事：每天清晨讀鎮況（`tide.observe`，不讀玩家）＋自己的四格記憶，算出今天三類的倍率
（衝突、意外、出門做事的頻率；鎮外衝擊不推）和明天的記憶。整數運算、不擲骰、不碰 `world.rng`：
同種子、同輸入一定一樣。權重是 −8～8 的整數，存在 `flags["_tide"]["params"]["net"]`（進存檔）。

遊戲裡照樣關著：只有量測工具 `rpg/tidestats.py`（開發者指令 `python -m rpg.cli tide ...`）會掛上，玩家選不到。

訓練（`train`）是演化法（不用梯度）：每代對每種口味各做幾個突變，模擬整局，
分數＝三種口味的單局盲分類（訓練批內交叉驗證），總量超出限制、有人破產就淘汰；日誌記每代的分數、總量、淘汰原因。
"""

from __future__ import annotations

import hashlib
import random as _random

from . import tide

FAM = ["conflict", "mishap", "bustle"]          # 推的三類（鎮外衝擊不推：第三輪量過，推不推只差 2～4 點）
INPUTS = ("c3", "c7", "m7", "stress", "sick", "overdue", "shock", "prosper", "quiet", "noise", "phase", "phase8")
N_IN = len(INPUTS) + 4                          # ＋四格記憶
N_HID = 8
N_OUT = len(FAM) + 4                            # 三個倍率（相對 ×1 的格數）＋明天的四格記憶
WMAX = 8
HB = 4                                          # 隱藏層偏置的倍數（偏置 −8～8 → −32～32）


def blank() -> dict:
    """全零的網路：每天都是 ×1。"""
    return {"w1": [[0] * N_IN for _ in range(N_HID)], "b1": [0] * N_HID,
            "w2": [[0] * N_HID for _ in range(N_OUT)], "b2": [0] * N_OUT}


def size(net: dict) -> int:
    return N_HID * N_IN + N_HID + N_OUT * N_HID + N_OUT


def inputs(obs: dict, mem: list, day_k: int) -> list[int]:
    o = dict(obs, phase=day_k % 16, phase8=day_k % 8)   # 第幾天除以 16、除以 8 的餘數（Cody 2026-12-25 選 A 補上 8）
    return [int(o[k]) for k in INPUTS] + [int(m) for m in mem]


def forward(net: dict, x: list[int]) -> tuple[list[int], list[int]]:
    """整數前饋（重練版）：隱藏層夾在 0～15；輸出前三個是倍率格數（8＝×1，夾在 4～16），後四個是記憶（0～15）。"""
    h = []
    for row, b in zip(net["w1"], net["b1"]):
        s = sum(a * v for a, v in zip(row, x)) + b * HB
        h.append(max(0, min(15, s)))          # 隱藏層不縮：一格輸入就能翻過門檻（模仿「安靜幾天以上」這種分界要夠陡）
    out = []
    for row, b in zip(net["w2"], net["b2"]):
        out.append((sum(a * v for a, v in zip(row, h)) + b * 4) >> 3)
    mults = [max(tide.LO, min(tide.HI, tide.STEP + o)) for o in out[:len(FAM)]]
    mem = [max(0, min(15, o)) for o in out[len(FAM):]]
    return mults, mem


def s_net(w, st, obs):
    """排程「net」：照網路推。權重在 params["net"]，或 params["flavor"] 取訓練好的那份。"""
    p = st["params"]
    net = p.get("net")
    if net is None:
        from .tide_weights import WEIGHTS

        net = WEIGHTS[p["flavor"]]
    mults, mem = forward(net, inputs(obs, st["mem"], w.day - st["start"]))
    st["mem"] = mem
    return dict(zip(FAM, mults))


# ---------------- 演化 ----------------
def _flat(net):
    return [("w1", i, j) for i in range(N_HID) for j in range(N_IN)] + [("b1", i, None) for i in range(N_HID)] + \
        [("w2", i, j) for i in range(N_OUT) for j in range(N_HID)] + [("b2", i, None) for i in range(N_OUT)]


def _get(net, k):
    a, i, j = k
    return net[a][i] if j is None else net[a][i][j]


def _set(net, k, v):
    a, i, j = k
    v = max(-WMAX, min(WMAX, v))
    if j is None:
        net[a][i] = v
    else:
        net[a][i][j] = v


def copy(net):
    return {"w1": [list(r) for r in net["w1"]], "b1": list(net["b1"]), "w2": [list(r) for r in net["w2"]],
            "b2": list(net["b2"])}


def random_net(rng) -> dict:
    net = blank()
    for k in _flat(net):
        if rng.random() < 0.3:
            _set(net, k, rng.randint(-4, 4))
    return net


def mutate(net, rng, n=None) -> dict:
    out = copy(net)
    keys = _flat(out)
    for _ in range(n or rng.randint(1, 6)):
        k = rng.choice(keys)
        _set(out, k, _get(out, k) + rng.choice((-3, -2, -1, 1, 2, 3)))
    return out


def _probe():
    r = _random.Random(20261225)
    return [[r.randint(0, 15) for _ in range(N_IN)] for _ in range(300)]


PROBE = _probe()


def differs(a: dict, b: dict) -> bool:
    """兩份網路在一組固定的輸入上算出來的東西有沒有不一樣（一樣的突變不必花一整局去跑）。"""
    return any(forward(a, x) != forward(b, x) for x in PROBE)


def mutate_live(net, rng, tries: int = 50) -> dict:
    """突變到真的改變輸出為止（最多試 tries 次）。"""
    for _ in range(tries):
        out = mutate(net, rng)
        if differs(out, net):
            return out
    return out


def train_rng(tag: str) -> _random.Random:
    """訓練自己的亂數（只用在產生候選權重，跟世界無關）。"""
    return _random.Random(int(hashlib.sha256(f"tidenet:{tag}".encode()).hexdigest()[:12], 16))


# ---------------- 模仿手寫推法（重練第一步：先學會手寫已經會的，再往上練） ----------------
def rollout(net: dict, seq: list) -> list[list[int]]:
    """seq：[(鎮況, 第幾天)]，照順序跑網路（記憶自己往下帶），回傳每天三類的格數。"""
    mem = [0, 0, 0, 0]
    out = []
    for obs, k in seq:
        m, mem = forward(net, inputs(obs, mem, k))
        out.append(m)
    return out


def imitation_loss(net: dict, data: list) -> tuple[int, int]:
    """data：[(seq, 手寫每天的格數)]。回傳（差的格數總和, 三類都一模一樣的天數）。"""
    err = same = 0
    for seq, target in data:
        for m, t in zip(rollout(net, seq), target):
            d = sum(abs(a - b) for a, b in zip(m, t))
            err += d
            same += d == 0
    return err, same


# 「學像」的標準（2026-12-25，跑之前寫定）：沒學過的那一半局裡，三類倍率都跟手寫一模一樣的天數 ≥ 90%，
# 而且平均每天每類差 ≤ 0.25 格（×0.03）。三種口味都要過；多試幾個起點還是過不了就停下回報。
LEARNED_SAME = 0.90
LEARNED_DIFF = 0.25


def imitate(data: list, steps: int = 4000, tag: str = "imitate", start: dict | None = None, log=None) -> dict:
    """爬山法：一次改幾個權重，差的格數不變大就留下。只用記下來的鎮況重跑網路，不跑世界，很快。"""
    rng = train_rng(tag)
    best = copy(start) if start else blank()
    be, bs = imitation_loss(best, data)
    for i in range(steps):
        cand = mutate(best, rng, rng.randint(1, 3))
        e, s = imitation_loss(cand, data)
        if e <= be:
            best, be, bs = cand, e, s
        if log and i % 500 == 0:
            log(i, be, bs)
    return best
