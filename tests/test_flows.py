"""錢的流水帳與影子物價（rpg/flows.py）：只記錄，不能改變世界。"""

import random
import unittest

from support import new_world

from rpg import flows
from rpg import player as player_mod
from rpg.world import World


def play(seed: int, steps: int, attach: bool, background: str = "peddler"):
    w = new_world(seed, background)
    fl = flows.attach(w) if attach else None
    pick = random.Random(f"player:{seed}")
    for _ in range(steps):
        acts = player_mod.available_actions(w)
        player_mod.perform(w, pick.choice(acts)["id"])
    return w, fl


def town_money(w) -> int:
    return sum(n["money"] for n in w.npcs.values()) + w.player["money"]


class FlowsTests(unittest.TestCase):
    def test_same_world_with_or_without_ledger(self):
        for seed, bg in ((42, "peddler"), (7, "herbalist"), (13, "heir")):
            plain, _ = play(seed, 200, False, bg)
            logged, fl = play(seed, 200, True, bg)
            self.assertEqual(plain.state_hash(), logged.state_hash(), f"種子 {seed}：掛了流水帳，世界就變了")
            self.assertTrue(fl.days, "流水帳應該有記到東西")

    def test_ledger_is_not_saved(self):
        w, _ = play(5, 40, True)
        d = w.to_dict()
        self.assertNotIn("flows", d)
        self.assertNotIn("_medicine_stock", d)
        self.assertIn("medicine_stock", d)
        back = World.from_dict(d)
        self.assertIsNone(back.flows)
        self.assertEqual(back.medicine_stock, w.medicine_stock)

    def test_books_balance(self):
        """憑空多出減憑空消失＝鎮上總錢量的變化：每一文錢都有記到（沒有漏掉的直接改動）。"""
        w = new_world(11, "drifter")
        start = town_money(w)
        fl = flows.attach(w)
        pick = random.Random("player:11")
        for _ in range(250):
            player_mod.perform(w, pick.choice(player_mod.available_actions(w))["id"])
        made = sum(sum(r["created"].values()) for r in fl.days.values())
        gone = sum(sum(r["destroyed"].values()) for r in fl.days.values())
        self.assertEqual(town_money(w) - start, made - gone)

    def test_shadow_prices_use_their_own_dice(self):
        w = new_world(3, "scholar")
        fl = flows.attach(w)
        before = w.rng.getstate()
        fl.day_start(w)
        fl.day_start(w)
        self.assertEqual(before, w.rng.getstate(), "影子物價不能動到 world.rng")
        rec = fl.days[w.day - 1]
        self.assertIn("tavern", rec["shadow"])

    def test_report_runs(self):
        runs = flows.collect(2, 4)
        lines = flows.report_lines(flows.summarize(runs, 4))
        self.assertTrue(any("憑空多出" in x for x in lines))
        self.assertTrue(any("影子物價" in x for x in lines))


if __name__ == "__main__":
    unittest.main()
