"""線索冷掉變傳聞（sim.shelved）：失竊案查了十天沒下文、捕頭擱下，這個轉折本身變成一條可以傳的消息。

- 知道的人有來源：擱下案子的捕頭、報案的失主（鎮民）；玩家是失主也不會有人特地來告訴，要從別人口中聽說。
- 不擲骰：多記一條事實不碰世界亂數。
- 玩家聽到了，處境頁那件事才有下文；沒聽到照舊掛著（不替玩家刪掉沒聽說的事）。"""

import unittest

from support import new_world

from rpg import office, reactions, sim, speech, view
from rpg.content import text as T


def cold_facts(w):
    return [f for f in w.facts.values() if f["type"] == "case_cold"]


class ShelvedCaseTests(unittest.TestCase):
    def setUp(self):
        self.w = w = new_world(5, "peddler")
        self.theft = w.add_fact("theft", {"thief": "liu6", "victim": "chenbo"}, place="market", data={"amount": 12},
                                importance=3)
        self.report = w.add_fact("theft_report", {"victim": "chenbo"}, place="market",
                                 data={"amount": 12, "crime": self.theft, "thief": "liu6"}, importance=3,
                                 causes=[self.theft], known_by=["chenbo"])
        self.cid = reactions._open_case(w, "theft_report", self.report)

    def go_cold(self):
        w = self.w
        w.cases[self.cid]["opened_day"] = w.day - 11
        sim.investigate(w)

    def test_going_cold_becomes_a_fact_with_sources(self):
        self.go_cold()
        self.assertEqual(self.w.cases[self.cid]["status"], "cold")
        [f] = cold_facts(self.w)
        self.assertEqual(f["roles"], {"guard": office.captain(self.w), "victim": "chenbo"})
        self.assertEqual(f["data"]["crime"], self.theft, "same matter as the theft and the report")
        self.assertEqual(f["causes"], [self.report])
        self.assertIn(f["id"], self.w.npcs[office.captain(self.w)]["knows"])
        self.assertIn(f["id"], self.w.npcs["chenbo"]["knows"])
        self.assertNotIn(f["id"], self.w.player["knows"])
        self.assertEqual(f["secrecy"], "public")
        self.assertEqual(speech.story_key(f), speech.story_key(self.w.facts[self.report]))
        self.assertTrue(T.fact_text(self.w, f).strip())

    def test_no_dice(self):
        state = self.w.rng.getstate()
        sim.shelved(self.w, self.w.cases[self.cid])
        self.assertEqual(self.w.rng.getstate(), state)

    def test_only_once_and_only_for_theft(self):
        self.go_cold()
        sim.investigate(self.w)          # 已經冷了的案子不再看
        self.assertEqual(len(cold_facts(self.w)), 1)
        fight = self.w.add_fact("fight", {"attacker": "liu6", "victim": "wang"}, place="market", importance=3)
        cid = reactions._open_case(self.w, "fight", fight)
        self.w.cases[cid]["opened_day"] = self.w.day - 11
        sim.investigate(self.w)
        self.assertEqual(len(cold_facts(self.w)), 1, "a cold fight case is not recorded as a shelved theft")
        caught = self.w.add_fact("caught_stealing", {"thief": "liu6", "victim": "wang"}, place="market", importance=2)
        cid = reactions._open_case(self.w, "caught_stealing", caught)
        self.w.cases[cid]["opened_day"] = self.w.day - 11
        sim.investigate(self.w)
        [att] = [f for f in cold_facts(self.w) if f["data"].get("attempt")]
        self.assertIn("摸錢袋", T.fact_text(self.w, att), "caught in the act: no money was lost, it isn't a lost-money case")
        self.assertIn("摸錢袋", speech.spoken(self.w, att))

    def test_player_victim_is_not_told(self):
        w = self.w
        theft = w.add_fact("theft", {"thief": "liu6", "victim": "player"}, place="market", data={"amount": 5})
        rep = w.add_fact("theft_report", {"victim": "player"}, place="market",
                         data={"amount": 5, "crime": theft, "thief": "liu6"}, causes=[theft])
        w.learn("player", rep, "self")
        cid = reactions._open_case(w, "theft_report", rep)
        w.cases[cid]["opened_day"] = w.day - 11
        sim.investigate(w)
        [f] = [f for f in cold_facts(w) if f["roles"]["victim"] == "player"]
        self.assertNotIn(f["id"], w.player["knows"])
        self.assertEqual(w.facts[f["id"]]["roles"]["guard"], office.captain(w))

    def test_heard_closes_the_trouble_unheard_stays_open(self):
        w = self.w
        w.learn("player", self.report, "town")
        label = f"{w.npcs['chenbo']['call']}丟錢的事"

        def part():
            sit = view.situation(w)
            for p in ("open", "settled"):
                for t in sit[p]:
                    if t["label"] == label:
                        return p, t
            return None, None

        self.go_cold()
        self.assertEqual(part()[0], "open", "shelved in the world, but the player hasn't heard it")
        [f] = cold_facts(w)
        w.learn("player", f["id"], "chenbo")
        p, t = part()
        self.assertEqual(p, "settled")
        self.assertEqual(t["state"], "聽說捕頭擱下不查了")


if __name__ == "__main__":
    unittest.main()
