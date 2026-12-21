"""自由行動要聽懂玩家的話（2026-12-14 監督頻道試玩第 1～3 條）。

1. 「打聽」「打量」「打工」裡的「打」不是動手打。
2. 對象清單、猜測的選項都不會把「你自己」當成對象；明說要打自己就回絕，不改猜別人。
3. 依輸入給相符的回應：提到地方就往那裡走、幹活／吃飯／睡覺對上選單上本來就有的動作、
   內功感應不必指定對象、洗把臉這種打理自己的小事也有回應；完全對不上就老實說，不拿察看／醫治去猜。
"""

import unittest

from support import new_world
from test_cognition import stage

from rpg import act, intent, mind, townmap
from rpg import player as player_mod
from rpg.content.locations import NIGHT_PERIODS
from rpg.world import TICKS_PER_PERIOD


def clarify(w):
    return [a for a in player_mod.available_actions(w) if a["group"] == "clarify"]


def texts(beats):
    return "".join(b.get("text") or "" for b in beats)


def at_period(w, period):
    w.clock = (w.clock // (TICKS_PER_PERIOD * 6) + 1) * TICKS_PER_PERIOD * 6 + period * TICKS_PER_PERIOD


class AskIsNotHitTests(unittest.TestCase):
    def test_da_words_are_not_strike(self):
        w = new_world(71, "herbalist")
        stage(w, "inn", ["sun"], met=["sun"])
        for text in ("跟孫掌櫃打聽河上的事", "打量孫掌櫃", "跟孫掌櫃打個招呼"):
            with self.subTest(text=text):
                it, opts = intent.parse_rules(w, text)
                self.assertNotEqual((it or {}).get("verb"), "strike")
                self.assertFalse(any(o["verb"] == "strike" for o in opts))
        it, _ = intent.parse_rules(w, "揍孫掌櫃")
        self.assertEqual(it["verb"], "strike", "真的要動手的照樣認得")

    def test_ask_someone_not_here(self):
        w = new_world(71, "herbalist")
        stage(w, "inn", ["sun"], met=["sun", "laohe"])
        beats = player_mod.perform(w, "do", "跟老何打聽河上的事")
        self.assertIn("不在這裡", texts(beats))
        self.assertFalse(any("動手打" in a["label"] for a in clarify(w)))


class NotYourselfTests(unittest.TestCase):
    def test_guess_options_never_target_self(self):
        w = new_world(71, "herbalist")
        stage(w, "inn", ["sun"], met=["sun"])
        for text in ("推一把", "揍", "治一治", "敲敲"):
            player_mod.perform(w, "do", text)
            self.assertFalse(any("你自己" in a["label"] for a in clarify(w)), text)
        stage(w, "temple", [])      # 身邊沒人：不會退回「對你自己」
        player_mod.perform(w, "do", "揍")
        self.assertFalse(any("你自己" in a["label"] for a in clarify(w)))

    def test_striking_yourself_is_declined(self):
        w = new_world(71, "herbalist")
        stage(w, "inn", ["sun"], met=["sun"])
        health = w.player["health"]
        beats = player_mod.perform(w, "do", "打自己")
        self.assertNotIn("對你自己", texts(beats))
        self.assertEqual(w.player["health"], health)
        self.assertFalse(clarify(w), "不改猜成打別人")

    def test_looking_at_yourself_still_works(self):
        w = new_world(71, "herbalist")
        stage(w, "inn", ["sun"], met=["sun"])
        beats = player_mod.perform(w, "do", "看看我自己")
        self.assertIn("自己的身體", texts(beats))


class MatchesWhatYouSaidTests(unittest.TestCase):
    def test_going_somewhere_far_takes_one_step(self):
        w = new_world(71, "herbalist")
        # 從一個跟河埠頭不相鄰的地方出發（有地圖時哪裡相鄰照地圖）
        start = next(p for p in sorted(w.map["places"]) if len(townmap.route(w, p, "dock")) >= 2 and p not in ("den",))
        path = townmap.route(w, start, "dock")
        stage(w, start, [])
        at_period(w, 1)
        player_mod.perform(w, "do", "去河邊洗把臉")
        self.assertEqual(w.player["location"], path[0], "不相鄰：先走到路上的下一站")
        for _ in path[1:]:
            player_mod.perform(w, "do", "去河邊")
        self.assertEqual(w.player["location"], "dock")
        beats = player_mod.perform(w, "do", "洗把臉")
        self.assertIn("河水", texts(beats))

    def test_seeing_is_not_going(self):
        self.assertIsNone(act.wants_to_go(None, "看到廟裡的人"))
        self.assertEqual(act.wants_to_go(None, "回到客棧"), "inn")

    def test_labour_matches_menu_work(self):
        w = new_world(71, "herbalist")
        stage(w, "dock", [])
        at_period(w, 2)
        player_mod.perform(w, "do", "幫忙搬東西")
        ids = [a["id"] for a in clarify(w)]
        self.assertIn("work_dock", ids)
        money = w.player["money"]
        player_mod.perform(w, "work_dock")
        self.assertGreater(w.player["money"], money, "照碼頭扛貨原本的規則算")
        self.assertFalse(clarify(w), "做了就不再掛著")

    def test_labour_with_no_work_here_says_so(self):
        w = new_world(71, "herbalist")
        w.flags.pop("_shock", None)          # 鎮外衝擊（逃難的人來了）時廟前真的有粥要煮：這個測試要的是沒活可幹的時候
        w.flags["_shock_next"] = 10 ** 6
        stage(w, "temple", [])
        at_period(w, 2)
        beats = player_mod.perform(w, "do", "幫忙搬東西")
        self.assertFalse(clarify(w))
        self.assertTrue(texts(beats))

    def test_lifted_option_expires(self):
        w = new_world(71, "herbalist")
        stage(w, "dock", [])
        at_period(w, 2)
        player_mod.perform(w, "do", "幫忙搬東西")
        self.assertTrue(clarify(w))
        player_mod.perform(w, "look")
        self.assertFalse(clarify(w))

    def test_sleep_words_at_night(self):
        w = new_world(71, "herbalist")
        stage(w, "temple", [])
        at_period(w, sorted(NIGHT_PERIODS)[0])
        player_mod.perform(w, "do", "找地方睡覺")
        self.assertIn("sleep_temple", [a["id"] for a in clarify(w)])

    def test_qi_sense_around_needs_no_target(self):
        w = new_world(71, "herbalist", ["neigong"])
        stage(w, "inn", ["sun"], met=["sun"])
        mind.add_thing(w, "calculus", host="sun")
        facts = len(w.facts)
        beats = player_mod.perform(w, "do", "用內功感應一下")
        self.assertFalse(clarify(w), "不必再問對象")
        self.assertIn("你", texts(beats))
        self.assertEqual(len(w.facts), facts, "只是自己感應：不留下誰看得到的事實")

    def test_nonsense_gets_no_random_guess(self):
        w = new_world(71, "herbalist")
        stage(w, "inn", ["sun"], met=["sun"])
        beats = player_mod.perform(w, "do", "我想對著月亮唱歌")
        self.assertFalse(clarify(w), "對不上就老實說，不拿察看／醫治去猜")
        self.assertIn("一時不知道", texts(beats))


if __name__ == "__main__":
    unittest.main()
