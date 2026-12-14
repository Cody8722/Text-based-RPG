"""試玩回饋（2026-12-14）：新面孔重名（三個長貴、兩個秋菊其中一個是漢子），同身分的人外貌一模一樣。"""

import unittest

from support import new_world

from rpg import sim
from rpg.content.npcs import DRIFTER_GENDER, DRIFTER_GIVEN_F, DRIFTER_GIVEN_M, DRIFTER_ROLES


class DrifterTests(unittest.TestCase):
    def test_many_newcomers_never_share_a_name_or_a_face(self):
        w = new_world(11, "drifter")
        ids = [sim.spawn_drifter(w, role_index=i % len(DRIFTER_ROLES)) for i in range(30)]
        names = [w.npcs[i]["name"] for i in ids] + [n["name"] for k, n in w.npcs.items() if k not in ids]
        self.assertEqual(len(names), len(set(names)), names)
        by_role = {}
        for i in ids:
            by_role.setdefault(w.npcs[i]["role"], []).append(w.npcs[i]["appearance"])
        for role, looks in by_role.items():
            self.assertEqual(len(looks), len(set(looks)), role)

    def test_names_match_the_person(self):
        w = new_world(12, "drifter")
        for i in range(40):
            idx = i % len(DRIFTER_ROLES)
            nid = sim.spawn_drifter(w, role_index=idx)
            role = DRIFTER_ROLES[idx][0]
            given = w.npcs[nid]["name"][1:]
            if DRIFTER_GENDER.get(role) == "m":
                self.assertNotIn(given, DRIFTER_GIVEN_F, role)
            if DRIFTER_GENDER.get(role) == "f":
                self.assertNotIn(given, DRIFTER_GIVEN_M, role)


if __name__ == "__main__":
    unittest.main()
