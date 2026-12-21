"""2026-12-13 試玩回饋（第二批）的體驗細節與 bug：每一條照回饋裡的驗收標準寫。

- 四處看看：敘事跟畫面上的在場名單一致（跨時辰交界時也一樣）。
- 擺攤依手藝解鎖：出身帶來的見識不一定是吃飯的手藝。
- 足跡：不只記指控，也記頭一回營生、還錢、跟誰熟了，附日子。
- 藥價：玩家看得到價錢為什麼是這樣。
- 夜裡：沒有人睡在露天的市集、長街；沒有下手的對象就沒有偷竊選項。
- 路人小事：同一句短期內不重複；夜裡只有夜裡的景象。
- 交談選項：首層（收合的群組只算一個入口）不超過十個。
- 天賦：察言觀色起作用時有明確標記；世界認不出的天賦開局就說清楚只是來歷。
"""

import random
import unittest
from collections import Counter

from support import idle_days, new_world

from rpg import dialogue, market, sim, view, vocation
from rpg import player as player_mod
from rpg.content.locations import LOCATIONS, OPEN_AIR
from rpg.game import intro_beats, self_intro
from rpg.world import TICKS_PER_DAY, TICKS_PER_PERIOD


def opening(seed=5, bg="drifter", skills=(), talent=""):
    w = new_world(seed, bg, skills, talent)
    intro_beats(w)
    w.pending = None
    return w


def at(w, loc, period):
    w.clock = (w.day - 1) * TICKS_PER_DAY + period * TICKS_PER_PERIOD
    sim.place_npcs(w)
    w.player["location"] = loc
    w.player["talking_to"] = None
    w.pending = None


def ids(w):
    return [a["id"] for a in player_mod.available_actions(w)]


class LookMatchesPresentTests(unittest.TestCase):
    def test_look_text_agrees_with_present_list_across_periods(self):
        checked = 0
        for seed in (3, 7, 11):
            w = opening(seed)
            for loc in ("street", "market"):
                at(w, loc, 0)
                # 每次看都推進一點時間：二十次一定會跨過好幾個時辰交界
                for _ in range(20):
                    w.feed = []
                    player_mod.do_look(w)
                    if w.pending:
                        w.pending = None
                        continue
                    looks = [b for b in w.feed if b["kind"] == "action" and b["text"].startswith(
                        tuple(player_mod.LOOK_OPEN + player_mod.LOOK_SAME + player_mod.LOOK_EMPTY + player_mod.LOOK_SAME_EMPTY))]
                    if not looks:
                        continue
                    text = looks[-1]["text"]
                    present = view.present(w)
                    if not present:
                        self.assertFalse(text.startswith(tuple(player_mod.LOOK_OPEN + player_mod.LOOK_SAME)),
                                         f"seed={seed} {loc}: nobody here but the look says otherwise: {text}")
                    else:
                        self.assertNotIn(text, player_mod.LOOK_EMPTY + player_mod.LOOK_SAME_EMPTY, f"seed={seed} {loc}: {len(present)} here: {text}")
                        if text.startswith(tuple(player_mod.LOOK_OPEN)):
                            for p in present:
                                self.assertIn(p["label"], text, f"seed={seed} {loc}: {p['label']} missing from: {text}")
                    checked += 1
        self.assertGreater(checked, 50)


class StallCraftTests(unittest.TestCase):
    def stalls(self, bg, skills):
        w = opening(bg=bg, skills=skills)
        at(w, "market", 1)
        w.player["inventory"]["herbs"] = [[w.day, 5, 0]]    # 賣藥草要先有藥草（rpg/herbs.py）
        return [i for i in ids(w) if i.startswith("stall:")]

    def test_trading_stall_needs_the_trade(self):
        self.assertNotIn("stall:trade", self.stalls("heir", ["medicine", "herbal"]),
                         "an heir who picked medicine and herbs has no market trade to work")
        self.assertIn("stall:herbal", self.stalls("heir", ["medicine", "herbal"]))
        self.assertIn("stall:trade", self.stalls("heir", ["trade"]))
        self.assertIn("stall:trade", self.stalls("peddler", []), "a peddler's own trade counts")

    def test_heir_still_knows_about_money(self):
        w = opening(bg="heir")
        self.assertIn("trade", vocation.domains(w.player), "background knowledge stays (shop talk, sizing people up)")
        self.assertNotIn("trade", vocation.craft_domains(w.player))


class FootprintTests(unittest.TestCase):
    def test_five_days_leave_several_kinds_of_footprints(self):
        w = opening(bg="herbalist")
        for _ in range(5):
            at(w, "market", 1)
            stall = next((a for a in ids(w) if a.startswith("stall:")), None)    # 有藥草擺藥草攤，沒有就看診
            if stall:
                player_mod.perform(w, stall)
            w.pending = None
            at(w, "market", 2)
            for nid in [n for n in w.present_npcs("market") if not player_mod.asleep(w, n)][:2]:
                player_mod.perform(w, f"talk:{nid}")
                for _ in range(3):
                    if w.player.get("talking_to") and "chat" in ids(w):
                        player_mod.perform(w, "chat")
                w.pending = None      # 聊天中途有人出事（分岔）：這個測試不管分岔
                if w.player.get("talking_to") and "end_talk" in ids(w):
                    player_mod.perform(w, "end_talk")
                w.player["talking_to"] = None
                w.pending = None
            at(w, "dock", 3)
            if "work_dock" in ids(w):
                player_mod.perform(w, "work_dock")
            w.pending = None
            sim.advance_to_next_dawn(w)
            w.pending = None
        deeds = view.deeds(w)
        self.assertGreaterEqual(len(deeds), 5, deeds)
        kinds = {("work" if "頭一回" in d["text"] else "people" if d["text"].startswith("跟") else "other") for d in deeds}
        self.assertGreaterEqual(len(kinds), 2, deeds)
        for d in deeds:
            self.assertIsInstance(d["day"], int)
            self.assertTrue(d["text"])

    def test_footprints_only_once(self):
        w = opening(bg="herbalist")
        for _ in range(3):
            at(w, "market", 1)
            w.player["inventory"]["herbs"] = [[w.day, 5, 0]]
            player_mod.perform(w, "stall:herbal")
            w.pending = None
            sim.advance_to_next_dawn(w)
            w.pending = None
        firsts = [d for d in view.deeds(w) if "頭一回" in d["text"] and "藥草" in d["text"]]
        self.assertEqual(len(firsts), 1)

    def test_repaying_your_own_loan_is_a_footprint(self):
        w = opening(bg="heir")
        at(w, "den", 4)
        w.npcs["qian"]["location"] = "den"
        player_mod.perform(w, "talk:qian")
        player_mod.perform(w, "borrow:50")
        lid = next(i for i in ids(w) if i.startswith("repay_own:"))
        player_mod.perform(w, lid)
        types = [w.facts[f]["type"] for f in w.player["deeds"]]
        self.assertIn("loan", types)
        self.assertIn("loan_repaid", types)


class MedicinePriceTests(unittest.TestCase):
    def buy(self, bg):
        w = opening(bg=bg)
        at(w, "pharmacy", 1)
        w.npcs["bai"]["location"] = "pharmacy"
        w.medicine_stock = 3
        w.player["money"] = 100
        w.flags.pop("_restock_day", None)       # 藥價只剩「同行」這一個原因，不受行商補貨、鎮外衝擊影響
        w.flags.pop("_shock", None)
        player_mod.perform(w, "talk:bai")
        label = next(a["label"] for a in player_mod.available_actions(w) if a["id"] == "buy_med")
        price, _ = market.medicine_price(w)
        w.feed = []
        player_mod.perform(w, "buy_med")
        return label, " ".join(b["text"] for b in w.feed), price

    def test_the_price_comes_with_its_reason(self):
        label, said, price = self.buy("herbalist")
        self.assertIn(f"{price}文", label)
        self.assertIn("同行", label, "a fellow healer is told why it's cheaper")
        self.assertIn(str(price), said)
        label, said, price = self.buy("scholar")
        self.assertEqual(price, sim.MEDICINE_PRICE)
        self.assertIn(str(price), said, "the seller says what the price is and why")
        self.assertIn("外地", said)


class NightTests(unittest.TestCase):
    def test_nobody_sleeps_in_the_open(self):
        for seed in range(1, 9):
            w = opening(seed)
            for day in range(6):
                at(w, "street", 5)
                for loc in OPEN_AIR:
                    for nid in w.present_npcs(loc):
                        n = w.npcs[nid]
                        self.assertNotEqual(n["home"], loc, f"seed={seed} {nid} stays at its stall at deep night")
                        w.player["location"] = loc
                        self.assertFalse(player_mod.asleep(w, nid), f"seed={seed} {nid} asleep in {loc}")
                w.player["location"] = "inn"
                sim.advance_to_next_dawn(w)
                w.pending = None

    def test_stall_keepers_sleep_at_their_lodgings(self):
        w = opening()
        keepers = [nid for nid, n in w.npcs.items() if n["home"] in OPEN_AIR and n["status"] == "normal"]
        self.assertTrue(keepers)
        at(w, "alley", 5)
        for nid in keepers:
            if w.npcs[nid]["status"] == "normal" and w.npcs[nid]["location"] == sim.bed(w.npcs[nid]):
                self.assertTrue(player_mod.asleep(w, nid))

    def test_no_stealing_without_a_mark(self):
        for seed in range(1, 6):
            w = opening(seed)
            w.player["money"] = 5
            at(w, "market", 5)
            self.assertNotIn("steal", ids(w), f"seed={seed}: the market is packed up and empty")
            at(w, "market", 1)
            if player_mod.steal_victim(w, "market"):
                self.assertIn("steal", ids(w), f"seed={seed}: by day there is a till to dip into")
            at(w, "street", 1)
            self.assertNotIn("steal", ids(w))


class AmbientTests(unittest.TestCase):
    def test_same_line_at_most_twice_in_ten_days(self):
        for seed in (2, 9):
            w = opening(seed)
            rng = random.Random(seed)
            seen = Counter()
            start = w.day
            route = ["temple", "street", "market", "street", "tavern"]
            while w.day - start < 10:
                w.player["location"] = rng.choice(route)
                w.player["talking_to"] = None
                w.feed = []
                sim.advance(w, TICKS_PER_PERIOD)
                w.pending = None
                for b in w.feed:
                    if b["kind"] == "ambient":
                        seen[b["text"]] += 1
            self.assertTrue(seen)
            self.assertLessEqual(max(seen.values()), 2, seen.most_common(3))

    def test_night_has_its_own_scenes(self):
        w = opening()
        at(w, "market", 5)
        night = set(LOCATIONS["market"]["ambient_night"])
        for _ in range(30):
            w.feed = []
            sim.ambient(w)
            for b in w.feed:
                self.assertIn(b["text"], night | set(__import__("rpg.content.locations", fromlist=["x"]).RAIN_AMBIENT))

    def test_no_street_scenes_while_asleep(self):
        w = opening()
        at(w, "temple", 4)
        w.feed = []
        player_mod.perform(w, "sleep_temple")
        self.assertFalse([b for b in w.feed if b["kind"] == "ambient"])
        self.assertNotIn("sleeping", w.player)


class TalkOptionsTests(unittest.TestCase):
    def test_first_layer_stays_short(self):
        worst = 0
        for seed in range(1, 6):
            w = opening(seed, bg=["heir", "herbalist", "scholar", "peddler", "escort"][seed - 1])
            w.player["money"] = 200
            rng = random.Random(seed)
            for _ in range(250):
                acts = player_mod.available_actions(w)
                if w.player.get("talking_to"):
                    worst = max(worst, dialogue.first_layer(acts))
                pool = [a for a in acts if not a["id"].startswith(("steal", "end_talk", "give", "lend", "gamble"))
                        and a.get("hint") != "info"]
                talks = [a for a in pool if a["id"].startswith("talk:")]
                a = rng.choice(talks) if talks and rng.random() < 0.5 else rng.choice(pool)
                player_mod.perform(w, a["id"])
        self.assertGreater(worst, 0)
        self.assertLessEqual(worst, dialogue.FIRST_LAYER_MAX)

    def test_money_choices_are_in_a_submenu(self):
        w = opening(bg="heir")
        at(w, "market", 1)
        nid = next(n for n in w.present_npcs("market") if not player_mod.asleep(w, n))
        player_mod.perform(w, f"talk:{nid}")
        groups = {a["id"].split(":")[0]: a["group"] for a in player_mod.available_actions(w)}
        for k in ("give", "lend"):
            if k in groups:
                self.assertIn(groups[k], dialogue.SUBMENU_GROUPS)


class TalentFeedbackTests(unittest.TestCase):
    def talent_beats(self, talent):
        n = 0
        for seed in range(1, 7):
            w = opening(seed, talent=talent)
            idle_days(w, 3)
            w.player["met"] = [x for x in w.npcs if w.npcs[x]["status"] == "normal"]   # 認得鎮上的人，才問得到別人
            at(w, "market", 1)
            for nid in [x for x in w.present_npcs("market") if not player_mod.asleep(w, x)]:
                if f"talk:{nid}" not in ids(w):      # 聊前一個人的時候時間過去了，這個人可能已經走了或有事找上門
                    w.pending = None
                    at(w, "market", 1)
                    if f"talk:{nid}" not in ids(w):
                        continue
                player_mod.perform(w, f"talk:{nid}")
                for _ in range(6):
                    asks = [i for i in ids(w) if i.startswith("ask_about:")] + [i for i in ids(w) if i == "ask_self"]
                    if not w.player.get("talking_to") or not asks:
                        break
                    w.feed = []
                    player_mod.perform(w, asks[0])
                    n += sum(1 for b in w.feed if b["kind"] == "talent")
                    w.pending = None
                if w.player.get("talking_to"):
                    player_mod.perform(w, "end_talk")
                at(w, "market", 1)
        return n

    def test_insight_shows_up_and_is_marked(self):
        self.assertGreater(self.talent_beats("耳朵特別靈，聽得出人話裡的遲疑"), 0)
        self.assertEqual(self.talent_beats(""), 0, "without the talent nothing is marked as one")

    def test_unrecognized_talent_is_called_background(self):
        w = opening(talent="前世是皇帝")
        intro = " ".join(b["text"] for b in self_intro(w))
        self.assertIn("只是你的來歷", intro)
        self.assertEqual(view.self_view(w)["talent_background"], ["前世是皇帝"])
        w = opening(talent="耳朵特別靈，聽得出人話裡的遲疑")
        self.assertNotIn("只是你的來歷", " ".join(b["text"] for b in self_intro(w)))
        self.assertEqual(view.self_view(w)["talent_background"], [])


if __name__ == "__main__":
    unittest.main()
