"""試玩回饋（2026-12-14）：只學了草藥學的人，擺攤也能「替人號脈、看舌苔、開方子」。"""

import unittest

from support import new_world

from rpg import vocation


class HerbalCraftTests(unittest.TestCase):
    def trades(self, bg, skills):
        w = new_world(3, bg, skills)
        return w, vocation.stall_trades(w)

    def test_herbal_skill_sells_herbs_not_pulse_reading(self):
        w, trades = self.trades("drifter", ("herbal",))
        self.assertIn("herbal", trades)
        self.assertNotIn("medicine_trad", trades)
        labels = [vocation.STALL[d][1] for d in trades]
        self.assertFalse(any("號脈" in x or "舌苔" in x for x in labels), labels)
        self.assertIn("medicine_trad", vocation.domains(w.player), "still knows illnesses when looking at someone")

    def test_medicine_skill_and_herbalist_still_see_patients(self):
        self.assertIn("medicine_trad", self.trades("drifter", ("medicine",))[1])
        self.assertIn("medicine_trad", self.trades("herbalist", ())[1])


if __name__ == "__main__":
    unittest.main()
