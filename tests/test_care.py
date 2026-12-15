"""救命（rpg/care.py）：家人病危時，旁人多了幾種選擇；每一種都是擲骰，沒有保底。"""

import unittest

from support import new_world

from rpg import behaviors, care, sim


def setup(seed=5):
    """找一個有臥病家人的鎮民；把病人弄到快斷藥。"""
    w = new_world(seed, "drifter")
    pid = next(i for i, n in w.npcs.items() if n.get("bedridden") and n["status"] == "normal" and w.family_of(i))
    kin = min(w.family_of(pid), key=lambda f: (w.npcs[f]["status"] != "normal", f))
    w.npcs[kin]["status"] = "normal"               # 家人開局前幾天可能被關了：這裡只看照護，讓他在家
    w.npcs[kin]["location"] = w.npcs[kin]["home"]
    w.npcs[pid]["medicine_days"] = 0
    w.npcs[pid]["health"] = 60
    w.npcs[kin]["med_reserve"] = 0                 # 開局前幾天可能已經備過藥
    w.npcs["bai"]["status"] = "normal"
    w.medicine_stock = 4
    w.clock = (w.clock // 36) * 36 + 6 * 1      # 白天（上午）
    sim.update_needs(w)
    return w, pid, kin


class UrgencyTests(unittest.TestCase):
    def test_sicker_family_means_more_urgency_and_more_weight_to_buy(self):
        w, pid, kin = setup()
        n = w.npcs[kin]
        n["money"] = 40
        w.npcs[pid]["health"] = 60
        mild = (care.urgency(w, n), behaviors.w_medicine(w, n), care.act_boost(w, n))
        w.npcs[pid]["health"] = 10
        grave = (care.urgency(w, n), behaviors.w_medicine(w, n), care.act_boost(w, n))
        self.assertGreater(grave[0], mild[0])
        self.assertGreater(grave[1], mild[1])
        self.assertGreater(grave[2], mild[2])

    def test_no_one_sick_changes_nothing(self):
        w = new_world(5, "drifter")
        for n in w.npcs.values():
            n["needs"] = []
            self.assertEqual(care.urgency(w, n), 0)
            self.assertEqual(care.act_boost(w, n), 0)
            for b in behaviors.BEHAVIORS:
                self.assertEqual(care.distract_scale(w, n, b), 1.0)

    def test_saving_a_life_comes_before_drinking_gossip_and_debt(self):
        w, pid, kin = setup()
        n = w.npcs[kin]
        w.npcs[pid]["health"] = 10
        n["money"] = 35
        for b in ("drink", "gamble", "gossip", "idle"):
            self.assertLess(care.distract_scale(w, n, b), 1.0, b)
        self.assertEqual(care.distract_scale(w, n, "medicine"), 1.0)
        self.assertEqual(care.distract_scale(w, n, "work"), 1.0)
        self.assertLess(care.repay_scale(w, n, 30), 1.0, "paying would leave nothing for medicine")
        n["money"] = 100
        self.assertEqual(care.repay_scale(w, n, 30), 1.0, "enough for both: repay as usual")


class DoctorTests(unittest.TestCase):
    def test_short_of_money_the_doctor_may_help_but_never_always(self):
        outcomes = {"discount": 0, "credit": 0, None: 0}
        for seed in range(1, 41):
            w, pid, kin = setup(seed)
            w.npcs[pid]["health"] = 10
            w.npcs[kin]["money"] = 10
            for _ in range(10):
                outcomes[care.doctor_terms(w, kin, pid)] += 1
        self.assertGreater(outcomes["discount"], 0)
        self.assertGreater(outcomes["credit"], 0)
        self.assertGreater(outcomes[None], 0, "no guarantee: the doctor can say no")

    def test_owing_the_doctor_makes_it_harder(self):
        w, pid, kin = setup()
        before = care.doctor_chance(w, kin, pid)
        w.add_loan("bai", kin, 20, 10, 0)
        self.assertLess(care.doctor_chance(w, kin, pid), before)

    def test_credit_is_a_real_loan_and_a_refusal_keeps_the_need(self):
        got = {"credit": False, "refused": False}
        for seed in range(1, 60):
            w, pid, kin = setup(seed)
            n = w.npcs[kin]
            w.npcs[pid]["health"] = 20
            n["money"] = 8
            sim.update_needs(w)
            stock, days = w.medicine_stock, w.npcs[pid]["medicine_days"]
            behaviors.r_medicine(w, n)
            if w.medicine_stock == stock - 1:
                self.assertEqual(w.npcs[pid]["medicine_days"], days + 3)
                self.assertEqual(n["money"], 0, "pays what is in hand")
                if any(ln["lender"] == "bai" for ln in w.open_loans(borrower=kin)):
                    got["credit"] = True
            else:
                self.assertEqual(w.npcs[pid]["medicine_days"], days)
                self.assertTrue(any(x["type"] == "medicine" for x in n["needs"]), "still needs medicine")
                got["refused"] = True
        self.assertTrue(all(got.values()), got)


class ReserveTests(unittest.TestCase):
    def test_a_dose_kept_at_home_is_used_when_the_shelf_runs_dry(self):
        used = 0
        for seed in range(1, 21):
            w, pid, kin = setup(seed)
            w.npcs[kin]["med_reserve"] = 1
            w.medicine_stock = 0
            care.daily(w)
            if w.npcs[kin]["med_reserve"] == 0:
                self.assertEqual(w.npcs[pid]["medicine_days"], 3)
                used += 1
        self.assertGreater(used, 10)

    def test_reserve_is_bought_from_the_same_shelf_at_the_same_price(self):
        bought = 0
        for seed in range(1, 80):
            w, pid, kin = setup(seed)
            w.npcs[pid]["medicine_days"] = 3      # 還沒斷藥
            w.npcs[kin]["money"] = 200
            w.medicine_stock = 5
            bai = w.npcs["bai"]["money"]
            care.daily(w)
            if w.npcs[kin].get("med_reserve"):
                bought += 1
                self.assertEqual(w.medicine_stock, 4)
                self.assertEqual(w.npcs["bai"]["money"], bai + sim.MEDICINE_PRICE)
        self.assertGreater(bought, 0)

    def test_nobody_hoards_the_last_doses(self):
        for seed in range(1, 40):
            w, pid, kin = setup(seed)
            w.npcs[pid]["medicine_days"] = 3
            w.npcs[kin]["money"] = 200
            w.medicine_stock = care.HOARD_MIN_STOCK - 1
            care.daily(w)
            self.assertFalse(w.npcs[kin].get("med_reserve"))


if __name__ == "__main__":
    unittest.main()
