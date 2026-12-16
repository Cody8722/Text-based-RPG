"""次數、天數、人數用同一個函式說成中文（第六輪試玩第 11 項）。

守住的事：任何整數都說得出來（不再查小表、查不到就退回阿拉伯數字）；量詞前的二說「兩」；
地圖上「來過幾次」超過三次也是中文。
"""

from __future__ import annotations

import unittest

from support import new_world  # support 會把專案根目錄放進 sys.path
from rpg import pins
from rpg.content import text as T


class CountWordTests(unittest.TestCase):
    def test_numbers(self):
        cases = {1: "一", 2: "兩", 10: "十", 11: "十一", 12: "十二", 20: "二十", 22: "二十二", 100: "一百",
                 102: "一百零二", 115: "一百一十五", 200: "兩百", 1200: "一千二百"}
        for k, want in cases.items():
            self.assertEqual(T.cn_count(k), want)
        self.assertEqual(T.cn_int(2), "二")

    def test_no_digits_for_any_count(self):
        for k in range(0, 10000):
            self.assertFalse(any(c.isdigit() for c in T.cn_count(k)), k)

    def test_crowd_visits_beyond_three(self):
        w = new_world(5, "drifter", ())
        loc = next(iter(w.map["places"]))
        w.player["crowd"] = {loc: {"2": [4, 8, w.day], "3": [12, 0, w.day]}}
        lines = pins.crowd(w)[loc]
        self.assertTrue(lines[0].startswith("午後來過四次"), lines)
        self.assertTrue(lines[1].startswith("傍晚來過十二次"), lines)


if __name__ == "__main__":
    unittest.main()
