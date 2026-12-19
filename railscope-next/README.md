# RailScope Next

RailScope Next 是独立的 Windows 交通 GIS 工作台，使用 Tauri 2、Rust、React 和 MapLibre。低缩放地图读取本机 PMTiles，高缩放可按视野从只读 SQLite 生成源几何瓦片。目录、原始 OSM、线路编辑、日期车次、运行图和仿真均可离线使用。

## 启动

Windows x64 用户可从 [GitHub Releases](https://github.com/yiqing1218/RailScope/releases/latest) 下载安装包。安装后从开始菜单打开 RailScope Next，首次启动可直接进入随附的上海离线地图。顶栏地球图标切换中文与 English，问号打开使用指南。

For Windows x64, download the installer from [GitHub Releases](https://github.com/yiqing1218/RailScope/releases/latest) and launch RailScope Next from the Start menu. The Shanghai offline map is included. Use the globe menu to switch languages and the question mark to reopen Quick start.

仓库中可双击 `Start-RailScope.cmd`。脚本优先使用与当前源码版本一致的 release 构建，其次检查 debug 构建。缺少匹配版本时，请按下面的命令构建。启动脚本默认读取 `data/processed/railscope-next/packs` 中的本机数据包。

从源码构建需要 Node.js 22.12+、Rust stable MSVC、Microsoft C++ Build Tools 和 WebView2。在仓库根目录运行以下命令。[Tauri Windows 构建环境](https://v2.tauri.app/start/prerequisites/)

```powershell
Set-Location railscope-next/apps/desktop
npm.cmd ci
npm.cmd run tauri -- build --no-bundle
```

要构建普通 NSIS 安装包，将最后一条命令改为 `npm.cmd run tauri -- build`。发布随附上海数据的安装包时，先将发行页的上海数据 ZIP 解压到 `data/processed/railscope-next/packs`，保留里面的 `shanghai-osm-202609-v4` 文件夹，然后运行 `npm.cmd run tauri -- build --config src-tauri/tauri.release.conf.json`。

安装新的本机快照时，在「数据 → 数据包 → 安装本地快照」输入包含 `manifest.json` 的文件夹路径。默认安装到 `%LOCALAPPDATA%\app.railscope.next\packs`，也可通过 `RAILSCOPE_NEXT_PACKS` 指定。随软件安装的上海资源可直接读取。已有工作区会保留上次使用的数据包。

## 专题底图

主图打开「底图 → 专题底图」。城市建筑、土地覆盖、水面变化、等高线和夜间灯光按视野读取在线瓦片。流域、人口密度、城市扩张、方言地点和民族构成读取 `packs` 同级的 `themes`，可离线使用。城市扩张可切换 1990、2000、2010 和 2020 年，民族构成可选择 2020 年人口普查中的民族。缩放到城市级可查看建筑，放大至 Z8 可看等高线。

在仓库根目录可从公开源重新生成离线专题资源。已有的源文件放在 `--sources` 指定的目录可复用。

```powershell
python -m pip install rasterio pyproj pyshp shapely pillow xlrd
python railscope-next/pipelines/build_thematic_basemaps.py `
  --sources data/processed/railscope-next/themes/staging `
  --out data/processed/railscope-next/themes --download
```

## 生成离线数据包

在仓库根目录运行。下面的命令使用现有上海 OSM PBF。Natural Earth 陆地多边形参数可省略。

```powershell
python -m pip install -r railscope-next/pipelines/requirements.txt
python railscope-next/pipelines/build_pack.py `
  data/raw/osm/shanghai-latest.osm.pbf data/processed/railscope-next/packs `
  --region 上海 --snapshot shanghai-osm-202609 --maxzoom 14 `
  --land data/processed/admin/natural_earth_10m_land.geojson
```

全国概览可用 `china-latest.osm.pbf`，以及 `--region 全国 --snapshot china-osm-202609 --maxzoom 8 --location-index disk`。数据包使用新的快照标识发布，支持小写英文字母、数字、点、短横线和下划线。

0.5.0 可继续读取已有全国与上海快照，也支持重新抽取铁路设施生成独立快照。新工作区默认加载发现的最新全国源包，已有工作区可在「数据」或顶部数据包菜单切换。下例用匹配旧包 SHA-256 的 PBF 生成新的上海快照。

```powershell
python railscope-next/pipelines/enrich_pack.py `
  data/processed/railscope-next/packs/shanghai-osm-202609-r3 `
  data/raw/osm/shanghai-latest.osm.pbf `
  data/processed/railscope-next/packs shanghai-osm-202609-v4
```

全国源补全的命令与回滚方法见[迁移说明](../docs/next-v3/migration.md)。

已有源数据包也可使用 `pipelines/complete_facilities.py <现有包目录> <原始 PBF> <新目录>` 补齐同一份 PBF 中的线路所、运营场站和信号机。脚本校验 PBF 的 SHA-256，将结果写入新目录，并保留原快照和所有现有对象的 ID。

每个数据包包括：

- `manifest.json` 记录源文件、坐标系、范围、分类计数和 SHA-256。
- `canonical.sqlite` 保留业务线路与设施的关系、具有方向的轨道与道路边、WGS84 WKB、OSM 来源、RTree 与 FTS5。
- `transport.pmtiles` 包含简化、裁切后的矢量瓦片。可视渲染 ID 通过只读快照解析为 RailScope UUID。

## 使用

从 **数据 → 导入与导出** 可以一次导出当前快照中的全部匹配资料，或导出地图上选中的单个对象。填写或修改 JSON 后可导回同一工作区。入口也提供 CSV、GTFS 时刻表和空白模板。[PDF 手册](apps/desktop/src/import-templates/RailScope-资料导入导出手册.pdf) · [Markdown 手册](apps/desktop/src/import-templates/README.md)

在 **地图 → 图层** 可分别显示国铁、地方铁路、城市轨道、辅助股道、站区和技术设施。归属以轨道制式、运营方、用途及明确的 OSM 关系为依据。用途、归属、生命周期分别保存和显示。证据不足的设施进入「归属待核验设施」。低缩放归档瓦片能显示线路生命周期，细分类使用离线源精度。国铁、城轨、地方铁路和高速公路各组内的 **规划线路** 与 **在建线路** 可分别开关。图层组合可保存为本机显示方案。

选中业务线路或具有单一线路身份的轨道时，开启该类别的站名后，沿线高亮同时显示真实站点圆圈和站名，整条线路概览也能看到站点。全国快照里缺少 OSM 线路成员关系的运营主轨可用相同线路编号及主名称匹配到唯一业务线，结果显示为自动参考并附快照和来源。存在多条候选时可从对象属性选择。运行通道仍使用明确的轨道边和拓扑验证。

地图顶部的 **边界出图** 可从快照选择行政区，或加载 WGS84 GeoJSON 多边形。导出 PNG 裁剪到边界，包含图名、比例尺、指北针和来源。

在 **视图 → 底图** 或 **设置 → 地图与底图** 切换底图。浅灰制图、彩色地理图、深色夜览和纯交通图均使用本地快照。在线底图按需加载，失败时自动显示本地底图，可在「视图」中重试。

| 在线底图 | 适用场景 | 来源 |
| --- | --- | --- |
| Sentinel‑2 卫星 | 区域和城市影像。2016 年合成，原生约 10 米，瓦片至 Z14 | [EOxCloudless](https://cloudless.eox.at/documentation/faq) |
| Blue Marble 全球影像 | 全国和跨区域概览，瓦片至 Z8 | [NASA Earthdata GIBS](https://nasa-gibs.github.io/gibs-api-docs/access-basics/) |
| 地形晕渲 | 查看山脊、山谷和线路走向，瓦片至 Z15 | [Mapzen Terrain Tiles / AWS Open Data](https://registry.opendata.aws/terrain-tiles/) |

卫星底图默认使用纯影像。也可选择铁路叠加，或恢复按图层叠加。道路、水系、建筑、行政区界和地名可分别控制。选择叠加方式会保留现有图层偏好。

从顶栏打开 **建设动画**，可组合播放上海地铁分期并导出视频。上海 v4 和全国 v3 收录上海地铁 1、3、5、7 号线的若干分期，全国 v3 还保留京沪高铁单线建设历史。阶段依据公开记录，区段参考当前轨道几何。分界落在物理边内部时仅裁切演示几何。其他线路可在资料导入流程中为 `profile.sections` 填入稳定 `edge_ids` 和 `events`。每个事件填写 `date`（YYYY-MM-DD）、`status`（`planned`、`construction`、`operating`、`disused` 或 `unknown`），可选填 `label`。同一区段可记录多个日期，已有 `opened_on` 自动生成开通事件。[建设动画操作说明](../docs/workbench.md#上海地铁建设动画) · [EOxCloudless 影像说明](https://cloudless.eox.at/documentation/faq)

在 **地图 → 图层 → 运行图层** 勾选 **共享通道** 可查看当前快照中已保存的通道。点击虚线可打开通道及其车次。**国家铁路 → 线路所、运营场站与道岔** 从区域尺度显示有名称的线路所和编组站，放大地图可查看更多设施。

- **地图**可按名称、拼音或 `osm:way:…` 搜索。分组控制底图文字、国铁、城轨、公路、通道和动态列车。地图的站名与业务线名可独立切换，车站详情可查看相关线路和 OSM 关系证据。
- **运行**按起点、接轨线路和沿线可达端点逐行编排共享通道。下一行继承上一行的终点，线路与端点候选自动加载，聚焦下拉框后可用滚轮切换。预览与保存仍校验完整有向路径。还提供时刻表、单车运行图、上海地铁双向交路图和仿真控制。CSV、JSON、GTFS 可从「车辆与交路」导入导出。
- **分析与诊断**可执行临时路径查询、检查场景资源风险和查看系统性能。
- **数据**可安装和切换快照、查看许可和来源、导入旧版计划及审校失败的引用。

目录、详情页、国铁通道编排及上海 7 号线和 G1 的本地运行验证见[地图与运行工作台](../docs/workbench.md)。

## 校验

```powershell
python -m unittest discover -s railscope-next/tests -p test_pipeline.py -v
cargo test --locked --manifest-path railscope-next/Cargo.toml -p railscope-next-core
```

Windows 桌面回归通过临时工作区和 WebView2 调试端口运行。详见[0.5.0 验收与旧通道迁移](../docs/next-v5/acceptance.md)及[工作台架构](../docs/next-v4/architecture.md)。OSM 数据来源和许可证在应用及清单中保留。[OpenStreetMap 署名与许可](https://www.openstreetmap.org/copyright)
