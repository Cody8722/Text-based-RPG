"""稱呼以「的」結尾（替人收帳的）填進「{x}的……」句型時，只留一個「的」（playcheck R1「的的」）。

源頭：句型一律用 content/text.fill 填（它只看填進去的接縫），不用 str.format；f 字串用 text.of。
"""

import os
import re
import unittest

from support import ROOT

from rpg import dialogue
from rpg.content import text as T

SKIP = {"playcheck.py", "cli.py", "mapgen.py", "narrator.py", "mapsvg.py"}   # 不產生遊戲裡的句子


class SeamTests(unittest.TestCase):
    def test_fill_drops_double_de(self):
        self.assertEqual(T.fill("聽到{t}的名字，{s}皺了皺眉", t="一個替人收帳的", s="石頭"),
                         "聽到一個替人收帳的名字，石頭皺了皺眉")
        self.assertEqual(T.fill("{t}的的確確來過", t="阿牛"), "阿牛的的確確來過")   # 句型本身的字不動

    def test_every_feel_line_has_one_de(self):
        for pool in dialogue.FEEL.values():
            for tpl in pool:
                self.assertNotIn("的的", T.fill(tpl, t="一個替人收帳的", s="石頭"))

    def test_no_str_format_on_game_text(self):
        """遊戲句子不再用 .format 填稱呼（會疊出「的的」）；要填就用 T.fill。"""
        bad = []
        for root in ("rpg", os.path.join("rpg", "content")):
            for fn in sorted(os.listdir(os.path.join(ROOT, root))):
                if not fn.endswith(".py") or fn in SKIP:
                    continue
                with open(os.path.join(ROOT, root, fn), encoding="utf-8") as fh:
                    for i, line in enumerate(fh, 1):
                        if re.search(r"\.format\(", line):
                            bad.append(f"{root}/{fn}:{i}")
        self.assertEqual(bad, [])


if __name__ == "__main__":
    unittest.main()
