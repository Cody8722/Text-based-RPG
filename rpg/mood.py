"""剛出過事的人，臉上和嘴上藏不住（第五輪試玩：剛輸錢、被抓、病倒的人都「神情輕鬆」，挨過打的人答「還過得去」）。

神情原本只看長期的壓力數值（`n["stress"]`）：一件事當下的打擊，壓力漲了但還沒到「心事重重」的門檻，
臉上就照舊是「神情輕鬆」。這裡從世界的事實推出「這個人最近吃了什麼虧」——只算他自己知道、真的發生過的事，
幾天內有效、越重的越先算。不存任何新狀態、不擲骰、不動 `world.rng`：同一個世界，同一個答案。

玩家看到的只有臉色與他肯說的話，不說出原因（輸錢、被抓多半是私事），也不說數值。
"""

from __future__ import annotations

# 事實類型 → (哪個角色吃了虧, 打擊的種類, 輕重)。輕重只用來在幾件事之間挑一件。
BLOWS = {
    "debt_beating": ("victim", "hurt", 5),
    "fight": ("_loser", "hurt", 4),
    "act": ("target", "hurt", 3),          # 自由行動傷到人：只算傷人的那種（importance 4，見 _hit）
    "collapse": ("who", "ill", 5),
    "ill": ("who", "ill", 4),
    "arrest": ("suspect", "shamed", 5),
    "release": ("who", "shamed", 4),
    "officer_disciplined": ("who", "shamed", 5),
    "caught_stealing": ("thief", "shamed", 4),
    "accusation": ("accused", "shamed", 2),
    "gamble_loss": ("who", "lost", 3),
    "theft_report": ("victim", "lost", 3),
    "property_seized": ("debtor", "lost", 5),
    "evicted": ("tenant", "lost", 4),
    "fired": ("who", "lost", 4),
    "debt_threat": ("debtor", "shaken", 3),
    "debt_warning": ("debtor", "shaken", 1),
    "quarrel": ("_both", "shaken", 1),
}
RECENT_DAYS = 2          # 出事當天到隔兩天，臉上還看得出來
SCAN = 400               # 只看最近這麼多條事實（事實只增不減；舊的事不會再寫在臉上）

# 臉上看得出來的樣子（不說原因）。跨角色共用：不寫代名詞。
FACE = {
    "hurt": "身上帶著傷，動作有點僵",
    "ill": "臉色發白，像是剛病過一場",
    "shamed": "低著頭，不太敢看人",
    "lost": "垂頭喪氣的",
    "shaken": "神色還沒定下來",
}
# 問他「最近怎麼樣」時的回答（取代「還過得去」）。不說出是什麼事。
SAY = {
    "hurt": ["「別提了，前兩天吃了點虧，身上到現在還疼。」", "「死不了，就是這兩天動一下都疼。」"],
    "ill": ["「才緩過來，腿還是軟的。」", "「前兩天差點起不來，現在好點了。」"],
    "shamed": ["「……別問了，沒臉說。」", "「這兩天的事，你就當沒看見吧。」"],
    "lost": ["「別提了，這兩天倒楣透了。」", "「唉，這陣子手頭的事，一件比一件糟。」"],
    "shaken": ["「心裡七上八下的，沒什麼好說的。」", "「這兩天睡不安穩。」"],
}


def _hit(f: dict, nid: str, role: str) -> bool:
    roles = f["roles"]
    if role == "_loser":
        winner = f["data"].get("winner")
        loser = roles.get("victim") if winner == roles.get("attacker") else roles.get("attacker")
        return loser == nid or (not winner and roles.get("victim") == nid)
    if role == "_both":
        return nid in roles.values()
    if f["type"] == "act" and f.get("importance", 0) < 4:
        return False
    return roles.get(role) == nid


def recent_blow(w, nid: str) -> str | None:
    """這個人最近（RECENT_DAYS 天內）自己知道、真的吃過的虧：回傳打擊的種類，沒有就 None。"""
    n = w.npcs.get(nid)
    if not n:
        return None
    knows = n.get("knows", {})
    best = None
    for fid in list(w.facts)[-SCAN:]:
        f = w.facts[fid]
        if w.day - f["day"] > RECENT_DAYS:
            continue
        spec = BLOWS.get(f["type"])
        if not spec or not f.get("truth", True) or fid not in knows:
            continue
        role, kind, weight = spec
        if not _hit(f, nid, role):
            continue
        key = (weight, f["day"], f.get("period", 0))
        if best is None or key > best[0]:
            best = (key, kind)
    return best[1] if best else None


# 不想跟你多說的人（交情不夠）：照樣頂回來，但看得見的傷病不嘴硬說「好得很」「還過得去」
GUARDED = {
    "hurt": ["「一點皮肉傷，問這做什麼？」", "「死不了。」"],
    "ill": ["「躺兩天就好了，不勞費心。」", "「病不死人。」"],
}
