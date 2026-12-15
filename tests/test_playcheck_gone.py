"""playcheck R4「人走了就不再出場」：被帶走之後，同一刻偷聽到別人講他先前的事不算他還在出手；寫眼前的片段才算。"""

import unittest

from support import new_world

from rpg import playcheck as PC


class GoneCheckTests(unittest.TestCase):
    def setUp(self):
        self.w = w = new_world(11)
        self.arrest = w.add_fact("arrest", {"guard": "zhao", "suspect": "xiaohu"}, place="market", log=False)
        self.theft = w.add_fact("theft", {"thief": "xiaohu", "victim": "liu6"}, place="street",
                                data={"amount": 9}, log=False)

    def run_check(self, kind, tick=5):
        w = self.w
        w.feed[:] = [{"kind": "witness", "tick": tick, "fid": self.arrest, "text": "捕頭把人帶走了。"},
                     {"kind": kind, "tick": tick, "fid": self.theft, "text": "「聽說他偷了錢。」"}]
        run = PC.Run(11, "scholar", "honest", 1)
        PC._check_gone(run, w, "wait")
        return run.viol["R4"]

    def test_overheard_old_news_is_not_acting(self):
        self.assertFalse(self.run_check("overheard"))

    def test_acting_in_the_present_is_flagged(self):
        self.assertTrue(self.run_check("action")["人走了還在出手"])

    def test_asking_about_an_earlier_deed_is_not_acting(self):
        """熟人來開口，說的是前幾天的事（片段指著更早的事實）：不算他這一刻還在出手。"""
        self.w.facts[self.theft]["day"] = self.w.day - 2
        self.assertFalse(self.run_check("approach", tick=self.w.clock))


if __name__ == "__main__":
    unittest.main()
