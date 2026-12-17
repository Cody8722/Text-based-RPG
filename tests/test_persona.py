"""身分限制（rpg/limits.py）與 playcheck 的 R2 檢查。

試玩回饋（2026-12-14 監督頻道六局）：臥床的林嬸開口說「先欠著也不打緊，改天來家裡吃頓飯」、
八九歲的小虎打傷大人、請人吃飯；當事人講舊恩怨時用第三人稱叫自己的名字。
這些在規則層擋：交情再深，身分做不來的事就不會有這個選項；很少做的事份量很小，但不是零。
"""

import unittest

from support import new_world

from rpg import behaviors, bonds, limits, playcheck, rapport, speech
from rpg.content import text as T


def befriend(w, nid, lv_op=80):
    if nid not in w.player["met"]:
        w.player["met"].append(nid)
    rapport.acquaint(w.player)[nid] = {"talks": 40, "days": 30, "last_day": w.day, "shared": list(range(6))}
    w.npcs[nid]["opinions"]["player"] = lv_op


class LimitsTests(unittest.TestCase):
    def setUp(self):
        self.w = new_world(5, "drifter")

    def test_who_is_who(self):
        w = self.w
        self.assertTrue(limits.is_child(w, "xiaohu"))
        self.assertFalse(limits.is_child(w, "aniu"))
        self.assertTrue(limits.is_bedridden(w, "linshen"))
        self.assertFalse(limits.is_child(w, "player"))

    def test_deep_friendship_still_cannot_do_what_the_body_cannot(self):
        w = self.w
        for nid in ("xiaohu", "linshen", "aniu"):
            befriend(w, nid)
        self.assertGreaterEqual(bonds.effective(w, "aniu"), 3)
        self.assertTrue(bonds.can(w, "aniu", "invite"))
        for nid in ("xiaohu", "linshen"):
            self.assertGreaterEqual(bonds.effective(w, nid), 3)
            for ability in ("invite", "credit", "vouch"):
                self.assertFalse(bonds.can(w, nid, ability), (nid, ability))
            self.assertEqual(bonds.credit_limit(w, nid), 0)
            self.assertTrue(bonds.can(w, nid, "seek_help"), "can still come to you for help")

    def test_unlock_lines_only_promise_what_they_can_do(self):
        w = self.w
        for nid in ("xiaohu", "linshen"):
            for lv in (3, 4, 5):
                for line in bonds.unlock_lines(w, nid, lv):
                    for word in playcheck.PERSONA_WORDS:
                        self.assertNotIn(word, line)
        self.assertEqual(bonds.unlock_lines(w, "aniu", 3), bonds.UNLOCK_LINES[3])

    def test_a_child_rarely_fights_gambles_or_drinks_but_never_zero(self):
        w = self.w
        for b in ("fight", "gamble", "drink"):
            s = limits.behavior_scale(w, "xiaohu", b)
            self.assertGreater(s, 0)
            self.assertLess(s, 0.5)
        self.assertEqual(limits.behavior_scale(w, "aniu", "fight"), 1.0)

    def child_wins(self, hurt_roll: bool):
        w = new_world(5, "drifter")
        adult = "tie"
        for x in ("xiaohu", adult):
            w.npcs[x]["location"] = "street"
        before = w.npcs[adult]["health"]
        w.npcs["xiaohu"]["health"] = 100
        orig = behaviors.strength
        behaviors.strength = lambda w_, ref: 99 if ref == "xiaohu" else 1      # 這一架小虎佔了上風
        w.roll = lambda *a, **k: hurt_roll                                       # 打不打得傷人那一骰
        try:
            fid, winner = behaviors.resolve_fight(w, "xiaohu", adult, "street")
        finally:
            behaviors.strength = orig
            del w.roll
        self.assertEqual(winner, "xiaohu")
        return w, adult, before, w.facts[fid]

    def test_a_child_usually_only_wriggles_free(self):
        w, adult, before, f = self.child_wins(False)
        self.assertEqual(w.npcs[adult]["health"], before)
        self.assertNotEqual(w.npcs[adult]["condition"], "injured")
        self.assertTrue(f["data"].get("escaped"))
        self.assertNotIn("打傷", T.fact_text(w, f))
        self.assertNotIn("打傷", speech.spoken(w, f))

    def test_a_child_can_rarely_hurt_a_grown_up(self):
        """Cody 選 B（2026-12-14）：不寫死，擲骰；機率很低但不是零。"""
        w, adult, before, f = self.child_wins(True)
        self.assertLess(w.npcs[adult]["health"], before)
        self.assertFalse(f["data"].get("escaped"))
        self.assertTrue(f["data"].get("long_shot"))
        self.assertGreaterEqual(limits.CHILD_HURT_PCT, 3)
        self.assertLess(limits.CHILD_HURT_PCT, 30)

    def test_grown_ups_still_hurt_each_other(self):
        w = self.w
        state = w.rng.getstate()
        self.assertTrue(limits.overpowers(w, "tie", "aniu"))
        self.assertTrue(limits.overpowers(w, "tie", "xiaohu"))
        self.assertEqual(state, w.rng.getstate(), "only a child beating an adult rolls the extra die")
        self.assertTrue(limits.long_shot_fight(w, "xiaohu", "tie"))
        self.assertTrue(limits.long_shot_fight(w, "xiaohu", "player"))
        hits = sum(limits.overpowers(w, "xiaohu", "tie") for _ in range(2000))
        self.assertTrue(0 < hits < 400, hits)

    def test_a_child_may_rarely_lend_money(self):
        w = self.w
        n = w.npcs["aniu"]
        w.npcs["xiaohu"]["money"] = 500
        w.npcs["xiaohu"]["traits"]["kind"] = 9
        for o in list(w.npcs):
            if o != "xiaohu":
                w.npcs[o]["status"] = "away"
        n["status"] = "normal"
        w.npcs["xiaohu"]["opinions"]["aniu"] = 90
        n["opinions"]["xiaohu"] = 90
        from rpg import mind
        orig = mind.perceived_wealth
        mind.perceived_wealth = lambda w_, a, b: 500      # 大家知道這孩子撿到過一大筆錢
        try:
            self.assertEqual(behaviors.find_lender(w, n, 20), "xiaohu", "a child is no longer ruled out")
        finally:
            mind.perceived_wealth = orig

    def test_child_is_weaker(self):
        w = self.w
        w.npcs["aniu"]["traits"].update(w.npcs["xiaohu"]["traits"])
        w.npcs["aniu"]["health"] = w.npcs["xiaohu"]["health"]
        self.assertLess(behaviors.strength(w, "xiaohu"), behaviors.strength(w, "aniu") - 4)


class SelfReferenceTests(unittest.TestCase):
    def test_old_grudge_told_by_one_of_the_two(self):
        w = new_world(5, "drifter")
        fid = w.add_fact("grudge", {"a": "laohe", "b": "wu"},
                         data={"reason": "吳伯曾經在鎮口扣下老何的一船貨，老何賠掉了半年的收入"}, log=False)
        f = w.facts[fid]
        for speaker, other in (("laohe", "wu"), ("wu", "laohe")):
            said = T.fact_text(w, f, speaker=speaker)
            self.assertNotIn(w.name(speaker), said, said)
            self.assertIn(w.name(other), said)
            self.assertIn("我", said)
        self.assertIn("老何", T.fact_text(w, f, speaker="chenbo"))

    def test_own_stall_and_own_notice(self):
        w = new_world(5, "drifter")
        fid = w.add_fact("fire", {"owner": "su"}, place="market", data={"property": "蘇娘子的繡攤"}, log=False)
        said = speech.spoken(w, w.facts[fid], speaker="su", owner="t")
        self.assertNotIn("蘇娘子", said)
        self.assertIn("蘇娘子", speech.spoken(w, w.facts[fid], speaker="wang", owner="t"))
        self.assertEqual(T._self_ref(w, "我在老王酒館丟了錢", "wang"), "我在老王酒館丟了錢", "place names stay")
        nid = w.add_fact("news", {}, data={"text": "馮員外貼出告示，下個月起鋪租加十文"}, log=False)
        self.assertNotIn("馮員外", T.fact_text(w, w.facts[nid], speaker="feng"))


class PayDebtLabelTests(unittest.TestCase):
    def test_pay_for_a_stranger_does_not_name_them(self):
        """playcheck 抓到：替沒見過的人還債的選項，直接叫出了對方的名字（A4）。"""
        from rpg import player as player_mod
        w = new_world(5, "heir")
        victim = next(i for i in w.npcs if i not in w.player["met"] and i != "liu6")
        w.player["money"] = 500
        lid = w.add_loan("qian", victim, 50, 0, 0)
        w.pending = {"kind": "beating", "attacker": "liu6", "victim": victim, "place": w.player["location"],
                     "loan": lid}
        labels = [a["label"] for a in player_mod.pending_actions(w) if a["id"] == "pend:pay"]
        self.assertTrue(labels)
        self.assertNotIn(w.npcs[victim]["call"], labels[0])
        self.assertIn(w.npcs[victim]["role"], labels[0])


class PlaycheckR2Tests(unittest.TestCase):
    def run_check(self, w, beats=(), actions=(), mark=None):
        run = playcheck.Run(1, "drifter", "random", 1)
        names = playcheck.npc_names(w)
        playcheck._check_persona(run, w, list(beats), list(actions), names,
                                 len(w.facts) if mark is None else mark, "x")
        return run.viol.get("R2", {})

    @staticmethod
    def said(w, kind, tpl, nid):
        """照遊戲的做法出一個片段：名字由叫人名的函式產生（記下是誰），sim.beat 收成標籤。"""
        from rpg import sim

        n = w.name(nid)
        sim.beat(w, kind, tpl.format(n=n))
        return w.feed[-1]

    def test_catches_third_person_self(self):
        w = new_world(5, "drifter")
        bad = self.run_check(w, [self.said(w, "speech", "{n}嘆了口氣：「{n}的病一天比一天重。」", "linshen")])
        self.assertIn("NPC 用第三人稱講自己", bad)
        ok = self.run_check(w, [self.said(w, "speech", "{n}嘆了口氣：「我在老王酒館丟了17文。」", "wang")])
        self.assertFalse(ok)

    def test_catches_what_a_child_cannot_do(self):
        w = new_world(5, "drifter")
        mark = len(w.facts)
        w.add_fact("loan", {"lender": "xiaohu", "borrower": "aniu"}, data={"amount": 15, "due": w.day + 3}, log=False)
        self.assertIn("孩子或臥床的人做了身分做不來的事", self.run_check(w, mark=mark))
        bad = self.run_check(w, [self.said(w, "rapport", "{n}拍拍你的肩：「往後手頭緊，跟我說一聲，先欠著也不打緊。」", "linshen")])
        self.assertIn("孩子或臥床的人說出做不到的事", bad)
        mark = len(w.facts)
        w.add_fact("fight", {"attacker": "xiaohu", "victim": "tie"}, data={"winner": "xiaohu"}, log=False)
        self.assertIn("孩子打傷大人", self.run_check(w, mark=mark))


if __name__ == "__main__":
    unittest.main()
