"""傳聞把好幾件事串成一句時，分得清誰做了什麼（第七輪試玩）。

守住的事：
- 沒寫主詞的一段（「前陣子被捕頭抓進巡檢所了」）只緊接在同一個主詞後面；前一段的主詞是說話的人、指認的人時，把主詞帶回來。
- 另一個苦主的事（為別的案子被抓、搜回的是別人的錢）另起一句，不用分號、不用「也」接進前一件事。
- 搜回錢要說從誰身上搜回來的。
- playcheck C1 會抓到舊的接法。
"""

from __future__ import annotations

import unittest

from support import new_world  # support 會把專案根目錄放進 sys.path
from rpg import playcheck as PC
from rpg import speech, tags


class ChainTests(unittest.TestCase):
    def setUp(self):
        w = self.w = new_world(5, "drifter", ())
        folk = [n for n, x in w.npcs.items() if x["status"] == "normal" and n not in ("zhao", "xiaoli")]
        self.thief, self.a, self.b, self.accuser, self.speaker = folk[:5]
        self.call = {k: w.npcs[k]["call"] for k in folk[:5]}

    def text(self, facts, speaker=None):
        return speech._crime_text(self.w, facts, speaker or self.speaker, "player", self.thief, True, "_t")

    def theft(self, victim, kind="theft"):
        return self.w.add_fact(kind, {"thief": self.thief, "victim": victim}, place="market", data={"amount": 10})

    def arrest(self, cause):
        return self.w.add_fact("arrest", {"guard": "zhao", "suspect": self.thief}, place="market",
                               data={"charge": "偷竊"}, causes=[cause])

    def solved(self, victim, crime):
        return self.w.add_fact("case_solved", {"thief": self.thief, "victim": victim}, place="market",
                               data={"crime": crime}, causes=[crime])

    def F(self, *ids):
        return [self.w.facts[i] for i in ids]

    def test_arrest_after_accusation_names_the_thief(self):
        w, c = self.w, self.call
        t = self.theft(self.a)
        acc = w.add_fact("accusation", {"accuser": self.accuser, "accused": self.thief, "victim": self.a},
                         place="market", data={"crime": t})
        got = self.text(self.F(acc, self.arrest(t), self.solved(self.a, t)))
        parts = got.split("；")
        self.assertEqual(len(parts), 3, got)
        self.assertTrue(parts[1].startswith(c[self.thief]), got)          # 不會讀成指認的人被抓
        self.assertEqual(parts[2], f"{c[self.a]}的錢也從{c[self.thief]}身上搜回來了")

    def test_other_victim_is_its_own_sentence(self):
        """在別處偷別人被逮、為另一筆被抓、搜回另一個人的錢：被抓那件另起一句，搜回接在被抓後面。"""
        c = self.call
        caught = self.theft(self.b, "caught_stealing")
        t = self.theft(self.a)
        got = self.text(self.F(caught, self.arrest(t), self.solved(self.a, t)))
        first, _, rest = got.partition("。")
        self.assertIn(c[self.b], first)
        self.assertNotIn(c[self.a], first)
        self.assertTrue(rest, got)
        self.assertIn(c[self.thief], rest.split("；")[0])
        self.assertIn(f"{c[self.a]}的錢也從{c[self.thief]}身上", rest)

    def test_recovered_money_of_someone_else_is_not_also(self):
        w, c = self.w, self.call
        tb = self.theft(self.b)
        acc = w.add_fact("accusation", {"accuser": self.accuser, "accused": self.thief, "victim": self.a},
                         place="market", data={"crime": self.theft(self.a)})
        got = self.text(self.F(acc, self.solved(self.b, tb)))
        self.assertIn("。", got)
        second = got.split("。")[1]
        self.assertIn(c[self.b], second)
        self.assertNotIn("也從", got)

    def test_jailed_and_released_alone_has_subject(self):
        w, c = self.w, self.call
        a = self.arrest(self.theft(self.a))
        rel = w.add_fact("release", {"who": self.thief}, place="yamen")
        got = self.text(self.F(a, rel))
        self.assertTrue(got.startswith(c[self.thief]), got)

    def test_same_thief_flows_without_repeating(self):
        c = self.call
        t = self.theft(self.a)
        got = self.text(self.F(t, self.arrest(t)), speaker=self.speaker)
        # 第一段主詞就是小偷時，下一段照樣省主詞；第一段主詞不是他時（「某某丟的那幾文，是某某拿的」）就帶回來
        first, second = got.split("；")
        if speech._leads_with(self.w, first, c[self.thief], self.w.facts[t], True):
            self.assertFalse(second.startswith(c[self.thief]), got)
        else:
            self.assertTrue(second.startswith(c[self.thief]), got)


class C1Tests(unittest.TestCase):
    def setUp(self):
        self.w = new_world(5, "drifter", ())

    def run_on(self, beats):
        run = PC.Run(1, "drifter", "random", 1)
        PC._check_chains(run, self.w, beats, "test")
        return run.viol["C1"]

    def test_old_joins_are_flagged(self):
        w = self.w
        t1 = w.add_fact("theft", {"thief": "xiaohu", "victim": "wang"}, place="market", data={"amount": 10})
        t2 = w.add_fact("theft", {"thief": "xiaohu", "victim": "sun"}, place="market", data={"amount": 10})
        acc = w.add_fact("accusation", {"accuser": "laohe", "accused": "xiaohu", "victim": "wang"},
                         place="market", data={"crime": t1})
        arr = w.add_fact("arrest", {"guard": "zhao", "suspect": "xiaohu"}, place="market", causes=[t1])
        sv = w.add_fact("case_solved", {"thief": "xiaohu", "victim": "sun"}, place="market", data={"crime": t2})
        segs = [{"text": "老何說，老王丟的錢八成是小虎拿的", "join": "", "subj": None, "facts": [acc]},
                {"text": "前陣子被趙捕頭抓進巡檢所了", "join": "；", "subj": "xiaohu", "facts": [arr]},
                {"text": "孫掌櫃的錢也從身上搜回來了", "join": "；", "subj": None, "facts": [sv]}]
        text = "".join(g["join"] + g["text"] for g in segs)
        got = self.run_on([{"kind": "speech", "text": f"老何：「{text}。」",
                            "tag": {"chains": [{"about": "xiaohu", "segs": segs}]}}])
        self.assertIn("分號後換了主詞卻沒帶出來", got)
        self.assertIn("分號後接了另一個苦主的事，沒有另起一句", got)
        self.assertIn("用「也」把另一件事接進來", got)
        self.assertIn("搜回錢沒說從誰身上", got)

    def test_new_text_passes(self):
        """實際產生的句子（照記下的標籤）不會被 C1 抓到。"""
        w = self.w
        tags.reset(w)
        t1 = w.add_fact("theft", {"thief": "xiaohu", "victim": "wang"}, place="market", data={"amount": 10})
        caught = w.add_fact("caught_stealing", {"thief": "xiaohu", "victim": "sun"}, place="market")
        acc = w.add_fact("accusation", {"accuser": "laohe", "accused": "xiaohu", "victim": "wang"},
                         place="market", data={"crime": t1})
        arr = w.add_fact("arrest", {"guard": "zhao", "suspect": "xiaohu"}, place="market", causes=[t1])
        sv = w.add_fact("case_solved", {"thief": "xiaohu", "victim": "wang"}, place="market", data={"crime": t1})
        facts = [w.facts[x] for x in (caught, acc, arr, sv)]
        body = speech._crime_text(w, facts, "bai", "player", "xiaohu", True, "_t")
        beat_text = f"白大夫：「{body}。」"
        got_tag = tags.collect(w, beat_text)
        self.assertTrue(got_tag.get("chains"), body)
        self.assertEqual(dict(self.run_on([{"kind": "speech", "text": beat_text, "tag": got_tag}])), {}, body)


if __name__ == "__main__":
    unittest.main()
