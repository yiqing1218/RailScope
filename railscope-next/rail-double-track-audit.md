# 国铁双线物理轨道核查（2026-12-20）

图包：`china-osm-202609-v3`，OSM 原始文件 SHA-256 前缀 `69798a56`。本轮抽查吉珲及 3 条双线客专；这不是全国逐段审计。下表的“已收录轨段里程”是线路关系中**去重后的物理 edge** 长度之和，不是路线长度，也不能单独证明两股轨道全程平行。原始 OSM、正式 Corridor 和 TrainRun 均未修改。

复核 SQL（把 `?` 绑定为对应的 RailScope 线路 ID）：

```sql
SELECT count(*), round(sum(meters)/1000, 1)
FROM edge
WHERE id IN (SELECT member_id FROM line_member WHERE line_id = ?);
```

| 线路 | 公开正线长度 | 双线参考里程 | 图包已收录轨段里程 | 核查结果 |
| --- | ---: | ---: | ---: | --- |
| 吉珲客运专线 | 360.986 km | 721.972 km | 443.1 km | 地图物理轨道明显不足；另有 3 条可按同名、同原始 ref 补入线路显示的既有轨段，约 4 km |
| 合福高速线 | 810.4 km | 1,620.8 km | 1,170.5 km | 同类疑似缺口，须逐段核对实际第二股轨道及站场范围 |
| 徐盐客专线 | 313.7 km | 627.4 km | 625.4 km | 本轮未发现同等量级的缺口 |
| 牡佳客专线 | 367.19 km | 734.38 km | 744.8 km | 本轮未发现同等量级的缺口；站场轨段可使合计超过参考值 |

公开长度和双线依据：[吉珲客专设计单位](https://www.cec-cn.com.cn/tabid/64/InfoID/512/Default.aspx)、[合福铁路总体设计](https://www.nra.gov.cn/ztzl/hd/cxdh/cxcg/yzgc/kcsj/201706/t20170630_146802.shtml)及[双线说明](https://www.crsc.com.cn/news/tsi_3447_7366_11923.html)、[徐盐客专资料](https://www.cnhubei.com/pcmedia/detail?id=650754)、[牡佳客专里程](https://tljsb.joyhua.cn/tljsb/20170927/html/content_20170927002003.htm)；牡佳双线标记来自图包中该线路的 OSM 关系标签 `tracks=2`。

吉珲图包中标有原始 `ref=3020` 的物理轨段仅约 672 km，其中标有 `alt_name=吉珲客运专线` 的约 447 km。2026-12-20 从 [OSM 当前吉珲关系](https://www.openstreetmap.org/relation/8399168)取得的完整原始对象含 655 条 Way；其中 173 条不在图包的同别名 Way 集合中，几何累计约 123.3 km。原始响应保存在 `workspaces/rail-double-track-source-20261220/jihun-current-relation.osm`，未纳入 Git。新增对象尚未拆分、验证端点接续或导入为 RailScope `NetworkEdge`，且即便全部采用，总物理里程仍明显低于设计双线的参考里程。

因此当前图包和这份较新的 OSM 关系仍不足以建立完整第二股可索引轨道。补全需要可追溯的剩余轨道几何、端点和方向，再构建新快照并迁移旧引用；不能平移现有曲线作为真实轨道。已做的 3 条漏归属轨段仅影响线路显示，不等于补全第二股。
