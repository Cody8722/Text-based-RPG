"""潮汐（rpg/tide.py）第一支：接口、日誌、手寫排程。遊戲裡永遠關著。

守住：
- 關著時什麼都不寫、倍率恆為 1（GOLDEN 不變由 test_reproducibility 守；這裡另外確認沒有 _tide）。
- 掛上排程後不碰 world.rng：世界擲骰的次數一樣，只是門檻變了；同種子同輸入一定一樣。
- 推過的倍率一定在 ×0.5～×2；擲骰仍照分類夾範圍（risk ≤ 60、rare ≤ 10）。
- 不讀玩家：改玩家的欄位，鎮況與倍率都一樣。
"""

import copy
import random
import unittest

from support import new_world

from rpg import player as player_mod
from rpg import tide, tidestats
from rpg.world import roll_pct


def play(w, steps, seed=7):
    pick = random.Random(f"player:{seed}")
    for _ in range(steps):
        acts = player_mod.available_actions(w)
        player_mod.perform(w, pick.choice(acts)["id"])
    return w


class CountingRandom(random.Random):
    calls = 0

    def random(self):
        CountingRandom.calls += 1
        return super().random()


class OffTests(unittest.TestCase):
    def test_off_writes_nothing_and_mult_is_one(self):
        w = play(new_world(42, "peddler"), 120)
        self.assertNotIn("_tide", w.flags)
        for f in tide.FAMILIES:
            self.assertEqual(tide.mult(w, f), 1.0)
        self.assertEqual(tide.scale(w, "risk", 7.25), 7.25)

    def test_game_never_attaches(self):
        """遊戲裡沒有任何地方掛上排程：只有量測工具（tidestats）與這個測試呼叫 attach。"""
        import pathlib
        import re

        root = pathlib.Path(tide.__file__).parent
        users = sorted(p.name for p in root.rglob("*.py") if re.search(r"tide\.attach\(", p.read_text(encoding="utf-8")))
        self.assertEqual(users, ["tidestats.py"])


class AttachedTests(unittest.TestCase):
    def _run(self, schedule, params=None, steps=150, seed=5):
        w = new_world(seed, "peddler")
        tide.attach(w, schedule, **(params or {}))
        return play(w, steps)

    def test_same_seed_same_world(self):
        a = self._run("cluster", {"hold": 3, "cold": 4, "hot_noise": 2})
        b = self._run("cluster", {"hold": 3, "cold": 4, "hot_noise": 2})
        self.assertEqual(a.state_hash(), b.state_hash())
        self.assertTrue(a.flags["_tide"]["log"])

    def test_multipliers_stay_in_range_and_rolls_clamped(self):
        for sched, params in [("fixed", {"k": 99}), ("fixed", {"k": 0}), ("wave", {}), ("switch", {"p_hot": 8})]:
            w = self._run(sched, params, steps=100)
            for e in w.flags["_tide"]["log"]:
                for f in tide.FAMILIES:
                    self.assertTrue(tide.LO <= e["m"][f] <= tide.HI, (sched, e["m"]))
        # 推完超過上限的，擲骰時照分類夾回去
        self.assertEqual(roll_pct(80 * 2, "risk", lo=0.001), 60)
        self.assertEqual(roll_pct(9 * 2, "rare"), 10)

    def test_no_extra_rng_draws(self):
        """掛上排程不多擲骰：同一串輸入，世界亂數被叫用的次數跟關著時一樣（只是門檻變了）。"""
        counts = []
        for sched in (None, "fixed"):
            w = new_world(9, "peddler")
            st = w.rng.getstate()
            w.rng = CountingRandom()
            w.rng.setstate(st)
            if sched:
                tide.attach(w, "fixed", k=8)     # ×1：門檻也一樣，所以整個世界都該一樣
            CountingRandom.calls = 0
            play(w, 120)
            counts.append((CountingRandom.calls, {k: v for k, v in w.to_dict().items() if k not in ("flags", "rng_state")}))
        self.assertEqual(counts[0][0], counts[1][0])
        self.assertEqual(counts[0][1], counts[1][1])

    def test_does_not_read_player(self):
        w = play(new_world(11, "peddler"), 80)
        tide.attach(w, "build")
        a = tide.observe(w)
        w2 = w.clone()
        w2.player["money"] += 500
        w2.player["location"] = "gate"
        w2.player["health"] = 10
        w2.add_fact("fight", {"attacker": "player", "victim": next(iter(w2.npcs))}, place="market")
        self.assertEqual(a, tide.observe(w2))
        st1, st2 = copy.deepcopy(w.flags["_tide"]), copy.deepcopy(w2.flags["_tide"])
        self.assertEqual(tide.SCHEDULES["build"](w, st1, a), tide.SCHEDULES["build"](w2, st2, a))

    def test_noise_from_seed_and_day_only(self):
        w = new_world(3, "peddler")
        before = w.rng.getstate()
        self.assertEqual(tide.noise(w, 5), tide.noise(new_world(3, "peddler"), 5))
        self.assertEqual(w.rng.getstate(), before)


class MetricsTests(unittest.TestCase):
    def test_shapes(self):
        flat = [0, 1] * 15
        clumped = [0] * 12 + [3, 4, 3] + [0] * 15
        self.assertLess(tidestats.metrics(flat)["fano"], tidestats.metrics(clumped)["fano"])
        self.assertGreater(tidestats.metrics(clumped)["burst3"], tidestats.metrics(flat)["burst3"])
        wave = ([0, 0, 0, 0, 1, 2, 1, 0] * 4)[:30]
        self.assertGreater(tidestats.metrics(wave)["ac59"], 0.2)

    def test_classify_separates_obvious_shapes(self):
        a = [tidestats.metrics(([0, 1] * 15)) for _ in range(5)]
        b = [tidestats.metrics([0] * 12 + [3, 4, 3] + [0] * 15) for _ in range(5)]
        res = tidestats.classify({"a": a, "b": b}, {"a": a, "b": b})
        self.assertEqual(res["acc"], {"a": 1.0, "b": 1.0})


if __name__ == "__main__":
    unittest.main()
