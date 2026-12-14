"""2026-12-14 試玩（第 5 條）：「告訴某人」把對方自己的事告訴對方（林嬸收下的錢、鐵師傅丟的錢）；
「你把石頭起就躺在床上……」少了「第N日」；「說好的說好的日子」。"""

import unittest

from support import new_world

from rpg import dialogue, speech
from rpg import player as player_mod


class TellTests(unittest.TestCase):
    def setUp(self):
        self.w = w = new_world(11)
        w.player["met"] = list(w.npcs)
        for nid in ("tie", "linshen"):
            w.npcs[nid]["status"] = "normal"
            w.npcs[nid]["location"] = w.player["location"]
        w.pending = None

    def tell_labels(self, nid):
        return [a["label"] for a in dialogue.talk_actions(self.w, nid) if a["id"].startswith("tell:")]

    def test_own_loss_is_not_offered_to_the_victim(self):
        w = self.w
        fid = w.add_fact("theft_report", {"victim": "tie"}, place="dojo", data={"amount": 8}, log=False)
        w.learn("player", fid, "town")
        self.assertEqual([x for x in self.tell_labels("tie") if "8文" in x], [])
        self.assertTrue(any("8文" in x for x in self.tell_labels("linshen")))

    def test_who_did_it_is_news_to_the_victim(self):
        w = self.w
        fid = w.add_fact("theft", {"thief": "xiaohu", "victim": "tie"}, place="dojo", data={"amount": 8}, log=False)
        w.learn("player", fid, "witness", view={"actor": "xiaohu"})
        self.assertTrue(any("8" in x for x in self.tell_labels("tie")))

    def test_money_given_to_her_is_not_told_back(self):
        w = self.w
        fid = w.add_fact("help_money", {"giver": "player", "receiver": "linshen"}, place="alley",
                         data={"amount": 50}, log=False)
        w.learn("player", fid, "self")
        self.assertEqual([x for x in self.tell_labels("linshen") if "50" in x], [])

    def test_bedridden_since_has_a_day(self):
        w = self.w
        fid = w.add_fact("ill", {"who": "shitou"}, place="dock", log=False)
        f = w.facts[fid]
        for _ in range(12):     # 兩個句型都會輪到
            s = speech.spoken(w, f, timed=False, owner="_t")
            if "起就" in s:      # 起點照說話這天說（前天起），不報「第幾日」（第三、四輪試玩）
                self.assertIn(f"{speech.when(w, f['day'])}起就", s)
            self.assertFalse(s.startswith("起就"))

    def test_promise_what_not_doubled(self):
        w = self.w
        fid = w.add_fact("promise_broken", {"promiser": "aniu", "promisee": "su"}, place="market",
                         data={"kind": "repay", "what": "說好的日子把錢還上"}, log=False)
        for _ in range(12):
            self.assertNotIn("說好的說好的", speech.spoken(w, w.facts[fid], owner="_t"))


if __name__ == "__main__":
    unittest.main()
