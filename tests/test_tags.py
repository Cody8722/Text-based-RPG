"""句子標籤（sim.beat 的 tag）：輸出層的結構化標籤，只給 playcheck 讀。

守住：標籤欄位是白名單；不送前端（玩家視角投影裡沒有）；不進存檔；不影響世界雜湊；
playcheck 改讀標籤的那幾項（N1 坊門與巡夜、T1 追查報的下一站、A3 昏倒），產生那些句子的地方都帶了標籤。
第二批：叫人名的函式、說話層的時間詞、場面開場與旁人反應、照條件挑的描寫、自由行動的結果，在產生那截文字時自己記下，
sim.beat 收進標籤（rpg/tags.py）。"""

import json
import unittest

import support  # noqa: F401  （載入時擋保留種子）

from rpg import player as player_mod, sim, view
from rpg.world import new_world

from test_night import WardGateTests


class TagBasicsTests(unittest.TestCase):
    def test_when_word_belongs_to_one_beat(self):
        """時間詞收進那一句就用掉：同一步後面的旁白碰巧也有「今天」，不算那件事的時間詞（playcheck R5 誤報）。"""
        from rpg import tags
        w = new_world(3, "scholar")
        tags.reset(w)
        tags.note(w, "今天", whens=["今天", "f1"])
        sim.beat(w, "speech", "「今天有人在市集丟了錢。」")
        self.assertEqual(w.feed[-1]["tag"]["whens"], [["今天", "f1"]])
        sim.beat(w, "system", "一夜沒睡，只是今天身子緩不過來。")
        self.assertNotIn("whens", w.feed[-1].get("tag") or {})

    def test_unused_when_word_expires_at_midnight(self):
        """挑了沒用上的時間詞，過了半夜就不算數（隔天清晨的旁白裡的「今天」不是那件事的）。"""
        from rpg import tags
        w = new_world(3, "scholar")
        tags.reset(w)
        tags.note(w, "今天", whens=["今天", "f1"], _day=w.day - 1)
        sim.beat(w, "system", "一夜沒睡，只是今天身子緩不過來。")
        self.assertNotIn("whens", w.feed[-1].get("tag") or {})

    def test_unknown_key_rejected(self):
        w = new_world(3, "scholar")
        with self.assertRaises(ValueError):
            sim.beat(w, "action", "測試", tag={"secret": 1})

    def test_not_in_view_or_save_or_hash(self):
        w = new_world(3, "scholar")
        h = w.state_hash()
        sim.beat(w, "action", "測試一句。", tag={"what": "test", "who": "zhao", "place": "inn"})
        self.assertEqual(w.state_hash(), h)
        v = view.build(w, list(w.feed))
        self.assertNotIn('"tag"', json.dumps(v, ensure_ascii=False))
        self.assertTrue(w.feed and all("tag" not in b for b in w.to_dict()["feed"]))   # 標籤不進存檔
        self.assertIn("tag", w.feed[-1])


class QuotedAfterColonTests(unittest.TestCase):
    def test_colon_then_quote_ends_with_the_quote(self):
        """「某某一搭：「……」話還沒說完，老何擠了過來：「……」」：第一段引號收起來之後又是旁白，
        老何那個名字不在別人的話裡（playcheck R2 曾把第二段話算成第一個人說的）。"""
        from rpg import tags

        text = "趙捕頭攔住你，鐵尺往你肩上一搭：「跟我走一趟吧。」話還沒說完，老何擠了過來：「這人我擔保。」"
        self.assertFalse(tags.quoted_at(text, text.index("老何")))
        self.assertTrue(tags.quoted_at(text, text.index("這人")))
        self.assertTrue(tags.quoted_at("街坊們說的都是同一件事：老何欠了錢", 13), "沒有引號的轉述照舊算別人說的")


class GateTagTests(WardGateTests.__base__):
    def setUp(self):
        self.w, self.here, self.q = WardGateTests.setup_gate(self)

    def tags(self):
        return [b.get("tag") or {} for b in self.w.feed]

    def test_gate_lines_tagged_night(self):
        w, q = self.w, self.q
        player_mod.perform(w, f"move:{q}")
        t = self.tags()[-1]
        self.assertEqual((t.get("what"), t.get("night"), t.get("goal")), ("gate_shut", True, q))
        player_mod.perform(w, "pend:leave")
        self.assertEqual(self.tags()[-1].get("what"), "gate_leave")
        self.assertTrue(self.tags()[-1].get("night"))
        player_mod.perform(w, f"move:{q}")
        player_mod.perform(w, "pend:plead")
        self.assertTrue(any(t.get("what") == "ward_plead" and t.get("night") for t in self.tags()))

    def test_collapse_tagged(self):
        w = self.w
        w.player["health"] = 0
        player_mod.check_collapse(w)
        self.assertTrue(any(t.get("what") == "collapse" for t in self.tags()))


class SourceTagTests(unittest.TestCase):
    """第二批：來源紀錄（tags.note）只收進「文字確實出現在片段裡」的那幾筆。"""

    def test_name_mention_recorded_with_position(self):
        from rpg.content import text as T

        w = new_world(3, "scholar")
        w.player["met"].append("zhao")
        call = T.seen_name(w, "zhao")
        sim.beat(w, "action", f"你看見{call}走了過去：「{call}在此。」")
        ms = w.feed[-1]["tag"]["mentions"]
        self.assertEqual([m["id"] for m in ms], ["zhao", "zhao"])
        self.assertEqual([m["quoted"] for m in ms], [False, True])
        self.assertEqual(ms[0]["at"], 3)

    def test_unused_fragment_not_collected(self):
        from rpg import tags

        w = new_world(3, "scholar")
        tags.note(w, "不會出現的零件", what="x")
        sim.beat(w, "action", "一句不相干的話。")
        self.assertNotIn("tag", w.feed[-1])

    def test_place_name_is_not_a_mention(self):
        from rpg import tags

        w = new_world(3, "scholar")
        tags.named(w, "wang", "老王", "name")
        sim.beat(w, "action", "你走進老王酒館。")
        self.assertNotIn("mentions", w.feed[-1].get("tag") or {})

    def test_when_word_tagged_with_fact(self):
        from rpg import speech

        w = new_world(3, "scholar")
        f = next(iter(w.facts.values()))
        word = speech.when_of(w, f)
        if word:
            sim.beat(w, "speech", f"「{word}出了件事。」")
            self.assertIn([word, f["id"]], w.feed[-1]["tag"]["whens"])

    def test_scenery_claims_recorded(self):
        from rpg import scenery

        w = new_world(3, "scholar")
        st = scenery.state(w, "street")
        st["crowd"] = scenery.PACKED
        line = scenery.first([scenery.when("街上人擠人。", lo=scenery.PACKED)], st)
        sim.beat(w, "ambient", line)
        at, cond, frag = w.feed[-1]["tag"]["claims"][0]
        self.assertEqual((at, cond["lo"], frag), ("street", scenery.PACKED, line))

    def test_free_action_outcome_tagged(self):
        w = new_world(3, "scholar")
        beats = player_mod.perform(w, "do", "嗯嗯嗯")
        self.assertTrue(any((b.get("tag") or {}).get("outcome") for b in beats))

    def test_tags_do_not_touch_world(self):
        a, b = new_world(5, "drifter"), new_world(5, "drifter")
        from rpg import tags

        for _ in range(6):
            player_mod.perform(a, "wait")
            player_mod.perform(b, "wait")
            tags.reset(b)
        self.assertEqual(a.state_hash(), b.state_hash())


if __name__ == "__main__":
    unittest.main()


class PlaycheckReadsTagsTests(unittest.TestCase):
    """playcheck 的 N1、T1 讀標籤：標籤對了就過、錯了就抓到，跟句子怎麼寫無關。"""

    def test_n1_flags_night_tag_after_dawn(self):
        from rpg import playcheck
        w = new_world(3, "scholar")
        run = playcheck.Run(0, "test", "test", 1)
        beats = [{"kind": "day", "text": "天亮了。"},
                 {"kind": "action", "text": "隨便一句話。", "tag": {"what": "curfew_fine", "night": True}}]
        playcheck._check_night_order(run, w, beats, "wait", None)
        self.assertTrue(run.viol["N1"])
        # 句子裡有「夜禁」字眼、但沒有夜裡的標籤（例如回想昨夜）：不再誤報
        run = playcheck.Run(0, "test", "test", 1)
        beats[1] = {"kind": "action", "text": "昨夜夜禁時的事，你還記得。"}
        playcheck._check_night_order(run, w, beats, "wait", None)
        self.assertFalse(run.viol["N1"])

    def test_t1_reads_reported_place(self):
        from rpg import playcheck, trails
        w = new_world(3, "scholar")
        here = next(x for x in ("inn", "tavern", "pharmacy", "dojo") if not trails.passed_by(w, x))
        state = {"_npc_seen": {"wang": [here, "market", "dock"]}}
        run = playcheck.Run(0, "test", "test", 1)
        beats = [{"kind": "action", "text": "（措辭不重要）", "tag": {"what": "trace_hit", "who": "wang", "place": "dock"}}]
        playcheck._check_trace(run, w, "trace:wang", beats, here, state)
        self.assertTrue(run.viol["T1"], "跳過了中間的市集")
        run = playcheck.Run(0, "test", "test", 1)
        beats[0]["tag"]["place"] = "market"
        playcheck._check_trace(run, w, "trace:wang", beats, here, state)
        self.assertFalse(run.viol["T1"])
