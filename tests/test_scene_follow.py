"""當街的場面選完之後接得順（第五輪試玩 10）。

守住的事（比對的是程式裡的句型表，不寫死句子）：
- 玩家做了決定之後，敘事只寫後來怎麼了：不再用開場那種寫法把事情講一遍；
- 玩家自己出手的那件事，玩家那一句已經交代，世界不再補一句（不會先寫結果、再補一句出手的動作）；
- 有人倒下、玩家袖手：有沒有人扶照世界擲出來的結果交代，扶的人寫得出來；
- 接場面只影響措辭：世界照原本的規則了結，記下的事實不變。
"""

from __future__ import annotations

import unittest

from support import check_invariants, new_world  # support 會把專案根目錄放進 sys.path
from rpg import playcheck, scene, sim, street
from rpg import player as P
from test_street_scenes import opening, place_crowd, townsfolk

SHAPES = playcheck._opening_shapes()


def after(w, choice: str) -> list[dict]:
    w.feed.clear()
    P.perform(w, f"pend:{choice}")
    return [b for b in w.feed if b["kind"] in ("witness", "action")]


def reopened(beats) -> list[str]:
    return [b["text"] for b in beats if any(sh.match(b["text"]) for sh in SHAPES)]


def quarrel(seed: int):
    w = opening(seed)
    a, b = townsfolk(w)[:2]
    place_crowd(w, "market", [a, b] + townsfolk(w)[2:5])
    w.npcs[a]["opinions"][b] = -80
    w.npcs[a]["traits"]["temper"] = 8
    street.r_quarrel(w, w.npcs[a])
    return w, a, b


def fall(seed: int):
    for s in range(300):
        w = opening(9)
        folk = townsfolk(w)
        nid = next(x for x in folk if w.npcs[x].get("home") not in ("street", "market"))
        place_crowd(w, "street", [nid] + [x for x in folk if x != nid][:3])
        w.npcs[nid]["symptom_until"] = w.day
        w.npcs[nid]["health"] = 50
        w.npcs[nid].pop("last_collapse_day", None)    # 開局前幾天倒過的人隔幾天內不會再倒；這裡要量的是倒下之後
        w.rng.seed(seed * 1000 + s)
        if street.maybe_collapse(w, nid):
            return w, nid
    raise AssertionError("倒不下去")


class QuarrelFollowTests(unittest.TestCase):
    def test_no_retelling_after_any_choice(self):
        for seed in range(1, 13):
            for choice in ("talk", "back_a", "back_b", "watch"):
                w, a, b = quarrel(seed)
                beats = after(w, choice)
                self.assertFalse(reopened(beats), (seed, choice, [x["text"] for x in beats]))
                self.assertTrue(beats, (seed, choice))
                check_invariants(self, w, choice)

    def test_watch_names_the_two_the_way_the_opening_did(self):
        for seed in range(1, 13):
            w, a, b = quarrel(seed)
            calls = {scene.again(w, a), scene.again(w, b)}
            text = "".join(x["text"] for x in after(w, "watch"))
            self.assertTrue(any(c in text for c in calls), text)
            for nid in (a, b):          # 沒見過的人，選完之後也不會突然叫出名字
                if nid not in w.player["met"]:
                    self.assertNotIn(w.npcs[nid]["call"], text)


class CollapseFollowTests(unittest.TestCase):
    def test_watch_tells_whether_anyone_helped(self):
        helped = alone = 0
        for seed in range(30):
            w, nid = fall(seed)
            who = scene.again(w, nid)
            beats = after(w, "watch")
            text = "".join(x["text"] for x in beats)
            self.assertFalse(reopened(beats), text)
            self.assertIn(who, text)
            f = [x for x in w.facts.values() if x["type"] == "collapse"][-1]
            helper = f["roles"].get("helper")
            if helper:
                helped += 1
                h = w.npcs[helper]
                self.assertTrue(h["role"] in text or h["call"] in text, text)      # 扶的人寫得出來
            else:
                alone += 1
        # 有沒有人扶是擲骰：兩種結果都會出現，不是必然
        self.assertGreater(helped, 0)
        self.assertGreater(alone, 0)

    def test_help_is_told_once(self):
        w, nid = fall(1)
        beats = after(w, "help")
        self.assertEqual([b["kind"] for b in beats], ["action"], [b["text"] for b in beats])


class BeatingFollowTests(unittest.TestCase):
    def setup(self, seed):
        w = opening(seed)
        a, v = townsfolk(w)[:2]
        place_crowd(w, "street", [a, v] + townsfolk(w)[2:4])
        sim.open_pending_beating(w, a, v, "street", None, "fight")
        return w, a, v

    def test_stop_is_not_told_twice_or_backwards(self):
        for seed in range(1, 21):
            w, a, v = self.setup(seed)
            beats = after(w, "stop")
            self.assertEqual(beats[0]["kind"], "action")
            self.assertFalse(reopened(beats), [b["text"] for b in beats])
            # 救下來的那一回，玩家那一句之後不再有一句寫「你」出手
            if any(f["type"] == "rescue" for f in w.facts.values()):
                self.assertEqual(len(beats), 1, [b["text"] for b in beats])

    def test_watch_tells_the_outcome_only(self):
        for seed in range(1, 21):
            w, a, v = self.setup(seed)
            calls = {scene.again(w, a), scene.again(w, v)}
            beats = after(w, "watch")
            self.assertFalse(reopened(beats), [b["text"] for b in beats])
            self.assertTrue(any(c in b["text"] for b in beats for c in calls))

    def test_following_does_not_change_the_world(self):
        """接場面只換寫法：同一個場面，記下的事實跟沒接場面時一模一樣。"""
        w1, a, v = self.setup(3)
        w2 = w1.clone()
        P.perform(w1, "pend:watch")
        w2.text.pop("scene", None)          # 不記得開場：照平常的寫法
        P.perform(w2, "pend:watch")
        self.assertEqual(w1.state_hash(), w2.state_hash())


if __name__ == "__main__":
    unittest.main()
