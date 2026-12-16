"""痕跡層（rpg/trails.py，地圖第 7 支）。"""

import unittest

import support  # noqa: F401  （載入時擋保留種子）

from rpg import player as P, sim, townmap, trails
from rpg.world import TICKS_PER_PERIOD, new_world


def run(w, periods):
    for _ in range(periods):
        sim.advance(w, TICKS_PER_PERIOD)
        w.pending = None


class LayerTests(unittest.TestCase):
    def test_people_leave_paths_and_scent(self):
        w = new_world(42, "peddler")
        run(w, 12)
        t = w.flags["_trails"]
        self.assertTrue(t["path"])
        self.assertTrue(t["scent"])
        for d in [t["path"], t["alarm"]] + list(t["scent"].values()):
            self.assertTrue(all(isinstance(v, int) and 0 < v <= trails.MAX for v in d.values()))

    def test_decay_is_integer_and_touches_no_dice(self):
        w = new_world(42, "peddler")
        t = trails._t(w)
        t["path"]["a|b"] = 1000
        t["alarm"]["a|b"] = 1
        state = w.rng.getstate()
        trails.decay(w)
        self.assertEqual(t["path"]["a|b"], 990)
        self.assertNotIn("a|b", t["alarm"])          # 淡到 0 就刪掉
        self.assertEqual(state, w.rng.getstate())

    def test_trail_goes_cold(self):
        w = new_world(42, "peddler")
        fid = w.add_fact("theft", {"thief": "liu6", "victim": "player"}, place="street", data={"amount": 5},
                         secrecy="secret", known_by=["liu6"])
        fresh = trails.strength(w, "trail", "street", fid)
        self.assertGreater(fresh, 0)
        for _ in range(15):          # 保留 95%：大約 13 個時辰淡一半
            trails.decay(w)
        self.assertLess(trails.strength(w, "trail", "street", fid), fresh // 2)

    def test_fight_raises_alarm(self):
        w = new_world(42, "peddler")
        w.add_fact("fight", {"attacker": "tie", "victim": "liu6"}, place="tavern", known_by=["tie"])
        self.assertGreater(trails.strength(w, "alarm", "tavern"), 0)

    def test_old_town_untouched(self):
        w = new_world(42, "peddler", map_version=0)
        run(w, 12)
        self.assertNotIn("_trails", w.flags)


class PlayerTests(unittest.TestCase):
    def test_ask_once_per_place(self):
        w = new_world(42, "peddler")
        P.perform(w, "move:street")
        fid = w.add_fact("theft", {"thief": "liu6", "victim": "player"}, place="street", data={"amount": 5},
                         secrecy="secret", known_by=["liu6"])
        ids = [a["id"] for a in P.available_actions(w)]
        self.assertIn(f"trailask:{fid}", ids)
        P.perform(w, f"trailask:{fid}")
        self.assertNotIn(f"trailask:{fid}", [a["id"] for a in P.available_actions(w)])
        self.assertTrue(any(r["tag"] == "trail_ask" for r in w.flags["_roll_log"]))

    def test_trace_only_met_people(self):
        w = new_world(42, "peddler")
        run(w, 3)
        loc = w.player["location"]
        other = next(n for n in sorted(w.npcs) if w.npcs[n]["location"] != loc and w.npcs[n]["status"] == "normal")
        self.assertNotIn(f"trace:{other}", [a["id"] for a in P.available_actions(w)])
        w.player["met"].append(other)
        self.assertIn(f"trace:{other}", [a["id"] for a in P.available_actions(w)])
        P.perform(w, f"trace:{other}")
        self.assertNotIn(f"trace:{other}", [a["id"] for a in P.available_actions(w)])

    def test_nearest_place(self):
        w = new_world(42, "peddler")
        self.assertEqual(townmap.nearest_place(w, townmap.door(w, "tavern")), "tavern")


if __name__ == "__main__":
    unittest.main()
