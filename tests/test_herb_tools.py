"""藥鋤藥簍的三條來路，與沒人賣時鎮上的人接手（rpg/herbs.py）。

2026-12 Cody 決定（監督頻道第五輪，甲 2 選 BCD）：
B 行商在鎮上時也直接賣，比鎮上貴；C 自己綁一副，木料上山砍、鐵件跟船家或行商買，綁出來的比較爛；
D 賣這門貨的鎮民都不在了，鎮上的人每天擲骰要不要接手，接手的人要有本錢、貨跟行商進、錢照帳流動。
不能憑空出現錢、貨、材料；誰都不會被搬到玩家身邊。
"""

import unittest

from test_market import at, dawn, ids, opening

from rpg import herbs, sim
from rpg import player as player_mod


def talk(w, nid, loc, period=1):
    at(w, loc, period)
    w.npcs[nid]["status"] = "normal"
    w.npcs[nid]["bedridden"] = False
    w.npcs[nid]["location"] = loc
    player_mod.perform(w, f"talk:{nid}")
    w.pending = None


def town_money(w):
    return w.player["money"] + sum(n["money"] for n in w.npcs.values())


class TraderSellsTests(unittest.TestCase):
    def test_trader_arrives_with_tools_and_iron_from_outside(self):
        w = opening()
        w.npcs["hu"]["goods"] = {}
        herbs.trader_arrives(w, "hu")
        self.assertEqual(herbs.stock(w, "hu"), herbs.TRADER_CARRY)
        self.assertEqual(herbs.iron_stock(w, "hu"), herbs.TRADER_IRON)

    def test_trader_sells_dearer_than_the_stall(self):
        self.assertGreater(herbs.TRADER_PRICE, herbs.TOOL_PRICE)
        w = opening()
        herbs.trader_arrives(w, "hu")
        w.player["money"] = 80
        talk(w, "hu", "market")
        label = next(a["label"] for a in player_mod.available_actions(w) if a["id"] == "buy_tools")
        self.assertIn(f"{herbs.TRADER_PRICE}文", label)
        total, stock = town_money(w), herbs.stock(w, "hu")
        player_mod.perform(w, "buy_tools")
        self.assertTrue(herbs.has_tools(w))
        self.assertFalse(herbs.crude(w))
        self.assertEqual(w.player["money"], 80 - herbs.TRADER_PRICE)
        self.assertEqual(herbs.stock(w, "hu"), stock - 1)
        self.assertEqual(town_money(w), total, "money only changed hands")

    def test_trader_does_not_pay_himself(self):
        w = opening()
        herbs.trader_arrives(w, "hu")
        before = w.npcs["hu"]["money"]
        herbs.restock(w, "hu")
        self.assertGreaterEqual(w.npcs["hu"]["money"], before)


class MakeYourOwnTests(unittest.TestCase):
    def test_wood_from_the_hill_only_when_you_have_no_tools(self):
        w = opening(bg="escort")
        at(w, "gate", 0)
        self.assertIn("cut_wood", ids(w))
        w.player["inventory"][herbs.TOOL] = 1
        self.assertNotIn("cut_wood", ids(w))
        w.player["inventory"][herbs.TOOL] = 0
        at(w, "gate", 2)
        self.assertNotIn("cut_wood", ids(w), "too late to go up the hill")
        self.assertEqual(player_mod.action_ticks("cut_wood"), herbs.WOOD_TICKS)

    def test_cutting_wood_is_a_roll(self):
        got = 0
        for seed in range(1, 41):
            w = opening(seed=seed, bg="escort")
            at(w, "gate", 0)
            w.weather = "晴"
            player_mod.perform(w, "cut_wood")
            got += bool(herbs.inv(w).get(herbs.WOOD))
            self.assertNotIn("cut_wood", ids(w) if w.period in herbs.GATHER_PERIODS else [], "once a day")
        self.assertGreater(got, 20)
        self.assertLess(got, 40)

    def test_iron_from_the_boatman_costs_money(self):
        w = opening(bg="escort")
        w.player["money"] = 30
        stock = herbs.iron_stock(w, "laohe")
        self.assertGreater(stock, 0, "the boatman starts with some old iron")
        talk(w, "laohe", "dock")
        self.assertIn("buy_iron", ids(w))
        total = town_money(w)
        player_mod.perform(w, "buy_iron")
        self.assertEqual(herbs.inv(w)[herbs.IRON], 1)
        self.assertEqual(herbs.iron_stock(w, "laohe"), stock - 1)
        self.assertEqual(w.player["money"], 30 - herbs.IRON_PRICE["laohe"])
        self.assertEqual(town_money(w), total)
        self.assertNotIn("buy_iron", ids(w), "one piece is enough")

    def test_no_iron_left_no_offer(self):
        w = opening(bg="escort")
        w.player["money"] = 30
        w.npcs["laohe"]["goods"][herbs.IRON] = 0
        talk(w, "laohe", "dock")
        self.assertNotIn("buy_iron", ids(w))

    def test_make_needs_both_materials_and_yields_a_crude_set(self):
        """綁成、綁不成兩條路都走一遍：擲骰的結果由測試給（不靠 40 個種子剛好擲出幾成）。"""
        for ok in (True, False):
            w = opening(seed=1, bg="escort")
            at(w, "market", 1)
            herbs.inv(w)[herbs.WOOD] = 1
            self.assertNotIn("make_tools", ids(w), "no iron yet")
            herbs.inv(w)[herbs.IRON] = 1
            self.assertIn("make_tools", ids(w))
            real = w.roll
            seen = []

            def roll(pct, kind, *a, **k):
                if pct == herbs.MAKE_PCT and kind == "skill" and not seen:
                    seen.append(pct)
                    return ok
                return real(pct, kind, *a, **k)

            w.roll = roll
            player_mod.perform(w, "make_tools")
            del w.roll
            self.assertEqual(seen, [herbs.MAKE_PCT], "綁不綁得成擲一次骰")
            self.assertFalse(herbs.inv(w).get(herbs.WOOD), "the wood is used up either way")
            if ok:
                self.assertTrue(herbs.has_tools(w))
                self.assertTrue(herbs.crude(w))
                self.assertFalse(herbs.inv(w).get(herbs.IRON))
            else:
                self.assertFalse(herbs.has_tools(w))
                self.assertEqual(herbs.inv(w)[herbs.IRON], 1, "a split handle keeps the iron")
        self.assertGreater(herbs.MAKE_PCT, 50, "綁得成的時候比綁不成多")

    def test_crude_set_breaks_more_and_digs_less(self):
        res = {}
        for kind in ("bought", "crude"):
            broke = got = 0
            for seed in range(1, 121):
                w = opening(seed=seed, bg="drifter", skills=("herbal",))
                herbs.inv(w)[herbs.TOOL] = 1
                if kind == "crude":
                    herbs.inv(w)[herbs.CRUDE] = True
                at(w, "gate", 0)
                w.weather = "晴"
                player_mod.perform(w, "gather")
                w.pending = None
                broke += not herbs.has_tools(w)
                got += herbs.count(w)
            res[kind] = (broke, got)
        self.assertGreater(res["crude"][0], res["bought"][0])
        self.assertLess(res["crude"][1], res["bought"][1])
        self.assertGreater(herbs.CRUDE_BREAK_PCT, herbs.TOOL_BREAK_PCT)

    def test_broken_crude_set_clears_the_mark(self):
        w = opening()
        herbs.inv(w)[herbs.TOOL] = 1
        herbs.inv(w)[herbs.CRUDE] = True
        herbs.lose_tools(w)
        self.assertFalse(herbs.crude(w))
        self.assertFalse(herbs.has_tools(w))


class TakeoverTests(unittest.TestCase):
    def gone(self, w):
        w.npcs["chenbo"]["status"] = "fled"
        w.npcs["chenbo"]["location"] = None

    def test_nobody_takes_over_while_the_stall_keeps_going(self):
        for seed in range(1, 11):
            w = opening(seed=seed)
            for _ in range(10):
                herbs.takeover(w)
            self.assertEqual(w.flags.get("_takeovers", []), [])

    def test_someone_takes_over_after_a_while_not_on_a_fixed_day(self):
        days = []
        for seed in range(1, 41):
            w = opening(seed=seed)
            self.gone(w)
            for d in range(1, 61):
                herbs.takeover(w)
                if w.flags.get("_takeovers"):
                    days.append(d)
                    break
        self.assertGreater(len(days), 30)
        self.assertGreater(len(set(days)), 3, "the day someone steps in varies")

    def test_taker_has_capital_and_stays_where_they_are(self):
        for seed in range(1, 41):
            w = opening(seed=seed)
            self.gone(w)
            w.npcs["hu"]["status"] = "away"
            where = {nid: n["location"] for nid, n in w.npcs.items()}
            rich = {nid for nid in herbs.takeover_candidates(w)}
            for _ in range(60):
                herbs.takeover(w)
                if w.flags.get("_takeovers"):
                    break
            tk = w.flags.get("_takeovers")
            if not tk:
                continue
            who = tk[0]["who"]
            self.assertIn(who, rich)
            self.assertFalse(w.npcs[who].get("child"))
            self.assertEqual(herbs.stock(w, who), 0, "starts with no stock: buys from the trader")
            self.assertEqual({nid: n["location"] for nid, n in w.npcs.items()}, where, "nobody is moved anywhere")
            self.assertEqual(herbs.active_sellers(w), [who])
            ft = [f for f in w.facts.values() if f["type"] == "took_over_trade"]
            self.assertEqual(len(ft), 1)
            return
        self.fail("no takeover in 40 worlds")

    def test_nobody_with_money_nobody_takes_over(self):
        w = opening()
        self.gone(w)
        for n in w.npcs.values():
            n["money"] = herbs.TAKEOVER_CAPITAL - 1
        for _ in range(30):
            herbs.takeover(w)
        self.assertFalse(w.flags.get("_takeovers"))

    def test_new_seller_buys_stock_from_the_trader_with_own_money(self):
        w = opening()
        self.gone(w)
        w.npcs["su"]["goods"] = {herbs.TOOL: 0}
        w.npcs["su"]["money"] = 200
        total = w.npcs["su"]["money"] + w.npcs["hu"]["money"]
        herbs.restock(w, "hu")
        self.assertEqual(herbs.stock(w, "su"), herbs.TOOL_STOCK_MAX)
        self.assertEqual(w.npcs["su"]["money"] + w.npcs["hu"]["money"], total)
        self.assertEqual(w.npcs["su"]["money"], 200 - herbs.TOOL_STOCK_MAX * herbs.TOOL_COST)

    def test_takeover_fact_reads(self):
        from rpg.content import text as T

        w = opening()
        self.gone(w)
        w.npcs["hu"]["status"] = "away"
        for _ in range(200):
            herbs.takeover(w)
            if w.flags.get("_takeovers"):
                break
        f = next(f for f in w.facts.values() if f["type"] == "took_over_trade")
        line = T.fact_text(w, f)
        self.assertNotIn("took_over_trade", line)
        self.assertIn(w.name(f["roles"]["who"]), line)
        self.assertIn("藥鋤", line)

    def test_daily_rule_runs_from_day_start(self):
        w = opening()
        self.gone(w)
        for _ in range(40):
            dawn(w)
            if w.flags.get("_takeovers"):
                break
        self.assertTrue(w.flags.get("_takeovers"))


if __name__ == "__main__":
    unittest.main()


class ToolBreakRollsTests(unittest.TestCase):
    """藥鋤壞掉的兩條路（2026-12-20 Cody）：自然磨損一擲、跟技藝無關；手生的人另有失手→弄壞兩擲。"""

    def rolls(self, w):
        w.flags["_roll_log"] = []
        herbs.tool_rolls(w)
        return [r["tag"] for r in w.flags["_roll_log"]]

    def test_skilled_hand_rolls_only_wear(self):
        w = opening(bg="herbalist")
        herbs.inv(w)[herbs.TOOL] = 1
        self.assertTrue(herbs.knows_herbs(w))
        for _ in range(30):
            self.assertEqual(self.rolls(w), ["herb_tool_wear"])

    def test_novice_rolls_at_most_three_independently(self):
        w = opening()
        herbs.inv(w)[herbs.TOOL] = 1
        if herbs.knows_herbs(w):
            self.skipTest("這個出身會草藥")
        seen = set()
        for _ in range(200):
            tags = self.rolls(w)
            self.assertLessEqual(len(tags), 3)
            self.assertEqual(tags[:2], ["herb_tool_wear", "herb_slip"])
            if len(tags) == 3:
                self.assertEqual(tags[2], "herb_slip_break")
            seen.add(len(tags))
        self.assertEqual(seen, {2, 3}, "失手了才擲會不會因此壞")

    def test_novice_breaks_tools_more_and_less_with_practice(self):
        w = opening()
        if herbs.knows_herbs(w):
            self.skipTest("這個出身會草藥")
        self.assertGreater(herbs.slip_pct(w), 0)
        w.player["herb_trips"] = 50
        self.assertEqual(herbs.slip_pct(w), herbs.NOVICE_SLIP_MIN, "再熟也偶爾失手")
        w.player["herb_trips"] = 0
        self.assertEqual(herbs.slip_pct(w), herbs.NOVICE_SLIP)
        self.assertGreater(herbs.CRUDE_SLIP_BREAK_PCT, herbs.SLIP_BREAK_PCT)
