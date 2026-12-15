# RailScope Next｜接口反查与数据补全需求 v1.0

**用途：** 给 Codex 的可执行交接。核对对象为 2026-12-15 20:13 左右的本机工作树（基线提交 `7aa1cac`，含当时未提交的专题底图等改动），以及全国 `china-osm-202609-v3` 数据包与当时的正式 `research.sqlite`。数字是该时刻的基线，不是后续批次的实时进度。方法是按界面调用对照 Tauri 命令、Rust 查询、导入器和本地数据只读统计；未启动桌面逐页点验或验证在线瓦片。

## 1. 接口地图：先分清三种数据层

| 界面 / 能力 | 代码入口或端点 | 实际数据层与含义 |
|---|---|---|
| 日期车次、车次详情、列车动画 | `research_data` → `status / runs / run / frame`；`src/research-data.ts`、`core/src/research.rs` | 研究库 `run/stop/station/corridor/leg/motion`。计划时刻、自动参考径路和实际运行是不同证据等级。 |
| 国铁车站时刻、从指定线路进入的时刻 | `research_data: station_day`（`id, day, offset, snapshot?, line_id?`）；`station-departures.tsx` | 普通站表按稳定站 ID 或 `station_map_alias`。带线路过滤时还要求实有参考径路，且站端的有向边与所选线路轨道集合匹配。单有停站表不保证线路页能列车。 |
| 线路详情与车站档案 | `research_data: line / station_evidence`；`line-dossier.tsx`、`workbench.tsx` | 线路资料靠 `line_entity` 接到快照稳定 ID；档案函数当前按同城市、制式、档案类型（必须等于线路名加“站点”）及同名关联。通用国铁站资料即使已入库，也可能读不出来。 |
| 建设历史与站名变迁 | `research_data: history / line`；`line_history`；`history-stations.ts`、`network-history.tsx` | `milestone` 记录事件，`section` 提供区段，`line_context` 是底图上下文，不能冒充历史线形。`station_history_event` 单独记录站开通、改名和关闭；它不是线路里程碑。 |
| 对象、站场、编辑和运行工作区 | `api.ts`、`operations-api.ts`；`catalog.rs`、`station_layout.rs`、`operations.rs` | 全国/区域 `canonical.sqlite` 保存基建，workspace 保存覆盖与计划版本。桌面 JSON/CSV/GTFS/ZIP 导入是工作区通道，不能假定会自动更新预编译研究库。站台、股道及联锁进路不是补一个站名就有。 |
| 新的离线专题底图 | `railscope-tile://…/theme/<name>`；`api.ts: thematicAsset`、`thematic-map.ts`、`Engine::thematic_asset` | `packs` 同级 `themes` 下的允许列表资源，单文件 ≤16 MiB；在线建筑、土地覆盖、水体变化、高程、夜光另管。这个是 Tauri 自定义协议，不是公网 REST API。 |

## 2. 确认的缺口与处理优先级

| 编号 / 优先级 | 目前缺什么 | 给 Codex 的执行要求 / 验收 |
|---|---|---|
| RS-01 / P0 | **完整有向拓扑和合法接续。** 12/03 正式 4,600/10,613；未绑 6,013，库内原因：拓扑不完整 3,753、未解决轨道转向 2,038、来源时刻冲突 186、站端轨道不连续 36。原因是现存标签，不等于 6,013 个独立坏区段。12/02 为 935/10,572，12/04 为 955/11,093。 | 先为 12/03 导出按影响车次去重排名的走廊断点。优先高复用的真实接轨、方向、站端锚点，再阶段性推广到两邻日。每个新绑定逐趟回放校验，列出实际新增；每批 500–1,000 是优化目标，不放宽校验。时刻冲突需来源复核，不靠改轨道解决。 |
| RS-02 / P0 | **身份跨层映射。** 3,248 个研究库时刻站中 40 个既无 `rail_id` 也无地图别名；名称重复有 20 组，不等于 20 个可自动合并的站。研究库 538 条城轨档案有 319 条关联地图实体，432 条国铁档案有 274 条关联。 | 输出 `站码 ↔ 时刻站 ID ↔ 快照站 ID`、`档案线路 ID ↔ 快照线路 ID`、`站—线路—站序/站端轨道` 对照。区分国铁与城轨、同名异站、车站聚合与不同站台；冲突保留候选。线路时刻同一站用“普通站表/指定线表”双查；无径路不应该被解读成无车，界面注明过滤条件和未知原因。 |
| RS-03 / P1 | **线路、站序与档案数据。** 城轨 203/538 条有任一站序，只有 145 条有被当前 UI 判为“现行”的行；国铁 0/432 条在研究库 `line_station` 有站序（不代表地图无站）。现有站序 4,477 行，1,844 行已有经纬度。线档案有结构化 profile：城轨 62/538、国铁 275/432。 | 交连续站序、主支线、起终点、制式、业主/运营方、状态、来源；速度/轨距/供电须区分设计值与运营值。有坐标给来源和 CRS，未知留空。不要拿某趟车停站表代替线路站序。地图点击与线路详情须用相同快照 ID 回读。 |
| RS-04 / P0 接口，P1 补数 | **21 条站详情已有 5 条被当前 SQL 规则挡掉。** 兰州西、北京朝阳、南京南、定西北、桂林西的档案类型为通用站型，不满足“线路名+站点”。另 16 条仅通过库表匹配条件，尚需逐页验收。 | 修改接法优先接受稳定站 ID＋来源，不要为过查询而把真实站型改成线路名；站-线多对多留联结表。旧资料以城市、制式和经验证的线路/站别名匹配，无法唯一才待审。给五站做验收，并测同名多城市、换乘站、未匹配站。 |
| RS-05 / P1 | **历史事件有记录、但不一定能播。** 城轨/国铁分别 1,031/875 条里程碑，其中 421/419 条满足“非预告＋有日期＋有状态＋区段有几何”的 SQL 播放门槛；这也不等于几何已全部逐条质量验收。正式研究库未建 `station_history_event`，接口此时返回空站史。 | 分交里程碑、区段映射、逐站开通/更名/关闭事件。优先补可核实的首批历史区段范围、方向与节点；区分史料线形和现状参考，不能播就只入时间轴。以一条分期线演示历史日期切换、同站更名、不显示未来站、空载/试乘不算正式开通。 |
| RS-06 / P1 | **新专题底图有三个菜单选项本机无文件。** `urban-1990.png`、`urban-2000.png`、`urban-2010.png` 缺，2020 和人口/流域/河道/方言/民族离线资产存在。河道文件约 15.77 MB（低于 16 MiB 限额）。 | 沿用 `pipelines/build_thematic_basemaps.py`，生成三个年份的同边界、同图例资产，核验配准、色标、来源、许可与体积。不允许把 2020 复制成年代替代。补前让菜单明确不可用；验收四年切换均能加载。不把在线层可用性写成已核实。 |
| RS-07 / P2 | **站场和运用能力的数据层独立。** 运行工作区支持可选 `platform_id, station_track_id, station_route_id, stop_edge_id, stop_offset_m`；公开的站台数量、站名、建筑图形不能替代这些 ID 及联锁证据。 | 先导出按站的“有物理边/有站台轮廓/有站台股道连接/已核验进路”清单；无可靠证据只做参考标识。本交接不启动此前暂停的 26 站站场图，城轨运行仍按项目规则只启用上海。 |

## 3. 指定交付格式：先导缺口，再交试导包

已有 `docs/railscope-data-request.md` 与桌面 `src/import-templates/README.md` 继续有效。本节是供程序排队的补充，不将拟议表冒充可直接导入的旧接口。

1. **`manifest.json`**（需求交付包，非桌面 ZIP 清单）：`schema_version, git_revision, worktree_dirty, snapshot_id, source_sha256, research_db_sha256, measured_at, counts_by_day, files[{name,role,rows,sha256}]`。读取数据库时用一致的只读快照再计算基线；更新后的统计应写新版本。
2. **`data_gap_queue.csv`**（UTF-8，建议一条待核查实体/连接一行）：
   ```csv
   issue_id,priority,consumer,scope_key,snapshot_id,service_date,record_key,missing_field,reason,impacted_runs,source_status,owner,acceptance,source_url,source_version,source_locator
   ```
   `scope_key` 可为 `from_station_id|to_station_id|direction`、线路/分期/站端等稳定键。按 `impacted_runs` 降序，同一车次的多缺口不可直接相加作为新增 KPI。数据确缺、已有未接、已接未实测、范围外分别标记。
3. **径路批次 `route_blockers.csv`**（建议补充表，不直接改库）：
   ```csv
   snapshot_id,service_date,profile,from_station_id,to_station_id,from_anchor_edge_id,to_anchor_edge_id,junction_node_id,line_id,direction,blocker,distinct_runs,source_url,source_version,source_locator,verification_status
   ```
   附受影响 `run_id` 的去重明细，再转现有径路检索与验证管线。实际运营日、到发/跨日字段沿用原 `train_calls.csv`，不能从周计划推断某日实际运行。
4. **线路与车站：** 沿用已有 `lines.csv, line_stations.csv, stations.csv` 及 `construction_events.csv` 格式。另交 `entity_crosswalk.csv`：`snapshot_id,mode,city,entity_kind,archive_id,canonical_id,timetable_station_id,station_code,alias,match_status,source_url,source_version,source_locator`，这是待审核对照，不能直接覆盖 OSM。
5. **逐站历史：** `station_history_events.csv` 已有导入分支，头为 `line_id,section_id,seq,date,date_precision,event_type,name,previous_name,source_url,source_date,source_locator`；事件枚举 `opening,rename,closure`，日期精度 `day,month,year`。必须引用唯一已入库 `line_id + section_id + seq`；保留资料真实精度，不为月/年填假日。为覆盖更广的车站范围时先审分期边界和历史站名映射。
6. **测试与入库：** 每类先给少量可回读样本；对照原始来源→数据行→稳定 ID→接口→页面。SQLite 分离候选库跑 `quick_check`、`foreign_key_check` 和原有覆盖保护；径路跑 `pipelines/verify_reference_recovery.py <canonical> <baseline> <candidate> --day=2026-12-03`，保留结果和范围。不要同时写正式库，不要覆盖活跃工作区和用户 override，不修改原始 OSM。把一趟含跨日、一个同名异站、一个带线路过滤的车站、一条有站史的分期线、三个欠缺年份列入验收样例。

**建议开工顺序：** 先让 Codex 修五个已有国铁档案的读出并吐出三层 ID 对照，同时跑 12/03 高复用断点排名；然后按排名补真实接轨，平行补现行国铁站序和站史。专题图三期是独立的小任务，不必阻塞铁路数据。先看这几项通过使用界面回读，再增加大规模采集。
