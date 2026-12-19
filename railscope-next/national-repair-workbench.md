# 国铁问题诊断与修复 · 独立测试版

## 启动与数据

在本机双击 `D:\RailScope\data\logs\audit\national-repair-workbench\Start-Repair-Test.cmd`。启动后直接打开问题诊断页。进入其他页面后，可以从「国铁运行」左栏标题下方的「问题诊断与修复」重新进入。也可在地图目录打开国铁线路详情，点「检查连通性」。

启动脚本使用独立 `profile`、`webview` 和可执行程序。计划库和全国拓扑包由后端只读打开。关闭测试版即可回到原来的桌面版。撤销运行覆盖使用「通道 → 预览与应用 → 撤销运行覆盖」。如需彻底清除测试版状态，关闭测试版后把启动脚本的 `RAILSCOPE_NEXT_PROFILE` 改为一个新的目录。

`RAILSCOPE_REPAIR_AUDIT` 指向同时包含 `shared-gaps.csv`、`run-results.csv`、`gap-evidence.jsonl`、`run-evidence.jsonl` 和 `summary.json` 的审计输出目录。列表基于实时时刻库。导入证据按运营日、运行实例 ID 和拓扑指纹对账。本机配置使用 2026-12-03 的 50 趟台账样本。其余待诊断实例也可查阅。复查只读取当前实例的现有区间和轨道端口。

## 操作范围

| 操作 | 当前处理方式 |
|---|---|
| 按共享缺口或运行实例查看、定位、逐站复查 | 已开放。待确认的缺轨只标点。线路视图按关系成员顺序展示正、反向结果，实际运营上下行待资料标定。 |
| 调整已知参考径路 | 使用现有通道编辑器，可保存区间方案。要应用到运行实例，须另有覆盖整趟的通道版本。预览、整趟验证、同日其他实例手动勾选、整批预检、应用和撤销写入独立覆盖层。 |
| 站点绑定、时刻冲突、方向或缺失接轨 | 证据草稿。拓扑草稿须引用当前快照两条现有运营轨道。草稿不改变回放。 |
| 精确分配进出股道、证实换向、自动替换中间区间并保留所有后续途经点 | 当前缺少完整编辑和校验。 |

合法参考径路可用于计划时刻回放。真实运行进路需独立的业务证据。当前测试把无可靠轨道绑定、缺证据换向、断接或时刻不合理的场景留在待核实。

## 本机复验

在工作树根目录运行：

```powershell
npm --prefix railscope-next/apps/desktop run build
cargo test --manifest-path railscope-next/Cargo.toml -p railscope-next-core --lib
$env:RAILSCOPE_REPAIR_DATA = 'D:\RailScope\data\processed\railscope-next'
$env:RAILSCOPE_REPAIR_AUDIT = 'D:\RailScope\data\logs\audit\rail-routes-20261203\sample'
cargo test --manifest-path railscope-next/Cargo.toml -p railscope-next-core --test repair_real -- --ignored --nocapture
```

本机安装的独立 Rust 工具链可通过 `D:\RailScope\data\logs\audit\national-repair-workbench\build-native.cmd` 构建测试程序。该脚本应从工作树根目录运行。

夹具验收覆盖跨日实例检查、整趟预检、混合批次整批拒绝、版本冲突检测、覆盖应用、地图回放投影和撤销。真实库结果为 12 月 3 日 10,613 趟计划、8,558 趟有库内参考径路、2,055 趟受影响，分为 2,003 问题组。12 月 4 日未沿用 12 月 3 日的审计证据。D2648 为负对照。长沙南 G6061 的局部复查可以找到接续候选，但它不能证明从前序车站一路可达。成都龙泉驿原始时刻表记录与成都西坐标重合。没有把样本里的候选记为新增已通过车次。
