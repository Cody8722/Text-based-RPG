"""結果句照當下狀態組（第六輪試玩第 7 項，rpg/outcomes.py）。

守住的事：
- 同一種結果不再永遠是同一句：今晚第幾回敲、鎮上認不認得你、下不下雨、身手、眼前有沒有人可以問，句子跟著變。
- 一樣的狀態寫出一樣的話（不是亂數輪播）。
- 這一層只讀狀態：不消耗 world.rng。
- 眼前沒有人，不寫「有人說」。
"""

from __future__ import annotations

import unittest

from support import new_world  # support 會把專案根目錄放進 sys.path
from rpg import outcomes
from rpg.world import TICKS_PER_DAY, TICKS_PER_PERIOD


def deep_night(w):
    w.clock = (w.day - 1) * TICKS_PER_DAY + 5 * TICKS_PER_PERIOD


def log(w, tag, hit, **ctx):
    w.flags.setdefault("_roll_log", []).append({"day": w.day, "period": w.period, "tag": tag, "pct": 50, "hit": hit, **ctx})


def empty(w, loc):
    for n in w.npcs.values():
        if n["location"] == loc:
            n["location"] = "gate" if loc != "gate" else "dock"


class PleadTests(unittest.TestCase):
    def setUp(self):
        self.w = new_world(5, "drifter", ())
        deep_night(self.w)
        self.w.weather = "晴"

    def test_second_knock_tonight_reads_differently(self):
        w = self.w
        log(w, "ward_plead", False, place="inn")
        first = outcomes.plead_text(w, False, "inn", "street")
        log(w, "ward_plead", False, place="inn")
        second = outcomes.plead_text(w, False, "inn", "street")
        self.assertNotEqual(first, second)
        self.assertIn("第二回", second)

    def test_known_in_town_changes_the_reply(self):
        w = self.w
        log(w, "ward_plead", True, place="inn")
        stranger = outcomes.plead_text(w, True, "inn", "street")
        w.player["standing"] = {"stage": 2}
        local = outcomes.plead_text(w, True, "inn", "street")
        self.assertNotEqual(stranger, local)

    def test_same_state_same_words_and_no_rng(self):
        w = self.w
        log(w, "ward_plead", True, place="inn")
        before = w.rng.getstate()
        a = outcomes.plead_text(w, True, "inn", "street")
        b = outcomes.plead_text(w, True, "inn", "street")
        self.assertEqual(a, b)
        self.assertEqual(before, w.rng.getstate())

    def test_rain_and_skill_change_the_fall(self):
        w = self.w
        log(w, "ward_climb", False, place="inn")
        dry_clumsy = outcomes.climb_fall_text(w, "inn", 2, 3)
        dry_good = outcomes.climb_fall_text(w, "inn", 8, 3)
        w.weather = "雨"
        wet = outcomes.climb_fall_text(w, "inn", 8, 3)
        self.assertEqual(len({dry_clumsy, dry_good, wet}), 3)
        self.assertIn("雨", wet)


class AskAroundTests(unittest.TestCase):
    def test_nobody_to_ask_does_not_invent_someone(self):
        w = new_world(5, "drifter", ())
        empty(w, "street")
        nid = next(iter(w.npcs))
        miss = outcomes.trace_miss_text(w, "street", nid, "某甲", 0, 1)
        hit = outcomes.trace_hit_text(w, "street", nid, "某甲", "沒走遠")
        trail = outcomes.trail_miss_text(w, "street", 0, 1, 1)
        for t in (miss, hit, trail):
            self.assertNotIn("有人說", t)
            self.assertIn("沒有人", t)

    def test_answer_follows_trail_strength(self):
        w = new_world(5, "drifter", ())
        folk = [n for n, x in w.npcs.items() if x["status"] == "normal" and not x.get("bedridden")]
        empty(w, "street")
        target, asked = folk[0], folk[1]
        w.npcs[asked]["location"] = "street"
        texts = {outcomes.trace_miss_text(w, "street", target, "某甲", s, 1) for s in (0, 20, 60)}
        self.assertEqual(len(texts), 3)


if __name__ == "__main__":
    unittest.main()
