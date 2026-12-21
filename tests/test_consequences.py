"""說出口的話有後果：指控（第 1 條）、打聽（第 4 條）、承諾（第 11 條）、誤判與真相回顧（第 14 條）。

每一組最後一個測試對應規格裡的驗收標準。
"""

from __future__ import annotations

import unittest

from support import check_invariants, check_provenance  # support 會把專案根目錄放進 sys.path
from rpg import accuse, behaviors, dialogue, promises, prying, sim, speech, verdicts, view
from rpg.content import text as T
from rpg.world import new_world

SEED = 11


def free_people(w, exclude=()):
    return [n for n, x in w.npcs.items() if x["status"] == "normal" and n not in ("zhao", "xiaoli", *exclude)
            and not x.get("bedridden")]


def stage_theft(w, victim=None, thief=None, amount=12):
    """一樁沒人看見的竊案：賊自己知道，失主報了官，玩家聽說了失竊。"""
    people = free_people(w)
    victim = victim or people[0]
    thief = thief or next(p for p in people if p != victim)
    tid = w.add_fact("theft", {"thief": thief, "victim": victim}, place="market", data={"amount": amount},
                     secrecy="secret", importance=4, known_by=[thief])
    rid = w.add_fact("theft_report", {"victim": victim}, place="market",
                     data={"amount": amount, "crime": tid, "thief": thief}, secrecy="public", importance=3,
                     causes=[tid], known_by=[victim])
    w.learn("zhao", rid, victim)
    w.learn("player", rid, "town")
    return victim, thief, tid, rid


def next_dawn(w):
    """過到下一天的清晨。夜裡找上玩家的事（例如有人打起來）不在這些測試的範圍，略過，免得停在半夜。"""
    day = w.day
    while w.day == day:
        w.pending = None
        sim.advance_to_next_dawn(w)


def broke(w, nid):
    """這個人手頭空空、也沒有進帳（測試欠債到期還不出來）。"""
    n = w.npcs[nid]
    n["money"], n["income"], n["wage"], n["wage_from"] = 0, 0, 0, None


def talk_to(w, nid):
    w.feed = []
    w.player["location"] = w.npcs[nid]["location"] or w.player["location"]
    dialogue.start_talk(w, nid)


def lines(w):
    return [b["text"] for b in w.feed]


def close_case(w, crime, suspect):
    case = next(c for c in w.cases.values() if c["crime"] == crime)
    case["status"] = "pending_arrest"
    w.npcs["zhao"]["status"] = "normal"
    sim.do_arrest(w, case["id"], suspect)
    return case


class AccusationTests(unittest.TestCase):
    def setUp(self):
        self.w = new_world(seed=SEED)
        self.victim, self.thief, self.tid, self.rid = stage_theft(self.w)
        self.innocent = [p for p in free_people(self.w, (self.victim, self.thief))][:4]
        talk_to(self.w, "zhao")

    def test_same_person_twice_is_refused(self):
        w, a = self.w, self.innocent[0]
        accuse.accuse(w, "zhao", self.rid, a)
        n_facts = w.fact_seq
        w.feed = []
        accuse.accuse(w, "zhao", self.rid, a)
        self.assertEqual(w.fact_seq, n_facts, "a repeated accusation must not create a new fact")
        self.assertTrue(any("已經說過" in x for x in lines(w)), lines(w))
        self.assertEqual(sum(1 for f in w.player["deeds"] if w.facts[f]["type"] == "accusation"), 1)
        # 選單：說過的人不再是可以按的指認，只剩一行「已經說過了」的提示
        ids = {x["id"]: x for x in dialogue.talk_actions(w, "zhao")}
        self.assertNotIn(f"accuse:{self.rid}:{a}", ids)
        dup = [x for x in ids.values() if x["id"].startswith(f"accused:{self.rid}:")]
        for x in dup:
            self.assertEqual(x.get("hint"), "info")

    def test_changing_your_story_costs_the_constables_trust(self):
        w = self.w
        trust = [w.opinion("zhao", "player")]
        for a in self.innocent[:3]:
            accuse.accuse(w, "zhao", self.rid, a)
            trust.append(w.opinion("zhao", "player"))
        self.assertEqual(trust[1], trust[0], "the first accusation alone costs nothing")
        self.assertLess(trust[2], trust[1])
        self.assertLess(trust[3], trust[2])
        self.assertTrue(any(w.name(self.innocent[0]) in x for x in lines(w)[-2:]), "the constable names what you said before")
        wild = [f for f in w.facts.values() if f["type"] == "wild_accusations"]
        self.assertEqual(len(wild), 1)
        self.assertIn(wild[0]["id"], w.flags["_town_news"], "accusing a third person becomes town talk")

    def test_the_accused_learns_and_the_innocent_hold_a_grudge(self):
        w = self.w
        a = self.innocent[0]
        before_i, before_g = w.opinion(a, "player"), w.opinion(self.thief, "player")
        accuse.accuse(w, "zhao", self.rid, a)
        accuse.accuse(w, "zhao", self.rid, self.thief)
        next_dawn(w)
        for who in (a, self.thief):
            self.assertTrue(any(w.facts[f]["type"] == "accusation" and w.facts[f]["roles"].get("accused") == who
                                for f in w.npcs[who]["knows"]), f"{who} was never questioned")
        drop_innocent = before_i - w.opinion(a, "player")
        drop_guilty = before_g - w.opinion(self.thief, "player")
        self.assertGreaterEqual(drop_innocent, 20)
        self.assertGreater(drop_guilty, 0)
        self.assertGreater(drop_innocent, drop_guilty, "being wronged hurts more than being found out")

    def test_case_solved_rewards_the_right_call_and_exposes_the_wrong_one(self):
        w = self.w
        wrong = self.innocent[0]
        accuse.accuse(w, "zhao", self.rid, wrong)
        accuse.accuse(w, "zhao", self.rid, self.thief)
        z0, v0 = w.opinion("zhao", "player"), w.opinion(self.victim, "player")
        close_case(w, self.tid, self.thief)
        types = [f["type"] for f in w.facts.values()]
        self.assertIn("case_solved", types)
        up = [f for f in w.facts.values() if f["type"] == "accusation_upheld"]
        bad = [f for f in w.facts.values() if f["type"] == "false_accusation"]
        self.assertEqual([f["roles"]["accused"] for f in up], [self.thief])
        self.assertEqual([f["roles"]["accused"] for f in bad], [wrong])
        self.assertGreater(w.opinion(self.victim, "player"), v0, "the victim thanks whoever named the thief")
        next_dawn(w)
        for f in up + bad:
            self.assertIn(f["id"], w.player["knows"], "the town talks about it, the player hears it too")
        friends = [n for n in w.npcs if n not in (wrong, self.victim, "zhao") and w.npcs[n]["status"] == "normal"
                   and w.opinion(n, wrong) >= 40]
        for n in friends:
            self.assertIn(bad[0]["id"], w.npcs[n]["knows"])

    def test_a_wrongful_arrest_reveals_nothing(self):
        w = self.w
        a = self.innocent[0]
        accuse.accuse(w, "zhao", self.rid, a)
        before = w.opinion(a, "player")
        old = set(w.facts)            # 開局前幾天鎮上自己可能已經結過別的案子：只看這一案之後新出的事
        close_case(w, self.tid, a)
        self.assertFalse(any(f["type"] in ("case_solved", "false_accusation", "accusation_upheld")
                             for fid, f in w.facts.items() if fid not in old))
        self.assertLessEqual(w.opinion(a, "player"), before - 40, "the jailed innocent knows who pointed at them")
        next_dawn(w)
        self.assertFalse(w.player.get("mind", {}).get("verdicts"), "nothing settles the question for the player")

    def test_acceptance_two_wrong_accusations(self):
        """驗收：指錯 2 次後，至少一名 NPC 態度明顯變差且有台詞或傳聞提及玩家亂指控；重複指控被系統拒絕。"""
        w = self.w
        a, b = self.innocent[:2]
        bands = {x: T.attitude_band(w.opinion(x, "player")) for x in (a, b)}
        accuse.accuse(w, "zhao", self.rid, a)
        accuse.accuse(w, "zhao", self.rid, b)
        n_facts = w.fact_seq
        accuse.accuse(w, "zhao", self.rid, a)
        self.assertEqual(w.fact_seq, n_facts, "repeated accusation refused")
        next_dawn(w)
        worse = [x for x in (a, b) if T.attitude_band(w.opinion(x, "player")) < bands[x]]
        self.assertTrue(worse, "at least one of the wrongly accused turned visibly colder")
        said = []
        for x in (a, b):
            talk_to(w, x)
            said += lines(w)
        mentions = [s for s in said if "捕頭" in s or "冤枉" in s or "血口噴人" in s]
        heard = [f for f in w.player["knows"] if w.facts[f]["type"] in ("denial", "wild_accusations")]
        self.assertTrue(mentions or heard, said)


class PryingTests(unittest.TestCase):
    def setUp(self):
        self.w = new_world(seed=5)

    def ask_round(self, askers, refs):
        w = self.w
        w.feed = []
        for a in askers:
            talk_to(w, a)
            for r in refs:
                if r != a and w.player.get("talking_to") == a:
                    dialogue.do_talk(w, f"ask_about:{r}")
        return [b["text"] for b in w.feed]

    def test_a_little_asking_is_free(self):
        w = self.w
        people = free_people(w)
        said = self.ask_round(people[:2], [people[5]])
        self.assertFalse([f for f in w.facts.values() if f["type"] == "prying"])
        for pool in (prying.QUESTION, prying.STONEWALL):
            for tpl in pool:
                self.assertFalse(any(tpl.format(n=w.name(a)) in s for s in said for a in people[:2]))

    def test_heat_is_per_day(self):
        w = self.w
        people = free_people(w)
        self.ask_round(people[:1], people[1:3])
        self.assertEqual(prying.heat(w)["by"][people[0]], 2)
        next_dawn(w)
        self.assertEqual(prying.heat(w)["total"], 0)

    def test_acceptance_asking_everyone_about_everyone(self):
        """驗收：一天打聽超過門檻後，至少一名 NPC 明確表現警戒；隔日傳聞或對話中出現玩家打聽行為的提及。"""
        w = self.w
        people = free_people(w)
        askers, refs = people[:5], ["zhao", "qian", "su", "bai"]
        said = self.ask_round(askers, refs)
        wary = [s for s in said if any(tpl.format(n=w.name(a)) == s for a in askers
                                       for tpl in prying.QUESTION + prying.STONEWALL)]
        self.assertTrue(wary, "nobody asked why you were asking")
        pry = [f for f in w.facts.values() if f["type"] == "prying"]
        self.assertTrue(pry)
        self.assertLessEqual(len(pry), prying.SPREAD_PER_DAY)
        next_dawn(w)
        news = [b["text"] for b in w.feed if b["kind"] == "news"]
        subject = pry[0]["roles"]["about"]
        self.assertIn(pry[0]["id"], w.npcs[subject]["knows"], "the person you asked about hears of it")
        self.assertTrue(prying.wary(w, subject))
        talk_to(w, subject)
        mentioned = [s for s in news + lines(w) if "打聽" in s or "問" in s and w.name(subject) in s]
        self.assertTrue(mentioned, news + lines(w))


class PromiseTests(unittest.TestCase):
    def setUp(self):
        self.w = new_world(seed=5)
        self.nid = next(n for n in free_people(self.w) if self.w.family_of(n))
        self.w.npcs[self.nid]["grief_until"] = self.w.day + 10     # 有難處的人，才說得上「答應幫忙」

    def promise(self, kind):
        talk_to(self.w, self.nid)
        offered = [a["id"] for a in dialogue.talk_actions(self.w, self.nid)]
        self.assertIn(f"promise:{kind}", offered)
        dialogue.do_talk(self.w, f"promise:{kind}")
        return next(p for p in self.w.player["promises"].values() if p["kind"] == kind and p["status"] == "open")

    def test_no_promises_to_people_without_trouble(self):
        w = self.w
        calm = next(n for n in free_people(w) if not promises.troubled(w, n))
        self.assertEqual(promises.offers(w, calm), [])

    def test_promise_is_recorded_with_what_whom_when_and_who_was_there(self):
        w = self.w
        pr = self.promise("visit")
        f = w.facts[pr["fact"]]
        self.assertEqual(f["roles"], {"promiser": "player", "promisee": self.nid})
        self.assertEqual(f["data"]["due"], w.day + 1)
        self.assertIn(pr["fact"], w.npcs[self.nid]["knows"])
        shown = view.player_panel(w)["promises"]
        self.assertEqual(shown[0]["to"], w.name(self.nid))
        self.assertEqual(shown[0]["due_day"], w.display_day(w.day + 1))
        self.assertIn("present", shown[0])
        self.assertNotIn(f"promise:visit", [a["id"] for a in dialogue.talk_actions(w, self.nid)], "one open promise at a time")

    def test_keeping_a_visit(self):
        w = self.w
        pr = self.promise("visit")
        before = w.opinion(self.nid, "player")
        next_dawn(w)
        talk_to(w, self.nid)
        self.assertEqual(pr["status"], "kept")
        self.assertGreaterEqual(w.opinion(self.nid, "player"), before + promises.KEPT_GAIN)
        self.assertTrue(any(any(tpl.format(n=w.name(self.nid)) == s for tpl in promises.KEPT_VISIT) for s in lines(w)))
        self.assertIn(pr["result"], w.player["deeds"])

    def test_keeping_help_by_giving(self):
        w = self.w
        pr = self.promise("help")
        w.player["money"] = 100
        w.npcs[self.nid]["traits"]["pride"] = 1
        dialogue.do_talk(w, "give:10")
        self.assertEqual(pr["status"], "kept")

    def test_acceptance_breaking_a_promise(self):
        """驗收：違約一次後，對象態度下降且有台詞提及該承諾；履行承諾有明確正回饋（見 test_keeping_a_visit）。"""
        w = self.w
        pr = self.promise("visit")
        before = w.opinion(self.nid, "player")
        band = T.attitude_band(before)
        next_dawn(w)
        next_dawn(w)
        self.assertEqual(pr["status"], "broken")
        self.assertLessEqual(w.opinion(self.nid, "player"), before - promises.BROKEN_COST)
        self.assertLessEqual(T.attitude_band(w.opinion(self.nid, "player")), band)
        talk_to(w, self.nid)
        self.assertTrue(any(pr["what"] in s for s in lines(w)), lines(w))
        self.assertIn(pr["result"], w.player["deeds"])
        for x in pr["witnesses"]:
            if w.active(x):
                self.assertIn(pr["result"], w.npcs[x]["knows"], "those who heard the promise hear it was broken")

    def test_people_who_owe_the_player_break_promises_too(self):
        w = self.w
        w.player["money"] = 100
        talk_to(w, self.nid)
        dialogue.do_talk(w, "lend:30")
        # 白天也可能有人接濟、撿到錢；每天算債之前都把這個人的錢清空，才是真的還不出來
        from unittest import mock
        loans = sim.loans_daily
        with mock.patch.object(sim, "loans_daily", lambda w_: (broke(w_, self.nid), loans(w_))):
            for _ in range(9):
                broke(w, self.nid)
                next_dawn(w)
        broken = [f for f in w.player["knows"] if w.facts[f]["type"] == "promise_broken"
                  and w.facts[f]["roles"]["promiser"] == self.nid]
        self.assertEqual(len(broken), 1)

    def test_npc_debts_past_due_become_town_talk(self):
        w = self.w
        a, b = free_people(w)[:2]
        lid = w.add_loan(a, b, 10, 2, 0, fact_id=w.add_fact("loan", {"lender": a, "borrower": b}, known_by=[a, b]))
        from unittest import mock
        loans = sim.loans_daily
        with mock.patch.object(sim, "loans_daily", lambda w_: (broke(w_, b), loans(w_))):   # 見上一個測試
            for _ in range(4):
                broke(w, b)
                next_dawn(w)
        fid = w.loans[lid].get("broken_fact")
        self.assertTrue(fid)
        self.assertIn(fid, w.npcs[a]["knows"])
        listener = next(n for n in free_people(w) if n not in (a, b) and fid not in w.npcs[n]["knows"])
        self.assertNotIn(fid, [x for x, _ in behaviors.shareable(w, b, listener)],
                         "nobody gossips about their own broken promise")


class VerdictTests(unittest.TestCase):
    def setUp(self):
        self.w = new_world(seed=SEED)
        self.victim, self.thief, self.tid, self.rid = stage_theft(self.w)
        people = free_people(self.w, (self.victim, self.thief))
        self.teller, self.scapegoat = people[0], people[1]

    def hear_rumor(self, actor):
        w = self.w
        if actor == self.thief:
            fid = self.tid
            w.npcs[self.teller]["knows"].setdefault(fid, {"day": w.day, "src": "witness"})
        else:
            fid = w.add_fact("theft", {"thief": actor, "victim": self.victim}, place="market", data={"amount": 12},
                             secrecy="secret", importance=4, truth=False, rumor_of=self.tid, log=False)
            w.npcs[self.teller]["knows"][fid] = {"day": w.day, "src": "self"}
        w.learn("player", fid, self.teller)
        return fid

    def entry_for(self, fid):
        w = self.w
        key = speech.story_key(w.facts[fid])
        first = speech.story_facts(w, "player", key)[0]["id"]
        return next(e for e in view.journal(w) if e["key"] == first)

    def test_no_verdict_until_the_player_hears_the_outcome(self):
        w = self.w
        fid = self.hear_rumor(self.scapegoat)
        close_case(w, self.tid, self.thief)
        self.assertNotIn("verdict", self.entry_for(fid), "the case closed, but the player has not heard yet")
        next_dawn(w)
        self.assertEqual(self.entry_for(fid)["verdict"], "overturned")

    def test_confirmed_when_the_teller_was_right(self):
        w = self.w
        fid = self.hear_rumor(self.thief)
        close_case(w, self.tid, self.thief)
        next_dawn(w)
        self.assertEqual(self.entry_for(fid)["verdict"], "confirmed")
        self.assertEqual(verdicts.source_record(w, self.teller), f"{w.name(self.teller)}說過的事，後來證實1件、推翻0件")

    def test_a_witnessed_theft_settles_later_rumors(self):
        w = self.w
        w.player["knows"][self.tid] = {"day": w.day, "src": "witness"}
        verdicts.on_player_learn(w, self.tid)
        fid = self.hear_rumor(self.scapegoat)
        self.assertEqual(verdicts.verdict_of(w, fid)["status"], "overturned")
        self.assertTrue(any(b["kind"] == "recall" for b in w.feed))

    def test_marks_shape_only_the_recollection_not_the_verdict(self):
        results = []
        for mark in (None, "believe", "doubt"):
            self.setUp()
            w = self.w
            fid = self.hear_rumor(self.scapegoat)
            if mark:
                view.mark_journal(w, self.entry_for(fid)["key"], mark=mark)
            close_case(w, self.tid, self.thief)
            next_dawn(w)
            v = {k: dict(x) for k, x in w.player["mind"]["verdicts"].items()}
            recall = [b["text"] for b in w.feed if b["kind"] == "recall"]
            results.append((v, recall))
        self.assertEqual(results[0][0], results[1][0])
        self.assertEqual(results[0][0], results[2][0])
        self.assertTrue(any("你當時信了" in s for s in results[1][1]), results[1][1])
        self.assertTrue(any("你當時就不信" in s for s in results[2][1]), results[2][1])

    def test_acceptance_misjudgement_overturned(self):
        """驗收：一次誤判被推翻時，見聞錄對應條目狀態更新，且有敘事回顧。"""
        w = self.w
        fid = self.hear_rumor(self.scapegoat)
        talk_to(w, "zhao")
        accuse.accuse(w, "zhao", self.rid, self.scapegoat)
        close_case(w, self.tid, self.thief)
        w.feed = []
        next_dawn(w)
        e = self.entry_for(fid)
        self.assertEqual(e["verdict"], "overturned")
        self.assertIn(w.name(self.thief), e["verdict_note"])
        recall = " ".join(b["text"] for b in w.feed if b["kind"] == "recall")
        self.assertIn(f"冤枉了{w.name(self.scapegoat)}", recall)
        own = next(f for f in w.player["deeds"] if w.facts[f]["type"] == "accusation")
        self.assertEqual(verdicts.verdict_of(w, own)["status"], "overturned")


class SafetyTests(unittest.TestCase):
    def test_view_has_no_truth_and_invariants_hold(self):
        from test_view_hiding import FORBIDDEN_KEYS, walk

        w = new_world(seed=SEED)
        victim, thief, tid, rid = stage_theft(w)
        talk_to(w, "zhao")
        for a in free_people(w, (victim, thief))[:3]:
            accuse.accuse(w, "zhao", rid, a)
        close_case(w, tid, thief)
        next_dawn(w)
        out = view.build(w, w.feed)
        for path, k, _ in walk(out):
            if k in ("status", "money"):     # 人物頁的狀態詞、自己的錢：既有規則（test_view_hiding）另外檢查
                continue
            self.assertNotIn(k, FORBIDDEN_KEYS, path)
        check_invariants(self, w, "consequences")
        check_provenance(self, w, "consequences")

    def test_save_roundtrip_keeps_promises_and_verdicts(self):
        from rpg.world import World

        w = new_world(seed=5)
        nid = next(n for n in free_people(w) if w.family_of(n))
        w.npcs[nid]["grief_until"] = w.day + 5
        talk_to(w, nid)
        dialogue.do_talk(w, "promise:visit")
        w2 = World.from_dict(w.to_dict())
        self.assertEqual(w2.state_hash(), w.state_hash())
        next_dawn(w)
        next_dawn(w2)
        self.assertEqual(w2.state_hash(), w.state_hash())


if __name__ == "__main__":
    unittest.main()
