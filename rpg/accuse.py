"""跟捕頭指認嫌犯：說出口的話有分量，也有後果。

- 同一樁案子、同一個人只說一次；說過的會被擋下。一再改口指認別人，捕頭對你的信任一次比一次少——
  他不知道真相，他只聽得出你說的話前後不一。改口到第三個人，這件事會在鎮上傳開。
- 被你指認的人會被捕頭叫去問話，知道是你說的。他自己知道有沒有做（只讀他自己的知識）：
  冤枉的人記仇，而且逢人喊冤；真做了的人也不會給你好臉色。在乎他的人聽到你的指認，先懷疑的是你。
- 案子真的破了（贓款從真正的賊身上搜出來）：指對了，捕頭與失主記你一功，全鎮都聽說；
  指錯了，就是誣告——被冤枉的人、捕頭、聽說這件事的街坊都會記得。
  案子破錯人（冤獄）時，沒有人知道真相，世界也不會替你揭曉；被關的人只知道是誰在背後說他。

- 指認之後兩天的清晨，捕頭一定給個說法（3 天內結案）：被指認的人真拿了錢，捕頭有一定機會把贓款搜出來、
  當場抓人（機率看捕頭信不信你、你改過幾次口）；搜不出來（不管他有沒有做），就是「查無實據」——
  這個人在這樁案子裡算洗清了，捕頭差人捎話給你。查無實據不等於清白，世界不替你揭曉。
- 改口指認別人有代價：捕頭的信任掉得更多、你後來說的話在他那裡分量更輕（懷疑分數、搜贓機率都打折），
  前頭查過的人已經洗清，輪流指認換不到答案。

所有結果都由白盒規則決定（誰知道什麼、誰在乎誰）；玩家只看到自己聽得到的部分。
"""

from __future__ import annotations

from . import office
from . import sim, speech
from .content import text as T

CRIME_TYPES = ("theft", "theft_report", "caught_stealing")
SHIFT_COST = (8, 14)          # 第二個、第三個以後的人：捕頭對你的信任掉多少
SHIFT_AFTER_DROP = 4          # 前一個人已經查無實據了還改口：再多掉這麼多
WILD_AT = 3                   # 同一樁案子指認到第幾個人，這件事會在鎮上傳開
INQUIRY_DAYS = 2              # 指認後第幾天清晨，捕頭一定給個說法（3 天內結案）
FIND_BASE = 45                # 被指認的人真拿了錢：捕頭搜得出贓款的基本機率（%）
FIND_SHIFT = 15               # 每改口一次，搜贓機率少這麼多
SHIFT_WEIGHT = 12             # 每改口一次，這句指認在捕頭的懷疑分數裡少這麼多分

DROPPED = ["{z}差人捎話給你：「{a}那邊問過了，查無實據。這事先擱著，有真憑實據再來說。」",
           "巡檢所的人捎來{z}的話：「{a}問過了，搜不出東西。你要是只憑猜，往後少說兩句。」"]
FOUND = "{z}差人捎話給你：「{a}那邊搜過了——贓款就在身上。人已經帶回巡檢所。」"

FIRST = "{z}瞇起眼睛看了你一會兒：「{r}？……我會查。可你要是冤枉好人，可別怪我不客氣。」"
REPEAT = ["{z}抬了抬眼皮：「{r}？你已經說過了。同一句話說兩遍，不會更像真的。」",
          "{z}擺擺手：「{r}的事，你已經說過了。我記著呢。」"]
SHIFT = ["{z}放下手裡的冊子：「上回你說是{p}，這回又成了{r}？你到底看見了什麼？」",
         "{z}皺起眉頭：「前頭才咬定{p}，現在換成{r}——你說的話，我得打個折扣了。」"]
WILD = ["{z}啪地合上冊子：「一會兒{ps}，現在又是{r}——你是來報案的，還是來攪局的？」",
        "{z}冷笑一聲：「{ps}，再加上{r}。照你這麼說，全鎮的人都偷過錢。」"]


def _say(w, nid, text):
    sim.beat(w, "speech", text, None)
    w.feed[-1]["speaker"] = nid


def player_claims(w, crime: str) -> list[str]:
    """玩家為這樁案子指認過的人，依先後（玩家自己記得自己說過什麼）。"""
    out = []
    for fid in w.player.get("deeds", []):
        f = w.facts.get(fid)
        if f and f["type"] == "accusation" and f["roles"].get("accuser") == "player" and f["data"].get("crime") == crime:
            r = f["roles"].get("accused")
            if r not in out:
                out.append(r)
    return out


def player_accusations(w, crime: str) -> list[dict]:
    return [w.facts[f] for f in w.player.get("deeds", []) if f in w.facts and w.facts[f]["type"] == "accusation"
            and w.facts[f]["roles"].get("accuser") == "player" and w.facts[f]["data"].get("crime") == crime]


def crime_of(rep: dict) -> str:
    return rep["data"].get("crime", rep["id"])


def accuse(w, nid: str, report_id: str, ref: str):
    """玩家跟捕頭說：偷某人錢的是 ref。"""
    from .player import deed

    rep = w.facts.get(report_id)
    if not rep or ref not in w.npcs:
        return
    victim = rep["roles"]["victim"]
    crime = crime_of(rep)
    prior = player_claims(w, crime)
    z, r = w.name(nid), w.name(ref)
    if ref in prior:
        _say(w, nid, T.fill(speech.pick(w, nid, REPEAT), z=z, r=r))
        return
    true_thief = w.facts[crime]["roles"].get("thief") if crime in w.facts else None
    loc = w.player["location"]
    witnesses = sim.witnesses_at(w, loc, exclude=(nid, "player"), notice_pct=60)
    fid = w.add_fact("accusation", {"accuser": "player", "accused": ref, "victim": victim}, place=loc,
                     data={"crime": crime, "shift": len(prior)}, secrecy="public", importance=3,
                     truth=(ref == true_thief), log=False, witnesses=witnesses)
    deed(w, fid)
    w.learn(office.captain(w), fid, "player")
    # 捕頭會在兩天後的清晨給個說法（daily → conclude）
    w.flags.setdefault("_inquiries", []).append({"fid": fid, "accused": ref, "crime": crime, "victim": victim,
                                                 "due": w.day + INQUIRY_DAYS, "shift": len(prior)})
    if not prior:
        _say(w, nid, T.fill(FIRST, z=z, r=r))
        return
    if any(_dropped(w, crime, x) for x in prior):
        w.adjust_opinion(office.captain(w), "player", -SHIFT_AFTER_DROP)
    if len(prior) == 1:
        w.adjust_opinion(office.captain(w), "player", -SHIFT_COST[0])
        _say(w, nid, T.fill(speech.pick(w, nid, SHIFT), z=z, p=w.name(prior[0]), r=r))
        return
    w.adjust_opinion(office.captain(w), "player", -SHIFT_COST[1])
    _say(w, nid, T.fill(speech.pick(w, nid, WILD), z=z, ps="、".join(w.name(x) for x in prior[-3:]), r=r))
    if len(prior) + 1 == WILD_AT:     # 只傳一次：「那個外地人一連咬了三個人」
        wid = w.add_fact("wild_accusations", {"accuser": "player", "victim": victim}, place=loc,
                         data={"count": len(prior) + 1, "crime": crime}, secrecy="public", importance=3,
                         causes=[fid], log=False, known_by=[office.captain(w)], witnesses=witnesses)
        deed(w, wid)
        w.flags.setdefault("_town_news", []).append(wid)


# ---------------------------------------------------------------- 每天清晨：捕頭把被指認的人叫去問話
def daily(w):
    if not w.free(office.captain(w)):
        return
    for fid in list(w.npcs[office.captain(w)]["knows"]):
        f = w.facts.get(fid)
        if not f or f["type"] != "accusation" or f["roles"].get("accuser") != "player":
            continue
        acc = f["roles"].get("accused")
        if acc in w.npcs and w.active(acc) and fid not in w.npcs[acc]["knows"]:
            w.learn(acc, fid, office.captain(w))
    conclude(w)


def case_of(w, crime: str) -> dict | None:
    for c in w.cases.values():
        cf = w.facts.get(c["crime"])
        if c["crime"] == crime or (cf and cf["data"].get("crime") == crime):
            return c
    return None


def _dropped(w, crime: str, who: str) -> bool:
    return any(f["type"] == "inquiry_dropped" and f["roles"].get("accused") == who and f["data"].get("crime") == crime
               for f in (w.facts.get(x) for x in w.player.get("deeds", [])) if f)


def conclude(w):
    """指認滿兩天：捕頭給個說法。真拿了錢的人有機會被搜出贓款當場抓走；搜不出來就是查無實據（洗清這樁案子）。
    案子已經結了（抓到人了）就不用再說——那件事本身就會傳開。"""
    from .player import deed

    inqs = w.flags.get("_inquiries") or []
    keep = []
    for inq in inqs:
        if inq["due"] > w.day:
            keep.append(inq)
            continue
        case = case_of(w, inq["crime"])
        if case and case["status"] == "pending_arrest":
            keep.append(inq)        # 捕頭今天就要去抓人了，看完結果再說
            continue
        if case and case["status"] == "closed":
            continue
        if not w.free(office.captain(w)):
            if w.day - inq["due"] < 3:
                keep.append(inq)    # 捕頭不在（被關、出門），回來再說
            continue
        acc = inq["accused"]
        guilty = bool(case) and case.get("true_culprit") == acc
        if guilty and w.free(acc):
            pct = FIND_BASE + w.opinion(office.captain(w), "player") // 2 - FIND_SHIFT * inq.get("shift", 0)
            if w.roll(pct, "skill"):
                case["status"] = "pending_arrest"
                sim.do_arrest(w, case["id"], acc)
                if case.get("arrested") == acc:
                    sim.beat(w, "notice", T.fill(FOUND, a=w.name(acc), z=w.name(office.captain(w))))
                continue
        did = w.add_fact("inquiry_dropped", {"guard": office.captain(w), "accused": acc, "accuser": "player", "victim": inq["victim"]},
                         place="yamen", data={"crime": inq["crime"]}, secrecy="public", importance=2,
                         causes=[inq["fid"]] if inq["fid"] in w.facts else [], log=False, known_by=[office.captain(w)])
        deed(w, did)
        if case is not None:
            case.setdefault("cleared", []).append(acc)
        if acc in w.npcs and w.active(acc):
            w.learn(acc, did, office.captain(w))
        sim.beat(w, "notice", T.fill(speech.pick(w, office.captain(w), DROPPED), a=w.name(acc), z=w.name(office.captain(w))), did)
    w.flags["_inquiries"] = keep


# ---------------------------------------------------------------- 聽到玩家的指認之後
def did_it(w, who: str, crime: str | None) -> bool:
    """被指認的人自己知不知道自己做過——只讀他自己的知識。"""
    f = w.facts.get(crime) if crime else None
    return bool(f) and crime in w.npcs[who]["knows"] and w.culprit_of(f) == who


def react(w, who: str, fid: str) -> bool:
    """回傳 True 表示這個人的反應已經處理完（不走一般「聽信指控」的路）。"""
    f = w.facts[fid]
    r = f["roles"]
    t = f["type"]
    n = w.npcs[who]
    if t == "accusation":
        accused = r.get("accused")
        if who == accused:
            guilty = did_it(w, who, f["data"].get("crime"))
            w.adjust_opinion(who, "player", -12 if guilty else -25)
            w.stress(who, 6 if guilty else 12)
            n.setdefault("accused_by_player", [])
            if fid not in n["accused_by_player"]:
                n["accused_by_player"].append(fid)
            if not guilty and w.roll(40 + n["traits"]["pride"] * 5 + n["traits"]["courage"] * 2, "react", hi=95):
                # 冤枉的人逢人喊冤：這是他自己說出口的事，會被傳開
                did = w.add_fact("denial", {"who": who, "accuser": "player"}, place=n["location"],
                                 data={"crime": f["data"].get("crime"), "victim": r.get("victim")}, secrecy="public",
                                 importance=3, causes=[fid], log=False, known_by=[who])
                for o in [x for x in w.present_npcs(n["location"]) if x != who][:2]:
                    w.learn(o, did, who)
            return True
        if who not in (office.captain(w), r.get("victim")) and (accused in w.family_of(who) or w.opinion(who, accused) >= 40):
            w.adjust_opinion(who, "player", -6)     # 在乎他的人不信，先懷疑說話的人
            return True
        return False
    if t == "denial":
        if who != r.get("who") and w.opinion(who, r.get("who")) >= -10:
            w.adjust_opinion(who, "player", -4 - (4 if w.opinion(who, r.get("who")) >= 30 else 0))
        return True
    if t == "inquiry_dropped":
        if who == r.get("accused"):
            w.stress(who, -6)          # 鬆了一口氣；被指認的那筆帳照樣記著（聽到指認時已經算過）
        return True
    if t == "wild_accusations":
        if who != office.captain(w):
            w.adjust_opinion(who, "player", -2 if who == r.get("victim") else -4)
        return True
    if t == "accusation_upheld":
        if who == office.captain(w):
            w.adjust_opinion(who, "player", 10)
        elif who == r.get("victim"):
            w.adjust_opinion(who, "player", 20)
        elif who != r.get("accused") and w.opinion(who, r.get("accused")) < 40:
            w.adjust_opinion(who, "player", 3)
        return True
    if t == "false_accusation":
        accused = r.get("accused")
        if who == accused:
            w.adjust_opinion(who, "player", -15)
        elif who == office.captain(w):
            w.adjust_opinion(who, "player", -8)
        elif who == r.get("victim"):
            pass        # 失主在乎的是錢找回來了；你指錯了人，那是你跟被冤枉的人之間的事
        elif w.opinion(who, accused) > -30:
            w.adjust_opinion(who, "player", -4 - (4 if accused in w.family_of(who) or w.opinion(who, accused) >= 40 else 0))
        return True
    return False


# ---------------------------------------------------------------- 案子結了
def on_arrest(w, case: dict, suspect: str, arrest_fid: str | None):
    """捕頭抓了人之後。只有抓對了人（贓款搜得出來）才有「真相大白」；抓錯了，世界不替任何人揭曉。"""
    crime = w.facts.get(case["crime"])
    if not crime or case["type"] not in CRIME_TYPES:
        return
    crime_id = crime["id"] if crime["type"] != "theft_report" else crime["data"].get("crime", crime["id"])
    victim = case.get("victim") or crime["roles"].get("victim")
    claims = player_accusations(w, crime_id)
    correct = case.get("true_culprit") == suspect
    if not correct:
        if suspect != "player" and any(c["roles"].get("accused") == suspect for c in claims):
            w.adjust_opinion(suspect, "player", -40)
        return
    if suspect == "player":
        return
    src = w.facts.get(crime_id) or crime
    sid = w.add_fact("case_solved", {"thief": suspect, "victim": victim}, place=src["place"],
                     data={"amount": src["data"].get("amount"), "crime": crime_id}, secrecy="public", importance=3,
                     causes=[x for x in (crime_id, arrest_fid) if x], log=False,
                     known_by=[office.captain(w), suspect] + ([victim] if victim in w.npcs else []))
    news = w.flags.setdefault("_town_news", [])
    news.append(sid)
    if victim == "player":
        w.learn("player", sid, office.captain(w))
    done = set()
    for c in claims:
        acc = c["roles"].get("accused")
        if acc in done:
            continue
        done.add(acc)
        ftype = "accusation_upheld" if acc == suspect else "false_accusation"
        known = [office.captain(w)] + ([victim] if victim in w.npcs and ftype == "accusation_upheld" else []) + \
                ([acc] if ftype == "false_accusation" and acc in w.npcs else [])
        nid = w.add_fact(ftype, {"accuser": "player", "accused": acc, "victim": victim}, place=src["place"],
                         data={"crime": crime_id}, secrecy="public", importance=3, causes=[c["id"], sid], log=False,
                         known_by=known)
        news.append(nid)


# ---------------------------------------------------------------- 見面時提起
FACE_INNOCENT = ["{n}一看見你，臉就沉了下來：「聽說你跟捕頭說，偷{v}錢的是我？你可別血口噴人。」",
                 "{n}擋在你面前：「我被捕頭叫去問話了——是你說的吧？我行得正坐得直，你憑什麼？」"]
FACE_GUILTY = ["{n}斜眼看你：「聽說你在捕頭面前提到我？……外地人，少管閒事。」",
               "{n}的笑有點僵：「捕頭找我問話，說是你提的。你是不是看錯人了？」"]
FACE_FRAMED = ["{n}冷冷地看著你：「真賊抓到了。你當初跟捕頭說是我——這筆帳，我記著。」"]
HEARD_FALSE = ["{n}看了你一眼：「聽說你冤枉過{a}？說話之前，最好想清楚。」",
               "{n}：「賊抓到了，跟{a}沒關係。你那天怎麼就一口咬定是{a}？」"]
HEARD_WILD = ["{n}：「聽說你在捕頭面前，一口氣說了好幾個人是賊？」", "{n}半開玩笑：「下一個你要說誰？」"]
HEARD_DENIAL = ["{n}：「{a}到處跟人說，是你冤枉了{a}。到底怎麼回事？」"]
THANK_UPHELD = ["{n}：「賊是你指出來的吧？錢找回來了，多謝你。」", "{n}朝你拱了拱手：「那天多虧你跟捕頭說了。」"]
NOD_UPHELD = ["{n}：「聽說那個賊，是你跟捕頭指出來的？眼睛挺尖的嘛。」"]


def remark(w, nid: str) -> str | None:
    """見面時提起你的指認：被你指認的人、被你冤枉的人、失主一定會說；其他聽說的人看性子。每件事只提一次。"""
    n = w.npcs[nid]
    done = w.text.setdefault("remarked", {}).setdefault(nid, {})
    name = w.name(nid)

    def mine_first(fid):    # 跟自己切身有關的（被指認、被冤枉、自己是失主）先說
        r = (w.facts.get(fid) or {}).get("roles", {})
        return 0 if nid in (r.get("accused"), r.get("victim")) else 1

    for fid in sorted(reversed(list(n["knows"])), key=mine_first):
        f = w.facts.get(fid)
        if not f or done.get(f"fact:{fid}") or f["day"] < w.day - 8:
            continue
        r = f["roles"]
        t = f["type"]
        if t not in ("accusation", "false_accusation", "wild_accusations", "denial", "accusation_upheld") or \
                r.get("accuser") != "player":
            continue
        done[f"fact:{fid}"] = 1
        if t == "accusation":
            if r.get("accused") != nid:
                continue
            guilty = did_it(w, nid, f["data"].get("crime"))
            # 做了的人多半也喊冤：臉色不是探針，看不出誰真有做
            pool = FACE_GUILTY if guilty and not speech.chance(w, nid, 60) else FACE_INNOCENT
            return T.fill(speech.pick(w, nid, pool), n=name, v=w.name(r.get("victim")))
        if t == "false_accusation":
            if r.get("accused") == nid:
                return T.fill(speech.pick(w, nid, FACE_FRAMED), n=name)
            if speech.chance(w, nid, 45 + n["traits"]["gossip"] * 4):
                return T.fill(speech.pick(w, nid, HEARD_FALSE), n=name, a=w.name(r.get("accused")))
            continue
        if t == "accusation_upheld":
            if r.get("victim") == nid:
                return T.fill(speech.pick(w, nid, THANK_UPHELD), n=name)
            if nid != r.get("accused") and speech.chance(w, nid, 30 + n["traits"]["gossip"] * 4):
                return T.fill(speech.pick(w, nid, NOD_UPHELD), n=name)
            continue
        if t == "wild_accusations" and nid != office.captain(w) and speech.chance(w, nid, 40 + n["traits"]["gossip"] * 4):
            return T.fill(speech.pick(w, nid, HEARD_WILD), n=name)
        if t == "denial" and r.get("who") != nid and speech.chance(w, nid, 40 + n["traits"]["gossip"] * 4):
            return T.fill(speech.pick(w, nid, HEARD_DENIAL), n=name, a=w.name(r.get("who")))
    return None
