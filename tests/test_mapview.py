"""地圖第 2 支：給網頁的平面圖投影與 /api/map/preview、/map.html（只能看、拖、縮放）。"""

import json
import os
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from support import ROOT

from rpg import mapgen, mapview
from rpg.content.townplan import TOWN
from rpg.game import Game
from rpg.narrator import Narrator
from rpg.server import make_handler
from test_ui_e2e import NODE, has_playwright, node_env


class Projection(unittest.TestCase):
    def test_only_shapes(self):
        """平面圖只給畫圖要的形狀：不給街道圖的節點代號與邊長、生成用的種子與重抽次數。"""
        p = mapview.preview(5)
        self.assertEqual(set(p), {"version", "size", "mountain", "coarse", "river", "town", "blocks", "streets",
                                  "mains", "bridges", "gates", "places", "decor"})
        text = json.dumps(p, ensure_ascii=False)
        for leak in ('"graph"', '"node"', '"edge"', '"attempt"', '"seed"', "door_", '"_'):
            self.assertNotIn(leak, text)
        self.assertEqual(json.loads(text), p)

    def test_matches_generator(self):
        m = mapgen.generate(5, TOWN)
        p = mapview.project(m)
        self.assertEqual(len(p["blocks"]), len(m["blocks"]))
        self.assertEqual(p["bridges"], [b["xy"] for b in m["bridges"]])
        self.assertEqual(sum(1 for s in p["streets"] if s["main"]) > 0, True)
        self.assertEqual(p["places"]["inn"]["name"], "孫記客棧")
        self.assertEqual(p["town"]["wall"], m["town"]["wall"])         # 城牆照產生器的外形
        self.assertEqual(sorted(p["places"]), sorted(m["places"]))
        self.assertTrue(p["places"]["street"]["street"])
        # 河道是十分之一格的曲線＋每點河寬；被河削角的坊給形狀
        self.assertEqual(set(p["river"]), {"line", "w"})
        self.assertEqual(len(p["river"]["line"]), len(p["river"]["w"]))
        self.assertEqual([b["shape"] for b in p["blocks"]], [b.get("shape") for b in m["blocks"]])


class Http(unittest.TestCase):
    def setUp(self):
        self.game = Game(save_dir=tempfile.mkdtemp(), narrator=Narrator(mode="off"))
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.game, debug=False))
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def get(self, path):
        try:
            with urllib.request.urlopen(self.base + path, timeout=10) as r:
                return r.status, r.headers["Content-Type"], r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers["Content-Type"], e.read()

    def test_preview(self):
        code, ctype, body = self.get("/api/map/preview?seed=12")
        self.assertEqual(code, 200)
        self.assertEqual(json.loads(body), mapview.preview(12))

    def test_bad_seed(self):
        for q in ("", "?seed=abc", "?seed=-3", "?seed=0", "?seed=99999999999"):
            code, _, body = self.get("/api/map/preview" + q)
            self.assertEqual(code, 400, q)
            self.assertIn("error", json.loads(body))

    def test_page_and_assets(self):
        for path, kind in (("/map.html", "text/html"), ("/static/map.js", "javascript"), ("/static/map.css", "text/css")):
            code, ctype, _ = self.get(path)
            self.assertEqual(code, 200, path)
            self.assertIn(kind, ctype)

    def test_preview_does_not_touch_the_game(self):
        self.game.new("drifter", 17)
        before = self.game.world.state_hash()
        self.get("/api/map/preview?seed=17")
        self.assertEqual(before, self.game.world.state_hash())


@unittest.skipUnless(has_playwright(), "node + playwright not available")
class Browser(unittest.TestCase):
    def test_draw_drag_zoom(self):
        game = Game(save_dir=tempfile.mkdtemp(), narrator=Narrator(mode="off"))
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(game, debug=False))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            url = f"http://127.0.0.1:{httpd.server_address[1]}/"
            r = subprocess.run([NODE, os.path.join(ROOT, "tests", "ui_map_e2e.js"), url], env=node_env(),
                               capture_output=True, text=True, timeout=120)
            out = json.loads((r.stdout.strip().splitlines() or ["{}"])[-1])
            self.assertTrue(out.get("ok"), f"{out}\n{r.stderr[-1500:]}")
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    unittest.main()
