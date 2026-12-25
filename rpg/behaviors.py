"""NPC 自主行為庫（白盒權重表）。

每個時辰，每個在鎮上的 NPC 有一定機率「做點什麼」。候選行為各自有：
  weight(w, n) -> float   這個人此刻有多想做這件事（性格 × 處境 × 地點）
  run(w, n)               規則決定結果、產生事實、改變世界
LLM 完全不參與這一層。
"""

from __future__ import annotations

from . import office
from . import care, limits, mind, sanction, sim, speech, stance, tide, views
from .content.locations import LOCATIONS, NIGHT_PERIODS
from .world import TICKS_PER_PERIOD

ACT_CHANCE = 0.33

# 違規或冒險的行為（2026-12-20 Cody：行為表也照分類，改走擲骰入口，照「一局 30 天裡多常」倒算每次的機率）。
# 這個人此刻有多想做（下面的權重表，性子 × 處境 × 地點）換成「照這樣下去，30 天裡至少做一次的機率」：
#   照這個人此刻的處境，一直這樣下去 30 天裡大約會做「權重 × RISK_RATE」次；
#   每個出手的時辰的機率＝1 − e^(−30 天的次數 ÷ ACT_TICKS_30)（違規冒險那一類，最高 60%）。
# 走投無路的時候權重高，幾個時辰內就可能出手；處境一變權重就掉下來，所以實際 30 天的次數遠比這個少。
# 係數照「鎮上 30 天的次數跟改前差不多」調（90 局實測：偷 5.7→5.8 次、打架 1.1→1.2 次）；要讓偷竊、打架更少見，調小係數就好。
RISK_BEHAVIORS = ("steal", "fight")
RISK_RATE = {"steal": 6.5, "fight": 3.5}
DETER_KINDS = {"steal": ("theft", "caught_stealing", "caught"), "fight": ("fight", "quarrel")}   # 為哪一類事吃過虧，壓哪一類
ACT_TICKS_30 = 65        # 一個人 30 天裡大約有幾個時辰會「做點什麼」（6 個時辰 × 30 天 × 約 36%）


def risk_pct(w, n, b: str, log: bool = True) -> float:
    """n 這個時辰做違規冒險行為 b 的機率（%），0＝根本不會想（不擲骰）。"""
    import math

    fn_w = BEHAVIORS[b][0]
    weight = fn_w(w, n) * care.distract_scale(w, n, b) * limits.behavior_scale(w, n["id"], b)
    weight *= sanction.deterred(n, DETER_KINDS[b])     # 吃過虧的人：再犯的份量往下降（不會是零）
    if weight <= 0:
        return 0
    # 潮汐（rpg/tide.py）：今天「衝突」這一類起頭的倍率；關著時恆為 1，擲骰時照樣夾在 risk 的範圍
    pct = tide.scale(w, "risk", 100 * (1 - math.exp(-weight * RISK_RATE[b] / ACT_TICKS_30)), key=f"risk:{b}", log=log)
    if b == "fight" and tide.on(w):
        target, _ = fight_target(w, n)
        if target and n["blame"].get(target, 0) > 0:     # 對記恨的人動手：之前的事留下的「下一件」
            pct = tide.scale(w, "chain_fight", pct, log=log)
    return pct


# 替自己或家人張羅一件非辦不可的事：這兩樣行為只在 n["needs"] 裡有待辦的需要時才有份量（買藥、借錢湊錢）。
# 潮汐推的「出門做事的頻率」是鎮上的氣氛，處境逼出來的這種事不跟著多、也不跟著少（見 _maybe_act_paced）。
NEED_ERRANDS = ("medicine", "borrow")


def maybe_act(w, nid):
    n = w.npcs[nid]
    chance = ACT_CHANCE + n["stress"] / 400 + care.act_boost(w, n)    # 家人病危時更常出門張羅（care.py）
    if tide.on(w) and tide.mult(w, "bustle") != 1:
        return _maybe_act_paced(w, n, chance, tide.mult(w, "bustle"))
    # 潮汐（只在量測裡掛上）：「出門做事的頻率」那一類的倍率；關著時恆為 1、什麼都不記
    if not w.roll(tide.scale(w, "bustle", chance * 100), "choice"):
        return
    tide.hit(w, "bustle")
    if _risk_step(w, n):
        return
    _daily_step(w, n, _daily_weights(w, n))


def _risk_step(w, n, cond=None) -> bool:
    """依序擲偷、打；中了就做、回傳 True。cond＝(各項推前的機率, k)：只在 _maybe_act_paced 用，
    每一項原本中的份量乘上 k，再換成「前面幾項都沒中」之下的條件機率。"""
    surv, rem = 1.0, 1.0
    for i, b in enumerate(RISK_BEHAVIORS):
        pct = risk_pct(w, n, b)
        if cond is not None and pct > 0:
            r = cond[0][i] / 100
            target = cond[1] * surv * r          # 這一項在「出門之後」該佔的份量
            pct = 100 * target / max(1e-9, rem)
            surv *= 1 - r
            rem -= target
        # 照 30 天倒算出來的每個時辰機率多半很小，所以下限給到 0.001（權重是 0 的人不擲）
        if pct > 0 and w.roll(pct, "risk", lo=0.001, hi=None if cond is None else 99):
            tide.hit(w, f"risk:{b}")
            if b == "fight" and tide.on(w):
                t, _ = fight_target(w, n)
                if t and n["blame"].get(t, 0) > 0:
                    tide.hit(w, "chain_fight")
            BEHAVIORS[b][1](w, n)
            return True
    return False


def _daily_weights(w, n, log: bool = True) -> dict:
    return {b: _daily(w, b, fn_w(w, n) * care.distract_scale(w, n, b) * limits.behavior_scale(w, n["id"], b), log)
            for b, (fn_w, _) in BEHAVIORS.items() if b not in RISK_BEHAVIORS}


def _daily_step(w, n, weights: dict):
    choice = w.pick_weighted(list(weights.items()))
    if choice:
        tide.hit(w, choice if choice not in tide.DAILY_PUSH else f"daily:{choice}")
        if choice == "report":
            tide.hit(w, "chain_report")
        BEHAVIORS[choice][1](w, n)


def _maybe_act_paced(w, n, chance: float, m: float):
    """潮汐把「出門做事的頻率」推成 m 倍的那幾天：只推一般的事，張羅（NEED_ERRANDS）維持原本的份量。

    原本：出門的機率 p；出門之後先擲偷、打（合起來中的機率 R），都沒中才照份量挑一件日常事，
    挑中張羅的比例 c。所以一個時辰去張羅的機率是 p×q，q＝(1−R)×c；其他的事是 p×(1−q)。
    推了之後出門的機率是 p×(q＋(1−q)×m)；出門之後張羅該佔 E＝q／(q＋(1−q)×m)，其他的事照原本的比例分剩下的。
    → 張羅 p×q 不變，其他的事 p×(1−q)×m。擲骰的次數、順序跟原本一樣（出門一擲、偷打各一擲、挑一件事），
    只是門檻與份量換了；m＝1 時每個數字都跟原本一樣。送不送得成、借不借得到照樣各自擲骰。"""
    risk_raw = [risk_pct(w, n, b, log=False) for b in RISK_BEHAVIORS]
    clamped = [min(60.0, max(0.001, x)) if x > 0 else 0.0 for x in risk_raw]   # 跟擲骰時夾的範圍一樣
    none_risk = 1.0
    for r in clamped:
        none_risk *= 1 - r / 100
    weights = _daily_weights(w, n, log=False)
    total = sum(x for x in weights.values() if x > 0)
    c = sum(max(0.0, weights[b]) for b in NEED_ERRANDS) / total if total else 0.0
    q = none_risk * c
    before = chance * 100
    after = before * (q + (1 - q) * m)
    tide.record(w, "bustle", before, after)
    if not w.roll(after, "choice"):
        return
    tide.hit(w, "bustle")
    e = q / (q + (1 - q) * m)
    k = (1 - e) / (1 - q) if q < 1 else 0.0    # 其他的事（偷打與一般日常事）佔的份量，跟原本相比的倍數
    if _risk_step(w, n, cond=(clamped, k)):
        return
    weights = _daily_weights(w, n)
    if q > 0:
        f = e / (k * q) if k > 0 else 1e9      # 張羅的份量放大 f 倍，讓它在剩下的裡面佔 E
        weights = {b: x * f if b in NEED_ERRANDS else x for b, x in weights.items()}
    _daily_step(w, n, weights)


def _daily(w, b, weight, log: bool = True):
    """潮汐（只在量測裡掛上）：會留下一件事的日常行為，挑中的份量乘上「日常」那一類的倍率。"""
    return tide.scale(w, "daily", weight, key=f"daily:{b}", log=log) if b in tide.DAILY_PUSH else weight


def others_here(w, n, include_player=False):
    out = [i for i in w.present_npcs(n["location"]) if i != n["id"] and not w.npcs[i].get("bedridden")]
    return out


def tr(n, k):
    return n["traits"][k]


# ---------------- 聊八卦（傳聞的引擎） ----------------
def w_gossip(w, n):
    if not others_here(w, n):
        return 0
    social = LOCATIONS.get(n["location"], {}).get("social")
    return tr(n, "gossip") * (1.6 if social else 0.5)


def shareable(w, teller: str, listener: str, topic: str | None = None, types=None) -> list[tuple[str, float]]:
    """teller 願意告訴 listener 的事實，附權重。隱私規則全在這裡：
    - 牽涉自己犯錯的事不說（除非是傳聞版本、而且主角不是自己）
    - secret 只對很信任的人說，或嘴碎又不老實的人才會漏
    - private 要有點交情
    """
    from . import bonds

    t = w.npcs[teller]
    trust = w.opinion(teller, listener)
    out = []
    lis = w.ent(listener)
    for fid, info in t["knows"].items():
        f = w.facts.get(fid)
        if not f or fid in lis["knows"] or f["type"] in ("need",) and f["roles"].get("who") != teller and trust < 30:
            continue
        if f["type"] == "need" and f["roles"].get("who") == teller:
            continue  # 自己的難處不會拿來閒聊，要問才說
        culprit = w.culprit_of(f)
        if culprit == teller or teller in (f["roles"].get("borrower"), f["roles"].get("lover"), f["roles"].get("promiser")):
            continue
        if listener in f["roles"].values() and f["type"] not in ("help_money", "debt_paid_by"):
            continue
        if topic and topic not in f["roles"].values():
            continue
        if types and f["type"] not in types:      # 聊行話：只挑那一行的事
            continue
        sec = f["secrecy"]
        if sec == "secret":
            # 交情到「知交」的人，私底下的事也肯跟你說（bonds.ABILITY_LEVEL）
            if not (trust >= 60 or (tr(t, "gossip") >= 7 and tr(t, "honesty") <= 4)
                    or (listener == "player" and bonds.can(w, teller, "secret"))):
                continue
        elif sec == "private":
            if trust < bonds.private_trust(w, teller, listener) and tr(t, "gossip") < 7:
                continue
        # 誰的事：自己喜歡的人的壞話不會主動拿出來講；被問到了才說（而且會說輕一點，見 tell）
        if culprit and w.opinion(teller, culprit) >= 50 and topic != culprit:
            continue
        age = w.day - f["day"]
        weight = f["importance"] ** 2 + max(0, 5 - age) * 0.6 + (2 if info["src"] == "witness" else 0)
        if f["importance"] <= 1:
            weight *= 0.3
        out.append((fid, weight))
    return out


def believed_culprit(w, teller: str, fid: str) -> str | None:
    """講的人自己以為是誰下的手（Cody 2026-12-14 選 A：只能從自己相信的版本去扭曲，不看真相）。
    自己的版本裡沒有人（不知道是誰）、或只知道是個認不出臉的外地人，就說不出是誰，也就換不了人。"""
    who = mind.believed_actor(w, teller, fid)
    if who == "player" and not views.knows_face(w, teller, "player"):
        return None
    return who


def tell(w, teller: str, listener: str, fid: str) -> str:
    """teller 把 fid 告訴 listener；嘴不牢又不老實的人可能把主角換成自己討厭的人。回傳實際傳出去的 fid。"""
    f = w.facts[fid]
    t = w.npcs[teller]
    culprit = believed_culprit(w, teller, fid)
    if culprit and f["type"] in ("theft", "fight", "debt_beating", "caught_stealing", "theft_report") and \
            w.roll((10 - tr(t, "honesty")) * 4, "risk", hi=60):   # 再老實的人也有一點機會會說歪（違規冒險那一類，下限 1%）
        # 替罪的人不能是這件事裡本來就有的人（不然會傳成「某某偷了自己的錢」）
        disliked = [(o, -v) for o, v in t["opinions"].items() if v <= -25 and o in w.npcs
                    and o not in f["roles"].values() and w.npcs[o]["status"] in ("normal", "jailed")]
        if disliked:
            scapegoat = max(disliked, key=lambda kv: kv[1])[0]
            roles = dict(f["roles"])
            for k in ("thief", "attacker", "culprit"):
                if k in roles:
                    roles[k] = scapegoat
            rid = w.add_fact(f["type"], roles, place=f["place"], data=f["data"], secrecy=f["secrecy"],
                             importance=f["importance"], truth=False, rumor_of=w.root_fact(fid)["id"], log=False)
            w.bump("rumor_distorted")
            t["knows"].setdefault(rid, {"day": w.day, "src": "self"})   # 走樣的版本是講的人自己說出口的
            w.learn(listener, rid, teller)
            return rid
    slanted = slant(w, teller, listener, fid)
    if slanted:
        return slanted
    if f["type"] == "theft_report" and w.roll(tr(t, "gossip") * 3 + (10 - tr(t, "honesty")) * 3, "risk", hi=60):
        suspect = usual_suspect(w, teller, f)
        if suspect:
            # 街坊揣測：「八成是某某幹的」——這是一條新的、真假未定的指控
            crime = f["data"].get("crime")
            true_thief = w.facts[crime]["roles"].get("thief") if crime in w.facts else None
            aid = w.add_fact("accusation", {"accuser": teller, "accused": suspect, "victim": f["roles"]["victim"]},
                             place=f["place"], data={"crime": crime, "speculation": True}, secrecy="public",
                             importance=3, truth=(suspect == true_thief), causes=[fid], log=False)
            w.bump("speculation")
            w.learn(listener, fid, teller)
            w.learn(listener, aid, teller)
            t["knows"].setdefault(aid, {"day": w.day, "src": "self"})
            return aid
    w.learn(listener, fid, teller, view=views.retell(w, teller, listener, fid))
    return fid


def slant(w, teller: str, listener: str, fid: str) -> str | None:
    """傳話的人跟當事人有利害，就往對自己有利的方向說：欠他錢、跟他有仇的說重，受過他恩惠、跟他交好的說輕，
    想巴結有權勢的替他開脫（stance.py）。說歪的版本是一條新的傳聞事實，講的人自己記得是自己這麼說的。"""
    f = w.facts[fid]
    subject = stance.subject_of(f)
    st = stance.stance(w, teller, subject)
    if not st or not w.roll(stance.slant_chance(w, teller, st[0]), "choice", hi=80):
        return None
    how = stance.direction(*st)
    if f["data"].get("slant") == how and f["data"].get("amount") is None:
        return None      # 已經是同一個方向的說法，又沒有數字可以再加減：照原樣講
    rid = w.add_fact(f["type"], f["roles"], place=f["place"], data=stance.slanted_data(w, f, how),
                     secrecy=f["secrecy"], importance=f["importance"], truth=False,
                     rumor_of=w.root_fact(fid)["id"], log=False)
    w.facts[rid]["data"]["slant_why"] = st[1]
    w.bump("rumor_slanted")
    w.bump(f"rumor_slanted:{how}:{st[1]}")
    w.npcs[teller]["knows"].setdefault(rid, {"day": w.day, "src": "self"})
    w.learn(listener, rid, teller)
    return rid


def usual_suspect(w, teller: str, report: dict) -> str | None:
    """丟了錢，大家會先懷疑誰：自己討厭的人，或是聽說手腳不乾淨的人。"""
    t = w.npcs[teller]
    victim = report["roles"].get("victim")
    cands = {}
    for o, v in t["opinions"].items():
        if v <= -20 and o in w.npcs and w.npcs[o]["status"] in ("normal", "jailed") and o != victim:
            cands[o] = cands.get(o, 0) + (-v) / 10
    for fid in t["knows"]:
        f = w.facts.get(fid)
        if f and f["type"] in ("caught_stealing", "petty_theft_past", "theft", "accusation"):
            c = f["roles"].get("thief") or f["roles"].get("who") or f["roles"].get("accused")
            if c in w.npcs and c != teller and c != victim and w.npcs[c]["status"] in ("normal", "jailed"):
                cands[c] = cands.get(c, 0) + 4
    cands.pop(teller, None)
    return w.pick_weighted(list(cands.items())) if cands else None


def r_gossip(w, n):
    listeners = others_here(w, n)
    listener = w.rng.choice(listeners)
    opts = shareable(w, n["id"], listener)
    fid = w.pick_weighted(opts)
    if not fid:
        return
    shared = tell(w, n["id"], listener, fid)
    w.adjust_opinion(listener, n["id"], 1)
    w.bump("gossip")
    # 玩家在旁邊：有機會聽到一耳朵
    if sim.player_here(w, n["location"]) and w.roll(30, "choice"):
        if w.learn("player", shared, n["id"], view=views.retell(w, n["id"], "player", shared)):
            from .content import text as T

            names = T.seen_names(w, {"a": n["id"], "b": listener})   # 叫不出名字的人，旁白只說身分
            sim.beat(w, "overheard", speech.overheard(w, names['a'][0], names['b'][0], w.facts[shared], n["id"], listener), shared)


# ---------------- 揣測：還沒破的竊案，大家聊著聊著就有了「嫌犯」 ----------------
def open_reports(w, n):
    out = []
    for fid in n["knows"]:
        f = w.facts.get(fid)
        if not f or f["type"] != "theft_report" or w.day - f["day"] > 6:
            continue
        crime = f["data"].get("crime")
        case = next((c for c in w.cases.values() if c["crime"] == crime), None)
        if case and case["status"] not in ("open", "pending_arrest"):
            continue
        if fid in n.get("speculated", []):
            continue
        out.append(fid)
    return out


def w_speculate(w, n):
    if not LOCATIONS.get(n["location"], {}).get("social") or not others_here(w, n):
        return 0
    if not open_reports(w, n):
        return 0
    return (tr(n, "gossip") + (10 - tr(n, "honesty"))) / 10 * (1 + max(0, stance.lean(n, "wary")) / 4)


def r_speculate(w, n):
    rid = w.rng.choice(open_reports(w, n))
    n.setdefault("speculated", []).append(rid)
    f = w.facts[rid]
    suspect = usual_suspect(w, n["id"], f)
    if not suspect:
        return
    crime = f["data"].get("crime")
    true_thief = w.facts[crime]["roles"].get("thief") if crime in w.facts else None
    aid = w.add_fact("accusation", {"accuser": n["id"], "accused": suspect, "victim": f["roles"]["victim"]},
                     place=n["location"], data={"crime": crime, "speculation": True}, secrecy="public",
                     importance=3, truth=(suspect == true_thief), causes=[rid], log=False)
    n["knows"].setdefault(aid, {"day": w.day, "src": "self"})
    w.bump("speculation")
    for o in others_here(w, n)[:1]:
        w.learn(o, aid, n["id"])
    if sim.player_here(w, n["location"]) and w.roll(50, "choice"):
        if w.learn("player", aid, n["id"]):
            from .content import text as T

            sim.beat(w, "overheard", f"{T.seen_name(w, n['id'])}拍著桌子說：「{T.fact_text(w, w.facts[aid], speaker=n['id'], listener='others')}」", aid)


# ---------------- 喝酒 ----------------
def w_drink(w, n):
    if w.period not in (3, 4, 5) or n["money"] < 6 or n["id"] == w.properties["tavern"]["owner"]:
        return 0
    return 1 + n["stress"] / 25 + tr(n, "vice") / 3


def r_drink(w, n):
    from . import privshop

    shop = privshop.pick_for(w, n, "wine")      # 知道近處有人偷賣酒，擲骰改去那裡（便宜）
    if shop:
        privshop.serve_wine(w, n, shop)
        w.stress(n["id"], -10)
        n["drunk_until"] = w.clock + TICKS_PER_PERIOD * 3 // 2
        return
    n["location"] = "tavern"
    owner = w.properties["tavern"]["owner"]
    cost = w.rng.randint(3, 6)
    if w.free(owner):
        w.transfer(n["id"], owner, cost)
    else:
        w.add_money(n["id"], -cost, why="drink_no_owner")
    w.stress(n["id"], -12)
    n["drunk_until"] = w.clock + TICKS_PER_PERIOD * 3 // 2


# ---------------- 賭 ----------------
def w_gamble(w, n):
    if w.period not in (3, 4, 5) or n["money"] < 8 or n["id"] == "qian":
        return 0
    return tr(n, "vice") ** 1.4 / 4 * (1 + n["stress"] / 80)


def r_gamble(w, n):
    from . import privshop

    shop = privshop.pick_for(w, n, "gamble")    # 知道近處有小賭局，擲骰改去那裡（賭得小）
    if shop:
        privshop.bet_table(w, n, shop)
        return
    n["location"] = "den"
    bet = min(n["money"], w.rng.randint(1, 4) * 10)
    if w.roll(42, "odds"):
        win = w.transfer("qian", n["id"], bet) if w.free("qian") else w.add_money(n["id"], bet, why="gamble_no_banker")
        if win >= 30:
            fid = w.add_fact("gamble_win", {"who": n["id"]}, place="den", data={"amount": win}, secrecy="private",
                             importance=1, known_by=[n["id"]], witnesses=sim.witnesses_at(w, "den", exclude=(n["id"],), notice_pct=50))
            sim.emit(w, fid, "den")
    else:
        lost = w.transfer(n["id"], "qian", bet) if w.free("qian") else -w.add_money(n["id"], -bet, why="gamble_no_banker")
        w.stress(n["id"], 6)
        if lost >= 20:
            fid = w.add_fact("gamble_loss", {"who": n["id"]}, place="den", data={"amount": lost}, secrecy="private",
                             importance=2, known_by=[n["id"]], witnesses=sim.witnesses_at(w, "den", exclude=(n["id"],), notice_pct=50))
            n.setdefault("losses", []).append(fid)
            sim.emit(w, fid, "den")


# ---------------- 借錢 ----------------
def w_borrow(w, n):
    nd = sim.unmet_need(n)
    if not nd or n.get("borrowed_day") == w.day:
        return 0
    return 6 + n["stress"] / 10


def generosity(l: dict) -> float:
    """肯不肯借錢、幫人：天性（kind）加上經歷（被幫過的人更肯，被偷過、被倒過帳的人更不肯）。"""
    return tr(l, "kind") + stance.lean(l, "open") / 2 - max(0, stance.lean(l, "wary")) / 3


def lend_chance(w, lender: str, borrower: str) -> float:
    l = w.npcs[lender]
    pct = generosity(l) * 8 + w.opinion(lender, borrower) / 2
    if sanction.shunned(w, lender, borrower):      # 知道對方被抓過：借錢多一分戒心（名聲）
        pct *= sanction.SHUN_LEND
    return pct


def find_lender(w, n, amount):
    best = []
    for lid, l in w.npcs.items():
        if lid == n["id"] or l["status"] != "normal" or lid == "qian" or l.get("bedridden") or lid in n.get("family", []):
            continue
        # 借錢的人只看得到對方的交情與家底，看不到對方心裡改了什麼——開口了才知道肯不肯
        if w.opinion(n["id"], lid) >= 25 and w.opinion(lid, n["id"]) >= 35 and \
                mind.perceived_wealth(w, n["id"], lid) >= amount + 30 and tr(l, "kind") >= 5:
            best.append((lid, w.opinion(lid, n["id"]) + tr(l, "kind") * 5))
    if w.free("su") and n["id"] != "su" and amount <= 60 and w.opinion("su", n["id"]) >= 0 and \
            mind.perceived_wealth(w, n["id"], "su") >= amount + 40:
        best.append(("su", 40))
    return w.pick_weighted(best)


def r_borrow(w, n):
    nd = sim.unmet_need(n)
    amount = max(10, ((nd["amount"] - n["money"]) // 10 + 1) * 10)
    n["borrowed_day"] = w.day
    causes = [n.get("need_fact", {}).get(f"need:{nd['type']}")] + n.get("losses", [])[-1:]
    lender = find_lender(w, n, amount)
    child_lender = bool(lender) and limits.is_child(w, lender)
    scale = limits.CHILD_LEND_SCALE if child_lender else 1.0      # 孩子肯借錢的那一骰很小，但不是零
    if lender and not w.roll(lend_chance(w, lender, n["id"]) * scale, "choice"):
        refused(w, lender, n, causes)
        lender = None
    pawn = None if lender else _privshop().pawn_lender(w, n, amount)
    if lender:
        interest = 10 if lender == "su" else 0
        days = w.rng.randint(6, 10)
        place = n["location"]
    elif pawn:                          # 自己坊裡有人私下放錢（私當），利錢比錢三爺低
        lender, interest, days, place = pawn["who"], _privshop().PAWN_INTEREST, w.rng.randint(*_privshop().PAWN_DAYS), pawn["loc"]
        n["location"] = place
    else:
        owns = any(p["owner"] == n["id"] for p in w.properties.values())
        # 錢三爺只借給還得起的人：有收入或有產業可以抵
        cap = (n["income"] + n.get("wage", 0)) * 10 + (200 if owns else 0)
        if limits.is_child(w, n["id"]):
            cap = 0                     # 錢三爺不跟孩子打交道
        if not w.free("qian") or w.opinion("qian", n["id"]) < -40 or w.money("qian") < amount or amount > cap:
            w.stress(n["id"], 8)
            return
        lender, interest, days, place = "qian", 30, w.rng.randint(3, 5), "den"
        n["location"] = "den"
    w.transfer(lender, n["id"], amount)
    secured = None
    if lender == "qian" and amount >= 80:
        props = [pid for pid, p in w.properties.items() if p["owner"] == n["id"]]
        secured = props[0] if props else None
    fid = w.add_fact("loan", {"lender": lender, "borrower": n["id"]}, place=place,
                     data={"amount": amount, "due": w.day + days, **({"secured": w.properties[secured]["name"]} if secured else {}),
                           **({"long_shot": True} if child_lender and lender != "qian" else {})},
                     secrecy="private", importance=3, causes=causes,
                     known_by=[n["id"], lender] + (["liu6"] if lender == "qian" else []))
    w.add_loan(lender, n["id"], amount, days, interest, secured=secured, cause=causes[0], fact_id=fid)
    if lender != "qian" and not pawn:
        w.adjust_opinion(n["id"], lender, 15)
        why = stance.last_reason(w.npcs[lender], "open", +1)
        if why and stance.lean(w.npcs[lender], "open") >= 2:
            w.facts[fid]["data"]["because"] = why["why"]     # 「自己落難時也有人幫過」
            if why["fact"] in w.facts:
                w.facts[fid]["causes"].append(why["fact"])
    sim.emit(w, fid, place)


def refused(w, lender: str, n: dict, causes):
    """開口借錢被回絕。如果是經歷讓這個人變得不肯借（被偷過、借出去的錢打了水漂），
    就留下一條事實：當事人知道，旁人可能看到——傳開了，大家就知道這個人為什麼變了。"""
    l = w.npcs[lender]
    why = None
    if tr(l, "kind") * 8 + w.opinion(lender, n["id"]) / 2 > lend_chance(w, lender, n["id"]):
        why = stance.last_reason(l, "wary", +1) or stance.last_reason(l, "open", -1)
    if not why:
        return
    fid = w.add_fact("loan_refused", {"lender": lender, "borrower": n["id"]}, place=l["location"],
                     data={"because": why["why"]}, secrecy="private", importance=2,
                     causes=[why["fact"]] + [c for c in causes if c][:1], known_by=[lender, n["id"]],
                     witnesses=sim.witnesses_at(w, l["location"], exclude=(lender, n["id"]), notice_pct=40))
    w.bump("loan_refused")
    sim.emit(w, fid, l["location"])


# ---------------- 買藥／看大夫 ----------------
def w_medicine(w, n):
    nd = next((x for x in n.get("needs", []) if x["type"] == "medicine"), None)
    if not nd or not w.free("bai") or w.period in NIGHT_PERIODS:
        return 0
    if nd["for"] == n["id"]:
        return 14 if n["money"] >= nd["amount"] else 0
    if w.medicine_stock <= 0:
        return 0
    # 替家人買藥：越危急越急；錢不夠一帖也可能去求大夫賒帳或減價（care.py）
    base = care.medicine_weight(w, n, 14)
    return base if n["money"] >= nd["amount"] else base * care.ASK_DOCTOR_W


def r_medicine(w, n):
    nd = next((x for x in n.get("needs", []) if x["type"] == "medicine"), None)
    n["location"] = "pharmacy"
    patient = nd["for"]
    if patient == n["id"]:
        w.transfer(n["id"], "bai", sim.DOCTOR_FEE)
        w.heal(n["id"], 15)
        n["doctored"] = True
        if n["condition"] == "ill":
            n["medicine_days"] += 2
    else:
        price = sim.MEDICINE_PRICE
        terms = None
        if n["money"] < price:
            terms = care.doctor_terms(w, n["id"], patient)
            if not terms:
                w.stress(n["id"], 6)
                w.bump("medicine_turned_away")
                return                      # 大夫不肯通融：需要還在，改天再想辦法
        pay = min(price, n["money"])
        w.transfer(n["id"], "bai", pay)
        w.medicine_stock -= 1
        w.npcs[patient]["medicine_days"] += 3
        data = {"terms": terms} if terms else {}
        fid = w.add_fact("medicine", {"giver": n["id"], "receiver": patient}, place="pharmacy", secrecy="private",
                         importance=2, data=data, known_by=[n["id"], patient, "bai"],
                         causes=[n.get("need_fact", {}).get("need:medicine")])
        if terms == "credit" and price - pay > 0:
            owed = price - pay
            lf = w.add_fact("loan", {"lender": "bai", "borrower": n["id"]}, place="pharmacy",
                            data={"amount": owed, "due": w.day + 10}, secrecy="private", importance=2, causes=[fid],
                            known_by=[n["id"], "bai"])
            w.add_loan("bai", n["id"], owed, 10, 0, cause=fid, fact_id=lf)
        if terms:
            w.bump(f"medicine_{terms}")
            w.adjust_opinion(n["id"], "bai", 10)
        sim.emit(w, fid, "pharmacy")
    n["needs"] = [x for x in n["needs"] if x is not nd]
    w.stress(n["id"], -10)


# ---------------- 偷 ----------------
HONEST_STEAL_W = 0.15   # 沒有真正老實的人：再老實的人走投無路，也有很小的機會動手（2026-12 作者決定）


def thief_weight(n) -> float:
    """從一群人裡挑出手的那個：越不老實越可能；老實人的份量很小，但不是零。"""
    h = tr(n, "honesty")
    return float(5 - h) if h <= 4 else 0.05


def w_steal(w, n):
    h = tr(n, "honesty") + min(0, stance.lean(n, "law")) / 3     # 被冤枉過的人：「反正官府也不講理」
    nd = sim.unmet_need(n)
    desperate = nd is not None or n["money"] < 5 or n.get("hungry_days", 0) >= 2
    if not desperate:
        return 0
    night = 2 if w.period in NIGHT_PERIODS else 0.6
    if h >= 7 or (h >= 5 and n["stress"] < 85):
        return HONEST_STEAL_W * night
    return (7 - h) * 1.3 * night * (1 + n["stress"] / 100)


def steal_targets(w, n):
    out = []
    for pid, p in w.properties.items():
        owner = p["owner"]
        if owner == n["id"] or not w.in_town(owner):        # 離開鎮上的人錢跟著人走了，偷不到
            continue
        # 看的是「覺得對方有錢」，不是對方錢包裡的真實數字
        guess = mind.perceived_wealth(w, n["id"], owner)
        if guess >= 25 and w.opinion(n["id"], owner) < 40:
            weight = min(6, guess / 50) + (3 if w.opinion(n["id"], owner) < 0 else 0)
            if p["place"] == "den":
                if tr(n, "courage") < 6:
                    continue   # 沒膽子的人不敢動錢三爺的錢
                weight /= 3
            out.append((p["place"], owner, weight))
    if mind.perceived_wealth(w, n["id"], "player") >= 25 and w.player["location"] == n["location"] and \
            w.opinion(n["id"], "player") < 30:
        out.append((n["location"], "player", 3))
    return out


def r_steal(w, n):
    from . import street

    # 人擠人的地方多一種下手的對象：身邊的人的錢袋（street.py）。想偷的念頭（w_steal）不變，只是多了選擇
    choice = w.pick_weighted([(("prop", pl, ow), wt) for pl, ow, wt in steal_targets(w, n)] +
                             [(("pocket", n["location"], o), wt) for o, wt in street.pocket_targets(w, n)])
    if not choice:
        return
    how, place, victim = choice
    if how == "pocket":
        street.r_pickpocket(w, n, victim)
        return
    n["location"] = place
    owner_here = victim == "player" or (w.free(victim) and w.npcs[victim]["location"] == place)
    alert = 30 if owner_here and w.period != 5 else 0
    if victim != "player" and owner_here:
        alert += max(0, stance.lean(w.npcs[victim], "wary")) * 3   # 被偷過的人錢看得緊
    if place == "den":
        alert += 25   # 賭坊裡總有幾雙眼睛盯著錢
    pct = 60 - alert + (5 - tr(n, "honesty")) * 2
    # 偷到玩家頭上：同樣的亂數，另外記進隱藏的擲骰日誌
    success = w.roll_logged("stolen_from", pct, "skill", thief=n["id"]) if victim == "player" else w.roll(pct, "skill")
    if success and w.money(victim) <= 0:
        return          # 得手了才發現錢匣是空的：沒東西可拿，也就沒有失竊這回事（世界規矩，不擲骰）
    amount = max(5, int(w.money(victim) * w.rng.uniform(0.12, 0.3)))
    amount = min(amount, 90)
    if success:
        got = w.transfer(victim, n["id"], amount)
        watchers = sim.witnesses_at(w, place, exclude=(n["id"], victim), notice_pct=18)
        fid = w.add_fact("theft", {"thief": n["id"], "victim": victim}, place=place, data={"amount": got},
                         secrecy="secret", importance=4, causes=[n.get("need_fact", {}).get("need:debt")] + n.get("losses", [])[-1:],
                         known_by=[n["id"]], witnesses=watchers)
        w.flags.setdefault("_undiscovered", []).append(fid)
        w.bump("thefts")
        if victim == "player":
            sim.purse_lighter(w, got)       # 錢少了，玩家摸得到錢袋；是誰下的手不知道
        if "player" in watchers:
            w.pending = {"kind": "theft_seen", "thief": n["id"], "victim": victim, "place": place, "fact": fid}
            sim.emit(w, fid, place)
    else:
        watchers = sim.witnesses_at(w, place, exclude=(n["id"],))
        if victim == "player":
            watchers = list(set(watchers) | {"player"})
        fid = w.add_fact("caught_stealing", {"thief": n["id"], "victim": victim}, place=place, importance=4,
                         known_by=[n["id"]] + ([victim] if victim != "player" else []), witnesses=watchers)
        w.stress(n["id"], 25)
        if victim != "player":
            w.adjust_opinion(victim, n["id"], -40)
            w.npcs[victim].setdefault("to_report", []).append(fid)
        w.flags.setdefault("_town_news", []).append(fid)
        sim.emit(w, fid, place)


# ---------------- 接濟 ----------------
def w_help(w, n):
    if generosity(n) < 5 or w.day - n.get("last_help_day", -99) < 5:
        return 0
    best = 0
    for fid in n["knows"]:
        f = w.facts.get(fid)
        if not f or f["type"] != "need" or f["day"] < w.day - 3:
            continue
        who = f["roles"].get("who")
        if who == n["id"] or not w.free(who) or w.day - w.npcs[who].get("helped_day", -99) < 4:
            continue
        op = w.opinion(n["id"], who)
        if op >= 35 and n["money"] >= 50:
            best = max(best, (generosity(n) - 3) * op / 80)
    return best


def r_help(w, n):
    cands = []
    for fid in n["knows"]:
        f = w.facts.get(fid)
        if f and f["type"] == "need" and f["day"] >= w.day - 3:
            who = f["roles"].get("who")
            if who != n["id"] and w.free(who) and w.opinion(n["id"], who) >= 35:
                cands.append((fid, w.opinion(n["id"], who)))
    fid = w.pick_weighted(cands)
    if not fid:
        return
    need = w.facts[fid]
    who = need["roles"]["who"]
    amount = min(n["money"] - 20, 30 if need["data"].get("need") == "medicine" else 25)
    if amount < 10:
        return
    got = w.transfer(n["id"], who, amount)
    n["last_help_day"] = w.day
    w.npcs[who]["helped_day"] = w.day
    proud = tr(n, "pride") >= 8 or n.get("patron_of")
    if proud:
        hid = w.add_fact("help_money", {"giver": n["id"], "receiver": who}, data={"amount": got}, secrecy="secret",
                         importance=3, causes=[fid], known_by=[n["id"]])
        w.add_fact("found_purse", {"who": who}, data={"amount": got}, secrecy="private", importance=2,
                   causes=[hid], known_by=[who], log=False)
    else:
        why = stance.last_reason(n, "open", +1) if stance.lean(n, "open") >= 2 else None
        hid = w.add_fact("help_money", {"giver": n["id"], "receiver": who}, place=w.npcs[who]["location"],
                         data={"amount": got, **({"because": why["why"]} if why else {})}, secrecy="private",
                         importance=3, causes=[fid] + ([why["fact"]] if why else []), known_by=[n["id"], who])
        sim.emit(w, hid, w.npcs[who]["location"])
    w.stress(who, -15)
    w.bump("help")


# ---------------- 動手（恩怨、報仇、醉酒） ----------------
def fight_target(w, n):
    """動手要有私人恩怨（自己或親近的人吃過虧）；光是看不順眼，最多吵兩句。已經帶傷的人不會再被圍毆。"""
    best, bw = None, 0
    for o in others_here(w, n):
        grudge = n["blame"].get(o, 0)
        if grudge <= 0 and not (n.get("drunk_until", -1) >= w.clock and w.opinion(n["id"], o) <= -70):
            continue
        if w.npcs[o]["health"] < 60:
            continue
        score = grudge + max(0, -w.opinion(n["id"], o) - 60) * 0.5
        if score > bw:
            best, bw = o, score
    return best, bw


def w_fight(w, n):
    if tr(n, "temper") < 6 and not n["blame"]:
        return 0
    if w.day - n.get("last_fight_day", -99) < 4:
        return 0
    target, score = fight_target(w, n)
    if not target or score < 22:
        return 0
    drunk = 2 if n.get("drunk_until", -1) >= w.clock else 1
    # 打不過的人不會主動找打
    confidence = strength(w, n["id"]) / max(1.0, strength(w, target))
    if confidence < 0.75:
        return 0
    return (tr(n, "temper") - 4) * score / 30 * drunk * (0.5 + tr(n, "courage") / 10) * min(1.3, confidence)


def strength(w, ref):
    if ref == "player":
        from .player import prowess

        return prowess(w) * 1.2 + w.player["health"] / 25 + mind.power_of(w, "player") * 0.5
    n = w.npcs[ref]
    base = tr(n, "courage") * 0.6 + tr(n, "temper") * 0.3 + n["health"] / 25
    # 體內練出來的東西（內丹之類）是真實的力量來源：受損了，人就變弱
    base += limits.CHILD_STRENGTH if limits.is_child(w, ref) else 0
    return base + {"tie": 4, "aniu": 5, "shitou": 4, "liu6": 2, "zhao": 4}.get(ref, 0) + mind.power_of(w, ref) * 0.5


def r_fight(w, n):
    target, _ = fight_target(w, n)
    if not target:
        return
    loc = n["location"]
    reason = "報仇" if n["blame"].get(target, 0) >= 50 else ""
    from . import bonds

    bonds.note_burst(w, (n["id"], target), "fight", loc)
    if sim.player_here(w, loc):
        sim.open_pending_beating(w, n["id"], target, loc, None, mode="fight", reason=reason)
        return
    resolve_fight(w, n["id"], target, loc, reason)


def resolve_fight(w, a, b, loc, reason="", extra_witness=()):
    sa, sb = strength(w, a) + w.rng.uniform(0, 6), strength(w, b) + w.rng.uniform(0, 6)
    winner, loser = (a, b) if sa >= sb else (b, a)
    for x in (a, b):
        if x != "player":
            w.npcs[x]["last_fight_day"] = w.day
    # 打架通常不出人命；只有血仇（至親死在對方手上）才可能下死手
    blood = loser != "player" and winner != "player" and w.npcs[winner]["blame"].get(loser, 0) >= 120
    dmg = w.rng.randint(10, 25)
    long_shot = limits.long_shot_fight(w, winner, loser)
    hurts = limits.overpowers(w, winner, loser)       # 孩子佔了上風多半只是掙脫跑掉；另擲一骰，偶爾真傷了人
    if not hurts:
        pass
    elif blood and w.roll(25, "skill"):
        w.hurt(loser, dmg + 40)
    else:
        e = w.ent(loser)
        e["health"] = max(5, e["health"] - dmg)
    if loser != "player" and hurts:
        w.npcs[loser]["condition"] = "injured"
    w.hurt(winner, w.rng.randint(0, 10))
    roles = {"attacker": a, "victim": b}
    cause = w.npcs[a].get("blame_src", {}).get(b) if a != "player" else None
    fid = w.add_fact("fight", roles, place=loc, data={"reason": reason, "winner": winner, **({} if hurts else {"escaped": True}),
                                                        **({"long_shot": True} if long_shot and hurts else {})},
                     importance=3,
                     causes=[cause] if cause else [],
                     known_by=[x for x in (a, b) if x != "player"],
                     witnesses=list(sim.witnesses_at(w, loc, exclude=(a, b))) + list(extra_witness))
    for x in (a, b):
        if x != "player":
            w.stress(x, 10)
    if b != "player":
        w.adjust_opinion(b, a, -30)
        w.npcs[b].setdefault("to_report", []).append(fid)
    if a != "player":
        w.npcs[a]["blame"].pop(b, None)
        w.adjust_opinion(a, b, 12)   # 出了這口氣，火就消了一些
    w.bump("fights")
    if loser != "player" and hurts:
        sim.check_death(w, loser, fid, "跟人打架受了重傷", attacker=winner)
    sim.emit(w, fid, loc)
    return fid, winner


# ---------------- 報官 ----------------
def w_report(w, n):
    pend = n.get("to_report") or []
    if not pend or not w.free(office.captain(w)) or n["id"] == office.captain(w):
        return 0
    fid = pend[0]
    f = w.facts.get(fid)
    if not f:
        n["to_report"] = pend[1:]
        return 0
    culprit = mind.believed_actor(w, n["id"], fid)
    fear = 4 if culprit in ("qian", "liu6", w.flags.get("collector2")) and tr(n, "courage") < 6 else 0
    near = 2 if n["location"] in ("yamen", "street", w.npcs[office.captain(w)]["location"]) else 0.6
    trust_law = stance.lean(n, "law") * 0.8          # 被冤枉過的人不想再跟官府打交道
    # 潮汐（只在量測裡掛上）：去報官是之前那件事引出的「下一件」
    return tide.scale(w, "chain_report", max(0, (tr(n, "honesty") - 3 + n["blame"].get(culprit, 0) / 20 - fear + trust_law) * near))


def r_report(w, n):
    fid = n["to_report"].pop(0)
    if w.npcs[office.captain(w)]["location"] != n["location"]:
        z = w.npcs[office.captain(w)]
        n["location"] = "yamen" if z["location"] in (None, "yamen") and z["status"] == "normal" else z["location"]
        # 捕頭還走在路上（地圖上一個時辰走不到）：去衙門等
    view = views.retell(w, n["id"], office.captain(w), fid)
    if not w.learn(office.captain(w), fid, n["id"], view=view) and view and view.get("actor"):
        zv = w.npcs[office.captain(w)]["knows"][fid].get("view")
        if zv is not None and not zv.get("actor"):      # 之前報的是「不知道是誰」，現在報上了名字
            zv["actor"] = view["actor"]
    w.bump("reports")


# ---------------- 遠走高飛 ----------------
def w_flee(w, n):
    if n["stress"] < 85 or tr(n, "courage") > 6 or n.get("traveler"):
        return 0
    if any(w.npcs[f]["status"] == "normal" for f in w.family_of(n["id"])):
        return 0
    hunted = any(ln["lender"] == "qian" and ln["stage"] >= 2 for ln in w.open_loans(borrower=n["id"]))
    grieving = n.get("grief_until", 0) >= w.day
    if not (hunted or grieving or not n.get("employed", True)):
        return 0
    return 4 + (n["stress"] - 85) / 3


def r_flee(w, n):
    via = "boat" if w.free("laohe") and n["money"] >= 20 and w.period in NIGHT_PERIODS else "gate"
    if via == "boat":
        w.transfer(n["id"], "laohe", 20)
    seen = ["laohe"] if via == "boat" else (["wu"] if w.free("wu") else [])
    from . import bonds

    # 人在哪裡走，就在哪裡走：玩家剛好在碼頭／城門才看得到；不在場的，事後從別人那裡聽說。
    place = "dock" if via == "boat" else "gate"
    here = w.player.get("arrived", True) and sim.player_here(w, place)
    bonds.note_burst(w, (n["id"],), "fled", place)
    if here:
        seen = seen + ["player"]
        if n["id"] in w.player["met"] and bonds.level(w, n["id"]) >= 1:
            sim.beat(w, "witness", f"{w.name(n['id'])}背著一個小包袱從你身邊經過，停下來看了你一眼：「……我走了。保重。」說完頭也不回地走了。")
        else:
            from .content import text as T

            who = T.seen_noun(w, n["id"])
            sim.beat(w, "witness", f"一個背著小包袱的{who}低著頭從你身邊走過，頭也不回地出了鎮。")
    n["status"] = "fled"
    n["location"] = None
    fid = w.add_fact("fled", {"who": n["id"]}, place="dock" if via == "boat" else "gate", data={"via": via},
                     importance=4, causes=[ln.get("fact") for ln in w.open_loans(borrower=n["id"])][:2],
                     known_by=seen)
    w.flags.setdefault("_town_news", []).append(fid)
    w.bump("fled")


# ---------------- 主動找玩家（委託藏在對話裡） ----------------
def w_approach(w, n):
    if not sim.player_here(w, n["location"]) or w.opinion(n["id"], "player") < 35:
        return 0
    nd = sim.unmet_need(n)
    if not nd:
        return 0
    fid = n.get("need_fact", {}).get(f"need:{nd['type']}")
    if not fid or fid in w.player["knows"]:
        return 0
    return 12


def r_approach(w, n):
    nd = sim.unmet_need(n)
    fid = n["need_fact"][f"need:{nd['type']}"]
    w.learn("player", fid, n["id"])
    from .content import text as T

    sim.beat(w, "approach", f"{w.name(n['id'])}猶豫了好一會兒，才走到你身邊，壓低聲音說：「我……{w.facts[fid]['data']['text']}……」話沒說完，就別過臉去。", fid)


# ---------------- 失去至親之後 ----------------
def w_grief(w, n):
    if n.get("grief_until", 0) < w.day or n.get("grief_acted"):
        return 0
    return 10


def r_grief(w, n):
    n["grief_acted"] = True
    lost = n.get("grief_for")
    blame = max(n["blame"].items(), key=lambda kv: kv[1]) if n["blame"] else None
    if blame and blame[1] >= 50:
        fid = w.add_fact("revenge_vow", {"who": n["id"], "target": blame[0]}, place=n["location"], importance=3,
                         causes=[n.get("blame_src", {}).get(blame[0])],
                         known_by=[n["id"]], witnesses=sim.witnesses_at(w, n["location"], exclude=(n["id"],)))
        sim.emit(w, fid, n["location"])
        n["traits"]["temper"] = min(10, tr(n, "temper") + 3)
    if n.get("wage_from") and n.get("employed", True) and w.roll(60, "choice"):
        n["employed"] = False
        fid = w.add_fact("quit_job", {"who": n["id"]}, place=n["work"], data={"place": n["work"]}, importance=2,
                         known_by=[n["id"], n["wage_from"]], witnesses=sim.witnesses_at(w, n["location"], exclude=(n["id"],)))
        sim.emit(w, fid, n["location"])
    if lost:
        w.add_fact("grieving", {"who": n["id"], "lost": lost}, importance=2, known_by=[n["id"]], log=False)


# ---------------- 找活幹 ----------------
def w_work(w, n):
    if n.get("employed", True) and not sim.unmet_need(n):
        return 0
    if w.period in NIGHT_PERIODS or w.period == 0:
        return 0
    return 3 + (4 if not n.get("employed", True) else 0)


def r_work(w, n):
    n["location"] = "dock"
    w.add_money(n["id"], w.rng.randint(5, 11))
    # 失業的人在碼頭賣力氣，偶爾會被雇走
    if not n.get("employed", True) and w.roll(12, "choice") and n.get("grief_until", 0) < w.day:
        n["employed"] = True
        n["work"] = "dock"
        n["income"] = 8
        n["schedule"] = [n["home"], "dock", "dock", "tavern", "tavern", n["home"]]


# ---------------- 用錢把人從拘房弄出來 ----------------
def w_bribe(w, n):
    if not w.free(office.deputy(w)):
        return 0
    for o in w.npcs.values():
        if o["status"] == "jailed" and (o["id"] in w.family_of(n["id"]) or w.opinion(n["id"], o["id"]) >= 60):
            if n["money"] >= 40 and tr(n, "honesty") <= 7:
                return 3
    return 0


# 官差收錢放人＝官差公然違法，是罕見的大事（2026-12-20 Cody）：照一局 30 天倒算。
OFFICER_BRIBE_P30 = 3          # 一局 30 天裡大約 3% 的局，官差會收錢放人（改前 30 天約 7%、60 天約 14%）
BRIBE_TRIES_30 = 0.15          # 一局 30 天裡鎮民大約去塞幾次錢（300 局實測）；倒算出每次約 18%


def officer_takes_bribe(w) -> bool:
    from .world import rare_pct

    return w.roll(rare_pct(OFFICER_BRIBE_P30, BRIBE_TRIES_30), "rare", hi=60)


def r_bribe(w, n):
    for o in w.npcs.values():
        if o["status"] == "jailed" and (o["id"] in w.family_of(n["id"]) or w.opinion(n["id"], o["id"]) >= 60):
            if officer_takes_bribe(w):
                w.transfer(n["id"], office.deputy(w), 30)
                o["status"] = "normal"
                o["jail_until"] = 0
                w.add_fact("bribe", {"briber": n["id"], "guard": office.deputy(w), "prisoner": o["id"]}, place="yamen",
                           secrecy="secret", importance=3, known_by=[n["id"], office.deputy(w), o["id"]])
                w.adjust_opinion(o["id"], n["id"], 30)
            return


def _street():
    from . import street

    return street


def _privshop():
    from . import privshop

    return privshop


BEHAVIORS = {
    "gossip": (w_gossip, r_gossip),
    "speculate": (w_speculate, r_speculate),
    "drink": (w_drink, r_drink),
    "gamble": (w_gamble, r_gamble),
    "borrow": (w_borrow, r_borrow),
    "medicine": (w_medicine, r_medicine),
    "steal": (w_steal, r_steal),
    "help": (w_help, r_help),
    "fight": (w_fight, r_fight),
    "report": (w_report, r_report),
    "flee": (w_flee, r_flee),
    "approach": (w_approach, r_approach),
    "grief": (w_grief, r_grief),
    "work": (w_work, r_work),
    "bribe": (w_bribe, r_bribe),
    "quarrel": (lambda w, n: _street().w_quarrel(w, n), lambda w, n: _street().r_quarrel(w, n)),
    "idle": (lambda w, n: 4.0, lambda w, n: None),
}
