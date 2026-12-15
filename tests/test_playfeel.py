"""試玩回饋（關掉 LLM 玩了三天）的回歸測試：時間看得見、錢花去哪說得清、台詞不假裝認識你、打聽不像資料庫、夜裡的人會睡。"""

import json
import unittest

from support import new_world

from rpg import dialogue, sim, speech
from rpg import player as player_mod
from rpg.game import intro_beats
from rpg.savefile import SAVE_VERSION, migrate
from rpg.world import COST, TICKS_PER_DAY, TICKS_PER_PERIOD, World


def opening(seed=5, bg="herbalist"):
    w = new_world(seed, bg)
    intro_beats(w)
    w.pending = None
    return w


def to_period_start(w, period):
    day0 = (w.day - 1) * TICKS_PER_DAY
    w.clock = day0 + period * TICKS_PER_PERIOD
    sim.place_npcs(w)


class TimeIsVisibleTests(unittest.TestCase):
    def test_one_line_of_talk_does_not_eat_a_whole_period(self):
        """回饋：問吳伯一句話就從清晨跳到上午。現在一個時辰切成好幾格，一句話只花一格。"""
        self.assertGreaterEqual(TICKS_PER_PERIOD, 6)
        w = opening()
        to_period_start(w, 1)
        nid = next(i for i in w.present_npcs(w.player["location"]))
        player_mod.perform(w, f"talk:{nid}")
        for _ in range(4):
            if not w.player.get("talking_to"):
                break
            player_mod.perform(w, "ask_news")
        self.assertEqual(w.period, 1, "a short conversation stays within the same period")

    def test_every_real_action_says_how_long_it_takes(self):
        from rpg import view

        w = opening()
        for _ in range(6):
            v = view.build(w)
            for a in v["actions"]:
                if a.get("hint") == "info" or a["id"].startswith(("pend:", "end_talk")):
                    continue
                self.assertIn("time", a, f"{a['id']} has no time label")
            self.assertTrue(v["period_progress"])
            aid = next(a["id"] for a in v["actions"] if a["id"].startswith(("talk:", "ask_news", "look")))
            player_mod.perform(w, aid)

    def test_labels_follow_the_costs(self):
        self.assertEqual(player_mod.time_label(player_mod.action_ticks("look")), "片刻")
        self.assertEqual(player_mod.time_label(player_mod.action_ticks("work_dock")), "一個時辰")
        self.assertEqual(player_mod.time_label(player_mod.action_ticks("rest_inn")), "睡到天亮")
        self.assertIsNone(player_mod.time_label(player_mod.action_ticks("end_talk")))
        self.assertEqual(player_mod.action_ticks("move:street"), COST["move"])

    def test_old_saves_are_converted(self):
        w = opening()
        d = json.loads(json.dumps(w.to_dict()))
        d["version"] = 1
        d["clock"] = 7                                   # 舊版：一個時辰 2 格 → 第 0 天第 3 個時辰的後半
        d["player"]["visits"] = {"gate": [5, False]}
        d["player"]["watched"] = {"market": 9}
        m, _ = migrate(d)
        self.assertEqual(m["version"], SAVE_VERSION)
        m = m["world"]
        k = TICKS_PER_PERIOD // 2
        self.assertEqual((m["clock"], m["player"]["visits"]["gate"][0], m["player"]["watched"]["market"]), (7 * k, 5 * k, 9 * k))
        w2 = World.from_dict(m)
        self.assertEqual(w2.period, 3)


class MoneyIsExplainedTests(unittest.TestCase):
    def test_the_daily_cost_is_told(self):
        """回饋：錢每天少 3 文，沒有任何一句解釋，還以為被偷了。"""
        w = opening()
        before = w.player["money"]
        w.feed = []
        sim.advance_to_next_dawn(w)
        texts = [b["text"] for b in w.feed if b["kind"] == "system"]
        spent = before - w.player["money"]      # 基本是 DAILY_COST；鎮上米價漲了（market 的鎮外衝擊）就多一點
        self.assertGreaterEqual(spent, player_mod.DAILY_COST)
        self.assertTrue(any(f"{spent}文" in t and str(w.player["money"]) in t for t in texts), texts)

    def test_running_low_is_warned_and_the_opening_mentions_it(self):
        w = opening()
        w.player["money"] = player_mod.DAILY_COST * 2
        w.feed = []
        sim.advance_to_next_dawn(w)
        self.assertTrue(any("撐不了幾天" in b["text"] for b in w.feed))
        self.assertTrue(any(f"一天就得花掉{player_mod.DAILY_COST}文" in b["text"] for b in intro_beats(new_world(6, "herbalist"))))


class TalkFeelsLikePeopleTests(unittest.TestCase):
    def test_remember_lines_only_after_the_speaker_told_you(self):
        """回饋：吳伯對剛進鎮的人說「還記得那件事嗎」。這種開頭只在說話的人自己跟你講過時才用。"""
        self.assertFalse(any("記得" in x or "上回" in x for x in speech.UPDATE_INTRO))
        w = opening()
        # 鎮外傳進來的大消息（news）是滿鎮都知道的事，講法另有一套；挑一件鎮上人的事（玩家還沒聽過就讓他聽一個人講）
        f = next((w.facts[x] for x in w.player["knows"] if x in w.facts and w.facts[x]["type"] != "news"), None)
        if f is None:
            f = next(x for x in w.facts.values() if x["truth"] and x["type"] in ("theft", "fight")
                     and next(iter(w.npcs)) not in x["roles"].values() and any(x["id"] in n["knows"] for n in w.npcs.values()))
            src = next(nid for nid, n in w.npcs.items() if f["id"] in n["knows"])
            w.learn("player", f["id"], src)
        facts = speech.story_facts(w, "player", speech.story_key(f))
        nid = next(iter(w.npcs))
        for i in range(30):
            w.clock += 1
            line = speech.retell(w, nid, facts, known_before=1, told_before=False)
            self.assertFalse(any(r[:4] in line for r in speech.RECALL_INTRO), line)
        said = []
        for c in range(40):
            w.clock = c
            said.append(speech.retell(w, nid, facts, known_before=1, told_before=True))
        self.assertTrue(any(any(r[:4] in s for r in speech.RECALL_INTRO) for s in said))

    def test_the_ask_and_tell_lists_stay_short(self):
        """回饋：跟誰說話都是一整排打聽所有人、轉述所有傳聞。"""
        import random

        from support import random_play

        for r in range(3, 9):     # 玩到最後身邊有醒著的人才量得到；換幾個隨機玩法，總有一局有人
            w = opening()
            random_play(w, 120, random.Random(r))
            w.pending = None
            nid = next((i for i in w.present_npcs(w.player["location"]) if not player_mod.asleep(w, i)), None)
            if nid is not None:
                break
        if nid is None:
            self.skipTest("nobody awake here in this seed")
        acts = dialogue.talk_actions(w, nid)
        self.assertLessEqual(sum(a["group"] == "ask" for a in acts), dialogue.ASK_LIMIT)
        self.assertLessEqual(sum(a["group"] == "tell" for a in acts), dialogue.TELL_LIMIT)

    def test_strangers_heard_of_long_ago_are_not_listed(self):
        w = opening()
        already = set(dialogue.people_of_interest(w, "nobody"))     # 開局就聽過新鮮事的人不算
        stranger = next(i for i in w.npcs if i not in w.player["met"] and i not in already)
        fid = w.add_fact("gossip", {"subject": stranger}, place="street", importance=1)
        w.player["knows"][fid] = {"day": w.day - dialogue.ASK_RECENT_DAYS - 2, "src": "town"}
        self.assertNotIn(stranger, dialogue.people_of_interest(w, "nobody"))
        w.player["knows"][fid]["day"] = w.day
        self.assertIn(stranger, dialogue.people_of_interest(w, "nobody"))


class NightTests(unittest.TestCase):
    def test_people_at_home_late_at_night_are_asleep(self):
        """回饋：深夜濟世堂門板都上了，白大夫還在替病人把脈；陳伯跟繡娘還在攤子上。"""
        w = opening()
        to_period_start(w, player_mod.DEEP_NIGHT)
        sleepers = [i for i, n in w.npcs.items() if n["status"] == "normal" and n["location"] == n.get("home")
                    and n["location"] not in player_mod.NIGHT_VENUES]
        self.assertTrue(sleepers)
        nid = sleepers[0]
        w.player["location"] = w.npcs[nid]["location"]
        acts = {a["id"]: a for a in player_mod.available_actions(w)}
        self.assertNotIn(f"talk:{nid}", acts)
        self.assertEqual(acts[f"asleep:{nid}"]["hint"], "info")
        self.assertIn("睡下", player_mod.look_line(w, nid))

    def test_night_places_stay_awake(self):
        w = opening()
        to_period_start(w, player_mod.DEEP_NIGHT)
        w.player["location"] = "tavern"
        awake = [i for i in w.present_npcs("tavern") if w.npcs[i].get("home") == "tavern"]
        for nid in awake:
            self.assertFalse(player_mod.asleep(w, nid))

    def test_a_conversation_ends_when_the_other_person_goes_to_sleep(self):
        w = opening()
        to_period_start(w, player_mod.DEEP_NIGHT - 1)
        w.clock += TICKS_PER_PERIOD - 1
        nid = next((i for i, n in w.npcs.items() if n["status"] == "normal" and n["schedule"][4] == n["home"] == n["schedule"][5]
                    and n["home"] not in player_mod.NIGHT_VENUES), None)
        if nid is None:
            self.skipTest("no one stays home through the night")
        w.npcs[nid]["location"] = w.npcs[nid]["home"]
        w.player["location"] = w.npcs[nid]["home"]
        player_mod.perform(w, f"talk:{nid}")
        if w.player.get("talking_to"):
            player_mod.perform(w, "ask_news")
        self.assertIsNone(w.player.get("talking_to"))


if __name__ == "__main__":
    unittest.main()
