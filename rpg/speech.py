"""說話層：把「事實」變成「人說出口的話」，並記得誰已經聽過、說過什麼。

為什麼需要這一層：事實（world.facts）是給規則用的紀錄體，一條一件事。直接把它塞進引號當台詞，
會變成每個人都用同一句紀錄腔講同一件事，同一個人被抓到三次就要被播報三次。這裡做三件事：

1. 故事（story）：同一個人的同一類事歸成一個故事——某人這幾天手腳不乾淨被抓到好幾回、
   之後被抓進巡檢所；同一個人的債被一路催討；同一個人的病。傳話、清晨的街談、告示、見聞錄、
   NPC 提起你做過的事，都以「故事」為單位，不再一條事實播一次。
2. 口語：同一件事，講的人是當事人、旁觀者還是聽說的，對當事人有好感還是看不順眼，
   性子是心軟、火爆還是嘴碎，講法都不同；還會帶上「什麼時候」「從哪聽來」。
3. 記性：每個 NPC 對玩家說過的句子會記住，短期內不重複；可有可無的句子用完了就不說。

這裡只做「文字選擇」，不改任何數值、不決定任何結果——好感、金錢、誰知道什麼，仍由呼叫端的白盒規則處理。
跨 NPC 共用的句子不寫死代名詞（CLAUDE.md 的規則），一律用名字或省略主詞。
"""

from __future__ import annotations

from . import office
import random

from .content import text as T

# ---------------------------------------------------------------- 記性
LINE_MEMORY = 14


def text_rng(w, owner: str) -> random.Random:
    """文字專用的亂數：由世界種子、時間、說話的人、第幾句話決定。
    挑哪個句子不消耗 world.rng——措辭怎麼變，世界的走向都完全一樣；同一個存檔讀回來，挑到的句子也一樣。"""
    n = w.text.get("said_n", 0) + 1
    w.text["said_n"] = n
    return random.Random(f"{w.seed}:{w.clock}:{owner}:{n}")


def chance(w, owner: str, pct: float) -> bool:
    return text_rng(w, owner).random() * 100 < pct


# 只是「顯示」用的措辭（選項標籤、見聞錄）：不能改變任何狀態——看一眼畫面不該讓世界不一樣
PURE_OWNERS = {"_label", "_journal"}


def pick(w, owner: str, pool: list[str], optional: bool = False, keep: int = LINE_MEMORY) -> str | None:
    """從 pool 挑一句 owner 最近沒說過的。optional=True 時全都說過就回傳 None（寧可不說，也不重複）。"""
    if not pool:
        return None
    if owner in PURE_OWNERS:
        return pool[0]
    mem = w.text.setdefault("said", {}).setdefault(owner, [])
    fresh = [x for x in pool if x not in mem]
    if not fresh:
        if optional:
            return None
        fresh = [x for x in pool if not mem or x != mem[-1]] or list(pool)
        # 全說過了：挑最久以前說的那幾句
        order = {x: i for i, x in enumerate(mem)}
        fresh.sort(key=lambda x: order.get(x, -1))
        fresh = fresh[:max(1, len(fresh) // 2)]
    line = text_rng(w, owner).choice(fresh)
    if line in mem:
        mem.remove(line)
    mem.append(line)
    del mem[:-keep]
    return line


def pick_cooled(w, owner: str, pool: list[str], days: int) -> str | None:
    """以「天」為單位的記性：pool 裡 days 天內出現過的句子不再挑；全都在冷卻就回傳 None（寧可不說）。"""
    if not pool:
        return None
    mem = w.text.setdefault("said_day", {}).setdefault(owner, {})
    for x in [x for x, d in mem.items() if w.day - d >= days]:
        del mem[x]          # 冷卻過了就忘掉，存檔不會一直長
    fresh = [x for x in pool if x not in mem]
    if not fresh:
        return None
    line = text_rng(w, owner).choice(fresh)
    mem[line] = w.day
    return line


def cn(k: int) -> str:
    return T.cn_count(k)


def event_day(w, f: dict) -> int:
    """這件事實際發生在哪一天。走樣的傳聞（truth=False）是在傳開的那天才記下的一條事實，
    但講的人說的是原本那件事：時間詞要從原本那件事發生的日子算，不是從傳聞冒出來的日子算。"""
    if f.get("rumor_of") and f["rumor_of"] in w.facts:
        return w.root_fact(f["id"])["day"]
    return f["day"]


def when(w, day: int) -> str:
    """時間詞：由事情發生的那天（event_day）和說話的這天算出來。"""
    d = w.day - day
    if d <= 0:
        return "今天"
    if d == 1:
        return "昨天"
    if d == 2:
        return "前天"
    if d <= 6:
        return "前幾天"
    return "前陣子"


def when_of(w, f: dict) -> str:
    """說到某件事時用的時間詞，順手在句子標籤記下這個詞講的是哪件事（tags.py；playcheck R5 讀）。"""
    from . import tags

    word = when(w, event_day(w, f))
    return tags.note(w, word, whens=[word, f["id"]], _day=w.day)


def namer(w, speaker: str | None, listener: str = "player"):
    def n(ref):
        if not ref:
            return "某人"
        if speaker and ref == speaker:
            return "我"
        if ref == "player":
            return "你" if listener == "player" else _called(w)
        if ref == listener:
            return "你"     # 當面講到聽的人自己（失主、被指認的人）：叫「你」，不叫他的名字
        return T.ref_name(w, ref)

    return n


def _called(w) -> str:
    from . import bonds

    return bonds.player_called(w)


# ---------------------------------------------------------------- 故事
def story_key(f: dict) -> str:
    """把一條事實歸到它所屬的故事。只看事實自己的角色——走樣的傳聞換了主角，就是另一個故事（聽的人也這麼以為）。
    被說重、說輕的版本（data["slant"]）也自成一條：同一件事的另一種說法，見聞錄並排著讓玩家自己比對。"""
    base = _story_key(f)
    return f"{base}|{f['id']}" if f["data"].get("slant") else base


def _story_key(f: dict) -> str:
    t, r = f["type"], f["roles"]
    if t == "tension" and r.get("a") and r.get("b"):
        return "feud:" + ":".join(sorted([r["a"], r["b"]]))     # 結梁子、後來淡了：同一件事的前後
    if t in ("theft", "caught_stealing"):
        return f"crime:{r.get('thief')}"
    if t == "accusation":
        return f"crime:{r.get('accused')}"
    if t == "case_solved":
        return f"crime:{r.get('thief')}"
    if t in ("accusation_upheld", "false_accusation", "wild_accusations", "denial", "inquiry_dropped"):
        return f"claims:{r.get('accuser')}"
    if t == "prying":
        return f"prying:{r.get('pryer')}:{r.get('about')}"
    if t in ("promise", "promise_kept", "promise_broken"):
        return f"promise:{r.get('promiser')}:{r.get('promisee')}"
    if t == "arrest":
        return f"crime:{r.get('suspect')}"
    if t == "release":
        return f"crime:{r.get('who')}"
    if t == "bribe":
        return f"crime:{r.get('prisoner')}"
    if t in ("theft_report", "case_cold"):      # 報失與「捕頭不查了」：同一個失主的同一件
        return f"loss:{r.get('victim')}:{f['data'].get('crime')}"
    if t in ("debt_warning", "debt_threat", "property_seized", "debt_transferred"):
        return f"debt:{r.get('debtor')}"
    if t == "debt_beating":
        return f"debt:{r.get('victim')}"
    if t in ("loan", "loan_repaid", "debt_forgiven"):
        return f"debt:{r.get('borrower')}"
    if t == "debt_paid_by":
        return f"debt:{r.get('debtor')}"
    if t == "fight":
        return "fight:" + ":".join(sorted([str(r.get("attacker")), str(r.get("victim"))]))
    if t == "quarrel":         # 吵架跟同一對人的打架是同一個故事（吵著吵著就動手）
        return "fight:" + ":".join(sorted([str(r.get("a")), str(r.get("b"))]))
    if t == "thief_stopped":
        return f"crime:{r.get('attacker')}"
    if t == "collapse":
        return f"health:{r.get('who')}"
    if t in ("lost_in_crowd", "reunited"):   # 走散跟後來怎麼找回是同一個故事
        return f"lost:{r.get('who')}"
    if t == "revenge_vow":
        return "fight:" + ":".join(sorted([str(r.get("who")), str(r.get("target"))]))
    if t in ("ill", "worse", "recovered", "death", "grieving"):
        return f"health:{r.get('who')}"
    if t == "act":
        return f"act:{r.get('target') or f['data'].get('thing') or f['id']}"
    if t in ("gamble_loss", "gamble_win"):
        return f"gamble:{r.get('who')}"
    if t in ("rent_unpaid", "evicted"):
        return f"rent:{r.get('tenant')}"
    if t in ("quit_job", "fired", "hired", "wages_unpaid"):
        return f"job:{r.get('who')}"
    return f"fact:{f['id']}"


def story_subject(key: str) -> str | None:
    fam, _, rest = key.split("|")[0].partition(":")
    if fam in ("crime", "debt", "health", "gamble", "rent", "job"):
        return rest
    if fam == "loss":
        return rest.split(":")[0]
    return None


def story_facts(w, who: str, key: str) -> list[dict]:
    """who（玩家或某個 NPC）知道的、屬於這個故事的事實，依時間排序。"""
    e = w.ent(who)
    out = [w.facts[f] for f in e["knows"] if f in w.facts and story_key(w.facts[f]) == key]
    out.sort(key=lambda f: (f["day"], f["id"]))
    return out


def stories_of(w, who: str, skip_types=("player_work",)) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for fid in w.ent(who)["knows"]:
        f = w.facts.get(fid)
        if not f or f["type"] in skip_types:
            continue
        out.setdefault(story_key(f), []).append(f)
    for v in out.values():
        v.sort(key=lambda f: (f["day"], f["id"]))
    return out


# ---------------------------------------------------------------- 單一件事的口語說法
# 佔位：角色名（依 roles）、{when}、{place}、{amt}、{charge}、{cause}、{property}、{reason}、{role}、{text}
SPOKEN = {
    "theft": ["{when}{thief}在{place}順走了{victim}{amt}文錢", "{thief}{when}把手伸進了{victim}的錢匣，摸走{amt}文",
              "{victim}{when}在{place}丟的那{amt}文，是{thief}拿的"],
    "caught_stealing": ["{when}{thief}想摸{victim}的錢，手還沒縮回去就被逮個正著", "{thief}{when}在{place}伸手被{victim}當場抓住",
                        "{when}{place}有人喊抓賊，抓到的是{thief}，想偷的是{victim}的錢"],
    "theft_report": ["{victim}{when}在{place}丟了{amt}文，到現在還不知道是誰幹的", "{when}{victim}的錢少了{amt}文，翻遍了{place}也沒找著",
                     "{victim}{when}被人摸走{amt}文，賊還沒抓到"],
    "accusation": ["{accuser}一口咬定，偷{victim}錢的就是{accused}", "{accuser}說，{victim}丟的錢八成是{accused}拿的",
                   "照{accuser}的說法，{victim}那筆錢跟{accused}脫不了關係"],
    "arrest": ["{when}{guard}以{charge}的罪名把{suspect}押進了巡檢所", "{suspect}{when}被{guard}帶走了，說是{charge}",
               "{guard}{when}把{suspect}抓進了拘房"],
    "release": ["{who}{when}從拘房放出來了", "{who}{when}出了巡檢所"],
    "officer_disciplined": ["{who}{when}被上頭查了，差事給停了", "聽說{who}{when}的事傳到了縣裡，被罰了"],
    "officer_reinstated": ["{who}{when}又回巡檢所當差了", "聽說{who}{when}把丟了的差事又要了回來"],
    "officer_appointed": ["{when}縣裡派{who}接了{former}的差事", "巡檢所{when}換了人，現在是{who}在當差"],
    "bribe": ["{briber}塞了錢給{guard}，{prisoner}才從拘房出來的"],
    "trail_seen": ["有人{when}看見{who}從那一帶匆匆走過"],
    "sighting": ["{witness}說{when}在{place}看見過{who}"],
    "private_shop": ["{who}{when}在家裡偷偷做起買賣，沒報官", "聽說{who}在家裡私下開了個小攤子"],
    "private_shop_reported": ["{reporter}{when}跑去跟{guard}說，{who}在家裡私下做買賣", "聽說{when}有人把{who}私下做買賣的事告到{guard}那裡"],
    "private_shop_fined": ["{who}{when}在家裡私下做買賣，被{guard}查到罰了錢", "{when}{guard}巡到{who}家，把私下的買賣給收了，還罰了錢"],
    "curfew_fine": ["{who}{when}深夜在街上撞上{guard}巡夜，被罰了錢", "{when}{guard}巡夜，把在街上亂走的{who}攔下來罰了錢"],
    "fight": ["{when}{attacker}在{place}跟{victim}動了手，把{hurt}打傷了", "{attacker}跟{victim}{when}在{place}打了一架，{victim}吃了虧",
              "{when}{place}那邊鬧哄哄的，是{attacker}揍了{victim}"],
    "debt_warning": ["{collector}{when}找上{debtor}，說欠{lender}的錢過期了", "{when}{collector}去跟{debtor}打了招呼——{lender}那筆錢，該還了"],
    "debt_threat": ["{when}{collector}在{place}揪著{debtor}的衣領逼債", "{collector}{when}當街堵住{debtor}，要人把欠{lender}的錢吐出來"],
    "debt_beating": ["{when}{attacker}替{lender}討債，把{victim}揍了一頓", "{victim}{when}還不出{lender}的錢，挨了{attacker}一頓打"],
    "property_seized": ["{lender}{when}收走了{debtor}的{property}抵債", "{debtor}的{property}{when}被{lender}拿去抵債了"],
    "debt_transferred": ["{debtor}還不出錢，{lender}的債落到了保人{guarantor}頭上"],
    "loan": ["{borrower}欠{lender}{amt}文", "{borrower}跟{lender}借了{amt}文"],
    "loan_repaid": ["{borrower}{when}把欠{lender}的錢還清了"],
    "loan_refused": ["{borrower}{when}開口跟{lender}借錢，碰了一鼻子灰", "{when}{borrower}去找{lender}借錢，{lender}沒肯借"],
    "debt_paid_by": ["{payer}{when}替{debtor}還清了欠{lender}的{amt}文", "{debtor}欠{lender}的錢，{when}是{payer}出面結的"],
    "debt_forgiven": ["{lender}{when}免了{borrower}的債"],
    "gamble_loss": ["{who}{when}在賭坊輸了{amt}文", "{when}{who}在賭桌上一口氣輸掉{amt}文"],
    "gamble_win": ["{who}{when}在賭坊贏了{amt}文", "{when}{who}手氣旺，在賭坊贏了{amt}文"],
    "help_money": ["{giver}{when}拿了{amt}文給{receiver}應急", "{receiver}手頭緊的時候，是{giver}塞了{amt}文過去"],
    "medicine": ["{giver}{when}給{receiver}送了一帖藥"],
    "ill": ["{who}{when}病倒了", "{who}{when}起就躺在床上起不來"],
    "worse": ["{who}的病一天比一天重", "{who}的病越拖越重了"],
    "recovered": ["{who}的身子{when}好些了", "{who}{when}能下床走動了"],
    "death": ["{who}{when}走了{cause}", "{who}{when}過世了{cause}"],
    "grieving": ["{who}沒了{lost}，整個人都變了"],
    "fled": ["{who}{when}離開了青石鎮，沒說要去哪", "{when}起就再沒見過{who}，說是走了"],
    "arrival": ["{when}鎮上來了個生面孔，叫{who}，看樣子是{role}", "{who}是{when}才進鎮的，像是{role}"],
    "rent_unpaid": ["{tenant}付不出給{landlord}的租錢", "{tenant}欠了{landlord}的租"],
    "evicted": ["{landlord}{when}收回了{tenant}的鋪位", "{tenant}的鋪位{when}被{landlord}收回去了"],
    "trader": ["行商{trader}{when}進鎮了，帶了一批藥材和南貨"],
    "fire": ["{property}{when}半夜走了水，燒掉不少東西", "{when}夜裡{property}起了火，{owner}心疼得不得了"],
    "quit_job": ["{who}{when}不幹了，把活兒撂下就走"],
    "fired": ["{owner}{when}把{who}辭了"],
    "hired": ["{owner}{when}雇了{who}去幹活"],
    "wages_unpaid": ["{employer}好幾天沒給{who}工錢了"],
    "revenge_vow": ["{who}放話了，說這筆帳一定要找{target}算", "{who}認定是{target}害的，咬著牙說絕不放過"],
    "rescue": ["{when}{helper}替{target}擋下了{attacker}", "{attacker}{when}要對{target}動手，是{helper}攔住的"],
    "persuade": ["{when}{helper}好說歹說，把{attacker}勸住了"],
    "need": ["{who}{text}"],
    "found_purse": ["{who}{when}在路邊撿到一個錢袋"],
    "dog_bite": ["{who}{when}被野狗咬傷了腿"],
    "letter": ["{who}{when}收到一封外地寄來的信"],
    "clue": ["在{place}找到{what}，看起來跟{suspect}有關"],
    "case_solved": ["偷{victim}錢的{thief}{when}被抓了，贓款也搜了出來", "{victim}丟的錢{when}找回來了，賊是{thief}"],
    "accusation_upheld": ["{victim}的錢是{accuser}跟捕頭指認{accused}才追回來的", "{accuser}當初咬定{accused}偷了{victim}的錢，還真說中了"],
    "false_accusation": ["{accuser}跟捕頭說偷{victim}錢的是{accused}，結果賊另有其人", "{accused}是冤枉的——{accuser}當初在捕頭面前指錯了人"],
    "wild_accusations": ["{accuser}為了{victim}丟錢的事，在捕頭面前一連指認了好幾個人", "{accuser}逢人就說是賊，{victim}丟錢那件事，前前後後咬了好幾個人"],
    "denial": ["{who}到處喊冤，說是{accuser}在捕頭面前冤枉了自己", "{who}說，{accuser}跟捕頭指認的那件事，根本是血口噴人"],
    "inquiry_dropped": ["{accuser}跟捕頭指認{accused}偷了{victim}的錢，捕頭查過，查無實據"],
    "case_cold": ["{victim}丟錢那件案子，{guard}{when}擱下了，不查了", "{guard}{when}說{victim}那筆錢查不出下落，案子就這麼擱著了"],
    "prying": ["{pryer}一直在打聽{about}的事", "{pryer}到處跟人問{about}，也不知道想做什麼"],
    "promise": ["{promiser}答應了{promisee}，{what}"],
    "promise_kept": ["{promiser}答應{promisee}的事，說到做到", "{promiser}對{promisee}說過的話，真的做到了"],
    "promise_broken": ["{promiser}答應{promisee}的事，到頭來沒做到", "{promiser}說好的{what}，跟{promisee}食言了"],
    "invited": ["{host}{when}請{guest}到家裡吃了頓飯"],
    "vouch": ["{guard}{when}要帶走{for}，是{voucher}出面作的保", "{when}{voucher}替{for}作了保，{guard}才沒把人帶走"],
}
CAUGHT_RUN = ["{when}{thief}在{place}摸了{victim}的錢袋想跑，被{catcher}攔了下來",
              "{thief}{when}扒了{victim}的錢袋，沒跑出幾步就被{catcher}揪住了"]
ARRIVAL_NAMELESS = "{when}鎮上來了個生面孔，看樣子是{role}"   # 玩家叫不出名字的生面孔

# 說話的人自己就是這件事的主角：換成自己講自己的說法（「行商我進鎮了」「鎮上來了個生面孔，叫我」讀不通）
SELF_ROLE = {"arrival": "who", "trader": "trader", "denial": "who", "recovered": "who", "ill": "who", "worse": "who"}
SELF_SPOKEN = {
    "arrival": ["我{when}才到青石鎮，是個{role}", "我是{when}才進鎮的，{role}"],
    "trader": ["我{when}進鎮了，這趟帶了一批藥材和南貨", "這趟我{when}才進的鎮，帶了些藥材和南貨"],
    "denial": ["{accuser}在捕頭面前冤枉了我，這口冤枉氣我到哪都要說", "{accuser}跟捕頭指認的那件事，根本是血口噴人，冤枉的是我"],
    "recovered": ["我這身子{when}總算好些了", "我{when}總算能下床走動了"],
    "ill": ["我{when}病倒了", "我{when}起就躺在床上起不來"],
    "worse": ["我這病一天比一天重", "我這病越拖越重了"],
}


SELF_ILL_UP_NOW = ["我{when}病了一場，到現在還沒好利索", "我{when}起就病著，今天才勉強出來走走"]
SELF_ILL_OVER = ["我{when}病了一場，這會兒好多了", "我{when}病倒過一回，總算熬過來了"]


def self_told(f: dict, speaker: str | None) -> bool:
    """這件事的主角就是說話的人自己。"""
    return bool(speaker) and f["roles"].get(SELF_ROLE.get(f["type"], "")) == speaker


SHELVED_ATTEMPT = ["{victim}被人摸錢袋那件案子，{guard}{when}擱下了，不查了"]


def spoken(w, f: dict, speaker: str | None = None, listener: str = "player", timed: bool = True,
           owner: str | None = None) -> str:
    """一件事的口語說法（不含句號）。owner：用誰的記性挑句子（同一個人不連著用同一個句型）。"""
    n = namer(w, speaker, listener)
    pool = SELF_SPOKEN[f["type"]] if self_told(f, speaker) else SPOKEN.get(f["type"])
    if f["type"] == "caught_stealing" and f["roles"].get("catcher"):
        pool = CAUGHT_RUN       # 扒手拔腿就跑、被旁人攔下（street.py）：抓到人的不是失主
    if f["type"] == "case_cold" and f["data"].get("attempt"):
        pool = SHELVED_ATTEMPT  # 當場撞破、沒丟成錢那件案子擱下了
    if not pool or (f["type"] == "fight" and f["data"].get("escaped")):    # 拉扯一陣沒傷著人：照事實句說
        return T.fact_text(w, f, speaker=speaker, listener=listener).rstrip("。")
    d = f["data"]
    vals = {k: n(v) for k, v in f["roles"].items()}
    vals.update({
        "when": when_of(w, f) if timed else "",
        "place": T._loc(f["place"]),
        "amt": d.get("amount", "幾"),
        "charge": f"「{d.get('charge', '犯事')}」",
        "cause": ("，" + d["cause_text"]) if d.get("cause_text") else "",
        # 「蘇娘子的繡攤」由蘇娘子講：「我的繡攤」；句子已經寫了「{debtor}的」，就不再重複主人（陳伯的陳伯的雜貨攤）
        "property": (T.owned_thing(w, d.get("property", "產業"), f["roles"].get("debtor"))
                     if f["type"] == "property_seized" else T._self_ref(w, d.get("property", "產業"), speaker)),
        "reason": d.get("reason", ""),
        "role": d.get("role", "外地人"),
        "text": T.bare(d.get("text", "有難處")),
        "what": d.get("what", "一點痕跡"),
    })
    vals["hurt"] = vals.get("victim") if vals.get("victim") in ("我", "你") else "人"
    selfish = self_told(f, speaker)
    if selfish and f["type"] == "arrival":
        vals["role"] = T.self_role(vals["role"])        # 自報來歷：跟 fact_text 同一套（text.self_role）
    if selfish and f["type"] == "ill" and T.self_ill_now(w, speaker) != "bed":
        # 說話的人此刻好好站著跟人說話：病倒、躺著起不來都是先前的事，照現在的樣子說（跟 fact_text 同一套判斷）
        pool = SELF_ILL_UP_NOW if T.self_ill_now(w, speaker) == "ill" else SELF_ILL_OVER
    tpl = pick(w, owner or "_spoken", pool) if len(pool) > 1 else pool[0]
    if "說好的{what}" in tpl and vals["what"].startswith("說好的"):
        vals["what"] = vals["what"][3:]     # 「說好的說好的日子……」：內容本身已經帶了「說好的」
    if not timed and "{when}起" in tpl:
        # 「……起就」少了起點讀不通：不報時間的說法（選項、玩家轉述），這句還是照說話這天說「前天起」——
        # 人說話不會報「第幾日」，那是見聞錄、人物頁的記法
        vals["when"] = when_of(w, f)
    if f["type"] == "arrival" and vals.get("who", "").startswith("一個"):
        tpl = ARRIVAL_NAMELESS      # 玩家叫不出名字的生面孔：不替他報名字
    try:
        return T.fill(tpl, **vals) + T.slant_tail(f) + T.because_tail(w, f, speaker=speaker, listener=listener)
    except (KeyError, IndexError, ValueError):
        return T.fact_text(w, f, speaker=speaker, listener=listener).rstrip("。")


# ---------------------------------------------------------------- 一整個故事的說法
def _names(n, refs: list[str]) -> str:
    seen = []
    for r in refs:
        if r and n(r) not in seen:
            seen.append(n(r))
    if len(seen) > 3:
        return "、".join(seen[:3]) + "好幾家"
    return "、".join(seen)


def crime_of(w, f: dict) -> str | None:
    """這條事實說的是哪一筆失竊（以原始的那筆偷竊為準）。"""
    if f["type"] == "theft":
        return w.root_fact(f["id"])["id"]
    c = f["data"].get("crime")
    return w.root_fact(c)["id"] if c in w.facts else c


def claim_key(w, f: dict) -> str | None:
    """拿來比對「同一筆失竊」的鍵：有原始偷竊就用它；憑空冒出來的指認（沒有對應的偷竊）只能看是誰丟的錢。"""
    c = crime_of(w, f)
    if c:
        return c
    v = f["roles"].get("victim")
    return f"loss:{v}" if v else None


def convo_claims(w, speaker: str) -> dict:
    """這段對話裡，speaker 已經說過哪筆失竊是誰拿的（措辭的記性，放 World.text；換人說話、開始新的一段對話就重來）。
    同一段對話聊過半夜還是同一段：不看日子換了沒有（dialogue.start_talk 會清掉）。"""
    c = w.text.get("claims")
    if not c or c.get("nid") != speaker:
        c = w.text["claims"] = {"nid": speaker, "by_crime": {}}
    return c["by_crime"]


def note_claim(w, speaker: str, crime: str | None, thief: str | None):
    if crime and thief:
        convo_claims(w, speaker).setdefault(crime, thief)


def note_said(w, speaker: str, f: dict):
    """單獨說出口的一件事（不經過 _crime_text 串句的地方，例如瞎眼張一口飯換一句話）：
    是偷竊或指認，就記下這段對話裡這筆失竊說成誰拿的，之後串別的消息時不會又說成另一個人。"""
    if speaker not in w.npcs:
        return
    if f["type"] in ("theft", "caught_stealing", "case_solved"):
        note_claim(w, speaker, claim_key(w, f), f["roles"].get("thief"))
    elif f["type"] == "accusation":
        note_claim(w, speaker, claim_key(w, f), f["roles"].get("accused"))


def believed_thief(w, speaker: str, crime: str | None) -> str | None:
    """speaker 認定這筆失竊是誰拿的：自己知道的偷竊（照自己的版本）或破案，否則這段對話裡自己剛說過的。"""
    if not crime:
        return None
    if crime.startswith("loss:"):
        return convo_claims(w, speaker).get(crime)
    n = w.npcs[speaker]
    for fid, k in n["knows"].items():
        f = w.facts.get(fid)
        if not f:
            continue
        if f["type"] == "case_solved" and crime_of(w, f) == crime:
            return f["roles"].get("thief")
        if f["type"] == "theft" and crime_of(w, f) == crime:
            v = k.get("view")
            who = v.get("actor") if v is not None else f["roles"].get("thief")
            if who:
                return who
    return convo_claims(w, speaker).get(crime)


def _crime_text(w, facts, speaker, listener, subject, timed, owner) -> str:
    n = namer(w, speaker, listener)
    s = n(subject)
    steals = [f for f in facts if f["type"] in ("theft", "caught_stealing")]
    # 同一段對話裡，這筆失竊自己已經說過是別人拿的：聽來的另一種說法（傳聞換了人）就當成「有人說」帶過，不改口
    contested = []
    if speaker in w.npcs:
        for f in steals:
            prev = convo_claims(w, speaker).get(claim_key(w, f))
            if prev and prev != f["roles"].get("thief"):
                contested.append((f, prev))
        steals = [f for f in steals if f not in [c[0] for c in contested]]
    caught = [f for f in steals if f["type"] == "caught_stealing"]
    accs = [f for f in facts if f["type"] == "accusation"]
    arrests = [f for f in facts if f["type"] == "arrest"]
    solved = [f for f in facts if f["type"] == "case_solved"]
    outs = [f for f in facts if f["type"] in ("release", "bribe")]
    stops = [f for f in facts if f["type"] == "thief_stopped"]
    segs = []      # 串起來的每一段：說了什麼、主詞是誰、講的是哪一筆失竊（哪個苦主）

    def add(text, fs, subj=None, bare=False):
        """bare＝這一段沒寫主詞（「後來被捕頭抓進巡檢所了」），主詞是 subj；接的時候前一段主詞不同就補上。"""
        if text:
            segs.append({"text": text, "subj": subj, "bare": bare, "facts": [f["id"] for f in fs],
                         "cases": set().union(*(event_cases(w, f) for f in fs)) if fs else set()})

    def apart(fs) -> bool:
        """這幾件事跟前面說過的是不同的失竊、不同的苦主：另起一句，不用分號接、不用「也」。"""
        cs = set().union(*(event_cases(w, f) for f in fs)) if fs else set()
        said = set().union(*(g["cases"] for g in segs)) if segs else set()
        return bool(cs and said and not cs & said)

    if len(steals) == 1:
        t = spoken(w, steals[0], timed=timed, owner=owner, speaker=speaker, listener=listener)
        add(t, steals, subj=subject if _leads_with(w, t, s, steals[0], timed) else None)
    elif steals:
        refs = [f["roles"].get("victim") for f in steals]
        victims = _names(n, refs)
        span = "幾天" if steals[-1]["day"] - steals[0]["day"] <= 4 else "陣子"
        if len(set(refs)) == 1:
            tpl = pick(w, owner, [f"{s}這{span}老是打{victims}那份錢的主意", f"{s}這{span}一再把手伸向{T.of(victims)}錢"])
        else:
            tpl = pick(w, owner, [f"{s}這{span}手腳不乾淨，{victims}那兒都伸過手",
                                  f"{T.of(victims)}錢，{s}這{span}都動過念頭"])
        # 每個苦主後來怎麼了，照講的人知道的事實說：錢被拿走了、當場被逮住沒得手、錢後來搜回來了。
        # 不再用一句說法把所有人蓋過去（「都差點遭殃」接著又說錢搜回來了，前後矛盾；第六輪試玩第 14 項）
        tpl += steal_outcomes(w, n, steals, caught, solved, len(set(refs)) == 1)
        if len(caught) >= 2:
            tpl += f"，光是當場被逮住就有{cn(len(caught))}回"
        elif len(caught) == 1 and len(steals) > 1:
            tpl += "，有一回還被當場逮住"
        add(tpl, steals, subj=subject)
        solved = [f for f in solved if f["roles"].get("victim") not in refs]     # 搜回來的錢上面已經說了
    # 同一個人、同一段對話裡，同一筆失竊不講出兩個犯人：自己認定（或剛說過）是別人拿的，聽來的指認就當成「別人的說法」帶過
    doubted = list(contested)
    if speaker in w.npcs:
        for f in steals + solved:
            note_claim(w, speaker, claim_key(w, f), f["roles"].get("thief"))
        for a in accs:
            mine = believed_thief(w, speaker, claim_key(w, a))
            # 自己就是下手的人：別人冤枉誰都好，照樣跟著傳（不會說溜嘴）——
            # 只是這段對話裡自己已經把它推給了別人，就照剛才的說法講，不改口
            if mine == speaker:
                mine = convo_claims(w, speaker).get(claim_key(w, a))
            if mine and mine not in (a["roles"].get("accused"), speaker):
                doubted.append((a, mine))
        accs = [a for a in accs if a not in [d[0] for d in doubted]]
        for a in accs:
            note_claim(w, speaker, claim_key(w, a), a["roles"].get("accused"))
    if accs:
        if len(accs) == 1:
            a = accs[0]
            if steals and a["roles"].get("accuser") == speaker:
                add(f"我看，偷{n(a['roles'].get('victim'))}錢的八成也是{s}", [a])
            elif steals:
                acc, vic = a["roles"].get("accuser"), a["roles"].get("victim")
                whose = "自己" if acc == vic else n(vic)      # 「馮員外還說，偷馮員外錢的也是小虎」
                add(f"{n(acc)}還說，偷{whose}錢的也是{s}", [a])
            else:
                add(spoken(w, a, timed=timed, owner=owner, speaker=speaker, listener=listener), [a])
        else:
            victims = _names(n, [a["roles"].get("victim") for a in accs])
            add(f"好幾個人都說，{victims}丟的錢跟{s}脫不了關係", accs)
    if len(doubted) == 1:
        a, mine = doubted[0]
        acc, vic = a["roles"].get("accuser"), a["roles"].get("victim")
        who = "有人" if acc in (None, speaker) else n(acc)
        whose = "自己" if acc == vic and acc not in (None, speaker) else n(vic)
        add(pick(w, owner, [f"{who}說{whose}丟的錢是{s}拿的——可照我知道的，那是{n(mine)}幹的",
                            f"也有人把{n(vic)}丟的錢算到{s}頭上，我看是{n(mine)}"]), [a])
    elif doubted:
        victims = _names(n, [a["roles"].get("victim") for a, _ in doubted])
        add(f"也有人把{victims}丟的錢算到{s}頭上——可照我知道的，不是這麼回事", [a for a, _ in doubted])
    if arrests:
        a = arrests[-1]
        out_after = [o for o in outs if o["day"] >= a["day"]]
        guard = n(a["roles"].get("guard"))
        how = ""
        if out_after:
            how = "是有人塞了錢才放的" if out_after[-1]["type"] == "bribe" else "已經放出來了"
        if segs and apart([a]):
            # 被抓是為了另一個苦主的事：另起一句，照抓人那條事實說（帶罪名），不接在前面那件事後面
            add(spoken(w, a, timed=timed, owner=owner, speaker=speaker, listener=listener), [a])
            if how:
                add(f"關了幾天，{how}", [], subj=subject, bare=True)
        elif how:
            add(f"{'後來' if segs else ''}被{guard}抓進巡檢所關了幾天，{how}", [a], subj=subject, bare=True)
        elif segs:
            add(f"{when_of(w, a) if timed else '後來'}被{guard}抓進巡檢所了", [a], subj=subject, bare=True)
        else:
            add(spoken(w, a, timed=timed, owner=owner, speaker=speaker, listener=listener), [a])
    elif outs:
        add(spoken(w, outs[-1], timed=timed, owner=owner, speaker=speaker, listener=listener), [])
    if solved:
        sv = solved[-1]
        if not segs or apart([sv]):
            # 搜回來的是另一個苦主的錢：自己一句、照破案那條事實說，不用「也」接進前一件事
            add(spoken(w, sv, timed=timed, owner=owner, speaker=speaker, listener=listener), [sv])
        else:
            same = bool(arrests) and bool(event_cases(w, sv) & event_cases(w, arrests[-1]))
            add(f"{n(sv['roles'].get('victim'))}的錢{'也' if same else '後來'}從{s}身上搜回來了", [sv])
    if stops and not caught:
        # 扒手被旁人攔下（street.py）：知道當場逮住那一條的，上面已經說了是誰攔的；只知道「有人攔下了賊」的照這一條說
        add(spoken(w, stops[-1], timed=timed, owner=owner, speaker=speaker, listener=listener), [stops[-1]])
    out = _chain(w, segs, s, subject)
    # 這個故事裡的事上面都沒說到（不認得的類型）：照最新一條的事實句說，一件事的說法不會是空的
    return out or spoken(w, facts[-1], timed=timed, owner=owner, speaker=speaker, listener=listener)


def event_cases(w, f: dict) -> set:
    """這件事是哪一筆失竊、哪個苦主的事（串事時分清是不是同一件）：{原始偷竊的 fid, "v:苦主"}；認不出來就是空的。
    抓人的事照它的起因（哪一筆案子）算；放出來、塞錢放人不單獨算（跟著那次抓人）。"""
    if f["type"] == "arrest":
        c = next((w.facts[x] for x in f.get("causes") or [] if x in w.facts), None)
        if not c:
            return set()
        if c["type"] == "theft_report" and c["data"].get("crime") in w.facts:
            c = w.facts[c["data"]["crime"]]
        f = c
    out = set()
    if f["type"] in ("theft", "caught_stealing", "thief_stopped"):
        out.add(w.root_fact(f["id"])["id"])
    elif f["type"] in ("accusation", "case_solved", "theft_report"):
        k = claim_key(w, f)
        if k and not k.startswith("loss:"):
            out.add(k)
    elif f["type"] in ("release", "bribe"):
        return out
    v = f["roles"].get("victim") or (f["roles"].get("target") if f["type"] == "thief_stopped" else None)
    if v:
        out.add(f"v:{v}")
    return out


def _leads_with(w, text: str, name: str, f: dict, timed: bool) -> bool:
    """這句話開頭就是 name（前面頂多一個時間詞）：主詞就是他，下一段沒寫主詞也接得上。"""
    if text.startswith(name):
        return True
    return timed and text.startswith(when(w, event_day(w, f)) + name)


def _chain(w, segs: list[dict], s: str, subject) -> str:
    """把一段段接成一句話。同一個苦主的事用分號接；換成另一個苦主的事另起一句。
    沒寫主詞的那一段，只有緊接在同一個主詞後面才省略；否則把主詞帶回來（不會讀成說話的人、失主被抓）。"""
    from . import tags

    out, prev, said = "", None, set()
    shown = []
    for g in segs:
        other = bool(g["cases"] and said and not g["cases"] & said)
        text = g["text"]
        if g["bare"] and (prev is None or other or prev["subj"] != g["subj"]):
            text = s + text
        join = "" if prev is None else ("。" if other else "；")
        out += join + text
        shown.append({"text": text, "join": join, "subj": g["subj"], "facts": g["facts"]})
        said |= g["cases"]
        prev = g
    if len(shown) > 1:
        # 句子標籤：每一段是講誰、講哪幾件事、怎麼接上的（playcheck C1 讀）
        tags.note(w, out, chains={"about": subject, "segs": shown})
    return out


def steal_outcomes(w, n, steals, caught, solved, one_victim: bool) -> str:
    """一連幾筆偷竊，每個苦主的下場（講的人知道的那些事實）：被拿走了沒追回、錢後來搜回來了。
    當場被逮住的另外用「被當場逮住」交代。回傳接在總述後面的半句（可能是空字串）。"""
    back = {f["roles"].get("victim") for f in solved}
    lost = []
    for f in steals:
        v = f["roles"].get("victim")
        if f["type"] == "theft" and v not in back and v not in lost:
            lost.append(v)
    got_back = [v for v in dict.fromkeys(f["roles"].get("victim") for f in steals) if v in back]
    out = ""
    if lost and not one_victim:
        out += f"，{_names(n, lost)}的錢都給摸走了" if len(lost) > 1 else f"，{_names(n, lost)}的錢給摸走了"
    if got_back:
        out += f"，{_names(n, got_back)}的錢後來從身上搜了回來"
    return out


DUNNING = {"debt_warning", "debt_threat", "debt_beating", "property_seized"}
# 「又一回」的說法照說話的人在這件事裡站哪一邊：討債的、債主自己講，是自己上門催了好幾回；動手的兩邊是「我們」
DUNNER_ROLES = ("collector", "attacker", "lender")
AGAIN_BY_DUNNER = ["我上門催了不只一回了", "這筆錢前前後後催了好幾回"]
AGAIN_BY_FIGHTER = ["我們這不是頭一回動手了"]
FAMILY_AGAIN = {
    "debt": ["這已經不是頭一回被找上門了", "前前後後被催了好幾回"],
    "fight": ["兩邊這不是頭一回動手了"],
    "gamble": ["這陣子天天往賭坊跑"],
    "health": [],
    "rent": [],
    "job": [],
}


def again_pool(facts: list[dict], fam: str, speaker: str | None) -> list[str]:
    """「不是頭一回了」要站在說話的人那一邊說：討債的不會說自己「被找上門」，打架的一方說「我們」。"""
    if speaker and fam == "debt" and any(f["type"] in DUNNING and any(f["roles"].get(r) == speaker for r in DUNNER_ROLES)
                                         for f in facts):
        return AGAIN_BY_DUNNER
    if speaker and fam == "fight" and any(speaker in f["roles"].values() for f in facts):
        return AGAIN_BY_FIGHTER
    return FAMILY_AGAIN[fam]


def story_text(w, facts: list[dict], speaker: str | None = None, listener: str = "player", timed: bool = True,
               owner: str | None = None) -> str:
    """一整個故事的說法（不含結尾句號）。facts 必須屬於同一個故事，依時間排序。"""
    if not facts:
        return ""
    owner = owner or speaker or "_story"
    key = story_key(facts[-1])
    fam = key.split(":")[0]
    n = namer(w, speaker, listener)
    if fam == "crime":
        return _crime_text(w, facts, speaker, listener, story_subject(key), timed, owner)
    latest = facts[-1]
    body = spoken(w, latest, speaker=speaker, listener=listener, timed=timed, owner=owner)
    if fam == "health" and latest["type"] == "death" and any(f["type"] in ("ill", "worse") for f in facts[:-1]):
        body = f"{n(latest['roles'].get('who'))}病了好一陣子，{when_of(w, latest) if timed else '最後'}還是走了"
    elif len(facts) > 1 and FAMILY_AGAIN.get(fam) and (fam != "debt" or sum(f["type"] in DUNNING for f in facts) >= 2):
        # 債的故事：真的被催討過兩回以上，才說「不是頭一回被找上門」（借了又還清不算）
        from . import tags

        pool = again_pool(facts, fam, speaker)
        side = "dunner" if pool is AGAIN_BY_DUNNER else "fighter" if pool is AGAIN_BY_FIGHTER else "plain"
        # 句子標籤：「不是頭一回」這半句站在哪一邊說（playcheck R3 讀，不比對句子）
        body += "，" + tags.note(w, pick(w, owner, pool), again=[fam, side])
    return body


# ---------------------------------------------------------------- NPC 講一個故事給玩家聽
LEADS = {
    "gossip": ["湊過來，眼睛發亮", "左右看了看，壓低聲音", "神秘兮兮地朝你招招手", "一副憋了很久的樣子"],
    "kind": ["嘆了口氣", "搖了搖頭", "聲音放輕了些"],
    "temper": ["哼了一聲", "撇了撇嘴", "把手上的東西往旁邊一擱"],
    "plain": ["想了想", "像是想起什麼似的", "頓了一下", "隨口提了一句"],
}

SOURCE = {
    "witness": ["我親眼看見的。", "當時我就在旁邊。", "我就在那兒，看得清清楚楚。"],
    "town": ["現在街上都在講。", "滿鎮子都傳遍了。", "這事誰不知道。"],
    "notice": ["告示上都貼出來了。"],
    "npc": ["是{x}跟我說的。", "我也是聽{x}講的。", "{x}說的，真假我可不敢保證。"],
}

STANCE = {
    "crime_contempt": ["這種人，早該關起來。", "活該。", "我早看出來那雙手不老實。", "鎮上就是有這種人，才搞得人心惶惶。"],
    "crime_pity": ["說到底，也是窮怕了。", "唉，好好一個人，怎麼走到這一步。", "可憐歸可憐，偷就是不對。"],
    "crime_doubt": ["我是不太信，可大家都這麼說。", "這事……我總覺得哪裡不對。", "人言可畏啊。"],
    "crime_wary": ["你自己也留點神，錢袋看緊。", "這陣子出門，錢別露白。"],
    "crime_victim": ["我那些錢，是一文一文攢的。", "下回再讓我撞見，就不是罵兩句的事了。"],
    "debt": ["錢三爺的錢，碰不得啊。", "欠了那種錢，日子就難過了。", "借的時候痛快，還的時候要命。"],
    "debt_hard": ["欠債還錢，天經地義。", "借錢的時候怎麼不想想。"],
    "health": ["人啊，說倒就倒。", "但願能熬過去。", "這種事，誰也說不準。"],
    "death": ["人說走就走，唉。", "活著的人還得過日子。"],
    "fight": ["火氣都太大了。", "打架能打出什麼名堂。", "我看這事還沒完。"],
    "gamble": ["那地方，進去容易出來難。", "十賭九輸，偏偏就是有人不信。"],
    "secret": ["這話出了我的嘴，可就別再傳了。", "你可別說是我說的。"],
}


# 親眼看到才值得說「我就在旁邊」的事
EYE_TYPES = {"theft", "caught_stealing", "fight", "quarrel", "collapse", "lost_in_crowd", "thief_stopped", "debt_warning", "debt_threat", "debt_beating", "property_seized",
             "arrest", "bribe", "rescue", "persuade", "gamble_loss", "gamble_win", "fire", "dog_bite", "death",
             "help_money", "act", "release", "evicted"}

# 講自己的事：不是閒話，不湊過來、不壓低聲音
SELF_STANCE = {
    "ill": ["這身子骨，不中用了。", "躺得骨頭都酥了。"],
    "worse": ["這身子骨，不中用了。", "也不知道還熬不熬得過去。"],
    "recovered": ["總算熬過來了。", "這條命算是撿回來的。"],
    "gamble_loss": ["手氣背，沒辦法。", "下回一定翻本。"],
    "gamble_win": ["手氣好，擋都擋不住。"],
    "theft": ["我那些錢，是一文一文攢的。"],
    "theft_report": ["我那些錢，是一文一文攢的。"],
    "caught_stealing": ["下回再讓我撞見，就不是罵兩句的事了。"],
    "fight": ["這口氣，我咽不下。"],
    "debt_beating": ["這口氣，我咽不下。"],
}
SELF_INTRO = ["跟你說件事，", "不瞞你說，", ""]


def own_story(nid, facts: list[dict]) -> bool:
    """說的人自己就是這件事裡的人（生病的、輸錢的、送藥的、進鎮的）：那是在講自己的事，不是傳閒話。"""
    return bool(facts) and nid in facts[-1]["roles"].values()


def lead_for(w, nid, own: bool = False) -> str:
    tr = w.npcs[nid]["traits"]
    if own:
        pool = LEADS["kind"] + LEADS["plain"] if tr["kind"] >= 7 else LEADS["plain"]
        return pick(w, nid, pool)
    if tr["gossip"] >= 7:
        pool = LEADS["gossip"]
    elif tr["temper"] >= 7:
        pool = LEADS["temper"] + LEADS["plain"]
    elif tr["kind"] >= 7:
        pool = LEADS["kind"] + LEADS["plain"]
    else:
        pool = LEADS["plain"]
    return pick(w, nid, pool)


def source_phrase(w, nid, f) -> str:
    info = w.npcs[nid]["knows"].get(f["id"])
    if not info:
        return ""
    src = info["src"]
    if src == "witness" and f["type"] not in EYE_TYPES:
        return ""       # 「我就在那兒，看得清清楚楚」只配得上有場面的事（打架、偷東西），進鎮、收信這類不說
    if src in ("witness", "town", "notice"):
        return pick(w, nid, SOURCE[src], optional=True) or ""
    if src in w.npcs and src != nid and chance(w, nid, 50):
        line = pick(w, nid, SOURCE["npc"], optional=True)
        return T.fill(line, x=w.name(src)) if line else ""
    return ""


def stance(w, nid, facts: list[dict]) -> str:
    """說的人怎麼看這件事——由他對當事人的看法與性子決定。只是語氣，不影響任何數值。"""
    n = w.npcs[nid]
    tr = n["traits"]
    latest = facts[-1]
    key = story_key(latest)
    fam = key.split(":")[0]
    subj = story_subject(key)
    op = w.opinion(nid, subj) if subj and subj != nid and (subj in w.npcs or subj == "player") else 0
    if own_story(nid, facts):
        mine = SELF_STANCE.get(latest["type"])
        if latest["roles"].get("victim") != nid and latest["type"] in ("fight", "debt_beating", "caught_stealing"):
            mine = None     # 動手的、被逮的那一方：不說「這口氣咽不下」
        return pick(w, nid, mine, optional=True) or "" if mine else ""
    slants = {f["data"].get("slant") for f in facts}
    if fam == "crime":
        if any(f["roles"].get("victim") == nid for f in facts):
            pool = STANCE["crime_victim"]
        elif slants & {"shield", "soft"}:
            # 自己剛說了「八成有什麼誤會」「也不是什麼大事」：後面不會接「早該關起來」
            pool = STANCE["crime_doubt"] if op >= 0 or tr["kind"] < 7 else STANCE["crime_pity"]
        elif op >= 30 and "harsh" not in slants:
            pool = STANCE["crime_doubt"]
        elif op <= -20 or tr["temper"] >= 7:
            pool = STANCE["crime_contempt"]
        elif tr["kind"] >= 7:
            pool = STANCE["crime_pity"]
        else:
            pool = STANCE["crime_wary"]
    elif fam == "debt":
        pool = STANCE["debt"] if tr["kind"] >= 5 else STANCE["debt_hard"]
    elif fam == "health":
        pool = STANCE["death"] if latest["type"] == "death" else STANCE["health"]
    elif fam in ("fight", "gamble"):
        pool = STANCE[fam]
    elif latest["secrecy"] in ("secret", "private"):
        pool = STANCE["secret"]
    else:
        return ""
    if tr["gossip"] >= 7 and latest["secrecy"] != "public" and chance(w, nid, 40) and not slants & {"shield", "soft"}:
        pool = STANCE["secret"]
    return pick(w, nid, pool, optional=True) or ""


# 「又有後續」：這回真的說到玩家還不知道的新進展才用；「又鬧大了」還要新進展比之前的事更嚴重
UPDATE_INTRO = ["那件事又有後續了——", "那件事啊，後來又有了下文——"]
WORSE_INTRO = ["那件事啊，後來又鬧大了——"]
KNOWN_INTRO = ["你應該也聽說了一些吧？", "這事你大概也聽過——"]
# 只有說話的人自己先前跟你講過這件事，才會這樣開頭（對剛進鎮、或從別處聽來的人說這句很怪）
RECALL_INTRO = ["還記得我跟你說過的那件事嗎？", "上回跟你提的那件事——"]
RECALL_TODAY = ["剛才跟你說的那件事——", "方才跟你提的那件事——"]     # 同一天才講過：不說「上回」
FIRST_INTRO = ["跟你說件事，", "你聽說了沒？", "說到這個——"]


def retell(w, nid, facts: list[dict], known_before: int = 0, intro: bool = False, told_before: bool = False,
           told_today: bool = False) -> str:
    """nid 把一個故事講給玩家聽。known_before：玩家原本已經知道這個故事的幾件事。
    told_today：上一回跟玩家講這件事就是今天（開頭不說「上回」）。"""
    key = story_key(facts[-1])
    subj = story_subject(key)
    body = story_text(w, facts, speaker=nid, owner=nid)
    own = own_story(nid, facts)
    head = ""
    if told_before and known_before and subj and subj != nid:
        head = pick(w, nid, RECALL_TODAY if told_today else RECALL_INTRO)
    elif known_before and subj and subj != nid and not own:
        if len(facts) > known_before:
            worse = facts[-1]["importance"] > max(f["importance"] for f in facts[:-1]) if len(facts) > 1 else False
            head = pick(w, nid, WORSE_INTRO + UPDATE_INTRO if worse else UPDATE_INTRO)
        else:
            head = pick(w, nid, KNOWN_INTRO, optional=True) or ""
    elif intro:
        head = pick(w, nid, SELF_INTRO if own else FIRST_INTRO, optional=True) or ""
    src = "" if own else source_phrase(w, nid, facts[-1])     # 自己的事，不說「聽誰說的」「我就在旁邊」
    st = stance(w, nid, facts) if chance(w, nid, 70) else ""
    tail = "".join(x for x in (src, st) if x)
    return f"{w.name(nid)}{lead_for(w, nid, own)}：「{head}{body}。{tail}」"


# ---------------------------------------------------------------- 玩家在旁邊聽到別人傳話
OVERHEARD_HUSH = ["你聽見{a}壓低聲音對{b}說：", "{a}湊在{b}耳邊說了一句，你聽了個正著："]
OVERHEARD_PLAIN = ["你聽見{a}對{b}說：", "{a}正跟{b}說著話，你聽見一句："]
OVERHEARD_OWN = ["你聽見{a}跟{b}說起自己的事：", "{a}正跟{b}說著自己的事，你聽見一句："]
# 講的是聽的人自己的事：話裡的「你」指的是對方，開頭先交代清楚（第八輪試玩：玩家讀起來像在說自己）
OVERHEARD_ABOUT_LISTENER = ["你聽見{a}跟{b}說起對方自己的事：", "{a}正跟{b}提著對方身上的事，你聽見一句："]
OVERHEARD_BETWEEN = ["你聽見{a}跟{b}說起兩人之間的事：", "{a}正跟{b}說著兩人之間的事，你聽見一句："]
HUSH_SECRECY = ("secret", "private")


def overheard(w, a: str, b: str, f: dict, speaker: str, listener: str) -> str:
    """玩家在旁邊聽到 speaker 對 listener 說一件事。壓低聲音只配得上不能大聲講的事；
    說自己的事（生病、進鎮、送藥）就是說自己的事。只是措辭，用文字專用亂數。"""
    involved = f["roles"].values()
    if speaker in involved and listener in involved:
        pool = OVERHEARD_BETWEEN
    elif listener in involved:
        pool = OVERHEARD_ABOUT_LISTENER
    elif speaker in involved:
        pool = OVERHEARD_OWN
    elif f.get("secrecy") in HUSH_SECRECY or f["type"] in EYE_TYPES - {"help_money", "act", "death", "release"}:
        pool = OVERHEARD_HUSH
    else:
        pool = OVERHEARD_PLAIN
    frame = T.fill(pick(w, "_overheard", pool), a=a, b=b)
    return f"{frame}「{T.fact_text(w, f, speaker=speaker, listener=listener)}」"


# ---------------------------------------------------------------- 清晨的街談、告示
DAWN_INTRO = ["一早，井邊打水的人都在議論：", "天還沒大亮，早點攤前就有人在說：", "街坊們三三兩兩湊在一起，說的都是同一件事：",
              "你聽見路過的人在嚼舌根：", "賣早點的一邊揉麵一邊跟客人說："]
# 講不完的那幾個故事：說得出是誰的事才提一句（只說「還有些閒話」卻沒有內容，等於沒說，第八輪試玩）
DAWN_MORE = ["另外還聽見幾句閒話，說的是{who}的事。", "旁邊也有人在講{who}的事，你聽了個大概。"]


def dawn_digest(w, stories: list[tuple[str, list[dict], int]], limit: int = 2) -> list[str]:
    """stories：[(key, 這個故事玩家現在知道的事實, 之前已知幾件)]。最多講 limit 個，其他的一句帶過。"""
    stories = sorted(stories, key=lambda s: (-max(f["importance"] for f in s[1]), -s[1][-1]["day"]))
    out = []
    for key, facts, before in stories[:limit]:
        intro = pick(w, "_dawn", DAWN_INTRO)
        body = story_text(w, facts, owner="_dawn")
        if before:
            body = "又有新消息——" + body
        out.append(f"{intro}{body}。")
    who = []
    for key, _, _ in stories[limit:]:
        subj = story_subject(key)
        nm = "你" if subj == "player" else T.seen_name(w, subj) if subj in w.npcs else None   # 旁白：照認得的規則叫
        if nm and nm not in who:
            who.append(nm)
    if who:
        out.append(T.fill(pick(w, "_dawn", DAWN_MORE), who="、".join(who[:3])))
    return out


# ---------------------------------------------------------------- NPC 提起你做過的事
GOOD_TYPES = {"rescue", "persuade", "thief_stopped", "collapse", "debt_paid_by", "help_money", "medicine"}
MINOR_TYPES = {"player_work", "loan", "trained", "loan_repaid", "debt_warning", "need", "accusation", "clue",
               # 以下由各自的模組在見面時提起（accuse.remark、promises.remark、prying.remark）
               "case_solved", "accusation_upheld", "false_accusation", "wild_accusations", "denial", "prying", "inquiry_dropped",
               "promise", "promise_kept", "promise_broken"}

DEED_LOOK = {
    "bad": ["打量你的眼神多了幾分提防", "的語氣冷了幾分", "往後退了半步", "上下打量了你一眼"],
    "good": ["看你的眼神不太一樣了", "朝你點了點頭", "臉上多了點笑意"],
    "sorry": ["看了看你", "壓低了聲音"],
}
DEED_HEARD = {
    "witness": ["那天我可就在旁邊——", "我親眼看見的，", ""],
    "town": ["滿街都在說，", "我聽說了，", ""],
    "npc": ["聽{x}說，", "{x}都跟我講了，"],
}
DEED_TAIL = {
    # 偷東西、被抓（手腳不乾淨的事）
    "bad": ["這種事在青石鎮傳得快。", "我勸你收斂點。", "別在我這兒動歪腦筋。", "哼。"],
    "bad_soft": ["日子再難，也別走那條路。", "我就當沒聽過，你好自為之。"],
    # 動手打人、傷了人
    "bad_fight": ["這種事在青石鎮傳得快。", "火氣這麼大，早晚要吃虧。", "我勸你收斂點。", "哼。"],
    "bad_fight_soft": ["有什麼過不去的，非得動手？", "我就當沒聽過，你好自為之。"],
    # 其他（指錯人、食言、到處打聽……）
    "bad_other": ["這種事在青石鎮傳得快。", "我勸你收斂點。", "哼。"],
    "bad_other_soft": ["我就當沒聽過，你好自為之。"],
    "good": ["這年頭，肯伸手的人不多了。", "看不出來，你還挺講義氣。", "這份情，鎮上的人會記得的。"],
    # 玩家吃了虧（被打、被偷、被逼債、被同行記恨）才說「小心」；依吃的是哪種虧挑句子
    "sorry": ["你自己小心點。"],
    "sorry_hurt": ["沒傷著哪吧？", "你自己小心點。"],
    "sorry_money": ["錢袋可得看緊點。", "你自己小心點。"],
    "sorry_debt": ["那些人惹不起，能躲就躲。", "你自己小心點。"],
    "sorry_trade": ["同行是冤家，你自己掂量著點。", "做生意，難免得罪人。"],
}
SORRY_KIND = {"fight": "sorry_hurt", "debt_beating": "sorry_hurt", "dog_bite": "sorry_hurt",
              "theft": "sorry_money", "caught_stealing": "sorry_money", "theft_report": "sorry_money",
              "debt_threat": "sorry_debt", "debt_warning": "sorry_debt", "property_seized": "sorry_debt",
              "trade_rivalry": "sorry_trade"}
# 玩家只是「經手」、沒有吃虧也沒有做好事做壞事的事：見面不拿來說（請吃飯是主人家自己的事，察看只是看了一眼）
QUIET_TYPES = {"invited"}
HARM_EFFECTS = {"pain", "collapse", "power_loss", "thing_cracked", "thing_shattered", "bleed"}
VICTIM_OF_PLAYER = ["「你還敢站到我面前？」", "「手放在我看得見的地方。」", "「上回的帳，我可沒忘。」", "「離我的錢遠一點。」"]
GUARD_AFTER = ["「出來了？這回的教訓，記住了。」", "「再讓我逮到一次，就不是關幾天的事了。」", "「我盯著你呢。」"]
JAILER_AFTER = ["「喲，出來啦。裡頭的飯不好吃吧？」", "「別再進來了，我可懶得給你送飯。」"]
KINDRED = ["「嘿，原來你也是同道中人。」", "「手藝不行啊，這麼容易就被逮。」", "「下回挑人少的時候。……我什麼都沒說。」"]
THWARTED = ["「又是你。少管別人的閒事。」", "「上回的事，我可記著呢。」", "「別擋我的路。」"]
# 玩家做的好事裡，被攔下、被勸住、被救走的人從誰手裡救走的那一方（玩家這件好事是衝著他來的）
THWARTED_ROLES = ("attacker",)
THANKED = ["「那天的事……謝謝你。」", "「你幫過我，我記著。」", "「上回多虧了你。」"]


def involves_player(n: dict, f: dict) -> bool:
    """這個人「認為」這件事跟玩家有關嗎？有自己的版本就看自己的版本（不知道是誰做的，就不會來找玩家說）。"""
    v = (n["knows"].get(f["id"]) or {}).get("view")
    if v is not None:
        return "player" in (v.get("actor"), v.get("host"))
    return "player" in f["roles"].values()


def own_harm(n: dict, f: dict) -> bool:
    """n 自己（照 n 自己知道的版本）對玩家下的手。"""
    if f["type"] not in HARM_TYPES or f["roles"].get("victim") != "player":
        return False
    v = (n["knows"].get(f["id"]) or {}).get("view")
    actor = v.get("actor") if v is not None else (f["roles"].get("thief") or f["roles"].get("attacker"))
    return actor == n["id"]


HARM_TYPES = ("theft", "caught_stealing", "fight", "debt_beating")
CRIME_DEEDS = {"theft", "caught_stealing", "theft_report", "arrest", "release", "bribe", "petty_theft_past"}
FIGHT_DEEDS = {"fight", "debt_beating", "act", "revenge_vow"}


def act_kind(n: dict, f: dict) -> str | None:
    """玩家的自由行動，在 n 的版本裡是哪一種：傷了人（bad）、幫了人（good），其餘（看一眼、沒什麼結果）不值得提。"""
    v = (n["knows"].get(f["id"]) or {}).get("view") or {}
    eff = set(v.get("effects") or f["data"].get("effects") or ())
    if eff & HARM_EFFECTS:
        return "bad"
    if "relief" in eff:
        return "good"
    return None


def deed_kind(n: dict, f: dict) -> str | None:
    """n 會怎麼看這件跟玩家有關的事：bad（玩家下的手）、good（玩家幫了人）、sorry（玩家吃了虧）、
    thwarted（玩家攔下、勸住的就是 n 自己）；None＝不值得跟玩家提。好壞照 n 在這件事裡站哪一邊算，不是照事情的種類。"""
    t, r = f["type"], f["roles"]
    if t in QUIET_TYPES:
        return None
    if t == "act":
        return act_kind(n, f) if r.get("actor") == "player" else None
    v = (n["knows"].get(f["id"]) or {}).get("view")
    actor = v.get("actor") if v is not None else None
    culprit = actor or r.get("thief") or r.get("attacker") or r.get("culprit") or r.get("accused")
    if culprit == "player" or r.get("suspect") == "player" or r.get("prisoner") == "player" or \
            (t == "release" and r.get("who") == "player"):
        return "bad"
    if t in GOOD_TYPES:
        # 好事是對被幫的人、旁人而言；被攔下、被勸住的那一方，在他自己這邊是玩家壞了他的事
        if any(r.get(role) == n["id"] for role in THWARTED_ROLES):
            return "thwarted"
        return "good"
    if t in SORRY_KIND and "player" in (r.get("victim"), r.get("debtor"), r.get("who")):
        return "sorry"
    return None


def deed_remark(w, nid) -> str | None:
    """nid 聽說過玩家做的事時，見面會提起。每個故事只提一次（故事有新進展才會再提），
    不是每個人都會提——當事人、在場的人、捕快一定會，其他人看性子。回傳整句台詞或 None。"""
    p = w.player
    n = w.npcs[nid]
    remarked = w.text.setdefault("remarked", {}).setdefault(nid, {})
    best = None
    for key, facts in stories_of(w, nid).items():
        # 玩家自己告訴他的事，他不會再拿來對玩家說一遍
        mine = [f for f in facts if involves_player(n, f) and f["type"] not in MINOR_TYPES
                and n["knows"].get(f["id"], {}).get("src") != "player" and deed_kind(n, f)]
        # 自己對玩家下的手（偷你的錢、打你）不會順口跟你提；要說出口是另一回事（confess.py，世界層擲骰）
        if any(own_harm(n, f) for f in mine):
            continue
        if not mine or mine[-1]["day"] < w.day - 8 or remarked.get(key, 0) >= len(mine):
            continue
        score = (max(f["importance"] for f in mine), mine[-1]["day"])
        if best is None or score > best[0]:
            best = (score, key, mine, facts)
    if not best:
        return None
    _, key, mine, facts = best
    remarked[key] = len(mine)
    latest = mine[-1]
    involved = nid in latest["roles"].values() or any(n["knows"].get(f["id"], {}).get("src") == "witness" for f in mine)
    role_guard = nid in office.patrol(w) and key == "crime:player"
    if not (involved or role_guard or chance(w, nid, 30 + n["traits"]["gossip"] * 5 + abs(w.opinion(nid, "player")) / 3)):
        return None
    name = w.name(nid)
    culprit = w.culprit_of(latest)
    kind = deed_kind(n, latest)
    if key == "crime:player":
        arrested = any(f["type"] == "arrest" for f in mine)
        if any(f["roles"].get("victim") == nid for f in mine):
            return f"{name}一見是你，臉就沉了下來：{pick(w, nid, VICTIM_OF_PLAYER)}"
        if arrested and nid == office.captain(w):
            return f"{name}斜眼看你：{pick(w, nid, GUARD_AFTER)}"
        if arrested and nid == office.deputy(w):
            return f"{name}咧嘴一笑：{pick(w, nid, JAILER_AFTER)}"
    if kind == "thwarted":
        # 被玩家攔下、勸住的人：不會反過來誇玩家講義氣
        return f"{name}一見是你，臉就沉了下來：{pick(w, nid, THWARTED)}"
    if latest["type"] == "act" and latest["roles"].get("target") == nid:
        # 玩家的手是落在自己身上的：幫了就道謝，傷了就翻臉
        return f"{name}：{pick(w, nid, THANKED)}" if kind == "good" else \
            f"{name}一見是你，臉就沉了下來：{pick(w, nid, VICTIM_OF_PLAYER)}"
    if latest["type"] in GOOD_TYPES and culprit != "player" and nid in latest["roles"].values() and \
            latest["roles"].get("attacker") != nid:
        return f"{name}：{pick(w, nid, THANKED)}"
    if key == "crime:player" and any(f["type"] in ("caught_stealing", "theft") and f["roles"].get("thief") == nid
                                     for f in w.facts_known(nid)):
        return f"{name}瞇著眼睛打量你：{pick(w, nid, KINDRED)}"
    if kind == "sorry" and nid in latest["roles"].values():
        return None     # 自己就是讓玩家吃虧的另一方（討債的、記恨的同行）：不會反過來叫玩家小心
    if kind == "bad" and nid in (latest["roles"].get("victim"), latest["roles"].get("target")):
        # 挨打、被偷的就是自己：自己身上的事，不會是從街上聽來的
        return f"{name}一見是你，臉就沉了下來：{pick(w, nid, VICTIM_OF_PLAYER)}"
    if kind == "bad" or key == "crime:player":
        harsh = w.opinion(nid, "player") < 30 and n["traits"]["kind"] < 7
        fam = "" if key == "crime:player" or latest["type"] in CRIME_DEEDS else \
            "_fight" if latest["type"] in FIGHT_DEEDS else "_other"
        mood = f"bad{fam}" if harsh else f"bad{fam}_soft" if fam else "bad_soft"
        look = "bad"
    elif kind == "good":
        mood = look = "good"
    else:
        look = "sorry"
        mood = SORRY_KIND.get(latest["type"], "sorry")
    src = n["knows"].get(latest["id"], {}).get("src", "town")
    if nid in latest["roles"].values():
        heard = ""          # 自己就在這件事裡：不說「聽說」
    else:
        heard_pool = DEED_HEARD["npc"] if src in w.npcs else DEED_HEARD.get(src, DEED_HEARD["town"])
        heard = T.fill(pick(w, nid, heard_pool), x=w.name(src) if src in w.npcs else "")
    body = story_text(w, mine, speaker=nid, owner=nid)
    tail = pick(w, nid, DEED_TAIL[mood], optional=True) or ""
    # 聽來的才用問句跟你求證；親眼看見、自己在場的，就是直說
    asks = look != "sorry" and src not in ("witness", "self") and nid not in latest["roles"].values()
    line = f"{name}{pick(w, nid, DEED_LOOK[look])}：「{heard}{body}{'？' if asks else '。'}{tail}」"
    # 記下這句是哪個口氣（好、壞、替玩家擔心）、講的是哪件事：playcheck 照事實裡玩家的身分對照（R1）
    from . import tags

    return tags.note(w, line, what="deed_remark", mood=mood, facts=latest["id"])
