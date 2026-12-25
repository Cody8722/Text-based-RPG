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


class ErrandTests(unittest.TestCase):
    """推「出門做事的頻率」時，替家人買藥、借錢湊錢這種張羅維持原本的份量；其他的事照倍率變。"""

    def _dist(self, w, nid):
        from rpg import behaviors

        rec, picks = [], []

        def fake_roll(pct, kind, lo=None, hi=None):
            rec.append(roll_pct(pct, kind, lo, hi) / 100)
            return len(rec) == 1                      # 出門那一擲中、偷打都沒中 → 走到挑日常事
        w.roll = fake_roll
        w.pick_weighted = lambda items: picks.append(dict(items)) or None
        behaviors.maybe_act(w, nid)
        del w.roll, w.pick_weighted
        p_out, none = rec[0], 1.0
        for r in rec[1:]:
            none *= 1 - r
        wts = {b: x for b, x in picks[0].items() if x > 0}
        errand = p_out * none * sum(wts.get(b, 0) for b in behaviors.NEED_ERRANDS) / sum(wts.values())
        return errand, p_out - errand

    def _world(self):
        from rpg import behaviors

        w = new_world(5, "peddler")
        ids = [i for i, n in w.npcs.items() if n["status"] == "normal" and i != "bai"]
        a, b = ids[0], ids[1]
        w.npcs[a].update(needs=[{"type": "medicine", "for": b, "amount": 5}], money=100, stress=0)
        w.npcs[b]["health"] = 40
        w.medicine_stock = max(w.medicine_stock, 3)
        self.assertGreater(behaviors.BEHAVIORS["medicine"][0](w, w.npcs[a]), 0, "這個人該有買藥的份量")
        return w, a

    def test_errands_keep_their_share(self):
        w, a = self._world()
        e0, o0 = self._dist(copy.deepcopy(w), a)
        self.assertGreater(e0, 0)
        for k in (4, 12):                             # ×0.5、×1.5
            w2 = copy.deepcopy(w)
            tide.attach(w2, "fixed", k=k, fam=["bustle"])
            tide.day_hook(w2)
            e, o = self._dist(w2, a)
            self.assertAlmostEqual(e, e0, places=9)
            self.assertAlmostEqual(o, o0 * k / 8, places=9)

    def test_times_one_is_untouched(self):
        """×1 時走原本那條路（世界一模一樣由 AttachedTests 守），算出來的份量也一樣。"""
        w, a = self._world()
        w2 = copy.deepcopy(w)
        tide.attach(w2, "fixed", k=8, fam=["bustle"])
        tide.day_hook(w2)
        self.assertEqual(self._dist(copy.deepcopy(w), a), self._dist(w2, a))


class PlayFlavorTests(unittest.TestCase):
    """試玩用的開發者指令：只有除錯模式的 POST /api/debug/tide 與 CLI 的 play --tide 掛得上，玩家看不到。"""

    def test_only_dev_paths_call_set_tide(self):
        import pathlib
        import re

        root = pathlib.Path(tide.__file__).parent
        users = sorted(p.name for p in root.rglob("*.py") if re.search(r"\.set_tide\(", p.read_text(encoding="utf-8")))
        self.assertEqual(users, ["cli.py", "server.py"])
        src = (root / "server.py").read_text(encoding="utf-8")
        self.assertIn('if debug and u.path == "/api/debug/tide"', src)

    def test_flavor_attaches_and_view_does_not_show_it(self):
        import json
        import tempfile

        from rpg.game import Game
        from rpg.narrator import Narrator

        with tempfile.TemporaryDirectory() as d:
            g = Game(save_dir=d, narrator=Narrator(mode="off"), autosave=True)
            g.new("peddler", 5, slot=1)
            before = json.dumps(g.current(), ensure_ascii=False, sort_keys=True)
            for f in ("calm", "classic", "random"):
                self.assertEqual(g.set_tide(f), {"tide": f})
                st = tide.state(g.world)
                self.assertEqual((st["driver"], st["params"]["fam"]), (tide.PLAY_FLAVORS[f][0], list(tide.PLAY_FAM)))
                self.assertEqual(json.dumps(g.current(), ensure_ascii=False, sort_keys=True), before)
            g.world = None
            g.resume(1)
            self.assertEqual(tide.state(g.world)["flavor"], "random")     # 進存檔
            self.assertEqual(g.set_tide("off"), {"tide": "off"})
            self.assertIsNone(tide.state(g.world))


class SeenRulerTests(unittest.TestCase):
    """換尺重調（2026-12-25）：久旱推熱只是倍率；新尺只數玩家第一次知道的那一天，同一件事的走樣版本不重算。"""

    def test_guard_pushes_hot_only_after_a_dry_spell(self):
        w = new_world(5, "peddler")
        tide.attach(w, "fixed", k=6, guard=5, fam=list(tide.PLAY_FAM))
        st = w.flags["_tide"]
        real = tide.observe
        try:
            for quiet, want in ((4, 6), (5, tide.HI), (9, tide.HI)):
                tide.observe = lambda w, q=quiet: dict(real(w), quiet=q)
                tide.day_hook(w)
                self.assertEqual({st["m"][f] for f in tide.PLAY_FAM}, {want}, quiet)
        finally:
            tide.observe = real

    def test_seen_counts_first_day_once_and_follows_rumors(self):
        w = new_world(5, "peddler")
        a, b = [i for i, n in w.npcs.items() if n["status"] == "normal"][:2]
        start = w.day
        fid = w.add_fact("fight", {"who": a, "target": b, "victim": b}, importance=3, log=False)
        rid = w.add_fact("fight", {"who": b, "target": a, "victim": a}, importance=3, log=False, truth=False, rumor_of=fid)
        w.player["knows"][rid] = {"day": start + 2, "src": a}
        w.player["knows"][fid] = {"day": start + 4, "src": "witness"}
        seen, own = tidestats.seen_daily(w, start, 10)
        self.assertEqual(seen, [0, 0, 1] + [0] * 7)
        self.assertEqual(sum(own), 0)
        self.assertEqual(tidestats.longest_quiet(seen), 7)

    def test_mingle_player_is_reproducible(self):
        from rpg import econ

        h = [econ.run(11, "peddler", 3, tidestats.mingle(11), keep_world=True)["world"].state_hash() for _ in range(2)]
        self.assertEqual(h[0], h[1])
