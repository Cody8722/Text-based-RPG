"""第三、四輪試玩：閒話的時間詞要由「事情發生的那天」和「說話的這天」算出來。
走樣的傳聞是傳開那天才記下的一條事實，講的人說的卻是原本那件事；同一天才講過的事，不說「上回跟你提的」。"""

import unittest

from support import new_world

from rpg import playcheck as PC
from rpg import speech
from rpg.world import TICKS_PER_DAY


class WhenWordTests(unittest.TestCase):
    def setUp(self):
        self.w = w = new_world(11)
        w.player["met"] = list(w.npcs)
        w.pending = None

    def later(self, days):
        self.w.clock += days * TICKS_PER_DAY

    def rumor_of_old_theft(self, days_ago=4):
        w = self.w
        root = w.add_fact("theft", {"thief": "xiaoli", "victim": "chenbo"}, place="market", data={"amount": 8}, log=False)
        self.later(days_ago)
        rumor = w.add_fact("theft", {"thief": "aniu", "victim": "chenbo"}, place="market", data={"amount": 8},
                           truth=False, rumor_of=root, log=False)
        return root, rumor

    def test_rumor_uses_the_day_it_happened(self):
        w = self.w
        root, rumor = self.rumor_of_old_theft(4)
        self.assertEqual(speech.event_day(w, w.facts[rumor]), w.facts[root]["day"])
        word = speech.when(w, w.facts[root]["day"])
        self.assertNotEqual(word, speech.when(w, w.facts[rumor]["day"]))
        for _ in range(6):       # 句型有好幾種：每一種都照原本那件事的日子說
            text = speech.spoken(w, w.facts[rumor], speaker="linshen", owner="linshen")
            self.assertIn(word, text)
            for other in PC.WHEN_WORDS:
                if other != word:
                    self.assertNotIn(other, text)

    def test_story_of_rumor_speaks_old_day(self):
        w = self.w
        root, rumor = self.rumor_of_old_theft(3)
        w.learn("linshen", rumor, "town")
        text = speech.story_text(w, [w.facts[rumor]], speaker="linshen", owner="linshen")
        self.assertNotIn("今天", text)

    def test_recall_intro_same_day(self):
        w = self.w
        fid = w.add_fact("theft", {"thief": "xiaoli", "victim": "chenbo"}, place="market", data={"amount": 8}, log=False)
        w.learn("linshen", fid, "town")
        facts = [w.facts[fid]]
        for _ in range(4):
            line = speech.retell(w, "linshen", facts, known_before=1, told_before=True, told_today=True)
            self.assertFalse(any(x in line for x in speech.RECALL_INTRO))
            self.assertTrue(any(x in line for x in speech.RECALL_TODAY))


class NoDayNumberTests(unittest.TestCase):
    """說出口的話、「告訴」的選項不報「第幾日」。"""

    def test_untimed_since_uses_relative_word(self):
        w = new_world(11)
        w.player["met"] = list(w.npcs)
        fid = w.add_fact("ill", {"who": "aniu"}, place="dock", log=False)
        w.clock += 3 * TICKS_PER_DAY
        for _ in range(8):      # 「……起就躺在床上」那一型也在裡面
            text = speech.spoken(w, w.facts[fid], timed=False, owner="_label")
            self.assertIsNone(PC.DAY_NUMBER.search(text), text)
            if "起" in text:
                self.assertIn(speech.when(w, w.facts[fid]["day"]), text)


class PlaycheckR5Tests(unittest.TestCase):
    """R5 抓得到：話裡的時間詞跟事情發生的日子對不上；同一天才講過卻說「上回」。"""

    def setUp(self):
        self.w = w = new_world(11)
        w.pending = None
        self.run = PC.Run(11, "scholar", "random", 30)

    def speak(self, text, knew, state):
        w = self.w
        beats = [{"kind": "speech", "text": f"{w.name('linshen')}：「{text}」", "speaker": w.name("linshen")}]
        PC._check_when(self.run, w, beats, "chat", knew, state)
        return self.run.viol["R5"]

    def test_flags_wrong_word(self):
        w = self.w
        fid = w.add_fact("theft", {"thief": "xiaoli", "victim": "chenbo"}, place="market", data={"amount": 8}, log=False)
        w.learn("linshen", fid, "town")
        w.clock += 4 * TICKS_PER_DAY
        knew = set(w.player["knows"])
        w.learn("player", fid, "linshen")
        right = speech.when(w, w.facts[fid]["day"])
        wrong = "今天" if right != "今天" else "前陣子"
        who = w.name("xiaoli")
        self.assertFalse(self.speak(f"{who}{right}出了事", knew, {}))
        self.assertFalse(self.speak(f"{wrong}天氣好。{who}{right}出了事", knew, {}))     # 沒講到事情裡的人的句子不算
        self.assertTrue(self.speak(f"{who}{wrong}出了事", knew, {}))

    def test_flags_day_number(self):
        run = self.run
        PC._check_when(run, self.w, [{"kind": "action", "text": "你跟某人說：「某某第3日起就病了。」"}], "tell", set(), {},
                       [{"id": "tell:f1", "label": "某某第3日起就病了。"}])
        self.assertEqual(run.viol["R5"]["說出口的話裡有「第幾日」"], 1)
        self.assertEqual(run.viol["R5"]["「告訴」的選項裡有「第幾日」"], 1)

    def test_flags_recall_same_day(self):
        w = self.w
        fid = w.add_fact("theft", {"thief": "xiaoli", "victim": "chenbo"}, place="market", data={"amount": 8}, log=False)
        w.learn("linshen", fid, "town")
        state = {}
        knew = set(w.player["knows"])
        w.learn("player", fid, "linshen")
        self.speak("出了事", knew, state)
        other = w.add_fact("arrest", {"guard": "zhao", "suspect": "xiaoli"}, place="market", data={"charge": "偷竊"}, log=False)
        w.learn("linshen", other, "town")
        knew = set(w.player["knows"])
        w.learn("player", other, "linshen")
        self.assertTrue(self.speak(f"{PC.RECALL_WORDS[0]}那件事——又出了事", knew, state))


if __name__ == "__main__":
    unittest.main()
