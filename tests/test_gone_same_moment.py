"""第五輪試玩：被抓走或已離開的人，同一刻不再行動、說話、變臉色。

- 收帳的人擋住你的去路（等你決定）之後，同一個時辰排好的抓人先擱著，事情了結後才補上；
  不會「剛被捕頭扭走，回頭還收你的錢」。
- 等你決定的那件事，當事人已經不能出手（被抓、死了、逃了）：選了什麼都沒下文，不拿你的錢。
- 正在說話的人走了：先寫這一步感覺到的態度變化，再寫他走了；親眼看到他被帶走的，不再說「先走了」。
"""

import unittest

from support import new_world  # noqa: F401  (support 會設好 sys.path)

from rpg import player as P
from rpg import reactions, sim


def _world():
    w = new_world(seed=3, background="drifter")
    w.pending = None
    w.flags["_sched"] = []
    return w


def _collect_and_arrest_same_period(w):
    """玩家欠錢三爺、劉六來收；同一個時辰，捕頭也排好要抓劉六。收帳排在前面。"""
    p = w.player
    p["location"] = "street"
    w.player["money"] = 30
    lid = w.add_loan("qian", "player", 60, 0, 0)
    w.loans[lid]["stage"] = 2
    w.npcs["liu6"]["status"] = "normal"
    w.npcs["liu6"]["health"] = 90
    crime = w.add_fact("theft", {"thief": "liu6", "victim": "wang"}, place="market", data={"amount": 5})
    cid = reactions._open_case(w, "theft", crime)
    w.cases[cid]["status"] = "pending_arrest"
    w.npcs["zhao"]["status"] = "normal"
    per = w.period
    w.flags["_sched"] = [{"day": w.day, "period": per, "kind": "collect", "loan": lid},
                         {"day": w.day, "period": per, "kind": "arrest", "case": cid, "suspect": "liu6"}]
    return lid, cid


class ScheduledWaitsForPending(unittest.TestCase):
    def test_arrest_waits_until_the_threat_is_settled(self):
        w = _world()
        lid, cid = _collect_and_arrest_same_period(w)
        sim.run_scheduled(w)
        self.assertEqual((w.pending or {}).get("kind"), "player_threat")
        self.assertEqual(w.npcs["liu6"]["status"], "normal", "收帳的人擋著你，同一刻不會又被抓走")
        self.assertTrue(any(it["kind"] == "arrest" for it in w.flags["_sched"]), "抓人先擱著，沒有丟掉")
        # 事情了結、時間往前走：同一天補上
        P.perform(w, "pend:partial")
        sim.run_scheduled(w)
        self.assertEqual(w.npcs["liu6"]["status"], "jailed")

    def test_gone_collector_takes_nothing(self):
        w = _world()
        lid, _ = _collect_and_arrest_same_period(w)
        sim.run_scheduled(w)
        self.assertEqual(w.pending["collector"], "liu6")
        w.npcs["liu6"]["status"] = "jailed"     # 不管從哪條路，人已經被帶走了
        w.npcs["liu6"]["location"] = "yamen"
        before = w.player["money"]
        feed = P.perform(w, "pend:partial")
        self.assertEqual(w.player["money"], before, "被帶走的人不能再拿你的錢")
        self.assertEqual(w.loans[lid]["status"], "open")
        self.assertTrue(any("沒了下文" in b["text"] for b in feed))

    def test_stale_pending_is_dropped_after_the_step(self):
        w = _world()
        _collect_and_arrest_same_period(w)
        sim.run_scheduled(w)
        w.npcs["liu6"]["status"] = "jailed"
        self.assertEqual(sim.pending_gone(w), ["liu6"])


class PartnerLeavesLast(unittest.TestCase):
    def _talking(self, nid="laohe"):
        w = _world()
        n = w.npcs[nid]
        w.player["location"] = n["location"] = "dock"
        n["status"] = "normal"
        w.player["met"] = list(set(w.player["met"]) | {nid})
        w.player["talking_to"] = nid
        return w, nid

    def test_attitude_line_comes_before_leaving(self):
        w, nid = self._talking()
        w.feed = []
        w.npcs[nid]["location"] = "tavern"          # 他照作息走了
        P.after_action(w)
        from rpg import rapport
        w.adjust_opinion(nid, "player", 40)
        rapport.after_action(w, {nid}, why=None)
        P.partner_left(w)
        kinds = [b["kind"] for b in w.feed]
        gone_at = next(i for i, b in enumerate(w.feed) if b.get("gone") == nid)
        self.assertEqual(gone_at, len(w.feed) - 1, f"走了之後不再有他的片段：{kinds}")

    def test_seen_arrest_is_not_followed_by_leaving_line(self):
        w, nid = self._talking()
        w.feed = []
        fid = w.add_fact("arrest", {"guard": "zhao", "suspect": nid}, place="dock", data={"charge": "偷竊"})
        sim.beat(w, "witness", "（被帶走了）", fid)
        w.npcs[nid]["status"] = "jailed"
        w.npcs[nid]["location"] = "yamen"
        P.partner_left(w)
        self.assertIsNone(w.player["talking_to"])
        self.assertEqual(len(w.feed), 1, "親眼看到他被帶走，不再補一句「先走了」")

    def test_no_attitude_line_once_they_are_taken_away(self):
        """playcheck R4 抓到：打聽到一半人被捕頭帶走，之後還寫「他跟你隔得比先前遠了一點」。臉色要當面才看得到。"""
        from rpg import rapport
        from rpg.content import text as T

        w, nid = self._talking()
        rapport.observe(w, nid)
        w.npcs[nid]["status"] = "jailed"
        w.npcs[nid]["location"] = "yamen"
        w.adjust_opinion(nid, "player", -60)
        w.feed = []
        rapport.after_action(w, {nid}, why=None)
        lines = [t.replace("{n}", w.name(nid)) for k in ("warmer", "cooler") for t in T.RAPPORT_SHIFT[k]]
        self.assertFalse([b for b in w.feed if b.get("text") in lines], "人不在眼前，不寫他的臉色")
        self.assertEqual(rapport.impressions(w.player)[nid]["change"]["dir"], "cooler", "態度照樣記下")


if __name__ == "__main__":
    unittest.main()
