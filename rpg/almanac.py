"""日子：今天是農曆哪一天，哪幾天是上元節（正月十四、十五、十六三晚，金吾不禁）。

世界本來只數「第幾天」。上元節要落在曆上的某幾天，所以這裡給每一天一個農曆日子：
- 玩家抵達那天（顯示的第 1 日）是哪一天，由種子決定（自己的亂數 `almanac:{seed}`，不碰 world.rng；
  跟地圖用 `map:{seed}` 一樣），落在臘月廿二到正月初八之間——所以燈節會落在抵達後第 7～22 天，
  一局 30 天裡碰得到，但每一局不在同一天。
- 這是曆法，不是擲骰的事件：正月十四到十六一定是上元節，就像入夜一定會到（世界規矩）。
  節日裡誰出門看燈、往哪裡去、人擠人時出了什麼事，才是擲骰（見 rpg/festival.py）。
- 只讀種子與時鐘，不存任何東西：不進存檔、不改雜湊；舊存檔讀進來，日子照種子一樣算得出來。
  測試可以用 `w.flags["_almanac_arrive"]` 指定抵達那天（正月初一是 0，臘月是負的）。
- 人人都知道今天是哪一天、燈節是哪幾天（常識），所以玩家看得到。
"""

from __future__ import annotations

import random

ARRIVE_RANGE = (-8, 7)      # 抵達那天：正月初一是 0；-8 是臘月廿二，7 是正月初八
LAST_MONTH_DAYS = 30        # 臘月當大月算
LANTERN_DATES = (13, 14, 15)   # 正月十四、十五、十六（正月初一是 0）

NUM = "一二三四五六七八九十"


def arrive_index(w) -> int:
    """玩家抵達那天（顯示的第 1 日）在曆上是哪一天：正月初一是 0，臘月是負的。"""
    fixed = w.flags.get("_almanac_arrive")
    if isinstance(fixed, int):
        return fixed
    return random.Random(f"almanac:{w.seed}").randint(*ARRIVE_RANGE)


def index_of(w, day: int | None = None) -> int:
    """某一天（世界的第幾天，預設今天）在曆上是哪一天：正月初一是 0。"""
    d = w.day if day is None else day
    return arrive_index(w) + w.display_day(d) - 1


def lantern_night(w, day: int | None = None) -> int:
    """這一天是不是燈節：是的話回第幾晚（1～3），不是回 0。"""
    i = index_of(w, day)
    return LANTERN_DATES.index(i) + 1 if i in LANTERN_DATES else 0


def days_to_lantern(w, day: int | None = None) -> int | None:
    """離燈節頭一晚還有幾天（今天就是燈節或已經過了回 None）。"""
    i = index_of(w, day)
    return LANTERN_DATES[0] - i if i < LANTERN_DATES[0] else None


def _day_word(n: int) -> str:
    """初一～三十的叫法。"""
    if n <= 10:
        return "初" + NUM[n - 1]
    if n < 20:
        return "十" + NUM[n - 11]
    if n == 20:
        return "二十"
    if n < 30:
        return "廿" + NUM[n - 21]
    return "三十"


def date_word(w, day: int | None = None) -> str:
    """「正月十四」「臘月廿八」這樣的叫法。"""
    i = index_of(w, day)
    if i < 0:
        return "臘月" + _day_word(LAST_MONTH_DAYS + i + 1)
    if i < 30:
        return "正月" + _day_word(i + 1)
    return "二月" + _day_word(i - 30 + 1)
