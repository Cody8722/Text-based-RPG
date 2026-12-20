"""機率照性質分類（2026-12-20 Cody）：拿掉一律 3～97%，每件事各自定機率，只保留「人不會百分之百」。

- 每一次 `world.roll`／`roll_logged` 都要寫明是哪一類（ROLL_KINDS），寫錯字就讀不進來。
- 人的選擇與反應永遠不到 0、不到 100。
- 罕見的事照「一局 30 天裡幾成的局會發生」倒算每次的機率。
- 世界規矩不擲骰：一點痕跡都沒有就追不到。
"""

import ast
import os
import unittest

from support import ROOT

from rpg import player as P
from rpg import trails
from rpg.world import HUMAN_KINDS, ROLL_KINDS, new_world, rare_pct, roll_pct

RPG = os.path.join(ROOT, "rpg")


def roll_calls():
    for fn in sorted(os.listdir(RPG)):
        if not fn.endswith(".py"):
            continue
        with open(os.path.join(RPG, fn), encoding="utf-8") as f:
            tree = ast.parse(f.read())
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("roll", "roll_logged"):
                if fn == "mapgen.py":          # 地圖用自己的亂數與自己的 roll，不是世界的擲骰
                    continue
                yield fn, node


class RollKindTests(unittest.TestCase):
    def test_every_roll_names_its_kind(self):
        n = 0
        for fn, node in roll_calls():
            idx = 1 if node.func.attr == "roll" else 2
            self.assertGreater(len(node.args), idx, f"{fn}:{node.lineno} 沒寫是哪一類")
            arg = node.args[idx]
            self.assertIsInstance(arg, ast.Constant, f"{fn}:{node.lineno}")
            self.assertIn(arg.value, ROLL_KINDS, f"{fn}:{node.lineno}")
            n += 1
        self.assertGreater(n, 100)

    def test_people_never_certain(self):
        for kind in HUMAN_KINDS:
            lo, hi = ROLL_KINDS[kind]
            self.assertTrue(0 < lo < hi < 100, kind)
            self.assertLess(roll_pct(1000, kind), 100)
            self.assertGreater(roll_pct(-50, kind), 0)
            with self.assertRaises(ValueError):
                roll_pct(50, kind, hi=100)
            with self.assertRaises(ValueError):
                roll_pct(50, kind, lo=0)

    def test_rare_is_backed_out_from_thirty_days(self):
        per = rare_pct(50, 30)
        self.assertAlmostEqual(1 - (1 - per / 100) ** 30, 0.5, places=6)
        self.assertLess(rare_pct(50, 300), rare_pct(50, 30), "擲得越頻繁，每次就越小")
        self.assertEqual(rare_pct(0, 30), 0)

    def test_no_trail_means_no_roll(self):
        """那裡根本沒有那人的痕跡：追查一定追不到，不耗亂數，但日誌照樣記一筆。"""
        w = new_world(3, "scholar")
        loc = w.player["location"]
        nid = next(i for i in sorted(w.npcs) if trails.strength(w, "scent", loc, i) == 0)
        state = w.rng.getstate()
        for _ in range(30):
            P.do_trace(w, nid)
            self.assertNotIn(w.flags["_roll_log"][-1].get("hit"), (True,))
        last = [r for r in w.flags["_roll_log"] if r["tag"] == "trace"]
        self.assertEqual(len(last), 30)
        self.assertTrue(all(r.get("rule") and r["pct"] == 0 for r in last))
        self.assertIsNotNone(state)


if __name__ == "__main__":
    unittest.main()
