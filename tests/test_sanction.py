"""犯了事的後果：讓社會來制裁（2026-12-20 Cody）。當場扣押、賠湯藥費、名聲、吃過虧少犯、官差被上頭查。"""

import unittest

import support  # noqa: F401  （把 repo 根目錄放進 sys.path）

from rpg import behaviors as B, night, sanction, sim
from rpg.world import new_world


def town(seed=11):
    w = new_world(seed, "scholar")
    w.flags["_sanction_seq"] = w.fact_seq
    plain = [nid for nid in sorted(w.npcs) if nid not in night.PATROL and w.npcs[nid]["status"] == "normal"
             and not w.npcs[nid].get("child") and not w.npcs[nid].get("bedridden")]
    return w, plain


def always(w):
    w.roll = lambda *a, **k: True


class SpotTests(unittest.TestCase):
    def fight_in_front_of(self, guard_here: bool):
        w, plain = town()
        a, b = plain[0], plain[1]
        for x in (a, b):
            w.npcs[x]["location"] = "street"
        w.npcs["zhao"]["location"] = "street" if guard_here else "temple"
        w.npcs[a]["money"] = 100
        total = sum(n["money"] for n in w.npcs.values()) + w.player["money"]
        fid, _ = B.resolve_fight(w, a, b, "street")
        always(w)
        sanction.sweep(w)
        return w, a, b, fid, total

    def test_guard_on_the_spot_detains_and_the_attacker_pays_the_victim(self):
        w, a, b, fid, total = self.fight_in_front_of(True)
        self.assertEqual(w.npcs[a]["status"], "jailed")
        arrest = next(f for f in w.facts.values() if f["type"] == "arrest" and f["roles"]["suspect"] == a)
        self.assertTrue(arrest["data"]["spot"])
        self.assertGreaterEqual(arrest["data"]["paid"], sanction.FIGHT_FEE)
        self.assertEqual(sum(n["money"] for n in w.npcs.values()) + w.player["money"], total, "賠的錢不憑空多出或消失")
        self.assertTrue(sanction.handled(w, fid))
        self.assertEqual(len(w.npcs[a]["sanctions"]), 1)

    def test_nobody_detains_when_no_guard_is_there(self):
        w, a, *_ = self.fight_in_front_of(False)
        self.assertEqual(w.npcs[a]["status"], "normal")
        self.assertFalse(w.npcs[a].get("sanctions"))

    def test_officers_are_not_detained_by_their_colleagues(self):
        w, plain = town()
        for x in ("zhao", "xiaoli", plain[0]):
            w.npcs[x]["location"] = "street"
        B.resolve_fight(w, "xiaoli", plain[0], "street")
        always(w)
        sanction.sweep(w)
        self.assertEqual(w.npcs["xiaoli"]["status"], "normal")

    def test_old_saves_do_not_reopen_old_cases(self):
        w, _ = town()
        w.flags.pop("_sanction_seq")
        sanction.sweep(w)
        self.assertEqual(w.flags["_sanction_seq"], w.fact_seq)


class AfterTests(unittest.TestCase):
    def test_burned_once_means_less_likely_but_never_zero(self):
        w, plain = town()
        n = w.npcs[plain[0]]
        self.assertEqual(sanction.deterred(n, ("fight",)), 1.0)
        sanction.record(w, n["id"], "fight", None)
        once = sanction.deterred(n, ("fight",))
        sanction.record(w, n["id"], "fight", None)
        twice = sanction.deterred(n, ("fight",))
        self.assertLess(twice, once)
        self.assertLess(once, 1.0)
        for _ in range(10):
            sanction.record(w, n["id"], "fight", None)
        self.assertGreater(sanction.deterred(n, ("fight",)), 0)
        self.assertEqual(sanction.deterred(n, ("theft",)), 1.0, "打架吃的虧不壓偷東西")

    def test_people_who_know_the_record_lend_less(self):
        w, plain = town()
        lender, who = plain[0], plain[1]
        before = B.lend_chance(w, lender, who)
        aid = w.add_fact("arrest", {"guard": "zhao", "suspect": who}, place="street", data={"charge": "偷竊"},
                         known_by=[lender])
        sanction.note_record(w, who, aid)
        self.assertLess(B.lend_chance(w, lender, who), before)


class OfficerTests(unittest.TestCase):
    def test_word_reaching_the_top_suspends_then_dismisses(self):
        w, plain = town()
        w.flags["_audit_seq"] = w.fact_seq
        for _ in range(2):
            fid = w.add_fact("bribe", {"briber": plain[0], "guard": "xiaoli", "prisoner": plain[1]}, place="yamen",
                             known_by=plain[:5])
            always(w)
            sanction.audit(w)
        self.assertTrue(w.npcs["xiaoli"]["dismissed"])
        self.assertNotIn("xiaoli", night.on_patrol(w))
        self.assertFalse(sanction.on_duty(w, "xiaoli"))
        self.assertTrue(any(f["type"] == "officer_disciplined" for f in w.facts.values()))
        self.assertTrue(fid)

    def test_suspended_captain_does_not_investigate(self):
        w, _ = town()
        w.npcs["zhao"]["suspended_until"] = w.day + 3
        called = []
        real = sim.reactions.suspicion
        sim.reactions.suspicion = lambda *a: called.append(1) or real(*a)
        try:
            w.cases["C1"] = {"id": "C1", "type": "theft", "crime": "f1", "victim": None, "place": "street",
                             "opened_day": w.day, "status": "open", "true_culprit": None, "arrested": None}
            sim.investigate(w)
        finally:
            sim.reactions.suspicion = real
        self.assertFalse(called)


if __name__ == "__main__":
    unittest.main()
