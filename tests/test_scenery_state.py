"""場面描寫照當下狀態寫（第六輪試玩第 6、13 項，rpg/scenery.py）。

守住的事：
- 說人多的字眼（來來往往、人擠人、最熱鬧）只在眼前真的有人時出現；沒人就寫沒人。
- 市還沒開（清晨）不寫叫賣、討價還價；地點描寫與路人小事都一樣。
- 吵架開場交代人多，照地方的樣子說：清晨的廟口不是「人擠人」。
- 介紹在場的人，交情一樣的併成一句，不連用同一句。
- 這一層只決定怎麼寫：不消耗 world.rng。
"""

from __future__ import annotations

import unittest

from support import new_world  # support 會把專案根目錄放進 sys.path
from rpg import scene, scenery
from rpg import player as P
from rpg.content import locations as L
from rpg.content import text as T
from rpg.world import TICKS_PER_DAY, TICKS_PER_PERIOD

CROWD_WORDS = ("來來往往", "人來人往", "人擠人", "最熱鬧", "叫賣聲")


def townsfolk(w):
    from rpg import limits

    return sorted(n for n, x in w.npcs.items() if x["status"] == "normal" and not x.get("bedridden")
                  and not limits.is_child(w, n) and n not in ("zhao", "xiaoli", "hu"))


def put(w, loc, nids, period=None):
    if period is not None:
        w.clock = (w.day - 1) * TICKS_PER_DAY + period * TICKS_PER_PERIOD
    for n in w.npcs.values():
        if n["location"] == loc:
            n["location"] = "gate" if loc != "gate" else "dock"
    for nid in nids:
        w.npcs[nid]["location"] = loc
        w.npcs[nid]["bedridden"] = False


class DescribeTests(unittest.TestCase):
    def test_empty_street_has_no_crowd(self):
        w = new_world(5, "drifter", ())
        put(w, "street", [], period=1)
        text = scenery.describe(w, "street")
        self.assertFalse([c for c in CROWD_WORDS if c in text], text)
        self.assertIn("空蕩蕩", text)

    def test_busy_street_says_busy(self):
        w = new_world(5, "drifter", ())
        put(w, "street", townsfolk(w)[:4], period=1)
        self.assertIn("來來往往", scenery.describe(w, "street"))

    def test_market_before_opening(self):
        w = new_world(5, "drifter", ())
        put(w, "market", townsfolk(w)[:3], period=0)
        st = scenery.state(w, "market")
        self.assertFalse(st["open"])
        text = scenery.describe(w, "market")
        self.assertIn("還沒開", text)
        self.assertNotIn("叫賣", text)
        for line in L.ambient_pool("market", False, None, st):
            self.assertNotIn("吆喝", line)
            self.assertNotIn("價錢", line)

    def test_empty_tavern_at_night_is_not_lively(self):
        w = new_world(5, "drifter", ())
        put(w, "tavern", [], period=5)
        st = scenery.state(w, "tavern")
        text = scenery.describe(w, "tavern") + "".join(L.scene_touch_pool("tavern", 5, None, st))
        self.assertFalse([c for c in CROWD_WORDS + ("越晚越有精神", "沒有要散") if c in text], text)

    def test_wait_alone_does_not_watch_crowds(self):
        w = new_world(5, "drifter", ())
        put(w, "street", [], period=5)
        for line in scenery.choose(P.WAIT_TEXT, scenery.state(w, "street")):
            self.assertNotIn("來來往往", line)
            self.assertNotIn("過往的人", line)
            self.assertNotIn("人來人往", line)

    def test_day_opener_checks_the_street(self):
        w = new_world(5, "drifter", ())
        put(w, "street", [], period=0)
        pool = scenery.choose_at(w, T.DAY_OPENERS, "inn")
        self.assertFalse([x for x in pool if "街上已經有人" in x or "叫賣" in x], pool)

    def test_does_not_touch_world_rng(self):
        w = new_world(5, "drifter", ())
        before = w.rng.getstate()
        for loc in L.LOCATIONS:
            scenery.describe(w, loc)
            scenery.crowd_phrase(w, loc)
        self.assertEqual(before, w.rng.getstate())


class QuarrelOpeningTests(unittest.TestCase):
    def test_temple_morning_is_not_jostling(self):
        w = new_world(5, "drifter", ())
        folk = townsfolk(w)
        put(w, "temple", folk[:6], period=0)
        self.assertNotIn("人擠人", scenery.crowd_phrase(w, "temple"))
        put(w, "market", folk[:6], period=2)
        self.assertEqual(scenery.crowd_phrase(w, "market"), "人擠人的，")
        put(w, "market", folk[:2], period=2)
        self.assertEqual(scenery.crowd_phrase(w, "market"), "")

    def test_same_tie_is_one_sentence(self):
        w = new_world(5, "drifter", ())
        a, b = townsfolk(w)[:2]
        w.player["met"] = list(set(w.player["met"]) | {a, b})
        text = scene.ties(w, [(a, w.npcs[a]["call"]), (b, w.npcs[b]["call"])])
        self.assertEqual(text.count("談不上熟"), 1, text)
        self.assertIn(w.npcs[a]["call"], text)
        self.assertIn(w.npcs[b]["call"], text)


if __name__ == "__main__":
    unittest.main()
