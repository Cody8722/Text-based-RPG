"""託人之後幫忙留意某人（rpg/informant.py 的「託人留意」，線人第三支）：
錢交到對方手上、只有託付之後親眼看見的才算、回報要照作息碰上玩家才說得出口、會忘、
沒有人託付時一擲也不擲、擲骰都記在隱藏日誌。"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))

from rpg import informant, player as P, sightings  # noqa: E402
from rpg.world import ROLL_KINDS  # noqa: E402
from test_informant import ask_round, opts, still_there, talk_to_someone  # noqa: E402
from test_reproducibility import scripted  # noqa: E402


class force:
    """暫時把某個機率函式換成固定值（只在這個測試裡）。"""

    def __init__(self, name, value):
        self.name, self.value = name, value

    def __enter__(self):
        self.orig = getattr(informant, self.name)
        setattr(informant, self.name, lambda *a, **k: self.value)

    def __exit__(self, *exc):
        setattr(informant, self.name, self.orig)


def entrust(w, accept=99):
    """找個醒著的人，託他留意一個不在眼前的人。回傳 (受託的人, 被留意的人)。"""
    nid = talk_to_someone(w)
    here = set(w.present_npcs(w.player["location"]))
    ref = next(r for r in sorted(w.npcs) if r != nid and r not in here and w.npcs[r]["status"] == "normal")
    w.player["money"] = max(w.player["money"], 50)
    with force("accept_pct", accept), force("betray_pct", 0):
        informant.h_watch(w, nid, ref)
    return nid, ref


class WatchTests(unittest.TestCase):
    def test_option_follows_the_whereabouts_question(self):
        """「託他留意」接在問過下落之後，同一行；託了以後那一行換成「有消息沒」。"""
        for steps in range(100, 260, 20):
            w = scripted(steps=steps)
            w.player["money"] = max(w.player["money"], 50)
            nid = talk_to_someone(w)
            self.assertFalse(opts(w, "entrust"), "還沒問過下落，不會先列託付")
            ask_round(w, nid)
            for a in opts(w, "seen"):
                if not still_there(w, a) or w.player.get("talking_to") != nid:
                    continue
                P.perform(w, a["id"])
                if w.player.get("talking_to") != nid:
                    break
                ent = opts(w, "entrust")
                if not ent:
                    continue
                self.assertEqual(ent[0]["group"], "ask")
                ref = ent[0]["id"].split(":")[1]
                with force("accept_pct", 99):
                    P.perform(w, ent[0]["id"])
                if ref in informant.entrusted(w, nid):
                    w.player["convo"] = {"nid": nid, "asked": {}, "turns": 0}      # 改天再找他說話
                    ids = [x["id"] for x in informant.talk_actions(w, nid, [ref])]
                    self.assertIn(f"entrust_news:{ref}", ids)
                    self.assertNotIn(f"entrust:{ref}", ids)
                    return
        self.fail("沒碰上可以託付的情形")

    def test_paying_moves_money_and_refusing_keeps_it(self):
        w = scripted(steps=140)
        before = w.player["money"]
        nid, ref = entrust(w, accept=1)
        if ref not in (w.npcs[nid].get("watch") or {}):
            self.assertEqual(w.player["money"], max(before, 50), "不肯就不收錢")
        w = scripted(steps=140)
        w.player["money"] = 50
        nid = talk_to_someone(w)
        here = set(w.present_npcs(w.player["location"]))
        ref = next(r for r in sorted(w.npcs) if r != nid and r not in here)
        his = w.npcs[nid]["money"]
        with force("accept_pct", 99), force("betray_pct", 0):
            log = len(w.flags["_roll_log"])
            informant.h_watch(w, nid, ref)
        hit = [r for r in w.flags["_roll_log"][log:] if r["tag"] == "watch_accept"][0]["hit"]
        if hit:
            self.assertEqual(w.player["money"], 50 - informant.WATCH_PAY)
            self.assertEqual(w.npcs[nid]["money"], his + informant.WATCH_PAY)
            self.assertIn(ref, w.npcs[nid]["watch"])
            self.assertIn(ref, informant.entrusted(w, nid))
        else:
            self.assertEqual(w.player["money"], 50)

    def test_reports_only_what_was_seen_after_and_only_face_to_face(self):
        """回報的是託付之後才看見的；說出口的那一刻，他跟你在同一處、醒著。世界不替他挪人。"""
        reports = 0
        for steps in (100, 140, 180, 220):
            w = scripted(steps=steps)
            nid, ref = entrust(w)
            if ref not in (w.npcs[nid].get("watch") or {}):
                continue
            since = tuple(w.npcs[nid]["watch"][ref]["since"])
            if "end_talk" in [a["id"] for a in P.available_actions(w)]:
                P.perform(w, "end_talk")
            with force("report_pct", 99), force("forget_pct", 0.1), force("lie_pct", 0):
                for _ in range(240):
                    if not (w.npcs[nid].get("watch") or {}).get(ref):
                        break
                    w.pending = None
                    acts = [a["id"] for a in P.available_actions(w)]
                    P.perform(w, "wait" if "wait" in acts else acts[0])
                    for b in w.feed:
                        if "你託我留意" in (b.get("text") or ""):
                            reports += 1
                            self.assertEqual(b.get("speaker"), nid)
                            self.assertIn(nid, b["here"], "回報的人就在你身邊")
                            self.assertEqual(w.npcs[nid]["location"], w.player["location"])
            fs = [f for f in w.facts.values() if f["type"] == "sighting" and f["data"].get("via") == "watch"]
            for f in fs:
                if f["truth"]:
                    self.assertGreater((f["day"], f["period"]), since, "託付之前看見的不算")
        self.assertGreater(reports, 0, "總該有一回碰上了、說了")

    def test_forgetting_and_asking(self):
        """忘了就從他心裡拿掉；你去問，他照實說忘了，你也就不再惦記。"""
        w = scripted(steps=160)
        nid, ref = entrust(w)
        if ref not in (w.npcs[nid].get("watch") or {}):
            self.skipTest("這回沒答應")
        w.npcs[nid]["watch"][ref]["checked"] = w.day - 1
        # 這裡驗的是「忘了以後」怎麼樣，不是骰子：直接讓那一擲落在「忘了」。
        # （99% 仍有 1% 擲不中，世界的骰子流一換就可能剛好擲到。）
        real = w.roll_logged
        w.roll_logged = lambda tag, pct, kind, **kw: True if tag == "watch_forget" else real(tag, pct, kind, **kw)
        try:
            informant.watch_hook(w)
        finally:
            del w.roll_logged
        self.assertNotIn(ref, w.npcs[nid].get("watch") or {})
        self.assertIn(ref, informant.entrusted(w, nid), "他忘了，你不知道")
        w.player["convo"] = {"nid": nid, "asked": {}, "turns": 0}
        informant.h_watch_news(w, nid, ref)
        self.assertNotIn(ref, informant.entrusted(w, nid))
        self.assertEqual(w.stats.get("watch_forgot_told"), 1)

    def test_no_dice_without_anyone_entrusted(self):
        w = scripted(steps=200)
        tags = {r["tag"] for r in w.flags.get("_roll_log", [])}
        self.assertFalse(tags & {"watch_forget", "watch_report"}, "沒人受託，一擲也不擲")

    def test_rolls_are_logged_with_their_kinds(self):
        w = scripted(steps=140)
        nid, ref = entrust(w)
        if ref in (w.npcs[nid].get("watch") or {}):
            w.npcs[nid]["watch"][ref]["checked"] = w.day - 1
            informant.watch_hook(w)
        log = [r for r in w.flags["_roll_log"] if r["tag"].startswith("watch_")]
        self.assertTrue(log)
        for r in log:
            self.assertEqual(r["who"], nid)
            self.assertEqual(r["about"], ref)
        lo, hi = ROLL_KINDS["choice"]
        for r in log:
            if r["tag"] == "watch_accept":
                self.assertTrue(lo <= r["pct"] <= hi)

    def test_seen_since_only_counts_later_slots(self):
        w = scripted(steps=200)
        nid = next(n for n in sorted(w.npcs) if sightings.book(w, n))
        full = sightings.book(w, nid)
        now = (w.day, w.period)
        self.assertEqual(sightings.book(w, nid, since=now), {})
        self.assertEqual(sightings.book(w, nid, since=(0, 0)), full)

    def test_playcheck_k2_catches_a_report_from_afar(self):
        """K2 真的抓得到：回報那一句的說話的人不在你身邊、或回報的是託付之前看見的。"""
        from rpg import playcheck as PC

        w = scripted(steps=140)
        nid, ref = entrust(w)
        fid = w.add_fact("sighting", {"who": ref, "witness": nid}, place=w.player["location"],
                         data={"via": "watch", "since": [w.day, w.period]}, truth=True, known_by=[nid], log=False)
        w.facts[fid]["day"], w.facts[fid]["period"] = w.day, w.period
        raw = [{"kind": "speech", "text": "……", "speaker": nid, "here": [], "tag": {"facts": [fid]}}]
        run = PC.Run(1, "peddler", "random", 1)
        PC._check_sightings_told(run, w, "x", raw)
        self.assertEqual(set(run.viol["K2"]), {"回報的是託付之前就看見的", "回報的人不在你身邊"})

    def test_debt_need_names_the_real_lender(self):
        """有難處（快到期的債）記下真正的債主：債主是當事人，不用別人告訴他；說法也照真的債主，不寫死某一個人。"""
        from rpg import dialogue, sim

        w = scripted(steps=40)
        nid = next(n for n in sorted(w.npcs) if w.npcs[n]["status"] == "normal" and n != "qian"
                   and not w.open_loans(borrower=n) and not w.npcs[n].get("bedridden"))
        lender = next(n for n in sorted(w.npcs) if n not in (nid, "qian") and w.npcs[n]["status"] == "normal")
        w.npcs[nid]["money"] = 0
        w.add_loan(lender, nid, 30, 1, 20)
        w.npcs[nid].pop("need_fact", None)
        sim.update_needs(w)
        fid = (w.npcs[nid].get("need_fact") or {}).get("need:debt")
        self.assertIsNotNone(fid)
        f = w.facts[fid]
        self.assertEqual(f["roles"].get("lender"), lender)
        self.assertIn(w.name(lender), f["data"]["text"])
        self.assertTrue(dialogue.party_to(w, lender, [f]), "債主不用別人告訴")

    def test_log_prints(self):
        import contextlib
        import io

        from types import SimpleNamespace

        from rpg import cli

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            cli.cmd_watch(SimpleNamespace(seeds=1, first_seed=3, days=6, show=1, bg="peddler", policy="work", holdout=False))
        self.assertIn("託人留意", out.getvalue())
        self.assertIn("肯答應幫忙留意", out.getvalue())


if __name__ == "__main__":
    unittest.main()
