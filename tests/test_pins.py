"""地圖上「可以往那去」的點：傳聞圖釘、自己的處境、見聞錄連到地點（rpg/pins.py，地圖第 8 支）。"""

import json
import os
import random
import subprocess
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer

from support import ROOT

from rpg import mapview, pins, player as P, routes, view
from rpg.game import Game
from rpg.narrator import Narrator
from rpg.server import make_handler
from rpg.world import new_world
from test_ui_e2e import NODE, has_playwright, node_env


# 世界給這幾類事的份量（照 behaviors／player 寫進去的值；圖釘只插份量夠的新鮮事）
IMPORTANCE = {"theft": 4, "caught_stealing": 4, "fight": 3, "theft_report": 3}


def hear(w, ftype, roles, place, day=None, importance=None, secrecy="public"):
    """讓玩家聽說一件事（直接記進玩家腦中）。"""
    fid = w.add_fact(ftype, roles, place=place, data={"amount": 12}, known_by=["player"], secrecy=secrecy,
                     importance=importance or IMPORTANCE.get(ftype, 2))
    if day is not None:
        w.facts[fid]["day"] = day
    return fid


def two_npcs(w):
    ids = sorted(w.npcs)
    return ids[0], ids[1]


class RumorPinTests(unittest.TestCase):
    def test_heard_event_gets_a_pin_at_its_place(self):
        w = new_world(42, "peddler")
        a, b = two_npcs(w)
        hear(w, "theft", {"thief": a, "victim": b}, "market")
        ps = pins.rumor_pins(w)
        self.assertEqual([p["place"] for p in ps], ["market"])
        p = ps[0]
        self.assertTrue(p["known"])                      # 市集人人都知道
        self.assertEqual(p["xy"], list(w.map["places"]["market"]["xy"]))
        self.assertEqual(p["blur"], pins.KNOWN_BLUR)
        self.assertEqual(p["ink"], 1.0)
        self.assertTrue(p["alarm"])                      # 剛出的偷竊算警戒

    def test_unknown_place_is_blurry_and_off_a_bit(self):
        w = new_world(42, "peddler")
        a, b = two_npcs(w)
        self.assertNotIn("mansion", routes.known_places(w))
        hear(w, "fight", {"attacker": a, "victim": b}, "mansion")
        p = pins.rumor_pins(w)[0]
        self.assertFalse(p["known"])
        self.assertEqual(p["blur"], pins.HEARD_BLUR)
        x, y = w.map["places"]["mansion"]["xy"]
        self.assertLessEqual(abs(p["xy"][0] - x), pins.HEARD_DRIFT)
        self.assertLessEqual(abs(p["xy"][1] - y), pins.HEARD_DRIFT)
        self.assertEqual(p["xy"], pins.rumor_pins(w)[0]["xy"])   # 每次打開都一樣

    def test_old_news_fades_then_drops(self):
        w = new_world(42, "peddler")
        a, b = two_npcs(w)
        hear(w, "theft", {"thief": a, "victim": b}, "market", day=w.day - 10)
        p = pins.rumor_pins(w)[0]
        self.assertLess(p["ink"], 1.0)
        self.assertNotIn("alarm", p)
        hear(w, "theft", {"thief": b, "victim": a}, "inn", day=w.day - pins.PIN_DAYS - 1)
        self.assertNotIn("inn", [p["place"] for p in pins.rumor_pins(w)])
        inks = [pins._fade(d) for d in range(0, 40)]
        self.assertEqual(inks, sorted(inks, reverse=True))
        self.assertGreaterEqual(min(inks), 0.25)

    def test_pinned_journal_entry_always_pinned(self):
        w = new_world(42, "peddler")
        a, b = two_npcs(w)
        fid = hear(w, "theft", {"thief": a, "victim": b}, "inn", day=w.day - pins.PIN_DAYS - 5)
        key = [e["key"] for e in view.journal(w) if e.get("places") and e["places"][0]["id"] == "inn"][0]
        view.mark_journal(w, key, pin=True)
        ps = pins.rumor_pins(w)
        self.assertIn("inn", [p["place"] for p in ps])
        self.assertTrue([p for p in ps if p["place"] == "inn"][0]["pin"])
        self.assertTrue(fid)

    def test_own_affairs_and_routine_not_pinned(self):
        w = new_world(42, "peddler")
        a, _ = two_npcs(w)
        hear(w, "fight", {"attacker": "player", "victim": a}, "market")
        hear(w, "loan", {"lender": a, "borrower": "player"}, "inn")
        self.assertEqual(pins.rumor_pins(w), [])

    def test_everyday_matters_not_pinned_whatever_the_type(self):
        """第六輪 15：例行的事（行商照常進鎮、某人自己賭輸、被請吃飯）不是新鮮事。
        判斷看世界給的份量與是不是私事，不看種類：同一類事份量重了照樣插。"""
        w = new_world(42, "peddler")
        a, b = two_npcs(w)
        for _ in range(3):      # 行商來了又走、走了又來
            w.add_fact("trader", {"trader": a}, place="gate", importance=2, known_by=["player"])
        w.add_fact("gamble_loss", {"who": b}, place="den", data={"amount": 20}, secrecy="private", importance=2,
                   known_by=["player"])
        w.add_fact("invited", {"host": a, "guest": "player"}, place="market", secrecy="private", importance=2,
                   known_by=["player"])
        w.add_fact("loan", {"lender": a, "borrower": b}, place="inn", secrecy="private", importance=3, known_by=["player"])
        self.assertEqual(pins.rumor_pins(w), [])
        hear(w, "trader", {"trader": a}, "gate", importance=3)      # 同一類事，份量夠了就是新鮮事
        self.assertEqual([p["place"] for p in pins.rumor_pins(w)], ["gate"])

    def test_same_fight_heard_again_is_one_pin(self):
        """第六輪 16：同一件打人的事隔幾天又傳回來（換了說法、換了下手的人），只插一根，記著有幾種說法。"""
        w = new_world(42, "peddler")
        ids = sorted(w.npcs)
        victim, doers = ids[0], ids[1:5]
        for i, d in enumerate(doers):
            hear(w, "fight", {"attacker": d, "victim": victim}, "tavern", day=w.day - 4 + i)
        ps = [p for p in pins.rumor_pins(w) if p["place"] == "tavern"]
        self.assertEqual(len(ps), 1)
        self.assertEqual(ps[0]["versions"], 4)
        groups = {e["group"] for e in view.journal(w) if e.get("places")}
        self.assertEqual(groups, {ps[0]["key"]})            # 跟見聞錄的分組同一條規則

    def test_own_fight_retold_with_someone_else_not_pinned(self):
        """玩家自己打的架，傳回來變成別人打的：還是玩家自己的事，不插。"""
        w = new_world(42, "peddler")
        a, b = two_npcs(w)
        hear(w, "fight", {"attacker": "player", "victim": a}, "market", day=w.day - 2)
        hear(w, "fight", {"attacker": b, "victim": a}, "market")
        self.assertEqual(pins.rumor_pins(w), [])

    def test_old_town_has_no_pins(self):
        w = new_world(42, "peddler", map_version=0)
        a, b = two_npcs(w)
        hear(w, "theft", {"thief": a, "victim": b}, "market")
        self.assertEqual(pins.rumor_pins(w), [])
        self.assertEqual(pins.needs(w), [])
        self.assertNotIn("places", view.journal(w)[0])


class NeedsTests(unittest.TestCase):
    def test_debt_points_to_where_it_was_borrowed(self):
        w = new_world(42, "peddler")
        a, _ = two_npcs(w)
        fid = w.add_fact("loan", {"lender": a, "borrower": "player"}, place="inn", known_by=["player", a])
        w.add_loan(a, "player", 10, 3, 0, fact_id=fid)
        ns = [n for n in pins.needs(w) if n["kind"] == "debt"]
        self.assertEqual([n["place"] for n in ns], ["inn"])

    def test_medicine_when_sick_and_pharmacy_known(self):
        w = new_world(42, "herbalist")      # 郎中認得藥鋪
        w.player["inventory"]["medicine"] = 0
        w.player["health"] = 80
        self.assertEqual([n for n in pins.needs(w) if n["kind"] == "medicine"], [])
        w.player["health"] = 40
        self.assertEqual([n["place"] for n in pins.needs(w) if n["kind"] == "medicine"], ["pharmacy"])
        w2 = new_world(42, "peddler")       # 貨郎一開始不認得藥鋪：不指
        w2.player["inventory"]["medicine"] = 0
        w2.player["health"] = 40
        if "pharmacy" not in routes.known_places(w2):
            self.assertEqual(pins.needs(w2), [])


class CrowdTests(unittest.TestCase):
    def test_arriving_notes_crowd_without_touching_world(self):
        w = new_world(42, "peddler")
        dest = routes.walk_targets(w)[0]["place"] if routes.walk_targets(w) else None
        nb = [a for a in P.available_actions(w) if a["id"].startswith("move:")][0]
        P.perform(w, nb["id"])
        loc = w.player["location"]
        lines = pins.crowd(w)[loc]
        self.assertEqual(len(lines), 1)
        self.assertIn("來過一次", lines[0])
        self.assertTrue(dest is None or isinstance(dest, str))

    def test_crowd_words(self):
        w = new_world(42, "peddler")
        w.player["crowd"] = {"market": {"2": [2, 12, 1]}, "inn": {"0": [1, 0, 1]}}
        c = pins.crowd(w)
        self.assertEqual(c["market"], ["午後來過兩次，人很多"])
        self.assertEqual(c["inn"], ["清晨來過一次，沒什麼人"])

    def test_crowd_is_the_characters_memory(self):
        """存在角色身上：算世界狀態（進雜湊、跟著存檔），記的時候不擲骰。"""
        a = new_world(42, "peddler")
        b = new_world(42, "peddler")
        rng = b.rng.getstate()
        pins.note_crowd(b, "market")
        self.assertEqual(b.rng.getstate(), rng)
        self.assertIn("market", b.player["crowd"])
        self.assertNotIn("crowd", b.text)
        self.assertNotEqual(a.state_hash(), b.state_hash())
        c = type(b).from_dict(b.to_dict(), text=b.text_to_dict())
        self.assertEqual(c.player["crowd"], b.player["crowd"])


class DisplayOnlyTests(unittest.TestCase):
    def test_looking_at_map_and_journal_changes_nothing(self):
        w = new_world(42, "peddler")
        a, b = two_npcs(w)
        hear(w, "theft", {"thief": a, "victim": b}, "mansion")
        before = w.state_hash()
        rng = w.rng.getstate()
        for _ in range(3):
            mapview.player_map(w)
            view.journal(w)
        self.assertEqual(w.state_hash(), before)
        self.assertEqual(w.rng.getstate(), rng)

    def test_journal_entry_links_places(self):
        w = new_world(42, "peddler")
        a, b = two_npcs(w)
        hear(w, "theft", {"thief": a, "victim": b}, "market")
        e = [e for e in view.journal(w) if e.get("places")][0]
        self.assertEqual(e["places"][0]["id"], "market")
        m = mapview.player_map(w)
        self.assertIn(e["group"], [p["key"] for p in m["pins"]])   # 見聞錄那一條（用它的 group）找得到它的釘


class BrowserTests(unittest.TestCase):
    def setUp(self):
        self.game = Game(save_dir=tempfile.mkdtemp(), narrator=Narrator(mode="off"))
        self.game.new("peddler", 42)
        w = self.game.world
        pick = random.Random("pins-e2e")
        for _ in range(300):     # 玩一陣子，見聞錄裡才有帶地點的事
            P.perform(w, pick.choice(P.available_actions(w))["id"])
        self.game.save()
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.game, debug=False))
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}/"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    @unittest.skipUnless(has_playwright(), "node + playwright not available")
    def test_browser_pins(self):
        args = [NODE, os.path.join(ROOT, "tests", "ui_pins_e2e.js"), self.base]
        if os.environ.get("PINS_SHOT"):
            args.append(os.environ["PINS_SHOT"])
        r = subprocess.run(args, env=node_env(), capture_output=True, text=True, timeout=120)
        out = json.loads((r.stdout.strip().splitlines() or ["{}"])[-1])
        self.assertTrue(out.get("ok"), f"{out}\n{r.stderr[-1500:]}")


if __name__ == "__main__":
    unittest.main()
