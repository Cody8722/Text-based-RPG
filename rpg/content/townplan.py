"""青石鎮的城鎮規劃（給 rpg/mapgen.py 的設定，靜態資料）。

mapgen 本身不認得青石鎮：它拿「一塊地形＋種子＋這份規劃」長出一個鎮。之後別的鎮換一份規劃就好。

  grid        坊格是幾乘幾（4 → 4×4 = 16 格）
  block       一個坊的邊長（格子數）；street 是坊與坊之間街的寬度
  ward_names  坊名池（依地圖亂數抽，不夠就加「坊」字編號）
  main_names  兩條大街的名字：long 是主幹（保留「長街」這個名字，很多措辭和傳聞都寫著它），
              另一條依方向叫 h（東西向）或 v（南北向）
  places      每個地點放在哪：
                at      "market"＝市裡（只有一個市）；"ward"＝坊裡；"gate"＝朝官道的城門；"main"＝主幹大街上
                prefer  依坊的特徵加權（high 地勢高、low 地勢低、riverside 靠河、bank 貼著河岸、main_street 貼大街、
                        near_market 靠近市、near_road_gate 靠近朝官道的城門、flat 地平），數字是份量
                need    一定要有的特徵（例如碼頭一定靠河）；沒有合格的坊就重抽
                cell    "river"＝放在坊裡最靠河的那一格（碼頭）；沒寫就在坊裡擲一格
地點的代號跟 content/locations.py 一樣；地點的名字與描寫還是在 locations.py。
"""

TOWN = {
    "grid": 4,
    "block": 6,
    "street": 1,
    "ward_names": ["安仁", "崇德", "永和", "清化", "修善", "歸義", "宣風", "敦厚", "思順", "延福",
                   "懷仁", "積善", "通遠", "立德", "靜安", "嘉猷", "興教", "履信", "淳化", "會節"],
    "main_names": {"long": "長街", "h": "橫街", "v": "直街"},
    # 第 4 題（2026-12-15 Cody 照提案）：酒館在市裡；客棧（靠城門的坊）、濟世堂、武館在坊裡（官府許可，不算私店）
    "places": [
        {"id": "market", "at": "market"},
        {"id": "tavern", "at": "market"},
        {"id": "gate", "at": "gate"},
        {"id": "street", "at": "main"},
        {"id": "dock", "at": "ward", "need": ["bank"], "prefer": {"riverside": 4, "near_market": 2}, "cell": "river"},
        {"id": "mansion", "at": "ward", "prefer": {"high": 4, "flat": 1}},
        {"id": "alley", "at": "ward", "prefer": {"low": 3, "riverside": 2}},
        {"id": "temple", "at": "ward", "prefer": {"low": 2, "riverside": 1}},
        {"id": "den", "at": "ward", "prefer": {"low": 3, "riverside": 1}},
        {"id": "yamen", "at": "ward", "prefer": {"main_street": 3, "near_market": 3}},
        {"id": "inn", "at": "ward", "prefer": {"near_road_gate": 4, "main_street": 1}},
        {"id": "pharmacy", "at": "ward", "prefer": {"main_street": 1, "near_market": 1}},
        {"id": "dojo", "at": "ward", "prefer": {"flat": 2}},
    ],
}
