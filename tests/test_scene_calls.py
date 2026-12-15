"""稱呼填進句子的接縫（第五輪試玩 12）：同一句再提到不認識的人叫「那個某某」，不出現「的的」。

用 playcheck 的整類規則（R1 _check_calls）檢查，不寫死句子。
"""

from __future__ import annotations

import unittest

import support  # noqa: F401  會把專案根目錄放進 sys.path
from rpg import playcheck, sim
from rpg import player as P
from rpg.content import text as T
from test_street_scenes import opening, place_crowd, townsfolk


def problems(w, text: str) -> list[str]:
    run = playcheck.Run(0, "test", "test", 1)
    playcheck._check_calls(run, w, text, playcheck._stranger_roles(w), "test")
    return list(run.viol.get("R1", {}))


class FillTests(unittest.TestCase):
    def test_name_ending_in_de_joins_once(self):
        self.assertEqual(T.fill("{a}的手", a="甲的"), "甲的手")
        self.assertEqual(T.fill("{a}的手", a="甲"), "甲的手")
        self.assertEqual(T.fill("的的確確{a}", a="甲"), "的的確確甲")    # 句型本身的字不動

    def test_rule_catches_both_kinds(self):
        w = opening()
        role = w.npcs[townsfolk(w)[0]]["role"]
        self.assertTrue(problems(w, f"一個{role}推了一個{role}一把。"))
        self.assertFalse(problems(w, f"一個{role}推了另一個{role}一把。"))
        self.assertTrue(problems(w, "某人的的手"))


class SceneCallTests(unittest.TestCase):
    def test_debt_scenes_read_cleanly(self):
        """逼債的開場與選完之後：不出「的的」，同一句不把同一個人叫兩次「一個某某」。"""
        collector = None
        for seed in range(1, 25):
            w = opening(seed)
            folk = townsfolk(w)
            collector = next((n for n, x in w.npcs.items() if x["role"].endswith("的")), None)
            if not collector:
                continue
            v = folk[0] if folk[0] != collector else folk[1]
            place_crowd(w, "street", [collector, v] + folk[2:4])
            for mode in ("threat", "beat"):
                w.feed.clear()
                sim.open_pending_beating(w, collector, v, "street", None, mode)
                for choice in ("watch", "stop"):
                    w2 = w.clone()
                    P.perform(w2, f"pend:{choice}")
                    for b in list(w.feed) + list(w2.feed):
                        self.assertFalse(problems(w, b["text"]), b["text"])
                w.pending = None
        self.assertIsNotNone(collector)

    def test_look_tells_two_strangers_apart(self):
        for seed in range(1, 160):        # 兩個同身分的陌生人很少見（新面孔），多試一些種子
            w = opening(seed)
            roles = {}
            for nid in townsfolk(w):
                if nid not in w.player["met"]:
                    roles.setdefault(w.npcs[nid]["role"], []).append(nid)
            twins = next((v for v in roles.values() if len(v) >= 2), None)
            if not twins:
                continue
            place_crowd(w, "street", twins[:2])
            w.feed.clear()
            P.perform(w, "look")
            for b in w.feed:
                self.assertFalse(problems(w, b["text"]), b["text"])
            return
        self.skipTest("找不到兩個同身分的陌生人")


if __name__ == "__main__":
    unittest.main()
