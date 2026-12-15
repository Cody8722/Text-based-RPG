"""UI 與後端整合：用真的瀏覽器點介面。需要 node + playwright（找不到就跳過，不算失敗）。"""

import json
import os
import random
import shutil
import subprocess
import tempfile
import threading
import unittest
from http.server import ThreadingHTTPServer

from support import ROOT, FakeOllama, template_from_request

from rpg.game import Game
from rpg.narrator import Narrator
from rpg.server import make_handler

NODE = shutil.which("node")

# 瀏覽器測試固定玩同一局（世界種子＋出身順序），結果才不會隨開局運氣時過時不過。
# 改了世界規則、這一局剛好見聞不到兩條或選項不到十個時，這裡會穩定地失敗：換一個種子即可，不要放寬檢查。
E2E_SEED = int(os.environ.get("RPG_E2E_SEED") or 7)


def node_env():
    env = dict(os.environ)
    for cand in ("/opt/node22/lib/node_modules", "/usr/lib/node_modules", "/usr/local/lib/node_modules"):
        if os.path.isdir(os.path.join(cand, "playwright")):
            env["NODE_PATH"] = cand
    return env


def has_playwright() -> bool:
    if not NODE:
        return False
    r = subprocess.run([NODE, "-e", "require('playwright')"], env=node_env(), capture_output=True)
    return r.returncode == 0


@unittest.skipUnless(has_playwright(), "node + playwright not available")
class UiEndToEndTests(unittest.TestCase):
    def _serve(self, narrator, game=None):
        game = game or Game(save_dir=tempfile.mkdtemp(), narrator=narrator, offer_rng=random.Random(E2E_SEED))
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(game, debug=False))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        return httpd, f"http://127.0.0.1:{httpd.server_address[1]}/"

    def _run(self, url, expect_narration, script="ui_e2e.js"):
        r = subprocess.run([NODE, os.path.join(ROOT, "tests", script), url, "1" if expect_narration else "0", str(E2E_SEED)],
                           env=node_env(), capture_output=True, text=True, timeout=240)
        line = (r.stdout.strip().splitlines() or ["{}"])[-1]
        out = json.loads(line)
        self.assertTrue(out.get("ok"), f"{out}\n{r.stderr[-2000:]}")
        return out

    def test_play_through_the_browser_without_llm(self):
        httpd, url = self._serve(Narrator(mode="off"))
        try:
            out = self._run(url, False)
            self.assertGreater(out["turns"], 5)
            self.assertEqual(out["drawer"], 1, "mobile drawer opens")
            self.assertGreater(out["beyondNine"], 9, "a key past 9 was pressed and acted")
        finally:
            httpd.shutdown()
            httpd.server_close()

    def test_play_through_the_browser_with_a_storyteller(self):
        fake = FakeOllama(lambda body: json.dumps({"narrative": "（說書人）" + template_from_request(body)}, ensure_ascii=False))
        try:
            httpd, url = self._serve(Narrator(mode="ollama", url=fake.url, timeout=5))
            try:
                self._run(url, True)
            finally:
                httpd.shutdown()
                httpd.server_close()
        finally:
            fake.close()

    def test_save_slots_overwrite_confirmation_and_seed_in_the_browser(self):
        game = Game(save_dir=tempfile.mkdtemp(), narrator=Narrator(mode="off"))
        httpd, url = self._serve(None, game)
        try:
            out = self._run(url, False, "ui_saves_e2e.js")
        finally:
            httpd.shutdown()
            httpd.server_close()
        slots = game.slots()
        self.assertEqual([s["empty"] for s in slots], [False, False, True], "the bad seed started nothing")
        self.assertEqual(slots[0]["seed"], 4321)
        self.assertEqual(str(slots[1]["seed"]), out["seed2"])
        [backup] = game.store.backups("slot1")          # 只有確認過的那一次覆蓋
        with open(backup, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["world"]["seed"], 777, "the overwritten journey was backed up")


if __name__ == "__main__":
    unittest.main()
