"""坊門、市、夜禁與巡夜（rpg/night.py，地圖第 4 支）。"""

import unittest

import support  # noqa: F401  （載入時擋保留種子）

from rpg import night, player as player_mod, sim, townmap
from rpg.content.locations import LOCATIONS
from rpg.world import TICKS_PER_DAY, TICKS_PER_PERIOD, new_world


def deep_night(w):
    """把時間推到下一個深夜（第 5 個時辰）剛開始。"""
    while w.period != 5:
        sim.advance(w, 1)
        w.pending = None


def gate_pair(w):
    """玩家所在地點旁邊，一個要出入坊門才到得了的地方。"""
    here = w.player["location"]
    for q in townmap.neighbors(w, here):
        if night.crosses_gate(w, here, q) and not LOCATIONS[q].get("open"):
            return here, q
    return here, None


class MarketHoursTests(unittest.TestCase):
    def test_nobody_heads_to_market_outside_hours(self):
        """開市前、收市後，照作息沒有人要去市集（擺攤的回住處、其他人回家）。"""
        for s in range(1, 9):
            w = new_world(s, "scholar")
            for _ in range(18):
                sim.advance(w, TICKS_PER_PERIOD)
                w.pending = None
                for p in range(6):
                    if p in night.MARKET_OPEN:
                        continue
                    for n in w.npcs.values():
                        if n["status"] == "normal":
                            self.assertNotEqual(sim.npc_location(w, n, p), "market", (s, n["id"], p))

    def test_old_town_market_unchanged(self):
        w = new_world(3, "scholar", map_version=0)
        self.assertTrue(night.market_open(w, 0))
        self.assertFalse(night.gate_shut(w, 5))
        self.assertFalse(night.curfew(w))


class WardGateTests(unittest.TestCase):
    def setup_gate(self):
        for s in range(1, 30):
            w = new_world(s, "scholar")
            for loc in LOCATIONS:
                w.player["location"] = loc
                deep_night(w)
                w.player["location"] = loc
                here, q = gate_pair(w)
                if q:
                    return w, here, q
        self.fail("找不到要過坊門的鄰居")

    def test_closed_gate_opens_a_choice(self):
        w, here, q = self.setup_gate()
        clock = w.clock
        player_mod.perform(w, f"move:{q}")
        self.assertEqual(w.pending["kind"], "ward_gate")
        self.assertEqual(w.player["location"], here)
        self.assertEqual(w.clock, clock, "走到門前才知道，還沒花時間")
        ids = [a["id"] for a in player_mod.available_actions(w)]
        # 說情、翻牆、回頭一定有；守門的在家才塞得了錢，門這一側有人家才求得了借宿（test_gate_night_ways）
        self.assertEqual([i for i in ids if i in ("pend:plead", "pend:climb", "pend:leave")],
                         ["pend:plead", "pend:climb", "pend:leave"])
        self.assertTrue(set(ids) <= {"pend:plead", "pend:bribe", "pend:climb", "pend:lodge", "pend:leave"}, ids)

    def test_gate_line_follows_state(self):
        """走到關著的坊門前：句子照當下的狀態組（第七輪前 Cody 定：拿掉輪替）。
        今晚第幾回、剛才敲門被拒，句子跟著變；狀態一樣，句子就一樣；措辭記性不進世界雜湊。"""
        from rpg import outcomes
        w, here, q = self.setup_gate()
        player_mod.perform(w, f"move:{q}")
        first = " ".join(b["text"] for b in w.feed)
        self.assertIn("得出入", first)
        self.assertIn("坊門", first)
        player_mod.perform(w, "pend:leave")
        player_mod.perform(w, f"move:{q}")
        second = " ".join(b["text"] for b in w.feed)
        self.assertIn("還閂著", second)
        self.assertIn("第二回", second)
        hash_now = w.state_hash()
        w.text.pop("gate_visits", None)
        w.text.pop("gate_nights", None)
        self.assertEqual(w.state_hash(), hash_now)
        # 同樣的狀態寫出同樣的話（只讀狀態，不擲骰、不碰 world.rng）
        rng = w.rng.getstate()
        w.text.pop("gate_nights", None)
        a = outcomes.gate_shut_text(w, here, q, q)
        w.text.pop("gate_visits", None)
        w.text.pop("gate_nights", None)
        b = outcomes.gate_shut_text(w, here, q, q)
        self.assertEqual(a, b)
        self.assertEqual(w.rng.getstate(), rng)

    def test_gate_line_after_refused(self):
        """剛敲門沒人開，再走到門前時說的是這件事；轉身回去也說得出原因。"""
        w, here, q = self.setup_gate()
        player_mod.perform(w, f"move:{q}")
        w.flags.setdefault("_roll_log", []).append(
            {"tag": "ward_plead", "hit": False, "day": w.day, "period": w.period, "place": here, "pct": 40})
        player_mod.perform(w, "pend:leave")
        leave = " ".join(b["text"] for b in w.feed)
        self.assertIn("敲不開", leave)
        player_mod.perform(w, f"move:{q}")
        again = " ".join(b["text"] for b in w.feed)
        self.assertIn("剛才敲門沒人肯開", again)

    def test_gate_line_rain_and_errand(self):
        """下雨、去抓藥：門前那句說得出來，轉身回去也說藥只好天亮再抓。"""
        from rpg import outcomes
        w, here, q = self.setup_gate()
        w.weather = "雨"
        t = outcomes.gate_shut_text(w, here, q, "pharmacy")
        self.assertIn("雨", t)
        self.assertIn("抓藥", t)
        self.assertIn("天亮再去抓", outcomes.gate_leave_text(w, here, "pharmacy"))

    def test_leave_stays_and_plead_rolls_logged(self):
        w, here, q = self.setup_gate()
        player_mod.perform(w, f"move:{q}")
        player_mod.perform(w, "pend:leave")
        self.assertEqual(w.player["location"], here)
        self.assertIsNone(w.pending)
        player_mod.perform(w, f"move:{q}")
        player_mod.perform(w, "pend:plead")
        tags = [r["tag"] for r in w.flags["_roll_log"]]
        self.assertIn("ward_plead", tags)
        self.assertIn(w.player["location"], (here, q))

    def test_plead_label_covers_the_walk(self):
        w, here, q = self.setup_gate()
        player_mod.perform(w, f"move:{q}")
        want = player_mod.GATE_TICKS["plead"] + townmap.move_ticks(w, here, q)
        self.assertEqual(player_mod.action_ticks("pend:plead", w), want)

    def test_daytime_no_gate(self):
        w = new_world(5, "scholar")
        sim.advance(w, TICKS_PER_PERIOD)
        w.pending = None
        if w.period in night.GATE_SHUT:
            sim.advance(w, TICKS_PER_PERIOD)
        here = w.player["location"]
        for q in townmap.neighbors(w, here):
            self.assertFalse(night.gate_shut(w) and night.crosses_gate(w, here, q))


class CurfewTests(unittest.TestCase):
    def test_fine_goes_to_the_guard(self):
        w = new_world(8, "scholar")
        w.player["money"] = 50
        guard = night.on_patrol(w)[0]
        before = w.money(guard) + w.player["money"]
        got = night.fine(w, "player", guard)
        self.assertGreater(got, 0)
        self.assertEqual(w.money(guard) + w.player["money"], before, "罰的錢不憑空消失")
        self.assertTrue(any(f["type"] == "curfew_fine" for f in w.facts.values()))

    def test_errand_gets_let_go_more_often(self):
        self.assertGreater(night.ERRAND_LET_GO_PCT, night.LET_GO_PCT)
        w = new_world(8, "scholar")
        self.assertTrue(night.errand(w, "player", "pharmacy"))
        self.assertFalse(night.errand(w, "player", "tavern"))

    def test_curfew_rolls_logged_for_player(self):
        hits = 0
        for s in range(1, 13):
            w = new_world(s, "scholar")
            deep_night(w)
            here = w.player["location"]
            q = next((q for q in townmap.neighbors(w, here) if not night.crosses_gate(w, here, q)
                      and not LOCATIONS[q].get("open")), None)
            if not q:
                continue
            player_mod.perform(w, f"move:{q}")
            hits += sum(1 for r in w.flags.get("_roll_log", []) if r["tag"] == "curfew_patrol")
        self.assertGreater(hits, 0)

    def test_npcs_get_fined_sometimes_and_money_is_kept(self):
        fines = 0
        for s in range(1, 9):
            w = new_world(s, "scholar")
            for _ in range(10 * 6):
                sim.advance(w, TICKS_PER_PERIOD)
                w.pending = None
            fines += sum(1 for f in w.facts.values() if f["type"] == "curfew_fine")
            for f in w.facts.values():
                if f["type"] == "curfew_fine":
                    self.assertIn(f["roles"]["guard"], night.PATROL)
        self.assertGreater(fines, 0)

    def test_quiet_deep_night(self):
        """深夜比入夜在街上走動的人少（夜禁、坊門）。"""
        moved = {4: 0, 5: 0}
        for s in range(1, 7):
            w = new_world(s, "scholar")
            for _ in range(6 * 8):
                before = {k: n.get("location") for k, n in w.npcs.items()}
                sim.advance(w, TICKS_PER_PERIOD)
                w.pending = None
                if w.period in moved:
                    moved[w.period] += sum(1 for k, n in w.npcs.items()
                                           if n["status"] == "normal" and n.get("location") != before.get(k))
        self.assertLess(moved[5], moved[4])


def last_tick_of_night(w):
    """把時間推到深夜的最後一格：下一格就天亮。"""
    deep_night(w)
    while (w.clock + 1) % TICKS_PER_DAY:
        sim.advance(w, 1)
        w.pending = None


class GateAtDawnTests(unittest.TestCase):
    """第六輪試玩：深夜在坊門前說情、翻牆，敲門翻牆的工夫跨過了天亮。
    門前那一刻（深夜）就決定過不過得去、會不會被巡夜撞見；說完了才讓時間往前推，換日的句子排在後面。"""

    def cases(self):
        out = []
        for s in range(1, 40):
            w = new_world(s, "scholar")
            last_tick_of_night(w)
            here, q = gate_pair(w)
            if q:
                out.append((s, here, q))
            if len(out) >= 8:
                break
        self.assertTrue(out)
        return out

    def play(self, s, here, q, choice):
        w = new_world(s, "scholar")
        last_tick_of_night(w)
        w.player["location"] = here
        w.player["money"] = 60
        player_mod.perform(w, f"move:{q}")
        self.assertEqual((w.pending or {}).get("kind"), "ward_gate", s)
        mark = len(w.flags.get("_roll_log", []))
        day = w.day
        beats = player_mod.perform(w, f"pend:{choice}")
        return w, beats, w.flags.get("_roll_log", [])[mark:], day

    def check(self, w, beats, rolls, day):
        for r in rolls:
            if r["tag"] in ("ward_plead", "ward_climb", "ward_climb_seen"):
                self.assertIn(r["period"], night.GATE_SHUT, r)
                self.assertEqual(r["day"], day, r)
        dawn = next((i for i, b in enumerate(beats) if b["kind"] == "day"), None)
        self.assertIsNotNone(dawn, "這一步應該跨過天亮")
        for b in beats[dawn + 1:]:
            if b["kind"] == "action":
                self.assertFalse(any(x in b["text"] for x in ("巡夜", "夜禁", "不肯開", "放你過去", "翻過牆頭")), b["text"])
        for f in w.facts.values():
            if f["type"] == "curfew_fine" and f["roles"]["who"] == "player":
                self.assertEqual(f["day"], day, "罰錢發生在深夜，不在清晨")

    def test_plead_decided_before_dawn(self):
        for s, here, q in self.cases():
            self.check(*self.play(s, here, q, "plead"))

    def test_climb_decided_before_dawn(self):
        for s, here, q in self.cases():
            for k in range(6):          # 換幾次亂數，翻牆成敗、被不被看見都碰得到
                w, beats, rolls, day = self.play(s, here, q, "climb") if k == 0 else self.play_alt(s, here, q, k)
                self.check(w, beats, rolls, day)

    def play_alt(self, s, here, q, k):
        w = new_world(s, "scholar")
        last_tick_of_night(w)
        w.player["location"] = here
        w.player["money"] = 60
        player_mod.perform(w, f"move:{q}")
        for _ in range(k):
            w.rng.random()
        mark = len(w.flags.get("_roll_log", []))
        day = w.day
        beats = player_mod.perform(w, "pend:climb")
        return w, beats, w.flags.get("_roll_log", [])[mark:], day

    def test_fine_before_dawn_summary(self):
        """翻牆被巡夜撞見罰了錢：罰錢那句在天亮之前，清晨之後說的錢數已經是罰過的。"""
        seen = 0
        for s, here, q in self.cases():
            for k in range(30):
                w, beats, rolls, day = self.play_alt(s, here, q, k)
                if any(r["tag"] == "ward_climb_seen" and r["hit"] for r in rolls):
                    seen += 1
                    dawn = next(i for i, b in enumerate(beats) if b["kind"] == "day")
                    fine_at = next(i for i, b in enumerate(beats) if "巡夜" in b["text"])
                    self.assertLess(fine_at, dawn)
        self.assertGreater(seen, 0)


class PatrolCallTests(unittest.TestCase):
    """第六輪試玩第 12 項：沒認得的巡夜的人叫身分（「巡夜的衙役」），不是「巡夜的一個巡檢所捕頭」。"""

    def test_stranger_guard_called_by_role(self):
        from rpg.content import text as T

        w = new_world(8, "scholar")
        for g in night.PATROL:
            if g in w.player["met"]:
                w.player["met"].remove(g)
            self.assertEqual(T.seen_noun(w, g), w.npcs[g]["role"])
            self.assertNotIn("一個", T.seen_noun(w, g))

    def test_curfew_lines_read_right(self):
        seen = 0
        for s in range(1, 40):
            w = new_world(s, "scholar")
            deep_night(w)
            here = w.player["location"]
            q = next((q for q in townmap.neighbors(w, here) if not night.crosses_gate(w, here, q)
                      and not LOCATIONS[q].get("open")), None)
            if not q:
                continue
            for k in range(20):
                w2 = new_world(s, "scholar")
                deep_night(w2)
                for _ in range(k):
                    w2.rng.random()
                beats = player_mod.perform(w2, f"move:{q}")
                for b in beats:
                    if "巡夜的" in b["text"]:
                        seen += 1
                        self.assertNotIn("巡夜的一個", b["text"])
        self.assertGreater(seen, 0)


if __name__ == "__main__":
    unittest.main()
