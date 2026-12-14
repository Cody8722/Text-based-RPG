"""立場與經歷（rpg/stance.py）：

- 傳聞走樣有方向：欠當事人錢、跟當事人有仇的說重；受過當事人恩惠、跟當事人交好的說輕；想巴結有權勢的替他開脫。
  同一件事經不同的人傳到玩家耳裡，見聞錄並排保留各個版本與來源，玩家可以從差異反推講的人站在哪邊。
- 經歷改寫傾向：同樣性格的兩個人，一個被偷過、一個落難時被幫過，碰上同一個借錢的人，做的決定不同，
  而且留下的事實（以及聽到的人轉述的話）說得出原因。
"""

import contextlib
import unittest

from support import check_invariants, idle_days, new_world

from rpg import behaviors, speech, stance, view
from rpg.content import text as T


@contextlib.contextmanager
def dice(w, value):
    """把世界的骰子固定在某個值（0＝所有判定都成功），測完放回去。"""
    orig = w.rng.random
    w.rng.random = lambda: value
    try:
        yield
    finally:
        w.rng.random = orig


def calm(w, *ids):
    """清掉這些人對別人的負面看法與記恨，免得「換掉主角」的走樣先發生。"""
    for i in ids:
        n = w.npcs[i]
        n["opinions"] = {k: max(0, v) for k, v in n["opinions"].items()}
        n["blame"] = {}


class RumorSlantTests(unittest.TestCase):
    THIEF, VICTIM, DEBTOR, FRIEND = "zhou", "wang", "chenbo", "sun"

    def setUp(self):
        w = self.w = new_world(5, "drifter")
        calm(w, self.DEBTOR, self.FRIEND)
        w.player["location"] = "tavern"
        # 傳話的人 A 欠小偷錢；B 落難時小偷幫過他
        lf = w.add_fact("loan", {"lender": self.THIEF, "borrower": self.DEBTOR}, place="tavern",
                        data={"amount": 30, "due": w.day + 5}, secrecy="private", importance=3,
                        known_by=[self.THIEF, self.DEBTOR])
        w.add_loan(self.THIEF, self.DEBTOR, 30, 5, 0, fact_id=lf)
        w.add_fact("help_money", {"giver": self.THIEF, "receiver": self.FRIEND}, place="tavern",
                   data={"amount": 20}, secrecy="private", importance=3, known_by=[self.THIEF, self.FRIEND])
        w.npcs[self.DEBTOR]["opinions"][self.THIEF] = 0
        w.npcs[self.FRIEND]["opinions"][self.THIEF] = 20
        self.theft = w.add_fact("theft", {"thief": self.THIEF, "victim": self.VICTIM}, place="market",
                                data={"amount": 40}, secrecy="public", importance=4,
                                witnesses=[self.DEBTOR, self.FRIEND])

    def test_stance_comes_from_the_tellers_own_ties(self):
        w = self.w
        self.assertEqual(stance.stance(w, self.DEBTOR, self.THIEF), (3, "debt"))
        self.assertEqual(stance.stance(w, self.FRIEND, self.THIEF), (-3, "favor"))
        self.assertIsNone(stance.stance(w, "aniu", self.THIEF), "no ties, no slant")

    def test_two_tellers_two_versions_and_the_direction_matches_their_interest(self):
        w = self.w
        with dice(w, 0.0):
            a = behaviors.tell(w, self.DEBTOR, "player", self.theft)
            b = behaviors.tell(w, self.FRIEND, "player", self.theft)
        fa, fb = w.facts[a], w.facts[b]
        for f in (fa, fb):
            self.assertFalse(f["truth"])
            self.assertEqual(f["rumor_of"], self.theft)
            self.assertEqual(f["roles"]["thief"], self.THIEF, "slant changes how bad it sounds, not who did it")
        self.assertEqual(fa["data"]["slant"], "harsh")
        self.assertGreater(fa["data"]["amount"], 40, "someone in debt to the thief makes it sound worse")
        self.assertEqual(fb["data"]["slant"], "soft")
        self.assertLess(fb["data"]["amount"], 40, "someone the thief once helped plays it down")
        # 見聞錄：兩個版本各自一條、來源分開、歸在同一組，讓玩家自己比對；不標真假
        w.player["met"] += [self.DEBTOR, self.FRIEND]     # 當面聽他們說的：認得這兩個人
        entries = [e for e in view.journal(w) if e["key"] in (a, b)]
        self.assertEqual(len(entries), 2)
        self.assertEqual({e["source"] for e in entries}, {f"聽{w.name(self.DEBTOR)}說", f"聽{w.name(self.FRIEND)}說"})
        self.assertIsNotNone(entries[0]["group"])
        self.assertEqual(entries[0]["group"], entries[1]["group"])
        texts = {e["key"]: e["text"] for e in entries}
        self.assertIn(str(fa["data"]["amount"]), texts[a])
        self.assertIn(str(fb["data"]["amount"]), texts[b])
        for e in entries:
            self.assertFalse({"truth", "rumor_of", "slant", "data"} & set(e))

    def test_listeners_act_on_the_version_they_heard(self):
        w = self.w
        calm(w, "aniu", "laohe")
        w.npcs["aniu"]["opinions"][self.THIEF] = 0
        w.npcs["laohe"]["opinions"][self.THIEF] = 0
        with dice(w, 0.0):
            behaviors.tell(w, self.DEBTOR, "aniu", self.theft)
            behaviors.tell(w, self.FRIEND, "laohe", self.theft)
        self.assertLess(w.opinion("aniu", self.THIEF), w.opinion("laohe", self.THIEF))

    def test_currying_favor_with_the_powerful(self):
        w = self.w
        timid = "zhang"     # 膽小
        calm(w, timid)
        w.npcs[timid]["opinions"]["zhao"] = 10
        beat = w.add_fact("fight", {"attacker": "zhao", "victim": "zhou"}, place="street", data={"reason": ""},
                          importance=3, witnesses=[timid])
        st = stance.stance(w, timid, "zhao")
        self.assertIsNotNone(st)
        self.assertEqual(stance.direction(*st), "shield")
        with dice(w, 0.0):
            rid = behaviors.tell(w, timid, "player", beat)
        self.assertEqual(w.facts[rid]["data"]["slant"], "shield")
        self.assertIn(T.SLANT_TAIL["shield"]["fight"], T.fact_text(w, w.facts[rid]))

    def test_honest_and_unattached_tellers_pass_it_on_straight(self):
        w = self.w
        calm(w, "aniu")
        w.npcs["aniu"]["opinions"][self.THIEF] = 0
        w.learn("aniu", self.theft, "witness")
        with dice(w, 0.0):
            self.assertEqual(behaviors.tell(w, "aniu", "player", self.theft), self.theft)

    def test_retelling_a_retelling_stays_bounded(self):
        w = self.w
        f = w.facts[self.theft]
        d = stance.slanted_data(w, f, "harsh")
        for _ in range(6):
            fake = dict(f, data=d, id="tmp")
            w.facts["tmp"] = dict(fake, rumor_of=self.theft)
            d = stance.slanted_data(w, w.facts["tmp"], "harsh")
        del w.facts["tmp"]
        self.assertLessEqual(d["amount"], 120)
        self.assertGreaterEqual(stance.slanted_data(w, f, "soft")["amount"], 10)

    def test_versions_are_separate_stories(self):
        w = self.w
        with dice(w, 0.0):
            a = behaviors.tell(w, self.DEBTOR, "player", self.theft)
        self.assertNotEqual(speech.story_key(w.facts[a]), speech.story_key(w.facts[self.theft]))
        self.assertEqual(speech.story_subject(speech.story_key(w.facts[a])), self.THIEF)
        check_invariants(self, w, "after slanted rumor")


class OutlookTests(unittest.TestCase):
    """同樣性格、不同經歷的兩個人，碰上同一個開口借錢的人。"""
    A, B, BORROWER = "sun", "chenbo", "aniu"

    def setUp(self):
        w = self.w = new_world(8, "drifter")
        same = {"kind": 5, "greed": 4, "temper": 3, "courage": 5, "honesty": 7, "gossip": 4, "pride": 5, "vice": 1}
        for nid in (self.A, self.B):
            n = w.npcs[nid]
            n["traits"] = dict(same)
            n["outlook"], n["outlook_log"] = {}, []
            n["opinions"][self.BORROWER] = 30
            n["status"] = "normal"
            n["location"] = "street"
            n["money"] = 300
        # A：被偷過
        th = w.add_fact("theft", {"thief": "zhou", "victim": self.A}, place="market", data={"amount": 30},
                        secrecy="secret", importance=4, known_by=["zhou"])
        w.add_fact("theft_report", {"victim": self.A}, place="market",
                   data={"amount": 30, "crime": th, "thief": "zhou"}, importance=3, causes=[th], known_by=[self.A])
        # B：落難時被拉過一把
        w.add_fact("help_money", {"giver": "linshen", "receiver": self.B}, place="street", data={"amount": 25},
                   secrecy="private", importance=3, known_by=["linshen", self.B])

    def test_experiences_are_recorded_and_bounded(self):
        a, b = self.w.npcs[self.A], self.w.npcs[self.B]
        self.assertEqual(stance.outlook(a), {"wary": 2, "open": -1})
        self.assertEqual(stance.outlook(b), {"open": 2, "wary": -1})
        self.assertEqual(a["outlook_log"][-1]["why"], "robbed")
        self.assertEqual(b["outlook_log"][-1]["why"], "helped")
        self.assertEqual(a["traits"], b["traits"], "personality numbers themselves stay the same")
        # 同一件事的其他版本不會再算一次
        rep = next(f for f in a["knows"] if self.w.facts[f]["type"] == "theft_report")
        crime = self.w.facts[rep]["data"]["crime"]
        self.w.learn(self.A, crime, "witness")
        self.assertEqual(stance.outlook(a)["wary"], 2)

    def _ask(self, lender):
        """借錢的人有了難處，找上 lender。骰子固定在 50：成不成只看這個人的借錢意願。"""
        w = self.w
        n = w.npcs[self.BORROWER]
        n["money"] = 0
        n["needs"] = [{"type": "food", "amount": 10}]
        n["borrowed_day"] = None
        n["location"] = "street"
        orig = behaviors.find_lender
        behaviors.find_lender = lambda w_, n_, amount: lender
        try:
            with dice(w, 0.5):
                before = set(w.facts)
                behaviors.r_borrow(w, n)
        finally:
            behaviors.find_lender = orig
        return [w.facts[f] for f in w.facts if f not in before]

    def test_same_personality_different_choice_with_a_visible_reason(self):
        w = self.w
        self.assertLess(behaviors.lend_chance(w, self.A, self.BORROWER), 50)
        self.assertGreater(behaviors.lend_chance(w, self.B, self.BORROWER), 50)
        new_a = self._ask(self.A)
        refusal = next(f for f in new_a if f["type"] == "loan_refused")
        self.assertEqual(refusal["data"]["because"], "robbed")
        self.assertIn("自從被人偷過", T.fact_text(w, refusal))
        self.assertTrue(refusal["causes"], "the refusal points back to the experience that caused it")
        self.assertFalse(any(f["type"] == "loan" and f["roles"]["lender"] == self.A for f in new_a))
        new_b = self._ask(self.B)
        loan = next(f for f in new_b if f["type"] == "loan")
        self.assertEqual(loan["roles"]["lender"], self.B)
        self.assertEqual(loan["data"]["because"], "helped")
        self.assertIn("落難", T.fact_text(w, loan))
        # 聽說的人轉述給玩家：原因跟著說出口
        w.learn("player", refusal["id"], self.BORROWER)
        self.assertIn("自從被人偷過", speech.spoken(w, refusal, speaker=self.BORROWER))

    def test_wrongly_accused_stop_trusting_the_law(self):
        w = self.w
        n = w.npcs[self.B]
        n["to_report"] = []
        fight = w.add_fact("fight", {"attacker": "shitou", "victim": self.B}, place="street", data={"reason": ""},
                           importance=3, known_by=[self.B])
        before = behaviors.w_report(w, n)
        th = w.add_fact("theft", {"thief": "zhou", "victim": "wang"}, place="market", data={"amount": 30},
                        secrecy="secret", importance=4, known_by=["zhou"])
        w.add_fact("arrest", {"guard": "zhao", "suspect": self.B}, place="street", data={"charge": "偷竊"},
                   importance=4, causes=[th], known_by=["zhao", self.B])
        self.assertEqual(stance.lean(n, "law"), -3)
        self.assertLess(behaviors.w_report(w, n), before, "after a wrongful arrest, less willing to go to the guard")
        self.assertIn(fight, n["to_report"])

    def test_chat_mentions_what_changed(self):
        from rpg import dialogue

        w = self.w
        w.npcs[self.A]["opinions"]["player"] = 20
        lines = {dialogue.outlook_line(w, self.A) for _ in range(30)} - {None}
        self.assertTrue(lines)
        self.assertTrue(lines <= set(dialogue.OUTLOOK_LINES["robbed"]))


class DivergenceAcrossWorlds(unittest.TestCase):
    """多個 seed 各跑 60 天：同一個人（同樣的性格）在不同的世界裡有不同的經歷，傾向因此分化；
    傳聞的走樣方向跟傳話者的利害一致。"""

    @classmethod
    def setUpClass(cls):
        cls.worlds = []
        for seed in range(1, 21):
            w = new_world(seed, "drifter")
            idle_days(w, 60)
            cls.worlds.append(w)

    def test_same_people_grow_apart(self):
        diverged = 0
        for nid in self.worlds[0].npcs:
            vecs = {tuple(stance.outlook(w.npcs[nid]).get(k, 0) for k in stance.LEANS)
                    for w in self.worlds if nid in w.npcs}
            diverged += len(vecs) >= 3
        self.assertGreaterEqual(diverged, 6, "the same character should end up different across worlds")
        shifted = sum(1 for w in self.worlds if w.stats.get("outlook_shift", 0) >= 5)
        self.assertGreaterEqual(shifted, 16)

    def test_outlook_changes_behaviour(self):
        refusals = sum(w.stats.get("loan_refused", 0) for w in self.worlds)
        explained = sum(1 for w in self.worlds for f in w.facts.values()
                        if f["type"] in ("loan", "help_money") and f["data"].get("because"))
        self.assertGreater(refusals + explained, 5)

    def test_slant_direction_follows_interest(self):
        dirs = {"harsh": [], "soft": [], "shield": []}
        for w in self.worlds:
            for f in w.facts.values():
                how = f["data"].get("slant")
                if not how:
                    continue
                self.assertFalse(f["truth"])
                why = f["data"].get("slant_why")
                self.assertIn(why, ("debt", "grudge") if how == "harsh" else ("favor", "fond", "power"))
                a, ra = f["data"].get("amount"), w.root_fact(f["id"])["data"].get("amount")
                dirs[how].append(a / ra if a is not None and ra else None)
        self.assertGreater(len(dirs["harsh"]), 20)
        self.assertGreater(len(dirs["soft"]) + len(dirs["shield"]), 10)

        def mean(xs):
            xs = [x for x in xs if x is not None]
            return sum(xs) / len(xs) if xs else None

        up, down = mean(dirs["harsh"]), mean(dirs["soft"] + dirs["shield"])
        if up is not None:
            self.assertGreater(up, 1.0, "told by people with a stake against the thief, the sums grow")
        self.assertIsNotNone(down)
        self.assertLess(down, 1.0, "told by people who owe the thief a favor (or fear him), the sums shrink")
        for w in self.worlds:
            check_invariants(self, w, f"seed {w.seed}")


if __name__ == "__main__":
    unittest.main()
