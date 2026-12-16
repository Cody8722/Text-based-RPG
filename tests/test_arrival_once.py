"""生面孔進門的那一句，身分只說一次（第六輪試玩第 10 項）。

守住的事：叫不出名字的新面孔，旁白只用「一個某某」說一次身分，不再接「看樣子是某某」；
世界照舊只抽一次亂數挑句子（WITNESS 每一型的句子數不變）。
"""

from __future__ import annotations

import unittest

from support import new_world  # support 會把專案根目錄放進 sys.path
from rpg import sim
from rpg.content import text as T


class ArrivalTests(unittest.TestCase):
    def test_role_said_once(self):
        w = new_world(5, "drifter", ())
        nid = next(n for n in w.npcs if n not in w.player["met"])
        role = w.npcs[nid]["role"]
        f = {"type": "arrival", "roles": {"who": nid}, "data": {"role": role}}
        for tpl in T.WITNESS["arrival"]:
            text = sim.fmt(w, tpl, f)
            self.assertEqual(text.count(role), 1, text)
            self.assertIn("一個" + role, text)

    def test_known_name_still_reads(self):
        w = new_world(5, "drifter", ())
        nid = next(n for n in w.npcs if n not in w.player["met"])
        w.player["met"] = list(w.player["met"]) + [nid]
        f = {"type": "arrival", "roles": {"who": nid}, "data": {"role": w.npcs[nid]["role"]}}
        text = sim.fmt(w, T.WITNESS["arrival"][0], f)
        self.assertTrue(text.startswith(w.npcs[nid]["call"]), text)

    def test_one_template_per_type(self):
        # 世界照舊用 w.rng.choice 挑句子：句子數變了會改到世界亂數的走向
        self.assertEqual(len(T.WITNESS["arrival"]), 1)


if __name__ == "__main__":
    unittest.main()
