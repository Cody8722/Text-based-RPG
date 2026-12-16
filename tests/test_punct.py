"""事實的內容不帶句尾標點（第六輪試玩 8：見聞錄出現「。。」）。

一件事的內容（事實 data 裡的 text）只寫內容，句號由說出口、寫進見聞錄的那一層加。
鎮外衝擊結束那幾句以前自己帶了句號，跟加句號的那一層疊成「。。」。
"""

import unittest

import support  # noqa: F401

from rpg import market, speech, view
from rpg.content import text as T
from rpg.world import new_world


class BareTextTests(unittest.TestCase):
    def test_event_texts_have_no_end_mark(self):
        texts = [t for sh in market.SHOCKS.values() for t in (sh["start"], sh["end"])]
        texts += list(T.OUTSIDE_NEWS) + list(T.NEED_TEXT.values())
        for t in texts:
            self.assertEqual(t, T.bare(t), t)

    def test_shock_end_reads_with_one_stop(self):
        w = new_world(42, "peddler")
        for kind, sh in market.SHOCKS.items():
            fid = market.announce(w, sh["end"], kind, start=False)
            self.assertFalse(w.facts[fid]["data"]["text"].endswith("。"))
            self.assertNotIn("。。", T.fact_text(w, w.facts[fid]))
        for e in view.journal(w):
            self.assertNotIn("。。", e["text"])

    def test_old_save_text_with_stop_still_reads_once(self):
        """舊存檔裡的事實內容可能自己帶著句號：讀的時候照樣只留一個。"""
        w = new_world(42, "peddler")
        fid = w.add_fact("news", {}, data={"text": "鏢隊一早上了路，客棧空了下來。"}, known_by=["player"])
        self.assertEqual(T.fact_text(w, w.facts[fid]).count("。"), 1)
        self.assertFalse(speech.spoken(w, w.facts[fid]).endswith("。"))
        self.assertNotIn("。。", [e for e in view.journal(w) if e["key"] == fid][0]["text"])


if __name__ == "__main__":
    unittest.main()
