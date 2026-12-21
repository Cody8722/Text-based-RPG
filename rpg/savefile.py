"""存檔檔案：版本、遷移、存檔槽、覆蓋前備份。

一個存檔檔案是一個 JSON 物件：

    {"version": 4, "meta": {...}, "world": {...World.to_dict()...}, "text": {...World.text_to_dict()...}}

- `world` 是整個世界：事實、知識、RNG 狀態都在裡面，一起存、一起讀（CLAUDE.md：不要另開生命週期不同的記憶庫）。
- `meta` 只是給「選存檔槽」畫面看的摘要（出身、第幾日、在哪、種子、存檔時間），內容都是玩家自己看得到的東西；
  讀檔時不會拿 meta 去改世界。
- 版本 1（2026-12 之前）是把 World.to_dict() 直接寫成整個檔案（`version` 在最外層、沒有 meta），一個時辰 2 格。
- 版本 2 有兩種形狀（兩條分支同時把版本號升到 2，合併時才對上）：
  - 包成 {version, meta, world}、一個時辰仍是 2 格（存檔槽分支）；
  - 整個檔案仍是 World.to_dict()、一個時辰已改成 6 格（試玩回饋一）。
  兩種都在 2 → 3 這一步換成現在的格式：有包裝的換算時間，沒包裝的補上包裝。
- 版本 3：包成 {version, meta, world}，一個時辰 6 格。
- 版本 4：措辭的記性（誰說過哪句、文字亂數的計數、聽過的鎮上瑣事、誰提過玩家的哪件事：`said`、`said_n`、`said_day`、`small_news`、`remarked`）從 `world.player` 搬到最外層的 `text`。
  它只影響「怎麼說」，不是世界狀態；搬出來之後，換一套措辭，世界雜湊照樣一樣。仍然跟世界存在同一個檔案裡、一起讀寫。
- 版本 5：賣的藥草要上山採、會枯、要工具（rpg/herbs.py）。玩家行囊多了 `herbs`（一批一批：[採的那天, 幾把]）與 `herb_tools`；
  雜貨攤的攤主多了 `goods`（藥鋤、藥簍的存貨）。舊存檔補上空的行囊與開局那幾副存貨。
- 版本 6：誰都能上山採藥，不會草藥的人會採錯。一批藥草從 `[採的那天, 幾把]` 變成 `[採的那天, 採對的幾把, 採錯的幾把]`；
  舊存檔的藥草都是會草藥的人採的，補上 0（沒有採錯的）。玩家上山的趟數 `herb_trips` 懶建立，不用遷移。

改 world 結構時：把 SAVE_VERSION 加一，在 MIGRATIONS 補一個「舊版 → 新版」的函式（只吃 dict、回傳 dict），
並在 tests/test_savefile.py 加一份舊版的樣本檔測試。不要直接改舊的遷移函式。
"""

from __future__ import annotations

import copy
import json
import os
import re
import shutil
import time

SAVE_VERSION = 8
SLOTS = (1, 2, 3)
BACKUPS_PER_SLOT = 5
LEGACY_NAME = "autosave.json"      # 版本 1 時代唯一的存檔
BACKUP_DIR = "backups"


class SaveError(Exception):
    """存檔讀不進來（壞掉、太新、版本不明）。訊息是給玩家看的。"""


# ---------------- 遷移 ----------------
def _v1_to_v2(d: dict) -> dict:
    """版本 1：整個檔案就是 World.to_dict()。版本 2：包成 {version, meta, world}。"""
    world = {k: v for k, v in d.items() if k != "version"}
    world.setdefault("things", {})        # 更早的版本 1 存檔還沒有「東西」
    world.setdefault("thing_seq", 0)
    return {"version": 2, "meta": {}, "world": world}


def _scale_ticks(world: dict) -> dict:
    """一個時辰從 2 格改成 6 格：所有記成「第幾格」的時間點一起乘上去。"""
    from .world import TICKS_PER_PERIOD
    k = TICKS_PER_PERIOD // 2
    world["clock"] = world["clock"] * k
    p = world["player"]
    for v in p.get("visits", {}).values():
        v[0] = v[0] * k
    p["watched"] = {loc: c * k for loc, c in p.get("watched", {}).items()}
    for n in world["npcs"].values():
        if n.get("drunk_until", -1) >= 0:
            n["drunk_until"] = n["drunk_until"] * k
    return world


def _v2_to_v3(d: dict) -> dict:
    """版本 2 的兩種形狀都換成版本 3（見檔頭說明）。"""
    if isinstance(d.get("world"), dict):            # 有包裝：時間還是一個時辰 2 格
        return {"version": 3, "meta": d.get("meta") or {}, "world": _scale_ticks(d["world"])}
    world = {k: v for k, v in d.items() if k != "version"}   # 沒包裝：時間已經是 6 格
    world.setdefault("things", {})
    world.setdefault("thing_seq", 0)
    return {"version": 3, "meta": {}, "world": world}


def _v3_to_v4(d: dict) -> dict:
    """版本 3 的措辭記性在 world.player 裡；版本 4 搬到最外層的 text。"""
    from .world import split_text_memory

    world = d["world"]
    text = split_text_memory(world.get("player") or {})
    return {"version": 4, "meta": d.get("meta") or {}, "world": world, "text": text}


def _v4_to_v5(d: dict) -> dict:
    """版本 5：玩家行囊多了藥草與藥鋤，雜貨攤多了藥鋤的存貨（開局那幾副）。其他一字不動。"""
    from .herbs import TOOL, TOOL_STOCK

    world = d["world"]
    inv = world["player"].setdefault("inventory", {})
    inv.setdefault("herbs", [])
    inv.setdefault(TOOL, 0)
    chen = world["npcs"].get("chenbo")
    if chen is not None:
        chen.setdefault("goods", {TOOL: TOOL_STOCK})
    return dict(d, version=5)


def _v5_to_v6(d: dict) -> dict:
    """版本 6：一批藥草多記「採錯的幾把」。版本 5 只有會草藥的人能採，不會採錯，補 0。其他一字不動。"""
    world = d["world"]
    inv = world["player"].setdefault("inventory", {})
    inv["herbs"] = [list(b[:2]) + [0] for b in inv.get("herbs", [])]
    return dict(d, version=6)


def _v6_to_v7(d: dict) -> dict:
    """版本 7：世界多一張鎮的地圖（world.map）。舊存檔沒有地圖，讀進來是「地圖版本 0」——
    照舊是長街掛全部的那個鎮、一步照舊花那麼久（rpg/townmap.py）。不補欄位，其他一字不動。"""
    return dict(d, version=7)


def _v7_to_v8(d: dict) -> dict:
    """版本 8：地主的田產登記成名下產業（world.properties 多一筆 ESTATE，業主是地主）。
    舊存檔沒有這一筆就補上；地主不在名單裡（不該發生）就不補。其他一字不動。"""
    from .world import ESTATE

    world = d["world"]
    props = world.setdefault("properties", {})
    if ESTATE not in props and "feng" in world.get("npcs", {}):
        props[ESTATE] = {"name": "馮家田產", "owner": "feng", "place": "mansion"}
    return dict(d, version=8)


MIGRATIONS = {1: _v1_to_v2, 2: _v2_to_v3, 3: _v3_to_v4, 4: _v4_to_v5, 5: _v5_to_v6, 6: _v6_to_v7, 7: _v7_to_v8}


def migrate(d: dict) -> tuple[dict, int]:
    """把任何已知版本的存檔 dict 升到 SAVE_VERSION。回傳 (新 dict, 原本的版本)。不修改傳進來的 dict。"""
    if not isinstance(d, dict):
        raise SaveError("存檔格式不對")
    v = d.get("version")
    if not isinstance(v, int) or isinstance(v, bool):
        raise SaveError("存檔沒有版本號")
    if v > SAVE_VERSION:
        raise SaveError("這個存檔來自較新版的遊戲")
    original = v
    d = copy.deepcopy(d)
    while v < SAVE_VERSION:
        step = MIGRATIONS.get(v)
        if step is None:
            raise SaveError(f"不認得第 {v} 版的存檔")
        d = step(d)
        if d.get("version") != v + 1:
            raise SaveError("存檔遷移出錯")
        v += 1
    if not isinstance(d.get("world"), dict) or "rng_state" not in d["world"]:
        raise SaveError("存檔內容不完整")
    return d, original


# ---------------- 摘要 ----------------
def summarize(world) -> dict:
    """選存檔槽時看的摘要：只放玩家自己知道的東西。"""
    from .content.locations import LOCATIONS, PERIODS

    p = world.player
    loc = p.get("location")
    return {
        "background": p.get("bg_name", ""),
        "day": world.display_day(world.day),
        "period": PERIODS[world.period],
        "place": LOCATIONS[loc]["name"] if loc in LOCATIONS else "",
        "seed": world.seed,
    }


# ---------------- 檔案 ----------------
class SaveStore:
    """存檔資料夾：slot1.json～slot3.json，覆蓋前把舊檔複製到 backups/。"""

    def __init__(self, root: str):
        self.root = root

    def path(self, slot: int) -> str:
        return os.path.join(self.root, f"slot{slot}.json")

    @property
    def backup_dir(self) -> str:
        return os.path.join(self.root, BACKUP_DIR)

    @staticmethod
    def valid_slot(slot) -> bool:
        return isinstance(slot, int) and not isinstance(slot, bool) and slot in SLOTS

    def adopt_legacy(self):
        """存檔槽之前的 autosave.json（版本 1 或沒包裝的版本 2）→ 第一個空的槽位（原檔先備份一份，不就地改寫）。"""
        legacy = os.path.join(self.root, LEGACY_NAME)
        if not os.path.exists(legacy):
            return
        free = next((s for s in SLOTS if not os.path.exists(self.path(s))), None)
        if free is None:
            return
        self._backup_file(legacy, "autosave")
        os.replace(legacy, self.path(free))

    def exists(self, slot: int) -> bool:
        return os.path.exists(self.path(slot))

    def read_raw(self, slot: int) -> dict:
        try:
            with open(self.path(slot), encoding="utf-8") as f:
                return json.load(f)
        except OSError:
            raise SaveError("讀不到存檔")
        except ValueError:
            raise SaveError("存檔壞掉了")

    def read(self, slot: int) -> tuple[dict, int]:
        """讀出並遷移到目前版本。若是舊版，原檔先備份，再用新版格式寫回（之後就不用再遷移）。"""
        d, original = migrate(self.read_raw(slot))
        if original != SAVE_VERSION:
            self.backup(slot, reason=f"v{original}")
            self._write(self.path(slot), d)
        return d, original

    def write(self, slot: int, world, meta_extra: dict | None = None):
        meta = {**summarize(world), "saved_at": int(time.time()), **(meta_extra or {})}
        self._write(self.path(slot), {"version": SAVE_VERSION, "meta": meta, "world": world.to_dict(),
                                         "text": world.text_to_dict()})

    def _write(self, path: str, d: dict):
        os.makedirs(self.root, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(d, f, ensure_ascii=False, indent=2)   # 存檔本身就是人看得懂的格式
        os.replace(tmp, path)

    # ---------- 備份 ----------
    def backup(self, slot: int, reason: str = "overwrite") -> str | None:
        if not self.exists(slot):
            return None
        return self._backup_file(self.path(slot), f"slot{slot}", reason)

    def _backup_file(self, src: str, prefix: str, reason: str = "") -> str:
        os.makedirs(self.backup_dir, exist_ok=True)
        stamp = time.strftime("%Y%m%d-%H%M%S")
        base = f"{prefix}-{stamp}" + (f"-{reason}" if reason else "")
        dst = os.path.join(self.backup_dir, base + ".json")
        n = 1
        while os.path.exists(dst):   # 同一秒內備份兩次也不互相蓋掉
            n += 1
            dst = os.path.join(self.backup_dir, f"{base}-{n}.json")
        shutil.copy2(src, dst)
        self._prune(prefix)
        return dst

    def backups(self, prefix: str) -> list[str]:
        if not os.path.isdir(self.backup_dir):
            return []
        pat = re.compile(rf"^{re.escape(prefix)}-\d{{8}}-\d{{6}}.*\.json$")
        files = [os.path.join(self.backup_dir, f) for f in os.listdir(self.backup_dir) if pat.match(f)]
        return sorted(files, key=lambda p: (os.path.getmtime(p), p))

    def _prune(self, prefix: str):
        files = self.backups(prefix)
        for old in files[:-BACKUPS_PER_SLOT]:
            try:
                os.remove(old)
            except OSError:
                pass

    # ---------- 槽位清單 ----------
    def listing(self) -> list[dict]:
        """每個槽位的摘要。只讀 meta，不建立世界；壞掉或太新的檔案標記出來，不崩。"""
        out = []
        for s in SLOTS:
            item = {"slot": s, "empty": not self.exists(s)}
            if not item["empty"]:
                try:
                    raw = self.read_raw(s)
                    if not isinstance(raw, dict):
                        raise SaveError("存檔格式不對")
                    v = raw.get("version")
                    if isinstance(v, int) and v > SAVE_VERSION:
                        raise SaveError("這個存檔來自較新版的遊戲")
                    if "world" not in raw:          # 沒有包裝的舊檔（版本 1、試玩回饋一的版本 2）沒有 meta
                        from .world import World

                        d, _ = migrate(raw)
                        meta = {**summarize(World.from_dict(d["world"])), "saved_at": int(os.path.getmtime(self.path(s)))}
                    else:
                        meta = dict(raw.get("meta") or {})
                    item.update({k: meta.get(k) for k in ("background", "day", "period", "place", "seed", "saved_at")})
                except (SaveError, KeyError, TypeError, ValueError) as e:
                    item["broken"] = str(e) if isinstance(e, SaveError) else "存檔壞掉了"
            out.append(item)
        return out
