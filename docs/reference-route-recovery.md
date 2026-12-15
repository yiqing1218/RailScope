# 国铁连续参考径路恢复

先复制运行档案，在相同的全国物理快照上按运营日试跑。不改原始时刻数据，不补猜测的铁路连接。

```powershell
$pack = 'data/processed/railscope-next/packs/china-osm-202609-v3/canonical.sqlite'
$baseline = 'data/processed/railscope-next/research/research.sqlite'
$candidate = 'data/processed/railscope-next/research/evidence-candidate.sqlite'
python railscope-next/pipelines/recover_reference_routes.py $pack $baseline data/catalog/collection_evidence $candidate --day 2026-12-03 --search-budget 60 --priority-budget 160
python railscope-next/pipelines/verify_reference_recovery.py $pack $baseline $candidate --day 2026-12-03
```

- 先以服务日、车次、相邻停站和累计到发秒数对应采集记录；候选线路只决定哪些缺口可重搜，不作为新的物理边或真实调度依据。
- 在已有区间的多个候选锚点之间找全程连续组合。只有按序覆盖全部停站、方向和转向均允许、到发时间有效、每个区间有可播放几何的车次，才新增完整参考径路。不会跳过中间站或把跨海轮渡当铁路边。
- 报告将“复用已生成区间”和“根据证据重新搜索”分开；本流程没有更改真实线路断面、站场、调度进路或运行图来源。可用径路是地图仿真参考，不代表历史实绩。
- 校验脚本逐趟比对新增车次的停站、边片段、站点锚定、跨日秒数与十分钟播放索引；保留原有效绑定。独立副本验收后才可替换桌面的运行档案，先保留原文件备份。

排序按仅缺一组可能受益的车次优先，再按总受影响车次。统计是搜索优先级，不是可播放结果。只有验收脚本核对了整趟停站、转向和播放区间，才计为新增。后续一轮若沿用已有恢复表，验收只检查本轮新增，同时核对既有绑定不变。

第三轮可选 --priority-mode chain --priority-budget 260 --search-budget 0：只在已编轨道区段上搜索中间锚点，不将经过站加入停站，不改变既有车次。默认仍用 graph。

第四轮可选 --priority-mode endpoint --priority-budget 420 --search-budget 0；只能复用物理图确认允许的有向边，检查全程转向和车类轨道适配。反向区段仅提供候选，不能直接逆用。
