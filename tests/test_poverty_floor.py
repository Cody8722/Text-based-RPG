"""沒錢的人的保底與擺攤收入的平衡（試玩回饋：住不起店時睡覺選項無聲消失、擺攤收入差太多、破產保底太晚、
碼頭標籤與敘事時辰不一致、清晨市集擺攤無聲消失）。"""

import statistics
import unittest

from support import new_world

from rpg import econ, market, sim, vocation
from rpg import player as player_mod
from rpg.content.locations import LOCATIONS, NIGHT_PERIODS
from rpg.game import intro_beats
from rpg.world import TICKS_PER_DAY, TICKS_PER_PERIOD


def opening(seed=5, bg="drifter", skills=()):
    w = new_world(seed, bg, skills)
    intro_beats(w)
    w.pending = None
    return w


def at(w, loc, period):
    w.clock = (w.day - 1) * TICKS_PER_DAY + period * TICKS_PER_PERIOD
    sim.place_npcs(w)
    w.player["location"] = loc
    w.player["talking_to"] = None
    w.pending = None


def acts(w):
    return {a["id"]: a for a in player_mod.available_actions(w)}


class NoMoneyForTheInnTests(unittest.TestCase):
    def test_short_of_the_inn_price_the_player_sees_why(self):
        w = opening()
        at(w, "inn", 4)
        w.player["money"] = 8
        a = acts(w)
        self.assertNotIn("rest_inn", a)
        self.assertIn("no_room", a)
        label = a["no_room"]["label"]
        self.assertIn(str(market.inn_price(w)), label)
        self.assertIn("8", label)
        self.assertIn("土地廟", label, "points to where sleeping is free")
        self.assertEqual(a["no_room"].get("hint"), "info")

    def test_with_money_the_room_is_offered_and_no_excuse_shown(self):
        w = opening()
        at(w, "inn", 4)
        w.player["money"] = 50
        a = acts(w)
        self.assertIn("rest_inn", a)
        self.assertNotIn("no_room", a)
        self.assertNotIn("sleep_rough", a)

    def test_every_night_everywhere_has_a_way_to_sleep_till_dawn(self):
        for period in sorted(NIGHT_PERIODS):
            for loc in LOCATIONS:
                w = opening()
                at(w, loc, period)
                w.player["money"] = 0
                sleeps = [i for i in acts(w) if player_mod.action_ticks(i) == "sleep"]
                self.assertTrue(sleeps, f"no way to sleep at {loc} in period {period}")

    def test_sleeping_rough_reaches_dawn_and_is_worse_than_the_temple(self):
        w = opening(bg="scholar")
        at(w, "street", 4)
        w.player["money"] = 0
        w.player["health"] = 50
        w.player["hungry_days"] = 0
        day = w.day
        player_mod.perform(w, "sleep_rough")
        self.assertEqual(w.day, day + 1)
        self.assertEqual(w.period, 0)
        self.assertLessEqual(w.player["health"], 50 + 4)

    def test_no_rough_sleep_by_day(self):
        w = opening()
        at(w, "street", 1)
        self.assertNotIn("sleep_rough", acts(w))


class FloorWithoutFriendsTests(unittest.TestCase):
    def test_broke_and_hungry_at_the_temple_in_the_morning_gets_gruel(self):
        w = opening()
        at(w, "temple", 0)
        w.player["money"] = 0
        w.player["hungry_days"] = 1
        self.assertIn("alms_gruel", acts(w))
        player_mod.perform(w, "alms_gruel")
        self.assertEqual(w.player["hungry_days"], 0)
        self.assertEqual(w.player["money"], 0)
        self.assertNotIn("alms_gruel", acts(w), "one bowl a day")

    def test_gruel_needs_no_acquaintance_and_is_only_for_the_broke(self):
        w = opening()
        at(w, "temple", 1)
        w.player["hungry_days"] = 1
        w.player["money"] = market.meal_price(w)
        self.assertNotIn("alms_gruel", acts(w), "who can afford a meal buys one")
        w.player["money"] = 0
        self.assertIn("alms_gruel", acts(w))
        at(w, "temple", 3)
        w.player["money"] = 0
        w.player["hungry_days"] = 1
        self.assertNotIn("alms_gruel", acts(w), "only mornings")

    def test_running_low_tells_the_player_where_the_floor_is(self):
        w = opening()
        w.player["money"] = 2
        w.player.pop("floor_hint_day", None)
        w.feed = []
        player_mod.player_daily(w)
        self.assertTrue(any("施粥" in b["text"] for b in w.feed))
        w.feed = []
        player_mod.player_daily(w)
        self.assertFalse(any("施粥" in b["text"] for b in w.feed), "not every day")

    def test_drifter_healer_long_game_never_hits_zero(self):
        """流浪漢開局 15 文、醫術＋草藥學，老實過十天：天亮時身上不會是 0 文（8 局裡最多一局運氣差見底）。"""
        broke = []
        for seed in range(1, 9):
            w = new_world(seed, "drifter", ("medicine", "herbal"))
            self.assertEqual(w.player["money"], 15)
            start, seen, state, steps = w.day, w.day, {}, 0
            while w.day - start < 10 and steps < 1200:
                steps += 1
                aid = econ.choose(w, "work", state)
                try:
                    player_mod.perform(w, aid)
                except player_mod.ActionError:
                    player_mod.perform(w, "wait")
                if w.day != seen:
                    seen = w.day
                    if w.player["money"] <= 0:
                        broke.append((seed, w.day))
                        break
        # 睡廟夜裡錢袋被摸是擲骰（偷竊）：8 局裡碰上連著幾晚被摸、某天見底的可以有一局，再多就是生計的底不夠
        self.assertLessEqual(len(broke), 1, broke)


class StallBalanceTests(unittest.TestCase):
    def test_stall_trades_earn_in_the_same_range(self):
        """各門手藝擺一個時辰攤的平均進帳，最多和最少差不到 2.5 倍；單趟也不會暴富。"""
        means, top = {}, {}
        for skill, domain in (("letters", "lore"), ("medicine", "medicine_trad"), ("trade", "trade"),
                              ("engineering", "engineering")):
            pays = []
            for seed in range(1, 13):
                w = opening(seed=seed, skills=(skill,))
                day0 = w.day
                for d in range(3):
                    at(w, "market", 1)
                    w.clock = (day0 - 1 + d) * TICKS_PER_DAY + TICKS_PER_PERIOD
                    sim.place_npcs(w)
                    w.player["worked"] = {}
                    w.player["hungry_days"] = 0
                    before = w.player["money"]
                    player_mod.perform(w, f"stall:{domain}")
                    pays.append(w.player["money"] - before)
                    w.pending = None
            means[domain] = statistics.mean(pays)
            top[domain] = max(pays)
        self.assertLess(max(means.values()) / min(means.values()), 2.5, means)
        self.assertLessEqual(max(top.values()), vocation.STALL_SLOTS * 5 + vocation.FEE_CAP, top)

    def test_stall_before_market_opens_says_when(self):
        w = opening(bg="scholar")
        at(w, "market", 0)
        a = acts(w)
        self.assertNotIn("stall:lore", a)
        self.assertIn("stall_closed", a)
        self.assertIn("上午", a["stall_closed"]["label"])
        at(w, "market", 4)
        self.assertIn("stall_closed", acts(w))
        w = opening(bg="drifter")
        at(w, "market", 0)
        self.assertNotIn("stall_closed", acts(w), "nothing to say to someone with no trade")


class DockTimeTests(unittest.TestCase):
    def test_dock_label_and_story_agree_on_how_long(self):
        w = opening(bg="escort")
        at(w, "dock", 2)
        label = player_mod.time_label(player_mod.action_ticks("work_dock"))
        period = w.period
        feed = player_mod.perform(w, "work_dock")
        text = "".join(b["text"] for b in feed)
        self.assertIn(label, text)
        self.assertEqual(w.period, period + 1)


if __name__ == "__main__":
    unittest.main()
