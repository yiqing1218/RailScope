# RailScope 十城建设历史第二批
仅只读档案审计，不是UI验收。含无 section 事件，排除首批十城。
{'missing_station_coordinates': 67, 'no_geometry': 139, 'syntax_endpoints_screen': 1}

## 合肥 1号线三期
31条，事件 213;1793。开通无端点，原始轨段计12.379km两部件；运营方张洼—合肥火车站，承建方工程约4.53km。
按运营边界重建并核查车辆设施、双向是否混入，不挂载原始形状。
[来源](https://static.sse.com.cn/bond/bridge2/disclosure/announcement/c/202507/5cde01_20250730_H1KW.pdf#page=54) · [补充来源](https://www.crrcgc.cc/pz/2023-08/04/article_C0D3C8DED94D4DB5BA60D0063E210809.html)

## 南京 10号线东延
27条，事件 171;1845。同日同端点、同13.308km，两条来源记录。
事件去重保留两来源，补同线路双端坐标；不重复播放。
[来源](https://www.jiangsu.gov.cn/art/2025/12/20/art_31260_11694226.html) · [补充来源](https://qilinpark.nanjing.gov.cn/xwzx/202512/t20251222_5748356.html)

## 郑州 1号线一期
22条，事件 695。22条城市档案均无几何；首通记录也无端点。
先加入运营方历史西流湖—市体育中心端点，按20站逐一匹配现状线裁切。
[来源](https://www.zzmetro.com/article/index/id/667)

## 宁波 12号线宁象
20条，事件 312。当前参考几何60.666km，交通运输部披露工程全长61.45km，两头站坐标未验证。
保存0.784km偏差及工程口径，对照10站和站端后再验收。
[来源](https://www.mot.gov.cn/xinwen/tupianxinwen/202609/t20260923_4224766.html)

## 长沙 3号线及西环
19条，事件 1892;1893;1894。主线首通、西环开通和全线洞通事件均无几何。
主线山塘—广生与西环湘潭北—山塘分别建段，洞通和载客不可共用状态。
[来源](https://www.hunan.gov.cn/hnszf/zhbhd/202306/t20230629_29387186.html) · [补充来源](https://www.hunan.gov.cn/hnszf/szf/zfld/cf/hd1/202210/t20221015_29054905.html)

## 青岛 8号线南段
19条，事件 792。本批唯一单线形状和同线双端距离可粗检的记录。
只作当前参考候选，按青岛北站—五四广场南段，不把2020北段重复画入。
[来源](https://jtt.shandong.gov.cn/art/2026/9/22/art_12459_10334095.html) · [补充来源](https://jtt.shandong.gov.cn/art/2026/9/5/art_12459_10332795.html)

## 济南 6号线
18条，事件 552;553;554。分期预测记录无几何，多条同端点不同时间。
先分别查询实际载客与预测，预测未证不得写入历史启用轨道。
[来源](https://jtt.shandong.gov.cn/art/2026/9/30/art_12459_10334575.html)

## 苏州 5/6/7/8号线
18条，事件 1866;1867;1868;1869。4条已有独立首通档案但均无形状。
从官方站序逐条做端点匹配；不要借用苏州其他线路的唯一现状形状。
[来源](https://www.suzhou.gov.cn/szsrmzf/szyw/202409/8cc5eb002a214375aa5d87ccc6cc7bd2.shtml) · [补充来源](https://www.suzhou.gov.cn/678ktzt/gdjtgzdt/202407/cff057bec92345f1886867fe4b64b494.shtml)

## 福州 4号线后通段
17条，事件 631。半洲—凤凰池4.978km有参考形状但缺同线站端坐标。
核定首末站位置和2025-12-10开通边界，不能拿既有其他段代替。
[来源](https://www.fuzhou.gov.cn/zwgk/gzdt/rcyw/202512/t20251210_5255455.htm)

## 沈阳 1号线东延
16条，事件 528;529。开工与开通使用同一16.378km参考线；辽宁政府16.137km工程范围。
正确保留两种事件，按黎明广场既有站后区间至双马复核差值和边界。
[来源](https://www.ln.gov.cn/web/ywdt/tpxx/2025070208550648265/index.shtml)

另附首批北京18及武汉4的可运行负例，防止原始多部件累计或端点相合就被标成历史实测。
