"""試玩回饋（2026-12-14）：深夜做了兩三件事（喝酒、走路、賭錢）就直接到了隔天，事先沒提醒；
熬了一夜，身子狀況還寫「精神飽滿」。"""

import unittest

from support import new_world

from rpg import player as player_mod
from rpg import sim, view
from rpg.world import TICKS_PER_DAY, TICKS_PER_PERIOD


def to_clock(w, period, into=0):
    day = w.clock // TICKS_PER_DAY
    w.clock = day * TICKS_PER_DAY + period * TICKS_PER_PERIOD + into


class LateNightTests(unittest.TestCase):
    def setUp(self):
        self.w = new_world(9, "drifter")
        self.w.pending = None
        self.w.player["location"] = "tavern"

    def times(self):
        return {a["id"]: a.get("time") for a in view.build(self.w)["actions"]}

    def test_actions_that_run_into_dawn_say_so(self):
        w = self.w
        to_clock(w, 5, TICKS_PER_PERIOD - 2)       # 深夜，只剩兩格就天亮
        t = self.times()
        crossing = [aid for aid, x in t.items() if x and player_mod.DAWN_NOTE in x]
        self.assertTrue(crossing, t)
        for aid in crossing:
            ticks = player_mod.action_ticks(aid)
            self.assertGreaterEqual(w.clock % TICKS_PER_DAY + ticks, TICKS_PER_DAY, aid)

    def test_daytime_and_early_night_have_no_dawn_note(self):
        w = self.w
        for period in (1, 3, 4):
            to_clock(w, period)
            for aid, x in self.times().items():
                self.assertNotIn(player_mod.DAWN_NOTE, x or "", (period, aid))

    def test_after_a_sleepless_night_you_do_not_look_fresh(self):
        w = self.w
        w.player["health"] = 100
        self.assertEqual(view.tired_health(w), "精神飽滿")
        to_clock(w, 5)
        self.assertIn("該歇了", view.tired_health(w))
        sim.advance_to_next_dawn(w)
        w.pending = None
        word = view.tired_health(w)
        self.assertNotIn("精神飽滿", word)
        self.assertIn("沒睡", word)

    def test_sleeping_clears_it(self):
        w = self.w
        w.player["sleepless"] = 1
        self.assertIn("沒睡", view.tired_health(w))
        w.player["location"] = "inn"
        w.player["money"] = 100
        to_clock(w, 4)
        player_mod.perform(w, "rest_inn")
        w.pending = None
        self.assertEqual(w.period, 0)
        self.assertNotIn("沒睡", view.tired_health(w))


if __name__ == "__main__":
    unittest.main()
