"""珠串任務第 1 支：珠子帳本只記錄、只推導。

守住：推帳本不改世界（雜湊、亂數狀態都不動，每天推一次跟從不推跑出同一個世界）；
每顆珠子的開頭、收的事實、結尾都是世界裡真的事實；串接只指向更早開的珠子；
世界規則與玩家視角都不讀帳本；量測工具不碰保留給人工試玩的種子。
"""

from __future__ import annotations

import os
import random
import unittest

import support  # noqa: F401  — 載入時 holdout.arm()
from rpg import beads, beadstats, holdout
from rpg import player as P
from rpg.world import new_world

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def _play(seed: int, days: int, bg: str = "peddler", map_version: int = 1, scan_daily: bool = False):
    w = new_world(seed, bg, map_version=map_version)
    pick = random.Random(f"beads-test:{seed}")
    start, seen = w.day, w.day
    while w.day - start < days:
        acts = P.available_actions(w)
        P.perform(w, pick.choice(acts)["id"])
        if scan_daily and w.day != seen:
            seen = w.day
            beads.scan(w)
    return w


class BeadLedgerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.worlds = [_play(s, 20) for s in (3, 11)]

    def test_scan_does_not_touch_the_world(self):
        for w in self.worlds:
            h, rng = w.state_hash(), w.rng.getstate()
            a = beads.scan(w)
            b = beads.scan(w)
            self.assertEqual(w.state_hash(), h)
            self.assertEqual(w.rng.getstate(), rng)
            self.assertEqual(a, b)

    def test_scanning_every_day_gives_the_same_world(self):
        plain = _play(5, 8)
        scanned = _play(5, 8, scan_daily=True)
        self.assertEqual(plain.state_hash(), scanned.state_hash())

    def test_beads_are_made_of_real_facts(self):
        total = 0
        for w in self.worlds:
            bs = beads.scan(w)
            total += len(bs)
            for b in bs:
                self.assertIn(b["kind"], beads.KINDS)
                self.assertIn(b["open_fact"], b["facts"])
                for f in b["facts"]:
                    self.assertIn(f, w.facts)
                self.assertTrue(w.facts[b["open_fact"]]["truth"] or b["kind"] == "accused")
                if b["end_fact"]:
                    self.assertIn(b["end_fact"], b["facts"])
                if b["end"]:
                    self.assertIsNotNone(b["end_day"])
                    self.assertGreaterEqual(b["end_day"], b["opened_day"])
                else:
                    self.assertIsNone(b["end_day"])
                for j in b["from"]:
                    self.assertLessEqual(bs[j]["opened_day"], b["opened_day"])
                    self.assertIn(b["id"], bs[j]["leads"])
        self.assertGreater(total, 0)

    def test_known_day_follows_what_the_player_knows(self):
        for w in self.worlds:
            for b in beads.scan(w):
                kd = beads.known_day(w, b)
                knows = [f for f in b["facts"] if f in w.player["knows"]]
                self.assertEqual(kd is None, not knows)

    def test_old_town_scans_too(self):
        w = _play(9, 6, map_version=0)
        h = w.state_hash()
        beads.scan(w)
        self.assertEqual(w.state_hash(), h)

    def test_nothing_in_the_game_reads_the_ledger(self):
        allowed = {"beads.py", "beadstats.py", "cli.py"}
        for name in os.listdir(os.path.join(ROOT, "rpg")):
            if not name.endswith(".py") or name in allowed:
                continue
            with open(os.path.join(ROOT, "rpg", name), encoding="utf-8") as fh:
                src = fh.read()
            self.assertNotIn("import beads", src, name)
            self.assertNotIn("beads.", src.replace("beadstats.", ""), name)

    def test_stats_refuse_holdout_seeds(self):
        with self.assertRaises(holdout.HoldoutSeedError):
            beadstats.play(holdout.HOLDOUT_MIN, "peddler", 1)

    def test_report_numbers(self):
        r = beadstats.report(2, 6, "work")
        self.assertEqual(r["n"], 2)
        self.assertGreaterEqual(r["days_known"]["min"], 0)
        self.assertLessEqual(r["days_known"]["mean"], 1)
        lines = beadstats.report_lines(r)
        self.assertTrue(any("方向感" in x for x in lines))


if __name__ == "__main__":
    unittest.main()
