"""第三輪試玩留下的小問題（八項）：每項只守「讀起來對」的結構，不比對整句。"""

import unittest
from unittest import mock

from support import new_world

from rpg import dialogue, mind, player as P, scene, sim, townmap, views, vocation
from rpg.content.npcs import DRIFTER_MARKS, DRIFTER_ROLES


class RepeatedStranger(unittest.TestCase):
    def test_second_mention_of_a_stranger_is_short(self):
        w = new_world(seed=4, background="herbalist")
        nid = next(i for i in w.npcs if i not in w.player["met"])
        f = {"roles": {"actor": "player", "target": nid}, "data": {"verb": "treat"}}
        view = {"actor": "player", "host": nid, "verb": "treat", "method": "施治", "effects": ["relief"], "exag": 0}
        from rpg.content import text as T

        with T.player_view(w):          # 玩家自己的版本：不認得的人叫「一個某某」
            text = views.render(w, f, view, speaker="player")
        head, _, tail = text.partition("，")
        self.assertIn("一個", head)
        self.assertNotIn("一個", tail, f"同一句裡不把「一個某某」重說一遍：{text}")


class StackedAdjectives(unittest.TestCase):
    def test_two_feels_are_joined(self):
        s = mind.describe({"hardness": 0, "warmth": "warm", "form": "lesion"})
        self.assertNotIn("的溫熱的", s)
        self.assertNotIn("軟的溫", s)
        self.assertIn("又", s)


class DrifterMarks(unittest.TestCase):
    def test_marks_do_not_fight_the_role_look(self):
        for role, _, _, look in DRIFTER_ROLES:
            for mk in DRIFTER_MARKS:
                if "臉上" in look and "臉上" in mk:
                    self.assertTrue(sim.mark_clash(look, mk))
                if "疤" in look and "疤" in mk:
                    self.assertTrue(sim.mark_clash(look, mk))

    def test_spawned_scar_face_has_no_second_face_mark(self):
        for seed in range(1, 25):
            w = new_world(seed=seed, background="drifter")
            nid = sim.spawn_drifter(w, role_index=4)
            if not nid:
                continue
            look = w.npcs[nid]["appearance"]
            self.assertLessEqual(look.count("疤"), 1, look)
            self.assertLessEqual(look.count("臉上"), 1, look)


class StallWords(unittest.TestCase):
    def test_one_customer_line_for_every_trade(self):
        self.assertEqual(set(vocation.STALL_ONE), set(vocation.STALL))
        for d, line in vocation.STALL_ONE.items():
            self.assertNotIn("幾", line)
            self.assertNotIn("他", line)
            self.assertNotIn("她", line)


class HeirMoney(unittest.TestCase):
    def test_heir_desc_does_not_promise_a_fortune(self):
        self.assertNotIn("不少錢", P.BACKGROUNDS["heir"]["desc"])


class ArriveFirst(unittest.TestCase):
    def test_place_lines_come_after_you_arrive(self):
        w = new_world(seed=6, background="drifter")
        w.pending = None
        w.player["location"] = "street"
        real = sim.ambient

        def loud(w2):
            sim.beat(w2, "ambient", "（當地的景象）")

        with mock.patch.object(sim, "ambient", loud):
            # 走路要跨過一個時辰交界，路上那一刻才會有當地的景象
            w.clock = (w.clock // sim.TICKS_PER_PERIOD + 1) * sim.TICKS_PER_PERIOD - 1
            dest = next(x for x in townmap.neighbors(w, "street") if townmap.passable(x))
            feed = P.perform(w, f"move:{dest}") if any(a["id"] == f"move:{dest}" for a in P.available_actions(w)) else None
        self.assertIsNotNone(feed)
        kinds = [b["kind"] for b in feed if b["kind"] in ("arrive", "ambient")]
        self.assertIn("arrive", kinds)
        if "ambient" in kinds:
            self.assertLess(kinds.index("arrive"), kinds.index("ambient"), kinds)
        self.assertIs(sim.ambient, real)


class AccuseMenu(unittest.TestCase):
    def test_accuse_options_are_capped(self):
        self.assertLessEqual(dialogue.ACCUSE_CASES * (dialogue.ACCUSE_PEOPLE + 1), 12)


class TieLine(unittest.TestCase):
    def test_met_line_reads_as_narration(self):
        self.assertFalse(scene.TIE_MET.startswith("你認得"))


if __name__ == "__main__":
    unittest.main()
