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

    def test_trace_reports_next_stop_not_current_place(self):
        """第六輪：問到了，說的是他離開這裡以後第一個到的地方（照著追一站一站接得上），不是他現在在哪。"""
        w = new_world(42, "peddler")
        n = w.npcs["liu6"]
        hist = []
        for _ in range(6 * 8):
            sim.advance(w, 1)
            w.pending = None
            loc = n.get("location")
            if loc and (not hist or hist[-1] != loc):
                hist.append(loc)
                if len(hist) >= 2 and not trails.passed_by(w, hist[-2]):
                    self.assertEqual(trails.heading_from(w, "liu6", hist[-2])[1], loc, hist)
        # 找一個他離開後又走了不只一站的地方，叫玩家站在那裡問
        # 用找到的那一次的位置取下一站（同一個地方早先也去過的話，hist.index 會拿到更早那一次）
        i_here = next(i for i, x in enumerate(hist[:-2]) if x not in hist[i + 1:] and not trails.passed_by(w, x))
        here, nxt = hist[i_here], hist[i_here + 1]
        self.assertNotEqual(nxt, n["location"])
        w.player["location"] = here
        w.player["met"].append("liu6")
        w.roll_logged = lambda *a, **k: True          # 只看問到了說什麼（問不問得到另有擲骰）
        mark = len(w.feed)
        P.do_trace(w, "liu6")
        said = [b["text"] for b in w.feed[mark:] if "打這兒過" in b["text"]]
        from rpg.content.locations import LOCATIONS
        self.assertIn("往" + LOCATIONS[nxt]["name"], said[0])

    def test_moved_without_walking_is_recorded(self):
        """沒沿街走、直接被叫到別處的（行為裡換地方），也記下去向。"""
        w = new_world(42, "peddler")
        run(w, 2)
        n = next(x for x in sorted(w.npcs) if w.npcs[x]["status"] == "normal" and w.npcs[x].get("location") not in (None, "den"))
        was = w.npcs[n]["location"]
        state = w.rng.getstate()
        w.npcs[n]["location"] = "den"
        trails.sync_places(w)
        self.assertEqual(trails.heading_from(w, n, was)[1], "den")
        self.assertEqual(state, w.rng.getstate())

    def test_old_departures_forgotten(self):
        w = new_world(42, "peddler")
        run(w, 6)
        self.assertTrue(w.flags["_trails"]["left"])
        w.clock += trails.LEFT_DAYS * 36 + 36
        trails.decay(w)
        self.assertFalse(w.flags["_trails"]["left"])

    def test_nearest_place(self):
        w = new_world(42, "peddler")
        self.assertEqual(townmap.nearest_place(w, townmap.door(w, "tavern")), "tavern")


if __name__ == "__main__":
    unittest.main()
