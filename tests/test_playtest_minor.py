"""2026-12-14 試玩回饋（PR 13～17 合併後）的輕微項目：

- 見聞錄：同一個人丟錢的事（報失、有人指認、結案、走樣的版本）並排成一組；
  一條的 key 不會因為後來才聽到更早的事而改變，做過的記號用 API 回讀得到。
- 世界種子：每個回應的 game 欄位都帶著（刻意不放進 view，見 test_view_hiding）。
- 入夜還在自己店裡、正要歇下的人：肯說兩句，但話不多就送客；白天照常。
"""

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from support import new_world

from rpg import dialogue, sim, view
from rpg import player as player_mod
from rpg.game import Game
from rpg.narrator import Narrator
from rpg.server import make_handler
from rpg.world import TICKS_PER_DAY, TICKS_PER_PERIOD


def by_key(journal, key):
    return next((e for e in journal if e["key"] == key), None)


def entry_with(w, fid):
    for e in view.journal(w):
        if fid in (view._journal_entry_facts(w, e["key"]) or []):
            return e
    raise AssertionError(fid)


class LossMatterGroupingTests(unittest.TestCase):
    def setUp(self):
        self.w = w = new_world(5, "peddler")
        # 孫掌櫃在客棧丟了錢；之後有人在別的地方指認、又有人說是另一個人；另外老王也丟了錢
        self.report = w.add_fact("theft_report", {"victim": "sun"}, place="inn", data={"amount": 40, "crime": None})
        self.acc1 = w.add_fact("accusation", {"accuser": "chenbo", "accused": "feng", "victim": "sun"},
                               place="market", data={"speculation": True}, truth=False, log=False)
        self.acc2 = w.add_fact("accusation", {"accuser": "liu6", "accused": "zhou", "victim": "sun"},
                               place="tavern", data={"speculation": True}, truth=False, log=False)
        self.other = w.add_fact("theft_report", {"victim": "wang"}, place="tavern", data={"amount": 40, "crime": None})
        for f in (self.report, self.acc1, self.acc2, self.other):
            w.learn("player", f, "town")

    def test_tellings_about_the_same_loss_sit_together(self):
        a, b, c = (entry_with(self.w, f) for f in (self.report, self.acc1, self.acc2))
        self.assertIsNotNone(a["group"])
        self.assertEqual({a["group"], b["group"], c["group"]}, {a["group"]},
                         "the report and both accusations are about the same person's lost money")
        self.assertNotEqual(entry_with(self.w, self.other)["group"], a["group"], "someone else's loss is another matter")

    def test_grouping_reads_nothing_hidden(self):
        before = [(e["key"], e["group"]) for e in view.journal(self.w)]
        for f in self.w.facts.values():
            f["rumor_of"] = None
            f["data"].pop("crime", None)
            f["truth"] = True
        self.assertEqual(before, [(e["key"], e["group"]) for e in view.journal(self.w)])


class StableKeyTests(unittest.TestCase):
    def test_hearing_an_older_part_later_keeps_the_key_and_the_mark(self):
        w = new_world(5, "peddler")
        later = w.add_fact("theft", {"thief": "xiaohu", "victim": "wang"}, place="tavern", data={"amount": 9})
        w.learn("player", later, "town")
        key = entry_with(w, later)["key"]
        view.mark_journal(w, key, pin=True, mark="doubt")
        # 之後才聽到同一個人更早的事：故事的順序變了
        older = w.add_fact("caught_stealing", {"thief": "xiaohu", "victim": "tie"}, place="dojo")
        w.facts[older]["day"] = w.facts[later]["day"] - 3
        w.learn("player", older, "town")
        e = by_key(view.journal(w), key)
        self.assertIsNotNone(e, "the entry keeps the key the player already has")
        self.assertEqual((e["pin"], e["mark"]), (True, "doubt"))
        view.mark_journal(w, key, mark="believe")   # 拿舊 key 改記號也找得到
        self.assertEqual(by_key(view.journal(w), key)["mark"], "believe")


class HttpTests(unittest.TestCase):
    def setUp(self):
        self.game = Game(save_dir=tempfile.mkdtemp(), narrator=Narrator(mode="off"))
        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), make_handler(self.game, debug=False))
        self.base = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def tearDown(self):
        self.httpd.shutdown()
        self.httpd.server_close()

    def req(self, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        r = urllib.request.Request(self.base + path, data=data, headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(r, timeout=10) as resp:
                return resp.status, json.loads(resp.read())
        except urllib.error.HTTPError as e:
            return e.code, json.loads(e.read() or b"{}")

    def test_marks_read_back_and_seed_comes_with_every_response(self):
        code, bg = self.req("/api/backgrounds")
        code, r = self.req("/api/new", {"background": bg["choices"][0]["key"], "seed": 4321})
        self.assertEqual(r["game"]["seed"], 4321)
        for i in range(40):
            if len(r["view"]["journal"]) >= 3:
                break
            acts = [a for a in r["view"]["actions"] if a.get("hint") != "info"]
            code, r = self.req("/api/act", {"id": acts[(i * 5) % len(acts)]["id"]})
            self.assertEqual(code, 200, r)
            self.assertEqual(r["game"]["seed"], 4321)
        keys = [e["key"] for e in r["view"]["journal"][:3]]
        self.assertTrue(keys)
        self.req("/api/journal", {"key": keys[0], "pin": True})
        self.req("/api/journal", {"key": keys[-1], "mark": "doubt"})
        code, v = self.req("/api/view")
        self.assertEqual(v["game"]["seed"], 4321)
        j = v["view"]["journal"]
        self.assertTrue(by_key(j, keys[0])["pin"])
        self.assertEqual(by_key(j, keys[-1])["mark"], "doubt")
        self.assertNotIn("seed", v["view"], "the seed stays outside the player's view of the world")


def at(w, loc, period):
    w.clock = (w.day - 1) * TICKS_PER_DAY + period * TICKS_PER_PERIOD
    sim.place_npcs(w)
    w.player["location"] = loc
    w.player["talking_to"] = None
    w.pending = None


class LateTalkTests(unittest.TestCase):
    def _night_with_bai(self, period=4):
        for seed in range(1, 30):
            w = new_world(seed, "peddler")
            w.pending = None
            at(w, "pharmacy", period)
            if "bai" in w.present_npcs("pharmacy") and player_mod.closed_up(w, "bai") \
                    and not player_mod.asleep(w, "bai"):
                return w
        self.skipTest("no seed puts the doctor at home in the evening")

    def test_someone_about_to_turn_in_says_so_and_keeps_it_short(self):
        w = self._night_with_bai()
        before = w.opinion("bai", "player")
        w.feed = []
        player_mod.perform(w, "talk:bai")
        said = " ".join(b["text"] for b in w.feed)
        self.assertTrue(any(line in said for line in dialogue.LATE_GREET), said)
        for _ in range(dialogue.LATE_TURNS):
            self.assertEqual(w.player["talking_to"], "bai")
            acts = [a["id"] for a in player_mod.available_actions(w)]
            pick = next(a for a in acts if a.startswith(("chat", "ask_news", "ask_self")))
            w.feed = []
            player_mod.perform(w, pick)
        self.assertIsNone(w.player["talking_to"], "the talk ends after a couple of exchanges")
        closing = " ".join(b["text"] for b in w.feed)
        self.assertTrue(any(c.format(n=w.name("bai"))[:4] in closing for c in dialogue.LATE_CLOSE), closing)
        self.assertGreaterEqual(w.opinion("bai", "player"), before - 1, "it is the hour, not the player's fault")

    def test_daytime_talk_is_unchanged(self):
        for seed in range(1, 30):
            w = new_world(seed, "peddler")
            w.pending = None
            at(w, "pharmacy", 1)
            if "bai" in w.present_npcs("pharmacy"):
                break
        else:
            self.skipTest("doctor not in")
        self.assertFalse(player_mod.closed_up(w, "bai"))
        player_mod.perform(w, "talk:bai")
        for _ in range(dialogue.LATE_TURNS + 1):
            if w.player["talking_to"] != "bai":
                break
            acts = [a["id"] for a in player_mod.available_actions(w)]
            player_mod.perform(w, next(a for a in acts if a.startswith("chat")))
        self.assertFalse(any(line in " ".join(b["text"] for b in w.feed) for line in dialogue.LATE_CLOSE))


if __name__ == "__main__":
    unittest.main()
