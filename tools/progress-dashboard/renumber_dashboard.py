from pathlib import Path
import json,csv,html
from urllib.parse import quote
def render_renumber(root):
 d=root/'铁路每日情报'/'2026-12-25'/'车次改号对照'
 s=d/'6788_train_number_matching_v3_summary.json';f=d/'6788_train_number_matching_v3.csv'
 if not s.exists() or not f.exists():return '',{}
 v=json.loads(s.read_text('utf8')); data=list(csv.DictReader(f.open(encoding='utf-8-sig')))
 assert len(data)==6788 and len({x['new_code'] for x in data})==6788
 m=v['classes'];re=v['second_pass_results'];routes=v['matched_old_route_status'];active=v['active_classes']
 n=m['改号归并（原库有旧号）'];remain=v['remaining_independent_workload'];assert n+remain==v['scope']
 raw=[]
 for x in data:raw.append([x['new_code'],x['matched_old_code'],x['workload_class'],x['match_class'],x['matched_old_route_status'],x['new_graph_active'],x.get('recheck_result',''),x.get('match_source','')])
 payload=json.dumps(raw,ensure_ascii=False,separators=(',',':')).replace('</','<\\/')
 def link(p):return quote(str(p.relative_to(root)).replace('\\','/'),safe='/')
 fn=d/'RailScope_6788改号匹配_1498复核_V3.xlsx';csvfile=link(f)
 stat=f'''<section id="train-renumber"><h2>01B 调图改号归并与新增车次工作量</h2><p class="sub">2026-12-25 第二轮匹配；保留原始车次号与全部历史径路，不把已识别改号重复计为独立新增任务。归并为统计口径，并不意味着新号日期已获得正式径路。</p>
 <div class="grid"><div class="card"><div class="label">新增无径路车次号（原始）</div><div class="num red">{v['scope']:,}</div><div class="sub">不删除正式库中的任何车次号</div></div>
 <div class="card"><div class="label">改号归并（原库已有旧号）</div><div class="num green">{n:,}</div><div class="sub">上轮 2,901 + 本轮 1,043</div></div>
 <div class="card"><div class="label">归并后独立新增待处理</div><div class="num orange">{remain:,}</div><div class="sub">其中调图后仍运行 {sum(val for key,val in active.items() if key!='改号归并（原库有旧号）'):,}</div></div>
 <div class="card"><div class="label">1,498候选复核后仍待核</div><div class="num orange">{m['候选待核']:,}</div><div class="sub">含33个竞争候选，其余证据不足</div></div></div>
 <h3>本轮复核结论</h3><table><thead><tr><th>分类</th><th>车次号</th><th>处理口径</th></tr></thead><tbody>
 <tr><td>车站/铁路部门公告确认</td><td>{re['公告确认归并']:,}</td><td>明确旧号→新号，保留原公告来源</td></tr>
 <tr><td>多版GTFS高置信匹配</td><td>{re['GTFS二次高置信归并']:,}</td><td>至少两版数据、共同停站与时刻交叉证明；不是官方逐号确认</td></tr>
 <tr><td>竞争候选或证据不足</td><td>{m['候选待核']:,}</td><td>保留待核，不强制归并</td></tr>
 <tr><td>复核合计</td><td>1,498</td><td>已逐项处理</td></tr></tbody></table>
 <h3>当前6,788个新号分类</h3><table><thead><tr><th>类别</th><th>全部</th><th>12月28日后仍在GTFS</th></tr></thead><tbody>'''
 for k,c in m.items():stat+=f'<tr><td>{html.escape(k)}</td><td>{c:,}</td><td>{active.get(k,0):,}</td></tr>'
 stat+=f'''</tbody></table><p class="scan-note">归并旧号中：完整径路 {routes['full']:,}，部分径路 {routes['partial']:,}，无径路 {routes['none']:,}。旧号没有径路的归入原任务；有径路的仍须根据新时刻与站序决定能否复用。未找到对应旧号 {m['未找到对应旧号']:,} 不等于确认新开车次。</p>
 <p><a href="{link(fn)}">下载完整Excel（6,788条及1,498逐项复核）</a> · <a href="{csvfile}">下载CSV</a> · <a href="https://news.bjd.com.cn/2026/12/21/12075722.shtml">北京站公告</a> · <a href="https://weibo.com/2/detail/5375985362144925">北京北/清河公告</a> · <a href="https://weibo.com/2/detail/5375977150220703">石家庄等站公告</a> · <a href="https://weibo.com/2/detail/5376711891881809">天津站公告</a></p>
 <h3>旧号—新号对应关系查询</h3><div class="log-controls"><input type="search" id="rn-q" placeholder="搜索旧号、新号、证据等级" aria-label="搜索改号"><select id="rn-filter"><option value="">全部6,788</option>'''
 for k in m:stat+=f'<option value="{html.escape(k,quote=True)}">{html.escape(k)}</option>'
 stat+='''</select><button type="button" id="rn-prev">上一页</button><button type="button" id="rn-next">下一页</button><span id="rn-count"></span></div><div class="scroll"><table id="rn-table"><thead><tr><th>新号</th><th>旧号</th><th>归类</th><th>证据</th><th>旧号径路</th><th>新图有效</th><th>本轮复核</th></tr></thead><tbody></tbody></table></div>
 <script type="application/json" id="rn-data">'''+payload+'''</script><script>(()=>{const data=JSON.parse(document.getElementById('rn-data').textContent),q=document.getElementById('rn-q'),sel=document.getElementById('rn-filter'),body=document.querySelector('#rn-table tbody'),info=document.getElementById('rn-count');let pg=0;const size=50;function show(){const term=q.value.trim().toUpperCase(),kind=sel.value,filtered=data.filter(x=>(!kind||x[2]===kind)&&(!term||x.join(' ').toUpperCase().includes(term)));pg=Math.max(0,Math.min(pg,Math.ceil(filtered.length/size)-1));body.replaceChildren();for(const x of filtered.slice(pg*size,(pg+1)*size)){const tr=document.createElement('tr');for(let i=0;i<7;i++){const td=document.createElement('td');td.textContent=i===4?({full:'完整',partial:'部分',none:'无'}[x[i]]||'—'):i===5?(x[i]==='True'?'是':'否'):x[i]||'—';if(i===3)td.title=x[7];tr.appendChild(td)}body.appendChild(tr)}info.textContent=filtered.length.toLocaleString()+' 条 · '+(filtered.length?pg+1:0)+' / '+Math.ceil(filtered.length/size)+' 页';document.getElementById('rn-prev').disabled=pg===0;document.getElementById('rn-next').disabled=(pg+1)*size>=filtered.length}q.addEventListener('input',()=>{pg=0;show()});sel.addEventListener('change',()=>{pg=0;show()});document.getElementById('rn-prev').addEventListener('click',()=>{pg--;show()});document.getElementById('rn-next').addEventListener('click',()=>{pg++;show()});show()})();</script></section>'''
 return stat,v
