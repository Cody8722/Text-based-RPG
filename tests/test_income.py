"""玩家的正當收入：每個出身都有活可做、一天的力氣有限、看診收得到診金、老實過日子不會必然破產也不會暴富。

回饋來源：試玩時三天找不到穩定收入（開局四十幾文、一天固定花三文、住店一晚十二文），不偷錢大約兩週就破產。
"""

import unittest

from support import new_world

from rpg import econ, market, sim, view, vocation
from rpg import player as player_mod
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


def ids(w):
    return [a["id"] for a in player_mod.available_actions(w)]


def income_ids(w):
    return [i for i in ids(w) if i.split(":")[0] in ("stall", "work_dock")]


class EveryoneCanEarnTests(unittest.TestCase):
    def test_every_background_has_honest_work_on_day_one(self):
        for bg in player_mod.BACKGROUNDS:
            w = opening(bg=bg)
            found = []
            for loc in ("dock", "market"):
                at(w, loc, 1)
                found += income_ids(w)
            self.assertTrue(found, f"{bg} has no honest work at the dock or the market")

    def test_stall_follows_what_the_player_knows_not_the_background_name(self):
        """擺攤看實際的見識：流浪漢本來沒有手藝，學了讀書識字就能代寫書信。"""
        w = opening(bg="drifter")
        at(w, "market", 1)
        self.assertFalse([i for i in ids(w) if i.startswith("stall:")])
        w = opening(bg="drifter", skills=("letters",))
        at(w, "market", 1)
        self.assertIn("stall:lore", ids(w))
        w = opening(bg="scholar")
        at(w, "market", 1)
        self.assertIn("stall:lore", ids(w))

    def test_no_stall_after_dark(self):
        w = opening(bg="scholar")
        at(w, "market", 4)
        self.assertNotIn("stall:lore", ids(w))

    def test_the_notice_board_says_where_to_find_work_once(self):
        w = opening()
        at(w, "gate", 1)
        feed = player_mod.perform(w, "notices")
        self.assertTrue(any("河埠頭" in b["text"] for b in feed))
        feed = player_mod.perform(w, "notices")
        self.assertFalse(any("河埠頭" in b["text"] for b in feed), "the hiring note is told once")


class WorkIsTiringTests(unittest.TestCase):
    def test_two_stints_a_day_then_rest(self):
        w = opening(bg="escort")
        at(w, "dock", 0)
        day = w.day
        for _ in range(vocation.WORK_PER_DAY):
            self.assertIn("work_dock", ids(w))
            player_mod.perform(w, "work_dock")
        self.assertEqual(w.day, day)
        self.assertNotIn("work_dock", ids(w))
        self.assertIn("tired", ids(w), "the player is told why the work is gone")
        tired = next(a for a in player_mod.available_actions(w) if a["id"] == "tired")
        self.assertEqual(tired.get("hint"), "info")
        # 換去市集擺攤也一樣：力氣是同一份
        w.player["skills"] = []
        at(w, "market", 2)
        self.assertFalse(income_ids(w))
        # 隔天又有力氣了
        sim.advance_to_next_dawn(w)
        w.pending = None
        at(w, "dock", 1)
        self.assertIn("work_dock", ids(w))

    def test_chores_share_the_same_strength(self):
        w = opening(bg="drifter")
        at(w, "dock", 1)
        w.player["worked"] = {"day": w.day, "n": vocation.WORK_PER_DAY}
        for nid in w.npcs:
            w.npcs[nid]["opinions"]["player"] = 50
        owner = w.properties["inn"]["owner"]
        w.npcs[owner]["location"] = "inn"
        w.player["location"] = "inn"
        player_mod.perform(w, f"talk:{owner}")
        self.assertNotIn("work", ids(w))
        w.player["worked"] = {}
        self.assertIn("work", ids(w), "with strength left, the same person does offer chores")

    def test_stall_pay_is_whole_customers(self):
        """擺攤的收入只來自擲骰決定的客人數 × 價錢（生意好時每位多一文）；客流的浮動見 test_market。"""
        for seed in range(1, 9):
            w = opening(seed=seed, bg="scholar")
            at(w, "market", 1)
            before = w.player["money"]
            player_mod.perform(w, "stall:lore")
            gained = w.player["money"] - before
            price = vocation.STALL["lore"][2]
            self.assertTrue(gained % price == 0 or gained % (price + 1) == 0, gained)
            self.assertLessEqual(gained, (price + 1) * (vocation.STALL_PASSERS + 3 + market.REP_MAX // 3))


class HealerTests(unittest.TestCase):
    def sick_patient(self, w, loc="market"):
        # 臥病在床的人本來就一直可以施治，不適合拿來測「好了就不能收診金」
        nid = next(n for n in w.npcs if w.npcs[n]["status"] == "normal" and w.npcs[n]["money"] >= 40
                   and n != w.properties["pharmacy"]["owner"] and not w.npcs[n].get("bedridden"))
        n = w.npcs[nid]
        n["condition"] = "ill"
        n["health"] = 55
        n["location"] = loc
        w.player["location"] = loc
        return nid

    def test_herbalist_background_can_treat_and_gets_a_fee(self):
        # 施治本身有可靠度（偶爾使不出來），所以看幾個種子裡至少有治好、收到診金的
        worked = 0
        for seed in range(5, 11):
            w = opening(seed=seed, bg="herbalist")
            at(w, "market", 1)
            nid = self.sick_patient(w)
            self.assertIn(f"diagnose:{nid}", ids(w))
            self.assertIn(f"cure:{nid}", ids(w), "a travelling herbalist can treat people without picking a skill")
            before, health = w.player["money"], w.npcs[nid]["health"]
            player_mod.perform(w, f"cure:{nid}")
            fee = w.player["money"] - before
            self.assertNotIn(f"cure:{nid}", ids(w), "one treatment per patient per day")
            if w.npcs[nid]["health"] > health:
                worked += 1
                self.assertTrue(0 < fee <= vocation.FEE_CAP, fee)
        self.assertGreaterEqual(worked, 3)

    def test_no_fee_for_treating_someone_who_is_fine(self):
        w = opening(bg="herbalist")
        at(w, "market", 1)
        nid = self.sick_patient(w)
        w.npcs[nid]["condition"] = "healthy"
        w.npcs[nid]["health"] = 100
        w.npcs[nid]["symptom_until"] = -1       # 世界歷史裡可能剛好有點小毛病
        self.assertNotIn(f"cure:{nid}", ids(w))

    def test_people_without_medicine_cannot_treat(self):
        w = opening(bg="escort")
        at(w, "market", 1)
        nid = self.sick_patient(w)
        self.assertNotIn(f"cure:{nid}", ids(w))
        self.assertNotIn(f"diagnose:{nid}", ids(w))


class ShopTalkAndInsightTests(unittest.TestCase):
    def test_shop_talk_once_a_day(self):
        w = opening(bg="herbalist")
        bai = w.properties["pharmacy"]["owner"]
        at(w, "pharmacy", 1)
        w.npcs[bai]["location"] = "pharmacy"
        player_mod.perform(w, f"talk:{bai}")
        talk = [i for i in ids(w) if i.startswith("shoptalk:")]
        self.assertTrue(talk, "two healers can talk shop")
        player_mod.perform(w, talk[0])
        w.player["talking_to"] = bai
        self.assertFalse([i for i in ids(w) if i.startswith("shoptalk:")])

    def test_no_insight_never_hears_hesitation(self):
        from rpg import dialogue, mind

        w = opening(bg="drifter")
        self.assertEqual(mind.sense(w.player, "insight"), 0)
        fid = next(iter(w.facts))
        w.player["knows"][fid] = {"day": w.day, "src": "self"}
        for _ in range(30):
            dialogue.notice_hesitation(w, next(iter(w.npcs)), fid, "lie")
        self.assertNotIn("doubt", w.player["knows"][fid])

    def test_doubt_shows_in_the_journal_without_the_truth(self):
        w = opening(bg="drifter")
        fid = next(f for f in w.facts if w.facts[f]["secrecy"] == "public")
        w.learn("player", fid, "notice")
        w.player["knows"][fid]["doubt"] = "lie"
        entries = view.journal(w)
        flagged = [e for e in entries if e.get("doubt")]
        self.assertTrue(flagged)
        self.assertEqual(flagged[0]["doubt"], True, "only that someone hesitated, never what kind or why")


class HungerTests(unittest.TestCase):
    def test_sleeping_hungry_does_not_heal(self):
        """睡覺補不回挨餓：空著肚子睡廟裡，醒來更虛。"""
        w = opening(bg="drifter")
        at(w, "temple", 4)
        w.player["money"] = 0
        w.player["health"] = 80
        player_mod.perform(w, "sleep_temple")
        self.assertGreater(w.player["hungry_days"], 0)
        self.assertLess(w.player["health"], 80)

    def test_eating_ends_hunger(self):
        w = opening(bg="drifter")
        at(w, "tavern", 1)
        w.player["hungry_days"] = 2
        w.player["money"] = 10
        w.player["health"] = 60
        self.assertIn("eat", ids(w))
        price = market.meal_price(w)            # 鎮上行情（衝擊）會讓飯錢浮動
        player_mod.perform(w, "eat")
        self.assertEqual(w.player["hungry_days"], 0)
        self.assertEqual(w.player["money"], 10 - price)
        self.assertGreater(w.player["health"], 60)
        self.assertNotIn("eat", ids(w), "not offered when not hungry")
        # 吃飽了，睡覺照常恢復
        at(w, "temple", 4)
        w.player["money"] = 0
        w.player["health"] = 60
        w.player["hungry_days"] = 0
        w.player["money"] = market.daily_cost(w) + 10      # 夠吃一天（飯錢會隨行情浮動）
        player_mod.perform(w, "sleep_temple")
        self.assertEqual(w.player["hungry_days"], 0)
        self.assertGreater(w.player["health"], 60)


class BalanceTests(unittest.TestCase):
    """老實過日子（不偷、不賭、不借）：活得下去，但發不了大財。完整報告：python -m rpg.cli econ --seeds 40 --days 60"""

    def test_honest_living_is_possible_but_not_lavish(self):
        rep = econ.report(seeds=6, days=60, policy="work")
        for bg, r in rep.items():
            self.assertEqual(r["broke_worlds"], 0, f"{bg}: an honest worker went broke {r}")
            self.assertGreaterEqual(r["p10"], 15, f"{bg}: barely scraping by {r}")
            self.assertLessEqual(r["max"], 700, f"{bg}: honest work made someone rich {r}")

    def test_doing_nothing_still_runs_out(self):
        rep = econ.report(seeds=3, days=30, policy="idle", backgrounds=["scholar", "drifter"])
        for bg, r in rep.items():
            self.assertEqual(r["broke_worlds"], r["n"], f"{bg}: money should not appear from nowhere {r}")


if __name__ == "__main__":
    unittest.main()
