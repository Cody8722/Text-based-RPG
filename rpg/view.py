"""玩家視角投影：前端唯一能拿到的資料。

這是「不讓 UI 破壞世界未知性」的防線：
- 只放玩家角色能知道的東西：他看得到的人、外表看得出的狀態、他聽過的事、他自己的處境。
- 絕不放：NPC 的性格數值、金錢、好感度數字、別人知道什麼、事實的真假、基因、案件、未來排程。
- 事實只以「一句話」呈現，不帶 truth / data / roles 原始欄位。
tests/test_view_hiding.py 會掃整包輸出，確認沒有內部欄位外洩。
"""

from __future__ import annotations

from . import bonds, player as player_mod
from . import herbs, mind, promises, rapport, speech, routes, talents, townmap, troubles, verdicts
from .content import text as T
from .content.locations import LOCATIONS, NIGHT_PERIODS, PERIODS


def src_label(w, src: str) -> str:
    if src in ("witness",):
        return "親眼所見"
    if src == "self":
        return "親身經歷"
    if src == "town":
        return "街坊傳聞"
    if src == "notice":
        return "告示"
    if src in w.npcs:
        return f"聽{T.ref_name(w, src)}說"
    return "聽說"


# 同一件事的不同說法：只看玩家聽得到的部分（哪一類事、在哪裡、對誰、多少錢），不看「誰做的」——
# 走樣的傳聞換掉的正是做的人。這裡刻意不讀事實之間的隱藏關聯（傳聞指回哪一條原始事實），
# 所以歸在一起的只是「聽起來是同一件事」，不代表哪一個版本是真的，也不保證一定是同一件
# （同一個人在同一個地方被偷了一樣多的錢兩次，玩家本來就分不出來）。
VERSIONED = ("fight", "debt_beating")
DOER_ROLES = ("thief", "attacker", "culprit", "accused")


# 跟「誰丟了錢」有關的事：被偷、報失、當場逮到、有人指認、結案、否認……聽的人都知道說的是「某某丟錢那件事」，
# 地點卻不一定一樣（指認常常是在別處說的），所以這幾類只看被偷的是誰。同一個人前後丟過兩回錢，
# 玩家也會並排看到——只是並排，不代表是同一樁，更不代表哪一個說法是真的。
LOSS_MATTERS = ("theft", "caught_stealing", "theft_report", "accusation", "case_solved",
                "accusation_upheld", "false_accusation", "wild_accusations", "denial", "case_cold")


def event_signature(f: dict) -> tuple | None:
    if f["type"] in LOSS_MATTERS:
        victim = f["roles"].get("victim") or f["data"].get("victim")
        return ("loss", victim) if victim else None
    if f["type"] not in VERSIONED:
        return None
    others = tuple(sorted((k, v) for k, v in f["roles"].items() if k not in DOER_ROLES))
    # 說出口聽得到的細節：為了什麼（「報仇」之類）；誰贏誰輸、誰做的不算。
    # 錢數也不算：傳話的人會把數目說大說小（stance.py），同一件事的幾個版本錢數常常對不上
    return (f["type"], f["place"], others, f["data"].get("reason"))


def journal_marks(w, create: bool = False) -> dict:
    """玩家自己在見聞錄上做的記號（釘選、信或不信）：只存在玩家腦中，世界裡沒有任何人讀它。
    只有真的做記號時才建立（看一眼畫面不能改變存檔）。"""
    if create:
        return mind.mind(w.player).setdefault("journal", {})
    return w.player.get("mind", {}).get("journal", {})


def story_people(w, f: dict) -> list:
    """這條事實裡，玩家的版本提到的人（玩家不知道是誰做的，就不算那個人）。"""
    v = (w.player["knows"].get(f["id"]) or {}).get("view")
    return [v.get("actor"), v.get("host")] if v is not None else list(f["roles"].values())


def journal(w, limit: int = 400) -> list[dict]:
    """見聞錄：以「一件事」為單位。同一個人接連出的事合成一條，顯示最新的日子與消息來源。
    聽起來是同一件事、說法卻不同的幾條，帶同一個 group（只是並排，不標真假）；每一條都有 group，
    只有一條的自成一組，versions 是這一組有幾種說法。
    pin／mark 是玩家自己的記號（mark：believe 我信、doubt 我不信），只反映玩家的看法。"""
    with T.player_view(w):     # 人名照玩家知道的叫：聽過名字才叫名字（content/text.py）
        return _journal(w, limit)


def _journal(w, limit: int) -> list[dict]:
    from . import pins
    marks = journal_marks(w)
    pos = learned_order(w)
    heard = T.heard_names(w)
    # 玩家眼中的「哪一件麻煩」（troubles.py，只看玩家聽到的）：一條見聞可能講到不只一件（同一個人做的幾件事合成一條）
    tgroups = troubles.collect(w)
    tid = troubles.ids(w, tgroups, pos)
    of_fact = {f["id"]: tid[k] for k, g in tgroups.items() for f in g["facts"]}
    out = []
    for facts in speech.stories_of(w, "player").values():
        latest = facts[-1]
        key = entry_key(w, facts, pos)
        info = w.player["knows"][latest["id"]]
        refs = sorted({r for f in facts for r in story_people(w, f) if r in w.npcs})
        people = sorted({T.known_name(w, r, heard) for r in refs})
        unclear = T.unclear_note(w, refs, heard)
        # 記號跟著這件事走：故事後來多了新的消息、換了代表的那一條，記號也不會掉
        own = [marks[f["id"]] for f in facts if f["id"] in marks]
        own.sort(key=lambda m: m.get("seq", 0))
        mk = own[-1] if own else {}
        out.append({
            "key": key,
            "day": w.display_day(latest["day"]),
            "text": (speech.story_text(w, facts, timed=False, owner="_journal") + "。") if len(facts) > 1
            else T.fact_text(w, latest),
            "source": src_label(w, info["src"]),
            **({"doubt": True} if any(w.player["knows"].get(f["id"], {}).get("doubt") for f in facts) else {}),
            # 已證實／已推翻：只來自玩家自己得知真相的途徑（verdicts.py），不讀事實的真假
            **verdicts.entry_verdict(w, facts),
            **({"source_record": rec} if (rec := verdicts.source_record(w, info["src"])) else {}),
            "people": people,
            **({"unclear": unclear} if unclear else {}),
            **({"places": pl} if (pl := pins.entry_places(w, facts)) else {}),   # 這件事提到的地方（第 8 支）
            "pin": bool(mk.get("pin")),
            "mark": mk.get("mark"),
            "group": None,
            "troubles": list(dict.fromkeys(of_fact[f["id"]] for f in reversed(facts) if f["id"] in of_fact)),
            "_order": latest["id"],
            "_sig": event_signature(latest),
        })
    out.sort(key=lambda e: (e["day"], int(e["_order"][1:]) if e["_order"][1:].isdigit() else 0), reverse=True)
    groups = _assign_groups([(e["key"], e.pop("_sig")) for e in out])
    members: dict[str, int] = {}
    for e in out:
        e.pop("_order")
        e["group"] = groups[e["key"]]
        members[e["group"]] = members.get(e["group"], 0) + 1
    for e in out:
        e["versions"] = members[e["group"]]     # 這一組有幾種說法；1＝只有這一條
    if len(out) > limit:   # 太舊的放掉，但玩家自己釘選或標記過的一定留著
        out = out[:limit] + [e for e in out[limit:] if e["pin"] or e["mark"]]
    return out


def situation(w, entries: list[dict] | None = None) -> dict:
    """處境頁：玩家手上的麻煩（troubles.py）。只列玩家聽過「起頭」的事（丟了錢、欠了債、有難處、結了梁子、
    走散、被抓）；有沒有下文只照玩家聽到的。open：還沒聽說下文的（還能追的）；settled：聽說有了下文的，最近幾件。
    不帶任何人的 id、數值或真假。"""
    entries = entries if entries is not None else journal(w)
    by_tid: dict[str, list[dict]] = {}
    for e in entries:
        for t in e.get("troubles", ()):
            by_tid.setdefault(t, []).append(e)
    pos = learned_order(w)
    knows = w.player["knows"]
    out_open, out_done = [], []
    with T.player_view(w):
        groups = troubles.collect(w)
        tid = troubles.ids(w, groups, pos)
        labels = {}
        for key, g in groups.items():
            st = troubles.status(g)
            t = tid[key]
            labels[t] = troubles.label(w, key, st is not None)
            if st is None:
                continue
            heard_day = max(knows[f["id"]].get("day", 0) for f in g["facts"])
            latest = max(g["facts"], key=troubles._order)
            ents = by_tid.get(t, [])
            item = {
                "id": t,
                "label": labels[t],
                "state": st or "還沒聽說下文",
                "own": "player" in key[1:],
                "day": w.display_day(latest["day"]),          # 聽到的事裡最近的一件是哪天的事
                "heard": w.display_day(heard_day),            # 最近一次聽到這件事的消息是哪天
                "count": len(ents),
                "latest": T.fact_text(w, latest),               # 這件事最近的一條（照玩家的版本說）
            }
            (out_open if troubles.is_open(g) else out_done).append(item)
    out_open.sort(key=lambda x: (not x["own"], -x["heard"], -x["day"]))
    out_done.sort(key=lambda x: (-x["heard"], -x["day"]))
    # labels：見聞錄「按事情看」用的標題（包括只聽過吵架打架、沒聽說起頭的那幾對人）
    return {"open": out_open, "settled": out_done[:SETTLED_SHOWN], "labels": labels}


SETTLED_SHOWN = 10


def _assign_groups(items: list[tuple]) -> dict[str, str]:
    """「聽起來是同一件事」怎麼認（見聞錄與地圖圖釘共用這一條規則）：items 是由新到舊的 (key, 特徵)。
    最新那條聽起來是同一件事的歸成一組（不看日子：傳聞常常隔了好幾週才傳到耳邊）；
    組名用組裡最新那條的 key。只看每一條最新的那件事，不做遞移的串連：
    一個人好幾件事合成的一條，不會把不相干的事拉進同一組。沒有可比特徵的自成一組。"""
    open_group: dict[tuple, str] = {}
    out = {}
    for key, sig in items:
        if not sig:
            out[key] = key
            continue
        out[key] = open_group.setdefault(sig, key)
    return out


def _story_order(w, facts: list[dict]) -> tuple:
    latest = facts[-1]
    return (w.display_day(latest["day"]), int(latest["id"][1:]) if latest["id"][1:].isdigit() else 0)


def event_groups(w, stories: list[list[dict]], pos: dict | None = None) -> list[list[list[dict]]]:
    """把玩家知道的故事照「聽起來是同一件事」分組（跟見聞錄的 group 一樣）。回傳每一組的故事，組與組、組內都由新到舊。"""
    pos = pos if pos is not None else learned_order(w)
    stories = sorted(stories, key=lambda fs: _story_order(w, fs), reverse=True)
    keyed = [(entry_key(w, fs, pos), fs) for fs in stories]
    groups = _assign_groups([(k, event_signature(fs[-1])) for k, fs in keyed])
    out: dict[str, list] = {}
    for k, fs in keyed:
        out.setdefault(groups[k], []).append(fs)
    return list(out.values())


def entry_key(w, facts: list[dict], pos: dict | None = None) -> str:
    """見聞錄一條的 key：這件事裡玩家「最早聽到」的那一條。後來才聽說更早的事，故事的順序會變，
    key 不能跟著變，不然前端（或玩家用 API）拿舊 key 回來找、做記號，就找不到這一條了。"""
    pos = pos if pos is not None else learned_order(w)
    return min(facts, key=lambda f: pos.get(f["id"], len(pos)))["id"]


def learned_order(w) -> dict[str, int]:
    return {fid: i for i, fid in enumerate(w.player["knows"])}


def _journal_entry_facts(w, key: str) -> list[str] | None:
    pos = learned_order(w)
    for facts in speech.stories_of(w, "player").values():
        if entry_key(w, facts, pos) == key:
            return [f["id"] for f in facts]
    return None


# 見聞錄記號的值域（POST /api/journal 的 mark）：believe＝我信、doubt＝我不信、null＝清除；不帶 mark＝不改。
JOURNAL_MARKS = ("believe", "doubt")
KEEP = object()   # 「不改」只能用不帶欄位表示，不是一個可以送的值（以前收 "keep" 卻什麼都不存，回讀是 null，容易誤會）


def mark_journal(w, key, pin=None, mark=KEEP) -> None:
    """玩家在見聞錄上做記號。只寫進玩家腦中，不花時間、不擲骰、不讓任何人知道。
    key 必須是見聞錄裡現有的一條；pin 是 True/False/None（不變）；mark 是 believe/doubt/None（清除）／KEEP（不變）。"""
    if not isinstance(key, str) or _journal_entry_facts(w, key) is None:
        raise player_mod.ActionError("見聞錄裡沒有這一條")
    if pin is not None and not isinstance(pin, bool):
        raise player_mod.ActionError("pin 只收 true（釘選）、false（取消）；不改就不要帶 pin")
    if mark is not KEEP and mark is not None and mark not in JOURNAL_MARKS:
        raise player_mod.ActionError("mark 只收 believe（我信）、doubt（我不信）或 null（清除）；不改就不要帶 mark")
    marks = journal_marks(w, create=True)
    current = {}
    for fid in _journal_entry_facts(w, key):   # 以前記在這件事其他條目上的記號，一併收成一份
        if fid in marks:
            m = marks.pop(fid)
            if m.get("seq", 0) >= current.get("seq", 0):
                current = m
    new = {"pin": bool(current.get("pin")) if pin is None else pin,
           "mark": current.get("mark") if mark is KEEP else mark}
    if new["pin"] or new["mark"]:
        seq = max([m.get("seq", 0) for m in marks.values()] + [current.get("seq", 0)]) + 1
        marks[key] = {**new, "seq": seq}


def people(w) -> list[dict]:
    p = w.player
    out = []
    for nid in p["met"]:
        n = w.npcs.get(nid)
        if not n:
            continue
        seen = p["last_seen"].get(nid)
        status = None
        if n["status"] == "dead" and any(w.facts[f]["type"] == "death" and w.facts[f]["roles"].get("who") == nid
                                         for f in p["knows"] if f in w.facts):
            status = "已過世"
        elif n["status"] == "fled" and any(w.facts[f]["type"] == "fled" and w.facts[f]["roles"].get("who") == nid
                                           for f in p["knows"] if f in w.facts):
            status = "已離開青石鎮"
        elif n["status"] == "jailed" and any(w.facts[f]["type"] == "arrest" and w.facts[f]["roles"].get("suspect") == nid
                                             for f in p["knows"] if f in w.facts):
            status = "關在巡檢所"
        out.append({
            "key": nid,
            "name": n["call"],
            "role": n["role"],
            # 你記得的交情：熟識是你自己來往的次數；態度是你上次親眼感覺到的樣子（人不在眼前，印象就停在那時）
            **rapport.shown(w, nid),
            "last_seen": ({"day": w.display_day(seen["day"]), "place": LOCATIONS[seen["place"]]["name"]} if seen else None),
            "status": status,
        })
    return out


def deeds(w, limit: int = 40) -> list[dict]:
    """足跡：你做過的事（世界記下的事實）＋你自己記得的幾個里程碑（頭一回擺攤、跟誰熟了），新的在前，附日子。"""
    p = w.player
    out = [(w.facts[f]["day"], i, T.fact_text(w, w.facts[f])) for i, f in enumerate(p["deeds"]) if f in w.facts]
    n = len(out)
    out += [(fp["day"], n + i, fp["text"]) for i, fp in enumerate(p.get("footprints", []))]
    # 同一天裡照做的先後：事實依加入順序，里程碑依記下的回合（跟事實的回合交錯時，以日子為主）
    out.sort(key=lambda x: (x[0], x[1]), reverse=True)
    # 同一天做了一模一樣的事（例如給同一個人兩回一樣多的錢）：足跡上併成一條，註明幾回，不重複列
    merged: list[list] = []
    for d, _, t in out:
        last = next((m for m in reversed(merged) if m[0] == d and m[1] == t), None)
        if last:
            last[2] += 1
        else:
            merged.append([d, t, 1])
    def times(t: str, k: int) -> str:
        if k < 2:
            return t
        n = T.cn_count(k)
        return t[:-1] + f"，這天一共{n}回。" if t.endswith("。") else t + f"（這天一共{n}回）"

    return [{"day": w.display_day(d), "text": times(t, k)} for d, t, k in merged[:limit]]


def self_view(w) -> dict:
    """玩家對自己與身邊事物的理解——全部是玩家腦中的版本：自己的說法、自己的推測、自己對東西的叫法。
    不放：天賦實際被裁定成什麼、能力的真實強度、東西的真實身分。"""
    from .content.nature import SKILLS

    p = w.player
    m = mind.mind(p)
    obs = []
    for tid, b in m["things"].items():
        host = b.get("host") or b.get("holder")
        whose = "你自己" if host == "player" else (w.name(host) if host in p["met"] else "某個人") if host else ""
        where = mind.region_label(b["noticed"].get("region"), m["domains"])
        obs.append({
            "key": tid,
            "label": b["label"],
            "where": f"{whose}{'的' + where if where and whose else where}",
            "before": [h["label"] for h in b.get("history", [])],
            "hypothesis": b.get("hypothesis"),
        })
    return {
        "skills": [SKILLS[s]["name"] for s in p.get("skills", [])],
        "talent": p.get("talent_text", ""),
        # 世界認不出的那幾句：明說只是來歷（裁定出來的真實效果仍然不放）
        "talent_background": talents.unrecognized_claims(p),
        "observations": obs,
        "notes": [n["text"] for n in m.get("notes", [])[-8:]],
    }


def present(w) -> list[dict]:
    p = w.player
    loc = p["location"]
    out = []
    for nid in w.present_npcs(loc):
        n = w.npcs[nid]
        known = nid in p["met"]
        out.append({
            "key": nid,
            "name": n["call"] if known else None,
            "label": n["call"] if known else f"一個{n['role']}",
            "look": "睡著了" if player_mod.asleep(w, nid) else T.demeanor(w, n),
            "appearance": n["appearance"],
        })
    return out


def tired_health(w) -> str:
    """身子狀況＋熬夜的樣子（熬了夜就不說「精神飽滿」）。"""
    base = T.health_word(w.player["health"])
    aw = player_mod.awake_word(w)
    if not aw:
        return base
    return f"{'還撐得住' if base == '精神飽滿' else base}，{aw}"


def player_panel(w) -> dict:
    p = w.player
    pw = player_mod.prowess(w)
    debts = [{"to": w.name(ln["lender"]), "amount": ln["due_amount"], "due_day": w.display_day(ln["due_day"])}
             for ln in w.open_loans(borrower="player")]
    owed = [{"by": w.name(ln["borrower"]), "amount": ln["due_amount"], "due_day": w.display_day(ln["due_day"])}
            for ln in w.open_loans(lender="player")]
    return {
        "background": p["bg_name"],
        "money": p["money"],
        "health": p["health"],
        "health_word": tired_health(w),
        "prowess_word": "身手了得" if pw >= 8 else "練過幾年" if pw >= 6 else "略懂拳腳" if pw >= 4.5 else "手無縛雞之力",
        "medicine": p["inventory"].get("medicine", 0),
        "herbs": herbs.count(w),     # 玩家以為的把數（認錯的自己分不出來）
        "herb_tools": p["inventory"].get("herb_tools", 0) > 0,
        "debts": debts,
        "owed": owed,
        "promises": promises.shown(w),
        "jailed": player_mod.jailed(w),
    }


def build(w, beats: list[dict] | None = None) -> dict:
    p = w.player
    loc = p["location"]
    night = w.period in NIGHT_PERIODS
    actions = player_mod.available_actions(w)   # 先算動作：NPC 走掉時這裡會結束對話
    talking = p.get("talking_to")
    convo = None
    if talking and talking in w.npcs:
        n = w.npcs[talking]
        convo = {"key": talking, "name": n["call"], "role": n["role"], "look": T.demeanor(w, n),
                 "attitude": T.attitude_word(mind.shown_attitude(w, talking))}
    pending = None
    if w.pending:
        pd = w.pending
        pending = {"kind": pd["kind"]}
    return {
        "day": w.display_day(w.day),
        "period": PERIODS[w.period],
        "period_progress": player_mod.period_progress(w),
        "night": night,
        "weather": w.weather,
        "location": {"key": loc, "name": LOCATIONS[loc]["name"], "desc": LOCATIONS[loc]["night" if night else "day"],
                     "exits": [LOCATIONS[x]["name"] for x in townmap.neighbors(w, loc)]},
        "present": present(w),
        "player": player_panel(w),
        "conversation": convo,
        "pending": pending,
        "walk": routes.view(w),
        "has_map": routes.active(w),
        "actions": [{**a, **({"time": t} if (t := player_mod.shown_time(w, a["id"])) else {})}
                    for a in actions],
        "journal": (jl := journal(w)),
        "situation": situation(w, jl),     # 處境頁：手上還能追的事（troubles.py，只看玩家聽到的）
        "people": people(w),
        # 你在鎮上的處境：是你從別人怎麼待你感覺到的（一天變一次，變的時候故事裡會寫一句）
        "standing": bonds.shown_view(w),
        "deeds": deeds(w),
        "self": self_view(w),
        "beats": [{"kind": b["kind"], "text": b["text"], **({"speaker": w.name(b["speaker"])} if b.get("speaker") else {})}
                  for b in (beats or [])],
        "turn": p["turn"],
    }
