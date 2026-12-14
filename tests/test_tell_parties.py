"""2026-12-14 第二輪試玩：「告訴」還會告訴當事人（合併起來的故事會漏）、「你把自己把……的事告訴了」這種句子、
打聽時玩家說了名字，旁白卻換成「一個某某」。另外修「陳伯的陳伯的雜貨攤」。"""

import unittest

from support import new_world

from rpg import dialogue, speech
from rpg import playcheck as PC


class TellPartyTests(unittest.TestCase):
    def setUp(self):
        self.w = w = new_world(11)
        w.player["met"] = list(w.npcs)
        w.pending = None

    def tell_ids(self, nid):
        return [a["id"] for a in dialogue.talk_actions(self.w, nid) if a["id"].startswith("tell:")]

    def merged_crime(self):
        w = self.w
        a = w.add_fact("theft", {"thief": "xiaoli", "victim": "chenbo"}, place="market", data={"amount": 8}, log=False)
        b = w.add_fact("arrest", {"guard": "zhao", "suspect": "xiaoli"}, place="market", data={"charge": "偷竊"}, log=False)
        for fid in (a, b):
            w.learn("player", fid, "town")
        self.assertEqual(speech.story_key(w.facts[a]), speech.story_key(w.facts[b]))
        return b

    def test_no_party_of_a_merged_story_is_told(self):
        fid = self.merged_crime()
        for nid in ("zhao", "xiaoli"):        # 抓人的、被抓的（也是賊）
            self.assertNotIn(f"tell:{fid}", self.tell_ids(nid), nid)
        self.assertIn(f"tell:{fid}", self.tell_ids("linshen"))
        # 苦主：玩家說得出是誰拿的、後來還被抓了，對他是新消息
        self.assertIn(f"tell:{fid}", self.tell_ids("chenbo"))

    def test_beaten_victim_already_knows(self):
        w = self.w
        fid = w.add_fact("debt_beating", {"attacker": "liu6", "victim": "aniu", "lender": "qian"},
                         place="dock", log=False)
        w.learn("player", fid, "town")
        for nid in ("aniu", "liu6", "qian"):
            self.assertNotIn(f"tell:{fid}", self.tell_ids(nid), nid)
        self.assertIn(f"tell:{fid}", self.tell_ids("linshen"))

    def told(self, nid, fid):
        w = self.w
        w.player["talking_to"] = nid
        n0 = len(w.feed)
        dialogue.h_tell(w, nid, fid)
        return "\n".join(b["text"] for b in w.feed[n0:])

    def test_tell_sentence_has_no_nested_ba(self):
        w = self.w
        fid = w.add_fact("loan_repaid", {"borrower": "wu", "lender": "player"}, place="gate", log=False)
        w.learn("player", fid, "self")
        text = self.told("su", fid)
        self.assertIn("你跟蘇娘子說：「吳伯把欠我的錢還清了。」", text)
        fid = w.add_fact("theft", {"thief": "player", "victim": "chenbo"}, place="market", data={"amount": 21}, log=False)
        w.learn("player", fid, "self")
        text = self.told("banxian", fid)
        self.assertNotIn("把自己把", text)
        self.assertIn("「我", text)
        run = PC.Run(1, "drifter", "random", 1)
        PC._check_tell(run, w, {"actions": []}, [{"kind": "action", "text": text}], "t")
        self.assertFalse(run.viol["R1"])

    def test_property_owner_not_doubled(self):
        w = self.w
        fid = w.add_fact("property_seized", {"lender": "qian", "debtor": "chenbo"}, place="market",
                         data={"property": "陳伯的雜貨攤"}, log=False)
        for _ in range(6):
            s = speech.spoken(w, w.facts[fid], owner="_t")
            self.assertNotIn("陳伯的陳伯", s)
            self.assertIn("雜貨攤", s)

    def test_typed_name_is_used_when_asking(self):
        w = self.w
        w.player["met"] = ["wu"]
        for k in ("knows",):
            w.player[k] = {}
        w.player["talking_to"] = "wu"
        n0 = len(w.feed)
        dialogue.do_talk(w, "say", "你認識周秀才嗎")
        text = "\n".join(b["text"] for b in w.feed[n0:])
        self.assertNotIn("一個落第秀才", text)


class PlaycheckTellTests(unittest.TestCase):
    def setUp(self):
        self.w = new_world(2)
        self.w.player["met"] = list(self.w.npcs)

    def test_flags_old_wrapper_sentences(self):
        run = PC.Run(1, "drifter", "random", 1)
        beats = [{"kind": "action", "text": t} for t in (
            "你把自己把手伸進了陳伯的錢匣，摸走21文的事告訴了半仙。",
            "你把吳伯把欠你的錢還清了的事告訴了蘇娘子。",
            "你把照小虎的說法，你丟的錢跟小李脫不了關係的事告訴了白大夫。")]
        PC._check_tell(run, self.w, {"actions": []}, beats, "t")
        got = run.viol["R1"]
        self.assertIn("句子裡有「把自己把」", got)
        self.assertIn("「把……的事告訴了」裡又有「把」", got)
        self.assertIn("「把……的事告訴了」裡的「你丟的錢」", got)

    def test_flags_telling_a_party(self):
        w = self.w
        a = w.add_fact("theft", {"thief": "xiaoli", "victim": "chenbo"}, place="market", data={"amount": 8}, log=False)
        b = w.add_fact("arrest", {"guard": "su", "suspect": "xiaoli"}, place="market", data={"charge": "偷竊"}, log=False)
        for fid in (a, b):
            w.learn("player", fid, "town")
        w.player["talking_to"] = "su"
        run = PC.Run(1, "drifter", "random", 1)
        PC._check_tell(run, w, {"actions": [{"id": f"tell:{b}", "label": "x"}]}, [], "t")
        self.assertIn("「告訴」的對象是這件事的當事人", run.viol["R1"])


if __name__ == "__main__":
    unittest.main()
