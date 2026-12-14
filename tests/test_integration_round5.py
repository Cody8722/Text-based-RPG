"""第五輪整合時 playcheck 抓到的：同一個人把同一件事換個版本再講一遍；一口飯換一句話沒記下講過哪件事；
兩條檢查的誤報（口頭禪裡的時間詞、談話聊過半夜多算一天交情）。"""

import unittest

from support import new_world

from rpg import dialogue, speech
from rpg import playcheck as PC


class SameEventOnceTests(unittest.TestCase):
    def setUp(self):
        self.w = w = new_world(11)
        w.player["met"] = list(w.npcs)
        w.pending = None
        self.root = w.add_fact("fight", {"attacker": "wang", "victim": "xiaohu"}, place="tavern",
                               data={"winner": "wang"}, log=False)
        # 傳開的另一種說法：換了動手的人
        self.other = w.add_fact("fight", {"attacker": "tie", "victim": "xiaohu"}, place="tavern",
                                data={"winner": "tie"}, truth=False, rumor_of=self.root, log=False)
        for nid in ("su", "wu"):
            w.learn(nid, self.root, "town")
            w.learn(nid, self.other, "town")

    def test_same_teller_does_not_retell_another_version(self):
        w = self.w
        w.learn("player", self.other, "su")
        opts = [(f, 1.0) for f in (self.root, self.other)]
        self.assertEqual(dialogue.worth_telling(w, "su", opts), [], "su 已經講過這件事的一個版本")
        self.assertTrue(dialogue.worth_telling(w, "wu", opts), "別人還是可以講他的版本")

    def test_alms_remembers_what_was_told(self):
        w = self.w
        w.player["money"] = 50
        w.player["talking_to"] = "zhang"
        w.learn("zhang", self.root, "town")
        dialogue.h_alms(w, "zhang", None)
        told = w.text.get("told_day", {}).get("zhang", {})
        self.assertTrue(told, "一口飯換一句話，也記下講過哪件事")
        self.assertTrue(all(d == w.day for d in told.values()))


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
