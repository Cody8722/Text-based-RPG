"""晚還之後再開口借錢被拒：對方說的理由要跟上回晚還有關，而不是「還沒熟」（只換說法，骰子不變）。"""

import unittest

from support import new_world

from rpg import dialogue, player as player_mod, sim
from test_loan_rolls import adult, said, talk_to


def late_loan(w, nid, late_days):
    fid = w.add_fact("loan", {"lender": nid, "borrower": "player"}, data={"amount": 10}, secrecy="private",
                     importance=2, known_by=[nid])
    ln = w.loans[w.add_loan(nid, "player", 10, 3, 0, fact_id=fid)]
    ln["due_day"] = w.day - late_days
    w.player["money"] = 50
    sim.repay(w, ln)
    return ln


class LateBeforeTests(unittest.TestCase):
    def test_refusal_names_the_late_repayment(self):
        refused = 0
        for seed in range(80):
            w = new_world(seed, "scholar")
            nid = adult(w)
            w.npcs[nid]["money"] = 200
            late_loan(w, nid, 3)
            self.assertEqual(dialogue.late_before(w, nid), ("late", 3))
            talk_to(w, nid)
            if w.player.get("talking_to") != nid:
                continue
            w.feed.clear()
            before = w.player["money"]
            player_mod.perform(w, "ask_loan")
            if w.player["money"] != before:
                continue
            text = said(w)
            if "手頭也緊" in text:
                continue
            refused += 1
            self.assertIn("上回", text)
            self.assertIn("三", text)
            self.assertNotIn("還沒熟", text)
        self.assertGreater(refused, 0)

    def test_on_time_repayment_is_not_called_late(self):
        w = new_world(1, "scholar")
        nid = adult(w)
        late_loan(w, nid, 0)
        self.assertIsNone(dialogue.late_before(w, nid))

    def test_reason_is_text_only(self):
        # 同一個種子：有沒有這條說法，擲出來的結果（借或不借）一樣
        for seed in range(30):
            got = []
            for patch in (False, True):
                w = new_world(seed, "scholar")
                nid = adult(w)
                w.npcs[nid]["money"] = 200
                late_loan(w, nid, 2)
                if patch:
                    orig = dialogue.late_before
                    dialogue.late_before = lambda *_: None
                try:
                    talk_to(w, nid)
                    player_mod.perform(w, "ask_loan")
                finally:
                    if patch:
                        dialogue.late_before = orig
                got.append((w.player["money"], w.state_hash() if hasattr(w, "state_hash") else None))
            self.assertEqual(got[0], got[1])


if __name__ == "__main__":
    unittest.main()
