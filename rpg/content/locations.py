"""地點資料（靜態）。

每個地點：
  name        顯示名稱
  neighbors   相鄰地點（移動一次花一個時辰）
  social      是否是會聚集人、會聊八卦的地方（影響傳聞流傳）
  day / night 依時段的場景描述（給玩家看，也給說書人當氛圍）：只寫不隨人變的那一截
  life        照當下狀態接在 day / night 後面的那一截（在場人數、開沒開，scenery.describe 挑第一個成立的）
  ambient     背景路人／環境的零碎描寫（白天），隨機抽一句，讓地點有「活著」的感覺
  ambient_night  夜裡的零碎描寫
  open        哪些時段開門（None = 一直可以去）
"""

from ..scenery import BUSY, EMPTY, FEW, PACKED, choose, when

PERIODS = ["清晨", "上午", "午後", "傍晚", "入夜", "深夜"]
NIGHT_PERIODS = {4, 5}
# 露天的公共地方：沒有人睡在這裡。家就是這種地方的攤位的人，夜裡回 SLEEP_QUARTERS 的住處睡
OPEN_AIR = {"market", "street"}
SLEEP_QUARTERS = "alley"
# 在屋裡的地方（描寫挑句子用：在屋裡等人不說「靠在簷下」）。其餘是街、市、渡口、廟前這類露天的地方
INDOOR = ("tavern", "inn", "pharmacy", "yamen", "den", "mansion")

LOCATIONS = {
    "street": {
        "name": "長街",
        "neighbors": ["tavern", "market", "inn", "gate", "dojo", "pharmacy", "yamen", "alley", "mansion"],
        "social": False,
        "day": "青石板鋪成的長街貫穿整個鎮子，兩旁是低矮的店鋪和斑駁的白牆",
        "night": "長街上只剩幾盞燈籠還亮著，青石板被夜露打濕",
        "life": [
            when("，挑擔的、推車的、閒晃的人來來往往。", night=False, lo=BUSY),
            when("，偶爾有人走過，腳步聲都聽得清清楚楚。", night=False, lo=FEW),
            when("，這會兒街上空蕩蕩的，一個行人也沒有。", night=False),
            when("，還有晚歸的人匆匆走過，腳步聲在兩側的牆之間來回彈。", night=True, lo=FEW),
            when("，街上沒有別人，只有自己的腳步聲在兩側的牆之間來回彈。", night=True),
        ],
        "ambient": [
            "一個挑夫歇在牆角，拿斗笠搧著風。",
            "兩個婦人挎著菜籃，邊走邊壓低聲音說著什麼。",
            "一條瘦黃狗從你腳邊竄過去，鑽進巷口不見了。",
            "賣糖人的老頭敲了兩下銅鑼，沒什麼人理他。",
            "幾個孩子追著一個滾動的竹圈跑過街心。",
            "有人在二樓推開窗，往街上潑了一盆水。",
            "一個貨郎挑著擔子慢慢走過，擔子兩頭的鈴鐺叮叮響。",
            "茶鋪門口的布幌子被風吹得一鼓一鼓。",
            "一輛獨輪車吱呀吱呀地從青石板上碾過，車上堆滿了柴。",
        ],
        "ambient_night": [
            "遠處傳來更夫的梆子聲，一慢一快。",
            "一隻野貓蹲在屋簷上，兩隻眼睛在暗處發亮。",
            "不知哪家的門板沒關緊，被風吹得一開一闔。",
        ],
    },
    "tavern": {
        "name": "老王酒館",
        "neighbors": ["street"],
        "social": True,
        "day": "酒館裡瀰漫著酒香與煙草味，木頭吧台被歲月磨得發亮，牆上掛著幾串乾辣椒和一盞昏黃的油燈。",
        "night": "天黑以後，酒館裡點起了一盞盞油燈",
        "life": [
            when("，划拳聲、碗碟碰撞聲和笑罵聲混成一團，油燈把每個人的影子拉得老長。", night=True, lo=BUSY),
            when("，只坐了零星的客人，說話聲不大，燈影在牆上晃。", night=True, lo=FEW),
            when("，桌椅都空著，一個客人也沒有，只聽得見燈芯偶爾爆一下。", night=True),
            when("", night=False),
        ],
        "ambient": [
            "角落那桌的客人為了一把花生殼吵了起來，又很快笑成一團。",
            "一個醉漢趴在桌上打呼，酒碗還捏在手裡。",
            "門簾被風掀起來，帶進一陣涼氣。",
            "有人用筷子敲著碗邊，哼著一段走調的小曲。",
            "跑堂的端著一大盤滷味從你身邊擠過去，香味跟著飄了一路。",
            "窗邊一個老客人自斟自飲，半天才動一下筷子。",
        ],
        "ambient_night": [
            when("划拳的那桌又輸了一個，被灌下一大碗，滿桌哄笑。", lo=BUSY),
            "一盞油燈的燈芯爆了一下，火光晃了晃。",
            "有人推開門走了，冷風跟著灌進來，又被厚門簾擋了回去。",
        ],
    },
    "market": {
        "name": "市集",
        "neighbors": ["street", "dock"],
        "social": True,
        "day": "一排排木架子搭成的攤位一個挨一個",
        "night": "市集收攤了，只剩空蕩蕩的木架和幾片被踩扁的菜葉",
        "life": [
            when("，竹籃裡堆滿乾貨雜貨，叫賣聲、討價還價聲此起彼落，空氣裡混著油鍋香和塵土味。", night=False, open=True, lo=BUSY),
            when("，竹籃裡堆著乾貨雜貨，零零落落有人在攤前挑揀。", night=False, open=True, lo=FEW),
            when("，貨都擺出來了，這會兒卻不見一個人影。", night=False, open=True),
            when("。天還早，市還沒開，有人已經在空架子之間走動。", night=False, open=False, lo=FEW),
            when("。天還早，市還沒開，架子上空空的，地上還留著昨天的菜葉。", night=False, open=False),
            when("，還有人在架子之間走動。", night=True, lo=FEW),
            when("，偶爾有野貓在攤位底下翻找吃的。", night=True),
        ],
        "ambient": [
            when("賣豆腐的漢子把最後一板豆腐吆喝著半價出清。", open=True),
            when("兩個大嬸為了一把蔥的價錢爭得面紅耳赤。", open=True),
            when("一個背著小孩的婦人在布攤前摸了又摸，最後還是沒買。", open=True),
            when("雞籠裡的雞突然一陣亂叫，羽毛飛了一地。", open=True),
            when("一個小販把剛出鍋的油餅擺上竹匾，熱氣直往上冒。", open=True),
            when("賣魚的攤子前圍了幾個人，看那尾還在甩尾巴的大魚。", open=True, lo=FEW),
            # 開市前（清晨）：還沒有買賣
            when("一個攤販挑著兩筐菜來得早，把擔子靠在空架子邊，蹲著等開市。", open=False),
            when("昨天沒掃乾淨的菜葉被晨風吹著，在空架子底下打轉。", open=False),
        ],
        "ambient_night": [
            "一陣風把空攤位上的油布吹得嘩啦作響。",
            "兩隻野貓在攤位底下為了一根魚骨頭打了起來。",
            "收攤後沒掃乾淨的菜葉被風吹著，在地上打轉。",
        ],
    },
    "inn": {
        "name": "孫記客棧",
        "neighbors": ["street"],
        "social": True,
        "day": "客棧大堂擺著幾張方桌，牆上掛著一塊寫著「賓至如歸」的舊匾額，樓梯通往二樓的客房。",
        "night": "大堂只點了一盞燈，櫃檯後的算盤安靜下來，樓上偶爾傳來旅人翻身時床板的吱呀聲。",
        "ambient": [
            "一個滿身塵土的旅人把包袱往桌上一放，要了一壺熱茶。",
            "店小二提著熱水壺小跑上樓。",
            "櫃檯上的貓伸了個懶腰，換個姿勢繼續睡。",
            "兩個客商湊在角落那張桌子，低聲對著一本帳簿。",
            "門外有人牽著馬問還有沒有空房，掌櫃探出頭去答了兩句。",
        ],
        "ambient_night": [
            "樓上有人起來倒水，腳步聲從頭頂一路走過去。",
            "櫃檯上的燈芯剪短了，大堂又暗了一點。",
            "一個晚到的旅人輕手輕腳地上樓，生怕吵醒別人。",
        ],
    },
    "gate": {
        "name": "鎮口",
        "neighbors": ["street"],
        "social": False,
        "day": "斑駁的城門矗立在鎮子邊界，門外官道向遠方延伸。門邊的木牌上貼著幾張告示，有新有舊。",
        "night": "城門半掩，門洞裡掛著一盞風燈，門外的官道黑得什麼都看不見。",
        "ambient": [
            "一支騾隊慢吞吞地穿過城門，鈴鐺叮噹作響。",
            "風把告示牌上一張舊告示的角掀起來，啪啪地拍著木板。",
            "一個挑著空擔子的農人從城外回來，滿臉疲憊。",
            "一個趕集的老漢在門洞裡歇腳，把草鞋脫下來倒沙子。",
            "幾個孩子爬上城門邊的土堆，朝官道那頭張望。",
        ],
        "ambient_night": [
            "風燈被吹得左右搖晃，門洞裡的影子也跟著晃。",
            "城外的野地裡傳來幾聲狗叫，很快又安靜了。",
            "守夜的人裹緊了衣裳，在門洞裡來回踱了幾步。",
        ],
    },
    "dojo": {
        "name": "鐵家武館",
        "neighbors": ["street"],
        "social": False,
        "day": "院子鋪著壓實的黃土，木樁上佈滿深淺不一的拳痕，兵器架上的刀槍擦得發亮。",
        "night": "武館的院子黑漆漆的，只有廂房透出一點燈光，木樁的影子像一排站著的人。",
        "ambient": [
            "院子裡傳來一聲短促的吆喝，接著是木樁被擊中的悶響。",
            "兵器架上的一把長槍被風吹得輕輕晃動。",
            "幾個小弟子排成一排扎馬步，腿抖得跟篩糠似的。",
            "有人提著一桶井水潑在院子裡，壓住揚起的黃土。",
        ],
        "ambient_night": [
            "廂房裡傳來低低的說話聲，聽不清在說什麼。",
            "院子角落的蟲叫了一陣，又停了。",
        ],
    },
    "pharmacy": {
        "name": "濟世堂",
        "neighbors": ["street"],
        "social": False,
        "day": "藥鋪裡一整面牆都是小抽屜，每個抽屜上貼著藥名，空氣裡是苦澀的草藥味，櫃檯上擺著一桿小秤。",
        "night": "藥鋪的門板已經上了，門縫裡透出一線燈光，還能聞到淡淡的藥味。",
        "ambient": [
            "藥童蹲在門口用藥碾子碾著什麼，咯吱咯吱的。",
            "一個老婦人捧著一包藥，千恩萬謝地退出門去。",
            "櫃檯後的小秤叮的一聲，有人正在秤一味藥。",
            "一個漢子扶著腰進來，一邊走一邊哎喲。",
        ],
        "ambient_night": [
            "門縫裡的燈光晃了一下，裡頭好像還有人在收拾藥材。",
            "藥味淡淡地從門板縫裡飄出來。",
        ],
    },
    "yamen": {
        "name": "巡檢所",
        "neighbors": ["street"],
        "social": False,
        "day": "巡檢所是鎮上唯一一棟有官樣的房子，門口立著一面鼓，裡頭靠牆是兩間用木柵隔開的拘房。",
        "night": "巡檢所門口的燈籠有氣無力地亮著，拘房那邊偶爾傳來一兩聲咳嗽。",
        "ambient": [
            "門口的大鼓蒙著一層灰，看起來很久沒人敲過了。",
            "一個衙役靠在門框上打哈欠。",
            "門口的告示換了一張新的，漿糊還沒乾。",
            "拘房那頭傳來鐵鏈拖地的聲音，嘩啦一下又停了。",
        ],
        "ambient_night": [
            "燈籠裡的火苗縮成小小一點，門口顯得更暗了。",
            "拘房那邊有人翻了個身，乾草窸窸窣窣地響。",
        ],
    },
    "alley": {
        "name": "窄巷",
        "neighbors": ["street", "temple", "den"],
        "social": False,
        "day": "窄巷兩邊是擠在一起的矮房，晾衣竿從這家伸到那家，地上的水溝泛著一股酸味。",
        "night": "窄巷裡伸手不見五指，只有幾戶人家的窗紙透出昏黃的光，遠處不知道誰家的嬰兒在哭。",
        "ambient": [
            "一個老婦人坐在門檻上剝豆子，抬眼看了你一下。",
            "巷子深處傳來一陣咳嗽聲，咳了很久。",
            "一隻雞從某戶人家的門縫鑽出來，大搖大擺地走過。",
            "兩戶人家隔著晾衣竿吵了幾句，又各自關上了門。",
            "一個孩子蹲在水溝邊，拿樹枝撥著溝裡的落葉。",
        ],
        "ambient_night": [
            "某戶人家的窗紙上映著一個人影，低頭在縫補什麼。",
            "巷子盡頭有扇門吱呀一聲關上了。",
            "一陣夜風穿過巷子，晾衣竿上忘了收的衣服輕輕晃。",
        ],
    },
    "temple": {
        "name": "土地廟",
        "neighbors": ["alley"],
        "social": True,
        "day": "小小的土地廟香火不旺，供桌上擺著幾顆乾癟的橘子",
        "night": "廟裡只剩一盞長明燈",
        "life": [
            when("，廟簷下擠著幾個無處可去的人在躲雨。", night=False, rain=True, lo=BUSY),
            when("，廟簷下有人縮著身子躲雨。", night=False, rain=True, lo=FEW),
            when("，廟簷下蜷著幾個剛醒的人，正揉著眼睛。", night=False, periods=(0,), lo=BUSY),
            when("，廟簷下有人剛醒，正揉著眼睛。", night=False, periods=(0,), lo=FEW),
            when("，廟簷下坐著幾個無處可去的人在曬太陽。", night=False, lo=BUSY),
            when("，廟簷下有人坐著發呆。", night=False, lo=FEW),
            when("，廟簷下空著，只有麻雀在地上啄食。", night=False),
            when("，供桌下蜷著睡覺的人影，風一吹，香灰就飄起來。", night=True, lo=FEW),
            when("，供桌下空空的，風一吹，香灰就飄起來。", night=True),
        ],
        "ambient": [
            "一個老人對著土地公喃喃自語，說的好像是兒子的事。",
            "廟簷下的燕子窩裡傳出一陣細碎的叫聲。",
            "有人在供桌上添了一炷香，青煙直直地往上升。",
            "一陣風把香爐裡的香灰吹散，落在供桌的橘子上。",
            "一個婦人在神像前跪了好一會兒，起身時眼眶紅紅的。",
        ],
        "ambient_night": [
            "長明燈的火光晃了晃，神像的影子在牆上跟著動。",
            when("供桌下有人說了句夢話，又翻身睡去。", lo=FEW),
        ],
    },
    "den": {
        "name": "後巷賭坊",
        "neighbors": ["alley"],
        "social": True,
        "day": "賭坊的門上沒有招牌，只掛著一盞紅燈籠",
        "night": "賭坊裡煙霧繚繞",
        "life": [
            when("，門關著，燈籠也沒點，裡頭隱約有人在數錢。", night=False, open=False),
            when("，燈籠已經點上了，裡頭傳來骰子在碗裡打轉的聲音。", night=False, lo=FEW),
            when("，燈籠點上了，裡頭卻還沒什麼動靜。", night=False),
            when("，骰子在碗裡嘩啦作響，有人拍桌狂笑，有人臉色鐵青地盯著自己空了的錢袋。", night=True, lo=BUSY),
            when("，只剩一桌還在擲骰子，莊家一邊收錢一邊打呵欠。", night=True, lo=FEW),
            when("，骰盅倒扣在桌上，一個賭客也沒有。", night=True),
        ],
        "ambient": [
            when("一個輸紅了眼的漢子被兩個人架著扔出門外。", open=True, lo=FEW),
            when("莊家搖骰子的手很穩，嘴角掛著一點笑。", open=True),
            when("一個贏了錢的人把銅錢一枚一枚數進袋子，數得特別慢。", open=True, lo=FEW),
            "門口有人探頭探腦，看了一會兒又縮回去。",
        ],
        "ambient_night": [
            when("骰盅一開，一桌人同時叫了一聲，有人笑有人罵。", lo=BUSY),
            when("角落裡有人輸光了，呆呆地坐著不肯走。", lo=FEW),
            "莊家把骰盅擱在桌上，撥了撥燈芯。",
        ],
        "open": [3, 4, 5],
    },
    "dock": {
        "name": "河埠頭",
        "neighbors": ["market", "gate"],
        "social": False,
        "day": "河埠頭停著幾條烏篷船，河水帶著泥沙的顏色慢慢流過",
        "life": [
            when("。苦力們赤著上身扛著麻包，在石階上上上下下。", night=False, lo=BUSY),
            when("。石階上有人在搬貨，一趟一趟地走。", night=False, lo=FEW),
            when("。石階上空著，只有水一下一下拍著岸。", night=False),
            when("", night=True),
        ],
        "night": "河面上一片漆黑，只有一兩條船的船頭掛著小燈，水拍著石階，一下一下的。",
        "ambient": [
            when("一個苦力把麻包往地上一扔，蹲在石階上大口喘氣。", lo=FEW),
            "船家撐著竹篙，把船慢慢推離岸邊。",
            "幾隻水鳥落在船篷上，又被人聲驚飛。",
            "一條貨船靠了岸，船上的人扯著嗓子招呼人來卸貨。",
            "石階上曬著幾張漁網，散發出一股魚腥味。",
        ],
        "ambient_night": [
            "一條船上傳來低低的說話聲，跟著水聲一起晃。",
            "水面上有東西咚的一聲，大概是魚跳了一下。",
        ],
    },
    "mansion": {
        "name": "馮家大宅",
        "neighbors": ["street"],
        "social": False,
        "day": "馮家大宅的朱漆大門緊閉，門口兩座石獅子擦得發亮，門房坐在小凳上，眼睛跟著每個路過的人轉。",
        "night": "大宅的高牆裡燈火通明，偶爾傳出絲竹聲，跟窄巷那邊的漆黑像是兩個世界。",
        "ambient": [
            "門房打了個呵欠，又趕緊坐直身子。",
            "一頂小轎在門口停下，轎簾掀開又放下。",
            "側門開了一條縫，一個丫鬟提著菜籃快步走出來。",
            "牆頭探出幾枝開得正好的花，花瓣落在石獅子頭上。",
        ],
        "ambient_night": [
            "高牆裡隱約傳來幾聲笑，很快又被絲竹聲蓋過去。",
            "門房提著燈籠出來看了一眼，又回去了。",
        ],
    },
}


# 下雨時，露天的地方多幾句雨裡的景象
RAIN_AMBIENT = ["雨水順著屋簷滴成一條線，在石板上打出一排小坑。", "一個人頂著斗笠小跑過去，褲腳濺滿了泥點。",
                "雨絲斜斜地飄進來，空氣裡都是濕土的味道。"]
RAIN_PLACES = {"street", "market", "gate", "dock", "alley", "temple"}


# 抵達時的地點描寫，後面接一句跟時辰、天氣有關的話：同一個地方，清晨跟傍晚來看起來不一樣
SCENE_TOUCH = {
    0: ["天才濛濛亮，四下還帶著一點涼意。", "晨霧還沒散，遠處的屋簷都是淡淡的。",
        when("早起的人不多，說話聲都壓得低低的。", lo=FEW)],
    1: [when("日頭爬上了屋簷，到處都忙了起來。", lo=BUSY), "上午的光線明晃晃的，照得人眯起眼。"],
    2: ["午後的日頭曬得人發懶，連狗都趴著不動。", when("過了晌午，人聲稍稍歇了一些。", lo=FEW)],
    3: ["夕陽斜斜地照過來，把影子拉得老長。", "炊煙從各家屋頂升起來，飄著飯菜香。"],
    4: ["天剛黑下來，各處陸續點上了燈。", "晚風起了，帶著一點河水的潮氣。"],
    5: ["夜已經很深了，四下靜得聽得見自己的腳步。", "月亮躲在雲後面，什麼都只剩個輪廓。"],
}
RAIN_TOUCH = ["雨還在下，滴滴答答落個不停。", "細雨把一切都打得濕漉漉的。"]
# 入夜反而熱鬧的地方：不能接「四下靜得聽得見腳步」這種冷清的句子（地點描寫才剛說這裡最熱鬧）
LIVELY_NIGHT = {"tavern", "den", "mansion"}
LIVELY_TOUCH = {
    4: [when("外頭天剛黑，這裡頭倒是越晚越有精神。", lo=BUSY), when("街上陸續點起了燈，這裡的人聲一點也沒小下去。", lo=BUSY),
        when("外頭天剛黑，這裡頭還沒熱鬧起來。", hi=FEW)],
    5: [when("外頭的街上早就沒了人聲，這裡頭卻還沒有要散的意思。", lo=BUSY),
        when("夜已經很深了，屋裡的人倒像是才剛開始。", lo=BUSY), when("夜已經很深了，屋裡冷冷清清的。", hi=FEW)],
}

# 吵架、扒手開場交代人多：照地方的樣子說（清晨的廟口不是「人擠人」），人不夠多就不說
CROWD_PHRASE = {
    "street": [when("人擠人的，", lo=PACKED, night=False)],
    "market": [when("人擠人的，", lo=PACKED, open=True)],
    "temple": [when("廟口聚著好些人，", lo=PACKED)],
    "tavern": [when("酒館裡坐得滿滿的，", lo=PACKED)],
    "den": [when("賭桌邊圍得水洩不通，", lo=PACKED)],
    "alley": [when("巷子裡人進人出，", lo=PACKED)],
    "dock": [when("石階上人來人往，", lo=PACKED, night=False)],
    "_": [when("周圍人不少，", lo=PACKED)],
}


def scene_touch_pool(loc: str, period: int, weather: str | None, st: dict | None = None) -> list[str]:
    """抵達時接在地點描寫後面的那句時辰／天氣。室內熱鬧的地方，夜裡另用一組，免得跟地點描寫打架。
    st：scenery.state 的結果；有給就只挑跟此刻人數對得上的句子。"""
    if loc in LIVELY_NIGHT and period in LIVELY_TOUCH:
        pool = LIVELY_TOUCH[period]
    else:
        pool = RAIN_TOUCH if weather == "雨" else SCENE_TOUCH[period]
    return _fit(pool, st)


def _fit(pool, st):
    if st is None:
        return [x if isinstance(x, str) else x[0] for x in pool]
    return choose(pool, st)


def ambient_pool(loc: str, night: bool, weather: str | None, st: dict | None = None) -> list[str]:
    """這個時候、這種天氣，這個地方會有的路人小事。夜裡只有夜裡的景象（收了攤的市集不會有人叫賣）。
    st：scenery.state 的結果；有給就只挑跟此刻（開沒開、人多不多）對得上的句子。"""
    L = LOCATIONS[loc]
    pool = list(L.get("ambient_night", [])) if night else list(L.get("ambient", []))
    if weather == "雨" and loc in RAIN_PLACES:
        pool += RAIN_AMBIENT
    return _fit(pool, st)


def all_ambient(loc: str) -> list[str]:
    L = LOCATIONS.get(loc, {})
    return _fit(list(L.get("ambient", [])) + list(L.get("ambient_night", [])) + (RAIN_AMBIENT if loc in RAIN_PLACES else []),
                None)


def location_name(loc_id: str) -> str:
    return LOCATIONS[loc_id]["name"]
