"""熬夜失手句跟這一趟的結果對得上（第七輪試玩）。

原本 market.effort 擲完失手骰就馬上說一句「好幾個走過的客人沒招呼到」，那時這一趟的客人還沒擲；
同一趟結果若一個客人也沒有，就接著說「沒有人上門」，前後矛盾。
現在 effort 只擲骰、算成果，失手那一句由做活的那一段在結果出來之後用 market.tell_slip(w, 收成) 說；
沒有收成就用不預設有客人、有草、有木頭的說法。擲骰的次數、順序與機率（33%、再砍 10%）都沒變。
"""

import unittest

import support  # noqa: F401  （載入時擋保留種子）

from rpg import herbs, market, playcheck as pc, vocation
from rpg.world import new_world


class Rolls:
    """固定失手骰（失手一次、不再砍），其他 w.roll 一律照 hit 回答。"""

    def __init__(self, w, hit):
        self.w, self.hit = w, hit

    def __enter__(self):
        w, real = self.w, self.w.roll_logged

        def fake(t, pct, *a, **k):
            r = real(t, pct, *a, **k)
            if t in ("tired_slip", "tired_slip_again"):
                hit = t == "tired_slip"
                w.flags["_roll_log"][-1]["hit"] = hit
                return hit
            return r
        w.roll_logged = fake
        w.roll = lambda *a, **k: self.hit
        return self

    def __exit__(self, *exc):
        del self.w.roll_logged
        del self.w.roll


def tired(seed=42, bg="scholar"):
    w = new_world(seed, bg)
    w.player["health"] = 90
    w.player["sleepless"] = 1
    w.player["location"] = "market"
    return w


def texts(w, start):
    return [b["text"] for b in w.feed[start:]]


class StallSlipTests(unittest.TestCase):
    def test_no_customer_no_unserved_customers(self):
        w = tired()
        start = len(w.feed)
        with Rolls(w, False):
            vocation.do_stall(w, "lore")
        t = "".join(texts(w, start))
        self.assertIn("沒有人上門", t)
        self.assertIn("一夜沒睡", t)
        self.assertNotIn("客人沒招呼到", t)
        self.assertIn(market.SLIP_WHAT["stall"][1], t)

    def test_customers_came_slip_said_before_result(self):
        w = tired()
        start = len(w.feed)
        with Rolls(w, True):
            vocation.do_stall(w, "lore")
        lines = texts(w, start)
        slip = next(i for i, x in enumerate(lines) if "一夜沒睡" in x)
        self.assertIn("客人沒招呼到", lines[slip])
        self.assertTrue(any("文" in x for x in lines[slip + 1:]))     # 結果在後面
        self.assertNotIn("沒有人上門", "".join(lines))

    def test_weak_line_follows_cause_and_result(self):
        """沒力氣那一句：熬夜沒餓不說「餓」，沒人上門不說「招呼客人」。"""
        w = tired()
        start = len(w.feed)
        with Rolls(w, False):
            vocation.do_stall(w, "lore")
        t = "".join(texts(w, start))
        self.assertNotIn("餓得", t)
        self.assertNotIn("招呼客人也慢了半拍", t)
        self.assertIn("吆喝起來也有氣無力", t)
        w.player["hungry_days"] = 1
        self.assertIn("餓得", market.weak_line(w, 2))
        self.assertIn("招呼客人", market.weak_line(w, 2))

    def test_no_slip_no_line(self):
        w = tired()
        w.player["sleepless"] = 0
        start = len(w.feed)
        vocation.do_stall(w, "lore")
        self.assertNotIn("一夜沒睡", "".join(texts(w, start)))


class OtherWorkSlipTests(unittest.TestCase):
    def test_gather_nothing_does_not_say_wrong_herbs(self):
        w = tired()
        w.player["location"] = "gate"
        start = len(w.feed)
        with Rolls(w, False):
            herbs.gather(w)
        t = "".join(texts(w, start))
        self.assertIn("空空的", t)
        self.assertNotIn("認錯了草", t)
        self.assertIn(market.SLIP_WHAT["gather"][1], t)

    def test_wood_nothing_does_not_say_chopped(self):
        w = tired()
        start = len(w.feed)
        with Rolls(w, False):
            herbs.cut_wood(w)
        t = "".join(texts(w, start))
        self.assertIn("空手回來", t)
        self.assertNotIn("砍歪了", t)

    def test_every_effort_caller_tells_the_slip(self):
        """每一種活都有兩個說法；effort 留下的失手一定在同一趟裡說掉，不會留到下一趟。"""
        for what in ("dock", "convoy", "chores", "stall", "gather", "wood"):
            self.assertEqual(len(market.SLIP_WHAT[what]), 2, what)
        w = tired()
        with Rolls(w, False):
            vocation.do_stall(w, "lore")
        self.assertNotIn("_slip", w.text)


class PlaycheckJ1Tests(unittest.TestCase):
    def test_flags_unserved_with_nobody(self):
        run = pc.Run(1, "scholar", "random", 1)
        w = tired()
        beats = [{"text": "一夜沒睡，守著攤子直打瞌睡，好幾個走過的客人沒招呼到。"},
                 {"text": "你在市集守了一個時辰，沒有人上門。"}]
        pc._check_slip_result(run, w, beats, "stall:lore")
        self.assertEqual(sum(run.viol["J1"].values()), 1)

    def test_passes_when_consistent(self):
        run = pc.Run(1, "scholar", "random", 1)
        w = tired()
        beats = [{"text": "一夜沒睡，守著攤子直打瞌睡，連吆喝都提不起勁。"},
                 {"text": "你在市集守了一個時辰，沒有人上門。"}]
        pc._check_slip_result(run, w, beats, "stall:lore")
        self.assertFalse(run.viol["J1"])

    def test_j1_is_strict(self):
        self.assertIn("J1", pc.CHECKS)


if __name__ == "__main__":
    unittest.main()
