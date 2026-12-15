"""地圖接進世界（rpg/townmap.py，第 3 支）。

- 新開的局有地圖，地圖存在 world 裡、進存檔、進雜湊；同一個種子長同一張鎮。
- 相鄰地點照地圖：每個地點都走得到別的地點，整張圖連通。
- 走路照路程花時間；舊的「地圖版本 0」照舊一步 COST["move"]。
- NPC 沿街走：一個時辰走不完就停在街道節點上，下個時辰接著走。
"""

import json
import unittest

import support  # noqa: F401  （載入時擋保留種子）

from rpg import player as player_mod
from rpg import sim, townmap
from rpg.content.locations import LOCATIONS
from rpg.world import COST, TICKS_PER_PERIOD, World, new_world

SEEDS = range(1, 13)


class MapInWorldTests(unittest.TestCase):
    def test_new_world_has_map_saved_and_hashed(self):
        w = new_world(7, "scholar")
        self.assertEqual(townmap.version(w), 1)
        self.assertIn("map", w.to_dict())
        w2 = World.from_dict(json.loads(json.dumps(w.to_dict())))
        self.assertEqual(w2.map, w.map)
        self.assertEqual(w2.state_hash(), w.state_hash())

    def test_same_seed_same_map(self):
        a, b = new_world(11, "scholar"), new_world(11, "peddler")
        self.assertEqual(a.map, b.map)
        self.assertNotEqual(new_world(12, "scholar").map, a.map)

    def test_map_does_not_touch_shared_rng(self):
        """地圖用自己的亂數（map:{seed}），不動 random 模組的共用亂數。"""
        import random

        from rpg import mapgen
        from rpg.content.townplan import TOWN

        random.seed(123)
        before = random.getstate()
        mapgen.generate(321, TOWN)
        self.assertEqual(random.getstate(), before)

    def test_every_place_on_map_and_connected(self):
        for s in SEEDS:
            w = new_world(s, "scholar")
            places = [p for p in LOCATIONS if p in w.map["places"]]
            self.assertEqual(sorted(places), sorted(LOCATIONS), s)
            for p in places:
                nb = townmap.neighbors(w, p)
                self.assertTrue(nb, (s, p))
                for q in nb:
                    self.assertIn(p, townmap.neighbors(w, q), (s, p, q))
            for p in places:
                for q in places:
                    if p != q:
                        self.assertTrue(townmap.route(w, p, q), (s, p, q))

    def test_move_time_follows_distance(self):
        far_seen = False
        for s in SEEDS:
            w = new_world(s, "scholar")
            for p in LOCATIONS:
                for q in townmap.neighbors(w, p):
                    t = townmap.move_ticks(w, p, q)
                    self.assertGreaterEqual(t, 1)
                    self.assertEqual(t, townmap.move_ticks(w, q, p))
                    far_seen |= t > COST["move"]
        self.assertTrue(far_seen, "地圖上總有比原本一步更遠的鄰居")

    def test_player_move_spends_route_time(self):
        w = new_world(3, "scholar")
        sim.advance(w, TICKS_PER_PERIOD)
        here = w.player["location"]
        dest = townmap.neighbors(w, here)[-1]
        want = townmap.move_ticks(w, here, dest)
        before = w.clock
        player_mod.perform(w, f"move:{dest}")
        if not w.pending:
            self.assertEqual(w.clock - before, want)
            self.assertEqual(w.player["location"], dest)

    def test_old_town_version_0(self):
        w = new_world(4, "scholar", map_version=0)
        self.assertEqual(townmap.version(w), 0)
        self.assertNotIn("map", w.to_dict())
        for p in LOCATIONS:
            self.assertEqual(townmap.neighbors(w, p), LOCATIONS[p]["neighbors"])
            for q in LOCATIONS[p]["neighbors"]:
                self.assertEqual(townmap.move_ticks(w, p, q), COST["move"])


class WalkingTests(unittest.TestCase):
    def test_npcs_stop_on_road_when_far(self):
        """走不完的人停在街道節點上，location 是 None；沒有人憑空跳到很遠的地方。"""
        on_road = 0
        for s in SEEDS:
            w = new_world(s, "scholar")
            nodes = set(w.map["graph"]["nodes"])
            for _ in range(24):
                before = {nid: (n.get("location"), n.get("road")) for nid, n in w.npcs.items()}
                sim.advance(w, TICKS_PER_PERIOD)
                w.pending = None
                for nid, n in w.npcs.items():
                    if n["status"] != "normal":
                        continue
                    if n.get("location") is None:
                        on_road += 1
                        self.assertIn(n.get("road"), nodes, (s, nid))
                        loc, road = before.get(nid, (None, None))
                        start = townmap.door(w, loc) if loc in w.map["places"] else road
                        if start in nodes:
                            self.assertLessEqual(townmap.node_ticks(w, start, n["road"]), TICKS_PER_PERIOD)
        self.assertGreater(on_road, 0, "總有人一個時辰走不到，停在路上")

    def test_walker_not_present_anywhere(self):
        w = new_world(9, "scholar")
        n = next(iter(w.npcs.values()))
        n["location"], n["road"] = None, w.map["graph"]["nodes"] and sorted(w.map["graph"]["nodes"])[0]
        for loc in LOCATIONS:
            self.assertNotIn(n["id"], w.present_npcs(loc))

    def test_walk_npc_arrives_when_close(self):
        w = new_world(2, "scholar")
        n = next(m for m in w.npcs.values() if m["status"] == "normal" and m.get("location") in w.map["places"])
        here = n["location"]
        q = townmap.neighbors(w, here)[0]
        if townmap.move_ticks(w, here, q) <= TICKS_PER_PERIOD:
            townmap.walk_npc(w, n, q)
            self.assertEqual(n["location"], q)
            self.assertNotIn("road", n)


if __name__ == "__main__":
    unittest.main()
