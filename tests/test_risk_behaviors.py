"""行為表也照分類（2026-12-20 Cody）：偷東西、打架改走擲骰入口，照「一局 30 天裡多常」倒算每個時辰的機率；
官差收錢放人是罕見的大事，照 30 天倒算。"""

import unittest

import support  # noqa: F401  （把 repo 根目錄放進 sys.path）

from rpg import behaviors as B
from rpg.world import ROLL_KINDS, new_world, rare_pct, roll_pct


class RiskBehaviorTests(unittest.TestCase):
    def test_risk_behaviors_not_in_weighted_pick(self):
        w = new_world(4, "scholar")
        picked = []
        real = w.pick_weighted

        def spy(items):
            picked.append([x for x, _ in items])
            return real(items)
        w.pick_weighted = spy
        for nid in sorted(w.npcs):
            for _ in range(20):
                B.maybe_act(w, nid)
        for opts in picked:
            if "gossip" in opts or "idle" in opts:
                self.assertFalse(set(opts) & set(B.RISK_BEHAVIORS))

    def test_risk_pct_follows_weight_and_stays_under_cap(self):
        w = new_world(4, "scholar")
        n = w.npcs[sorted(w.npcs)[0]]
        for b in B.RISK_BEHAVIORS:
            real = B.BEHAVIORS[b]
            try:
                vals = []
                for weight in (0, 0.1, 1, 10, 1000):
                    B.BEHAVIORS[b] = (lambda w_, n_, x=weight: x, real[1])
                    vals.append(B.risk_pct(w, n, b))
                self.assertEqual(vals[0], 0, "不想做的人不擲骰")
                self.assertEqual(vals, sorted(vals))
                self.assertLessEqual(roll_pct(vals[-1], "risk", lo=0.001), ROLL_KINDS["risk"][1], "再想做也不到一定")
            finally:
                B.BEHAVIORS[b] = real

    def test_officer_bribe_is_rare_over_thirty_days(self):
        per = rare_pct(B.OFFICER_BRIBE_P30, B.BRIBE_TRIES_30)
        self.assertAlmostEqual(1 - (1 - per / 100) ** B.BRIBE_TRIES_30, B.OFFICER_BRIBE_P30 / 100, places=6)


if __name__ == "__main__":
    unittest.main()
