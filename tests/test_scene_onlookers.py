"""場面開場的旁人反應要對得上是什麼事（第五輪試玩 11）。

比對的是旁人反應表（scene.BYSTANDER）：開場寫出來的旁人反應，只能是這種場面才有的說法，
別種場面才有的（例如勸架的話）不能出現。不寫死句子。
"""

from __future__ import annotations

import unittest

import support  # noqa: F401  會把專案根目錄放進 sys.path
from rpg import playcheck, scene
from test_street_scenes import opening, place_crowd, townsfolk


def lines_of(sort: str) -> set[str]:
    return {x.replace("{x}", "") for pool in scene.BYSTANDER[sort].values() for x in pool}


class OnlookerTests(unittest.TestCase):
    def test_every_scene_sort_has_every_temper(self):
        for sort, pools in scene.BYSTANDER.items():
            self.assertEqual(set(pools), {"timid", "kind", "nosy", "plain"}, sort)

    def test_reactions_fit_the_scene(self):
        for sort, kind in (("fight", "beating"), ("threat", "beating"), ("quarrel", "quarrel"),
                           ("thief", "thief_run"), ("collapse", "collapse")):
            alien = set().union(*(lines_of(k) for k in scene.BYSTANDER if k != sort)) - lines_of(sort)
            for seed in range(1, 16):
                w = opening(seed)
                folk = townsfolk(w)
                place_crowd(w, "market", folk[:6])
                for i, x in enumerate(folk[2:6]):           # 各種性子的旁人都輪得到
                    w.npcs[x]["traits"].update(courage=[2, 6, 6, 6][i], kind=[5, 8, 5, 5][i], gossip=[5, 5, 8, 5][i])
                pd = {"kind": kind, "place": "market", "attacker": folk[0], "victim": folk[1], "thief": folk[0],
                      "who": folk[0], "mode": "threat" if sort == "threat" else "fight", "loan": None}
                self.assertEqual(playcheck.scene_sort(pd), sort)
                text = scene.bystanders(w, "market", (folk[0], folk[1]), scene=sort)
                self.assertFalse([a for a in alien if a in text], (sort, text))
                self.assertTrue(any(a in text for a in lines_of(sort)), (sort, text))


if __name__ == "__main__":
    unittest.main()
