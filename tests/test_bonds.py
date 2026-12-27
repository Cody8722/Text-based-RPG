"""交情的層次、融入鎮上、熟人出事會找上你、風聲（rpg/bonds.py）。

規格第 3、10、2、12 條的驗收標準各有一組測試；用的都是真的 perform()，只有「先跟某些人有交情」這種前提直接寫進狀態。
"""

import random
import unittest

from support import new_world

from rpg import limits, bonds, rapport, sim, view
from rpg import player as player_mod

PREFER = ["pend:watch", "pend:silent", "pend:comfort", "pend:refuse", "pend:accept", "pend:beg", "pend:talk"]


def resolve(w, seen):
    while w.pending:
        ids = [a["id"] for a in player_mod.available_actions(w)]
        if w.pending["kind"] != "ward_gate":      # 深夜走到關著的坊門前是自己的事，不是鎮上的分岔
            seen.append(dict(w.pending))
        player_mod.perform(w, next((x for x in PREFER if x in ids), ids[0]))


def social_days(w, days, rng, talk=True, places=("tavern", "market", "street")):
    """一個平常過日子的玩家：在熱鬧的地方走動、遇到人就聊兩句、晚上回客棧睡（talk=False：誰也不理）。回傳碰上的分岔。"""
    seen = []
    end = w.day + days
    while w.day < end:
        resolve(w, seen)
        if player_mod.jailed(w):
            player_mod.perform(w, "jail_wait")
            continue
        ids = {a["id"] for a in player_mod.available_actions(w)}
        if w.period >= 4:
            if w.player["location"] != "inn":
                player_mod.perform(w, "move:inn" if "move:inn" in ids else rng.choice(sorted(a for a in ids if a.startswith("move:"))))
            else:
                player_mod.perform(w, "rest_inn" if "rest_inn" in ids else "wait")
            continue
        if "eat" in ids:
            player_mod.perform(w, "eat")
            continue
        people = sorted(a for a in ids if a.startswith("talk:"))
        if talk and people and rng.random() < 0.7:
            player_mod.perform(w, rng.choice(people))
            resolve(w, seen)
            for a in ("chat", "chat", "ask_self"):
                if not w.player.get("talking_to"):
                    break
                if a in {x["id"] for x in player_mod.available_actions(w)}:
                    player_mod.perform(w, a)
                    resolve(w, seen)
            if w.player.get("talking_to"):
                player_mod.perform(w, "end_talk")
            continue
        moves = sorted(a for a in ids if a.startswith("move:") and a[5:] in places)
        if moves and rng.random() < 0.4:
            player_mod.perform(w, rng.choice(moves))
            continue
        player_mod.perform(w, "wait")
    resolve(w, seen)
    return seen


def befriend(w, nids, talks=12, days=4, op=30, shared=None):
    """前提：已經跟這些人有幾天的來往（「朋友」那一階）。shared：一起經歷過事的日子數（預設跟來往天數一樣）。"""
    for nid in nids:
        if nid not in w.player["met"]:
            w.player["met"].append(nid)
        rapport.acquaint(w.player)[nid] = {"talks": talks, "days": days, "last_day": w.day,
                                           "shared": list(range(days if shared is None else shared))}
        w.npcs[nid]["opinions"]["player"] = op


def townsfolk(w, k, seed):
    pool = sorted(i for i, n in w.npcs.items() if n["status"] == "normal" and i not in ("zhao", "xiaoli", "hu")
                  and not n.get("traveler"))
    return random.Random(seed).sample(pool, k)


def pass_days(w, n):
    """讓世界過 n 天（中途有人需要玩家決定的事就當沒看見，照樣往下走）。"""
    end = w.day + n
    while w.day < end:
        sim.advance_to_next_dawn(w)
        w.pending = None


def keep_here(w, nid):
    n = w.npcs[nid]
    n["status"] = "normal"
    n["location"] = w.player["location"]


def entry(w, nid):
    return next(p for p in view.people(w) if p["key"] == nid)


class LevelTests(unittest.TestCase):
    """第 3 條：關係至少五層、每層有質變；下降也有層次；人物頁顯示層次與最近變化的原因。"""

    def test_ladder_has_five_rungs_up_and_three_down(self):
        self.assertGreaterEqual(len(bonds.LEVELS) - 1, 5)
        self.assertEqual([bonds.level_from(0, 0, op) for op in (-20, -50, -80)], [-1, -2, -3])
        self.assertEqual([bonds.level_name(x) for x in (-1, -2, -3)], ["疏遠", "記仇", "敵視"])
        # 每一個解鎖都落在某一階上，而且不是同一階
        self.assertGreaterEqual(len(set(bonds.ABILITY_LEVEL.values())), 4)

    def test_a_focused_week_reaches_the_top_and_unlocks_something(self):
        w = new_world(31, "drifter")
        nid = next(i for i, n in sorted(w.npcs.items()) if n["traits"]["honesty"] > 3 and n["status"] == "normal"
                   and n["opinions"].get("player", 0) == 0 and i not in ("zhao", "xiaoli", "hu")
                   and n["schedule"][2] in bonds.PUBLIC_PLACES and n["schedule"][3] in bonds.PUBLIC_PLACES)

        def visit():
            """去找對方（白天在哪就去哪）；對方不在公開的地方，就約出來。"""
            n = w.npcs[nid]
            if n["location"] in bonds.PUBLIC_PLACES:
                w.player["location"] = n["location"]
            else:
                keep_here(w, nid)

        beats, seen = [], []
        start = w.day
        while w.day < start + 7:
            if w.period >= 4:
                w.player["slept_for"] = w.day + 1    # 當作夜裡睡過了
                sim.advance_to_next_dawn(w)
                w.pending = None
                continue
            visit()
            beats += player_mod.perform(w, f"talk:{nid}")
            # 光聊天聊不成知交：每天也一起經歷點事（這裡是塞點錢幫襯一下）
            w.player["money"] = max(w.player["money"], 40)
            for a in ("chat", "ask_self", "give:10", "chat"):
                if not w.player.get("talking_to"):
                    break
                visit()
                if a in {x["id"] for x in player_mod.available_actions(w)}:
                    beats += player_mod.perform(w, a)
            if w.player.get("talking_to") and "end_talk" in {x["id"] for x in player_mod.available_actions(w)}:
                beats += player_mod.perform(w, "end_talk")
            while w.pending:
                seen.append(dict(w.pending))
                ids = [a["id"] for a in player_mod.available_actions(w)]
                beats += player_mod.perform(w, "pend:accept" if "pend:accept" in ids else next(
                    (x for x in PREFER if x in ids), ids[0]))
            if w.player.get("talking_to") and "end_talk" in {x["id"] for x in player_mod.available_actions(w)}:
                beats += player_mod.perform(w, "end_talk")   # 處理分岔時可能又被拉著說話
            visit()
            beats += player_mod.perform(w, "wait")   # 在對方身邊待一會兒
            resolve(w, seen)
        self.assertEqual(bonds.level_name(bonds.level(w, nid)), "自己人")
        e = entry(w, nid)
        self.assertEqual(e["level"], "自己人", e)
        self.assertIn("自己人", e["level_change"])
        self.assertRegex(e["level_change"], r"第\d+日成了自己人（.+）", "the page says when and why it changed")
        # 質變：賒帳額度、說私底下的事、被請到家裡吃飯——至少真的發生一件，而且對方說出口過
        self.assertGreater(bonds.credit_limit(w, nid), 0)
        self.assertTrue(bonds.can(w, nid, "secret") and bonds.can(w, nid, "vouch"))
        self.assertTrue(any(p["kind"] == "invite" and p["host"] == nid for p in seen), "an invitation home happened")
        self.assertGreaterEqual(bonds.standing(w.player)["invites"], 1)
        spoken = " ".join(b["text"] for b in beats if b["kind"] == "rapport")
        self.assertTrue(any(line.format(n=w.name(nid))[:8] in spoken for lv in (3, 4, 5) for line in bonds.UNLOCK_LINES[lv]),
                        "each new rung is said out loud once")

    def test_going_down_has_rungs_too(self):
        w = new_world(32, "drifter")
        nid = townsfolk(w, 1, 32)[0]
        befriend(w, [nid], talks=8, days=3, op=-20)
        self.assertEqual(bonds.level_name(bonds.level(w, nid)), "疏遠")
        w.npcs[nid]["opinions"]["player"] = 0
        w.npcs[nid]["blame"]["player"] = 40
        self.assertEqual(bonds.level_name(bonds.level(w, nid)), "記仇", "a grudge held against you counts even if the face is polite")
        w.npcs[nid]["opinions"]["player"] = -90
        self.assertEqual(bonds.level_name(bonds.level(w, nid)), "敵視")
        self.assertEqual(bonds.credit_limit(w, nid), 0)
        self.assertFalse(bonds.can(w, nid, "seek_help"))

    def test_credit_is_a_queryable_ability(self):
        w = new_world(33, "drifter")
        # 孩子、臥床的人交情再深也賒不了帳（limits.py）：這裡要的是做得了主的大人
        a, b = [i for i in townsfolk(w, 8, 33) if not limits.barred(w, i, "credit")][:2]
        befriend(w, [a])
        self.assertTrue(bonds.can(w, a, "credit"))
        self.assertEqual(bonds.credit_limit(w, a), bonds.CREDIT[3])
        self.assertTrue(bonds.will_extend_credit(w, a, 10))
        self.assertFalse(bonds.will_extend_credit(w, b, 1), "a stranger does not give credit")
        # 欠他的錢過期沒還：一文都不肯
        w.add_loan(a, "player", 5, 1, 0)
        pass_days(w, 2)
        self.assertEqual(bonds.credit_limit(w, a), 0)

    def test_close_friends_tell_you_secrets(self):
        from rpg import behaviors

        w = new_world(34, "drifter")
        teller, culprit = townsfolk(w, 2, 34)
        w.npcs[teller]["traits"]["gossip"] = 3
        fid = w.add_fact("bribe", {"briber": culprit, "guard": "xiaoli", "prisoner": culprit}, place="yamen",
                         secrecy="secret", importance=3, known_by=[teller], log=False)
        befriend(w, [teller], talks=8, days=3, op=30)
        self.assertNotIn(fid, dict(behaviors.shareable(w, teller, "player")))
        befriend(w, [teller], talks=16, days=4, op=45)
        self.assertIn(fid, dict(behaviors.shareable(w, teller, "player")), "a close friend shares what is kept quiet")


class StandingTests(unittest.TestCase):
    """第 10 條：外地人→落腳的外地人→熟面孔→鎮上人；稱呼、賒帳、說話深度、出事時有沒有人替你說話。"""

    def test_thirteen_days_of_living_here_change_how_the_town_treats_you(self):
        w = new_world(41, "herbalist")
        w.player["money"] = 300
        self.assertEqual(view.build(w)["standing"]["stage"], "外地人")
        self.assertEqual(bonds.player_called(w), "那個外地人")
        beats_seen = []
        rng = random.Random(41)
        seen = []
        while w.display_day(w.day) < 13:
            seen += social_days(w, 1, rng)
            beats_seen.append(view.build(w)["standing"]["stage"])
        x = bonds.standing_inputs(w)
        self.assertGreaterEqual(bonds.stage(w), 2, x)
        v = view.build(w)["standing"]
        self.assertIn(v["stage"], ("熟面孔", "鎮上人"))
        self.assertIsNotNone(v["since"])
        self.assertNotEqual(bonds.player_called(w), "那個外地人", "people talk about you differently")
        self.assertIn("郎中", bonds.player_called(w))
        # 至少一項質變：有人肯讓你賒帳、或被請去吃過飯
        creditors = [n for n in w.player["met"] if bonds.credit_limit(w, n) > 0]
        self.assertTrue(creditors or x["invites"], x)

    def test_most_towns_invite_you_home_within_thirteen_days(self):
        # 請吃飯是擲骰：單一種子沒被請過是運氣，不是規則壞了；看幾個種子裡大多數有。
        invited = 0
        for seed in range(41, 46):
            w = new_world(seed, "herbalist")
            w.player["money"] = 300
            rng = random.Random(seed)
            while w.display_day(w.day) < 13:
                social_days(w, 1, rng)
            invited += bonds.standing_inputs(w)["invites"] >= 1
        self.assertGreaterEqual(invited, 3, "someone invited you home in most towns")

    def test_standing_is_announced_and_can_fall(self):
        w = new_world(42, "drifter")
        befriend(w, townsfolk(w, 4, 42))
        pass_days(w, 6)
        self.assertGreaterEqual(bonds.stage(w), 2)
        w.feed = []
        fid = w.add_fact("caught_stealing", {"thief": "player", "victim": "wang"}, place="market", importance=4)
        player_mod.deed(w, fid)
        w.add_loan("wang", "player", 10, 1, 0)
        pass_days(w, 3)
        self.assertLess(bonds.stage(w), 2)
        self.assertTrue(any(b["kind"] == "standing" for b in w.feed))

    def test_a_friend_vouches_when_the_guard_comes_for_you(self):
        vouched = jailed = 0
        for seed in range(20, 60):        # 純擲骰（約六成五肯作保）：四十個種子比十二個穩（世界一換走向，十二個種子曾掉到三成），門檻照舊是一半
            w = new_world(seed, "drifter")
            nid = townsfolk(w, 1, seed)[0]
            befriend(w, [nid], talks=30, days=7, op=70)
            w.npcs["zhao"]["opinions"][nid] = 40
            keep_here(w, nid)
            crime = w.add_fact("theft", {"thief": "player", "victim": "wang"}, place="market", secrecy="secret",
                               importance=4, known_by=[])
            w.cases["cx"] = {"id": "cx", "type": "theft", "crime": crime, "status": "pending_arrest", "opened_day": w.day,
                             "place": "market", "victim": "wang", "true_culprit": "player", "arrested": None}
            sim.do_arrest(w, "cx", "player")
            if player_mod.jailed(w):
                jailed += 1
            else:
                vouched += 1
                self.assertTrue(any(w.facts[f]["type"] == "vouch" for f in w.player["knows"]))
                self.assertIn("player", w.cases["cx"]["cleared"])
        self.assertGreaterEqual(vouched, 20, (vouched, jailed))
        # 沒人肯作保的陌生人：照樣被帶走
        w = new_world(57, "drifter")
        crime = w.add_fact("theft", {"thief": "player", "victim": "wang"}, place="market", secrecy="secret", importance=4)
        w.cases["cx"] = {"id": "cx", "type": "theft", "crime": crime, "status": "pending_arrest", "opened_day": w.day,
                         "place": "market", "victim": "wang", "true_culprit": "player", "arrested": None}
        sim.do_arrest(w, "cx", "player")
        self.assertTrue(player_mod.jailed(w))


class BranchTests(unittest.TestCase):
    """第 2 條：熟人出事時會來找你、或剛好鬧在你眼前；陌生人的事維持低機率。"""

    def _related(self, w, log):
        known = {x for x in w.player["met"] if bonds.level(w, x) >= 2}
        return [p for p in log if bonds.involved_in(p) & known]

    def test_with_friends_branches_come_to_you_and_without_them_rarely(self):
        with_friends, strangers = [], []
        # 20 個種子：世界共用一條亂數，10 個種子的中位數會因為別處多擲一次骰就上下跳一格
        for seed in range(1, 21):
            w = new_world(seed, "drifter")
            w.player["money"] = 200
            befriend(w, townsfolk(w, 3, seed))
            with_friends.append(len(self._related(w, social_days(w, 5, random.Random(seed)))))
            w = new_world(seed, "drifter")
            w.player["money"] = 200
            strangers.append(len(social_days(w, 5, random.Random(seed), talk=False)))
        median = sorted(with_friends)[len(with_friends) // 2]
        # 熟人不再被搬到你身邊（珠串第 3 支前半）：要照作息碰上、或有急事出門找到你才開口，次數比以前少（原本中位數至少 2）
        self.assertGreaterEqual(median, 1, with_friends)
        self.assertGreater(sum(with_friends), 3 * sum(strangers), (with_friends, strangers))

    def test_a_friend_in_trouble_asks_and_the_answer_matters(self):
        w = new_world(61, "drifter")
        w.player["money"] = 100
        w.player["location"] = "market"
        nid = townsfolk(w, 1, 61)[0]
        befriend(w, [nid])
        sim.place_npcs(w)
        rid = w.add_fact("theft_report", {"victim": nid}, place="street", data={"amount": 20, "crime": None},
                         importance=3, known_by=[nid])
        w.npcs[nid]["money"] = 10
        keep_here(w, nid)              # 不挪人：他要在你身邊才會開口（珠串第 3 支前半）
        for _ in range(40):
            bonds.seek_player(w)
            if w.pending:
                break
        self.assertEqual(w.pending["kind"], "plea")
        self.assertIn(rid, w.player["knows"], "you hear what happened from the one it happened to")
        ids = [a["id"] for a in player_mod.available_actions(w)]
        self.assertTrue({"pend:give", "pend:lend", "pend:comfort", "pend:refuse"} <= set(ids), ids)
        before_op, before_money = w.opinion(nid, "player"), w.player["money"]
        player_mod.perform(w, "pend:give")
        self.assertEqual(w.player["money"], before_money - 20)
        self.assertGreater(w.opinion(nid, "player"), before_op)
        self.assertTrue(any(w.facts[f]["type"] == "help_money" for f in w.player["deeds"]))
        # 同一件事不會再來開口
        for _ in range(40):
            bonds.seek_player(w)
        self.assertIsNone(w.pending)

    def test_refusing_costs_more_with_closer_friends(self):
        costs = []
        for op, talks, days in ((12, 6, 2), (60, 26, 7)):
            w = new_world(62, "drifter")
            w.player["location"] = "market"
            nid = townsfolk(w, 1, 62)[0]
            befriend(w, [nid], talks=talks, days=days, op=op)
            w.add_fact("fight", {"attacker": "liu6", "victim": nid}, place="street", importance=3, known_by=[nid])
            keep_here(w, nid)          # 不挪人：他要在你身邊才會開口
            for _ in range(60):
                bonds.seek_player(w)
                if w.pending:
                    break
            before = w.opinion(nid, "player")
            player_mod.perform(w, "pend:refuse")
            costs.append(before - w.opinion(nid, "player"))
        self.assertGreater(costs[1], costs[0])

    def test_nobody_is_moved_to_the_player(self):
        """世界不替玩家挪人：熟人的事在他原本所在的地方發生（2026-12 作者決定）。"""
        self.assertFalse(hasattr(bonds, "draw_here") or hasattr(bonds, "stir_feud"))
        w = new_world(64, "drifter")
        w.player["money"] = 200
        befriend(w, townsfolk(w, 4, 64), talks=30, days=7, op=70)
        social_days(w, 10, random.Random(64))
        kinds = {e["kind"] for e in bonds.arc_log(w)}
        self.assertFalse(kinds & {"draw", "meet"}, kinds)

    def test_every_roll_about_the_player_is_logged_and_capped(self):
        w = new_world(64, "drifter")
        w.player["money"] = 200
        befriend(w, townsfolk(w, 4, 64), talks=30, days=7, op=70)
        social_days(w, 10, random.Random(64))
        rolls = [e for e in bonds.arc_log(w) if e["kind"] in ("seek", "invite", "tell_signal")]
        self.assertTrue(rolls)
        for e in rolls:
            self.assertIn("hit", e)
            # 特地出門找你、找著了才開口（第 3 支前半，seek.py）是人的反應 react，上限 95；其餘照舊不超過 50
            self.assertLessEqual(e["pct"], 95 if e.get("found") else 50)

    def test_a_friend_fleeing_is_seen_only_by_someone_actually_there(self):
        from rpg import behaviors

        for at_gate in (False, True):
            w = new_world(65, "drifter")
            nid = townsfolk(w, 1, 65)[0]
            befriend(w, [nid], talks=30, days=7, op=70)
            w.player["location"] = "gate" if at_gate else "market"
            n = w.npcs[nid]
            n["money"] = 0          # 走城門，不搭船
            behaviors.r_flee(w, n)
            fid = next(f for f in reversed(list(w.facts)) if w.facts[f]["type"] == "fled" and w.facts[f]["roles"]["who"] == nid)
            self.assertEqual(w.facts[fid]["place"], "gate")
            self.assertEqual(fid in w.player["knows"], at_gate, "only a player standing at the gate sees them go")


class ArcTests(unittest.TestCase):
    """第 12 條：偵測敘事壓力、事前放出風聲；長局裡至少有一條在玩家事前聽過風聲之後爆發（在哪裡爆發照世界原本的作息）。"""

    def test_a_growing_feud_becomes_a_rumor_people_pass_around(self):
        w = new_world(71, "drifter")
        a, b = townsfolk(w, 2, 71)
        cause = w.add_fact("fight", {"attacker": b, "victim": a}, place="street", importance=3,
                           known_by=[a, b], witnesses=[x for x in w.npcs if x not in (a, b)][:3])
        w.npcs[a]["blame"][b] = 70
        w.npcs[a].setdefault("blame_src", {})[b] = cause
        state = w.rng.getstate()
        bonds.update_arcs(w)
        self.assertEqual(state, w.rng.getstate(), "measuring pressure rolls no dice")
        arc = bonds.arcs(w)[f"feud:{min(a, b)}:{max(a, b)}"]
        sig = w.facts[arc["signal"]]
        self.assertEqual(sig["type"], "tension")
        self.assertTrue(sig["truth"])
        self.assertNotIn(sig["id"], w.event_log, "a rumor of trouble is not itself an event")
        knowers = [n for n, e in w.npcs.items() if sig["id"] in e["knows"]]
        self.assertTrue(knowers and not set(knowers) & {a, b})
        # 隔天不會再長一條一樣的
        bonds.update_arcs(w)
        self.assertEqual(sum(1 for f in w.facts.values() if f["type"] == "tension" and f["roles"].get("a") in (a, b)), 1)

    def test_long_games_see_an_arc_break_after_the_player_was_forewarned(self):
        hits = []
        # 一局 30 天碰上的機率約兩成（100 個種子：改動前 21 局、改動後 20 局）；世界擲骰換一輪就換一批局，
        # 12 局全沒碰上的機率約 7%，所以跑 16 局
        for seed in range(1, 17):
            w = new_world(seed, "drifter")
            w.player["money"] = 300
            social_days(w, 30, random.Random(seed))
            for e in bonds.arc_log(w):
                if e["kind"] == "burst" and e["signal_known"] and e.get("signal") in w.player["knows"]:
                    self.assertLessEqual(w.player["knows"][e["signal"]]["day"], e["day"], "the warning came first")
                    hits.append((seed, e["arc"], e["what"], e["present"]))
        self.assertTrue(hits, "in long games at least one arc breaks after a forewarned player heard the rumor")

    def test_idle_worlds_are_untouched_by_the_nudges(self):
        """玩家誰也不認識、待在客棧不動：沒有任何一次「拉到你眼前」的擲骰。"""
        from support import idle_days

        w = new_world(72, "drifter")
        idle_days(w, 20)
        kinds = {e["kind"] for e in bonds.arc_log(w)}
        self.assertFalse(kinds & {"draw", "seek", "invite", "meet"}, kinds)


if __name__ == "__main__":
    unittest.main()
