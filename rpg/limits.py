"""身分限制：一個人的年紀與身體狀況，決定哪些事他根本做不來、哪些事他很少做。

這是規則層的限制，不是措辭：
- 做不來的（ABILITY_BARRED）：交情再深，臥床的人也沒辦法請你到家裡吃飯、讓你賒帳、出面替你作保；
  八九歲的孩子也一樣。`bonds.can` 讀這張表。這些是「有沒有這個選項」，不是擲骰的機率，所以不牴觸 3～97% 的原則。
- 很少做的（BEHAVIOR_SCALE）：孩子也會發脾氣、也可能溜進賭坊，只是份量很小——權重乘上係數，不是零，
  真的輪到時照樣擲骰（`world.roll` 夾在 3～97%）。
- 打架（CHILD_STRENGTH）：孩子跟大人動手，力氣差一大截；就算一時佔了上風，也只是掙脫跑掉，打不傷大人。

身分從人物定義讀（`content/npcs.py` 的 `child`、`bedridden`），世界狀態裡的 `bedridden` 為準（病好了就不算）。
不在世界狀態裡另存欄位，所以不用動存檔版本。
"""

from __future__ import annotations

from .content.npcs import NPCS

ABILITY_BARRED = {
    "child": {"invite", "credit", "vouch"},
    "bedridden": {"invite", "credit", "vouch"},
}

BEHAVIOR_SCALE = {
    "child": {"drink": 0.1, "gamble": 0.1, "fight": 0.1, "bribe": 0.05},
}

CHILD_STRENGTH = -5      # 孩子跟大人比力氣，先扣這麼多（strength 大約 6～14）


def is_child(w, nid: str) -> bool:
    n = w.npcs.get(nid) if nid in getattr(w, "npcs", {}) else None
    if n is None:
        return False
    return bool(n.get("child") or NPCS.get(nid, {}).get("child"))


def is_bedridden(w, nid: str) -> bool:
    n = w.npcs.get(nid)
    return bool(n and n.get("bedridden"))


def kinds(w, nid: str) -> list[str]:
    out = []
    if is_child(w, nid):
        out.append("child")
    if is_bedridden(w, nid):
        out.append("bedridden")
    return out


def barred(w, nid: str, ability: str) -> bool:
    return any(ability in ABILITY_BARRED.get(k, ()) for k in kinds(w, nid))


def behavior_scale(w, nid: str, behavior: str) -> float:
    s = 1.0
    for k in kinds(w, nid):
        s *= BEHAVIOR_SCALE.get(k, {}).get(behavior, 1.0)
    return s


def overpowers(w, winner: str, loser: str) -> bool:
    """這一架贏的人能不能真的把對方打傷：孩子打不傷大人（佔了上風也只是掙脫跑掉）。"""
    return not (is_child(w, winner) and not is_child(w, loser))
