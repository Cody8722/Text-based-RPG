"""鎮上的行情與窮的牙齒（2026-12-13 試玩規格第 6、7、8、13、17、18 條的驗收）。

- 窮要有牙齒：吃不起飯→健康逐日掉、做活打折；吃回來就逐日回升；翻身的路（賒飯、施捨、零工）都在。
- 擺攤收入看鎮況：有人生病跟沒人生病，看病的攤子收得不一樣；擺久了有口碑；同行開著門會分走客人。
- 具名的病人會找上看病的攤子；治好了說好話。
- 搶同行生意三天，同行會有反應；藥價有原因。
- 帶大錢進鎮的出身，頭幾天就有跟身分有關的花費或麻煩。
- 鎮外衝擊大約五到七天一次，每次同時改變好幾樣看得到的東西。
"""

import unittest

from support import new_world

from rpg import market, rapport, sim, vocation
from rpg import player as player_mod
from rpg.game import intro_beats
from rpg.world import TICKS_PER_DAY, TICKS_PER_PERIOD


def opening(seed=5, bg="drifter", skills=()):
    w = new_world(seed, bg, skills)
    intro_beats(w)
    w.pending = None
    w.flags["_shock_next"] = 10 ** 6     # 預設不要有鎮外衝擊干擾；要測衝擊的測試自己打開
    w.flags.pop("_shock", None)
    return w


def at(w, loc, period):
    w.clock = (w.day - 1) * TICKS_PER_DAY + period * TICKS_PER_PERIOD
    sim.place_npcs(w)
    w.player["location"] = loc
    w.player["talking_to"] = None
    w.pending = None


def ids(w):
    return [a["id"] for a in player_mod.available_actions(w)]


def dawn(w):
    w.player["slept_for"] = w.day + 1    # 當作夜裡睡過了（熬夜的代價另有 test_sleep_time）
    end = w.day + 1
    while w.day < end:                   # 半路有要玩家決定的場面（例如有人當街討債）就當沒看見，照樣過到天亮
        sim.advance_to_next_dawn(w)
        w.pending = None


def heal_town(w, keep=None):
    for n in w.npcs.values():
        if n["id"] == keep:
            continue
        n["condition"] = "healthy"
        n["health"] = 100
        n["bedridden"] = False
        n["symptom_until"] = -1


class PovertyTests(unittest.TestCase):
    def test_three_days_without_food_hurt_and_cut_pay(self):
        fed_pay, hungry_pay = [], []
        for seed in range(1, 9):
            for hungry in (False, True):
                w = opening(seed=seed, bg="escort")
                w.player["money"] = 0 if hungry else 50
                start = w.player["health"]
                for _ in range(3):
                    dawn(w)
                if hungry:
                    self.assertEqual(w.player["hungry_days"], 3)
                    self.assertLessEqual(w.player["health"], start - 20, "three hungry days must show on the body")
                    self.assertLess(market.vigor(w), 1)
                w.weather = "晴"
                at(w, "dock", 1)
                before = w.player["money"]
                player_mod.perform(w, "work_dock")
                (hungry_pay if hungry else fed_pay).append(w.player["money"] - before)
        self.assertLess(sum(hungry_pay), sum(fed_pay) * 0.75, (hungry_pay, fed_pay))

    def test_eating_again_brings_health_back_day_by_day(self):
        w = opening(bg="scholar")
        w.player["money"] = 0
        w.player["health"] = 70
        for _ in range(3):
            dawn(w)
        low = w.player["health"]
        w.player["money"] = 60
        at(w, "tavern", 1)
        self.assertIn("eat", ids(w))
        player_mod.perform(w, "eat")
        seen = [w.player["health"]]
        for _ in range(3):
            dawn(w)
            seen.append(w.player["health"])
        self.assertGreater(seen[0], low)
        self.assertTrue(all(b > a for a, b in zip(seen, seen[1:])), seen)

    def test_living_rough_wears_you_down_to_a_ceiling(self):
        w = opening(bg="scholar")
        w.player["money"] = 200
        for _ in range(10):
            at(w, "temple", 4)
            player_mod.perform(w, "sleep_temple")
        self.assertLessEqual(w.player["health"], market.TEMPLE_CAP + 3)
        self.assertGreaterEqual(w.player["health"], 60, "sleeping rough is tiring, not deadly")
        # 睡一晚好床，就緩過來了（廟裡可能被摸走錢，住店前補足，這裡只看身子）
        w.player["money"] = 200
        at(w, "inn", 4)
        before = w.player["health"]
        player_mod.perform(w, "rest_inn")
        self.assertGreater(w.player["health"], before)

    def test_a_friendly_cook_lets_you_eat_on_credit(self):
        w = opening(bg="drifter")
        at(w, "tavern", 1)
        owner = w.properties["tavern"]["owner"]
        w.npcs[owner]["location"] = "tavern"
        w.player["money"] = 0
        w.player["hungry_days"] = 2
        w.npcs[owner]["opinions"]["player"] = 0
        self.assertNotIn(f"eat_credit:{owner}", ids(w), "strangers do not give credit")
        w.npcs[owner]["opinions"]["player"] = 35
        self.assertNotIn(f"eat_credit:{owner}", ids(w), "being liked is not enough: it takes a friendship")
        # 交情到「朋友」才肯讓你先欠著（bonds.credit_limit）
        rapport.acquaint(w.player)[owner] = {"talks": 12, "days": 4, "last_day": w.day}
        self.assertIn(f"eat_credit:{owner}", ids(w))
        player_mod.perform(w, f"eat_credit:{owner}")
        self.assertEqual(w.player["hungry_days"], 0)
        owed = w.player["tab"][owner]["amt"]
        self.assertGreater(owed, 0)
        at(w, "tavern", 2)
        w.npcs[owner]["location"] = "tavern"
        w.player["money"] = 20
        self.assertIn(f"pay_tab:{owner}", ids(w))
        player_mod.perform(w, f"pay_tab:{owner}")
        self.assertEqual(w.player["money"], 20 - owed)
        self.assertNotIn(owner, w.player["tab"])

    def test_a_kind_neighbour_may_help_a_starving_stranger(self):
        helped = 0
        for seed in range(1, 13):
            w = opening(seed=seed, bg="drifter")
            at(w, "street", 1)
            kind = max(w.npcs, key=lambda n: (w.npcs[n]["traits"]["kind"], n) if w.free(n) else (-1, n))
            w.npcs[kind]["location"] = "street"
            w.npcs[kind]["money"] = 100
            w.player["money"] = 0
            w.player["hungry_days"] = 2
            player_mod.perform(w, "look")
            helped += w.player["money"] > 0
        self.assertGreater(helped, 0, "somebody should take pity on a starving stranger now and then")
        self.assertLess(helped, 12, "pity is not guaranteed")


class StallMarketTests(unittest.TestCase):
    def stall_income(self, seed, sick):
        w = opening(seed=seed, bg="herbalist")
        heal_town(w)
        if sick:
            ill = [n for n in w.npcs if w.free(n) and n not in market.competitors(w, "medicine_trad")][:3]
            for nid in ill:
                w.npcs[nid]["condition"] = "ill"
                w.npcs[nid]["health"] = 60
        w.weather = "晴"
        at(w, "market", 1)
        w.player["inventory"]["herbs"] = [[w.day, 9, 0]]    # 賣藥草要先有藥草（rpg/herbs.py）
        dom = vocation.stall_trades(w)[0]
        before = w.player["money"]
        player_mod.perform(w, f"stall:{dom}")
        return w.player["money"] - before

    def test_sick_town_means_more_patients(self):
        healthy = [self.stall_income(s, False) for s in range(1, 31)]
        sick = [self.stall_income(s, True) for s in range(1, 31)]
        self.assertGreater(sum(sick), sum(healthy) * 1.4, (sum(sick), sum(healthy)))

    def test_word_of_mouth_grows_with_steady_work(self):
        w = opening(seed=3, bg="scholar")
        lines = []

        def calm_odds():      # 只比口碑：需求固定（行商、鎮外衝擊什麼時候來都是擲骰的）
            orig = market.demand
            market.demand = lambda w_, d: (1.0, [])
            try:
                return market.stall_odds(w, "lore", vocation.STALL["lore"][3])
            finally:
                market.demand = orig

        odds0 = calm_odds()
        for _ in range(5):
            w.weather = "晴"
            at(w, "market", 1)
            lines += [b["text"] for b in player_mod.perform(w, "stall:lore")]
            dawn(w)
        self.assertGreaterEqual(market.reputation(w, "lore"), 3)
        self.assertTrue(any(t in lines for t in market.REP_LINES.values()), "regulars are mentioned once word spreads")
        w.weather = "晴"
        odds1 = calm_odds()
        self.assertGreater(odds1["pct"] + odds1["extra"] * 10, odds0["pct"] + odds0["extra"] * 10)
        # 不擺就慢慢淡掉
        for _ in range(8):
            dawn(w)
        self.assertLess(market.reputation(w, "lore"), 3)

    def test_second_stall_of_the_day_draws_fewer(self):
        w = opening(bg="scholar")
        w.weather = "晴"
        at(w, "market", 1)
        first = market.stall_odds(w, "lore", 50)["pct"]
        player_mod.perform(w, "stall:lore")
        w.weather = "晴"
        second = market.stall_odds(w, "lore", 50)["pct"]
        self.assertLess(second, first)

    def test_an_open_rival_takes_customers(self):
        w = opening(bg="herbalist")
        w.weather = "晴"
        rivals = market.competitors(w, "medicine_trad")
        self.assertTrue(rivals, "a town with a pharmacy has a medical rival")
        open_ = market.stall_odds(w, "medicine_trad", 40)["pct"]
        for r in rivals:
            w.npcs[r]["bedridden"] = True
        closed = market.stall_odds(w, "medicine_trad", 40)["pct"]
        self.assertGreater(closed, open_)


class NamedPatientTests(unittest.TestCase):
    def test_a_sick_neighbour_comes_to_the_stall(self):
        for seed in (1, 2, 3, 4):
            w = opening(seed=seed, bg="herbalist")
            heal_town(w)
            nid = next(n for n in w.npcs if w.free(n) and n not in market.competitors(w, "medicine_trad")
                       and w.npcs[n]["money"] >= 40)
            w.npcs[nid]["condition"] = "ill"
            w.npcs[nid]["health"] = 55
            w.npcs[nid]["location"] = "street"
            before = w.opinion(nid, "player")
            came = False
            for _ in range(12):
                at(w, "market", 1)
                heal_town(w, keep=nid)        # 這裡只看這一個病人會不會找上門（別人這期間病倒不算）
                w.npcs[nid]["location"] = "street"
                w.player["worked"] = {}
                feed = player_mod.perform(w, "stall:medicine_trad")
                if nid in w.player.get("patients", {}):
                    came = True
                    self.assertTrue(any(w.npcs[nid]["call"] in b["text"] or w.npcs[nid]["role"] in b["text"] for b in feed))
                    break
            self.assertTrue(came, f"seed {seed}: no named patient in twelve stalls")
            rec = w.player["patients"][nid]
            if rec["relief"]:
                self.assertGreater(w.opinion(nid, "player"), before, "a cured neighbour thinks better of you")


    def test_no_pity_counter_every_stall_is_its_own_roll(self):
        w = opening(seed=7, bg="herbalist")
        heal_town(w)
        nid = next(n for n in w.npcs if w.free(n) and n not in market.competitors(w, "medicine_trad"))
        w.npcs[nid]["condition"] = "ill"
        w.npcs[nid]["location"] = "street"
        streak = longest = 0
        for _ in range(300):
            if market.named_patient(w, "medicine_trad"):
                streak = 0
            else:
                streak += 1
                longest = max(longest, streak)
        self.assertGreaterEqual(longest, 4, "four empty stalls in a row must be possible: no guaranteed fourth")
        rolls = [r for r in w.flags.get("_roll_log", []) if r["tag"] == "named_patient"]
        self.assertTrue(rolls and all(3 <= r["pct"] <= 97 for r in rolls))


class RivalTests(unittest.TestCase):
    def test_three_days_of_stealing_patients_gets_a_reaction(self):
        w = opening(seed=2, bg="herbalist")
        bai = market.pharmacist(w)
        price0, _ = market.medicine_price(w)
        op0 = w.opinion(bai, "player")
        money0 = w.npcs[bai]["money"]
        days = 0
        for _ in range(6):
            w.weather = "晴"
            at(w, "market", 1)
            player_mod.perform(w, "stall:medicine_trad")
            at(w, "market", 2)
            player_mod.perform(w, "stall:medicine_trad")
            days += 1
            if market.rivals(w).get(bai, {}).get("stage"):
                break
            dawn(w)
        r = market.rivals(w)[bai]
        self.assertLessEqual(days, 4)
        self.assertIn(r["stage"], ("coop", "cut", "badmouth"))
        price1, why = market.medicine_price(w)
        changed = (w.opinion(bai, "player") != op0) or price1 != price0
        self.assertTrue(changed, "the rival's attitude or prices change")
        if r["stage"] != "coop":
            self.assertTrue([f for f in w.facts.values() if f["type"] == "trade_rivalry"], "people talk about it")
        # 碰上面時，同行會開口說
        at(w, "pharmacy", 1)
        w.npcs[bai]["location"] = "pharmacy"
        feed = player_mod.perform(w, "look")
        # 還沒對上名字的同行，旁白只說身分（「認得」規則）；認識了才叫名字
        who = w.name(bai) if bai in w.player["met"] else w.npcs[bai]["role"]
        self.assertTrue(any(b["kind"] == "speech" and who in b["text"] for b in feed))
        self.assertLess(w.npcs[bai]["money"], money0 + 400)

    def test_rival_loses_the_patients_you_saw(self):
        w = opening(seed=4, bg="herbalist")
        bai = market.pharmacist(w)
        market.note_competition(w, "medicine_trad", 20)
        control = opening(seed=4, bg="herbalist")
        dawn(w)
        dawn(control)
        self.assertLess(w.npcs[bai]["money"], control.npcs[bai]["money"])

    def test_medicine_price_has_reasons(self):
        w = opening(bg="herbalist")
        w.medicine_stock = 4
        w.flags["_restock_day"] = -99
        price, why = market.medicine_price(w)
        self.assertIn("peer", why)
        self.assertLess(price, sim.MEDICINE_PRICE)
        w.medicine_stock = 0
        short, why = market.medicine_price(w)
        self.assertIn("short", why)
        self.assertGreater(short, price)
        w.medicine_stock = 4
        w.flags["_restock_day"] = w.day
        cheap, why = market.medicine_price(w)
        self.assertIn("restock", why)
        stranger = opening(bg="escort")
        stranger.medicine_stock = 4
        stranger.flags["_restock_day"] = -99
        self.assertEqual(market.medicine_price(stranger), (sim.MEDICINE_PRICE, []))
        # 買藥的選項上看得到原因
        bai = market.pharmacist(w)
        at(w, "pharmacy", 1)
        w.npcs[bai]["location"] = "pharmacy"
        w.player["money"] = 100
        player_mod.perform(w, f"talk:{bai}")
        label = next(a["label"] for a in player_mod.available_actions(w) if a["id"] == "buy_med")
        self.assertIn(market.PRICE_REASONS["restock"], label)


class HeirTests(unittest.TestCase):
    def test_a_rich_heir_usually_feels_money_pressure_within_five_days(self):
        felt = 0
        for seed in range(1, 31):
            w = opening(seed=seed, bg="heir")
            notes = []
            for _ in range(5):
                at(w, "inn", 4)
                notes += [b["text"] for b in player_mod.perform(w, "rest_inn")]
            felt += bool(w.player.get("pressure"))
            self.assertTrue(any("咽不下" in t for t in notes), "the extra upkeep is explained")
        self.assertGreaterEqual(felt, 18, f"only {felt}/30 heirs got pickpocketed in their first days")
        self.assertLess(felt, 30, "being pickpocketed must stay a roll, not a scheduled certainty")

    def test_pickpocket_rolls_are_logged_and_clamped(self):
        w = opening(seed=3, bg="heir")
        for _ in range(4):
            dawn(w)
        rolls = [r for r in w.flags.get("_roll_log", []) if r["tag"] == "heir_pickpocket"]
        self.assertTrue(rolls, "every pickpocket roll leaves a hidden record")
        for r in rolls:
            self.assertTrue(3 <= r["pct"] <= 97, r)
            self.assertIn("hit", r)

    def test_plain_backgrounds_pay_plain_prices(self):
        w = opening(bg="drifter")
        self.assertEqual(market.daily_cost(w), player_mod.DAILY_COST)
        h = opening(bg="heir")
        self.assertGreater(market.daily_cost(h), player_mod.DAILY_COST)


class HonestThiefTests(unittest.TestCase):
    """沒有真正老實的人（2026-12 作者決定）：老實人走投無路也可能偷，只是機會很小。"""

    def test_a_desperate_honest_person_might_steal(self):
        from rpg import behaviors

        w = new_world(5, "drifter")
        nid = next(i for i, n in sorted(w.npcs.items()) if n["traits"]["honesty"] >= 8)
        n = w.npcs[nid]
        n["money"] = 0
        honest = behaviors.w_steal(w, n)
        self.assertGreater(honest, 0, "even the most honest can be driven to it")
        n["traits"]["honesty"] = 2
        self.assertGreater(behaviors.w_steal(w, n), honest * 10, "but far less often than a dishonest one")
        n["money"] = 500
        n["traits"]["honesty"] = 9
        self.assertEqual(behaviors.w_steal(w, n), 0, "nobody steals for no reason")

    def test_thief_weight_is_never_zero(self):
        from rpg import behaviors

        w = new_world(5, "drifter")
        for n in w.npcs.values():
            self.assertGreater(behaviors.thief_weight(n), 0)


class ShockTests(unittest.TestCase):
    def run_days(self, seed, days):
        w = new_world(seed, "drifter", ())
        starts = []
        for _ in range(days):
            dawn(w)
            sh = market.active_shock(w)
            if sh and sh["start"] == w.day:
                starts.append(w.day)
        return w, starts

    def test_shocks_come_about_every_five_to_seven_days_but_never_on_a_fixed_day(self):
        gaps = []
        for seed in range(1, 11):
            w, starts = self.run_days(seed, 40)
            self.assertGreaterEqual(len(starts), 4, starts)
            gaps += [b - a for a, b in zip(starts, starts[1:])]
        self.assertGreaterEqual(min(gaps), market.SHOCK_GAP[0], gaps)
        mean = sum(gaps) / len(gaps)
        self.assertTrue(5 <= mean <= 7, (mean, gaps))
        self.assertGreater(max(gaps), market.SHOCK_GAP[1], "past the due day it is still a roll, so some come late")

    def force(self, kind, bg="herbalist"):
        w = opening(bg=bg)
        w.flags["_shock_next"] = w.day + 1
        w.rng.seed(1)
        orig = market.SHOCKS
        market.SHOCKS = {kind: orig[kind]}
        try:
            feed_before = len(w.feed)
            for _ in range(15):      # 到期之後每天擲骰，等它來
                dawn(w)
                if market.active_shock(w):
                    break
        finally:
            market.SHOCKS = orig
        self.assertEqual(market.active_shock(w)["kind"], kind)
        self.assertTrue(any(b["kind"] == "news" for b in w.feed[feed_before:] + w.feed), "the town hears about it")
        return w

    def test_herb_shortage(self):
        base = opening()
        base.medicine_stock = 4
        p0 = market.medicine_price(base)[0]
        w = self.force("herb_short")
        self.assertEqual(w.medicine_stock, 0)
        self.assertGreater(market.medicine_price(w)[0], p0 - 8)
        self.assertIn("herb_short", market.demand(w, "herbal")[1])

    def test_levy(self):
        w0 = opening()
        w = self.force("levy")
        self.assertGreater(market.meal_price(w), player_mod.DAILY_COST)
        richest = max(w0.npcs, key=lambda n: w0.npcs[n]["money"])     # 只比開局就在的人（之後可能來了新面孔）
        self.assertLess(w.npcs[richest]["money"], w0.npcs[richest]["money"] + 400)
        self.assertGreater(market.demand(w, "lore")[0], market.demand(w0, "lore")[0])

    def test_refugees(self):
        w0 = opening()
        w = self.force("refugees")
        self.assertGreater(len(w.npcs), len(w0.npcs), "new faces arrive")
        at(w, "temple", 1)
        w.player["money"] = 50
        self.assertIn("gruel", ids(w))

    def test_convoy(self):
        w = self.force("convoy", bg="escort")
        self.assertGreater(market.inn_price(w), player_mod.INN_PRICE)
        at(w, "inn", 1)
        self.assertIn("convoy", ids(w))
        before = w.player["money"]
        player_mod.perform(w, "convoy")
        self.assertGreater(w.player["money"], before)

    def test_cold_wave(self):
        w0 = opening()
        heal_town(w0)
        w = opening()
        heal_town(w)
        w.flags["_shock_next"] = w.day + 1
        orig = market.SHOCKS
        market.SHOCKS = {"cold_wave": orig["cold_wave"]}
        try:
            for _ in range(15):
                dawn(w)
                if market.active_shock(w):
                    break
        finally:
            market.SHOCKS = orig
        self.assertGreaterEqual(len(market.sick_people(w)), 2)
        self.assertIn("demand", market.medicine_price(w)[1])


if __name__ == "__main__":
    unittest.main()
