"""傳聞換兇手只能從講的人自己相信的版本出發（Cody 2026-12-14 選 A）。

講的人不知道是誰動手（認不出臉的外地人）就說不出是誰，也就換不了人；照舊擲骰，機率不變。
"""

import unittest

from support import new_world

from rpg import behaviors


def setup(seed, met):
    w = new_world(seed)
    t = w.npcs["liu6"]
    t["traits"]["honesty"] = 0                 # 最容易說歪的性子
    t["opinions"]["xiaohu"] = -90             # 有個討厭的人可以栽
    if met:
        w.player["met"].append("liu6")
        t["met_player"] = True
    else:
        w.player["met"] = [x for x in w.player["met"] if x != "liu6"]
        t["met_player"] = False
    fid = w.add_fact("fight", {"attacker": "player", "victim": "sun"}, place="inn", importance=3,
                     known_by=["liu6"], log=False)
    return w, fid


class ScapegoatTests(unittest.TestCase):
    def swaps(self, met):
        n = 0
        for seed in range(1, 41):
            w, fid = setup(seed, met)
            if behaviors.tell(w, "liu6", "wang", fid) != fid:
                rid = [f for f in w.npcs["wang"]["knows"] if w.facts[f]["rumor_of"] == fid]
                n += bool(rid) and w.facts[rid[0]]["roles"]["attacker"] == "xiaohu"
        return n

    def test_stranger_cannot_be_swapped(self):
        self.assertEqual(self.swaps(met=False), 0)

    def test_known_face_still_rolls(self):
        self.assertGreater(self.swaps(met=True), 0)

    def test_belief_not_truth(self):
        w, fid = setup(1, met=True)
        self.assertEqual(behaviors.believed_culprit(w, "liu6", fid), "player")
        w2, fid2 = setup(1, met=False)
        self.assertIsNone(behaviors.believed_culprit(w2, "liu6", fid2))


if __name__ == "__main__":
    unittest.main()


class JailLabelTests(unittest.TestCase):
    """改了傳聞走向後 playcheck 抓到的舊問題：探監選項直接叫出玩家不認得的人名。"""

    def test_unknown_prisoner_is_not_named(self):
        from rpg import player as P
        from rpg.content import text as T

        w = new_world(3)
        w.player["location"] = "yamen"
        w.pending = None
        n = w.npcs["zhou"]
        n["status"] = "jailed"
        w.player["met"] = [x for x in w.player["met"] if x != "zhou"]
        labels = [a["label"] for a in P.available_actions(w) if a["id"] == "talk:zhou"]
        if "zhou" not in T.heard_names(w):
            self.assertTrue(labels and all(n["call"] not in x for x in labels), labels)
        w.player["met"].append("zhou")
        labels = [a["label"] for a in P.available_actions(w) if a["id"] == "talk:zhou"]
        self.assertTrue(any(n["call"] in x for x in labels), labels)
