"""跟人打聽下落（rpg/informant.py，線人第二支）：選項、給錢有來源、說出口的真假與目擊簿對得上、
出賣只在兩人照作息碰上時才說、擲骰都記在隱藏日誌。"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))

from rpg import dialogue, informant, player as P, sightings, sim  # noqa: E402
from test_reproducibility import scripted  # noqa: E402


def talk_to_someone(w):
    """把玩家放到某個醒著、有目擊簿的鎮民身邊，跟他開口。回傳那個人。"""
    for nid in sorted(w.npcs):
        n = w.npcs[nid]
        if n["status"] != "normal" or n.get("location") is None or P.asleep(w, nid) or not sightings.book(w, nid):
            continue
        w.pending = None
        w.player["talking_to"] = None
        w.player["location"] = n["location"]
        ids = [a["id"] for a in P.available_actions(w)]
        if f"talk:{nid}" not in ids:
            continue
        P.perform(w, f"talk:{nid}")
        if w.player.get("talking_to") == nid:
            return nid
    raise AssertionError("找不到可以說話的人")


def opts(w, prefix):
    return [a for a in P.available_actions(w) if a["id"].split(":")[0] == prefix]


def still_there(w, a):
    """選單會跟著談話變（剛聽到的事把別人排到前面）：先前抓的選項還在不在。"""
    return a["id"] in {x["id"] for x in P.available_actions(w)}


def ask_round(w, nid, k=2):
    """先打聽選單上的頭幾個人：下落要打聽過那個人才接著問（informant.talk_actions）。問太多人會惹人嫌，就只問 k 個。"""
    for _ in range(k):
        left = opts(w, "ask_about")
        if not left or w.player.get("talking_to") != nid or w.pending:
            return
        P.perform(w, left[0]["id"])


class InformantTests(unittest.TestCase):
    def test_options_when_talking(self):
        w = scripted(steps=120)
        nid = talk_to_someone(w)
        self.assertTrue(opts(w, "who_knows"))
        self.assertLessEqual(sum(a["group"] == "ask" for a in P.available_actions(w)), dialogue.ASK_LIMIT)
        self.assertFalse(opts(w, "seen"), "還沒打聽過那個人，先不問下落")
        ask_round(w, nid)
        here = set(w.present_npcs(w.player["location"]))
        for a in opts(w, "seen"):
            ref = a["id"].split(":")[1]
            self.assertNotEqual(ref, nid)
            self.assertNotIn(ref, here, "人就站在眼前，不該問他的下落")
            self.assertEqual(a["group"], "ask")
        self.assertFalse(opts(w, "seen_paid"), "還沒被拒過，不會先列塞錢")

    def test_answers_match_the_book(self):
        """說出口的下落：真的那幾條就是他目擊簿裡最後一次；記岔的錯在他真的見過那人的地方；說謊的是他沒在那裡見過的地方。"""
        seen_true = seen_false = 0
        for steps in (100, 140, 180):
            w = scripted(steps=steps)
            nid = talk_to_someone(w)
            ask_round(w, nid)
            book = sightings.book(w, nid)
            for a in opts(w, "seen"):
                if not still_there(w, a):
                    continue
                ref = a["id"].split(":")[1]
                n_log = len(w.flags.get("_roll_log", []))
                before = set(w.facts)                     # 只看這一問新說出口的（之前問過同一人的舊下落不算）
                P.perform(w, a["id"])
                if w.player.get("talking_to") != nid:
                    break
                log = {r["tag"]: r["hit"] for r in w.flags["_roll_log"][n_log:] if r.get("about") == ref}
                told = [f for f in w.facts.values() if f["type"] == "sighting" and f["roles"]["who"] == ref
                        and f["roles"]["witness"] == nid and f["id"] not in before]
                if not told:
                    continue
                f = told[-1]
                self.assertIn(f["id"], w.player["knows"])
                self.assertEqual(w.player["knows"][f["id"]]["src"], nid)
                e = book[ref]
                if f["truth"]:
                    seen_true += 1
                    self.assertEqual([f["day"], f["period"], f["place"]], e["last"][:3])
                elif log.get("inform_lie"):
                    seen_false += 1
                    self.assertNotIn(f["place"], e["places"])
                else:
                    seen_false += 1
                    self.assertFalse(log.get("inform_recall", True))
                    self.assertIn(f["place"], e["places"])
        self.assertGreater(seen_true + seen_false, 0)

    def test_paying_moves_money_to_them(self):
        """被拒了才列塞錢；肯收的話，錢從你身上到他手上，不多不少。"""
        for steps in range(100, 260, 20):
            w = scripted(steps=steps)
            w.player["money"] = max(w.player["money"], 50)
            nid = talk_to_someone(w)
            ask_round(w, nid)
            orig = informant.willing_pct
            informant.willing_pct = lambda w_, n_, r_, paid: 95 if paid else 5
            try:
                for a in opts(w, "seen"):
                    if not still_there(w, a):
                        continue
                    P.perform(w, a["id"])
                    if w.player.get("talking_to") != nid:
                        break
                    paid = opts(w, "seen_paid")
                    if not paid:
                        continue
                    before = (w.player["money"], w.npcs[nid]["money"])
                    n_log = len(w.flags["_roll_log"])
                    day = w.day
                    P.perform(w, paid[0]["id"])
                    if w.day != day:
                        continue          # 這一問剛好跨過天亮：每天的吃用、進帳也動了錢，比不出塞的那幾文
                    if w.player.get("talking_to") != nid:
                        break
                    hit = [r for r in w.flags["_roll_log"][n_log:] if r["tag"] == "inform_willing"][0]["hit"]
                    if hit:
                        self.assertEqual(w.player["money"], before[0] - informant.PAY)
                        self.assertEqual(w.npcs[nid]["money"], before[1] + informant.PAY)
                    else:
                        self.assertEqual((w.player["money"], w.npcs[nid]["money"]), before)
                    return
            finally:
                informant.willing_pct = orig
        self.fail("沒碰上被拒又可以塞錢的情形")

    def test_tip_off_only_when_they_meet(self):
        """出賣你的人記著要說；兩人沒碰在一處就不說，碰上了（都醒著）才說。"""
        w = scripted(steps=120)
        a, b = [i for i in sorted(w.npcs) if w.npcs[i]["status"] == "normal" and w.npcs[i]["location"]][:2]
        fid = w.add_fact("prying", {"pryer": "player", "about": b}, place=w.npcs[a]["location"], data={"via": a},
                         secrecy="private", importance=2, log=False, known_by=[a])
        w.npcs[a]["tip_off"] = {b: [fid, w.day]}
        others = [k for k in sorted(w.map["places"]) if k != w.npcs[a]["location"]]
        w.npcs[b]["location"] = others[0]
        informant.period_hook(w)
        self.assertNotIn(fid, w.npcs[b]["knows"])
        if P.asleep(w, a) or P.asleep(w, b):
            return
        w.npcs[b]["location"] = w.npcs[a]["location"]
        informant.period_hook(w)
        self.assertIn(fid, w.npcs[b]["knows"])
        self.assertEqual(w.npcs[b]["knows"][fid]["src"], a)
        self.assertNotIn("tip_off", w.npcs[a])

    def test_tip_off_forgotten(self):
        w = scripted(steps=120)
        a, b = [i for i in sorted(w.npcs) if w.npcs[i]["status"] == "normal"][:2]
        w.npcs[a]["tip_off"] = {b: ["nofact", w.day - informant.TIP_DAYS - 1]}
        informant.period_hook(w)
        self.assertNotIn("tip_off", w.npcs[a])

    def test_rolls_are_logged_with_kinds(self):
        w = scripted()
        tags = {r["tag"] for r in w.flags.get("_roll_log", []) if r["tag"].startswith("inform")}
        self.assertTrue(tags <= set(informant.TAGS))
        for r in w.flags.get("_roll_log", []):
            if r["tag"] in ("inform_lie", "inform_betray"):
                self.assertGreaterEqual(r["pct"], 1, "說謊、出賣下限 1%（沒有真正老實的人）")
                self.assertLessEqual(r["pct"], 40)

    def test_log_prints(self):
        import io
        from contextlib import redirect_stdout
        from types import SimpleNamespace

        from rpg import cli

        buf = io.StringIO()
        with redirect_stdout(buf):
            cli.cmd_inform(SimpleNamespace(seeds=1, first_seed=3, days=4, show=2, bg="peddler", policy="work", holdout=False))
        out = buf.getvalue()
        self.assertIn("肯說某人的下落", out)
        self.assertIn("塞給線人的錢", out)


if __name__ == "__main__":
    unittest.main()
