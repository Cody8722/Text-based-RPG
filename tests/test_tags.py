"""句子標籤（sim.beat 的 tag）：輸出層的結構化標籤，只給 playcheck 讀。

守住：標籤欄位是白名單；不送前端（玩家視角投影裡沒有）；不進存檔；不影響世界雜湊；
playcheck 改讀標籤的那幾項（N1 坊門與巡夜、T1 追查報的下一站、A3 昏倒），產生那些句子的地方都帶了標籤。"""

import json
import unittest

import support  # noqa: F401  （載入時擋保留種子）

from rpg import player as player_mod, sim, view
from rpg.world import new_world

from test_night import WardGateTests


class TagBasicsTests(unittest.TestCase):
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
