"""借錢與見聞錄的小毛病（第二輪試玩，2026-12-14）。

- 同一場對話借出去又馬上討回來：錢回到原數，交情卻變好了，原因還寫「你上門要債」。
- 同一天給同一個人兩回一樣多的錢：足跡出現兩條一模一樣的紀錄。
- 借錢的入口和條件不清楚：找誰借、要多熟、幾天還、要不要利錢。逾期通常會被催（擲骰）。
- 見聞錄記號送 "keep" 回 200 卻什麼都沒存；group 有的是 null。
"""

import unittest

from support import new_world

from rpg import bonds, dialogue, player as player_mod, rapport, sim, view
from rpg.game import Game
from rpg.narrator import Narrator


def adult(w):
    from rpg import limits

    return next(i for i in sorted(w.npcs) if w.npcs[i]["status"] == "normal" and i != "qian"
                and not limits.is_child(w, i) and not w.npcs[i].get("bedridden"))


def talk_to(w, nid):
    w.npcs[nid]["location"] = w.player["location"]
    if nid not in w.player["met"]:
        w.player["met"].append(nid)
    w.player["money"] = 200
    player_mod.perform(w, f"talk:{nid}")


def ids(w):
    return [a["id"] for a in player_mod.available_actions(w)]


class LendAndCollectTests(unittest.TestCase):
    def test_same_day_collect_gives_back_the_goodwill(self):
        hits = 0
        for seed in range(30):
            w = new_world(seed, "scholar")
            nid = adult(w)
            talk_to(w, nid)
            w.npcs[nid]["traits"]["honesty"] = 10
            op0 = w.opinion(nid, "player")
            player_mod.perform(w, "lend:30")
            w.npcs[nid]["money"] = max(w.npcs[nid]["money"], 100)
            lid = next(i for i in ids(w) if i.startswith("collect:"))
            if w.player.get("talking_to") != nid:
                continue
            player_mod.perform(w, lid)
            ln = w.loans[lid.split(":")[1]]
            if ln["status"] != "repaid":
                continue
            hits += 1
            self.assertLessEqual(w.opinion(nid, "player"), op0, f"seed {seed}: lending and taking it back is not a favour")
            a = rapport.acquaint(w.player)[nid]
            self.assertNotIn(w.day, a.get("shared", []), "taken-back loan is not a shared experience")
            lc = (rapport.impressions(w.player).get(nid) or {}).get("level_change")
            if lc and lc["dir"] == "up":
                self.assertNotEqual(lc["why"], bonds.WHY["collect"], "going to collect is never why we got closer")
        self.assertGreater(hits, 5)

    def test_early_collect_can_sting_but_not_always(self):
        stung = clean = 0
        for seed in range(80):
            w = new_world(seed, "scholar")
            nid = adult(w)
            ln = w.loans[w.add_loan("player", nid, 30, 7, 0)]
            ln["opened_day"] = w.day - 1
            before = w.opinion(nid, "player")
            if dialogue.early_sore(w, nid, ln):
                stung += 1
                self.assertLess(w.opinion(nid, "player"), before)
            else:
                clean += 1
        self.assertGreater(stung, 0)
        self.assertGreater(clean, 0)

    def test_level_up_never_blames_cooling_actions(self):
        w = new_world(1, "scholar")
        nid = adult(w)
        imp = rapport.impressions(w.player)
        imp[nid] = {"band": 0, "day": w.day, "change": None, "level": 0, "level_change": None}
        rapport.acquaint(w.player)[nid] = {"talks": 30, "days": 10, "last_day": w.day, "shared": []}
        w.npcs[nid]["opinions"]["player"] = 30
        rapport.observe(w, nid, why=bonds.WHY["collect"])
        lc = imp[nid]["level_change"]
        self.assertEqual(lc["dir"], "up")
        self.assertIsNone(lc["why"])


class DeedsTests(unittest.TestCase):
    def test_same_day_identical_deeds_merge(self):
        w = new_world(3, "scholar")
        nid = adult(w)
        talk_to(w, nid)
        w.npcs[nid]["traits"]["pride"] = 1
        player_mod.perform(w, "give:10")
        if w.player.get("talking_to") != nid:
            player_mod.perform(w, f"talk:{nid}")
        player_mod.perform(w, "give:10")
        texts = [(d["day"], d["text"]) for d in view.deeds(w)]
        self.assertEqual(len(texts), len(set(texts)), texts)
        self.assertTrue(any("兩回" in t for _, t in texts), texts)


class BorrowTermsTests(unittest.TestCase):
    def test_qian_states_terms_on_the_button(self):
        w = new_world(2, "scholar")
        talk_to(w, "qian")
        labels = [a["label"] for a in player_mod.available_actions(w) if a["id"].startswith("borrow:")]
        self.assertTrue(labels)
        for lb in labels:
            self.assertIn("天後還", lb)
            self.assertIn("拖一天加", lb)
        self.assertIn("跟錢三爺借五十文（四天後還65文，拖一天加2文）", labels)

    def test_stranger_explains_why_not_and_points_to_qian(self):
        # 肯不肯借是擲骰（交情淺也有小機率肯借）：找一局回絕的來看說法
        for seed in range(4, 40):
            w = new_world(seed, "scholar")
            nid = adult(w)
            talk_to(w, nid)
            self.assertIn("ask_loan", ids(w))
            w.feed.clear()
            player_mod.perform(w, "ask_loan")
            said = "".join(b["text"] for b in w.feed)
            if "三成利" in said:
                break
        self.assertIn("熟", said)
        self.assertIn("三成利", said)
        self.assertNotIn("ask_loan", ids(w) if w.player.get("talking_to") == nid else [], "one ask per person per day")

    def test_friend_may_lend_with_terms_and_dun_when_overdue(self):
        lent = 0
        for seed in range(40):
            w = new_world(seed, "scholar")
            nid = adult(w)
            n = w.npcs[nid]
            n["opinions"]["player"] = 80
            n["traits"]["kind"] = 9
            n["money"] = 200
            rapport.acquaint(w.player)[nid] = {"talks": 40, "days": 10, "last_day": w.day, "shared": [w.day - i for i in range(5)]}
            rapport.impressions(w.player)[nid] = {"band": 3, "day": w.day, "change": None, "level": 4, "level_change": None}
            if not bonds.can(w, nid, "credit"):
                continue
            talk_to(w, nid)
            w.feed.clear()
            money = w.player["money"]
            player_mod.perform(w, "ask_loan")
            if w.player["money"] == money:
                continue
            lent += 1
            said = "".join(b["text"] for b in w.feed)
            self.assertIn("七天", said)
            self.assertIn("利錢", said)
            ln = w.open_loans(borrower="player", lender=nid)[0]
            self.assertEqual(ln["due_amount"], ln["principal"], "friends charge no interest")
            # 逾期：每天各自擲骰要不要來催
            w.player["money"] = 0
            ln["due_day"] = w.day - 3
            w.feed.clear()
            for _ in range(6):
                sim.loans_daily(w)
            tags = {r["tag"] for r in w.flags.get("_roll_log", [])}
            self.assertIn("dun", tags)
        self.assertGreater(lent, 3)

    def test_repay_friend_loan_option(self):
        w = new_world(5, "scholar")
        nid = adult(w)
        w.add_loan(nid, "player", 30, 7, 0)
        talk_to(w, nid)
        rid = next(i for i in ids(w) if i.startswith("repay_own:"))
        player_mod.perform(w, rid)
        self.assertFalse(w.open_loans(borrower="player", lender=nid))


class JournalApiTests(unittest.TestCase):
    def setUp(self):
        import tempfile

        self.tmp = tempfile.TemporaryDirectory()
        self.g = Game(save_dir=self.tmp.name, narrator=Narrator(mode="off"), autosave=False)
        self.g.new("scholar", 7)
        w = self.g.world
        for _ in range(4):
            sim.advance_to_next_dawn(w)
            w.pending = None

    def tearDown(self):
        self.tmp.cleanup()

    def test_marks_round_trip_and_keep_is_rejected(self):
        j = view.journal(self.g.world)
        self.assertTrue(j)
        key = j[0]["key"]
        for m in ("believe", "doubt", None):
            out = self.g.mark_journal(key, None, m)["journal"]
            self.assertEqual(next(e for e in out if e["key"] == key)["mark"], m)
        with self.assertRaises(player_mod.ActionError) as cm:
            self.g.mark_journal(key, None, "keep")
        self.assertIn("believe", str(cm.exception))
        self.g.mark_journal(key, None, "doubt")
        out = self.g.mark_journal(key, True)["journal"]   # 不帶 mark：不改
        e = next(e for e in out if e["key"] == key)
        self.assertEqual((e["pin"], e["mark"]), (True, "doubt"))

    def test_every_entry_has_a_group(self):
        for e in view.journal(self.g.world):
            self.assertIsNotNone(e["group"])
            self.assertGreaterEqual(e["versions"], 1)

    def test_seed_rides_along_with_every_view(self):
        self.assertEqual(self.g.current()["game"]["seed"], 7)


if __name__ == "__main__":
    unittest.main()
