"""上元燈節人擠人時走散（rpg/lost.py）：只在燈節、只在結伴的人擠在一起時擲骰；走散的是比較容易走失的那個；
被人潮帶到看燈的去處、不是帶到玩家身邊；找回各自擲骰、天亮各自回去；玩家剛好在身邊可以幫著喊人；同種子一定一樣。"""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(__file__))

from support import new_world  # noqa: E402

from rpg import festival, lost, player as P, sim  # noqa: E402
from rpg.world import TICKS_PER_DAY, TICKS_PER_PERIOD  # noqa: E402


def to(w, day: int, period: int):
    target = (day - 1) * TICKS_PER_DAY + period * TICKS_PER_PERIOD
    while w.clock < target:
        w.pending = None
        sim.advance(w, target - w.clock)
    w.pending = None


def lantern_world(seed=5, arrive=12):
    w = new_world(seed, "peddler")
    w.flags["_almanac_arrive"] = arrive          # 抵達那天是正月十三：明天起是燈節
    return w


def always(w):
    """這一段只驗流程：每一次擲骰都當成成了（不消耗世界亂數）。"""
    w.roll = lambda pct, kind, lo=None, hi=None: True


def crowd_at(w, spot="market", pair=("aniu", "xiaohu")):
    """燈節頭一晚入夜：讓一對結伴的人和一群人都在 spot 看燈（人擠人）。"""
    to(w, w.day + 1, 4)
    rec = w.flags["_lantern"]["4"]
    others = [x for x in sorted(w.npcs) if x not in pair and w.npcs[x]["status"] == "normal"
              and not w.npcs[x].get("bedridden")][:5]
    for nid in list(pair) + others:
        n = w.npcs[nid]
        n["status"] = "normal"
        n["location"] = spot
        n.pop("road", None)
        rec[nid] = spot
    a, b = pair
    w.npcs[a]["opinions"][b] = 70
    w.npcs[b]["opinions"][a] = 70
    w.player["location"] = "dock"
    return w


class NoFestivalTests(unittest.TestCase):
    def test_no_rolls_outside_lantern_nights(self):
        w = lantern_world()
        to(w, w.day, 5)                          # 正月十三深夜：不是燈節
        self.assertNotIn("_lost", w.flags)
        self.assertNotIn("_lost_log", w.flags)
        self.assertEqual(lost.together(w), [])

    def test_old_town_never(self):
        w = new_world(5, "peddler", map_version=0)
        w.flags["_almanac_arrive"] = 12
        to(w, w.day + 1, 5)
        self.assertNotIn("_lost", w.flags)


class DriftTests(unittest.TestCase):
    def test_child_is_the_one_swept_away_to_a_lantern_spot(self):
        w = crowd_at(lantern_world())
        self.assertIn(("aniu", "xiaohu", "market", lost.street.crowd(w, "market")), lost.together(w))
        always(w)
        lost.drift(w)
        c = w.flags["_lost"][0]
        self.assertEqual((c["who"], c["with"], c["from"]), ("xiaohu", "aniu", "market"))   # 孩子比較容易被人潮帶開
        self.assertIn(c["at"], festival.APPEAL)
        f = w.facts[c["fid"]]
        self.assertEqual(f["type"], "lost_in_crowd")
        self.assertIn(c["fid"], w.npcs["aniu"]["knows"])
        self.assertNotIn(c["fid"], w.player["knows"], "玩家不在場，看不到")

    def test_who_and_where_ignore_the_player(self):
        """世界不把人挪到玩家眼前：玩家站在哪裡，誰走散、被帶到哪裡都一樣。"""
        base = crowd_at(lantern_world())
        got = []
        for loc in ("dock", "street", "temple"):
            w = base.clone()
            always(w)
            w.player["location"] = loc
            lost.drift(w)
            c = w.flags["_lost"][0]
            got.append((c["who"], c["with"], c["at"]))
        self.assertEqual(len(set(got)), 1, got)

    def test_lost_pct_by_crowd_and_who(self):
        w = crowd_at(lantern_world())
        base = lost.lost_pct(w, "aniu", "shitou", 5)
        self.assertEqual(base, lost.LOST_PCT)
        self.assertGreater(lost.lost_pct(w, "aniu", "shitou", 9), base)
        self.assertGreater(lost.lost_pct(w, "aniu", "xiaohu", 5), base)


class FindTests(unittest.TestCase):
    def _lost_case(self):
        w = crowd_at(lantern_world())
        always(w)
        w.pick_weighted = lambda weights: "street"    # 被人潮帶到大街（只驗流程）
        lost.drift(w)
        c = w.flags["_lost"][0]
        self.assertIsNone(c["done"])
        self.assertEqual(w.npcs["xiaohu"]["location"], "street")
        del w.roll, w.pick_weighted
        return w, c

    def test_dawn_brings_everyone_home(self):
        w, c = self._lost_case()
        w.roll = lambda pct, kind, lo=None, hi=None: False   # 一路都沒找著、沒人帶、自己也沒回去
        to(w, w.day + 1, 0)
        self.assertEqual(c["done"]["how"], "dawn")
        f = w.facts[c["done"]["fid"]]
        self.assertEqual(f["type"], "reunited")
        self.assertEqual(f["roles"], {"who": "xiaohu", "with": "aniu"})

    def test_deep_night_round_reads_where(self):
        w, c = self._lost_case()
        w.roll = lambda pct, kind, lo=None, hi=None: False
        to(w, w.day, 5)
        self.assertEqual(lost.where(w, "xiaohu", 5), "street")       # 還在那一處人堆裡
        self.assertEqual(w.npcs["xiaohu"]["location"] or "street", "street")
        self.assertEqual(lost.where(w, "aniu", 5), sim.bed(w.npcs["aniu"]))   # 不找了就回去

    def test_child_walks_home_by_himself(self):
        w, c = self._lost_case()
        always(w)
        to(w, w.day, 5)
        self.assertEqual(c["done"]["how"], "self")
        self.assertEqual(lost.where(w, "xiaohu", 5), sim.bed(w.npcs["xiaohu"]))

    def test_player_can_help_call_out(self):
        w, c = self._lost_case()
        w.player["location"] = "street"
        w.npcs["aniu"]["location"] = "street"          # 同伴正在這一處找人
        acts = [a for a in P.available_actions(w) if a["id"] == "lostfind:xiaohu"]
        self.assertEqual(len(acts), 1)
        self.assertNotIn("小虎", acts[0]["label"], "還沒見過面，按鈕不叫名字")
        always(w)
        beats = P.perform(w, "lostfind:xiaohu")
        self.assertEqual(c["done"]["how"], "found")
        self.assertEqual(c["done"]["helper"], "player")
        self.assertIn(c["done"]["fid"], w.player["deeds"])
        self.assertTrue(any(b.get("tag", {}).get("what") == "lost_found" for b in beats))
        self.assertFalse([a for a in P.available_actions(w) if a["id"].startswith("lostfind:")])


class WorldTests(unittest.TestCase):
    def test_same_seed_same_story(self):
        hs = []
        for _ in range(2):
            w = lantern_world(seed=11)
            to(w, w.day + 4, 1)
            hs.append((w.state_hash(), repr(w.flags.get("_lost"))))
        self.assertEqual(hs[0], hs[1])

    def test_not_every_game_and_not_never(self):
        """不是每一局都有人走散（沒有必然），但總有局會（機率不是零）。"""
        seen = []
        for seed in range(1, 31):
            w = lantern_world(seed=seed)
            to(w, w.day + 4, 1)
            seen.append(bool(w.flags.get("_lost")))
        self.assertTrue(any(seen))
        self.assertFalse(all(seen))


if __name__ == "__main__":
    unittest.main()
