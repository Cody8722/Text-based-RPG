"""丟了差事的空缺（2026-12-21 Cody：A 縣衙過幾天從鎮上的人裡派新人；C 空缺期間求情或花錢走門路復職）。"""

import unittest

import support  # noqa: F401  （把 repo 根目錄放進 sys.path）

from rpg import office, sanction, sim
from rpg.world import TICKS_PER_DAY, new_world


def dismissed_captain(seed=11):
    w = new_world(seed, "scholar")
    sanction.discipline(w, "zhao", None)      # 第一次停差
    sanction.discipline(w, "zhao", None)      # 第二次丟差事
    return w


def rolls(w, answers):
    """依擲骰的類別給答案：answers[kind] 是 True/False。"""
    w.roll = lambda pct, kind, *a, **k: answers.get(kind, False)


class VacancyTests(unittest.TestCase):
    def test_dismissal_opens_a_vacancy_and_the_post_stays_with_him_until_filled(self):
        w = dismissed_captain()
        self.assertTrue(w.npcs["zhao"]["dismissed"])
        self.assertEqual(office.vacancy(w, "captain")["who"], "zhao")
        self.assertEqual(office.captain(w), "zhao")
        self.assertFalse(sanction.on_duty(w, "zhao"))

    def test_county_waits_then_picks_a_townsperson(self):
        w = dismissed_captain()
        rolls(w, {"choice": True})
        w.npcs["zhao"]["money"] = 0                  # 沒錢走門路
        rolls(w, {"choice": False})                  # 頭幾天不試、縣衙也還派不出人
        for _ in range(office.FILL_MIN):
            w.clock += TICKS_PER_DAY
            office.daily(w)
        self.assertEqual(office.captain(w), "zhao")
        before = set(w.npcs)
        rolls(w, {"choice": True, "react": False})   # 丟差的人去求情沒成；縣衙派人
        w.clock += TICKS_PER_DAY
        office.daily(w)
        new = office.captain(w)
        self.assertNotEqual(new, "zhao")
        self.assertEqual(set(w.npcs), before, "新捕頭不能憑空生出來")
        n = w.npcs[new]
        self.assertEqual(n["role"], office.TITLE["captain"])
        self.assertEqual(n["schedule"], list(office._founder_spec("captain")["schedule"]))
        self.assertTrue(sanction.on_duty(w, new))
        self.assertIn(new, office.patrol(w))
        self.assertNotIn("zhao", office.patrol(w))
        self.assertIsNone(office.vacancy(w, "captain"))
        self.assertTrue(any(f["type"] == "officer_appointed" for f in w.facts.values()))
        self.assertNotIn("捕頭", w.npcs["zhao"]["aliases"])

    def test_no_reinstatement_once_the_new_man_is_in(self):
        w = dismissed_captain()
        w.npcs["zhao"]["money"] = 500
        w.clock += TICKS_PER_DAY * office.FILL_MIN
        rolls(w, {"choice": True, "react": False})
        office.daily(w)
        self.assertNotEqual(office.captain(w), "zhao")
        rolls(w, {"choice": True, "react": True})
        money = w.money("zhao")
        w.clock += TICKS_PER_DAY
        office.daily(w)
        self.assertTrue(w.npcs["zhao"]["dismissed"])
        self.assertEqual(w.money("zhao"), money, "沒有空缺就不會再去塞錢")

    def test_paying_for_strings_moves_money_to_a_townsperson(self):
        w = dismissed_captain()
        w.npcs["zhao"]["money"] = 100
        total = sum(n["money"] for n in w.npcs.values()) + w.player["money"]
        before = {i: w.money(i) for i in w.npcs}
        rolls(w, {"choice": True, "react": True})
        office.daily(w)
        f = next(f for f in w.facts.values() if f["type"] == "officer_reinstated")
        b = f["roles"]["via"]
        self.assertIn(b, dict(office.brokers(w, "zhao")))
        before_b = before[b]
        self.assertFalse(w.npcs["zhao"]["dismissed"])
        self.assertTrue(sanction.on_duty(w, "zhao"))
        self.assertEqual(office.captain(w), "zhao")
        self.assertIsNone(office.vacancy(w, "captain"))
        self.assertEqual(w.money("zhao"), 100 - office.STRINGS_PRICE)
        self.assertEqual(w.money(b), before_b + office.STRINGS_PRICE)
        self.assertEqual(sum(n["money"] for n in w.npcs.values()) + w.player["money"], total)
        self.assertEqual(f["data"]["how"], "paid")

    def test_money_is_gone_even_if_the_strings_fail(self):
        w = dismissed_captain()
        w.npcs["zhao"]["money"] = 100
        total_others = sum(n["money"] for i, n in w.npcs.items() if i != "zhao")
        rolls(w, {"choice": True, "react": False})
        office.daily(w)
        self.assertTrue(w.npcs["zhao"]["dismissed"])
        self.assertEqual(w.money("zhao"), 100 - office.STRINGS_PRICE)
        self.assertEqual(sum(n["money"] for i, n in w.npcs.items() if i != "zhao"), total_others + office.STRINGS_PRICE)

    def test_broker_is_drawn_not_fixed(self):
        w = dismissed_captain()
        cands = dict(office.brokers(w, "zhao"))
        self.assertGreaterEqual(len(cands), 3)
        for i in cands:
            owns = any(p["owner"] == i for p in w.properties.values())
            self.assertTrue(owns or office.is_officer(w, i), i)
        picked = set()
        for _ in range(60):
            picked.add(office.broker(w, "zhao"))
        self.assertGreater(len(picked), 2, "收錢的人不能每次都是同一個")

    def test_pleading_without_money(self):
        w = dismissed_captain()
        w.npcs["zhao"]["money"] = 0
        rolls(w, {"choice": True, "react": True})
        office.daily(w)
        self.assertFalse(w.npcs["zhao"]["dismissed"])
        f = next(f for f in w.facts.values() if f["type"] == "officer_reinstated")
        self.assertEqual(f["data"]["how"], "plead")

    def test_reinstated_officer_loses_the_post_again_on_the_next_offense(self):
        w = dismissed_captain()
        w.npcs["zhao"]["money"] = 0
        rolls(w, {"choice": True, "react": True})
        office.daily(w)
        sanction.discipline(w, "zhao", None)
        self.assertTrue(w.npcs["zhao"]["dismissed"])
        self.assertIsNotNone(office.vacancy(w, "captain"))

    def test_new_captain_investigates(self):
        w = dismissed_captain()
        w.npcs["zhao"]["money"] = 0
        w.clock += TICKS_PER_DAY * office.FILL_MIN
        rolls(w, {"choice": True, "react": False})
        office.daily(w)
        new = office.captain(w)
        del w.roll
        self.assertTrue(w.free(new))
        sim.investigate(w)      # 不出錯：辦案讀的是現在的捕頭

    def test_nothing_rolls_without_a_vacancy(self):
        w = new_world(11, "scholar")
        state = w.rng.getstate()
        office.daily(w)
        self.assertEqual(w.rng.getstate(), state)


if __name__ == "__main__":
    unittest.main()
