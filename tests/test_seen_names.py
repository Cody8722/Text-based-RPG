"""資訊不越權（可玩標準 A4）：旁白（玩家親眼看到、親耳聽到的那一句）不替玩家叫出還不認識的人的名字。

2026-12-14 試玩：偷聽句「你聽見某某壓低聲音對某某說…」、目擊句「你眼角瞥見某某的手伸進錢匣」，
都直接叫出了在場清單上還只是「一個某某」的人。
"""

import random
import unittest

from support import new_world

from rpg import behaviors, sim
from rpg import player as player_mod
from rpg.content import text as T


def gather(w, nids, loc):
    for nid in nids:
        n = w.npcs[nid]
        n["status"] = "normal"
        n["location"] = loc
        n.pop("bedridden", None)
    w.player["location"] = loc
    w.pending = None


class SeenNameTests(unittest.TestCase):
    def pair(self, w):
        ids = [i for i in sorted(w.npcs) if w.npcs[i]["status"] == "normal" and i not in w.player["met"]]
        return ids[0], ids[1]

    def test_witnessed_theft_uses_roles_for_strangers(self):
        w = new_world(11, "drifter")
        a, b = self.pair(w)
        gather(w, [a, b], w.player["location"])
        fid = w.add_fact("theft", {"thief": a, "victim": b}, place=w.player["location"], data={"amount": 5},
                         importance=3, witnesses=["player"], log=False)
        for _ in range(6):    # 兩種句型都試到
            w.feed.clear()
            sim.emit(w, fid, w.player["location"])
            text = w.feed[-1]["text"]
            self.assertNotIn(w.npcs[a]["call"], text)
            self.assertNotIn(w.npcs[b]["call"], text)
            self.assertIn(w.npcs[a]["role"], text)
        w.player["met"].append(a)
        w.feed.clear()
        sim.emit(w, fid, w.player["location"])
        self.assertIn(w.npcs[a]["call"], w.feed[-1]["text"])

    def test_same_stranger_twice_and_two_of_a_kind(self):
        w = new_world(12, "drifter")
        a, b = self.pair(w)
        w.npcs[b]["role"] = w.npcs[a]["role"]
        names = T.seen_names(w, {"x": a, "y": b})
        r = w.npcs[a]["role"]
        self.assertEqual(names["x"], (f"一個{r}", f"那個{r}"))
        self.assertEqual(names["y"][0], f"另一個{r}")

    def test_overheard_lines_do_not_name_strangers(self):
        """酒館裡聽到的閒聊、路過時聽到的耳語：說話的人、聽的人都還不認識，就只說身分。"""
        checked = 0
        for seed in range(40):
            w = new_world(seed, "peddler")
            w.player["met"] = []
            loc = "tavern"
            here = [i for i in sorted(w.npcs) if w.npcs[i]["status"] == "normal"][:4]
            gather(w, here, loc)
            w.rng = random.Random(seed)
            for nid in here:
                w.feed.clear()
                player_mod.overhear(w, loc, 1.0)
                behaviors.r_gossip(w, w.npcs[nid])
                for b in w.feed:
                    if b["kind"] != "overheard":
                        continue
                    checked += 1
                    outside = b["text"].split("「")[0]   # 引號裡是別人說出口的話（說出口的名字聽得到）
                    for i in here:
                        self.assertNotIn(w.npcs[i]["call"], outside, b["text"])
        self.assertGreater(checked, 0)


if __name__ == "__main__":
    unittest.main()
