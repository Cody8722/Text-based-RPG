"""目擊簿（rpg/sightings.py，線人第一支）：只記錄、不改世界；同種子同輸入一定一樣；不在場、睡著的不算看見；
舊鎮不記；前端拿不到。"""

import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))

from rpg import player as P, sightings, sim, view  # noqa: E402
from rpg.world import World  # noqa: E402
from test_reproducibility import scripted  # noqa: E402


def hash_without_sightings(w) -> str:
    c = w.clone()
    c.flags.pop("_sightings", None)
    return c.state_hash()[:16]


class SightingsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # 一邊跑一邊對照：每一筆記下的時候，名單上的人真的在那裡、看見走過的人真的醒著待在那裡
        cls.bad = []
        orig_record, orig_pass = sightings.record, sightings.passing

        def record(w):
            orig_record(w)
            if not sightings.active(w):
                return
            slot = w.flags["_sightings"]["days"][str(w.day)][str(w.period)]
            for place, ids in slot["at"].items():
                for i in ids:
                    loc = w.player["location"] if i == "player" else w.npcs[i]["location"]
                    if loc != place:
                        cls.bad.append(("at", w.day, w.period, place, i, loc))

        cls.there = set()     # 每次有人走過時，真的醒著待在那裡的人

        def passing(w, who, place):
            for e in sightings._awake_here(w, place, exclude=who):
                loc = w.player["location"] if e == "player" else w.npcs[e]["location"]
                awake = not w.player.get("sleeping") if e == "player" else not P.asleep(w, e)
                if loc == place and awake:
                    cls.there.add((w.day, w.period, place, who, e))
            orig_pass(w, who, place)

        sightings.record, sightings.passing = record, passing
        try:
            cls.w = scripted()
        finally:
            sightings.record, sightings.passing = orig_record, orig_pass

    def test_records_every_period(self):
        ds = sightings.days(self.w)
        self.assertTrue(ds, "有地圖的局要有目擊簿")
        for d in ds[1:-1]:
            for p in range(6):
                self.assertIn(str(p), self.w.flags["_sightings"]["days"][str(d)], f"第 {d} 日時辰 {p} 沒記到")

    def test_only_people_really_there(self):
        """不在場的人不能被記成看見（CLAUDE.md）：每一筆在場名單、每個看見走過的人，記下那一刻真的在那裡、醒著。"""
        self.assertEqual(self.bad, [])
        for d, per, slot in sightings._slots(self.w):
            for place, who, eyes in slot.get("pass", ()):
                for e in eyes:
                    self.assertIn((d, per, place, who, e), self.there)

    def test_someone_was_seen_passing(self):
        rows = [r for d in self.w.flags["_sightings"]["days"].values() for s in d.values() for r in s.get("pass", [])]
        self.assertTrue(rows, "腳本跑了 200 步，總該有人從誰面前走過")
        for place, who, eyes in rows:
            self.assertNotIn(who, eyes)
            self.assertEqual(eyes, sorted(set(eyes), key=eyes.index))

    def test_sleepers_neither_see_nor_are_seen(self):
        # 造一個深夜：拿一個人，放回他的床上，他就睡著了
        w = scripted(steps=40)
        w.pending = None
        nid = next(i for i in sorted(w.npcs) if w.npcs[i]["status"] == "normal" and sim.bed(w.npcs[i]) == w.npcs[i]["home"]
                   and w.npcs[i]["home"] not in P.NIGHT_VENUES)
        other = next(i for i in sorted(w.npcs) if i != nid and w.npcs[i]["status"] == "normal")
        from rpg.world import TICKS_PER_DAY, TICKS_PER_PERIOD

        w.clock = (w.day - 1) * TICKS_PER_DAY + P.DEEP_NIGHT * TICKS_PER_PERIOD
        w.npcs[nid]["location"] = sim.bed(w.npcs[nid])
        w.npcs[other]["location"] = sim.bed(w.npcs[nid])
        self.assertTrue(P.asleep(w, nid))
        if P.asleep(w, other):
            w.npcs[other]["home"] = "__elsewhere__"
        w.flags.pop("_sightings", None)
        sightings.record(w)
        self.assertNotIn(other, sightings.book(w, nid), "睡著的人看不見別人")
        self.assertNotIn(nid, sightings.book(w, other), "屋裡睡著的人不算被看見")

    def test_book_counts_add_up(self):
        for who in ["player", *sorted(self.w.npcs)[:6]]:
            for seen, e in sightings.book(self.w, who).items():
                self.assertNotEqual(seen, who)
                self.assertEqual(sum(e["places"].values()), e["n"])
                self.assertNotIn(seen, e["with"])
                self.assertNotIn(who, e["with"])

    def test_recording_does_not_change_the_world(self):
        """拿掉記錄（record、passing 換成什麼都不做），世界走向一模一樣：GOLDEN 只是因為多存了這張表才變。
        跟人打聽下落（informant）、熟人沿路問人找你（seek）、鄰居看出誰家急（hardship.notice）會讀這本簿子、會擲骰，
        那是另一回事：兩邊都先把這幾個讀簿子的地方拿掉再比。"""
        from rpg import hardship, informant, seek

        orig_record, orig_pass, orig_talk = sightings.record, sightings.passing, informant.talk_actions
        orig_seek, orig_notice = seek.tick, hardship.notice
        informant.talk_actions = lambda w, nid, people: []
        seek.tick = lambda w: None
        hardship.notice = lambda w: None
        try:
            full = scripted()
            sightings.record = lambda w: None
            sightings.passing = lambda w, who, place: None
            bare = scripted()
        finally:
            sightings.record, sightings.passing, informant.talk_actions = orig_record, orig_pass, orig_talk
            seek.tick, hardship.notice = orig_seek, orig_notice
        self.assertNotIn("_sightings", bare.flags)
        self.assertEqual(bare.state_hash()[:16], hash_without_sightings(full))

    def test_same_seed_same_book(self):
        again = scripted()
        self.assertEqual(again.flags["_sightings"], self.w.flags["_sightings"])

    def test_survives_save_and_load(self):
        a = scripted(steps=80)
        b = World.from_dict(json.loads(json.dumps(a.to_dict())), text=a.text_to_dict())
        sim.advance(a, 40)
        sim.advance(b, 40)
        self.assertEqual(a.flags["_sightings"], b.flags["_sightings"])

    def test_old_town_records_nothing(self):
        w = scripted(steps=60, map_version=0)
        self.assertNotIn("_sightings", w.flags)

    def test_old_save_starts_lazily(self):
        a = scripted(steps=60)
        d = a.to_dict()
        d["flags"].pop("_sightings")
        b = World.from_dict(d, text=a.text_to_dict())
        sim.advance(b, 12)
        self.assertTrue(sightings.days(b))

    def test_keeps_only_recent_days(self):
        w = scripted(steps=10)
        sim.advance(w, 6 * 6 * (sightings.KEEP_DAYS + 5))
        ds = sightings.days(w)
        self.assertLessEqual(len(ds), sightings.KEEP_DAYS)
        self.assertEqual(ds[-1], w.day)

    def test_player_view_has_no_sightings(self):
        out = json.dumps(view.build(self.w), ensure_ascii=False)
        self.assertNotIn("_sightings", out)
        self.assertNotIn('"zz"', out)

    def test_log_prints(self):
        lines = sightings.coverage_lines(self.w)
        self.assertIn("時辰覆蓋", lines[0])
        self.assertGreater(len(lines), 5)
        nid = max(sightings.coverage(self.w).items(), key=lambda kv: kv[1]["times"])[0]
        book = sightings.book_lines(self.w, nid)
        self.assertIn("目擊簿", book[0])
        self.assertTrue(any("次；最後" in ln for ln in book[1:]))


if __name__ == "__main__":
    unittest.main()
