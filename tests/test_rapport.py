"""交情看得見：跟同一個人來往幾回，人物頁的熟識與態度會變；但只顯示玩家角色感覺得到的部分。"""

import json
import unittest

from support import new_world

from rpg import mind, sim, view
from rpg import player as player_mod


def keep_here(w, nid):
    n = w.npcs[nid]
    n["status"] = "normal"
    n["location"] = w.player["location"]
    w.pending = None


def entry(w, nid):
    return next(p for p in view.people(w) if p["key"] == nid)


def chat_a_while(w, nid, rounds=3):
    """打招呼、聊幾句、道別。每一步之前把對方留在身邊（作息可能把人帶走）。回傳這段來往的所有片段。"""
    beats = []
    keep_here(w, nid)
    beats += player_mod.perform(w, f"talk:{nid}")
    for _ in range(rounds):
        if not w.player.get("talking_to"):
            break
        keep_here(w, nid)
        beats += player_mod.perform(w, "chat")
    if w.player.get("talking_to"):
        keep_here(w, nid)
        beats += player_mod.perform(w, "end_talk")
    return beats


def honest_stranger(w):
    return next(i for i, n in w.npcs.items()
                if n["traits"]["honesty"] > 3 and n["status"] == "normal" and n["opinions"].get("player", 0) == 0)


class RapportTests(unittest.TestCase):
    def test_talking_over_several_days_changes_what_the_people_page_says(self):
        w = new_world(21, "drifter")
        nid = honest_stranger(w)
        chat_a_while(w, nid, rounds=0)   # 只打了招呼
        first = entry(w, nid)
        self.assertEqual(first["familiarity"], "才剛認識")
        self.assertIsNone(first["change"])

        all_beats = []
        for _ in range(4):
            sim.advance_to_next_dawn(w)
            w.pending = None
            all_beats += chat_a_while(w, nid)
        later = entry(w, nid)
        self.assertNotEqual(later["familiarity"], first["familiarity"], "several days of talk is not 'just met'")
        self.assertNotEqual(later["attitude"], first["attitude"], f"{first} -> {later}")
        self.assertIsNotNone(later["change"], "the page notes that the other person warmed up")
        self.assertIn("熱絡", later["change"])
        self.assertTrue(any(b["kind"] == "rapport" for b in all_beats), "the story says so when it happens")

    def test_one_conversation_already_moves_the_needle(self):
        """試玩回饋：聊了好幾輪，畫面還是一模一樣。同一天認真聊一會兒，就該感覺到一點不同。"""
        w = new_world(22, "scholar")
        nid = honest_stranger(w)
        chat_a_while(w, nid, rounds=3)
        e = entry(w, nid)
        self.assertEqual(e["familiarity"], "說過幾句話")
        self.assertNotEqual(e["attitude"], "對你不冷不熱")

    def test_feelings_of_someone_out_of_sight_stay_unknown(self):
        """人不在眼前，對方心裡怎麼變，你不會知道：印象停在上次見到的樣子。"""
        w = new_world(23, "drifter")
        nid = honest_stranger(w)
        chat_a_while(w, nid, rounds=1)
        before = entry(w, nid)
        w.npcs[nid]["location"] = next(l for l in ("temple", "dock", "gate", "market", "inn")
                                       if l != w.player["location"])
        w.npcs[nid]["opinions"]["player"] = -60
        self.assertNotIn(nid, w.present_npcs(w.player["location"]))
        self.assertEqual(entry(w, nid)["attitude"], before["attitude"])
        keep_here(w, nid)
        beats = player_mod.perform(w, f"talk:{nid}")
        self.assertIn("冷淡", entry(w, nid)["change"])
        self.assertTrue(any(b["kind"] == "rapport" for b in beats))

    def test_a_smooth_talker_never_gives_the_change_away(self):
        """不老實的人臉上一直客客氣氣：心裡結了疙瘩，玩家也看不出態度有變。"""
        w = new_world(24, "drifter")
        sly = next(i for i, n in w.npcs.items() if n["traits"]["honesty"] <= 3 and n["status"] == "normal")
        w.npcs[sly]["opinions"]["player"] = 5
        chat_a_while(w, sly, rounds=1)
        before = entry(w, sly)
        w.npcs[sly]["opinions"]["player"] = -50
        beats = chat_a_while(w, sly, rounds=1)
        self.assertEqual(entry(w, sly)["attitude"], before["attitude"])
        self.assertFalse(any(b["kind"] == "rapport" for b in beats))
        self.assertGreater(mind.shown_attitude(w, sly), w.opinion(sly, "player"))

    def test_looking_at_the_page_changes_nothing(self):
        w = new_world(25, "drifter")
        nid = honest_stranger(w)
        chat_a_while(w, nid, rounds=2)
        w.npcs[nid]["opinions"]["player"] = 50   # 心裡變了，但玩家還沒再見到人
        before = json.dumps(w.to_dict(), sort_keys=True, ensure_ascii=False)
        shown = entry(w, nid)["attitude"]
        view.build(w)
        self.assertEqual(json.dumps(w.to_dict(), sort_keys=True, ensure_ascii=False), before)
        self.assertEqual(entry(w, nid)["attitude"], shown, "only seeing the person again updates the impression")

    def test_people_page_has_no_numbers_about_feelings(self):
        w = new_world(26, "drifter")
        nid = honest_stranger(w)
        chat_a_while(w, nid, rounds=3)
        e = entry(w, nid)
        for k in ("familiarity", "attitude"):
            self.assertFalse(any(ch.isdigit() for ch in e[k]), e)
        self.assertNotIn("opinion", json.dumps(e, ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
