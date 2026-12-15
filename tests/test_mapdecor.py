"""地圖的畫面裝飾（mapdecor）：同一張地圖畫出來一樣、不碰地圖與世界、東西擺在該擺的地方。"""

import json
import random
import unittest

import support  # noqa: F401  （保留種子的檢查）

from rpg import mapdecor, mapgen
from rpg.content.townplan import TOWN


def gen(s):
    return mapgen.generate(s, TOWN)


class Decor(unittest.TestCase):
    def test_reproducible_and_does_not_touch_the_map(self):
        m = gen(11)
        before = json.dumps(m, sort_keys=True)
        state = random.getstate()
        a = mapdecor.decorate(m)
        self.assertEqual(random.getstate(), state)              # 不碰全域亂數
        self.assertEqual(json.dumps(m, sort_keys=True), before)  # 不改地圖
        self.assertEqual(json.dumps(a, sort_keys=True), json.dumps(mapdecor.decorate(gen(11)), sort_keys=True))
        self.assertEqual(json.loads(json.dumps(a)), a)

    def test_things_are_where_they_belong(self):
        for s in range(1, 16):
            m = gen(s)
            d = mapdecor.decorate(m)
            t = m["town"]
            L, T, R, B = 10 * t["x"], 10 * t["y"], 10 * (t["x"] + t["w"] + 1), 10 * (t["y"] + t["h"] + 1)

            def in_town(x, y):
                return L <= x <= R and T <= y <= B
            # 坊裡的屋都在自己的坊裡
            byid = {b["id"]: b for b in m["blocks"]}
            for bid, bd in d["blocks"].items():
                bx, by, bw, bh = (v * 10 for v in byid[bid]["rect"])
                self.assertTrue(bd["items"], (s, bid))
                for it in bd["items"]:
                    x, y = it["r"][0], it["r"][1]
                    self.assertTrue(bx <= x <= bx + bw and by <= y <= by + bh, (s, bid, it))
            # 不同的坊看起來不同：至少有三種畫法
            self.assertGreaterEqual(len({bd["style"] for bd in d["blocks"].values()}), 3, s)
            # 鎮外的東西都在城牆外；路從城門出去
            for f in d["fields"]:
                self.assertFalse(in_town(f["r"][0] + f["r"][2] // 2, f["r"][1] + f["r"][3] // 2), s)
            for g in d["mountains"]:
                self.assertFalse(in_town(g["x"], g["y"]), s)
            gates = [g for g in m["gates"] if g["node"]]
            self.assertEqual(len(d["roads"]), len(gates), s)
            self.assertTrue(d["ferries"], s)                         # 每張圖至少一個渡口
            for v in d["villages"]:
                self.assertFalse(in_town(*v["xy"]), s)

    def test_mountains_follow_height(self):
        """山畫在高的地方：每座山腳下的高度都在全圖的上半，越高的地方山越大。"""
        for s in range(1, 11):
            m = gen(s)
            d = mapdecor.decorate(m)
            self.assertTrue(d["mountains"], s)
            self.assertTrue(all(g["v"] >= 0.5 for g in d["mountains"]), s)
            hi = [g["h"] for g in d["mountains"] if g["v"] >= 0.8]
            lo = [g["h"] for g in d["mountains"] if g["v"] < 0.65]
            if hi and lo:
                self.assertGreater(sum(hi) / len(hi), sum(lo) / len(lo), s)


if __name__ == "__main__":
    unittest.main()
