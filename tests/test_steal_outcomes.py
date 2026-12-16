"""一連幾筆偷竊的總述，每個苦主的下場照事實說（第六輪試玩第 14 項）。

守住的事：不會一邊說大家「都差點遭殃」，一邊又說其中一個人的錢從身上搜了回來；
被摸走、搜回來各自照事實交代，搜回來的錢只說一次。
"""

from __future__ import annotations

import unittest

from support import new_world  # support 會把專案根目錄放進 sys.path
from rpg import speech


class StealSummaryTests(unittest.TestCase):
    def setUp(self):
        w = self.w = new_world(5, "drifter", ())
        folk = [n for n, x in w.npcs.items() if x["status"] == "normal" and n not in ("zhao", "xiaoli")]
        self.thief, self.a, self.b, self.speaker = folk[:4]
        t1 = w.add_fact("theft", {"thief": self.thief, "victim": self.a}, place="market", data={"amount": 10})
        t2 = w.add_fact("theft", {"thief": self.thief, "victim": self.b}, place="street", data={"amount": 8})
        s = w.add_fact("case_solved", {"thief": self.thief, "victim": self.b, "guard": "zhao"}, place="yamen",
                       data={}, causes=[t2])
        self.facts = [w.facts[t1], w.facts[t2], w.facts[s]]

    def text(self):
        return speech._crime_text(self.w, self.facts, self.speaker, "player", self.thief, False, "_t")

    def test_no_nearly_and_recovered_together(self):
        for _ in range(6):
            t = self.text()
            self.assertNotIn("差點遭殃", t)
            self.assertEqual(t.count("搜了回來") + t.count("搜回來"), 1, t)

    def test_each_victim_outcome(self):
        t = self.text()
        a, b = self.w.npcs[self.a]["call"], self.w.npcs[self.b]["call"]
        self.assertIn(f"{a}的錢給摸走了", t)
        self.assertIn(f"{b}的錢後來從身上搜了回來", t)


if __name__ == "__main__":
    unittest.main()
