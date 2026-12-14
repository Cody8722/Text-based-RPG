"""偷了你錢的人見到你：平常不提（不會順口說「是我拿的」），偶爾當面招認——招認了就算玩家知道了。

2026-12-14 試玩：睡在廟裡被偷，隔天偷錢的人一見面就說「你丟的那 10 文是我拿的」，
可是見聞錄、跟捕頭指認的名單都不知道是他。說出口的話要算數，不說的話就不能漏。
"""

import unittest

from support import new_world

from rpg import dialogue, speech, view
from rpg import player as player_mod


def bring(w, nid, opinion=0):
    n = w.npcs[nid]
    n["status"] = "normal"
    n["location"] = w.player["location"]
    n["opinions"]["player"] = opinion
    w.pending = None


def speeches(beats):
    return [b["text"] for b in beats if b["kind"] == "speech"]


def robbed_by(w, thief, amount=10):
    fid = w.add_fact("theft", {"thief": thief, "victim": "player"}, place="temple", data={"amount": amount},
                     secrecy="secret", importance=3, known_by=[thief], log=False)
    rep = w.add_fact("theft_report", {"victim": "player"}, place="temple", data={"amount": amount, "crime": fid},
                     importance=3, known_by=["player", thief], log=False)
    return fid, rep


def accuse_targets(w):
    bring(w, "zhao", opinion=20)
    player_mod.perform(w, "talk:zhao")
    ids = [a["id"] for a in dialogue.talk_actions(w, "zhao") if a["id"].startswith("accuse:")]
    player_mod.perform(w, "end_talk")
    return {i.split(":")[2] for i in ids}


class ConfessTests(unittest.TestCase):
    def test_thief_never_blurts_it_out_by_chance(self):
        """沒招認（擲骰沒中）時，偷錢的人見面提起的話裡不能有自己下手的事。"""
        for seed in range(12):
            w = new_world(seed, "drifter")
            thief = "banxian"
            fid, _ = robbed_by(w, thief)
            w.flags["_confess"] = [fid]           # 已經擲過、沒招認
            bring(w, thief, opinion=10)
            lines = speeches(player_mod.perform(w, "talk:" + thief))
            self.assertFalse(any("是我拿的" in t or "我順走" in t for t in lines), f"seed {seed}: {lines}")
            self.assertNotIn(fid, w.player["knows"])

    def test_confession_is_learned_and_can_be_accused(self):
        """招認了：玩家知道是他（來源是他本人），見聞錄有這一條，跟捕頭指認的名單裡有他。"""
        hits = 0
        for seed in range(80):
            w = new_world(seed, "drifter")
            thief = "banxian"
            w.npcs[thief]["traits"]["honesty"] = 10
            w.npcs[thief]["traits"]["kind"] = 10
            fid, _ = robbed_by(w, thief)
            bring(w, thief, opinion=60)
            lines = speeches(player_mod.perform(w, "talk:" + thief))
            player_mod.perform(w, "end_talk")
            said = any(t.startswith(w.name(thief)) and "是我" in t for t in lines)
            if fid not in w.player["knows"]:
                continue
            hits += 1
            self.assertEqual(w.player["knows"][fid]["src"], thief)
            self.assertTrue(said, f"{lines}")
            self.assertIn(fid, w.flags["_confess"])
            j = view.journal(w)
            self.assertTrue(any(w.name(thief) in e["text"] for e in j), j)
            self.assertIn(thief, accuse_targets(w))
        self.assertGreater(hits, 0, "老實心軟的人 80 局裡至少要有人招認")

    def test_rolls_once_per_theft_and_is_logged(self):
        w = new_world(3, "drifter")
        thief = "banxian"
        fid, _ = robbed_by(w, thief)
        for _ in range(4):
            bring(w, thief)
            player_mod.perform(w, "talk:" + thief)
            player_mod.perform(w, "end_talk")
        log = [r for r in w.flags.get("_roll_log", []) if r["tag"] == "confess"]
        self.assertEqual(len(log), 1, log)
        self.assertGreaterEqual(log[0]["pct"], 3)
        self.assertLessEqual(log[0]["pct"], 97)

    def test_deed_remark_skips_own_harm(self):
        w = new_world(4, "drifter")
        thief = "banxian"
        fid, _ = robbed_by(w, thief)
        w.npcs[thief]["traits"]["gossip"] = 10
        w.player["met"].append(thief)
        for _ in range(5):
            line = speech.deed_remark(w, thief)
            self.assertTrue(line is None or "是我" not in line, line)


if __name__ == "__main__":
    unittest.main()
