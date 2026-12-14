"""借出去的錢還回來了，玩家要看得到一句交代（可玩標準 A9）；沒被催過的債不說「被找上門」。

2026-12-14 試玩：借出 60 文，幾天後錢自己多了出來、「欠我」清單消失，畫面上什麼都沒說；
見聞錄還寫「這已經不是頭一回被找上門了」，可是從來沒人催過。
"""

import unittest

from support import new_world

from rpg import sim, speech, view


def lend(w, nid, amount=20):
    fid = w.add_fact("loan", {"lender": "player", "borrower": nid}, place=w.player["location"],
                     data={"amount": amount}, secrecy="private", importance=2, known_by=[nid, "player"], log=False)
    lid = w.add_loan("player", nid, amount, 0, 0, fact_id=fid)
    return w.loans[lid]


def borrower(w):
    return next(i for i in sorted(w.npcs) if w.npcs[i]["status"] == "normal")


class RepayNoticeTests(unittest.TestCase):
    def repaid_world(self, here: bool):
        for seed in range(60):
            w = new_world(seed, "drifter")
            nid = borrower(w)
            n = w.npcs[nid]
            n["traits"]["honesty"] = 10
            n["location"] = w.player["location"] if here else next(
                p for p in ("temple", "market", "dock", "street") if p != w.player["location"])
            w.player["met"].append(nid)
            ln = lend(w, nid)
            n["money"] = ln["due_amount"] + 50
            w.feed.clear()
            before = w.player["money"]
            sim.loans_daily(w)
            if ln["status"] == "repaid":
                return w, nid, ln, before
        self.fail("60 個種子都沒還錢")

    def test_repaid_while_away_gets_a_notice(self):
        w, nid, ln, before = self.repaid_world(here=False)
        self.assertEqual(w.player["money"], before + ln["due_amount"])
        texts = [b["text"] for b in w.feed]
        self.assertTrue(any(w.name(nid) in t and str(ln["due_amount"]) in t for t in texts), texts)
        self.assertTrue(any(t.startswith(w.name(nid) + "托人") or "交到你手上" in t for t in texts), texts)

    def test_repaid_face_to_face(self):
        w, nid, ln, _ = self.repaid_world(here=True)
        texts = [b["text"] for b in w.feed]
        self.assertTrue(any(t.startswith(w.name(nid)) and str(ln["due_amount"]) in t and "托人" not in t
                            for t in texts), texts)

    def test_repaid_loan_is_not_called_dunning(self):
        w, nid, ln, _ = self.repaid_world(here=False)
        facts = speech.story_facts(w, "player", "debt:" + nid)
        self.assertGreaterEqual(len(facts), 2)
        text = speech.story_text(w, facts, owner="_journal")
        self.assertFalse(any(x in text for x in speech.FAMILY_AGAIN["debt"]), text)
        j = " ".join(e["text"] for e in view.journal(w))
        self.assertFalse(any(x in j for x in speech.FAMILY_AGAIN["debt"]), j)

    def test_real_dunning_still_says_so(self):
        w = new_world(2, "drifter")
        nid = borrower(w)
        fs = [w.add_fact(t, {"collector": "liu6", "debtor": nid, "lender": "qian"}, importance=2, log=False)
              for t in ("debt_warning", "debt_threat")]
        facts = [w.facts[f] for f in fs]
        text = speech.story_text(w, facts, owner="_t")
        self.assertTrue(any(x in text for x in speech.FAMILY_AGAIN["debt"]), text)


if __name__ == "__main__":
    unittest.main()
