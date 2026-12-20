"""救命：家裡有人病危時，旁人能做的事——全部是擲骰，沒有保底。

起因（docs/proposals/2026-12-13-rumor-wording-slm.md 第八節）：臥病的鎮民斷藥死亡時，多數日子藥櫃裡其實有藥，
四成的日子家人也買得起，卻因為「買藥」跟閒聊、喝酒、還債平起平坐而錯過；大夫只照價賣；藥只能等行商。
這裡補上四件事，每一件都只是讓人多一種選擇、提高某個選擇的機率，結果仍由擲骰決定（日常選擇那一類）：

1. 越危急越急：家人病得越重，越常出門辦事（行動機率），買藥的權重越高（`urgency`、`act_boost`、`medicine_weight`）。
2. 救命優先：急著買藥時，喝酒、賭、閒聊、亂猜的權重壓低；手上的錢扣掉還債就買不起藥時，到期的債比較可能先拖著（`distract_scale`、`repay_scale`）。
3. 大夫賒帳或減價：錢不夠一帖時，大夫依自己的性子（心軟、貪財）、跟買藥的人和病人的交情、病情輕重擲骰；
   成了再擲一次決定是減價（差額不收）還是賒帳（記成一筆借款）。欠大夫的錢還沒還，下一次就難了（`doctor_chance`、`doctor_terms`）。
4. 家裡先備一帖：藥櫃還有好幾帖、手頭寬裕時，家人可能先買一帖放在家裡；病人斷藥時拿出來用（`daily`）。
   這是行商以外最小的藥源：藥還是從同一個藥櫃、用同一個價錢買的，不憑空生藥，不碰整個經濟。
   去鄰鎮找藥、便宜的土方等等需要出遠門或新的貨源，牽動經濟與行程，先不做。

只讀這個人自己知道的事：家人病得多重（同住、看得到）、自己手上有多少錢、自己欠誰的錢。大夫的決定讀大夫自己的性子與交情。

強度刻意調得溫和（2026-12 作者決定）：四項全開到底時 200 局零死亡，等於繞一圈做出保底；現在約 4～5% 的局病人仍會走。
"""

from __future__ import annotations

URGENT_FROM = 75          # 家人的身子低於這個值、又快斷藥，就算「急著買藥」（跟 sim.update_needs 的門檻一致）
ACT_BOOST = 0.05          # 最危急時，每個時辰多出來的行動機率（調弱前 0.30：200 局零死亡，等於變相保底）
MEDICINE_URGENT_W = 0.5   # 最危急時，買藥權重放大到 1＋0.5＝1.5 倍
DISTRACT = ("gossip", "speculate", "drink", "gamble", "idle")
DISTRACT_CUT = 0.25       # 最危急時，上面這些事的權重剩四分之三
REPAY_CUT = 0.25          # 最危急、還了債就買不起藥時，到期還錢的機率剩四分之三
ASK_DOCTOR_W = 0.6        # 錢不夠一帖、只能去求大夫時，買藥權重打六折（不知道大夫肯不肯）

DOCTOR = "bai"
DOCTOR_BASE = -40        # 大夫肯不肯通融：基礎＋心軟×DOCTOR_KIND_W－貪財×DOCTOR_GREED_W＋交情＋病情
DOCTOR_KIND_W = 6
DOCTOR_GREED_W = 4
DOCTOR_OWED_PENALTY = 40  # 還欠著大夫的錢，再開口就難
DISCOUNT_BASE = 20        # 大夫成全時，減價（差額不收）而不是記帳的機率基礎

HOARD_MIN_STOCK = 3       # 藥櫃至少還有這麼多帖，才會有人多買一帖放家裡（不把最後幾帖買光）
HOARD_SPARE = 20          # 買了這帖之後手上至少還剩這麼多
HOARD_BASE = 1            # 每天擲一次：HOARD_BASE＋心軟×HOARD_KIND_W（%）
HOARD_KIND_W = 0.5
USE_RESERVE_PCT = 90      # 病人斷藥時把家裡那帖拿出來


def patient_of(w, n: dict) -> str | None:
    """n 正在替哪個家人張羅藥（sim.update_needs 排出的 medicine 需要）。"""
    nd = next((x for x in n.get("needs", []) if x["type"] == "medicine"), None)
    return nd["for"] if nd else None


def urgency(w, n: dict) -> float:
    """0～1：家人病得多重。只看替家人買藥的需要（自己生病看大夫不算）。"""
    pid = patient_of(w, n)
    if not pid or pid == n["id"] or pid not in w.npcs:
        return 0.0
    hp = w.npcs[pid]["health"]
    return max(0.0, min(1.0, (URGENT_FROM - hp) / URGENT_FROM))


def act_boost(w, n: dict) -> float:
    return ACT_BOOST * urgency(w, n)


def medicine_weight(w, n: dict, base: float) -> float:
    return base * (1 + MEDICINE_URGENT_W * urgency(w, n))


def distract_scale(w, n: dict, behavior: str) -> float:
    if behavior not in DISTRACT:
        return 1.0
    return 1 - DISTRACT_CUT * urgency(w, n)


def repay_scale(w, n: dict, due_amount: int) -> float:
    """還了這筆債，手上的錢還夠不夠買一帖？不夠的話，越危急越可能先拖著。"""
    from . import sim

    u = urgency(w, n)
    if not u or n["money"] - due_amount >= sim.MEDICINE_PRICE:
        return 1.0
    return 1 - REPAY_CUT * u


# ---------------- 大夫 ----------------
def owes_doctor(w, who: str) -> bool:
    return any(ln["lender"] == DOCTOR for ln in w.open_loans(borrower=who))


def doctor_chance(w, buyer: str, patient: str) -> float:
    """大夫肯不肯通融：心軟加分、貪財扣分；跟買藥的人、跟病人的交情；病得越重越不忍心；還欠著錢就難了。"""
    d = w.npcs[DOCTOR]
    t = d["traits"]
    hp = w.npcs[patient]["health"]
    pct = (DOCTOR_BASE + t["kind"] * DOCTOR_KIND_W - t["greed"] * DOCTOR_GREED_W
           + w.opinion(DOCTOR, buyer) / 3 + w.opinion(DOCTOR, patient) / 4
           + max(0, URGENT_FROM - hp) / 3)
    if owes_doctor(w, buyer):
        pct -= DOCTOR_OWED_PENALTY
    return pct


def doctor_terms(w, buyer: str, patient: str) -> str | None:
    """錢不夠一帖時去求大夫。回傳 "discount"（差額不收）、"credit"（差額記帳）或 None（不肯）。"""
    d = w.npcs.get(DOCTOR)
    if not d or not w.free(DOCTOR) or w.medicine_stock <= 0:
        return None
    if not w.roll(doctor_chance(w, buyer, patient), "choice", lo=1):
        return None
    t = d["traits"]
    return "discount" if w.roll(DISCOUNT_BASE + t["kind"] * 5 - t["greed"] * 4, "choice") else "credit"


# ---------------- 家裡先備一帖 ----------------
def daily(w):
    """每天清晨：病人斷藥了，家裡備著的那帖拿出來；手頭寬裕、藥櫃還多的話，可能先買一帖備著。"""
    from . import sim

    for nid, n in w.npcs.items():
        if n["status"] != "normal" or n.get("bedridden"):
            continue
        for pid in w.family_of(nid):
            p = w.npcs.get(pid)
            if not p or p["status"] != "normal" or not p.get("bedridden"):
                continue
            if n.get("med_reserve", 0) > 0 and p["medicine_days"] <= 0:
                if w.roll(USE_RESERVE_PCT, "choice"):
                    n["med_reserve"] -= 1
                    p["medicine_days"] += 3
                    w.add_fact("medicine", {"giver": nid, "receiver": pid}, place=sim.bed(p), secrecy="private",
                               importance=2, data={"from_home": True}, known_by=[nid, pid])
                    w.bump("medicine_from_home")
                continue
            if (n.get("med_reserve", 0) < 1 and w.medicine_stock >= HOARD_MIN_STOCK and w.free(DOCTOR)
                    and n["money"] >= sim.MEDICINE_PRICE + HOARD_SPARE
                    and w.roll(HOARD_BASE + n["traits"]["kind"] * HOARD_KIND_W, "choice", lo=1)):
                w.transfer(nid, DOCTOR, sim.MEDICINE_PRICE)
                w.medicine_stock -= 1
                n["med_reserve"] = n.get("med_reserve", 0) + 1
                w.bump("medicine_reserved")
