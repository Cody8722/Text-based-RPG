"""第五輪試玩：偷東西的文字對得上當下在場的人。
主人不在，不寫「趁他轉身招呼客人」；店裡只有主人一個，被逮時不寫「幾隻手把你架了出去」「所有人都轉過頭」；
主人不在、四下沒人，沒有人能當場逮到你（只是沒得手）。"""

import unittest

from support import new_world

from rpg import player as P


def _setup(owner_here: bool, others: int, seed=5):
    w = new_world(seed=seed, background="drifter")
    w.pending = None
    loc = "market"
    victim = P.steal_victim(w, loc) or next(pr["owner"] for pr in w.properties.values() if pr["place"] == loc)
    w.npcs[victim]["money"] = 200
    w.npcs[victim]["status"] = "normal"
    for nid, n in w.npcs.items():
        if n["location"] == loc and nid != victim:
            n["location"] = "temple"
    w.npcs[victim]["location"] = loc if owner_here else "temple"
    pool = [i for i, n in sorted(w.npcs.items()) if i != victim and n["status"] == "normal"][:others]
    for i in pool:
        w.npcs[i]["location"] = loc
    w.player["location"] = loc
    w.player["watched"] = {}
    return w, victim, loc


class StealLinesMatchWhoIsThere(unittest.TestCase):
    def test_pools_respect_scene(self):
        sc = {"owner": False, "others": []}
        ok = P.steal_lines(P.STEAL_OK, sc)
        self.assertFalse(any("招呼客人" in t or "忙亂" in t or "沒有人回頭" in t for t in ok))
        sc = {"owner": True, "others": []}
        self.assertFalse(any("招呼客人" in t for t in P.steal_lines(P.STEAL_OK, sc)), "沒有客人，主人轉身招呼誰？")
        self.assertFalse(any("所有人" in t for t in P.steal_lines(P.STEAL_CAUGHT_OWNER, sc)))
        self.assertFalse(any("幾隻手" in t for t in P.steal_lines(P.STEAL_OUT, sc)))
        sc = {"owner": True, "others": ["a"]}
        self.assertTrue(any("招呼客人" in t for t in P.steal_lines(P.STEAL_OK, sc)))
        sc = {"owner": False, "others": ["a"]}
        self.assertFalse(any("一擁而上" in t for t in P.steal_lines(P.STEAL_CAUGHT, sc)), "一個人擁不上來")

    def _run(self, owner_here, others, tries=40):
        outs = []
        for s in range(1, tries):
            w, victim, loc = _setup(owner_here, others, seed=s)
            if P.steal_victim(w, loc) != victim:
                continue
            feed = P.perform(w, "steal") if any(a["id"] == "steal" for a in P.available_actions(w)) else []
            outs.append((w, victim, "\n".join(b["text"] for b in feed)))
        self.assertTrue(outs)
        return outs

    def test_owner_alone_caught_is_not_a_crowd(self):
        for w, victim, text in self._run(True, 0):
            for bad in ("幾隻手", "所有人", "幾個人", "招呼客人", "一陣忙亂"):
                self.assertNotIn(bad, text)

    def test_nobody_there_cannot_catch_you(self):
        for w, victim, text in self._run(False, 0):
            caught = [f for f in w.facts.values() if f["type"] == "caught_stealing" and f["roles"]["thief"] == "player"]
            self.assertEqual(caught, [], f"四下沒人，誰逮到你？{text}")
            for bad in ("招呼客人", "沒有人回頭", "一陣忙亂", "幾隻手"):
                self.assertNotIn(bad, text)


if __name__ == "__main__":
    unittest.main()
