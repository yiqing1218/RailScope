# 未绑定车次：区段编排底稿

正式径路、个人覆盖、回放数据的判断不变。未绑定车次的双列表独立读取每段，不再因全程有一处失败就压成一行。地图上的真实有向轨段按原始线路归组；无法确认的线路或未通过的进出接轨分别保留为待修行。标红并非断轨结论，详情区分缺少候选、缺资料、方向冲突和时刻。表格所有普通行均可编辑，首末站身份固定但起终端口与线路仍能选择。

外部局部核验结果可写入研究库同目录的 `partial-corridor-v1.sqlite`；隔离测试用 `RAILSCOPE_NEXT_PARTIAL` 指定其他文件。SQLite 文件可去重存储几何；对外只需：

- `partial_meta(scope TEXT PRIMARY KEY)`，scope 为活动地图快照和 canonical.sqlite 摘要，以冒号分隔。
- `partial_interval(run, day, slot, origin, destination, clips, evidence)`，可为表或视图。slot 从 0 对应本次运行的相邻时刻停站；origin/destination 为原时刻表站 ID。clips 为 `[[edge, forward, from_fraction, to_fraction], ...]` JSON 数组，edge 是当前图包稳定 ID，坐标近邻不得补连接。evidence 为简短文字或包含状态、源车次、时限与局部核验信息的 JSON。
- 缺失记录不等于不存在实际径路。有明确约束而泛化候选已知不适用时，可写 `clips=[]` 与 `{"status":"blocked","reason":"具体限制"}`；只禁止该时刻区间的自动回填，红行仍可编辑。读取先检地图、日期、运行实例、停站序及起终站，再复核当前图方向、轨道政策、相接方式及时间预算。过期或不匹配记录不能落到表格，不改变回放。现场股道和全程通过必须另外证实。

库内整趟、区段参考和草稿的语义独立。草稿走既有接口，审计结果更新不会静默套用旧行序；旧草稿保留。


## 接轨点名称

显示顺序是经图源明确归属的站/线路所、运营计划区间自身锚点、有证据的线路位置（不建立归属）、实际运营计划或径路顺序中的上下游范围。无法归属时只显示“甲—乙区间 · 接轨位置待核”；它不构成坐标接线或站点 ID 绑定。同一具名线之间的小段未命名轨迹，只有在当前图有向物理接续通过、长度和轨段数均受限、无冲突/权属/明确编辑标记且不存在竞争线时，才收进相邻的显示行；原有裁片、端口和诊断仍保留。

可选的 `junction-names-v1.sqlite` 位于研究库同目录（测试可用 `RAILSCOPE_NEXT_JUNCTION_NAMES`）。 `junction_meta(scope)` 必须与当前地图精确一致。 `junction_name(node,in_edge,in_forward,out_edge,out_forward,place_id,relation,evidence)` 记录确证所有权；只接受真实共享节点、准确来/去轨和方向、活跃的规范站所对象。 `junction_context(node,in_edge,in_forward,out_edge,out_forward,label,evidence)` 支持可证实的线路位置而不声明站所归属，不设置 place_id。


主表只编排线路和站所/区段，不将已通过的同线渡线、侧线或连接片段当作新线路。接轨详情可展开原始有向节点、轨段和 OSM 来源；独立核验范围仍保持。无明确归属或操作人更换前后线路时，只在选定站场/节点范围内重新查找候选，未确定的项不套用至正式回放。


统一投影提供 `presentation_proof`，比较折叠前后的轨段、行进方向、裁剪比例、顺序及红行；不一致时保留原数据，并把回退标为验收不通过。全国抽检须先冻结活动地图、研究时刻库、两个证据库和最终程序。之后只读运行 `apps/desktop/tests/national-junction-sample-native.mjs`，使用独立锁定的 80/40 清单逐条读取、核对全部接轨明细，并保留所有失败，不重抽、不自动改动。
