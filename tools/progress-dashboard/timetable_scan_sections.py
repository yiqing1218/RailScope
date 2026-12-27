"""Render verified timetable and partial-coverage evidence into the single RailScope dashboard."""
from pathlib import Path
import csv,json,html,hashlib,collections,datetime,os
LABEL={
'exact_same_period_strict_candidate':'同运营期精确时刻强供体候选',
'same_trip_station_pattern_clock_changed':'同趟同站序，时刻有变',
'same_trip_station_pattern_cross_period':'同趟同站序，跨运营期',
'same_code_new_trip_same_station_pattern':'同车号新trip，同站序',
'same_code_station_pattern_cross_period':'同车号同站序，跨期',
'station_pattern_changed_or_no_same_sequence':'停站序列变化，需重搜',
'exact_schedule_reference_but_not_strict_current_source':'同签名但正式供体证据不足',
'no_strict_source_in_same_code':'本车号无严格供体',
'clock_conflict_remaining_or_missing_clock':'剩余时刻矛盾或缺时刻',
'header_terminal_semantics_requires_review':'首末时刻header语义待核',
'simulation_bound_reference_requires_separate_review':'模拟引用需独立重评',
'existing_recovery_evidence_requires_review':'既有恢复记录待核',
'complex_identity_requires_manual_review':'复杂车号身份待复核',
'same_exact_schedule_conflicting_formal_corridors':'同一时刻正式径路冲突'}
ORDER=list(LABEL); NATIVE_LABEL={'signed_status_or_direction_rejected':'轨道方向/状态不符','strict_track_role_rejected':'严格轨道角色不符','dated_running_bound_rejected':'最短运行耗时超过表定','repeated_track_in_leg':'区间重复轨道','both_pass':'原生通过，仍未正式放行'}
def esc(x):return html.escape(str(x),quote=True)
def num(x):return f'{int(x):,}'
def load(path):return json.loads(path.read_bytes())
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def a(ref,label):return f'<a href="{esc(ref)}" target="_blank" rel="noopener">{esc(label)}</a>'
def table(cols,rows,id=''):
 return '<div class="scroll"><table'+ (f' id="{esc(id)}"' if id else '') +'><thead><tr>'+''.join('<th>'+esc(c)+'</th>' for c in cols)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+esc(c)+'</td>' for c in row)+'</tr>' for row in rows)+'</tbody></table></div>'
def card(label,val,sub,color=''):
 return f'<div class="card"><div class="label">{esc(label)}</div><div class="num {color}">{esc(val)}</div><div class="sub">{esc(sub)}</div></div>'
def record_link(root,p,label):
 try:ref=os.path.relpath(p,root).replace('\\','/')
 except ValueError:ref=p.as_uri()
 return a(ref,label)
CSS='''
.scan-note{padding:12px 16px;background:#f3f7fa;border-left:4px solid #456d91;border-radius:6px;margin:12px 0}.scan-warn{border-color:#d69629;background:#fff9ed}.scan-badges{display:flex;flex-wrap:wrap;gap:6px}.scan-chip{font-size:12px;color:#284b69;background:#e8eff7;border:1px solid #d9e4ed;border-radius:5px;padding:2px 7px;white-space:nowrap}.scan-chip b{color:#163b5c}.scan-detail{margin-top:5px}.scan-detail summary{font-size:13px;font-weight:600;color:#285a8a}.scan-group{padding:9px;border-bottom:1px solid #e1e7ef}.scan-group:last-child{border-bottom:0}.scan-range{font-family:Consolas,monospace;font-size:12px}.scan-table-scroll{max-height:700px;overflow:auto}.scan-table-scroll thead th{position:sticky;top:0;background:#eef3f8;z-index:1}.scan-table-scroll td:nth-child(-n+4){white-space:nowrap}.scan-table-scroll td:last-child{min-width:380px}.scan-count{font-variant-numeric:tabular-nums}.scan-native-ok{background:#edf9f4;border-color:#168364;color:#146c50}.scan-native-hold{background:#fff8e8;border-color:#d69629;color:#886002}.scan-link{font-size:12px;margin:6px 0}.scan-overflow{overflow-wrap:anywhere}.scan-filter{display:flex;gap:10px;align-items:center;flex-wrap:wrap}.scan-filter input{min-width:210px}.scan-filter select{max-width:310px}#partial-code-table tr[hidden]{display:none!important}#partial-code-table tbody tr:nth-child(even){background:#fafcff}.scan-sources{font-size:12px;color:#445a72}
'''
JS='''<script>function filterPartialScan(){const q=document.querySelector('#partialQ').value.trim().toLowerCase(),k=document.querySelector('#partialKind').value;let n=0,d=0;document.querySelectorAll('#partial-code-table tbody tr').forEach(r=>{const hit=(!q||r.textContent.toLowerCase().includes(q))&&(!k||r.dataset.classes.split('|').includes(k));r.hidden=!hit;if(hit){n++;d+=Number(r.dataset.missing)}});const z=document.querySelector('#partialShown');if(z)z.textContent='显示 '+n+' 个车次，'+d.toLocaleString('zh-CN')+' 个缺日期';}function clearPartialScan(){document.querySelector('#partialQ').value='';document.querySelector('#partialKind').value='';filterPartialScan();}</script>'''
def render_sections(manifest_path,root,names,live_partial,live_partial_missing):
 p=Path(manifest_path).resolve();root=Path(root).resolve()
 if not p.exists():return ('<section id="clock-quality"><h2>时刻表与部分日期专项</h2><p>尚未导入已核验的专项扫描清单。</p></section>',CSS,{'status':'missing_manifest'})
 m=load(p);assert m['schema']==1
 def f(key):
  d=m['files'][key];x=p.parent/d['name'];assert x.is_file() and sha(x)==d['sha256'],f'unverified scan data {key}';return x
 before=load(f('clock_before'));after=load(f('clock_after'));S=load(f('partial_summary'));first_scan=load(f('partial_first_scan'));groups=load(f('partial_groups'));native=load(f('native_summary'));fail=load(f('native_failures'));receipts=load(f('repair_summary'));proof=load(f('official_proof_summary'))
 with f('partial_codes').open(encoding='utf-8-sig',newline='') as b:rows=list(csv.DictReader(b))
 cats=[k for k in ORDER if k in S['classification_dates']];cats+=sorted(set(S['classification_dates'])-set(cats))
 assert len(rows)==S['partial_codes'] and sum(int(r['missing_count']) for r in rows)==S['partial_missing_dates'] and sum(S['classification_dates'].values())==S['partial_missing_dates'] and len(groups)==S['unique_groups'] and sum(g['dates'] for g in groups)==S['partial_missing_dates']
 assert sum(S['classification_groups'].values())==len(groups)
 for k in cats:assert sum(int(r.get(k,0) or 0) for r in rows)==S['classification_dates'][k]
 bycode=collections.defaultdict(list)
 for g in groups:bycode[g['code']].append(g)
 for r in rows:
  assert sum(g['dates'] for g in bycode[r['code']])==int(r['missing_count'])
  assert sum(int(r.get(k,0) or 0) for k in cats)==int(r['missing_count'])
 assert native['dates']==sum(native['failure_dates'].values())+native['passed_dates'] and native['groups']==sum(native['failure_groups'].values())+len(native['passes'])
 beforef=before['flags'];afterf=after['flags'];oldjump=beforef.get('travel_near_or_over_24h_runs',0);newjump=afterf.get('travel_near_or_over_24h_runs',0)
 clockrows=[('同站到达晚于发车',num(beforef.get('arrival_after_departure_runs',0)),num(afterf.get('arrival_after_departure_runs',0)),f"原 {before['codes_by_flag'].get('arrival_after_departure',0)} 车次；现 {after['codes_by_flag'].get('arrival_after_departure',0)}，余项不猜测分钟"),('相邻站间隔 ≥22小时',num(oldjump),num(newjump),'正常临客V2035已独立核实：银川16:50至松原第三日05:11；不是日偏移'),('确认错误 +24小时偏移',num(receipts['day_shift_dates']),'0' if newjump==1 and receipts['day_shift_dates']==oldjump-1 else '待最终核验','以当前数据和严格相邻时刻为准'),('相邻站间隔 ≥12小时',num(beforef.get('travel_ge_12h_runs',0)),num(afterf.get('travel_ge_12h_runs',0)),'长距离直达车可以合理，不以阈值直接判错'),('同站停留 ≥2小时',num(beforef.get('dwell_ge_2h_runs',0)),num(afterf.get('dwell_ge_2h_runs',0)),'原始长停保留'),('首末header与实际到发不同',num(beforef.get('run_header_mismatch_runs',0)),num(afterf.get('run_header_mismatch_runs',0)),'原导入器最后departure语义所致居多；不等于时刻倒序'),('公告缺完整时刻',num(beforef.get('null_stop_clock_runs',0)),num(afterf.get('null_stop_clock_runs',0)),'仅端点公告，禁止猜测时刻'),('跨午夜/跨日记录',num(beforef.get('run_crosses_midnight_valid_or_not',0)),num(afterf.get('run_crosses_midnight_valid_or_not',0)),'正常服务日绝对秒数保留')]
 receiptrows=[(b['title'],num(b['runs']),num(b['stop_fields']),num(b['headers']),num(b['fingerprints']),b['proof']) for b in receipts['batches']]
 links=' · '.join(record_link(root,f(k),n) for k,n in [('clock_before','修复前全表审计'),('clock_after','修复后全表审计'),('repair_summary','正式修订证据及回滚索引'),('official_proof_summary','12306逐日期证据摘要')]);
 for b in receipts['batches']:
  rf=p.parent/b['receipt']['name'];assert sha(rf)==b['receipt']['sha256'];links+=' · '+record_link(root,rf,b['title']+'回读');
 source_text='；'.join(f"{v['version']}：SHA256 {v['sha256'][:12]}…" for v in receipts['sources'])
 csection=f'''<section id="clock-quality"><h2>04A 时刻表专项审计</h2><p class="sub">扫描快照（北京时间）：{esc(after['snapshot_at'])}，{num(after['runs'])} 个日期记录、{num(after['stop_rows'])} 个站时刻、{num(after['codes'])} 个车次。日偏移与终点时刻矛盾独立统计，不把长途跨午夜当错。</p><div class="grid">{card('已证实日偏移修正',num(receipts['day_shift_dates']),'全部原生时钟单调；保留真实跨日','green')}{card('安全时刻修正日期',num(receipts['total_runs']),f"{num(receipts['stops'])} 个站时刻字段；无新增径路",'green')}{card('剩余同站时刻矛盾',num(afterf.get('arrival_after_departure_runs',0)),f"{after['codes_by_flag'].get('arrival_after_departure',0)} 个代码；须逐证审核",'orange')}{card('跨午夜记录',num(afterf.get('run_crosses_midnight_valid_or_not',0)),'合法跨日保留','green')}</div><h3>修复前后同口径复核</h3>{table(['检查项目','修复前','修复后','判定与说明'],clockrows,'clock-audit-table')}<h3>正式事务修正与回读</h3>{table(['批次','日期','站时刻字段','派生header','身份指纹','证据与保护'],receiptrows,'clock-receipt-table')}<p class="scan-note">所有动作为时刻数据修正，未写入任何新正式径路或复制运动数据。原始GTFS未改；保留旧/新字段、事务回滚及独立读回凭证。已绑定或证据冲突的终点记录仍单列审核。</p><p class="scan-sources">原始快照：{esc(source_text)}。官方12306按实际运营日查询，不外推其它日期；{esc(proof['short_status'])}</p><p class="scan-link">{links}</p></section>'''
 daterows=[(LABEL.get(k,k),num(S['classification_dates'][k]),num(S['classification_codes'][k]),num(S['classification_groups'][k])) for k in cats]
 opts=''.join(f'<option value="{esc(k)}">{esc(LABEL.get(k,k))}</option>' for k in cats)
 tr=[]
 for r in rows:
  code=r['code'];classes=[k for k in cats if int(r.get(k,0) or 0)>0];js='|'.join(classes);chips=''.join(f'<span class="scan-chip">{esc(LABEL.get(k,k))} <b>{num(r[k])}</b></span>' for k in classes);parts=[]
  for g in bycode[code]:
   pending=sorted(g['pending'],key=lambda z:(z[1],z[0]));period='12/28前' if g['period']=='pre1228' else '12/28后';ds=[z[1] for z in pending];route='—'.join(names.get(s,s) for s in g['stations']);don=g.get('donors') or [];donor='；'.join(f"{a0['day']} {a0['run']}" for a0 in don[:2]) or '未找到供体';span=ds[0] if len(ds)==1 else f'{ds[0]} 至 {ds[-1]}'
   parts.append(f'<div class="scan-group"><b>{esc(LABEL.get(g["classification"],g["classification"]))}</b> · {num(g["dates"])} 日期 · {period}<div class="scan-range">{esc(span)}　trip: {esc(g["trip"])}</div><div>{esc(route)}</div><div class="sub scan-overflow">候选供体（未验收）：{esc(donor)}</div></div>')
  tr.append(f'<tr data-classes="{esc(js)}" data-missing="{int(r["missing_count"])}"><td><b>{esc(code)}</b></td><td>{num(r["dated_count"])}</td><td>{num(r["formal_count"])}</td><td><b>{num(r["missing_count"])}</b></td><td><div class="scan-badges">{chips}</div><details class="scan-detail"><summary>展开 {len(parts)} 个时刻/运营期组</summary>{"".join(parts)}</details></td></tr>')
 assert len(tr)==S['partial_codes']
 stale=(live_partial,live_partial_missing)!=(S['partial_codes'],S['partial_missing_dates']);status=f"实时正式库目前 {num(live_partial)} 部分车次、{num(live_partial_missing)} 缺日期；分类快照为 {num(S['partial_codes'])} 车次、{num(S['partial_missing_dates'])} 缺日期。"+('后续已入库进展以顶部为准；等待下一次专项扫描刷新分类。' if stale else '本轮扫描与实时总数一致。')
 plinks=' · '.join(record_link(root,f(k),n) for k,n in [('partial_summary','扫描统计JSON'),('partial_codes','全部车次明细CSV'),('partial_groups',f'完整{S["unique_groups"]}组（含确切日期与候选）')]);psection=f'''<section id="partial-scan"><h2>04B 部分日期车次补全专项</h2><p class="sub">最近一次完整分类扫描：北京时间 {esc(S['snapshot_beijing'])}；该扫描使用修正后的时刻，不以旧的“缺失时刻”原因字段代替实际核验。底图：{esc(S['map'])}</p><div class="scan-note {'scan-warn' if stale else ''}">{esc(status)}</div><div class="grid">{card('分类车次',num(S['partial_codes']),'所有部分日期车次')}{card('缺日期',num(S['partial_missing_dates']),'互斥分类，按日期计数','orange')}{card('时刻/运营期组',num(S['unique_groups']),'逐签名分组')}{card('已正常时刻但旧标签未改',num(S['stale_reason_counts'].get('clock_now_valid_but_old_reason',0)),'按真实时刻重检，不把标签当错误')}</div><h3>缺日期原因分类</h3>{table(['分类','缺日期（互斥）','涉及车次（可重叠）','分组'],daterows,'partial-class-table')}<p class="sub">同一车次可跨多个类别；缺日期总数必须相加等于 {num(S['partial_missing_dates'])}，分组数等于 {num(S['unique_groups'])}。候选供体仅供后续六步原生核验，未改数据库。</p><h3>全部 {num(S['partial_codes'])} 个车次与分组明细</h3><div class="scan-filter"><input id="partialQ" placeholder="按车次、站点、候选供体搜索" oninput="filterPartialScan()"><select id="partialKind" onchange="filterPartialScan()"><option value="">所有卡点类别</option>{opts}</select><button type="button" onclick="clearPartialScan()">清空</button><span class="sub" id="partialShown">显示 {num(S['partial_codes'])} 个车次，{num(S['partial_missing_dates'])} 个缺日期</span></div><div class="scan-table-scroll"><table id="partial-code-table"><thead><tr><th>车次</th><th>总日期</th><th>正式</th><th>缺失</th><th>互斥原因与分组（点击展开）</th></tr></thead><tbody>{''.join(tr)}</tbody></table></div><p class="sub">首次修后扫描 {num(first_scan['unique_groups'])} 组；最近完整扫描 {num(S['unique_groups'])} 组。本页以最新扫描为准。</p><p class="scan-link">{plinks}</p></section>'''
 nrows=[(NATIVE_LABEL.get(k,k),num(v),num(native['failure_groups'][k]),'重新核实/重搜失败区间，不降低闸门') for k,v in native['failure_dates'].items()];nrows.append((NATIVE_LABEL['both_pass'],num(native['passed_dates']),len(native['passes']),'原生源/目标均通过；待原正式供体/宏观/站台证据完整，暂未放行'))
 nfail=[(r['code'],num(r['dates']),'—'.join(r['stations']),NATIVE_LABEL.get(r['reason'],r['reason']),round(r['time_lower'],1),r['scheduled']) for r in fail];goodrows=[(v['code'],num(v['dates']),v['note']) for v in native['passes']];nlinks=' · '.join(record_link(root,f(k),n) for k,n in [('native_summary','原生核验统计'),('native_failures','区间故障和方向证据明细')]);nsection=f'''<section id="native-proof"><h2>04C 同运营期精确复用候选的原生实测</h2><p class="sub">专项候选 {num(native['dates'])} 日期、{native['groups']} 组；{esc(native['snapshot_beijing'])}。使用正式原生校验程序，源和目标均独立核验；运行中发现既有径路证据质量问题。</p><div class="grid">{card('候选日期',num(native['dates']),f"{native['groups']} 组，会计为分类候选")} {card('原生失败',num(native['dates']-native['passed_dates']),'严格规则不变','red')} {card('原生双通过',num(native['passed_dates']),'仍待现行正式证据核验','orange')} {card('本批正式新增','0','不把候选或模拟当正式','green')}</div>{table(['原生结论','日期','组数','后续'],nrows,'native-outcome-table')}<p class="scan-note scan-warn">原先只读日期校验293日期均未放行：{esc(native['legacy_stage'])}。当前原生双通过不替代原供体、站台、线路、时刻、效期与同运营期正式验收。</p><h3>原生失败区间明细</h3><p class="sub">同一车次可有多个失败区间，下表日期在区间之间可能重复，不可累加。用表定/原生下界判断运行时间；方向或角色失败不因时间充裕而放行。</p>{table(['车次','该组日期','具体区间','原生原因','运行下界(s)','表定(s)'],nfail,'native-failure-table')}<h3>原生双通过，尚未入库</h3>{table(['车次','日期','仍需核验的证据'],goodrows,'native-good-hold-table')}<p class="scan-link">{nlinks}</p></section>'''
 return csection+psection+nsection+JS,CSS,dict(status='verified',manifest_sha256=sha(p),scan_beijing=S['snapshot_beijing'],partial_codes=S['partial_codes'],partial_missing_dates=S['partial_missing_dates'],groups=S['unique_groups'],native_candidates=native['dates'],native_failed=native['dates']-native['passed_dates'],native_passed_held=native['passed_dates'],clock_repaired=receipts['total_runs'],clock_after_conflicts=afterf.get('arrival_after_departure_runs',0),clock_true_day_offsets=receipts['day_shift_dates'],clock_after_long=newjump)
