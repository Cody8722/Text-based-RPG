"""人流熱力圖（rpg/footfall.py）：只記錄、不改世界；同種子同輸入一定一樣；舊鎮不記；前端拿不到。"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))

from rpg import footfall, sim, view  # noqa: E402
from rpg.world import World  # noqa: E402
from test_reproducibility import scripted  # noqa: E402


def hash_without_footfall(w) -> str:
    c = w.clone()
    c.flags.pop("_footfall", None)
    return c.state_hash()[:16]


class FootfallTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.w = scripted()

    def test_records_every_period(self):
        ds = footfall.days(self.w)
        self.assertTrue(ds, "有地圖的局要有人流紀錄")
        for d in ds[1:-1]:          # 第一天從開局那一刻才開始記，最後一天還沒過完
            for p in range(6):
                self.assertIsNotNone(footfall.period(self.w, d, p), f"第 {d} 日時辰 {p} 沒記到")

    def test_counts_add_up(self):
        """每個時辰：進的人數＝流向裡到某區的人次，出的＝從某區走的人次；在場總數＝那時在鎮上的人數。"""
        for d in footfall.days(self.w):
            for p in range(6):
                rec = footfall.period(self.w, d, p)
                if rec is None:
                    continue
                ins = sum(v[1] for v in rec["z"].values())
                outs = sum(v[2] for v in rec["z"].values())
                to_zone = sum(n for k, n in rec["m"].items() if not k.endswith(">" + footfall.OUTSIDE))
                from_zone = sum(n for k, n in rec["m"].items() if not k.startswith(footfall.OUTSIDE + ">"))
                self.assertEqual(ins, to_zone)
                self.assertEqual(outs, from_zone)
                for v in rec["z"].values():
                    self.assertTrue(all(x >= 0 for x in v))
        last = footfall.days(self.w)[-1]
        per = max(int(p) for p in self.w.flags["_footfall"]["days"][str(last)])
        self.assertEqual(sum(footfall.present(self.w, last, per).values()), len(footfall.snapshot(self.w)))

    def test_recording_does_not_change_the_world(self):
        """拿掉記錄（record 換成什麼都不做），世界走向一模一樣：GOLDEN 只是因為多存了這張表才變。"""
        orig = footfall.record
        footfall.record = lambda w: None
        try:
            bare = scripted()
        finally:
            footfall.record = orig
        self.assertNotIn("_footfall", bare.flags)
        self.assertEqual(bare.state_hash()[:16], hash_without_footfall(self.w))

    def test_same_seed_same_map(self):
        again = scripted()
        self.assertEqual(again.flags["_footfall"], self.w.flags["_footfall"])

    def test_survives_save_and_load(self):
        a = scripted(steps=80)
        b = World.from_dict(json.loads(json.dumps(a.to_dict())), text=a.text_to_dict())
        sim.advance(a, 40)
        sim.advance(b, 40)
        self.assertEqual(a.flags["_footfall"], b.flags["_footfall"])

    def test_old_town_records_nothing(self):
        w = scripted(steps=60, map_version=0)
        self.assertNotIn("_footfall", w.flags)

    def test_old_save_starts_lazily(self):
        a = scripted(steps=60)
        d = a.to_dict()
        d["flags"].pop("_footfall")
        b = World.from_dict(d, text=a.text_to_dict())
        sim.advance(b, 12)
        self.assertTrue(footfall.days(b))

    def test_keeps_only_recent_days(self):
        w = scripted(steps=10)
        sim.advance(w, 6 * 6 * (footfall.KEEP_DAYS + 5))
        ds = footfall.days(w)
        self.assertLessEqual(len(ds), footfall.KEEP_DAYS)
        self.assertEqual(ds[-1], w.day)

    def test_player_view_has_no_footfall(self):
        out = json.dumps(view.build(self.w), ensure_ascii=False)
        self.assertNotIn("_footfall", out)
        self.assertNotIn('"m": {', out)

    def test_table_prints(self):
        d = footfall.days(self.w)[0]
        lines = footfall.table_lines(self.w, d)
        self.assertIn("清晨", lines[1])
        self.assertTrue(any("大街與城門口" in ln for ln in lines))


if __name__ == "__main__":
    unittest.main()
