"""第三、四輪試玩：人物把自己的事當新聞講（自己進鎮、隔十幾天再講一次玩家早就知道的自己的事），
以及講自己的事站錯了邊（討債的自己說被找上門）。"""

import unittest

from support import new_world

from rpg import dialogue, speech
from rpg import playcheck as PC
from rpg.world import TICKS_PER_DAY


class OwnNewsTests(unittest.TestCase):
    def setUp(self):
        self.w = w = new_world(11)
        w.player["met"] = list(w.npcs)
        w.pending = None

    def test_own_arrival_is_not_news(self):
        w = self.w
        fid = w.add_fact("trader", {"trader": "hu"}, place="gate", log=False)
        w.learn("hu", fid, "self")
        self.assertTrue(dialogue.stale_own_news(w, "hu", w.facts[fid]))
        self.assertFalse(dialogue.stale_own_news(w, "linshen", w.facts[fid]))

    def test_old_part_of_own_story_not_retold(self):
        w = self.w
        old = w.add_fact("ill", {"who": "aniu"}, place="dock", log=False)
        w.clock += 3 * TICKS_PER_DAY
        new = w.add_fact("worse", {"who": "aniu"}, place="dock", log=False)
        for f in (old, new):
            w.learn("aniu", f, "self")
        w.learn("player", new, "aniu")
        self.assertTrue(dialogue.stale_own_news(w, "aniu", w.facts[old]))
        w.clock += 3 * TICKS_PER_DAY
        later = w.add_fact("recovered", {"who": "aniu"}, place="dock", log=False)
        w.learn("aniu", later, "self")
        self.assertFalse(dialogue.stale_own_news(w, "aniu", w.facts[later]))     # 真的有新進展，照講

    def test_distorted_version_of_own_experience_not_spread(self):
        w = self.w
        root = w.add_fact("fight", {"attacker": "ayue", "victim": "liu6"}, place="alley", log=False)
        w.learn("liu6", root, "self")
        rumor = w.add_fact("fight", {"attacker": "shitou", "victim": "liu6"}, place="alley", truth=False,
                           rumor_of=root, log=False)
        w.learn("liu6", rumor, "town")
        self.assertTrue(dialogue.stale_own_news(w, "liu6", w.facts[rumor]))

    def test_dunner_does_not_say_he_was_hunted(self):
        w = self.w
        facts = []
        for t in ("debt_warning", "debt_threat"):
            fid = w.add_fact(t, {"collector": "liu6", "debtor": "aniu", "lender": "qian"}, place="dock", log=False)
            w.learn("liu6", fid, "self")
            facts.append(w.facts[fid])
        for _ in range(6):
            mine = speech.story_text(w, facts, speaker="liu6", owner="liu6")
            self.assertFalse(any(x in mine for x in speech.FAMILY_AGAIN["debt"]), mine)
            told = speech.story_text(w, facts, speaker="linshen", owner="linshen")
            self.assertFalse(any(x in told for x in speech.AGAIN_BY_DUNNER), told)

    def test_rumor_with_other_thief_after_saying_who_took_it(self):
        """同一段對話裡先說了是誰拿的，接著聽來的傳聞換了人：不改口，當成有人這麼說帶過。"""
        w = self.w
        root = w.add_fact("theft", {"thief": "zhou", "victim": "xiaoli"}, place="alley", data={"amount": 36}, log=False)
        rumor = w.add_fact("theft", {"thief": "feng", "victim": "xiaoli"}, place="alley", data={"amount": 36},
                           truth=False, rumor_of=root, log=False)
        w.text.pop("claims", None)
        speech.story_text(w, [w.facts[root]], speaker="xiaoli", owner="xiaoli")
        second = speech.story_text(w, [w.facts[rumor]], speaker="xiaoli", owner="xiaoli")
        self.assertIn(w.name("zhou"), second)        # 照剛才的說法
        self.assertEqual(speech.convo_claims(w, "xiaoli")[root], "zhou")

    def test_playcheck_flags(self):
        w = self.w
        run = PC.Run(11, "scholar", "random", 30)
        fid = w.add_fact("trader", {"trader": "hu"}, place="gate", log=False)
        knew = set(w.player["knows"])
        w.learn("player", fid, "hu")
        PC._check_own_news(run, w, [{"kind": "speech", "text": f"{w.name('hu')}：「某某。」", "speaker": "hu"}],
                           "chat", knew)
        self.assertTrue(run.viol["R3"]["人物把自己進鎮當新聞講"])
        dun = w.add_fact("debt_threat", {"collector": "liu6", "debtor": "aniu", "lender": "qian"}, place="dock", log=False)
        knew = set(w.player["knows"])
        w.learn("player", dun, "liu6")
        line = speech.FAMILY_AGAIN["debt"][0]
        # 「不是頭一回了」那半句站哪一邊說：說話層挑句子時記下（again 標籤），檢查讀標籤
        PC._check_own_news(run, w, [{"kind": "speech", "text": f"{w.name('liu6')}：「某某，{line}。」",
                                     "speaker": "liu6", "tag": {"again": ["debt", "plain"]}}], "chat", knew)
        self.assertTrue(run.viol["R3"]["討債的一方用欠債人的口氣講"])


    def _retell(self, old_known: bool):
        """玩家先知道 aniu 被偷的新一段；aniu 再講一段更早的。"""
        w = new_world(11, "scholar")
        old = w.add_fact("theft", {"thief": "zhou", "victim": "aniu"}, place="dock", data={"amount": 5}, log=False)
        w.facts[old]["day"] = w.day - 6
        new = w.add_fact("theft", {"thief": "zhou", "victim": "aniu"}, place="dock", data={"amount": 7}, log=False)
        w.learn("player", new, "witness")
        if old_known:
            rumor = w.add_fact("theft", {"thief": "zhou", "victim": "aniu"}, place="dock", data={"amount": 5},
                               truth=False, rumor_of=old, log=False)
            w.learn("player", rumor, "linshen")
        knew = set(w.player["knows"])
        w.learn("player", old, "aniu")
        run = PC.Run(11, "scholar", "random", 30)
        PC._check_own_news(run, w, [{"kind": "speech", "text": f"{w.name('aniu')}：「某某。」", "speaker": "aniu"}],
                           "chat", knew)
        return run.viol.get("R3", {}).get("人物重講玩家早就知道的自己的事")

    def test_retell_of_known_segment_flagged(self):
        self.assertTrue(self._retell(old_known=True))

    def test_older_segment_player_never_heard_is_news(self):
        """玩家沒聽過的一段（例如當面招認、苦主把另一回說成同一個人）不算重講。"""
        self.assertFalse(self._retell(old_known=False))


if __name__ == "__main__":
    unittest.main()
