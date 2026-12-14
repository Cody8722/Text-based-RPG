"""夜裡睡到一半，就在睡的地方出了事：入睡那句不能寫成睡到天亮，要先交代被吵醒（2026-12-14 整合時 playcheck 抓到）。"""

import unittest

from support import new_world

from rpg import player as P
from rpg import sim
from rpg.world import TICKS_PER_DAY, TICKS_PER_PERIOD


class SleepWokenTest(unittest.TestCase):
    def _night(self, w):
        w.clock = (w.clock // TICKS_PER_DAY) * TICKS_PER_DAY + 4 * TICKS_PER_PERIOD

    def test_woken_before_dawn(self):
        w = new_world(seed=5)
        self._night(w)
        w.player["location"] = "temple"
        w.feed = []

        def wake(w):   # 天亮前的第一個時辰：在玩家睡的地方出事（假裝世界開了一個現場）
            w.clock += TICKS_PER_PERIOD
            w.pending = {"kind": "beating", "place": "temple"}
            sim.beat(w, "witness", "有人在廟前扭打起來。")

        orig = sim.advance_to_next_dawn
        sim.advance_to_next_dawn = wake
        try:
            P.do_sleep(w, inn=False)
        finally:
            sim.advance_to_next_dawn = orig
        texts = [b["text"] for b in w.feed]
        self.assertTrue(w.clock % TICKS_PER_DAY)
        self.assertIn(texts[0], P.SLEEP_CUT)
        woken = [i for i, t in enumerate(texts) if t in P.WOKEN]
        scene = texts.index("有人在廟前扭打起來。")
        self.assertEqual(len(woken), 1)
        self.assertLess(woken[0], scene)
        self.assertFalse(any("天亮" in t or "天邊發白" in t for t in texts))

    def test_normal_sleep_unchanged(self):
        w = new_world(seed=5)
        self._night(w)
        w.player["location"] = "temple"
        w.feed = []
        P.do_sleep(w, inn=False)
        texts = [b["text"] for b in w.feed]
        if not w.pending:
            self.assertEqual(w.clock % TICKS_PER_DAY, 0)
            self.assertFalse(any(t in P.WOKEN for t in texts))


if __name__ == "__main__":
    unittest.main()
