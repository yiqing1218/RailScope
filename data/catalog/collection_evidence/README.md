# RailScope 补数证据目录

合并 R01–R07，把各批汇总数据直接留在项目内。主表沿用项目《数据补全任务》的 CSV 字段；各批补充来源、差异表保留在 batch_notes/。manifest.json 记录口径、数量及分批校验值。

- train_calls.csv 是指定日期计划停站表，不是实况。station_code 是 GTFS stop_id，不是 RailScope 内部 ID。相邻查询从原缺口第 95 条续跑。
- rail_route_evidence.csv 是公开线路证据和候选经由，不可当正式 Corridor 或 TrainRun 径路。未确认的换线、折返、有效期留空。
- 城轨 line_stations.csv 是公开站序或运营交路快照。分支、贯通、环线边界按原附注理解；不等于轨道拓扑，不把同名换乘站强行合并。
- construction_events.csv 同时有施工、调试、载客开通、补开和状态核验。仅在逐条核实事件类别、有效区段和稳定 ID 后，才可触发对应动画。月精度不猜成某日。
- 本目录是已验 CSV 证据层，不覆盖现有 GIS、SQLite、项目设置或运行契约。现有历史编译器读取不同结构的历史 ZIP，不可把这些 CSV 冒充原包直接载入。
