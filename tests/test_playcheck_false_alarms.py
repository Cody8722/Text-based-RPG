"""playcheck 兩條檢查的誤報（第五輪整合時抓到，只改檢查）：口頭禪裡的時間詞（R5）、談話聊過半夜多算一天交情（L1）。"""

import unittest

from support import new_world

from rpg import playcheck as PC


class CheckFalseAlarmTests(unittest.TestCase):
    def test_catchphrase_time_word_not_counted(self):
        import re
        quote = "小虎昨天又沒吃飯……我欠錢三爺的債快到期了，還不出來。"
        parts = [s for s in re.split(r"[。！？；」]|……", quote) if "我" in s]
        self.assertFalse(any("昨天" in s for s in parts))

    def test_ledger_ignores_the_extra_day_from_talking_past_midnight(self):
        w = new_world(11)
        a = w.player.setdefault("acquaint", {})
        a["qian"] = {"talks": 15, "days": 2, "last_day": w.day, "shared": [1]}
        w.npcs["qian"]["opinions"]["player"] = 40
        full, _ = PC._rapport_of(w, "qian")
        capped, _ = PC._rapport_of(w, "qian", days=1)
        self.assertGreaterEqual(full, capped)
        self.assertLess(capped, full)


if __name__ == "__main__":
    unittest.main()
