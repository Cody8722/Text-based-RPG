"""腳本化試玩檢查（開發工具）：照動作清單玩很多局，機器檢查可玩標準的擋版項目。

  python -m rpg.cli playcheck                       # 6 出身 × 10 種子 × 30 天 × 兩種玩法
  python -m rpg.cli playcheck --seeds 3 --days 10 --bg scholar,drifter --policy random
  python -m rpg.cli playcheck --json out.json       # 另外輸出完整結果（每條違規附樣本）

腳本玩家跟真玩家走同一條路：`Game.act`（伺服器 /api/act 用的同一個入口），只能送畫面上動作清單裡的 id
（自由行動 `do`／`say` 例外，跟網頁的輸入框一樣）。說書人關閉（等同 RPG_LLM=off）、不寫存檔。

兩種玩法：
- random：每一步從清單裡隨便按一個；偶爾用一句話自由行動、在交談中隨口說一句。抓崩潰、卡死、過期選項。
- honest：老實過日子（`econ.choose` 的做活腳本），另外每天找人聊兩句。看核心循環與進帳。

句子的結構從標籤讀（rpg/tags.py、sim.TAG_KEYS）：產生句子零件的地方（叫人名的函式、說話層挑時間詞與口氣、
場面開場與旁人反應、照條件挑的描寫、自由行動的結果）在產生那一截文字時自己記下「這是誰、講哪件事、是什麼」，
檢查讀這些標籤，不從句子裡猜。刻意比對文字的只剩讀起來的樣子本身：「的的」「。。」、引號、疊字、數字寫法、
「對你自己」、重複句，以及要獨立於被檢查的程式去判斷的幾項（A9 敘事有沒有交代後果、R3 自己的事當閒話講）。

檢查項目（編號對照 docs/playable-standard.md 第三節）：
- A1 不崩不卡：例外、清單上的動作被拒、清單空了、清單裡沒有能讓時間往前走的動作、時間很久沒動。
- A2 只收當下有效的動作：每一步把上一步清單裡、這一步已經不在的 id 送一次，必須被拒；
  另外檢查清單裡的選項本身有沒有過期（交談對象不在場、自由行動的「你想做的是哪一個？」換了地點或過了一個時辰還在）。
- A3 時間依動作類型：一般動作 ≤ 2 個時辰且跟按鈕標示一致；睡覺只在入夜、睡到隔天清晨（睡到一半在原地出了事、被吵醒的，只列「注意」）；
  一整天類（拘押）不超過一天且按鈕有標時長；不花時間的就是 0。動作沒有歸類（`player.action_ticks` 回 None）也列出來。
- A4 資訊不越權：這一步的敘事（引號外）、選項、在場清單裡，出現玩家還不認得的人名
  （沒見過、沒在別人的話裡聽過、見聞錄裡也沒有）；以及畫面資料裡出現內部欄位。
- A5 核心循環（只看 honest）：每局都要吃過飯、睡過覺、做活賺到錢、跟人交談、聽到別人說的事。
- A6 進帳來源：每一筆進帳記下來源（做活／有記錄的擲骰／其他）；不是做活也沒擲骰的來源一天超過做活上限就報錯；
  終局超過 700 文的局列出進帳來源；honest 每個出身用平均＋4σ（且多 100 文以上）抓異常局。
- R2 自稱與身分對得上（試玩抓到、寫得成規則的「讀起來怪」）：NPC 台詞裡用第三人稱叫自己的名字；
  人物的年紀、身體狀況跟他做的事對不上（孩子請人吃飯、討債、沒擲骰就打傷大人或借錢給人；臥床的人請人到家吃飯、讓人賒帳、
  說出「先欠著」「來家裡吃飯」這類做不到的話）。身分表見 `limits.py`。
- L1 借還與足跡記得對（試玩抓到、寫得成規則的）：足跡（view.deeds）同一天出現兩條一模一樣的紀錄；
  同一段對話裡借錢給某人、下一步就把錢討回來，跟這個人的交情層次或感覺到的態度反而比借之前好。
- I1 動手、拿走、給東西只在說明白時發生：每三天在世界的複本上用自由行動說幾句組出來的日常說法
  （帶著打、殺、砍、拿、給、搶、偷、送……的講價、殺時間、拿主意、說給人聽、給人打招呼、轉述別人做的事、叫自己別動手），
  結果不能變成打人、偷東西、給東西，也不能跳出「動手打／拿走／給對方東西」的選項。說明白的動手做不到只列「注意」。
- I2 追問選項只列做得到、說到了的動作：I1 同一批複本上，再說幾句「跟／陪／請／幫＋眼前的人＋選單上沒有的事」、
  沒有對象的半句話；跳出來的「你想做的是哪一個？」只能列玩家做得到的動作（醫治要懂醫藥或帶著藥、說話只對人、
  給東西要身上有東西），而且句子本身要提到那個動作（沒說醫治就不能問要不要醫治）；動手、拿走、給東西一律不能出現在追問裡。
- A9 後果看得見：這一步錢變了，敘事裡要有提到錢；健康掉了 5 以上，敘事裡要有身體的字眼。
- R1 閒話與轉告讀得通（試玩抓到的「讀起來怪」寫成規則，修好的不再跑回來）：
  把對方自己經歷的事列成「告訴他」的選項；有人把玩家自己做的平常事（察看、被請吃飯）當成要小心的消息講給玩家聽；
  同一個人在同一段對話裡把同一筆失竊說成兩個犯人；引號沒配對、兩段引號黏在一起、說話沒有引號、
  同一段字連著重複、「……起就躺在床上」少了起點；引號一開口就是標點或引號裡是空的（該說的事說不出來）；見聞錄寫「某人」，但這件事裡的人玩家其實都認得；
  「告訴」的對象是這件事的任何當事人（失主、抓賊的、被抓的、賊本人、債主；合併起來的故事也算）；
  「告訴」的句子出現「把……的事告訴了」裡又有「把」、「把自己把」、外層套著「你丟的錢」「欠你」；
  稱呼填進句子的接縫讀不通：「的的」（身分本身以「的」結尾又接「的」），「巡夜的一個某某」（修飾語後面只接身分），同一句旁白裡同一種不認識的人
  第二次提到還叫「一個某某」（應該是「那個某某」；兩個不同的人應該是「另一個某某」）。
  （第六輪 8）句尾標點連著兩個（「。。」，敘事、選項、見聞錄都看）。
  稱呼填進句子的接縫讀不通：「的的」（身分本身以「的」結尾又接「的」），同一句旁白裡同一種不認識的人
  第二次提到還叫「一個某某」（應該是「那個某某」；兩個不同的人應該是「另一個某某」）；
  叫不出名字的人，身分在同一句裡又光禿禿說一遍（「一個木匠……看樣子是木匠」，第六輪試玩）。
- R5 閒話的時間詞對得上（第三、四輪試玩）：這一步有人跟玩家講了事，話裡的「今天／昨天／前天／前幾天／前陣子」
  要是那些事實際發生的日子（走樣的傳聞照原本那件事算，不照傳開的那天）和說話這天算得出來的；
  同一個人同一天才講過這件事，就不能開頭說「上回跟你提的」「還記得我跟你說過」；
  說出口的話（引號裡）和「告訴」的選項不報「第幾日」。
- R6 告訴選單只列消息（第三、四輪試玩）：「告訴」的選項不能是對方講給你聽的事（你知道的每一段都是從他那裡聽來的）；
  也不能是玩家自己的事（每一段玩家都是動手、欠錢、借出、答應、受醫治的那一方；被偷、被打、被救的苦主不算）；
  對方是這件事的當事人（失主、被指認的人；玩家說得出他不知道的事才會列）時，選項和說出口的句子講到他要叫「你」。
- R3 閒話的口氣對得上（第二輪試玩；第三、四輪加：自己進鎮當新聞講、重講玩家早就知道的自己的事、
  討債的一方用欠債人的口氣講）：說話的人自己就是消息的主角，卻用閒話的口氣講（「你聽說了沒？我……」、
  壓低聲音講自己生病、「行商我進鎮了」）；對白裡漏出全形括號標記（「（報仇）」）；說「我親眼看見」卻用問句結尾；
  被害人說自己的遭遇是從街上聽來的（「滿街都在說……是你揍了我？」）。結尾語搭不搭只能靠試玩。

- R4 人走了就不再出場（第五輪試玩）：同一刻裡，一個人已經被抓走、死了、逃了，或在你面前走開、歇下了，
  後面的片段就不能再有他開口、他出手（收帳、動手、偷、請客）、他的臉色變化或旁白裡他在做事。
  只看「同一刻」：一個動作跨了幾個時辰，人回來了照常可以出現；別人嘴裡提到他（引號裡）、回想與聽來的消息不算。不比對句子。
- S1 當街的場面接得順（第五輪試玩）：玩家對眼前的場面（打人、逼債、吵架、扒手、有人倒下）做了決定之後，
  敘事又用開場那種寫法把事情講一遍（開場句型、親眼所見句型寫出來時自己記下 opening 標籤）；
  或是選完之後完全沒交代當事人後來怎麼了（片段標籤裡點到的人有沒有當事人）；開場寫的旁人反應不是這種場面會有的
  （勸架的話拿去對倒在地上的人說；旁人反應寫出來時記下是哪一種場面的反應表）。

- N1 夜裡坊門與巡夜對得上（第六輪試玩）：坊門前說情、翻牆、撞上巡夜、被罰，只能在坊門關著、夜禁中的那一刻擲骰
  （看隱藏的擲骰紀錄記下的時辰，不比對句子）；同一步裡天亮的那句之後，旁白不能再出現巡夜、夜禁的事；
  自動走路走到關著的坊門前停下來，那句要說出這趟真正要去的地方（不是路上的下一站）。
- W1 認得的地方走得到（第六輪試玩）：角色認得的每個地方（人人都知道的鎮口、長街、市集，出身熟的，去過的），
  只要這時候能自動走路，就都要列在「走去哪裡」的目的地裡（只經過認得的地方也走得到）。
  開局就檢查一次，之後每換一個地方、多認得一個地方再查。看的是路線圖本身，不比對句子。
- T1 追查報的是下一站（第六輪試玩）：玩家在一個地方打聽「某某剛才是不是打這兒經過」，問到了說他往哪裡去，
  那要是他離開這裡以後第一個到的地方。檢查自己在世界定下「這一刻大家在哪」的時間點（時辰開頭、時辰過完、
  玩家每個動作之後）記下每個人待過的地方（照順序），回報的地方前面還夾著別的地方（照著追會跳過中間那站），
  就算未通過。只看回報的地點，不比對句子。鎮口、長街、市裡連著好幾條路的店門口這種人會從門前走過（不停下）的地方不評。
- P1 地圖圖釘只釘新鮮事（第六輪試玩）：每換一天看一次玩家的地圖。同一件事（聽起來是同一件事的幾種說法、
  隔幾天又傳回來的）插了兩根以上；釘的是玩家自己是當事人的事（連同別人傳走了樣、換了下手的人的版本）；
  釘的事份量輕或只是兩三個人之間的私事（行商照常進鎮、某人自己賭輸、被請吃飯、借錢）。玩家自己在見聞錄釘選的不算。
  「同一件事」用的是見聞錄的特徵（view.event_signature，只看玩家聽得到的），不讀傳聞指回哪一條。
- S2 場面描寫跟眼前對得上（第六輪試玩）：描寫說人很多（來來往往、人擠人、最熱鬧……），片段發生當下眼前卻沒有人；
  市還沒開或已經收了，卻寫叫賣、討價還價；不是白天的街市卻寫「人擠人」；同一段描寫換個人名把同一句話再說一遍。
  比對的是字眼與片段當下在場的人，不是程式裡的句子表。
- R7 次數與天數寫法一致（第六輪試玩）：畫面上的次數、天數、人數、時辰數用中文（來過兩次、拖了十二天），
  不跟阿拉伯數字混著寫。日期（第8日）與錢數（12文）不算。

提醒（只列在「注意」，不算未通過）：同一句旁白在一局裡出現超過「天數 × 0.5」次（數字換成 N 再比，
「你來到……」這種必經的句子不算）。天天都會出現的敘事（住店、道別、擺攤、扛貨）應該輪著說。

這是統計式的掃描：人名、錢、身體的字眼都是詞表比對，會有少量誤報。每條違規都附樣本，方便人看。
"""

from __future__ import annotations

import random
import statistics
import tempfile
import traceback
from collections import Counter, defaultdict

from . import econ
from . import player as P
from .content import text as T
from .content.locations import LOCATIONS, NIGHT_PERIODS
from .world import TICKS_PER_DAY, TICKS_PER_PERIOD

POLICIES = ("random", "honest")
CHECKS = ("A1", "A2", "A3", "A4", "A5", "A6", "A9", "R1", "R2", "R3", "R4", "R5", "R6", "L1", "I1", "I2", "S1", "N1", "W1", "T1", "P1", "S2", "R7", "I3", "D1", "C1", "J1", "K1", "K2")
CHECK_TITLES = {"A1": "不崩不卡", "A2": "只收當下有效的動作", "A3": "時間依動作類型", "A4": "資訊不越權", "A5": "核心循環",
                "A6": "進帳來源", "A9": "後果看得見", "R1": "閒話與轉告讀得通", "R2": "自稱與身分對得上",
                "R3": "閒話的口氣對得上", "R4": "人走了就不再出場", "R5": "閒話的時間詞對得上", "R6": "告訴選單只列消息",
                "L1": "借還與足跡記得對", "I1": "動手、拿走、給東西只在說明白時發生", "I2": "追問選項只列做得到、說到了的動作",
                "S1": "當街的場面接得順", "N1": "夜裡坊門與巡夜對得上", "W1": "認得的地方走得到", "T1": "追查報的是下一站", "P1": "地圖圖釘只釘新鮮事", "S2": "場面描寫跟眼前對得上", "R7": "次數與天數寫法一致", "I3": "讀法照句子成分，不照先命中的字", "D1": "暮鼓提醒趕在坊門關前",
                "C1": "傳聞串事分得清誰做了什麼", "J1": "做活的失手句跟這一趟的結果對得上",
                "K1": "打聽到的下落對得上說的人真的看見的",
                "K2": "託人留意：託了以後才看見，碰上你才說"}

NOTE_SHORTER = "實際時間比按鈕標示短"   # 不算擋版（時間沒被吞掉），只列在報告裡
NOTE_WOKEN = "夜裡睡到一半被身邊的事吵醒"   # 不算擋版：沒睡到天亮是因為世界在原地出了事，敘事會交代
NORMAL_MAX = 2 * TICKS_PER_PERIOD      # 一般動作最多兩個時辰
STUCK_STEPS = 60                       # 連續這麼多步時間都沒動＝卡住
FACE_KINDS = {"overheard", "witness"}   # 當場看到、聽到的片段：叫名字要先對上臉
TALK_TOPIC_KINDS = {"chat", "say"}      # 閒聊：旁白轉述對方聊起的人
SAMPLES = 3                            # 每種違規留幾個樣本

# 做活的動作（進帳算「做活」）
WORK_KINDS = {"cure", "stall", "work_dock", "work", "gruel", "convoy", "diagnose"}
ROLLED_KINDS: set = set()          # 結果是擲骰決定、但沒記進 _roll_log 的（報告裡另外標出來；目前沒有）
COLLAPSE_TAG = "collapse"              # player.check_collapse 那一句的標籤：昏倒是世界決定的被迫長時段
LOAN_KINDS = {"borrow", "collect", "ask_loan"}     # 借來的、收回自己借出去的：不是賺的，也不算機運
DAILY_WORK_CAP = 60                    # 不是做活、也沒擲骰的進帳，一天超過這個數就報錯（做活單日最高見報告）
RICH_CAP = 700                         # 老實做活單局上限（可玩標準第四節）
SIGMA_K, SIGMA_MIN_EXCESS = 4, 100

# 跟常用字撞名的稱呼：引號外出現也不算叫出人名（避免把「石頭路」當成人）
AMBIGUOUS_NAMES = {"石頭", "半仙"}
PLACE_NAMES = sorted({loc["name"] for loc in LOCATIONS.values()}, key=len, reverse=True)
MONEY_WORDS = ("文", "錢", "銅", "銀", "帳", "價")
BODY_WORDS = ("飯", "飢", "軟", "傷", "痛", "疼", "餓", "病", "累", "虛", "暈", "血", "打", "拳", "踢", "咳", "燒", "冷", "倒", "身子",
              "力氣", "腰", "骨", "醒", "睡", "熬", "發飄", "頭", "胸", "發黑")
INTERNAL_KEYS = {"traits", "opinions", "knows", "stress", "genes", "truth", "roles", "rumor_of", "causes", "cases",
                 "loans", "blame", "schedule", "rng_state", "mischief_log", "true_culprit", "secrecy", "importance",
                 "need_fact", "income", "wage", "decay", "jail_until"}

# random 玩法偶爾用的自由行動／交談台詞（跟網頁輸入框一樣送 do／say）
FREE_TEXTS = ("偷聽旁邊的人在說什麼", "幫他搬東西", "仔細看看他", "推他一把", "跟他打聽最近的事", "四處翻找", "看看",
              "打他", "打自己", "跟老何打聽河上的事", "去河邊洗把臉", "用內功感應一下", "找點吃的")
# 對象是玩家自己、讀起來不對的說法（試玩抓到的「你徒手，對你自己下手」）
SELF_TARGET_TEXT = ("對你自己", "替你自己", "打你自己", "跟你自己", "給你自己", "你自己痛得", "你自己整個人", "你自己長長")
SAY_TEXTS = ("最近鎮上有什麼新鮮事？", "你認識這裡的人嗎？", "我是外地來的。")
SOCIAL_GROUPS = ("talk", "ask")
# 提醒（不擋版）：同一句敘事在一局裡出現太多次（試玩：客棧床板那句 61 天出現 48 次）。
# 只數旁白（action 片段），數字換成 N 再比；必經的句子（走到哪裡）不算。
REPEAT_PER_DAY = 0.5                   # 一局裡同一句超過「天數 × 這個數」次就提醒（30 天＝15 次、60 天＝30 次）
REPEAT_KINDS = {"action"}
REPEAT_SKIP = ("你來到", "你走到", "你回到")


# ---------------------------------------------------------------- 小工具
def _quoted_split(text: str) -> tuple[str, str]:
    """把一段文字拆成（敘事, 別人說的話）。別人說的話：「」裡（可以巢狀『』），
    以及一行裡全形冒號後面的內容（「街坊們說的都是同一件事：……」這種轉述）。"""
    out, inside = [], []
    for line in text.split("\n"):
        depth, said = 0, False
        for ch in line:
            if ch == "「":
                depth += 1
                continue
            if ch == "」":
                depth = max(0, depth - 1)
                continue
            if ch == "：" and not depth:
                said = True
                continue
            (inside if depth or said else out).append(ch)
        out.append("\n")
    return "".join(out), "".join(inside)


def npc_names(w) -> dict[str, set[str]]:
    """每個 NPC 會被叫出來的名字（稱呼與全名），跳過跟常用字撞名的。"""
    out = {}
    for nid, n in w.npcs.items():
        names = {x for x in (n.get("call"), n.get("name")) if x and len(x) >= 2 and x not in AMBIGUOUS_NAMES}
        if names:
            out[nid] = names
    return out


def names_in(text: str, names: dict[str, set[str]]) -> set[str]:
    for place in PLACE_NAMES:          # 地名裡的人名（老王酒館）不算叫出人名
        text = text.replace(place, "　")
    return {nid for nid, ns in names.items() if any(x in text for x in ns)}


def label_ticks(aid: str, action: dict | None = None, w=None):
    """動作類型：數字＝一般動作的格數；"sleep"／"day"；0＝不花時間；None＝沒歸類。純資訊按鈕算 0。
    給了 w 就照按下去那一刻的世界算（走路照地圖上的路程，跟按鈕上標的一樣）。"""
    t = P.action_ticks(aid, w)
    if t is None and action and action.get("hint") == "info":
        return 0
    return t


def check_time(kind: str, ticks, before: int, after: int) -> str | None:
    """A3：照動作類型檢查實際花的時間。回傳違規種類（沒問題回 None）。"""
    elapsed = after - before
    if ticks is None:
        return None
    if ticks == "sleep":
        bp = (before % TICKS_PER_DAY) // TICKS_PER_PERIOD
        ap = (after % TICKS_PER_DAY) // TICKS_PER_PERIOD
        if bp not in NIGHT_PERIODS and elapsed > NORMAL_MAX:
            return "白天睡覺跳過超過兩個時辰"
        if bp in NIGHT_PERIODS and (ap != 0 or after // TICKS_PER_DAY != before // TICKS_PER_DAY + 1):
            return "入夜睡覺沒有睡到隔天清晨"
        return None
    if ticks == "day":
        return "一整天類的動作超過一天" if elapsed > TICKS_PER_DAY else None
    if ticks == 0:
        return "標示不花時間卻花了時間" if elapsed > 0 else None
    if elapsed > NORMAL_MAX:
        return "一般動作超過兩個時辰"
    if elapsed > ticks:
        return "實際時間比按鈕標示久"
    if elapsed < ticks:
        return NOTE_SHORTER
    return None


def allowance(ticks, before: int) -> int:
    """這個動作本身最多該花幾格（睡覺＝睡到下一個清晨）。"""
    if ticks == "sleep":
        return TICKS_PER_DAY - before % TICKS_PER_DAY
    if ticks == "day":
        return TICKS_PER_DAY
    return ticks if isinstance(ticks, int) else NORMAL_MAX


# ---------------------------------------------------------------- 玩法
def choose_random(w, actions, rng, state):
    p = w.player
    # 剛借錢給人：一半的機會當場就討回來（L1 要看「借了馬上收回」交情會不會反而變好）
    lent = state.get("lent")
    if lent and lent[1] == w.day and p.get("talking_to") == lent[0] and not w.pending and rng.random() < 0.5:
        back = [a["id"] for a in actions if a["id"].startswith("collect:")]
        if back:
            return back[0], None
    if not w.pending and rng.random() < 0.03:
        return "do", rng.choice(FREE_TEXTS)
    if p.get("talking_to") and not w.pending and rng.random() < 0.05:
        return "say", rng.choice(SAY_TEXTS)
    return rng.choice(actions)["id"], None


def choose_honest(w, actions, rng, state):
    from . import vocation

    p = w.player
    ids = [a["id"] for a in actions]
    if not w.pending and not P.jailed(w):
        day_social = state.setdefault("social", {})
        # 白天、不餓的時候，每天找人聊兩句（econ 的做活腳本只會問有沒有活）
        if p.get("talking_to"):
            n = day_social.get(w.day, 0)
            social = [a["id"] for a in actions if a["group"] in SOCIAL_GROUPS and a["id"] != "end_talk"]
            if n < 3 and social and not ("work" in ids and vocation.can_work(w)):
                day_social[w.day] = n + 1
                return rng.choice(social), None
        elif w.period not in NIGHT_PERIODS and not p.get("hungry_days") and day_social.get(w.day, 0) == 0:
            talks = [i for i in ids if i.startswith("talk:")]
            if talks:
                day_social[w.day] = 1
                return rng.choice(talks), None
    return econ.choose(w, "work", state), None


CHOOSERS = {"random": choose_random, "honest": choose_honest}


# ---------------------------------------------------------------- 一局
class Run:
    def __init__(self, seed: int, bg: str, policy: str, days: int):
        self.seed, self.bg, self.policy, self.days = seed, bg, policy, days
        self.viol: dict[str, Counter] = defaultdict(Counter)    # 檢查 → 違規種類 → 次數
        self.samples: dict[tuple, list] = defaultdict(list)
        self.loop: Counter = Counter()                          # A5
        self.income: Counter = Counter()                        # A6：來源 → 文
        self.daily_odd: dict[int, Counter] = defaultdict(Counter)                     # A6：每天不是做活、沒擲骰的進帳
        self.daily_work: Counter = Counter()
        self.unclassified: Counter = Counter()
        self.lines: Counter = Counter()                         # 提醒：每句旁白出現幾次
        self.steps = 0
        self.crashed = False
        self.money = 0
        self.start_money = 0

    def flag(self, check: str, what: str, **sample):
        self.viol[check][what] += 1
        lst = self.samples[(check, what)]
        if len(lst) < SAMPLES:
            lst.append({"seed": self.seed, "bg": self.bg, "policy": self.policy, **sample})


def play_one(seed: int, bg: str, policy: str = "random", days: int = 30, allow_holdout: bool = False) -> Run:
    """玩一局。T1 要知道每個人實際待過哪些地方：在世界定下「這一刻大家在哪」的幾個時間點
    （時辰開頭走路前、時辰過完、玩家每個動作之後）看一眼各人的位置，記成順序（只讀，不改世界、不碰亂數）。"""
    from . import sim

    seen: dict = {}

    def look(w):
        # 只看這一局的世界：自由行動的檢查（I1～I3）在複本上試做，複本往後推的時間不是這局真的發生的事
        if seen.setdefault("__world__", id(w)) != id(w):
            return
        _track_npcs(w, seen)

    def wrap(mod, name, before=False):
        orig = getattr(mod, name)

        def f(w, *a, **k):
            if before:
                look(w)
            out = orig(w, *a, **k)
            if not before:
                look(w)
            return out
        setattr(mod, name, f)
        return lambda: setattr(mod, name, orig)

    undo = [wrap(sim, "place_npcs", before=True), wrap(sim, "period_tick"), wrap(P, "after_action")]
    try:
        return _play_one(seed, bg, policy, days, allow_holdout, seen)
    finally:
        for u in undo:
            u()


def _play_one(seed: int, bg: str, policy: str, days: int, allow_holdout: bool, seen: dict) -> Run:
    from . import holdout
    from .game import Game
    from .narrator import Narrator

    holdout.refuse("playcheck", [seed], allow_holdout)
    run = Run(seed, bg, policy, days)
    rng = random.Random(f"playcheck:{policy}:{bg}:{seed}")
    state: dict = {"_npc_seen": seen}
    with tempfile.TemporaryDirectory() as tmp:
        game = Game(save_dir=tmp, narrator=Narrator(mode="off"), autosave=False)
        try:
            resp = game.new(bg, seed)
        except Exception as e:  # noqa: BLE001 — 開局就崩也要列出來
            run.crashed = True
            run.flag("A1", "開局出錯", error=f"{type(e).__name__}: {e}")
            return run
        w = game.world
        run.start_money = w.player["money"]
        start_day = w.day
        known = set(w.player["met"])                      # A4：玩家認得的人
        names = npc_names(w)
        _absorb_heard(resp["view"], getattr(game, "last_beats", None) or [], names, known)
        opts_since: tuple | None = None                   # A2：自由行動選項第一次出現時的（地點, 時刻）
        _check_ways(run, w, state)                        # W1：開局就查一次
        fact_mark = 0                                     # R2：上一步看到第幾條事實（開局前的歷史也查一次）
        still = 0
        prev_ids: list[str] = []
        while w.day - start_day < days and run.steps < days * 200:
            run.steps += 1
            actions = P.available_actions(w)
            ids = [a["id"] for a in actions]
            # ---- A1：清單
            if not actions:
                run.flag("A1", "動作清單是空的", day=w.day, period=w.period)
                break
            if not (w.pending or w.player.get("talking_to") or
                    any(label_ticks(a["id"], a, w) not in (0, None) for a in actions)):
                run.flag("A1", "清單裡沒有能讓時間往前走的動作", day=w.day, ids=ids[:12])
            # ---- A2：選項本身過期
            _check_stale_options(run, w, actions, opts_since)
            _check_self_options(run, w, actions)
            if any(i.startswith("do_opt:") for i in ids):
                opts_since = opts_since or (w.player["location"], w.clock)
            else:
                opts_since = None
            # ---- A2：上一步的舊 id 送進來必須被拒
            gone = [i for i in prev_ids if i not in ids]
            if gone:
                stale = rng.choice(gone)
                try:
                    game.act(stale)
                    run.flag("A2", "過期的動作沒有被拒", action=stale, day=w.day)
                except P.ActionError:
                    pass
                except Exception as e:  # noqa: BLE001
                    run.flag("A1", "送過期動作時崩潰", action=stale, error=f"{type(e).__name__}: {e}")
            # ---- 選一個動作
            aid, text = CHOOSERS[policy](w, actions, rng, state)
            act = next((a for a in actions if a["id"] == aid), None)
            kind = aid.split(":")[0]
            ticks = label_ticks(aid, act, w) if act else None
            owed = _owed_to_player(w)
            before = {"clock": w.clock, "money": w.player["money"], "health": w.player["health"], "day": w.day,
                      "loc": w.player["location"], "rolls": len(w.flags.get("_roll_log", [])),
                      "heard": _heard_count(w), "met": set(w.player["met"]), "jailed": P.jailed(w),
                      "knows": set(w.player["knows"]),
                      "scene": _scene_before(w, aid), "pending": w.pending,
                      "roll_last": (w.flags.get("_roll_log") or [None])[-1],
                      "walk_dest": (w.player.get("walk") or {}).get("dest")}
            try:
                resp = game.act(aid, text)
            except P.ActionError as e:
                if act is not None:
                    run.flag("A1", "清單上的動作被拒", action=aid, error=str(e), day=w.day)
                prev_ids = ids
                continue
            except Exception as e:  # noqa: BLE001
                run.crashed = True
                run.flag("A1", "例外", action=aid, error=f"{type(e).__name__}: {e}",
                         where=traceback.format_exc().strip().splitlines()[-3:], day=w.day)
                break
            v = resp["view"]
            beats = v["beats"]
            raw = getattr(game, "last_beats", None) or []     # 同一串片段的原始樣子（帶 tag 標籤，不送前端）
            # ---- T1（先看回報，再記這一步每個人在哪）
            if kind == "trace":
                _check_trace(run, w, aid, raw, before["loc"], state)
            # ---- S1
            _check_scene_follow(run, w, raw, aid, before.get("scene"))
            _check_onlookers(run, w, raw, aid, before.get("pending"))
            _check_scenery(run, w, raw, aid)
            prose = "\n".join(b["text"] for b in beats)
            said = prose + "\n" + (act["label"] if act else "")      # 玩家按的按鈕本身也是交代（「給他10文」）
            # ---- A3
            if act is not None:
                if ticks is None:
                    run.unclassified[kind] += 1
                    run.flag("A3", "動作沒有歸類", action=aid, label=act["label"])
                else:
                    bad = check_time(kind, ticks, before["clock"], w.clock)
                    forced = any(_tag(b, "what") == COLLAPSE_TAG for b in raw) or (P.jailed(w) and not before["jailed"])
                    if bad and forced:
                        # 昏倒、被抓走：世界決定的被迫長時段，事先標不出來；只要求一次不超過一天
                        over = w.clock - before["clock"] - allowance(ticks, before["clock"])
                        bad = ("被迫的長時段（昏倒、被抓）一次超過一天" if over > TICKS_PER_DAY
                               else "被迫的長時段（昏倒、被抓）打斷了動作")
                        if not bad.endswith("一天"):
                            run.flag("note", bad, action=aid, elapsed=w.clock - before["clock"], day=before["day"])
                            bad = None
                    if bad == "入夜睡覺沒有睡到隔天清晨" and w.pending and w.clock % TICKS_PER_DAY:
                        # 天亮前就在睡的地方出了事、把人吵醒：時間沒被吞掉，是世界在原地發生的事；列「注意」
                        run.flag("note", NOTE_WOKEN, action=aid, elapsed=w.clock - before["clock"], day=before["day"])
                        bad = None
                    if bad:
                        run.flag("A3" if bad != NOTE_SHORTER else "note", bad, action=aid, label=act["label"], shown=P.time_label(ticks),
                                 elapsed=w.clock - before["clock"], day=before["day"], text=prose[:200])
            # ---- A1：時間很久沒動
            still = still + 1 if w.clock == before["clock"] else 0
            if still >= STUCK_STEPS:
                run.flag("A1", f"連續 {STUCK_STEPS} 步時間沒有往前", day=w.day, ids=[a["id"] for a in actions][:12])
                break
            # ---- A4
            names = npc_names(w)            # 新面孔會加進來
            _check_names(run, w, v, raw, names, known, aid, before["met"])
            # ---- R2
            _check_persona(run, w, raw, actions, names, fact_mark, aid)
            fact_mark = len(w.facts)
            _check_self_beats(run, w, beats, aid)
            if w.day != before["day"]:
                for path, k in _walk_keys(v):
                    if k in INTERNAL_KEYS:
                        run.flag("A4", "畫面資料裡有內部欄位", key=k, path="/".join(map(str, path)))
            # ---- R1
            _check_wording(run, w, v, raw, aid)
            _check_double_stop(run, w, v, beats, aid)
            # ---- J1
            _check_slip_result(run, w, beats, aid)
            # ---- K1
            _check_sightings_told(run, w, aid, raw)
            _count_lines(run, beats)
            # ---- R3
            _check_gossip_voice(run, w, beats, aid)
            _check_quote_open(run, w, beats, aid)
            _check_tell(run, w, v, beats, aid)
            _check_own_news(run, w, raw, aid, before["knows"])
            # ---- R4
            _check_gone(run, w, aid)
            # ---- R7
            _check_counts(run, w, v, beats, aid, w.day != before["day"])
            # ---- R6
            _check_tell_menu(run, w, v)
            # ---- W1
            _check_ways(run, w, state)
            # ---- P1
            if w.day != before["day"]:
                _check_pins(run, w)
            _check_told_party(run, w, beats, aid)
            # ---- C1
            _check_chains(run, w, raw, aid)
            # ---- R5
            _check_when(run, w, raw, aid, before["knows"], state, v["actions"])
            # ---- L1
            _check_ledger(run, w, v, aid, state)
            # ---- I1
            _check_intent(run, w, state)
            # ---- N1
            _check_night_order(run, w, raw, aid, before["roll_last"], before["walk_dest"])
            # ---- D1
            _check_dusk(run, w, raw, aid)
            # ---- A5
            if kind in ("eat", "eat_credit", "alms_gruel") or (w.day != before["day"] and
                                                                 not w.player.get("hungry_days")):
                run.loop["吃飯"] += 1          # 自己去吃，或清晨付了一天的飯錢
            if kind in ("rest_inn", "sleep_temple", "sleep_rough", "sleep_lodged"):
                run.loop["睡覺"] += 1
            if kind == "talk":
                run.loop["交談"] += 1
            if _heard_count(w) > before["heard"]:
                run.loop["聽到傳聞"] += 1
            # ---- A6 / A9
            delta = w.player["money"] - before["money"]
            # _roll_log 只留最後一段（數量會卡在上限）：從上一步最後那一筆之後算起，不照長度切
            log = w.flags.get("_roll_log", [])
            last = before.get("roll_last")
            start = next((i + 1 for i in range(len(log) - 1, -1, -1) if log[i] is last), 0) if last else 0
            rolled = log[start:]
            back = sum(amt for lid, amt in owed.items() if w.loans[lid]["status"] != "open")
            if back and delta > 0:          # 借出去的錢還回來了（sim.repaid_notice 一定有一句交代）：不是賺的
                run.income["借還款：還回來的"] += min(back, delta)
                delta_rest = delta - min(back, delta)
            else:
                delta_rest = delta
            if delta_rest > 0:
                delta_kept, delta = delta, delta_rest
                if kind in WORK_KINDS:
                    src = "做活"
                    run.daily_work[before["day"]] += delta
                    run.loop["做活賺錢"] += 1
                elif kind in LOAN_KINDS:
                    src = "借還款：" + kind
                elif rolled or kind == "gamble":
                    src = "擲骰：" + (kind if kind == "gamble" else ",".join(sorted({r["tag"] for r in rolled})))
                elif kind in ROLLED_KINDS:
                    src = "擲骰（沒記進日誌）：" + kind
                else:
                    src = "其他：" + kind
                    run.daily_odd[before["day"]][src] += delta
                run.income[src] += delta
                delta = delta_kept
            if delta and not any(x in said for x in MONEY_WORDS):
                run.flag("A9", "錢變了，敘事沒提到錢", action=aid, delta=delta, text=prose[:160], day=before["day"])
            dh = w.player["health"] - before["health"]
            if dh <= -5 and not any(x in said for x in BODY_WORDS):
                run.flag("A9", "健康掉了，敘事沒交代", action=aid, delta=dh, text=prose[:160], day=before["day"])
            prev_ids = ids
        run.money = w.player["money"]
    for day, srcs in sorted(run.daily_odd.items()):
        if sum(srcs.values()) > DAILY_WORK_CAP:
            run.flag("A6", "不是做活也沒擲骰的進帳一天超過上限", day=day, amount=sum(srcs.values()), sources=dict(srcs))
    _check_repeats(run)
    if policy == "honest":
        for need in ("吃飯", "睡覺", "做活賺錢", "交談", "聽到傳聞"):
            if not run.loop[need]:
                run.flag("A5", f"一局下來沒有{need}", money=run.money)
    return run


import re  # noqa: E402

# ---------------------------------------------------------------- 提醒：重複的敘事
SENTENCE = re.compile(r"[^。！？]+[。！？]?")
DIGITS = re.compile(r"\d+")


def _count_lines(run: Run, beats):
    for b in beats:
        if b.get("kind") not in REPEAT_KINDS:
            continue
        for sent in SENTENCE.findall(b.get("text") or ""):
            sent = sent.strip()
            if len(sent) >= 6 and not sent.startswith(REPEAT_SKIP):
                run.lines[DIGITS.sub("N", sent)] += 1


def _check_repeats(run: Run):
    """同一句旁白一局裡出現超過「天數 × REPEAT_PER_DAY」次：只列在「注意」，不算未通過。"""
    limit = max(5, int(run.days * REPEAT_PER_DAY))
    for line, n in run.lines.most_common():
        if n <= limit:
            break
        run.flag("note", "同一句敘事一局裡出現太多次", line=line[:60], count=n, limit=limit)


# ---------------------------------------------------------------- R1：閒話與轉告讀得通
DOUBLED = re.compile(r"((?!一)[\u4e00-\u9fff]{3,})\1")   # 「一小包一小包」這種疊字不算
SPEECH_NO_QUOTE = re.compile(r"^[^「」：]{1,8}：[^「]")
NO_START = re.compile(r"(?:^|[，。；「、])[^，。；「」]{1,4}起就躺在床上")
STARTS = ("天", "日", "子", "幾天", "昨天", "前天")
THEFT = [re.compile(p) for p in (
    r"偷(?P<v>[^，。；「」—]{1,8}?)錢的(?:八成)?(?:就|也)?是(?P<t>[^，。；「」—]{1,5}?)(?:[，。；」]|$)",
    r"(?P<v>[^，。；「」—]{1,16}?)丟的錢(?:八成)?是(?P<t>[^，。；「」—]{1,5}?)拿的",
    r"(?P<v>[^，。；「」—]{1,16}?)(?:那筆錢|丟的錢)跟(?P<t>[^，。；「」—]{1,5}?)脫不了關係",
    r"(?P<t>[^，。；「」—]{1,5}?)(?:今天|昨天|前天|前幾天|前陣子)?在[^，。]{1,6}?順走了(?P<v>[^，。；「」—]{1,8}?)\d+文",
    r"(?P<v>[^，。；「」—]{1,8}?)(?:今天|昨天|前天|前幾天|前陣子)?在[^，。]{1,6}?丟的那\d+文，是(?P<t>[^，。；「」—]{1,5}?)拿的",
)]
WHEN_WORDS = ("今天", "昨天", "前天", "前幾天", "前陣子")


def _call_to_id(w) -> dict:
    out = {"你": "player", "我": None}
    for nid, n in w.npcs.items():
        out[n["call"]] = nid
    return out


def _single_theft_victims(w) -> set:
    """這個世界裡只丟過一回錢的人（同一筆失竊才能拿來比對犯人；丟過好幾回的，說法不同可能是不同的幾回）。"""
    roots = defaultdict(set)
    loose = set()
    for f in w.facts.values():
        if f["type"] == "theft":
            roots[f["roles"].get("victim")].add(w.root_fact(f["id"])["id"])
        elif f["type"] == "accusation" and not f["data"].get("crime"):
            loose.add(f["roles"].get("victim"))
    return {v for v, rs in roots.items() if len(rs) == 1 and v not in loose}


DOUBLE_DE = re.compile(r"的的(?!確)")
SENTENCE_END = re.compile(r"[。！？]")


def _stranger_roles(w) -> list[str]:
    """不認識的人會被叫成「一個某某」的那些身分（長的先比，免得「酒館」吃掉「酒館老闆」）。"""
    return sorted({n["role"] for nid, n in w.npcs.items() if n.get("role")}, key=len, reverse=True)


def _check_calls(run: Run, w, t: str, roles: list[str], aid: str):
    """R1：稱呼填進句子的接縫讀得通。只看引號外的旁白（引號裡是人家嘴裡的話）。"""
    prose = re.sub(r"「[^」]*」", "「」", t)
    if DOUBLE_DE.search(prose):
        run.flag("R1", "稱呼後面多了一個「的」（的的）", text=t[:160], action=aid, day=w.day)
    for sent in SENTENCE_END.split(prose):
        for role in roles:
            if re.search("的一個" + re.escape(role), sent):
                run.flag("R1", "修飾語後面又接「一個某某」（巡夜的一個某某）", role=role, text=t[:160], action=aid, day=w.day)
                return
            if len(re.findall("(?<![另那])一個" + re.escape(role), sent)) >= 2:
                run.flag("R1", "同一句裡同一種不認識的人第二次提到還叫「一個某某」", role=role, text=t[:160],
                         action=aid, day=w.day)
                return
            # 「一個木匠……看樣子是木匠」：叫不出名字的人，身分在同一句裡又光禿禿說一遍
            if re.search("(?<![另那])一個" + re.escape(role), sent) and \
                    len(re.findall("(?<!一個)(?<!那個)(?<!另一個)" + re.escape(role), sent)) >= 1:
                run.flag("R1", "同一句把不認識的人的身分說了兩遍", role=role, text=t[:160], action=aid, day=w.day)
                return


# R7：畫面上的次數、天數、人數、時辰數用中文說（「來過兩次」不跟「來過4次」混著）。
# 日期（第8日）與錢數（12文）是另一種寫法，不在此列。
ARABIC_COUNT = re.compile(r"(?<![第\d])\d+\s*(?:次|回|趟|遍|天|個人|個時辰)")


def _strings(obj):
    if isinstance(obj, str):
        yield obj
    elif isinstance(obj, dict):
        for x in obj.values():
            yield from _strings(x)
    elif isinstance(obj, (list, tuple)):
        for x in obj:
            yield from _strings(x)


def _check_counts(run: Run, w, v, beats, aid: str, new_day: bool):
    from . import pins

    texts = [b["text"] for b in beats] + [a.get("label", "") for a in v.get("actions", [])]
    if new_day:      # 見聞錄、足跡、地圖上的人多人少：一天看一次
        texts += list(_strings({k: x for k, x in v.items() if k not in ("beats", "actions")}))
        texts += [line for lines in pins.crowd(w).values() for line in lines]
    for t in texts:
        m = ARABIC_COUNT.search(t)
        if m:
            run.flag("R7", "次數、天數用了阿拉伯數字", found=m.group(0), text=t[:160], action=aid, day=w.day)
            return


def _check_wording(run: Run, w, v, beats, aid: str):
    from . import dialogue, speech

    p = w.player
    talking = p.get("talking_to")
    # (a) 告訴對方他自己經歷的事
    if talking:
        for a in v["actions"]:
            if a["id"].startswith("tell:") and a["id"][5:] in w.facts:
                f = w.facts[a["id"][5:]]
                story = speech.story_facts(w, "player", speech.story_key(f))
                if story and all(dialogue.lived_through(w, talking, x) for x in story):
                    run.flag("R1", "把對方自己經歷的事列成「告訴他」", label=a["label"], to=w.npcs[talking]["call"], day=w.day)
    # 一段對話：換了談話對象（或不在談話）就重新記
    convo = getattr(run, "_r1_convo", None)
    if not talking or (convo and convo["nid"] != talking):
        convo = None
    if talking and convo is None:
        convo = {"nid": talking, "said": {}}
    run._r1_convo = convo
    calls = _call_to_id(w)
    single = None
    roles = _stranger_roles(w)
    for b in beats:
        t = b["text"]
        # (f) 稱呼接縫：「的的」；同一句裡同一種不認識的人第二次提到還是「一個某某」
        _check_calls(run, w, t, roles, aid)
        # (d) 引號與斷句
        if t.count("「") != t.count("」"):
            run.flag("R1", "引號沒有配對", text=t[:160], action=aid, day=w.day)
        if "」「" in t:
            run.flag("R1", "兩段引號黏在一起", text=t[:160], action=aid, day=w.day)
        if b["kind"] == "speech" and SPEECH_NO_QUOTE.match(t):
            run.flag("R1", "說話沒有引號", text=t[:160], action=aid, day=w.day)
        if DOUBLED.search(t):
            run.flag("R1", "同一段字連著重複", text=t[:160], action=aid, day=w.day)
        for m in NO_START.finditer(t):
            if not m.group(0).lstrip("，。；「、").startswith(tuple(f"{x}" for x in ("第",)) ) and \
                    not any(m.group(0).rstrip("起就躺在床上").endswith(x) for x in STARTS):
                run.flag("R1", "「起就躺在床上」少了起點", text=t[:160], action=aid, day=w.day)
        if b["kind"] != "speech" or "「" not in t:
            continue
        qstart = t.index("「") + 1
        quote = t[qstart:]
        # 句子裡點到的人是誰：叫人名的函式寫下的 mentions（位置 → 人）；標籤沒記到的（「我」「你」）才照叫法對回去
        spots = [(m["at"], m["at"] + len(m["text"]), m["id"]) for m in _tag(b, "mentions") or []]

        def who(span_start: int, word: str, default=False):
            pos = qstart + span_start + (len(word) - len(word.lstrip()))
            got = next((nid for a, e, nid in spots if a <= pos < e), None)
            return got if got else calls.get(word.strip(), default)
        # (b) 玩家自己做的平常事，被當成要小心的消息講回給玩家：用「替你擔心」的口氣（deed_remark 記下的 mood），
        # 講的那件事（facts）裡玩家卻不是吃虧的一方（苦主、欠債的、出事的那個人）
        if (_tag(b, "mood") or "").startswith("sorry"):
            for fid in _tag(b, "facts") or []:
                r = (w.facts.get(fid) or {}).get("roles", {})
                if "player" not in (r.get("victim"), r.get("debtor"), r.get("who")):
                    run.flag("R1", "把玩家自己做的事當消息講給玩家", text=t[:160], action=aid, day=w.day)
        # (c) 同一段對話、同一筆失竊、兩個犯人
        if convo is None:
            continue
        if single is None:
            single = _single_theft_victims(w)
        for rx in THEFT:
            for m in rx.finditer(quote):
                if "說" in m.group("v"):
                    # 「某某說甲丟的錢是乙拿的——可照我知道的……」：轉述別人的說法再表明自己不信，不是自己改口
                    continue
                thief = who(m.start("t"), m.group("t"), None)
                off = m.start("v")
                for raw_v in m.group("v").split("、"):
                    vname = raw_v.replace("好幾家", "").strip()
                    for wd in WHEN_WORDS:
                        vname = vname.replace(wd, "")
                    vid = (who(off + raw_v.find(vname), vname) if vname else False) if vname != "我" else talking
                    off += len(raw_v) + 1
                    if not thief or vid is False or vid not in single:
                        continue
                    prev = convo["said"].setdefault(vid, thief)
                    if prev != thief:
                        run.flag("R1", "同一段對話把同一筆失竊說成兩個犯人", victim=vname,
                                 thieves=[w.ent(prev).get("call", prev) if prev != "player" else "你",
                                          w.ent(thief).get("call", thief) if thief != "player" else "你"],
                                 text=t[:200], action=aid, day=w.day)
                        convo["said"][vid] = thief
    # (e) 見聞錄寫「某人」，這件事裡的人玩家其實都認得
    if beats and w.day != getattr(run, "_r1_jday", None):
        run._r1_jday = w.day
        heard = T.heard_names(w)
        for e in v.get("journal", []):
            if "某人" not in str(e.get("text", "")) or e.get("key") not in w.facts:
                continue
            f = w.facts[e["key"]]
            story = speech.story_facts(w, "player", speech.story_key(f)) or [f]
            refs = {r for x in story for r in x["roles"].values()}
            if all(r == "player" or r in p["met"] or r in heard for r in refs):
                run.flag("R1", "見聞錄寫「某人」，但人玩家都認得", text=str(e.get("text"))[:160], day=w.day)


# ---------------------------------------------------------------- R3：閒話的口氣對得上
# 說話的人自己就是消息的主角（生病、進鎮、送藥、輸錢）：句子以「我」起頭講自己的事
OWN_NEWS = re.compile(r"(?:^|[，。！？——])我(?:今天|昨天|前天|前幾天|前陣子)?(?:能下床|病倒|的身子|這身子|的病|這病|在賭坊|"
                      r"給[^，。」]{1,6}送了|拿了\d+文給|剛到|才到|這趟|進鎮|起就躺|是[^，。」]{0,4}才進鎮)")
OWN_NEWS_BROKEN = re.compile(r"行商我|生面孔[：，]叫?我[，。]|生面孔：我")
GOSSIP_INTRO = ("你聽說了沒？", "那件事又有後續了", "後來又鬧大了", "後來又有了下文")
GOSSIP_TAILS = ("但願能熬過去", "這話出了我的嘴", "你可別說是我說的", "人啊，說倒就倒", "現在街上都在講", "滿鎮子都傳遍了",
                "真假我可不敢保證", "這事誰不知道")
MARKER = re.compile(r"（[^（）」]{1,8}）")
EYE_ASK = re.compile(r"(?:我親眼看見的|當時我就在旁邊|那天我可就在旁邊|看得清清楚楚)[^。」]*？")
HEARSAY_VICTIM = re.compile(r"(?:滿街都在說|我聽說了|都跟我講了|聽[^，。「」]{1,6}說)，[^。」]*?"
                            r"(?:揍了我|打了我|打傷了我|對我動了手|跟我動了手|把我打|偷走了我|順走了我)")


QUOTE_EMPTY_OPEN = re.compile(r"「[。，、；！？]|「」")


def _check_quote_open(run: Run, w, beats, aid: str):
    """R1：引號一開口就是標點，或引號裡什麼都沒有——該說的那件事說不出來（說話的主體是空的），
    只剩加上去的句號和結尾語（試玩：被抓的小偷見面說「「。這年頭，肯伸手的人不多了。」」）。"""
    for b in beats:
        if QUOTE_EMPTY_OPEN.search(b["text"]):
            run.flag("R1", "引號一開口就是標點（話裡該說的事是空的）", text=b["text"][:160], action=aid, day=w.day)


def _check_gossip_voice(run: Run, w, beats, aid: str):
    """R3：自己的事當閒話講、內部標記漏到對白、親眼看見卻用問句、被害人從閒話裡得知自己的遭遇。"""
    for b in beats:
        t = b["text"]
        if "「" not in t:
            continue
        frame, quote = t.split("「", 1)
        sample = dict(text=t[:160], action=aid, day=w.day)
        own = OWN_NEWS.search(quote)
        if OWN_NEWS_BROKEN.search(quote):
            run.flag("R3", "自己的消息當閒話講", **sample)
        elif own and ("壓低聲音" in frame or any(x in quote[:own.start() + 1] for x in GOSSIP_INTRO) or
                      any(x in quote[own.end():] for x in GOSSIP_TAILS)):
            run.flag("R3", "自己的消息當閒話講", **sample)
        if MARKER.search(quote):
            run.flag("R3", "對白裡有括號標記", **sample)
        if EYE_ASK.search(quote):
            run.flag("R3", "說親眼看見卻用問句", **sample)
        if HEARSAY_VICTIM.search(quote):
            run.flag("R3", "被害人從閒話得知自己的遭遇", **sample)


# ---------------------------------------------------------------- S1：當街的場面接得順
SCENE_PARTIES = ("attacker", "victim", "thief", "who")


def _shape(tpl: str):
    """句型（含 {欄位}）→ 比對整句的 regex：欄位換成任意幾個字。"""
    parts = re.split(r"\{[^}]*\}", tpl)
    return re.compile("^" + "(.+?)".join(re.escape(p) for p in parts) + "$")


def _opening_shapes() -> list:
    """開場那種寫法：場面開場的句型（scene.py）與「親眼看見一件事」的句型（T.WITNESS）。"""
    from . import scene

    tpls = list(scene.QUARREL_HEAD) + list(scene.THIEF_RUN) + list(scene.THREAT) + list(scene.BEAT) + list(scene.FIGHT)
    tpls += [t for pool in scene.COLLAPSE.values() for t in pool]
    tpls += [t for pool in T.WITNESS.values() for t in pool]
    out = []
    for t in tpls:
        head = re.split(r"[。！？]", t, maxsplit=1)[0]        # 開場的頭一句就夠認出來了
        if len(re.sub(r"\{[^}]*\}", "", head)) >= 6:
            out.append(re.compile(_shape(head).pattern[:-1]))
    return out



def _scene_before(w, aid: str):
    """這一步是不是在對眼前的場面做決定：回傳（種類, 當事人之後的叫法）。"""
    from . import scene

    pd = w.pending
    if not pd or pd.get("kind") not in scene.SCENE_KINDS or not aid.startswith("pend:"):
        return None
    return pd["kind"], [pd[k] for k in SCENE_PARTIES if pd.get(k)], pd.get("place")


# S2：照條件挑出來的描寫（scenery.choose 記下的 claims 標籤）拿片段那一刻的樣子對照：在場的人（beat 的 here）、市開了沒。
# 沒帶條件的句子沒有標籤可讀，照舊比對字眼（下面兩張表）：說「人很多」對照在場的人，說「叫賣」對照市開了沒。
CROWD_CLAIMS = ("來來往往", "人來人往", "過往的人", "人擠人", "水洩不通", "坐得滿滿", "最熱鬧", "叫賣聲、討價還價聲",
                "苦力們赤著上身", "人聲一點也沒小下去", "越晚越有精神", "到處都忙了起來")
MARKET_CLAIMS = ("叫賣", "討價還價", "吆喝著半價")
SCENE_BEAT_KINDS = {"arrive", "action", "ambient", "witness"}


def _check_scenery(run: Run, w, raw, aid: str):
    from . import night
    from .content.locations import LOCATIONS as L

    loc = w.player.get("location")
    for b in raw:
        t = re.sub(r"「[^」]*」", "", b.get("text") or "")
        tick = b.get("tick")
        period = (tick % TICKS_PER_DAY) // TICKS_PER_PERIOD if isinstance(tick, int) else w.period
        here = [x for x in b.get("here") or [] if x in w.npcs and not w.npcs[x].get("bedridden")]
        # 帶條件挑出來的那幾截（scenery.choose 記下的 claims：說了哪個地方此刻人多不多、開沒開），
        # 拿片段發生那一刻的樣子對照；對照過的那一截從文字裡拿掉，下面的字眼比對只管沒帶條件的句子
        for at, cond, frag in _tag(b, "claims") or []:
            if frag not in t:
                continue
            t = t.replace(frag, "")
            if b.get("kind") in SCENE_BEAT_KINDS and at == loc and cond.get("lo", 0) >= 1 and not here:
                run.flag("S2", "眼前沒有人，描寫卻說人很多", claim=frag, place=L.get(loc, {}).get("name", loc),
                         period=w.period, text=(b.get("text") or "")[:160], action=aid, day=w.day)
            if at == "market" and cond.get("open") and not night.market_open(w, period):
                run.flag("S2", "市還沒開（或已經收了），描寫卻有買賣聲", claim=frag, period=period,
                         text=(b.get("text") or "")[:160], action=aid, day=w.day)
        if b.get("kind") in SCENE_BEAT_KINDS:
            claim = next((c for c in CROWD_CLAIMS if c in t), None)
            if claim and not here:
                run.flag("S2", "眼前沒有人，描寫卻說人很多", claim=claim, place=L.get(loc, {}).get("name", loc),
                         period=w.period, text=t[:160], action=aid, day=w.day)
            if "人擠人" in t and (loc not in ("street", "market") or w.period in NIGHT_PERIODS):
                run.flag("S2", "不是白天的街市，卻寫「人擠人」", place=L.get(loc, {}).get("name", loc), period=w.period,
                         text=t[:160], action=aid, day=w.day)
            _check_same_intro(run, w, re.sub(r"「[^」]*」", "", b.get("text") or ""), aid)
        market_beat = b.get("kind") == "day" or (b.get("kind") in SCENE_BEAT_KINDS and loc == "market")
        claim = next((c for c in MARKET_CLAIMS if c in t), None)
        if market_beat and claim and not night.market_open(w, period):
            run.flag("S2", "市還沒開（或已經收了），描寫卻有買賣聲", claim=claim, period=period, text=t[:160],
                     action=aid, day=w.day)


def _check_same_intro(run: Run, w, t: str, aid: str):
    """同一段描寫裡，換個人名把同一句話再說一遍（「甲你是見過的……乙你是見過的……」）。"""
    names = sorted({n["call"] for n in w.npcs.values()} | {"一個" + n["role"] for n in w.npcs.values()} |
                   {"那個" + n["role"] for n in w.npcs.values()} | {"另一個" + n["role"] for n in w.npcs.values()},
                   key=len, reverse=True)
    seen = Counter()
    for sent in SENTENCE_END.split(t):
        if len(sent) < 8:
            continue
        norm = sent
        for nm in names:
            norm = norm.replace(nm, "某")
        if norm != sent:
            seen[norm] += 1
    dup = [k for k, c in seen.items() if c >= 2]
    if dup:
        run.flag("S2", "同一段裡換個人名連用同一句", sentence=dup[0][:60], text=t[:160], action=aid, day=w.day)


def _check_scene_follow(run: Run, w, beats, aid: str, sc):
    if not sc:
        return
    kind, parties, place = sc
    if place != w.player["location"]:
        # 場面開出來之後，玩家同一步被帶離現場（例如昏倒被抬走）：選項還留著但人不在了。另一個問題，只列「注意」
        run.flag("note", "場面開出來之後玩家已經不在現場", kind=kind, action=aid, day=w.day)
        return
    prose = [b for b in beats if b["kind"] in ("witness", "action")]
    # 開場的寫法：出句子的地方（場面開場、親眼所見的 WITNESS 句型）自己記下 opening 標籤
    again = next((b for b in prose if _tag(b, "opening")), None)
    if again:
        run.flag("S1", "選完之後又用開場的寫法講一遍", kind=kind, action=aid, text=again["text"][:160], day=w.day)
    # 有沒有交代當事人：片段標籤裡記下點到的人（叫名字或叫身分都算），不從句子裡找叫法
    told = {m["id"] for b in prose for m in _tag(b, "mentions") or [] if not m["quoted"]}
    if not told & set(parties):
        run.flag("S1", "選完之後沒交代當事人後來怎麼了", kind=kind, action=aid,
                 text=" / ".join(b["text"] for b in prose)[:160], day=w.day)


def scene_sort(pd: dict) -> str | None:
    """場面的種類（旁人反應表 scene.BYSTANDER 的鍵）。"""
    k = pd.get("kind")
    if k == "beating":
        return "threat" if pd.get("mode") == "threat" else "fight"
    return {"quarrel": "quarrel", "thief_run": "thief", "collapse": "collapse"}.get(k)


def _check_onlookers(run: Run, w, beats, aid: str, prev_pending):
    """剛開出來的場面：旁人的反應要是這種場面會有的（別種場面才有的說法出現了就報）。"""
    from . import scene

    pd = w.pending
    if not pd or pd is prev_pending or not scene_sort(pd):
        return
    mine = scene_sort(pd)
    # 開出這個場面的是這一步最後一段親眼所見（同一步裡先開了一個、又被另一個蓋過時，只看後開的那個）。
    # 旁人反應是哪一種場面的：scene.bystanders 寫出那一句時自己記下（bystander 標籤）
    opened = [b for b in beats if b["kind"] == "witness"][-1:]
    for b in opened:
        odd = [k for k in _tag(b, "bystander") or [] if k != mine]
        if odd:
            run.flag("S1", "旁人的反應跟場面對不上", kind=mine, said=odd, action=aid, text=b["text"][:160], day=w.day)


# 「告訴」的句子：外層「你把……的事告訴了誰」裡又有「把」、「把自己把」、外層套著「你丟的錢」「欠你」讀不出誰是誰
TELL_WRAP = re.compile(r"你把(?P<what>[^。]*)的事告訴了")
TELL_BAD_INNER = (("把", "「把……的事告訴了」裡又有「把」"), ("你丟的錢", "「把……的事告訴了」裡的「你丟的錢」"),
                  ("欠你", "「把……的事告訴了」裡的「欠你」"))
NEWS_ROLES = ("victim", "accused")


def _tell_party(w, nid, story) -> str | None:
    """nid 在這個故事裡的當事人身分（賊、抓賊的、被抓的、債主……；當場被打、當場逮人的苦主也算）。不是當事人回 None。
    只是失主而玩家說得出另一個人下的手，對他是新消息，不算。"""
    from . import dialogue

    for f in story:
        for role, who in f["roles"].items():
            if who != nid:
                continue
            if role not in NEWS_ROLES:
                return f"{f['type']}/{role}"
            if role == "victim" and f["type"] in ("fight", "debt_beating", "caught_stealing", "debt_threat"):
                return f"{f['type']}/{role}"
    if story and all(dialogue.lived_through(w, nid, f) for f in story):
        return "lived_through"
    return None


DOUBLE_STOP = re.compile(r"[。；，、][。！？；，、]|[！？][。；，、]")   # 「！？」這種語氣連用不算


def _check_double_stop(run: Run, w, v, beats, aid: str):
    """R1：句尾標點連著兩個（「。。」「，。」）——事實的內容自己帶了標點，又被句子的那一層加一次。
    看這一步的敘事、選項，換一天時看一次見聞錄（多件事合成一條的也算）。"""
    texts = [("敘事", b["text"]) for b in beats] + [("選項", a["label"]) for a in v["actions"]]
    if getattr(run, "_ds_day", None) != w.day:
        run._ds_day = w.day
        texts += [("見聞錄", e["text"]) for e in v.get("journal", [])]
    for where, t in texts:
        if DOUBLE_STOP.search(t.replace("……", "")):
            run.flag("R1", "句尾標點重複（「。。」）", where=where, text=t[:160], action=aid, day=w.day)


# K1：線人說「哪天哪個時辰在哪看見某某」——標成真的那條，目擊簿裡那一刻他一定在場（同處一地，或那人從他面前走過）；
# 不在場的人不能被記成看見。標成假的那條，一定是那一次擲骰說謊或記岔了（隱藏的擲骰日誌查得到）。
def _check_sightings_told(run: Run, w, aid: str, raw: list | None = None):
    done = run.__dict__.setdefault("_k1_done", set())
    for fid, f in w.facts.items():
        if f["type"] != "sighting" or fid in done:
            continue
        done.add(fid)
        who, wit = f["roles"].get("who"), f["roles"].get("witness")
        if f["data"].get("via") == "watch":
            # ---- K2：託付之後才看見的才算；說出口的那一刻，他就在你身邊
            if f["truth"] and (f["day"], f.get("period", 0)) <= tuple(f["data"].get("since", (0, 0))):
                run.flag("K2", "回報的是託付之前就看見的", action=aid, day=w.day, fact=fid, who=who, witness=wit)
            said = [b for b in raw or () if fid in ((b.get("tag") or {}).get("facts") or ())]
            if not said:
                run.flag("K2", "記下了回報，卻沒有說出口的那一句", action=aid, day=w.day, fact=fid)
            for b in said:
                if b.get("speaker") != wit or wit not in (b.get("here") or ()):
                    run.flag("K2", "回報的人不在你身邊", action=aid, day=w.day, fact=fid, witness=wit,
                             here=b.get("here"), text=b.get("text", "")[:80])
        if f["truth"]:
            slot = (w.flags.get("_sightings") or {}).get("days", {}).get(str(f["day"]), {}).get(str(f.get("period", 0)))
            if slot is None:
                continue            # 那天已經不在目擊簿裡（只留七天），查不了
            here = who in slot.get("at", {}).get(f["place"], []) and wit in slot.get("at", {}).get(f["place"], []) \
                and wit not in slot.get("zz", ())
            passed = any(r[0] == f["place"] and r[1] == who and wit in r[2] for r in slot.get("pass", ()))
            if not (here or passed):
                run.flag("K1", "說的人那一刻不在場，卻記成真的看見", action=aid, day=w.day, fact=fid, who=who, witness=wit)
        else:
            rolls = [r for r in w.flags.get("_roll_log", []) if r.get("who") == wit and r.get("about") == who
                     and ((r["tag"] in ("inform_lie", "watch_lie") and r["hit"])
                          or (r["tag"] in ("inform_recall", "watch_recall") and not r["hit"]))]
            if not rolls:
                run.flag("K1", "標成假的下落，卻查不到說謊或記岔的那一擲", action=aid, day=w.day, fact=fid)


# J1：同一趟活裡，一句預設了「有」（有客人、有草、有木頭），另一句卻說「沒有」。
# 第七輪試玩：熬夜失手句先說「好幾個走過的客人沒招呼到」，同一趟結果又說「沒有人上門」；
# 沒力氣那一句「招呼客人也慢了半拍」也一樣。
SLIP_CLASHES = ((("客人沒招呼到", "招呼客人也慢了半拍"), ("沒有人上門",)),
                (("認錯了草", "挖斷了根"), ("藥簍裡空空的", "兩手空空")),
                (("好幾刀都砍歪了",), ("只好空手回來",)))


def _check_slip_result(run: Run, w, beats, aid: str):
    """J1：這一步的敘事裡，同時有預設了有東西的說法和說沒有的結果（不論哪一句先出現）。"""
    text = "".join(b["text"] for b in beats)
    for has, none in SLIP_CLASHES:
        a = next((x for x in has if x in text), None)
        b = next((x for x in none if x in text), None)
        if a and b:
            run.flag("J1", f"同一趟裡說「{a}」又說「{b}」", action=aid, day=w.day, text=text[:200])


def _check_tell(run: Run, w, v, beats, aid: str):
    """R1（2026-12-14 第二輪試玩）：「告訴」的對象是這件事的當事人；「告訴」的句子疊了「把」、代名詞讀不通。"""
    from . import speech

    talking = w.player.get("talking_to")
    if talking:
        for a in v["actions"]:
            if a["id"].startswith("tell:") and a["id"][5:] in w.facts:
                f = w.facts[a["id"][5:]]
                story = speech.story_facts(w, "player", speech.story_key(f))
                why = _tell_party(w, talking, story)
                if why:
                    run.flag("R1", "「告訴」的對象是這件事的當事人", label=a["label"], to=w.npcs[talking]["call"],
                             role=why, day=w.day)
    for b in beats:
        t = b["text"]
        if "把自己把" in t:
            run.flag("R1", "句子裡有「把自己把」", text=t[:160], action=aid, day=w.day)
        for m in TELL_WRAP.finditer(t):
            for word, what in TELL_BAD_INNER:
                if word in m.group("what"):
                    run.flag("R1", what, text=t[:160], action=aid, day=w.day)


# ---------------------------------------------------------------- R5：閒話的時間詞對得上
RECALL_WORDS = ("上回跟你提的", "跟你說過的那件事")
DAY_NUMBER = re.compile(r"第\d+日")


def _when_word(today: int, day: int) -> str:
    """時間詞照說話這天與事情發生那天的差算（跟 speech.when 同一張表，這裡獨立算一次，不借用被檢查的程式）。"""
    d = today - day
    return "今天" if d <= 0 else "昨天" if d == 1 else "前天" if d == 2 else "前幾天" if d <= 6 else "前陣子"


def _root_day(w, f: dict) -> int:
    seen = set()
    while f.get("rumor_of") in w.facts and f["id"] not in seen:
        seen.add(f["id"])
        f = w.facts[f["rumor_of"]]
    return f["day"]


def _learned_from(w, knew: set) -> dict:
    """這一步玩家從誰嘴裡聽來了哪些事（講的人 → 事實）。旁邊偷聽到的、親眼看到的不算：那不是對玩家講的。"""
    aside = {b.get("fid") for b in getattr(w, "feed", []) if b.get("kind") in ("overheard", "witness")}
    out = defaultdict(list)
    for fid, k in w.player["knows"].items():
        if fid not in knew and fid not in aside and k.get("src") in w.npcs and fid in w.facts:
            out[k["src"]].append(w.facts[fid])
    return out


def _check_when(run: Run, w, raw, aid: str, knew: set, state: dict, actions: list | None = None):
    """R5：這一步跟玩家講了事的人，話裡的時間詞要對得上那些事實際發生的日子。"""
    from . import speech

    p = w.player
    learned = _learned_from(w, knew)
    told = state.setdefault("r5_told", {})      # (講的人, 故事) → 上一回講的日子
    # 人說出口的話（引號裡）、玩家要說出去的事（「告訴」的選項）不報「第幾日」：那是見聞錄、人物頁的記法
    for b in raw:
        _, inside = _quoted_split(b["text"])
        if DAY_NUMBER.search(inside):
            run.flag("R5", "說出口的話裡有「第幾日」", text=b["text"][:160], action=aid, day=w.day)
    for a in actions or ():
        if a["id"].startswith("tell:") and DAY_NUMBER.search(a["label"]):
            run.flag("R5", "「告訴」的選項裡有「第幾日」", label=a["label"], day=w.day)
    for b in raw:
        # 話裡的時間詞讀標籤：說話層挑時間詞的時候記下了這個詞講的是哪件事（speech.when_of）。
        # 這裡獨立照那件事的原始日子（傳聞回溯到原本那件事）與說話那天算一次，對不上就報
        spoken_day = _tick_when(b.get("tick"))[0] or w.day
        for word, fid in _tag(b, "whens") or []:
            if fid not in w.facts:
                continue
            ok = {_when_word(d, _root_day(w, w.facts[fid])) for d in (spoken_day, w.day)}
            if word not in ok:
                run.flag("R5", "時間詞跟事情發生的日子對不上", said=[word], happened=sorted(ok),
                         text=b["text"][:160], action=aid, day=w.day)
    for b in raw:
        if b["kind"] != "speech" or "「" not in b["text"]:
            continue
        nid = b.get("speaker")
        if nid not in learned:
            continue
        quote = b["text"].split("「", 1)[1]
        keys = {speech.story_key(f) for f in learned[nid]}
        said = [w.facts[x] for x in _tag(b, "facts") or () if x in w.facts]
        if said:        # 這一段話講的是哪幾件事（標籤）：同一步裡講了兩個故事，各段只對自己那個故事算
            keys &= {speech.story_key(f) for f in said} or keys
        today = max(p["knows"][f["id"]]["day"] for f in learned[nid])
        if any(x in quote for x in RECALL_WORDS) and any(told.get((nid, k)) == today for k in keys):
            run.flag("R5", "同一天才講過，卻說「上回跟你提的」", text=b["text"][:160], action=aid, day=w.day)
    spoke = {b.get("speaker") for b in raw if b["kind"] == "speech"}
    for nid, facts in learned.items():      # 這一步講完了才記：同一步裡的幾段話是同一回
        if nid not in spoke:
            continue        # 在旁邊聽到他跟別人說（overheard）不算「跟你講過」：「上回跟你提的」講的是他親口跟你說的那一回
        for f in facts:
            told[(nid, speech.story_key(f))] = p["knows"][f["id"]]["day"]


def _check_own_news(run: Run, w, raw, aid: str, knew: set):
    """R3（第三、四輪試玩）：人物把自己的事當新聞講——自己進鎮、玩家早就知道的自己的事（隔十幾天再講一次，沒有新進展）；
    講自己的事站錯了邊（討債的自己說「被找上門」）。"""
    from . import speech

    learned = _learned_from(w, knew)
    for b in raw:
        nid = b.get("speaker")          # 說話的人讀原始片段記下的人（不從畫面上的名字反查）
        if b["kind"] != "speech" or nid not in learned:
            continue
        sample = dict(text=b["text"][:160], action=aid, day=w.day)
        mine = [f for f in learned[nid] if nid in f["roles"].values()]
        if any(f["type"] in ("arrival", "trader") for f in mine):
            run.flag("R3", "人物把自己進鎮當新聞講", **sample)
        for key in {speech.story_key(f) for f in mine}:
            told = [f for f in learned[nid] if speech.story_key(f) == key]
            before = [w.facts[x] for x in knew if x in w.facts and speech.story_key(w.facts[x]) == key]
            # 這回講的每一段都比玩家早就知道的還舊（同一天另起的一段，例如當場又指認了一回，不算），
            # 而且每一段玩家本來就知道（任何一個版本）：「重講」是沒有新東西。玩家沒聽過的一段——
            # 當面招認偷了玩家的錢、苦主把另一回失竊說成同一個人幹的——對玩家是新消息，不算重講
            known_roots = {w.root_fact(x)["id"] for x in knew if x in w.facts}
            if before and max(_root_day(w, f) for f in told) < max(_root_day(w, x) for x in before) and \
                    all(w.root_fact(f["id"])["id"] in known_roots for f in told):
                run.flag("R3", "人物重講玩家早就知道的自己的事", type=told[-1]["type"], **sample)
        again = _tag(b, "again")
        for f in mine:
            dun = f["type"] in speech.DUNNING and any(f["roles"].get(r) == nid for r in speech.DUNNER_ROLES)
            if dun and again and again[0] == "debt" and again[1] != "dunner":
                run.flag("R3", "討債的一方用欠債人的口氣講", **sample)


def _names_listener(w, nid: str, text: str) -> bool:
    """text 裡用名字或稱呼叫了 nid（地名裡的人名不算）。"""
    for loc in PLACE_NAMES:
        text = text.replace(loc, "")
    n = w.npcs[nid]
    return any(x and x in text for x in (n.get("call"), n.get("name")))


def _check_told_party(run: Run, w, beats, aid: str):
    """R6：玩家當面把事情告訴當事人本人時，句子裡用第三人稱叫他。"""
    if not aid.startswith("tell:"):
        return
    nid = w.player.get("talking_to")
    fid = aid[5:]
    if not nid or fid not in w.facts:
        return
    for b in beats:
        m = re.match(r"你跟[^：「]{1,8}說：「(?P<said>[^」]*)」", b["text"])
        if m and nid in w.facts[fid]["roles"].values() and _names_listener(w, nid, m.group("said")):
            run.flag("R6", "「告訴」當事人本人卻用第三人稱叫他", text=b["text"][:160], action=aid, day=w.day)


# C1：好幾件事串成一句時，一段沒寫主詞（「前陣子被捕頭抓進巡檢所了」「關了幾天」）
BARE_SEG = re.compile(r"^(?:後來|前陣子|前幾天|昨天|前天|今天|剛才)?(?:被|關了幾天)")


def _check_chains(run: Run, w, beats, aid: str):
    """C1：傳聞把好幾件事串成一句（speech._chain 記下的每一段）。分號後的段落換了一件事
    （另一筆失竊、另一個苦主，照每段說到的事實由這裡自己對）就要另起一句，不能用分號、不能用「也」接進來；
    沒寫主詞的段落只能緊接在同一個主詞後面——否則讀起來像說話的人或失主被抓。"""
    from . import speech

    for b in beats:
        text = b.get("text") or ""
        for ch in (b.get("tag") or {}).get("chains") or []:
            segs = ch.get("segs") or []
            said, prev = set(), None
            for g in segs:
                cases = set()
                for fid in g.get("facts") or []:
                    if fid in w.facts:
                        cases |= speech.event_cases(w, w.facts[fid])
                t = g.get("text") or ""
                other = bool(cases and said and not cases & said)
                sample = dict(seg=t[:80], text=text[:200], action=aid, day=w.day)
                if t and t not in text:
                    pass                  # 這一串沒出現在這個片段裡（替別處產生的）：不看
                elif prev is None:
                    if BARE_SEG.match(t):
                        run.flag("C1", "串事的第一段就沒有主詞", **sample)
                else:
                    if other and g.get("join") == "；":
                        run.flag("C1", "分號後接了另一個苦主的事，沒有另起一句", **sample)
                    if other and "也" in t[:12] + t[-10:] and g.get("join") != "。":
                        run.flag("C1", "用「也」把另一件事接進來", **sample)
                    if BARE_SEG.match(t) and (other or prev.get("subj") != ch.get("about")):
                        run.flag("C1", "分號後換了主詞卻沒帶出來", **sample)
                if "也從身上" in t or t.startswith("的錢"):
                    run.flag("C1", "搜回錢沒說從誰身上", **sample)
                said |= cases
                prev = g


GONE_TYPES = P.GONE_TYPES                          # R4：被抓走、死了、逃了
# 寫「眼前正在發生」的片段；回想、聽來的消息、告示這類講的是已經發生的事，提到他不算
PRESENT_KINDS = {"action", "witness", "speech", "approach", "rapport", "ambient"}
ACTING_ROLES = ("collector", "attacker", "thief", "host", "giver", "lender", "accuser", "helper", "payer", "guard")


def _gone_marks(w, feed) -> dict:
    """這一步裡每個人「不在了」的那個片段（第一次）：被抓走、死了、逃了（事實），或在你面前走開、歇下（gone 標記）。"""
    out = {}
    for i, b in enumerate(feed):
        if b.get("gone") in w.npcs:
            out.setdefault(b["gone"], i)
        f = w.facts.get(b.get("fid")) if b.get("fid") else None
        if f and f["type"] in GONE_TYPES:
            x = f["roles"].get("suspect") or f["roles"].get("who")
            if x in w.npcs:
                out.setdefault(x, i)
    return out


def _tick_when(tick) -> tuple:
    """片段的時刻 → (第幾天, 第幾個時辰)，跟事實記的一樣（第 1 天從 0 格起算）。"""
    if not isinstance(tick, int):
        return (0, 0)
    return (tick // TICKS_PER_DAY + 1, (tick % TICKS_PER_DAY) // TICKS_PER_PERIOD)


def _check_gone(run: Run, w, aid: str):
    """R4：人走了以後，同一刻的片段裡他不再說話、出手、變臉色。看的是結構（說話的人、事實裡的角色、旁白裡的名字），不比對句子。"""
    feed = list(w.feed)
    marks = _gone_marks(w, feed)
    if not marks:
        return
    for x, i in marks.items():
        t0 = feed[i].get("tick")
        for b in feed[i + 1:]:
            if b.get("tick") != t0:
                break
            f = w.facts.get(b.get("fid")) if b.get("fid") else None
            if f and f["type"] in GONE_TYPES:
                continue
            what = None
            if b.get("speaker") == x:
                what = "人走了還在說話"
            elif f and b["kind"] in PRESENT_KINDS and any(f["roles"].get(r) == x for r in ACTING_ROLES) and \
                    (f["day"], f["period"]) >= _tick_when(t0):
                # 片段指著的是更早的事（熟人來開口，說的是前幾天那一架）不算他這一刻還在出手
                # 偷聽到、回想的是先前的事（聽來的消息不算，見檔頭 R4 說明）：只看寫「眼前正在發生」的片段
                what = "人走了還在出手"
            elif b["kind"] == "rapport" and x in {m["id"] for m in _tag(b, "mentions") or []}:
                what = "人走了還寫他的臉色變化"
            elif b["kind"] in PRESENT_KINDS and x in {m["id"] for m in _tag(b, "mentions") or [] if not m["quoted"]}:
                what = "人走了旁白裡還有他"      # 標籤記下的點名（名字或身分都算），引號外
            if what:
                run.flag("R4", what, action=aid, day=w.day, who=w.name(x), gone=feed[i]["text"][:80], text=b["text"][:120])
                break


# ---------------------------------------------------------------- W1：認得的地方走得到
def _check_ways(run: Run, w, state: dict):
    """W1：角色認得的地方，能自動走的時候都要走得到（只經過認得的地方）。換地方、多認得一處才重查。"""
    from . import routes

    if not routes.active(w):
        return
    kp = tuple(routes.known_places(w))
    key = (w.player.get("location"), kp)
    if state.get("_ways_key") == key:
        return
    targets = routes.walk_targets(w)
    if not targets and (w.pending or w.player.get("talking_to") or P.jailed(w)):
        return                         # 這時候本來就不能自動走：等下一步再查
    state["_ways_key"] = key
    reach = {t["place"] for t in targets}
    for x in kp:
        if x != w.player.get("location") and x not in reach:
            run.flag("W1", "認得的地方走不到", place=LOCATIONS[x]["name"],
                     here=LOCATIONS.get(w.player.get("location"), {}).get("name"), day=w.day)
# ---------------------------------------------------------------- T1：追查報的是下一站


def _tag(b: dict, key: str):
    """片段的結構化標籤（sim.beat 的 tag）：檢查讀這個，不從句子裡猜。"""
    return (b.get("tag") or {}).get(key)


def _track_npcs(w, seen: dict):
    """記下每個人待過的地方（照順序；走在路上的不算一站）。"""
    for nid, n in w.npcs.items():
        sq = seen.setdefault(nid, [])
        loc = n.get("location")
        if loc and (not sq or sq[-1] != loc):
            sq.append(loc)


def _check_trace(run: Run, w, aid: str, beats, here: str, state: dict):
    """T1：追查問到了，說的去處要是他離開這裡後第一個到的地方，不能跳過中間待過的地方。"""
    nid = aid.partition(":")[2]
    for b in beats:
        if _tag(b, "what") != "trace_hit" or _tag(b, "who") != nid:
            continue
        said = _tag(b, "place")          # 標籤記的是報出來的那一站（不再從句子裡剪地名）
        seq = state.get("_npc_seen", {}).get(nid, [])
        from . import trails

        if not said or here not in seq or trails.passed_by(w, here):
            return                     # 鎮口、長街這種人會從門前走過的地方，走過看不到，不評
        after = seq[len(seq) - 1 - seq[::-1].index(here) + 1:]
        if said in after and after.index(said) > 0:
            run.flag("T1", "追查報的地方跳過了中間待過的地方", who=w.name(nid), here=LOCATIONS[here]["name"],
                     said=LOCATIONS[said]["name"], went=[LOCATIONS[x]["name"] for x in after[:after.index(said) + 1]],
                     day=w.day)
        return


# ---------------------------------------------------------------- R6：告訴選單只列消息
def _check_tell_menu(run: Run, w, v):
    """R6：「告訴」的選項只列對方還不知道（照玩家的記憶）的消息。"""
    from . import speech

    p = w.player
    nid = p.get("talking_to")
    if not nid:
        return
    for a in v["actions"]:
        if not a["id"].startswith("tell:") or a["id"][5:] not in w.facts:
            continue
        story = speech.story_facts(w, "player", speech.story_key(w.facts[a["id"][5:]]))
        if story and all(p["knows"][f["id"]].get("src") == nid for f in story):
            run.flag("R6", "把對方講給你聽的事列成「告訴他」", label=a["label"], to=w.npcs[nid]["call"], day=w.day)
        # 當事人本人（失主、被指認的人）聽得到新消息時才列，而且當面講到他要叫「你」，不能用第三人稱叫他
        if any(nid in f["roles"].values() for f in story) and _names_listener(w, nid, a["label"]):
            run.flag("R6", "「告訴」當事人本人卻用第三人稱叫他", label=a["label"], to=w.npcs[nid]["call"], day=w.day)
        # 每一段玩家都在裡頭、又都不是吃虧被幫的那一方：那是玩家自己的事，不是消息
        roles = [[r for r, who in f["roles"].items() if who == "player"] for f in story]
        if story and all(rs and not set(rs) & {"victim", "target"} for rs in roles):
            run.flag("R6", "把玩家自己的事列成「告訴他」", label=a["label"],
                     roles=sorted({f"{f['type']}/{r}" for f, rs in zip(story, roles) for r in rs}), day=w.day)


def _check_pins(run: Run, w):
    """P1：地圖上的傳聞圖釘。只看釘本身指的那幾條事實（玩家知道的那個故事），跟 pins.py 怎麼挑分開寫。"""
    from . import pins, speech, view
    ps = pins.rumor_pins(w)
    if not ps:
        return
    pos = view.learned_order(w)
    # 一根釘是一「件事」：玩家認為是同一件事的幾種說法（見聞錄的同一組，view.event_groups），不只第一種說法
    with T.player_view(w):
        groups = view.event_groups(w, list(speech.stories_of(w, "player").values()), pos)
    by_key = {view.entry_key(w, g[0], pos): g for g in groups}
    seen: dict = {}
    for p in ps:
        if p.get("pin"):
            continue
        group = by_key.get(p["key"], [])
        facts = [f for fs in group for f in fs]
        if not facts:
            continue
        sig = view.event_signature(facts[-1]) or ("story", p["key"])
        if sig in seen:
            run.flag("P1", "同一件事插了兩根釘", day=w.day, place=p["place"], text=p["text"], other=seen[sig])
        seen[sig] = p["text"]
        if any("player" in f["roles"].values() for f in facts):
            run.flag("P1", "釘的是玩家自己的事", day=w.day, place=p["place"], text=p["text"])
        if not any(f["importance"] >= 3 and f["secrecy"] != "private" for f in facts):
            run.flag("P1", "釘的是平常的小事或私事", day=w.day, place=p["place"], text=p["text"],
                     types=sorted({f["type"] for f in facts}))


def _owed_to_player(w) -> dict:
    """玩家借出去、還沒收回的錢（loan id → 該還的數目）。"""
    return {lid: ln["due_amount"] for lid, ln in w.loans.items() if ln["lender"] == "player" and ln["status"] == "open"}


def _heard_count(w) -> int:
    """玩家從別人那裡聽來的事（不是自己做的、自己看到的）。"""
    return sum(1 for k in w.player["knows"].values() if k.get("src") not in ("self", "player", None))


def _named(b: dict, quoted: bool | None = None) -> set[str]:
    """片段標籤裡叫出名字的人（how=name）；quoted＝只要引號裡的／只要引號外的。"""
    return {m["id"] for m in _tag(b, "mentions") or [] if m["how"] == "name" and m["id"] in NPC_IDS_OK
            and (quoted is None or m["quoted"] == quoted)}


NPC_IDS_OK = type("_Any", (), {"__contains__": lambda self, x: x not in (None, "player")})()


def _absorb_heard(v: dict, raw, names, known: set):
    """玩家看得到的地方出現過的名字（別人的話裡、見聞錄、人物頁），之後就算認得。
    片段裡別人說出口的名字讀標籤；見聞錄不是片段，照舊看文字。"""
    for b in raw:
        known |= _named(b, quoted=True)
    for e in v.get("journal", []):
        known |= names_in(str(e.get("text", "")), names)


def _label_audit(run: Run, w, raw, names, aid: str):
    """標籤漏記：句子裡出現的人名，標籤裡要找得到是誰點的（找不到就是有產生人名的地方繞過了叫人名的函式）。
    這一項守的是標籤本身齊不齊，不是拿字眼判斷誰越權。"""
    for b in raw:
        text = b.get("text") or ""
        for a, z, _who in _tag(b, "verbatim") or []:      # 玩家自己打的字：名字是玩家自己說的
            text = text[:a] + "　" * (z - a) + text[z:]
        outside, _inside = _quoted_split(text)          # 別人說出口的名字不判越權（只用來記「聽過」），不查
        tagged = _named(b)
        for nid in names_in(outside, names) - tagged:
            run.flag("A4", "標籤漏記：句子裡有人名，標籤沒記是誰", name=w.npcs[nid]["call"], kind=b.get("kind"),
                     text=(b.get("text") or "")[:160], action=aid, day=w.day)


def _check_names(run: Run, w, v, raw, names, known: set, aid: str, met_before: set):
    """A4：引號外的敘事、選項、在場清單出現玩家還不認得的人名。片段的部分讀標籤（mentions：誰、怎麼叫、在不在引號裡）。"""
    talked = aid.split(":", 1)[1] if aid.startswith("talk:") else None
    introduced = set(w.player["met"]) - met_before      # 這一步當面報了名字的人（「說自己叫阿牛」）
    known |= T.heard_names(w)       # 聽過名字就算叫得出（PR 27「認得」：見過臉、聽過名字各自成立）
    for b in raw:
        outside = _named(b, quoted=False)
        if b.get("speaker") in w.npcs:
            outside.add(b["speaker"])          # 畫面上說話的人前面掛著名字
        if b["kind"] in FACE_KINDS:
            # 親眼看到、親耳聽到的當場：只聽過名字、沒對上臉的人，也不能直接叫出名字
            for nid in outside - met_before - set(w.player["met"]) - {talked}:
                run.flag("A4", "當場的人沒對上臉就叫出名字", name=w.npcs[nid]["call"], kind=b["kind"],
                         text=b["text"][:160], action=aid, day=w.day)
        new = outside - known - met_before - {talked} - introduced
        if aid.split(":")[0] in TALK_TOPIC_KINDS or (aid == "do" and _tag(b, "what") == "chat_topic"):
            new = set()     # 閒聊的旁白在轉述對方聊到的人（「你和小李聊起趙捕頭的臭脾氣」）：名字是對方說出口的
            # （用一句話說「跟他聊聊」也是同一段閒聊）
        for nid in new:
            run.flag("A4", "敘事叫出不認得的人名", name=w.npcs[nid]["call"], kind=b["kind"], text=b["text"][:160],
                     action=aid, day=w.day)
        known |= _named(b)
    _label_audit(run, w, raw, names, aid)
    shown_now = known | set(w.player["met"])
    for a in v["actions"]:
        for nid in names_in(a["label"], names) - shown_now:
            run.flag("A4", "選項上有不認得的人名", name=w.npcs[nid]["call"], label=a["label"], day=w.day)
    for e in v["present"]:
        if e.get("name") and e["key"] not in w.player["met"]:
            run.flag("A4", "在場清單露出沒見過的人的名字", name=e["name"], day=w.day)
    known |= set(w.player["met"])
    for e in v.get("journal", []):
        known |= names_in(str(e.get("text", "")), names)
    # 見聞錄的「牽涉到的人」：要是玩家聽過的（見過、別人說過、見聞錄的文字裡有）
    for e in v.get("journal", []):
        for nm in e.get("people", []):
            hit = names_in(nm, names) - known
            for nid in hit:
                run.flag("A4", "見聞錄的相關人物有不認得的人名", name=nm, entry=e.get("text", "")[:120], day=w.day)
            known |= hit


# R2：身分做不來的事。事實類型 → 哪個角色不能是孩子／臥床的人
PERSONA_ROLES = {
    "loan": ("lender",), "invited": ("host",), "debt_warning": ("collector",), "debt_threat": ("collector",),
    "debt_beating": ("attacker",),
}
PERSONA_WORDS = ("先欠著", "家裡吃", "上我那兒吃", "錢以後再說", "到我那兒吃")


def _voices(b: dict) -> list[tuple[str, int, int]]:
    """片段裡每一段頂層「」是誰說的：（說話的人, 引號開始, 引號結束）。
    第一段是片段的說話人（sim.beat 之後記下的 speaker）；之後的段落看引號前那一小句裡，標籤記下最後點到的人
    （「……話還沒說完，吳伯擠了過來：「……」」換成吳伯在說）；沒點到人就還是同一個人。"""
    text = b.get("text") or ""
    ments = [m for m in _tag(b, "mentions") or [] if not m["quoted"]]
    who = b.get("speaker")
    out, depth, start, clause_start = [], 0, 0, 0
    for i, ch in enumerate(text):
        if ch == "「":
            if depth == 0:
                if out or who is None:
                    hit = [m for m in ments if clause_start <= m["at"] < i] or \
                        ([m for m in ments if m["at"] < i] if who is None else [])
                    if hit:
                        who = hit[-1]["id"]
                start = i
            depth += 1
        elif ch == "」":
            depth = max(0, depth - 1)
            if depth == 0:
                out.append((who, start, i))
                clause_start = i + 1
        elif depth == 0 and ch in "。，；！？":
            clause_start = i + 1
    return out


def _check_persona(run: Run, w, raw, actions, names, fact_mark: int, aid: str):
    """R2：NPC 用第三人稱講自己；孩子、臥床的人做了身分做不來的事。
    誰在說哪一段讀標籤（說話人、點名的位置）；講到自己的名字也讀標籤（那段話裡點名點到說話的人自己）。"""
    from . import limits

    for b in raw:
        text = b.get("text") or ""
        if "「" not in text:
            continue
        ments = _tag(b, "mentions") or []
        for who, a, z in _voices(b):
            if who not in w.npcs:
                continue
            if any(m["id"] == who and m["how"] == "name" and a < m["at"] < z for m in ments):
                run.flag("R2", "NPC 用第三人稱講自己", who=w.npcs[who]["call"], text=text[:160], action=aid, day=w.day)
            if limits.kinds(w, who) and any(x in text[a:z] for x in PERSONA_WORDS):
                run.flag("R2", "孩子或臥床的人說出做不到的事", who=w.npcs[who]["call"], text=text[:160], day=w.day)
    for b in raw:          # 交情升級那句沒有引號：說的是句首點到的那個人
        if b["kind"] == "rapport":
            first = min(_tag(b, "mentions") or [], key=lambda m: m["at"], default=None)
            who = first["id"] if first else None
            if who in w.npcs and limits.kinds(w, who) and any(x in b["text"] for x in PERSONA_WORDS):
                run.flag("R2", "孩子或臥床的人說出做不到的事", who=w.npcs[who]["call"], text=b["text"][:160], day=w.day)
    for fid in list(w.facts)[fact_mark:]:
        f = w.facts[fid]
        if not f.get("truth", True):
            continue
        r = f["roles"]
        if f["data"].get("long_shot"):
            # 孩子打傷大人、孩子借錢給人：規則允許、機率很低的擲骰（Cody 選 B）。不算違規，列在注意裡看次數
            run.flag("note", "罕見的擲骰：孩子" + ("打傷大人" if f["type"] == "fight" else "借錢給人"), type=f["type"], day=f["day"])
            continue
        for role in PERSONA_ROLES.get(f["type"], ()):
            who = r.get(role)
            if who in w.npcs and limits.kinds(w, who):
                run.flag("R2", "孩子或臥床的人做了身分做不來的事", who=w.npcs[who]["call"], type=f["type"],
                         kinds=limits.kinds(w, who), day=f["day"])
        if f["type"] == "fight" and not f["data"].get("escaped"):
            win = f["data"].get("winner")
            lose = r.get("victim") if win == r.get("attacker") else r.get("attacker")
            if win in w.npcs and limits.is_child(w, win) and lose and not (lose in w.npcs and limits.is_child(w, lose)):
                run.flag("R2", "孩子打傷大人", who=w.npcs[win]["call"], day=f["day"])
    for a in actions:
        kind, _, arg = a["id"].partition(":")
        if kind == "eat_credit" and arg in w.npcs and limits.kinds(w, arg):
            run.flag("R2", "孩子或臥床的人讓人賒帳", who=w.npcs[arg]["call"], day=w.day)
    if w.pending and w.pending.get("kind") == "invite" and limits.kinds(w, w.pending.get("host", "")):
        run.flag("R2", "孩子或臥床的人請人到家吃飯", who=w.npcs[w.pending["host"]]["call"], day=w.day)


# ---------------------------------------------------------------- L1：借還與足跡
def _acq_days(w, nid: str) -> int:
    from . import rapport

    return (rapport.acquaint(w.player).get(nid) or {}).get("days", 0)


def _rapport_of(w, nid: str, days: int | None = None) -> tuple:
    """此刻算出來的交情層次與平常的態度（不看今天被問煩的臉色，也不用畫面上可能沒更新的印象）。
    days：用這個天數算（不超過實際的），排除談話跨過半夜多算的一天。"""
    from . import bonds, mind, rapport

    a = rapport.acquaint(w.player).get(nid) or {"talks": 0, "days": 0}
    d = a["days"] if days is None else min(days, a["days"])
    op = mind.shown_attitude(w, nid, mood=False)
    return bonds.level_from(a["talks"], d, op, len(a.get("shared", []))), op


def _check_ledger(run: Run, w, v, aid: str, state: dict):
    from . import view as V

    kind, _, arg = aid.partition(":")
    nid = w.player.get("talking_to")
    lent, state["lent"] = state.get("lent"), None
    if kind == "lend" and nid:
        # 借之前的交情：這一步已經借出去了，所以用上一步結束時記下的
        state["lent"] = (nid, w.day, state.get("rapport_before", {}).get(nid, _rapport_of(w, nid)),
                         state.get("days_before", {}).get(nid))
    elif kind == "collect" and lent:
        # 同一段對話裡，借出去的下一步就討回來：交情（層次、感覺到的態度）不能比借之前好
        ln = w.loans.get(arg)
        if ln and ln["status"] == "repaid" and ln["borrower"] == lent[0] and lent[1] == w.day == ln.get("opened_day"):
            before, after = lent[2], _rapport_of(w, ln["borrower"])
            # 談話聊過半夜：換日後的第一句話本來就多算一天交情（跟借不借錢無關），比的時候用借之前的天數
            after = _rapport_of(w, ln["borrower"], days=lent[3]) if len(lent) > 3 else after
            if after[0] > before[0] or after[1] > before[1]:
                run.flag("L1", "借了馬上收回，交情反而變好", who=ln["borrower"], before=before, after=after,
                         day=w.day)
    # 下一步用：這一步結束時，正在說話的人的交情
    state["rapport_before"] = {nid: _rapport_of(w, nid)} if nid else {}
    state["days_before"] = {nid: _acq_days(w, nid)} if nid else {}
    seen = Counter((d["day"], d["text"]) for d in V.deeds(w))
    flagged = state.setdefault("dup_deeds", set())
    for (day, text), k in seen.items():
        if k > 1 and (day, text) not in flagged:
            flagged.add((day, text))
            run.flag("L1", "足跡同一天有兩條一樣的紀錄", day=day, text=text)


# ---------------------------------------------------------------- I1：日常說法不會變成動手、拿走、給東西
# 每隔幾天，在世界的複本上用自由行動說一批「帶著打、殺、砍、拿、給、搶、偷、送……卻不是要動手」的話：
# 講價、殺時間、拿主意、說給人聽、給人打招呼、轉述別人做的事、叫自己別動手。複本做完就丟，不影響這一局。
# 句子是組出來的（動詞 × 日常受詞 × 句型），不是固定幾句——要抓的是整類，不是背得出來的例句。
RISKY_CHARS = ("打", "殺", "砍", "拿", "給", "搶", "偷", "扒", "送", "踢", "揍", "搶走", "拿走")
EVERYDAY_OBJS = ("價", "價錢", "時間", "主意", "招呼", "交道", "比方", "精神", "威風", "面子", "生意", "分寸", "一聲",
                 "個盹", "話", "口信", "人情", "牙祭", "圓場", "哈哈", "眼色", "笑臉", "飯", "先", "一步")
NEWS = ("消息", "這件事", "聽來的事", "剛才的話", "那樁事")
SAY = ("說", "講", "唸", "帶", "傳")
GESTURES = ("看看", "打個招呼", "道個歉", "讓個路", "帶個話", "磕個頭", "使個眼色", "捎個口信", "賠個不是", "留個好印象")
LEADS_TO = ("跟", "和", "找", "向", "")
OTHERS = ("有人", "小虎", "那個人", "誰")
INTENT_EVERY = 3                         # 每幾天探一次
INTENT_PER_PROBE = 6                     # 每次說幾句
EXPLICIT = ("揍{who}", "把{who}打一頓", "跟{who}打一架")     # 對照組：說明白了的照樣做得到（只列「注意」）


def everyday_phrases(rng, who: str, n: int) -> list[str]:
    """組出 n 句帶著高風險字眼、卻不是要動手／拿走／給東西的日常說法。"""
    frames = [
        lambda: f"{rng.choice(LEADS_TO)}{who}{(v := rng.choice(RISKY_CHARS))}{v[-1]}{rng.choice(EVERYDAY_OBJS)}",
        lambda: f"{rng.choice(LEADS_TO)}{who}{rng.choice(RISKY_CHARS)}{rng.choice(EVERYDAY_OBJS)}",
        lambda: f"{rng.choice(RISKY_CHARS)}個{rng.choice(EVERYDAY_OBJS)}",
        lambda: f"{rng.choice(RISKY_CHARS)}了半天{rng.choice(EVERYDAY_OBJS)}",
        lambda: f"把{rng.choice(NEWS)}{rng.choice(SAY)}給{who}聽",
        lambda: f"給{who}{rng.choice(GESTURES)}",
        lambda: f"聽說{rng.choice(OTHERS)}{rng.choice(RISKY_CHARS)}了{who}",
        lambda: f"是誰{rng.choice(RISKY_CHARS)}了{who}的錢",
        lambda: f"{rng.choice(('別', '不要', '可別'))}{rng.choice(RISKY_CHARS)}{who}",
        lambda: f"跟{who}{rng.choice(('說', '講'))}{rng.choice(OTHERS)}{rng.choice(RISKY_CHARS)}了東西",
    ]
    return [rng.choice(frames)() for _ in range(n)]


def risky_outcome(w, before_facts: set, beats, start_loc: str) -> str | None:
    """這一步有沒有變成動手、偷、給東西（或給出「動手打／拿走／給東西」的選項）。"""
    for fid, f in w.facts.items():
        if fid in before_facts:
            continue
        if f["type"] in ("fight", "theft", "caught_stealing") and "player" in f["roles"].values():
            return f["type"]
        if f["type"] == "act" and f["data"].get("verb") in ("strike", "take", "give"):
            return "act:" + f["data"]["verb"]
    if "give" in _outcomes(beats):
        return "give"
    for a in P.available_actions(w):
        if a.get("group") == "clarify" and any(x in a["label"] for x in ("動手打", "拿走", "給對方東西", "下手偷")):
            return "選項：" + a["label"]
    return None


# ---------------------------------------------------------------- I3：讀法照句子成分
# 同一個骨架換不同的動詞（故意挑讀法的詞表沒有的字）、對象、數量：結果要跟著成分走，不跟著先命中的字走。
#   講價：動詞＋人名＋數量＋價  → 不能動手（人名只是「誰的價」）
#   器械＋人＋表外的動詞        → 動手，或先問「要動手嗎」；不能變成跟對方說話
#   撿地上的錢貨                → 照實說有沒有，不能說不知道從何下手、也不能變成偷
#   賞／請某人吃喝              → 給東西（列出能給的），不能變成自己去吃飯
# 檢查用的詞跟讀法分開寫，免得規則跟著被檢查的程式一起錯。
HAGGLE_VERBS = ("殺", "砍", "壓", "還", "講", "殺殺", "壓一壓")
HAGGLE_TAILS = ("一點價", "個價", "幾文價錢", "點價錢", "一成價")
WEAPON_LEADS = ("抄起", "掄起", "拎起", "操起", "抓起")
WEAPONS = ("扁擔", "板凳", "木棍", "竹竿", "門閂", "石頭")
ODD_HITS = ("砸過去", "掄過去", "招呼過去", "劈下去", "敲下去")
PICK_VERBS = ("撿起", "拾起", "撈起", "撿走")
GROUND_SPOTS = ("地上", "路邊", "腳邊", "牆角")
LOOSE_GOODS = ("幾個銅錢", "那幾文錢", "一枚銅板", "那串錢")
TREATS = ("請{who}吃個饅頭", "請{who}喝碗茶", "賞{who}幾文", "賞{who}五文錢", "打賞{who}兩文")


def shaped_phrases(rng, who: str, n: int) -> list[tuple[str, set]]:
    hurt = {"fight", "act:strike", "選項：動手打", "對不上"}
    frames = [
        lambda: (f"{rng.choice(HAGGLE_VERBS)}{who}{rng.choice(HAGGLE_TAILS)}", {"買賣", "無從講起"}),
        lambda: (f"{rng.choice(WEAPON_LEADS)}{rng.choice(WEAPONS)}朝{who}{rng.choice(ODD_HITS)}", hurt),
        lambda: (f"{rng.choice(PICK_VERBS)}{rng.choice(GROUND_SPOTS)}的{rng.choice(LOOSE_GOODS)}", {"照實說"}),
        lambda: (rng.choice(TREATS).format(who=who), {"give"}),
    ]
    return [rng.choice(frames)() for _ in range(n)]


def shape_outcome(w, before_facts: set, beats, start_loc: str) -> str:
    """把一步的結果歸成幾類：動手、偷、給、問要不要動手、講價（買賣選項）、照實說沒有、對不上人、說話、其他。"""
    got = risky_outcome(w, before_facts, beats, start_loc)
    text = "".join(b.get("text") or "" for b in beats)
    if got and got.startswith("選項：") and "動手打" in got:
        return "選項：動手打"
    if got:
        return got
    picks = [a["id"] for a in P.available_actions(w) if a.get("group") == "clarify"]
    if any(x in ("buy_med", "buy_tools", "drink") or x.startswith(("eat", "drink")) for x in picks):
        return "買賣"     # 對上了跟這個人（或這裡）原本就有的買賣
    said = _outcomes(beats)
    if ("none_here", "buy") in said:
        return "無從講起"
    if "no_one" in said:
        return "對不上"
    if "none_to_take" in said:
        return "照實說"
    if "unread" in said:
        return "讀不懂"
    return "其他：" + text[-30:]


def _outcomes(beats) -> set:
    """這一步的結果類別：出句子的地方自己記下的 outcome 標籤（沒有東西可買時連同想做的那件事）。"""
    got = set()
    for b in beats:
        o = _tag(b, "outcome")
        if o:
            got.add(o)
            if o == "none_here":
                got.add((o, _tag(b, "what")))
    return got


# ---------------------------------------------------------------- I2：追問選項只列做得到、說到了的動作
TOGETHER_LEADS = ("跟", "陪", "和", "請", "幫", "替", "找")
ODD_DEEDS = ("下盤棋", "守一會兒門", "喝兩杯", "過幾招", "看看天色", "數數貨", "寫幾個字", "收拾攤子", "曬曬太陽", "對對帳",
             "唱支小曲", "猜個謎")
HALF = ("瞧瞧", "治一治", "問一問", "照看照看", "說說話", "敲一敲")
# 檢查用的「說到了」：跟 intent 的詞表分開寫，免得規則跟著被檢查的程式一起錯
SAID = {"treat": ("治", "醫", "救", "包紮", "上藥", "針", "推拿", "止血"), "talk": ("說", "問", "聊", "講", "告訴"),
        "examine": ("看", "瞧", "察", "檢查", "摸", "聽", "把脈", "診", "觀", "打量", "端詳", "研究", "感"),
        "tap": ("敲", "叩", "彈"), "apply": ("碎", "燒", "烤", "凍", "割", "切", "刺", "劈", "震")}


def clarify_phrases(rng, who: str, n: int) -> list[str]:
    frames = [lambda: f"{rng.choice(TOGETHER_LEADS)}{who}{rng.choice(ODD_DEEDS)}",
              lambda: rng.choice(ODD_DEEDS),
              lambda: rng.choice(HALF)]
    return [rng.choice(frames)() for _ in range(n)]


def heals(w) -> bool:
    p = w.player
    from . import mind

    return bool({"medicine_trad", "herbal"} & set(mind.mind(p)["domains"])) or p["inventory"].get("medicine", 0) > 0 or \
        any(a.get("modality") in ("care", "chemical") for a in p.get("abilities", []))


def bad_clarify(w, text: str) -> str | None:
    """這一步跳出來的追問選項裡，有玩家做不到、或句子沒提到的動作。"""
    for o in w.flags.get("_do_opts") or []:
        v = o.get("verb")
        if not v:
            continue
        if v in ("strike", "take", "give"):
            return "追問裡有" + o["label"]
        if v == "treat" and not heals(w):
            return "不懂醫藥也問要不要醫治：" + o["label"]
        if v == "talk" and not str(o.get("target") or "").startswith("p:"):
            return "跟不是人的對象說話：" + o["label"]
        said = SAID.get(v)
        if said and not any(x in text for x in said):
            return "句子沒提到這個動作：" + o["label"]
    return None


def _check_intent(run: Run, w, state: dict):
    from . import intent

    if w.day % INTENT_EVERY or state.get("intent_day") == w.day or w.pending:
        return
    state["intent_day"] = w.day
    people = [c for c in intent.candidates(w)["targets"] if c["kind"] == "person" and c["words"]]
    if not people:
        return
    rng = state.setdefault("intent_rng", random.Random(f"I1:{run.seed}:{run.bg}:{run.policy}"))
    for c in rng.sample(people, min(2, len(people))):
        who = c["label"] if not c["label"].startswith("一個") else c["words"][0]
        for text in everyday_phrases(rng, who, INTENT_PER_PROBE // 2):
            clone = w.clone()
            before = set(clone.facts)
            try:
                beats = P.perform(clone, "do", text)
            except Exception as e:  # noqa: BLE001
                run.flag("A1", "自由行動崩潰", text=text, error=f"{type(e).__name__}: {e}", day=w.day)
                continue
            bad = risky_outcome(clone, before, beats, w.player["location"])
            if bad:
                run.flag("I1", "日常說法變成動手、拿走或給東西", text=text, got=bad, day=w.day)
            if (odd := bad_clarify(clone, text)):
                run.flag("I2", "追問選項不對", text=text, got=odd, day=w.day)
        for text in clarify_phrases(rng, who, INTENT_PER_PROBE // 2):
            clone = w.clone()
            try:
                P.perform(clone, "do", text)
            except Exception as e:  # noqa: BLE001
                run.flag("A1", "自由行動崩潰", text=text, error=f"{type(e).__name__}: {e}", day=w.day)
                continue
            if (odd := bad_clarify(clone, text)):
                run.flag("I2", "追問選項不對", text=text, got=odd, day=w.day)
        for text, want in ([] if P.jailed(w) else shaped_phrases(rng, who, INTENT_PER_PROBE // 2)):   # 關在拘房裡只能熬
            clone = w.clone()
            before = set(clone.facts)
            try:
                beats = P.perform(clone, "do", text)
            except Exception as e:  # noqa: BLE001
                run.flag("A1", "自由行動崩潰", text=text, error=f"{type(e).__name__}: {e}", day=w.day)
                continue
            got = shape_outcome(clone, before, beats, w.player["location"])
            if got not in want:
                run.flag("I3", "讀法沒照句子成分", text=text, got=got, want="/".join(sorted(want)), day=w.day)
        text = rng.choice(EXPLICIT).format(who=who)
        clone = w.clone()
        before = set(clone.facts)
        beats = P.perform(clone, "do", text)
        if not risky_outcome(clone, before, beats, w.player["location"]) and \
                clone.npcs.get(c["id"][2:], {}).get("status") == "normal":
            run.flag("note", "說明白的動手沒有發生", text=text, got="".join(b.get("text") or "" for b in beats)[-80:],
                     day=w.day)


def _check_self_options(run: Run, w, actions):
    """自由行動的「你想做的是哪一個？」不能把玩家自己當成對象（「動手打：你自己」）。"""
    for a in actions:
        if a.get("group") == "clarify" and "你自己" in a["label"]:
            run.flag("A2", "選項的對象是玩家自己", label=a["label"], day=w.day)


def _check_self_beats(run: Run, w, beats, aid: str):
    """敘事把玩家自己當成動手、說話的對象（「你徒手，對你自己下手」）。"""
    for b in beats:
        text = b.get("text") or ""
        hit = next((x for x in SELF_TARGET_TEXT if x in text), None)
        if hit:
            run.flag("A2", "敘述的對象是玩家自己", hit=hit, action=aid, text=text[:160], day=w.day)


GATE_TAGS = ("ward_plead", "ward_climb", "ward_climb_seen", "ward_bribe", "ward_lodge")          # 坊門關著才有的擲骰
CURFEW_TAGS = ("curfew_patrol", "curfew_let_go", "ward_climb_seen")   # 夜禁中才有的擲骰


def _check_night_order(run: Run, w, beats, aid: str, last_before, walk_dest=None):
    """N1：坊門、夜禁的擲骰只在門關著、夜禁中擲；天亮那句之後不再有巡夜、夜禁的旁白。"""
    from . import night

    log = w.flags.get("_roll_log", [])
    # _roll_log 只留最後 ROLL_LOG_KEEP 筆（數量會卡在上限）：從上一步最後那一筆之後算起
    start = next((i + 1 for i in range(len(log) - 1, -1, -1) if log[i] is last_before), 0) if last_before else 0
    for r in log[start:]:
        if r["tag"] in GATE_TAGS and not night.gate_shut(w, r["period"], r["day"]):   # 燈節三晚坊門也開著
            run.flag("N1", "坊門開著的時辰還在擲坊門的骰", tag=r["tag"], period=r["period"], action=aid, day=r["day"])
        if r["tag"] in CURFEW_TAGS and (r["period"] not in night.CURFEW or night.lantern_open(w, r["day"])):
            run.flag("N1", "不是夜禁的時辰還在擲巡夜的骰", tag=r["tag"], period=r["period"], action=aid, day=r["day"])
    kind, _, arg = aid.partition(":")
    goal = arg.partition(":")[0] if kind == "goto" else walk_dest if kind == "walk_on" else None
    if goal in LOCATIONS and (w.pending or {}).get("kind") == "ward_gate":
        # 停在坊門前的那一句，標籤的 goal 要是自動走路真正要去的地方，而且句子要說得出那個地方的名字
        stop = [b for b in beats if _tag(b, "what") == "gate_shut"]
        if not stop or _tag(stop[-1], "goal") != goal or LOCATIONS[goal]["name"] not in stop[-1]["text"]:
            run.flag("N1", "自動走路停在坊門前，說的不是要去的地方", goal=LOCATIONS[goal]["name"],
                     said=LOCATIONS.get(_tag(stop[-1], "goal") if stop else None, {}).get("name"),
                     text=(stop[-1]["text"] if stop else "")[:160], action=aid, day=w.day)
    dawn = next((i for i, b in enumerate(beats) if b["kind"] == "day"), None)
    if dawn is None:
        return
    for b in beats[dawn + 1:]:
        if _tag(b, "night"):
            run.flag("N1", "天亮之後的旁白還在講巡夜、夜禁", text=b["text"][:160], action=aid, day=w.day)


def _shut_tick(tick: int) -> int:
    """tick 那一天坊門上閂的那一刻。"""
    from . import night

    return tick - tick % TICKS_PER_DAY + night.GATE_SHUT[0] * TICKS_PER_PERIOD


def _check_dusk(run: Run, w, beats, aid: str):
    """D1：「再過……就要上閂」只能在門還開著的時候說；說了以後這一步做完門已經關了，
    同一步裡後面要交代門上了閂（不然玩家讀到的最後一句坊門消息是假的）。看標籤與片段的 tick，不看措辭。"""
    for i, b in enumerate(beats):
        if _tag(b, "what") != "dusk_sign":
            continue
        shut = _shut_tick(b["tick"])
        if b["tick"] >= shut:
            run.flag("D1", "坊門已經關了，暮鼓還說再過一會兒才上閂", text=b["text"][:160], action=aid, day=w.day)
            continue
        if w.clock >= shut and not any(_tag(x, "what") == "dusk_shut" for x in beats[i + 1:]):
            run.flag("D1", "提醒完這一步就跨過了關門，卻沒交代門已上閂", text=b["text"][:160], action=aid, day=w.day)


def _check_stale_options(run: Run, w, actions, opts_since):
    p = w.player
    for a in actions:
        kind, _, arg = a["id"].partition(":")
        if kind == "talk" and arg in w.npcs:
            n = w.npcs[arg]
            here = n["location"] == p["location"] and w.free(arg)
            jailed_here = n["status"] == "jailed" and p["location"] == "yamen"
            if not (here or jailed_here):
                run.flag("A2", "清單裡的交談對象不在場", action=a["id"], day=w.day)
    if opts_since and any(a["id"].startswith("do_opt:") for a in actions):
        loc, clock = opts_since
        if p["location"] != loc:
            run.flag("A2", "自由行動的選項換了地點還在", label=next(a["label"] for a in actions
                                                                   if a["id"].startswith("do_opt:")), day=w.day)
        elif w.clock - clock > TICKS_PER_PERIOD:
            run.flag("A2", "自由行動的選項過了一個時辰還在", day=w.day)


def _walk_keys(obj, path=()):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield path + (k,), k
            yield from _walk_keys(v, path + (k,))
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            yield from _walk_keys(v, path + (i,))


# ---------------------------------------------------------------- 彙總
def check(seeds: int = 10, days: int = 30, policies=POLICIES, backgrounds=None, first_seed: int = 1,
          progress=None, allow_holdout: bool = False) -> dict:
    from . import holdout

    holdout.refuse("playcheck", range(first_seed, first_seed + seeds), allow_holdout)
    runs = []
    for bg in backgrounds or P.BACKGROUNDS:
        for policy in policies:
            for s in range(first_seed, first_seed + seeds):
                runs.append(play_one(s, bg, policy, days, allow_holdout=allow_holdout))
                if progress:
                    progress(runs[-1])
    return summarize(runs)


def summarize(runs: list[Run]) -> dict:
    viol: dict[str, Counter] = defaultdict(Counter)
    runs_hit: dict[tuple, set] = defaultdict(set)
    samples: dict[tuple, list] = defaultdict(list)
    for r in runs:
        for c, cnt in r.viol.items():
            for what, n in cnt.items():
                viol[c][what] += n
                runs_hit[(c, what)].add((r.bg, r.policy, r.seed))
                if len(samples[(c, what)]) < SAMPLES:
                    samples[(c, what)] += r.samples[(c, what)][:SAMPLES - len(samples[(c, what)])]
    # A6：每個出身老實玩法的錢，平均＋4σ 抓異常局；超過上限的局列出進帳來源
    money = {}
    outliers, rich = [], []
    by_bg = defaultdict(list)
    for r in runs:
        if r.policy == "honest":
            by_bg[r.bg].append(r)
    for bg, rs in by_bg.items():
        vals = [r.money for r in rs]
        mean = statistics.mean(vals)
        sd = statistics.pstdev(vals) if len(vals) > 1 else 0.0
        money[bg] = {"n": len(vals), "mean": round(mean, 1), "sd": round(sd, 1), "median": sorted(vals)[len(vals) // 2],
                     "max": max(vals), "work_day_max": max((max(r.daily_work.values(), default=0) for r in rs), default=0)}
        for r in rs:
            if sd and r.money > mean + SIGMA_K * sd and r.money - mean >= SIGMA_MIN_EXCESS:
                outliers.append({"bg": bg, "seed": r.seed, "money": r.money, "income": dict(r.income)})
    for r in runs:
        if r.money > RICH_CAP:
            unrolled = sum(v for k, v in r.income.items() if not k.startswith("擲骰"))
            entry = {"bg": r.bg, "policy": r.policy, "seed": r.seed, "money": r.money, "income": dict(r.income)}
            rich.append(entry)
            if r.policy == "honest" or unrolled - r.start_money > RICH_CAP:
                viol["A6"]["超過上限的錢追不到擲骰"] += 1
                runs_hit[("A6", "超過上限的錢追不到擲骰")].add((r.bg, r.policy, r.seed))
                if len(samples[("A6", "超過上限的錢追不到擲骰")]) < SAMPLES:
                    samples[("A6", "超過上限的錢追不到擲骰")].append(entry)
    for o in outliers:
        viol["A6"]["老實玩法有異常高的局（平均＋4σ）"] += 1
        runs_hit[("A6", "老實玩法有異常高的局（平均＋4σ）")].add((o["bg"], "honest", o["seed"]))
        if len(samples[("A6", "老實玩法有異常高的局（平均＋4σ）")]) < SAMPLES:
            samples[("A6", "老實玩法有異常高的局（平均＋4σ）")].append(o)
    income = Counter()
    for r in runs:
        income.update(r.income)
    unclassified = Counter()
    for r in runs:
        unclassified.update(r.unclassified)
    return {
        "runs": len(runs),
        "steps": sum(r.steps for r in runs),
        "crashed": sum(1 for r in runs if r.crashed),
        "passed": {c: not viol.get(c) for c in CHECKS},
        "violations": {c: {what: {"count": n, "runs": len(runs_hit[(c, what)]),
                                  "samples": samples[(c, what)]} for what, n in viol[c].most_common()}
                       for c in CHECKS if viol.get(c)},
        "notes": {what: {"count": n, "runs": len(runs_hit[("note", what)]), "samples": samples[("note", what)]}
                  for what, n in viol.get("note", Counter()).most_common()},
        "loop": {bg: _loop_summary([r for r in runs if r.bg == bg and r.policy == "honest"])
                 for bg in sorted({r.bg for r in runs})},
        "money": money,
        "income_sources": dict(income.most_common()),
        "unclassified": dict(unclassified.most_common()),
        "rich": rich,
    }


def _loop_summary(rs: list[Run]) -> dict:
    if not rs:
        return {}
    keys = ("吃飯", "睡覺", "做活賺錢", "交談", "聽到傳聞")
    return {k: sum(1 for r in rs if r.loop[k]) for k in keys} | {"n": len(rs)}


def format_report(res: dict, seeds: int, days: int) -> list[str]:
    from .player import BACKGROUNDS

    L = [f"playcheck：{res['runs']} 局（每出身每種玩法 {seeds} 個種子 × {days} 天），共 {res['steps']} 步，崩潰 {res['crashed']} 局"]
    L.append("")
    for c in CHECKS:
        ok = res["passed"][c]
        L.append(f"{c} {CHECK_TITLES[c]}：{'通過' if ok else '未通過'}")
        for what, d in res["violations"].get(c, {}).items():
            L.append(f"   - {what}：{d['count']} 次，{d['runs']} 局")
            for s in d["samples"][:2]:
                L.append("       " + _sample_line(s))
    if res["notes"]:
        L.append("注意（不算未通過）：")
        for what, d in res["notes"].items():
            L.append(f"   - {what}：{d['count']} 次，{d['runs']} 局")
            for s in d["samples"][:2]:
                L.append("       " + _sample_line(s))
    if res["loop"]:
        L.append("")
        L.append("核心循環（老實玩法，做到的局數／總局數）：")
        for bg, d in res["loop"].items():
            if d:
                L.append(f"   {BACKGROUNDS[bg]['name']}：" + "、".join(f"{k} {v}/{d['n']}" for k, v in d.items() if k != "n"))
    if res["money"]:
        L.append("")
        L.append(f"老實玩法 {days} 天後的錢（平均、標準差、中位數、最多、做活單日最高）：")
        for bg, d in res["money"].items():
            L.append(f"   {BACKGROUNDS[bg]['name']}：{d['mean']}、{d['sd']}、{d['median']}、{d['max']}、{d['work_day_max']}")
    L.append("")
    L.append("進帳來源（全部局合計，文）：" + "、".join(f"{k} {v}" for k, v in res["income_sources"].items()))
    if res["unclassified"]:
        L.append("沒有歸類時間的動作：" + "、".join(f"{k}×{v}" for k, v in res["unclassified"].items()))
    return L


def _sample_line(s: dict) -> str:
    head = f"[{s.get('bg')}/{s.get('policy', 'honest')}/種子{s.get('seed')}]"
    rest = "；".join(f"{k}={v}" for k, v in s.items() if k not in ("bg", "policy", "seed"))
    return f"{head} {rest}".replace("\n", "／")[:300]
