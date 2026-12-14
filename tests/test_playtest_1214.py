"""2026-12-14 試玩回饋（PR 13–17 合併後）的驗收：嚴重 2、中等 6、7、8。

- 嚴重 2：介入分岔（pending）出現時，選項上方一定有交代現場的片段：誰對誰、聽得到的理由、旁人反應；
  受害者是玩家認識的人時，選項寫明護的是誰。只用玩家看得到的資訊，不改變世界走向。
- 中等 6：指認之後 3 天內一定有結果（抓到人，或查無實據），查過的人在這樁案子裡洗清；改口指認別人代價更高、分量更輕。
- 中等 7：被拒答／敷衍／打發，每條路都留同樣的痕跡：對方當天臉色變了、人物頁記著。
- 中等 8：光聊天聊不成知交；搶了同行生意，同行的臉色與台詞跟著變。
"""

from __future__ import annotations

import random
import unittest

from support import check_invariants, new_world  # support 會把專案根目錄放進 sys.path
from rpg import accuse, bonds, dialogue, market, mind, prying, rapport, reactions, scene, sim, view
from rpg import player as player_mod
from rpg.content import text as T
from rpg.game import intro_beats
from rpg.world import TICKS_PER_DAY


def opening(seed, bg="drifter", skills=()):
    w = new_world(seed, bg, skills)
    intro_beats(w)
    w.pending = None
    return w


def townsfolk(w, exclude=()):
    return sorted(n for n, x in w.npcs.items() if x["status"] == "normal" and not x.get("bedridden")
                  and n not in ("zhao", "xiaoli", "hu", *exclude))


def gather(w, loc, *nids):
    w.player["location"] = loc
    w.player["talking_to"] = None
    for nid in nids:
        w.npcs[nid]["location"] = loc


def meet(w, nid, talks=3, days=1, shared=0, op=None):
    if nid not in w.player["met"]:
        w.player["met"].append(nid)
    rapport.acquaint(w.player)[nid] = {"talks": talks, "days": days, "last_day": w.day, "shared": list(range(shared))}
    if op is not None:
        w.npcs[nid]["opinions"]["player"] = op
    rapport.observe(w, nid)


def names_in(w, text, nid):
    n = w.npcs[nid]
    return n["call"] in text or f"一個{n['role']}" in text


# ---------------------------------------------------------------- 嚴重 2
class PendingSceneTests(unittest.TestCase):
    def open_fight(self, seed=3, met=False, mode="fight", grudge=60):
        w = opening(seed)
        a, v, by = townsfolk(w)[:3]
        gather(w, "market", a, v, by)
        if met:
            meet(w, v, talks=12, days=4, op=30)
        w.npcs[a]["blame"][v] = grudge
        w.feed = []
        ln = None
        if mode != "fight":
            ln = {"id": "L_test", "lender": "qian" if "qian" in w.npcs else a, "borrower": v, "due_amount": 37,
                  "status": "open", "stage": 2}
            w.loans["L_test"] = ln
        sim.open_pending_beating(w, a, v, "market", ln, mode=mode)
        return w, a, v, by

    def test_the_scene_comes_before_the_choice(self):
        for mode in ("fight", "threat", "beat"):
            w, a, v, by = self.open_fight(mode=mode)
            self.assertTrue(w.pending)
            self.assertEqual(len(w.feed), 1, mode)
            text = w.feed[0]["text"]
            self.assertTrue(names_in(w, text, a) and names_in(w, text, v), text)
            self.assertIn("「", text, "the reason is something said out loud")
            self.assertTrue(names_in(w, text, by), "how the bystanders take it")
            if mode != "fight":
                self.assertIn("37文", text, "a debt collector shouts the amount")

    def test_strangers_are_described_not_named(self):
        w, a, v, by = self.open_fight()
        text = w.feed[0]["text"]
        for nid in (a, v, by):
            self.assertNotIn(w.npcs[nid]["call"], text, "the player does not know these names yet")
            self.assertIn(f"一個{w.npcs[nid]['role']}", text)

    def test_a_friend_in_trouble_shows_in_the_choices(self):
        w, a, v, by = self.open_fight(met=True)
        text = w.feed[0]["text"]
        self.assertIn(w.npcs[v]["call"], text)
        self.assertTrue(any(x in text for x in ("熟人", "朋友", "知交", "自己人")), "the player's own sense of the tie")
        labels = [x["label"] for x in player_mod.pending_actions(w)]
        self.assertTrue(any(w.npcs[v]["call"] in lbl for lbl in labels), labels)
        stranger, *_ = self.open_fight(met=False)
        self.assertIn("出手阻止", [x["label"] for x in player_mod.pending_actions(stranger)])

    def test_a_grudge_the_player_heard_of_is_remembered_in_the_players_version(self):
        w = opening(5)
        a, v, by = townsfolk(w)[:3]
        fid = w.add_fact("theft", {"thief": v, "victim": a}, place="market", data={"amount": 9}, secrecy="public",
                         importance=3, known_by=[a])
        w.npcs[a]["blame"][v] = 60
        w.npcs[a].setdefault("blame_src", {})[v] = fid
        gather(w, "market", a, v, by)
        w.feed = []
        sim.open_pending_beating(w, a, v, "market", None, mode="fight", reason="報仇")
        self.assertNotIn("你想起", w.feed[0]["text"], "never heard of it: only an angry line, no details")
        w2 = opening(5)
        w2.add_fact("theft", {"thief": v, "victim": a}, place="market", data={"amount": 9}, secrecy="public",
                    importance=3, known_by=[a, "player"])
        fid2 = next(f for f, x in w2.facts.items() if x["type"] == "theft" and x["roles"] == {"thief": v, "victim": a})
        w2.npcs[a]["blame"][v] = 60
        w2.npcs[a].setdefault("blame_src", {})[v] = fid2
        gather(w2, "market", a, v, by)
        w2.feed = []
        sim.open_pending_beating(w2, a, v, "market", None, mode="fight", reason="報仇")
        self.assertIn("你想起", w2.feed[0]["text"])

    def test_telling_the_scene_does_not_change_the_world(self):
        w, a, v, by = self.open_fight()
        state = w.rng.getstate()
        for _ in range(5):
            scene.beating_text(w, w.pending)
            scene.stop_label(w, w.pending)
        self.assertEqual(state, w.rng.getstate())

    def test_acceptance_every_pending_has_a_scene_above_it(self):
        """驗收：玩下去遇到的每一個分岔，回傳的片段裡都有交代當事人的敘事。"""
        seen = 0
        for seed in range(1, 81):       # 分岔本來就少見：樣本要夠大，換一輪世界亂數也還撞得到幾次
            w = opening(seed)
            rng = random.Random(seed)
            for _ in range(120):
                if w.pending:
                    ids = [x["id"] for x in player_mod.available_actions(w)]
                    player_mod.perform(w, rng.choice(ids))
                    continue
                acts = [x for x in player_mod.available_actions(w) if not x["id"].startswith("steal")
                        and x.get("hint") != "info"]
                beats = player_mod.perform(w, rng.choice(acts)["id"])
                if not w.pending:
                    continue
                seen += 1
                pd = w.pending
                text = "".join(b["text"] for b in beats)
                for nid in bonds.involved_in(pd):
                    self.assertTrue(names_in(w, text, nid), (pd, text))
            check_invariants(self, w, f"seed {seed}")
        self.assertGreater(seen, 3, "the sample actually ran into forks")


# ---------------------------------------------------------------- 中等 6
def stage_theft(w, victim, thief, amount=12):
    tid = w.add_fact("theft", {"thief": thief, "victim": victim}, place="market", data={"amount": amount},
                     secrecy="secret", importance=4, known_by=[thief])
    rid = w.add_fact("theft_report", {"victim": victim}, place="market",
                     data={"amount": amount, "crime": tid, "thief": thief}, secrecy="public", importance=3,
                     causes=[tid], known_by=[victim])
    w.learn("zhao", rid, victim)
    w.learn("player", rid, "town")
    w.add_money(thief, 40)
    return tid, rid


def next_dawn(w):
    day = w.day
    while w.day == day:
        w.pending = None
        sim.advance_to_next_dawn(w)


class AccusationOutcomeTests(unittest.TestCase):
    def setup(self, seed):
        w = opening(seed)
        people = townsfolk(w)
        victim, thief = people[0], people[1]
        innocent = [p for p in people[2:] if w.npcs[p]["status"] == "normal"][:3]
        tid, rid = stage_theft(w, victim, thief)
        w.npcs["zhao"]["lazy"] = False
        return w, victim, thief, innocent, tid, rid

    def outcome(self, w, tid, accused):
        case = accuse.case_of(w, tid)
        dropped = [w.facts[f] for f in w.player["deeds"] if w.facts[f]["type"] == "inquiry_dropped"
                   and w.facts[f]["roles"]["accused"] == accused]
        if dropped:
            return "dropped"
        if case and case["status"] == "closed":
            return "arrested:" + str(case["arrested"])
        return None

    def test_acceptance_every_accusation_gets_an_answer_within_three_days(self):
        arrests = drops_guilty = 0
        for seed in range(1, 21):
            w, victim, thief, innocent, tid, rid = self.setup(seed)
            target = thief if seed % 2 else innocent[0]
            start = w.day
            accuse.accuse(w, "zhao", rid, target)
            res, beats = None, []
            while w.day < start + 3 and res is None:
                w.feed = []
                next_dawn(w)
                beats += [b["text"] for b in w.feed]
                res = self.outcome(w, tid, target)
            self.assertIsNotNone(res, f"seed {seed}: no word from the constable within three days")
            if res == "dropped":
                self.assertTrue(any("查無實據" in b or "搜不出" in b for b in beats), beats)
                self.assertIn(target, accuse.case_of(w, tid).get("cleared", []))
                drops_guilty += target == thief
            else:
                arrests += 1
                self.assertEqual(res, f"arrested:{target}")
                self.assertEqual(target, thief, "an inquiry only finds stolen money on whoever has it")
            check_invariants(self, w, f"seed {seed}")
        self.assertGreater(arrests, 0, "the right call sometimes lands")
        self.assertGreater(drops_guilty, 0, "but 'nothing found' does not prove innocence")

    def test_switching_names_costs_more_and_weighs_less(self):
        w, victim, thief, innocent, tid, rid = self.setup(4)
        a, b = innocent[:2]
        z0 = w.opinion("zhao", "player")
        accuse.accuse(w, "zhao", rid, a)
        self.assertEqual(w.opinion("zhao", "player"), z0, "the first name is free")
        while self.outcome(w, tid, a) is None:
            next_dawn(w)
        z1 = w.opinion("zhao", "player")
        accuse.accuse(w, "zhao", rid, b)
        self.assertLessEqual(w.opinion("zhao", "player"), z1 - accuse.SHIFT_COST[0] - accuse.SHIFT_AFTER_DROP)
        case = accuse.case_of(w, tid)
        scores = reactions.suspicion(w, case)
        first = [f for f in w.player["deeds"] if w.facts[f]["type"] == "accusation"]
        self.assertEqual(w.facts[first[1]]["data"]["shift"], 1)
        # 第二句的分量比同樣信任下的第一句輕
        fresh = 30 + max(-20, min(30, w.opinion("zhao", "player") // 2))
        self.assertLess(scores.get(b, 0) - max(0, -w.opinion("zhao", b)) // 4, fresh)

    def test_the_guilty_do_not_give_themselves_away_by_their_face(self):
        lines = {"guilty": set(), "innocent": set()}
        for seed in range(1, 30):
            w, victim, thief, innocent, tid, rid = self.setup(seed)
            for who, key in ((thief, "guilty"), (innocent[0], "innocent")):
                accuse.accuse(w, "zhao", rid, who)
            next_dawn(w)
            for who, key in ((thief, "guilty"), (innocent[0], "innocent")):
                line = accuse.remark(w, who)
                if line:
                    lines[key].add(line.replace(w.name(who), "{n}").replace(w.name(victim), "{v}"))
        self.assertTrue(lines["guilty"] & lines["innocent"], "a thief also cries foul")


# ---------------------------------------------------------------- 中等 7
class BrushOffTests(unittest.TestCase):
    def setUp(self):
        self.w = opening(7)
        w = self.w
        self.nid, *self.refs = townsfolk(w)[:6]
        gather(w, "market", self.nid)
        meet(w, self.nid, talks=12, days=4, op=30)
        for r in self.refs:          # 玩家剛聽說過這幾個人的事：打聽的選項夠多，不看這個種子世界剛好發生了什麼
            fid = w.add_fact("gossip", {"subject": r}, place="street", importance=1)
            w.player["knows"][fid] = {"day": w.day, "src": "town"}

    def talk(self):
        player_mod.perform(self.w, f"talk:{self.nid}")

    def entry(self):
        return next(p for p in view.people(self.w) if p["key"] == self.nid)

    def assert_trace(self, before):
        e = self.entry()
        self.assertTrue(e["brushed"], e)
        self.assertNotEqual(e["attitude"], before, "the face changed and the people page shows it")
        self.assertTrue(e["change"], e)

    def test_stonewalled_by_too_many_questions(self):
        w = self.w
        before = self.entry()["attitude"]
        self.talk()
        stonewalled = False
        for _ in range(6):
            if not w.player.get("talking_to"):
                self.talk()
            asked = w.player.get("convo", {}).get("asked", {})
            opts = [x["id"] for x in player_mod.available_actions(w) if x["id"].startswith("ask_about:")
                    and x["id"] not in asked]
            if not opts:
                break
            beats = player_mod.perform(w, opts[0])
            if any(tpl.format(n=w.name(self.nid)) in b["text"] for b in beats for tpl in prying.STONEWALL):
                stonewalled = True
        self.assertTrue(stonewalled)
        self.assert_trace(before)

    def test_worn_out_by_the_same_question(self):
        w = self.w
        before = self.entry()["attitude"]
        self.talk()
        for _ in range(4):
            if not w.player.get("talking_to"):
                break
            player_mod.perform(w, "chat")
        self.assertIsNone(w.player.get("talking_to"), "they ended the talk")
        self.assert_trace(before)

    def test_the_face_eases_the_next_day_but_the_page_remembers(self):
        w = self.w
        rapport.brushed_off(w, self.nid, "stonewall")
        rapport.observe(w, self.nid)
        low = mind.shown_attitude(w, self.nid)
        w.clock += TICKS_PER_DAY   # 隔天
        self.assertGreater(mind.shown_attitude(w, self.nid), low)
        self.assertTrue(rapport.brushed_word(w, self.nid))
        self.assertEqual(mind.shown_attitude(w, self.nid, mood=False), mind.shown_attitude(w, self.nid))


# ---------------------------------------------------------------- 中等 8
class BondDepthTests(unittest.TestCase):
    def test_chatting_alone_stops_short_of_close(self):
        self.assertEqual(bonds.level_from(60, 12, 65, shared=0), 3)
        self.assertEqual(bonds.level_from(60, 12, 65, shared=2), 4)
        self.assertEqual(bonds.level_from(60, 12, 80, shared=3), 4)
        self.assertEqual(bonds.level_from(60, 30, 80, shared=4), 5)

    def test_only_doing_something_together_counts(self):
        w = opening(9)
        nid = townsfolk(w)[0]
        gather(w, "market", nid)
        meet(w, nid, talks=12, days=4, op=30)
        w.player["money"] = 100
        player_mod.perform(w, f"talk:{nid}")
        player_mod.perform(w, "chat")
        self.assertEqual(bonds.history(w, nid)[2], 0)
        player_mod.perform(w, "give:10")
        self.assertEqual(bonds.history(w, nid)[2], 1)
        if not w.player.get("talking_to"):
            player_mod.perform(w, f"talk:{nid}")
        player_mod.perform(w, "give:10")
        self.assertEqual(bonds.history(w, nid)[2], 1, "once a day at most")

    def test_acceptance_a_chat_only_fortnight_is_not_close(self):
        """驗收：只靠閒聊，兩週天天聊、好感拉滿，也到不了知交。"""
        w = opening(13)
        nid = townsfolk(w)[1]
        meet(w, nid, talks=80, days=14, op=90)
        self.assertLess(bonds.level(w, nid), 4)
        rapport.observe(w, nid)
        self.assertNotIn(next(p for p in view.people(w) if p["key"] == nid)["level"], ("知交", "自己人"))

    def test_a_rival_whose_trade_you_take_cools_and_says_so(self):
        w = opening(4, "herbalist")
        bai = market.pharmacist(w)
        w.npcs[bai]["opinions"]["player"] = 20
        w.npcs[bai]["traits"]["kind"] = 7
        gather(w, w.npcs[bai]["location"] or "pharmacy", bai)
        meet(w, bai, talks=6, days=2, op=20)
        band0 = T.attitude_band(mind.shown_attitude(w, bai))
        for d in range(market.RIVAL_DAYS):
            w.clock += TICKS_PER_DAY
            market.note_competition(w, "medicine_trad", 15)
        self.assertEqual(market.rivals(w)[bai]["stage"], "cut")
        self.assertLessEqual(mind.shown_attitude(w, bai), market.RIVAL_SHOWN_CAP)
        self.assertLess(T.attitude_band(mind.shown_attitude(w, bai)), band0)
        rumor = [f for f in w.facts.values() if f["type"] == "trade_rivalry"]
        self.assertTrue(rumor)
        w.player["talking_to"] = None
        w.feed = []
        dialogue.start_talk(w, bai)
        said = " ".join(b["text"] for b in w.feed)
        self.assertTrue(any(x.format(n=w.name(bai))[:6] in said for x in market.RIVAL_REMARK["cut"]), said)
        w.clock += TICKS_PER_DAY
        op = w.opinion(bai, "player")
        market.note_competition(w, "medicine_trad", 15)
        self.assertLess(w.opinion(bai, "player"), op, "keeping at it makes it worse")
        w.clock += TICKS_PER_DAY * (market.RIVAL_COOL_DAYS + 1)
        self.assertIsNone(market.sore_rival(w, bai), "it eases once you stop")


if __name__ == "__main__":
    unittest.main()
