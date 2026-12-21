"""存檔版本、遷移、存檔槽、覆蓋前備份、世界種子。

fixtures/save_v1.json 是用版本 1（2026-12 之前的 main）真的玩出來的 autosave.json，原封不動。
版本 2 有兩種形狀（見 rpg/savefile.py 檔頭），各有一份真的玩出來的樣本：
fixtures/save_v2_unwrapped.json（試玩回饋一的 main，沒包裝、一個時辰 6 格）、
fixtures/save_v2_slots.json（存檔槽分支，有包裝、一個時辰 2 格）。
fixtures/save_v3.json（版本 3 的 main 真的玩出來的 slot1.json；措辭的記性還在 world.player 裡）。
fixtures/save_v4.json（版本 4 的 main 44c22ca 真的玩出來的 slot1.json；郎中，還沒有藥草、藥鋤、雜貨攤存貨）。
fixtures/save_v5.json（版本 5 的 main 5df2a36 真的玩出來的 slot1.json；郎中，身上有一批採回來的藥草，一批只記兩個數）。
fixtures/save_v6.json（版本 6 的 main b311ea3 真的玩出來的 slot1.json；書生，還沒有地圖）。
fixtures/save_v7.json（版本 7 的 main dd26189 真的玩出來的 slot1.json；貨郎，有地圖，地主的田產還沒登記成名下產業）。
之後改存檔結構時不要改這份檔案：再加一份新版本的樣本，確保每一代舊檔都還讀得進來。
"""

import json
import os
import shutil
import tempfile
import unittest

from support import ROOT

from rpg import player as player_mod
from rpg.game import Game, SlotOccupied, parse_seed
from rpg.narrator import Narrator
from rpg.savefile import BACKUPS_PER_SLOT, MIGRATIONS, SAVE_VERSION, SaveError, SaveStore, _scale_ticks, migrate, summarize
from rpg.world import TICKS_PER_PERIOD, World

V1 = os.path.join(ROOT, "tests", "fixtures", "save_v1.json")
V2_UNWRAPPED = os.path.join(ROOT, "tests", "fixtures", "save_v2_unwrapped.json")
V2_SLOTS = os.path.join(ROOT, "tests", "fixtures", "save_v2_slots.json")
V3 = os.path.join(ROOT, "tests", "fixtures", "save_v3.json")
V4 = os.path.join(ROOT, "tests", "fixtures", "save_v4.json")
V5 = os.path.join(ROOT, "tests", "fixtures", "save_v5.json")
V6 = os.path.join(ROOT, "tests", "fixtures", "save_v6.json")
V7 = os.path.join(ROOT, "tests", "fixtures", "save_v7.json")
TEXT_KEYS = ("said", "said_n", "said_day", "small_news", "remarked")


def after_v4(world: dict) -> dict:
    """版本 4 之後的遷移只補新欄位（藥草行囊、雜貨攤存貨）：拿來比對「其他一字不動」時，預期的那一邊也補上。"""
    w = json.loads(json.dumps(world))
    for v in range(4, SAVE_VERSION):
        w = MIGRATIONS[v]({"version": v, "world": w})["world"]
    return w


def after_v7(world: dict) -> dict:
    """版本 7 之後的遷移只補一筆產業：拿來比對「其他一字不動」時，預期的那一邊也補上。"""
    w = json.loads(json.dumps(world))
    for v in range(7, SAVE_VERSION):
        w = MIGRATIONS[v]({"version": v, "world": w})["world"]
    return w


def split_text(world: dict) -> tuple[dict, dict]:
    """舊格式的 world（措辭記性在 player 裡）→ 遷移到版本 4 應得的 (world, text)。"""
    world = json.loads(json.dumps(world))
    text = {"said": {}, "said_n": 0, "said_day": {}, "small_news": [], "remarked": {}}
    for k in TEXT_KEYS:
        if k in world["player"]:
            text[k] = world["player"].pop(k)
    return world, text


def v1_raw() -> dict:
    with open(V1, encoding="utf-8") as f:
        return json.load(f)


def v1_in_new_time() -> dict:
    """版本 1 的世界、時間換算成一個時辰 6 格：遷移應該得到的樣子。"""
    old = {k: v for k, v in v1_raw().items() if k != "version"}
    return _scale_ticks(old)


def read_json(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def game(d=None) -> Game:
    return Game(save_dir=d or tempfile.mkdtemp(), narrator=Narrator(mode="off"))


def wait(g: Game, n=1):
    for _ in range(n):
        acts = player_mod.available_actions(g.world)
        aid = next((a["id"] for a in acts if a["id"] == "wait"), None) or next(a["id"] for a in acts if a["id"].startswith("pend:"))
        g.act(aid)


class MigrationTests(unittest.TestCase):
    def test_every_old_version_has_a_step(self):
        self.assertEqual(sorted(MIGRATIONS), list(range(1, SAVE_VERSION)))

    def test_v1_save_migrates_without_losing_anything(self):
        raw = v1_raw()
        self.assertEqual(raw["version"], 1, "the fixture really is the old format")
        d, original = migrate(raw)
        self.assertEqual((original, d["version"]), (1, SAVE_VERSION))
        self.assertEqual(raw["version"], 1, "migrate does not touch its input")
        # 事實、知識、RNG 都還在同一個物件裡，一個不少；只有記成「第幾格」的時間換算了
        world, text = split_text(v1_in_new_time())
        self.assertEqual(d["world"], after_v4(world))
        self.assertEqual(d["text"], text, "措辭的記性搬到 text，一句不少")
        self.assertEqual(d["world"]["clock"], raw["clock"] * (TICKS_PER_PERIOD // 2))
        for key in ("facts", "rng_state", "npcs", "player", "things"):
            self.assertIn(key, d["world"])

    def test_migrated_world_plays_on_exactly_like_the_old_loader(self):
        raw = v1_raw()
        old_way = World.from_dict(after_v4(v1_in_new_time()))   # 版本 1 的世界，時間換算過（再補上版本 5 的新欄位）
        new_way = World.from_dict(migrate(raw)[0]["world"])
        self.assertEqual(old_way.state_hash(), new_way.state_hash())
        for _ in range(30):
            acts = player_mod.available_actions(old_way)
            aid = acts[(old_way.clock * 7) % len(acts)]["id"]
            player_mod.perform(old_way, aid)
            player_mod.perform(new_way, aid)
        self.assertEqual(old_way.state_hash(), new_way.state_hash())

    def test_both_v2_shapes_migrate(self):
        """兩條分支同時把版本號升到 2：沒包裝的（時間已是 6 格）只補包裝，有包裝的（時間還是 2 格）換算時間。"""
        un, slots = read_json(V2_UNWRAPPED), read_json(V2_SLOTS)
        self.assertEqual((un["version"], "world" in un, slots["version"], "world" in slots), (2, False, 2, True))
        d, original = migrate(un)
        self.assertEqual((original, d["version"]), (2, SAVE_VERSION))
        world, text = split_text({k: v for k, v in un.items() if k != "version"})
        self.assertEqual(d["world"], after_v4(world), "nothing to convert")
        self.assertEqual(d["text"], text)
        d2, _ = migrate(slots)
        self.assertEqual(d2["meta"], slots["meta"])
        self.assertEqual(d2["world"]["clock"], slots["world"]["clock"] * (TICKS_PER_PERIOD // 2))
        for d in (d, d2):
            w = World.from_dict(d["world"])
            for _ in range(10):
                acts = player_mod.available_actions(w)
                player_mod.perform(w, acts[(w.clock * 7) % len(acts)]["id"])
        # 同一個時辰：時間換算後還在原本那個時辰
        self.assertEqual(summarize(World.from_dict(d2["world"]))["period"], slots["meta"]["period"])

    def test_v3_moves_wording_memory_out_of_the_world(self):
        """版本 3 → 4：措辭的記性從 world.player 搬到 text；世界的其他部分一字不動，讀回來的世界雜湊跟舊讀法一樣。"""
        raw = read_json(V3)
        self.assertEqual(raw["version"], 3, "the fixture really is the old format")
        self.assertTrue(raw["world"]["player"].get("said"), "the fixture has wording memory to move")
        d, original = migrate(raw)
        self.assertEqual((original, d["version"]), (3, SAVE_VERSION))
        world, text = split_text(raw["world"])
        self.assertEqual(d["world"], after_v4(world))
        self.assertEqual(d["text"], text)
        self.assertEqual(d["meta"], raw["meta"])
        for k in TEXT_KEYS:
            self.assertNotIn(k, d["world"]["player"])
        # 舊讀法（直接把版本 3 的 world 丟給 from_dict）跟遷移後的讀法，得到同一個世界、同一份措辭記性
        old_way = World.from_dict(after_v4(raw["world"]))
        new_way = World.from_dict(d["world"], text=d["text"])
        self.assertEqual(old_way.state_hash(), new_way.state_hash())
        self.assertEqual(old_way.text, new_way.text)
        for _ in range(30):
            acts = player_mod.available_actions(old_way)
            aid = acts[(old_way.clock * 7) % len(acts)]["id"]
            player_mod.perform(old_way, aid)
            player_mod.perform(new_way, aid)
        self.assertEqual(old_way.state_hash(), new_way.state_hash())
        self.assertEqual(old_way.text, new_way.text)

    def test_v4_gets_empty_herb_pack_and_tool_stock(self):
        """版本 4 → 5：玩家行囊補上空的藥草與藥鋤、雜貨攤補上開局那幾副存貨；其他一字不動，讀進來照樣能玩。"""
        from rpg import herbs

        raw = read_json(V4)
        self.assertEqual(raw["version"], 4, "the fixture really is the old format")
        self.assertNotIn("goods", raw["world"]["npcs"]["chenbo"])
        d, original = migrate(raw)
        self.assertEqual((original, d["version"]), (4, SAVE_VERSION))
        self.assertEqual(d["world"]["player"]["inventory"]["herbs"], [])
        self.assertEqual(d["world"]["player"]["inventory"][herbs.TOOL], 0)
        self.assertEqual(d["world"]["npcs"]["chenbo"]["goods"], {herbs.TOOL: herbs.TOOL_STOCK})
        self.assertEqual(d["text"], raw["text"])
        self.assertEqual(d["meta"], raw["meta"])
        rest = json.loads(json.dumps(d["world"]))
        del rest["npcs"]["chenbo"]["goods"]
        for k in ("herbs", herbs.TOOL):
            del rest["player"]["inventory"][k]
        self.assertEqual(rest, after_v7(raw["world"]))
        w = World.from_dict(d["world"], text=d["text"])
        for _ in range(40):
            acts = player_mod.available_actions(w)
            player_mod.perform(w, acts[(w.clock * 7) % len(acts)]["id"])

    def test_v5_herb_batches_get_a_wrong_count(self):
        """版本 5 → 6：一批藥草從 [採的那天, 幾把] 補成 [採的那天, 幾把, 0]（版本 5 只有會草藥的人能採，不會採錯）；其他一字不動。"""
        from rpg import herbs

        raw = read_json(V5)
        self.assertEqual(raw["version"], 5, "the fixture really is the old format")
        old = raw["world"]["player"]["inventory"]["herbs"]
        self.assertTrue(old and all(len(b) == 2 for b in old), "the fixture has old-shape batches")
        d, original = migrate(raw)
        self.assertEqual((original, d["version"]), (5, SAVE_VERSION))
        self.assertEqual(d["world"]["player"]["inventory"]["herbs"], [b + [0] for b in old])
        self.assertEqual((d["text"], d["meta"]), (raw["text"], raw["meta"]))
        rest = json.loads(json.dumps(d["world"]))
        rest["player"]["inventory"]["herbs"] = old
        self.assertEqual(rest, after_v7(raw["world"]))
        w = World.from_dict(d["world"], text=d["text"])
        self.assertEqual(herbs.count(w), sum(n for _, n in old))
        for _ in range(40):
            acts = player_mod.available_actions(w)
            player_mod.perform(w, acts[(w.clock * 7) % len(acts)]["id"])

    def test_v6_reads_as_map_version_0(self):
        """版本 6 → 7：舊存檔沒有地圖，讀進來是地圖版本 0（照舊長街掛全部、一步照舊花那麼久）；存檔內容一字不動，世界雜湊也不變。"""
        from rpg import townmap
        from rpg.content.locations import LOCATIONS
        from rpg.world import COST

        raw = read_json(V6)
        self.assertEqual(raw["version"], 6, "the fixture really is the old format")
        self.assertNotIn("map", raw["world"])
        d, original = migrate(raw)
        self.assertEqual((original, d["version"]), (6, SAVE_VERSION))
        self.assertEqual(d["world"], after_v7(raw["world"]))
        w = World.from_dict(d["world"], text=d["text"])
        self.assertEqual(townmap.version(w), 0)
        loc = w.player["location"]
        self.assertEqual(townmap.neighbors(w, loc), LOCATIONS[loc]["neighbors"])
        self.assertEqual(townmap.move_ticks(w, loc, LOCATIONS[loc]["neighbors"][0]), COST["move"])
        for _ in range(40):
            acts = player_mod.available_actions(w)
            player_mod.perform(w, acts[(w.clock * 7) % len(acts)]["id"])
        self.assertEqual(townmap.version(w), 0)
        self.assertTrue(all(n.get("road") is None for n in w.npcs.values()))

    def test_v7_registers_the_estate(self):
        """版本 7 → 8：地主的田產補登記成名下產業（多一筆 ESTATE），其他一字不動；讀進來照常玩得下去。"""
        from rpg import privshop
        from rpg.world import ESTATE

        raw = read_json(V7)
        self.assertEqual(raw["version"], 7, "the fixture really is the old format")
        self.assertNotIn(ESTATE, raw["world"]["properties"])
        d, original = migrate(raw)
        self.assertEqual((original, d["version"]), (7, SAVE_VERSION))
        self.assertEqual(d["world"]["properties"][ESTATE]["owner"], "feng")
        rest = json.loads(json.dumps(d["world"]))
        del rest["properties"][ESTATE]
        self.assertEqual(rest, raw["world"])
        w = World.from_dict(d["world"], text=d["text"])
        self.assertEqual(privshop.stake(w, "feng"), "shop")
        for _ in range(40):
            acts = player_mod.available_actions(w)
            player_mod.perform(w, acts[(w.clock * 7) % len(acts)]["id"])

    def test_wording_memory_survives_save_and_load(self):
        d = tempfile.mkdtemp()
        g = game(d)
        g.new("scholar", 5)
        wait(g, 12)
        self.assertTrue(g.world.text["said_n"] > 0)
        saved = read_json(g.store.path(g.slot))
        self.assertNotIn("said", saved["world"]["player"])
        g2 = game(d)
        g2.resume(g.slot)
        self.assertEqual(g2.world.text, g.world.text)
        self.assertEqual(g2.world.state_hash(), g.world.state_hash())

    def test_v2_autosave_from_before_slots_is_adopted(self):
        d = tempfile.mkdtemp()
        shutil.copy(V2_UNWRAPPED, os.path.join(d, "autosave.json"))
        g = game(d)
        self.assertFalse(g.store.listing()[0]["empty"])
        self.assertNotIn("broken", g.store.listing()[0])
        g.resume(1)
        self.assertEqual(read_json(g.store.path(1))["version"], SAVE_VERSION)

    def test_older_v1_without_things_still_loads(self):
        raw = v1_raw()
        raw.pop("things"), raw.pop("thing_seq")
        d, _ = migrate(raw)
        self.assertEqual((d["world"]["things"], d["world"]["thing_seq"]), ({}, 0))
        World.from_dict(d["world"])

    def test_unknown_or_future_versions_are_refused_with_a_message(self):
        for bad in ({"version": SAVE_VERSION + 1, "world": {}}, {"world": {}}, {"version": "2"}, {"version": 0},
                    [], {"version": SAVE_VERSION, "meta": {}}, {"version": True}):
            with self.assertRaises(SaveError, msg=repr(bad)):
                migrate(bad)

    def test_loading_a_v1_slot_backs_up_the_original_and_rewrites_it(self):
        d = tempfile.mkdtemp()
        shutil.copy(V1, os.path.join(d, "slot1.json"))
        g = game(d)
        r = g.resume(1)
        self.assertEqual(r["game"], {"slot": 1, "seed": 4242})
        with open(g.store.path(1), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["version"], SAVE_VERSION, "rewritten in the new format")
        backups = g.store.backups("slot1")
        self.assertEqual(len(backups), 1)
        with open(backups[0], encoding="utf-8") as f, open(V1, encoding="utf-8") as g1:
            self.assertEqual(f.read(), g1.read(), "the old file is kept byte for byte")


class LegacyAutosaveTests(unittest.TestCase):
    def test_old_single_autosave_becomes_slot_one(self):
        d = tempfile.mkdtemp()
        shutil.copy(V1, os.path.join(d, "autosave.json"))
        g = game(d)
        self.assertFalse(os.path.exists(os.path.join(d, "autosave.json")))
        self.assertTrue(g.store.exists(1))
        self.assertEqual(len(g.store.backups("autosave")), 1, "a copy of the original is kept")
        slots = g.slots()
        self.assertEqual(slots[0]["seed"], 4242)
        self.assertEqual(slots[0]["day"], 1)
        self.assertEqual([s["empty"] for s in slots], [False, True, True])
        r = g.resume()                                       # 「繼續上次的旅程」接得上
        self.assertEqual(r["game"]["slot"], 1)

    def test_autosave_goes_to_the_first_free_slot_and_never_over_a_journey(self):
        d = tempfile.mkdtemp()
        g = game(d)
        g.new("scholar", 3)
        with open(g.store.path(1), encoding="utf-8") as f:
            mine = f.read()
        shutil.copy(V1, os.path.join(d, "autosave.json"))
        g2 = game(d)
        with open(g2.store.path(1), encoding="utf-8") as f:
            self.assertEqual(f.read(), mine)
        self.assertTrue(g2.store.exists(2))


class SlotTests(unittest.TestCase):
    def test_three_slots_hold_three_separate_journeys(self):
        d = tempfile.mkdtemp()
        g = game(d)
        for seed in (101, 102, 103):
            g.new("peddler", seed)
            wait(g, 2)
        self.assertEqual([s["seed"] for s in g.slots()], [101, 102, 103])
        with self.assertRaises(SlotOccupied):
            g.new("peddler", 104)                            # 沒有空槽位就要玩家選一個覆蓋
        g2 = game(d)
        for slot, seed in ((2, 102), (1, 101), (3, 103)):
            g2.resume(slot)
            self.assertEqual(g2.world.seed, seed)
            other = game(d)
            other.resume(slot)
            self.assertEqual(other.world.state_hash(), g2.world.state_hash())

    def test_playing_one_slot_never_touches_another(self):
        d = tempfile.mkdtemp()
        g = game(d)
        g.new("peddler", 5, slot=1)
        g.new("peddler", 6, slot=2)
        with open(g.store.path(1), encoding="utf-8") as f:
            one = f.read()
        wait(g, 4)
        with open(g.store.path(1), encoding="utf-8") as f:
            self.assertEqual(f.read(), one)

    def test_overwrite_needs_confirmation_and_always_backs_up(self):
        d = tempfile.mkdtemp()
        g = game(d)
        g.new("scholar", 9, slot=1)
        wait(g, 3)
        with open(g.store.path(1), encoding="utf-8") as f:
            before = f.read()
        with self.assertRaises(SlotOccupied):
            g.new("scholar", 10, slot=1)
        self.assertEqual(g.world.seed, 9)
        self.assertEqual(g.store.backups("slot1"), [])
        g.new("scholar", 10, slot=1, overwrite=True)
        self.assertEqual(g.world.seed, 10)
        [b] = g.store.backups("slot1")
        with open(b, encoding="utf-8") as f:
            self.assertEqual(f.read(), before)
        # 備份可以直接當存檔讀回來
        back = World.from_dict(migrate(read_json(b))[0]["world"])
        self.assertEqual(back.seed, 9)

    def test_backups_are_capped_per_slot(self):
        d = tempfile.mkdtemp()
        g = game(d)
        g.new("scholar", 1, slot=3)
        for s in range(2, BACKUPS_PER_SLOT + 4):
            g.new("scholar", s, slot=3, overwrite=True)
        self.assertEqual(len(g.store.backups("slot3")), BACKUPS_PER_SLOT)
        seeds = sorted(read_json(p)["world"]["seed"] for p in g.store.backups("slot3"))
        self.assertEqual(seeds, list(range(BACKUPS_PER_SLOT + 3 - BACKUPS_PER_SLOT, BACKUPS_PER_SLOT + 3)),
                         "the newest backups are kept")

    def test_broken_slot_is_listed_not_crashing(self):
        d = tempfile.mkdtemp()
        g = game(d)
        g.new("scholar", 2, slot=1)
        with open(g.store.path(2), "w", encoding="utf-8") as f:
            f.write("{not json")
        with open(g.store.path(3), "w", encoding="utf-8") as f:
            json.dump({"version": SAVE_VERSION + 5}, f)
        slots = game(d).slots()
        self.assertNotIn("broken", slots[0])
        self.assertIn("broken", slots[1])
        self.assertIn("較新版", slots[2]["broken"])
        g2 = game(d)
        self.assertEqual(g2.latest_slot(), 1, "continue skips broken slots")
        with self.assertRaises(player_mod.ActionError):
            g2.resume(2)

    def test_slot_summary_shows_only_what_the_player_knows(self):
        g = game()
        r = g.new("herbalist", 77)
        s = g.slots()[0]
        v = r["view"]
        self.assertEqual((s["background"], s["day"], s["period"], s["place"], s["seed"]),
                         (v["player"]["background"], v["day"], v["period"], v["location"]["name"], 77))


class SeedTests(unittest.TestCase):
    def test_parse_seed(self):
        self.assertIsNone(parse_seed(None))
        self.assertIsNone(parse_seed(""))
        self.assertIsNone(parse_seed("  "))
        self.assertEqual(parse_seed(" 42 "), 42)
        self.assertEqual(parse_seed(2**31 - 1), 2**31 - 1)
        self.assertEqual(parse_seed("１２"), 12, "full-width digits typed with a Chinese IME are fine")
        for bad in (0, -1, 2**31, "x", "4.2", "-5", True, 1.0):
            with self.assertRaises(player_mod.ActionError, msg=repr(bad)):
                parse_seed(bad)

    def test_same_seed_same_choices_same_world(self):
        a, b = game(), game()
        ra = a.new("escort", "5150", skills=[], talent="")
        rb = b.new("escort", 5150)
        self.assertEqual(a.world.state_hash(), b.world.state_hash())
        self.assertEqual(ra["view"]["beats"], rb["view"]["beats"])

    def test_random_seed_is_reported_so_a_bug_can_be_replayed(self):
        g = game()
        r = g.new("escort")
        seed = r["game"]["seed"]
        self.assertTrue(1 <= seed < 2**31)
        again = game()
        again.new("escort", seed)
        self.assertEqual(again.world.state_hash(), g.world.state_hash())


if __name__ == "__main__":
    unittest.main()
