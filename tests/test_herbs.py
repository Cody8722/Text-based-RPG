"""賣的藥草要上山採、放久會枯、上山前要先花錢買藥鋤藥簍（rpg/herbs.py）。

世界規則「不能憑空出現東西」：藥草從山上採來，錢在玩家與賣家、賣家與行商之間轉手，總數不憑空多出來。
"""

import unittest

from support import new_world
from test_market import at, dawn, heal_town, ids, opening

from rpg import herbs, sim, vocation
from rpg import player as player_mod
from rpg.world import TICKS_PER_PERIOD


def herbalist(seed=5):
    """只會草藥學的流浪漢：能擺的攤只有賣藥草。"""
    return opening(seed=seed, bg="drifter", skills=("herbal",))


class StallNeedsHerbsTests(unittest.TestCase):
    def test_no_herbs_no_herb_stall_and_says_why(self):
        w = herbalist()
        at(w, "market", 1)
        got = ids(w)
        self.assertNotIn("stall:herbal", got)
        self.assertIn("stall_empty:herbal", got)
        label = next(a for a in player_mod.available_actions(w) if a["id"] == "stall_empty:herbal")
        self.assertEqual(label.get("hint"), "info")
        self.assertEqual(player_mod.action_ticks("stall_empty:herbal"), 0)

    def test_each_customer_takes_one_bundle(self):
        for seed in range(1, 16):
            w = herbalist(seed)
            heal_town(w)
            at(w, "market", 1)
            w.weather = "晴"
            w.player["inventory"]["herbs"] = [[w.day, 2, 0]]
            before = w.player["money"]
            player_mod.perform(w, "stall:herbal")
            sold = 2 - herbs.count(w)
            each = vocation.STALL["herbal"][2]
            self.assertIn(w.player["money"] - before, (sold * each, sold * (each + 1)))
            self.assertLessEqual(sold, 2, "you cannot sell herbs you do not have")

    def test_other_trades_need_no_herbs(self):
        w = opening(bg="scholar")
        at(w, "market", 1)
        self.assertIn("stall:lore", ids(w))


class GatherTests(unittest.TestCase):
    def test_needs_tools_and_says_where_to_get_them(self):
        w = herbalist()
        at(w, "gate", 0)
        self.assertNotIn("gather", ids(w))
        self.assertIn("gather_no_tool", ids(w))
        w.player["inventory"][herbs.TOOL] = 1
        self.assertIn("gather", ids(w))

    def test_anyone_can_gather_with_tools(self):
        """2026-12 Cody 決定：不會草藥的人也能上山採（採得少、會採錯，見 test_herb_novice.py）。"""
        w = opening(bg="escort")
        at(w, "gate", 0)
        self.assertIn("gather_no_tool", ids(w))
        w.player["inventory"][herbs.TOOL] = 1
        self.assertIn("gather", ids(w))

    def test_two_periods_morning_only_once_a_day(self):
        w = herbalist()
        w.player["inventory"][herbs.TOOL] = 1
        at(w, "gate", 2)
        self.assertNotIn("gather", ids(w), "too late to get back before dark")
        self.assertIn("gather_late", ids(w))
        at(w, "gate", 0)
        self.assertEqual(player_mod.action_ticks("gather"), 2 * TICKS_PER_PERIOD)
        start = w.clock
        player_mod.perform(w, "gather")
        w.pending = None
        self.assertEqual(w.clock - start, 2 * TICKS_PER_PERIOD)
        w.player["location"] = "gate"
        at(w, "gate", 1)
        self.assertNotIn("gather", ids(w), "one trip up the hill a day")

    def test_yield_is_rolled_and_rain_cuts_it(self):
        dry, wet = 0, 0
        for seed in range(1, 41):
            for weather in ("晴", "雨"):
                w = herbalist(seed)
                w.player["inventory"][herbs.TOOL] = 1
                at(w, "gate", 0)
                w.weather = weather
                player_mod.perform(w, "gather")
                got = herbs.count(w)
                self.assertLessEqual(got, herbs.GATHER_TRIES)
                if weather == "晴":
                    dry += got
                else:
                    wet += got
        self.assertGreater(dry, wet * 1.5, (dry, wet))
        self.assertGreater(wet, 0, "rain makes it harder, not impossible")

    def test_tools_can_break(self):
        broke = 0
        for seed in range(1, 121):
            w = herbalist(seed)
            w.player["inventory"][herbs.TOOL] = 1
            at(w, "gate", 0)
            player_mod.perform(w, "gather")
            broke += not herbs.has_tools(w)
        self.assertGreater(broke, 0)
        self.assertLess(broke, 30)


class WiltTests(unittest.TestCase):
    def test_old_herbs_wilt_fresh_ones_mostly_keep(self):
        kept_fresh, kept_old = 0, 0
        for seed in range(1, 31):
            w = herbalist(seed)
            w.player["inventory"]["herbs"] = [[w.day - 3, 10, 0], [w.day, 10, 0]]
            dawn(w)
            b = dict((d, n) for d, n, _ in herbs.batches(w))
            kept_old += b.get(w.day - 4, 0)
            kept_fresh += b.get(w.day - 1, 0)
        self.assertGreater(kept_fresh, 30 * 10 * 0.75)
        self.assertLess(kept_old, 30 * 10 * 0.25)

    def test_no_herbs_no_rolls(self):
        """身上沒有藥草就不擲枯不枯的骰：不賣藥草的人，世界走向跟以前一樣。"""
        a, b = herbalist(7), herbalist(7)
        b.player["inventory"]["herbs"] = []
        dawn(a)
        dawn(b)
        self.assertEqual(a.rng.getstate(), b.rng.getstate())


class BuyToolsTests(unittest.TestCase):
    def talk_to_chen(self, w):
        at(w, "market", 1)
        w.npcs["chenbo"]["location"] = "market"
        player_mod.perform(w, "talk:chenbo")
        w.pending = None

    def test_money_goes_to_the_seller_and_stock_drops(self):
        w = herbalist()
        w.player["money"] = 60
        self.talk_to_chen(w)
        self.assertIn("buy_tools", ids(w))
        total = w.player["money"] + w.npcs["chenbo"]["money"]
        stock = herbs.stock(w, "chenbo")
        player_mod.perform(w, "buy_tools")
        self.assertTrue(herbs.has_tools(w))
        self.assertEqual(herbs.stock(w, "chenbo"), stock - 1)
        self.assertEqual(w.player["money"] + w.npcs["chenbo"]["money"], total, "money only changed hands")
        self.assertEqual(w.player["money"], 60 - herbs.TOOL_PRICE)
        self.assertNotIn("buy_tools", ids(w), "you already have a set")

    def test_sold_out_means_waiting_for_the_trader(self):
        w = herbalist()
        w.player["money"] = 60
        w.npcs["chenbo"]["goods"][herbs.TOOL] = 0
        self.talk_to_chen(w)
        self.assertIn("buy_tools", ids(w))
        player_mod.perform(w, "buy_tools")
        self.assertFalse(herbs.has_tools(w))
        self.assertEqual(w.player["money"], 60)

    def test_anyone_can_buy_tools(self):
        w = opening(bg="scholar")
        w.player["money"] = 60
        self.talk_to_chen(w)
        self.assertIn("buy_tools", ids(w))
        w.player["money"] = 5
        self.assertNotIn("buy_tools", ids(w), "not enough money, no offer")

    def test_restock_is_paid_to_the_trader(self):
        w = herbalist()
        w.npcs["chenbo"]["goods"][herbs.TOOL] = 0
        w.npcs["chenbo"]["money"] = 200
        total = w.npcs["chenbo"]["money"] + w.npcs["hu"]["money"]
        herbs.restock(w, "hu")
        self.assertEqual(herbs.stock(w, "chenbo"), herbs.TOOL_STOCK_MAX)
        self.assertEqual(w.npcs["chenbo"]["money"] + w.npcs["hu"]["money"], total)
        self.assertEqual(w.npcs["chenbo"]["money"], 200 - herbs.TOOL_STOCK_MAX * herbs.TOOL_COST)

    def test_poor_seller_cannot_restock(self):
        w = herbalist()
        w.npcs["chenbo"]["goods"][herbs.TOOL] = 0
        w.npcs["chenbo"]["money"] = 5
        herbs.restock(w, "hu")
        self.assertEqual(herbs.stock(w, "chenbo"), 0)

    def test_new_world_starts_with_a_small_stock(self):
        w = new_world(3, "drifter")
        self.assertEqual(herbs.active_sellers(w), ["chenbo"])   # 行商在鎮上時也帶幾副來賣（test_herb_tools.py）
        # 玩家抵達前世界先跑了幾天：行商若回過鎮，攤主可能已經補過貨
        self.assertIn(herbs.stock(w, "chenbo"), range(1, herbs.TOOL_STOCK_MAX + 1))


class FreeTextTests(unittest.TestCase):
    def test_saying_gather_herbs_offers_the_trip(self):
        w = herbalist()
        w.player["inventory"][herbs.TOOL] = 1
        at(w, "gate", 0)
        player_mod.perform(w, "do", text="上山採藥")
        self.assertIn("gather", [o["action"] for o in w.flags.get("_do_opts") or []])


if __name__ == "__main__":
    unittest.main()
