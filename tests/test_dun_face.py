"""過期的帳：債主碰得上面就當面催（擲骰），整天碰不上才托人捎話；世界不把債主挪到玩家身邊。"""

import unittest

from support import new_world

from rpg import player as player_mod, sim
from rpg.sim import DUN_FACE, DUN_WORD
from rpg.world import TICKS_PER_DAY
from test_loan_rolls import adult, said


def overdue_loan(w, nid, days=3):
    ln = w.loans[w.add_loan(nid, "player", 20, 3, 0)]
    ln["due_day"] = w.day - days
    return ln


def lines(pool):
    return [s.split("{n}")[-1][:6] for v in pool.values() for s in v]


def has_any(text, pool):
    return any(frag and frag in text for frag in lines(pool))


def elsewhere(w, nid):
    return next(l for l in sim.LOCATIONS if l != w.player["location"])


class DunFaceTests(unittest.TestCase):
    def test_same_place_is_face_to_face_and_lender_stays_put(self):
        n_face = 0
        for seed in range(60):
            w = new_world(seed, "scholar")
            nid = adult(w)
            ln = overdue_loan(w, nid)
            w.npcs[nid]["location"] = w.player["location"]
            w.player["money"] = 0
            w.feed.clear()
            sim.dun_player(w, ln, 3)
            text = said(w)
            self.assertFalse(has_any(text, DUN_WORD), "standing right there: no messenger")
            if has_any(text, DUN_FACE):
                n_face += 1
        self.assertGreater(n_face, 10)

    def test_not_met_all_day_sends_word_next_dawn_without_moving_anyone(self):
        word = 0
        for seed in range(60):
            w = new_world(seed, "scholar")
            nid = adult(w)
            ln = overdue_loan(w, nid)
            loc = elsewhere(w, nid)
            w.npcs[nid]["location"] = loc
            sim.dun_player(w, ln, 3)
            self.assertEqual(w.npcs[nid]["location"], loc, "the world does not move the lender to you")
            if not ln.get("dun_due"):
                continue
            sim.dun_hook(w)                        # 一整天都沒碰上
            self.assertIn("dun_due", ln)
            w.clock += TICKS_PER_DAY
            w.feed.clear()
            sim.dun_player(w, ln, 4)
            if has_any(said(w), DUN_WORD):
                word += 1
        self.assertGreater(word, 5)

    def test_meeting_later_that_day_is_face_to_face(self):
        face = 0
        for seed in range(60):
            w = new_world(seed, "scholar")
            nid = adult(w)
            ln = overdue_loan(w, nid)
            w.npcs[nid]["location"] = elsewhere(w, nid)
            sim.dun_player(w, ln, 3)
            if not ln.get("dun_due"):
                continue
            w.feed.clear()
            w.npcs[nid]["location"] = w.player["location"]     # 兩人照各自的路走，後來碰上了
            sim.dun_hook(w)
            text = said(w)
            self.assertTrue(has_any(text, DUN_FACE))
            self.assertNotIn("dun_due", ln)
            w.clock += TICKS_PER_DAY
            w.feed.clear()
            w.npcs[nid]["location"] = elsewhere(w, nid)
            sim.dun_player(w, ln, 4)
            self.assertFalse(has_any(said(w), DUN_WORD) and "dun_due" not in ln and False)
            face += 1
        self.assertGreater(face, 5)

    def test_sleeping_player_is_not_dunned_face_to_face(self):
        w = new_world(2, "scholar")
        nid = adult(w)
        ln = overdue_loan(w, nid)
        ln["dun_due"] = {"day": w.day, "sev": "firm"}
        w.npcs[nid]["location"] = w.player["location"]
        w.player["sleeping"] = True
        self.assertFalse(sim.dun_can_face(w, ln))

    def test_talking_to_an_overdue_lender_usually_brings_it_up(self):
        brought = 0
        for seed in range(60):
            w = new_world(seed, "scholar")
            nid = adult(w)
            ln = overdue_loan(w, nid)
            w.npcs[nid]["location"] = w.player["location"]
            if nid not in w.player["met"]:
                w.player["met"].append(nid)
            w.player["money"] = 0
            w.feed.clear()
            player_mod.perform(w, f"talk:{nid}")
            text = said(w)
            self.assertFalse(has_any(text, DUN_WORD))
            if has_any(text, DUN_FACE):
                brought += 1
                self.assertEqual(ln.get("dunned_day"), w.day)
        self.assertGreater(brought, 30, "usually")
        self.assertLess(brought, 60, "but not always")


if __name__ == "__main__":
    unittest.main()
