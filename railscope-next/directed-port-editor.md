# 国铁通道：有向端口编辑与诊断

## 如何使用

国铁运行 → 车次详情 → 通道。展开一行的「有向端口编排」，在左侧地图选实际轨道的起端、终端或有方向的股道；也可搜索带真实轨道连接的站场、线路所、道岔节点。每个中间控制点可以限定去下一点的线路或股道方向，插入/删除后其余端点不变。区间内的轨道定位点只约束已经存在的同一轨道，不能利用邻轨、交叉投影或相近坐标创建连接。客运营业站时刻不动，线路所不是乘降站。

预览报告物理连接、图包方向限制、本车实际运营证据与整趟验证四个层次。允许选择正常规则下的候选；方向或类别冲突可在地图以红色定位，附实际 OSM 来源，**不返回可应用序列**。可以另存未审批的基础设施证据草稿，不会更改轨图。局部草稿允许带未解决行保留；预览、发布、回放与撤销复用原工作台及版本化 workspace，默认本车本运营日。没有整趟时钟、源停车锚及乘降证据不发布。

## 技术边界

- 路径搜索使用「控制点序号、真实节点、来向边/方向」，在同一 DAG 风格的连续走行探索中同时核对后续控制点，不按两个车站之间的最短线强接。仅遍历轨道共同节点，通过已有方向、同源/有记录的道岔连接与转角约束；菱形交叉不假定转接。搜索最多 6,000 状态、160 km，最多展示三个候选，未声称全枚举。反事实不进入运营验证或持久化路径。
- 数据入口：Tauri national_repair → core Ports（只读激活图）或 Local（按 run/day 与图包摘要编辑个人 workspace）。候选写入前服务端重验必经端口、方向、每段选线及持久版本；保存并不改变原始计划。NationalCorridorApply 走既有校验、人工应用和撤销。没有发明第二套正式数据库。
- 当前是逐行手动诊断和通用图约束，尚未对全国车次重新计算所有咽喉卡点，也未自动给 G7314 指定当日停车道或反向运营许可。右栏原有全程诊断清单保留；局部面板支持验清其上游原因。复杂真实折返及无法无损转换的剪裁旧径路继续保守阻断发布。

## 安全复验

运行 core 单测及 opt-in 真实 G7314 测试；后者使用原数据库只读连接：

    cargo test --offline --manifest-path crates/core/Cargo.toml --lib
    $env:RS_PORT_TEST_DATA='D:\RailScope\data\processed\railscope-next'
    $env:RS_PORT_TEST_CANONICAL=Join-Path $env:RS_PORT_TEST_DATA 'packs\china-osm-202609-v3\canonical.sqlite'
    cargo test --offline --manifest-path crates/core/Cargo.toml --lib live_ -- --ignored --nocapture
    cd apps/desktop
    npm run build

真实桌面验收用独立测试 profile 和 localhost WebView2 端口，已有测试驱动 tests/port-editor-native-smoke.mjs；不复制正式数据库，仅导入小份端口测试草稿。正式启动仍是 Start-RailScope.cmd → railscope-next/Start-RailScope.ps1 → 原正式可执行文件，未改写。
