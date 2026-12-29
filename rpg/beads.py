"""珠串任務第 1 支：珠子帳本（只記錄、只推導）。

一顆「珠子」＝世界裡一件「有人被卡住、還沒了結」的麻煩。這裡只從已經發生的事實、案子、借貸、走失紀錄
把它們認出來：哪一類、誰、從哪條事實開、收了哪些後續事實、怎麼了結（或還開著）、跟別顆怎麼串。

這一支刻意什麼都不改：
- 不存：每次呼叫 scan() 都從世界重新推一遍，不寫進 world（存檔、世界雜湊、GOLDEN 都不變）。
- 不擲骰：不碰 world.rng，也不呼叫任何會擲骰、會 learn、會改 state 的函式。
- 下層不讀上層：世界規則不讀這本帳；玩家視角（view.py）也不讀。只有量測工具（beadstats.py）與開發者讀。

六類（設計稿「青石鎮珠串任務設計稿」第 1 支）：
  theft    失竊：捕頭為一件偷竊立的案（w.cases，type theft）。
  debt     欠債到期：一筆借貸出了狀況（快到期還不出的「有難處」、上門催、當街堵、挨打、收走傢伙、轉給保人）。
  medicine 家裡沒藥錢：「急需一筆錢買藥」那條有難處（need，medicine）。
  feud     梁子：兩人結了梁子、鎮上起了風聲（tension，arc feud）。
  lost     走失：上元節人擠人走散（lost_in_crowd）。
  accused  被指認待查：有人（街坊揣測或玩家）指認某人偷了某件案子。

了結（end）都是已有的事實或已有的規則（案子立案滿十天轉 cold），不另外判斷。
串接（links）：一顆珠子的開頭事實，往回四層的原因（causes）裡有另一顆珠子收的事實，就算「由那顆引出」。

第 2 支：熱度與冷掉（仍只記錄）。
每顆珠子一個整數熱度，記在 w.flags["_beads"]（世界狀態，進存檔與雜湊；舊存檔沒有就懶建立）。
跟痕跡層（trails.py）同一種算法：每個時辰過完（sim.period_tick 最後）呼叫 tick()——
先照份量變淡 v = v * 保留率 // 100（回不去的事冷得慢），再把這個時辰新出的相關事實加上去
（第一次認出的一顆給 HEAT_OPEN，已經有的每多一條給 HEAT_FACT，最多 HEAT_MAX）；淡到 0 就刪掉。
認過哪幾顆記在 seen（一顆一個短鍵，比事實本身小得多），淡掉的珠子不會被當成新開的又熱起來。
不擲骰、不碰 world.rng、不 learn。熱度低於 COLD 算「冷了」（線索不新了），只是量測的一條線。
第 3 支後半：世界開始讀熱度，但只讀一處。
- 傳聞照熱度：鎮民挑話題時（behaviors.shareable），屬於某顆珠子的事照它的熱度加減份量（topic_factor）：
  越熱越常被提起，冷了就少人講。肯不肯說、私下託付的保密規則都不動；熱度本身仍然只記錄、不擲骰。
  哪件事屬於哪顆記在 w.flags["_beads"]["of"]（同一個指認被別人轉述成的指認也算同一件）。
  熱度不從「有人講」加：講多少只看熱度，熱度只看世界裡真的發生的事，不會自己越講越熱。
- 還在進行的事冷得慢（live）：梁子的怨氣還在、指認的案子捕頭還在查，就算沒有新事實也幾乎不退（KEEP_LIVE）。
- 梁子的怨氣自己消了、卻沒人看得出來（沒有「淡了」那條事實）：帳本照 bonds 弧線關掉的那天記下了結。
玩家視角仍然不讀熱度。
"""

from __future__ import annotations

from collections import defaultdict

KINDS = {
    "theft": "失竊",
    "debt": "欠債到期",
    "medicine": "家裡沒藥錢",
    "feud": "梁子",
    "lost": "走失",
    "accused": "被指認待查",
}

ANCESTOR_DEPTH = 4         # 串接往回看幾層原因
CASE_COLD_DAYS = 11        # sim.investigate：立案後 w.day - opened_day > 10 那天轉 cold
MEDICINE_WINDOW = 7        # 有難處之後幾天內沒買到藥、沒人接濟，算「沒下文」
MEDICINE_GAP = 7           # 同一個人上一顆「沒藥錢」了結後，隔這麼多天內又急需藥錢，算同一顆
DEBT_TROUBLE = ("debt_warning", "debt_threat", "debt_beating", "property_seized", "debt_transferred")
DEBT_CLOSE = {"loan_repaid": "還清", "debt_paid_by": "有人替還", "property_seized": "收走傢伙抵債",
              "debt_forgiven": "免了"}
# 熱度（第 2 支）：整數 0～HEAT_MAX，每個時辰照保留率變淡；份量重的冷得慢
HEAT_MAX = 10000
HEAT_OPEN = 6000           # 新開一顆
HEAT_FACT = 2500           # 同一顆又多一條相關事實（後續、了結）
KEEP = {"light": 94, "heavy": 97}   # 每個時辰保留幾成：輕的約五天冷、重的約十天冷（從 HEAT_OPEN 算到 COLD）
# 世界裡還在進行的事（第 3 支後半）：梁子的怨氣還在（bonds 的弧線開著）、指認的案子捕頭還在查或還等著查證，
# 就算這幾天沒有新的事實，也幾乎不退（一天約退 6%，從 HEAT_OPEN 要一個月才冷）——事情沒停，只是沒有新消息。
# 停了（怨氣消了、案子轉冷或結了）就照原本輕重的冷法
KEEP_LIVE = 99
COLD = 1000                # 低於這個算冷了（量測用的線）
# 傳聞照熱度（第 3 支後半）：鎮民挑話題時，屬於某顆珠子的事照它的熱度加減份量（behaviors.shareable 讀 topic_factor）。
# 只動挑哪件事來講，肯不肯說、私事規則都不動。冷到 0 是原本的 TOPIC_MIN 倍，最熱是 TOPIC_MAX 倍（百分比）
TOPIC_MIN = 50
TOPIC_MAX = 200
# 回不去的結尾（借「不可逆事件清單」的做法）：珠子的份量看它收的事實裡有沒有這些
IRREVERSIBLE = ("death", "fled", "arrest", "property_seized", "evicted", "fired", "officer_disciplined")


def _children(w) -> dict[str, list[str]]:
    kids: dict[str, list[str]] = defaultdict(list)
    for fid, f in w.facts.items():
        for c in f.get("causes") or ():
            if c:
                kids[c].append(fid)
    return kids


def _num(fid: str) -> int:
    return int(fid[1:]) if fid and fid[1:].isdigit() else 0


def ancestors(w, fid: str, depth: int = ANCESTOR_DEPTH) -> set[str]:
    out: set[str] = set()
    front = [fid]
    for _ in range(depth):
        nxt = []
        for x in front:
            for c in (w.facts.get(x) or {}).get("causes") or ():
                if c in w.facts and c not in out:
                    out.add(c)
                    nxt.append(c)
        front = nxt
    return out


def _bead(kind, key, who, opened_fact, opened_day, facts, end=None, end_day=None, end_fact=None, own=False):
    return {"kind": kind, "key": key, "who": list(dict.fromkeys(x for x in who if x)), "open_fact": opened_fact, "opened_day": opened_day,
            "facts": sorted({f for f in facts if f}, key=_num), "end": end, "end_day": end_day, "end_fact": end_fact,
            "own": own}


# ---------------------------------------------------------------- 各類
def _thefts(w, kids) -> list[dict]:
    out = []
    for cid, c in sorted(w.cases.items(), key=lambda kv: _num(kv[1].get("crime"))):
        if c.get("type") != "theft" or c.get("crime") not in w.facts:
            continue
        crime = c["crime"]
        facts = {crime}
        front = [crime]
        for _ in range(2):              # 報失、揣測、抓人、破案、搜回錢……
            nxt = []
            for x in front:
                for k in kids.get(x, ()):
                    if k not in facts:
                        facts.add(k)
                        nxt.append(k)
            front = nxt
        report = next((k for k in kids.get(crime, ()) if w.facts[k]["type"] == "theft_report"), None)
        opened = report or crime
        end = end_day = end_fact = None
        arrests = sorted((k for k in kids.get(crime, ()) if w.facts[k]["type"] == "arrest"), key=_num)
        solved = sorted((k for k in kids.get(crime, ()) if w.facts[k]["type"] == "case_solved"), key=_num)
        if c.get("status") == "closed" and (arrests or solved):
            end_fact = (arrests or solved)[-1]
            who = w.facts[end_fact]["roles"].get("suspect") or w.facts[end_fact]["roles"].get("thief")
            end = "抓對了人" if who == w.facts[crime]["roles"].get("thief") else "抓錯了人"
            end_day = w.facts[end_fact]["day"]
        elif c.get("status") == "cold":
            end, end_day = "冷掉", c["opened_day"] + CASE_COLD_DAYS
        victim = c.get("victim")
        out.append(_bead("theft", cid, [victim, w.facts[crime]["roles"].get("thief")], opened, w.facts[opened]["day"],
                         facts, end, end_day, end_fact, own=(victim == "player")))
    return out


def _debts(w, kids) -> list[dict]:
    out = []
    for lid, ln in sorted(w.loans.items(), key=lambda kv: int(kv[0][1:]) if kv[0][1:].isdigit() else 0):
        lf = ln.get("fact")
        if not lf or lf not in w.facts:
            continue
        sub = sorted(kids.get(lf, ()), key=_num)
        trouble = [k for k in sub if w.facts[k]["type"] in DEBT_TROUBLE
                   or (w.facts[k]["type"] == "need" and w.facts[k]["data"].get("need") == "debt")]
        if not trouble:
            continue                     # 準時還清、沒出狀況的借貸不算麻煩
        b = ln["borrower"]
        facts = {lf, *sub}
        end = end_day = end_fact = None
        closing = [k for k in sub if w.facts[k]["type"] in DEBT_CLOSE]
        if closing:
            end_fact = closing[-1]
            end, end_day = DEBT_CLOSE[w.facts[end_fact]["type"]], w.facts[end_fact]["day"]
        elif ln["status"] != "open":
            gone = [k for k in (_last_of(w, b, ("fled", "death")),) if k]
            end = {"defaulted": "賴掉", "transferred": "轉給保人", "forgiven": "免了", "repaid": "還清"}.get(ln["status"], ln["status"])
            end_fact = gone[0] if gone else None
            end_day = w.facts[end_fact]["day"] if end_fact else w.facts[sub[-1]]["day"]
        beats = [k for k in sub if w.facts[k]["type"] == "debt_beating"]
        out.append(_bead("debt", lid, [b, ln["lender"]], trouble[0], w.facts[trouble[0]]["day"], facts,
                         end, end_day, end_fact, own=(b == "player" or ln["lender"] == "player"))
                   | ({"beaten": True} if beats else {}))
    return out


def _last_of(w, who, types) -> str | None:
    best = None
    for fid, f in w.facts.items():
        if f["type"] in types and who in f["roles"].values():
            if best is None or _num(fid) > _num(best):
                best = fid
    return best


def _patient(w, need: dict) -> str:
    for c in need.get("causes") or ():
        f = w.facts.get(c)
        if f and f["roles"].get("who"):
            return f["roles"]["who"]
    return need["roles"]["who"]


def _medicine(w, kids) -> list[dict]:
    needs = sorted((fid for fid, f in w.facts.items() if f["type"] == "need" and f["data"].get("need") == "medicine"),
                   key=_num)
    # 同一個人之後收到的藥、接濟、借款、家人去世——照日子排好，給「最早的那個結果」用
    after: dict[str, list[str]] = defaultdict(list)
    for fid, f in w.facts.items():
        t = f["type"]
        r = f["roles"]
        if t == "medicine":
            after[r.get("receiver")].append(fid)
        elif t == "help_money":
            after["who:" + str(r.get("receiver"))].append(fid)
        elif t == "loan":
            after["who:" + str(r.get("borrower"))].append(fid)
        elif t == "death":
            after[r.get("who")].append(fid)
    for k in after:
        after[k].sort(key=_num)
    out = []
    cur: dict[str, dict] = {}
    for fid in needs:
        f = w.facts[fid]
        who, pat = f["roles"]["who"], _patient(w, f)
        b = cur.get(who)
        if b and (b["end_day"] is None or f["day"] <= b["end_day"] + MEDICINE_GAP) and b["end"] in (None, "沒下文"):
            b["facts"] = sorted(set(b["facts"]) | {fid}, key=_num)
            b["end"] = b["end_day"] = b["end_fact"] = None
            b["_last"] = f["day"]
        else:
            b = _bead("medicine", fid, [who, pat], fid, f["day"], [fid], own=(who == "player"))
            b["_last"] = f["day"]
            b["_pat"] = pat
            out.append(b)
            cur[who] = b
        res = None
        fam = [pat] + [x for x in ([who] + list(w.family_of(who)) if who in w.npcs else [who]) if x != pat]
        for k in [k for x in fam for k in after.get(x, [])] + after.get("who:" + who, []):
            g = w.facts[k]
            if g["day"] < f["day"] or (g["day"] == f["day"] and _num(k) < _num(fid)):
                continue
            if g["day"] > f["day"] + MEDICINE_WINDOW:
                continue
            if res is None or _num(k) < _num(res):
                res = k
        if res:
            t = w.facts[res]["type"]
            b["end"] = {"medicine": "買到藥", "help_money": "有人接濟", "loan": "借到錢", "death": "人沒了"}[t]
            b["end_day"], b["end_fact"] = w.facts[res]["day"], res
            b["facts"] = sorted(set(b["facts"]) | {res}, key=_num)
        elif w.day > f["day"] + MEDICINE_WINDOW:
            b["end"], b["end_day"] = "沒下文", f["day"] + MEDICINE_WINDOW
    for b in out:
        b.pop("_last", None)
        b.pop("_pat", None)
    return out


def _feuds(w, kids) -> list[dict]:
    out = []
    fights = sorted((fid for fid, f in w.facts.items() if f["type"] == "fight"), key=_num)
    for fid, f in sorted(w.facts.items(), key=lambda kv: _num(kv[0])):
        if f["type"] != "tension" or f["data"].get("arc") != "feud":
            continue
        a, b = f["roles"].get("a"), f["roles"].get("b")
        pair = {a, b}
        facts = {fid, *(f.get("causes") or ())}
        end = end_day = end_fact = None
        eased = [k for k in kids.get(fid, ()) if w.facts[k]["type"] == "tension" and w.facts[k]["data"].get("arc") == "feud_eased"]
        hit = next((k for k in fights if _num(k) > _num(fid)
                    and {w.facts[k]["roles"].get("attacker"), w.facts[k]["roles"].get("victim")} == pair), None)
        if hit and (not eased or _num(hit) < _num(eased[0])):
            end_fact, end = hit, "打起來"
        elif eased:
            end_fact, end = eased[0], "淡了"
        if end_fact:
            end_day = w.facts[end_fact]["day"]
            facts.add(end_fact)
        else:
            # 怨氣自己消了（bonds 的弧線關了、沒再接回來），只是沒有傳風聲的街坊看得出來，所以沒有「淡了」那條事實：
            # 世界裡這樁梁子已經停了，帳本照弧線關掉的那天記下了結
            x, y = sorted((a, b))
            arc = (w.flags.get("_arcs") or {}).get(f"feud:{x}:{y}")
            if arc and not arc.get("open") and arc.get("closed_day") is not None and arc["closed_day"] >= f["day"]:
                end, end_day = "淡了（沒人說起）", arc["closed_day"]
        out.append(_bead("feud", fid, [a, b], fid, f["day"], facts, end, end_day, end_fact,
                         own=("player" in pair)))
    return out


def _lost(w, kids) -> list[dict]:
    from . import lost as lost_mod

    out = []
    for c in lost_mod.cases(w):
        fid = c.get("fid")
        if fid not in w.facts:
            continue
        facts = {fid}
        end = end_day = end_fact = None
        done = c.get("done")
        if done:
            end_fact = done.get("fid")
            how = done.get("how")
            end = {"found": "同伴找著", "helped": "旁人帶回", "self": "自己回來", "dawn": "天亮各自回家",
                   "gone": "被別的事打斷"}.get(how, how)
            end_day = done.get("day")
            if end_fact:
                facts.add(end_fact)
        out.append(_bead("lost", fid, [c["who"], c["with"]], fid, w.facts[fid]["day"], facts, end, end_day, end_fact,
                         own=("player" in (c["who"], c["with"]))))
    return out


def _accused(w, kids) -> list[dict]:
    out = []
    seen = set()
    case_of = {c["crime"]: c for c in w.cases.values() if c.get("crime")}
    for fid, f in sorted(w.facts.items(), key=lambda kv: _num(kv[0])):
        if f["type"] != "accusation":
            continue
        crime, acc = f["data"].get("crime"), f["roles"].get("accused")
        if not crime or crime not in w.facts or not acc or (crime, acc) in seen:
            continue
        seen.add((crime, acc))
        facts = {fid}
        talk = sorted((k for k, g in w.facts.items() if g["type"] == "accusation" and k != fid
                       and g["data"].get("crime") == crime and g["roles"].get("accused") == acc), key=_num)
        end = end_day = end_fact = None
        for k in sorted(kids.get(crime, ()), key=_num):
            g = w.facts[k]
            if _num(k) < _num(fid):
                continue
            if g["type"] == "arrest" and g["roles"].get("suspect") == acc:
                end, end_fact = "被抓", k
                break
            if g["type"] in ("arrest", "case_solved") and (g["roles"].get("suspect") or g["roles"].get("thief")) != acc:
                end, end_fact = "洗清（抓了別人）", k
                break
        if not end:
            dropped = next((k for k, g in sorted(w.facts.items(), key=lambda kv: _num(kv[0]))
                            if g["type"] == "inquiry_dropped" and g["roles"].get("accused") == acc
                            and g["data"].get("crime") == crime and _num(k) > _num(fid)), None)
            if dropped:
                end, end_fact = "查無實據", dropped
        if end_fact:
            end_day = w.facts[end_fact]["day"]
            facts.add(end_fact)
        else:
            c = case_of.get(crime)
            if c and c.get("status") == "cold":
                end, end_day = "沒下文", max(f["day"], c["opened_day"] + CASE_COLD_DAYS)
        out.append(_bead("accused", fid, [acc, f["roles"].get("accuser")], fid, f["day"], facts, end, end_day,
                         end_fact, own=("player" in (acc, f["roles"].get("accuser")))))
        out[-1]["talk"] = talk     # 別人轉述成同一個指認（同一筆失竊、同一個人）：講的是同一件事，只拿來算話題份量
    return out


# ---------------------------------------------------------------- 帳本
def scan(w) -> list[dict]:
    """把此刻世界裡認得出的珠子全部推一遍（含已了結的）。不改 world、不擲骰。

    每顆：kind、key、who、open_fact、opened_day、facts、end（None＝還開著）、end_day、end_fact、own（玩家是當事人）、
    weight（收的事實裡有沒有回不去的事）、from（由哪幾顆引出：它們的序號）、leads（引出了哪幾顆）。"""
    kids = _children(w)
    beads = (_thefts(w, kids) + _debts(w, kids) + _medicine(w, kids) + _feuds(w, kids) + _lost(w, kids)
             + _accused(w, kids))
    beads.sort(key=lambda b: (b["opened_day"], _num(b["open_fact"]), b["kind"]))
    owner: dict[str, list[int]] = defaultdict(list)
    for i, b in enumerate(beads):
        b["id"] = i
        b["from"], b["leads"] = [], []
        b["weight"] = "heavy" if any(w.facts[x]["type"] in IRREVERSIBLE for x in b["facts"] if x in w.facts) else "light"
        for x in b["facts"]:
            owner[x].append(i)
    for b in beads:
        src = set()
        for x in ancestors(w, b["open_fact"]) | {b["open_fact"]}:
            src.update(j for j in owner.get(x, ()) if j != b["id"])
        b["from"] = sorted(j for j in src if beads[j]["opened_day"] <= b["opened_day"])
        for j in b["from"]:
            beads[j]["leads"].append(b["id"])
    return beads


def known_day(w, bead: dict, who: str = "player") -> int | None:
    """這顆珠子最早哪天被 who 知道（知道它收的任何一條事實就算）。"""
    knows = w.ent(who)["knows"]
    days = [knows[f]["day"] for f in bead["facts"] if f in knows]
    return min(days) if days else None


def open_on(bead: dict, day: int) -> bool:
    return bead["opened_day"] <= day and (bead["end_day"] is None or bead["end_day"] > day)


def lines(w, beads: list[dict] | None = None) -> list[str]:
    """開發者看的帳本（上帝視角，會劇透）。"""
    beads = scan(w) if beads is None else beads
    out = []
    for b in beads:
        who = "、".join(w.name(x) if x in w.npcs else ("你" if x == "player" else str(x)) for x in b["who"])
        kd = known_day(w, b)
        state = f"{b['end']}（第{w.display_day(b['end_day'])}日）" if b["end"] else "還開著"
        link = f" ←#{','.join(map(str, b['from']))}" if b["from"] else ""
        out.append(f"#{b['id']:<3} 第{w.display_day(b['opened_day'])}日 {KINDS[b['kind']]:<6} {who}：{state}"
                   f"{'；你在第' + str(w.display_day(kd)) + '日知道' if kd is not None else '；你不知道'}"
                   f"{'；份量重' if b['weight'] == 'heavy' else ''}；熱度 {heat_of(w, b)}{link}")
    return out


# ---------------------------------------------------------------- 熱度（第 2 支）
def bead_key(b: dict) -> str:
    return f"{b['kind']}:{b['key']}"


def tick(w) -> None:
    """一個時辰過完：熱度變淡，再把這個時辰新出的相關事實加上去。不擲骰、不改別的狀態。

    第一次碰到（新局或舊存檔）只記下目前事實的編號與已經認得出的珠子當起點，不替以前的事加熱。"""
    st = w.flags.get("_beads")
    if st is None:
        w.flags["_beads"] = {"upto": w.fact_seq, "heat": {}, "seen": [bead_key(b) for b in scan(w)]}
        return
    heat = st["heat"]
    for k in list(heat):
        v, heavy = heat[k][0], heat[k][1]
        v = v * (KEEP["heavy"] if heavy else KEEP_LIVE if live(w, k) else KEEP["light"]) // 100
        if v <= 0:
            del heat[k]
        else:
            heat[k][0] = v
    upto = st["upto"]
    if w.fact_seq <= upto:
        return
    seen = st.setdefault("seen", [])
    known = set(seen)
    of = st.setdefault("of", {})
    for b in scan(w):
        k = bead_key(b)
        for x in b["facts"] + b.get("talk", []):     # 哪件事屬於哪顆珠子（冷掉、熱度歸零了也留著：冷了就少人講）
            of[x] = k
        new = sum(1 for x in b["facts"] if _num(x) > upto)
        if k not in known:
            # 第一次認出來（有的要等捕頭立了案才認得出，開頭那條事實比這個時辰早）：當新開的一顆
            seen.append(k)
            add = HEAT_OPEN + HEAT_FACT * max(0, new - 1)
        elif new:
            add = HEAT_FACT * new
        else:
            continue
        old = heat.get(k, [0, 0])[0]
        heat[k] = [min(HEAT_MAX, old + add), 1 if b["weight"] == "heavy" else 0]
    st["upto"] = w.fact_seq


def live(w, key: str) -> bool:
    """這顆珠子在世界裡還在進行嗎（只讀狀態）：梁子的怨氣還在、指認的案子還在查。其他類照原本的冷法。"""
    kind, _, fid = key.partition(":")
    f = w.facts.get(fid)
    if not f:
        return False
    if kind == "feud":
        a, b = sorted((f["roles"].get("a"), f["roles"].get("b")))
        arc = (w.flags.get("_arcs") or {}).get(f"feud:{a}:{b}")
        return bool(arc and arc.get("open"))
    if kind == "accused":
        crime, acc = f["data"].get("crime"), f["roles"].get("accused")
        if any(q.get("accused") == acc and q.get("crime") == crime for q in w.flags.get("_inquiries") or ()):
            return True
        return any(c.get("crime") == crime and c.get("status") == "open" for c in w.cases.values())
    return False


def topic_factor(w, fid: str) -> int:
    """挑話題時這件事的份量倍數（百分比）：屬於某顆珠子的事照熱度，越熱越常被提起、冷了就少人講；
    傳聞（走樣、說重說輕的版本）照它原本那件事。不屬於任何珠子的事 100。只讀狀態、不擲骰。"""
    st = w.flags.get("_beads") or {}
    of = st.get("of") or {}
    k = of.get(fid)
    if k is None and fid in w.facts and w.facts[fid].get("rumor_of"):
        k = of.get(w.root_fact(fid)["id"])
    if k is None:
        return 100
    h = (st.get("heat") or {}).get(k, [0, 0])[0]
    return TOPIC_MIN + (TOPIC_MAX - TOPIC_MIN) * min(h, HEAT_MAX) // HEAT_MAX


def heat_of(w, b: dict) -> int:
    st = w.flags.get("_beads") or {}
    return (st.get("heat") or {}).get(bead_key(b), [0, 0])[0]


def hot(w, b: dict) -> bool:
    return heat_of(w, b) >= COLD
