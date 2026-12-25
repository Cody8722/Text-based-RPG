"""結果句照當下的狀態組出來（第六輪試玩第 7 項）。

原本坊門說情成功、說情不成、翻牆摔下、打聽痕跡沒問到，各只有一兩句固定的話，長局裡同一句重複十幾次。
重複的根源是「同一種結果永遠套同一句」；這裡改成由當下的狀態決定句子的每一截：

- 坊門說情：今晚在這道門前是第幾回敲、以前在這裡敲過幾回、鎮上認不認得你（bonds.stage，也就是說情的機率加成）、
  是不是去請大夫抓藥（night.errand）、下不下雨、門是哪一坊的。
- 翻牆：今晚第幾回爬、身手好不好（說到的就是擲骰用的那個數）、下不下雨（牆滑）、摔完身子剩多少。
- 打聽痕跡（失竊那天、剛才有沒有人經過）：眼前有幾個人可以問、這裡的痕跡還剩多少（trails.strength，
  就是擲骰用的那個數）、事情過了幾天、已經問過幾個地方。

一樣的狀態寫出一樣的話；狀態變了（又敲了一回、換了個地方問、下雨了），話就跟著變。
這一層只讀狀態、組句子：不擲骰、不碰 world.rng、不改世界狀態。次數從隱藏的擲骰紀錄（_roll_log）與玩家自己的紀錄數。
"""

from __future__ import annotations

from .content import text as T

CN = "一二三四五六七八九十"


def _nth(k: int) -> str:
    """第幾回：第二回。"""
    return CN[k - 1] if 1 <= k <= 10 else "好幾"


def _count(k: int) -> str:
    """幾回：兩回。"""
    return "兩" if k == 2 else _nth(k)


def _rolls(w, tag: str, **match) -> list[dict]:
    return [r for r in w.flags.get("_roll_log", []) if r.get("tag") == tag and all(r.get(k) == v for k, v in match.items())]


def ward_name(w, here: str | None, dest: str | None) -> str:
    """要過的是哪一坊的門：人在坊裡就是這一坊的門，從大街進坊就是那一坊的門。"""
    from . import night

    for loc in (here, dest):
        b = night.block_of(w, loc)
        if b:
            blk = next((x for x in w.map.get("blocks", []) if x["id"] == b), None)
            if blk and blk.get("name"):
                return blk["name"]
    return ""


# ---------------------------------------------------------------- 坊門說情
def plead_text(w, ok: bool, here: str, dest: str) -> str:
    """說情的結果（擲骰已經擲完、記進 _roll_log 之後呼叫）。"""
    from . import bonds, night

    tonight = len(_rolls(w, "ward_plead", day=w.day, period=w.period, place=here))   # 含這一回
    before = len(_rolls(w, "ward_plead", place=here)) - tonight                          # 以前的夜裡
    stage = bonds.stage(w)
    errand = night.errand(w, "player", dest)
    rain = w.weather == "雨"
    ward = ward_name(w, here, dest)
    gate = f"{ward}的坊門" if ward else "坊門"

    # 敲門的那一截：今晚第幾回、下不下雨
    if tonight <= 1:
        knock = f"你冒著雨敲{gate}" if rain else f"你上前敲{gate}"
        knock += "，敲了好一陣" if before == 0 else "，這道門你不是頭一回敲了"
    else:
        knock = f"你第{_nth(tonight)}回去敲{gate}"
    # 裡頭的人怎麼回：認不認得你、是不是急事、今晚是不是又來了
    if ok:
        if errand:
            reply = "你說是急著去抓藥，裡頭的人沒再多問，把閂拉開一條縫放你過去。"
        elif tonight > 1:
            reply = "裡頭的人被吵得沒法子，罵了一句，到底還是把閂拉開了。"
        elif stage >= 2:
            reply = "裡頭的人一聽是你，嘟囔了一句「這麼晚」，就把閂拉開了。"
        elif before:
            reply = "裡頭的人聽出又是你這個外地人，嘆了口氣，把閂拉開一條縫。"
        else:
            reply = "裡頭的人隔著門盤問了半天你是哪來的，最後才嘀咕著把閂拉開一條縫。"
    else:
        if tonight > 1:
            reply = "裡頭的人不耐煩了：「還敲？天亮再說！」再也沒了聲音。"
        elif errand:
            reply = "你說是急著去抓藥，裡頭的人猶豫了一下，還是說夜禁了不能開。"
        elif stage >= 2:
            reply = "裡頭的人認得你的聲音，還是隔著門板說：「夜禁了，誰來都一樣，天亮再走。」"
        elif before:
            reply = "裡頭的人一聽又是你，連話都懶得多說，就是不開。"
        else:
            reply = "裡頭的人隔著門板問你是哪來的，一聽是外地人，說什麼也不肯開。"
    return knock + "。" + reply


# ---------------------------------------------------------------- 翻牆
def climb_fall_text(w, here: str, prowess: float, hurt: int) -> str:
    """翻牆沒翻過去（擲骰之後、扣完身子之後呼叫）。"""
    tonight = len(_rolls(w, "ward_climb", day=w.day, period=w.period, place=here))
    falls = len([r for r in _rolls(w, "ward_climb") if not r.get("hit")])      # 含這一回
    rain = w.weather == "雨"
    hp = w.player["health"]
    if rain:
        how = "牆頭的磚被雨淋得又濕又滑，你手一滑"
    elif prowess < 3:
        how = "你攀著牆頭往上撐，胳膊使不上勁"
    elif prowess < 6:
        how = "你攀上了牆頭，跨腿的時候腳下一空"
    else:
        how = "你三兩下就攀上了牆頭，偏偏踩鬆了一塊磚"
    if tonight > 1:
        again = f"，今晚這已經是第{_nth(tonight)}回了"
    elif falls > 1:
        again = f"，翻牆你已經摔過{_count(falls - 1)}回，還是沒學乖" if falls <= 4 else "，這牆跟你八字不合"
    else:
        again = ""
    if hp < 30:
        land = "，重重摔在地上，眼前一陣發黑，半天爬不起來"
    elif hurt >= 3:
        land = "，摔了下來，蹭破了一塊皮"
    else:
        land = "，跌了下來，手掌擦得火辣辣的"
    return how + land + again + "。"


def climb_ok_text(w, here: str, dest: str) -> str:
    """翻過去了、沒人看見。照下不下雨、牆那邊有沒有人、翻過幾回寫。"""
    from .player import asleep

    done = len([r for r in _rolls(w, "ward_climb") if r.get("hit")]) - 1       # 以前翻過去的
    rain = w.weather == "雨"
    awake = [x for x in w.present_npcs(dest) if not asleep(w, x) and not w.npcs[x].get("bedridden")]
    if rain:
        land = "雨聲把落地的動靜都蓋了過去"
    elif awake:
        land = "牆那邊還有人家亮著燈，你貼著牆根等了一會兒，沒人往外看"
    else:
        land = "落地時四下黑漆漆的，一點動靜也沒有"
    if done >= 2:
        return f"翻牆你已經熟門熟路，攀上牆頭一翻就過去了，{land}。"
    if done == 1:
        return f"你照上回的法子攀著牆頭翻了過去，{land}。"
    return f"你攀著牆頭翻了過去，{land}。"


# ---------------------------------------------------------------- 打聽沒問到
def _asked_people(w, loc: str, exclude=()) -> list[str]:
    from .player import asleep

    return [x for x in w.present_npcs(loc) if x not in exclude and not w.npcs[x].get("bedridden") and not asleep(w, x)]


def trail_miss_text(w, loc: str, strength: int, age: int, places_asked: int, exclude=()) -> str:
    """問失竊那天有沒有人看見，沒問到。strength：這裡的痕跡（0～100），age：事情過了幾天。"""
    from .content.locations import NIGHT_PERIODS

    people = _asked_people(w, loc, exclude)
    if not people:
        head = "這個時辰四下沒有人，你在暗處站了一會兒" if w.period in NIGHT_PERIODS else "四下沒有人可以問，你在這附近轉了一圈"
        return head + "，什麼也沒打聽到。"
    many = len(people) > 2
    who = (T.seen_name(w, people[0]) if len(people) == 1 else
           f"{T.seen_name(w, people[0])}跟旁邊的人" if len(people) == 2 else f"你問了一圈，連{T.seen_name(w, people[0])}在內，大家")
    where = "你又換了個地方問，" if places_asked > 1 else ""
    if age >= 3:
        verb, why = "說", f"那是{_days(age)}前的事了，誰還記得那天誰打這兒過"
    elif strength <= 0:
        verb, why = "說", "那一陣子這附近沒什麼人走動，沒人瞧見"
    elif strength < 30:
        verb, why = "想了半天，只說", "好像有人走過，是誰就說不上來了"
    else:
        verb, why = "說", "那時候確實有人來來去去，偏偏誰也沒留意是哪一個"
    if many and verb == "說":
        verb = "都說"
    return f"{where}{who}{verb}{why}。"


def trace_miss_text(w, loc: str, nid: str, who: str, strength: int, times_here: int) -> str:
    """問某人剛才有沒有打這兒經過，沒問到。who：玩家怎麼叫這個人。回話的是眼前實際在的人，認不認得那個人說法不一樣。"""
    people = _asked_people(w, loc, (nid,))
    again = "又" if times_here > 1 else ""
    if not people:
        from .content.locations import LOCATIONS, NIGHT_PERIODS

        place = LOCATIONS.get(loc, {}).get("name", "這裡")
        when = "夜裡" if w.period in NIGHT_PERIODS else "這會兒"
        return f"{place}{when}沒有人可以問，你{again}在路口張望了一會兒，看不出{who}有沒有打這兒經過。"
    first = people[0]
    ans = T.seen_name(w, first)
    knows = nid in (w.npcs[first].get("opinions") or {})
    if strength <= 0:
        tail = f"說今天沒見著{who}打這兒過" if knows else f"說沒留意{who}有沒有打這兒過"
        others = "，旁邊的人也跟著搖頭" if len(people) > 1 else ""
    elif strength < 30:
        tail = f"想了想，說好像見過{who}，再細問又說記不清是什麼時候了"
        others = "，旁人也說不準" if len(people) > 1 else ""
    else:
        tail = f"說剛才是有人打這兒過去，沒看清是不是{who}"
        others = "，旁人只顧著忙自己的" if len(people) > 1 else ""
    return f"你{again}問了問，{ans}{tail}{others}。"


def trace_hit_text(w, loc: str, nid: str, who: str, where: str, when: str = "剛才") -> str:
    """問到了：眼前有人就是那個人說的；沒人可問，是自己從路上的動靜看出來的。when 是他打這兒過的時候（痕跡層記下的離開時刻）。"""
    people = _asked_people(w, loc, (nid,))
    if people:
        return f"{T.seen_name(w, people[0])}說，{when}是看見{who}打這兒過，{where}。"
    return f"四下沒有人可以問，你看了看路上的泥印，{who}{when}八成是打這兒過，{where}。"


def _days(k: int) -> str:
    return f"{_count(k)}天" if 1 <= k <= 10 else "好些天"


# ---------------------------------------------------------------- 走到關著的坊門前、轉身回去
# 原本是 #103 留下的輪替：GATE_SHUT 四句、GATE_AGAIN 五句、GATE_LEAVE 五句輪著說。輪替只是把同一句拆成幾句，
# 說的內容跟當下無關（下雨、剛被拒、剛摔下來、是去抓藥、今晚第幾回到這門前，句子都一樣）。
# 這裡改成跟說情、翻牆同一個做法：每一截都由當下的狀態決定。

def gate_visit(w, here: str) -> int:
    """今晚走到這道門前第幾回（含這一回）；今晚頭一回時，順便記下這是第幾個晚上在這道門前被擋住。
    措辭的記性：放 World.text，不進世界狀態。"""
    rec = w.text.get("gate_visits")
    if not isinstance(rec, dict) or rec.get("day") != w.day:
        rec = w.text["gate_visits"] = {"day": w.day, "places": {}}
    rec["places"][here] = rec["places"].get(here, 0) + 1
    if rec["places"][here] == 1:
        nights = w.text.setdefault("gate_nights", {})
        nights[here] = nights.get(here, 0) + 1
    return rec["places"][here]


def _nights(w, here: str) -> int:
    """第幾個晚上在這道門前被擋住（含今晚）。"""
    return (w.text.get("gate_nights") or {}).get(here, 0)


def _visits(w, here: str) -> int:
    rec = w.text.get("gate_visits")
    if not isinstance(rec, dict) or rec.get("day") != w.day:
        return 0
    return rec["places"].get(here, 0)


def _tonight(w, here: str) -> dict:
    """今晚在這道門前已經發生過的事（從隱藏的擲骰紀錄數，只讀）。"""
    rows = [r for r in w.flags.get("_roll_log", []) if r.get("day") == w.day and r.get("period") == w.period
            and r.get("place") == here]
    return {"plead_no": sum(1 for r in rows if r["tag"] == "ward_plead" and not r.get("hit")),
            "fell": sum(1 for r in rows if r["tag"] == "ward_climb" and not r.get("hit"))}


def _until_dawn(w) -> str:
    """深夜這個時辰過了多少：離天亮還遠還是快了。"""
    from .world import TICKS_PER_PERIOD

    into = w.clock % TICKS_PER_PERIOD
    if into <= 1:
        return "夜禁才開始沒多久，離天亮還早"
    if into >= TICKS_PER_PERIOD - 2:
        return "東邊的天色已經有點發灰，再熬一會兒門就開了"
    return "離天亮還有好一陣"


def _inside(w, dest: str) -> str:
    """門那頭有沒有人醒著：有就透出一點燈光，沒有就黑沉沉的（照門那頭實際在的人）。"""
    if _asked_people(w, dest):
        return "門縫裡還漏出一點燈光"
    return "門縫裡透不出一點光"


def _awake_here(w, here: str) -> list[str]:
    return _asked_people(w, here)


def gate_shut_text(w, here: str, dest: str, aim: str) -> str:
    """走到關著的坊門前（還沒選說情、翻牆或回頭）。here：玩家所在；dest：門那頭的下一站；aim：真正要去的地方。"""
    from . import bonds, night
    from .player import prowess

    n = gate_visit(w, here)
    ward = ward_name(w, here, dest)
    gate = f"{ward}的坊門" if ward else "坊門"
    rain = w.weather == "雨"
    done = _tonight(w, here)
    errand = night.errand(w, "player", aim)

    if n == 1:
        nights = _nights(w, here)
        inside = _inside(w, dest)
        people = _awake_here(w, here)
        if not people:
            around = "四下一個人也沒有"
        elif len(people) == 1:
            around = f"附近只有{T.seen_name(w, people[0])}還沒睡"
        else:
            around = "附近還有幾個人沒睡"
        if errand and aim == "pharmacy":
            hint = "你是急著去抓藥的，這個理由守門的多半聽得進去"
        elif errand:
            hint = "你身上帶著病，這個理由守門的多半聽得進去"
        elif bonds.stage(w) >= 2:
            hint = "這一帶認得你的人不少，敲門說說情興許能過"
        elif prowess(w) >= 6:
            hint = "牆不算高，憑你的身手翻過去不難"
        else:
            hint = "鎮上還沒幾個人認得你，敲門未必有人肯開"
        wet = "雨水順著門板往下淌，" if rain else ""
        if nights <= 1:
            # 頭一回在夜裡碰上這道門關著：整個交代（門怎麼關的、離天亮多久、身邊有誰、能怎麼辦）
            return f"得出入{gate}。{wet}門閂從裡頭插上了，{inside}。{_until_dawn(w)}，{around}。{hint}。"
        # 以前的晚上也在這道門前被擋過：從「第幾個晚上」說起，眼前的樣子併成一句；能怎麼辦頭一晚已經交代過
        return f"得出入{gate}，這是你第{_nth(nights)}個晚上被這道門擋住，{wet}{inside}，{_until_dawn(w)}，{around}。"
    # 今晚又走到這道門前：說的是這一回跟上一回之間變了什麼，再加上今晚第幾回
    since = _since(done)
    count = f"這是今晚第{_nth(n)}回走到這道門前"
    wet = "，門板還在淌水" if rain else ""
    return f"{gate}還閂著{wet}，" + (f"{since}，{count}。" if since else f"{count}。")


def _since(done: dict) -> str:
    if done["plead_no"]:
        return "剛才敲門沒人肯開" if done["plead_no"] == 1 else f"今晚敲了{_count(done['plead_no'])}回都沒人肯開"
    if done["fell"]:
        return "牆根下還留著你剛才蹭下來的磚灰"
    return ""


def gate_leave_text(w, here: str, aim: str) -> str:
    """在關著的坊門前轉身回去。"""
    from . import night
    from .content.locations import LOCATIONS

    n = _visits(w, here)
    done = _tonight(w, here)
    rain = w.weather == "雨"
    place = LOCATIONS.get(here, {}).get("name", "原處")
    if done["fell"]:
        head = "摔疼的地方還在發燙"
    elif done["plead_no"]:
        head = "門是敲不開了"
    else:
        head = "你在門前站了一會兒"
    if n > 1:
        head += f"，今晚這已是第{_nth(n)}回在這道門前折返"
    go = f"{'冒著雨' if rain else '轉身'}退回{place}"
    if aim == "pharmacy":
        after = "藥只好等天亮再去抓了"
    elif aim and night.errand(w, "player", aim):
        after = f"拖著病，去{LOCATIONS.get(aim, {}).get('name', '那裡')}的事也只好等天亮"
    elif aim:
        after = f"去{LOCATIONS.get(aim, {}).get('name', '那裡')}的事只好等天亮"
    else:
        after = "這趟只好等天亮再走"
    return f"{head}，{go}，{after}。"


# ---------------------------------------------------------------- 天快黑：坊門快關了的樣子
def dusk_text(w, stage: int, left: int, loc: str, leaving: list[str], bed: str, way, end: str | None = None) -> str:
    """離上閂剩 left 格時看到、聽到的（night.dusk_before 在玩家動手前讀完狀態才呼叫）。
    stage：DUSK_SIGNS 的哪一通鼓（None＝鼓還沒擂，只是這一步會跨過上閂）；leaving：眼前收拾著要過坊的人；bed：今晚落腳處；way：(要過幾道坊門, 要走幾格) 或 None。"""
    from . import night
    from .content.locations import LOCATIONS
    from .player import time_label

    when = time_label(left)
    if stage is None and left <= night.DUSK_SIGNS[0]:
        # 這一通鼓先前說過了，這一步做下去會跨過上閂那一刻：再說一次還剩多久
        drum = f"暮鼓還擂著，坊門再過{when}就要上閂"
    elif stage is None:
        # 暮鼓還沒擂（這一步做下去會跨過上閂那一刻，動手前先算一算）
        drum = f"離坊門上閂還有{when}"
    elif stage == night.DUSK_SIGNS[0]:
        drum = ("隔著雨聲，" if w.weather == "雨" else "") + f"遠處擂起了暮鼓，一通接一通，坊門再過{when}就要上閂"
    else:
        drum = f"暮鼓的最後一通快擂完了，坊門再過{when}就要上閂"
    parts = [drum]
    if len(leaving) == 1:
        parts.append(f"{T.seen_name(w, leaving[0])}收拾起東西，看樣子要趕在關門前過坊")
    elif len(leaving) == 2:
        parts.append(f"{T.seen_name(w, leaving[0])}和{T.seen_name(w, leaving[1])}收拾起東西，看樣子要趕在關門前過坊")
    elif leaving:
        parts.append("身邊好幾個人收拾起東西，看樣子要趕在關門前過坊")
    if way and way[0]:
        name = LOCATIONS.get(bed, {}).get("name", "落腳的地方")
        gates = "一道坊門" if way[0] == 1 else f"{_count(way[0])}道坊門"
        # 這一步本來就要走到別處：路照走到的那裡算（走的這段時間也扣掉）
        moving = end and end != loc
        frm = f"到了{LOCATIONS.get(end, {}).get('name', '那裡')}，再去{name}還" if moving else f"從這裡去{name}"
        spare = left - (player_step_ticks(w, loc, end) if moving else 0)
        if way[1] <= spare:
            parts.append(f"{frm}要過{gates}，{'走快些' if moving else '現在動身'}還趕得上")
        else:
            parts.append(f"{frm}要過{gates}，照這腳程是趕不上關門了")
    return "。".join(parts) + "。"


def player_step_ticks(w, src: str, dst: str) -> int:
    from . import townmap

    return townmap.move_ticks(w, src, dst) or 0


def dusk_shut_text(w, since: int, bed: str, way) -> str:
    """這一步做的時候坊門上了閂（night.dusk_after 讀完狀態才呼叫）。since：上閂到現在幾格。"""
    from .content.locations import LOCATIONS
    from .player import time_label
    from .world import TICKS_PER_PERIOD

    if since <= 1:
        head = "就在這時候，遠處坊門上了閂"
    elif since < TICKS_PER_PERIOD:
        head = f"坊門上閂已經有{time_label(since)}了"
    else:
        head = "坊門早就上了閂"
    if way and way[0]:
        name = LOCATIONS.get(bed, {}).get("name", "落腳的地方")
        gates = "一道坊門" if way[0] == 1 else f"{_count(way[0])}道坊門"
        return f"{head}，從這裡去{name}隔著{gates}。"
    return f"{head}。"


# ---------------------------------------------------------------- 關在門外：塞錢、借宿
def _who_inside(w, nid: str | None, fallback: str) -> str:
    """門那頭、屋裡的人怎麼叫：認得的叫名字（旁白照認得規則），不認得只說是誰的聲音。"""
    if not nid:
        return fallback
    if nid in w.player["met"]:
        return T.seen_name(w, nid)
    return fallback


def bribe_text(w, ok, keeper: str | None, here: str, dest: str) -> str:
    """塞錢給守坊門的（擲完骰才呼叫）。ok=None：門那頭沒人應、或身上的錢不夠了，骰也沒擲。"""
    from . import night

    ward = ward_name(w, here, dest)
    gate = f"{ward}的坊門" if ward else "坊門"
    rain = "，雨水順著手腕往袖子裡灌" if w.weather == "雨" else ""
    who = _who_inside(w, keeper, "門那頭的人")
    if ok is None:
        if keeper is None:
            return f"你把錢捏在手裡，在{gate}前叫了幾聲，門那頭沒有人應。"
        return f"你摸了摸錢袋，連{night.BRIBE}文也湊不齊，只好把手縮了回來。"
    tonight = len(_rolls(w, "ward_bribe", day=w.day, period=w.period, place=here))
    head = f"你把{night.BRIBE}文錢從{gate}的門縫底下塞過去{rain}" if tonight <= 1 else f"你又往{gate}的門縫裡塞錢"
    if ok:
        return f"{head}。{who}掂了掂，沒多說什麼，把閂拉開一條縫放你過去。"
    if tonight > 1:
        return f"{head}，{who}這回連錢也不接，又推了回來。"
    return f"{head}。{who}把錢推了回來：「深更半夜的，這門不能開。」"


def lodge_text(w, ok, host: str | None, here: str) -> str:
    """就近求借宿（擲完骰才呼叫）。ok=None：沒人應、或錢不夠了，骰也沒擲。"""
    from . import night
    from .content.locations import LOCATIONS

    place = LOCATIONS.get(here, {}).get("name", "近處")
    if ok is None:
        if host is None:
            return f"你在{place}敲了一圈門，沒有一扇肯開。"
        return f"你摸了摸錢袋，連{night.LODGE_PRICE}文也湊不齊，借宿的話就說不出口了。"
    who = _who_inside(w, host, "屋裡的人")
    if ok:
        return f"你在{place}敲門，求借宿一晚，說好給{night.LODGE_PRICE}文。{who}披著衣裳出來看了你一眼，側身讓你進去了。"
    from .player import asleep as _asleep

    asleep = "被吵醒了，隔著門板含含糊糊地" if host in w.npcs and _asleep(w, host) else "隔著門板"
    return f"你在{place}敲門，求借宿一晚。{who}{asleep}回了一句家裡擠不下，就再沒了聲響。"


def lodge_sleep_text(w, host: str, here: str) -> str:
    """借宿那一夜（do_sleep 入睡那一句）。"""
    from .content.locations import LOCATIONS

    place = LOCATIONS.get(here, {}).get("name", "屋裡")
    who = _who_inside(w, host, "主人家")
    rain = "，聽著外頭的雨聲" if w.weather == "雨" else ""
    return f"{who}在{place}的角落給你鋪了塊草蓆。你和衣躺下{rain}，一覺睡到天亮。"
