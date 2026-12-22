"""上元節（rpg/almanac.py、rpg/festival.py）：曆法定日子、三晚坊門不關不禁夜、
出門看燈各自擲骰而且只在燈節擲、去處照人流長出來、不看玩家在哪、同種子一定一樣、舊鎮不變。"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))

from support import new_world  # noqa: E402

from rpg import almanac, festival, night, sim, view  # noqa: E402
from rpg.world import TICKS_PER_DAY, TICKS_PER_PERIOD  # noqa: E402


def to(w, day: int, period: int):
    """讓世界自己往前走到第 day 天的 period 時辰（中間有要玩家決定的事就略過）。"""
    target = (day - 1) * TICKS_PER_DAY + period * TICKS_PER_PERIOD
    while w.clock < target:
        w.pending = None
        sim.advance(w, target - w.clock)
    w.pending = None


def lantern_world(seed=5, arrive=12):
    """抵達那天是正月十三（arrive=12）：明天就是燈節頭一晚。"""
    w = new_world(seed, "peddler")
    w.flags["_almanac_arrive"] = arrive
    return w


class AlmanacTests(unittest.TestCase):
    def test_date_words(self):
        w = lantern_world(arrive=12)
        self.assertEqual(almanac.date_word(w), "正月十三")
        self.assertEqual(almanac.date_word(w, w.day + 1), "正月十四")
        self.assertEqual(almanac.date_word(w, w.day + 2), "正月十五")
        w.flags["_almanac_arrive"] = -8
        self.assertEqual(almanac.date_word(w), "臘月廿三")
        w.flags["_almanac_arrive"] = -1
        self.assertEqual(almanac.date_word(w), "臘月三十")
        self.assertEqual(almanac.date_word(w, w.day + 1), "正月初一")

    def test_lantern_falls_inside_a_30_day_game(self):
        """燈節落在抵達後第 7～22 天：每一局都碰得到，但不在同一天。"""
        firsts = set()
        for seed in range(1, 41):
            w = new_world(seed, "peddler")
            first = next(d for d in range(w.day, w.day + 40) if almanac.lantern_night(w, d) == 1)
            shown = w.display_day(first)
            self.assertTrue(7 <= shown <= 22, (seed, shown))
            self.assertEqual([almanac.lantern_night(w, first + k) for k in range(-1, 4)], [0, 1, 2, 3, 0])
            firsts.add(shown)
        self.assertGreater(len(firsts), 5)

    def test_almanac_does_not_touch_world_rng(self):
        w = new_world(3, "peddler")
        state = w.rng.getstate()
        almanac.arrive_index(w)
        almanac.date_word(w)
        self.assertEqual(w.rng.getstate(), state)


class LanternNightTests(unittest.TestCase):
    def test_gates_curfew_market_and_drum(self):
        w = lantern_world()
        d = w.day
        to(w, d, 5)                           # 正月十三深夜：照舊
        self.assertTrue(night.gate_shut(w))
        self.assertTrue(night.curfew(w))
        self.assertFalse(night.market_open(w, 5))
        to(w, d + 1, 3)                       # 正月十四傍晚：暮鼓不擂、坊門今晚不上閂
        self.assertIsNone(night.ticks_to_shut(w))
        to(w, d + 1, 5)
        self.assertFalse(night.gate_shut(w))
        self.assertFalse(night.curfew(w))
        self.assertTrue(night.market_open(w, 4))
        self.assertTrue(night.market_open(w, 5))
        to(w, d + 3, 5)                       # 正月十六深夜：最後一晚
        self.assertFalse(night.gate_shut(w))
        to(w, d + 4, 5)                       # 正月十七：坊門照舊上閂
        self.assertTrue(night.gate_shut(w))
        self.assertTrue(night.curfew(w))

    def test_rolls_only_on_lantern_nights(self):
        w = lantern_world()
        to(w, w.day, 5)
        self.assertNotIn("_lantern", w.flags)
        self.assertNotIn("_lantern_log", w.flags)
        d = w.day + 1
        to(w, d, 4)
        log = w.flags["_lantern_log"]
        self.assertEqual((log[-1]["day"], log[-1]["period"], log[-1]["night"]), (d, 4, 1))
        out = w.flags["_lantern"]["4"]
        self.assertTrue(out, "燈節頭一晚總有人出門（不是必然，但這個種子有）")
        there = 0
        for nid, spot in out.items():
            self.assertIn(spot, festival.APPEAL)
            there += w.npcs[nid]["location"] in (spot, None)      # 到了，或還走在路上
        # 放完人之後，這個時辰裡各人還會做自己的事（繞開出過事的地方、去幫人、去看病人），所以不是每個都還在
        self.assertGreater(there, len(out) / 2)
        to(w, d, 5)
        stay = w.flags["_lantern"]["5"]
        self.assertTrue(set(stay) <= set(out), "深夜還在外頭的，入夜時一定出過門")
        to(w, d + 4, 5)
        self.assertEqual(sum(1 for g in w.flags["_lantern_log"]), 6, "三晚、每晚入夜深夜各一筆")

    def test_plan_ignores_where_the_player_is(self):
        """世界不把人挪到玩家眼前：玩家站在哪裡，誰出門、往哪去都一樣。"""
        w = lantern_world()
        to(w, w.day + 1, 3)
        w.clock += TICKS_PER_PERIOD - w.clock % TICKS_PER_PERIOD     # 停在入夜的頭一格（還沒過場）
        a, b = w.clone(), w.clone()
        a.player["location"] = "market"
        b.player["location"] = "dock"
        festival.plan(a)
        festival.plan(b)
        self.assertEqual(a.flags["_lantern"], b.flags["_lantern"])
        self.assertEqual(a.rng.getstate(), b.rng.getstate())

    def test_same_seed_same_lantern_nights(self):
        hs = []
        for _ in range(2):
            w = lantern_world(seed=11)
            to(w, w.day + 4, 1)
            hs.append(w.state_hash())
        self.assertEqual(hs[0], hs[1])

    def test_crowd_grows_from_footfall(self):
        """去處的權重讀人流熱力圖：前一天同一時辰走進那一區的人越多，權重越大。"""
        w = lantern_world()
        to(w, w.day + 1, 3)
        before = dict(festival._weights(w, 4))
        from rpg import footfall

        z = footfall.zone_of_place(w, "street")
        rec = footfall.period(w, w.day - 1, 4)
        rec["z"].setdefault(z, [0, 0, 0])[1] += 9
        after = dict(festival._weights(w, 4))
        self.assertGreater(after["street"], before["street"])
        self.assertEqual(after["temple"], before["temple"])

    def test_dawn_notes(self):
        w = lantern_world()
        d = w.day
        to(w, d + 1, 0)
        self.assertIn("正月十四", festival.dawn_note(w))
        to(w, d + 4, 0)
        self.assertIn("上閂", festival.dawn_note(w))
        to(w, d + 5, 0)
        self.assertIsNone(festival.dawn_note(w))

    def test_view_carries_no_lantern_log(self):
        w = lantern_world()
        to(w, w.day + 1, 5)
        text = str(view.build(w))
        self.assertNotIn("_lantern", text)


class OldTownTests(unittest.TestCase):
    def test_old_town_has_no_lantern_nights(self):
        w = new_world(5, "peddler", map_version=0)
        w.flags["_almanac_arrive"] = 12
        to(w, w.day + 1, 5)
        self.assertFalse(festival.active(w))
        self.assertNotIn("_lantern", w.flags)


if __name__ == "__main__":
    unittest.main()
