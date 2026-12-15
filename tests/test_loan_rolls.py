"""借錢與催債都照擲骰來（2026-12-14，Cody 定的三題）。

1. 開口借錢：不到朋友也有機會（交情越淺越難，不到零）；借到了條件比較差（期限短或要利錢），條件由對方說出口。
2. 收帳的人當面拿錢：拿多少擲骰，狠的容易搜光、心軟的多半留一頓飯錢，兩邊都不是一定；錢從欠債的人轉到債主手上。
3. 借錢的人情：提早討 97% 會不痛快、掉多少擲骰；借出去當下不加好感，還了或寬限了才加；短時間反覆借還遞減。
"""

import unittest

from support import new_world

from rpg import bonds, dialogue, market, player as player_mod, rapport, sim


def adult(w, skip=()):
    from rpg import limits

    return next(i for i in sorted(w.npcs) if w.npcs[i]["status"] == "normal" and i not in ("qian",) + tuple(skip)
                and not limits.is_child(w, i) and not w.npcs[i].get("bedridden"))


def talk_to(w, nid, money=200):
    w.npcs[nid]["location"] = w.player["location"]
    if nid not in w.player["met"]:
        w.player["met"].append(nid)
    w.player["money"] = money
    player_mod.perform(w, f"talk:{nid}")


def said(w):
    return "".join(b["text"] for b in w.feed)


class AskLoanTests(unittest.TestCase):
    def test_strangers_rarely_lend_and_on_worse_terms(self):
        lent = refused = 0
        terms = set()
        for seed in range(120):
            w = new_world(seed, "scholar")
            nid = adult(w)
            w.npcs[nid]["money"] = 200
            self.assertFalse(bonds.can(w, nid, "credit"))
            talk_to(w, nid)
            if w.player.get("talking_to") != nid:
                continue
            w.feed.clear()
            before = w.player["money"]
            player_mod.perform(w, "ask_loan")
            if w.player["money"] == before:
                refused += 1
                continue
            lent += 1
            ln = w.open_loans(borrower="player", lender=nid)[0]
            self.assertLessEqual(ln["principal"], 20, "shallow ties lend little")
            days = ln["due_day"] - ln["opened_day"]
            interest = ln["due_amount"] > ln["principal"]
            self.assertTrue(interest or days < dialogue.FRIEND_LOAN_DAYS, "worse terms than a friend's")
            terms.add("interest" if interest else "short")
            text = said(w)
            self.assertIn("天", text)
            if interest:
                self.assertIn(str(ln["due_amount"]), text, "the lender says how much to pay back")
            # 錢從對方手上來：不憑空生出
            self.assertEqual(w.player["money"] - before, ln["principal"])
        self.assertGreater(lent, 0, "not zero: a stranger may still lend")
        self.assertGreater(refused, lent * 2, "but much less likely than not")

    def test_chance_grows_with_closeness(self):
        w = new_world(3, "scholar")
        nid = adult(w)
        chances = []
        for lv_talks, lv_days, op in ((0, 0, 0), (6, 2, 15), (10, 3, 30)):
            rapport.acquaint(w.player)[nid] = {"talks": lv_talks, "days": lv_days, "last_day": w.day, "shared": []}
            w.npcs[nid]["opinions"]["player"] = op
            chances.append(dialogue.ask_loan_chance(w, nid))
        self.assertLess(chances[0], chances[1])
        self.assertLess(chances[1], chances[2])

    def test_overdue_elsewhere_cuts_the_chance_but_not_to_zero(self):
        w = new_world(5, "scholar")
        nid, other = adult(w), adult(w, skip=(adult(w),))
        base = dialogue.ask_loan_chance(w, nid)
        ln = w.loans[w.add_loan(other, "player", 20, 3, 0)]
        ln["due_day"] = w.day - 1
        cut = dialogue.ask_loan_chance(w, nid)
        self.assertLess(cut, base)
        self.assertGreater(cut, 0)


class CollectorTakeTests(unittest.TestCase):
    def _run(self, kind, greed, seeds=200, temper=5, debt=100):
        all_n = kept_meal = 0
        amounts = set()
        for seed in range(seeds):
            w = new_world(seed, "scholar")
            c = adult(w)
            w.npcs[c]["traits"]["kind"] = kind
            w.npcs[c]["traits"]["greed"] = greed
            w.npcs[c]["traits"]["temper"] = temper
            ln = w.loans[w.add_loan(c, "player", debt, 3, 0)]
            w.player["money"] = 40
            total = w.player["money"] + w.npcs[c]["money"]
            got, all_ = sim.collector_take(w, ln, c)
            self.assertEqual(w.player["money"] + w.npcs[c]["money"], total, "money moves, never appears or vanishes")
            self.assertEqual(ln["due_amount"], max(0, debt - got))
            amounts.add(got)
            if all_:
                all_n += 1
                self.assertEqual(w.player["money"], 0)
            elif ln["status"] == "open":
                kept_meal += 1
                self.assertGreaterEqual(w.player["money"], market.meal_price(w), "not stripped: a meal is left")
        self._amounts = amounts
        return all_n, kept_meal

    def test_hard_ones_strip_you_soft_ones_leave_a_meal(self):
        hard_all, hard_keep = self._run(kind=1, greed=9)
        soft_all, soft_keep = self._run(kind=9, greed=1)
        self.assertGreater(hard_all, soft_all)
        self.assertGreater(soft_keep, hard_keep)
        self.assertGreater(hard_keep, 0, "a hard one may still leave a meal")
        self.assertGreater(soft_all, 0, "a soft one may still take everything")

    def _cleared(self, traits, seeds=100):
        cleared = 0
        for seed in range(seeds):
            w = new_world(seed, "scholar")
            c = adult(w)
            w.npcs[c]["traits"].update(traits)
            ln = w.loans[w.add_loan(c, "player", 24, 3, 0)]
            w.player["money"] = 40
            sim.collector_take(w, ln, c)
            cleared += ln["status"] == "repaid"
        return cleared

    def test_how_much_is_rolled_not_always_everything_they_can(self):
        # 身上的錢夠還：不一定一次兩清，拿多少本身是擲骰（Q2）；兇的比較常一次拿清
        mild = self._cleared({"kind": 5, "greed": 5, "temper": 5})
        fierce = self._cleared({"kind": 3, "greed": 7, "temper": 8})
        self.assertGreater(mild, 3)
        self.assertLess(mild, 90)
        self.assertGreater(fierce, mild)
        self._run(kind=5, greed=5)
        self.assertGreater(len(self._amounts), 5, "many different amounts, not one fixed rule")

    def test_temper_matters_and_last_meal_is_rarely_taken(self):
        calm, _ = self._run(kind=5, greed=5, temper=1)
        fierce, _ = self._run(kind=5, greed=5, temper=9)
        self.assertGreater(fierce, calm)
        w = new_world(0, "scholar")
        c = adult(w)
        w.npcs[c]["traits"].update({"kind": 5, "greed": 5, "temper": 5})
        self.assertLess(sim.take_all_pct(w, c, have=1), sim.take_all_pct(w, c, have=40))
        self.assertGreater(sim.take_all_pct(w, c, have=1), 0)

    def test_take_never_exceeds_the_debt_and_clears_it(self):
        w = new_world(1, "scholar")
        c = adult(w)
        ln = w.loans[w.add_loan(c, "player", 10, 3, 0)]
        w.player["money"] = 200
        got, _ = sim.collector_take(w, ln, c)
        self.assertEqual(got, 10)
        self.assertEqual(ln["status"], "repaid")

    def test_face_to_face_dun_may_take_money(self):
        took = 0
        for seed in range(60):
            w = new_world(seed, "scholar")
            nid = adult(w)
            ln = w.loans[w.add_loan(nid, "player", 30, 7, 0)]
            ln["due_day"] = w.day - 4
            w.npcs[nid]["location"] = w.player["location"]
            w.player["money"] = 50
            for _ in range(4):
                sim.dun_player(w, ln, 4)
            if any(r["tag"] == "dun_take" and r["hit"] for r in w.flags.get("_roll_log", [])):
                took += 1
                self.assertLess(w.player["money"], 50)
        self.assertGreater(took, 0)


class LoanGoodwillTests(unittest.TestCase):
    def test_lending_adds_no_goodwill_until_repaid(self):
        w = new_world(2, "scholar")
        nid = adult(w)
        talk_to(w, nid)
        op0 = w.opinion(nid, "player")
        player_mod.perform(w, "lend:30")
        self.assertLessEqual(w.opinion(nid, "player"), op0, "no thanks yet at the moment of lending")
        ln = w.open_loans(borrower=nid, lender="player")[0]
        w.npcs[nid]["money"] = 200
        op1 = w.opinion(nid, "player")
        sim.repay(w, ln)
        got = sim.loan_thanks(w, ln)
        self.assertGreater(got, 0)
        self.assertEqual(w.opinion(nid, "player"), min(100, op1 + got))
        self.assertEqual(sim.loan_thanks(w, ln), 0, "once per loan")

    def test_ease_extends_and_thanks_once(self):
        w = new_world(4, "scholar")
        nid = adult(w)
        lid = w.add_loan("player", nid, 30, 7, 0)
        ln = w.loans[lid]
        ln["due_day"] = w.day
        talk_to(w, nid)
        ids = [a["id"] for a in player_mod.available_actions(w)]
        self.assertIn(f"ease:{lid}", ids)
        op = w.opinion(nid, "player")
        player_mod.perform(w, f"ease:{lid}")
        self.assertEqual(ln["due_day"], w.day + dialogue.EASE_DAYS)
        self.assertGreater(w.opinion(nid, "player"), op)
        if w.player.get("talking_to") == nid:
            self.assertNotIn(f"ease:{lid}", [a["id"] for a in player_mod.available_actions(w)])

    def test_repeated_lending_fades(self):
        w = new_world(6, "scholar")
        nid = adult(w)
        loans = [w.loans[w.add_loan("player", nid, 30, 7, 0)] for _ in range(3)]
        factors = [sim.loan_repeat_factor(w, ln) for ln in loans]
        self.assertEqual(factors[0], 1.0)
        self.assertLess(factors[1], factors[0])
        self.assertLess(factors[2], factors[1])
        # 隔了夠久，就不算反覆
        later = w.loans[w.add_loan("player", nid, 30, 7, 0)]
        later["opened_day"] = w.day + sim.REPEAT_WINDOW + 1
        self.assertEqual(sim.loan_repeat_factor(w, later), 1.0)

    def test_early_collect_stings_almost_always(self):
        stung = 0
        n = 400
        for seed in range(n):
            w = new_world(seed % 40, "scholar")
            w.rng.seed(seed)
            nid = adult(w)
            ln = w.loans[w.add_loan("player", nid, 30, 7, 0)]
            before = w.opinion(nid, "player")
            if dialogue.early_sore(w, nid, ln):
                stung += 1
                self.assertLess(w.opinion(nid, "player"), before)
        self.assertGreater(stung, n * 0.9)
        self.assertLess(stung, n, "97%, not 100%")


if __name__ == "__main__":
    unittest.main()
