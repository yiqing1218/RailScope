# RailScope 启动说明

- 日常只双击根目录 `Start-RailScope.cmd`，默认启动最新正式版（2026年12月增量兼容版）。
- `Start-RailScope.cmd --verify` 只校验版本与图包，不打开窗口。
- 需要回到9月原图，先关闭现有软件，再运行 `launchers\Start-RailScope-September.cmd`。
- `launchers` 内保留旧入口、测试版、MCP与版本选择器，日常无需打开；测试使用独立配置，不写正式库。
- `RailScope-Formal-Release.json` 是正式发行配置而非启动入口。不要手动修改。
- `launchers\archive` 保存本轮整理前的入口和说明，便于回退。