"""場面的樣子照當下的狀態寫（第六輪試玩第 6、13 項）。

描寫裡說到「人」和「開沒開」的那一截，不寫死在句子裡，而是由當下的狀態決定：

- 在場的人數：`street.crowd`（醒著、沒臥床的人，不算玩家）——跟吵架、扒手用的是同一個數，
  分成四階：冷清（沒人）、三三兩兩（1～2）、熱鬧（3～4）、人擠人（street.CROWD 以上）。
- 時辰、市開了沒（`night.market_open`）、地方本身的營業時辰（`LOCATIONS[...]["open"]`）、下雨。

內容表裡的句子可以帶條件（`when(...)`）：挑句子時只挑條件都成立的。
地點描寫＝不隨人變的那一截（day / night）＋照狀態挑的那一截（life，第一個成立的）。
這一層只決定怎麼寫，不擲骰、不碰 world.rng、不改世界狀態。
"""

from __future__ import annotations

EMPTY, FEW, BUSY, PACKED = 0, 1, 2, 3
LEVEL_WORDS = {EMPTY: "沒人", FEW: "三三兩兩", BUSY: "熱鬧", PACKED: "人擠人"}


def when(text: str, **cond) -> tuple[str, dict]:
    """帶條件的一句。條件：lo／hi（人數階的上下限，含）、open（開著／關著）、periods（哪幾個時辰）、
    rain（下雨／沒下雨）、night（夜裡／白天）、indoor（在屋裡／露天，content.locations.INDOOR）、at（看的是哪個地方；沒寫就是說話當下所在的地方）。"""
    return (text, cond)


def level(n: int) -> int:
    from .street import CROWD

    return EMPTY if n <= 0 else FEW if n <= 2 else BUSY if n < CROWD else PACKED


def state(w, loc: str | None) -> dict:
    """這個地方此刻的樣子（只拿描寫用得到的幾項）。"""
    from . import night, street
    from .content.locations import INDOOR, LOCATIONS, NIGHT_PERIODS

    n = street.crowd(w, loc) if loc else 0
    L = LOCATIONS.get(loc or "", {})
    opens = L.get("open")
    is_open = (w.period in opens) if opens else True
    if loc == "market":
        is_open = night.market_open(w, w.period)
    return {"people": n, "crowd": level(n), "period": w.period, "night": w.period in NIGHT_PERIODS,
            "open": is_open, "rain": w.weather == "雨", "indoor": loc in INDOOR, "_w": w, "_loc": loc}


def _claim(st: dict, entry, at: str | None = None) -> str:
    """挑中的那一句：帶條件的，記下它說了此刻什麼（人數階、開沒開、晝夜……、看的是哪個地方），
    playcheck 拿片段發生那一刻的樣子對照（S2）。只記不改：不擲骰、不碰世界。"""
    text = text_of(entry)
    if isinstance(entry, tuple) and st.get("_w") is not None:
        from . import tags

        cond = {k: v for k, v in entry[1].items() if k != "at"}
        tags.note(st["_w"], text, claims=[at or entry[1].get("at") or st.get("_loc"), cond, text])
    return text


def fits(cond: dict, st: dict) -> bool:
    if "lo" in cond and st["crowd"] < cond["lo"]:
        return False
    if "hi" in cond and st["crowd"] > cond["hi"]:
        return False
    for k in ("open", "rain", "night", "indoor"):
        if k in cond and bool(cond[k]) != st[k]:
            return False
    return not ("periods" in cond and st["period"] not in cond["periods"])


def text_of(entry) -> str:
    return entry[0] if isinstance(entry, tuple) else entry


def choose(entries, st: dict) -> list[str]:
    """條件成立的那幾句（沒帶條件的句子一律成立）。"""
    return [_claim(st, e) for e in entries if not isinstance(e, tuple) or fits(e[1], st)]


def choose_at(w, entries, loc: str | None) -> list[str]:
    """跟 choose 一樣，但句子帶 at 條件的，看的是那個地方此刻的樣子（「街上已經有人在走動」看的是長街）。"""
    cache: dict = {}

    def st_of(place):
        if place not in cache:
            cache[place] = state(w, place)
        return cache[place]

    return [_claim(st_of(e[1].get("at") or loc) if isinstance(e, tuple) else {}, e)
            for e in entries if not isinstance(e, tuple) or fits(e[1], st_of(e[1].get("at") or loc))]


def first(entries, st: dict) -> str:
    got = choose(entries, st)
    return got[0] if got else ""


def describe(w, loc: str) -> str:
    """抵達時的地點描寫：不隨人變的那一截＋照此刻的人數、開沒開挑的那一截。"""
    from .content.locations import LOCATIONS

    L = LOCATIONS[loc]
    st = state(w, loc)
    base = L["night" if st["night"] else "day"]
    return base + first(L.get("life", ()), st)


def all_texts(loc: str) -> list[str]:
    """這個地方所有可能的描寫（說書人比對有沒有重畫場景用）。"""
    from .content.locations import LOCATIONS

    L = LOCATIONS.get(loc, {})
    return [L.get("day", ""), L.get("night", "")] + [text_of(e) for e in L.get("life", ())]


def crowd_phrase(w, loc: str) -> str:
    """開場交代現場人多不多的那半句（吵架、扒手的開頭）：照人數階和地方的樣子，不是寫死「人擠人」。"""
    from .content.locations import CROWD_PHRASE

    st = state(w, loc)
    return first(list(CROWD_PHRASE.get(loc, [])) + CROWD_PHRASE["_"], st)
