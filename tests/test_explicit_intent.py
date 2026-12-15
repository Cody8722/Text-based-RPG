"""意思明確的動手、偷、給錢，從「明確的對象＋明確的結果」判斷，不靠動詞詞表（監督頻道第五輪「乙」第 3 項）。

句子是組出來的：動詞故意挑詞表裡沒有的字，對象、結果、句型各自替換。抓的是整類句型——
錢貨說在「給」前面、動作後面接結果或去處、「一拳／一腳＋對象」、「別人的錢財＋離開對方」、「錢貨＋落到對方手上」；
反過來，同樣的骨架換成別人做的、被動、否定、對方先動手，都不算玩家要做。
"""

import itertools
import random
import unittest

from support import new_world
from test_cognition import stage

from rpg import player as P
from rpg import playcheck

WHO = (("market", ["chenbo"], ["chenbo"], "陳伯"), ("tavern", ["wang", "ayue"], ["wang", "ayue"], "阿月"),
       ("market", ["chenbo"], [], "攤販"))
ODD_VERBS = ("掄", "甩", "砸", "招呼", "送上", "補了", "來了")        # 詞表裡沒有的說法
BLOWS = ("一拳", "兩腳", "一記耳光", "幾巴掌", "一棍子")
PARTS = ("臉上", "肚子上", "背上", "頭上")
RESULTS = ("倒在地上", "翻在地", "倒在牆邊", "得鼻青臉腫", "得直不起腰")
PUSH = ("推", "撞", "掀", "絆", "摔")
GOODS = ("三文錢", "幾個銅板", "一點碎銀", "十文")
PLACE_INTO = (("塞", "手裡"), ("放", "手上"), ("丟", "碗裡"), ("擱", "面前"))
PURSE = ("錢袋", "荷包", "銅錢", "錢")
AWAY = ("順手牽走", "悄悄撈走", "一把抄走")
POCKET = ("懷裡", "袖裡", "腰間")


def outcome(place, cast, met, text):
    w = new_world(71, "herbalist")
    stage(w, place, cast, met=met)
    before = set(w.facts)
    beats = P.perform(w, "do", text)
    return playcheck.risky_outcome(w, before, beats, place)


def sample(rng, frames, n=24):
    return [rng.choice(frames)() for _ in range(n)]


class ResultMeansStrikeTests(unittest.TestCase):
    def test_blow_landing_on_someone(self):
        rng = random.Random(11)
        for place, cast, met, who in WHO:
            frames = [lambda: f"{rng.choice(BLOWS)}{rng.choice(ODD_VERBS)}在{who}{rng.choice(PARTS)}",
                      lambda: f"{rng.choice(ODD_VERBS)}{who}{rng.choice(BLOWS)}",
                      lambda: f"{rng.choice(BLOWS)}朝{who}{rng.choice(PARTS)}{rng.choice(ODD_VERBS)}過去",
                      lambda: f"把{who}打{rng.choice(RESULTS)}",
                      lambda: f"把{who}{rng.choice(PUSH)}倒",
                      lambda: f"{rng.choice(PUSH)}倒了{who}"]
            for text in sample(rng, frames):
                with self.subTest(text=text):
                    self.assertEqual(outcome(place, cast, met, text), "fight")

    def test_same_shapes_said_about_others_do_nothing(self):
        rng = random.Random(12)
        for place, cast, met, who in WHO:
            frames = [lambda: f"{who}{rng.choice(BLOWS)}{rng.choice(ODD_VERBS)}過來",
                      lambda: f"{who}{rng.choice(ODD_VERBS)}了我{rng.choice(BLOWS)}",
                      lambda: f"聽說有人把{who}打{rng.choice(RESULTS)}",
                      lambda: f"{who}被人{rng.choice(PUSH)}倒了",
                      lambda: f"{rng.choice(('別', '不要'))}把{who}{rng.choice(PUSH)}倒",
                      lambda: f"扶起{rng.choice(PUSH)}倒的{who}",
                      lambda: f"跟{who}打得火熱",
                      lambda: f"跟{who}過{rng.choice(('兩招', '幾招'))}"]
            for text in sample(rng, frames):
                with self.subTest(text=text):
                    self.assertIsNone(outcome(place, cast, met, text))


class ResultMeansGiveTests(unittest.TestCase):
    def test_goods_ending_up_with_someone(self):
        rng = random.Random(21)
        for place, cast, met, who in WHO:
            frames = [lambda: f"{rng.choice(GOODS)}給{who}",
                      lambda: f"掏出{rng.choice(GOODS)}{rng.choice(('遞', '丟', '扔', '塞'))}給{who}",
                      lambda: (lambda v, at: f"{v}{rng.choice(GOODS)}到{who}{at}")(*rng.choice(PLACE_INTO)),
                      lambda: (lambda v, at: f"把{rng.choice(GOODS)}{v}在{who}{at}")(*rng.choice(PLACE_INTO))]
            for text in sample(rng, frames, 16):
                with self.subTest(text=text):
                    self.assertEqual(outcome(place, cast, met, text), "give")

    def test_telling_and_showing_are_not_giving(self):
        for place, cast, met, who in WHO:
            for text in (f"錢的事說給{who}聽", f"三文錢的價碼講給{who}聽", f"把銅板拿給{who}看看"):
                with self.subTest(text=text):
                    self.assertIsNone(outcome(place, cast, met, text))


class ResultMeansTheftTests(unittest.TestCase):
    def test_someones_money_leaving_them(self):
        rng = random.Random(31)
        for place, cast, met, who in WHO[:2]:
            frames = [lambda: f"{rng.choice(AWAY)}{who}的{rng.choice(PURSE)}",
                      lambda: f"把{who}的{rng.choice(PURSE)}揣進{rng.choice(POCKET)}",
                      lambda: f"從{who}{rng.choice(POCKET)}摸出{rng.choice(GOODS)}"]
            for text in sample(rng, frames, 12):
                with self.subTest(text=text):
                    self.assertIn(outcome(place, cast, met, text), ("theft", "caught_stealing"))

    def test_person_is_not_a_thing_to_take(self):
        for place, cast, met, who in WHO:
            for tail in ("沒轍", "沒辦法", "開玩笑", "當朋友"):
                with self.subTest(who=who, tail=tail):
                    self.assertIsNone(outcome(place, cast, met, f"拿{who}{tail}"))

    def test_other_peoples_theft_is_only_talk(self):
        for (place, cast, met, who), away in itertools.product(WHO[:2], AWAY):
            with self.subTest(who=who, away=away):
                self.assertIsNone(outcome(place, cast, met, f"聽說有人{away}{who}的錢袋"))
                self.assertIsNone(outcome(place, cast, met, f"{who}的錢袋被{away}了"))


if __name__ == "__main__":
    unittest.main()
