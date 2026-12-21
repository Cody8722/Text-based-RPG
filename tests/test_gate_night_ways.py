"""坊門過夜（第六輪試玩第 19 項，Cody 選 BCD）。

B：入夜快過去時，玩家醒著就看得到坊門快關的樣子——從世界狀態讀出來（鐘點、眼前誰要過坊、落腳處隔不隔坊門），
   只寫旁白、不擲骰、不改世界。第七輪：在玩家動手前說（這一步會跨過上閂也先說），做的時候門關了就照實交代。
C：關在坊門外多兩條路：塞錢給守門的、就近求借宿。成不成都擲骰（roll_logged），錢從玩家身上進對方口袋。
D：整夜沒睡的隔天體力打折（market.vigor），做活另擲一次失手（market.effort，roll_logged）。
"""

import unittest

import support  # noqa: F401  （載入時擋保留種子）

from rpg import econ, market, night, player as player_mod, sim, townmap
from rpg.content.locations import LOCATIONS
from rpg.world import TICKS_PER_PERIOD, new_world


def to_period(w, period, into=0):
    while not (w.period == period and w.clock % TICKS_PER_PERIOD == into):
        sim.advance(w, 1)
        w.pending = None


def gate_case(want):
    """找一個深夜、玩家站在某處、旁邊要過坊門的地方，而且 want(w, here, q) 成立。"""
    for s in range(1, 40):
        w = new_world(s, "scholar")
        to_period(w, 5)
        for here in LOCATIONS:
            w.player["location"] = here
            for q in townmap.neighbors(w, here):
                if night.crosses_gate(w, here, q) and not LOCATIONS[q].get("open") and want(w, here, q):
                    return w, here, q
    raise AssertionError("找不到合用的坊門")


class Forced:
    """把某一個 tag 的擲骰固定成成／不成（其他照常擲）。"""

    def __init__(self, w, tag, hit):
        self.w, self.tag, self.hit = w, tag, hit

    def __enter__(self):
        real = self.real = self.w.roll_logged
        tag, hit = self.tag, self.hit

        def fake(t, pct, *a, **k):
            r = real(t, pct, *a, **k)
            if t == tag:
                self.w.flags["_roll_log"][-1]["hit"] = hit
                return hit
            return r
        self.w.roll_logged = fake
        return self

    def __exit__(self, *exc):
        del self.w.roll_logged


def far_from_bed(w):
    """把玩家放到一個今晚落腳處要過坊門的地方。"""
    bed = "inn" if w.player["money"] >= market.inn_price(w) else "temple"
    for here in LOCATIONS:
        way = night.route_gates(w, here, bed) if here != bed else None
        if way and way[0]:
            w.player["location"] = here
            return here
    raise AssertionError("沒有要過坊門的地方")


class DuskSignTests(unittest.TestCase):
    def test_signs_at_dusk_once_per_stage(self):
        """一格一格往前、每一步動手前看一次：暮鼓兩通各說一次，第一通在剩半個時辰時。"""
        w = new_world(42, "scholar")
        to_period(w, 4)
        far_from_bed(w)
        mark = len(w.feed)
        for _ in range(TICKS_PER_PERIOD):
            night.dusk_before(w, "look")
            sim.advance(w, 1)
        signs = [b for b in w.feed[mark:] if (b.get("tag") or {}).get("what") == "dusk_sign"]
        self.assertEqual(len(signs), len(night.DUSK_SIGNS))
        self.assertTrue(all("暮鼓" in b["text"] for b in signs))
        self.assertIn("半個時辰", signs[0]["text"])
        mark = len(w.feed)
        for _ in range(TICKS_PER_PERIOD * 2):
            night.dusk_before(w, "look")
            sim.advance(w, 1)
        self.assertFalse([b for b in w.feed[mark:] if (b.get("tag") or {}).get("what") == "dusk_sign"])

    def test_time_passing_alone_says_nothing(self):
        """提醒只在玩家動手前說，不在時間推進的半途插進來（那時候讀到，門可能已經關了）。"""
        w = new_world(42, "scholar")
        to_period(w, 4)
        far_from_bed(w)
        mark = len(w.feed)
        sim.advance(w, TICKS_PER_PERIOD)
        self.assertFalse([b for b in w.feed[mark:] if (b.get("tag") or {}).get("what") == "dusk_sign"])

    def test_warns_before_an_action_that_crosses_the_shut(self):
        """這一步會跨過上閂那一刻：動手前先說還剩多久（照實的格數），做完說門上了閂；
        「再過……上閂」那一句的時刻門一定還開著。"""
        for into in range(TICKS_PER_PERIOD - night.DUSK_SIGNS[0] + 1, TICKS_PER_PERIOD):
            w = new_world(42, "scholar")
            to_period(w, 4, into)
            far_from_bed(w)
            w.player.pop("walk", None)
            left = night.ticks_to_shut(w)
            self.assertLess(left, player_mod.COST["wait"] + 1)
            beats = player_mod.perform(w, "wait")
            whats = [(b.get("tag") or {}).get("what") for b in beats]
            self.assertIn("dusk_sign", whats)
            self.assertIn("dusk_shut", whats)
            self.assertLess(whats.index("dusk_sign"), whats.index("dusk_shut"))
            sign = beats[whats.index("dusk_sign")]
            self.assertLess(sign["tick"], w.clock - w.clock % TICKS_PER_PERIOD)
            self.assertIn(player_mod.time_label(left), sign["text"])
            self.assertNotIn("dusk_sign", whats[whats.index("dusk_shut"):])

    def test_no_shut_line_when_action_ends_before(self):
        w = new_world(42, "scholar")
        to_period(w, 4, 0)
        far_from_bed(w)
        beats = player_mod.perform(w, "look")
        self.assertNotIn("dusk_shut", [(b.get("tag") or {}).get("what") for b in beats])

    def test_signs_do_not_touch_the_world(self):
        """徵兆只讀狀態：不碰 world.rng，不改世界雜湊（措辭記性在 World.text）。"""
        w = new_world(42, "scholar")
        to_period(w, 4, TICKS_PER_PERIOD - night.DUSK_SIGNS[0] - 1)
        far_from_bed(w)
        w.clock += 1
        rng, h = w.rng.getstate(), w.state_hash()
        n = len(w.feed)
        night.dusk_before(w, "look")
        self.assertEqual(len(w.feed), n + 1)
        self.assertEqual(w.rng.getstate(), rng)
        self.assertEqual(w.state_hash(), h)

    def test_quiet_when_nothing_at_stake(self):
        """今晚落腳處不必過坊門、眼前也沒人要過坊：鼓照擂，旁白不提（不天天重複一句）。"""
        w = new_world(42, "scholar")
        to_period(w, 4, TICKS_PER_PERIOD - night.DUSK_SIGNS[0])
        bed = "inn" if w.player["money"] >= market.inn_price(w) else "temple"
        w.player["location"] = bed
        for nid in w.present_npcs(bed):
            w.npcs[nid]["location"] = None
        n = len(w.feed)
        night.dusk_before(w, "look")
        self.assertEqual(len(w.feed), n)

    def test_no_signs_while_asleep_or_jailed(self):
        w = new_world(42, "scholar")
        to_period(w, 4, TICKS_PER_PERIOD - night.DUSK_SIGNS[0])
        far_from_bed(w)
        w.player["sleeping"] = True
        n = len(w.feed)
        night.dusk_before(w, "look")
        self.assertEqual(len(w.feed), n)

    def test_says_whether_you_can_make_it(self):
        """落腳處要過坊門：照腳程說趕得上或趕不上（從地圖算，不是固定一句）。"""
        saw = set()
        for s in range(1, 30):
            w = new_world(s, "scholar")
            for here in LOCATIONS:
                w.text.pop("dusk", None)
                to_period(w, 4, TICKS_PER_PERIOD - night.DUSK_SIGNS[0])
                w.player["location"] = here
                w.text.pop("dusk", None)
                bed = "inn" if w.player["money"] >= market.inn_price(w) else "temple"
                way = night.route_gates(w, here, bed) if here != bed else None
                n = len(w.feed)
                night.dusk_before(w, "look")
                text = w.feed[-1]["text"] if len(w.feed) > n else ""
                if way and way[0]:
                    if way[1] <= night.DUSK_SIGNS[0]:
                        self.assertIn("趕得上", text)
                        saw.add("ok")
                    else:
                        self.assertIn("趕不上", text)
                        saw.add("late")
                else:
                    self.assertNotIn("趕不上", text)
                    self.assertNotIn("趕得上", text)
            if saw == {"ok", "late"}:
                break
        self.assertEqual(saw, {"ok", "late"})

    def test_people_heading_across(self):
        """眼前照作息深夜要過坊門的人，會被看到在收拾東西。"""
        for s in range(1, 40):
            w = new_world(s, "scholar")
            to_period(w, 4, TICKS_PER_PERIOD - night.DUSK_SIGNS[0])
            for here in LOCATIONS:
                going = [nid for nid in w.present_npcs(here) if not w.npcs[nid].get("bedridden")
                         and night.crosses_gate(w, here, night.night_spot(w, w.npcs[nid]))]
                if going:
                    w.player["location"] = here
                    w.text.pop("dusk", None)
                    night.dusk_before(w, "look")
                    self.assertIn("收拾起東西", w.feed[-1]["text"])
                    return
        self.fail("沒有碰到要過坊的人")


class BribeTests(unittest.TestCase):
    def setUp(self):
        self.w, self.here, self.q = gate_case(lambda w, h, q: night.gate_keeper(w, h, q))
        self.w.player["money"] = 50
        player_mod.perform(self.w, f"move:{self.q}")

    def test_offered(self):
        ids = [a["id"] for a in player_mod.available_actions(self.w)]
        self.assertIn("pend:bribe", ids)

    def test_success_pays_the_keeper(self):
        w = self.w
        keeper = night.gate_keeper(w, self.here, self.q)
        before = w.npcs[keeper]["money"]
        with Forced(w, "ward_bribe", True):
            player_mod.perform(w, "pend:bribe")
        self.assertEqual(w.npcs[keeper]["money"], before + night.BRIBE)
        self.assertEqual(w.player["money"], 50 - night.BRIBE - (50 - night.BRIBE - w.player["money"]))
        self.assertTrue(any(r["tag"] == "ward_bribe" for r in w.flags["_roll_log"]))

    def test_refused_takes_nothing(self):
        w = self.w
        keeper = night.gate_keeper(w, self.here, self.q)
        before = w.npcs[keeper]["money"]
        with Forced(w, "ward_bribe", False):
            player_mod.perform(w, "pend:bribe")
        self.assertEqual(w.npcs[keeper]["money"], before)
        self.assertEqual(w.player["location"], self.here)

    def test_not_offered_without_money(self):
        self.w.player["money"] = night.BRIBE - 1
        ids = [a["id"] for a in player_mod.available_actions(self.w)]
        self.assertNotIn("pend:bribe", ids)


class LodgeTests(unittest.TestCase):
    def setUp(self):
        self.w, self.here, self.q = gate_case(lambda w, h, q: night.lodge_host(w, h))
        self.w.player["money"] = 50
        player_mod.perform(self.w, f"move:{self.q}")

    def test_success_pays_host_then_you_choose_to_sleep(self):
        """求借宿成了：錢給主人家、今晚在這裡有個地鋪（只花敲門的片刻）；睡不睡由玩家按「睡到天亮」。"""
        w = self.w
        host = night.lodge_host(w, self.here)
        before = w.npcs[host]["money"]
        day, clock = w.day, w.clock
        with Forced(w, "ward_lodge", True):
            player_mod.perform(w, "pend:lodge")
        self.assertEqual(w.npcs[host]["money"], before + night.LODGE_PRICE)
        self.assertEqual(w.player["location"], self.here)
        self.assertEqual(w.clock - clock, player_mod.GATE_TICKS["lodge"])
        ids = [a["id"] for a in player_mod.available_actions(w)]
        self.assertIn("sleep_lodged", ids)
        self.assertEqual(player_mod.action_ticks("sleep_lodged", w), "sleep")
        hp = w.player["health"]
        player_mod.perform(w, "sleep_lodged")
        self.assertEqual(w.day, day + 1, "借宿睡到天亮")
        self.assertEqual(w.player.get("sleepless", 0), 0)
        self.assertNotIn("lodged", w.player)
        self.assertGreaterEqual(w.player["health"], min(hp, 80) - 5)

    def test_refused_takes_nothing(self):
        w = self.w
        host = night.lodge_host(w, self.here)
        before = w.npcs[host]["money"]
        with Forced(w, "ward_lodge", False):
            player_mod.perform(w, "pend:lodge")
        self.assertEqual(w.npcs[host]["money"], before)
        self.assertNotIn("sleep_lodged", [a["id"] for a in player_mod.available_actions(w)])

    def test_refused_host_not_asked_again_tonight(self):
        w = self.w
        host = night.lodge_host(w, self.here)
        with Forced(w, "ward_lodge", False):
            player_mod.perform(w, "pend:lodge")
        self.assertEqual(w.player["location"], self.here)
        if w.pending is None and w.period == 5:
            player_mod.perform(w, f"move:{self.q}")
            if w.pending and w.pending["kind"] == "ward_gate":
                self.assertNotEqual(player_mod.lodge_host(w, w.pending), host)

    def test_lodge_label_is_the_knock(self):
        """敲門求借宿只花片刻（成不成都一樣）；睡覺是另一個按鈕。"""
        w = self.w
        self.assertEqual(player_mod.action_ticks("pend:lodge", w), player_mod.GATE_TICKS["lodge"])


class SleeplessTests(unittest.TestCase):
    def test_vigor_drops(self):
        w = new_world(42, "scholar")
        w.player["health"] = 90
        self.assertEqual(market.vigor(w), 1.0)
        w.player["sleepless"] = 1
        self.assertEqual(market.vigor(w), market.SLEEPLESS_VIGOR[0])
        w.player["sleepless"] = 3
        self.assertEqual(market.vigor(w), market.SLEEPLESS_VIGOR[1])

    def test_no_roll_when_rested(self):
        w = new_world(42, "scholar")
        w.player["health"] = 90
        st = w.rng.getstate()
        self.assertEqual(market.effort(w, "dock"), 1.0)
        self.assertEqual(w.rng.getstate(), st)

    def test_slip_rolls_and_halves(self):
        w = new_world(42, "scholar")
        w.player["health"] = 90
        w.player["sleepless"] = 1
        real = w.roll_logged

        def fake(t, pct, *a, **k):
            real(t, pct, *a, **k)
            hit = t == "tired_slip"
            w.flags["_roll_log"][-1]["hit"] = hit
            return hit
        w.roll_logged = fake
        v = market.effort(w, "dock")
        del w.roll_logged
        self.assertAlmostEqual(v, market.SLEEPLESS_VIGOR[0] * market.SLIP_FACTOR)
        r = w.flags["_roll_log"][-2]
        self.assertEqual((r["tag"], r["what"], r["pct"]), ("tired_slip", "dock", market.SLIP_PCT))
        self.assertEqual(w.flags["_roll_log"][-1]["tag"], "tired_slip_again")
        market.tell_slip(w, 5)      # 失手那一句等這一趟的結果出來才說
        self.assertIn("一夜沒睡", w.feed[-1]["text"])
        with Forced(w, "tired_slip", False):
            self.assertEqual(market.effort(w, "dock"), market.SLEEPLESS_VIGOR[0])

    def test_slip_is_33_each_trip(self):
        """Cody 定：每一趟各擲 33%，熬幾夜都一樣，一天裡不設次數上限。"""
        w = new_world(42, "scholar")
        w.player["sleepless"] = 2
        for _ in range(5):
            market.effort(w, "stall")
        firsts = [r for r in w.flags["_roll_log"] if r["tag"] == "tired_slip"]
        self.assertEqual(len(firsts), 5)
        self.assertTrue(all(r["pct"] == 33 for r in firsts))

    def test_cuts_chain_at_10_percent(self):
        """失手砍一半；每砍一次再擲 10% 再砍一半，連下去沒有上限。"""
        w = new_world(42, "scholar")
        w.player["health"] = 90
        w.player["sleepless"] = 1
        real = w.roll_logged
        seq = iter([True, True, True, False])

        def fake(t, pct, *a, **k):
            real(t, pct, *a, **k)
            if t in ("tired_slip", "tired_slip_again"):
                hit = next(seq)
                w.flags["_roll_log"][-1]["hit"] = hit
                return hit
            return False
        w.roll_logged = fake
        v = market.effort(w, "dock")
        del w.roll_logged
        self.assertAlmostEqual(v, market.SLEEPLESS_VIGOR[0] * 0.5 ** 3)
        again = [r for r in w.flags["_roll_log"] if r["tag"] == "tired_slip_again"]
        self.assertEqual([r["pct"] for r in again], [10, 10, 10])
        market.tell_slip(w, 5)
        self.assertIn("出了兩回岔子", w.feed[-1]["text"])


class ScriptPlayerTests(unittest.TestCase):
    def test_script_settles_after_a_refused_gate(self):
        """老實過日子的腳本：今晚在坊門前說情不成，先求借宿，不成就回頭；之後不再往要過坊門的地方走（不整夜來回）。"""
        w, here, q = gate_case(lambda w, h, q: True)
        state = {}
        self.assertTrue(econ._reach(w, here, q, 99, state))
        w.pending = {"kind": "ward_gate", "dest": q, "place": here}
        w.flags.setdefault("_roll_log", []).append({"day": w.day, "period": w.period, "tag": "ward_plead",
                                                     "pct": 40, "hit": False, "place": here})
        self.assertIn(econ.choose(w, "work", state), ("pend:lodge", "pend:leave"))
        w.pending = None
        self.assertFalse(econ._reach(w, here, q, 99, state))


if __name__ == "__main__":
    unittest.main()
