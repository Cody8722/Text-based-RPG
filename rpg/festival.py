"""上元節（正月十四、十五、十六三晚，金吾不禁）。Cody 2026-12-22 選定。

哪幾天是燈節是曆法（rpg/almanac.py），跟入夜一樣是世界規矩，不擲骰。這三晚：
- 夜禁鬆開、坊門不關（`night.gate_shut`／`night.curfew` 看這裡）：深夜出入坊門不用敲門說情、不會撞上巡夜罰錢，
  暮鼓不擂、不催人回坊（`night.ticks_to_shut` 回 None）。
- 市裡掛燈、入夜深夜照樣開著（`night.market_open`）。
- 誰出門看燈、往哪裡去，每個人各自擲骰（`plan`，時辰過場、放人之前）：
  - 入夜：身子撐得住、沒在守喪的人，各擲一次「出不出門看燈」（人的日常選擇 choice；愛湊熱鬧、愛說話的人機率高）。
    出門的人再照權重挑去處：地方本身的看頭（APPEAL：大街、市掛燈最多）×「人往哪裡流」——
    人流熱力圖（rpg/footfall.py）記下的前一天同一時辰，有多少人走進那一區。頭一晚照平常的人流，
    第二、三晚照前一晚燈節的人流，所以人潮往大街、市集集中是一晚一晚自己長出來的，不是寫定「這天某處一定人多」。
  - 深夜：出門看燈的人再各擲一次「還待不待」（愛熱鬧、愛喝兩杯的待得久）；不待的照平常作息回去睡。
- 人擠人以後的事（扒手、吵架、當街倒下……）沒有另外寫：`street.py` 本來就只看那個地方實際有多少人，
  人多了自然擲到的機會多；巡的人在不在場、勸不勸得開，也照原本的規則。世界不把任何人挪到玩家眼前：
  玩家自己走到大街、市集才看得到，不在就事後聽說。
- 熬夜：身子的事不看節日（整夜沒睡照樣吃不消，`player.night_without_sleep` 與熬夜失手不改）；
  改的是坊門——這三晚不會因為被關在坊門外而整夜回不去。

隱藏的日誌：
- `flags["_lantern"]`：這一晚（哪一天、入夜、深夜）每個出門的人去哪裡。作息從這裡讀，同一個時辰查幾次都一樣、不再擲骰。
- `flags["_lantern_log"]`：每晚每個時辰擲了幾個人、出門幾個、各去處幾個人、用了多少人流（開發者用，不給玩家看）。
  `python -m rpg.cli festival --seeds 40` 讀它和人流、事實，跟前三晚比。
都懶建立：燈節以前不存在，存檔版本不升；舊鎮（沒有地圖）沒有坊門，燈節什麼都不改。
"""

from __future__ import annotations

from . import almanac, footfall, townmap

NIGHTS = (4, 5)                 # 入夜、深夜
OUT_PCT = 60                    # 入夜出不出門看燈：基本機率（%）
OUT_PER_GOSSIP = 3              # 愛說話、愛湊熱鬧（gossip 每高於 5 一點）
OUT_PER_VICE = 2                # 愛玩
OUT_NIGHT_BONUS = (0, 10, 0)    # 正月十五正日子，出門的人多一些（照性質是人的選擇，不是必然）
STAY_PCT = 50                   # 深夜還待在外頭
STAY_PER_VICE = 4
STAY_PER_GOSSIP = 2
# 去處的看頭：大街、市掛的燈最多，廟前有燈，酒館本來就熱鬧
APPEAL = {"street": 4, "market": 4, "temple": 2, "tavern": 1}
DRAW = 3                        # 人流：前一天同一時辰每多 DRAW 個人走進那一區，看頭多算一倍
LOG_KEEP = 30


def active(w, day: int | None = None) -> bool:
    """這一天是不是燈節，而且這個鎮有坊門（有地圖）。"""
    return townmap.version(w) >= 1 and almanac.lantern_night(w, day) > 0


def _able(w, n: dict) -> bool:
    return (n["status"] == "normal" and not n.get("bedridden") and n.get("condition") != "ill"
            and n.get("health", 100) >= 40 and n.get("grief_until", 0) < w.day)


def _rec(w) -> dict | None:
    rec = w.flags.get("_lantern")
    return rec if isinstance(rec, dict) and rec.get("day") == w.day else None


def spot_of(w, nid: str, period: int) -> str | None:
    """這個人這一晚這個時辰出門看燈去哪裡（沒出門、不是燈節、不是這兩個時辰就是 None）。只讀。"""
    if period not in NIGHTS:
        return None
    rec = _rec(w)
    if not rec:
        return None
    return (rec.get(str(period)) or {}).get(nid)


def _flow_in(w, period: int, place: str) -> int:
    """人流熱力圖：前一天同一時辰，有多少人走進這個地方所在的那一區。"""
    z = footfall.zone_of_place(w, place)
    rec = footfall.period(w, w.day - 1, period) or {}
    return (rec.get("z", {}).get(z) or [0, 0, 0])[1]


def _weights(w, period: int) -> list[tuple[str, float]]:
    places = w.map.get("places", {})
    out = []
    for spot in sorted(APPEAL):
        if spot in places:
            out.append((spot, APPEAL[spot] * (1 + _flow_in(w, period, spot) / DRAW)))
    return out


def out_pct(w, n: dict) -> float:
    t = n["traits"]
    night = almanac.lantern_night(w)
    return (OUT_PCT + (t.get("gossip", 5) - 5) * OUT_PER_GOSSIP + t.get("vice", 0) * OUT_PER_VICE
            + OUT_NIGHT_BONUS[night - 1])


def stay_pct(w, n: dict) -> float:
    t = n["traits"]
    return STAY_PCT + t.get("vice", 0) * STAY_PER_VICE + (t.get("gossip", 5) - 5) * STAY_PER_GOSSIP


def plan(w):
    """時辰過場、放人之前：燈節的入夜、深夜，各人擲骰決定出不出門、往哪裡去、待不待。一個時辰只擲一次。"""
    if w.period not in NIGHTS or not active(w):
        return
    rec = _rec(w)
    if rec is None:
        rec = w.flags["_lantern"] = {"day": w.day}
    key = str(w.period)
    if key in rec:
        return
    out: dict[str, str] = {}
    asked = 0
    if w.period == NIGHTS[0]:
        weights = _weights(w, w.period)
        for nid in sorted(w.npcs):
            n = w.npcs[nid]
            if not _able(w, n):
                continue
            asked += 1
            if weights and w.roll(out_pct(w, n), "choice"):
                out[nid] = w.pick_weighted(weights)
    else:
        weights = _weights(w, w.period)
        for nid, spot in sorted((rec.get(str(NIGHTS[0])) or {}).items()):
            n = w.npcs.get(nid)
            if n is None or not _able(w, n):
                continue
            asked += 1
            if w.roll(stay_pct(w, n), "choice"):
                out[nid] = spot
    rec[key] = out
    spots: dict[str, int] = {}
    for s in out.values():
        spots[s] = spots.get(s, 0) + 1
    lg = w.flags.setdefault("_lantern_log", [])
    lg.append({"day": w.day, "period": w.period, "night": almanac.lantern_night(w), "asked": asked,
               "out": len(out), "spots": {k: spots[k] for k in sorted(spots)},
               "draw": {s: _flow_in(w, w.period, s) for s, _ in weights}})
    del lg[:-LOG_KEEP]


def note_crowd(w):
    """放完人之後（只讀）：把各個看燈去處此刻實際有多少人，補進這個時辰那一筆隱藏日誌。"""
    if w.period not in NIGHTS or not active(w):
        return
    lg = w.flags.get("_lantern_log") or []
    if not lg or lg[-1]["day"] != w.day or lg[-1]["period"] != w.period or "crowd" in lg[-1]:
        return
    from . import street

    lg[-1]["crowd"] = {s: street.crowd(w, s) for s in sorted(APPEAL) if s in w.map.get("places", {})}


# ---------------------------------------------------------------- 玩家知道的：日子（常識）

def dawn_note(w) -> str | None:
    """清晨一句：燈節前一天、燈節三天、燈節過完那天。日子人人都知道；只說曆上的事與坊門的規矩。"""
    if townmap.version(w) < 1:
        return None
    k = almanac.lantern_night(w)
    date = almanac.date_word(w)
    if k == 1:
        return f"今天是{date}，上元燈節的頭一天。這三晚金吾不禁，坊門通宵不關，入夜以後也不禁人走動。"
    if k == 2:
        return f"今天是{date}，上元正日子。今晚坊門照樣不關。"
    if k == 3:
        return f"今天是{date}，燈節最後一晚，坊門還是通宵開著。"
    if almanac.days_to_lantern(w) == 1:
        return f"今天是{date}。明天起就是上元燈節，一連三晚坊門不關。"
    if almanac.index_of(w) == almanac.LANTERN_DATES[-1] + 1:
        return f"今天是{date}，燈節過了。今晚起坊門照舊深夜上閂。"
    return None
