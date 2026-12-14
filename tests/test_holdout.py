"""保留給人工試玩的種子區間（rpg/holdout.py）：自動工具與測試不碰，人工試玩的路徑照常能用。"""

import ast
import glob
import inspect
import os
import subprocess
import sys
import tempfile
import unittest

from support import ROOT

from rpg import econ, holdout, playcheck
from rpg.cli import build_parser
from rpg.game import Game
from rpg.narrator import Narrator
from rpg.world import new_world

H = holdout.HOLDOUT_MIN


def run_py(*args, timeout=120):
    env = dict(os.environ, RPG_LLM="off", PYTHONIOENCODING="utf-8")
    return subprocess.run([sys.executable, *args], cwd=ROOT, env=env, capture_output=True, text=True,
                          encoding="utf-8", timeout=timeout)


class HoldoutRange(unittest.TestCase):
    def test_range_and_random_seeds_stay_out(self):
        self.assertFalse(holdout.is_holdout(H - 1))
        self.assertTrue(holdout.is_holdout(H))
        self.assertTrue(holdout.is_holdout(2**31 - 1))
        self.assertFalse(holdout.is_holdout(True))
        for _ in range(200):
            self.assertFalse(holdout.is_holdout(holdout.random_seed()))
        self.assertFalse(holdout.is_holdout(new_world().seed), "沒指定種子的開局不落進保留區間")

    def test_tools_refuse_unless_explicitly_allowed(self):
        for call in (lambda **k: playcheck.play_one(H, "drifter", "honest", 1, **k),
                     lambda **k: playcheck.check(1, 1, ("honest",), ["drifter"], H, **k),
                     lambda **k: econ.run(H + 5, "drifter", 1, **k),
                     lambda **k: econ.report(3, 1, "work", ["drifter"], H - 1, **k)):
            with self.assertRaises(holdout.HoldoutSeedError) as cm:
                call()
            self.assertIn("--holdout", str(cm.exception))
        with holdout.allowed():
            self.assertEqual(econ.run(H, "drifter", 1, allow_holdout=True)["seed"], H)

    def test_unit_tests_cannot_build_a_holdout_world(self):
        self.assertTrue(holdout.armed(), "tests/support.py 一載入就要 arm()")
        with self.assertRaises(holdout.HoldoutSeedError):
            new_world(H, "drifter")
        new_world(H - 1, "drifter")


class DefaultSeedsStayOut(unittest.TestCase):
    def test_tool_defaults(self):
        for fn in (econ.report, playcheck.check):
            d = {k: v.default for k, v in inspect.signature(fn).parameters.items()}
            self.assertFalse(d["allow_holdout"], fn.__name__)
            self.assertLess(d["first_seed"] + d["seeds"] - 1, H, fn.__name__)
        for fn in (econ.run, playcheck.play_one):
            self.assertFalse(inspect.signature(fn).parameters["allow_holdout"].default, fn.__name__)
        ap = build_parser()
        for cmd in ("econ", "playcheck"):
            a = ap.parse_args([cmd])
            self.assertFalse(a.holdout, cmd)
            self.assertLess(a.first_seed + a.seeds - 1, H, cmd)
        self.assertLess(ap.parse_args(["sim"]).seed, H)

    def test_no_test_file_hardcodes_a_holdout_seed(self):
        """測試檔裡不能寫死保留區間的整數（種子、range 的起點都算）。"""
        hits = []
        for path in sorted(glob.glob(os.path.join(ROOT, "tests", "*.py"))):
            if os.path.basename(path) == "test_holdout.py":
                continue
            with open(path, encoding="utf-8") as f:
                tree = ast.parse(f.read(), path)
            for node in ast.walk(tree):
                if (isinstance(node, ast.Constant) and type(node.value) is int and H <= node.value < 2**31):
                    hits.append(f"{os.path.basename(path)}:{node.lineno} {node.value}")
        self.assertEqual(hits, [], "測試不要用保留給人工試玩的種子")


class ManualPlayStillWorks(unittest.TestCase):
    """人工試玩的路徑（Game.new／HTTP /api/new 帶 seed、CLI play）不擋保留種子。"""

    def test_game_new_with_holdout_seed_outside_tests(self):
        code = ("import tempfile; from rpg.game import Game; from rpg.narrator import Narrator;"
                f"g = Game(save_dir=tempfile.mkdtemp(), narrator=Narrator(mode='off'));"
                f"r = g.new('drifter', '{H + 123}'); print(r['game']['seed'])")
        p = run_py("-c", code)
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertEqual(p.stdout.strip(), str(H + 123))

    def test_http_new_accepts_holdout_seed(self):
        import json
        import threading
        import urllib.request
        from http.server import ThreadingHTTPServer

        from rpg.server import make_handler

        game = Game(save_dir=tempfile.mkdtemp(), narrator=Narrator(mode="off"))
        httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(game, debug=False))
        threading.Thread(target=httpd.serve_forever, daemon=True).start()
        try:
            body = json.dumps({"background": "drifter", "seed": str(H + 7)}).encode()
            req = urllib.request.Request(f"http://127.0.0.1:{httpd.server_address[1]}/api/new", data=body,
                                         headers={"Content-Type": "application/json"})
            with holdout.allowed():   # 只解除測試自己加的防呆；伺服器本身沒有這道檢查
                with urllib.request.urlopen(req, timeout=30) as resp:
                    self.assertEqual(resp.status, 200)
                    self.assertEqual(json.loads(resp.read())["game"]["seed"], H + 7)
        finally:
            httpd.shutdown()
            httpd.server_close()


class CommandLine(unittest.TestCase):
    def test_cli_refuses_and_explains(self):
        for cmd in (["playcheck", "--seeds", "2", "--first-seed", str(H - 1), "--days", "1"],
                    ["econ", "--seeds", "1", "--first-seed", str(H), "--days", "1"]):
            p = run_py("-m", "rpg.cli", *cmd)
            self.assertEqual(p.returncode, 2, p.stdout + p.stderr)
            self.assertIn("保留區間", p.stderr)
            self.assertIn("--holdout", p.stderr)

    def test_cli_runs_with_explicit_flag(self):
        p = run_py("-m", "rpg.cli", "econ", "--seeds", "1", "--first-seed", str(H), "--days", "1",
                   "--bg", "drifter", "--holdout")
        self.assertEqual(p.returncode, 0, p.stderr)
        self.assertIn(f"seeds={H}..{H}", p.stdout)


if __name__ == "__main__":
    unittest.main()
