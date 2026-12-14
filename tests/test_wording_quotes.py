"""2026-12-14 試玩的小問題：夜裡招呼缺引號、兩段引號黏在一起、對自己下手寫成「某人」、
天賦照念成第一人稱、酒館「入夜後最熱鬧」接「四下靜得聽得見腳步」。"""

import tempfile
import unittest

from support import new_world

from rpg import dialogue, speech
from rpg.content import locations as L
from rpg.content import text as T
from rpg.game import Game
from rpg.narrator import Narrator


class QuoteTests(unittest.TestCase):
    def test_say_merges_back_to_back_quotes(self):
        w = new_world(3)
        dialogue.say(w, "bai", "白大夫：「一帖38文。」「三碗水煎成一碗。」")
        self.assertNotIn("」「", w.feed[-1]["text"])
        self.assertEqual(w.feed[-1]["text"].count("「"), 1)

    def test_late_greeting_is_quoted(self):
        w = new_world(3)
        w.player["met"] = list(w.npcs)
        n = w.npcs["bai"]
        n["status"], n["location"] = "normal", w.player["location"]
        w.pending = None
        from rpg import player as P
        orig = P.closed_up
        P.closed_up = lambda w_, nid: True
        try:
            dialogue.start_talk(w, "bai")
        finally:
            P.closed_up = orig
        said = [b["text"] for b in w.feed if b["kind"] == "speech"]
        self.assertTrue(said)
        self.assertTrue(all("「" in s and s.count("「") == s.count("」") for s in said), said)

    def test_hitting_yourself_is_not_someone(self):
        w = new_world(3)
        fid = w.add_fact("act", {"actor": "player"}, place="inn",
                         data={"verb": "strike", "modality": "blunt", "thing": None, "effects": ["pain"]}, log=False)
        w.learn("player", fid, "self", view={"actor": "player", "host": None, "verb": "strike", "effects": ["pain"]})
        with T.player_view(w):
            line = speech.story_text(w, [w.facts[fid]], timed=False)
        self.assertNotIn("某人", line)
        self.assertIn("自己", line)


class SceneTests(unittest.TestCase):
    def test_lively_places_have_lively_nights(self):
        for loc in L.LIVELY_NIGHT:
            for period in (4, 5):
                pool = L.scene_touch_pool(loc, period, None)
                self.assertFalse(any("靜" in x or "輪廓" in x for x in pool), (loc, pool))
        self.assertEqual(L.scene_touch_pool("street", 5, None), L.SCENE_TOUCH[5])

    def test_talent_told_in_second_person(self):
        with tempfile.TemporaryDirectory() as tmp:
            g = Game(save_dir=tmp, narrator=Narrator(mode="off"), autosave=False)
            r = g.new("drifter", 4242, talent="我睡在哪裡都不會被偷")
            intro = [b["text"] for b in r["view"]["beats"] if "來歷" in b["text"]]
            self.assertTrue(intro)
            self.assertIn("你睡在哪裡都不會被偷", intro[0])
            self.assertNotIn("：我", intro[0])


if __name__ == "__main__":
    unittest.main()
