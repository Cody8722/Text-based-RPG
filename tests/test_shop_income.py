"""丙組第二步：客人會付錢的店，店主不再每天平白多一份固定收入（店主靠客人付的錢過日子）。"""

import unittest

from support import new_world

from rpg import sim
from rpg.content import text as T


class ShopIncomeTests(unittest.TestCase):
    def test_shopkeepers_live_on_customers_only(self):
        w = new_world(21, "drifter")
        w.weather = "晴"
        keepers = [nid for nid in w.npcs if w.npcs[nid]["status"] == "normal" and sim.runs_customer_shop(w, nid)
                   and not w.npcs[nid].get("bedridden")]
        self.assertGreaterEqual(len(keepers), 4)
        crafts = [nid for nid, n in w.npcs.items() if n["status"] == "normal" and n["income"] >= 8
                  and not sim.runs_customer_shop(w, nid) and n.get("employed", True) and not n.get("bedridden")
                  and n["health"] >= 40 and not n.get("garnished_by")]
        self.assertTrue(crafts)
        before = {nid: w.npcs[nid]["money"] for nid in w.npcs}
        sim.economy(w)
        for nid in keepers:          # 店主只會因為吃飯、付夥計工錢而少錢，不會平白多出來
            self.assertLessEqual(w.npcs[nid]["money"], before[nid], f"{nid} 開店還平白多了錢")
        self.assertTrue(all(w.npcs[nid]["money"] > before[nid] for nid in crafts), "其他手藝的固定收入這一步不動")

    def test_seized_shop_line_does_not_name_an_unmet_owner(self):
        w = new_world(4, "drifter")
        pid = next(p for p, x in w.properties.items() if x["name"].startswith(w.npcs[x["owner"]]["call"] + "的"))
        owner = w.properties[pid]["owner"]
        name = w.properties[pid]["name"]
        self.assertNotIn(owner, w.player["met"])
        self.assertFalse(T.unmet_owner_stripped(w, name).startswith(w.npcs[owner]["call"]))
        w.player["met"].append(owner)
        self.assertEqual(T.unmet_owner_stripped(w, name), name)


if __name__ == "__main__":
    unittest.main()
