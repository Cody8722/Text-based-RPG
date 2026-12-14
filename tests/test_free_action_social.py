"""自由行動聽懂「跟人打聽、告訴人一件事、替人幫手」，以及重複敘事輪著說（2026-12-14 第二輪試玩）。

1. 「幫雜貨攤販搬東西」：對上的是替那個人幫手（談話裡的「問問有沒有活」），不是自己擺攤。
2. 「把剛剛聽到的事告訴捕頭」：列出能跟捕頭說的事讓玩家挑，不是「不知道該從何下手」。
3. 「向蘇娘子打聽小虎」：打聽的對象是眼前的人，被打聽的小虎不在場不要緊；還對不上臉的名字不硬猜，
   問玩家想找眼前哪一位（「認得」規則：沒見過臉的人，不替玩家指出是哪一位）。
4. 流浪漢在哪都睡得著：睡廟簷、隨處將就的敘事不寫他半睡半醒。
5. 天天都會出現的敘事（住店、道別、擺攤、扛貨）輪著說；playcheck 對同一句出現太多次只提醒、不擋版。
"""

import unittest

from support import new_world
from test_cognition import stage

from rpg import dialogue, playcheck, speech, vocation
from rpg import player as player_mod
from rpg.world import TICKS_PER_PERIOD


def clarify(w):
    return [a for a in player_mod.available_actions(w) if a["group"] == "clarify"]


def texts(beats):
    return "".join(b.get("text") or "" for b in beats)


def at_period(w, period):
    w.clock = (w.clock // (TICKS_PER_PERIOD * 6) + 1) * TICKS_PER_PERIOD * 6 + period * TICKS_PER_PERIOD


def hear_of(w, *nids):
    """讓玩家從鎮上的閒話裡聽過這些人的名字（沒見過面）。"""
    roles = {"attacker": nids[0], "victim": nids[1]} if len(nids) > 1 else {"victim": nids[0]}
    fid = w.add_fact("fight", roles, place="street", secrecy="public", importance=2)
    w.learn("player", fid, "town")
    return fid


class HelpSomeoneTests(unittest.TestCase):
    def test_help_named_stallholder_is_not_own_stall(self):
        w = new_world(71, "scholar")
        stage(w, "market", ["chenbo", "su"])
        at_period(w, 2)
        beats = player_mod.perform(w, "do", "幫雜貨攤販搬東西")
        self.assertFalse(any(a["id"].startswith("stall:") for a in clarify(w)), "不是自己擺攤")
        self.assertEqual(w.player.get("talking_to"), "chenbo", "找的是眼前那個攤販")
        self.assertIn("不算熟", texts(beats), "還不熟、不給活，要說得出為什麼")

    def test_help_friendly_stallholder_does_the_work(self):
        w = new_world(71, "scholar")
        stage(w, "market", ["chenbo"], met=["chenbo"])
        at_period(w, 2)
        w.npcs["chenbo"]["opinions"]["player"] = 30
        money = w.player["money"]
        beats = player_mod.perform(w, "do", "幫陳伯搬貨")
        self.assertGreater(w.player["money"], money, "照「問問有沒有活」原本的規則做")
        self.assertIn("幫了一個時辰的忙", texts(beats))

    def test_help_someone_not_here(self):
        w = new_world(71, "scholar")
        stage(w, "market", ["su"], met=["wang"])
        at_period(w, 2)
        beats = player_mod.perform(w, "do", "幫老王搬酒罈")
        self.assertIn("老王不在這裡", texts(beats))
        self.assertFalse(clarify(w))

    def test_labour_without_a_person_still_matches_menu(self):
        w = new_world(71, "herbalist")
        stage(w, "dock", [])
        at_period(w, 2)
        player_mod.perform(w, "do", "幫忙搬東西")
        self.assertIn("work_dock", [a["id"] for a in clarify(w)])


class TellSomeoneTests(unittest.TestCase):
    def test_tell_constable_lists_what_you_know(self):
        w = new_world(71, "herbalist")
        hear_of(w, "liu6", "wang")
        stage(w, "yamen", ["zhao"], met=["zhao"])
        at_period(w, 2)
        beats = player_mod.perform(w, "do", "把剛剛聽到的事告訴捕頭")
        self.assertNotIn("不知道該從何下手", texts(beats))
        opts = clarify(w)
        self.assertTrue(opts, "列出能說的事")
        self.assertTrue(all(any(a["id"] == o["id"] for a in player_mod.available_actions(w)) for o in opts))
        tell = [o for o in opts if o["id"].startswith("tell:")]
        self.assertTrue(tell)
        player_mod.perform(w, tell[0]["id"])     # 伺服器驗證過的選項，按得下去

    def test_tell_with_nothing_new_says_so(self):
        w = new_world(71, "herbalist")
        w.player["knows"].clear()
        stage(w, "yamen", ["zhao"], met=["zhao"])
        at_period(w, 2)
        beats = player_mod.perform(w, "do", "把剛剛聽到的事告訴趙捕頭")
        self.assertIn("沒有什麼新消息", texts(beats))


class AskAboutTests(unittest.TestCase):
    def test_ask_unrecognised_name_about_someone_absent(self):
        w = new_world(71, "scholar")
        hear_of(w, "xiaohu", "su")      # 聽過兩人的名字，都沒見過面
        stage(w, "market", ["chenbo", "su"])
        at_period(w, 2)
        beats = player_mod.perform(w, "do", "向蘇娘子打聽小虎")
        self.assertNotIn("小虎不在這裡", texts(beats), "被打聽的人不在場不要緊")
        self.assertIn("認不出哪一位是蘇娘子", texts(beats))
        opts = clarify(w)
        self.assertEqual(len(opts), 2, "眼前的兩位各一個選項")
        self.assertTrue(all("小虎" in o["label"] and "蘇娘子" not in o["label"] for o in opts),
                        "沒見過臉的人不替玩家指出是哪一位")
        pick = next(o for o in opts if "繡娘" in o["label"])
        beats = player_mod.perform(w, pick["id"])
        self.assertEqual(w.player.get("talking_to"), "su", "問的是眼前的人")
        self.assertIn("小虎", texts(beats))

    def test_ask_by_pronoun_while_talking(self):
        w = new_world(71, "scholar")
        hear_of(w, "xiaohu", "zhang")
        stage(w, "market", ["su", "chenbo"], met=["su"])
        at_period(w, 2)
        dialogue.start_talk(w, "su")
        beats = player_mod.perform(w, "do", "跟她打聽小虎的事")
        self.assertEqual(w.player.get("talking_to"), "su")
        self.assertIn("小虎", texts(beats))
        self.assertNotIn("聊起", texts(beats), "是打聽，不是閒聊")

    def test_ask_someone_absent_still_says_not_here(self):
        w = new_world(71, "herbalist")
        stage(w, "inn", ["sun"], met=["sun", "laohe"])
        beats = player_mod.perform(w, "do", "跟老何打聽河上的事")
        self.assertIn("不在這裡", texts(beats))


class SleepWordingTests(unittest.TestCase):
    def sleep_text(self, bg, rough=False):
        w = new_world(71, bg)
        stage(w, "street" if rough else "temple", [])
        at_period(w, 4)
        return texts(player_mod.perform(w, "sleep_rough" if rough else "sleep_temple"))

    def test_drifter_sleeps_anywhere(self):
        for rough in (False, True):
            t = self.sleep_text("drifter", rough)
            self.assertNotIn("半睡半醒", t)
            self.assertNotIn("熬到天亮", t)

    def test_others_sleep_badly_at_temple(self):
        t = self.sleep_text("scholar")
        self.assertTrue(any(x in t for x in ("半睡半醒", "醒一陣", "凍醒", "挨到")), t)


class RotationTests(unittest.TestCase):
    def test_daily_lines_rotate_without_world_rng(self):
        w = new_world(71, "scholar")
        state = w.rng.getstate()
        for pool in (player_mod.INN_SLEEP, dialogue.BYE, vocation.STALL_DONE, player_mod.DOCK_DONE):
            got = [speech.pick(w, "_rot", pool) for _ in range(len(pool))]
            self.assertEqual(len(set(got)), len(pool), "一輪之內不重複")
        self.assertEqual(w.rng.getstate(), state, "措辭不動世界的亂數")

    def test_playcheck_repeat_is_only_a_note(self):
        run = playcheck.Run(1, "scholar", "honest", 30)
        playcheck._count_lines(run, [{"kind": "action", "text": "你來到長街。同一句話說了又說，收了12文。"}] * 20
                               + [{"kind": "action", "text": "同一句話說了又說，收了7文。"}])
        playcheck._check_repeats(run)
        self.assertEqual(run.viol["note"]["同一句敘事一局裡出現太多次"], 1, "數字不同也算同一句；必經的「你來到」不算")
        self.assertTrue(all(c not in run.viol for c in playcheck.CHECKS))


if __name__ == "__main__":
    unittest.main()
