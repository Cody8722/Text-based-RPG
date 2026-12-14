"""2026-12-14 試玩（第 4 條）：鎮民見面提起「你做過的事」，把玩家自己做的平常事當成要小心的消息講回給玩家。

孫掌櫃：「你仔細察看了我……那些人惹不起」、老何：「我昨天請你到家裡吃了頓飯。你自己小心點」。
只有玩家吃了虧（被偷、被打、被逼債、被同行記恨）才叫玩家小心；看一眼、被請吃飯不拿來說；
玩家的手落在說話的人自己身上，幫了就道謝、傷了就翻臉。
"""

import unittest

from support import new_world

from rpg import speech


def knows(w, nid, fid, src="witness", view=None):
    w.learn(nid, fid, src, view=view)


class DeedRemarkTests(unittest.TestCase):
    def setUp(self):
        self.w = new_world(7)
        for n in self.w.npcs.values():
            n["traits"]["gossip"] = 10     # 嘴碎到一定會提
        self.w.player["met"] = list(self.w.npcs)

    def act(self, target, verb, effects):
        return self.w.add_fact("act", {"actor": "player", "target": target}, place="inn",
                               data={"verb": verb, "modality": None, "thing": None, "effects": effects}, log=False)

    def test_examine_is_not_news(self):
        fid = self.act("wang", "examine", ["unclear"])
        for nid in ("wang", "sun"):
            knows(self.w, nid, fid, "self" if nid == "wang" else "witness",
                  view={"actor": "player", "host": "wang", "verb": "examine", "effects": ["unclear"]})
            self.assertIsNone(speech.deed_remark(self.w, nid))

    def test_dinner_is_not_news(self):
        fid = self.w.add_fact("invited", {"host": "laohe", "guest": "player"}, place="dock", log=False)
        knows(self.w, "laohe", fid, "self")
        self.assertIsNone(speech.deed_remark(self.w, "laohe"))

    def test_healed_patient_thanks(self):
        fid = self.act("wang", "treat", ["relief"])
        knows(self.w, "wang", fid, "self", view={"actor": "player", "host": "wang", "verb": "treat", "effects": ["relief"]})
        line = speech.deed_remark(self.w, "wang")
        self.assertIsNotNone(line)
        self.assertTrue(any(x[1:-1] in line for x in speech.THANKED), line)
        self.assertNotIn("小心", line)

    def test_loss_gets_money_warning(self):
        fid = self.w.add_fact("theft_report", {"victim": "player"}, place="temple", data={"amount": 5}, log=False)
        knows(self.w, "sun", fid, "witness")
        line = speech.deed_remark(self.w, "sun")
        self.assertIsNotNone(line)
        self.assertTrue(any(t in line for t in speech.DEED_TAIL["sorry_money"]), line)
        self.assertNotIn("惹不起", line)

    def test_rival_does_not_warn_you_about_himself(self):
        fid = self.w.add_fact("trade_rivalry", {"rival": "bai", "who": "player"}, place="pharmacy",
                              data={"trade": "看病", "stance": "cut"}, log=False)
        knows(self.w, "bai", fid, "self")
        self.assertIsNone(speech.deed_remark(self.w, "bai"))
        knows(self.w, "sun", fid, "town")
        line = speech.deed_remark(self.w, "sun")
        self.assertIsNotNone(line)
        self.assertTrue(any(t in line for t in speech.DEED_TAIL["sorry_trade"]), line)


if __name__ == "__main__":
    unittest.main()
