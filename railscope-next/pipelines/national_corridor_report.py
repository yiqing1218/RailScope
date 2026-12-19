"""Summarize the shared-corridor receipts, retaining every failed pattern and gap."""
import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path


def records(path):
    if not path.is_file():
        return []
    with path.open(encoding='utf-8') as stream:
        return [json.loads(line) for line in stream if line.strip()]


def report(folder):
    manifest = records(folder / 'manifest.jsonl')
    cases = records(folder / 'cases.jsonl')
    replay = records(folder / 'replay-cases.jsonl')
    native = records(folder / 'native' / 'native-cases.jsonl')
    expected = {item['pattern']: item for item in manifest}
    received = {item['pattern']: item for item in cases}
    if len(received) != len(cases) or not set(received) <= set(expected):
        raise ValueError('Duplicate or unknown receipt')
    cohorts = defaultdict(Counter)
    reasons = Counter()
    columns = ['pattern', 'day', 'run', 'code', 'cohort', 'check', 'row', 'slot', 'from', 'to', 'line', 'reason', 'edge']
    with (folder / 'exceptions.csv').open('w', encoding='utf-8-sig', newline='') as out:
        writer = csv.DictWriter(out, fieldnames=columns, extrasaction='ignore')
        writer.writeheader()
        for key, item in expected.items():
            result = received.get(key)
            if result is None:
                writer.writerow({**item, 'cohort': 'formal' if item['formal'] else 'unclassified', 'check': 'not_generated', 'reason': '尚未生成验收结果'})
                continue
            group = result['cohort']
            stats = cohorts[group]
            stats['checked'] += 1
            structure_ok = result.get('structure_ok', result['projection_ok'])
            stats['structure_pass'] += bool(structure_ok)
            stats['structure_fail'] += not structure_ok
            stats['strict_projection_pass'] += bool(result['projection_ok'])
            stats['strict_projection_fail'] += not result['projection_ok']
            stats['legacy_policy_clips'] += result.get('legacy_policy_clips', 0)
            stats['fully_resolved'] += bool(result['fully_resolved'])
            stats['unresolved'] += not result['fully_resolved']
            stats['unnamed_transfers'] += result.get('unnamed_transfers', 0)
            stats['gaps'] += len(result.get('gaps', []))
            for check, details in [('gap', result.get('gaps', [])), ('failure', result.get('failures', []))]:
                for detail in details:
                    reasons[(check, detail['reason'])] += 1
                    writer.writerow({**result, **detail, 'check': check})
            if result.get('error'):
                reasons[('error', result['error'])] += 1
                writer.writerow({**result, 'check': 'error', 'reason': result['error']})
            if result.get('unnamed_transfers'):
                writer.writerow({**result, 'check': 'location_pending', 'reason': f"{result['unnamed_transfers']} 处换线位置待核，查该运行实例接轨详情"})
        for result in replay:
            for issue in result['issues']:
                reasons[('replay', issue['reason'])] += 1
                writer.writerow({**result, **issue, 'cohort':'formal' if result['formal'] else 'unbound', 'check':'replay'})
    native_stats = defaultdict(Counter)
    feature_counts = Counter()
    for item in native:
        stats = native_stats['formal' if item['formal'] else 'incomplete']
        stats['checked'] += 1
        stats['passed'] += bool(item['pass'])
        for key, value in item.get('phases', {}).items():
            if value:
                feature_counts[key] += 1
    summary = dict(total=len(expected), generated=len(received), not_generated=len(expected)-len(received),
                   cohorts=dict(cohorts), failure_reasons=[dict(check=c, reason=r, count=n) for (c,r),n in reasons.most_common()],
                   replay=dict(checked=len(replay),passed=sum(r['pass'] for r in replay),failed=sum(not r['pass'] for r in replay)),
                   native=dict(native_stats), native_features=feature_counts)
    (folder / 'summary.json').write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding='utf-8')
    table = ['| 类别 | 已生成 | 结构通过 | 结构失败 | 行级证据无待核 | 仍待核/失败 |',
             '| --- | ---: | ---: | ---: | ---: | ---: |']
    names = {'formal': '已有整程参考', 'partial': '有独立局部轨迹', 'no_evidence': '没有已采用的核验轨迹', 'unknown': '生成报错'}
    for key, counts in sorted(cohorts.items()):
        table.append(f"| {names.get(key,key)} | {counts['checked']:,} | {counts['structure_pass']:,} | {counts['structure_fail']:,} | {counts['fully_resolved']:,} | {counts['unresolved']:,} |")
    lines = ['# 国铁通道统一编辑器验收', '', f"冻结方案 {len(expected):,} 套，已生成 {len(received):,} 套，未生成 {len(expected)-len(received):,} 套。", '', *table, '',
             '结构通过指本次投影保存原有有向裁片、时刻表和缺口记录，并通过主表端点与明细检查。行级证据全部通过还要求没有未确认线路、局部缺口或地点待核。局部主表通过不能代替乘降或实际调度证据，收进详情的引线身份仍须单独核验。', '',
             f"已有正式参考中，当前图包方向或轨道用途核查产生 {cohorts['formal']['legacy_policy_clips']:,} 个轨段例外。即使界面结构检查通过，这些例外也保留在证据失败清单中。", '',
             '## 原径路与回放数据', '',
             f"已检查 {len(replay):,} / {len(expected):,} 套方案的逐站时刻、引用的运动区间、轨段序列、插值所需几何及时间桶。通过 {sum(r['pass'] for r in replay):,} 套，异常 {sum(not r['pass'] for r in replay):,} 套。", '',
             '## 原生编辑器抽样', '',
             f"已执行 {len(native)} / 120 套。",
             f"已有整程 {native_stats['formal']['passed']} / {native_stats['formal']['checked']} 通过，未通 {native_stats['incomplete']['passed']} / {native_stats['incomplete']['checked']} 通过。", '',
             '| 功能 | 已完成或有可验证候选的次数 |', '| --- | ---: |']
    lines.extend(f'| {key} | {n} |' for key,n in feature_counts.items())
    lines += ['', '## 证据和例外', '', '- `cases.jsonl` 每套方案独立回执。', '- `replay-cases.jsonl` 保存每套方案对运行及回放数据的只读核查。', '- `exceptions.csv` 保留每个待核区段、结构失败及未执行项。', '- 样例 JSON 为正式接口的原始返回。', '- `native/native-cases.jsonl` 保留实际桌面操作回执。', '', '## 主要例外', '']
    lines.extend(f'- {check} · {reason} · {count:,} 项' for (check,reason),count in reasons.most_common(15))
    (folder / 'report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
    print(json.dumps(summary,ensure_ascii=False,default=dict))


if __name__ == '__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('folder', type=Path)
    report(parser.parse_args().folder)
