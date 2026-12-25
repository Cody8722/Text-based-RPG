"""遊戲 session：開局、繼續、執行動作、自動存檔、交辦說書工作。伺服器與 CLI 共用。"""

from __future__ import annotations

import random
import threading

from . import config
from . import player as player_mod
from . import sim, view
from .content.locations import NIGHT_PERIODS
from .narrator import REWRITE_KINDS, Narrator
from .savefile import SLOTS, SaveError, SaveStore
from .world import World, new_world

SEED_MAX = 2**31 - 1


class SlotOccupied(player_mod.ActionError):
    """要開新局的槽位已經有旅程：要玩家明確確認才覆蓋。"""


def parse_seed(v) -> int | None:
    """玩家輸入的世界種子：空白＝隨機；否則必須是 1～2147483647 的整數（可以是數字字串）。"""
    if v is None or v == "":
        return None
    if isinstance(v, str):
        v = v.strip()
        if not v:
            return None
        if not v.isdigit() or len(v) > 10:
            raise player_mod.ActionError("世界種子要是一個正整數")
        v = int(v)
    if not isinstance(v, int) or isinstance(v, bool) or not 1 <= v <= SEED_MAX:
        raise player_mod.ActionError(f"世界種子要是 1 到 {SEED_MAX} 之間的整數")
    return v



def intro_beats(w: World) -> list[dict]:
    bg = player_mod.BACKGROUNDS[w.player["background"]]
    # 開場就是第一次抵達鎮口：記下來，之後短時間內回到這裡不再整段描寫（跟 do_move 同一套規則）
    w.player.setdefault("visits", {})["gate"] = [w.clock, w.period in NIGHT_PERIODS]
    return [
        {"kind": "intro", "text": "青石鎮"},
        {"kind": "intro", "text": f"你是一個{bg['name']}。{bg['desc']}"},
        *self_intro(w),
        {"kind": "intro", "text": f"官道走到盡頭，斑駁的城門出現在眼前。你摸了摸錢袋，裡頭只剩{w.player['money']}文——光是吃飯，一天就得花掉{player_mod.DAILY_COST}文。"
                                  "沒有人在等你，也沒有人知道你為什麼來——這個鎮子有它自己的日子要過。"},
        # 上一句已經寫了城門，這裡只補還沒說過的東西（不把同一個景再介紹一次）
        {"kind": "arrive", "text": "你來到鎮口。門邊的木牌上貼著幾張告示，有新有舊。", "scene": "establish"},
    ] + gate_hook(w)


def self_intro(w: World) -> list[dict]:
    from .content.nature import SKILLS

    p = w.player
    out = []
    if p.get("skills"):
        out.append({"kind": "intro", "text": "你會的本事：" + "、".join(SKILLS[s]["name"] for s in p["skills"]) + "。"})
    if p.get("talent_text"):
        # 玩家多半用第一人稱寫（「我睡在哪裡都不會被偷」）；旁白是對「你」說話，照念會變成旁白自稱「我」
        told = p["talent_text"].replace("我", "你").rstrip("。.！!")
        out.append({"kind": "intro", "text": f"你心裡清楚自己的來歷：{told}。"})
        from .talents import unrecognized_claims

        loose = unrecognized_claims(p)
        if loose:
            out.append({"kind": "intro", "text": "「" + "」「".join(loose) + "」——這只是你的來歷，"
                        "在這個鎮上不會帶來什麼特別的本事。"})
    return out


def gate_hook(w: World) -> list[dict]:
    """守門的老兵打量新來的人，順口提一件鎮上最近的大事——從世界自己發生過的事裡挑，不是寫死的劇情。"""
    from . import speech

    if not w.free("wu") or w.npcs["wu"]["location"] != "gate":
        return []
    best = None
    for fid in reversed(w.event_log):
        f = w.facts[fid]
        if f["secrecy"] != "public" or f["importance"] < 3 or "wu" in f["roles"].values():
            continue
        if best is None or f["importance"] > best["importance"]:
            best = f
    if not best:
        return []
    w.learn("wu", best["id"], "town")
    w.learn("player", best["id"], "wu")
    return [{"kind": "speech", "text": f"城門洞裡，一個瘸腿的老兵從竹椅上抬起眼皮打量你：「外地來的？最近鎮上不太平——"
                                         f"{speech.story_text(w, speech.story_facts(w, 'wu', speech.story_key(best)), speaker='wu', owner='wu')}。"
                                         f"你自己當心點。」"}]


class Game:
    def __init__(self, save_dir: str | None = None, narrator: Narrator | None = None, autosave: bool = True,
                 offer_rng: random.Random | None = None):
        self.save_dir = save_dir or config.save_dir()
        self.store = SaveStore(self.save_dir)
        self.narrator = narrator if narrator is not None else Narrator()
        self.autosave = autosave
        self.lock = threading.RLock()
        self.world: World | None = None
        self.slot: int | None = None        # 目前這局寫在哪個槽位
        self.offered: list[str] = []
        # 開局給哪三種出身：平常每次都不一樣；測試可以傳固定的亂數，讓瀏覽器測試每次玩到同一局
        self.offer_rng = offer_rng
        self.told_env: tuple | None = None   # 上一段說書時的環境（只影響說書人措辭，不存檔）
        if autosave:
            try:
                self.store.adopt_legacy()    # 舊版唯一的 autosave.json → 第一個空槽位
            except OSError:
                pass

    @property
    def save_path(self) -> str:
        return self.store.path(self.slot or SLOTS[0])

    def has_save(self) -> bool:
        return any(self.store.exists(s) for s in SLOTS)

    def slots(self) -> list[dict]:
        with self.lock:
            out = self.store.listing()
            for item in out:
                item["current"] = item["slot"] == self.slot and self.world is not None
            return out

    def latest_slot(self) -> int | None:
        usable = [s for s in self.store.listing() if not s["empty"] and "broken" not in s]
        if not usable:
            return None
        return max(usable, key=lambda s: (s.get("saved_at") or 0, -s["slot"]))["slot"]

    def offer(self) -> list[dict]:
        with self.lock:
            self.offered = player_mod.offer_backgrounds(self.offer_rng or random.SystemRandom())
            return [{"key": k, "name": player_mod.BACKGROUNDS[k]["name"], "desc": player_mod.BACKGROUNDS[k]["desc"]}
                    for k in self.offered]

    @staticmethod
    def skill_pool() -> list[dict]:
        from .content.nature import MAX_SKILLS, SKILLS

        return [{"key": k, "name": s["name"], "desc": s["desc"], "max": MAX_SKILLS} for k, s in SKILLS.items()]

    def new(self, background: str, seed=None, skills=(), talent: str = "", slot: int | None = None,
            overwrite: bool = False) -> dict:
        """開新局。槽位已有旅程時要 overwrite=True 才會覆蓋，而且覆蓋前一定先備份舊檔。"""
        with self.lock:
            if background not in player_mod.BACKGROUNDS:
                raise player_mod.ActionError("沒有這種出身")
            seed = parse_seed(seed)
            if slot is None:
                slot = next((s for s in SLOTS if not self.store.exists(s)), None)
                if slot is None:
                    raise SlotOccupied("三個存檔槽都有旅程了，請選一個要覆蓋的槽位")
            if not SaveStore.valid_slot(slot):
                raise player_mod.ActionError("沒有這個存檔槽")
            if self.autosave and self.store.exists(slot) and not overwrite:
                raise SlotOccupied(f"第{slot}個存檔槽已經有一段旅程")
            world = new_world(seed, background, skills, talent, talent_llm=self.narrator.talent_llm())
            if self.autosave:
                self.store.backup(slot)
            self.world, self.slot = world, slot
            self.told_env = None
            beats = intro_beats(self.world)
            from . import tags

            tags.tag_plain(self.world, beats)     # 開場的片段不是 sim.beat 產生的：照樣收標籤
            self.last_beats = beats
            self.save()
            return self.response(beats)

    def resume(self, slot: int | None = None) -> dict:
        with self.lock:
            if slot is not None and not SaveStore.valid_slot(slot):
                raise player_mod.ActionError("沒有這個存檔槽")
            if slot is None and self.world is None:
                slot = self.latest_slot()
            if slot is not None and (self.world is None or slot != self.slot):
                if not self.store.exists(slot):
                    raise player_mod.ActionError("這個存檔槽是空的")
                try:
                    world = self.read(slot)
                except SaveError as e:
                    raise player_mod.ActionError(str(e))
                self.world, self.slot = world, slot
            if self.world is None:
                raise player_mod.ActionError("沒有可以繼續的存檔")
            self.told_env = None   # 隔了一陣子才回來：下一段可以重新交代環境
            beats = [{"kind": "intro", "text": "你回到了青石鎮。"}]
            return self.response(beats)

    def act(self, action_id: str, text: str | None = None) -> dict:
        with self.lock:
            if self.world is None:
                raise player_mod.ActionError("還沒開始遊戲")
            beats = player_mod.perform(self.world, action_id, text, llm=self.narrator.intent_llm())
            self.last_beats = beats       # 原始片段（含當下在場的人）：只給 playcheck 比對描寫用，不進畫面
            self.save()
            return self.response(beats)

    def mark_journal(self, key, pin=None, mark=view.KEEP) -> dict:
        """見聞錄上的記號：只寫進玩家腦中，不花時間、不推進世界、不說書。"""
        with self.lock:
            if self.world is None:
                raise player_mod.ActionError("還沒開始遊戲")
            view.mark_journal(self.world, key, pin, mark)
            self.save()
            return {"journal": view.journal(self.world)}

    def my_map(self) -> dict:
        """角色自己的地圖：只讀，不花時間、不推進世界。沒有地圖的舊局回 {"map": None}。"""
        from . import mapview, routes

        with self.lock:
            if self.world is None:
                raise player_mod.ActionError("還沒開始遊戲")
            if not routes.active(self.world):
                return {"map": None}
            return {"map": mapview.player_map(self.world)}

    def current(self) -> dict:
        with self.lock:
            if self.world is None:
                raise player_mod.ActionError("還沒開始遊戲")
            return self.response([])

    def response(self, beats: list[dict]) -> dict:
        w = self.world
        job = self.narrator.submit(w, beats, self.told_env) if beats else None
        if job:   # 這一段有說書：之後的段落拿它來比「環境變了沒」（沒說書的回合，變化留給下一段說）
            self.told_env = Narrator.environment(w)
        return {"view": view.build(w, beats), "narration": job, "rewrite_kinds": sorted(REWRITE_KINDS),
                "game": {"slot": self.slot, "seed": w.seed}}

    # ---------- 存檔 ----------
    def set_tide(self, flavor: str) -> dict:
        """開發者指令（只有除錯模式與 CLI 的 --tide 叫得到）：這一局掛上潮汐的一種口味，off＝拿掉。進存檔。"""
        from . import tide

        with self.lock:
            if self.world is None:
                raise player_mod.ActionError("還沒開局")
            try:
                tide.attach_flavor(self.world, flavor)
            except ValueError as e:
                raise player_mod.ActionError(str(e))
            self.save()
            st = tide.state(self.world)
            return {"tide": st.get("flavor") if st else "off"}

    def save(self):
        if not self.autosave or self.world is None:
            return
        self.store.write(self.slot or SLOTS[0], self.world)

    def read(self, slot: int) -> World:
        """讀一個槽位並遷移到目前版本；讀不進來就丟 SaveError（訊息給玩家看）。"""
        d, _ = self.store.read(slot)
        try:
            return World.from_dict(d["world"], text=d.get("text"))
        except (KeyError, TypeError, ValueError):
            raise SaveError("存檔內容不完整")

    def load(self, slot: int | None = None) -> World | None:
        """讀檔；沒有、壞掉或版本不認得就回傳 None（不崩）。"""
        slot = slot or self.slot or SLOTS[0]
        if not self.store.exists(slot):
            return None
        try:
            return self.read(slot)
        except (SaveError, OSError):
            return None
