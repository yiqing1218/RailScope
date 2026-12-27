from pathlib import Path
import sqlite3,json,datetime,collections,html,re,hashlib,argparse,os,sys
R=Path(r'D:\RailScope');T=R/'tools'/'progress-dashboard';OUT=R/'RailScope_径路进度仪表盘.html';W=R/'workspaces'/'ranked-unresolved-loci-20261223';D=R/'data/processed/railscope-next/research/research.sqlite';J=T/'events.jsonl';H=T/'historical-report.html'
def read(p):return json.loads(Path(p).read_bytes())
def e(v):return html.escape(str(v),quote=True)
def num(v):return f'{v:,}'
def atomic(p,data):tmp=p.with_suffix(p.suffix+'.tmp');tmp.write_text(data,encoding='utf8');os.replace(tmp,p)
def sha(p):
 with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def date(s):return datetime.datetime.strptime(s[:15],'%Y%m%dT%H%M%S').replace(tzinfo=datetime.timezone.utc).astimezone(datetime.timezone(datetime.timedelta(hours=8))).strftime('%Y-%m-%d %H:%M')
now=datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=8))).strftime('%Y-%m-%d %H:%M:%S')
ap=argparse.ArgumentParser();ap.add_argument('--event-json',type=Path);ap.add_argument('--preview-dir',type=Path,help='Generate isolated preview without writing official dashboard/log');ap.add_argument('--scan-manifest',type=Path,help='Optional timetable-scan manifest for preview/testing');a=ap.parse_args()
summary_out=T/'latest-summary.json';scan_manifest=a.scan_manifest or T/'timetable-scan-data'/'manifest.json'
if a.preview_dir:
 a.preview_dir.mkdir(parents=True,exist_ok=True);OUT=a.preview_dir/OUT.name;summary_out=a.preview_dir/'latest-summary.json';old_log=J;J=a.preview_dir/'events.jsonl'
 if not J.exists() and old_log.exists():J.write_bytes(old_log.read_bytes())
events={}
if J.exists():
 for l in J.read_text('utf8').splitlines():
  if l.strip():z=json.loads(l);events[z['id']]=z
def add(id,at,category,change,reason,verification,impact,evidence=''):
 x=dict(id=id,at=at,category=category,change=change,reason=reason,verification=verification,impact=impact,evidence=evidence)
 if id not in events:events[id]=x
for x in [
 ('no-label-0117a9d','2026-12-23 16:14','工具','缺道岔标签降为备注；保留真实方向、物理接点及平交限制','标签缺失不等于拓扑断开','15/15旧整车通过，3/3真实负例拒绝；66物理节点通过','Git 0117a9d，正式底图未变','tools/single-case-lab/'),
 ('jianggao-complete','2026-12-23 17:23','区间','江高—白云湖41趟日期补全','旧卡点已由日期复用解除','41趟3977/3977；C4902/C4903独立复跑通过','补246个缺失日期（包含在第4/6批，不能重复累计）','workspaces/ranked-unresolved-loci-20261223/jianggao-baiyunhu/'),
 ('lanzhou-local','2026-12-23 17:46','区间','定西—兰州方向矛盾隔离验证','同一线段单向标注矛盾，实际有向关系需证据','39/39代表区间、50/50回归；Z381候选7/7区间、6/6衔接','候选14方向更正，尚未正式激活','workspaces/ranked-unresolved-loci-20261223/lanzhou-locus-candidate-v1/'),
 ('reverse-ca782fe','2026-12-23 18:09','工具','修复反向搜索进出轨顺序','反向遍历误判合法单向正线','14单元测试通过；V2430整车验证通过','Git ca782fe；不改变方向限制','tools/single-case-lab/'),
 ('V2430-date-reuse','2026-12-23 18:15','日期','V2430同运营期精确日期复用','陇南—广元南向有真实连续正线','22个日期逐日原生整车回读','新增22日期，另首日单车正式入库',''),
 ('gyln1-map','2026-12-23 18:47','底图','广元—陇南兰渝线局部补缺正式激活','1219原始OSM缺失轨道恢复，仅增量','15源way、16轨段、12接点、62原始节点；随机50/50、706关联正式日期回归，GUI16轨实际读取','保留全部旧ID与方向；兰州14项方向假设未合并','workspaces/ranked-unresolved-loci-20261223/guangyuan-longnan-additions-only-v1/formal-pin-activation-readback.json'),
 ('D164-date-reuse','2026-12-23 18:48','日期','D164同运营期精确复用其他日期','新正式图整车5/5区间、4/4衔接','27个其他日期逐个严格通过','新增27日期，加首日后28/28完成',''),
 ('lzdir1-map','2026-12-23 19:09','底图','定西—兰州14处方向修正正式激活','六条有向OSM列车关系和真实节点连续性支持5西9东方向纠正；保留原标签及ID','39/39局部、3521区间日期时分满足、50/50旧径路、Z381及3趟已正式全车通过；GUI实际14处方向读取通过','旧底图可回退；N79/N85明确模拟引用原样保留、不冒充正式','workspaces/ranked-unresolved-loci-20261223/lanzhou-locus-candidate-v1/formal-pin-activation-readback-lzdir1.json'),
 ('Z381-date-reuse','2026-12-23 19:10','日期','Z381完整28日期正式通过','新底图整车7/7区间、6/6站内衔接','首日正式入库后，另27日期逐一原生严格验证、正式回读','新增27复用日期，合计28/28完成','tools/progress-dashboard/evidence/Z381-28-date-readback.json'),
 ]:add(*x)
# User-visible log tracks actual writeback and each meaningfully distinct tool/map change; no duplicate events.
for idx,b in enumerate(sorted((W/'dated_completion').glob('grouped-batch-*')),1):
 for f in b.glob('published*.readback.json'):
  j=read(f);assert j.get('formal_readback');checked=j.get('native_checks',0)
  add('batch-'+b.name,date(f.name.split('-')[1]),'日期',f'日期复用第{idx}批', '同一运营期、同签名径路与时刻表',f'核验 {num(checked)} 日期；已正式回读 {num(j["added"])}；未入库 {num(checked-j["added"])}',f'正式日期 {num(j["dated_before"])} → {num(j["dated_after"])}；不复制运动数据',str(f.relative_to(R)).replace(chr(92),'/'))
if a.event_json:
 z=read(a.event_json);assert isinstance(z,dict) and all(k in z for k in ('id','at','category','change','reason','verification','impact'))
 add(**{k:z[k] for k in ('id','at','category','change','reason','verification','impact')},evidence=z.get('evidence',''))
c=sqlite3.connect(D.as_uri()+'?mode=ro',uri=True,timeout=30);c.execute('pragma query_only=on');c.execute('pragma cache_size=-12000');c.execute('attach database ? as legacy',((D.parent/'legacy-reference.sqlite').as_uri()+'?mode=ro',));c.execute('begin')
res=c.execute("select r.code,count(*),sum(case when (r.corridor is null or cr.verification='simulation_reference') and a.run is null then 1 else 0 end) from run r left join corridor cr on cr.id=r.corridor left join legacy.formal_reference_accepted a on a.run=r.id and a.day=r.day where r.record='dated_plan' group by r.code").fetchall()
total=len(res);full=sum(m==0 for _,n,m in res);part=sum(0<m<n for _,n,m in res);none=sum(m==n for _,n,m in res)
dated=sum(n for _,n,m in res);missing=sum(m for _,n,m in res);complete_dates=dated-missing;partial_missing=sum(m for _,n,m in res if 0<m<n)
# Separate explicit simulated provenance even when older storage calls it automatic_reference.
sim_cond="(json_extract(rr.evidence,'$.model') in ('simulation_reference','simulation') OR (lower(rr.strategy) like '%simulat%' AND json_extract(rr.evidence,'$.verified_real_train_route')=0))"
sim_ids={x[0] for x in c.execute(f"select rr.run from reference_route_recovery rr where {sim_cond} union select a.run from legacy.formal_reference_accepted a join legacy.legacy_reference_pattern p on p.pattern_id=a.pattern join legacy.legacy_reference_choice ch on ch.pattern_id=p.pattern_id and ch.choice_id=p.active_candidate join reference_route_recovery rr on rr.run=ch.source_run where {sim_cond}")}
sim_codes=collections.Counter()
sim_covered=0
for run in sim_ids:
 z=c.execute("select r.code,r.record,r.corridor,cr.verification,a.run from run r left join corridor cr on cr.id=r.corridor left join legacy.formal_reference_accepted a on a.run=r.id and a.day=r.day where r.id=?",(run,)).fetchone()
 if z and z[1]=='dated_plan' and (z[4] or (z[2] and z[3]!='simulation_reference')):sim_codes[z[0]]+=1;sim_covered+=1
strict_full=sum(m+sim_codes.get(k,0)==0 for k,n,m in res);strict_none=sum(m+sim_codes.get(k,0)==n for k,n,m in res);strict_partial=total-strict_full-strict_none
native_count=c.execute("select count(*) from run r join corridor cr on cr.id=r.corridor where r.record='dated_plan' and cr.verification!='simulation_reference'").fetchone()[0]
codes={k:(n,m) for k,n,m in res};assert full+part+none==total
# Keep legacy workload and newly introduced code numbers separate after the new timetable.
cohort_html='';cohort_stats={}
cf=T/'gtfs-cohort-20261224.json'
if cf.exists():
 cohort_data=read(cf);before_code=cohort_data['before_codes'];active_post=set(cohort_data['latest_post1228_codes'])
 oldset=set(before_code);newset=set(codes)-oldset
 old_none={k for k in oldset if k in codes and codes[k][1]==codes[k][0]}
 new_none={k for k in newset if codes[k][1]==codes[k][0]}
 old_orig_none={k for k,v in before_code.items() if v=='none'}
 def cohort_count(keys):
  return (len(keys),sum(codes[k][1]==0 for k in keys),sum(0<codes[k][1]<codes[k][0] for k in keys),sum(codes[k][1]==codes[k][0] for k in keys))
 oldc=cohort_count(oldset&set(codes));newc=cohort_count(newset)
 cohort_stats=dict(old_code_count=oldc[0],new_code_count=newc[0],old_initial_none=len(old_orig_none),old_none_current=len(old_none),old_initial_none_now_covered=len(old_orig_none-old_none),new_none=len(new_none),old_none_active_post=len(old_none&active_post),new_none_active_post=len(new_none&active_post))
 assert len(old_none)+len(new_none)==none

from renumber_dashboard import render_renumber
renumber_html,renumber_stats=render_renumber(R)

# GTFS additive imports expand the denominator. Unsearched new plans must not be called failed loci.
additive_filter="(r.source LIKE 'plan:GTFS-PASSENGER:%:pre1228-additive' OR r.source LIKE 'plan:GTFS-PASSENGER:%:post1228-additive')"
additive_total=c.execute(f"select count(*) from run r where r.record='dated_plan' and {additive_filter}").fetchone()[0]
additive_pending=c.execute(f"select count(*) from run r left join corridor cr on cr.id=r.corridor left join legacy.formal_reference_accepted a on a.run=r.id and a.day=r.day where r.record='dated_plan' and {additive_filter} and (r.corridor is null or cr.verification='simulation_reference') and a.run is null").fetchone()[0]
new_unsearched=c.execute(f"select count(*) from run r where r.record='dated_plan' and {additive_filter} and r.corridor is null and r.reason='incomplete_topology'").fetchone()[0]

# Live remaining dates against the original 329 unresolved directed pairs, exact ordered-stop matches.
oldrank=read(W/'interval_rank.json');bad={(x['origin_id'],x['destination_id']) for x in oldrank if x['status']=='not_reached_within_limit'};names={k:v for k,v in c.execute('select id,name from station')};agg=collections.defaultdict(lambda:[0,set()]);reasons=collections.Counter();gyln_codes=set();gyln_dates=0;lz_codes=set();lz_dates=0
from loci_dashboard import Loci
loci=Loci(R,W,names)
sql="select r.id,r.code,r.reason,r.day from run r left join corridor cr on cr.id=r.corridor left join legacy.formal_reference_accepted a on a.run=r.id and a.day=r.day where r.record='dated_plan' and (r.corridor is null or cr.verification='simulation_reference') and a.run is null"
for run,code,reason,day in c.execute(sql+f" AND NOT (coalesce({additive_filter},0) AND r.corridor is null AND r.reason='incomplete_topology')"):
 reasons[reason]+=1
 stops=[i[0] for i in c.execute('select station from stop where run=? order by seq',(run,))]
 loci.ingest(run,code,reason,stops,day)
 for pair in set(zip(stops,stops[1:])):
  if set(pair)=={'GYW','INJ'}:gyln_dates+=1;gyln_codes.add(code)
  if set(pair)=={'DSJ','LZJ'}:lz_dates+=1;lz_codes.add(code)
  if pair in bad:
   k=tuple(sorted(pair));agg[k][0]+=1;agg[k][1].add(code)
# Formal single-case publication receipt, with exact run/code readback; only current-day history for concise log.
for f in (R/'data/processed/railscope-next/operations/single-case-publication').glob('*.readback.json'):
 z=read(f)
 if z.get('status')!='formal_readback_pass':continue
 ts=f.name.rsplit('-',1)[-1];at=date(ts)
 if at[:10]<'2026-12-23':continue
 q=c.execute('select code,day,corridor from run where id=?',(z['run'],)).fetchone()
 if not q or q[2]!=z['corridor']:continue
 add('formal-'+z['run'],at,'入库',f'{q[0]} 整趟正式径路','六步法完整轨道及站内衔接验收',f'{q[1]}；严格原生整车回读，{z["motions"]}个运动索引','新增一个正式日期；非实际调度证明',str(f.relative_to(R)).replace(chr(92),'/'))
cohortfile=T/'lanzhou-cohort.json';lanzhou_rows=[];lz_target_dates=lz_target_done=lz_trains_done=0
if cohortfile.exists():
 cohort=read(cohortfile);assert len(cohort)==39
 for code,ids in sorted(cohort.items()):
  yes=sim=historic=0
  for run in ids:
   z=c.execute("select r.corridor,cr.verification,a.run from run r left join corridor cr on cr.id=r.corridor left join legacy.formal_reference_accepted a on a.run=r.id and a.day=r.day where r.id=?",(run,)).fetchone()
   if not z:continue
   if run in sim_ids or z[1]=='simulation_reference':sim+=1
   elif z[0] and z[1]!='simulation_reference':yes+=1
   elif z[2]:historic+=1
  n=len(ids);lz_target_dates+=n;lz_target_done+=yes;lz_trains_done+=yes==n
  lanzhou_rows.append((code,num(yes),num(n-yes),num(sim),num(historic),num(n),'全部完成' if yes==n else '整车部分日期' if yes else '已局部通过，整车待攻克'))
from identity_progress import identity_progress
identity=identity_progress(R,c,codes)
c.close()
# Append-only logical stream, atomically rewritten; running updates do not append duplicate ids.
eventlist=sorted(events.values(),key=lambda x:(x['at'],x['id']),reverse=True);atomic(J,'\n'.join(json.dumps(v,ensure_ascii=False,separators=(',',':')) for v in reversed(eventlist))+'\n')
pin=read(R/'RailScope-Formal-Release.json');receipt=read(R/pin['mapCompatibilityReceipt']);assert receipt['map_data_version']==pin['mapDataVersion']
loci.finalize(receipt,scan_manifest)
loci_sections,loci_status=loci.render()
ranking=sorted(agg.items(),key=lambda z:(-len(z[1][1]),-z[1][0]))[:30]
baseline=read(W/'scope.json')['summary'];base_missing=baseline['pending_dated_runs']
orig=H.read_text('utf8');style=re.search(r'<style>(.*?)</style>',orig,re.S).group(1);content=orig.split('</style>',1)[1].rsplit('</html>',1)[0]
# Keep prior report and its original filter behavior; scope filtering to its own rows.
content=content.replace('document.querySelectorAll("tbody tr")','document.querySelectorAll("#historical tbody tr")').replace('<h1>RailScope 全量径路卡点报告</h1>','<h2>原始全量径路卡点报告（历史快照）</h2>')
content=content.replace('北京时间 2026-12-23 15:23','初始扫描北京时间 2026-12-23 15:23')
css=style+'''
:root{--navy:#163b5c;--green:#168364;--orange:#d69629;--red:#be5264;--muted:#617287}
body{max-width:1280px;margin:24px auto;font-size:14px;line-height:1.6}h1{margin:0;font-size:30px;letter-spacing:.3px}
header{background:#173c5b;color:#fff;border-radius:14px;padding:22px 26px;box-shadow:0 4px 18px #173c5b22}header h1{color:#fff}header p{margin:3px 0;color:#d5e5ef}.nav{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0}.nav a{color:#1c4a76;padding:6px 12px;border-radius:5px;background:#e8eff7;text-decoration:none;font-weight:bold}
.grid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:14px}.card{background:white;border:1px solid #dce3ec;border-radius:10px;padding:16px 17px}.card .label{color:var(--muted);font-weight:600}.num{font-size:31px;font-weight:750;line-height:1.35}.green{color:var(--green)}.orange{color:var(--orange)}.red{color:var(--red)}
.bar{height:16px;background:#e8eef3;border-radius:9px;display:flex;overflow:hidden;margin:12px 0}.bar span{height:100%}.legend{display:flex;gap:22px;flex-wrap:wrap;color:#43586c}.pill{padding:2px 8px;border-radius:6px;background:#e8eff7;font-size:12px;font-weight:bold;color:var(--navy)}
.sub{font-size:13px;color:var(--muted)}.two{display:grid;grid-template-columns:1fr 1fr;gap:16px}.log-controls{display:flex;gap:10px;align-items:center;flex-wrap:wrap;margin:8px 0}select{padding:8px;border:1px solid #b4c2d3;border-radius:6px;color:#203c58;background:white}
summary{cursor:pointer;font-weight:bold;font-size:18px;color:#1c3f66}#historical section{margin:12px 0;background:#fafcfe}.scroll{max-height:500px}td{vertical-align:top}a{color:#23598b}#changes td:first-child{white-space:nowrap}
@media(max-width:800px){.grid{grid-template-columns:repeat(2,minmax(0,1fr))}.two{grid-template-columns:1fr}header h1{font-size:23px}.num{font-size:25px}input{max-width:90%}}'''
def card(label,value,sub,color=''):return f'<div class="card"><div class="label">{e(label)}</div><div class="num {color}">{e(value)}</div><div class="sub">{e(sub)}</div></div>'
def bar(v,colors,total):return '<div class="bar">'+''.join(f'<span style="width:{n/total*100:.6f}%;background:{a}" title="{num(n)}"></span>' for n,a in zip(v,colors))+'</div>'
def table(head,rows,id=''):
 return f'<div class="scroll"><table{(" id="+json.dumps(id)) if id else ""}><thead><tr>'+''.join(f'<th>{e(v)}</th>' for v in head)+'</tr></thead><tbody>'+''.join('<tr>'+''.join(f'<td>{e(x)}</td>' for x in row)+'</tr>' for row in rows)+'</tbody></table></div>'
def rankrow(k,v):
 n='—'.join(names.get(x,x) for x in k);c0=len(v[1]);return n,num(c0),num(v[0]),'、'.join(sorted(v[1])[:12])
rankrows=[rankrow(k,v) for k,v in ranking]
logrows=[]
for v in eventlist:
 evidence=v.get('evidence','')
 ref=f'<a href="{e(evidence)}">本地证据</a>' if evidence and (R/evidence).exists() else '—'
 logrows.append(f'<tr data-kind="{e(v["category"])}"><td>{e(v["at"])}</td><td><span class="pill">{e(v["category"])}</span></td><td>{e(v["change"])}</td><td>{e(v["reason"])}</td><td>{e(v["verification"])}</td><td>{e(v["impact"])}</td><td>{ref}</td></tr>')
focus=[('江高—白云湖','已完成','41趟3977/3977，已清零旧缺失日期'),('定西—兰州','正式图已纠正' if 'lzdir1' in pin['mapDataVersion'].split('-') else '候选验证通过',f'39/39局部；当前原库缺失涉及 {len(lz_codes)} 车次、{num(lz_dates)} 日期。明确历史模拟须另核验。' if 'lzdir1' in pin['mapDataVersion'].split('-') else '39/39局部；14方向候选未正式激活'),('广元—陇南','正式图已补缺',f'现有 {len(gyln_codes)} 个车次、{num(gyln_dates)} 个日期仍待整车完成；D164、V2430、D551已有正式证据'),('渠县—达州、渠县—广安','待攻关','原扫描高发区间；待最新六步核验')]
from timetable_scan_sections import render_sections
try:scan_sections,scan_css,scan_status=render_sections(scan_manifest,R,names,part,partial_missing)
except (OSError,ValueError,KeyError,AssertionError) as exc:
 scan_sections=f'<section id="clock-quality"><h2>时刻专项证据暂不可读</h2><p>扫描清单未通过校验，原仪表盘功能与总体实时数据保留。{e(exc)}</p></section>';scan_css='';scan_status={'status':'error','reason':str(exc)}
css+=scan_css
HML=f'''<!doctype html><html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>RailScope 径路进度仪表盘</title><style>{css}</style></head><body>
<header><h1>RailScope 国铁径路进度仪表盘</h1><p>当前正式底图：{e(pin['mapEditionName'])}　·　北京时间 {now}</p><p class="sub" style="color:#c4d6e6">数据来源：正式径路库＋已接受历史引用；只读汇总。{e(pin['mapDataVersion'])}</p></header>
<div class="nav"><a href="#progress">总体进度</a><a href="#train-renumber">改号归并</a><a href="#priorities">当前卡点</a><a href="#lanzhou39">定西—兰州39趟</a><a href="#clock-quality">时刻质量</a><a href="#partial-scan">部分日期明细</a><a href="#native-proof">原生核验</a><a href="#changes">修订日志</a><a href="#historical" onclick="document.querySelector('#historical-details').open=true">原始全量报告</a></div>
<section id="progress"><h2>01 总体进度</h2><div class="grid">
{card('全日期完成列车',num(identity['full']),f"{identity['full']/identity['total']:.2%} / 总计 {num(identity['total'])} 个身份",'green')}
{card('部分日期完成',num(identity['partial']),f"仍缺 {num(identity['partial_missing'])} 个身份日期",'orange')}
{card('完全无正式径路',num(identity['none']),'新旧号按同一列车身份统计','red')}
{card('已覆盖运行日',num(identity['covered']),f"{identity['covered']/identity['dated']:.2%} / {num(identity['dated'])}",'green')}
</div><h3>列车完整度（已匹配新旧车次合并）</h3>{bar([identity['full'],identity['partial'],identity['none']],['#168364','#d69629','#be5264'],identity['total'])}
<div class="legend"><span>绿色 全日期 {num(identity['full'])}</span><span>黄色 部分 {num(identity['partial'])}</span><span>红色 无径路 {num(identity['none'])}</span></div>
<h3>日期覆盖率（同一列车身份、同一运行日只计一次）</h3>{bar([identity['covered'],identity['missing']],['#168364','#be5264'],identity['dated'])}
<div class="legend"><span>已覆盖 {num(identity['covered'])}</span><span>缺失 {num(identity['missing'])}</span><span>仅部分日期列车的缺失 {num(identity['partial_missing'])}</span></div>
<p class="scan-note"><strong>统计口径：</strong>优先按已匹配的列车身份计数，不按新旧号重复计数。{num(identity['pairs'])} 对新旧车次包括此前无径路组 {num(identity['new_uncovered_aliases'])} 对，以及已经精确复用径路且旧号退出新图的 {num(identity['prior_reuse_aliases'])} 对，及本轮全站时刻与改号边界一致的 {num(identity['pairs']-identity['new_uncovered_aliases']-identity['prior_reuse_aliases'])} 对；其中 {num(identity['old_code_reassigned_instances'])} 个旧号在12月28日后明确指向另一运行区段，分开计为独立身份。旧新号同日重复计划合并 {num(identity['same_identity_date_overlap'])} 条，生效日前优先旧号、其后优先新号，未入库的新号日不冒算为已覆盖。仍待确认对应关系不归并。</p>
<p class="sub"><a href="%E9%93%81%E8%B7%AF%E6%AF%8F%E6%97%A5%E6%83%85%E6%8A%A5/2026-12-25/%E8%BD%A6%E6%AC%A1%E6%94%B9%E5%8F%B7%E5%AF%B9%E7%85%A7/train_identity_aliases_20261225.csv">下载全部已归并的新旧号身份对应表（CSV，{num(identity['pairs'])} 对）</a></p><h3>无径路列车专项复核（12月25日快照，按12月28日调图分界）</h3><p class="sub">上轮4817个身份独立重算一致，新增29对全站时刻一致且改号日期无重叠的映射。27对双方无路径，2对旧号已有路径，不重复认定。全历史无径路降为4788；其中721个仅历史日期、4067个调图后仍有计划且历史无径路。另3434个调图后无覆盖但历史曾有覆盖，应优先核查复用；新图计划日期全部无覆盖共7501个身份。上述为本轮快照，主页总体实时更新。</p><p class="sub"><a href="%E9%93%81%E8%B7%AF%E6%AF%8F%E6%97%A5%E6%83%85%E6%8A%A5/2026-12-25/%E8%BD%A6%E6%AC%A1%E6%94%B9%E5%8F%B7%E5%AF%B9%E7%85%A7/4817_exact_db_recheck.csv">下载29对补充改号及排除候选核查明细</a> · <a href="%E9%93%81%E8%B7%AF%E6%AF%8F%E6%97%A5%E6%83%85%E6%8A%A5/2026-12-25/%E8%BD%A6%E6%AC%A1%E6%94%B9%E5%8F%B7%E5%AF%B9%E7%85%A7/4817_identity_audit.csv">下载本轮无径路身份清单</a></p><details><summary>原始车次号与运行记录统计（审计口径）</summary><div class="grid">{card('全日期完成车次号',num(full),f'总计 {num(total)}','green')}{card('部分日期完成车次号',num(part),f'缺失 {num(partial_missing)} 条','orange')}{card('完全无径路车次号',num(none),'保留历史及新旧车次号','red')}{card('已覆盖原始运行记录',num(complete_dates),f'{num(dated)} 条原始计划','green')}</div><p>以下原始车次号/运行记录口径与正式库一一对应，供数据质量和移植审计使用。</p>
<p class="sub">正式径路绑定日期 {num(native_count)}；其余已接受旧正式引用另计为覆盖。初始计划范围缺失日期减少 {num(base_missing-(missing-additive_pending))}；新增 GTFS 计划 {num(additive_total)} 日期，其中 {num(additive_pending)} 待正式径路核验。新增计划扩大分母，整体覆盖率不宜与旧分母直接比较。</p><p class="sub"><strong>证据分级：</strong>原库覆盖中有 {num(sim_covered)} 个日期（{len(sim_codes)} 个车次）由恢复记录明确注明为仅模拟（含历史接受的模拟引用）。如排除这些明确模拟参考，全日期 {num(strict_full)}、部分 {num(strict_partial)}、无正式 {num(strict_none)}，覆盖 {num(complete_dates-sim_covered)} 日期。原记录和历史引用保留；两种口径均不等同实际调度确认。</p>
</details><h3>2027年一季度调图：原有任务与新增车次号分开（原始号口径）</h3>
{(table(['车次来源','总数','全日期完成','部分完成','完全无径路','新图仍出现且完全无径路'],[('GTFS更新前已有车次',num(oldc[0]),num(oldc[1]),num(oldc[2]),num(oldc[3]),num(cohort_stats['old_none_active_post'])),('12/24包新加入的车次号',num(newc[0]),num(newc[1]),num(newc[2]),num(newc[3]),num(cohort_stats['new_none_active_post']))]) + '<p class="sub">原有无径路基线 '+num(cohort_stats['old_initial_none'])+' 个，已有 '+num(cohort_stats['old_initial_none_now_covered'])+' 个获得径路。新加入车次号含改号，并非全部新开列车；原有历史数据保留。新图仍出现以12/24 GTFS调图后服务日为依据，持续更新需更换最新数据基线。</p>') if cohort_stats else '<p class="sub">暂无新图车次基线。</p>'}
</section>{renumber_html}<section id="priorities"><h2>02 当前卡点与影响范围</h2>
{table(['局部','状态','实际证据及待办'],focus)}
<p class="sub">新导入且尚未进行径路搜索的 {num(new_unsearched)} 日期计入总体待核，但不纳入已识别卡点的旧筛查统计，避免把未尝试的时刻计划误认为区间/车站通不过。</p>{loci_sections}
</section><section id="lanzhou39"><h2>03 定西—兰州：39趟逐一攻关</h2><p><strong>目标车次全部日期完成：{lz_trains_done}/39</strong>　·　严格正式绑定日期：{num(lz_target_done)}/{num(lz_target_dates)}</p>{bar([lz_target_done,lz_target_dates-lz_target_done],['#168364','#be5264'],max(lz_target_dates,1))}<p class="sub">固定原始3521日期队列，直接正式绑定才计完成，明确模拟与仅历史接受引用单列（不在完成数中）。本组局部双向39/39已通过，但局部不等于整车。</p>{table(['车次','正式完成日期','仍待整车核验','模拟参考','仅历史接受','目标日期总数','状态'],lanzhou_rows)}</section>{scan_sections}<section id="changes"><h2>04 修改与核验日志</h2><p class="sub">仅保留实际修改、原因、核验及影响；批量日期只写一条，自动通过入库回执去重。同一文件连续更新。</p>
<div class="log-controls"><input id="logq" placeholder="搜索日志：车次、底图、规则" oninput="filterLogs()"><select id="kind" onchange="filterLogs()"><option value="">所有类别</option>{''.join(f'<option>{e(k)}</option>' for k in sorted(set(v['category'] for v in eventlist)))}</select><span class="sub">{len(eventlist)} 条日志</span></div>
<div class="scroll"><table id="log-table"><thead><tr><th>时间（北京）</th><th>类别</th><th>改动</th><th>原因</th><th>验证结果</th><th>影响</th><th>证据</th></tr></thead><tbody>{''.join(logrows)}</tbody></table></div>
</section><section id="historical"><details id="historical-details"><summary>05 原始全量卡点报告（完整保留原功能，点击展开）</summary><p class="sub">以下是15:23历史扫描原有搜索、表格和说明，内容未用新数值覆盖。以本页顶部实时统计为当前进度。</p>{content}</details></section>
<script>function filterLogs(){{let q=document.querySelector('#logq').value.toLowerCase(),k=document.querySelector('#kind').value;document.querySelectorAll('#log-table tbody tr').forEach(t=>t.hidden=!!((k&&t.dataset.kind!==k)||!t.textContent.toLowerCase().includes(q)))}}</script></body></html>'''
atomic(OUT,HML)
atomic(summary_out,json.dumps(dict(timetable_scan=scan_status,loci=loci_status,at=now,version=pin['mapDataVersion'],total=total,full=full,partial=part,none=none,dated=dated,complete_dates=complete_dates,missing=missing,partial_missing=partial_missing,native_formal_dates=native_count,gtfs_code_cohorts=cohort_stats,gtfs_renumber_snapshot=renumber_stats,train_identity_progress=identity,gtfs_additive_dates=additive_total,gtfs_additive_pending=additive_pending,gtfs_additive_unsearched=new_unsearched,logs=len(eventlist),lanzhou_target_dates=lz_target_dates,lanzhou_formal_done=lz_target_done,lanzhou_codes_done=lz_trains_done,explicit_simulated_covered=sim_covered,explicit_simulated_codes=len(sim_codes),exclude_explicit_sim_full=strict_full,exclude_explicit_sim_partial=strict_partial,exclude_explicit_sim_none=strict_none,html_sha=sha(OUT),historical_report_sha=sha(H)),ensure_ascii=False,indent=2))
print(json.loads(summary_out.read_bytes()),flush=True)
