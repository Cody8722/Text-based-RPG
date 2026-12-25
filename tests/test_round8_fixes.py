"""第八輪蒙眼試玩抓到的 bug 與怪文字（2026-12-25）。每一項守的是產生它的那條規則，不是某一句字。"""

import copy
import unittest

from support import new_world

from rpg import behaviors, bonds, night, player as P, speech, street
from rpg.content import text as T


def _force_rolls(w, value=True):
    w.roll = lambda *a, **k: value
    return w


class GoneFromTownTests(unittest.TestCase):
    def test_left_town_owner_is_not_a_target(self):
        w = new_world(5, "peddler")
        owners = {p["owner"] for p in w.properties.values() if p["owner"] in w.npcs}
        thief = next(i for i in w.npcs if i not in owners)
        for o in owners:
            w.npcs[o]["money"] = 500
            w.adjust_opinion(thief, o, -60)
        before = {ow for _, ow, _ in behaviors.steal_targets(w, w.npcs[thief])}
        self.assertTrue(before)
        gone = sorted(before - {"player"})[0]
        for st in ("fled", "away", "dead"):
            w2 = copy.deepcopy(w)
            w2.npcs[gone]["status"] = st
            self.assertNotIn(gone, {ow for _, ow, _ in behaviors.steal_targets(w2, w2.npcs[thief])}, st)
            self.assertFalse(w2.in_town(gone))
        w.npcs[gone]["status"] = "jailed"
        self.assertTrue(w.in_town(gone))      # 關著也還在鎮上


class EmptyPurseTests(unittest.TestCase):
    def _pair(self):
        w = new_world(5, "peddler")
        ids = [i for i, n in w.npcs.items() if n["status"] == "normal"]
        return w, ids[0], ids[1]

    def test_steal_from_empty_till_writes_no_theft(self):
        w, thief, victim = self._pair()
        place = next(p["place"] for p in w.properties.values() if p["owner"] == victim) \
            if any(p["owner"] == victim for p in w.properties.values()) else "market"
        w.npcs[victim]["money"] = 0
        n = len(w.facts)
        _force_rolls(w)
        w.pick_weighted = lambda items: ("prop", place, victim)
        behaviors.r_steal(w, w.npcs[thief])
        self.assertFalse([f for f in list(w.facts.values())[n:] if f["type"] == "theft"])

    def test_pickpocket_empty_purse_writes_no_theft(self):
        w, thief, victim = self._pair()
        w.npcs[victim]["money"] = 0
        w.npcs[thief]["location"] = w.npcs[victim]["location"] = "market"
        n = len(w.facts)
        _force_rolls(w)
        street.r_pickpocket(w, w.npcs[thief], victim)
        self.assertFalse([f for f in list(w.facts.values())[n:] if f["type"] in ("theft", "caught_stealing")])

    def test_collapse_with_empty_purse_says_nothing_was_lost(self):
        w = new_world(5, "peddler")
        w.player["money"] = 1
        w.player["health"] = 0
        w.feed = []
        P.check_collapse(w)
        text = " ".join(b["text"] for b in w.feed)
        self.assertNotIn("少了0文", text)
        self.assertIn("沒少什麼", text)


class DuskTests(unittest.TestCase):
    def test_walking_to_the_inn_is_not_told_to_go_to_the_inn(self):
        from rpg.world import TICKS_PER_DAY, TICKS_PER_PERIOD

        checked = 0
        for seed in range(1, 6):
            w = new_world(seed, "peddler")
            w.player["money"] = 200
            src = w.player["location"]
            way = night.route_gates(w, src, "inn")
            if not (way and way[0]) or "move:inn" not in [a["id"] for a in P.available_actions(w)]:
                continue
            w.clock = w.clock // TICKS_PER_DAY * TICKS_PER_DAY + 5 * TICKS_PER_PERIOD - 3
            w.feed = []
            P.perform(w, "move:inn")
            self.assertFalse([b["text"] for b in w.feed if "去孫記客棧要過" in b["text"]])
            checked += 1
        self.assertGreater(checked, 0)


class WordingTests(unittest.TestCase):
    def _fact(self, w, t, roles, data=None):
        fid = w.add_fact(t, roles, data=data or {}, importance=2, log=False)
        return w.facts[fid]

    def test_self_ill_while_up_is_not_told_as_lying_in_bed(self):
        w = new_world(5, "peddler")
        nid = next(i for i, n in w.npcs.items() if n["status"] == "normal")
        f = self._fact(w, "ill", {"who": nid})
        w.npcs[nid]["bedridden"] = False
        for cond in ("ill", "healthy"):
            w.npcs[nid]["condition"] = cond
            for _ in range(6):
                s = speech.spoken(w, f, speaker=nid, owner=nid)
                self.assertNotIn("病倒了", s)
                self.assertNotIn("躺在床上起不來", s)

    def test_overheard_story_about_the_listener_says_so(self):
        w = new_world(5, "peddler")
        a, b, c = [i for i, n in w.npcs.items() if n["status"] == "normal"][:3]
        f = self._fact(w, "ill", {"who": b})
        line = speech.overheard(w, "甲", "乙", f, a, b)
        self.assertIn("對方", line)
        f2 = self._fact(w, "ill", {"who": c})
        self.assertNotIn("對方", speech.overheard(w, "甲", "乙", f2, a, b))

    def test_dawn_digest_extra_line_has_content(self):
        w = new_world(5, "peddler")
        ids = [i for i, n in w.npcs.items() if n["status"] == "normal"][:4]
        stories = []
        for i in ids:
            f = self._fact(w, "ill", {"who": i})
            stories.append((speech.story_key(f), [f], 0))
        out = speech.dawn_digest(w, stories, limit=2)
        self.assertEqual(len(out), 3)
        self.assertIn("的事", out[-1])
        self.assertNotIn("零零碎碎", out[-1])

    def test_wait_indoors_is_not_under_the_eaves(self):
        from rpg import scenery
        from rpg.content.locations import INDOOR

        w = new_world(5, "peddler")
        for loc in ("tavern", "street"):
            st = dict(scenery.state(w, loc), crowd=scenery.FEW)
            texts = scenery.choose(P.WAIT_TEXT, st)
            self.assertEqual(any("簷下" in t or "石階" in t for t in texts), loc not in INDOOR)

    def test_newcomer_introduces_himself_in_his_own_words(self):
        from rpg.content.npcs import DRIFTER_SELF

        w = new_world(5, "peddler")
        nid = next(i for i, n in w.npcs.items() if n["status"] == "normal")
        f = self._fact(w, "arrival", {"who": nid}, {"role": "來路不明的漢子"})
        for _ in range(4):
            s = speech.spoken(w, f, speaker=nid, owner=nid)
            self.assertNotIn("來路不明", s)
            self.assertIn(DRIFTER_SELF["來路不明的漢子"], s)


class FeudTests(unittest.TestCase):
    def test_feud_signal_says_why_and_fading_has_a_sequel(self):
        w = new_world(5, "peddler")
        a, b, k = [i for i, n in w.npcs.items() if n["status"] == "normal"][:3]
        src = w.add_fact("fight", {"who": a, "target": b, "victim": b}, importance=3, known_by=[k], log=False)
        w.npcs[b]["blame"][a] = 80
        w.npcs[b].setdefault("blame_src", {})[a] = src
        w.adjust_opinion(b, a, -80)
        bonds.update_arcs(w)
        arc = bonds.arcs(w)[f"feud:{min(a, b)}:{max(a, b)}"]
        sig = w.facts[arc["signal"]]
        self.assertEqual(sig["data"]["over"], "動過手之後")
        self.assertNotIn("遲早要出事", T.fact_text(w, sig))
        w.npcs[b]["blame"].pop(a)                  # 怨氣淡了（sim 每天消退，到底就拿掉）
        bonds.update_arcs(w)
        eased = [f for f in w.facts.values() if f["type"] == "tension" and f["data"].get("arc") == "feud_eased"]
        self.assertEqual(len(eased), 1)
        self.assertIn(k, [i for i in w.npcs if eased[0]["id"] in w.npcs[i]["knows"]])
        self.assertEqual(speech.story_key(eased[0]), speech.story_key(sig))


    def test_same_grudge_from_one_event_spreads_as_one_signal(self):
        w = new_world(5, "peddler")
        x, v, c1, c2, k = [i for i, n in w.npcs.items() if n["status"] == "normal"][:5]
        src = w.add_fact("accusation", {"accuser": k, "accused": x, "victim": v}, importance=3, known_by=[k], log=False)
        for nid in (v, c1, c2):                     # 同一次指認，三個人各自記恨同一個人
            w.npcs[nid]["blame"][x] = 80
            w.npcs[nid].setdefault("blame_src", {})[x] = src
            w.adjust_opinion(nid, x, -80)
        bonds.update_arcs(w)
        sigs = [f for f in w.facts.values() if f["type"] == "tension" and f["data"].get("arc") == "feud"]
        self.assertEqual(len(sigs), 1)
        self.assertEqual((sigs[0]["roles"]["a"], sigs[0]["roles"]["b"]), (x, v))
        self.assertIn("那一邊的人", T.fact_text(w, sigs[0]))
        self.assertEqual({a["signal"] for a in bonds.arcs(w).values() if a["kind"] == "feud"}, {sigs[0]["id"]})
        for nid in (v, c1, c2):                     # 各人的記恨照舊各自算
            self.assertEqual(w.npcs[nid]["blame"][x], 80)
        w.npcs[v]["blame"].pop(x)
        bonds.update_arcs(w)                        # 只淡了一對：還不算淡
        eased = lambda: [f for f in w.facts.values() if f["data"].get("arc") == "feud_eased"]
        self.assertEqual(eased(), [])
        for nid in (c1, c2):
            w.npcs[nid]["blame"].pop(x)
        bonds.update_arcs(w)
        self.assertEqual(len(eased()), 1)


class Round9Tests(unittest.TestCase):
    """第九輪蒙眼試玩：自己講自己的事所有路一套說法；按推薦路線那一步暮鼓也照走到的地方算。"""

    def _fact(self, w, t, roles, data=None):
        return w.facts[w.add_fact(t, roles, data=data or {}, importance=2, log=False)]

    def test_self_story_same_wording_on_every_path(self):
        w = new_world(5, "peddler")
        nid, other = [i for i, n in w.npcs.items() if n["status"] == "normal"][:2]
        ill = self._fact(w, "ill", {"who": nid})
        arr = self._fact(w, "arrival", {"who": nid}, {"role": "來路不明的漢子"})
        w.npcs[nid]["bedridden"] = False
        for cond in ("ill", "healthy"):
            w.npcs[nid]["condition"] = cond
            for line in (T.fact_text(w, ill, speaker=nid, listener=other),
                         speech.overheard(w, "甲", "乙", ill, nid, other)):
                self.assertNotIn("病倒了", line)
        for line in (T.fact_text(w, arr, speaker=nid, listener=other), speech.overheard(w, "甲", "乙", arr, nid, other)):
            self.assertNotIn("來路不明", line)
        w.npcs[nid]["bedridden"] = True
        self.assertIn("病倒了", T.fact_text(w, ill, speaker=nid, listener=other))

    def test_route_button_toward_inn_is_not_told_to_go_to_inn(self):
        from rpg import routes, townmap
        from rpg.world import TICKS_PER_DAY, TICKS_PER_PERIOD

        checked = 0
        for seed in range(1, 12):
            for start in townmap.neighbors(new_world(seed, "peddler"), "inn"):
                w = new_world(seed, "peddler")
                w.player["money"], w.player["location"] = 200, start
                way = night.route_gates(w, start, "inn")
                if not (way and way[0]) or not routes.plan_for(w, "goto:inn"):
                    continue
                w.clock = w.clock // TICKS_PER_DAY * TICKS_PER_DAY + 5 * TICKS_PER_PERIOD - 3
                w.feed = []
                P.perform(w, "goto:inn")
                self.assertFalse([b["text"] for b in w.feed if "去孫記客棧要過" in b["text"]])
                checked += 1
        self.assertGreater(checked, 0)


if __name__ == "__main__":
    unittest.main()
