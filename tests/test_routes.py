"""玩家自己走路：認得的街、推薦路線、自動走（rpg/routes.py，地圖第 6 支）。"""

import json
import os
import subprocess
import tempfile
import threading
import unittest
import urllib.request
from http.server import ThreadingHTTPServer

from support import ROOT

from rpg import mapview, player as P, routes, sim, townmap, view
from rpg.game import Game
from rpg.narrator import Narrator
from rpg.server import make_handler
from rpg.content.locations import LOCATIONS
from rpg.world import new_world
from test_ui_e2e import NODE, has_playwright, node_env


def far_target(w):
    """要走兩段以上才到的目的地。"""
    for t in routes.walk_targets(w):
        if len(t["plans"][0]["hops"]) >= 2:
            return t
    return None


def crowded_detour():
    """找一個例子：最快的路經過的第一個中途站，角色記得那時人很多，而且有別的認得的路可繞。
    回傳 (world, 目的地, 那個中途站)；角色的記憶只放在玩家身上（player["crowd"]）。"""
    for seed in range(1, 60):
        w = new_world(seed, "peddler")
        for t in routes.walk_targets(w):
            fast = t["plans"][0]["hops"]
            if len(fast) < 2:
                continue
            x = fast[0]
            w.player.setdefault("visits", {})[x] = w.player.get("visits", {}).get(x, 1)
            w.player["crowd"] = {x: {str(p): [2, 18, w.day] for p in range(6)}}
            av = [pl for pl in routes.plans(w, t["place"]) if pl["kind"] == "avoid"]
            if av and x not in av[0]["hops"]:
                return w, t["place"], x
            w.player.pop("crowd")
    return None


class KnownTests(unittest.TestCase):
    def test_start_knows_common_and_background(self):
        w = new_world(42, "peddler")
        kp = routes.known_places(w)
        for x in routes.COMMON_KNOWN + routes.BACKGROUND_KNOWN["peddler"]:
            self.assertIn(x, kp)
        self.assertNotIn("mansion", kp)

    def test_start_known_places_all_reachable(self):
        """第六輪：認得長街、市集（或出身熟的地方），就認得從鎮口過去的路；開局每個認得的地方都走得到。
        地圖上鎮口跟長街不一定相鄰——中間那站也在認得的路上。"""
        for s in range(1, 41):
            for bg in routes.BACKGROUND_KNOWN:
                w = new_world(s, bg)
                reach = {t["place"] for t in routes.walk_targets(w)}
                for x in routes.known_places(w):
                    if x != w.player["location"]:
                        self.assertIn(x, reach, (s, bg, x))

    def test_told_ways_follow_the_map(self):
        """認得的路就是鎮口到那裡最短、能路過的走法：不穿過人家宅子、賭坊，也不另外多認得別處；不碰世界。"""
        for s in range(1, 21):
            w = new_world(s, "scholar")
            h = w.state_hash()
            ways = set(routes.told_ways(w))
            want = {"gate"}
            for x in routes.told_places(w):
                want |= {x} | set(townmap.route(w, "gate", x))
            self.assertEqual(ways, want)
            self.assertTrue(all(townmap.passable(x) for x in ways - set(routes.told_places(w))))
            self.assertEqual(w.state_hash(), h)

    def test_visited_becomes_known(self):
        w = new_world(42, "peddler")
        nb = [x for x in townmap.neighbors(w, w.player["location"]) if x not in routes.known_places(w)][0]
        P.perform(w, f"move:{nb}")
        self.assertIn(nb, routes.known_places(w))

    def test_plans_only_through_known_places(self):
        for s in range(1, 15):
            w = new_world(s, "drifter")
            kp = set(routes.known_places(w))
            for t in routes.walk_targets(w):
                kinds = [pl["kind"] for pl in t["plans"]]
                self.assertEqual(len(kinds), len(set(kinds)))
                self.assertEqual(kinds[0], "fast")
                for pl in t["plans"]:
                    self.assertTrue(set(pl["hops"]) <= kp, (s, pl))
                    self.assertEqual(pl["hops"][-1], t["place"])
                fast = t["plans"][0]["ticks"]
                self.assertTrue(all(pl["ticks"] >= fast for pl in t["plans"]))

    def test_avoid_skips_places_remembered_crowded(self):
        """避開的路線繞開角色自己記得「走到時人很多」的中途站；理由也說得出是哪裡。"""
        found = crowded_detour()
        self.assertIsNotNone(found, "找不到能繞路的例子")
        w, dest, x = found
        av = [pl for pl in routes.plans(w, dest) if pl["kind"] == "avoid"][0]
        self.assertNotIn(x, av["hops"])
        self.assertIn(LOCATIONS[x]["name"], av["busy_skipped"])
        fast = [pl for pl in routes.plans(w, dest) if pl["kind"] == "fast"][0]
        self.assertIn(x, fast["hops"], "最快的路線不看人多人少")

    def test_crowd_memory_only_counts_when_known(self):
        """沒在那個時辰去過、沒去過的地方，角色不知道擠不擠：不算。記憶不在角色身上就不繞。"""
        found = crowded_detour()
        w, dest, x = found
        rec = w.player["crowd"][x]
        w.player["crowd"] = {}
        av = [pl for pl in routes.plans(w, dest) if pl["kind"] == "avoid"]
        if av:
            self.assertEqual(av[0].get("busy_skipped"), [])
        self.assertFalse(routes.remembered_busy(w, x, w.period))
        w.player["crowd"] = {x: {str((int(k) + 3) % 6): v for k, v in rec.items() if int(k) == w.period}}
        self.assertFalse(routes.remembered_busy(w, x, w.period), "別的時辰的記憶不算這個時辰")
        w.player["crowd"] = {x: {str(w.period): [2, 2, w.day]}}
        self.assertFalse(routes.remembered_busy(w, x, w.period), "人不多就不算")

    def test_crowd_planning_does_not_touch_world(self):
        found = crowded_detour()
        w, dest, x = found
        h = w.state_hash()
        clock, rng = w.clock, w.rng.getstate()
        routes.plans(w, dest)
        routes.walk_targets(w)
        mapview.player_map(w)
        self.assertEqual((w.state_hash(), w.clock, w.rng.getstate()), (h, clock, rng))

    def test_old_town_has_no_walk(self):
        w = new_world(42, "peddler", map_version=0)
        self.assertEqual(routes.walk_targets(w), [])
        self.assertIsNone(view.build(w, [])["walk"])


class NightGateRouteTests(unittest.TestCase):
    """第六輪試玩第 2 項：深夜坊門關著，推薦路線把要過的關門算進去；「避開人多」不會比「最快」多敲門。"""

    def nights(self, n=30):
        for s in range(1, n + 1):
            for bg in ("peddler", "scholar", "escort"):
                w = new_world(s, bg)
                while w.period != 5:
                    sim.advance(w, 1)
                    w.pending = None
                for loc in w.map["places"]:          # 量路線：當作哪裡都去過（中途站最多）
                    w.player.setdefault("visits", {})[loc] = [w.clock - 1, True]
                yield w

    def test_avoid_not_more_gates_than_fast(self):
        worse = total = 0
        for w in self.nights():
            src = w.player["location"]
            for dest in routes.known_places(w):
                if dest == src:
                    continue
                g = {}
                for k in ("fast", "avoid"):
                    h = routes._shortest(w, src, dest, k)
                    if h:
                        g[k] = routes.shut_gates(w, src, h)
                if len(g) == 2:
                    total += 1
                    worse += g["avoid"] > g["fast"]
        self.assertGreater(total, 100)
        self.assertLess(worse / total, 0.01, (worse, total))

    def test_plans_report_shut_gates_only_at_night(self):
        w = new_world(3, "peddler")
        for t in routes.walk_targets(w):
            for pl in t["plans"]:
                self.assertEqual(pl["gates"], 0, "白天坊門開著")
        found = False
        for w in self.nights(6):
            for t in routes.walk_targets(w):
                for pl in t["plans"]:
                    self.assertEqual(pl["gates"], routes.shut_gates(w, w.player["location"], pl["hops"]))
                    found = found or pl["gates"] > 0
        self.assertTrue(found)

    def test_gate_cost_uses_only_what_the_map_shows(self):
        """算坊門只看兩個地方在不在同一個坊（玩家地圖上畫得出來）跟時辰，不碰亂數。"""
        w = next(self.nights(1))
        state = w.rng.getstate()
        routes.walk_targets(w)
        self.assertEqual(w.rng.getstate(), state)


class WalkTests(unittest.TestCase):
    def test_walk_to_far_place(self):
        for s in range(1, 30):
            w = new_world(s, "peddler")
            t = far_target(w)
            if not t:
                continue
            P.perform(w, t["id"])
            for _ in range(10):
                if w.player["location"] == t["place"] or w.pending:
                    break
                ids = [a["id"] for a in P.available_actions(w)]
                self.assertIn("walk_on", ids)
                self.assertIn("walk_stop", ids)
                P.perform(w, "walk_on")
            if not w.pending:
                self.assertEqual(w.player["location"], t["place"])
                self.assertNotIn("walk", w.player)
            return
        self.fail("沒有要走兩段的目的地")

    def test_walk_spends_the_same_time_as_moving_by_hand(self):
        for s in range(1, 30):
            a, b = new_world(s, "peddler"), new_world(s, "peddler")
            t = far_target(a)
            if not t:
                continue
            hops = t["plans"][0]["hops"]
            P.perform(a, f"{t['id']}:fast")
            P.perform(b, f"move:{hops[0]}")
            self.assertEqual(a.clock, b.clock)
            self.assertEqual(a.player["location"], b.player["location"])
            if a.player.get("walk") and not a.pending and not b.pending:
                P.perform(a, "walk_on")
                P.perform(b, f"move:{hops[1]}")
                self.assertEqual(a.clock, b.clock)
            return

    def test_stop_and_other_actions_end_the_walk(self):
        for s in range(1, 30):
            w = new_world(s, "peddler")
            t = next((x for x in routes.walk_targets(w) if len(x["plans"][0]["hops"]) >= 3), None)
            if not t:
                continue
            P.perform(w, t["id"])
            if "walk" not in w.player:
                continue
            P.perform(w, "walk_stop")
            self.assertNotIn("walk", w.player)
            self.assertFalse([a for a in P.available_actions(w) if a["id"].startswith("walk_")])
            return

    def test_unknown_destination_refused(self):
        w = new_world(42, "peddler")
        with self.assertRaises(P.ActionError):
            P.perform(w, "goto:mansion")
        with self.assertRaises(P.ActionError):
            P.perform(w, "goto:market:nosuch")

    def test_curfew_stops_walk(self):
        w = new_world(42, "peddler")
        while w.period != 4:
            sim.advance(w, 1)
            w.pending = None
        sim.advance(w, 5)
        w.pending = None
        t = far_target(w)
        if not t:
            self.skipTest("沒有要走兩段的目的地")
        P.perform(w, t["id"])
        wk = w.player.get("walk")
        if wk and w.period == 5:
            self.assertIn(wk.get("stop"), ("curfew", "event", "met", "pending"))


class MapViewTests(unittest.TestCase):
    def test_player_map_only_known(self):
        w = new_world(42, "peddler")
        m = mapview.player_map(w)
        self.assertEqual(set(m["places"]), set(routes.known_places(w)))
        full = mapview.project(w.map)
        self.assertLess(len(m["streets"]), len(full["streets"]))
        txt = json.dumps(m, ensure_ascii=False)
        self.assertNotIn('"graph"', txt)
        self.assertNotIn("door_", txt)
        self.assertEqual(m["here"], w.player["location"])

    def test_map_does_not_touch_world(self):
        w = new_world(42, "peddler")
        P.perform(w, "look")
        before = w.state_hash()
        mapview.player_map(w)
        routes.walk_targets(w)
        view.build(w, [])
        self.assertEqual(before, w.state_hash())


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.game = Game(save_dir=tempfile.mkdtemp(), narrator=Narrator(mode="off"))
        self.game.new("peddler", 42)
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.game, debug=False))
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}/"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def test_mymap_endpoint(self):
        before = self.game.world.state_hash()
        with urllib.request.urlopen(self.base + "api/mymap", timeout=10) as r:
            m = json.loads(r.read())["map"]
        self.assertTrue(m["targets"])
        self.assertEqual(before, self.game.world.state_hash())

    @unittest.skipUnless(has_playwright(), "node + playwright not available")
    def test_browser_walk(self):
        r = subprocess.run([NODE, os.path.join(ROOT, "tests", "ui_walk_e2e.js"), self.base], env=node_env(),
                           capture_output=True, text=True, timeout=120)
        out = json.loads((r.stdout.strip().splitlines() or ["{}"])[-1])
        self.assertTrue(out.get("ok"), f"{out}\n{r.stderr[-1500:]}")


class WalkGateTests(unittest.TestCase):
    """第六輪試玩第 9 項：自動走路被關著的坊門擋住，說的是這趟要去的地方；過了門可以接著走，掉頭就不走了。"""

    def gate_walk(self):
        from rpg import night

        out = []
        for s in range(1, 60):
            w = new_world(s, "peddler")
            while w.period != 5:
                sim.advance(w, 1)
                w.pending = None
            for t in routes.walk_targets(w):
                for pl in t["plans"]:
                    hops, src = pl["hops"], w.player["location"]
                    legs = list(zip([src] + hops, hops))
                    i = next((k for k, (a, b) in enumerate(legs) if night.crosses_gate(w, a, b)), None)
                    if i is not None and i < len(hops) - 1:
                        out.append((s, f"{t['id']}:{pl['kind']}", t["place"], hops[i]))
                        break
                if len(out) >= 6:
                    return out
        return out

    def walk_to_gate(self, s, aid):
        w = new_world(s, "peddler")
        while w.period != 5:
            sim.advance(w, 1)
            w.pending = None
        beats = P.perform(w, aid)
        while not w.pending and w.player.get("walk"):
            beats = P.perform(w, "walk_on")
        return w, beats

    def test_gate_names_the_destination(self):
        cases = self.gate_walk()
        self.assertTrue(cases)
        hit = 0
        for s, aid, goal, hop in cases:
            w, beats = self.walk_to_gate(s, aid)
            if (w.pending or {}).get("kind") != "ward_gate" or w.pending["dest"] != hop:
                continue                       # 半路碰上了別的事
            hit += 1
            line = [b["text"] for b in beats if b["kind"] == "action"][-1]
            self.assertIn(f"要往{LOCATIONS[goal]['name']}去", line)
            self.assertIn(LOCATIONS[hop]["name"], line)
            self.assertEqual(w.player["walk"]["dest"], goal, "停在坊門前，這趟還沒放棄")
            P.perform(w, "pend:leave")
            self.assertNotIn("walk", w.player, "掉頭回去就不走了")
        self.assertGreater(hit, 0)

    def test_walk_goes_on_after_the_gate(self):
        passed = 0
        for s, aid, goal, hop in self.gate_walk():
            for k in range(12):
                w, _ = self.walk_to_gate(s, aid)
                if (w.pending or {}).get("kind") != "ward_gate" or w.pending["dest"] != hop:
                    break
                for _ in range(k):
                    w.rng.random()
                P.perform(w, "pend:plead")
                if w.player["location"] == hop and not w.pending:
                    passed += 1
                    ids = [a["id"] for a in P.available_actions(w)]
                    self.assertIn("walk_on", ids)
                    self.assertEqual(w.player["walk"]["hops"][-1], goal)
                    break
        self.assertGreater(passed, 0)


if __name__ == "__main__":
    unittest.main()
