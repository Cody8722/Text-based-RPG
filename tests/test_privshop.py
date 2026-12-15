"""坊裡擲出來的私店（rpg/privshop.py，地圖第 5 支）。"""

import unittest

import support  # noqa: F401  （載入時擋保留種子）

from rpg import player as player_mod, privshop, sim
from rpg.world import TICKS_PER_PERIOD, new_world


def run_days(w, days):
    for _ in range(days * 6):
        sim.advance(w, TICKS_PER_PERIOD)
        w.pending = None


def open_shop(w, kind="wine", who=None):
    """直接替某個坊開一家私店（照 daily 的做法：酒跟酒館東家買）。"""
    block = privshop.wards(w)[0]
    who = who or next(nid for nid, _ in privshop._operators(w, block))
    w.npcs[who]["money"] = max(w.npcs[who]["money"], 200)
    shop = {"who": who, "kind": kind, "block": privshop.night.block_of(w, w.npcs[who]["home"]),
            "loc": w.npcs[who]["home"], "day": w.day}
    if kind == "wine":
        shop["stock"] = privshop.WINE_STOCK
    shop["fact"] = w.add_fact("private_shop", {"who": who}, place=shop["loc"], data={"kind": kind},
                              secrecy="private", importance=1, known_by=[who])
    w.flags.setdefault("_shops", []).append(shop)
    return shop


def to_period(w, p):
    while w.period != p:
        sim.advance(w, 1)
        w.pending = None


class OpenTests(unittest.TestCase):
    def test_shops_open_in_wards_with_residents(self):
        """跑一陣子，會有人在坊裡偷開店；開店的是住在那個坊、不是巡檢所的人、不是孩子。"""
        seen = 0
        for s in range(1, 9):
            w = new_world(s, "scholar")
            run_days(w, 20)
            for f in w.facts.values():
                if f["type"] != "private_shop":
                    continue
                seen += 1
                who = f["roles"]["who"]
                self.assertNotIn(who, privshop.night.PATROL)
                self.assertFalse(privshop.limits.is_child(w, who))
                self.assertEqual(f["place"], w.npcs[who]["home"])
                self.assertIn(f["data"]["kind"], privshop.KINDS)
        self.assertGreater(seen, 0)

    def test_poor_ward_more_likely(self):
        w = new_world(3, "scholar")
        block = privshop.wards(w)[0]
        for nid in privshop._residents(w, block):
            w.npcs[nid]["money"] = 5
        poor = privshop.open_pct(w, block)
        for nid in privshop._residents(w, block):
            w.npcs[nid]["money"] = 500
        self.assertGreater(poor, privshop.open_pct(w, block))
        self.assertGreaterEqual(privshop.open_pct(w, block), privshop.OPEN_BASE)

    def test_old_town_has_no_private_shops(self):
        w = new_world(3, "scholar", map_version=0)
        run_days(w, 10)
        self.assertFalse(privshop.shops(w))
        self.assertFalse(any(f["type"] == "private_shop" for f in w.facts.values()))

    def test_wine_stock_paid_to_tavern_owner(self):
        """私酒不憑空出貨：開店時跟酒館東家買，錢進酒館東家手上。"""
        for s in range(1, 60):
            w = new_world(s, "scholar")
            before = None
            for _ in range(40):
                tav = w.properties["tavern"]["owner"]
                total = sum(n["money"] for n in w.npcs.values()) + w.player["money"]
                m_tav = w.money(tav)
                n_shops = len(privshop.shops(w))
                privshop.daily(w)
                new = [x for x in privshop.shops(w)[n_shops:] if x["kind"] == "wine"]
                if new and new[0]["day"] == w.day:
                    before = (total, m_tav, new[0])
                    break
                run_days(w, 1)
            if before:
                total, m_tav, shop = before
                self.assertEqual(total, sum(n["money"] for n in w.npcs.values()) + w.player["money"])
                self.assertGreaterEqual(w.money(w.properties["tavern"]["owner"]), m_tav)
                self.assertGreater(shop["stock"], 0)
                return
        self.skipTest("沒有種子開出私酒")


class PatrolTests(unittest.TestCase):
    def test_fine_goes_to_guard_and_closes(self):
        w = new_world(5, "scholar")
        shop = open_shop(w, "wine")
        to_period(w, 5)
        old = privshop.FIND_PCT
        privshop.FIND_PCT = {3: 100, 4: 100, 5: 100}
        try:
            total = sum(n["money"] for n in w.npcs.values()) + w.player["money"]
            guards = {g: w.money(g) for g in privshop.night.PATROL}
            w.npcs[shop["who"]]["location"] = shop["loc"]
            privshop.patrol(w)
        finally:
            privshop.FIND_PCT = old
        self.assertNotIn(shop, privshop.shops(w))
        self.assertEqual(total, sum(n["money"] for n in w.npcs.values()) + w.player["money"])
        self.assertGreater(sum(w.money(g) - m for g, m in guards.items()), 0)
        f = next(f for f in w.facts.values() if f["type"] == "private_shop_fined")
        self.assertIn(f["roles"]["guard"], privshop.night.PATROL)
        seized = f["data"].get("seized", 0)
        self.assertEqual(seized, w.npcs[f["roles"]["guard"]].get("goods", {}).get("wine", 0))

    def test_keeper_stays_home_in_hours(self):
        w = new_world(5, "scholar")
        shop = open_shop(w, "gamble")
        n = w.npcs[shop["who"]]
        self.assertEqual(sim.npc_location(w, n, 4), n["home"])


class PlayerTests(unittest.TestCase):
    def setup(self, kind):
        w = new_world(5, "scholar")
        shop = open_shop(w, kind)
        to_period(w, 3)
        w.npcs[shop["who"]]["location"] = shop["loc"]
        w.player["location"] = shop["loc"]
        w.player["money"] = 50
        return w, shop

    def test_no_option_until_player_knows(self):
        w, shop = self.setup("wine")
        self.assertFalse([a for a in player_mod.available_actions(w) if a["id"].startswith("priv")])
        privshop.notice_player(w)
        self.assertIn(shop["fact"], w.player["knows"])
        self.assertTrue([a for a in player_mod.available_actions(w) if a["id"] == "privwine"])

    def test_player_wine_pays_keeper(self):
        w, shop = self.setup("wine")
        privshop.notice_player(w)
        m, stock = w.money(shop["who"]), shop["stock"]
        player_mod.perform(w, "privwine")
        self.assertEqual(w.money(shop["who"]), m + privshop.PLAYER_WINE)
        self.assertEqual(shop["stock"], stock - 1)

    def test_player_bet_is_logged_roll(self):
        w, shop = self.setup("gamble")
        privshop.notice_player(w)
        total = w.money(shop["who"]) + w.player["money"]
        player_mod.perform(w, "privbet:5")
        self.assertEqual(total, w.money(shop["who"]) + w.player["money"])
        self.assertTrue(any(r.get("tag") == "privbet" for r in w.flags.get("_roll_log", [])))


if __name__ == "__main__":
    unittest.main()
