"""第五輪試玩：人物神情跟著事件變。剛輸錢、被抓、病倒、挨打的人，臉上不是「神情輕鬆」，
問他最近怎樣也不會答「還過得去」。看的是世界的事實（他自己知道、真的發生過、幾天內），不擲骰、不改世界。"""

import unittest

from support import new_world

from rpg import dialogue, mood
from rpg.content import text as T

CASES = [
    ("gamble_loss", {"who": "X"}, {"amount": 30}, "lost"),
    ("arrest", {"guard": "zhao", "suspect": "X"}, {"charge": "偷竊"}, "shamed"),
    ("release", {"who": "X"}, {}, "shamed"),
    ("collapse", {"who": "X"}, {}, "ill"),
    ("debt_beating", {"attacker": "liu6", "victim": "X", "lender": "qian"}, {}, "hurt"),
    ("fight", {"attacker": "liu6", "victim": "X"}, {"winner": "liu6"}, "hurt"),
    ("fight", {"attacker": "X", "victim": "liu6"}, {"winner": "liu6"}, "hurt"),
]


def _calm(w, nid):
    n = w.npcs[nid]
    n.update(status="normal", stress=0, health=100, condition="ok", employed=True, bedridden=False)
    n.pop("grief_until", None)
    n.pop("drunk_until", None)
    return n


class MoodFollowsEvents(unittest.TestCase):
    def setUp(self):
        self.w = new_world(seed=11, background="drifter")
        # 挑一個最近沒出過事的人
        self.nid = next(i for i in sorted(self.w.npcs) if i not in ("liu6", "zhao", "qian")
                        and self.w.npcs[i]["status"] == "normal" and mood.recent_blow(self.w, i) is None)
        _calm(self.w, self.nid)

    def _event(self, typ, roles, data):
        roles = {k: (self.nid if v == "X" else v) for k, v in roles.items()}
        data = {k: (self.nid if v == "X" else v) for k, v in data.items()}
        return self.w.add_fact(typ, roles, place="dock", data=data, known_by=[self.nid])

    def test_calm_person_still_looks_calm(self):
        self.assertEqual(T.demeanor(self.w, self.w.npcs[self.nid]), "神情輕鬆")
        self.assertIsNone(dialogue.state_line(self.w, self.nid))

    def test_each_blow_shows_on_face_and_in_reply(self):
        for typ, roles, data, kind in CASES:
            with self.subTest(typ=typ, roles=roles):
                self.setUp()
                self._event(typ, roles, data)
                self.assertEqual(mood.recent_blow(self.w, self.nid), kind)
                face = T.demeanor(self.w, self.w.npcs[self.nid])
                self.assertNotIn("輕鬆", face)
                for word in ("賭", "輸", "抓", "偷", "打"):
                    self.assertNotIn(word, face, "臉上只看得出樣子，看不出是什麼事")
                line = dialogue.state_line(self.w, self.nid)
                self.assertIsNotNone(line)
                self.assertNotIn("過得去", line)

    def test_only_what_they_know_and_only_recent(self):
        fid = self._event("gamble_loss", {"who": "X"}, {"amount": 30})
        del self.w.npcs[self.nid]["knows"][fid]
        self.assertIsNone(mood.recent_blow(self.w, self.nid), "自己不知道的事不會寫在臉上")
        self.setUp()
        fid = self._event("gamble_loss", {"who": "X"}, {"amount": 30})
        self.w.facts[fid]["day"] -= mood.RECENT_DAYS + 1
        self.assertIsNone(mood.recent_blow(self.w, self.nid), "過了幾天就淡了")

    def test_winner_of_fight_is_not_hurt(self):
        self._event("fight", {"attacker": "X", "victim": "liu6"}, {"winner": "X"})
        self.assertIsNone(mood.recent_blow(self.w, self.nid))

    def test_looking_does_not_change_the_world(self):
        self._event("arrest", {"guard": "zhao", "suspect": "X"}, {"charge": "偷竊"})
        h = self.w.state_hash()
        T.demeanor(self.w, self.w.npcs[self.nid])
        mood.recent_blow(self.w, self.nid)
        self.assertEqual(self.w.state_hash(), h)


if __name__ == "__main__":
    unittest.main()
