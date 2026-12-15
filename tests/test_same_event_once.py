"""同一個人不把同一件事（追到原本那件）換個版本再講一遍：不然同一段對話會出現兩個犯人。"""

import unittest

from support import new_world

from rpg import dialogue


class SameEventOnceTests(unittest.TestCase):
    def test_same_teller_does_not_retell_another_version(self):
        w = new_world(11)
        root = w.add_fact("theft", {"thief": "shitou", "victim": "liu6"}, place="street", data={"amount": 9}, log=False)
        other = w.add_fact("theft", {"thief": "xiaohu", "victim": "liu6"}, place="street", data={"amount": 9},
                           truth=False, rumor_of=root, log=False)
        w.learn("player", other, "qian")
        opts = [(root, 1.0), (other, 1.0)]
        self.assertEqual(dialogue.worth_telling(w, "qian", opts), [], "錢三爺已經講過這件事的一個版本")
        self.assertEqual(len(dialogue.worth_telling(w, "su", opts)), 2, "別人還是可以講他的版本")


if __name__ == "__main__":
    unittest.main()
