"""2026-12-14 試玩（第 11 條）：「神情軟了下來」後面接冷淡的回話。

旁白寫的是對方聽到那個名字時的神情（對被問的人的好惡）；接下來的話要對得上：
神情軟下來，接的就是好話；對方先衝著你來（嫌你問東問西、根本不想理你），就不寫那個神情。
"""

import unittest

from support import new_world

from rpg import dialogue
from rpg import player as player_mod
from rpg.content import text as T


def ask(seed, op_ref, op_player):
    w = new_world(seed)
    w.player["met"] = list(w.npcs)
    n = w.npcs["su"]
    n["status"], n["location"] = "normal", w.player["location"]
    n["opinions"]["sun"] = op_ref
    n["opinions"]["player"] = op_player
    n["knows"] = {}               # 沒有事可說：一定落到「對這個人的印象」那一句
    w.pending = None
    player_mod.perform(w, "talk:su")
    before = len(w.feed)
    dialogue.h_ask_about(w, "su", "sun")
    return [b["text"] for b in w.feed[before:]]


class AskAboutMoodTests(unittest.TestCase):
    def test_soft_face_then_kind_words(self):
        warm = [x.format(t="孫掌櫃") for x in T.IMPRESSION["warm"]]
        cold = [x.format(t="孫掌櫃", role="客棧掌櫃") for x in T.IMPRESSION["neutral"] + T.IMPRESSION["cold"]]
        for seed in range(1, 15):
            lines = ask(seed, 25, 20)
            said = "\n".join(lines)
            if "軟了下來" in said or "笑了笑" in said:
                self.assertFalse(any(c in said for c in cold), said)
                self.assertTrue(any(x in said for x in warm), said)

    def test_cold_to_you_skips_the_soft_face(self):
        for seed in range(1, 8):
            said = "\n".join(ask(seed, 60, -60))
            self.assertNotIn("敬重", said)
            self.assertNotIn("坐直了些", said)


if __name__ == "__main__":
    unittest.main()
