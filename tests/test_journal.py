"""見聞錄：同一件事的不同說法排在一起、玩家自己的記號（釘選、信或不信）。

記號只存在玩家腦中：不花時間、不擲骰、不改變世界裡任何其他東西，也不會讓畫面多出真假。"""

import copy
import json
import random
import unittest

from support import new_world, random_play

from rpg import player as player_mod
from rpg import view
from rpg.world import World


def by_key(journal, key):
    return next(e for e in journal if e["key"] == key)


class VersionGroupingTests(unittest.TestCase):
    def setUp(self):
        self.w = w = new_world(5, "peddler")
        # 一件事＋一個換了主角的走樣傳聞＋一件聽起來不一樣的事（被偷的人不同）
        self.orig = w.add_fact("theft", {"thief": "sun", "victim": "chenbo"}, place="tavern", data={"amount": 37},
                               importance=3)
        self.rumor = w.add_fact("theft", {"thief": "liu6", "victim": "chenbo"}, place="tavern", data={"amount": 37},
                                importance=3, truth=False, rumor_of=self.orig, log=False)
        self.other = w.add_fact("theft", {"thief": "qian", "victim": "wang"}, place="tavern", data={"amount": 37},
                                importance=3)
        for f in (self.orig, self.rumor, self.other):
            w.learn("player", f, "town")

    def _entry_with(self, fid):
        # 故事以最早那條為 key：找出包含這條事實的那一條
        from rpg import speech
        for facts in speech.stories_of(self.w, "player").values():
            if any(f["id"] == fid for f in facts):
                return by_key(view.journal(self.w), facts[0]["id"])
        raise AssertionError(fid)

    def test_versions_of_the_same_event_share_a_group(self):
        a, b, c = self._entry_with(self.orig), self._entry_with(self.rumor), self._entry_with(self.other)
        self.assertIsNotNone(a["group"])
        self.assertEqual(a["group"], b["group"], "two tellings of the same theft sit together")
        self.assertNotEqual(a["group"], c["group"], "a theft from someone else is a different event")

    def test_grouping_does_not_tell_which_version_is_true(self):
        j = view.journal(self.w)
        a, b = self._entry_with(self.orig), self._entry_with(self.rumor)
        self.assertEqual(set(a), set(b), "both versions carry exactly the same fields")
        dump = json.dumps(j, ensure_ascii=False)
        for word in ("truth", "rumor", "真的", "假的", "傳聞走樣"):
            self.assertNotIn(word, dump)

    def test_grouping_ignores_the_hidden_link(self):
        """分組只看聽得到的部分：把隱藏的 rumor_of 拿掉，分組結果一樣。"""
        before = [(e["key"], e["group"]) for e in view.journal(self.w)]
        for f in self.w.facts.values():
            f["rumor_of"] = None
        self.assertEqual(before, [(e["key"], e["group"]) for e in view.journal(self.w)])


class JournalMarkTests(unittest.TestCase):
    def setUp(self):
        self.w = new_world(8, "peddler")
        random_play(self.w, 50, random.Random(8), avoid=())   # 要玩到見聞錄有四條以上（雜貨攤多了藥鋤存貨後，40 步只剩三條）
        self.j = view.journal(self.w)
        self.assertGreater(len(self.j), 3)

    def test_pin_and_mark_show_up_only_as_the_players_marks(self):
        k0, k1 = self.j[0]["key"], self.j[1]["key"]
        view.mark_journal(self.w, k0, pin=True)
        view.mark_journal(self.w, k1, mark="doubt")
        j = view.journal(self.w)
        self.assertEqual((by_key(j, k0)["pin"], by_key(j, k0)["mark"]), (True, None))
        self.assertEqual((by_key(j, k1)["pin"], by_key(j, k1)["mark"]), (False, "doubt"))
        # 改主意、清掉
        view.mark_journal(self.w, k1, mark="believe")
        self.assertEqual(by_key(view.journal(self.w), k1)["mark"], "believe")
        view.mark_journal(self.w, k1, mark=None)
        view.mark_journal(self.w, k0, pin=False)
        j = view.journal(self.w)
        self.assertFalse(any(e["pin"] or e["mark"] for e in j))
        self.assertEqual(self.w.player["mind"]["journal"], {}, "nothing is left behind once cleared")

    def test_marking_changes_nothing_but_the_players_own_marks(self):
        before = copy.deepcopy(self.w.to_dict())
        view.mark_journal(self.w, self.j[0]["key"], pin=True, mark="believe")
        after = copy.deepcopy(self.w.to_dict())
        marks = after["player"]["mind"].pop("journal")
        before["player"]["mind"].pop("journal", None)
        self.assertEqual(before, after, "no time passes, no dice are rolled, nobody else learns anything")
        self.assertEqual(len(marks), 1)

    def test_marks_do_not_change_where_the_world_goes(self):
        a, b = new_world(13, "peddler"), new_world(13, "peddler")
        ra, rb = random.Random(2), random.Random(2)
        random_play(a, 20, ra, avoid=())
        random_play(b, 20, rb, avoid=())
        for e in view.journal(b)[:5]:
            view.mark_journal(b, e["key"], pin=True, mark="doubt")
        random_play(a, 30, ra, avoid=())
        random_play(b, 30, rb, avoid=())
        da, db = a.to_dict(), b.to_dict()
        da["player"]["mind"].pop("journal", None)
        db["player"]["mind"].pop("journal", None)
        self.assertEqual(da, db)

    def test_marks_are_saved_with_the_world(self):
        k = self.j[2]["key"]
        view.mark_journal(self.w, k, pin=True, mark="believe")
        w2 = World.from_dict(json.loads(json.dumps(self.w.to_dict(), ensure_ascii=False)))
        e = by_key(view.journal(w2), k)
        self.assertEqual((e["pin"], e["mark"]), (True, "believe"))

    def test_looking_at_the_journal_changes_nothing(self):
        before = json.dumps(self.w.to_dict(), sort_keys=True)
        view.journal(self.w)
        view.build(self.w, [])
        self.assertEqual(before, json.dumps(self.w.to_dict(), sort_keys=True))

    def test_rejects_marks_outside_the_closed_list(self):
        k = self.j[0]["key"]
        for bad in [dict(key="f999999"), dict(key=None), dict(key=["f1"]), dict(key=k, mark="true"),
                    dict(key=k, mark=1), dict(key=k, pin="yes"), dict(key="$where")]:
            with self.assertRaises(player_mod.ActionError, msg=bad):
                view.mark_journal(self.w, bad.pop("key"), **bad)
        self.assertNotIn("journal", self.w.player.get("mind", {}) or {}, "a rejected mark leaves nothing")

    def test_pinned_entries_survive_the_length_limit(self):
        old = self.j[-1]["key"]
        view.mark_journal(self.w, old, pin=True)
        j = view.journal(self.w, limit=2)
        self.assertIn(old, [e["key"] for e in j])
        self.assertEqual(len(j), 3)


if __name__ == "__main__":
    unittest.main()
