"""2026-12-14 試玩（第 9 條）：同一個人在同一段對話裡，對同一筆失竊講出兩個犯人。

不同人說法不同是設計（傳聞會走樣）；同一個人自己知道（或剛說過）是誰拿的，聽來的指認就當「別人的說法」帶過。
"""

import unittest

from support import new_world

from rpg import dialogue, speech
from rpg.world import TICKS_PER_DAY


class OneThiefTests(unittest.TestCase):
    def setUp(self):
        self.w = w = new_world(5)
        w.player["met"] = list(w.npcs)
        self.crime = w.add_fact("theft", {"thief": "xiaohu", "victim": "tie"}, place="dojo", data={"amount": 8}, log=False)
        self.acc = w.add_fact("accusation", {"accuser": "zhou", "accused": "ayue", "victim": "tie"}, place="dojo",
                              data={"crime": self.crime, "speculation": True}, truth=False, log=False)

    def test_known_thief_wins_over_hearsay(self):
        w = self.w
        w.learn("su", self.crime, "witness", view={"actor": "xiaohu"})
        w.learn("su", self.acc, "zhou")
        text = speech.story_text(w, [w.facts[self.acc]], speaker="su")
        self.assertIn("小虎", text)       # 自己知道的那個
        self.assertNotRegex(text, r"^周秀才說，?鐵師傅丟的錢八成是阿月拿的$")

    def test_said_earlier_in_same_talk(self):
        w = self.w
        other = w.add_fact("accusation", {"accuser": "wang", "accused": "liu6", "victim": "tie"}, place="dojo",
                           data={"crime": self.crime, "speculation": True}, truth=False, log=False)
        dialogue.start_talk(w, "su")
        first = speech.story_text(w, [w.facts[self.acc]], speaker="su")
        second = speech.story_text(w, [w.facts[other]], speaker="su")
        self.assertIn("阿月", first)
        self.assertIn("阿月", second)     # 第二次提到同一筆失竊，仍照第一次說的
        # 換一段對話就重新記
        dialogue.start_talk(w, "su")
        again = speech.story_text(w, [w.facts[other]], speaker="su")
        self.assertNotIn("阿月", again)

    def test_same_talk_across_midnight(self):
        """聊著聊著過了半夜，還是同一段對話：先前說過的犯人照樣算數（playcheck R1 抓到的）。"""
        w = self.w
        other = w.add_fact("accusation", {"accuser": "wang", "accused": "liu6", "victim": "tie"}, place="dojo",
                           data={"crime": self.crime, "speculation": True}, truth=False, log=False)
        dialogue.start_talk(w, "su")
        first = speech.story_text(w, [w.facts[self.acc]], speaker="su")
        w.clock += TICKS_PER_DAY
        second = speech.story_text(w, [w.facts[other]], speaker="su")
        self.assertIn("阿月", first)
        self.assertIn("阿月", second)

    def test_thief_himself_does_not_slip(self):
        w = self.w
        w.learn("xiaohu", self.crime, "self", view={"actor": "xiaohu"})
        w.learn("xiaohu", self.acc, "zhou")
        text = speech.story_text(w, [w.facts[self.acc]], speaker="xiaohu")
        self.assertNotIn("我幹的", text)
        self.assertNotIn("是我", text)

    def test_thief_keeps_his_own_story_in_one_talk(self):
        """下手的人在這段對話裡已經把錢推給阿月，後來轉述別人指認劉六，不改口（第二輪 playcheck R1 抓到的）。"""
        w = self.w
        w.learn("xiaohu", self.crime, "self", view={"actor": "xiaohu"})
        w.learn("xiaohu", self.acc, "zhou")
        other = w.add_fact("accusation", {"accuser": "wang", "accused": "liu6", "victim": "tie"}, place="dojo",
                           data={"crime": self.crime, "speculation": True}, truth=False, log=False)
        w.learn("xiaohu", other, "wang")
        dialogue.start_talk(w, "xiaohu")
        first = speech.story_text(w, [w.facts[self.acc]], speaker="xiaohu")
        second = speech.story_text(w, [w.facts[other]], speaker="xiaohu")
        self.assertIn("阿月", first)
        self.assertNotRegex(second, r"鐵師傅丟的錢(?:八成)?是劉六拿的$")
        self.assertIn("阿月", second)


if __name__ == "__main__":
    unittest.main()
