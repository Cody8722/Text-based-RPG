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
        """跑一陣子，會有人在坊裡偷開店；開店的是住在那個坊、不是孩子。"""
        seen = 0
        for s in range(1, 9):
            w = new_world(s, "scholar")
            # 住處會變（例如丟了差事搬出巡檢所）：比的是開店那天他住哪，不是二十天後住哪
            homes = {w.day: {nid: n["home"] for nid, n in w.npcs.items()}}
            for _ in range(20):
                run_days(w, 1)
                homes[w.day] = {nid: n["home"] for nid, n in w.npcs.items()}
            for f in w.facts.values():
                if f["type"] != "private_shop":
                    continue
                seen += 1
                who = f["roles"]["who"]
                then = homes.get(f["day"]) or homes[min(homes)]      # 開局前幾天開的：照開局時的住處
                self.assertFalse(privshop.limits.is_child(w, who))
                self.assertIn(f["place"], {then.get(who), w.npcs[who]["home"]}, (who, f["day"]))
                self.assertIn(f["data"]["kind"], privshop.KINDS)
        self.assertGreater(seen, 0, "8 局 20 天都沒人偷開店")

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


class StakeTests(unittest.TestCase):
    """第六輪 17：誰都可能開，機率照身分；有正當店面的人低但不是零。"""

    def test_stake_from_data(self):
        w = new_world(1, "scholar")
        for pid, p in w.properties.items():
            self.assertEqual(privshop.stake(w, p["owner"]), "shop")
        for g in privshop.night.PATROL:
            self.assertEqual(privshop.stake(w, g), "post")
        self.assertTrue(all(privshop.stake(w, n) in privshop.STAKES for n in w.npcs))

    def test_licensed_owner_can_be_operator(self):
        """原本寫死不開的酒館、賭坊東家，現在也在候選裡（份量很小）。"""
        w = new_world(1, "scholar")
        for pid in ("tavern", "den"):
            owner = w.properties[pid]["owner"]
            w.npcs[owner]["money"] = 200
            block = privshop.night.block_of(w, w.npcs[owner]["home"])
            if block not in privshop.wards(w):
                continue
            weights = dict(privshop._operators(w, block))
            self.assertIn(owner, weights)
            self.assertGreater(weights[owner], 0)

    def test_shop_owner_weight_and_willing_lower(self):
        w = new_world(1, "scholar")
        self.assertLess(privshop.STAKE_SCALE["shop"], privshop.STAKE_SCALE["trade"])
        self.assertLess(privshop.STAKE_SCALE["trade"], privshop.STAKE_SCALE["none"])
        self.assertLess(privshop.WILLING["shop"], privshop.WILLING["none"])
        self.assertGreaterEqual(min(v for v in privshop.WILLING.values() if v is not None), 1)
        # 官差開私店是罕見的大事：照一局 30 天倒算，挑中後敢開的機率很小但不是零，也比有店面的人小
        from rpg.world import rare_pct
        officer = rare_pct(privshop.OFFICER_P30, privshop.OFFICER_PICKS_30)
        self.assertGreater(officer, 0)
        self.assertLess(officer, privshop.WILLING["shop"])
        self.assertGreater(min(privshop.STAKE_SCALE.values()), 0)

    def test_owners_open_less_in_sim(self):
        """跑 12 局×40 天：有正當店面的人每人開店的次數，少於其他人。"""
        per = {"shop": [0, 0], "other": [0, 0]}
        for s in range(1, 13):
            w = new_world(s, "scholar")
            run_days(w, 40)
            opened = {}
            for f in w.facts.values():
                if f["type"] == "private_shop":
                    opened[f["roles"]["who"]] = opened.get(f["roles"]["who"], 0) + 1
            for b in privshop.wards(w):
                for nid in privshop._residents(w, b):
                    k = "shop" if privshop.stake(w, nid) == "shop" else "other"
                    per[k][0] += opened.get(nid, 0)
                    per[k][1] += 1
        shop_rate = per["shop"][0] / max(1, per["shop"][1])
        other_rate = per["other"][0] / max(1, per["other"][1])
        self.assertLess(shop_rate, other_rate)


class CostTests(unittest.TestCase):
    """第六輪 17：開了有代價，被看到、被告發、被抓都跟身分與地點掛鉤。"""

    def test_report_pct_rival_and_near(self):
        w = new_world(5, "scholar")
        shop = open_shop(w, "wine")
        tav = w.properties["tavern"]["owner"]
        others = [n for n in w.npcs if n not in (tav, shop["who"]) and privshop.stake(w, n) != "shop"]
        plain = others[0]
        for n in (tav, plain):
            w.npcs[n]["traits"]["honesty"] = 5
            w.npcs[n]["opinions"].pop(shop["who"], None)
            w.npcs[n].pop("outlook", None)
        self.assertGreater(privshop.report_pct(w, tav, shop), privshop.report_pct(w, plain, shop))
        base = privshop.report_pct(w, plain, shop)
        w.npcs[plain]["outlook"] = {"law": 3}
        self.assertGreater(privshop.report_pct(w, plain, shop), base)

    def test_report_pct_by_operator_stake(self):
        w = new_world(5, "scholar")
        shop = open_shop(w, "wine")
        reporter = next(n for n in w.npcs if n != shop["who"])
        old = privshop.stake
        try:
            privshop.stake = lambda w_, nid: "shop" if nid == shop["who"] else old(w_, nid)
            hi = privshop.report_pct(w, reporter, shop)
            privshop.stake = lambda w_, nid: "post" if nid == shop["who"] else old(w_, nid)
            lo = privshop.report_pct(w, reporter, shop)
        finally:
            privshop.stake = old
        self.assertGreater(hi, lo)

    def test_report_tells_guard_once(self):
        """告了：巡檢所的人知道這家私店（從告的人那裡聽來）；一個人對一家只擲一次。"""
        w = new_world(5, "scholar")
        shop = open_shop(w, "wine")
        tav = w.properties["tavern"]["owner"]
        w.learn(tav, shop["fact"], shop["who"])
        old = privshop.REPORT_BASE
        privshop.REPORT_BASE = 1000
        w.roll = lambda *a, **k: True        # 告不告是 risk 擲骰（上限 60%）：這裡只驗「告了之後」，不靠種子運氣
        try:
            privshop._report(w, shop)
            n_rep = sum(1 for f in w.facts.values() if f["type"] == "private_shop_reported")
            privshop._report(w, shop)
        finally:
            privshop.REPORT_BASE = old
        f = next(f for f in w.facts.values() if f["type"] == "private_shop_reported")
        self.assertEqual(n_rep, sum(1 for f in w.facts.values() if f["type"] == "private_shop_reported"))
        self.assertIn(f["roles"]["guard"], privshop.night.PATROL)
        self.assertIn(shop["fact"], w.npcs[f["roles"]["guard"]]["knows"])
        self.assertIn(f["roles"]["reporter"], shop["mulled"])

    def test_known_shop_found_more(self):
        w = new_world(5, "scholar")
        shop = open_shop(w, "wine")
        to_period(w, 5)
        guards = [g for g in privshop.night.PATROL if g != shop["who"]]
        before = privshop.find_pct(w, shop, guards)
        w.learn(guards[0], shop["fact"], "witness")
        self.assertGreater(privshop.find_pct(w, shop, guards), before)

    def test_crowd_seen_and_found(self):
        """開在人多的地方：被巡到的機率高；在場的人會擲骰看出來。"""
        w = new_world(5, "scholar")
        shop = open_shop(w, "wine")
        to_period(w, 3)
        w.npcs[shop["who"]]["location"] = shop["loc"]
        guards = [g for g in privshop.night.PATROL if g != shop["who"]]
        for n in w.npcs.values():
            if n["id"] != shop["who"] and n["id"] not in guards:
                n["location"] = "nowhere"
        alone = privshop.find_pct(w, shop, guards)
        crowd = [n for n in w.npcs if n not in guards and n != shop["who"]][:6]
        for n in crowd:
            w.npcs[n]["location"] = shop["loc"]
        self.assertGreater(privshop.find_pct(w, shop, guards), alone)
        old = privshop.SEE_PCT
        privshop.SEE_PCT = 1000
        try:
            privshop.see(w)
        finally:
            privshop.SEE_PCT = old
        self.assertTrue(any(shop["fact"] in w.npcs[n]["knows"] for n in crowd))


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
            wine = {g: w.npcs[g].get("goods", {}).get("wine", 0) for g in privshop.night.PATROL}
            old_facts = set(w.facts)
            w.npcs[shop["who"]]["location"] = shop["loc"]
            privshop.patrol(w)
        finally:
            privshop.FIND_PCT = old
        self.assertNotIn(shop, privshop.shops(w))
        self.assertEqual(total, sum(n["money"] for n in w.npcs.values()) + w.player["money"])
        self.assertGreater(sum(w.money(g) - m for g, m in guards.items()), 0)
        # 鎮上可能本來就有別家私店一起被巡到：看這一家的那條
        f = next(f for f in w.facts.values() if f["type"] == "private_shop_fined" and f["roles"]["who"] == shop["who"])
        self.assertIn(f["roles"]["guard"], privshop.night.PATROL)
        g = f["roles"]["guard"]
        # 巡的人身上原本可能就有收過的酒，同一趟也可能收了別家：收進來的＝這一趟每家扣下的加起來
        fines = [x for fid, x in w.facts.items() if fid not in old_facts and x["type"] == "private_shop_fined"
                 and x["roles"]["guard"] == g]
        self.assertGreater(f["data"].get("seized", 0), 0)
        self.assertEqual(sum(x["data"].get("seized", 0) for x in fines),
                         w.npcs[g].get("goods", {}).get("wine", 0) - wine[g])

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
