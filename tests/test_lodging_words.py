"""試玩回饋（2026-12-14）：掌櫃冷淡時說「本店客滿了」，其實房間一直租得到；
第三天就說「住了幾天」，而且沒住客棧也這麼說。"""

import unittest

from support import new_world

from rpg import bonds
from rpg import player as player_mod
from rpg.content.locations import NIGHT_PERIODS
from rpg.content.npcs import NPCS
from rpg.world import TICKS_PER_DAY, TICKS_PER_PERIOD


class InnTests(unittest.TestCase):
    def test_no_one_claims_the_inn_is_full(self):
        """房間沒有「客滿」這回事（一直租得到）：誰的台詞都不該這麼說。"""
        for nid, spec in NPCS.items():
            for tier, lines in spec.get("voice", {}).items():
                for line in lines:
                    self.assertNotIn("客滿", line, (nid, tier))

    def test_a_cold_innkeeper_still_rents_a_room(self):
        w = new_world(3, "heir")
        w.npcs["sun"]["opinions"]["player"] = -80
        w.player["location"] = "inn"
        w.player["money"] = 100
        while w.period not in NIGHT_PERIODS:
            w.clock += TICKS_PER_PERIOD
        self.assertIn("rest_inn", [a["id"] for a in player_mod.available_actions(w)])


class StandingWordsTests(unittest.TestCase):
    def test_first_step_does_not_assume_lodging_or_many_days(self):
        for line in bonds.STAGE_NEWS[1]:
            self.assertNotIn("住", line)
            self.assertNotIn("幾天", line)

    def test_first_step_counts_the_days_since_arrival(self):
        w = new_world(4, "drifter")
        st = bonds.standing(w.player)
        st["stage"] = 0
        w.clock += 2 * TICKS_PER_DAY               # 抵達後第三天
        orig = bonds.stage_from
        bonds.stage_from = lambda x: 1
        try:
            bonds.update_standing(w)
        finally:
            bonds.stage_from = orig
        text = w.feed[-1]["text"]
        self.assertIn("來了兩天", text)
        self.assertNotIn("住了", text)


if __name__ == "__main__":
    unittest.main()
