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
            wx, wy = [p[0] for p in t["wall"]], [p[1] for p in t["wall"]]
            L, T, R, B = min(wx), min(wy), max(wx), max(wy)      # 城牆會依地勢外凸，用城牆的外框

            def in_town(x, y):
                return L <= x <= R and T <= y <= B
            # 坊裡的屋都在自己的坊裡
            byid = {b["id"]: b for b in m["blocks"]}
            for bid, bd in d["blocks"].items():
                if bid == "outer":
                    continue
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
            # 山不是同一個三角形：大小、寬高比、峰頭數都有變化
            self.assertGreater(len({len(g["shades"]) for g in d["mountains"]}), 1, s)
            self.assertGreater(len({round(g["w"] / max(1, g["h"]), 1) for g in d["mountains"]}), 3, s)
            self.assertGreater(max(g["h"] for g in d["mountains"]), 2 * min(g["h"] for g in d["mountains"]), s)
            for g in d["mountains"]:
                self.assertGreaterEqual(len(g["pts"]), 5, s)

    def test_space_inside_the_wall_is_used(self):
        """城牆往外凸出來的那圈地有屋舍、菜園、樹，都在牆裡、坊格外圈街以外，不壓在出城門的大街上。"""
        for s in range(1, 16):
            m = gen(s)
            d = mapdecor.decorate(m)
            t = m["town"]
            e = t["grid"] * t["pitch"]
            lo_x, hi_x, lo_y, hi_y = 10 * t["x"] + 5, 10 * (t["x"] + e) + 5, 10 * t["y"] + 5, 10 * (t["y"] + e) + 5
            items = d["blocks"]["outer"]["items"]
            wx, wy = [p[0] for p in t["wall"]], [p[1] for p in t["wall"]]
            band = (max(wx) - min(wx)) * (max(wy) - min(wy)) - (hi_x - lo_x) * (hi_y - lo_y)
            if band > 4000:
                self.assertGreater(len(items), 10, s)
            for it in items:
                x, y = it["r"][0], it["r"][1]
                self.assertTrue(mapdecor._inside(t["wall"], x, y), (s, it))
                self.assertFalse(lo_x - 3 < x < hi_x + 3 and lo_y - 3 < y < hi_y + 3, (s, it))

    def test_river_comes_down_from_the_hills(self):
        """河的源頭比出口高（水往低處流）；源頭那段收細，從源頭有山溪往更高的地方爬。"""
        for s in range(1, 21):
            m = gen(s)
            d = mapdecor.decorate(m)
            c = m["coarse"]
            n, f = c["n"], m["size"] // c["n"] * 10

            def hgt(p):
                return c["h"][min(n - 1, p[1] // f) * n + min(n - 1, p[0] // f)]
            line = m["river"]["line"]
            self.assertGreater(hgt(line[0]), hgt(line[-1]), s)
            ws = d["river_w"]
            self.assertEqual(len(ws), len(m["river"]["w"]), s)
            self.assertLess(ws[0], m["river"]["w"][0] + 1, s)
            self.assertLessEqual(ws[0], 4, s)
            self.assertEqual(ws[-1], m["river"]["w"][-1], s)
            src = [st for st in d["streams"] if st["pts"][0] == list(line[0])]
            self.assertTrue(src, s)
            self.assertGreaterEqual(hgt(src[0]["pts"][-1]), hgt(line[0]), s)


if __name__ == "__main__":
    unittest.main()
