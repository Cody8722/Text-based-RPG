"""腳本化試玩檢查（rpg/playcheck.py）本身的測試：檢查器判得對、短跑一局不崩、報告印得出來。

這裡不要求 playcheck 全部通過（擋版還在修）；只守住工具本身。"""

import unittest

import support  # noqa: F401  （設定 sys.path）

from rpg import playcheck as pc
from rpg.world import TICKS_PER_DAY, TICKS_PER_PERIOD, new_world

DAY = TICKS_PER_DAY
PER = TICKS_PER_PERIOD


class SplitAndNames(unittest.TestCase):
    def test_quotes_and_colon_count_as_said(self):
        out, said = pc._quoted_split("你聽見甲壓低聲音對乙說：「丙偷了錢。」")
        self.assertIn("甲", out)
        self.assertNotIn("丙", out)
        self.assertIn("丙", said)
        out, said = pc._quoted_split("街坊們說的都是同一件事：丁走了。\n戊來了。")
        self.assertIn("丁", said)
        self.assertIn("戊", out)

    def test_place_names_are_not_people(self):
        w = new_world(1, "drifter")
        names = pc.npc_names(w)
        self.assertNotIn("wang", pc.names_in("你來到老王酒館。", names))
        self.assertIn("wang", pc.names_in("老王擦著桌子。", names))
        self.assertNotIn("shitou", names)   # 跟常用字撞名的不掃


class TimeRules(unittest.TestCase):
    def test_sleep_must_start_at_night_and_end_at_dawn(self):
        noon = 7 * DAY + 2 * PER
        self.assertEqual(pc.check_time("rest_inn", "sleep", noon, 8 * DAY), "白天睡覺跳過超過兩個時辰")
        self.assertIsNone(pc.check_time("rest_inn", "sleep", noon, noon + PER))       # 打個盹可以
        night = 7 * DAY + 4 * PER
        self.assertIsNone(pc.check_time("rest_inn", "sleep", night, 8 * DAY + 1))
        self.assertEqual(pc.check_time("rest_inn", "sleep", night, 9 * DAY), "入夜睡覺沒有睡到隔天清晨")

    def test_normal_actions(self):
        self.assertEqual(pc.check_time("look", 1, 0, 2 * PER + 1), "一般動作超過兩個時辰")
        self.assertEqual(pc.check_time("move", 2, 0, 3), "實際時間比按鈕標示久")
        self.assertEqual(pc.check_time("move", 2, 0, 0), pc.NOTE_SHORTER)
        self.assertIsNone(pc.check_time("move", 2, 0, 2))
        self.assertEqual(pc.check_time("end_talk", 0, 0, 1), "標示不花時間卻花了時間")
        self.assertEqual(pc.check_time("jail_wait", "day", 0, DAY + 1), "一整天類的動作超過一天")
        self.assertIsNone(pc.check_time("x", None, 0, 99))


class ShortRuns(unittest.TestCase):
    def test_runs_do_not_crash_and_report_prints(self):
        runs = [pc.play_one(s, "drifter", pol, days=2) for pol in pc.POLICIES for s in (1, 2)]
        for r in runs:
            self.assertFalse(r.crashed, dict(r.samples))
            self.assertGreater(r.steps, 10)
            self.assertNotIn("例外", r.viol.get("A1", {}))
        res = pc.summarize(runs)
        self.assertEqual(res["runs"], 4)
        self.assertEqual(set(res["passed"]), set(pc.CHECKS))
        lines = pc.format_report(res, 2, 2)
        self.assertTrue(lines[0].startswith("playcheck"))
        honest = [r for r in runs if r.policy == "honest"]
        self.assertTrue(all(r.loop["睡覺"] for r in honest))

    def test_same_seed_same_result(self):
        a = pc.play_one(3, "peddler", "random", days=2)
        b = pc.play_one(3, "peddler", "random", days=2)
        self.assertEqual((a.steps, a.money, dict(a.income)), (b.steps, b.money, dict(b.income)))


if __name__ == "__main__":
    unittest.main()
