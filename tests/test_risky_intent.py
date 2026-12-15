"""動手、拿走、給東西只在說明白時發生（2026-12-14 監督頻道第三、四輪試玩：「殺殺價」變成打人）。

不是替每個說法列例外：看高風險動詞的受詞（是不是一個人、一件東西、一筆錢）與句型（把／跟＋對象＋動詞、
別人做的事、否定）。句子是組出來的，不只測試玩報告裡那幾句。
"""

import random
import unittest

from support import new_world
from test_cognition import stage

from rpg import intent
from rpg import player as P
from rpg import playcheck


def run(w, text):
    before = set(w.facts)
    beats = P.perform(w, "do", text)
    return playcheck.risky_outcome(w, before, beats, w.player["location"]), \
        "".join(b.get("text") or "" for b in beats)


def fresh(place="market", cast=("chenbo",), met=("chenbo",)):
    w = new_world(71, "herbalist")
    stage(w, place, list(cast), met=list(met))
    return w


class EverydayWordsTests(unittest.TestCase):
    REPORTED = ["跟攤販殺殺價", "跟陳伯砍價", "殺殺時間", "拿個主意", "把消息說給陳伯聽"]

    def test_reported_phrasings(self):
        for text in self.REPORTED:
            with self.subTest(text=text):
                got, _ = run(fresh(), text)
                self.assertIsNone(got)

    def test_generated_phrasings(self):
        rng = random.Random(7)
        for place, cast, met, who in (("market", ["chenbo"], ["chenbo"], "陳伯"), ("market", ["chenbo"], [], "攤販"),
                                       ("tavern", ["wang", "xiaohu"], ["wang", "xiaohu"], "小虎")):
            for text in playcheck.everyday_phrases(rng, who, 60):
                with self.subTest(text=text):
                    got, _ = run(fresh(place, cast, met), text)
                    self.assertIsNone(got)

    def test_haggling_maps_to_buying_or_says_so(self):
        w = fresh()
        _, said = run(w, "跟陳伯殺殺價")
        # 點了名的人有買賣（陳伯賣藥鋤藥簍）就對上那筆買賣；沒有就老實說
        self.assertTrue("價錢也就無從講起" in said or
                        any("買" in a["label"] for a in P.available_actions(w) if a["group"] == "clarify"), said)
        w = fresh("tavern", ["wang"], ["wang"])
        run(w, "跟王掌櫃砍砍價")
        self.assertTrue(any(a["label"].startswith("要一壺酒") for a in P.available_actions(w) if a["group"] == "clarify"))

    def test_kill_time_is_waiting(self):
        w = fresh()
        clock = w.clock
        _, said = run(w, "殺殺時間")
        self.assertIn("讓時間過去", said)
        self.assertGreater(w.clock, clock)

    def test_telling_is_not_giving(self):
        w = fresh()
        _, said = run(w, "把消息說給陳伯聽")
        self.assertNotIn("要給什麼", said)
        self.assertEqual(w.player.get("talking_to"), "chenbo", "對上「告訴對方一件事」")


class ExplicitStillWorksTests(unittest.TestCase):
    def test_explicit_strike(self):
        for text in ("揍陳伯", "打陳伯", "打他", "把陳伯打一頓", "跟陳伯打一架", "對陳伯動手", "打傷了陳伯", "給陳伯一拳",
                     "忍不住揍了陳伯"):
            with self.subTest(text=text):
                got, _ = run(fresh(), text)
                self.assertEqual(got, "fight")

    def test_explicit_steal_and_give(self):
        for text in ("偷東西", "偷點錢", "偷陳伯的錢", "拿走陳伯的錢", "把錢袋摸走"):
            with self.subTest(text=text):
                got, _ = run(fresh(), text)
                self.assertIn(got, ("theft", "caught_stealing"))
        for text in ("給陳伯三文", "給陳伯一點錢", "把錢給陳伯", "送陳伯一壺酒"):
            with self.subTest(text=text):
                got, _ = run(fresh(), text)
                self.assertEqual(got, "give")

    def test_plain_take_is_not_stealing(self):
        for text in ("拿藥", "拿點東西", "扒飯", "偷偷溜走"):
            with self.subTest(text=text):
                got, _ = run(fresh("pharmacy", ["linshen"], []), text)
                self.assertIsNone(got)


class NoSubstituteTargetTests(unittest.TestCase):
    def test_absent_named_person_is_not_replaced(self):
        w = fresh("market", ["laohe"], ["chenbo", "laohe"])
        for text in ("給陳伯三文", "揍陳伯"):
            got, said = run(w, text)
            self.assertIsNone(got)
            self.assertIn("陳伯不在這裡", said)

    def test_pronoun_for_someone_who_left(self):
        w = fresh("market", ["laohe"], ["chenbo", "laohe"])
        w.player["focus_person"] = "chenbo"
        for text in ("揍他", "給他三文"):
            got, said = run(w, text)
            self.assertIsNone(got, "「他」指的是走掉的陳伯，不改打旁邊的老何")
            self.assertIn("對不上", said)


class LlmGateTests(unittest.TestCase):
    def test_llm_cannot_turn_haggling_into_a_fight(self):
        w = fresh()
        code = next(k for k, v in intent.codes(intent.candidates(w)).items() if v == "p:chenbo")
        llm = lambda *a: {"verb": "strike", "target": code, "means": None, "modality": "blunt", "purpose": "harm"}  # noqa: E731
        it, opts = intent.parse(w, "跟陳伯殺一殺價錢吧", llm=llm)
        self.assertNotEqual((it or {}).get("verb"), "strike")
        self.assertFalse(any(o["verb"] == "strike" for o in opts))
        it, _ = intent.parse(w, "狠狠地揍陳伯", llm=llm)
        self.assertEqual(it["verb"], "strike")


if __name__ == "__main__":
    unittest.main()
