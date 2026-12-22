"""城鎮地圖產生器（rpg/mapgen.py）：可重現、硬條件、不碰世界。

這一支還沒接進世界，所以這裡只守地圖本身；世界的標準碼由 test_reproducibility.py 守（應該不變）。
完整的 1000 個種子用 `python -m rpg.cli mapgen --check 1000` 跑（約 50 秒），這裡跑少一點。
"""

import heapq
import json
import math
import os
import random
import subprocess
import sys
import time
import unittest

from support import ROOT

from rpg import cli, holdout, mapgen, mapsvg
from rpg.content.townplan import TOWN

CHECK_SEEDS = range(1, 121)


def gen(seed, **kw):
    return mapgen.generate(seed, TOWN, **kw)


def ticks_between(m, a, b):
    nodes = m["graph"]["nodes"]
    adj = {k: [] for k in nodes}
    for x, y, ln, _ in m["graph"]["edges"]:
        adj[x].append((y, ln))
        adj[y].append((x, ln))
    dist = {a: 0}
    pq = [(0, a)]
    while pq:
        d, u = heapq.heappop(pq)
        if u == b:
            return mapgen.travel_ticks(d)
        if d > dist.get(u, 1 << 60):
            continue
        for v, ln in adj[u]:
            if d + ln < dist.get(v, 1 << 60):
                dist[v] = d + ln
                heapq.heappush(pq, (d + ln, v))
    return None


class Reproducible(unittest.TestCase):
    def test_same_seed_same_map(self):
        self.assertEqual(mapgen.map_hash(gen(7)), mapgen.map_hash(gen(7)))

    def test_hash_seed_does_not_leak(self):
        """換 PYTHONHASHSEED（set／dict 的順序）也長出同一個鎮。"""
        code = ("import sys; sys.path.insert(0, %r); from rpg import mapgen; from rpg.content.townplan import TOWN; "
                "print(','.join(mapgen.map_hash(mapgen.generate(s, TOWN)) for s in (3, 11, 42)))" % ROOT)
        outs = set()
        for hs in ("0", "1", "12345"):
            env = dict(os.environ, PYTHONHASHSEED=hs)
            outs.add(subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True,
                                    check=True).stdout.strip())
        self.assertEqual(len(outs), 1, outs)

    def test_different_seeds_differ(self):
        hashes = {mapgen.map_hash(gen(s)) for s in range(1, 13)}
        self.assertEqual(len(hashes), 12)

    def test_does_not_touch_global_random(self):
        before = random.getstate()
        gen(5)
        self.assertEqual(before, random.getstate())

    def test_json_native(self):
        m = gen(9)
        self.assertEqual(json.loads(json.dumps(m)), m)


class HardConditions(unittest.TestCase):
    def test_every_seed_passes(self):
        bad = {}
        for s in CHECK_SEEDS:
            problems = mapgen.check(gen(s), TOWN)
            if problems:
                bad[s] = problems
        self.assertEqual(bad, {})

    def test_shape(self):
        m = gen(4)
        self.assertEqual(len(m["blocks"]), TOWN["grid"] ** 2)
        self.assertIn(len(m["market"]), (1, 2))
        self.assertEqual({p["id"] for p in TOWN["places"]}, set(m["places"]))
        self.assertEqual(m["places"]["market"]["block"], m["market"][0])
        self.assertIn(m["places"]["tavern"]["block"], m["market"])           # 第 4 題：酒館在市裡
        for pid in ("inn", "pharmacy", "dojo", "mansion", "dock"):
            self.assertNotIn(m["places"][pid]["block"], m["market"])        # 其他在坊裡
        self.assertTrue(any(mm["name"] == "長街" and mm["long"] for mm in m["mains"]))   # 第 13 題
        self.assertEqual(m["places"]["gate"]["node"], next(g["node"] for g in m["gates"] if g["to"] == "road"))
        self.assertEqual(len(m["coarse"]["h"]), m["coarse"]["n"] ** 2)

    def test_dock_by_the_river_and_mountain_gate_faces_mountain(self):
        for s in range(1, 31):
            m = gen(s)
            g = next(g for g in m["gates"] if g["to"] == "mountain")
            self.assertEqual(g["side"], m["mountain"], s)
            x, y = m["places"]["dock"]["xy"]
            # 河道座標是十分之一格；碼頭那格離河岸（中心線減半個河寬）不超過三格
            near = min(math.isqrt((10 * x + 5 - rx) ** 2 + (10 * y + 5 - ry) ** 2) - w // 2
                       for (rx, ry), w in zip(m["river"]["line"], m["river"]["w"]))
            self.assertLessEqual(near, 30, s)

    def test_river_bends_and_crosses_the_town(self):
        """河道是平滑會彎的曲線、粗細有變化；從鎮的一邊進、另一邊出，靠近鎮中心。"""
        for s in range(1, 31):
            m = gen(s)
            pts, ws = m["river"]["line"], m["river"]["w"]
            self.assertEqual(len(pts), len(ws), s)
            self.assertGreater(max(ws) - min(ws), 4, s)
            sharp = 0
            for (x1, y1), (x2, y2), (x3, y3) in zip(pts, pts[1:], pts[2:]):
                ax, ay, bx, by = x2 - x1, y2 - y1, x3 - x2, y3 - y2
                if ax * bx + ay * by < 0:          # 轉超過 90 度
                    sharp += 1
            self.assertEqual(sharp, 0, s)
            t = m["town"]
            L, R, T, B = 10 * t["x"], 10 * (t["x"] + t["w"]), 10 * t["y"], 10 * (t["y"] + t["h"])
            inside = [k for k, (x, y) in enumerate(pts) if L <= x < R and T <= y < B]
            self.assertEqual(inside[-1] - inside[0] + 1, len(inside), s)      # 只進出一次
            cx, cy = (L + R) // 2, (T + B) // 2
            self.assertLessEqual(min(abs(pts[k][0] - cx) + abs(pts[k][1] - cy) for k in inside) // 10,
                                 t["w"] // 4 + 2, s)          # 河道線靠中心，河岸再彎個一兩格

    def test_canal_follows_the_grid(self):
        """城裡的河整治過、大致順著一條（或轉一個直角的兩條）街線，但河岸自然彎、不吸在格線上；
        被河切到的坊照規則削角：剩下的是一整塊、至少 WATER_KEEP%，不留切斷的殘角；
        大街不跟河道同一條線；水門開在河道口，離城門至少一個坊距。"""
        def area(p):
            return abs(sum(p[i][0] * p[i - 1][1] - p[i - 1][0] * p[i][1] for i in range(len(p)))) / 2
        bent = 0
        for s in range(1, 41):
            m = gen(s)
            t = m["town"]
            for b in m["blocks"]:
                if b["kind"] == "water":
                    self.assertIsNone(b["shape"], s)
                    continue
                if b["shape"]:
                    self.assertTrue(b["cut"], s)
                    x, y, w, h = b["rect"]
                    self.assertGreaterEqual(area(b["shape"]) / (w * h * 100), mapgen.WATER_KEEP / 100 - 0.01, s)
            L, R, T, B = 10 * t["x"], 10 * (t["x"] + t["w"]), 10 * t["y"], 10 * (t["y"] + t["h"])
            xs = {10 * (t["x"] + g * t["pitch"]) + 5 for g in range(1, t["grid"])}
            ys = {10 * (t["y"] + g * t["pitch"]) + 5 for g in range(1, t["grid"])}
            inside = [(x, y) for x, y in m["river"]["line"] if L + 15 <= x < R - 15 and T + 15 <= y < B - 15]
            off = [min(min(abs(x - v) for v in xs), min(abs(y - v) for v in ys)) for x, y in inside]
            self.assertLessEqual(max(off), 25, s)              # 離河道那條街線不超過兩格半
            bent += max(off) >= 8                              # 河岸有彎，不是一條直線
            for mm in m["mains"]:
                line = (xs if mm["dir"] == "v" else ys)
                pos = 10 * ((t["x"] if mm["dir"] == "v" else t["y"]) + mm["index"] * t["pitch"]) + 5
                self.assertIn(pos, line)
                on = [p for p in inside if abs((p[0] if mm["dir"] == "v" else p[1]) - pos) <= 2]
                self.assertLess(len(on), len(inside) // 3 + 4, s)   # 大街不跟河道同一條線
            nodes = m["graph"]["nodes"]
            for wg in (g for g in m["gates"] if g["to"] == "water"):
                for cg in (g for g in m["gates"] if g["node"]):
                    (ax, ay), (bx, by) = wg["xy"], nodes[cg["node"]]["xy"]
                    self.assertGreaterEqual(abs(ax - bx) + abs(ay - by), t["pitch"], s)
        self.assertGreaterEqual(bent, 30)

    def test_gate_names_unique(self):
        """同一個鎮的城門名字不重複（兩個水門就叫北水門、南水門）。"""
        for s in range(1, 61):
            names = [g["name"] for g in gen(s)["gates"]]
            self.assertEqual(len(names), len(set(names)), (s, names))

    def test_places_spread_over_wards(self):
        """地點分散：坊夠多時，一個坊只放一個地點（市不算）。"""
        for s in range(1, 41):
            m = gen(s)
            cnt = {}
            for pid, p in m["places"].items():
                if p["block"] and p["block"] not in m["market"]:
                    cnt[p["block"]] = cnt.get(p["block"], 0) + 1
            wards = sum(b["kind"] == "ward" for b in m["blocks"])
            if wards >= len(cnt) + sum(v - 1 for v in cnt.values()):
                self.assertLessEqual(max(cnt.values()), 1, s)

    def test_crossing_town_takes_over_an_hour(self):
        """第 2 題：橫穿整個鎮一個多時辰（一個時辰 6 格）。"""
        G = TOWN["grid"]
        spans = []
        for s in range(1, 41):
            m = gen(s)
            t = ticks_between(m, f"x0{G // 2}", f"x{G}{G // 2}")
            if t is not None:
                spans.append(t)
        spans.sort()
        self.assertGreaterEqual(len(spans), 30)
        self.assertGreaterEqual(spans[len(spans) // 2], 6)
        self.assertLessEqual(spans[len(spans) // 2], 9)

    def test_rolls_clamped(self):
        r = random.Random(1)
        self.assertTrue(any(mapgen.roll(r, 0) for _ in range(2000)))
        self.assertFalse(all(mapgen.roll(r, 100) for _ in range(2000)))

    def test_speed(self):
        # 量的是「長一張地圖要花多少計算」，不是「這台機器此刻有多閒」。
        # 牆上時鐘（perf_counter）會把被別的程式搶走 CPU、虛擬機被宿主暫停的時間都算進來，
        # 同一份程式碼在機器忙時量到 0.20～0.23 秒、空著時 0.14 秒，門檻 0.2 剛好卡在中間。
        # 所以改用這個行程自己用掉的 CPU 時間（process_time），並照 timeit 的慣例
        # 整批跑三輪取最快那輪：干擾只會讓時間變長，最快那輪最接近程式本身的成本。門檻不變。
        rounds = []
        for _ in range(3):
            t = time.process_time()
            for s in range(1, 21):
                gen(s)
            rounds.append((time.process_time() - t) / 20)
        self.assertLess(min(rounds), 0.2, f"三輪每張平均 CPU 秒數：{[round(x, 3) for x in rounds]}")


class TerrainHook(unittest.TestCase):
    def test_given_terrain_grows_a_town(self):
        """給一塊地形就長一個鎮（之後大地圖切下來的那一塊走這條路）。"""
        n = mapgen.SIZE
        heights = mapgen.noise_heights(random.Random("别處"), n, "E")
        m = mapgen.generate(3, TOWN, terrain={"size": n, "heights": heights, "mountain": "E"})
        self.assertEqual(m["mountain"], "E")
        self.assertEqual(mapgen.check(m, TOWN), [])

    def test_bad_terrain_rejected(self):
        with self.assertRaises(ValueError):
            mapgen.generate(1, TOWN, terrain={"size": 64, "heights": [0] * 10})


class LogAndTools(unittest.TestCase):
    def test_log_says_why_it_rerolled(self):
        for s in CHECK_SEEDS:
            log = mapgen.Log()
            m = gen(s, log=log)
            if m["attempt"]:
                self.assertTrue(any("重抽：" in ln for ln in log.lines))
                break
        else:
            self.skipTest("這批種子都沒重抽")
        self.assertTrue(log.lines[-1].endswith(f"（重抽 {m['attempt']} 次）"))

    def test_svg(self):
        svg = mapsvg.render(gen(2), {"inn": "客棧"}, "測試")
        self.assertTrue(svg.startswith("<svg") and svg.endswith("</svg>"))
        self.assertIn("客棧", svg)

    def test_labels_never_forced(self):
        """標籤都找得到不跟別的字疊的地方（擠不下才會被硬塞，硬塞的會標 data-forced）。"""
        from rpg.content.locations import LOCATIONS
        names = {k: v["name"] for k, v in LOCATIONS.items()}
        for s in range(1, 31):
            self.assertNotIn("data-forced", mapsvg.render(gen(s), names), s)


class Wall(unittest.TestCase):
    def test_wall_follows_ground_not_a_box(self):
        """城牆把坊格圍在裡面、經過每個城門，外形不全是正方形。"""
        def inside(poly, x, y):
            c = False
            for i in range(len(poly)):
                (x1, y1), (x2, y2) = poly[i - 1], poly[i]
                if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
                    c = not c
            return c
        boxy = 0
        for s in range(1, 31):
            m = gen(s)
            t, wall = m["town"], m["town"]["wall"]
            e = t["grid"] * t["pitch"]                         # 外圈街的四個轉角都在牆裡
            for x, y in ((t["x"], t["y"]), (t["x"] + e, t["y"]), (t["x"], t["y"] + e), (t["x"] + e, t["y"] + e)):
                self.assertTrue(inside(wall, 10 * x + 5, 10 * y + 5), (s, x, y))
            nodes = m["graph"]["nodes"]
            for g in m["gates"]:
                if g["node"]:
                    gx, gy = nodes[g["node"]]["xy"]
                    near = min(abs(10 * gx + 5 - x) + abs(10 * gy + 5 - y) for x, y in wall)
                    on = any(min(x1, x2) - 6 <= 10 * gx + 5 <= max(x1, x2) + 6 and
                             min(y1, y2) - 6 <= 10 * gy + 5 <= max(y1, y2) + 6
                             for (x1, y1), (x2, y2) in zip(wall, wall[1:] + wall[:1]))
                    self.assertTrue(on or near <= 10, s)
            boxy += len(wall) <= 4
        self.assertLessEqual(boxy, 3)

    def test_cli_refuses_holdout_seeds(self):
        with self.assertRaises(SystemExit) as e:
            cli.main(["mapgen", "--seed", str(holdout.HOLDOUT_MIN)])
        self.assertEqual(e.exception.code, 2)


if __name__ == "__main__":
    unittest.main()
