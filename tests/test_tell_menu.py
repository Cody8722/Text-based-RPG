"""第三、四輪試玩：「告訴」選單只列消息。
對方剛講給你聽的事，不拿回去講給他聽（只看玩家記得是聽誰說的）。"""

import unittest

from support import new_world

from rpg import dialogue
from rpg import playcheck as PC


class TellMenuTests(unittest.TestCase):
    def setUp(self):
        self.w = w = new_world(11)
        w.player["met"] = list(w.npcs)
        w.pending = None

    def tell_ids(self, nid):
        self.w.player["talking_to"] = nid
        return [a["id"] for a in dialogue.talk_actions(self.w, nid) if a["id"].startswith("tell:")]

    def theft(self):
        return self.w.add_fact("theft", {"thief": "xiaoli", "victim": "chenbo"}, place="market",
                               data={"amount": 8}, log=False)

    def test_not_told_back_to_whoever_told_it(self):
        w = self.w
        fid = self.theft()
        w.learn("wu", fid, "town")
        w.learn("player", fid, "wu")
        self.assertNotIn(f"tell:{fid}", self.tell_ids("wu"))
        self.assertIn(f"tell:{fid}", self.tell_ids("linshen"))

    def test_listed_again_when_you_know_more_from_elsewhere(self):
        w = self.w
        fid = self.theft()
        w.learn("wu", fid, "town")
        w.learn("player", fid, "wu")
        more = w.add_fact("arrest", {"guard": "zhao", "suspect": "xiaoli"}, place="market", data={"charge": "偷竊"}, log=False)
        w.learn("player", more, "town")
        self.assertIn(f"tell:{more}", self.tell_ids("wu"))

    def test_own_affairs_are_not_news(self):
        w = self.w
        own = [w.add_fact("help_money", {"giver": "player", "receiver": "wu"}, place="gate", data={"amount": 30}, log=False),
               w.add_fact("loan", {"borrower": "player", "lender": "wu"}, place="gate", data={"amount": 10}, log=False),
               w.add_fact("medicine", {"giver": "bai", "receiver": "player"}, place="clinic", log=False),
               w.add_fact("caught_stealing", {"thief": "player", "victim": "chenbo"}, place="market", log=False)]
        wronged = w.add_fact("theft", {"thief": "xiaoli", "victim": "player"}, place="market", data={"amount": 5}, log=False)
        for fid in own + [wronged]:
            w.learn("player", fid, "self")
        ids = self.tell_ids("linshen")
        for fid in own:
            self.assertNotIn(f"tell:{fid}", ids, w.facts[fid]["type"])
        self.assertIn(f"tell:{wronged}", ids)      # 自己吃了虧，說出去是一件消息

    def test_playcheck_flags_own_affair(self):
        w = self.w
        fid = w.add_fact("help_money", {"giver": "player", "receiver": "wu"}, place="gate", data={"amount": 30}, log=False)
        w.learn("player", fid, "self")
        w.player["talking_to"] = "linshen"
        run = PC.Run(11, "scholar", "random", 30)
        PC._check_tell_menu(run, w, {"actions": [{"id": f"tell:{fid}", "label": "某某的事"}]})
        self.assertTrue(run.viol["R6"]["把玩家自己的事列成「告訴他」"])

    def test_playcheck_flags_told_back(self):
        w = self.w
        fid = self.theft()
        w.learn("player", fid, "wu")
        w.player["talking_to"] = "wu"
        run = PC.Run(11, "scholar", "random", 30)
        PC._check_tell_menu(run, w, {"actions": [{"id": f"tell:{fid}", "label": "某某的事"}]})
        self.assertTrue(run.viol["R6"])


if __name__ == "__main__":
    unittest.main()
