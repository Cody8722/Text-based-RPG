"""珠串任務第 1、2 支：珠子帳本只記錄、只推導；熱度只記錄。

守住：推帳本不改世界（雜湊、亂數狀態都不動，每天推一次跟從不推跑出同一個世界）；
每顆珠子的開頭、收的事實、結尾都是世界裡真的事實；串接只指向更早開的珠子；
世界規則與玩家視角都不讀帳本；量測工具不碰保留給人工試玩的種子。
熱度（flags["_beads"]）：拿掉它世界走向一模一樣（GOLDEN 只因多存這張表而變）；整數照份量變淡、淡到 0 就刪；
舊存檔或新局第一次只記起點、不替以前的事加熱；存讀檔前後一樣；前端拿不到。
"""

from __future__ import annotations

import os
import random
import unittest

import json
import sys

import support  # noqa: F401  — 載入時 holdout.arm()
from rpg import beads, beadstats, holdout, sim, view
from rpg import player as P
from rpg.world import World, new_world

sys.path.insert(0, os.path.dirname(__file__))
from test_reproducibility import scripted  # noqa: E402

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
        """世界規則與玩家視角都不讀帳本與熱度；只有 sim 每個時辰叫一次 beads.tick（寫熱度），
        和鎮民挑話題時讀 beads.topic_factor（第 3 支後半：傳聞照熱度，只動挑哪件事講的份量）。"""
        allowed = {"beads.py", "beadstats.py", "cli.py"}
        for name in os.listdir(os.path.join(ROOT, "rpg")):
            if not name.endswith(".py") or name in allowed:
                continue
            with open(os.path.join(ROOT, "rpg", name), encoding="utf-8") as fh:
                src = fh.read()
            self.assertNotIn("_beads", src, name)
            if name == "sim.py":
                src = src.replace("from . import beads\n", "").replace("beads.tick(w)", "")
            if name == "behaviors.py":
                src = src.replace("from . import beads, bonds", "from . import bonds").replace("beads.topic_factor(w, fid)", "")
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



def hash_without_heat(w) -> str:
    c = w.clone()
    c.flags.pop("_beads", None)
    return c.state_hash()[:16]


class BeadHeatTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w = scripted()

    def test_heat_does_not_change_the_world(self):
        """拿掉熱度（tick 換成什麼都不做），世界走向只差在鎮民挑話題：話題份量也一併拿掉（topic_factor 一律 100），
        就一模一樣——熱度本身只記錄、不擲骰，GOLDEN 是因為多存了這張表、再加上照熱度挑話題才變。"""
        orig, orig_topic = beads.tick, beads.topic_factor
        beads.tick = lambda w: None
        beads.topic_factor = lambda w, fid: 100
        try:
            bare = scripted()
        finally:
            beads.tick = orig
        try:
            full = scripted()
        finally:
            beads.topic_factor = orig_topic
        self.assertNotIn("_beads", bare.flags)
        self.assertEqual(bare.state_hash()[:16], hash_without_heat(full))

    def test_tick_does_not_roll(self):
        w = scripted(steps=120)
        rng = w.rng.getstate()
        beads.tick(w)
        self.assertEqual(w.rng.getstate(), rng)

    def test_heat_is_recorded_and_bounded(self):
        heat = self.w.flags["_beads"]["heat"]
        self.assertTrue(heat, "200 步裡應該有麻煩開出來")
        keys = {beads.bead_key(b) for b in beads.scan(self.w)}
        for k, (v, heavy) in heat.items():
            self.assertIn(k, keys)
            self.assertIsInstance(v, int)
            self.assertTrue(0 < v <= beads.HEAT_MAX)
            self.assertIn(heavy, (0, 1))
        self.assertEqual(self.w.flags["_beads"]["upto"], self.w.fact_seq)

    def test_heat_fades_by_weight_and_is_dropped_at_zero(self):
        w = scripted(steps=60)
        st = w.flags["_beads"]
        st["heat"] = {"theft:x": [5000, 0], "feud:y": [5000, 1], "lost:z": [1, 0]}
        st["seen"] = [beads.bead_key(x) for x in beads.scan(w)]
        st["upto"] = w.fact_seq
        beads.tick(w)
        self.assertEqual(st["heat"]["theft:x"][0], 5000 * beads.KEEP["light"] // 100)
        self.assertEqual(st["heat"]["feud:y"][0], 5000 * beads.KEEP["heavy"] // 100)
        self.assertNotIn("lost:z", st["heat"])

    def test_old_save_starts_from_now(self):
        """舊存檔沒有這張表：第一次只記下目前的事實編號，以前的事不加熱。"""
        a = scripted(steps=150)
        d = a.to_dict()
        d["flags"].pop("_beads")
        b = World.from_dict(d, text=a.text_to_dict())
        beads.tick(b)
        self.assertEqual(b.flags["_beads"]["upto"], b.fact_seq)
        self.assertEqual(b.flags["_beads"]["heat"], {})
        self.assertEqual(b.flags["_beads"]["seen"], [beads.bead_key(x) for x in beads.scan(b)])

    def test_every_bead_heats_once_it_is_recognised(self):
        """開頭那條事實早於認出來的那一刻（例如等捕頭立案）也要熱起來；認過的不會因為淡掉又被當新的。"""
        w = scripted()
        st = w.flags["_beads"]
        self.assertEqual(len(st["seen"]), len(set(st["seen"])))
        keys = [beads.bead_key(b) for b in beads.scan(w)]
        for k in keys:
            self.assertIn(k, st["seen"])
        before = dict(st["heat"])
        st["upto"] = w.fact_seq
        beads.tick(w)
        for k, (v, _) in st["heat"].items():
            self.assertLessEqual(v, before[k][0])     # 沒有新事實：只會變淡，不會有哪顆又熱起來

    def test_survives_save_and_load(self):
        a = scripted(steps=80)
        b = World.from_dict(json.loads(json.dumps(a.to_dict())), text=a.text_to_dict())
        sim.advance(a, 40)
        sim.advance(b, 40)
        self.assertEqual(a.flags["_beads"], b.flags["_beads"])

    def test_old_town_keeps_heat_too(self):
        w = scripted(steps=120, map_version=0)
        self.assertIn("_beads", w.flags)

    def test_player_view_has_no_heat(self):
        out = json.dumps(view.build(self.w), ensure_ascii=False)
        self.assertNotIn("_beads", out)
        self.assertNotIn("熱度", out)

    def test_report_has_heat(self):
        r = beadstats.report(2, 6, "work")
        self.assertIn("all", r["hot"])
        lines = beadstats.report_lines(r)
        self.assertTrue(any("只算知道、還沒了結、而且還熱的" in x for x in lines))


if __name__ == "__main__":
    unittest.main()


class BeadTopicTests(unittest.TestCase):
    """第 3 支後半：傳聞照熱度、還在進行的事冷得慢。"""

    @classmethod
    def setUpClass(cls):
        cls.w = scripted()

    def test_hot_talked_about_more_cold_less(self):
        w = self.w.clone()
        st = w.flags["_beads"]
        k, fid = next((k, f) for f, k in sorted(st["of"].items()) if k in st["heat"])
        st["heat"][k][0] = beads.HEAT_MAX
        self.assertEqual(beads.topic_factor(w, fid), beads.TOPIC_MAX)
        st["heat"][k][0] = 0
        self.assertEqual(beads.topic_factor(w, fid), beads.TOPIC_MIN)
        del st["heat"][k]
        self.assertEqual(beads.topic_factor(w, fid), beads.TOPIC_MIN, "冷到沒有熱度了：照樣少人講")
        loose = next(f for f in sorted(w.facts) if f not in st["of"] and not w.facts[f].get("rumor_of"))
        self.assertEqual(beads.topic_factor(w, loose), 100, "不屬於任何珠子的事不動")

    def test_rumor_follows_its_original(self):
        w = self.w.clone()
        st = w.flags["_beads"]
        fid = next(f for f, k in sorted(st["of"].items()) if k in st["heat"])
        rid = w.add_fact(w.facts[fid]["type"], dict(w.facts[fid]["roles"]), data=dict(w.facts[fid]["data"]),
                         truth=False, rumor_of=fid, log=False)
        self.assertEqual(beads.topic_factor(w, rid), beads.topic_factor(w, fid))

    def test_topic_weight_does_not_touch_willingness(self):
        """熱度只改挑哪件事的份量：肯講的事一件也沒多、沒少。"""
        w = self.w.clone()
        tellers = [i for i in sorted(w.npcs) if w.npcs[i]["status"] == "normal"][:8]
        listener = "player"
        from rpg import behaviors

        before = {t: {f for f, _ in behaviors.shareable(w, t, listener)} for t in tellers}
        orig = beads.topic_factor
        beads.topic_factor = lambda w_, f: 100
        try:
            flat = {t: {f for f, _ in behaviors.shareable(w, t, listener)} for t in tellers}
        finally:
            beads.topic_factor = orig
        self.assertEqual(before, flat)

    def test_live_matters_cool_slower(self):
        w = self.w.clone()
        st = w.flags["_beads"]
        acc = next((k for k in st["seen"] if k.startswith("accused:")), None)
        if acc is None:
            self.skipTest("這局沒有指認")
        fid = acc.split(":", 1)[1]
        f = w.facts[fid]
        crime = f["data"]["crime"]
        for c in w.cases.values():
            if c.get("crime") == crime:
                c["status"] = "open"
        self.assertTrue(beads.live(w, acc))
        st["heat"][acc] = [6000, 0]
        rng = w.rng.getstate()
        beads.tick(w)
        self.assertEqual(st["heat"][acc][0], 6000 * beads.KEEP_LIVE // 100)
        for c in w.cases.values():
            if c.get("crime") == crime:
                c["status"] = "cold"
        w.flags["_inquiries"] = []
        self.assertFalse(beads.live(w, acc))
        beads.tick(w)
        self.assertEqual(st["heat"][acc][0], (6000 * beads.KEEP_LIVE // 100) * beads.KEEP["light"] // 100)
        self.assertEqual(w.rng.getstate(), rng, "熱度不擲骰")
