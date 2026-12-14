"""2026-12-14 第二輪試玩：鎮民閒話的口氣與結尾。

- 說話的人自己就是消息的主角（生病、進鎮、送藥、輸錢）：講自己的事，不用閒話的口氣（「你聽說了沒？」「但願能熬過去」
  「這話出了我的嘴」），句子也不能壞掉（「行商我進鎮了」「鎮上來了個生面孔：我」）。
- 打架的原因標記不漏到對白（「（報仇）」）。
- 結尾語跟事件搭得上：賭輸不接「八成有什麼誤會」；說了「誤會」就不接「早該關起來」；進鎮不說「我看得清清楚楚」；
  玩家打人不接「別走那條路」。
- 被打的人不會從閒話裡得知自己被打；親眼看見的不用問句。
這些只是措辭（文字專用亂數），不碰 world.rng。
"""

import unittest

from support import new_world

from rpg import playcheck as PC
from rpg import speech
from rpg.content import text as T


class SelfNewsTests(unittest.TestCase):
    def setUp(self):
        self.w = new_world(5)
        self.w.player["met"] = list(self.w.npcs)

    def test_trader_and_arrival_in_own_voice(self):
        w = self.w
        tid = w.add_fact("trader", {"trader": "hu"}, place="dock", log=False)
        aid = w.add_fact("arrival", {"who": "wang"}, place="gate", data={"role": "找活幹的木匠"}, log=False)
        for fid, who in ((tid, "hu"), (aid, "wang")):
            if not fid:
                continue
            f = w.facts[fid]
            for text in (speech.spoken(w, f, speaker=who), T.fact_text(w, f, speaker=who)):
                self.assertNotIn("行商我", text)
                self.assertNotIn("：我，", text)
                self.assertNotIn("叫我", text)
                self.assertIn("我", text)

    def test_own_health_is_not_gossip(self):
        w = self.w
        fid = w.add_fact("recovered", {"who": "sun"}, place="inn", secrecy="public", importance=2, log=False)
        w.learn("sun", fid, "self")
        for _ in range(12):
            line = speech.retell(w, "sun", [w.facts[fid]], intro=True)
            for bad in ("你聽說了沒", "但願能熬過去", "這話出了我的嘴", "你可別說是我說的", "壓低聲音", "真假我可不敢保證"):
                self.assertNotIn(bad, line)
            self.assertIn("我", line)

    def test_own_medicine_is_not_a_secret(self):
        w = self.w
        fid = w.add_fact("medicine", {"giver": "sun", "receiver": "linshen"}, place="alley", secrecy="private", log=False)
        w.learn("sun", fid, "self")
        for _ in range(12):
            line = speech.retell(w, "sun", [w.facts[fid]], intro=True)
            self.assertNotIn("出了我的嘴", line)
            self.assertNotIn("你聽說了沒", line)

    def test_overheard_own_news_not_whispered(self):
        w = self.w
        fid = w.add_fact("ill", {"who": "sun"}, place="inn", secrecy="public", log=False)
        line = speech.overheard(w, "孫掌櫃", "老王", w.facts[fid], "sun", "wang")
        self.assertNotIn("壓低聲音", line)
        self.assertIn("自己的事", line)
        other = speech.overheard(w, "老王", "阿牛", w.facts[fid], "wang", "aniu")
        self.assertNotIn("壓低聲音", other)       # 生病是大家都知道的事，不用耳語


class TailTests(unittest.TestCase):
    def setUp(self):
        self.w = new_world(5)
        self.w.player["met"] = list(self.w.npcs)

    def test_fight_reason_not_leaked(self):
        w = self.w
        fid = w.add_fact("fight", {"attacker": "wang", "victim": "xiaoli"}, place="tavern",
                         data={"reason": "報仇", "winner": "wang"}, log=False)
        text = T.fact_text(w, w.facts[fid])
        self.assertNotIn("（", text)
        self.assertIn("報仇", text)
        self.assertIn("把我打傷了", T.fact_text(w, w.facts[fid], speaker="xiaoli"))

    def test_slant_tails_fit_the_event(self):
        w = self.w
        g = w.add_fact("gamble_loss", {"who": "liu6"}, place="den", data={"amount": 20, "slant": "shield"}, log=False)
        self.assertNotIn("誤會", T.slant_tail(w.facts[g]))
        a = w.add_fact("arrival", {"who": "wang"}, place="gate", data={"role": "木匠", "slant": "harsh"}, log=False)
        self.assertEqual(T.slant_tail(w.facts[a]), "")
        c = w.add_fact("caught_stealing", {"thief": "xiaoli", "victim": "wang"}, place="tavern",
                       data={"slant": "shield"}, log=False)
        self.assertIn("誤會", T.slant_tail(w.facts[c]))

    def test_shielding_speaker_does_not_condemn(self):
        w = self.w
        c = w.add_fact("caught_stealing", {"thief": "xiaoli", "victim": "wang"}, place="tavern",
                       data={"slant": "shield"}, log=False)
        w.learn("sun", c, "wang")
        w.npcs["sun"]["traits"]["temper"] = 9
        for _ in range(20):
            st = speech.stance(w, "sun", [w.facts[c]])
            self.assertNotIn(st, speech.STANCE["crime_contempt"])

    def test_no_eyewitness_for_arrival(self):
        w = self.w
        a = w.add_fact("arrival", {"who": "wang"}, place="gate", data={"role": "木匠"}, log=False)
        w.learn("sun", a, "witness")
        for _ in range(10):
            self.assertEqual(speech.source_phrase(w, "sun", w.facts[a]), "")


class DeedTests(unittest.TestCase):
    def setUp(self):
        self.w = new_world(7)
        for n in self.w.npcs.values():
            n["traits"]["gossip"] = 10
        self.w.player["met"] = list(self.w.npcs)

    def test_victim_does_not_hear_it_from_the_street(self):
        w = self.w
        fid = w.add_fact("fight", {"attacker": "player", "victim": "bai"}, place="pharmacy",
                         data={"winner": "player"}, log=False)
        w.learn("bai", fid, "town")
        line = speech.deed_remark(w, "bai")
        self.assertIsNotNone(line)
        for bad in ("滿街都在說", "我聽說了", "？「", "揍了我？"):
            self.assertNotIn(bad, line)

    def test_eyewitness_does_not_ask(self):
        w = self.w
        fid = w.add_fact("fight", {"attacker": "player", "victim": "bai"}, place="pharmacy",
                         data={"winner": "player"}, log=False)
        w.learn("sun", fid, "witness")
        line = speech.deed_remark(w, "sun")
        self.assertIsNotNone(line)
        self.assertNotIn("？", line.split("：", 1)[1].split("」")[0].replace("非得動手？", ""))
        for bad in ("別走那條路", "動歪腦筋"):
            self.assertNotIn(bad, line)


class PlaycheckR3Tests(unittest.TestCase):
    def setUp(self):
        self.w = new_world(2)

    def run_on(self, texts):
        run = PC.Run(1, "drifter", "random", 1)
        PC._check_gossip_voice(run, self.w, [{"kind": "speech", "text": t} for t in texts], "test")
        return run.viol["R3"]

    def test_flags(self):
        got = self.run_on([
            "胡老闆神秘兮兮地朝你招招手：「你聽說了沒？行商我今天進鎮了，帶了一批藥材和南貨。」",
            "你聽見阿牛壓低聲音對老王說：「鎮上來了個生面孔：我，看起來是找活幹的木匠。」",
            "孫掌櫃想了想：「我前陣子能下床走動了。但願能熬過去。」",
            "孫掌櫃想了想：「你聽說了沒？我今天給林嬸送了一帖藥。這話出了我的嘴，可就別再傳了。」",
            "你聽見小李壓低聲音對錢三爺說：「老王在老王酒館對小李動了手，把人打傷了（報仇），下手可狠了。」",
            "石頭朝你點了點頭：「我親眼看見的，你前幾天把人打傷了？哼。」",
            "半仙上下打量了你一眼：「滿街都在說，今天濟世堂那邊鬧哄哄的，是你揍了我？我就當沒聽過，你好自為之。」",
        ])
        self.assertEqual(got["自己的消息當閒話講"], 4)
        self.assertEqual(got["對白裡有括號標記"], 1)
        self.assertEqual(got["說親眼看見卻用問句"], 1)
        self.assertEqual(got["被害人從閒話得知自己的遭遇"], 1)

    def test_clean(self):
        got = self.run_on([
            "胡老闆想了想：「跟你說件事，我前幾天進鎮了，這趟帶了一批藥材和南貨。」",
            "孫掌櫃頓了一下：「我這身子前陣子總算好些了。總算熬過來了。」",
            "陳伯左右看了看，壓低聲音：「鐵師傅前陣子起就躺在床上起不來。我也是聽鐵師傅講的。但願能熬過去。」",
            "石頭朝你點了點頭：「我親眼看見的，你前幾天把人打傷了。哼。」",
            "老王的語氣冷了幾分：「我聽說了，你前幾天把小李打傷了？我勸你收斂點。」",
        ])
        self.assertEqual(dict(got), {})


if __name__ == "__main__":
    unittest.main()
