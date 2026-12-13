"""交情的層次、融入鎮上、熟人出事會找上你、事情鬧大之前的風聲。

全部是白盒規則：門檻與機率都寫在這個檔案上半部的表裡，要擲骰的地方一律走 `world.rng`，
每一次「把事情拉到玩家眼前」的擲骰都記進隱藏的 `flags["_arc_log"]`（跟調皮編織者的 mischief_log 同一個精神：
可以事後查，玩家看不到）。

- 交情的層次（level）：NPC 這一側的真實交情＝你們來往過的紀錄（rapport.acquaint，雙方都記得的事）＋ NPC 心裡對你的態度。
  正向六階（陌生人→自己人），負向三階（疏遠、記仇、敵視）。每一階能做到的事寫在 ABILITY_LEVEL，
  `can(w, nid, "credit")`、`credit_limit(w, nid)` 是給其他系統（例如賒帳）查的。
  人物頁顯示的是玩家感覺到的那一份（rapport 記下的印象），不是 NPC 心裡的數字。
- 融入（standing）：住了幾天、幫過幾個人、被請到家裡幾回、認識多少熟人、有沒有賴帳或被抓過——
  一天結算一次，分四階（外地人→住客→熟面孔→鎮上人）。影響別人怎麼稱呼你、熟人肯為你做到什麼程度、話說得多深。
- 熟人出事（branches）：交情到「熟人」以上的人遇上難處，會有機率自己來找你（plea）；
  他們跟人起衝突、被人上門討債時，有機率剛好鬧在你眼前（draw）。陌生人的事照舊，你碰巧在場才看得到。
- 風聲（arcs）：每天清晨看一次鎮上的「壓力」：同一個人短期內接連出事、兩個人的恩怨越積越深、一件祕密知道的人越來越多。
  壓力過了門檻，會長出一條真實的「風聲」事實，由知情的街坊傳開；認識你的人聽到了，會來跟你說。
  你聽過風聲的那件事要爆發時，被拉到你眼前的機率再加一點——結果照樣由原本的規則與骰子決定。
"""

from __future__ import annotations

from . import rapport, sim, speech
from .content.locations import LOCATIONS

# ---------------------------------------------------------------- 交情的層次
# (key, 叫法, 至少來往過幾天, 至少說過幾回話, 對你的態度至少多少)
LEVELS = [
    ("stranger", "陌生人", 0, 0, -14),
    ("nodding", "點頭之交", 1, 3, -14),
    ("acquaint", "熟人", 2, 6, 10),
    ("friend", "朋友", 3, 10, 25),
    ("close", "知交", 4, 15, 40),
    ("sworn", "自己人", 6, 24, 60),
]
# 往下走：只看態度（或心裡記著你的帳）。(層次, key, 叫法, 態度到多少以下)
COLD_LEVELS = [(-1, "distant", "疏遠", -15), (-2, "grudge", "記仇", -40), (-3, "hostile", "敵視", -70)]
GRUDGE_BLAME = 30   # 心裡記著你一筆帳（blame）到這個份上，至少是「記仇」

# 每一階解鎖的事（用「有效層次」比：融入越深，同樣的交情做得到的事越多）
ABILITY_LEVEL = {
    "seek_help": 2,   # 遇上難處會來找你
    "credit": 3,      # 肯讓你賒帳／先欠著
    "invite": 3,      # 請你到家裡吃飯
    "secret": 4,      # 肯跟你說私底下的事（secret 等級的消息）
    "vouch": 5,       # 你被官府找上時，肯出面替你作保
}
CREDIT = {3: 15, 4: 30, 5: 60}   # 有效層次 → 肯讓你先欠著多少文

# 交情第一次升到這一階時，對方會說出口的話（玩家就是這樣知道「他肯為你做什麼」的）
UNLOCK_LINES = {
    3: ["{n}拍拍你的肩：「往後手頭緊，跟我說一聲，先欠著也不打緊。改天來家裡吃頓飯。」",
        "{n}擺擺手：「咱們不是外人了，缺什麼先拿去，錢以後再說。哪天得空，上我那兒吃飯。」"],
    4: ["{n}左右看了看，壓低聲音：「有些話，我只跟你說。」",
        "{n}難得掏心：「鎮上的事，你想知道什麼，問我就是了。」"],
    5: ["{n}看著你，一字一句：「往後誰要為難你，先來問過我。」",
        "{n}重重地拍了下你的背：「你的事，就是我的事。」"],
}


# 光聊天聊不成知交：這兩階還要有幾天真的一起經歷過事（幫過忙、出過手、看過病、到家裡吃過飯……；
# 每個人每天最多算一次，見 SHARED_KINDS／SHARED_PEND）
SHARED_NEED = {4: 2, 5: 4}
SHARED_KINDS = {"give", "lend", "give_med", "work", "pay_for", "bail", "bribe_release", "train", "diagnose", "cure"}
SHARED_PEND = {"pend:stop", "pend:pay", "pend:talk", "pend:shout", "pend:give", "pend:lend", "pend:partial",
               "pend:comfort", "pend:accept"}


def level_from(talks: int, days: int, op: int, shared: int = 0) -> int:
    for lv, _, _, floor in reversed(COLD_LEVELS):
        if op <= floor:
            return lv
    best = 0
    for i, (_, _, d, t, o) in enumerate(LEVELS):
        if days >= d and talks >= t and op >= o and shared >= SHARED_NEED.get(i, 0):
            best = i
    return best


def shared_targets(w, action_id: str, partner: str | None) -> set[str]:
    """這一步算不算跟誰「一起經歷了一件事」（在動作執行前呼叫：要讀分岔裡誰是受了你幫助的人）。"""
    kind, _, arg = action_id.partition(":")
    if kind == "pend":
        if action_id not in SHARED_PEND or not w.pending:
            return set()
        pd = w.pending
        return {pd[k] for k in ("victim", "who", "host") if isinstance(pd.get(k), str) and pd[k] in w.npcs}
    if kind in ("diagnose", "cure"):
        return {arg} if arg in w.npcs else set()
    if kind in SHARED_KINDS and partner:
        return {partner}
    return set()


def level_name(lv: int) -> str:
    if lv < 0:
        return next(name for l, _, name, _ in COLD_LEVELS if l == lv)
    return LEVELS[lv][1]


def history(w, nid: str) -> tuple[int, int, int]:
    a = rapport.acquaint(w.player).get(nid)
    return (a["talks"], a["days"], len(a.get("shared", []))) if a else (0, 0, 0)


def level(w, nid: str) -> int:
    """NPC 這一側的交情（NPC 的決定都讀這個）：共同的來往紀錄＋他心裡對你的態度。"""
    if nid not in w.npcs:
        return 0
    talks, days, shared = history(w, nid)
    lv = level_from(talks, days, w.opinion(nid, "player"), shared)
    if w.npcs[nid]["blame"].get("player", 0) >= GRUDGE_BLAME:
        lv = min(lv, -2)
    return lv


def effective(w, nid: str) -> int:
    lv = level(w, nid)
    if lv < 2:
        return lv
    return lv + STAGE_BONUS[stage(w)]


def can(w, nid: str, ability: str) -> bool:
    n = w.npcs.get(nid)
    if not n or n["status"] not in ("normal", "jailed"):
        return False
    return effective(w, nid) >= ABILITY_LEVEL[ability]


def credit_limit(w, nid: str) -> int:
    """這個人肯讓你先欠著多少文（給賒帳之類的系統查）。有效層次不到「朋友」是 0；
    欠他的錢過期沒還是 0；在別人那裡賴過帳減半；已經欠他的從額度裡扣。"""
    if not can(w, nid, "credit") or w.npcs[nid]["status"] != "normal":
        return 0
    base = CREDIT[min(5, effective(w, nid))]
    mine = w.open_loans(borrower="player")
    if any(ln["lender"] == nid and ln["due_day"] < w.day for ln in mine):
        return 0
    if any(ln["due_day"] < w.day for ln in mine):
        base //= 2
    base -= sum(ln["due_amount"] for ln in mine if ln["lender"] == nid)
    return max(0, base)


def will_extend_credit(w, nid: str, amount: int) -> bool:
    return amount > 0 and amount <= credit_limit(w, nid)


# ---------------------------------------------------------------- 融入
STAGES = [("outsider", "外地人"), ("lodger", "住客"), ("familiar", "熟面孔"), ("local", "鎮上人")]
STAGE_BONUS = [0, 0, 1, 2]
HELP_TYPES = {"rescue", "persuade", "debt_paid_by", "help_money", "medicine", "loan"}
# 各階的門檻：(至少住了幾天, 至少幾個熟人, 至少幾個朋友, 分數至少多少)
STAGE_GATES = [(0, 0, 0, 0), (2, 0, 0, 3), (5, 3, 0, 18), (10, 5, 3, 38)]
LOCAL_HELPS = 1   # 成為「鎮上人」之前，至少要真的幫過一個人
SHORT_BG = {"scholar": "書生", "escort": "鏢師", "peddler": "貨郎", "herbalist": "郎中", "heir": "少爺", "drifter": "流浪漢"}
CALLED = ["那個外地人", "那個新來的", "那個{bg}", "鎮上那個{bg}"]
STAGE_NEWS = {
    1: ["住了幾天，市集的攤販已經不再把你當成過路的客人了。"],
    2: ["走在街上，開始有人隔著老遠跟你點頭，叫得出你是那個{bg}。"],
    3: ["不知從哪天起，街坊說起你，用的是「咱們鎮上的」。"],
    -1: ["這幾天，街坊看你的眼神多了幾分提防。"],
}
GREET = {
    2: ["「又見面了。」", "「是你啊，今天又出來轉轉？」", "「喲，{bg}來啦。」"],
    3: ["「自家人，客氣什麼。」", "「喲，咱們鎮上的{bg}來了。」", "「來來，坐。」"],
}


def standing(p: dict) -> dict:
    return p.setdefault("standing", {"stage": 0, "since": None, "invites": 0, "invited": {}, "pleas": {}})


def stage(w) -> int:
    return (w.player.get("standing") or {}).get("stage", 0)   # 只讀：看一眼畫面不該改到存檔


def standing_inputs(w) -> dict:
    p = w.player
    days = max(0, w.display_day(w.day)) if p.get("arrived", True) else 0
    deeds = [w.facts[f] for f in p["deeds"] if f in w.facts]
    helps = sum(1 for f in deeds if f["type"] in HELP_TYPES and (f["roles"].get("giver") == "player" or f["roles"].get("helper") == "player"
                                                                    or f["roles"].get("payer") == "player" or f["roles"].get("lender") == "player"))
    caught = sum(1 for f in deeds if f["type"] == "caught_stealing")
    caught += sum(1 for f in w.facts_known("player") if f["type"] == "arrest" and f["roles"].get("suspect") == "player")
    overdue = sum(1 for ln in w.open_loans(borrower="player") if ln["due_day"] < w.day)
    levels = [level(w, nid) for nid in p["met"] if nid in w.npcs and w.npcs[nid]["status"] in ("normal", "jailed")]
    people = sum(1 for lv in levels if lv >= 2)
    friends = sum(1 for lv in levels if lv >= 3)
    invites = (p.get("standing") or {}).get("invites", 0)
    score = (min(days, 14) + 3 * min(helps, 6) + 3 * min(invites, 4) + 2 * min(people, 8) + 2 * min(friends, 6)
             - 6 * overdue - 8 * caught)
    return {"days": days, "helps": helps, "invites": invites, "people": people, "friends": friends,
            "overdue": overdue, "caught": caught, "score": score}


def stage_from(x: dict) -> int:
    best = 0
    for i, (d, ppl, fr, sc) in enumerate(STAGE_GATES):
        if x["days"] >= d and x["people"] >= ppl and x["friends"] >= fr and x["score"] >= sc:
            best = i
    if best == 3 and (x["overdue"] or x["caught"] or x["helps"] < LOCAL_HELPS):
        best = 2
    return best


def update_standing(w, announce: bool = True):
    """一天結算一次（清晨）。階段變了就在故事裡寫一句——玩家是從別人怎麼待他感覺到的。"""
    p = w.player
    if not p.get("arrived", True) or p.get("location") is None:
        return
    st = standing(p)
    new = stage_from(standing_inputs(w))
    old = st["stage"]
    if new == old:
        return
    st["stage"] = new
    st["since"] = w.day
    st.setdefault("history", []).append({"day": w.day, "stage": new})
    del st["history"][:-10]
    if announce:
        pool = STAGE_NEWS[new] if new > old else STAGE_NEWS[-1]
        sim.beat(w, "standing", speech.pick(w, "_standing", pool).format(bg=SHORT_BG.get(p["background"], "外地人")))


def player_called(w) -> str:
    """NPC 跟別人說起玩家時的叫法。"""
    p = w.player
    return CALLED[stage(w)].format(bg=SHORT_BG.get(p.get("background"), "外地人"))


def greeting(w, nid: str) -> str | None:
    """熟面孔以後，鎮上的人打招呼的方式不一樣了。回傳一句台詞（含引號）或 None（用原本的招呼）。"""
    s = stage(w)
    if s < 2 or level(w, nid) < 1 or not speech.chance(w, f"_greet:{nid}", 50):
        return None
    return speech.pick(w, nid, GREET[s]).format(bg=SHORT_BG.get(w.player["background"], "外地人"))


def private_trust(w, teller: str, listener: str) -> int:
    """私事（private）要多少交情才肯說：融入越深，門檻越低。"""
    if listener != "player":
        return 15
    return 15 - 5 * stage(w)


def shown_view(w) -> dict:
    st = w.player.get("standing") or {"stage": 0}
    s = st["stage"]
    return {"stage": STAGES[s][1],
            "since": w.display_day(st["since"]) if st.get("since") is not None else None}


# ---------------------------------------------------------------- 人物頁：玩家感覺到的層次
WHY = {
    "chat": "跟你聊了一陣", "ask_self": "你問起對方的近況", "ask_news": "跟你聊起鎮上的事", "ask_about": "你跟對方打聽事情",
    "tell": "你跟對方說了些事", "give": "你送了錢", "lend": "你借錢給對方", "give_med": "你送了藥", "collect": "你上門要債",
    "work": "你幫忙幹活", "diagnose": "你替對方看病", "cure": "你替對方治病", "shoptalk": "你們聊起同一行的事",
    "pay_for": "你替人還了債", "accuse": "你在捕頭面前指認", "talk": "你上前打了招呼",
    "pend:stop": "你出手攔架", "pend:pay": "你掏錢替人還債", "pend:talk": "你出面勸架", "pend:watch": "你袖手旁觀",
    "pend:shout": "你當場喊破", "pend:silent": "你裝作沒看見",
    "pend:give": "你出錢幫了忙", "pend:lend": "你借錢幫了忙", "pend:partial": "你把身上的錢都給了", "pend:refuse": "你沒幫這個忙", "pend:comfort": "你陪對方說了會兒話",
    "pend:accept": "你到對方家裡吃了頓飯", "pend:decline": "你婉謝了邀請",
}


def why_of(action_id: str) -> str | None:
    kind, _, arg = action_id.partition(":")
    if kind == "pend":
        return WHY.get(action_id)
    return WHY.get(kind)


def involved_in(pd: dict | None) -> set[str]:
    if not pd:
        return set()
    keys = ("attacker", "victim", "thief", "who", "host", "collector")
    return {pd[k] for k in keys if isinstance(pd.get(k), str) and pd[k] != "player"}


# ---------------------------------------------------------------- 熟人出事：找上你、鬧到你眼前
PUBLIC_PLACES = {"street", "market", "tavern", "inn", "gate", "temple", "dock", "pharmacy"}
SEEK_PCT = {2: 10, 3: 15, 4: 20, 5: 25}     # 每個時辰，有難處的熟人來找你的機率（%）
SEEK_LUCK_BONUS = 6                        # 這個人最近接連倒楣（風聲起了）再加
DRAW_PCT = {2: 10, 3: 16, 4: 22, 5: 28}    # 熟人跟人起衝突／被上門討債時，剛好鬧在你眼前的機率（%）
DRAW_SIGNAL_BONUS = 25                     # 你已經聽過這件事的風聲，再加
DRAW_CAP = 40
INVITE_PCT = 30                            # 午後、傍晚，夠交情的人在你身邊時，開口請你去家裡吃飯的機率（%）
INVITE_GAP = 5                             # 同一個人多久才會再請一次（天）
SIGNAL_OVERHEAR_PCT = 20                   # 在人多的地方聽見旁人議論的機率（%）
SIGNAL_TELL_PCT = 30                       # 身邊認識你的人聽過風聲、你還不知道時，跟你說的機率（%）
LOG_KEEP = 400


def arc_log(w) -> list:
    return w.flags.setdefault("_arc_log", [])


def log(w, **entry):
    lg = arc_log(w)
    lg.append({"day": w.day, "period": w.period, **entry})
    del lg[:-LOG_KEEP]


def player_reachable(w) -> bool:
    p = w.player
    return (p.get("arrived", True) and p.get("location") in PUBLIC_PLACES and not w.pending
            and p.get("jailed_until", 0) < w.day and w.period != 5)


def draw_here(w, subjects, kind: str) -> bool:
    """subjects 之間（或身上）要出事了、而玩家不在那裡：依你跟當事人的交情與你聽過的風聲，擲骰決定會不會剛好鬧在你眼前。
    中了就把當事人移到玩家身邊（事情本身照原本的規則發生）。"""
    if not player_reachable(w):
        return False
    loc = w.player["location"]
    subs = [s for s in subjects if s in w.npcs]
    if not subs or all(w.npcs[s]["location"] == loc for s in subs):
        return False
    pct = max(DRAW_PCT.get(min(5, level(w, s)), 0) for s in subs)
    signal = signal_known(w, subs)
    if signal:
        pct += DRAW_SIGNAL_BONUS
    if pct <= 0:
        return False
    pct = min(DRAW_CAP, pct)
    hit = w.roll(pct, lo=0, hi=DRAW_CAP)
    log(w, kind="draw", what=kind, who=list(subs), pct=pct, signal=signal, hit=hit, place=loc)
    if hit:
        for s in subs:
            w.npcs[s]["location"] = loc
        w.bump("drawn_to_player")
    return hit


# 熟人出了什麼事，會來找你說（自己是受害的一方、自己也知道這件事）。值：(他的角色, 想借多少)
TROUBLE = {
    "theft_report": ("victim", "amount"), "debt_warning": ("debtor", 0), "debt_threat": ("debtor", 0),
    "debt_beating": ("victim", 15), "fight": ("victim", 15), "property_seized": ("debtor", 20), "fired": ("who", 15),
    "evicted": ("tenant", 20), "gamble_loss": ("who", "amount"), "ill": ("who", 30),
}
TROUBLE_DAYS = 3      # 出事後幾天內還會想找人說
TROUBLE_OPEN = {
    "theft_report": "我的錢……被人摸走了，到現在還不知道是誰",
    "debt_warning": "錢三爺那邊的人找上門了，那筆錢……",
    "debt_threat": "收帳的當街堵我，再拿不出錢，下回就不是說說而已了",
    "debt_beating": "前兩天挨了一頓打，到現在還直不起腰",
    "fight": "跟人打了一架，吃了虧",
    "property_seized": "吃飯的傢伙都讓人收走抵債了",
    "fired": "活兒沒了，往後不知道怎麼過",
    "evicted": "鋪位讓人收回去了",
    "gamble_loss": "我……又輸了，輸得精光",
    "ill": "家裡有人病倒了，抓藥的錢還沒著落",
}


def need_amount(w, nid: str) -> tuple[dict, int] | None:
    nd = sim.unmet_need(w.npcs[nid])
    if not nd:
        return None
    return nd, max(5, nd["amount"] - w.npcs[nid]["money"])


def trouble_of(w, nid: str) -> tuple[str, str, int] | None:
    """這個人最近出的事（他自己知道、還沒跟你開過口的）：(事實 id, 類型, 想借多少；0＝只是想找人說說)。
    有實際的難處（sim.unmet_need）時，以難處為準。"""
    n = w.npcs[nid]
    st = standing(w.player)
    done = st["pleas"].get(nid)
    got = need_amount(w, nid)
    if got:
        nd, amount = got
        fid = n.get("need_fact", {}).get(f"need:{nd['type']}")
        if fid and fid != done:
            return fid, "need:" + nd["type"], amount
    for fid in reversed(list(n["knows"])):
        f = w.facts.get(fid)
        if not f or not f["truth"] or f["day"] < w.day - TROUBLE_DAYS:
            continue
        spec = TROUBLE.get(f["type"])
        if not spec:
            continue
        role, ask = spec
        subject = f["roles"].get(role)
        if f["type"] == "ill" and subject != nid and subject not in w.family_of(nid):
            continue
        if f["type"] != "ill" and subject != nid:
            continue
        if fid == done or fid in st.setdefault("plea_seen", {}).get(nid, []):
            return None
        amount = f["data"].get("amount", 15) if ask == "amount" else ask
        if n["money"] >= 60:
            amount = 0     # 手頭不緊的人，只是想找人說說
        return fid, f["type"], min(40, int(amount))
    return None


def seek_player(w):
    """熟人遇上難處或剛出了事，自己來找你。一個時辰最多一個人。"""
    if not player_reachable(w):
        return
    st = standing(w.player)
    loc = w.player["location"]
    cands = []
    for nid in w.player["met"]:
        n = w.npcs.get(nid)
        if not n or n["status"] != "normal" or n.get("bedridden") or nid in ("zhao", "xiaoli"):
            continue
        if not can(w, nid, "seek_help"):
            continue
        tr = trouble_of(w, nid)
        if not tr:
            continue
        pct = SEEK_PCT[min(5, effective(w, nid))] + (SEEK_LUCK_BONUS if arc_heat(w, f"luck:{nid}") else 0)
        cands.append((nid, tr, pct))
    for nid, (fid, what, amount), pct in cands:
        hit = w.roll(pct, lo=0, hi=50)
        log(w, kind="seek", who=[nid], what=what, pct=pct, hit=hit, place=loc)
        if not hit:
            continue
        st["pleas"][nid] = fid
        seen = st.setdefault("plea_seen", {}).setdefault(nid, [])
        seen.append(fid)
        del seen[:-10]
        w.npcs[nid]["location"] = loc
        w.learn("player", fid, nid)
        w.pending = {"kind": "plea", "who": nid, "what": what, "amount": amount, "fact": fid, "place": loc}
        from .content import text as T

        if what.startswith("need:"):
            opening = T.NEED_TEXT[what[5:]]
        else:
            opening = TROUBLE_OPEN[what]
        ask = f"能不能先借我{amount}文？" if amount else "也不知道該跟誰說。"
        sim.beat(w, "approach", f"{w.name(nid)}找到你，猶豫了好一會兒才開口：「{opening}……{ask}」", fid)
        w.bump("plea")
        return


def maybe_invite(w):
    """午後或傍晚，夠交情的人剛好在你身邊，可能請你到家裡吃頓便飯。"""
    if not player_reachable(w) or w.period not in (2, 3):
        return
    st = standing(w.player)
    for nid in sorted(w.present_npcs(w.player["location"])):
        n = w.npcs[nid]
        if nid not in w.player["met"] or n.get("bedridden") or n.get("grief_until", 0) >= w.day:
            continue
        if n.get("home") not in LOCATIONS or n.get("traveler") or not can(w, nid, "invite"):
            continue
        last = st["invited"].get(nid)
        if last is not None and w.day - last < INVITE_GAP:
            continue
        hit = w.roll(INVITE_PCT, lo=0, hi=50)
        log(w, kind="invite", who=[nid], pct=INVITE_PCT, hit=hit, place=w.player["location"])
        if hit:
            st["invited"][nid] = w.day
            w.pending = {"kind": "invite", "host": nid, "place": w.player["location"]}
            sim.beat(w, "approach", f"{w.name(nid)}叫住你：「晚上到我那兒吃頓便飯吧，粗茶淡飯，別嫌棄。」")
            return


def period_hook(w):
    """每個時辰 NPC 行動之後跑一次。"""
    if w.pending or not w.player.get("arrived", True) or w.player.get("location") is None:
        return
    tell_signal(w)
    stir_feud(w)
    if w.pending:
        return
    seek_player(w)
    if not w.pending:
        maybe_invite(w)


# ---------------------------------------------------------------- 介入選項與結算（player.pending_actions／resolve_pending 呼叫）
def pending_actions(w, pd: dict, act_) -> list[dict]:
    p = w.player
    out = []
    if pd["kind"] == "plea":
        nid, amt = pd["who"], pd["amount"]
        if amt and p["money"] >= amt:
            out.append(act_("pend:give", f"給{w.name(nid)}{amt}文，不用還了", "pending"))
            out.append(act_("pend:lend", f"借{w.name(nid)}{amt}文（約定七天後還）", "pending"))
        elif p["money"] > 0 and amt:
            out.append(act_("pend:partial", f"把身上的{p['money']}文都給{w.name(nid)}", "pending"))
        out.append(act_("pend:comfort", f"陪{w.name(nid)}坐一會兒，聽聽是怎麼回事", "pending"))
        out.append(act_("pend:refuse", "說自己還有事，先走了" if not amt else "說自己也幫不上忙", "pending"))
    elif pd["kind"] == "invite":
        out.append(act_("pend:accept", f"跟{w.name(pd['host'])}回家吃飯", "pending"))
        out.append(act_("pend:decline", "婉謝，改天吧", "pending"))
    return out


def resolve(w, pd: dict, choice: str) -> bool:
    if pd["kind"] == "plea":
        resolve_plea(w, pd, choice)
        return True
    if pd["kind"] == "invite":
        resolve_invite(w, pd, choice)
        return True
    return False


def resolve_plea(w, pd: dict, choice: str):
    from .player import deed

    nid, amt = pd["who"], pd["amount"]
    n = w.npcs[nid]
    lv = level(w, nid)
    if choice == "partial":
        amt = w.money("player")
        choice = "give"
    if choice in ("give", "lend") and w.money("player") >= amt > 0:
        got = w.transfer("player", nid, amt)
        if choice == "give":
            fid = w.add_fact("help_money", {"giver": "player", "receiver": nid}, place=pd["place"], data={"amount": got},
                             secrecy="private", importance=3, causes=[pd["fact"]], known_by=[nid],
                             witnesses=sim.witnesses_at(w, pd["place"], exclude=(nid, "player"), notice_pct=30))
            w.adjust_opinion(nid, "player", 12)
            sim.beat(w, "action", f"你把{got}文塞進{w.name(nid)}手裡。{w.name(nid)}攥著錢，眼眶有點紅：「這份情，我記著。」", fid)
        else:
            fid = w.add_fact("loan", {"lender": "player", "borrower": nid}, place=pd["place"],
                             data={"amount": got, "due": w.day + 7}, secrecy="private", importance=2, causes=[pd["fact"]],
                             known_by=[nid])
            w.add_loan("player", nid, got, 7, 0, fact_id=fid)
            w.adjust_opinion(nid, "player", 8)
            sim.beat(w, "action", f"你數了{got}文借給{w.name(nid)}。「七天，七天之內一定還你。」", fid)
        deed(w, fid)
        w.stress(nid, -12)
    elif choice == "comfort":
        w.adjust_opinion(nid, "player", 4)
        w.stress(nid, -8)
        rapport.note_exchange(w, nid)
        sim.beat(w, "action", f"你陪{w.name(nid)}找了個地方坐下，聽{w.name(nid)}把憋著的話一句一句說完。末了，{w.name(nid)}長長吐了口氣：「說出來，心裡好受多了。」")
        sim.advance(w, 3)
    else:
        w.adjust_opinion(nid, "player", -(2 + max(0, lv - 2)))
        w.stress(nid, 5)
        if amt:
            sim.beat(w, "action", f"你搖搖頭，說自己也手頭緊。{w.name(nid)}勉強笑了笑：「沒事，我再想想別的辦法。」說完就走了。")
        else:
            sim.beat(w, "action", f"你說自己還有事。{w.name(nid)}愣了一下：「喔……那你忙。」")
        n["location"] = sim.npc_location(w, n, w.period) or n["location"]


MEAL_HEAL = 8


def resolve_invite(w, pd: dict, choice: str):
    host = pd["host"]
    n = w.npcs[host]
    if choice != "accept":
        w.adjust_opinion(host, "player", -1)
        sim.beat(w, "action", f"你婉謝了。{w.name(host)}也不勉強：「那改天。」")
        return
    p = w.player
    p["talking_to"] = None
    p["location"] = n["home"]
    n["location"] = n["home"]
    fam = [f for f in w.family_of(host) if w.npcs[f]["status"] == "normal"]
    fid = w.add_fact("invited", {"host": host, "guest": "player"}, place=n["home"], secrecy="private", importance=2,
                     known_by=[host] + fam + ["player"])
    standing(p)["invites"] += 1
    p["hungry_days"] = 0
    w.heal("player", MEAL_HEAL)
    w.adjust_opinion(host, "player", 6)
    for f in fam:
        w.adjust_opinion(f, "player", 4)
    w.bump("invited")
    sim.beat(w, "action", f"你跟著{w.name(host)}回了家。桌上幾樣家常菜，一壺溫酒，邊吃邊聊到天色暗了下來。", fid)
    rapport.note_exchange(w, host)
    sim.advance(w, 4)


# ---------------------------------------------------------------- 官府找上你：有沒有人肯出面作保
VOUCH_BASE = 30


def find_voucher(w) -> str | None:
    """你要被抓走時，在場或聽得到消息的人裡，肯為你作保的人（交情夠、自己不是官差）。擲骰決定他敢不敢、捕頭買不買帳。"""
    cands = []
    for nid in w.player["met"]:
        n = w.npcs.get(nid)
        if not n or n["status"] != "normal" or nid in ("zhao", "xiaoli") or not can(w, nid, "vouch"):
            continue
        pct = VOUCH_BASE + n["traits"]["honesty"] * 3 + n["traits"]["courage"] * 2 + w.opinion("zhao", nid) / 2
        cands.append((effective(w, nid), nid, max(0, min(85, pct))))
    for _, nid, pct in sorted(cands, reverse=True):
        hit = w.roll(pct, lo=0, hi=85)
        log(w, kind="vouch", who=[nid], pct=pct, hit=hit)
        if hit:
            return nid
    return None


# ---------------------------------------------------------------- 風聲：事情鬧大之前
LUCK_DAYS = 5
LUCK_ROLES = {"theft_report": "victim", "debt_threat": "debtor", "debt_beating": "victim", "fight": "victim",
              "accusation": "accused", "evicted": "tenant", "fired": "who", "rent_unpaid": "tenant", "ill": "who",
              "property_seized": "debtor", "arrest": "suspect", "debt_warning": "debtor", "gamble_loss": "who"}
LUCK_WARM = 8          # 最近幾天的倒楣事，依輕重加起來到這個份上就起風聲
FEUD_WARM = 55         # 兩個人之間的怨氣（記恨＋成見）到這個份上就起風聲
SECRET_WARM = 4        # 一件私底下的事，知道的人（不含當事人）到這麼多就起風聲
SIGNAL_KNOWERS = 4


def arcs(w) -> dict:
    return w.flags.setdefault("_arcs", {})


def arc_heat(w, key: str) -> int:
    a = arcs(w).get(key)
    return a["heat"] if a and a.get("open") else 0


def _feud_heat(w, a: str, b: str) -> int:
    na, nb = w.npcs[a], w.npcs[b]
    grudge = max(na["blame"].get(b, 0), nb["blame"].get(a, 0))
    if grudge <= 0:      # 光是看不順眼不算升溫：要有一筆記在心上的帳
        return 0
    sour = max(0, -w.opinion(a, b) - 40) + max(0, -w.opinion(b, a) - 40)
    return grudge + sour // 4


def measure(w) -> dict[str, dict]:
    """此刻鎮上的壓力（只讀世界，不擲骰）。"""
    out = {}
    alive = {i for i, n in w.npcs.items() if n["status"] == "normal"}
    luck: dict[str, list[str]] = {}
    for fid in reversed(w.event_log):
        f = w.facts[fid]
        if f["day"] < w.day - LUCK_DAYS:
            break
        role = LUCK_ROLES.get(f["type"])
        who = f["roles"].get(role) if role else None
        if who in alive:
            luck.setdefault(who, []).append(fid)
    for who, fids in luck.items():
        heat = sum(w.facts[f]["importance"] for f in fids)
        if len(fids) >= 2:
            out[f"luck:{who}"] = {"kind": "luck", "who": [who], "heat": heat, "facts": sorted(fids, key=lambda x: int(x[1:]))}
    seen = set()
    for a in sorted(alive):
        n = w.npcs[a]
        others = set(n["blame"])
        for b in sorted(others):
            if b not in alive or b == a:
                continue
            pair = tuple(sorted((a, b)))
            if pair in seen:
                continue
            seen.add(pair)
            heat = _feud_heat(w, *pair)
            src = [x for x in (n.get("blame_src", {}).get(b), w.npcs[b].get("blame_src", {}).get(a)) if x in w.facts]
            out[f"feud:{pair[0]}:{pair[1]}"] = {"kind": "feud", "who": list(pair), "heat": heat, "facts": src}
    for fid in reversed(w.event_log):
        f = w.facts[fid]
        if f["day"] < w.day - 10:
            break
        if f["secrecy"] != "secret" or f["importance"] < 3:
            continue
        roles = set(f["roles"].values())
        subject = w.culprit_of(f) or next(iter(sorted(r for r in roles if r in alive)), None)
        if subject not in alive:
            continue
        knowers = [i for i in alive if fid in w.npcs[i]["knows"] and i not in roles]
        out[f"secret:{fid}"] = {"kind": "secret", "who": [subject], "heat": len(knowers), "facts": [fid]}
    return out


def warm_enough(kind: str, heat: int) -> bool:
    return heat >= {"luck": LUCK_WARM, "feud": FEUD_WARM, "secret": SECRET_WARM}[kind]


def _signal_knowers(w, arc: dict) -> list[str]:
    who = set(arc["who"])
    facts = set(arc["facts"])
    out = []
    for nid in sorted(w.npcs):
        n = w.npcs[nid]
        if nid in who or n["status"] != "normal":
            continue
        if any(f in n["knows"] for f in facts):
            out.append(nid)
    if not out:   # 恩怨沒有一件說得出口的事：最清楚的是兩邊的家人
        out = [f for x in arc["who"] for f in w.family_of(x) if f not in who and w.npcs[f]["status"] == "normal"]
    # 最愛說閒話的人最先嚷嚷開
    out.sort(key=lambda i: (-w.npcs[i]["traits"]["gossip"], i))
    return out[:SIGNAL_KNOWERS]


def update_arcs(w):
    """每天清晨：量一次壓力，過了門檻的長出一條「風聲」事實，交給知情的街坊去傳。沒有擲骰。"""
    now = measure(w)   # 玩家還沒到也照樣量：風聲是鎮上自己的事
    book = arcs(w)
    for key, arc in book.items():
        if arc.get("open") and key not in now:
            arc["open"] = False
            arc["closed_day"] = w.day
    for key, m in now.items():
        arc = book.get(key)
        if arc is None or not arc.get("open"):
            if not warm_enough(m["kind"], m["heat"]):
                continue
            arc = book[key] = {"kind": m["kind"], "who": m["who"], "since": w.day, "open": True,
                               "heat": m["heat"], "signal": None, "bursts": []}
        arc["heat"] = m["heat"]
        arc["facts"] = m["facts"][-6:]
        if arc["signal"] is None and warm_enough(m["kind"], m["heat"]):
            knowers = _signal_knowers(w, arc)
            if not knowers:
                continue
            roles = {"who": m["who"][0]} if m["kind"] != "feud" else {"a": m["who"][0], "b": m["who"][1]}
            fid = w.add_fact("tension", roles, data={"arc": m["kind"]}, secrecy="public", importance=2,
                             causes=arc["facts"][-2:], known_by=knowers, log=False)
            arc["signal"] = fid
            w.bump("arc_signal")
            log(w, kind="signal", what=m["kind"], who=m["who"], fact=fid, knowers=knowers)
    # 太久沒動靜、已經關掉的弧線不用一直留著
    for key in [k for k, a in book.items() if not a.get("open") and w.day - a.get("closed_day", w.day) > 20]:
        del book[key]


def arcs_of(w, subjects) -> list[tuple[str, dict]]:
    subs = set(subjects)
    out = []
    for key, a in arcs(w).items():
        if not a.get("open"):
            continue
        if a["kind"] == "feud" and set(a["who"]) <= subs:
            out.append((key, a))
        elif a["kind"] != "feud" and subs & set(a["who"]):
            out.append((key, a))
    return out


def signal_known(w, subjects) -> bool:
    return any(a.get("signal") in w.player["knows"] for _, a in arcs_of(w, subjects))


def note_burst(w, subjects, kind: str, place: str | None):
    """一條弧線上真的出事了（打起來、被上門討債）：記下玩家在不在場、事前有沒有聽過風聲。"""
    present = bool(place) and sim.player_here(w, place)
    for key, a in arcs_of(w, subjects):
        a["bursts"].append({"day": w.day, "what": kind, "place": place, "present": present,
                            "signal_known": a.get("signal") in w.player["knows"]})
        del a["bursts"][:-5]
        log(w, kind="burst", arc=key, what=kind, who=list(subjects), present=present,
            signal_known=a.get("signal") in w.player["knows"])


def tell_signal(w):
    """某件事的風聲跟你認識的人有關、你還不知道：身邊認識你的人可能湊過來跟你說；
    在人多的地方，也可能聽見旁人在議論（街坊議論升溫）。"""
    if not player_reachable(w):
        return
    p = w.player
    loc = p["location"]
    here = [nid for nid in w.present_npcs(loc) if not w.npcs[nid].get("bedridden")]
    if not here:
        return
    social = LOCATIONS[loc].get("social")
    for key, a in sorted(arcs(w).items()):
        fid = a.get("signal")
        if not a.get("open") or not fid or fid in p["knows"] or not any(x in p["met"] for x in a["who"]):
            continue
        tellers = [nid for nid in here if fid in w.npcs[nid]["knows"] and nid not in a["who"]]
        friends = [nid for nid in tellers if nid in p["met"] and level(w, nid) >= 1]
        if friends:
            nid, pct, how = friends[0], SIGNAL_TELL_PCT, "tell"
        elif tellers and social:
            nid, pct, how = tellers[0], SIGNAL_OVERHEAR_PCT, "overhear"
        else:
            continue
        hit = w.roll(pct, lo=0, hi=50)
        log(w, kind="tell_signal", arc=key, who=[nid], how=how, pct=pct, hit=hit)
        if hit:
            w.learn("player", fid, nid)
            line = speech.spoken(w, w.facts[fid], speaker=nid, owner=nid)
            if how == "tell":
                sim.beat(w, "news", f"{w.name(nid)}湊到你身邊，壓低了聲音：「{line}。」", fid)
            else:
                who = w.name(nid) if nid in p["met"] else w.npcs[nid]["role"]
                sim.beat(w, "news", f"旁邊的{who}正跟人說著：「{line}。」", fid)
            return


MEET_PCT = 15   # 你聽過兩人鬧僵的風聲、其中一人在你身邊：另一個人剛好也走過來的機率（%）


def stir_feud(w):
    """輕推：恩怨正在升溫、你也聽過風聲，其中一方就在你身邊——另一方可能剛好也來了。
    碰了面會不會動手，照原本的規則（behaviors.w_fight：要有記恨、脾氣、打得過）決定；不夠格就只是擦身而過。"""
    if not player_reachable(w):
        return
    from . import behaviors

    p = w.player
    loc = p["location"]
    here = set(w.present_npcs(loc))
    for key, a in sorted(arcs(w).items()):
        if a["kind"] != "feud" or not a.get("open") or a.get("signal") not in p["knows"]:
            continue
        x, y = a["who"]
        if (x in here) == (y in here):
            continue
        other = y if x in here else x
        o = w.npcs[other]
        if not w.free(other) or o.get("bedridden") or o["health"] < 60:
            continue
        hit = w.roll(MEET_PCT, lo=0, hi=50)
        log(w, kind="meet", arc=key, who=[x, y], pct=MEET_PCT, hit=hit, place=loc)
        if not hit:
            continue
        o["location"] = loc
        for nid in (x, y):
            n = w.npcs[nid]
            if behaviors.w_fight(w, n) > 0 and behaviors.fight_target(w, n)[0] in (x, y):
                behaviors.r_fight(w, n)
                break
        return


def day_start(w):
    update_arcs(w)
    update_standing(w)
