"""不會草藥的人也能上山採藥：採得少、會採錯、上山多了會熟練；採錯的賣不掉（rpg/herbs.py）。

2026-12 Cody 決定（監督頻道第五輪，甲 1 選 BD）。所有機率照樣擲骰夾在 3～97%；
採錯的草玩家自己分不出來，拿到濟世堂才被挑出來扔掉；大夫收藥草的錢從大夫身上轉給玩家（不憑空生錢）。
"""

import unittest

from test_market import at, dawn, ids, opening

from rpg import herbs, view
from rpg import player as player_mod


def novice(seed=5, bg="escort"):
    w = opening(seed=seed, bg=bg)
    w.player["inventory"][herbs.TOOL] = 1
    return w


def trip(w):
    at(w, "gate", 0)
    w.weather = "晴"
    w.player.pop("gathered_day", None)
    player_mod.perform(w, "gather")
    w.pending = None


class OddsTests(unittest.TestCase):
    def test_novice_starts_low_and_gets_better_with_trips(self):
        w = novice()
        first = herbs.gather_odds(w)
        self.assertEqual(first, (herbs.NOVICE_PCT, herbs.NOVICE_WRONG))
        w.player["herb_trips"] = 5
        mid = herbs.gather_odds(w)
        self.assertGreater(mid[0], first[0])
        self.assertLess(mid[1], first[1])
        w.player["herb_trips"] = 999
        self.assertEqual(herbs.gather_odds(w), (herbs.NOVICE_PCT_MAX, herbs.NOVICE_WRONG_MIN))
        self.assertLess(herbs.NOVICE_PCT_MAX, herbs.GATHER_PCT, "practice never beats really knowing herbs")
        self.assertGreater(herbs.NOVICE_WRONG_MIN, 0, "even a practiced novice sometimes picks the wrong plant")

    def test_herbalist_unchanged(self):
        w = opening(bg="drifter", skills=("herbal",))
        w.player["herb_trips"] = 0
        self.assertEqual(herbs.gather_odds(w), (herbs.GATHER_PCT, 0))


class GatherTests(unittest.TestCase):
    def test_novice_gathers_less_and_some_are_wrong(self):
        got = {"novice": [0, 0], "herbal": [0, 0]}
        for seed in range(1, 41):
            for kind, w in (("novice", novice(seed)), ("herbal", opening(seed=seed, bg="drifter", skills=("herbal",)))):
                w.player["inventory"][herbs.TOOL] = 1
                trip(w)
                got[kind][0] += herbs.count(w)
                got[kind][1] += herbs.wrong(w)
        self.assertLess(got["novice"][0], got["herbal"][0])
        self.assertGreater(got["novice"][1], 0)
        self.assertEqual(got["herbal"][1], 0, "people who know herbs do not pick the wrong plant")

    def test_player_cannot_tell_which_are_wrong(self):
        for seed in range(1, 30):
            w = novice(seed)
            trip(w)
            if herbs.wrong(w):
                break
        self.assertTrue(herbs.wrong(w))
        self.assertEqual(view.build(w, [])["player"]["herbs"], herbs.count(w), "shows the total, not the good ones")
        self.assertEqual(w.player["herb_trips"], 1)

    def test_practice_raises_yield_and_lowers_mistakes(self):
        early, late = [0, 0], [0, 0]
        for seed in range(1, 61):
            for bucket, trips in ((early, 0), (late, 30)):
                w = novice(seed)
                w.player["herb_trips"] = trips
                trip(w)
                bucket[0] += herbs.count(w)
                bucket[1] += herbs.wrong(w)
        self.assertGreater(late[0], early[0])
        self.assertLess(late[1] / max(1, late[0]), early[1] / max(1, early[0]))

    def test_novice_cannot_run_a_herb_stall(self):
        w = novice()
        w.player["inventory"]["herbs"] = [[w.day, 5, 0]]
        at(w, "market", 1)
        self.assertFalse([a for a in ids(w) if a.startswith("stall:herbal") or a.startswith("stall_empty:herbal")])

    def test_wrong_ones_wilt_too(self):
        lost = 0
        for seed in range(1, 21):
            w = novice(seed)
            w.player["inventory"]["herbs"] = [[w.day - 3, 0, 10]]
            dawn(w)
            lost += 10 - herbs.wrong(w)
        self.assertGreater(lost, 20 * 10 // 2)


class SellToDoctorTests(unittest.TestCase):
    def talk_to_bai(self, w):
        at(w, "pharmacy", 1)
        w.npcs["bai"]["location"] = "pharmacy"
        w.npcs["bai"]["status"] = "normal"
        w.npcs["bai"]["bedridden"] = False
        player_mod.perform(w, "talk:bai")
        w.pending = None

    def test_doctor_throws_out_wrong_and_pays_for_good(self):
        w = novice()
        w.player["inventory"]["herbs"] = [[w.day, 4, 3]]
        w.npcs["bai"]["money"] = 200
        self.talk_to_bai(w)
        self.assertIn("sell_herbs", ids(w))
        total = w.player["money"] + w.npcs["bai"]["money"]
        before = w.player["money"]
        player_mod.perform(w, "sell_herbs")
        self.assertEqual(herbs.count(w), 0)
        self.assertEqual(w.player["money"] - before, 4 * herbs.BUY_PRICE)
        self.assertEqual(w.player["money"] + w.npcs["bai"]["money"], total, "money only changed hands")
        self.assertEqual(herbs.buyer_stash(w), 4)

    def test_doctor_buys_only_what_he_needs_and_can_afford(self):
        w = novice()
        w.player["inventory"]["herbs"] = [[w.day, 20, 0]]
        w.npcs["bai"]["money"] = 200
        self.talk_to_bai(w)
        player_mod.perform(w, "sell_herbs")
        self.assertEqual(herbs.buyer_stash(w), herbs.BUY_CAP)
        self.assertEqual(herbs.count(w), 20 - herbs.BUY_CAP)
        w2 = novice()
        w2.player["inventory"]["herbs"] = [[w2.day, 5, 0]]
        w2.npcs["bai"]["money"] = 3
        self.talk_to_bai(w2)
        player_mod.perform(w2, "sell_herbs")
        self.assertEqual(herbs.count(w2), 4, "a doctor with 3 coins buys one bundle")

    def test_doctor_uses_up_herbs_each_day(self):
        w = novice()
        w.npcs["bai"]["goods"] = {"herbs": 5}
        dawn(w)
        self.assertEqual(herbs.buyer_stash(w), 5 - herbs.BUY_USE)

    def test_nothing_to_sell_no_offer(self):
        w = novice()
        self.talk_to_bai(w)
        self.assertNotIn("sell_herbs", ids(w))


if __name__ == "__main__":
    unittest.main()
