from pathlib import Path
import json,collections,html,datetime,hashlib
def e(x):return html.escape(str(x),quote=True)
def read(p):return json.loads(p.read_text('utf8'))
def stamp(p):return datetime.datetime.fromtimestamp(p.stat().st_mtime,datetime.timezone(datetime.timedelta(hours=8))).strftime('%Y-%m-%d %H:%M:%S')
LEVELS={'current':'当前原生候选未通过','historical':'旧严格核验未通过','screen':'旧图快速筛查线索'}
REASONS={'anchor_missing':'候选轨道锚点缺失','not_reached_within_limit':'限界内有向轨道未连通','no_common_candidate_anchor':'前后区间候选锚点无交集','signed_status_or_direction_rejected':'轨道状态或签名方向不符','strict_track_role_rejected':'严格客运轨道类别不符','dated_running_time_rejected':'运行时分不足','all_locally_admissible_pairs_fail':'站内所有局部候选连接均未通过','pairwise_pass_but_component_frontier_incompatible':'局部两两通过但整段连接不相容','flat_crossing_not_turn':'平交非可转向接点','illegal_hairpin':'不合法折返','unsupported_track_class':'轨道类别未通过','named_station_lacks_verified_current_map_anchor':'缺已验证站点锚点'}
def reason_text(x):return REASONS.get(x,x)
def proven_station_failure(verdict,join):
 idx=join.get('stop_seq');legs={x.get('index'):x.get('strict') for x in verdict.get('legs',[])}
 return join.get('same_port_and_supported') is False and join.get('movement')!='pending_missing_leg' and isinstance(idx,int) and legs.get(idx-1) is True and legs.get(idx) is True
class Loci:
 def __init__(self,R,W,names):
  self.R,self.W,self.names=R,W,names
  self.rows={'interval':{},'station':{}}
  self.scope=collections.defaultdict(set);self.pending={};self.unclassified=collections.Counter();self.unknown_scope=set()
  self.status=read(W/'status.json');self.old_pairs={(x['origin_id'],x['destination_id']):x for x in read(W/'interval_rank.json') if x['status']!='reachable_screen_only'}
  # Old station-screen records explicitly identify via plus preceding/following names. Accept only exact triple match, not endpoints.
  self.old_triples={}
  for s in read(W/'station_seam_rank.json'):
   for o,d,_ in s['approaches']:self.old_triples[o,s['station_id'],d]=s['station']
 def add(self,kind,key,code,run,day,level,reason,detail='',at=''):
  x=self.rows[kind].setdefault(key,{})
  v=x.setdefault(code,{'run':set(),'date':set(),'levels':set(),'reasons':collections.defaultdict(set),'at':set()})
  v['run'].add(run);v['date'].add(day);v['levels'].add(level);v['reasons'][(level,reason,detail)].add(day)
  if at:v['at'].add(at)
 def ingest(self,run,code,reason,stops,day):
  self.pending[run]=(code,day,tuple(stops))
  for pair in set(zip(stops,stops[1:])):
   if pair in self.old_pairs:
    x=self.old_pairs[pair];self.add('interval',pair,code,run,day,'screen',x['status'],f"{x['origin_quality']} / {x['destination_quality']}",self.status['time'])
  for o,s,d in set(zip(stops,stops[1:],stops[2:])):
   if (self.names.get(o,o),s,self.names.get(d,d)) in self.old_triples:
    self.add('station',s,code,run,day,'screen','no_common_candidate_anchor',f'{self.names.get(o,o)} → {self.names.get(d,d)}',self.status['time'])
 def finalize(self,receipt,manifest):
  p=self.R/'workspaces/strict-passenger-berth-repair/local-pilot/national-channel-first-audit-v1/remaining-issues-live-20261220-v1/remaining-old-issue-rows.jsonl'
  self.source_archive=p;self.map_sha=receipt.get("canonical_sha")
  for l in p.open(encoding='utf8'):
   j=json.loads(l);run=j['run'];v=self.pending.get(run)
   if not v or v[:2]!=(j['code'],j['day']):continue
   i=j['issue'];sc=i.get('scope');o=i.get('origin');d=i.get('destination');reason=i.get('reason','unknown')
   if sc=='leg' and o and d and (o,d) in set(zip(v[2],v[2][1:])):
    self.add('interval',(o,d),*v[:1],run,v[1],'historical',reason,str(i.get('physical_key','')),stamp(p))
   elif sc in ('seam','component') and (s:=i.get('evidence',{}).get('via')) and s in v[2][1:-1]:
    ev=i.get('evidence',{});detail=f'{self.names.get(o,o)} → {self.names.get(d,d)}；{ev.get("reject_reasons",{})}'
    self.add('station',s,v[0],run,v[1],'historical',reason,detail,stamp(p))
   else:self.unclassified[sc]+=1;self.unknown_scope.add(v[0])
  # Current native source/target proof: use only exact target representative, not infer every related same-signature date failed.
  self.native_source=None
  try:
   man=read(manifest); base=Path(man['source_audit_base'])/'exact293-current-native'; source=base/'audit-progress.json'
   self.native_source=source
   for j in read(source):
    level='current' if j.get('map_sha')==receipt.get('canonical_sha') else 'historical'
    g=j['group'];f=base/j['code']/'target-verdict.json'
    if not f.exists():continue
    v=read(f);run=v.get('run');pnd=self.pending.get(run)
    if not pnd or pnd[0]!=j['code'] or tuple(g['stations'])!=pnd[2]:continue
    code,day,seq=pnd
    for l in v.get('legs',[]):
     idx=l.get('index')
     if l.get('strict') is False and isinstance(idx,int) and 0<=idx<len(seq)-1:
      detail=f'计划 {l.get("scheduled_seconds","?")}s；理论下限 {l.get("time_lower_s","?")}s；同签名候选 {g["dates"]} 日期（仅本代表日期直接实测）'
      self.add('interval',(seq[idx],seq[idx+1]),code,run,day,level,l.get('reason') or 'strict_leg_rejected',detail,stamp(f))
    for l in v.get('joins',[]):
     idx=l.get('stop_seq')
     if proven_station_failure(v,l) and 0<idx<len(seq)-1:
      self.add('station',seq[idx],code,run,day,level,l.get('reason') or 'same_port_and_supported=false',f'{self.names.get(seq[idx-1],seq[idx-1])} → {self.names.get(seq[idx+1],seq[idx+1])}',stamp(f))
  except (OSError,KeyError,ValueError,TypeError):pass
  # Additional structured six-step receipts: latest eligible full-train proof scoped by explicit map SHA in sibling receipt.
  # Not all diagnostic native verdict files record a map hash; classify those as historical, never claim current unless explicit.
  root=Path.home()/'Documents/RailScope-next-ten-serial-20261222'
  latest={}
  for f in root.glob('*verdict.json'):
   try:
    v=read(f);run=v.get('run')
    if run not in self.pending or not isinstance(v.get('legs'),list) or 'publishable' not in v:continue
    pnd=self.pending[run]
    if len(v['legs'])!=len(pnd[2])-1:continue
    if run not in latest or f.stat().st_mtime>latest[run][0].stat().st_mtime:latest[run]=(f,v)
   except (OSError,ValueError,TypeError):continue
  for folder in [root/'exact32-current-fresh',root/'xintang34-census',root/'cadence-runs',self.W/'lanzhou-locus-candidate-v1']:
   if not folder.exists():continue
   for f in folder.glob('**/whole_context.json'):
    try:
     evidence=f.parent/'six_steps.json'
     if not evidence.exists():continue
     v=read(f);run=v.get('run');ss=read(evidence)
     if run not in self.pending or len(v.get('legs',[]))!=len(self.pending[run][2])-1 or len(ss.get('steps',[]))!=6 or ss.get('run')!=run:continue
     v['map_sha']=ss.get('graph',{}).get('sha256')
     if run not in latest or f.stat().st_mtime>latest[run][0].stat().st_mtime:latest[run]=(f,v)
    except (OSError,TypeError,ValueError):continue
  for run,(f,v) in latest.items():
   code,day,seq=self.pending[run]
   level='current' if v.get('map_sha')==receipt.get('canonical_sha') else 'historical'
   for l in v.get('legs',[]):
    idx=l.get('index')
    if l.get('strict') is False and isinstance(idx,int) and 0<=idx<len(seq)-1:self.add('interval',(seq[idx],seq[idx+1]),code,run,day,level,l.get('reason') or 'strict_leg_rejected',f'最近完整六步回执 {f.name}',stamp(f))
   for l in v.get('joins',[]):
    idx=l.get('stop_seq')
    if proven_station_failure(v,l) and 0<idx<len(seq)-1:self.add('station',seq[idx],code,run,day,level,l.get('reason') or 'same_port_and_supported=false',f'最近完整六步回执 {f.name}',stamp(f))
 def render(self):
  overview={};all_codes={k for k,d,s in self.pending.values()};all_dates=set(self.pending);seen_codes=set();seen_dates=set();parts=[]
  for kind,title,id in [('interval','区间未通过／待复核','interval-failures'),('station','车站接续未通过／待复核','station-failures')]:
   rows=[];kc=set();kr=set();strict_codes=set();screen_codes=set();hist_codes=set()
   for key,vs in sorted(self.rows[kind].items(),key=lambda kv:(-len(kv[1]),str(kv[0]))):
    label=' → '.join(self.names.get(k,k) for k in key) if kind=='interval' else self.names.get(key,key)
    codes=set(vs);runs=set().union(*(x['run'] for x in vs.values()));kc|=codes;kr|=runs
    lev={n:sum(n in v['levels'] for v in vs.values()) for n in LEVELS}
    strict_codes|={c for c,v in vs.items() if 'current' in v['levels']};hist_codes|={c for c,v in vs.items() if 'historical' in v['levels']};screen_codes|={c for c,v in vs.items() if 'screen' in v['levels']}
    details=[]
    for code,v in sorted(vs.items()):
     dd=sorted(v['date']);reasons=[]
     for (level,reason,detail),dates in sorted(v['reasons'].items()):
      ds=sorted(dates);dtext=ds[0] if len(ds)==1 else f'{ds[0]}–{ds[-1]}（{len(ds)}日）'
      reasons.append(f'<li><b>{e(LEVELS[level])}</b> · {e(reason_text(reason))} <code>{e(reason)}</code> · {e(detail)} · {e(dtext)}</li>')
     details.append(f'<details class="train-locus"><summary>{e(code)} · {len(v["run"])}条未完成日期记录</summary><p>日期：{e("、".join(dd))}</p><ul>{"".join(reasons)}</ul></details>')
    desc=' / '.join(f'{LEVELS[n]} {lev[n]}' for n in LEVELS if lev[n])
    rows.append(f'<tr data-codes="{len(codes)}" data-runs="{len(runs)}" data-levels="{e(" ".join(k for k,v in lev.items() if v))}"><td>{e(label)}</td><td>{len(codes):,}</td><td>{len(runs):,}</td><td>{e(desc)}</td><td><details><summary>展开 {len(codes)} 个车次</summary>{"".join(details)}</details></td></tr>')
   overview[kind]=dict(rows=len(rows),codes=len(kc),pending_runs=len(kr),current_codes=len(strict_codes),historical_codes=len(hist_codes),screen_codes=len(screen_codes))
   seen_codes|=kc;seen_dates|=kr
   parts.append(f'''<h3 id="{id}-heading">{title}</h3><p>共 {len(rows):,} 个卡点，涉及 {len(kc):,} 个未完成车次 · {len(kr):,} 条未完成日期记录；三种证据可重叠。</p>
<div class="log-controls"><input id="{id}-q" oninput="lociFilter('{id}')" placeholder="搜索区间、车站、车次、失败原因"><select id="{id}-level" onchange="lociFilter('{id}')"><option value="">所有证据</option>{''.join(f'<option value="{k}">{v}</option>' for k,v in LEVELS.items())}</select><select id="{id}-sort" onchange="lociSort('{id}')"><option value="codes">车次数优先</option><option value="runs">未完成日期数优先</option></select><span id="{id}-count">{len(rows)} 行</span></div>
<div class="scroll"><table id="{id}"><thead><tr><th>{'有向区间' if kind=='interval' else '车站接续点'}</th><th>受影响车次</th><th>未完成日期记录</th><th>证据层级（不相加）</th><th>具体车次／失败理由</th></tr></thead><tbody>{''.join(rows)}</tbody></table></div>''')
  overview.update(pending_codes=len(all_codes),pending_dates=len(all_dates),known_codes=len(seen_codes),known_dates=len(seen_dates),unknown_codes=len(all_codes-seen_codes),unknown_dates=len(all_dates-seen_dates),other_archive_scope=dict(self.unclassified))
  intro=f'''<p class="sub">覆盖当前正式库所有未完成范围：{len(all_codes):,} 车次 / {len(all_dates):,} 日期记录。已有对应卡点证据 {len(seen_codes):,} 车次 / {len(seen_dates):,} 日期记录；未能定位到这两类证据 {len(all_codes-seen_codes):,} 车次 / {len(all_dates-seen_dates):,} 日期记录（不代表正常）。原扫描为 {e(self.status['time'])}（UTC），覆盖初始 {self.status['never_formal_codes']} 个完全未正式车次及 {self.status['partial_formal_codes']} 个部分车次。每次生成按实际尚未覆盖日期重算并排除已入库记录。</p><p class="sub"><b>当前原生</b>仅当前底图 SHA 下直接核验的代表日期；<b>旧严格核验</b>为历史精确失败记录或无当前图 SHA 的完整回执；<b>旧图筛查</b>为原图限界搜索/锚点筛查待复核，不表示当前底图仍断线。站接续仅使用明确中间接续点与前后区间证据；缺站锚点不当作接续失败。按有向区间分行且跨行不得累加。</p>'''
  script="""<script>function lociFilter(id){let q=document.getElementById(id+'-q').value.toLowerCase(),v=document.getElementById(id+'-level').value,n=0;Array.from(document.querySelectorAll('#'+id+' tbody > tr')).forEach(t=>{t.hidden=!!((v&&!t.dataset.levels.split(' ').includes(v))||!t.textContent.toLowerCase().includes(q));if(!t.hidden)n++});document.getElementById(id+'-count').textContent=n+' 行'}function lociSort(id){let b=document.querySelector('#'+id+' tbody'),k=document.getElementById(id+'-sort').value,rows=Array.from(b.children);rows.sort((a,b)=>Number(b.dataset[k])-Number(a.dataset[k])||Number(b.dataset.codes)-Number(a.dataset.codes));rows.forEach(r=>b.appendChild(r));lociFilter(id)}</script>"""
  cohortpath=self.R/'tools/progress-dashboard/xintang34-cohort.json'
  if not cohortpath.exists():cohortpath=Path(__file__).parent/'xintang34-cohort.json'
  cohort_html=''
  if cohortpath.exists():
   cohort=read(cohortpath);gs=cohort['groups'];assert len(gs)==34 and sum(len(g['runs']) for g in gs)==1352
   result=[]
   for g in gs:
    missing=[x for x in g['runs'] if x[0] in self.pending];n=len(g['runs']);done=n-len(missing)
    result.append((g['code'],n,done,len(missing),g['interval'],missing))
   n=sum(x[1] for x in result);done=sum(x[2] for x in result);complete=sum(x[3]==0 for x in result)
   local_state={};evidence_root=Path.home()/'Documents/RailScope-next-ten-serial-20261222/xintang34-census'
   common=evidence_root/'local-common-proof-summary.json'
   if common.exists():
    try:
     for row in read(common)['rows']:
      f=Path(row['evidence']);assert f.resolve().is_relative_to(evidence_root.resolve())
      if hashlib.sha256(f.read_bytes()).hexdigest()!=row['sha']:continue
      ev=read(f);map_sha=ev.get('map_sha',ev.get('graph',{}).get('sha256'))
      if map_sha!=self.map_sha:continue
      local_state[row['code']]='whole' if row['status'] in ('formal_complete','whole_pass_pending_publication') else 'local'
    except (OSError,KeyError,ValueError,AssertionError):pass
   # Further six-step proof can supersede the initial local-only snapshot; do not use partial failed candidates as a pass.
   for f in evidence_root.glob('*/six_steps.json'):
    try:
     ss=read(f)
     if ss.get('graph',{}).get('sha256')!=self.map_sha or len(ss.get('steps',[]))!=6 or not ss['steps'][-1].get('whole_pass'):continue
     code=next((g['code'] for g in gs if ss.get('run') in {x[0] for x in g['runs']}),None)
     if code:local_state[code]='whole'
    except (OSError,KeyError,ValueError,TypeError):continue
   local_ok=len(local_state);whole_ok=sum(v=='whole' for v in local_state.values())
   overview['xintang34']=dict(codes=34,completed_codes=complete,target_dates=n,covered_dates=done,missing_dates=n-done,cohort_at=cohort['at'],current_local_pass=local_ok,current_whole_pass=whole_ok)
   rr=''.join(f'<tr><td>{e(code)}</td><td>{e(" → 广州新塘 → ".join(direction))}</td><td>{e("当前整车通过" if local_state.get(code)=="whole" else "当前局部通过" if local_state.get(code)=="local" else "未核验/旧图证据")}</td><td>{done}/{n}</td><td>{left}</td><td><details><summary>{"已全部完成" if not left else "展开剩余实际日期"}</summary>{e("、".join(q[1] for q in dates))}</details></td></tr>' for code,n,done,left,direction,dates in result)
   cohort_html=f'<h3 id="xintang34">广州新塘专项：原34车次逐车核验</h3><p><b>{complete}/34 车次；{done}/{n} 日期已按正式库覆盖</b>，剩余 {n-done} 日期。另当前图独立局部 {local_ok}/34、整车 {whole_ok}/34（局部/整车候选均不等于正式入库）。固定初始34车次1352日期队列，已入库的车次不会因移出失败榜而丢失专项统计。</p><div class="scroll"><table id="xintang34-table"><thead><tr><th>车次</th><th>站接续方向</th><th>当前图证据</th><th>已覆盖／目标</th><th>待补日期</th><th>明细</th></tr></thead><tbody>{rr}</tbody></table></div>'
  return intro+cohort_html+''.join(parts)+script,overview
