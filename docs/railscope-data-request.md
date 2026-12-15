# 给噜噜的 RailScope 数据补全任务

请先看随附的建设分期缺口表和国铁相邻停站候选表，优先处理重复影响多条车次的区段，再补单条线路。每条记录交付原始来源、资料日期和能定位到的页码、表名或段落。先交每类约 10 条供试导入，保存为 UTF-8 CSV。日期仅精确到年或月时保留原精度，查不到的字段留空。

## 国铁计划和径路

- 时刻表可核对铁路 12306 的车站车次查询和铁路局调图公告。记录实际运营日期范围和到发时刻，跨日给出日偏移。链接 [铁路 12306 车站车次查询](https://kyfw.12306.cn/otn/czxx/init/)。
- 径路优先查公开铁路线路资料、接轨示意、工程环评线路图，以及运营方或主管部门公布的经由线名和接轨站。尤其关注相邻停站之间用了哪条正线、中途在哪个站或线路所换线、是否明确折返、线路在该日期是否已运营。经停站表和实际经由分别交付。有多个可能走向时逐个保留线索并标注不确定。
- `train_calls.csv` 列为 `service_date,train_code,seq,station_name,station_code,arrival,departure,arrival_day_offset,departure_day_offset,source_url,source_date,source_locator`。
- `rail_route_evidence.csv` 列为 `train_code,valid_from,valid_to,seq,from_station,via_line,to_station,junction_name,requires_reversal,source_url,source_date,source_locator,notes`。

## 现行线路和沿线车站

- 城轨优先查各城市运营方的最新版线网图和线路页，确认线路全称、运营状态、标志色、主支线、交路方向、连续站序和换乘。交通运输部运营速报适合核对各城市的覆盖范围。国铁优先查线路开通公告和公开项目材料，记录物理线路沿线站和线路所。车次经停站放进车次文件。
- `lines.csv` 列为 `system,city,line_name,line_code,aliases,operator,status,color_hex,origin,destination,length_km,design_speed_kmh,gauge_mm,electrification,source_url,source_date,source_locator`。
- `line_stations.csv` 列为 `system,city,line_name,branch,direction,seq,station_name,station_code,former_name,interchange_lines,longitude,latitude,coordinate_system,source_url,source_date,source_locator`。
- `stations.csv` 列为 `system,city,station_name,station_code,former_names,operator,opened_on,station_type,levels,platform_count,track_count,accessibility,source_url,source_date,source_locator`。同名车站另给区县、坐标或站码。
- 参考 [交通运输部运营数据入口](https://www.mot.gov.cn/shuju/) 和 [申通地铁提供的上海线网图](https://tjj.sh.gov.cn/assets2021/img/shgl2025.pdf#page=29)。

## 城轨建设和开通历史

- 先查运营方、轨道公司和市交通委的开工、工程进展、初期运营公告。以具体线路分期为单位，记录两端站名和该阶段包含的站。开工、轨通、载客试运营、正式开通、甩站补开分别记一行。预测日期标为预计。缺区段边界时保留有日期的文字节点。
- `construction_events.csv` 列为 `system,city,line_name,phase,branch,from_station,to_station,station_names_in_order,event_type,date,date_precision,forecast,source_url,source_date,source_locator`。另有可复用的公开区段几何时，可按同一分期名称附 GeoJSON，并说明坐标系和来源。
- 格式参考 [北京三条地铁线段开通公告](https://www.beijing.gov.cn/fuwu/bmfw/sy/jrts/202512/t20251228_4370880.html) 和 [上海 18 号线二期长轨贯通公告](https://www.shanghai.gov.cn/nw4411/20250419/9234a0371e4e4c4fa622c2943ea4abb1.html)。
