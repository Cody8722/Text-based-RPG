"""身分限制：一個人的年紀與身體狀況，決定哪些事他根本做不來、哪些事他很少做。

這是規則層的限制，不是措辭：
- 做不來的（ABILITY_BARRED）：交情再深，臥床的人也沒辦法請你到家裡吃飯、讓你賒帳、出面替你作保；
  八九歲的孩子也一樣。`bonds.can` 讀這張表。這些是「有沒有這個選項」，不是擲骰的機率，所以不牴觸「人不會百分之百」的原則。
- 很少做的（BEHAVIOR_SCALE）：孩子也會發脾氣、也可能溜進賭坊，只是份量很小——權重乘上係數，不是零，
  真的輪到時照樣擲骰（`world.roll`，照那件事的性質夾範圍）。
- 打架（CHILD_STRENGTH、CHILD_HURT_PCT）：孩子跟大人動手，力氣差一大截；就算一時佔了上風，多半也只是掙脫跑掉，
  真把大人打傷要再擲一次骰（機率很低，但不是零；2026-12 Cody 選 B：不寫死）。
- 借錢給人（CHILD_LEND_SCALE）：孩子也可能把攢下的錢借給人，肯不肯的那一骰乘上小係數（日常選擇那一類，夾在 5～95%，不是零）。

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

CHILD_STRENGTH = -3      # 孩子跟大人比力氣，先扣這麼多（strength 大約 6～14）；-5 時 300 局一次都打不贏，等於寫死
CHILD_HURT_PCT = 10      # 孩子佔了上風時，真把大人打傷的機率（%）；其餘是掙脫跑掉
CHILD_LEND_SCALE = 0.1   # 孩子肯借錢給人的那一骰，乘上這個係數（日常選擇那一類，world.roll 仍夾在 5～95%）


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


def long_shot_fight(w, winner: str, loser: str) -> bool:
    """孩子打贏大人：這一架要另擲一骰才算數（見 overpowers）。"""
    return is_child(w, winner) and not is_child(w, loser)


def overpowers(w, winner: str, loser: str) -> bool:
    """這一架贏的人能不能真的把對方打傷。孩子打贏大人時另擲一骰（CHILD_HURT_PCT，Cody 定方向的數字，原樣擲）：
    多半只是掙脫跑掉，偶爾真的傷了人。只有這種時候才擲，其他打架不多耗亂數。"""
    if not long_shot_fight(w, winner, loser):
        return True
    return w.roll(CHILD_HURT_PCT, "odds")
