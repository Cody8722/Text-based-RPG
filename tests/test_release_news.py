"""人放出來了也是一條可以傳的消息（sim.releases）：比照失竊案擱下。

- 當下真的知道的人先知道：放出來的人、捕頭、衙役、這時候在巡檢所看見的人；不特地告訴不在場的玩家。
- 份量跟擱下的案子一樣，之後照一般閒話傳；託人塞錢弄出來的（bribe）照舊是祕密。
- 玩家聽到了，處境頁「某某被抓的事」才有下文；沒聽到照舊掛著。"""

import unittest

from support import new_world

from rpg import office, sim, view


def releases_of(w, nid):
    return [f for f in w.facts.values() if f["type"] == "release" and f["roles"]["who"] == nid]


class ReleaseNewsTests(unittest.TestCase):
    def setUp(self):
        self.w = w = new_world(5, "peddler")
        n = w.npcs["liu6"]
        n["status"], n["jail_until"] = "jailed", w.day
        self.arrest = w.add_fact("arrest", {"guard": office.captain(w), "suspect": "liu6"}, place="yamen",
                                 data={"charge": "偷竊"}, importance=4)
        w.learn("player", self.arrest, "town")

    def test_release_is_news_known_by_those_there(self):
        w = self.w
        w.player["location"] = "market"
        state = w.rng.getstate()
        sim.releases(w)
        self.assertEqual(w.rng.getstate(), state, "nobody rolls to see it")
        [f] = releases_of(w, "liu6")
        self.assertEqual(f["importance"], sim.RELEASE_IMPORTANCE)
        self.assertGreaterEqual(sim.RELEASE_IMPORTANCE, 2)
        for who in ("liu6", office.captain(w), office.deputy(w)):
            self.assertIn(f["id"], w.npcs[who]["knows"])
        for nid in w.present_npcs("yamen"):
            if nid != "liu6" and not w.npcs[nid].get("bedridden"):
                self.assertIn(f["id"], w.npcs[nid]["knows"], nid)
        self.assertNotIn(f["id"], w.player["knows"], "the player wasn't there")
        self.assertNotIn(f["id"], w.flags.get("_town_news", []))

    def test_player_at_the_yamen_sees_it(self):
        w = self.w
        w.player["location"] = "yamen"
        sim.releases(w)
        [f] = releases_of(w, "liu6")
        self.assertIn(f["id"], w.player["knows"])

    def test_heard_closes_the_trouble_unheard_stays_open(self):
        w = self.w
        w.player["location"] = "market"
        label = f"{w.npcs['liu6']['call']}被抓的事"

        def part():
            sit = view.situation(w)
            return next((p for p in ("open", "settled") for t in sit[p] if t["label"] == label), None)

        self.assertEqual(part(), "open")
        sim.releases(w)
        self.assertEqual(part(), "open", "released, but the player hasn't heard")
        [f] = releases_of(w, "liu6")
        w.learn("player", f["id"], "liu6")
        self.assertEqual(part(), "settled")


if __name__ == "__main__":
    unittest.main()
