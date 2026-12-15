"""日常說法對上合理的回應（監督頻道第五輪「乙」第 4 項）。

句子是組出來的整類句型，不是試玩報告的例句：
- 只是看（自己暗中看、遠遠看）不必對方肯，不會「往後一縮，不讓你碰」；說到要碰才看對方肯不肯。
- 請對方看東西：看的是對方，是跟對方打交道。
- 拿對方沒轍、只好走開：結束談話或退開，不是「比劃一下沒動手」。
- 點了名的人有買賣：講價、問價對上那筆買賣。
- 要找、要轉告的人不在：說不在（認得的）或喊了沒人應（還不認得的），不改列眼前的人。
- 幫／替眼前的人做件事、跟／陪／請眼前的人做件事、坐下歇歇：都有回應，不是「不知道從何下手」。
"""

import itertools
import random
import unittest

from support import new_world
from test_cognition import stage

from rpg import player as P


def fresh(place="market", cast=("chenbo",), met=("chenbo",), bg="herbalist"):
    w = new_world(71, bg)
    stage(w, place, list(cast), met=list(met))
    return w


def say(w, text):
    return "".join(b.get("text") or "" for b in P.perform(w, "do", text))


def clarify(w):
    return [a for a in P.available_actions(w) if a["group"] == "clarify"]


STUCK = "不知道該從何下手"


class LookingIsNotTouchingTests(unittest.TestCase):
    def test_just_looking(self):
        for how, verb, tail in itertools.product(("偷偷", "悄悄", "暗中", "遠遠地", ""), ("看", "瞧", "瞄"), ("一眼", "幾眼", "")):
            text = f"{how}{verb}{tail}陳伯" if not tail else f"{how}{verb}陳伯{tail}"
            with self.subTest(text=text):
                w = fresh()
                w.player["met"] = ["chenbo"]
                said = say(w, text)
                self.assertNotIn("不讓你碰", said)
                self.assertNotIn("推開", said)

    def test_touching_still_needs_consent(self):
        w = fresh()
        w.npcs["chenbo"]["opinion"] = {**w.npcs["chenbo"].get("opinion", {}), "player": -30}
        for text in ("摸摸陳伯的手", "替陳伯把把脈"):
            with self.subTest(text=text):
                self.assertNotIn(STUCK, say(fresh(), text))

    def test_showing_someone_something(self):
        for lead, look, what in itertools.product(("讓", "請", "叫"), ("看看", "瞧瞧", "過目"), ("我的東西", "這個", "")):
            text = f"{lead}陳伯{look}{what}"
            with self.subTest(text=text):
                w = fresh()
                said = say(w, text)
                self.assertNotIn("不讓你碰", said)
                self.assertEqual(w.player.get("talking_to"), "chenbo")


class WalkingAwayTests(unittest.TestCase):
    def test_giving_up_and_leaving(self):
        rng = random.Random(41)
        for _ in range(12):
            text = f"{rng.choice(('拿陳伯沒辦法', '說不過陳伯', '陳伯不搭理'))}，" \
                   f"{rng.choice(('只好', '乾脆', '於是'))}{rng.choice(('走開', '離開', '告辭', '轉身走了'))}"
            for talking in (True, False):
                with self.subTest(text=text, talking=talking):
                    w = fresh()
                    if talking:
                        P.perform(w, "talk:chenbo")
                    said = say(w, text)
                    self.assertNotIn("比劃", said)
                    self.assertFalse(clarify(w))
                    self.assertIsNone(w.player.get("talking_to"))
                    self.assertEqual(w.player["location"], "market", "沒說去哪裡，不挪到別處")


class HagglingWithANameTests(unittest.TestCase):
    def test_named_seller_maps_to_their_trade(self):
        for lead, ask in itertools.product(("跟", "找", ""), ("講講價", "問問價錢", "算便宜點", "這藥怎麼賣")):
            text = f"{lead}白大夫{ask}" if lead else f"白大夫，{ask}"
            with self.subTest(text=text):
                w = fresh("pharmacy", ["bai"], ["bai"])
                w.player["money"] = 100
                said = say(w, text)
                self.assertNotIn("對不上", said)
                self.assertTrue(any(a["id"] == "buy_med" for a in clarify(w)), said)


class AbsentRecipientTests(unittest.TestCase):
    def test_known_person_away(self):
        for lead in ("轉告", "告訴", "跟"):
            with self.subTest(lead=lead):
                w = fresh(met=("chenbo", "laohe"))
                said = say(w, f"把剛才的事{lead}老何")
                self.assertIn("老何不在這裡", said)
                self.assertFalse(clarify(w))

    def test_unknown_name_away(self):
        for lead, name in itertools.product(("轉告給", "告訴", "去跟"), ("小虎", "阿牛", "劉六")):
            with self.subTest(lead=lead, name=name):
                w = fresh()
                said = say(w, f"把這件事{lead}{name}" + ("說一聲" if lead == "去跟" else ""))
                self.assertIn("沒有人應", said)
                self.assertFalse(clarify(w), "不改列眼前的人")


class DoingThingsWithSomeoneTests(unittest.TestCase):
    CHORES = ("看一會兒攤子", "跑趟腿", "寫封家書", "挑擔水", "照看一下貨")
    TOGETHER = ("下盤棋", "喝杯茶", "過幾招", "散散步", "賞賞景", "說個笑話")

    def test_help_someone(self):
        for lead, chore in itertools.product(("幫", "替"), self.CHORES):
            with self.subTest(text=f"{lead}陳伯{chore}"):
                w = fresh()
                said = say(w, f"{lead}陳伯{chore}")
                self.assertNotIn(STUCK, said)
                self.assertFalse(any("醫治" in a["label"] for a in clarify(w)))

    def test_do_something_together(self):
        for lead, what in itertools.product(("跟", "陪", "和", "請"), self.TOGETHER):
            with self.subTest(text=f"{lead}陳伯{what}"):
                w = fresh()
                said = say(w, f"{lead}陳伯{what}")
                self.assertNotIn(STUCK, said)
                self.assertEqual(w.player.get("talking_to"), "chenbo")

    def test_sit_and_rest(self):
        for a, b in itertools.product(("坐下", "找塊石頭坐坐", "靠著牆", "躺一會"), ("歇歇腳", "喘口氣", "")):
            with self.subTest(text=a + b):
                w = fresh()
                clock = w.clock
                said = say(w, a + b)
                self.assertNotIn(STUCK, said)
                self.assertGreater(w.clock, clock)


if __name__ == "__main__":
    unittest.main()
