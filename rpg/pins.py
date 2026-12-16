"""地圖上「可以往那去」的點（地圖第 8 支）：傳聞圖釘、自己的處境、見聞錄連到地點。

全部從角色已經知道的事推出來（見聞錄裡的事、自己的債、自己的身子），不另存一份，也不碰 world.rng，
所以世界狀態與標準碼都不變。這一層只給畫面用。

- 傳聞圖釘：見聞錄裡一件事（以故事為單位，跟見聞錄同一個 key）有地點，就在那裡插一根釘。
  釘是一團模糊的墨點：角色去過、認得的地方墨點小；只聽人說過、沒去過的地方墨點大，
  而且畫在大概的方位（偏開一點，偏多少由這件事的代號決定，每次打開都一樣）。越舊越淡，太舊的不插。
  已經有下文（證實或推翻）的事不插：那已經不是「沒解開的問題」。玩家自己是當事人的事不插（欠債另外列在處境裡）。
  只插「新鮮事」：照世界給這件事的份量與它是不是私事判斷（newsworthy），不列事情的種類；玩家在見聞錄釘選過的一定插。
  同一件事（幾種說法、隔幾天又傳回來）只插一根：「同一件事怎麼認」跟見聞錄的分組是同一條規則（view.event_groups）。
  傳聞本來就可能說錯地方：釘照角色最後聽到的那個說法插，不照真相。
- 警戒：最近出過事（打架、抓到賊、罰夜禁……）的釘另外標成警戒。
- 自己的處境：欠誰的錢（在哪借的）、誰欠自己的錢、身子不好手上又沒藥時藥鋪在哪（要認得藥鋪）。
- 見聞錄連到地點：見聞錄每一條附上它提到的地方（places），前端可以從那一條跳到地圖上的釘。
- 人多人少：角色每到一個地方，記下那個時辰眼前有幾個人（player["crowd"]，Cody 2026-12-16 定：存在角色身上，
  算角色的認知、在世界雜湊裡，之後推薦路線可以用到）。地圖上只說角色自己看到的，例如「午後來過兩次，人很多」。
  記這筆不擲骰、不碰 world.rng；圖釘、處境、見聞錄連結仍然只是推出來的顯示。
"""

from __future__ import annotations

import hashlib

from . import routes, speech, verdicts, view
from .content import text as T
from .content.locations import LOCATIONS, PERIODS

PIN_DAYS = 20          # 幾天以前的事就不插釘了
FRESH_DAYS = 3         # 這幾天內的事墨最濃
MAX_PINS = 30          # 最多插幾根（新的優先，玩家自己釘選的一定插）
KNOWN_BLUR = 0.8       # 認得的地方：墨點半徑（格）
HEARD_BLUR = 2.6       # 只聽說過的地方：墨點半徑（格）
HEARD_DRIFT = 2.0      # 只聽說過的地方：最多偏開幾格
ALARM_DAYS = 5         # 幾天內出的事算警戒
ALARM_TYPES = set(routes.TROUBLE_TYPES) | {"theft"}   # 出事的：偷、打、吵、罰
NEWS_IMPORTANCE = 3    # 世界給的份量到這裡才算新鮮事（1 瑣碎、2 個人日常、3 起有人出了事；見 newsworthy）
SICK_HEALTH = 60       # 身子低於這個、手上又沒藥，就把藥鋪標出來


def _fade(age: int) -> float:
    """越舊越淡：3 天內 1，之後一天一天淡下去，最淡 0.25。"""
    if age <= FRESH_DAYS:
        return 1.0
    return round(max(0.25, 1.0 - (age - FRESH_DAYS) * 0.045), 2)


def _drift(seed: int, key: str) -> tuple[float, float]:
    """只聽說過的地方偏開多少：由種子與這件事的代號決定（hashlib，不受 PYTHONHASHSEED 影響，也不碰世界亂數）。"""
    h = hashlib.sha256(f"pin:{seed}:{key}".encode()).digest()
    dx = (h[0] / 255 * 2 - 1) * HEARD_DRIFT
    dy = (h[1] / 255 * 2 - 1) * HEARD_DRIFT
    return round(dx, 2), round(dy, 2)


def _short(text: str, n: int = 40) -> str:
    text = text.rstrip("。")
    return text if len(text) <= n else text[: n - 1] + "…"


def _story_places(w, facts: list[dict]) -> list[str]:
    places = w.map.get("places", {})
    out = []
    for f in reversed(facts):          # 最新的說法在前
        pl = f.get("place")
        if pl and pl in places and pl not in out:
            out.append(pl)
    return out


def entry_places(w, facts: list[dict]) -> list[dict]:
    """見聞錄一條提到的地方（新的說法在前）。只給名字與代號，前端拿來跳到地圖。"""
    if not routes.active(w):
        return []
    return [{"id": pl, "name": LOCATIONS.get(pl, {}).get("name", pl)} for pl in _story_places(w, facts)]


def newsworthy(f: dict) -> bool:
    """這件事算不算鎮上的「新鮮事」：照世界自己給這件事的份量（importance，鎮民挑什麼話題來講也看它）
    與它是不是兩三個人之間的私事（secrecy private：借錢、難處、承諾、看病、自家小買賣……）。
    不列事情的種類：行商照常進鎮、某人賭輸幾文、被請吃飯，份量本來就輕，自然不插。"""
    return f["importance"] >= NEWS_IMPORTANCE and f["secrecy"] != "private"


def _own(w, facts: list[dict]) -> bool:
    """玩家自己是這件事的當事人：照玩家自己的版本（view.story_people），或事實裡本來就有玩家。"""
    return any("player" in f["roles"].values() or "player" in view.story_people(w, f) for f in facts)


def rumor_pins(w) -> list[dict]:
    """傳聞圖釘：一件事（玩家認為是同一件事的幾種說法、隔幾天又傳回來的同一件事）只插一根，插在最新那個說法的地方。
    「同一件事怎麼認」跟見聞錄的 group 是同一條規則（view.event_groups，只看玩家聽得到的特徵，不讀傳聞指回哪一條）。"""
    if not routes.active(w):
        return []
    places = w.map["places"]
    known = set(routes.known_places(w))
    marks = view.journal_marks(w)
    pos = view.learned_order(w)
    out = []
    with T.player_view(w):
        for group in view.event_groups(w, list(speech.stories_of(w, "player").values()), pos):
            facts_all = [f for fs in group for f in fs]
            pinned = any(marks.get(f["id"], {}).get("pin") for f in facts_all)
            # 玩家自己的事（自己出手、自己吃虧、自己借還，連同別人傳走了樣的版本）不插：處境那一塊另外列
            if not pinned and (_own(w, facts_all) or not any(newsworthy(f) for f in facts_all)):
                continue
            # 有下文（證實或推翻）的事，已經不是沒解開的問題
            if not pinned and any(verdicts.entry_verdict(w, fs) for fs in group):
                continue
            facts = next((fs for fs in group if _story_places(w, fs)), None)    # 最新的、有地點的那個說法
            if facts is None:
                continue
            latest = facts[-1]
            pl = _story_places(w, facts)[0]
            key = view.entry_key(w, group[0], pos)          # 跟見聞錄這一組的 group 同名，前端拿來跳過去
            age = w.day - max(fs[-1]["day"] for fs in group)
            if not pinned and age > PIN_DAYS:
                continue
            x, y = places[pl]["xy"]
            if pl in known:
                blur, xy = KNOWN_BLUR, [x, y]
            else:
                dx, dy = _drift(w.seed, key)
                blur, xy = HEARD_BLUR, [round(x + dx, 2), round(y + dy, 2)]
            alarm = latest["type"] in ALARM_TYPES and age <= ALARM_DAYS
            out.append({
                "key": key,
                "place": pl,
                "name": LOCATIONS.get(pl, {}).get("name", pl),
                "known": pl in known,
                "xy": xy,
                "blur": blur,
                "ink": _fade(age),
                "day": w.display_day(latest["day"]),
                "text": _short(T.fact_text(w, latest)),
                **({"versions": len(group)} if len(group) > 1 else {}),
                **({"alarm": True} if alarm else {}),
                **({"pin": True} if pinned else {}),
                "_age": age,
            })
    out.sort(key=lambda p: (not p.get("pin"), p["_age"], p["key"]))
    out = out[:MAX_PINS]
    for p in out:
        p.pop("_age")
    return out


def needs(w) -> list[dict]:
    """自己的處境：欠債、債主、藥。只指向角色認得的地方。"""
    if not routes.active(w):
        return []
    places = w.map["places"]
    known = set(routes.known_places(w))
    p = w.player
    out = []

    def add(kind, pl, text):
        if pl in places and pl in known:
            out.append({"kind": kind, "place": pl, "name": LOCATIONS.get(pl, {}).get("name", pl),
                        "xy": list(places[pl]["xy"]), "text": text})

    with T.player_view(w):
        for ln in w.open_loans(borrower="player"):
            f = w.facts.get(ln.get("fact"))
            if f:
                add("debt", f.get("place"),
                    f"欠{T.ref_name(w, ln['lender'])}{ln['due_amount']}文，第{w.display_day(ln['due_day'])}日到期（在這裡借的）")
        for ln in w.open_loans(lender="player"):
            f = w.facts.get(ln.get("fact"))
            if f:
                add("owed", f.get("place"),
                    f"{T.ref_name(w, ln['borrower'])}欠你{ln['due_amount']}文（在這裡借出去的）")
    if p["health"] < SICK_HEALTH and p["inventory"].get("medicine", 0) <= 0:
        add("medicine", "pharmacy", "身子不好，手上沒藥")
    return out


# ---------------------------------------------------------------- 人多人少（角色的認知）
CROWD_WORDS = ((0, "沒什麼人"), (2, "有幾個人"), (5, "人很多"))   # 平均看到幾個人以上 → 說法
TIMES = {1: "一次", 2: "兩次", 3: "三次"}


def note_crowd(w, loc: str) -> None:
    """角色到了 loc：記下這個時辰眼前有幾個人（角色自己看到的）。寫在 player["crowd"]，不擲骰。"""
    if not routes.active(w) or loc not in w.map.get("places", {}):
        return
    seen = len(w.present_npcs(loc))
    rec = w.player.setdefault("crowd", {}).setdefault(loc, {}).setdefault(str(w.period), [0, 0, 0])
    rec[0] += 1            # 來過幾次
    rec[1] += seen         # 一共看到幾個人
    rec[2] = w.day         # 最近一次


def _crowd_word(avg: float) -> str:
    word = CROWD_WORDS[0][1]
    for lo, wd in CROWD_WORDS:
        if avg >= lo:
            word = wd
    return word


def crowd(w) -> dict:
    """{地點: ["午後來過兩次，人很多", ...]}，照時辰排。只有角色自己去過、看過的。"""
    out = {}
    for loc, per in sorted(w.player.get("crowd", {}).items()):
        lines = []
        for k in sorted(per, key=int):
            n, total, _ = per[k]
            lines.append(f"{PERIODS[int(k)]}來過{TIMES.get(n, f'{n}次')}，{_crowd_word(total / n)}")
        if lines:
            out[loc] = lines
    return out
