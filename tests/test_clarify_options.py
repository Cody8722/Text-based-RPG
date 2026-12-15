"""「你想做的是哪一個？」只列玩家做得到、句子也說到了的動作（監督頻道第五輪「乙」第 5 項）。"""

import itertools
import unittest

from support import new_world
from test_cognition import stage

from rpg import player as P
from rpg import playcheck


def fresh(bg, cast=("chenbo", "laohe")):
    w = new_world(71, bg)
    stage(w, "market", list(cast), met=list(cast))
    return w


def options(w):
    return [o for o in w.flags.get("_do_opts") or [] if o.get("verb")]


DEEDS = ("守一會兒門", "喝兩杯", "下盤棋", "數數貨", "曬曬太陽")


class OnlyWhatYouCanDoTests(unittest.TestCase):
    def test_no_healing_offer_without_medicine(self):
        for bg in ("scholar", "escort", "drifter"):
            for text in ("治一治", "替人治治", "救救人", "包紮一下"):
                with self.subTest(bg=bg, text=text):
                    w = fresh(bg)
                    said = "".join(b.get("text") or "" for b in P.perform(w, "do", text))
                    self.assertFalse(any(o["verb"] == "treat" for o in options(w)))
                    self.assertIn("不懂醫藥", said)

    def test_healer_gets_healing_when_asked(self):
        w = fresh("herbalist")
        P.perform(w, "do", "治一治")
        self.assertTrue(options(w))
        self.assertTrue(all(o["verb"] == "treat" for o in options(w)))

    def test_carrying_medicine_counts(self):
        w = fresh("scholar")
        w.player["inventory"]["medicine"] = 1
        P.perform(w, "do", "治一治")
        self.assertTrue(any(o["verb"] == "treat" for o in options(w)))


class OnlyWhatYouSaidTests(unittest.TestCase):
    def test_unrelated_phrasing_never_asks_about_healing(self):
        for bg, lead, deed in itertools.product(("herbalist", "scholar"), ("跟", "陪", "請", ""), DEEDS):
            text = f"{lead}陳伯{deed}" if lead else deed
            with self.subTest(bg=bg, text=text):
                w = fresh(bg)
                P.perform(w, "do", text)
                self.assertFalse(any(o["verb"] in ("treat", "examine") for o in options(w)), options(w))
                self.assertIsNone(playcheck.bad_clarify(w, text))

    def test_looking_without_target_asks_only_about_looking(self):
        w = fresh("scholar")
        P.perform(w, "do", "仔細瞧瞧")
        self.assertTrue(options(w))
        self.assertEqual({o["verb"] for o in options(w)}, {"examine"})


class PlaycheckRuleTests(unittest.TestCase):
    def test_rule_flags_impossible_or_unsaid_options(self):
        w = fresh("scholar")
        w.flags["_do_opts"] = [{"verb": "treat", "target": "p:chenbo", "label": "替對方醫治：陳伯"}]
        self.assertIn("醫治", playcheck.bad_clarify(w, "治一治") or "")
        w = fresh("herbalist")
        w.flags["_do_opts"] = [{"verb": "treat", "target": "p:chenbo", "label": "替對方醫治：陳伯"}]
        self.assertIsNotNone(playcheck.bad_clarify(w, "陪陳伯喝兩杯"), "句子沒說要醫治")
        self.assertIsNone(playcheck.bad_clarify(w, "替陳伯治一治"))
        self.assertIn("I2", playcheck.CHECKS)


if __name__ == "__main__":
    unittest.main()
