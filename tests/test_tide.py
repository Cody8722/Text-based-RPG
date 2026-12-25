"""潮汐（rpg/tide.py）第一支：接口、日誌、手寫排程。遊戲裡永遠關著。

守住：
- 關著時什麼都不寫、倍率恆為 1（GOLDEN 不變由 test_reproducibility 守；這裡另外確認沒有 _tide）。
- 掛上排程後不碰 world.rng：世界擲骰的次數一樣，只是門檻變了；同種子同輸入一定一樣。
- 推過的倍率一定在 ×0.5～×2；擲骰仍照分類夾範圍（risk ≤ 60、rare ≤ 10）。
- 不讀玩家：改玩家的欄位，鎮況與倍率都一樣。
第二支（量 D 事引出事、A 日常事、B 出門頻率與鎮外衝擊；一樣只在量測裡掛上）：
- 排程只推 fam 列的那幾類，其他類照舊 ×1；六類都 ×1 時世界跟關著一模一樣。
- 日誌記每一處中了幾次、當天的事照類型分。
"""

import copy
import random
import unittest

from support import new_world

from rpg import player as player_mod
from rpg import tide, tidenet, tidestats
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
        for sched in (None, "fixed", "fixed_all"):
            w = new_world(9, "peddler")
            st = w.rng.getstate()
            w.rng = CountingRandom()
            w.rng.setstate(st)
            if sched == "fixed":
                tide.attach(w, "fixed", k=8)     # ×1：門檻也一樣，所以整個世界都該一樣
            elif sched:
                tide.attach(w, "fixed", k=8, fam=list(tide.FAMILIES))   # 第二支的六類全掛上、都 ×1
            CountingRandom.calls = 0
            play(w, 120)
            counts.append((CountingRandom.calls, {k: v for k, v in w.to_dict().items() if k not in ("flags", "rng_state")}))
        for c in counts[1:]:
            self.assertEqual(counts[0][0], c[0])
            self.assertEqual(counts[0][1], c[1])

    def test_only_listed_families_are_pushed(self):
        w = self._run("fixed", {"k": 16, "fam": ["chain", "daily"], "fix": {"shock": 4}}, steps=80)
        for e in w.flags["_tide"]["log"]:
            self.assertEqual(e["m"], {"conflict": 8, "mishap": 8, "chain": 16, "daily": 16, "bustle": 8, "shock": 4})

    def test_log_counts_hits_and_day_events(self):
        w = self._run("fixed", {"k": 12, "fam": list(tide.FAMILIES)}, steps=200)
        log = w.flags["_tide"]["log"]
        self.assertTrue(any(e["ev"] for e in log[:-1]))          # 過完的日子都記了當天的事
        for e in log[:-1]:
            for t in e["ev"]:
                self.assertIn(t, {f["type"] for f in w.facts.values() if f["day"] == e["day"]})
        hits = sum(c[5] for e in log for k, c in e["n"].items() if k == "bustle")
        calls = sum(c[1] for e in log for k, c in e["n"].items() if k == "bustle")
        self.assertTrue(0 < hits <= calls)
        for e in log:
            for k, c in e["n"].items():
                self.assertEqual(len(c), 6, k)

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

    def test_wide_shapes(self):
        flat = [4, 5] * 15
        clumped = [3] * 12 + [12, 14, 12] + [3] * 15
        a, b = tidestats.metrics_wide(flat), tidestats.metrics_wide(clumped)
        self.assertLess(a["peak3"], b["peak3"])
        self.assertLess(a["cv"], b["cv"])
        self.assertEqual(a["hot"], 0)

    def test_econ_run_unchanged_without_hooks(self):
        from rpg import econ

        r = econ.run(4, "peddler", 3)
        self.assertNotIn("world", r)
        self.assertEqual(r, econ.run(4, "peddler", 3, setup=lambda w: None, on_day=lambda w: None))

    def test_longer_run_prefix_is_shorter_run(self):
        """第三輪用 120 天的局切出 30、60 天：同一局的前段跟跑多久無關。"""
        short = tidestats.run(6, 4, "fixed", {"k": 12, "fam": tidestats.B_FAM})
        long = tidestats.run(6, 7, "fixed", {"k": 12, "fam": tidestats.B_FAM})
        self.assertEqual(short["daily"], long["daily"][:4])
        self.assertEqual(short["wide"], long["wide"][:4])

    def test_classify_separates_obvious_shapes(self):
        a = [tidestats.metrics(([0, 1] * 15)) for _ in range(5)]
        b = [tidestats.metrics([0] * 12 + [3, 4, 3] + [0] * 15) for _ in range(5)]
        res = tidestats.classify({"a": a, "b": b}, {"a": a, "b": b})
        self.assertEqual(res["acc"], {"a": 1.0, "b": 1.0})


if __name__ == "__main__":
    unittest.main()


class NetTests(unittest.TestCase):
    """第 2 支：整數小網路。不擲骰、同輸入同輸出、全零＝沒有潮汐、不讀玩家、倍率夾在 ×0.5～×2。"""

    def test_blank_net_is_no_tide(self):
        a = tidestats.run(5, 6)
        b = tidestats.run(5, 6, "net", {"net": tidenet.blank(), "fam": tidestats.NET_FAM})
        self.assertEqual(a["daily"], b["daily"])
        self.assertEqual(a["wide"], b["wide"])

    def test_forward_is_integer_bounded_and_pure(self):
        rng = tidenet.train_rng("test")
        pick = random.Random(3)
        for _ in range(20):
            net = tidenet.mutate(tidenet.random_net(rng), rng, 20)
            x = [pick.randint(0, 15) for _ in range(tidenet.N_IN)]
            m1, mem1 = tidenet.forward(net, x)
            self.assertEqual((m1, mem1), tidenet.forward(net, list(x)))
            self.assertEqual(len(m1), len(tidenet.FAM))
            self.assertTrue(all(tide.LO <= v <= tide.HI and isinstance(v, int) for v in m1))
            self.assertTrue(all(0 <= v <= 15 for v in mem1))
            for part in ("w1", "w2"):
                self.assertTrue(all(-tidenet.WMAX <= v <= tidenet.WMAX for r in net[part] for v in r))

    def test_net_run_reproducible_and_leaves_rng_count(self):
        net = tidenet.mutate(tidenet.random_net(tidenet.train_rng("t2")), tidenet.train_rng("t3"), 10)
        p = {"net": net, "fam": tidestats.NET_FAM}
        a = tidestats.run(8, 5, "net", p, keep_world=True)
        b = tidestats.run(8, 5, "net", p, keep_world=True)
        self.assertEqual(a["daily"], b["daily"])
        self.assertEqual(a["world"].flags["_tide"], b["world"].flags["_tide"])
        for e in a["world"].flags["_tide"]["log"]:
            self.assertEqual(e["m"]["shock"], tide.STEP)          # 鎮外衝擊不推

    def test_net_does_not_read_player(self):
        w = play(new_world(11, "peddler"), 80)
        tide.attach(w, "net", net=tidenet.mutate(tidenet.random_net(tidenet.train_rng("t4")), tidenet.train_rng("t5"), 10),
                    fam=tidestats.NET_FAM)
        w2 = w.clone()
        w2.player["money"] += 500
        w2.add_fact("fight", {"attacker": "player", "victim": next(iter(w2.npcs))}, place="market")
        o1, o2 = tide.observe(w), tide.observe(w2)
        st1, st2 = copy.deepcopy(w.flags["_tide"]), copy.deepcopy(w2.flags["_tide"])
        self.assertEqual(tide.SCHEDULES["net"](w, st1, o1), tide.SCHEDULES["net"](w2, st2, o2))

    def test_trained_weights_load(self):
        from rpg.tide_weights import WEIGHTS

        for f in tidestats.FLAVORS:
            net = WEIGHTS[f]
            self.assertEqual(len(net["w1"]), tidenet.N_HID)
            self.assertEqual(len(net["w1"][0]), tidenet.N_IN)
            self.assertEqual(len(net["w2"]), tidenet.N_OUT)
        r = tidestats.run(4, 4, "net", {"flavor": "classic", "fam": tidestats.NET_FAM})
        self.assertEqual(len(r["daily"]), 4)


class RetrainTests(unittest.TestCase):
    """網路重練：模仿手寫、篩掉改不到世界的突變。"""

    def test_same_daily_multipliers_means_same_world(self):
        """篩突變的前提：兩份網路在同一局每天給的倍率都一樣，世界就一模一樣。"""
        a = tidenet.mutate(tidenet.random_net(tidenet.train_rng("r1")), tidenet.train_rng("r2"), 10)
        ra = tidestats.run(12, 6, "net", {"net": a, "fam": tidestats.NET_FAM}, keep_world=True)
        seq = [(o, k) for o, k, _ in ra["seq"]]
        rng = tidenet.train_rng("r3")
        for _ in range(200):
            b = tidenet.mutate(a, rng)
            if tidenet.rollout(b, seq) == [m for _, _, m in ra["seq"]] and tidenet.differs(a, b):
                rb = tidestats.run(12, 6, "net", {"net": b, "fam": tidestats.NET_FAM}, keep_world=True)
                self.assertEqual(ra["daily"], rb["daily"])
                for r in (ra, rb):              # 權重本身存在 _tide 裡，當然不一樣；其他全部要一樣
                    r["world"].flags["_tide"]["params"].pop("net")
                self.assertEqual(ra["world"].state_hash(), rb["world"].state_hash())
                return
        self.skipTest("沒找到不改倍率的突變")

    def test_imitate_never_gets_worse(self):
        r = tidestats.run(13, 12, "space", {"gap": 2, "low": 4, "high": 10, "fam": tidestats.NET_FAM})
        data = [([(o, k) for o, k, _ in r["seq"]], [m for _, _, m in r["seq"]])]
        e0, _ = tidenet.imitation_loss(tidenet.blank(), data)
        net = tidenet.imitate(data, 200, tag="test")
        self.assertLessEqual(tidenet.imitation_loss(net, data)[0], e0)
