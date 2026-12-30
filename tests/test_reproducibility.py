"""世界層的可重現性：同一個種子、同一串玩家輸入，跑到同一個時間點，世界狀態必須完全一致（連擲骰的結果也一樣）。

會影響 NPC 行為的都算世界（state_hash 看的東西）；措辭、說書人、顯示可以不重現，但不能回頭影響世界。
說書人開關由 tests/test_llm_harness.py 守著（開著說書人的世界跟沒有說書人的影子世界逐回合比雜湊）。這裡守另外三件事：

1. 換 PYTHONHASHSEED（Python 的字串雜湊隨機化）：set／dict 的順序不能偷偷影響擲骰。
2. 換一套措辭亂數：世界雜湊不變（措辭的記性不在世界狀態裡，見 World.text）。
3. 標準碼：種子 42 照固定的動作玩到固定的時間點，世界雜湊要是 GOLDEN。

標準碼什麼時候該更新：只有**刻意改了世界規則**（機率、權重、新的擲骰、新的事件……）時。
更新時在 PR 說明裡寫為什麼世界該變。只改措辭、說書人、畫面，標準碼卻變了，就是有東西跨層影響了世界——要找出來，不是更新標準碼。
注意：世界共用一條 world.rng，任何地方多擲（或少擲）一次骰，之後的結果都會整個換掉，所以改規則幾乎一定會讓標準碼變。
"""

import os
import random
import subprocess
import sys
import unittest

from support import ROOT, new_world

from rpg import player as player_mod
from rpg import speech

GOLDEN_SEED = 42
GOLDEN_STEPS = 200
GOLDEN = "3ab9beb34d3cd4d2"      # 線索冷掉變傳聞：失竊案擱下多一條「捕頭不查了」的事實（捕頭與失主知道、不擲骰；種子 42 這局第 13、16 天各擱下一件，鎮民挑話題多了候選，之後跟著換；拿掉 sim.shelved 就是 b098d9bf9c446ae1；第 16 天那件是當場撞破、沒丟成錢的，多記 attempt 一欄，不記這一欄是 f6cf3d79afea191a）；珠串第 3 支後半：鎮民挑話題照珠子熱度加減份量（beads.topic_factor；話題份量一律 100 時是 33015eacec69fc2f，只差 flags["_beads"] 多記哪件事屬於哪顆、還在進行的事冷得慢；之前 b72a60a79e95d42f）；珠串第 3 支下一段：鄰居自己看出來的難處記成閒話（knows 多一個 open），可以不看好感 30 往下傳（只多記 open、不改傳話是 7e7449489719526f；之前 2fa9d946739a78cc）；珠串第 3 支前半：鄰居擲骰看不看得出誰家有急難處（hardship.notice，多了擲骰與知道的事；拿掉它就是 449dc5e9c1c59c0b，種子 42 這局沒有熟人出門找人、熟人提難處的份量也沒改到挑的話）；珠子熱度（珠串第 2 支，只多記一張表在 flags["_beads"]、不擲骰；拿掉這一欄雜湊就是 a1717d8e51d6c354，tests/test_beads.py 守住）；快到期的債那條「有難處」記下真正的債主（多一個 lender 角色、說法照真的債主；世界走向不變，把這兩處還原雜湊就跟原本一樣，原本 6c87c0badff7166e）；跟人打聽下落（線人第二支）：談話多了「這一帶誰最清楚」「見過某某沒有」選項，腳本照新的選單挑、問了就擲骰（把這兩個選項拿掉雜湊就是 43df89021ec2eb02）；目擊簿（線人第一支，只多記一張表在 flags["_sightings"]、不擲骰；拿掉這一欄雜湊就是 7c153dfaa8b8f488，tests/test_sightings.py 守住）；人流熱力圖（只多記一張表在 flags["_footfall"]、不擲骰；拿掉這一欄雜湊就是 554bb72f79a91da2，tests/test_footfall.py 守住）；合在員外田產（#127）之後重算（只有社會制裁那支是 f74f12ad01797f6c）；犯事的後果（社會制裁）：巡的人在場擲骰當場扣人、賠湯藥費，吃過虧的人再犯份量降，官差違法傳到上頭擲骰停差（改前 2ae6ffab95ae481f）；偷東西、打架改走擲骰入口（照 30 天倒算，先擲違規冒險、再挑日常的事），官差收錢放人照罕見事倒算（改前 365a7f9803d3fa41）；擲骰照性質分類（Cody 2026-12-20）：每個擲骰各自照種類夾範圍、不再一律 3～97，罕見事照 30 天倒算，幾個直接比亂數的地方改走擲骰入口（改前是 cb0f68a2c9d357c3）；第六輪 19 坊門過夜（合在 17、18 之後）：腳本在種子 42 碰上有人在家看門的坊門，多了塞錢的選項，熬夜隔天做活多擲失手（只有 19 時腳本沒碰上，雜湊不變）；17＋18 合起來是 57982cd7e3e6bfd2；第六輪 17＋18 合併：兩支都改了世界走向（私店多了擲骰）或腳本挑到的選項（打聽收成一個入口），合起來重算；只有 18 是 7b7d9309a2432c1d、只有 17 是 bb0324ac69397bae；第六輪 17：私店照身分擲骰開（有正當店面、官差份量小但不是零），開了會被看到、被告發、被巡到的機率照身分與地點（多了擲骰；改前是 1b2b1d9e86555ee9）；第六輪 8：鎮外衝擊結束那句存進事實時不再自帶句號（只差三條事實的文字，補回句號就是 8bd0f226c431653c）；第六輪：痕跡層記下每個人離開一個地方時往哪去（追查報下一站；只多記、不擲骰，拿掉這三欄雜湊就是坊門那支的 dee77f33cca9ec8e）；第六輪：深夜坊門前說情、翻牆改成門前那一刻先擲骰再讓時間往前推（腳本在種子 42 敲了 9 次門、翻 4 次牆，擲骰跟時辰流轉的先後換了）；第 8 支：角色記下去過時看到的人多人少（player["crowd"]，Cody 定存在角色身上）；第 7 支痕跡層（第 7 支：警戒讓閒逛的人擲骰繞開、追查擲骰）；第 5 支私店、第 4 支坊門夜禁、第 3 支地圖接進世界；state_hash() 的前 16 碼；見檔頭「什麼時候該更新」
# 沒有地圖的舊鎮（舊存檔、map_version=0）：不碰地圖的規則照舊。加地圖之前是 c4eb4f7ee803309d；
# 第 3 支另外修了「睡得早，半夜才回來睡的人不算在身邊」（舊鎮也適用），所以換成這個。
GOLDEN_OLD_TOWN = "194fdc3006c39d87"   # 珠串第 3 支後半：挑話題照熱度（份量一律 100 時是 59b3864414e55e26；之前 5685564937156aef）；珠串第 3 支下一段：看出來的難處記 open（這局只多了這個記號，傳話沒變；之前 33dcffadda43f79f）；珠串第 3 支前半：熟人不在身邊就不擲「開口」的骰（不挪人；只改這個是 8cc5ed2f5fe5981c，這局有一位熟人碰上你開口），加上鄰居擲骰看出急難處；珠子熱度（只多記 flags["_beads"]；拿掉就是 ae30f21e980760b3）；同一件事記恨同一人的梁子併成一條風聲、同一對中斷後接回原本那條、一條風聲一次只擲一回告訴玩家（只還原 bonds.py 就是 ce8746e4e3c57942）；第八輪：結梁子的風聲記下為了哪一類事、怨氣淡了多一條「淡了」的風聲（新事實，傳過風聲的街坊知道；只還原 bonds.py 就是 8d5f8775d1603f2c，種子 42 有地圖那局沒碰上，GOLDEN 不變）；有難處記下真正的債主（只多存角色與說法，原本 7f4dab26955fda83）；合在員外田產之後（只有社會制裁那支是 f85eeaabd467e220）；社會制裁（改前 aa00855c9818e419）；行為表改走擲骰入口（改前 f2ee0fa9f1b7cc80）；擲骰照性質分類（改前 7265a7b14b552501）；第六輪 8：衝擊結束事實少句號（補回句號就是 18d8fcf2d23705db）


def scripted(seed: int = GOLDEN_SEED, steps: int = GOLDEN_STEPS, background: str = "peddler", map_version: int = 1):
    """固定的玩家輸入：每一步從伺服器給的清單裡，用獨立的亂數挑一個（不碰 world.rng）。"""
    w = new_world(seed, background, map_version=map_version)
    pick = random.Random(f"player:{seed}")
    for _ in range(steps):
        acts = player_mod.available_actions(w)
        player_mod.perform(w, pick.choice(acts)["id"])
    return w


CHILD = (
    "import sys; sys.path.insert(0, {root!r}); sys.path.insert(0, {tests!r});"
    "from test_reproducibility import scripted; print(scripted().state_hash())"
)


class ReproducibilityTests(unittest.TestCase):
    def test_same_world_under_any_string_hash_seed(self):
        code = CHILD.format(root=ROOT, tests=os.path.join(ROOT, "tests"))
        hashes = set()
        for hs in ("0", "1", "4242"):
            env = dict(os.environ, PYTHONHASHSEED=hs)
            out = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=300)
            self.assertEqual(out.returncode, 0, out.stderr[-2000:])
            hashes.add(out.stdout.strip())
        self.assertEqual(len(hashes), 1, f"set/dict order leaked into the world: {hashes}")

    def test_different_wording_same_world(self):
        plain = scripted()
        orig = speech.text_rng

        def salted(w, owner):
            return random.Random(f"another wording:{orig(w, owner).random()}")

        speech.text_rng = salted
        try:
            other = scripted()
        finally:
            speech.text_rng = orig
        self.assertNotEqual(plain.text["said"], other.text["said"], "the salt really changed the wording")
        self.assertEqual(plain.state_hash(), other.state_hash(), "wording must not change the world")

    def test_wording_memory_is_not_world_state(self):
        w = scripted(steps=60)
        self.assertTrue(w.text["said_n"] > 0)
        for k in ("said", "said_n", "said_day", "small_news", "remarked", "last_look"):
            self.assertNotIn(k, w.player)
            self.assertNotIn(k, w.to_dict())

    def test_golden_world(self):
        got = scripted().state_hash()[:16]
        self.assertEqual(
            got, GOLDEN,
            "seed 42 的世界變了。刻意改了世界規則：把 GOLDEN 換成新的值，並在 PR 說明裡寫為什麼。"
            "只改了措辭／說書人／畫面：有東西跨層影響了世界，要找出來。",
        )

    def test_old_town_world_unchanged(self):
        """沒有地圖的舊鎮（舊存檔讀進來就是這樣）：照舊的長街、一步照舊的時間，世界雜湊固定。"""
        self.assertEqual(scripted(map_version=0).state_hash()[:16], GOLDEN_OLD_TOWN)


if __name__ == "__main__":
    unittest.main()
