"""上元燈節人擠人時走散（Cody 2026-12-23 選定）。

這一支先只記錄（第一步，不擲骰、不改世界走向）：燈節的入夜、深夜，放完人以後，
哪幾對「結伴的人」（一家人，或彼此交情都夠好的人）同在一個看燈的去處、那裡有多少人。
走散只可能發生在這種時候，所以先量「一局裡會有幾次這種機會」，再決定每次擲骰的機率
（罕見的事用 world.rare_pct 從「一局 30 天裡幾成的局會發生」倒算，要先知道一局大約擲幾次）。

隱藏日誌 `flags["_lost_log"]`：每晚每個時辰一筆 {day, period, pairs: [[甲, 乙, 去處, 人數]]}，
只在燈節、只在有結伴的人擠在一起時寫；懶建立，不升存檔版本，不給玩家看。
"""

from __future__ import annotations

from . import festival, street

COMPANION_OP = 40        # 彼此看對方都到這個程度，才算會結伴出門看燈的人（一家人不看交情）
LOG_KEEP = 30


def companions(w, a: str, b: str) -> bool:
    if b in w.family_of(a):
        return True
    return w.opinion(a, b) >= COMPANION_OP and w.opinion(b, a) >= COMPANION_OP


def together(w) -> list[tuple[str, str, str, int]]:
    """此刻同在一個看燈去處、人擠人的結伴兩人：(甲, 乙, 去處, 那裡的人數)。只讀，不碰亂數。"""
    out = []
    for spot in sorted(festival.APPEAL):
        if spot not in w.map.get("places", {}):
            continue
        n_here = street.crowd(w, spot)
        if n_here < street.CROWD:
            continue
        here = sorted(x for x in w.present_npcs(spot)
                      if festival.spot_of(w, x, w.period) == spot and not w.npcs[x].get("bedridden"))
        for i, a in enumerate(here):
            for b in here[i + 1:]:
                if companions(w, a, b):
                    out.append((a, b, spot, n_here))
    return out


def note(w):
    """放完人之後（只讀）：記下這個時辰擠在一起的結伴兩人。"""
    if w.period not in festival.NIGHTS or not festival.active(w):
        return
    pairs = together(w)
    if not pairs:
        return
    lg = w.flags.setdefault("_lost_log", [])
    lg.append({"day": w.day, "period": w.period, "pairs": [list(p) for p in pairs]})
    del lg[:-LOG_KEEP]
