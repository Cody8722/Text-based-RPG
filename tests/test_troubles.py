"""見聞歸類與處境頁（troubles.py、view.situation）：只照玩家聽到的歸成「一件事」、只照玩家聽到的判斷有沒有下文。

- 不讀珠子帳本、熱度，也不讀事實之間的隱藏關聯；不擲骰、不改世界。
- 玩家叫不出名字的人，兩條見聞分不出是不是同一個，就不歸在一起。
- 世界裡已經了結、玩家沒聽說，照樣是「還沒聽說下文」；聽到的了結是傳聞（假的）也照聽到的寫。"""

import json
import os
import random
import unittest

from support import new_world, random_play

from rpg import troubles, view

ROOT = os.path.join(os.path.dirname(__file__), "..", "rpg")


def item(sit, label):
    for part in ("open", "settled"):
        for t in sit[part]:
            if t["label"] == label:
                return part, t
    return None, None


class TroubleGroupingTests(unittest.TestCase):
    def setUp(self):
        self.w = w = new_world(5, "peddler")
        self.report = w.add_fact("theft_report", {"victim": "chenbo"}, place="tavern", data={"amount": 12}, importance=2)
        self.accuse = w.add_fact("accusation", {"accuser": "wang", "accused": "liu6", "victim": "chenbo"},
                                 place="tavern", data={"crime": self.report}, importance=2)
        for f in (self.report, self.accuse):
            w.learn("player", f, "town")

    def test_facts_about_the_same_loss_are_one_trouble(self):
        sit = view.situation(self.w)
        part, t = item(sit, f"{self.w.npcs['chenbo']['call']}丟錢的事")
        self.assertEqual(part, "open")
        self.assertEqual(t["state"], "還沒聽說下文")
        self.assertEqual(t["count"], 2)
        j = view.journal(self.w)
        self.assertEqual(sum(1 for e in j if t["id"] in e["troubles"]), 2)

    def test_settled_in_the_world_but_not_heard_stays_open(self):
        solved = self.w.add_fact("case_solved", {"thief": "liu6", "victim": "chenbo"}, place="yamen", importance=3)
        self.assertEqual(item(view.situation(self.w), f"{self.w.npcs['chenbo']['call']}丟錢的事")[0], "open",
                         "the player hasn't heard it was solved")
        self.w.learn("player", solved, "town")
        part, t = item(view.situation(self.w), f"{self.w.npcs['chenbo']['call']}丟錢的事")
        self.assertEqual(part, "settled")
        self.assertTrue(t["state"].startswith("聽說"))

    def test_a_false_ending_is_shown_as_heard(self):
        """聽到的是傳聞（世界裡沒這回事）：照聽到的寫「聽說……」，畫面上也不帶真假。"""
        fake = self.w.add_fact("case_solved", {"thief": "qian", "victim": "chenbo"}, place="yamen", importance=3,
                               truth=False, log=False)
        self.w.learn("player", fake, "town")
        sit = view.situation(self.w)
        self.assertEqual(item(sit, f"{self.w.npcs['chenbo']['call']}丟錢的事")[0], "settled")
        dump = json.dumps(sit, ensure_ascii=False)
        for word in ("truth", "rumor", "真的", "假的"):
            self.assertNotIn(word, dump)

    def test_new_trouble_after_an_ending_reopens(self):
        solved = self.w.add_fact("case_solved", {"thief": "liu6", "victim": "chenbo"}, place="yamen", importance=3)
        self.w.learn("player", solved, "town")
        again = self.w.add_fact("theft_report", {"victim": "chenbo"}, place="market", data={"amount": 5}, importance=2)
        self.w.learn("player", again, "town")
        self.assertEqual(item(view.situation(self.w), f"{self.w.npcs['chenbo']['call']}丟錢的事")[0], "open")

    def test_people_the_player_cannot_name_are_not_grouped(self):
        """兩條見聞都只寫「一個某某」：玩家分不出是不是同一個人，就不歸成一件。"""
        w = self.w
        stranger = next(n for n in sorted(w.npcs) if n not in w.player["met"] and n not in ("chenbo", "wang", "liu6"))
        a = w.add_fact("debt_warning", {"collector": "liu6", "debtor": stranger, "lender": "qian"}, importance=2)
        b = w.add_fact("debt_threat", {"collector": "liu6", "debtor": stranger, "lender": "qian"}, importance=2)
        for f in (a, b):
            w.learn("player", f, "witness")
        self.assertIsNone(troubles.trouble_key(w, w.facts[a]))
        j = view.journal(w)
        for e in j:
            if e["key"] in (a, b):
                self.assertEqual(e["troubles"], [])

    def test_feud_pair_and_easing(self):
        w = self.w
        t = w.add_fact("tension", {"a": "wang", "b": "liu6"}, data={"arc": "feud"}, importance=2)
        q = w.add_fact("quarrel", {"a": "liu6", "b": "wang"}, place="market", importance=1)
        for f in (t, q):
            w.learn("player", f, "town")
        self.assertEqual(troubles.trouble_key(w, w.facts[t]), troubles.trouble_key(w, w.facts[q]))
        names = sorted([w.npcs["wang"]["call"], w.npcs["liu6"]["call"]])
        sit = view.situation(w)
        label = next(x["label"] for x in sit["open"] if x["label"].endswith("的梁子"))
        self.assertTrue(all(n in label for n in names))
        e = w.add_fact("tension", {"a": "wang", "b": "liu6"}, data={"arc": "feud_eased"}, importance=1)
        w.learn("player", e, "town")
        self.assertIn(label, [x["label"] for x in view.situation(w)["settled"]])

    def test_only_fights_heard_is_not_listed_as_a_trouble(self):
        w = self.w
        f = w.add_fact("fight", {"attacker": "wang", "victim": "liu6"}, place="market", importance=2)
        w.learn("player", f, "town")
        sit = view.situation(w)
        self.assertFalse([x for x in sit["open"] + sit["settled"] if "梁子" in x["label"] or "之間的事" in x["label"]])
        self.assertTrue(any(v.endswith("之間的事") for v in sit["labels"].values()), "the journal can still group them")


class BoundaryTests(unittest.TestCase):
    def test_does_not_read_the_ledger_or_hidden_links(self):
        with open(os.path.join(ROOT, "troubles.py"), encoding="utf-8") as fh:
            src = fh.read()
        for word in ("beads", "_beads", "causes", "rumor_of", "cases", "loans", "_arcs", "truth", "rng", "roll"):
            self.assertNotIn(word, src.split('"""', 2)[2], word)
        with open(os.path.join(ROOT, "view.py"), encoding="utf-8") as fh:
            vsrc = fh.read()
        self.assertNotIn("beads", vsrc)

    def test_looking_does_not_change_the_world(self):
        w = new_world(7, "drifter")
        random_play(w, 120, random.Random(3))
        h = w.state_hash()
        state = w.rng.getstate()
        for _ in range(2):
            view.situation(w)
            view.build(w)
        self.assertEqual(h, w.state_hash())
        self.assertEqual(state, w.rng.getstate())

    def test_situation_carries_no_ids_or_numbers_of_others(self):
        w = new_world(7, "drifter")
        random_play(w, 150, random.Random(4))
        sit = view.situation(w)
        dump = json.dumps(sit, ensure_ascii=False)
        for nid in w.npcs:
            self.assertNotIn(f'"{nid}"', dump)
        for t in sit["open"] + sit["settled"]:
            self.assertEqual(set(t), {"id", "label", "state", "own", "day", "heard", "count", "latest"})


if __name__ == "__main__":
    unittest.main()


class TwoLossesTests(unittest.TestCase):
    """同一個人被偷兩回：件裡分得出幾回就記幾回，每一回都聽說了下文才算有下文；
    了結的話沒說是哪一回，就不說是哪一回（不因為分成兩回洩漏玩家不知道的事）。"""

    def setUp(self):
        self.w = w = new_world(5, "peddler")
        self.label = f"{w.npcs['chenbo']['call']}丟錢的事"
        self.first = self.loss("market", 12, day_back=6)
        self.second = self.loss("tavern", 7, day_back=2)

    def loss(self, place, amount, day_back, ftype="theft_report"):
        w = self.w
        fid = w.add_fact(ftype, {"victim": "chenbo", **({"thief": "liu6"} if ftype == "theft" else {})}, place=place,
                         data={"amount": amount}, importance=2)
        w.facts[fid]["day"] = w.day - day_back
        w.learn("player", fid, "town")
        return fid

    def ending(self, ftype, roles, day_back=1, **data):
        fid = self.w.add_fact(ftype, {"victim": "chenbo", **roles}, place="yamen", data=data, importance=2)
        self.w.facts[fid]["day"] = self.w.day - day_back
        self.w.learn("player", fid, "town")
        return fid

    def part(self):
        return item(view.situation(self.w), self.label)

    def test_first_shelved_second_still_open(self):
        self.ending("case_cold", {"guard": "zhao"})
        p, t = self.part()
        self.assertEqual(p, "open", "the second loss has no news yet")
        self.assertEqual(t["state"], "其中一回聽說捕頭擱下不查了，還有一回沒聽說下文")
        self.ending("case_cold", {"guard": "zhao"})
        p, t = self.part()
        self.assertEqual((p, t["state"]), ("settled", "聽說捕頭擱下不查了"))

    def test_first_solved_second_still_open(self):
        """#160 的同一個毛病：第一回破了，第二回不能跟著不見。"""
        self.ending("case_solved", {"thief": "liu6"})
        self.assertEqual(self.part()[0], "open")

    def test_two_words_about_the_same_thief_are_one_ending(self):
        """指認對了、賊抓到了：說的是同一個賊，同一回的了結只算一次。"""
        self.ending("accusation_upheld", {"accuser": "wang", "accused": "liu6"})
        self.ending("case_solved", {"thief": "liu6"})
        p, t = self.part()
        self.assertEqual(p, "open")
        self.assertIn("還有一回沒聽說下文", t["state"])

    def test_the_theft_and_its_report_are_one_round(self):
        """偷的那天、失主隔天報官：同一個地方、差一天，是同一回，一句了結就收尾。"""
        w = new_world(5, "peddler")
        self.w = w
        self.loss("market", 12, day_back=6, ftype="theft")
        self.loss("market", 12, day_back=5)
        self.ending("case_cold", {"guard": "zhao"})
        self.assertEqual(self.part()[0], "settled")

    def test_rounds_the_player_cannot_tell_apart_are_not_split(self):
        """同一天、同一個地方丟了兩回（說的錢數不一樣）：玩家分不出是兩回，就當一回——不替玩家多數出一回。"""
        w = new_world(5, "peddler")
        self.w = w
        self.loss("market", 12, day_back=3)
        self.loss("market", 30, day_back=3)
        self.ending("case_cold", {"guard": "zhao"})
        self.assertEqual(self.part()[0], "settled")

    def test_a_shelved_attempt_is_not_an_ending_of_a_loss(self):
        """當場撞破、沒丟成錢那件擱下了：不是哪一回丟錢的下文。"""
        self.ending("case_cold", {"guard": "zhao"}, attempt=True)
        p, t = self.part()
        self.assertEqual((p, t["state"]), ("open", "還沒聽說下文"))

    def test_partial_state_names_no_round(self):
        self.ending("case_cold", {"guard": "zhao"})
        _, t = self.part()
        for word in ("12", "7", "市", "酒館", "第一", "第二"):
            self.assertNotIn(word, t["state"])
