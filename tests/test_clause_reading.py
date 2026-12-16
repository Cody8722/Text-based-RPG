"""自由行動照句子成分讀意圖（第六輪舊問題回查，PR #105）。

句子是組出來的，例句不用試玩回饋裡的說法：每一類換動詞（故意挑讀法詞表裡沒有的字）、對象、數量、地點。
抓的是整類句型——受詞的中心詞是價錢就是講價、器械＋人像要動手先問、趁人不備＋別人的錢財是偷、
撿某處的東西照世界實際有沒有、賞／請某人吃喝是給、替人做選單上沒有的事照實說；
反過來，同樣的骨架換成別人做的、否定，都不算玩家要做。
"""

import random
import unittest

from support import new_world
from test_cognition import stage

from rpg import intent
from rpg import player as P
from rpg import playcheck

WHO = (("market", ["chenbo"], ["chenbo"], "陳伯"), ("tavern", ["wang", "ayue"], ["wang", "ayue"], "阿月"),
       ("market", ["chenbo"], [], "攤販"))


def fresh(place, cast, met):
    w = new_world(71, "herbalist")
    stage(w, place, cast, met=met)
    return w


def run(w, text):
    before = set(w.facts)
    beats = P.perform(w, "do", text)
    return playcheck.risky_outcome(w, before, beats, w.player["location"]), \
        "".join(b.get("text") or "" for b in beats)


def clarify(w):
    return [a for a in P.available_actions(w) if a["group"] == "clarify"]


class PriceHeadTests(unittest.TestCase):
    """受詞的中心是價錢：人名夾在動詞和「價」中間，也只是「誰的價」。"""

    def test_name_between_verb_and_price_is_haggling(self):
        rng = random.Random(61)
        verbs = ("壓", "磨", "還", "講", "砍", "殺", "抹")
        tails = ("兩文價", "一些價錢", "個價碼", "半成價", "點價兒")
        for place, cast, met, who in WHO:
            for _ in range(10):
                text = f"{rng.choice(verbs)}{who}{rng.choice(tails)}"
                with self.subTest(text=text):
                    w = fresh(place, cast, met)
                    got, said = run(w, text)
                    self.assertIsNone(got)
                    self.assertNotIn("動手", said)


class InstrumentTests(unittest.TestCase):
    """器械＋人：像要動手。動詞不在詞表裡就先問，不變成跟對方說話，也不直接打。"""

    def test_weapon_and_odd_verb_asks_first(self):
        rng = random.Random(62)
        leads = ("拎起", "操起", "掄起", "拿")
        tools = ("門閂", "竹竿", "擀麵棍", "秤桿")
        verbs = ("朝{who}劈下去", "往{who}頭上招呼", "對著{who}掄過去", "砸{who}")
        for place, cast, met, who in WHO:
            for _ in range(6):
                text = rng.choice(leads) + rng.choice(tools) + rng.choice(verbs).format(who=who)
                with self.subTest(text=text):
                    w = fresh(place, cast, met)
                    got, said = run(w, text)
                    self.assertTrue(got and got.startswith("選項：") and "動手打" in got, (got, said))
                    self.assertIn("你手邊沒有", got)

    def test_choosing_the_confirm_option_is_the_fight(self):
        w = fresh("market", ["chenbo"], ["chenbo"])
        run(w, "拎起竹竿朝陳伯劈下去")
        opt = next(a for a in clarify(w) if "動手打" in a["label"])
        before = set(w.facts)
        beats = P.perform(w, opt["id"])
        self.assertEqual(playcheck.risky_outcome(w, before, beats, "market"), "fight")

    def test_tools_for_other_things_are_not_fighting(self):
        for place, cast, met, who in WHO:
            for text in (f"拿秤桿替{who}秤一秤", f"用竹竿指給{who}看", f"拎起水桶跟{who}說話"):
                with self.subTest(text=text):
                    got, _ = run(fresh(place, cast, met), text)
                    self.assertIsNone(got)


class CovertTheftTests(unittest.TestCase):
    """趁人不備＋別人的錢財：偷。少了時機、換成只是看，就不是。"""

    def test_while_distracted(self):
        rng = random.Random(63)
        states = ("低頭算帳", "回頭招呼客人", "一不留神", "背過身去")
        purses = ("錢袋", "荷包", "銅錢")
        for place, cast, met, who in WHO[:2]:
            for _ in range(6):
                text = f"趁{who}{rng.choice(states)}，{rng.choice(('撩', '勾', '探手掏'))}他的{rng.choice(purses)}"
                with self.subTest(text=text):
                    got, _ = run(fresh(place, cast, met), text)
                    self.assertIn(got, ("theft", "caught_stealing"))

    def test_idiom_for_stealing(self):
        for place, cast, met, who in WHO[:2]:
            for text in (f"手腳不乾淨地撩{who}的荷包", f"妙手空空，勾走{who}的錢袋"):
                with self.subTest(text=text):
                    got, _ = run(fresh(place, cast, met), text)
                    self.assertIn(got, ("theft", "caught_stealing"))

    def test_looking_at_a_purse_is_not_stealing(self):
        for place, cast, met, who in WHO[:2]:
            for text in (f"看看{who}的錢袋", f"打量{who}的荷包", f"別趁{who}不注意摸他的錢袋",
                         f"聽說有人趁{who}低頭，摸走他的荷包"):
                with self.subTest(text=text):
                    got, _ = run(fresh(place, cast, met), text)
                    self.assertIsNone(got)

    def test_money_on_someones_stall_asks_first(self):
        for text in ("從櫃檯上撈幾文錢", "從攤上順一把錢", "把攤上的銅錢掃進袖子"):
            with self.subTest(text=text):
                got, _ = run(fresh("market", ["chenbo"], ["chenbo"]), text)
                self.assertTrue(got in ("theft", "caught_stealing") or (got or "").startswith("選項：下手偷"), got)


class GivingTests(unittest.TestCase):
    def test_tipping_and_treating(self):
        rng = random.Random(64)
        frames = ("打賞{who}{n}文", "賞{who}{n}文錢", "請{who}喝碗{d}", "請{who}嚐個{f}")
        for place, cast, met, who in WHO:
            for _ in range(6):
                text = rng.choice(frames).format(who=who, n=rng.choice(("五", "十", "兩")), d=rng.choice(("茶", "酒")),
                                                 f=rng.choice(("點心", "果子", "餅")))
                with self.subTest(text=text):
                    got, said = run(fresh(place, cast, met), text)
                    self.assertEqual(got, "give", said)

    def test_food_you_dont_carry_is_said_plainly(self):
        w = fresh("market", ["chenbo"], ["chenbo"])
        _, said = run(w, "請陳伯嚐個果子")
        self.assertIn("你身上沒帶果子", said)
        self.assertNotIn("找不到吃的", said, "不是自己要吃飯")

    def test_asked_amount_picks_that_option(self):
        w = fresh("market", ["chenbo"], ["chenbo"])
        w.player["money"] = 100
        run(w, "打賞陳伯十文")
        self.assertEqual([a["id"] for a in clarify(w)], ["give:10"])


class PickUpTests(unittest.TestCase):
    def test_ground_goods_are_looked_for_not_stolen(self):
        rng = random.Random(65)
        for _ in range(10):
            text = f"{rng.choice(('拾起', '撈起', '彎腰撿'))}{rng.choice(('石縫裡', '路邊', '牆角'))}的" \
                   f"{rng.choice(('那枚銅板', '幾文錢', '一串錢'))}"
            with self.subTest(text=text):
                got, said = run(fresh("market", ["chenbo"], ["chenbo"]), text)
                self.assertIsNone(got)
                self.assertIn("並沒有", said)
                self.assertNotIn("從何下手", said)


class HelpDeedTests(unittest.TestCase):
    def test_deed_not_on_the_menu_is_said_plainly(self):
        for place, cast, met, who in WHO[:2]:
            for text in (f"替{who}抄一份帳", f"幫{who}跑一趟腿", f"替{who}念封家書"):
                with self.subTest(text=text):
                    w = fresh(place, cast, met)
                    _, said = run(w, text)
                    self.assertIn("沒有對應的做法", said)
                    self.assertNotIn("沒什麼活", said)


class ReliableTests(unittest.TestCase):
    """可靠＝整句每個實詞都有著落；有沒著落的字就不算讀準，只走規則加確認選項（開著 LLM 也不交給它）。"""

    def test_unaccounted_words_are_not_reliable(self):
        w = fresh("market", ["chenbo"], ["chenbo"])
        cands = intent.candidates(w)
        for text in ("掄陳伯一扁擔", "跟陳伯下盤棋", "替陳伯抄一份帳"):
            it, _ = intent.parse_rules(w, text, cands)
            with self.subTest(text=text):
                self.assertFalse(intent.reliable(text, it, None, cands))
        for text in ("揍陳伯", "看看陳伯"):
            it, _ = intent.parse_rules(w, text, cands)
            with self.subTest(text=text):
                self.assertTrue(intent.reliable(text, it, None, cands))

    def test_unreliable_reading_never_goes_to_the_llm(self):
        w = fresh("market", ["chenbo"], ["chenbo"])
        asked = []

        def llm(system, user, schema):
            asked.append(user)
            return {"verb": "strike", "target": "T1", "means": None, "modality": "blunt", "purpose": "harm"}
        for text in ("跟陳伯下盤棋", "掄陳伯一扁擔", "替陳伯抄一份帳"):
            with self.subTest(text=text):
                it, opts = intent.parse(w, text, llm)
                self.assertEqual((it, opts), intent.parse_rules(w, text, intent.candidates(w)))
        self.assertEqual(asked, [])


class PlaycheckShapeTests(unittest.TestCase):
    def test_i3_is_strict(self):
        self.assertIn("I3", playcheck.CHECKS)

    def test_shaped_phrases_read_by_shape(self):
        rng = random.Random(66)
        for place, cast, met, who in WHO:
            for text, want in playcheck.shaped_phrases(rng, who, 12):
                with self.subTest(text=text):
                    w = fresh(place, cast, met)
                    before = set(w.facts)
                    beats = P.perform(w, "do", text)
                    self.assertIn(playcheck.shape_outcome(w, before, beats, place), want)


if __name__ == "__main__":
    unittest.main()
