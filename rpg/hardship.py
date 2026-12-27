"""珠串任務第 3 支前半之二：家裡的難處傳得出來（Cody 2026-12-26，設計稿第 5 題 A＋B）。

難處（sim.update_needs 的 need 事實，私事）原本只有自己、家人、交情很深的人知道，而且被當成一般閒話挑，
所以「家裡沒藥錢」幾乎傳不到玩家耳裡（第 1 支量到 4%）。這裡補兩條：

A. 家人與要好的朋友，事情越急越常提（behaviors.shareable 讀 urgency_weight）：挑話題的份量多加一截，
   照急的程度（等著買藥、病人身子差；債明天就到期）。這是挑話題的權重，不是擲骰；肯不肯跟誰說仍照原本的隱私規則。
B. 鄰居可能自己看出來（notice）：每天清晨，難處很急（urgency 2：等著買藥的病人身子差、債明天就到期……）的人，
   同住一處的人、昨天跟他在同一個地方待過的人，
   各擲一次有沒有注意到（人的反應 react，上限 NOTICE_HI；同一件難處每人只有一次機會，記在 flags["_notice_tried"]，
   難處不急了就丟掉）；注意到了才知道這件事（來源 notice），之後照一般閒話的規則傳。

不挪人、不憑空生事：只讓已經存在的難處被看見、被說出口。沒有人有急難處時一次骰也不擲。
"""

from __future__ import annotations

from . import sightings

URGENT_NEEDS = ("medicine", "debt", "rent", "food")
SHARE_W = 5                # 挑話題時，急的難處每一級多的份量（importance 3 的事原本約 9～12）
NOTICE_BASE = 2            # 鄰居注意到的基本機率（react）；只在很急（urgency 2，愁容掛在臉上）的日子擲
NOTICE_GOSSIP = 1          # 嘴碎（愛管閒事）每一點加
NOTICE_HOME = 6            # 住在同一處
NOTICE_SEEN = 2            # 昨天在同一個地方碰上的次數（最多算 4 次），每次加
NOTICE_HI = 40             # 再怎麼樣也不是一定看得出來


def urgency(w, nid: str, need: str) -> int:
    """這個人的這種難處現在有多急：0＝已經解決了（或不是急的那種），1＝有難處，2＝很急。"""
    n = w.npcs.get(nid)
    if not n or need not in URGENT_NEEDS:
        return 0
    for nd in n.get("needs", ()):
        if nd["type"] != need or nd["amount"] <= n["money"]:
            continue
        if need == "medicine":
            pat = w.npcs.get(nd.get("for")) or n
            return 2 if pat["health"] < 50 else 1
        if need == "debt":
            ln = w.loans.get(nd.get("loan"))
            return 2 if ln and ln["due_day"] - w.day <= 1 else 1
        if need == "rent":
            return 2 if (7 - w.day % 7) <= 1 else 1
        return 1
    return 0


def urgency_weight(w, teller: str, f: dict) -> float:
    """behaviors.shareable：家人、要好的朋友提到這個人的難處時多的份量。"""
    who = f["roles"].get("who")
    if f["type"] != "need" or who == teller or who not in w.npcs:
        return 0
    close = teller in w.family_of(who) or w.opinion(teller, who) >= 55
    if not close:
        return 0
    return SHARE_W * urgency(w, who, f["data"].get("need"))


def notice(w):
    """每天清晨（sim.day_start，update_needs 之後）：鄰居擲骰看不看得出誰家有急難處。"""
    sight = sightings.active(w)
    books: dict[str, dict] = {}
    tried = w.flags.get("_notice_tried") or {}
    live: dict[str, list] = {}
    for nid in sorted(w.npcs):
        n = w.npcs[nid]
        if n["status"] != "normal":
            continue
        for key, fid in sorted((n.get("need_fact") or {}).items()):
            need = key.split(":", 1)[1]
            lvl = urgency(w, nid, need)
            if lvl < 2 or fid not in w.facts:
                continue                # 還不到急得掛在臉上：外人看不出來
            done = live.setdefault(fid, list(tried.get(fid, ())))
            for o in sorted(w.npcs):
                on = w.npcs[o]
                if o == nid or on["status"] != "normal" or fid in on["knows"] or o in done:
                    continue            # 同一件難處，每個人只有一次看出來的機會
                same_home = on.get("home") is not None and on.get("home") == n.get("home")
                seen = 0
                if sight:
                    if o not in books:
                        books[o] = sightings.book(w, o, since=(w.day - 2, 5))
                    e = books[o].get(nid)
                    seen = min(4, e["n"]) if e else 0
                if not same_home and not seen:
                    continue
                pct = (NOTICE_BASE + on["traits"]["gossip"] * NOTICE_GOSSIP + (NOTICE_HOME if same_home else 0)
                       + NOTICE_SEEN * seen)
                done.append(o)
                hit = w.roll(pct, "react", hi=NOTICE_HI)
                _log(w, who=nid, need=need, by=o, pct=pct, hit=hit)
                if hit and w.learn(o, fid, "notice"):
                    w.npcs[o]["knows"][fid]["open"] = True     # 自己看出來的，不是誰託付的：可以當閒話講
    if live or tried:
        w.flags["_notice_tried"] = {k: v for k, v in live.items() if v}   # 只留還很急的難處；了了就丟掉


def _log(w, **entry):
    lg = w.flags.setdefault("_notice_log", [])
    lg.append({"day": w.day, **entry})
    del lg[:-300]
