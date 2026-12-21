"""當街的場面（rpg/street.py）：吵架、扒手被喊破就跑、有人當街倒下。

守住的事：
- 都是世界本來就會發生的事：玩家在場、醒著才開分岔讓玩家插手；不在、睡著就照規則自己了結，玩家不算目擊者。
- 熱鬧與否只看當地實際有多少人，玩家在不在不影響任何權重（世界不圍著玩家轉）。
- 錢有來處：扒走的是失主的錢，攔下就原數還回去，全鎮的錢總數不變。
- 好端端的人不會無緣無故倒下：沒有成因就不擲骰（不消耗 world.rng）。
- 選項標籤照「認得」規則：叫不出名字的人只說身分。
"""

from __future__ import annotations

import unittest

from support import check_invariants, new_world  # support 會把專案根目錄放進 sys.path
from rpg import behaviors, scenestats, sim, street
from rpg import player as P
from rpg.game import intro_beats


def opening(seed=5, bg="drifter"):
    w = new_world(seed, bg, ())
    intro_beats(w)
    w.pending = None
    w.feed.clear()
    return w


def townsfolk(w):
    from rpg import limits

    return sorted(n for n, x in w.npcs.items() if x["status"] == "normal" and not x.get("bedridden")
                  and not limits.is_child(w, n) and n not in ("zhao", "xiaoli", "hu"))


def place_crowd(w, loc, nids, player_here=True):
    for n in w.npcs.values():
        if n["location"] == loc:
            n["location"] = "gate" if loc != "gate" else "dock"
    for nid in nids:
        w.npcs[nid]["location"] = loc
    w.player["location"] = loc if player_here else ("gate" if loc != "gate" else "dock")
    w.player["talking_to"] = None


def can_fall_at(w, loc: str) -> list[str]:
    """眼前這個世界裡，此刻能在 loc 當街倒下的人：照規則的前提挑（不在自己家或床上、離上次倒下已過了冷卻），
    不寫死哪個種子裡的哪一個人——世界換一輪，挑到的人跟著換。"""
    return [x for x in townsfolk(w) if loc not in (w.npcs[x].get("home"), sim.bed(w.npcs[x]))
            and w.day - w.npcs[x].get("last_collapse_day", -99) >= street.COLLAPSE_GAP]


def about_to_fall(w, loc: str, crowd: int, player_here=True) -> str:
    """挑一個能倒的人，連同幾個旁人放到 loc，讓他舊疾發作、身子虛。挑不到就明說為什麼。"""
    cands = can_fall_at(w, loc)
    if not cands:
        raise AssertionError(f"這個世界第 {w.day} 天沒有人能在 {loc} 倒下（都在自己家附近，或 {street.COLLAPSE_GAP} 天內倒過）")
    nid = cands[0]
    place_crowd(w, loc, [nid] + [x for x in townsfolk(w) if x != nid][:crowd], player_here)
    w.npcs[nid]["symptom_until"] = w.day
    w.npcs[nid]["health"] = 50
    return nid


def total_money(w):
    return w.player["money"] + sum(n["money"] for n in w.npcs.values())


class QuarrelTests(unittest.TestCase):
    def setup_pair(self, player_here=True):
        w = opening()
        a, b = townsfolk(w)[:2]
        place_crowd(w, "market", [a, b], player_here)
        w.npcs[a]["opinions"][b] = -80
        w.npcs[a]["traits"]["temper"] = 8
        return w, a, b

    def test_player_present_gets_scene_and_choices(self):
        w, a, b = self.setup_pair()
        street.r_quarrel(w, w.npcs[a])
        self.assertEqual(w.pending["kind"], "quarrel")
        self.assertEqual({w.pending["attacker"], w.pending["victim"]}, {a, b})
        self.assertTrue(w.feed and w.feed[-1]["kind"] == "witness")
        ids = [x["id"] for x in P.available_actions(w)]
        self.assertEqual(ids, ["pend:talk", "pend:back_a", "pend:back_b", "pend:watch"])
        # 沒見過的人：選項與現場只說身分，不替玩家叫出名字
        labels = " ".join(x["label"] for x in P.available_actions(w)) + w.feed[-1]["text"]
        for nid in (a, b):
            self.assertNotIn(w.npcs[nid]["call"], labels)

    def test_each_choice_resolves(self):
        for choice in ("talk", "back_a", "back_b", "watch"):
            w, a, b = self.setup_pair()
            street.r_quarrel(w, w.npcs[a])
            P.perform(w, f"pend:{choice}")
            self.assertIsNone(w.pending)
            self.assertTrue(any(f["type"] == "quarrel" for f in w.facts.values()), choice)
            check_invariants(self, w, choice)

    def test_backing_one_side(self):
        w, a, b = self.setup_pair()
        street.r_quarrel(w, w.npcs[a])
        backed = w.pending["victim"]
        other = w.pending["attacker"]
        before = (w.opinion(backed, "player"), w.opinion(other, "player"))
        P.perform(w, "pend:back_b")
        self.assertGreater(w.opinion(backed, "player"), before[0])
        self.assertLess(w.opinion(other, "player"), before[1])

    def test_absent_player_hears_nothing_firsthand(self):
        w, a, b = self.setup_pair(player_here=False)
        before = set(w.facts)
        street.r_quarrel(w, w.npcs[a])
        self.assertIsNone(w.pending)
        q = [f for f in w.facts.values() if f["type"] == "quarrel" and f["id"] not in before]
        self.assertEqual(len(q), 1)
        self.assertNotIn(q[0]["id"], w.player["knows"])

    def test_sleeping_player_is_not_a_witness(self):
        w, a, b = self.setup_pair()
        w.player["sleeping"] = True
        street.r_quarrel(w, w.npcs[a])
        self.assertIsNone(w.pending)
        q = [f for f in w.facts.values() if f["type"] == "quarrel"][0]
        self.assertNotIn(q["id"], w.player["knows"])

    def test_player_presence_does_not_change_weights(self):
        w, a, b = self.setup_pair(player_here=True)
        here = (street.w_quarrel(w, w.npcs[a]), street.pocket_targets(w, w.npcs[a]))
        w.player["location"] = "gate"
        away = (street.w_quarrel(w, w.npcs[a]), street.pocket_targets(w, w.npcs[a]))
        self.assertEqual(here, away)

    def test_same_pair_cools_off(self):
        w, a, b = self.setup_pair(player_here=False)
        street.r_quarrel(w, w.npcs[a])
        self.assertEqual(street.w_quarrel(w, w.npcs[a]), 0)


class PickpocketTests(unittest.TestCase):
    def setup_crowd(self, player_here=True):
        w = opening(7)
        folk = sorted(townsfolk(w), key=lambda x: behaviors.strength(w, x))
        thief, victim = folk[0], folk[1]
        place_crowd(w, "market", folk[:street.CROWD + 1], player_here)
        w.npcs[victim]["money"] = 200
        return w, thief, victim

    def test_crowd_needed(self):
        w, thief, victim = self.setup_crowd()
        self.assertTrue(street.pocket_targets(w, w.npcs[thief]))
        place_crowd(w, "market", [thief, victim])
        self.assertEqual(street.pocket_targets(w, w.npcs[thief]), [])

    def test_money_is_conserved_in_every_path(self):
        for seed in range(40):
            w, thief, victim = self.setup_crowd(player_here=seed % 2 == 0)
            w.rng.seed(seed)
            before = total_money(w)
            street.r_pickpocket(w, w.npcs[thief], victim)
            if w.pending and w.pending["kind"] == "thief_run":
                P.perform(w, ["pend:catch", "pend:shout", "pend:watch"][seed % 3])
            elif w.pending:
                P.perform(w, [a["id"] for a in P.available_actions(w)][-1])
            self.assertEqual(total_money(w), before, seed)
            check_invariants(self, w, f"seed {seed}")

    def test_caught_returns_exact_amount(self):
        w, thief, victim = self.setup_crowd()
        w.transfer(victim, thief, 30)
        street.caught(w, thief, victim, "market", 30, "player")
        self.assertEqual(w.npcs[victim]["money"], 200)

    def test_player_catch_is_a_good_deed(self):
        from rpg import bonds

        for seed in range(100):
            w, thief, victim = self.setup_crowd()
            got = w.transfer(victim, thief, 20)
            w.pending = {"kind": "thief_run", "thief": thief, "victim": victim, "place": "market", "amount": got}
            w.rng.seed(seed)
            P.perform(w, "pend:catch")
            deeds = [w.facts[f]["type"] for f in w.player["deeds"]]
            if "thief_stopped" in deeds:
                break
        self.assertIn("thief_stopped", deeds)
        self.assertEqual(w.npcs[victim]["money"], 200)
        x = bonds.standing_inputs(w)
        self.assertEqual(x["caught"], 0, "攔下別人的賊，不算自己被抓過偷東西")
        self.assertEqual(x["helps"], 1)

    def test_shouting_down_a_thief_is_not_being_caught(self):
        """原本就有的「當場喊破」：喊破別人偷東西，也不該算成自己被抓（bonds.standing_inputs 的舊 bug）。"""
        from rpg import bonds

        w, thief, victim = self.setup_crowd()
        fid = w.add_fact("theft", {"thief": thief, "victim": victim}, place="market", data={"amount": 0}, secrecy="secret")
        w.pending = {"kind": "theft_seen", "thief": thief, "victim": victim, "place": "market", "fact": fid}
        P.perform(w, "pend:shout")
        self.assertEqual(bonds.standing_inputs(w)["caught"], 0)


class CollapseTests(unittest.TestCase):
    def test_no_cause_no_roll(self):
        w = opening()
        nid = townsfolk(w)[0]
        n = w.npcs[nid]
        n.update(health=100, hungry_days=0, drunk_until=-1, symptom_until=-1)
        n["location"] = "street" if n.get("home") != "street" else "market"
        state = w.rng.getstate()
        self.assertFalse(street.maybe_collapse(w, nid))
        self.assertEqual(state, w.rng.getstate())

    def setup_fall(self, player_here=True):
        w = opening(9)
        return w, about_to_fall(w, "street", 2, player_here)

    def test_player_can_help(self):
        for seed in range(200):
            w, nid = self.setup_fall()
            w.rng.seed(seed)
            if street.maybe_collapse(w, nid):
                break
        else:
            self.fail("擲了 200 次都沒倒下")
        self.assertEqual(w.pending["kind"], "collapse")
        op = w.opinion(nid, "player")
        P.perform(w, "pend:help")
        self.assertIsNone(w.pending)
        f = w.facts[w.player["deeds"][-1]]
        self.assertEqual((f["type"], f["roles"].get("helper")), ("collapse", "player"))
        self.assertGreater(w.opinion(nid, "player"), op)
        check_invariants(self, w, "help")

    def test_absent_player(self):
        for seed in range(200):
            w, nid = self.setup_fall(player_here=False)
            w.rng.seed(seed)
            if street.maybe_collapse(w, nid):
                break
        else:
            self.fail("擲了 200 次都沒倒下")
        self.assertIsNone(w.pending)
        f = [x for x in w.facts.values() if x["type"] == "collapse" and x["roles"].get("who") == nid][-1]   # 這一回倒下的那件
        self.assertNotIn(f["id"], w.player["knows"])


class ScenesHappenTests(unittest.TestCase):
    def test_lively_places_have_scenes(self):
        """常待在熱鬧地方（白天市集、傍晚酒館）的玩家，幾局下來碰得上不只一種場面。"""
        # 一局 30 天碰不碰得上是擲骰；只看固定 8 局，世界一換輪就可能剛好只碰上兩種。
        # 改成一局一局往下跑，湊齊就停（平常幾局就夠），最多 24 局。
        kinds = set()
        for seed in range(1, 25):
            r = scenestats.run(seed, "drifter", days=30, policy="haunt")
            kinds |= set(r["pending"])
            if "quarrel" in kinds and len(kinds) >= 3:
                break
        self.assertIn("quarrel", kinds)
        self.assertGreaterEqual(len(kinds), 3, kinds)

    def test_behaviour_registered(self):
        self.assertIn("quarrel", behaviors.BEHAVIORS)


if __name__ == "__main__":
    unittest.main()
