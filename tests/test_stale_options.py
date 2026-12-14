"""擋版 A2：伺服器只收當下有效的動作。

自由行動解析不出來時給的「你想做的是哪一個？」選項，只回答上一句話：
做了別的事就過期；對象不在眼前了也不給、送來也不收。
"""

import unittest

from support import new_world
from test_cognition import stage

from rpg import player as player_mod
from rpg.player import ActionError


def opt_ids(w):
    return [a["id"] for a in player_mod.available_actions(w) if a["id"].startswith("do_opt:")]


class StaleOptionTests(unittest.TestCase):
    def setUp(self):
        self.w = new_world(71, "herbalist")
        stage(self.w, "inn", ["sun"], met=["sun"])
        player_mod.perform(self.w, "do", "打量一下")
        self.assertTrue(opt_ids(self.w), "前提：這句話要給出選項")

    def test_options_still_answer_the_last_input(self):
        player_mod.perform(self.w, opt_ids(self.w)[0])
        self.assertFalse(opt_ids(self.w))

    def test_options_expire_after_another_action(self):
        player_mod.perform(self.w, "wait")
        self.assertFalse(opt_ids(self.w))
        with self.assertRaises(ActionError):
            player_mod.perform(self.w, "do_opt:0")

    def test_target_gone_means_no_option(self):
        """人走了：不在選項裡，送來也不收，也不會留下一條「你察看了他」的事實。"""
        w = self.w
        facts = len(w.facts)
        w.npcs["sun"]["location"] = "street"
        self.assertFalse(opt_ids(w))
        with self.assertRaises(ActionError):
            player_mod.perform(w, "do_opt:0")
        self.assertEqual(len(w.facts), facts)

    def test_moving_away_expires_options(self):
        w = self.w
        nb = next(a["id"] for a in player_mod.available_actions(w) if a["id"].startswith("move:"))
        player_mod.perform(w, nb)
        self.assertFalse(opt_ids(w))
        self.assertFalse(w.flags.get("_do_opts"))


if __name__ == "__main__":
    unittest.main()
