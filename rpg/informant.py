"""跟人打聽某人的下落（線人第二支）：鎮民把自己目擊簿裡的事說給你聽。

Cody 定（2026-12-22，線人設計說明選「全 A、第 2 題 B」）：
- 線人不是一種身分：任何鎮民都可以是。他知道的是自己這幾天親眼看見的（`sightings.book`）：
  誰、最後在哪、哪個時辰、常在哪、當時跟誰在一起（第 2 題 B）。
- 找人：問「這一帶誰最清楚」（對方照自己的目擊簿，說他常在這一帶看見誰），或自己常去某處、看見誰總在那裡。
- 代價以給錢為主：錢從你身上給到他手上（`w.transfer`，不憑空）；交情影響肯不肯說。
- 會出賣你：低機率擲骰，他記下「你在打聽某某」，下次跟那個人碰在同一處時說給他聽（不把誰拉到誰面前）。
- 這次不做：捕頭辦案問線人（第 7 題）。託他之後留意（第 6 題）是線人第三支，見下面「託人留意」一段。

擲骰全在「說」這一頭，看見本身不擲骰（目擊簿是世界規矩）：
- 肯不肯說：choice（交情、給了錢沒、跟被問的人交情好不好、打聽熱度）。
- 記得準不準：skill（隔幾天、見過幾次）。失手時說成他較常見到那人的另一個地方、或差一個時辰——
  錯也只錯在他真的見過那人的地方與時辰之間。
- 說謊：risk（下限 1%；收了錢、貪心、不老實的人高一點）。說的是一個他根本沒在那裡見過那人的地方，這條說法標成假的。
- 出賣你：risk（下限 1%；跟被問的人交好、嘴碎的人高一點）。
每一擲都用 `roll_logged` 記進隱藏的 `flags["_roll_log"]`（tag inform_*），日誌照這個印。

聽到的一律是一條事實（類型 sighting），經過 `World.learn` 記成「他說的版本」；見聞錄裡就是「某某說在哪看見誰」。

  python -m rpg.cli inform --seeds 20 --days 20
"""

from __future__ import annotations

from . import sightings, sim, speech
from .content import text as T
from .content.locations import PERIODS

PAY = 5                 # 塞給對方的錢（文）
WATCH_PAY = 10          # 託人之後幫忙留意某人：先塞給他的錢（文）
WATCH_DAYS = 7          # 託付的事他記著幾天；過了沒碰上就算了
WATCH_MAX = 2           # 同一個人一次最多替你留意幾個人
ACCEPT_HARDER = 40      # 答應之後幫忙留意，比當場說一句難
ENTRUST_KEEP = 10       # 玩家記著「託過誰」幾天（他早忘了也不知道；問了才知道）
TIP_DAYS = 7            # 出賣你的人記著要跟那人說幾天；過了就忘了

# 擲骰的起點（照 #126 的分類；實際範圍由 world.roll_pct 照種類夾）
WILL_BASE = 30
WILL_PAID = 30
LIE_PAID = 6
LIE_HI = 40
BETRAY_HI = 40


# ---------------------------------------------------------------- 談話選項

def talk_actions(w, nid, people: list[str]) -> list[dict]:
    """跟 nid 談話時多出來的打聽選項，跟「打聽某人」同一個子選單（群組 ask）。
    「這一帶誰最清楚」一場談話問一次；某某的下落要先打聽過某某（ask_about）才接著問，
    所以每個人在選單裡始終只佔一行（dialogue.talk_actions 照人排、整個子選單不超過 ASK_LIMIT）。
    people：玩家此刻會想打聽的人（dialogue.people_of_interest）。"""
    from .dialogue import act

    if not sightings.active(w) or w.npcs[nid]["status"] != "normal":
        return []
    p = w.player
    convo = p.get("convo") or {}
    asked = convo.get("asked", {}) if convo.get("nid") == nid else {}
    out = []
    if not asked.get("who_knows"):
        out.append(act("who_knows", "問問這一帶誰最清楚", "ask"))
    heard = T.heard_names(w)
    here = set(w.present_npcs(p["location"]))
    for ref in people:
        if ref == nid or ref not in w.npcs or ref in here or not asked.get(f"ask_about:{ref}"):
            continue      # 人就站在眼前不用問下落；還沒打聽過這個人，先列「打聽某某」
        who = T.known_label(w, ref, heard)
        state = asked.get(f"seen:{ref}")
        if not state:
            out.append(act(f"seen:{ref}", f"問問這幾天見過{who}沒有", "ask"))
        elif state == "refused" and p["money"] >= PAY and not asked.get(f"seen_paid:{ref}"):
            out.append(act(f"seen_paid:{ref}", f"塞{PAY}文給{w.name(nid)}，再問問{who}的下落", "ask"))
        elif (state == "done" or asked.get(f"seen_paid:{ref}")) and not asked.get(f"entrust:{ref}") \
                and ref not in entrusted(w, nid) and len(entrusted(w, nid)) < WATCH_MAX and p["money"] >= WATCH_PAY:
            out.append(act(f"entrust:{ref}", f"塞{WATCH_PAY}文，託{w.name(nid)}之後幫忙留意{who}", "ask"))
    for ref in sorted(entrusted(w, nid)):         # 你託過他的事：問問有消息沒（每人一行，排在前面）
        if ref in w.npcs and not asked.get(f"entrust_news:{ref}"):
            out.append(act(f"entrust_news:{ref}", f"問問託{w.name(nid)}留意的{T.known_label(w, ref, heard)}有消息沒",
                           "ask"))
    return out


def entrusted(w, nid: str) -> dict:
    """玩家記得自己託過 nid 留意誰（玩家自己的記性：他忘了沒，玩家不知道）：{被留意的人: 託的那天}。"""
    return (w.player.get("entrusted") or {}).get(nid, {})


def _forget_entrusted(w, nid: str, ref: str):
    ent = w.player.get("entrusted") or {}
    ent.get(nid, {}).pop(ref, None)
    if nid in ent and not ent[nid]:
        del ent[nid]


def _mark(w, nid, key, value=1):
    convo = w.player.setdefault("convo", {})
    if convo.get("nid") != nid:
        return
    convo.setdefault("asked", {})[key] = value


# ---------------------------------------------------------------- 擲骰的機率

def willing_pct(w, nid: str, ref: str | None, paid: bool) -> float:
    """肯不肯說（choice）。"""
    from . import bonds, prying

    n = w.npcs[nid]
    pct = WILL_BASE + w.opinion(nid, "player") / 2 + n["traits"]["gossip"] * 3 + bonds.level(w, nid) * 5
    if paid:
        pct += WILL_PAID + n["traits"]["greed"] * 2
    if ref:
        op = w.opinion(nid, ref)
        if op >= 50:
            pct -= 30          # 護著交好的人
        elif op <= -25:
            pct += 10          # 討厭的人，說說也無妨
    pct -= prying.share_penalty(w, nid)
    return pct


def accurate_pct(w, e: dict) -> float:
    """記得準不準（skill）：隔得越久、見得越少越模糊。"""
    ago = w.day - e["last"][0]
    return 90 - 12 * ago + 4 * min(e["n"], 5)


def lie_pct(w, nid: str, paid: bool) -> float:
    """說謊（risk，下限 1%）。"""
    t = w.npcs[nid]["traits"]
    pct = (10 - t["honesty"]) * 2
    if paid:
        pct += LIE_PAID + t["greed"]
    return pct


def betray_pct(w, nid: str, ref: str) -> float:
    """轉頭告訴被問的人（risk，下限 1%）。"""
    t = w.npcs[nid]["traits"]
    op = w.opinion(nid, ref)
    pct = t["gossip"] * 0.8 + max(0, op) / 5 - max(0, w.opinion(nid, "player")) / 10
    return pct


# ---------------------------------------------------------------- 說法

def when_said(w, day: int, per: int) -> str:
    ago = w.day - day
    head = {0: "今兒", 1: "昨兒", 2: "前天"}.get(ago, f"{T.cn_int(ago)}天前")
    return head + PERIODS[per]


def _place(w, loc: str) -> str:
    return sightings._place(w, loc)


def _usual(e: dict) -> str | None:
    if not e["places"]:
        return None
    return max(sorted(e["places"]), key=lambda k: e["places"][k])


def _with(e: dict, k: int = 2) -> list[str]:
    return [o for o, _ in sorted(e["with"].items(), key=lambda kv: (-kv[1], kv[0]))[:k]]


NOT_SEEN = ["「{t}？這幾天沒留意，沒見著。」", "「沒怎麼見到{t}。你問別人吧。」", "「{t}啊……這幾天倒沒碰上。」"]
REFUSE = ["「我哪知道人家去哪了。」", "「別人的行蹤，我不好亂說。」", "「這種事你問我做什麼？」"]
REFUSE_PAID = ["{n}看了一眼你手裡的錢，搖搖頭：「錢收回去，這事我不摻和。」", "{n}把你的手推回來：「不是錢的事。」"]
TAKE_PAID = ["{n}把錢收進袖子裡，左右看了看，壓低聲音說：", "{n}掂了掂那幾文錢，揣進懷裡："]
NOBODY = ["「這一帶？人來人往的，我也說不上誰清楚。」", "「我平常也不太留意這些。」"]


def h_who_knows(w, nid: str, _=None):
    """問「這一帶誰最清楚」：對方照自己的目擊簿，說他常在這一帶（同一坊、市）看見誰。"""
    from .dialogue import say
    from . import footfall

    _mark(w, nid, "who_knows")
    if not w.roll_logged("inform_who_willing", willing_pct(w, nid, None, False), "choice", who=nid):
        say(w, nid, f"{w.name(nid)}：" + speech.pick(w, nid, NOBODY))
        return
    here = footfall.zone_of_place(w, w.player["location"])
    book = sightings.book(w, nid)
    score = {}
    for seen, e in book.items():
        if seen == "player" or seen not in w.npcs or w.npcs[seen]["status"] != "normal":
            continue
        k = sum(c for loc, c in e["places"].items() if footfall.zone_of_place(w, loc) == here)
        if k:
            score[seen] = k
    top = [s for s, _ in sorted(score.items(), key=lambda kv: (-kv[1], kv[0]))[:2]]
    if not top:
        say(w, nid, f"{w.name(nid)}：" + speech.pick(w, nid, NOBODY))
        return
    names = "、".join(w.name(s) for s in top)
    say(w, nid, f"{w.name(nid)}想了想：「這一帶常見到的，是{names}。成天在這附近，誰來誰往，多半瞧在眼裡。」")


def h_seen(w, nid: str, ref: str, paid: bool = False):
    """問「這幾天見過某某沒有」。paid：塞了錢再問。"""
    from .dialogue import say
    from . import prying

    if ref not in w.npcs:
        return
    if not paid:
        mood = prying.on_ask(w, nid, ref)      # 打聽是會被看在眼裡的（跟「打聽某人」同一套熱度）
        if mood == "stonewall":
            _mark(w, nid, f"seen:{ref}", "done")
            return
    else:
        _mark(w, nid, f"seen_paid:{ref}")
    will = w.roll_logged("inform_willing", willing_pct(w, nid, ref, paid), "choice", who=nid, about=ref, paid=paid)
    if not will:
        _mark(w, nid, f"seen:{ref}", "refused")
        if paid:
            sim.beat(w, "action", T.fill(speech.pick(w, nid, REFUSE_PAID), n=w.name(nid)))
        else:
            say(w, nid, f"{w.name(nid)}：" + speech.pick(w, nid, REFUSE))
        _maybe_betray(w, nid, ref)
        return
    _mark(w, nid, f"seen:{ref}", "done")
    lead = ""
    if paid:
        got = w.transfer("player", nid, PAY, why="inform")
        w.add_fact("help_money", {"giver": "player", "receiver": nid}, place=w.player["location"],
                   data={"amount": got, "for": "inform"}, secrecy="private", importance=1, known_by=[nid], log=False)
        lead = T.fill(speech.pick(w, nid, TAKE_PAID), n=w.name(nid))
    e = sightings.book(w, nid).get(ref)
    if e is None:
        line = T.fill(speech.pick(w, nid, NOT_SEEN), t=w.name(ref))
        if lead:
            sim.beat(w, "action", lead)
        say(w, nid, f"{w.name(nid)}：{line}")
        _maybe_betray(w, nid, ref)
        return
    day, per, place, how = e["last"]
    truth = True
    lie = w.roll_logged("inform_lie", lie_pct(w, nid, paid), "risk", lo=1, hi=LIE_HI, who=nid, about=ref, paid=paid)
    if lie:
        fake = _fake_place(w, nid, ref, place)
        if fake:
            place, how, truth = fake, "here", False
    if truth and not w.roll_logged("inform_recall", accurate_pct(w, e), "skill", who=nid, about=ref):
        wrong = _misremember(e, place, per)
        truth = wrong == (place, per)
        place, per = wrong
    fid = _tell(w, nid, ref, e, day, per, place, how, truth)
    if lead:
        sim.beat(w, "action", lead)
    say(w, nid, f"{w.name(nid)}：「{_line(w, nid, ref, e, day, per, place, how, truth)}」", facts=[fid])
    _maybe_betray(w, nid, ref)


def h_seen_paid(w, nid: str, ref: str):
    h_seen(w, nid, ref, paid=True)


def _fake_place(w, nid: str, ref: str, real: str) -> str | None:
    """說謊時說的地方：鎮上一個他這幾天根本沒在那裡見過那人的地方（照地點代號排好、用世界亂數挑）。"""
    e = sightings.book(w, nid).get(ref) or {"places": {}}
    cands = sorted(k for k in w.map.get("places", {}) if k not in e["places"] and k != real
                   and k in T.LOCATIONS)
    return w.rng.choice(cands) if cands else None


def _misremember(e: dict, place: str, per: int) -> tuple[str, int]:
    """記岔了：說成他較常見到那人的另一個地方；只見過一處就差一個時辰。"""
    others = sorted((k for k in e["places"] if k != place), key=lambda k: (-e["places"][k], k))
    if others:
        return others[0], per
    return place, (per - 1) if per > 0 else per + 1


def _tell(w, nid, ref, e, day, per, place, how, truth) -> str:
    """把他說的這件事記成一條事實（類型 sighting），玩家經過 World.learn 記成他說的版本。"""
    withs = _with(e)
    fid = w.add_fact("sighting", {"who": ref, "witness": nid}, place=place,
                     data={"how": how, "with": withs if truth else [], "usual": _usual(e) if truth else None,
                           "n": e["n"] if truth else 0},
                     secrecy="private", importance=1, truth=truth, known_by=[nid], log=False)
    f = w.facts[fid]
    f["day"], f["period"] = day, per        # 這件事說的是那一天那個時辰看見的
    w.learn("player", fid, nid)
    w.bump("inform_told" if truth else "inform_told_false")
    return fid


def _line(w, nid, ref, e, day, per, place, how, truth, head: str | None = None) -> str:
    """head：句子開頭（問下落時是「某某？」，託他留意之後回報是「你託我留意的某某，」）。"""
    who = w.name(ref)
    when = when_said(w, day, per)
    head = f"{who}？" if head is None else head
    if how == "pass":
        s = f"{head}{when}從{_place(w, place)}門前走過，我瞧見了。"
    else:
        s = f"{head}{when}在{_place(w, place)}見{'過' if head.endswith('？') else '著了'}。"
    if truth:
        # 回報的時候你也在場的話，那一刻你自己就瞧見了：不用他跟你說「跟你在一塊兒」
        withs = [o for o in _with(e) if o != nid and (head.endswith("？") or o != "player")]
        if withs and how == "here":
            names = "、".join("你" if o == "player" else w.name(o) for o in withs)
            s += f"跟{names}在一塊兒。"
        usual = _usual(e)
        if usual and usual != place and e["n"] >= 3:
            s += f"這幾天多半在{_place(w, usual)}。"
    return s


# ---------------------------------------------------------------- 出賣你

def _maybe_betray(w, nid: str, ref: str, tag: str = "inform_betray"):
    if not w.roll_logged(tag, betray_pct(w, nid, ref), "risk", lo=1, hi=BETRAY_HI, who=nid, about=ref):
        return
    fid = w.add_fact("prying", {"pryer": "player", "about": ref}, place=w.player["location"],
                     data={"askers": 1, "via": nid}, secrecy="private", importance=2, log=False, known_by=[nid])
    w.npcs[nid].setdefault("tip_off", {})[ref] = [fid, w.day]
    w.bump(tag)


def period_hook(w):
    """時辰過場：記著要跟某人說「有人在打聽你」的人，跟那人此刻在同一處、都醒著，就說給他聽。
    不挪人：兩個人照自己的作息碰上了才說；過了 TIP_DAYS 天就忘了。不擲骰（擲骰在打聽那一刻）。"""
    from . import player as P

    for nid in sorted(w.npcs):
        n = w.npcs[nid]
        tips = n.get("tip_off")
        if not tips:
            continue
        for ref in sorted(tips):
            fid, day = tips[ref]
            if w.day - day > TIP_DAYS or ref not in w.npcs or w.npcs[ref]["status"] not in ("normal", "jailed"):
                del tips[ref]
                continue
            if n["status"] != "normal" or n.get("location") is None or P.asleep(w, nid):
                continue
            r = w.npcs[ref]
            if r.get("location") == n["location"] and not P.asleep(w, ref):
                if fid in w.facts:
                    w.learn(ref, fid, nid)
                del tips[ref]
        if not tips:
            n.pop("tip_off", None)


# ---------------------------------------------------------------- 託人留意（線人第三支）
#
# Cody 定（2026-12-23，經監督頻道選 B）：玩家託某個鎮民之後幫忙留意某人。
# - 他只照自己的作息碰到才算看見（目擊簿，看見本身不擲骰）；世界不把誰挪到他或玩家身邊。
# - 回報要等他照作息碰上玩家（同一處、兩人都醒著）才說得出口；玩家也可以找他問「有消息沒」。
# - 代價：先塞 WATCH_PAY 文，錢用 w.transfer 交到他手上；他不肯就不收。
# - 擲骰：肯不肯答應 choice、會不會忘 wear（每天一擲，日子越久越容易忘）、碰上玩家時開不開口 choice（回報時機）、
#   記得準不準 skill、說謊 risk、轉頭告訴被留意的人 risk。沒有人託付的時候一擲也不擲。

ACCEPT = ["「行，我替你留意著。見著了跟你說一聲。」", "「成。我平常走動，碰上了就記著。」"]
REFUSE_WATCH = ["「這種盯人的事，我不做。」", "「別人的行蹤，我管不著。」"]
NOT_YET = ["「還沒見著。見著了再跟你說。」", "「這幾天沒碰上。我記著呢。」"]
FORGOT = ["{n}愣了一下，拍拍腦袋：「你託我的那件事……忙忘了。」", "{n}想了半天：「哎，這幾天沒顧得上留意。」"]
REPORT_LEAD = ["{n}朝你招招手，壓低聲音說：", "{n}瞧見你，湊過來小聲說："]


def accept_pct(w, nid: str, ref: str) -> float:
    """肯不肯答應（choice）：跟肯不肯說同一套（收了錢），再扣 ACCEPT_HARDER（要一直放在心上，比當場說一句麻煩）。"""
    return willing_pct(w, nid, ref, True) - ACCEPT_HARDER


def forget_pct(w, nid: str, ent: dict) -> float:
    """這一天把託付忘了（wear，記性像東西一樣會磨損，可以很低）：託了幾天、交情、性子。"""
    n = w.npcs[nid]
    days = w.day - ent["day"]
    return 4 + 3 * days - max(0, w.opinion(nid, "player")) / 15 + max(0, 5 - n["traits"].get("honesty", 5))


def report_pct(w, nid: str) -> float:
    """碰上你的時候開不開口（choice，回報時機）：嘴碎、跟你熟就說得快；不熟的人可能等下回。"""
    n = w.npcs[nid]
    return 45 + n["traits"]["gossip"] * 3 + w.opinion(nid, "player") / 4


def watched_seen(w, nid: str, ref: str, ent: dict) -> dict | None:
    """託付之後（不含託付那個時辰）nid 親眼看見 ref 的紀錄，格式同 sightings.book 的一條；沒看見就是 None。"""
    return sightings.book(w, nid, since=tuple(ent["since"])).get(ref)


def h_watch(w, nid: str, ref: str):
    """託 nid 之後幫忙留意 ref。"""
    from .dialogue import say

    if ref not in w.npcs:
        return
    _mark(w, nid, f"entrust:{ref}")
    if not w.roll_logged("watch_accept", accept_pct(w, nid, ref), "choice", who=nid, about=ref):
        say(w, nid, f"{w.name(nid)}：" + speech.pick(w, nid, REFUSE_WATCH))
        _maybe_betray(w, nid, ref, "watch_betray")
        return
    got = w.transfer("player", nid, WATCH_PAY, why="watch")
    w.add_fact("help_money", {"giver": "player", "receiver": nid}, place=w.player["location"],
               data={"amount": got, "for": "watch"}, secrecy="private", importance=1, known_by=[nid], log=False)
    w.npcs[nid].setdefault("watch", {})[ref] = {"since": [w.day, w.period], "day": w.day, "checked": w.day}
    w.player.setdefault("entrusted", {}).setdefault(nid, {})[ref] = w.day
    _mark(w, nid, f"entrust_news:{ref}")        # 剛託的，這場談話裡不用接著問有消息沒
    w.bump("watch_accepted")
    sim.beat(w, "action", T.fill(speech.pick(w, nid, TAKE_PAID), n=w.name(nid)))
    say(w, nid, f"{w.name(nid)}：" + speech.pick(w, nid, ACCEPT))
    _maybe_betray(w, nid, ref, "watch_betray")


def h_watch_news(w, nid: str, ref: str):
    """問託過的人有消息沒：他還記著、見著了就說；還沒見著就說還沒；忘了就照實說忘了。"""
    from .dialogue import say

    _mark(w, nid, f"entrust_news:{ref}")
    ent = (w.npcs[nid].get("watch") or {}).get(ref)
    if ent is None:
        _forget_entrusted(w, nid, ref)
        w.bump("watch_forgot_told")
        sim.beat(w, "action", T.fill(speech.pick(w, nid, FORGOT), n=w.name(nid)))
        return
    if watched_seen(w, nid, ref, ent) is None:
        say(w, nid, f"{w.name(nid)}：" + speech.pick(w, nid, NOT_YET))
        return
    _report(w, nid, ref, ent, lead=False)


def _report(w, nid: str, ref: str, ent: dict, lead: bool):
    """把託付之後看見的那一次說給玩家聽（記準、說謊各擲一次；說法同問下落，記成一條 sighting 事實）。"""
    from .dialogue import say

    e = watched_seen(w, nid, ref, ent)
    day, per, place, how = e["last"]
    truth = True
    if w.roll_logged("watch_lie", lie_pct(w, nid, False), "risk", lo=1, hi=LIE_HI, who=nid, about=ref):
        fake = _fake_place(w, nid, ref, place)
        if fake:
            place, how, truth = fake, "here", False
    if truth and not w.roll_logged("watch_recall", accurate_pct(w, e), "skill", who=nid, about=ref):
        wrong = _misremember(e, place, per)
        truth = wrong == (place, per)
        place, per = wrong
    fid = _tell(w, nid, ref, e, day, per, place, how, truth)
    w.facts[fid]["data"].update({"via": "watch", "since": list(ent["since"])})
    del w.npcs[nid]["watch"][ref]
    if not w.npcs[nid]["watch"]:
        del w.npcs[nid]["watch"]
    _forget_entrusted(w, nid, ref)
    w.bump("watch_reported_lead" if lead else "watch_reported_asked")
    if lead:
        sim.beat(w, "action", T.fill(speech.pick(w, nid, REPORT_LEAD), n=w.name(nid)))
    head = f"你託我留意的{w.name(ref)}，"
    say(w, nid, f"{w.name(nid)}：「{_line(w, nid, ref, e, day, per, place, how, truth, head=head)}」", facts=[fid])


def watch_hook(w):
    """時辰過場（目擊簿記完之後）：受託的人每天擲一次會不會忘；託付之後看見了那人、又照作息碰上玩家，
    擲一次這回開不開口。不挪人：他在哪、玩家在哪，都是各自照作息與玩家的動作走到的。"""
    from . import player as P

    p = w.player
    for nid in sorted(w.npcs):
        n = w.npcs[nid]
        jobs = n.get("watch")
        if not jobs:
            continue
        for ref in sorted(jobs):
            ent = jobs[ref]
            if ref not in w.npcs or w.npcs[ref]["status"] not in ("normal", "jailed") \
                    or n["status"] not in ("normal", "jailed") or w.day - ent["day"] > WATCH_DAYS:
                del jobs[ref]
                continue
            if ent["checked"] < w.day:
                ent["checked"] = w.day
                if w.roll_logged("watch_forget", forget_pct(w, nid, ent), "wear", who=nid, about=ref):
                    del jobs[ref]
                    continue
            if n["status"] != "normal" or w.pending or p.get("sleeping") or p.get("location") is None \
                    or n.get("location") != p["location"] or P.asleep(w, nid):
                continue
            if watched_seen(w, nid, ref, ent) is None:
                continue
            if w.roll_logged("watch_report", report_pct(w, nid), "choice", who=nid, about=ref):
                _report(w, nid, ref, ent, lead=True)
                break                       # 一個時辰說一件就好
        if not n.get("watch"):
            n.pop("watch", None)
    ent = p.get("entrusted") or {}
    for nid in sorted(ent):                 # 玩家自己的記性：託了很久的事也就不惦記了
        for ref in [r for r, d in ent[nid].items() if w.day - d > ENTRUST_KEEP]:
            del ent[nid][ref]
        if not ent[nid]:
            del ent[nid]
    if not ent:
        p.pop("entrusted", None)


# ---------------------------------------------------------------- 日誌（開發者用）

TAGS = ("inform_who_willing", "inform_willing", "inform_recall", "inform_lie", "inform_betray")
WATCH_TAGS = ("watch_accept", "watch_forget", "watch_report", "watch_recall", "watch_lie", "watch_betray")


def roll_stats(log: list[dict], tags=TAGS) -> dict[str, list[int]]:
    """擲骰紀錄 → {tag: [擲了幾次, 中了幾次]}。"""
    out = {t: [0, 0] for t in tags}
    for r in log:
        if r.get("tag") in out:
            out[r["tag"]][0] += 1
            out[r["tag"]][1] += 1 if r.get("hit") else 0
    return out
