"""出身與技能進到世界裡：「只有你做得到」的事。

- 懂醫的人看得出誰病著，可以替人看診、施治；看好了，病人會照自己的家底付一點診金（玩家的收入來源之一）。
  看診與施治都走自由行動的同一條路（`act.resolve`）：看到什麼由玩家的感官與見識決定，治不治得好由世界決定。
- 跟同行（見識有重疊的人）可以聊行話：對方挑一件那一行的事告訴你——醫者聊病人、練武的聊打架、做生意的聊錢。
  這是通用規則，不是寫死哪個出身配哪個人。
- 這裡只產生動作與它的結果；動作 id 一樣由伺服器產生、驗證。
"""

from __future__ import annotations

from . import mind, sim
from .world import COST

MED_DOMAINS = {"medicine_trad", "medicine_modern", "herbal"}

# 每一門見識：聊起來叫什麼、那一行的人會聊哪一類事
DOMAIN_TALK = {
    "medicine_trad": ("醫術", {"ill", "worse", "recovered", "medicine", "death"}),
    "medicine_modern": ("醫術", {"ill", "worse", "recovered", "medicine", "death"}),
    "herbal": ("藥材", {"ill", "worse", "recovered", "medicine"}),
    "martial": ("拳腳功夫", {"fight", "debt_beating", "rescue", "revenge_vow"}),
    "neigong": ("內家功夫", {"fight", "rescue"}),
    "trade": ("生意", {"trader", "loan", "loan_repaid", "property_seized", "wages_unpaid", "rent_unpaid", "gamble_win"}),
    "lore": ("學問", {"letter", "news", "accusation"}),
}
FEE_CAP = 10          # 一次診金最多幾文
FEE_SHARE = 4         # 病人拿出家底的幾分之一（家底不夠就少給，甚至不給）


def domains(e: dict) -> set[str]:
    return set(mind.mind(e)["domains"])


def unwell(w, nid: str) -> bool:
    """看得出來不舒服：病著、帶著傷、躺著起不來。這是外表看得到的樣子，不是讀別人的病歷。"""
    n = w.npcs[nid]
    return n["status"] == "normal" and (n["condition"] != "healthy" or n["health"] < 70 or bool(n.get("bedridden"))
                                        or n.get("symptom_until", -1) >= w.day)


def treat_modality(w) -> str | None:
    """玩家實際會的施治方式（世界裁定過的能力）：會用藥的用藥，會推拿診治的施治。"""
    mods = {a["modality"] for a in w.player.get("abilities", [])}
    return "chemical" if "chemical" in mods else "care" if "care" in mods else None


def shared_trades(w, nid: str) -> list[str]:
    """玩家跟這個人有交集的那幾門見識（依 DOMAIN_TALK 的說法去重）。"""
    common = domains(w.player) & domains(w.npcs[nid])
    seen, out = set(), []
    for d in sorted(common):
        if d in DOMAIN_TALK and DOMAIN_TALK[d][0] not in seen:
            seen.add(DOMAIN_TALK[d][0])
            out.append(d)
    return out


def actions_for(w, nids, talking: bool = False) -> list[dict]:
    from .player import act_, asleep

    out = []
    p = w.player
    med = bool(domains(p) & MED_DOMAINS)
    mod = treat_modality(w)
    for nid in nids:
        if nid not in w.npcs or asleep(w, nid) or not unwell(w, nid):
            continue
        name = w.name(nid) if nid in p["met"] else f"那個{w.npcs[nid]['role']}"
        if med:
            out.append(act_(f"diagnose:{nid}", f"替{name}看看哪裡不舒服", "role"))
        if mod:
            out.append(act_(f"cure:{nid}", f"替{name}{'抓藥用藥' if mod == 'chemical' else '推拿施治'}", "role"))
    if talking and nids:
        nid = nids[0]
        done = p.get("shop_talk", {}).get(nid) == w.day
        for d in shared_trades(w, nid):
            if not done:
                out.append(act_(f"shoptalk:{d}", f"跟{w.name(nid)}聊聊{DOMAIN_TALK[d][0]}上的事", "talk"))
    return out


def do(w, kind: str, arg: str):
    if kind == "diagnose":
        return diagnose(w, arg)
    if kind == "cure":
        return cure(w, arg)
    if kind == "shoptalk":
        return shoptalk(w, arg)


def diagnose(w, nid: str):
    """看診＝仔細察看一個人（觸診、聞、問）。看到什麼、當它是什麼病，都出自玩家自己的感官與見識。"""
    from . import act

    act.resolve(w, {"verb": "examine", "target": f"p:{nid}", "purpose": "learn", "means": None, "modality": None,
                    "text": "", "deep": True, "hypothesis": None})


def cure(w, nid: str):
    """施治：走自由行動的「醫治」。有效時病人依家底付診金；家底薄的給不起，玩家也照樣幫了。"""
    from . import act

    before = len(w.player["deeds"])
    act.resolve(w, {"verb": "treat", "target": f"p:{nid}", "purpose": "help", "means": None,
                    "modality": treat_modality(w), "text": "", "deep": False, "hypothesis": None})
    new = [w.facts[f] for f in w.player["deeds"][before:] if f in w.facts]
    if any("relief" in f["data"].get("effects", []) for f in new):
        pay_fee(w, nid)


def pay_fee(w, nid: str):
    n = w.npcs[nid]
    paid = w.player.setdefault("fees", {})
    if paid.get(nid) == w.day or w.opinion(nid, "player") < -10:
        return
    fee = min(FEE_CAP, n["money"] // FEE_SHARE)
    paid[nid] = w.day
    if fee <= 0:
        sim.beat(w, "action", f"{w.name(nid)}拿不出錢來，只是一個勁地道謝。")
        w.adjust_opinion(nid, "player", 3)
        return
    w.transfer(nid, "player", fee)
    w.adjust_opinion(nid, "player", 2)
    sim.beat(w, "action", f"{w.name(nid)}執意塞給你{fee}文，算是診金。")


def shoptalk(w, domain: str):
    """跟同行聊行話：對方挑一件那一行裡你還不知道的事說給你聽；沒有新鮮事，就只是聊得投機。一天一次。"""
    from . import dialogue

    nid = w.player["talking_to"]
    label, types = DOMAIN_TALK[domain]
    w.player.setdefault("shop_talk", {})[nid] = w.day
    w.adjust_opinion(nid, "player", 3)
    if not dialogue.share_one(w, nid, None, lead=True, types=types):
        sim.beat(w, "action", f"你跟{w.name(nid)}聊了好一陣{label}上的門道，彼此都覺得遇到了懂行的人。")
    sim.advance(w, COST["talk"])
