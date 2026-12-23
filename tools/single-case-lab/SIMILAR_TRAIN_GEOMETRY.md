# 相似车次径路候选（六步法辅助）

适用于已核验相同完整停站序列、但本车另有缺失日期的情况。只提取已正式通过的其他车次有向物理轨道；不复制旧时刻，不自动发布，不改底图。

1. 六步法宏观线路判定后运行：

    py -3 similar_train_geometry.py discover --codes C659 C678 --out C:\Temp\similar-plan.json

   也支持 --codes-json 指向包含 codes 的名单；--exclude-reviewed 指向已有候选目录，排除已核验的相同几何。
2. 按真实缺失日期、GTFS身份、当前运营期、绝对时刻签名与全站序形成候选。供体必须为不同车次、正式自动参考；模拟、历史覆盖或已绑定目标排除。
3. 在当前正式底图和原生工具下独立验证：

    py -3 similar_train_geometry.py verify --plan C:\Temp\similar-plan.json --out C:\Temp\similar-verified --limit 10

   底图/原生程序哈希不符、计划过时、源几何变更、时刻变更、轨道有效期不符均拒绝。每案至少有2 GiB可用内存才开始计算。
4. ready-for-macro-review.json 不是正式径路。继续按六步法核对实际线路、主线、站内衔接、方向、轨道用途及公开/原始物理证据，禁止把单纯可搜索到的货线/动车所绕行当成实际客运。
5. 仅在整趟真实核验与宏观审查通过后，从统一发布工具新增准确缺日。先原生锚点后同签名复用，不跨调图强复制，不修改任何已有轨道和时刻。

当前正式入口 Run-RailScope-SingleCase.cmd 完整保留；此文件是前置候选辅助，不替代六步法。