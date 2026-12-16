"""玩家做的事，好壞照聽的人站哪一邊算（第六輪試玩 5：被玩家抓到的小偷，事後見面還誇玩家講義氣）。

另外：扒手被攔下（thief_stopped）歸在「這個賊的事」裡，以前那一段說法不會說這一類，
說的人只知道這一條時整句話是空的，台詞變成「「。這年頭……」」。一件事的說法不會是空的。
"""

import unittest

import support  # noqa: F401

from rpg import speech, street
from rpg.world import new_world


def stop_thief(w, thief="xiaohu", victim="chenbo"):
    cid = street.caught(w, thief, victim, "market", 10, "player")
    fid = w.add_fact("thief_stopped", {"helper": "player", "target": victim, "attacker": thief}, place="market",
                     data={"amount": 10}, importance=4, causes=[cid], known_by=[thief, victim, "player"])
    return cid, fid


class DeedSideTests(unittest.TestCase):
    def test_caught_thief_does_not_praise_player(self):
        w = new_world(42, "peddler")
        _, fid = stop_thief(w)
        n = w.npcs["xiaohu"]
        self.assertEqual(speech.deed_kind(n, w.facts[fid]), "thwarted")
        line = speech.deed_remark(w, "xiaohu")
        self.assertIsNotNone(line)
        self.assertTrue(any(t in line for t in speech.THWARTED), line)
        for good in speech.DEED_TAIL["good"] + speech.THANKED:
            self.assertNotIn(good.strip("「」"), line)

    def test_helped_and_bystanders_still_see_a_good_deed(self):
        w = new_world(42, "peddler")
        cid, fid = stop_thief(w)
        self.assertEqual(speech.deed_kind(w.npcs["chenbo"], w.facts[fid]), "good")
        w.learn("wang", fid, "witness")
        w.learn("wang", cid, "witness")
        line = speech.deed_remark(w, "wang")
        self.assertIn("攔下", line)
        self.assertNotIn("「。", line)

    def test_story_text_never_empty(self):
        """不管誰來說、只知道哪一條，抓賊那件事都說得出內容。"""
        w = new_world(42, "peddler")
        cid, fid = stop_thief(w)
        for speaker in (None, "xiaohu", "chenbo", "wang"):
            for facts in ([w.facts[fid]], [w.facts[cid], w.facts[fid]]):
                self.assertTrue(speech.story_text(w, facts, speaker=speaker, owner="t"), (speaker, len(facts)))


if __name__ == "__main__":
    unittest.main()
