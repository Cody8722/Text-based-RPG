"""命令列工具（開發／除錯／備用介面）。

  python -m rpg.cli sim --seed 7 --days 60 [--chains] [--all]   不需玩家，讓世界自己跑，印出編年史（會劇透）
  python -m rpg.cli play [--seed 7]                              終端機版遊玩（網頁介面的備用品）
  python -m rpg.cli scenes --seeds 40 --days 60 [--policy work|wander|haunt]   能碰上的場面有多少（只印數字）
  python -m rpg.cli econ --seeds 40 --days 60 [--policy work|frugal|idle] [--skills herbal]   老實過日子的玩家錢夠不夠活（只印數字）
  python -m rpg.cli playcheck [--seeds 10 --days 30 --policy random,honest --json out.json]   腳本化試玩，檢查可玩標準
  python -m rpg.cli herbs --seeds 100 --days 60 [--bg escort,scholar]   上山採藥：採到幾把、採錯率、熟練（只印數字）
  python -m rpg.cli flows --seeds 120 --days 60 [--out 報告.md]   錢的流水帳與影子物價（只記錄，只印數字）
  python -m rpg.cli footfall --seed 42 --days 10 [--day 9] [--policy work]   人流熱力圖：某天各坊各時辰的進出與停留（上帝視角）
  python -m rpg.cli sightings --seed 42 --days 10 [--who zhang]   目擊簿：誰這幾天看見誰、在哪、跟誰在一起（上帝視角，線人第一支）
  python -m rpg.cli inform --seeds 20 --days 20 [--show 12]   跟人打聽下落：肯說、記準、說謊、出賣各擲了幾次中了幾次，附幾段對話（線人第二支）
  python -m rpg.cli watch --seeds 20 --days 20 [--show 8]     託人留意：答應、忘了、回報時機、記準、說謊、出賣各擲幾次，回報幾次（線人第三支）
  python -m rpg.cli mapgen --seed 7 [--svg 地圖.svg] [--log] [--json 地圖.json]   長一個鎮的地圖看看（不碰世界）
  python -m rpg.cli mapgen --check 1000 [--first-seed 1]   硬條件、重抽次數、生成時間的統計
  python -m rpg.cli festival --seeds 40 [--first-seed 1] [--policy work] [-v]   上元節：燈節三晚跟前三晚比人流與事情（上帝視角）
  econ、playcheck、scenes、flows、herbs、mapgen、footfall、festival、sightings、inform、watch 不收保留給人工試玩的種子（≥ 900000，見 rpg/holdout.py），除非加 --holdout。
"""

from __future__ import annotations

import argparse
import sys

from . import devtools, sim
from .game import Game
from .narrator import Narrator
from .player import ActionError, BACKGROUNDS
from .world import new_world

GROUP_TITLES = {"pending": "此刻", "people": "這裡的人", "talk": "交談", "ask": "打聽", "tell": "說出你知道的事",
                "money": "錢與東西", "role": "其他", "accuse": "指認", "here": "此地", "trace": "追查", "seek": "打聽某人剛才是不是打這兒經過", "move": "前往", "self": "自己"}


def utf8_stdout():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass


def cmd_sim(a):
    w = new_world(a.seed, "drifter")
    w.player["location"] = "inn"
    for _ in range(a.days):
        sim.advance_to_next_dawn(w)
        w.pending = None
    s = devtools.summarize(w)
    print(f"seed={w.seed} day={s['day']} genes={s['genes']}")
    print(f"alive={s['alive']} dead={s['dead']} fled={s['fled']} jailed={s['jailed']} seized={s['owners']} max_chain={s['max_chain']}")
    types = None if a.all else {"death", "fled", "arrest", "theft", "caught_stealing", "debt_beating", "property_seized",
                                "evicted", "debt_transferred", "fight", "fired", "quit_job", "revenge_vow", "debt_paid_by",
                                "help_money", "fire", "arrival", "bribe"}
    for line in devtools.chronicle(w, types=types):
        print(line)
    if a.chains:
        print("\n== 最長的因果鏈 ==")
        for ch in devtools.longest_chains(w, 5):
            print("  " + "\n   → ".join(devtools.T.fact_text(w, w.facts[f]) for f in ch))
            print()


def refuse_holdout(tool: str, a):
    """自動工具碰到保留給人工試玩的種子：沒加 --holdout 就說明原因並以結束碼 2 離開（見 rpg/holdout.py）。"""
    from . import holdout

    try:
        holdout.refuse(tool, range(a.first_seed, a.first_seed + a.seeds), a.holdout)
    except holdout.HoldoutSeedError as e:
        print(e, file=sys.stderr)
        sys.exit(2)


def cmd_econ(a):
    from . import econ

    bgs = a.bg.split(",") if a.bg else None
    refuse_holdout("econ", a)
    skills = tuple(a.skills.split(",")) if a.skills else ()
    print(f"policy={a.policy} seeds={a.first_seed}..{a.first_seed + a.seeds - 1} days={a.days}"
          + (f" skills={','.join(skills)}" if skills else ""))
    print(f"{'出身':<8}{'中位數':>6}{'P10':>6}{'P90':>6}{'最多':>6}{'破產局':>6}{'日收入':>7}")
    for bg, r in econ.report(a.seeds, a.days, a.policy, bgs, a.first_seed, skills, allow_holdout=a.holdout).items():
        print(f"{BACKGROUNDS[bg]['name']:<6}{r['median']:>8}{r['p10']:>6}{r['p90']:>6}{r['max']:>6}"
              f"{r['broke_worlds']:>6}/{r['n']:<3}{r['income_per_day']:>6}")


def cmd_scenes(a):
    from . import scenestats

    refuse_holdout("scenes", a)
    print(f"policy={a.policy} bg={a.bg} seeds={a.first_seed}..{a.first_seed + a.seeds - 1} days={a.days}")
    r = scenestats.report(a.seeds, a.days, a.policy, a.bg, a.first_seed)
    print(f"{'場面':<16}{'全鎮':>6}{'玩家親眼':>8}")
    for t in scenestats.SCENE_TYPES:
        print(f"{t:<16}{r['world'][t]:>6}{r['seen'][t]:>8}")
    print("玩家碰上的分岔：" + "、".join(f"{k} {v}" for k, v in sorted(r["pending"].items())) or "無")
    print(f"有碰上分岔的局：{r['games_with_pending']}/{r['n']}")


def cmd_herbs(a):
    from . import herbstats

    print(f"seeds={a.first_seed}..{a.first_seed + a.seeds - 1} days={a.days}")
    try:
        r = herbstats.report(a.seeds, a.days, a.bg.split(",") if a.bg else None, a.first_seed, no_chen=a.no_chen)
    except Exception as e:  # holdout
        from . import holdout

        if isinstance(e, holdout.HoldoutSeedError):
            print(e, file=sys.stderr)
            sys.exit(2)
        raise
    print("\n".join(herbstats.lines(r)))


def cmd_playcheck(a):
    import json

    from . import playcheck

    bgs = a.bg.split(",") if a.bg else None
    pols = tuple(x for x in a.policy.split(",") if x)
    bad = [x for x in pols if x not in playcheck.POLICIES]
    if bad:
        sys.exit(f"沒有這種玩法：{','.join(bad)}（可用 {','.join(playcheck.POLICIES)}）")

    def tick(r):
        if a.verbose:
            print(f"  {r.bg}/{r.policy}/種子{r.seed}：{r.steps} 步，{sum(sum(c.values()) for c in r.viol.values())} 條違規",
                  flush=True)

    refuse_holdout("playcheck", a)
    res = playcheck.check(a.seeds, a.days, pols, bgs, a.first_seed, progress=tick, allow_holdout=a.holdout)
    for line in playcheck.format_report(res, a.seeds, a.days):
        print(line)
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(res, f, ensure_ascii=False, indent=1)
    if a.strict and not all(res["passed"].values()):
        sys.exit(1)


def read_choice(prompt: str, n: int) -> int | None:
    try:
        raw = input(prompt).strip()
    except EOFError:
        return None
    if raw in ("q", "quit", "exit"):
        return None
    if raw.isdecimal():
        try:
            k = int(raw)
        except ValueError:
            return -1
        return k if 1 <= k <= n else -1
    return -1


def show(resp):
    v = resp["view"]
    for b in v["beats"]:
        if b["kind"] == "ambient":
            print(f"  （{b['text']}）")
        else:
            print(b["text"])
    print(f"\n—— 第{v['day']}日 {v['period']}｜{v['location']['name']}｜{v['weather']}｜錢 {v['player']['money']} 文｜{v['player']['health_word']}")


def cmd_play(a):
    game = Game(save_dir=a.save_dir, narrator=Narrator(mode="off"), autosave=True)
    keys = list(BACKGROUNDS)
    for i, k in enumerate(keys, 1):
        print(f"{i}. {BACKGROUNDS[k]['name']}——{BACKGROUNDS[k]['desc']}")
    c = read_choice("選一個出身：", len(keys))
    if not c or c < 0:
        return
    slots = game.slots()
    for it in slots:
        desc = "（空）" if it["empty"] else it.get("broken") or f"{it['background']}，第{it['day']}日，{it['place']}，種子 {it['seed']}"
        print(f"存檔槽 {it['slot']}：{desc}")
    default = next((it["slot"] for it in slots if it["empty"]), None)
    slot = default if default is not None else read_choice("三個槽位都有旅程了，選一個覆蓋：", len(slots))
    if slot is None or slot < 0:
        return
    overwrite = False
    if not slots[slot - 1]["empty"]:
        try:
            ok = input(f"存檔槽 {slot} 已經有旅程，覆蓋嗎？（舊檔會先備份）y/N：").strip().lower()
        except EOFError:
            return
        if ok != "y":
            return
        overwrite = True
    resp = game.new(keys[c - 1], a.seed, slot=slot, overwrite=overwrite)
    while True:
        show(resp)
        acts = resp["view"]["actions"]
        group = None
        for i, x in enumerate(acts, 1):
            if x["group"] != group:
                group = x["group"]
                print(f"  [{GROUP_TITLES.get(group, group)}]")
            print(f"   {i:>2}. {x['label']}")
        c = read_choice("> ", len(acts))
        if c is None:
            print("（離開遊戲，進度已自動存檔）")
            return
        if c < 0:
            print("（請輸入清單上的數字，q 離開）")
            continue
        try:
            resp = game.act(acts[c - 1]["id"])
        except ActionError as e:
            print(f"（{e}）")


def cmd_flows(a):
    from . import flows

    def tick(seed):
        if a.verbose:
            print(f"  種子{seed} 跑完", flush=True)

    refuse_holdout("flows", a)
    runs = flows.collect(a.seeds, a.days, a.first_seed, a.policy, progress=tick, allow_holdout=a.holdout)
    text = "\n".join(flows.report_lines(flows.summarize(runs, a.days)))
    print(text)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")


def cmd_footfall(a):
    """跑一局（腳本玩家照 econ 的方式過日子），印某天各坊各時辰的人流表。"""
    from . import econ, footfall, holdout, player as P
    from .world import new_world

    try:
        holdout.refuse("footfall", [a.seed], a.holdout)
    except holdout.HoldoutSeedError as e:
        print(e, file=sys.stderr)
        sys.exit(2)
    w = new_world(a.seed, a.bg)
    if not footfall.active(w):
        print("這一局沒有地圖（舊鎮），不記人流。")
        return
    start, state, steps = w.day, {}, 0
    while w.day - start < a.days and steps < a.days * 120:
        steps += 1
        try:
            P.perform(w, econ.choose(w, a.policy, state))
        except P.ActionError:
            P.perform(w, "wait")
    shown = a.day if a.day else w.display_day(w.day) - 1
    day = shown + w.day_offset
    if day not in footfall.days(w):
        kept = [w.display_day(d) for d in footfall.days(w)]
        print(f"第 {shown} 日沒有紀錄（只留最近 {footfall.KEEP_DAYS} 天；有紀錄的顯示日：{kept[0]}～{kept[-1]}）")
        return
    print("\n".join(footfall.table_lines(w, day)))


def cmd_festival(a):
    """跑好幾局到燈節過完，比燈節三晚跟前三晚的人流與事情。"""
    from . import festivalstats, holdout

    seeds = list(range(a.first_seed, a.first_seed + a.seeds))
    try:
        holdout.refuse("festival", seeds, a.holdout)
    except holdout.HoldoutSeedError as e:
        print(e, file=sys.stderr)
        sys.exit(2)
    results = []
    for sd in seeds:
        r = festivalstats.run(sd, a.policy, a.bg, allow_holdout=a.holdout)
        if r is None:
            continue
        results.append(r)
        if a.verbose:
            print(festivalstats.row_line(r), flush=True)
    text = "\n".join(festivalstats.report(results))
    print(text)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write(text + "\n")


def cmd_sightings(a):
    """跑一局（腳本玩家照 econ 的方式過日子），印誰看見得多；給 --who 再印那個人的目擊簿。"""
    from . import econ, holdout, player as P, sightings

    try:
        holdout.refuse("sightings", [a.seed], a.holdout)
    except holdout.HoldoutSeedError as e:
        print(e, file=sys.stderr)
        sys.exit(2)
    w = new_world(a.seed, a.bg)
    if not sightings.active(w):
        print("這一局沒有地圖（舊鎮），不記目擊簿。")
        return
    if a.who and a.who != "player" and a.who not in w.npcs:
        print(f"沒有這個人：{a.who}（可用的代號：{'、'.join(sorted(w.npcs))}、player）", file=sys.stderr)
        sys.exit(2)
    start, state, steps = w.day, {}, 0
    while w.day - start < a.days and steps < a.days * 120:
        steps += 1
        try:
            P.perform(w, econ.choose(w, a.policy, state))
        except P.ActionError:
            P.perform(w, "wait")
    print("\n".join(sightings.coverage_lines(w)))
    if a.who:
        print()
        print("\n".join(sightings.book_lines(w, a.who)))


def cmd_inform(a):
    """腳本玩家照 econ 的方式過日子；眼前有人、今天在這裡還沒問過，就停下來問「這一帶誰最清楚」、
    問兩個人這幾天的下落（被拒就塞錢再問一次）。印擲骰統計、說出口的真假、出賣傳到了沒，與幾段對話。"""
    from . import econ, holdout, informant, player as P

    seeds = list(range(a.first_seed, a.first_seed + a.seeds))
    try:
        holdout.refuse("inform", seeds, a.holdout)
    except holdout.HoldoutSeedError as e:
        print(e, file=sys.stderr)
        sys.exit(2)
    total = {t: [0, 0] for t in informant.TAGS}
    told = {"真": 0, "記岔或說謊": 0}
    paid = betray = delivered = 0
    shown = []
    for seed in seeds:
        w = new_world(seed, a.bg)
        start, state, steps, asked = w.day, {}, 0, set()
        while w.day - start < a.days and steps < a.days * 200:
            steps += 1
            p = w.player
            loc = p["location"]
            here = [i for i in w.present_npcs(loc) if not P.asleep(w, i)] if loc else []
            if not w.pending and not p.get("talking_to") and here and (w.day, loc) not in asked:
                asked.add((w.day, loc))
                nid = here[0]
                ids = [x["id"] for x in P.available_actions(w)]
                if f"talk:{nid}" not in ids:
                    continue
                said = []

                def run(aid):
                    P.perform(w, aid)
                    said.extend(x["text"] for x in w.feed if x.get("text"))
                run(f"talk:{nid}")
                for _ in range(8):
                    if not p.get("talking_to") or w.pending:
                        break
                    opts = [x["id"] for x in P.available_actions(w)]
                    pick = next((o for o in opts if o.startswith("seen_paid:")), None) or \
                        next((o for o in opts if o == "who_knows"), None) or next((o for o in opts if o.startswith("seen:")), None) or \
                        next((o for o in opts if o.startswith("ask_about:")), None)   # 下落要先打聽過那個人才問
                    if not pick:
                        break
                    run(pick)
                if p.get("talking_to") and "end_talk" in [x["id"] for x in P.available_actions(w)]:
                    run("end_talk")
                if len(shown) < a.show:
                    shown.append(f"[種子{seed} 第{w.display_day(w.day)}日] " + " ／ ".join(said))
                continue
            try:
                P.perform(w, econ.choose(w, a.policy, state))
            except P.ActionError:
                P.perform(w, "wait")
        for t, (n, h) in informant.roll_stats(w.flags.get("_roll_log", [])).items():
            total[t][0] += n
            total[t][1] += h
        for f in w.facts.values():
            if f["type"] == "sighting":
                told["真" if f["truth"] else "記岔或說謊"] += 1
            if f["type"] == "help_money" and f["data"].get("for") == "inform":
                paid += f["data"].get("amount", 0)
            if f["type"] == "prying" and f["data"].get("via"):
                betray += 1
                if f["id"] in w.npcs[f["roles"]["about"]]["knows"]:
                    delivered += 1
    names = {"inform_who_willing": "肯說這一帶誰最清楚", "inform_willing": "肯說某人的下落", "inform_recall": "記得準",
             "inform_lie": "說謊", "inform_betray": "出賣（記下要跟被問的人說）"}
    print(f"跟人打聽下落：{len(seeds)} 局 × {a.days} 天（出身 {a.bg}、平常照 econ {a.policy}）")
    for t, (n, h) in total.items():
        print(f"  {names[t]}：擲 {n} 次，中 {h} 次（{h / n:.0%}）" if n else f"  {names[t]}：沒擲過")
    print(f"  說出口的下落：真的 {told['真']} 條、記岔或說謊 {told['記岔或說謊']} 條")
    print(f"  塞給線人的錢：共 {paid} 文（都到了對方手上）")
    print(f"  出賣：{betray} 次記下要說，其中 {delivered} 次已經碰上被問的人、說給他聽了")
    if shown:
        print()
        print("幾段對話：")
        for s_ in shown:
            print("  " + s_)


def cmd_watch(a):
    """腳本玩家照 econ 的方式過日子；眼前有人、今天在這裡還沒找他說過話，就上前：託過他的先問有消息沒，
    再打聽一個人、問下落、託他之後留意。印擲骰統計、答應／忘了／回報（自己開口、被問才說）、真假、錢與出賣，附幾段對話。"""
    from . import econ, holdout, informant, player as P

    seeds = list(range(a.first_seed, a.first_seed + a.seeds))
    try:
        holdout.refuse("watch", seeds, a.holdout)
    except holdout.HoldoutSeedError as e:
        print(e, file=sys.stderr)
        sys.exit(2)
    total = {t: [0, 0] for t in informant.WATCH_TAGS}
    keys = ("watch_accepted", "watch_reported_lead", "watch_reported_asked", "watch_forgot_told", "watch_betray")
    count = {k: 0 for k in keys}
    told = {"真": 0, "記岔或說謊": 0}
    paid = delivered = betray = 0
    shown, reports = [], []
    for seed in seeds:
        w = new_world(seed, a.bg)
        start, state, steps, met = w.day, {}, 0, set()
        while w.day - start < a.days and steps < a.days * 200:
            steps += 1
            p = w.player
            loc = p["location"]
            here = [i for i in w.present_npcs(loc) if not P.asleep(w, i)] if loc else []
            if not w.pending and not p.get("talking_to") and here and (w.day, loc) not in met:
                met.add((w.day, loc))
                nid = next((i for i in here if i in (p.get("entrusted") or {})), here[0])
                if f"talk:{nid}" not in [x["id"] for x in P.available_actions(w)]:
                    continue
                said = []

                def run(aid):
                    P.perform(w, aid)
                    said.extend(x["text"] for x in w.feed if x.get("text"))
                run(f"talk:{nid}")
                asked_one = False
                for _ in range(8):
                    if not p.get("talking_to") or w.pending:
                        break
                    opts = [x["id"] for x in P.available_actions(w)]
                    pick = next((o for o in opts if o.startswith("entrust_news:")), None) or \
                        next((o for o in opts if o.startswith("seen_paid:")), None) or \
                        next((o for o in opts if o.startswith("entrust:")), None) or \
                        next((o for o in opts if o.startswith("seen:")), None) or \
                        (None if asked_one else next((o for o in opts if o.startswith("ask_about:")), None))
                    if not pick:
                        break
                    asked_one = asked_one or pick.startswith("ask_about:")
                    run(pick)
                if p.get("talking_to") and "end_talk" in [x["id"] for x in P.available_actions(w)]:
                    run("end_talk")
                if len(shown) < a.show and any("留意" in t for t in said):
                    shown.append(f"[種子{seed} 第{w.display_day(w.day)}日] " + " ／ ".join(said))
                continue
            try:
                P.perform(w, econ.choose(w, a.policy, state))
            except P.ActionError:
                P.perform(w, "wait")
            for b in w.feed:                 # 每做一個動作，feed 只留這一步的片段
                if "你託我留意" in (b.get("text") or "") and len(reports) < a.show:
                    reports.append(f"[種子{seed} 第{w.display_day(w.day)}日，正在做別的事] {b['text']}")
        for t, (n, h) in informant.roll_stats(w.flags.get("_roll_log", []), informant.WATCH_TAGS).items():
            total[t][0] += n
            total[t][1] += h
        for k in keys:
            count[k] += w.stats.get(k, 0)
        for f in w.facts.values():
            if f["type"] == "sighting" and f["data"].get("via") == "watch":
                told["真" if f["truth"] else "記岔或說謊"] += 1
            if f["type"] == "help_money" and f["data"].get("for") == "watch":
                paid += f["data"].get("amount", 0)
            if f["type"] == "prying" and f["data"].get("via"):
                betray += 1
                if f["id"] in w.npcs[f["roles"]["about"]]["knows"]:
                    delivered += 1
    names = {"watch_accept": "肯答應幫忙留意", "watch_forget": "那天把託付忘了（每天一擲）", "watch_report": "碰上你時開口說",
             "watch_recall": "回報時記得準", "watch_lie": "回報時說謊", "watch_betray": "轉頭告訴被留意的人（記下要說）"}
    print(f"託人留意：{len(seeds)} 局 × {a.days} 天（出身 {a.bg}、平常照 econ {a.policy}）")
    for t, (n, h) in total.items():
        print(f"  {names[t]}：擲 {n} 次，中 {h} 次（{h / n:.0%}）" if n else f"  {names[t]}：沒擲過")
    print(f"  答應了 {count['watch_accepted']} 次；回報 {count['watch_reported_lead'] + count['watch_reported_asked']} 次"
          f"（碰上時自己開口 {count['watch_reported_lead']}、被問才說 {count['watch_reported_asked']}）；"
          f"被問時才說忘了 {count['watch_forgot_told']} 次")
    print(f"  回報的下落：真的 {told['真']} 條、記岔或說謊 {told['記岔或說謊']} 條")
    print(f"  託人留意塞出去的錢：共 {paid} 文（都到了對方手上）")
    print(f"  出賣（打聽與託付合計）：{betray} 次記下要說，其中 {delivered} 次已經碰上被問的人、說給他聽了")
    for title, rows in (("幾段對話", shown), ("自己找上門的回報", reports)):
        if rows:
            print()
            print(title + "：")
            for s_ in rows:
                print("  " + s_)


def cmd_mapgen(a):
    import json
    import time

    from . import holdout, mapgen, mapsvg
    from .content.locations import LOCATIONS
    from .content.townplan import TOWN

    seeds = range(a.first_seed, a.first_seed + a.check) if a.check else [a.seed]
    try:
        holdout.refuse("mapgen", seeds, a.holdout)
    except holdout.HoldoutSeedError as e:
        print(e, file=sys.stderr)
        sys.exit(2)
    if a.check:
        bad, tries, slow, reasons = [], {}, [], {}
        t0 = time.perf_counter()
        for s in seeds:
            log = mapgen.Log()
            t = time.perf_counter()
            try:
                m = mapgen.generate(s, TOWN, log=log)
            except mapgen.MapGenError as e:
                bad.append((s, str(e)))
                continue
            dt = time.perf_counter() - t
            slow.append((dt, s))
            tries[m["attempt"]] = tries.get(m["attempt"], 0) + 1
            for line in log.lines:
                if "重抽：" in line:
                    why = "".join("N" if ch.isdigit() else ch for ch in line.split("重抽：")[1].split("，換")[0])
                    reasons[why] = reasons.get(why, 0) + 1
            problems = mapgen.check(m, TOWN)
            if problems:
                bad.append((s, "；".join(problems)))
        total = time.perf_counter() - t0
        slow.sort(reverse=True)
        print(f"種子 {seeds[0]}..{seeds[-1]}：{len(seeds)} 張，不合格 {len(bad)}，總共 {total:.1f} 秒，"
              f"平均 {total / len(seeds):.3f} 秒，最慢 {slow[0][0]:.3f} 秒（種子 {slow[0][1]}）")
        print("重抽次數：" + "、".join(f"{k} 次 {v} 張" for k, v in sorted(tries.items())))
        for why, c in sorted(reasons.items(), key=lambda kv: -kv[1]):
            print(f"  重抽原因：{why} × {c}")
        for s, why in bad[:20]:
            print(f"  不合格：種子 {s}：{why}")
        if bad:
            sys.exit(1)
        return
    log = mapgen.Log()
    m = mapgen.generate(a.seed, TOWN, log=log)
    names = {k: v["name"] for k, v in LOCATIONS.items()}
    print(f"種子 {a.seed}：重抽 {m['attempt']} 次，雜湊 {mapgen.map_hash(m)}")
    print(f"坊 {sum(b['kind'] == 'ward' for b in m['blocks'])}、市 {len(m['market'])} 格、橋 {len(m['bridges'])} 座、"
          f"城門 {sum(1 for g in m['gates'] if g['node'])} 個、街道圖 {len(m['graph']['nodes'])} 個節點 {len(m['graph']['edges'])} 條邊")
    if a.log:
        print("\n".join(log.lines))
    if a.svg:
        with open(a.svg, "w", encoding="utf-8") as f:
            f.write(mapsvg.render(m, names, "青石鎮"))
        print(f"寫好 {a.svg}")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(m, f, ensure_ascii=False, sort_keys=True)
        print(f"寫好 {a.json}")


def cmd_tide(a):
    import json as _json

    from . import tidestats

    if a.deaths:
        lines = tidestats.deaths_report(range(a.first_seed, a.first_seed + a.seeds), a.days, a.jobs, out=sys.stdout)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        return
    if a.imitate:
        tidestats.imitate_report(range(a.first_seed, a.first_seed + a.seeds), a.days, a.jobs, a.steps, out=sys.stdout,
                                 state_path=a.state or None, starts=a.starts)
        return
    if a.train or a.pick or a.final:
        st_path = a.state or "tide_train.json"
        if a.train:
            tidestats.train_nets(a.gens, a.lam, a.init, range(a.first_seed, a.first_seed + a.seeds), a.days, a.jobs,
                                 out=sys.stdout, state_path=st_path, resume=a.resume, exact=a.exact,
                                 fit=tidestats._fit2 if a.exact else None)
        if a.pick or a.final:
            chosen = tidestats.pick_report(st_path, range(a.pick_first, a.pick_first + a.pick_seeds), a.days, a.jobs,
                                           out=sys.stdout, weights_path=a.weights or None)
            with open(st_path + ".chosen.json", "w", encoding="utf-8") as f:
                _json.dump(chosen, f, ensure_ascii=False)
        if a.final:
            lines = tidestats.final_report(chosen, range(a.pick_first, a.pick_first + a.pick_seeds),
                                           range(a.check_first, a.check_first + a.check_seeds), a.days, a.jobs, out=sys.stdout)
            if a.out:
                with open(a.out, "w", encoding="utf-8") as f:
                    f.write("\n".join(lines) + "\n")
        return
    if a.tune:
        lines = tidestats.tune_report(range(a.first_seed, a.first_seed + a.seeds), range(a.check_first, a.check_first + a.check_seeds),
                                      a.days, a.jobs, out=sys.stdout)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        return
    if a.econ_chosen:
        chosen = {k: tuple(v) for k, v in _json.loads(a.econ_chosen).items()}
        lines = tidestats.econ_tune_report(chosen, a.seeds, a.days, a.jobs, out=sys.stdout)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        return
    if a.econ:
        lines = tidestats.econ_lever_report(seeds=a.seeds, days=a.days, jobs=a.jobs, out=sys.stdout)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        return
    if a.paths:
        lines = tidestats.paths_report(a.seeds, a.days, a.jobs, a.first_seed)
    elif a.levers:
        lv = None if a.levers == "all" else a.levers.split(",")
        dl = [int(x) for x in a.day_list.split(",")] if a.day_list else [a.days]
        sl = [int(x) for x in a.seed_list.split(",")] if a.seed_list else a.seeds
        lines = tidestats.lever_report(lv, dl, sl, a.first_seed, a.jobs, out=sys.stdout)
        if a.out:
            with open(a.out, "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        return
    elif a.grid:
        lines = tidestats.grid_report(a.seeds, a.first_seed, a.days, a.jobs)
    else:
        lines = tidestats.day_report(a.seed, a.days, a.schedule or None, _json.loads(a.params) if a.params else None)
    print("\n".join(lines))
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")


def main(argv=None):
    from .config import load_dotenv

    utf8_stdout()
    load_dotenv()
    a = build_parser().parse_args(argv)
    {"sim": cmd_sim, "play": cmd_play, "econ": cmd_econ, "playcheck": cmd_playcheck, "scenes": cmd_scenes,
     "flows": cmd_flows, "herbs": cmd_herbs, "mapgen": cmd_mapgen, "footfall": cmd_footfall, "festival": cmd_festival, "sightings": cmd_sightings, "inform": cmd_inform,
     "watch": cmd_watch, "tide": cmd_tide}[a.cmd](a)


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="python -m rpg.cli")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("sim")
    s.add_argument("--seed", type=int, default=1)
    s.add_argument("--days", type=int, default=60)
    s.add_argument("--chains", action="store_true")
    s.add_argument("--all", action="store_true")
    p = sub.add_parser("play")
    p.add_argument("--seed", type=int, default=None)
    p.add_argument("--save-dir", default=None)
    e = sub.add_parser("econ")
    e.add_argument("--seeds", type=int, default=40)
    e.add_argument("--first-seed", type=int, default=1)
    e.add_argument("--days", type=int, default=60)
    e.add_argument("--policy", choices=["work", "frugal", "idle"], default="work")
    e.add_argument("--bg", default="", help="只跑這些出身（逗號分隔，例如 scholar,herbalist）")
    e.add_argument("--skills", default="", help="每一局都帶這些技能（逗號分隔，例如 herbal）")
    e.add_argument("--holdout", action="store_true", help="允許用保留給人工試玩的種子（≥ 900000）；只給人工試玩那一方用，修 bug 時不要加")
    sc = sub.add_parser("scenes")
    sc.add_argument("--seeds", type=int, default=40)
    sc.add_argument("--first-seed", type=int, default=1)
    sc.add_argument("--days", type=int, default=60)
    sc.add_argument("--policy", choices=["work", "wander", "haunt"], default="work")
    sc.add_argument("--bg", default="drifter")
    sc.add_argument("--holdout", action="store_true", help="允許用保留給人工試玩的種子（≥ 900000）；只給人工試玩那一方用，修 bug 時不要加")
    hb = sub.add_parser("herbs")
    hb.add_argument("--seeds", type=int, default=100)
    hb.add_argument("--first-seed", type=int, default=1)
    hb.add_argument("--days", type=int, default=60)
    hb.add_argument("--bg", default="", help="只跑這些出身（逗號分隔）")
    hb.add_argument("--no-chen", action="store_true", help="對照：雜貨攤攤主一開始就不在")
    c = sub.add_parser("playcheck")
    c.add_argument("--seeds", type=int, default=10)
    c.add_argument("--first-seed", type=int, default=1)
    c.add_argument("--days", type=int, default=30)
    c.add_argument("--policy", default="random,honest", help="random、honest，逗號分隔")
    c.add_argument("--bg", default="", help="只跑這些出身（逗號分隔）")
    c.add_argument("--json", default="", help="另外把完整結果（含樣本）寫成 JSON")
    c.add_argument("--strict", action="store_true", help="有任何一項沒通過就以結束碼 1 離開")
    c.add_argument("-v", "--verbose", action="store_true", help="每跑完一局印一行")
    c.add_argument("--holdout", action="store_true", help="允許用保留給人工試玩的種子（≥ 900000）；只給人工試玩那一方用，修 bug 時不要加")
    f = sub.add_parser("flows")
    f.add_argument("--seeds", type=int, default=120)
    f.add_argument("--first-seed", type=int, default=1)
    f.add_argument("--days", type=int, default=60)
    f.add_argument("--policy", choices=["work", "frugal", "idle"], default="work")
    f.add_argument("--out", default="", help="另外把報告寫成 Markdown 檔")
    f.add_argument("-v", "--verbose", action="store_true", help="每跑完一局印一行")
    f.add_argument("--holdout", action="store_true", help="允許用保留給人工試玩的種子（≥ 900000）；只給人工試玩那一方用，修 bug 時不要加")
    ff = sub.add_parser("footfall")
    ff.add_argument("--seed", type=int, default=42)
    ff.add_argument("--days", type=int, default=10, help="玩家抵達後跑幾天")
    ff.add_argument("--day", type=int, default=0, help="印哪一天（玩家看到的第幾日；抵達前是 0 或負的）；預設最後一個跑完的整天")
    ff.add_argument("--bg", default="peddler", help="玩家出身")
    ff.add_argument("--policy", choices=["work", "frugal", "idle"], default="work")
    ff.add_argument("--holdout", action="store_true", help="允許用保留給人工試玩的種子（≥ 900000）；只給人工試玩那一方用，修 bug 時不要加")
    fe = sub.add_parser("festival")
    fe.add_argument("--seeds", type=int, default=40)
    fe.add_argument("--first-seed", type=int, default=1)
    fe.add_argument("--bg", default="peddler", help="玩家出身")
    fe.add_argument("--policy", choices=["work", "frugal", "idle"], default="work")
    fe.add_argument("--out", default="", help="另外把報告寫成檔")
    fe.add_argument("-v", "--verbose", action="store_true", help="每跑完一局印一行")
    fe.add_argument("--holdout", action="store_true", help="允許用保留給人工試玩的種子（≥ 900000）；只給人工試玩那一方用，修 bug 時不要加")
    sg = sub.add_parser("sightings")
    sg.add_argument("--seed", type=int, default=42)
    sg.add_argument("--days", type=int, default=10, help="玩家抵達後跑幾天")
    sg.add_argument("--who", default="", help="印這個人的目擊簿（NPC 代號或 player）")
    sg.add_argument("--bg", default="peddler", help="玩家出身")
    sg.add_argument("--policy", choices=["work", "frugal", "idle"], default="work")
    sg.add_argument("--holdout", action="store_true", help="允許用保留給人工試玩的種子（≥ 900000）；只給人工試玩那一方用，修 bug 時不要加")
    inf = sub.add_parser("inform")
    inf.add_argument("--seeds", type=int, default=20)
    inf.add_argument("--first-seed", type=int, default=1)
    inf.add_argument("--days", type=int, default=20)
    inf.add_argument("--show", type=int, default=12, help="印幾段對話")
    inf.add_argument("--bg", default="peddler", help="玩家出身")
    inf.add_argument("--policy", choices=["work", "frugal", "idle"], default="work")
    inf.add_argument("--holdout", action="store_true", help="允許用保留給人工試玩的種子（≥ 900000）；只給人工試玩那一方用，修 bug 時不要加")
    wt = sub.add_parser("watch")
    wt.add_argument("--seeds", type=int, default=20)
    wt.add_argument("--first-seed", type=int, default=1)
    wt.add_argument("--days", type=int, default=20)
    wt.add_argument("--show", type=int, default=8, help="印幾段對話")
    wt.add_argument("--bg", default="peddler", help="玩家出身")
    wt.add_argument("--policy", choices=["work", "frugal", "idle"], default="work")
    wt.add_argument("--holdout", action="store_true", help="允許用保留給人工試玩的種子（≥ 900000）；只給人工試玩那一方用，修 bug 時不要加")
    td = sub.add_parser("tide", help="潮汐（調事件節奏的管理者）的日誌與量測；遊戲裡關著，只有這裡掛得上手寫排程")
    td.add_argument("--seed", type=int, default=42)
    td.add_argument("--days", type=int, default=30, help="玩家抵達後跑幾天")
    td.add_argument("--schedule", default="", help="掛上的手寫排程（fixed、wave、build、space、cluster、switch）；不給就是關著")
    td.add_argument("--params", default="", help='排程參數，JSON，例如 \'{"k": 12}\'')
    td.add_argument("--grid", action="store_true", help="改成跑每種口味的候選排程、對目標、做單局盲分類")
    td.add_argument("--paths", action="store_true", help="改成列出現有「事引出事」的路各自多強（沒有潮汐）")
    td.add_argument("--levers", default="", help="第二支：量改法 D、A、B 與組合（逗號分隔，或 all），例如 D,A,B,D+A,D+A+B")
    td.add_argument("--day-list", default="", help="配 --levers：一次量幾種天數，例如 30,60,120")
    td.add_argument("--seed-list", default="", help="配 --day-list：每個天數各用幾個種子，例如 100,100,50")
    td.add_argument("--train", action="store_true", help="第 2 支：演化訓練三份網路（--seeds/--first-seed 是訓練批）")
    td.add_argument("--pick", action="store_true", help="挑選批：網路與手寫各挑一組（--pick-*）")
    td.add_argument("--final", action="store_true", help="挑選後在最後驗證批（--check-*）只測一次，網路與手寫並排")
    td.add_argument("--state", default="", help="訓練狀態 JSON 的路徑")
    td.add_argument("--weights", default="", help="把挑出的網路權重寫成這個 .py（例如 rpg/tide_weights.py）")
    td.add_argument("--deaths", action="store_true", help="查平靜死人變多的原因（只查不改）")
    td.add_argument("--imitate", action="store_true", help="重練第一步：網路模仿手寫推法（tidestats.TEACHER），寫進 --state")
    td.add_argument("--steps", type=int, default=6000)
    td.add_argument("--starts", type=int, default=4, help="模仿時每種口味試幾個起點")
    td.add_argument("--exact", action="store_true", help="重練：突變先在記下的鎮況上重算，改不到倍率的不跑；分數多看分離")
    td.add_argument("--resume", action="store_true", help="接著 --state 裡上一段訓練往下")
    td.add_argument("--gens", type=int, default=8)
    td.add_argument("--lam", type=int, default=6)
    td.add_argument("--init", type=int, default=10)
    td.add_argument("--pick-first", type=int, default=501)
    td.add_argument("--pick-seeds", type=int, default=40)
    td.add_argument("--tune", action="store_true", help="第三輪：推衝突、意外、出門頻率、鎮外衝擊，調手寫推法（--seeds/--first-seed 調參批，--check-* 驗證批）")
    td.add_argument("--check-first", type=int, default=3001)
    td.add_argument("--check-seeds", type=int, default=100)
    td.add_argument("--econ-chosen", default="", help='選定推法的經濟影響，JSON：{"calm": ["space", {...}], ...}')
    td.add_argument("--econ", action="store_true", help="改成量 A、B 對各出身經濟的影響（推力兩端）")
    td.add_argument("--seeds", type=int, default=100)
    td.add_argument("--first-seed", type=int, default=1)
    td.add_argument("--jobs", type=int, default=1, help="同時跑幾局（多核）")
    td.add_argument("--out", default="", help="另外把報告寫成檔")
    mg = sub.add_parser("mapgen")
    mg.add_argument("--seed", type=int, default=1)
    mg.add_argument("--svg", default="", help="畫成 SVG（上帝視角的除錯圖，會看到所有地點）")
    mg.add_argument("--json", default="", help="另外把地圖存成 JSON")
    mg.add_argument("--log", action="store_true", help="印出每一步的日誌（重抽了幾次、為什麼）")
    mg.add_argument("--check", type=int, default=0, help="改成跑這麼多個種子，統計硬條件、重抽次數與生成時間")
    mg.add_argument("--first-seed", type=int, default=1)
    mg.add_argument("--holdout", action="store_true", help="允許用保留給人工試玩的種子（≥ 900000）；只給人工試玩那一方用，修 bug 時不要加")
    return ap


if __name__ == "__main__":
    main()
