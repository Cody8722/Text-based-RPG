"""擋版 A3：時間依動作類型。睡覺只在入夜出現、一覺睡到清晨；整夜不睡有代價，但每一夜各擲骰，不是必然。"""

import unittest

from support import new_world
from test_cognition import stage

from rpg import player as player_mod
from rpg.content.locations import NIGHT_PERIODS
from rpg.world import TICKS_PER_DAY, TICKS_PER_PERIOD

SLEEP_KINDS = ("rest_inn", "sleep_temple", "sleep_rough", "no_room")


def at_period(w, period):
    """把時鐘撥到今天的某個時辰開頭（只用在測試的佈景）。"""
    w.clock = (w.clock // TICKS_PER_DAY) * TICKS_PER_DAY + period * TICKS_PER_PERIOD


def sleep_ids(w):
    return [a["id"] for a in player_mod.available_actions(w) if a["id"].split(":")[0] in SLEEP_KINDS]


def wait_until_dawn(w):
    day = w.day
    while w.day == day:
        player_mod.perform(w, "wait")
        while w.pending:
            player_mod.perform(w, player_mod.available_actions(w)[0]["id"])


class SleepOnlyAtNight(unittest.TestCase):
    def test_no_sleep_in_daytime(self):
        w = new_world(5, "drifter")
        for place in ("temple", "inn", "street"):
            for period in range(6):
                stage(w, place, [])
                w.player["money"] = 100
                at_period(w, period)
                with self.subTest(place=place, period=period):
                    if period in NIGHT_PERIODS:
                        self.assertTrue(sleep_ids(w))
                    else:
                        self.assertFalse(sleep_ids(w), "白天按「睡到天亮」會整整跳過一天")

    def test_sleep_lands_on_next_dawn_within_two_periods(self):
        for place, aid in (("temple", "sleep_temple"), ("inn", "rest_inn"), ("street", "sleep_rough")):
            for period in sorted(NIGHT_PERIODS):
                w = new_world(6, "drifter")
                stage(w, place, [])
                w.player["money"] = 100
                at_period(w, period)
                day, start = w.day, w.clock
                player_mod.perform(w, aid)
                with self.subTest(place=place, period=period):
                    if w.pending:
                        continue    # 半夜被吵醒：另一回事
                    self.assertEqual(w.day, day + 1)
                    self.assertEqual(w.period, 0)
                    self.assertLessEqual(w.clock - start, 2 * TICKS_PER_PERIOD)


class StayingUpAllNight(unittest.TestCase):
    def test_up_all_night_is_rolled_and_costs_recovery(self):
        hits = misses = 0
        for seed in range(30):
            w = new_world(100 + seed, "drifter")
            stage(w, "street", [])
            w.player["money"] = 500
            w.player["health"] = 60
            at_period(w, 4)
            wait_until_dawn(w)
            log = [r for r in w.flags.get("_roll_log", []) if r["tag"] == "sleepless"]
            self.assertEqual(len(log), 1)
            self.assertTrue(3 <= log[0]["pct"] <= 97)
            self.assertEqual(w.player["sleepless"], 1)
            self.assertLessEqual(w.player["health"], 60, "沒睡的這天身子不會自己緩過來")
            if log[0]["hit"]:
                hits += 1
                self.assertLess(w.player["health"], 60)
            else:
                misses += 1
        self.assertTrue(hits and misses, f"擲骰，不是必然：{hits} 中 / {misses} 沒中")

    def test_consecutive_nights_get_harder_and_sleep_resets(self):
        w = new_world(9, "drifter")
        stage(w, "street", [])
        w.player["money"] = 500
        at_period(w, 4)
        wait_until_dawn(w)
        at_period(w, 4)
        wait_until_dawn(w)
        log = [r for r in w.flags["_roll_log"] if r["tag"] == "sleepless"]
        self.assertEqual([r["nights"] for r in log], [1, 2])
        self.assertGreater(log[1]["pct"], log[0]["pct"])
        self.assertGreaterEqual(w.player["health"], 1, "熬夜本身不會讓人在換日時昏倒")
        at_period(w, 4)
        stage(w, "temple", [])
        player_mod.perform(w, "sleep_temple")
        if not w.pending:
            self.assertEqual(w.player["sleepless"], 0)
            self.assertEqual(len([r for r in w.flags["_roll_log"] if r["tag"] == "sleepless"]), 2)


if __name__ == "__main__":
    unittest.main()
