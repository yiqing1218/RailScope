# RailScope 六步单车次核验工具

正式入口：`tools\Run-RailScope-SingleCase.cmd`。工具只读取轨道、时刻和已核验参考径路，在指定输出目录写候选、六步日志和原生核验结论，不直接写正式库。

- `--case-file CASE.json --out OUT`：按指定运营日与实例号开始整趟核验。
- `--baseline BASELINE --inventory INVENTORY.json --out OUT`：保留已有结果，在待核区间和站内衔接继续搜索。
- `--reverse-call 站名`：将已知或有依据的站内换端作为候选；双向搜索必须会合于同一股道、同一停车位置，来去方向相反且有停站时间。相邻区间与整趟仍由原生验证器独立核验。
- 先根据停站顺序、时分和站线归属生成线路候选。同线先复用已核验路径，待核时只沿对应线路正线和已知站端接入；只有换线或站线归属未明才展开寻径。用 `--line-plan-only` 可单独查看这一步。
- 正线优先；正线未通过，仍可测试有证据的联络线、侧线和渡线。不同股道、普通区间折转或缺失道岔证据不能靠换端规则放行。
- 相似正式径路只提供轨道与停靠候选，不复制时刻，不新增参考车的停站。原已核验通过的结果不得退步。

## 验证器源码与重建

`native-verify-7118e5d/railscope-next` 收录相对本仓库提交 `7118e5d` 的验证器源码差异和独立 Cargo 工作区锁。新环境中从该提交导出原有 `railscope-next/crates/core` 源码到临时目录，只填补本目录中缺少的文件，不覆盖这里的源码差异；再用原生 Windows Rust MSVC 工具链，从 `native-verify-7118e5d/railscope-next/Cargo.toml` 执行 `cargo build --locked -p railscope-next-core --example single_case_verify_mainline`，把 Cargo target 指向 `native-verify-7118e5d/target`。本地数据包、时刻库和生成的 exe、日志与整车数据不入 Git。

测试：在 `tools/single-case-lab` 运行 `py -3 -m unittest test_station_joint_turn test_similar_route_donor test_single_case_track_policy test_frontier test_repair_existing`。
