"""珠串第 3 支前半：熟人有急事沿路問人找你（seek.py）、家裡的難處傳得出來（hardship.py）。

守住：
- 不挪人：熟人不在你身邊就不會開口，bonds 不再改他的所在地。
- 急的事才出門找；不急的、自己病著的不出門。出門以後往打聽到的地方（或人多的地方）走，入夜就回去。
- 被問過的人碰上你，擲骰說「某某在找你」；找你的人就在這裡就不轉告。
- 沒有熟人、沒有急事時一次骰也不擲。
- 家人、要好的朋友提急難處的份量照急的程度加；外人不加。鄰居只在很急的時候擲、每件每人一次，看出來了才知道（來源 notice）。
"""

from __future__ import annotations

import inspect
import unittest

from support import new_world
from test_bonds import befriend, townsfolk

from rpg import behaviors, bonds, hardship, seek, sim


def _friend_with(w, seed, ftype, roles_key, **extra):
    nid = townsfolk(w, 1, seed)[0]
    befriend(w, [nid], talks=26, days=7, op=60)
    n = w.npcs[nid]
    n["status"], n["condition"], n["health"] = "normal", "healthy", 90
    n.pop("bedridden", None)
    n["money"] = 5
    fid = w.add_fact(ftype, {roles_key: nid, **extra}, place=n.get("location") or "street", importance=3, known_by=[nid])
    return nid, fid


class NoTeleportTests(unittest.TestCase):
    def test_bonds_never_moves_a_friend_to_you(self):
        src = inspect.getsource(bonds)
        self.assertNotIn('["location"] = loc', src)
        w = new_world(71, "drifter")
        w.player["location"] = "market"
        nid, _ = _friend_with(w, 71, "fight", "victim", attacker="liu6")
        w.npcs[nid]["location"] = "dock"
        for _ in range(60):
            bonds.seek_player(w)
        self.assertIsNone(w.pending)
        self.assertEqual(w.npcs[nid]["location"], "dock")


class SeekTests(unittest.TestCase):
    def _run(self, w, nid, periods=40):
        hits = []
        for _ in range(periods):
            w.clock += 1
            if w.period not in seek.DAY_PERIODS:
                continue
            seek.tick(w)
            if seek.seeking(w, nid):
                hits.append(seek.where(w, nid, w.period))
        return hits

    def test_urgent_trouble_sends_them_out_and_they_go_somewhere(self):
        went = 0
        for seed in range(80, 92):
            w = new_world(seed, "drifter")
            w.player["location"] = "dock"
            nid, _ = _friend_with(w, seed, "debt_threat", "debtor", lender="qian")
            w.npcs[nid]["location"] = "market"
            sim.place_npcs(w)
            spots = self._run(w, nid, periods=6 * 20)
            if spots:
                went += 1
                for s in spots:
                    self.assertIsNotNone(s)
            gos = [e for e in w.flags.get("_seek_log", []) if e["kind"] == "go"]
            self.assertTrue(all(seek.urgent(e["what"]) for e in gos), gos)
        self.assertGreater(went, 0)

    def test_non_urgent_trouble_waits(self):
        w = new_world(93, "drifter")
        w.player["location"] = "dock"
        nid, _ = _friend_with(w, 93, "fight", "victim", attacker="liu6")
        w.npcs[nid]["location"] = "market"
        self._run(w, nid, periods=6 * 3)
        self.assertNotIn("_seek_log", w.flags)

    def test_sick_people_do_not_go_out(self):
        w = new_world(94, "drifter")
        w.player["location"] = "dock"
        nid, _ = _friend_with(w, 94, "debt_threat", "debtor", lender="qian")
        w.npcs[nid]["condition"] = "injured"
        self._run(w, nid, periods=6 * 3)
        self.assertFalse(any(e["kind"] == "go" for e in w.flags.get("_seek_log", [])))

    def test_nobody_to_seek_means_no_rolls(self):
        w = new_world(95, "drifter")
        w.player["met"] = []
        rng = w.rng.getstate()
        for _ in range(12):
            w.clock += 1
            seek.tick(w)
            seek.tell_hook(w)
        self.assertEqual(w.rng.getstate(), rng)
        self.assertNotIn("_seek", w.flags)

    def test_seeker_goes_home_at_night(self):
        w = new_world(96, "drifter")
        nid, fid = _friend_with(w, 96, "debt_threat", "debtor", lender="qian")
        w.flags["_seek"] = {"on": {nid: {"fid": fid, "what": "debt_threat", "amount": 0, "day": w.day,
                                         "since": [w.day, 0], "target": "dock", "spent": 0, "missed": 0, "asked": 0,
                                         "lead": None}}, "told": {}}
        while w.period in seek.DAY_PERIODS:
            w.clock += 1
        seek.tick(w)
        self.assertIsNone(seek.seeking(w, nid))
        self.assertIsNone(seek.where(w, nid, w.period))


class ToldTests(unittest.TestCase):
    def test_someone_tells_you_who_is_looking(self):
        told = 0
        for seed in range(100, 130):
            w = new_world(seed, "drifter")
            w.player["location"] = "market"
            a, b = sorted(w.npcs)[:2]
            for x in (a, b):
                w.npcs[x]["status"] = "normal"
            w.npcs[a]["location"] = "market"
            w.npcs[b]["location"] = "dock"
            w.flags["_seek"] = {"on": {}, "told": {a: {"who": b, "day": w.day, "period": w.period, "what": "need:debt"}}}
            while w.period not in seek.DAY_PERIODS:
                w.clock += 1
            seek.tell_hook(w)
            self.assertNotIn(a, w.flags["_seek"]["told"])     # 擲過一次就算了
            if any("在找你" in x.get("text", "") or "下落" in x.get("text", "") or "到處問你" in x.get("text", "")
                   for x in w.feed):
                told += 1
        self.assertGreater(told, 3)

    def test_no_relay_when_the_seeker_is_right_here(self):
        w = new_world(131, "drifter")
        w.player["location"] = "market"
        a, b = sorted(w.npcs)[:2]
        for x in (a, b):
            w.npcs[x]["status"] = "normal"
            w.npcs[x]["location"] = "market"
        w.flags["_seek"] = {"on": {}, "told": {a: {"who": b, "day": w.day, "period": w.period, "what": "need:debt"}}}
        rng = w.rng.getstate()
        seek.tell_hook(w)
        self.assertEqual(w.rng.getstate(), rng)
        self.assertNotIn(a, w.flags["_seek"]["told"])


class HardshipTests(unittest.TestCase):
    def _needy(self, w, health):
        nid = next(i for i in sorted(w.npcs) if w.family_of(i))
        fam = sorted(w.family_of(nid))[0]
        n, pat = w.npcs[nid], w.npcs[fam]
        n["status"] = pat["status"] = "normal"
        n["money"] = 0
        pat["health"] = health
        n["needs"] = [{"type": "medicine", "amount": 30, "for": fam}]
        fid = w.add_fact("need", {"who": nid}, data={"text": "x", "need": "medicine"}, secrecy="private", importance=3,
                         known_by=[nid, fam])
        n["need_fact"] = {"need:medicine": fid}
        return nid, fam, fid

    def test_close_people_mention_it_more_when_it_is_urgent(self):
        w = new_world(140, "drifter")
        nid, fam, fid = self._needy(w, 30)
        f = w.facts[fid]
        self.assertEqual(hardship.urgency(w, nid, "medicine"), 2)
        self.assertEqual(hardship.urgency_weight(w, fam, f), 2 * hardship.SHARE_W)
        stranger = next(i for i in sorted(w.npcs) if i not in (nid, fam) and i not in w.family_of(nid)
                        and w.opinion(i, nid) < 55)
        self.assertEqual(hardship.urgency_weight(w, stranger, f), 0)
        self.assertEqual(hardship.urgency_weight(w, nid, f), 0)
        w.npcs[fam]["health"] = 70
        self.assertEqual(hardship.urgency_weight(w, fam, f), hardship.SHARE_W)
        w.npcs[nid]["money"] = 99
        self.assertEqual(hardship.urgency_weight(w, fam, f), 0)

    def test_neighbours_only_roll_when_it_is_very_urgent_and_once_each(self):
        w = new_world(141, "drifter")
        for n in w.npcs.values():
            n["needs"] = []
            n["need_fact"] = {}
        nid, fam, fid = self._needy(w, 70)          # 有難處但不到很急：不擲
        rng = w.rng.getstate()
        hardship.notice(w)
        self.assertEqual(w.rng.getstate(), rng)
        w.npcs[fam]["health"] = 30
        hardship.notice(w)
        first = [e for e in w.flags.get("_notice_log", [])]
        hardship.notice(w)
        again = w.flags.get("_notice_log", [])[len(first):]
        self.assertFalse({e["by"] for e in again} & {e["by"] for e in first})
        for e in first:
            if e["hit"]:
                self.assertEqual(w.npcs[e["by"]]["knows"][fid]["src"], "notice")
                self.assertTrue(w.npcs[e["by"]]["knows"][fid].get("open"), "自己看出來的：記成可以當閒話講")

    def _gossip_pair(self, w, fid, nid, fam):
        """挑兩個跟難處無關、彼此沒交情（好感 <30）的鎮民：一個講、一個聽。"""
        out = [i for i in sorted(w.npcs) if i not in (nid, fam) and w.npcs[i]["status"] == "normal"
               and fid not in w.npcs[i]["knows"]]
        a, b = out[0], out[1]
        w.npcs[a]["opinions"][b] = 0
        w.npcs[b]["opinions"][a] = 0
        w.npcs[a]["traits"]["gossip"] = 8           # 私事規則：嘴碎的人才會跟沒交情的人講（這條照舊）
        return a, b

    def test_noticed_hardship_is_gossip_but_a_confided_one_is_not(self):
        """鄰居自己看出來的難處，不受「好感 30 才說」的限制；當事人或家人私下說的照舊要交情（Cody 2026-12-27 選 A）。"""
        w = new_world(142, "drifter")
        nid, fam, fid = self._needy(w, 30)
        a, b = self._gossip_pair(w, fid, nid, fam)
        w.learn(a, fid, fam)                          # 家人私下說的
        self.assertNotIn(fid, dict(behaviors.shareable(w, a, b)))
        del w.npcs[a]["knows"][fid]
        w.learn(a, fid, "notice")
        w.npcs[a]["knows"][fid]["open"] = True        # 自己看出來的
        self.assertIn(fid, dict(behaviors.shareable(w, a, b)))

    def test_gossip_heard_stays_gossip_and_confidences_stay_confidences(self):
        """聽到的人能不能再傳，照來源：從看出來的人那裡當閒話聽來的，還是閒話；私下託付的轉了手也不會變成閒話。"""
        w = new_world(143, "drifter")
        nid, fam, fid = self._needy(w, 30)
        a, b = self._gossip_pair(w, fid, nid, fam)
        w.learn(a, fid, "notice")
        w.npcs[a]["knows"][fid]["open"] = True
        got = behaviors.tell(w, a, b, fid)
        self.assertTrue(w.npcs[b]["knows"][got].get("open"))
        c = next(i for i in sorted(w.npcs) if i not in (nid, fam, a, b) and w.npcs[i]["status"] == "normal"
                 and fid not in w.npcs[i]["knows"])
        w.npcs[c]["opinions"][fam] = 90
        w.npcs[fam]["opinions"][c] = 90
        w.learn(c, fid, fam)
        d = next(i for i in sorted(w.npcs) if i not in (nid, fam, a, b, c) and w.npcs[i]["status"] == "normal"
                 and fid not in w.npcs[i]["knows"])
        w.npcs[c]["opinions"][d] = 40
        got = behaviors.tell(w, c, d, fid)
        self.assertFalse(w.npcs[d]["knows"][got].get("open"))


if __name__ == "__main__":
    unittest.main()
