"""量「一段程式要花多少計算」，不受機器此刻快慢影響（test_mapgen 的速度測試用）。

為什麼不能直接看 CPU 時間（2026-12-24 實測，雲端開發機 4 核虛擬機）：
CPU 時間只扣掉了「沒輪到我跑」的時間，扣不掉「輪到我跑、但跑得比較慢」。
同一台實體機上別的負載（同核的另一個硬體執行緒、共用的快取與記憶體頻寬）會讓
同一段固定的 Python 工作 CPU 時間變成 1.8～2.8 倍，而且可以整段測試都這樣；
虛擬機裡看不到、也綁不住是哪個核。連我們自己什麼都沒跑時也量到過舊量法 0.202 秒。
所以「整批三輪取最快」只擋得住短暫的干擾，擋不住持續變慢。

這裡的做法：每量一張地圖，前後各量一次一段固定的參考工作（下面的 reference_work），
取「地圖 ÷ 參考工作」的比值。兩者在同一時刻、同一個核上跑，機器慢了一倍，兩邊一起慢一倍，
比值不變；比值只會因為程式本身做的事變多而變大。最後用參考工作在空機上的 CPU 秒數
（REF_SECONDS）換回「空機上的秒數」，跟原本的門檻比。
參考工作刻意寫得像地圖產生（小 tuple、dict、浮點、heap、排序），受干擾時跟地圖產生慢得差不多：
只做整數迴圈的參考工作在重負載下比值會偏掉一成多，這段只偏 2% 左右。
"""

import heapq
import random
import statistics
import time

# 參考工作在雲端開發機（Intel Xeon 2.1GHz 4 核虛擬機、Python 3.13）空著時的 CPU 秒數。
# 定法：空機時舊量法量到地圖每張約 0.13 秒、比值約 3.8～3.9，0.034 讓兩種量法在空機時給一樣的秒數，
# 門檻的意思不變（也和參考工作背對背量的中位數 0.033～0.036 相符）。換了機器不必改：比值不看機器快慢；這個數只是把比值換回原本門檻的單位。
REF_SECONDS = 0.034


def reference_work():
    rng = random.Random(7)
    grid = {}
    heap = []
    acc = 0.0
    for i in range(30000):
        p = (rng.randrange(64), rng.randrange(64))
        grid.setdefault(p, []).append(i)
        heapq.heappush(heap, (abs(p[0] - 32) * 1.5 + p[1] ** 0.5, p))
        if len(heap) > 200:
            acc += heapq.heappop(heap)[0]
    acc += sum(len(v) for v in sorted(grid.values(), key=len)[:50])
    return acc


def _cpu(fn, *args):
    t = time.process_time()
    fn(*args)
    return time.process_time() - t


def measure(fn, args_list, rounds=3):
    """對 args_list 裡每組參數各跑 rounds 次 fn，回傳量測結果。

    順序是「參考、目標、參考、目標……參考」，每次目標都夾在兩次參考中間，比值用前後兩次參考的平均。
    回傳 dict：
      equiv_seconds：換算成空機上平均每次的秒數（ratio × REF_SECONDS），拿去跟門檻比
      ratio：每組參數取各輪比值的中位數（一輪偶爾被干擾到也不算數），再對所有參數取平均
             （跟原本「每張平均」同一個意思：哪幾張變慢都會反映出來）
      raw_seconds：每輪每次的原始 CPU 秒數（舊量法看的數，留著對照）
      ref_seconds：這次量到的參考工作 CPU 秒數中位數（看得出機器此刻慢了多少）
    """
    ratios = [[] for _ in args_list]
    refs = [_cpu(reference_work)]
    raw = []
    for _ in range(rounds):
        total = 0.0
        for i, args in enumerate(args_list):
            g = _cpu(fn, *args)
            refs.append(_cpu(reference_work))
            ratios[i].append(g / ((refs[-2] + refs[-1]) / 2))
            total += g
        raw.append(total / len(args_list))
    ratio = statistics.fmean(statistics.median(r) for r in ratios)
    return {
        "equiv_seconds": ratio * REF_SECONDS,
        "ratio": ratio,
        "raw_seconds": raw,
        "ref_seconds": statistics.median(refs),
    }
