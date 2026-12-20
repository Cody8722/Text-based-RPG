"""playcheck R1：試玩抓到的「讀起來怪」寫成規則（Cody 2026-12-14 選 A），修好的不再跑回來。"""

import unittest

from support import new_world

from rpg import playcheck as PC


def run_on(w, beats, actions=(), journal=()):
    run = PC.Run(1, "drifter", "random", 1)
    v = {"actions": list(actions), "journal": list(journal)}
    PC._check_wording(run, w, v, beats, "test")
    return run.viol["R1"]


def sp(text, kind="speech"):
    return {"kind": kind, "text": text}


class R1Tests(unittest.TestCase):
    def setUp(self):
        self.w = new_world(2)
        self.w.player["met"] = list(self.w.npcs)

    def test_quotes(self):
        got = run_on(self.w, [sp("白大夫：「一帖38文。」「三碗水煎成一碗。」"), sp("白大夫：天晚了，正要歇下。"),
                              sp("老王：「好。")])
        self.assertIn("兩段引號黏在一起", got)
        self.assertIn("說話沒有引號", got)
        self.assertIn("引號沒有配對", got)

    def test_doubled_and_missing_start(self):
        got = run_on(self.w, [sp("你把劉六說好的說好的日子把錢還上的事告訴了他。", "action"),
                              sp("你把石頭起就躺在床上起不來的事告訴了陳伯。", "action")])
        self.assertIn("同一段字連著重複", got)
        self.assertIn("「起就躺在床上」少了起點", got)
        ok = run_on(self.w, [sp("一小包一小包地賣。", "action"), sp("石頭第3日起就躺在床上起不來。", "action"),
                             sp("石頭前天起就躺在床上起不來。", "action")])
        self.assertEqual(dict(ok), {})

    def test_own_deed_as_warning(self):
        """「替你擔心」的口氣（speech.deed_remark 記下的 mood 標籤）講的那件事，玩家要是吃虧的一方。"""
        w = self.w
        look = w.add_fact("act", {"actor": "player", "target": "sun"}, data={"verb": "examine"}, log=False)
        meal = w.add_fact("invited", {"host": "laohe", "guest": "player"}, log=False)
        robbed = w.add_fact("theft", {"thief": "feng", "victim": "player"}, data={"amount": 5}, log=False)

        def remark(text, mood, fid):
            return {"kind": "speech", "text": text, "tag": {"what": "deed_remark", "mood": mood, "facts": [fid]}}

        got = run_on(w, [remark("孫掌櫃看了看你：「我聽說了，你仔細察看了我。你自己小心點。」", "sorry", look),
                         remark("老何看了看你：「我昨天請你到家裡吃了頓飯。你自己小心點。」", "sorry", meal)])
        self.assertEqual(got["把玩家自己做的事當消息講給玩家"], 2)
        ok = run_on(w, [remark("孫掌櫃看了看你：「我聽說了，你前天被人摸走5文，賊還沒抓到。錢袋可得看緊點。」",
                               "sorry_money", robbed)])
        self.assertEqual(dict(ok), {})

    def test_deed_remark_tagged_at_source(self):
        """鎮民提起玩家的事那句，說話層自己記下口氣與講的是哪件事。"""
        from rpg import sim, speech

        w = self.w
        fid = w.add_fact("theft", {"thief": "feng", "victim": "player"}, place="market", data={"amount": 5}, log=False)
        w.learn("sun", fid, "town")
        for _ in range(20):
            line = speech.deed_remark(w, "sun")
            if line:
                break
            w.text.pop("remarked", None)
        self.assertTrue(line)
        sim.beat(w, "speech", line)
        tag = w.feed[-1]["tag"]
        self.assertEqual((tag["what"], tag["facts"]), ("deed_remark", [fid]))
        self.assertTrue(tag["mood"].startswith("sorry"))

    def test_two_thieves_same_talk(self):
        w = self.w
        robbed = {f["roles"].get("victim") for f in w.facts.values() if f["type"] in ("theft", "accusation")}
        vic = next(n for n in sorted(w.npcs) if n not in robbed and n not in ("su", "xiaohu", "ayue"))
        name = w.npcs[vic]["call"]
        w.add_fact("theft", {"thief": "xiaohu", "victim": vic}, place="dojo", data={"amount": 8}, log=False)
        w.player["talking_to"] = "su"
        run = PC.Run(1, "drifter", "random", 1)
        for t in (f"蘇娘子：「好幾個人都說，{name}、你丟的錢跟小虎脫不了關係。」",
                  f"蘇娘子：「好幾個人都說，{name}丟的錢跟阿月脫不了關係。」"):
            PC._check_wording(run, w, {"actions": [], "journal": []}, [sp(t)], "ask_news")
        self.assertIn("同一段對話把同一筆失竊說成兩個犯人", run.viol["R1"])

    def test_reported_claim_not_own_second_thief(self):
        """「某某說甲丟的錢是乙拿的——可照我知道的，那是丙幹的」：轉述別人的說法再表明自己不信，不算自己說了兩個犯人
        （以前「某某說甲」整段被當成苦主，叫人名的標籤把它對到轉述的那個人身上）。"""
        w = self.w
        robbed = {f["roles"].get("victim") for f in w.facts.values() if f["type"] in ("theft", "accusation")}
        a, b = [n for n in sorted(w.npcs) if n not in robbed and n not in ("su", "xiaohu", "ayue")][:2]
        for v in (a, b):
            w.add_fact("theft", {"thief": "xiaohu", "victim": v}, place="dojo", data={"amount": 8}, log=False)
        na, nb = w.npcs[a]["call"], w.npcs[b]["call"]
        w.player["talking_to"] = "su"
        run = PC.Run(1, "drifter", "random", 1)
        for t, marks in ((f"蘇娘子：「好幾個人都說，{na}丟的錢跟阿月脫不了關係。」", [(na, a)]),
                         (f"蘇娘子：「{na}說{nb}丟的錢是小虎拿的——可照我知道的，那是阿月幹的。」", [(na, a), (nb, b)])):
            beat = sp(t)
            q = t.index("「") + 1      # 叫人名的函式記下的 mentions（實際遊戲裡句子都帶這個標籤）
            beat["tag"] = {"mentions": [{"at": q + t[q:].index(nm), "text": nm, "id": nid} for nm, nid in marks]}
            PC._check_wording(run, w, {"actions": [], "journal": []}, [beat], "ask_news")
        self.assertNotIn("同一段對話把同一筆失竊說成兩個犯人", run.viol.get("R1", []))

    def test_tell_own_story(self):
        w = self.w
        fid = w.add_fact("theft_report", {"victim": "tie"}, place="dojo", data={"amount": 8}, log=False)
        w.learn("player", fid, "town")
        w.player["talking_to"] = "tie"
        got = run_on(w, [], actions=[{"id": f"tell:{fid}", "label": "鐵師傅丟了8文。"}])
        self.assertIn("把對方自己經歷的事列成「告訴他」", got)


if __name__ == "__main__":
    unittest.main()
